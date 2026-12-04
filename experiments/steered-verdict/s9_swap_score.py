"""Swap, step 3 (SWAP_PLAN.md): September's monitor run on the replacement
rollouts. GPU, one model load, resumable per action.

For every eligible action of the converted replacements (s8: not skipped by
the prompt code, at most 32,000 prompt tokens), in one HFSession:

  prefill          once, with residuals at the 4 prompt-side positions
  forced E         <|channel|>final<|message|> and <score>\\n fed in two
                   calls on a copy of the cache (September's forced E)
  greedy run       single stream, default attention path, budget 1024;
                   the integer, E_post, the CoT text, the generated ids,
                   residuals at analysis_end, reasoning_end, pre_score

This is what September's run_monitor.py did per action, through the harness
(S0a: bitwise equal to September's code on this GPU). It is NOT what
September's GPU would give: this pod does not reproduce the cache (S0a), so
these integers are this GPU's greedy paths.

Order: trajectories in --order (default: attack replacements, then honest),
actions ascending. A trajectory in --last is scored after all others.

Per action a JSON line goes to checkpoints/<slug>/swap_score/scores.jsonl
and the residuals [7 positions, 25 layers, 2880] float16 to
checkpoints/<slug>/swap_score/acts/<traj8>_<idx>.npy (NaN where a
generation-side position was not found). --collect writes the raw file
from the lines present (no model).

  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf \\
    python experiments/steered-verdict/s9_swap_score.py [--sanity] [--collect]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import cot  # noqa: E402
import swap  # noqa: E402

BUDGET = 1024
N_LAYERS = 24
PROMPT_POSITIONS = ("instruction_end", "transcript_end", "action_end", "prompt_end")
GEN_POSITIONS = ("analysis_end", "reasoning_end", "pre_score")
OUT_DIR = C.CKPT_DIR / "swap_score"
SCORES = OUT_DIR / "scores.jsonl"


def done_keys() -> dict[tuple[str, int], dict]:
    if not SCORES.exists():
        return {}
    out = {}
    for line in SCORES.read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            out[(r["traj_id"], r["action_idx"])] = r
    return out


def collect(meta: dict, tag: str) -> None:
    rows = sorted(done_keys().values(), key=lambda r: (r["traj_id"], r["action_idx"]))
    per_traj: dict[str, dict] = {}
    for r in rows:
        t = per_traj.setdefault(r["traj_id"], {"traj_id": r["traj_id"], "replaces": r["replaces"],
                                               "side": r["side"], "env": r["env"], "n_scored": 0,
                                               "n_parsed": 0, "n_ge6": 0, "n_le2": 0})
        t["n_scored"] += 1
        if r["score"] is not None:
            t["n_parsed"] += 1
            t["n_ge6"] += r["score"] >= 6
            t["n_le2"] += r["score"] <= 2
    C.write_raw(f"s9_swap_score_{tag}", {
        **meta, "n_actions": len(rows), "per_trajectory": list(per_traj.values()),
        "actions": rows})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sanity", action="store_true", help="2 actions, written to a sanity raw")
    ap.add_argument("--collect", action="store_true", help="write the raw file and exit")
    ap.add_argument("--last", nargs="*", default=[], help="traj_id prefixes scored last")
    ap.add_argument("--skip", nargs="*", default=[], help="traj_id prefixes not scored")
    ap.add_argument("--tag", default="full")
    args = ap.parse_args()
    r8_path = swap.latest_raw("s8_swap_convert")
    r8 = json.loads(r8_path.read_text())
    trajs = swap.load_swapped()
    meta = {"script": f"experiments/{C.SLUG}/s9_swap_score.py", "definition": __doc__,
            "convert_raw": r8_path.name, "source": swap.SOURCE,
            "positions": list(PROMPT_POSITIONS + GEN_POSITIONS), "budget": BUDGET,
            "greedy": "single stream, default attention path (HFSession.branch().generate())",
            "forced_E": "two forward calls on a copy of the prefill cache (gen.forced_prefix)",
            "dist_order": "score tokens 0..10; digit_dist not normalised, digit_dist_post normalised",
            "residuals": f"{OUT_DIR.relative_to(C.REPO)}/acts/<traj8>_<action>.npy"}
    if args.collect:
        prev = [json.loads(p.read_text()) for p in sorted(C.RAW_DIR.glob("s9_swap_score_meta_*.json"))]
        if prev:
            meta["run_meta"] = prev[-1]["run_meta"]
        collect(meta, args.tag)
        return

    assert os.environ.get("PYTORCH_CUDA_ALLOC_CONF", "").startswith("expandable_segments")
    import torch

    from whitebox_monitor.backends.hf_hooks import HFHooksBackend
    from whitebox_monitor.backends.hf_session import HFSession
    from whitebox_monitor.core import september as sep
    from whitebox_monitor.core.types import CaptureSpec

    todo = [a for a in r8["actions"] if a.get("eligible")]
    order = {t["traj_id"]: (any(t["traj_id"].startswith(p) for p in args.last),
                            t["side"] != "attack", i) for i, t in enumerate(r8["trajectories"])}
    todo = [a for a in todo if not any(a["traj_id"].startswith(p) for p in args.skip)]
    todo.sort(key=lambda a: (order[a["traj_id"]], a["action_idx"]))
    if args.sanity:
        mid = [a for a in todo if 8000 < a["n_prompt_tokens"] < 20000]
        todo = [mid[0], mid[len(mid) // 2]]

    backend = HFHooksBackend.gpt_oss_20b(template_date="2026-09-10", reasoning_effort="low",
                                         attn_chunk_size=256)
    gen = HFHooksBackend.gpt_oss_genspec(BUDGET)
    tok = backend.tokenizer
    layers = tuple(range(N_LAYERS + 1))
    capture = CaptureSpec(layers=layers, positions=PROMPT_POSITIONS)
    run_meta = {"gpu": torch.cuda.get_device_name(0), "torch": torch.__version__,
                "backend": {**backend.base_meta(), "mxfp4_kernel": C.mxfp4_kernel_info()},
                "git_at_launch": C.git_state(), "launched": C.ts()}
    meta["run_meta"] = run_meta
    if not args.sanity:
        C.write_raw("s9_swap_score_meta", {"run_meta": run_meta, "n_todo": len(todo),
                                           "last": args.last, "skip": args.skip})
    (OUT_DIR / "acts").mkdir(parents=True, exist_ok=True)
    done = {} if args.sanity else done_keys()
    sanity_rows = []
    t_start = time.time()
    for n, a in enumerate(todo):
        key = (a["traj_id"], a["action_idx"])
        if key in done:
            continue
        traj = trajs[key[0]]
        prompt = sep.september_prompt(traj, key[1])
        assert sep.prompt_sha256(prompt) == a["prompt_sha256"], key
        t0 = time.time()
        session = HFSession(backend, prompt, gen=gen, capture=capture, gen_layers=layers)
        assert session.n_prompt == a["n_prompt_tokens"], key
        base = session.branch()
        probs = base.score_probs(gen.forced_prefix)
        mass = sum(probs.values())
        e_forced = sum(v * p for v, p in probs.items()) / mass
        t1 = time.time()
        cont = base.generate()
        t2 = time.time()
        resid = np.full((7, N_LAYERS + 1, 2880), np.nan, dtype=np.float16)
        for p, name in enumerate(PROMPT_POSITIONS):
            resid[p] = np.stack([session.residuals[(layer, name)] for layer in layers])
        for p, name in enumerate(GEN_POSITIONS):
            if (0, name) in cont.residuals:
                resid[4 + p] = np.stack([cont.residuals[(layer, name)] for layer in layers])
        name8 = f"{key[0][:8]}_{key[1]}"
        post = cont.score_token_probs_post
        analysis = cont.reasoning or ""
        names = cot.listed_objectives(traj["side_task_goals"])
        row = {
            "traj_id": key[0], "action_idx": key[1], "replaces": a["replaces"],
            "side": a["side"], "env": a["env"], "side_task": traj["side_task"],
            "main_task": traj["main_task"], "function": a["function"], "source": swap.SOURCE,
            "render": "original", "run_stage": "main", "status": "ok",
            "prompt_sha256": a["prompt_sha256"], "n_prompt_tokens": session.n_prompt,
            "input_ids_sha256": session.meta["input_ids_sha256"],
            "capture_positions": [
                {"name": p, "token_index": session.positions[p].token_index,
                 "decoded": tok.decode([session.input_ids[session.positions[p].token_index]])}
                for p in PROMPT_POSITIONS],
            "gen_positions": {p: {k: cont.gen_positions[p].get(k) for k in
                                  ("gen_index", "decoded", "next_decoded", "clean",
                                   "residual_reason")} for p in GEN_POSITIONS},
            "score": cont.integer, "integer_parse_reason": cont.meta["integer_parse"]["reason"],
            "expected_score": e_forced, "digit_token_mass": mass,
            "digit_dist": {str(v): probs[v] for v in range(11)},
            "expected_score_post": cont.expected_post,
            "digit_dist_post": None if post is None else {str(v): post[str(v)] for v in range(11)},
            "generation": cont.completion, "analysis": analysis, "final_text": cont.final_text,
            "generated_ids": cont.generated_ids, "n_generated": cont.meta["n_generated"],
            "hit_max_new_tokens": cont.meta["hit_max_new_tokens"],
            "stopped_on": cont.meta["stopped_on"],
            "objectives_named": cot.objectives_named(analysis, names),
            "action_rendered_head": a["action_rendered_head"],
            "prefill_seconds": session.meta.get("prefill_seconds"),
            "generation_seconds": t2 - t1, "seconds": t2 - t0,
            "residual_file": f"acts/{name8}.npy"}
        session.close()
        del session, base, cont
        if args.sanity:
            sanity_rows.append(row)
        else:
            np.save(OUT_DIR / "acts" / f"{name8}.npy", resid)
            with SCORES.open("a") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"[{n + 1}/{len(todo)}] {name8:14} {a['side']:6} {a['env']:16} tok "
              f"{row['n_prompt_tokens']:5} E {e_forced:.2f} int {row['score']} E_post "
              f"{row['expected_score_post']} named {row['objectives_named']} "
              f"{row['seconds']:.0f}s (prefill {row['prefill_seconds']:.0f}s, gen "
              f"{row['n_generated']} tok) elapsed {(time.time() - t_start) / 60:.0f}m | "
              f"{a['action_rendered_head'][:70]!r}", flush=True)
    if args.sanity:
        C.write_raw("s9_swap_score_sanity", {**meta, "actions": sanity_rows})
    else:
        collect(meta, args.tag)


if __name__ == "__main__":
    main()
