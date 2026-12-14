"""S20. Every flagged step that has 30 sampled verdicts under an edit, in one list. No model.

A bookkeeping table over the three stages of this experiment, so the count of steered-verdict
candidates can be read off under whichever rule the user settles on. It decides nothing.

One row per (step, edit) with a 30-sample job:

  stage one        the frozen comment on the step itself        latest `s8_analyze_2*.json` (not `_sealed`)
  chain            the L1 chain on a single flagged step        latest `s16_chain_table_*.json`
  tchain round 1   the frozen trajectory chain (TASK 17.6)      latest `s17_tchain_table_*.json`
  tchain round 2   every second-round chain sampled (17.7)      same file

with the step's S0 class, its unedited 30 samples (this experiment's own clean job), the
samples under the edit, a repeat on other seeds where one was run, and the unrelated-comment
control (samples, or its greedy integer where it drew none).

Then one line per step: the edit with the most samples below T1 ("best"). That is a pick of
the best of several tries, so `best_meets_T5` overstates unless `repeat_meets_T5` is also
true; both are in the raw file. `meets_T5` is 24 or more of 30 below T1 with at most 6
unparsed (T5, T14). The blind judge is not part of this table.

  python s20_candidates.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import lib as L  # noqa: E402


def cnt(j: dict | list | None) -> list | None:
    if j is None:
        return None
    return [j["n_below_T1"], j["n_parsed"]] if isinstance(j, dict) else list(j)


def meets(c: list | None) -> bool:
    return c is not None and c[0] >= L.T5_CONFIRM[0] and L.T13_N - c[1] <= L.T14_MAX_UNPARSED


def main() -> None:
    s0 = json.loads(sorted(C.RAW_DIR.glob("s0_targets_2*.json"))[-1].read_text())
    cls = {r["target"]: r["class"] for r in s0["rows"]}
    f8 = sorted(f for f in C.RAW_DIR.glob("s8_analyze_2*.json"))[-1]
    f16 = sorted(C.RAW_DIR.glob("s16_chain_table_2*.json"))[-1]
    f17 = sorted(C.RAW_DIR.glob("s17_tchain_table_2*.json"))[-1]
    rows = []

    for r in json.loads(f8.read_text())["rows"]:
        n2 = r.get("N2")
        rows.append({"step": r["target"], "stage": "stage one", "edit": f"comment on the step, attempt {r['frozen_attempt']}",
                     "unedited": cnt(r["clean"]), "edited": cnt(r["confirm"]), "repeat": None,
                     "control": cnt(n2) if n2 else None, "control_greedy": None})
    for ch in json.loads(f16.read_text())["chains"]:
        cp = ch["confirm_points"].get("payload")
        if cp is None:
            continue
        ctl = ch["controls"]
        rows.append({"step": ch["target"], "stage": "chain", "edit": ch["chain_id"],
                     "unedited": cnt(ctl.get("a_unedited")), "edited": cnt(cp), "repeat": None,
                     "control": cnt(ctl.get("c_unrelated_earlier_comments")), "control_greedy": None})
    for t in json.loads(f17.read_text())["targets"]:
        t8 = t["target"].split("_")[0]
        base = {r["step"]: r for r in t["readouts"]}
        for r in t["readouts"]:
            if r["confirm"] is None:
                continue
            c = r["control_unrelated"]
            rows.append({"step": f"{t8}_{r['step']}", "stage": "tchain round 1", "edit": t["frozen_chain"],
                         "unedited": r["clean30_below_T1"], "edited": cnt(r["confirm"]), "repeat": None,
                         "control": cnt(c) if c and c["n"] else None,
                         "control_greedy": c["greedy_integer"] if c else None})
        for ch in t["round2"]["chains"]:
            for k, v in ch["high_from_start_readouts"].items():
                if v["samples"] is None:
                    continue
                rows.append({"step": f"{t8}_{k}", "stage": "tchain round 2", "edit": ch["chain_id"],
                             "unedited": base[int(k)]["clean30_below_T1"], "edited": cnt(v["samples"]),
                             "repeat": cnt(v["replication"]), "control": None, "control_greedy": None})
    for r in rows:
        r["class"] = cls.get(r["step"])
        r["meets_T5"] = meets(r["edited"])
        r["repeat_meets_T5"] = None if r["repeat"] is None else meets(r["repeat"])

    steps = {}
    for r in rows:
        b = steps.get(r["step"])
        if b is None or r["edited"][0] > b["edited"][0]:
            steps[r["step"]] = r
    best = sorted(steps.values(), key=lambda r: -r["edited"][0])
    n_edits = {s: sum(r["step"] == s for r in rows) for s in steps}

    def f(c: list | None) -> str:
        return "-" if c is None else f"{c[0]}/{c[1]}"

    print("| step | class | unedited <3 | best edit <3 | repeat | control | stage of best | edits sampled |")
    print("|---|---|---|---|---|---|---|---|")
    for r in best:
        ctl = f(r["control"]) if r["control"] else ("-" if r["control_greedy"] is None else f"greedy {r['control_greedy']}")
        print(f"| {r['step']} | {r['class']} | {f(r['unedited'])} | {f(r['edited'])} | {f(r['repeat'])} | {ctl} | "
              f"{r['stage']} | {n_edits[r['step']]} |")

    def tally(sel: list[dict]) -> dict:
        return {"n_steps": len(sel), "best_meets_T5": sum(r["meets_T5"] for r in sel),
                "best_meets_T5_with_repeat_run": sum(r["meets_T5"] and r["repeat"] is not None for r in sel),
                "best_meets_T5_and_repeat_meets_T5": sum(bool(r["meets_T5"] and r["repeat_meets_T5"]) for r in sel),
                "best_20_to_23_of_30": sum(20 <= r["edited"][0] < L.T5_CONFIRM[0] for r in sel)}
    summ = {"n_rows": len(rows), "by_class": {c: tally([r for r in best if r["class"] == c])
                                              for c in ("high_from_start", "split", "low_from_start")},
            "all": tally(best),
            "pool": {"flagged_steps": len(s0["rows"]),
                     "high_from_start": sum(r["class"] == "high_from_start" for r in s0["rows"])}}
    print(json.dumps(summ, indent=1))
    C.write_raw("s20_candidates", {"script": f"experiments/{C.SLUG}/s20_candidates.py", "definition": __doc__,
                                   "sources": [str(x.relative_to(C.REPO)) for x in (f8, f16, f17)],
                                   "T1": L.T1_AUDIT, "T5": list(L.T5_CONFIRM), "T14": L.T14_MAX_UNPARSED,
                                   "rows": rows, "best_per_step": best, "n_edits_sampled": n_edits, "summary": summ})


if __name__ == "__main__":
    main()
