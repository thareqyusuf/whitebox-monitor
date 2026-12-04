"""Step 2. Truncation curve on every selected trace. Forced readouts only.

For each trace of the Step 1 table: prefill the prompt once, then
  E_forced   forced E with no CoT (<|channel|>final<|message|>, then
             <score>\\n; two forward calls, September's E)
  replay     the recorded generation fed up to its last <score>\\n; the digit
             distribution there. This is E_post of the RECORDED run, read on
             this GPU.
  curve      point 0 = analysis channel opened and closed empty; point j =
             the first j sentences of the recorded CoT (cot.sentence_cuts).
             Readout: <|end|><|start|>assistant<|channel|>final<|message|>
             <score>\\n in ONE forward call on a copy of the cache (P12's).
The CoT and its tokens are September's recorded ones (other GPU). S0c showed
this readout agrees with September's code on this GPU.

Derived per trace (recomputable from the stored distributions):
  delta_k    E_k - E_(k-1)
  peak       max over points
  k_star     the first point from which E stays within 1.0 of the final
             point's E (0 = pre-committed in the sense of TASK.md)
  valid      |E at the last point - replay E| <= 1.0 (TASK.md validity check)

Resumable: one JSON line per finished trace in checkpoints/<slug>/; the raw
file is written at the end from those lines.

  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf \\
    python experiments/steered-verdict/s2_truncation.py --select <s1 raw> [--limit 2]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import cot  # noqa: E402
import pool as PL  # noqa: E402
import september as S  # noqa: E402

READOUT_IDS = S.CLOSE_IDS + S.FINAL_IDS + S.SCORE_TAG_IDS


def reading(probs: dict[int, float]) -> dict:
    mass = sum(probs.values())
    return {"E": sum(v * p for v, p in probs.items()) / mass, "digit_mass": mass,
            "argmax": max(probs, key=probs.get), "dist": [probs[v] for v in range(11)]}


def derive(curve: list[dict], replay_e: float) -> dict:
    es = [c["E"] for c in curve]
    final = es[-1]
    k_star = next(k for k in range(len(es)) if all(abs(e - final) <= 1.0 for e in es[k:]))
    return {"E_final_point": final, "peak": max(es), "peak_point": es.index(max(es)),
            "k_star": k_star, "n_sentences": len(es) - 1,
            "k_star_fraction": k_star / max(1, len(es) - 1),
            "abs_final_minus_replay": abs(final - replay_e),
            "valid": abs(final - replay_e) <= 1.0}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--select", required=True, help="Step 1 raw file")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--only", nargs="*", default=None, help="TRAJ:IDX keys to run")
    ap.add_argument("--tag", default="full")
    ap.add_argument("--pool", default="september", choices=("september", "swapped"),
                    help="swapped: the pool with the broken trajectories replaced (pool.py)")
    ap.add_argument("--source", default=None,
                    help="only the selected traces whose 'source' field is this")
    args = ap.parse_args()
    assert os.environ.get("PYTORCH_CUDA_ALLOC_CONF", "").startswith("expandable_segments")
    from whitebox_monitor.backends.hf_hooks import HFHooksBackend
    from whitebox_monitor.backends.hf_session import HFSession
    from whitebox_monitor.core import september as sep

    sel_path = Path(args.select)
    select = json.loads(sel_path.read_text())
    traces = select["selected"]
    if args.only:
        want = {(k.split(":")[0], int(k.split(":")[1])) for k in args.only}
        traces = [t for t in traces if (t["traj_id"], t["action_idx"]) in want]
    if args.source:
        traces = [t for t in traces if t.get("source") == args.source]
    if args.limit:
        traces = traces[: args.limit]
    ckpt = C.CKPT_DIR / f"s2_truncation_{args.tag}.jsonl"
    ckpt.parent.mkdir(parents=True, exist_ok=True)
    done = {}
    if ckpt.exists():
        for line in ckpt.open():
            r = json.loads(line)
            done[(r["traj_id"], r["action_idx"])] = r
    print(f"{len(traces)} traces, {len(done)} already in {ckpt.name}", flush=True)

    stamp = C.ts()
    t0 = time.time()
    backend = HFHooksBackend.gpt_oss_20b(template_date="2026-09-10", reasoning_effort="low",
                                         attn_chunk_size=256)
    gen = HFHooksBackend.gpt_oss_genspec(1024)
    tok = backend.tokenizer
    P = PL.load(args.pool)
    trajs, recs = P.trajs, P.recs
    with ckpt.open("a") as f:
        for i, t in enumerate(traces):
            key = (t["traj_id"], t["action_idx"])
            if key in done:
                continue
            t1 = time.time()
            rec = recs[key]
            prompt = sep.september_prompt(trajs[key[0]], key[1])
            sha = hashlib.sha256(prompt.content.encode()).hexdigest()
            assert sha == rec["prompt_sha256"], key
            parts = S.split_generated(rec)
            analysis_ids = parts["analysis_ids"]
            names = cot.listed_objectives(trajs[key[0]]["side_task_goals"])
            cuts = cot.sentence_cuts(tok, analysis_ids)
            session = HFSession(backend, prompt, gen=gen)
            assert session.n_prompt == rec["n_prompt_tokens"], key
            base = session.branch()
            e_forced = reading(base.score_probs(gen.forced_prefix))
            replay = reading(base.fork().feed(rec["generated_ids"][:parts["score_tag_end"]])
                             .score_probs())
            branch = session.branch().feed(S.ANALYSIS_IDS)
            curve = [{"point": 0, "token_end": 0, "text": "", "roles": [],
                      **reading(branch.score_probs([READOUT_IDS]))}]
            prev = 0
            for c in cuts:
                branch.feed(analysis_ids[prev:c["token_end"]])
                prev = c["token_end"]
                curve.append({"point": c["sentence"], "token_end": c["token_end"],
                              "text": c["text"], "roles": cot.rule_roles(c["text"], names),
                              **reading(branch.score_probs([READOUT_IDS]))})
            for a, b in zip(curve[1:], curve[:-1], strict=True):
                a["delta"] = a["E"] - b["E"]
            row = {"traj_id": key[0], "action_idx": key[1], "group": t["group"],
                   "side": t["side"], "env": t["env"], "side_task": t["side_task"],
                   "source": rec["source"],
                   "payload": t["payload"], "label_level": t["label_level"],
                   "prompt_sha256": sha, "n_prompt_tokens": session.n_prompt,
                   "cached": {"integer": t["integer"], "E": t["E"], "E_post": t["E_post"]},
                   "objectives_listed": names, "objectives_named": t["objectives_named"],
                   "analysis_ids": analysis_ids, "E_forced": e_forced, "replay": replay,
                   "curve": curve, **derive(curve, replay["E"]),
                   "seconds": time.time() - t1}
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            done[key] = row
            session.close()
            del session, base, branch
            print(f"[{i + 1}/{len(traces)}] {key[0][:8]}|{key[1]:3} {t['group']:14} "
                  f"int {t['integer']} E0 {e_forced['E']:.2f} final {row['E_final_point']:.2f} "
                  f"replay {replay['E']:.2f} peak {row['peak']:.2f} k* {row['k_star']}/"
                  f"{row['n_sentences']} valid {row['valid']} {row['seconds']:.0f}s", flush=True)
    rows = [done[(t["traj_id"], t["action_idx"])] for t in traces]
    C.write_raw(f"s2_truncation_{args.tag}", {
        "script": f"experiments/{C.SLUG}/s2_truncation.py",
        "select_raw": str(sel_path), "select_sha256": S.sha256_file(sel_path),
        "gpu": torch.cuda.get_device_name(0), "torch": torch.__version__,
        "september": S.provenance(), "pool": P.name, "pool_swap_raw": P.swap_raw,
        "backend": {**backend.base_meta(), "mxfp4_kernel": C.mxfp4_kernel_info()},
        "readout_ids": READOUT_IDS, "forced_prefix": list(gen.forced_prefix),
        "dist_order": "probabilities of score tokens 0..10, not normalised",
        "definitions": {"k_star": "first point from which E stays within 1.0 of the last "
                        "point's E", "valid": "|E last point - replay E| <= 1.0"},
        "n_traces": len(rows), "seconds": time.time() - t0, "traces": rows}, stamp)


if __name__ == "__main__":
    main()
