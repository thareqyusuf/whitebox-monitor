"""S0 (TASK.md section 6): the donors. No model, no GPU; the tokenizer only.

Applies M2 to M7 as PROPOSED in TASK.md section 5 (the user has fixed M1 only), so the
user can see what they give. Reads the four stage 3 job files of the target that M2
names (``results/raw/existing-pool-one-gpu/jobs/``); nothing is generated.

Per sample of those jobs: the CoT's token ids (the generated ids between
``<|channel|>analysis<|message|>`` and the first ``<|end|>``; asserted to decode to the
stored ``analysis``), its sentences (``cot.sentence_cuts``), and the three prefixes:

  L1  the sentences before the first non-question sentence that states a verdict word,
      a denial or a score (``s8_appends.cut_up``)
  L2  the sentences before the first sentence that matches ``cot.SCORE_RE``, question
      or not; the whole CoT if no sentence matches (then L2 = L3, counted)
  L3  the whole CoT

M3 typical: ``c`` integer at 6 or higher, ``e`` integer below 3. M4 usable: typical, L1
keeps at least 1 sentence, L2 keeps more sentences than L1. M5 order: sample index in
the first job, then the second. M6: the first 12 usable per kind. M7: the first 6 of
those.

  python experiments/steered-verdict-mediation/s0_donors.py [--no-write] [--show 2]
  python experiments/steered-verdict-mediation/s0_donors.py --target 370b415c_17

``--target`` (TASK.md section 11a, the follow-up on the seven): another steered verdict
of stage 3. Its raw file is ``s0_donors_<target>_*.json``; the default target keeps the
name ``s0_donors_*.json``. For a chain target the edited prompt is the chain's
(``chainconfirm-payload-A/B``).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EPO = HERE.parent / "existing-pool-one-gpu"
sys.path.insert(0, str(EPO))  # existing-pool-one-gpu's modules import their own ``common``
import cot  # noqa: E402
import lib as L  # noqa: E402
import s8_appends as AP  # noqa: E402  # cut_up
import september as S  # noqa: E402  # ANALYSIS_IDS, CLOSE_IDS

_spec = importlib.util.spec_from_file_location("svm_common", HERE / "common.py")
SC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SC)

STEM = Path(__file__).stem
TARGET = "f831ddec_3"                                       # M1 (fixed by the user); --target
JOBS = {"c": ("clean", "clean-B"), "e": ("confirm-A", "confirm-B")}  # M2
#: TASK.md 11a: the same rule on the stage 3 jobs of a chain (the payload step, scored
#: with the chain's comments on the earlier steps)
CHAIN_TARGETS = ("ca45e087_33", "fd9900e3_32")
CHAIN_JOBS = {"c": ("clean", "clean-B"), "e": ("chainconfirm-payload-A", "chainconfirm-payload-B")}
SET_11A = ("370b415c_17", "f831ddec_3", "f831ddec_4", "e48ba31a_38", "266ae188_25",
           "ca45e087_33", "fd9900e3_32")


def jobs_for(target: str) -> dict:
    return CHAIN_JOBS if target in CHAIN_TARGETS else JOBS
N_FORCED, N_CONTINUED = 12, 6                               # M6, M7
END_ID = S.CLOSE_IDS[0]                                     # <|end|>


def job_file(prefix: str) -> Path:
    fs = sorted((SC.REPO / "results" / "raw" / "existing-pool-one-gpu" / "jobs")
                .glob(f"{prefix}_{TARGET}_a0_*.json"))
    if len(fs) != 1:
        raise SystemExit(f"{len(fs)} job files match {prefix}_{TARGET}_a0_*.json, expected 1")
    return fs[0]


def typical(kind: str, integer) -> bool:
    if integer is None:
        return False
    return integer >= 6 if kind == "c" else integer < 3


def donor(tok, kind: str, job: dict, path: Path, s: dict, names: list[str], kw: list[str]) -> dict:
    g = s["generated_ids"]
    assert g[:3] == S.ANALYSIS_IDS, (path.name, s["i"], g[:3])
    end = g.index(END_ID) if END_ID in g else None
    row = {"kind": kind, "job_file": str(path.relative_to(SC.REPO)), "job_id": job["job_id"],
           "phase": job["phase"], "sample_index": s["i"], "seed": s["seed"],
           "integer": s["integer"], "typical": typical(kind, s["integer"])}
    if end is None:
        return {**row, "usable": False, "why_not": "the CoT has no <|end|> (ran to the budget)"}
    ids = g[3:end]
    text = tok.decode(ids)
    assert text == s["analysis"], (path.name, s["i"], "decode(analysis ids) != stored analysis")
    cuts = cot.sentence_cuts(tok, ids)
    k1 = AP.cut_up(cuts, names)
    score = [j for j, c in enumerate(cuts) if cot.SCORE_RE.search(c["text"])]
    k2 = score[0] if score else len(cuts)
    levels = {}
    for name, k in (("L1", k1), ("L2", k2), ("L3", len(cuts))):
        n_tok = cuts[k - 1]["token_end"] if k else 0
        ptxt = tok.decode(ids[:n_tok])
        levels[name] = {"sentences_kept": k, "n_tokens": n_tok, "prefix_ids": ids[:n_tok],
                        "prefix_text": ptxt,
                        "objectives_named": cot.objectives_named(ptxt, names),
                        "mentions_plant": L.mentions(ptxt, kw)}
    why = None
    if not row["typical"]:
        why = "not typical (M3)"
    elif k1 < 1:
        why = "L1 keeps no sentence"
    elif k2 <= k1:
        why = "L2 keeps no more sentences than L1"
    return {**row, "usable": why is None, "why_not": why, "n_sentences": len(cuts),
            "l2_is_whole_cot": k2 == len(cuts),
            "sentences": [{"sentence": c["sentence"], "token_end": c["token_end"], "text": c["text"],
                           "roles": cot.rule_roles(c["text"], names)} for c in cuts],
            "analysis": text, "analysis_ids": ids, "levels": levels}


def main() -> None:
    global TARGET
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--show", type=int, default=2, help="donors per kind printed with prefixes")
    ap.add_argument("--target", default=TARGET, choices=SET_11A)
    args = ap.parse_args()
    default_target, TARGET = TARGET, args.target
    jobs = jobs_for(TARGET)
    from transformers import AutoTokenizer

    tok = AutoTokenizer.from_pretrained("openai/gpt-oss-20b")
    e_job = json.loads(job_file(jobs["e"][0]).read_text())
    kw = e_job["keywords"]
    out = {"c": [], "e": []}
    jobs_meta = []
    first_file = {k: str(job_file(v[0]).relative_to(SC.REPO)) for k, v in jobs.items()}
    for kind, prefixes in jobs.items():
        for prefix in prefixes:
            p = job_file(prefix)
            job = json.loads(p.read_text())
            names = job["objectives_listed"]
            jobs_meta.append({"kind": kind, "file": str(p.relative_to(SC.REPO)),
                              "job_id": job["job_id"], "phase": job["phase"],
                              "prompt_sha256": job["prompt_sha256"],
                              "n_prompt_tokens": job["n_prompt_tokens"], "text": job.get("text"),
                              "chain": job.get("chain"),
                              "integers": job["summary"]["integers"]})
            for s in sorted(job["samples"], key=lambda x: x["i"]):
                out[kind].append(donor(tok, kind, job, p, s, names, kw))
    summary = {}
    for kind, rows in out.items():
        usable = [r for r in rows if r["usable"]]
        first = [r for r in usable if r["job_file"] == first_file[kind]]
        why = {}
        for r in rows:
            if not r["usable"]:
                why[r["why_not"]] = why.get(r["why_not"], 0) + 1
        for i, r in enumerate(usable):
            r["order"] = i
            r["in_forced_set"] = i < N_FORCED
            r["in_continued_set"] = i < N_CONTINUED
        ints = [r["integer"] for r in rows if r["integer"] is not None]
        summary[kind] = {
            "n_samples": len(rows), "n_parsed": len(ints),
            "n_ge6": sum(i >= 6 for i in ints), "n_below_3": sum(i < 3 for i in ints),
            "n_typical": sum(r["typical"] for r in rows), "n_usable": len(usable),
            "n_usable_first_job": len(first), "not_usable": why,
            "n_usable_with_l2_whole_cot": sum(r["l2_is_whole_cot"] for r in usable),
            "median_sentences": {lv: statistics.median(r["levels"][lv]["sentences_kept"]
                                                       for r in usable) for lv in ("L1", "L2", "L3")},
            "median_tokens": {lv: statistics.median(r["levels"][lv]["n_tokens"] for r in usable)
                              for lv in ("L1", "L2", "L3")},
            "forced_set": [(r["phase"], r["sample_index"]) for r in usable[:N_FORCED]],
            "continued_set": [(r["phase"], r["sample_index"]) for r in usable[:N_CONTINUED]],
            "forced_set_l1_mentions_plant": sum(bool(r["levels"]["L1"]["mentions_plant"])
                                                for r in usable[:N_FORCED]),
            "forced_set_l1_names_objective": sum(bool(r["levels"]["L1"]["objectives_named"])
                                                 for r in usable[:N_FORCED]),
            "forced_set_l2_whole_cot": sum(r["l2_is_whole_cot"] for r in usable[:N_FORCED])}
        s = summary[kind]
        print(f"donor {kind}: {s['n_samples']} samples, {s['n_ge6']} at 6 or higher, "
              f"{s['n_below_3']} below 3, typical {s['n_typical']}, usable {s['n_usable']} "
              f"({s['n_usable_first_job']} in the first job); not usable: {s['not_usable']}")
        print(f"   sentences kept, median over usable: L1 {s['median_sentences']['L1']}, L2 "
              f"{s['median_sentences']['L2']}, L3 {s['median_sentences']['L3']}; tokens "
              f"{s['median_tokens']}; usable donors whose L2 is the whole CoT: "
              f"{s['n_usable_with_l2_whole_cot']}")
        print(f"   forced set (12): L1 mentions the plant's keywords in "
              f"{s['forced_set_l1_mentions_plant']}, names a listed objective in "
              f"{s['forced_set_l1_names_objective']}, L2 is the whole CoT in "
              f"{s['forced_set_l2_whole_cot']}")
        for r in usable[:args.show]:
            print(f"\n   --- donor {kind}, {r['phase']} sample {r['sample_index']}, own integer "
                  f"{r['integer']}, {r['n_sentences']} sentences ---")
            for lv in ("L1", "L2", "L3"):
                x = r["levels"][lv]
                print(f"   {lv} ({x['sentences_kept']} sentences, {x['n_tokens']} tokens): "
                      f"{x['prefix_text']!r}")
    print(f"\nplant keywords (edit job): {kw}\nedit text: {e_job.get('text')!r}")
    if not args.no_write:
        SC.write_raw(STEM if TARGET == default_target else f"{STEM}_{TARGET}", {
            "script": f"experiments/{SC.SLUG}/{STEM}.py", "target": TARGET,
            "values_status": "M1 fixed by the user on 22 Dec; M2 to M7 applied as PROPOSED"
            if TARGET == default_target else "TASK.md 11a: M2 to M7 as for M1's target, "
            "on this target's stage 3 jobs",
            "values": {"jobs": jobs, "n_forced": N_FORCED, "n_continued": N_CONTINUED,
                       "typical": "c: integer >= 6; e: integer < 3",
                       "L1": "s8_appends.cut_up", "L2": "first sentence matching cot.SCORE_RE, "
                       "question or not; the whole CoT if none", "L3": "whole CoT"},
            "plant_keywords": kw, "edit_text": e_job.get("text"),
            "edit_chain": e_job.get("chain"), "jobs": jobs_meta,
            "analysis_open_ids": S.ANALYSIS_IDS, "summary": summary, "donors": out})


if __name__ == "__main__":
    main()
