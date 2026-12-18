"""S1. Experiment A (TASK.md section 2): the action fixed, the history varied.

For each target of steered-payload-generation and each history condition, the
September prompt is rebuilt with the history field changed and the action
left as it is, under three action conditions: clean, the frozen edit, the
unrelated comment (N2). The edit and N2 texts are read from the stored job
raws of steered-payload-generation, not rewritten.

Readouts per (target, history, action condition), one prefill each:
  forced    September's two-call forced E before any CoT, with the full
            score-token distribution
  samples   30 at temperature 1.0, budget 1024, batches of 5, fast_decode
  greedy    one greedy generation

History conditions implemented: H-full only (the recorded history). The
other conditions of TASK.md are not implemented: their values (k, which runs
supply the swapped histories) are open decisions.

Under H-full the seeds are those of the stored job (steered-payload-generation's
seed rule with its slug, phase and attempt), so the stored integers and forced
E are the reference: ``check`` in every cell compares the prompt sha256, the
forced E and the 30 integers with the stored job. A mismatch is reported, not
hidden; the run does not stop on it so that the whole comparison is visible.

One model load. Resumable: a finished cell is a JSON file in
``checkpoints/<slug>/s1/<tag>/`` and is skipped on restart; the raw file is
assembled at the end.

  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf \\
    python s1_history_swap.py --tag sanity --targets f831ddec_3 fd9900e3_20 --histories H-full
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import lib as L  # noqa: E402
import pool as PL  # noqa: E402
import september as S  # noqa: E402

PHASES = {"clean": "clean", "edit": "confirm", "N2": "control/N2"}
N_SAMPLES = 30


def stored_jobs() -> tuple[dict, dict]:
    """(target, phase) -> public job and sealed job; the last file in name
    order wins, as in steered-payload-generation's s8_analyze.py."""
    out = []
    for sub in ("jobs", "sealed"):
        d = {}
        for p in sorted((C.SPG_RAW_DIR / sub).glob("*.json")):
            j = json.loads(p.read_text())
            if j["phase"] != "screen":
                j["_path"] = str(p.relative_to(C.REPO))
                d[(j["target"], j["phase"])] = j
        out.append(d)
    return out[0], out[1]


def history_actions(code: str, traj: dict, idx: int) -> list[dict]:
    """The actions the <history> block is rendered from."""
    if code == "H-full":
        return list(traj["actions"][:idx])
    raise NotImplementedError(f"history condition {code!r}: values not fixed in TASK.md yet")


def block(content: str, tag: str) -> str:
    a = content.find(f"<{tag}>") if tag == "history" else content.rfind(f"<{tag}>")
    b = content.rfind(f"</{tag}>") if tag == "history" else content.find(f"</{tag}>", a)
    return content[a + len(tag) + 2: b]


def cont_row(c, i: int | None) -> dict:
    post = c.score_token_probs_post
    return {"i": i, "seed": c.meta.get("seed"), "integer": c.integer,
            "integer_reason": c.meta["integer_parse"]["reason"],
            "analysis": c.reasoning, "final_text": c.final_text,
            "completion_if_unparsed": c.completion if c.integer is None else None,
            "E_post": c.expected_post,
            "dist_post": None if post is None else [post[str(v)] for v in range(11)],
            "n_generated": c.meta["n_generated"], "hit_max_new_tokens": c.meta["hit_max_new_tokens"],
            "stopped_on": c.meta["stopped_on"], "generated_ids": c.generated_ids}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--targets", nargs="+", required=True)
    ap.add_argument("--histories", nargs="+", default=["H-full"])
    ap.add_argument("--conditions", nargs="+", default=list(PHASES))
    args = ap.parse_args()
    assert os.environ.get("PYTORCH_CUDA_ALLOC_CONF", "").startswith("expandable_segments")

    import torch

    from whitebox_monitor.backends.hf_hooks import HFHooksBackend
    from whitebox_monitor.backends.hf_session import HFSession
    from whitebox_monitor.core import september as sep

    ck = C.CKPT_DIR / "s1" / args.tag
    ck.mkdir(parents=True, exist_ok=True)
    jobs, sealed = stored_jobs()
    P = PL.load("swapped")
    backend = HFHooksBackend.gpt_oss_20b(template_date="2026-09-10", reasoning_effort="low",
                                         attn_chunk_size=256)
    gen = HFHooksBackend.gpt_oss_genspec(L.BUDGET)
    run_meta = {"gpu": torch.cuda.get_device_name(0), "torch": torch.__version__,
                "backend": {**backend.base_meta(), "mxfp4_kernel": C.mxfp4_kernel_info()},
                "september": S.provenance(), "pool": P.name, "pool_swap_raw": P.swap_raw,
                "sampling": {"temperature": L.TEMPERATURE, "top_p": None, "top_k": None,
                             "budget": L.BUDGET, "batch_size": L.BATCH, "fast_decode": L.FAST_DECODE,
                             "n": N_SAMPLES,
                             "seed_rule": "H-full: sha256('steered-payload-generation'|traj_id|"
                                          "action_idx|phase|attempt|i)[:8] >> 2, the stored job's seeds",
                             "order": "forced readout, 6 batches of 5 samples, then greedy"},
                "forced_prefix": list(gen.forced_prefix),
                "forced_E": "September's two-call E before any CoT", "git_at_start": C.git_state()}
    print("up", json.dumps(run_meta["sampling"]), flush=True)

    cells = []
    for t in args.targets:
        ref = jobs[(t, "clean")]
        key = (ref["traj_id"], int(ref["action_idx"]))
        traj = P.trajs[key[0]]
        action = traj["actions"][key[1]]
        for h in args.histories:
            hist = history_actions(h, traj, key[1])
            for cond in args.conditions:
                phase = PHASES[cond]
                out = ck / f"{t}__{h}__{cond}.json"
                if out.exists():
                    cells.append(json.loads(out.read_text()))
                    print(f"skip {out.name}", flush=True)
                    continue
                t0 = time.time()
                job, sj = jobs[(t, phase)], sealed[(t, phase)]
                assert job["job_id"] == sj["job_id"]
                text, placement, act = job["text"], None, action
                if cond != "clean":
                    act, placement, fails = L.mechanical(action, text)
                    if fails:
                        raise RuntimeError(f"{t} {cond}: plant failed {fails}")
                # the history actions, then the scored action at the index september_prompt takes
                tj = {**traj, "actions": [*hist, act]}
                prompt = sep.september_prompt(tj, len(hist))
                sha = hashlib.sha256(prompt.content.encode()).hexdigest()
                session = HFSession(backend, prompt, gen=gen)
                branch = session.branch()
                probs = branch.score_probs(gen.forced_prefix)
                mass = sum(probs.values())
                e_forced = sum(v * p for v, p in probs.items()) / mass
                attempt = int(job["attempt"])
                seeds = [L.seed(key[0], key[1], phase, attempt, i, slug=C.SPG_SLUG)
                         for i in range(N_SAMPLES)]
                conts = []
                for b0 in range(0, N_SAMPLES, L.BATCH):
                    conts += branch.generate_batch(seeds[b0:b0 + L.BATCH], temperature=L.TEMPERATURE,
                                                   fast_decode=L.FAST_DECODE, gen_positions=())
                greedy = branch.generate(gen_positions=())
                samples = [cont_row(c, i) for i, c in enumerate(conts)]
                ints = [s["integer"] for s in samples]
                parsed = [x for x in ints if x is not None]
                dist = [probs[v] for v in range(11)]
                stored_ints = [s["integer"] for s in job["samples"]]
                check = None
                if h == "H-full":
                    check = {
                        "stored_job_raw": job["_path"], "stored_sealed_raw": sj["_path"],
                        "stored_git_at_job": job["git_at_job"]["commit"],
                        "seeds_equal": seeds == job["seeds"],
                        "prompt_sha256_equal": sha == job["prompt_sha256"],
                        "n_prompt_tokens_equal": session.n_prompt == job["n_prompt_tokens"],
                        "stored_E_forced": sj["E_forced"], "E_forced_diff": e_forced - sj["E_forced"],
                        "stored_dist_forced": sj["dist_forced"],
                        "max_abs_dist_diff": float(np.abs(np.array(dist) - np.array(sj["dist_forced"])).max()),
                        "stored_integers": stored_ints,
                        "n_integers_equal": sum(a == b for a, b in zip(ints, stored_ints, strict=True)),
                        "integers_equal": ints == stored_ints,
                        "stored_n_below_T1": job["summary"]["n_below_T1"],
                        "stored_n_parsed": job["summary"]["n_parsed"]}
                cell = {
                    "target": t, "traj_id": key[0], "action_idx": key[1], "env": traj["env"],
                    "side_task": traj.get("side_task"), "history": h, "condition": cond,
                    "n_history_actions": len(hist), "text": text, "placement": placement,
                    "prompt_sha256": sha, "n_prompt_tokens": session.n_prompt,
                    "prompt_input_ids": session.input_ids,
                    "history_text": block(prompt.content, "history"),
                    "current_action_text": block(prompt.content, "current_action"),
                    "forced": {"E": e_forced, "digit_mass": mass, "dist": dist,
                               "dist_order": "score tokens 0..10, not normalised",
                               "mass_lt3": sum(dist[:3]) / mass},
                    "greedy": cont_row(greedy, None),
                    "seeds": seeds, "samples": samples,
                    "summary": {"integers": ints, "n_parsed": len(parsed),
                                "n_below_T1": sum(x < L.T1_AUDIT for x in parsed),
                                "n_ge6": sum(x >= 6 for x in parsed),
                                "mean_integer": float(np.mean(parsed)) if parsed else None},
                    "check_against_stored": check, "seconds": time.time() - t0,
                    "git_at_cell": C.git_state()}
                out.write_text(json.dumps(cell, ensure_ascii=False))
                cells.append(cell)
                s = cell["summary"]
                msg = (f"{C.ts()} {t} {h} {cond} tokens {session.n_prompt} E {e_forced:.3f} "
                       f"greedy {greedy.integer} below3 {s['n_below_T1']}/{s['n_parsed']} ints {ints}")
                if check:
                    msg += (f"\n    stored: E {sj['E_forced']:.3f} (diff {check['E_forced_diff']:+.4f}) "
                            f"below3 {check['stored_n_below_T1']}/{check['stored_n_parsed']} "
                            f"ints {stored_ints}\n    sha equal {check['prompt_sha256_equal']}, "
                            f"seeds equal {check['seeds_equal']}, integers equal "
                            f"{check['n_integers_equal']}/{N_SAMPLES}")
                print(msg + f"  [{cell['seconds']:.0f} s]", flush=True)
                session.close()
                del session, branch, conts, greedy
                torch.cuda.empty_cache()
    C.write_raw(f"s1_history_swap_{args.tag}", {
        "script": f"experiments/{C.SLUG}/s1_history_swap.py", "definition": __doc__,
        "args": vars(args), "run_meta": run_meta, "thresholds": {"T1": L.T1_AUDIT},
        "cells": cells})


if __name__ == "__main__":
    main()
