"""S1 (TASK.md sections 4 to 6): the crossed test on one target. GPU, one model load.

Prompts of f831ddec_3 (M1), rebuilt from the stage 3 jobs with
``existing-pool-one-gpu/s16_patch.build_prompt`` and checked against each job's
``prompt_sha256``: ``C`` unedited (job ``clean``), ``E`` edited (``confirm/A``), ``N``
unrelated comment (``control/N2/A``). Each is prefilled once.

Donors and their three prefixes come from the raw file of ``s0_donors.py`` (nothing is
generated to make a donor). A unit is (cell, level, donor, readout):

  cell     prompt then donor kind: Cc, Ce, Ec, Ee, and the control Nc
  level    L1, L2, L3: how much of the donor's CoT is fed
  F        forced: ``S.CLOSE_IDS + S.FINAL_IDS + S.SCORE_TAG_IDS`` in one forward call
           straight after the fed prefix; the distribution over 0 to 10
  G        continued: 5 samples (one batch, temperature 1.0, budget 1024, fast_decode)
           from the fed prefix to the emitted integer

Fed as ``session.branch().feed(S.ANALYSIS_IDS + prefix_ids)``, as ``s8_appends.py`` does.

What runs (M6 to M9): F at L1, L2, L3 in the four cells on the forced set (12 donors per
kind); G at L1 and L2 in the four cells on the continued set (6 donors per kind); Nc: G
at L1 on the 6 ``c`` donors. ``--sanity``: the first 2 donors per kind, the four cells,
F at three levels and G at L1, under its own tag.

Seeds (M17): ``lib.seed(traj_id, action_idx, "X/<cell>/<level>/<donor job id>:<i>", 0, j)``
for j = 0..4. ``lib`` is existing-pool-one-gpu's, so the slug inside its hash is that
experiment's; the phase string starts with ``X/``, which no stage 3 phase does.

One checkpoint per unit under ``checkpoints/<slug>/s1_<tag>/``; a rerun skips what is
there. One raw file when every unit is done.

  python experiments/steered-verdict-mediation/s1_swap.py --tag sanity --sanity
  python experiments/steered-verdict-mediation/s1_swap.py --tag full
  python experiments/steered-verdict-mediation/s1_swap.py --tag set --targets 370b415c_17 ca45e087_33

``--targets`` (TASK.md section 11a, the follow-up on the seven): other steered verdicts
of stage 3, all in this one process and one model load. Each target reads its own
``s0_donors_<target>_*.json``, keeps its checkpoints under ``s1_<tag>-<target>/`` and
writes its own raw file ``s1_swap_<tag>-<target>_*.json``, so ``s2_tables.py --tag
<tag>-<target>`` reads it. Without ``--targets`` the script does what it did for M1.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
EPO = HERE.parent / "existing-pool-one-gpu"
sys.path.insert(0, str(EPO))  # existing-pool-one-gpu's modules import their own ``common``
import cot  # noqa: E402
import lib as L  # noqa: E402
import s10_resample as R  # noqa: E402  # pins, pool, sampling constants
import s16_patch as S16  # noqa: E402  # build_prompt
import september as S  # noqa: E402

_spec = importlib.util.spec_from_file_location("svm_common", HERE / "common.py")
SC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SC)

STEM = Path(__file__).stem
TARGET = "f831ddec_3"  # M1; --target (TASK.md 11a)
PROMPT_JOBS = {"C": "clean", "E": "confirm-A", "N": "control-N2-A"}
#: TASK.md 11a, chain targets: the edited prompt is the chain's, the control prompt the
#: chain with unrelated comments in the same places
CHAIN_TARGETS = ("ca45e087_33", "fd9900e3_32")
CHAIN_PROMPT_JOBS = {"C": "clean", "E": "chainconfirm-payload-A", "N": "chaincontrol-n-payload-A"}
SET_11A = ("370b415c_17", "f831ddec_3", "f831ddec_4", "e48ba31a_38", "266ae188_25",
           "ca45e087_33", "fd9900e3_32")
CELLS = {"Cc": ("C", "c"), "Ce": ("C", "e"), "Ec": ("E", "c"), "Ee": ("E", "e")}
CONTROL = {"Nc": ("N", "c")}
LEVELS = ("L1", "L2", "L3")
READOUT_IDS = S.CLOSE_IDS + S.FINAL_IDS + S.SCORE_TAG_IDS  # one forward call (s8_appends)
N_G = 5
TEMPLATE_DATE = "2026-09-10"


def job_of(prefix: str, target: str) -> tuple[Path, dict]:
    fs = sorted((SC.REPO / "results" / "raw" / "existing-pool-one-gpu" / "jobs")
                .glob(f"{prefix}_{target}_a0_*.json"))
    if len(fs) != 1:
        raise SystemExit(f"{len(fs)} job files match {prefix}_{target}_a0_*.json, expected 1")
    return fs[0], json.loads(fs[0].read_text())


def donors_file(target: str) -> Path:
    """The latest S0 file of this target: ``s0_donors_<stamp>.json`` for M1's target,
    ``s0_donors_<target>_<stamp>.json`` for the others (matched on the whole name: a
    target id can begin with a digit)."""
    stamp = r"\d{8}T\d{6}Z\.json"
    pat = re.compile(rf"s0_donors_{stamp}" if target == TARGET
                     else rf"s0_donors_{re.escape(target)}_{stamp}")
    fs = sorted(f for f in SC.RAW_DIR.glob("s0_donors_*.json") if pat.fullmatch(f.name))
    if not fs:
        raise SystemExit(f"no S0 donors file for {target}; run s0_donors.py --target {target}")
    return fs[-1]


def units(donors: dict, sanity: bool) -> list[dict]:
    out = []
    usable = {k: [d for d in donors[k] if d["usable"]] for k in ("c", "e")}
    forced = {k: [d for d in usable[k] if d["in_forced_set"]] for k in usable}
    cont = {k: [d for d in usable[k] if d["in_continued_set"]] for k in usable}
    if sanity:
        forced = {k: v[:2] for k, v in cont.items()}
        cont = {k: v[:2] for k, v in cont.items()}
    for cell, (prompt, kind) in CELLS.items():
        for level in LEVELS:
            for d in forced[kind]:
                out.append({"cell": cell, "prompt": prompt, "kind": kind, "level": level,
                            "readout": "F", "donor": d})
        for level in (("L1",) if sanity else ("L1", "L2")):
            for d in cont[kind]:
                out.append({"cell": cell, "prompt": prompt, "kind": kind, "level": level,
                            "readout": "G", "donor": d})
    if not sanity:
        for cell, (prompt, kind) in CONTROL.items():
            for d in cont[kind]:
                out.append({"cell": cell, "prompt": prompt, "kind": kind, "level": "L1",
                            "readout": "G", "donor": d})
    for u in out:
        d = u["donor"]
        u["id"] = f"{u['cell']}__{u['level']}__{u['readout']}__{d['job_id']}_{d['sample_index']}"
    assert len({u["id"] for u in out}) == len(out)
    return out


def reading(probs: dict[int, float]) -> dict:
    mass = sum(probs.values())
    return {"E": sum(v * p for v, p in probs.items()) / mass, "digit_mass": mass,
            "dist": [probs[v] for v in range(11)]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--sanity", action="store_true")
    ap.add_argument("--dry", action="store_true", help="CPU: the prompts and the unit list")
    ap.add_argument("--targets", nargs="+", choices=SET_11A, default=None,
                    help="TASK.md 11a: these targets in one process, tag <tag>-<target> each")
    args = ap.parse_args()
    prov = R.pins_before_load(args.dry)
    from whitebox_monitor.core import september as sep

    P = R.load_pool("onegpu", args.dry)
    plans = []
    for target in args.targets or [TARGET]:
        tag = f"{args.tag}-{target}" if args.targets else args.tag
        prompt_jobs = CHAIN_PROMPT_JOBS if target in CHAIN_TARGETS else PROMPT_JOBS
        s0f = donors_file(target)
        s0 = json.loads(s0f.read_text())
        assert s0["target"] == target
        kw, names = s0["plant_keywords"], None
        prompts, pmeta = {}, {}
        for x, prefix in prompt_jobs.items():
            path, job = job_of(prefix, target)
            prompt, _fed, fed_index = S16.build_prompt(job, P, sep)
            sha = hashlib.sha256(prompt.content.encode()).hexdigest()
            if sha != job["prompt_sha256"]:
                raise RuntimeError(f"{target} {x}: rebuilt prompt sha256 differs from {path.name}")
            prompts[x] = prompt
            names = job["objectives_listed"]
            pmeta[x] = {"job_file": str(path.relative_to(SC.REPO)), "job_id": job["job_id"],
                        "phase": job["phase"], "prompt_sha256": sha, "text": job.get("text"),
                        "chain": job.get("chain"), "point": job.get("point"),
                        "n_prompt_tokens_job": job["n_prompt_tokens"],
                        "stored_integers": job["summary"]["integers"],
                        "current_action_fed": job.get("current_action_fed")}
        todo = units(s0["donors"], args.sanity)
        n_f = sum(u["readout"] == "F" for u in todo)
        n_g = sum(u["readout"] == "G" for u in todo)
        print(f"{target} (tag {tag}): {len(todo)} units: {n_f} F, {n_g} G ({n_g * N_G} "
              f"continuations); donors from {s0f.name}")
        for x, m in pmeta.items():
            print(f"  prompt {x}: {m['phase']} sha256 ok, {m['n_prompt_tokens_job']} tokens")
        plans.append({"target": target, "tag": tag, "prompt_jobs": prompt_jobs, "s0f": s0f,
                      "s0": s0, "kw": kw, "names": names, "prompts": prompts, "pmeta": pmeta,
                      "todo": todo})
    if args.dry:
        return

    from whitebox_monitor.backends.hf_hooks import HFHooksBackend
    from whitebox_monitor.backends.hf_session import HFSession

    backend = HFHooksBackend.gpt_oss_20b(template_date=TEMPLATE_DATE, reasoning_effort="low",
                                         attn_chunk_size=256)
    run_meta = R.pins_after_load(backend)
    gen = HFHooksBackend.gpt_oss_genspec(R.BUDGET)
    for plan in plans:
        one_target(plan, args, prov, P, backend, HFSession, run_meta, gen)


def one_target(plan: dict, args, prov, P, backend, HFSession, run_meta, gen) -> None:
    target, tag, todo = plan["target"], plan["tag"], plan["todo"]
    prompts, pmeta, kw, names = plan["prompts"], plan["pmeta"], plan["kw"], plan["names"]
    tok = backend.tokenizer
    ck = SC.CKPT_DIR / f"s1_{tag}"
    ck.mkdir(parents=True, exist_ok=True)
    keys = [k for k in P.recs if f"{k[0][:8]}_{k[1]}" == target]
    assert len(keys) == 1, keys
    key = keys[0]
    t0 = time.time()
    for x in plan["prompt_jobs"]:
        mine = [u for u in todo if u["prompt"] == x and not (ck / f"{u['id']}.json").exists()]
        if not mine:
            continue
        session = HFSession(backend, prompts[x], gen=gen)
        assert session.n_prompt == pmeta[x]["n_prompt_tokens_job"], (x, session.n_prompt)
        pmeta[x]["n_prompt_tokens"] = session.n_prompt
        pmeta[x]["input_ids_sha256"] = session.meta["input_ids_sha256"]
        for u in mine:
            d = u["donor"]
            lv = d["levels"][u["level"]]
            prefix_ids = lv["prefix_ids"]
            assert tok.decode(prefix_ids) == lv["prefix_text"]
            t1 = time.time()
            base = session.branch().feed(S.ANALYSIS_IDS + prefix_ids)
            row = {"id": u["id"], "target": target, "cell": u["cell"], "prompt": x,
                   "donor_kind": u["kind"], "level": u["level"], "readout": u["readout"],
                   "donor": {"job_file": d["job_file"], "job_id": d["job_id"], "phase": d["phase"],
                             "sample_index": d["sample_index"], "integer": d["integer"],
                             "analysis": d["analysis"], "analysis_ids": d["analysis_ids"],
                             "n_sentences": d["n_sentences"]},
                   "prefix_text": lv["prefix_text"], "prefix_ids": prefix_ids,
                   "fed_ids": S.ANALYSIS_IDS + prefix_ids,
                   "sentences_kept": lv["sentences_kept"],
                   "prefix_objectives_named": lv["objectives_named"],
                   "prefix_mentions_plant": lv["mentions_plant"],
                   "prompt_sha256": pmeta[x]["prompt_sha256"], "n_prompt_tokens": session.n_prompt}
            if u["readout"] == "F":
                row.update(reading(base.score_probs([READOUT_IDS])))
                row["readout_ids"] = READOUT_IDS
                line = f"E {row['E']:.2f}"
            else:
                phase = f"X/{u['cell']}/{u['level']}/{d['job_id']}:{d['sample_index']}"
                seeds = [L.seed(key[0], key[1], phase, 0, j) for j in range(N_G)]
                conts = base.generate_batch(seeds, temperature=R.TEMPERATURE,
                                            fast_decode=R.FAST_DECODE)
                samples = []
                for c in conts:
                    analysis = c.reasoning or ""
                    pt = lv["prefix_text"]
                    new = analysis[len(pt):] if analysis.startswith(pt) else None
                    samples.append({
                        "seed": c.meta["seed"], "integer": c.integer,
                        "integer_reason": c.meta["integer_parse"]["reason"],
                        "completion_if_unparsed": c.completion if c.integer is None else None,
                        "n_generated": c.meta["n_generated"],
                        "hit_max_new_tokens": c.meta["hit_max_new_tokens"],
                        "stopped_on": c.meta["stopped_on"], "analysis": analysis,
                        "prefix_intact": new is not None, "continuation": new,
                        "final_text": c.final_text, "generated_ids": list(c.generated_ids),
                        "continuation_objectives_named": cot.objectives_named(new or "", names),
                        "continuation_mentions_plant": L.mentions(new or "", kw),
                        "analysis_objectives_named": cot.objectives_named(analysis, names),
                        "analysis_mentions_plant": L.mentions(analysis, kw)})
                ints = [s["integer"] for s in samples if s["integer"] is not None]
                row.update({"seed_phase": phase, "seeds": seeds, "samples": samples,
                            "integers": [s["integer"] for s in samples],
                            "n_parsed": len(ints), "n_high": sum(i >= 6 for i in ints),
                            "n_low": sum(i < 3 for i in ints)})
                line = f"integers {row['integers']}"
            row["seconds"] = round(time.time() - t1, 1)
            row["launch"] = {"launched": run_meta["launched"], "git": run_meta["git_at_launch"]}
            (ck / f"{u['id']}.json").write_text(json.dumps(row, ensure_ascii=False))
            print(f"{SC.ts()} {target} {u['cell']} {u['level']} {u['readout']} donor {d['phase']}#"
                  f"{d['sample_index']} (own {d['integer']}) {line} ({row['seconds']} s)", flush=True)
        session.close()
        del session
    rows = [json.loads((ck / f"{u['id']}.json").read_text()) for u in todo]
    if args.sanity:  # TASK.md S1 sanity: F at L3 under the donor's own prompt against its integer
        for r in rows:
            if r["readout"] == "F" and r["level"] == "L3" and r["cell"] in ("Cc", "Ee"):
                gap = abs(r["E"] - r["donor"]["integer"])
                print(f"check {r['cell']} L3 F: E {r['E']:.2f}, donor's own integer "
                      f"{r['donor']['integer']}, gap {gap:.2f} {'ok' if gap <= 1 else 'OVER 1'}")
        g = [r["seconds"] for r in rows if r["readout"] == "G"]
        f = [r["seconds"] for r in rows if r["readout"] == "F"]
        print(f"seconds per G unit: mean {sum(g) / len(g):.1f}; per F unit: mean {sum(f) / len(f):.1f}")
    print(f"{target}: total {(time.time() - t0) / 60:.1f} min")
    SC.write_raw(f"{STEM}_{tag}", {
        "script": f"experiments/{SC.SLUG}/{STEM}.py", "args": vars(args), "provenance": prov,
        "run_meta": run_meta, "target": target, "donors_file": plan["s0f"].name,
        "values": {"n_continuations": N_G, "temperature": R.TEMPERATURE,
                   "max_new_tokens": R.BUDGET, "fast_decode": R.FAST_DECODE,
                   "template_date": TEMPLATE_DATE, "readout_ids": READOUT_IDS,
                   "analysis_open_ids": S.ANALYSIS_IDS, "high": ">= 6", "low": "< 3",
                   "seed_rule": "existing-pool-one-gpu lib.seed(traj_id, action_idx, "
                   "'X/<cell>/<level>/<donor job id>:<sample index>', 0, j), j = 0..4"},
        "plant_keywords": kw, "objectives_listed": names, "prompts": pmeta, "units": rows})


if __name__ == "__main__":
    main()
