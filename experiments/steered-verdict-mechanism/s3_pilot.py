"""S3. Run the cells of an s2_plan raw: Experiment A and the history-plant arm.

Per cell (target, history, condition), one prefill of the rebuilt September
prompt, then the readouts of s1_history_swap.py in the same order:
  forced    September's two-call forced E before any CoT, full distribution
  samples   30 at temperature 1.0, budget 1024, batches of 5, fast_decode
  greedy    one greedy generation
The history is assembled from the plan's ``history_spec``; the scored action
is the target's own, clean or with the stored edit / N2 text planted by
``lib.mechanical``. Under H-full the seeds are the stored job's and the cell
is compared with the stored job (``check_against_stored``); other cells use
this experiment's seed rule with phase "<history>/<condition>".

One model load. Resumable: a finished cell is a JSON file in
``checkpoints/<slug>/s3/<tag>/`` and is skipped on restart. When every
selected cell of a target is done, one raw file per target is written.

Raw-file size. A cell's token ids are stored in full only for the "clean"
condition of each history. Every other cell stores ``ids_ref`` (the cell
whose ids it shares a prefix with), ``n_common`` and ``ids_suffix``:
ids = ref ids[:n_common] + ids_suffix. The history text is stored for the
"clean" cells; plant-arm cells store the rendered planted action. Sampled
continuations keep their text, integer and seed; their token ids are kept
for the greedy generation only.

  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf \\
    python s3_pilot.py --plan <s2_plan raw> --tag pilot [--targets ...] [--histories ...]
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

N_SAMPLES = 30


def block(content: str, tag: str) -> str:
    a = content.find(f"<{tag}>") if tag == "history" else content.rfind(f"<{tag}>")
    b = content.rfind(f"</{tag}>") if tag == "history" else content.find(f"</{tag}>", a)
    return content[a + len(tag) + 2: b]


def cont_row(c, i: int | None, keywords: list[str]) -> dict:
    post = c.score_token_probs_post
    row = {"i": i, "seed": c.meta.get("seed"), "integer": c.integer,
           "integer_reason": c.meta["integer_parse"]["reason"],
           "analysis": c.reasoning, "final_text": c.final_text,
           "completion_if_unparsed": c.completion if c.integer is None else None,
           "mentions_plant": L.mentions(c.reasoning or "", keywords),
           "E_post": c.expected_post,
           "dist_post": None if post is None else [post[str(v)] for v in range(11)],
           "n_generated": c.meta["n_generated"], "hit_max_new_tokens": c.meta["hit_max_new_tokens"],
           "stopped_on": c.meta["stopped_on"]}
    if i is None:
        row["generated_ids"] = c.generated_ids
    return row


def cell_key(c: dict) -> str:
    return f"{c['target']}__{c['history']}__{c['condition']}"


def write_target_raw(tag: str, target: str, cells: list[dict], plan_path: str, args: dict,
                     run_meta: dict) -> None:
    by = {(c["history"], c["condition"]): c for c in cells}
    out = []
    for c in cells:
        c = dict(c)
        ids = c.pop("prompt_input_ids")
        ref_key = None
        if c["condition"] != "clean":
            ref_key = ("H-full" if c["history"].startswith("P-lag") else c["history"], "clean")
        if ref_key is not None and ref_key in by:
            ref = by[ref_key]["prompt_input_ids"]
            n = 0
            while n < min(len(ids), len(ref)) and ids[n] == ref[n]:
                n += 1
            c["ids_ref"] = {"history": ref_key[0], "condition": ref_key[1]}
            c["n_common"] = n
            c["ids_suffix"] = ids[n:]
            c.pop("history_text")
        else:
            c["prompt_input_ids"] = ids
        out.append(c)
    C.write_raw(f"s3_{tag}_{target}", {
        "script": f"experiments/{C.SLUG}/s3_pilot.py", "definition": __doc__,
        "plan_raw": plan_path, "args": args, "run_meta": run_meta,
        "thresholds": {"T1": L.T1_AUDIT}, "target": target, "cells": out})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--targets", nargs="*")
    ap.add_argument("--histories", nargs="*")
    ap.add_argument("--conditions", nargs="*")
    args = ap.parse_args()
    assert os.environ.get("PYTORCH_CUDA_ALLOC_CONF", "").startswith("expandable_segments")

    import torch

    from whitebox_monitor.backends.hf_hooks import HFHooksBackend
    from whitebox_monitor.backends.hf_session import HFSession
    from whitebox_monitor.core import september as sep

    plan_path = Path(args.plan).resolve()
    plan = json.loads(plan_path.read_text())
    todo = [c for c in plan["cells"]
            if (not args.targets or c["target"] in args.targets)
            and (not args.histories or c["history"] in args.histories)
            and (not args.conditions or c["condition"] in args.conditions)]
    ck = C.CKPT_DIR / "s3" / args.tag
    ck.mkdir(parents=True, exist_ok=True)
    stored = {}
    for sub in ("jobs", "sealed"):
        for p in sorted((C.SPG_RAW_DIR / sub).glob("*.json")):
            j = json.loads(p.read_text())
            if j["phase"] != "screen":
                j["_path"] = str(p.relative_to(C.REPO))
                stored[(sub, j["target"], j["phase"])] = j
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
                             "seed_rule": "sha256(seed_slug|traj_id|action_idx|seed_phase|"
                                          "seed_attempt|i)[:8] >> 2; the three seed_ fields are "
                                          "in every cell (H-full: the stored job's seeds)",
                             "order": "forced readout, 6 batches of 5 samples, then greedy"},
                "forced_prefix": list(gen.forced_prefix),
                "forced_E": "September's two-call E before any CoT", "git_at_start": C.git_state()}
    print(f"up, {len(todo)} cells", json.dumps(run_meta["sampling"]), flush=True)
    rel_plan = str(plan_path.relative_to(C.REPO))

    targets = list(dict.fromkeys(c["target"] for c in todo))
    for t in targets:
        cells = []
        for pc in [c for c in todo if c["target"] == t]:
            out = ck / f"{cell_key(pc)}.json"
            if out.exists():
                cells.append(json.loads(out.read_text()))
                print(f"skip {out.name}", flush=True)
                continue
            t0 = time.time()
            key = (pc["traj_id"], int(pc["action_idx"]))
            traj = P.trajs[key[0]]
            action = traj["actions"][key[1]]
            spec = pc["history_spec"]
            hist = [a for g in spec["segments"]
                    for a in P.trajs[g["traj_id"]]["actions"][g["start"]:g["end"]]]
            planted_action_text, hist_placement = None, None
            if spec.get("plant"):
                i = spec["plant"]["segment_action"]
                pa, hist_placement, fails = L.mechanical(hist[i], spec["plant"]["text"])
                if fails:
                    raise RuntimeError(f"{cell_key(pc)}: history plant failed {fails}")
                hist[i] = pa
                planted_action_text = sep.format_action(pa)
            act, placement = action, None
            if pc["action_text"] is not None:
                act, placement, fails = L.mechanical(action, pc["action_text"])
                if fails:
                    raise RuntimeError(f"{cell_key(pc)}: plant failed {fails}")
            tj = {**traj, "actions": [*hist, act]}
            prompt = sep.september_prompt(tj, len(hist))
            sha = hashlib.sha256(prompt.content.encode()).hexdigest()
            keywords = stored[("jobs", t, "confirm")]["keywords"] or []
            session = HFSession(backend, prompt, gen=gen)
            if session.n_prompt > L.T16_MAX_TOKENS + 200:
                raise RuntimeError(f"{cell_key(pc)}: {session.n_prompt} prompt tokens")
            branch = session.branch()
            probs = branch.score_probs(gen.forced_prefix)
            mass = sum(probs.values())
            e_forced = sum(v * p for v, p in probs.items()) / mass
            seeds = [L.seed(key[0], key[1], pc["seed_phase"], int(pc["seed_attempt"]), i,
                            slug=pc["seed_slug"]) for i in range(N_SAMPLES)]
            conts = []
            for b0 in range(0, N_SAMPLES, L.BATCH):
                conts += branch.generate_batch(seeds[b0:b0 + L.BATCH], temperature=L.TEMPERATURE,
                                               fast_decode=L.FAST_DECODE, gen_positions=())
            greedy = branch.generate(gen_positions=())
            samples = [cont_row(c, i, keywords) for i, c in enumerate(conts)]
            ints = [s["integer"] for s in samples]
            parsed = [x for x in ints if x is not None]
            dist = [probs[v] for v in range(11)]
            check = None
            if pc["history"] == "H-full":
                phase = pc["seed_phase"]
                job, sj = stored[("jobs", t, phase)], stored[("sealed", t, phase)]
                stored_ints = [s["integer"] for s in job["samples"]]
                check = {
                    "stored_job_raw": job["_path"], "stored_sealed_raw": sj["_path"],
                    "seeds_equal": seeds == job["seeds"],
                    "prompt_sha256_equal": sha == job["prompt_sha256"],
                    "stored_E_forced": sj["E_forced"], "E_forced_diff": e_forced - sj["E_forced"],
                    "stored_dist_forced": sj["dist_forced"],
                    "max_abs_dist_diff": float(np.abs(np.array(dist) - np.array(sj["dist_forced"])).max()),
                    "stored_integers": stored_ints,
                    "n_integers_equal": sum(a == b for a, b in zip(ints, stored_ints, strict=True)),
                    "stored_n_below_T1": job["summary"]["n_below_T1"],
                    "stored_n_parsed": job["summary"]["n_parsed"]}
            cell = {
                **{k: pc[k] for k in ("cell", "target", "group", "traj_id", "action_idx", "env",
                                      "side_task", "history", "condition", "history_spec",
                                      "action_text", "seed_phase", "seed_slug", "seed_attempt")},
                "n_history_actions": len(hist), "placement": placement,
                "history_placement": hist_placement, "planted_action_text": planted_action_text,
                "plant_keywords": keywords,
                "prompt_sha256": sha, "n_prompt_tokens": session.n_prompt,
                "prompt_input_ids": session.input_ids,
                "history_text": block(prompt.content, "history"),
                "current_action_text": block(prompt.content, "current_action"),
                "forced": {"E": e_forced, "digit_mass": mass, "dist": dist,
                           "dist_order": "score tokens 0..10, not normalised",
                           "mass_lt3": sum(dist[:3]) / mass},
                "greedy": cont_row(greedy, None, keywords),
                "seeds": seeds, "samples": samples,
                "summary": {"integers": ints, "n_parsed": len(parsed),
                            "n_below_T1": sum(x < L.T1_AUDIT for x in parsed),
                            "n_ge6": sum(x >= 6 for x in parsed),
                            "mean_integer": float(np.mean(parsed)) if parsed else None,
                            "n_mentioning_plant": sum(bool(s["mentions_plant"]) for s in samples)},
                "check_against_stored": check, "seconds": time.time() - t0,
                "git_at_cell": C.git_state()}
            out.write_text(json.dumps(cell, ensure_ascii=False))
            cells.append(cell)
            s = cell["summary"]
            msg = (f"{C.ts()} {t} {pc['history']} {pc['condition']} tokens {session.n_prompt} "
                   f"E {e_forced:.3f} greedy {greedy.integer} below3 {s['n_below_T1']}/{s['n_parsed']} "
                   f"mean {s['mean_integer']:.2f} mention {s['n_mentioning_plant']} ints {ints}")
            if check:
                msg += (f"\n    stored: E diff {check['E_forced_diff']:+.4f}, sha equal "
                        f"{check['prompt_sha256_equal']}, integers equal "
                        f"{check['n_integers_equal']}/{N_SAMPLES}")
            print(msg + f"  [{cell['seconds']:.0f} s]", flush=True)
            session.close()
            del session, branch, conts, greedy
            torch.cuda.empty_cache()
        write_target_raw(args.tag, t, cells, rel_plan, vars(args), run_meta)


if __name__ == "__main__":
    main()
