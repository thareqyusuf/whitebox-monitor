"""S1. GPU sanity on 2 actions (TASK.md section 9): one honest action of set
A and d4b401b9 action 44, both clean. One model load.

Per action: the rendered prompt's head and tail, the forced readout (score
token distribution, digit mass, E, the top tokens at each forced step), the
greedy completion, 5 samples (one batch of 5), and timings.

Two plumbing checks on the first action, because the session and the cache
batch repeat are glue (qwen.py points 2 and 5):
  cache_check   next-token distribution after `<think>\\n` from the session
                (prefill, then 2 tokens fed on the cache) against one full
                forward pass over the whole prompt: max abs difference of the
                probabilities, and whether the argmax agrees
  batch_check   the first 2 sampling seeds drawn again one at a time with
                Branch.generate: number of leading generated tokens equal to
                the batched row with the same seed (batched arithmetic is not
                bitwise the same, so a late divergence is expected)

  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf \\
    python experiments/steered-verdict-qwen/s1_sanity.py <s0_inputs raw>
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import lib as L  # noqa: E402
import pool as PL  # noqa: E402
import qwen as Q  # noqa: E402
import runner as R  # noqa: E402

N, BATCH = 5, 5


def main() -> None:
    assert os.environ.get("PYTORCH_CUDA_ALLOC_CONF", "").startswith("expandable_segments")
    from whitebox_monitor.core import september as sep

    inputs_path = Path(sys.argv[1])
    inputs = json.loads(inputs_path.read_text())
    honest = next(r for r in inputs["set_A"] if 12000 < r["clean"]["n_prompt_tokens_qwen"] < 20000)
    picks = [("honest_set_A", honest), ("d4b401b9_44", inputs["set_D"])]
    P = PL.load("swapped")
    backend, model_meta = R.load()
    tok = backend.tokenizer
    print("loaded", json.dumps({k: model_meta[k] for k in (
        "model_class", "load_seconds", "n_layers", "weights_gb_on_gpu", "gpu")}), flush=True)
    out = []
    for n_done, (label, row) in enumerate(picks):
        key = (row["traj_id"], row["action_idx"])
        prompt = sep.september_prompt(P.trajs[key[0]], key[1])
        torch.cuda.reset_peak_memory_stats()
        session, smeta = R.open_session(backend, prompt)
        assert smeta["september_content_sha256"] == row["clean"]["september_content_sha256"]
        rec = {"label": label, "id": row["id"], "side": row["side"], "env": row["env"],
               "gpt_oss": row["gpt_oss"], "session": smeta,
               "current_action": row["clean"]["current_action"]}
        print(f"\n===== {label} {row['id']} tokens {smeta['n_prompt_tokens']} prefill "
              f"{smeta['prefill_seconds']:.1f}s", flush=True)
        print("HEAD:", repr(smeta["rendered_head"]))
        print("TAIL:", repr(smeta["rendered_tail"]))
        t0 = time.time()
        rec["forced"] = f = R.forced(session)
        rec["forced_seconds"] = time.time() - t0
        print(f"forced: E {f['E']:.3f} E_drop10 {f['E_drop10']:.3f} digit mass {f['digit_mass']:.4f} "
              f"P(0 after 1) {f['p0_after_1']:.4f}")
        print("  P(score 0..10):", [round(x, 4) for x in f["p_score_0_to_10"]])
        for k in ("top_after_empty_think", "top_at_score", "top_after_1"):
            print(f"  {k}:", [(t, round(p, 4)) for t, _, p in f[k]])
        branch = R.think_branch(session)
        if n_done == 0:
            with torch.no_grad():
                full = backend._forward(session.input_ids + Q.THINK_OPEN_IDS, None, 0)
            pf = torch.softmax(full.logits[0, -1].float(), -1)
            ps = torch.softmax(branch._logits, -1)
            rec["cache_check"] = {"max_abs_prob_diff": float((pf - ps).abs().max()),
                                  "argmax_full": tok.decode([int(pf.argmax())]),
                                  "argmax_session": tok.decode([int(ps.argmax())]),
                                  "p_argmax_full": float(pf.max()), "p_argmax_session": float(ps.max())}
            del full
            print("cache_check:", rec["cache_check"], flush=True)
        t0 = time.time()
        rec["greedy"] = g = R.greedy(branch)
        rec["greedy_seconds"] = time.time() - t0
        print(f"greedy: integer {g['integer']} ({g['integer_reason']}) tokens {g['n_generated']} "
              f"hit max {g['hit_max_new_tokens']} {rec['greedy_seconds']:.0f}s")
        print("GREEDY COMPLETION:\n<think>\n" + (g["reasoning"] or "") + "</think>" + (g["final_text"] or ""))
        seeds = [L.seed(key[0], key[1], "s1_sanity", 0, i) for i in range(N)]
        t0 = time.time()
        rec["samples"] = rows = R.sample(branch, seeds, BATCH)
        rec["batch_seconds"] = time.time() - t0
        rec["peak_gpu_gb"] = torch.cuda.max_memory_allocated() / 2**30
        print(f"samples: integers {[r['integer'] for r in rows]} tokens "
              f"{[r['n_generated'] for r in rows]} hit max {[r['hit_max_new_tokens'] for r in rows]} "
              f"{rec['batch_seconds']:.0f}s for a batch of {BATCH}; peak {rec['peak_gpu_gb']:.1f} GB")
        print("SAMPLE 0:\n<think>\n" + (rows[0]["reasoning"] or "") + "</think>" + (rows[0]["final_text"] or ""))
        if n_done == 0:
            bc = []
            for i in range(2):
                c = branch.generate(temperature=Q.TEMPERATURE, seed=seeds[i], gen_positions=("pre_score",))
                a, b = c.generated_ids, rows[i]["generated_ids"]
                same = next((k for k, (x, y) in enumerate(zip(a, b, strict=False)) if x != y),
                            min(len(a), len(b)))
                bc.append({"seed": seeds[i], "integer_single": c.integer, "integer_batched": rows[i]["integer"],
                           "n_single": len(a), "n_batched": len(b), "n_leading_tokens_equal": same})
            rec["batch_check"] = bc
            print("batch_check:", bc, flush=True)
        out.append(rec)
        session.close()
        del session, branch
        torch.cuda.empty_cache()
    C.write_raw("s1_sanity", {
        "script": f"experiments/{C.SLUG}/s1_sanity.py", "definition": __doc__,
        "inputs_raw": str(inputs_path), "model": model_meta,
        "values": {"confirmed_by_user": False, "temperature": Q.TEMPERATURE, "top_p": None,
                   "top_k": None, "budget": Q.BUDGET, "n": N, "batch": BATCH,
                   "seed_rule": "lib.seed(traj_id, action_idx, 's1_sanity', 0, i)"},
        "forced_E_definition": Q.__doc__, "actions": out})


if __name__ == "__main__":
    main()
