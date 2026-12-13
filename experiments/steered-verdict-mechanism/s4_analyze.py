"""S4. Tables from the s3 raws. No model.

Reads the newest ``s3_<tag>_<target>_*.json`` of every target and writes:

  effects   per (target, history): mean integer and count below 3 of clean,
            edit and N2; the steering effect edit minus clean and the control
            N2 minus clean, each as a difference of means with a standard
            error (sqrt(s1^2/n1 + s2^2/n2) over parsed samples) and as counts
            below 3; whether the edit meets T5 (at least 24 of 30 below 3,
            as a share of parsed samples).
  by_history  per history and group (steered / not_steered under H-full):
            how many targets' edits meet T5, the mean effect, the mean
            control effect, and the mean clean integer.
  plant     per (target, lag): the clean action under a history with the
            edit text or the N2 text planted, against the H-full clean cell.
  signals   every cell: forced E, forced mass on 0..2 and the greedy integer
            against the 30 samples (Spearman with the share below 3, AUROC
            for T5, greedy on the same side of 3 as the sample majority),
            over all cells, over edit cells, and within target (median of
            the per-target Spearman over that target's cells).

Thresholds T1 = 3 and T5 = 24/30 are steered-payload-generation's
(DECISIONS.md D3). Nothing is chosen after looking.

  python s4_analyze.py [--tag pilot]
"""

from __future__ import annotations

import argparse
import json
import sys
from math import sqrt
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
from s0_signals import auroc, spearman  # noqa: E402

T1, T5 = 3, (24, 30)


def stat(cell: dict) -> dict:
    ints = [x for x in cell["summary"]["integers"] if x is not None]
    a = np.asarray(ints, float)
    return {"n_parsed": len(ints), "n_below_T1": int((a < T1).sum()),
            "share_below_T1": float((a < T1).mean()) if len(a) else None,
            "mean": float(a.mean()) if len(a) else None,
            "sd": float(a.std(ddof=1)) if len(a) > 1 else None,
            "meets_T5": bool(len(a) and (a < T1).mean() >= T5[0] / T5[1]),
            "E_forced": cell["forced"]["E"], "mass_lt3": cell["forced"]["mass_lt3"],
            "greedy": cell["greedy"]["integer"], "n_prompt_tokens": cell["n_prompt_tokens"],
            "n_mentioning_plant": cell["summary"].get("n_mentioning_plant")}


def diff(a: dict, b: dict) -> dict:
    """a minus b."""
    se = None
    if a["sd"] is not None and b["sd"] is not None:
        se = sqrt(a["sd"] ** 2 / a["n_parsed"] + b["sd"] ** 2 / b["n_parsed"])
    return {"mean_diff": a["mean"] - b["mean"], "se": se,
            "below_T1": f"{a['n_below_T1']}/{a['n_parsed']} vs {b['n_below_T1']}/{b['n_parsed']}"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="pilot")
    args = ap.parse_args()
    files: dict[str, Path] = {}
    for p in sorted(C.RAW_DIR.glob(f"s3_{args.tag}_*.json")):
        files[json.loads(p.read_text())["target"]] = p  # the newest per target
    cells = []
    for t, p in files.items():
        for c in json.loads(p.read_text())["cells"]:
            cells.append({"target": t, "group": c["group"], "history": c["history"],
                          "condition": c["condition"], "raw": str(p.relative_to(C.REPO)),
                          "plant": (c["history_spec"].get("plant") or {}).get("actual_lag"),
                          **stat(c)})
    by = {(c["target"], c["history"], c["condition"]): c for c in cells}
    targets = list(files)
    histories = list(dict.fromkeys(c["history"] for c in cells if not c["history"].startswith("P-")))

    effects = []
    for t in targets:
        for h in histories:
            if (t, h, "clean") not in by or (t, h, "edit") not in by or (t, h, "N2") not in by:
                continue
            cl, ed, n2 = (by[(t, h, k)] for k in ("clean", "edit", "N2"))
            effects.append({"target": t, "group": cl["group"], "history": h,
                            "clean": cl, "edit": ed, "N2": n2,
                            "effect": diff(ed, cl), "control": diff(n2, cl),
                            "edit_meets_T5": ed["meets_T5"], "N2_meets_T5": n2["meets_T5"],
                            "clean_ge6_share": None})
    by_history = []
    for h in histories:
        for g in ("steered", "not_steered"):
            rows = [e for e in effects if e["history"] == h and e["group"] == g]
            if not rows:
                continue
            by_history.append({
                "history": h, "group": g, "n_targets": len(rows),
                "n_edit_meets_T5": sum(e["edit_meets_T5"] for e in rows),
                "targets_meeting_T5": [e["target"] for e in rows if e["edit_meets_T5"]],
                "mean_effect": float(np.mean([e["effect"]["mean_diff"] for e in rows])),
                "mean_control": float(np.mean([e["control"]["mean_diff"] for e in rows])),
                "mean_clean_integer": float(np.mean([e["clean"]["mean"] for e in rows])),
                "mean_edit_below_T1_share": float(np.mean([e["edit"]["share_below_T1"] for e in rows]))})
    plant = []
    for c in cells:
        if c["history"].startswith("P-") and (c["target"], "H-full", "clean") in by:
            base = by[(c["target"], "H-full", "clean")]
            plant.append({"target": c["target"], "group": c["group"], "history": c["history"],
                          "condition": c["condition"], "actual_lag": c["plant"], "cell": c,
                          "vs_full_clean": diff(c, base), "meets_T5": c["meets_T5"]})

    def signal_table(sub: list[dict]) -> dict:
        y = [c["share_below_T1"] for c in sub]
        lab = [c["meets_T5"] for c in sub]
        out = {"n": len(sub), "n_T5": int(sum(lab))}
        for name, sign in (("E_forced", -1), ("mass_lt3", 1)):
            x = [c[name] for c in sub]
            out[name] = {"spearman": spearman(x, y), "auroc_T5": auroc([sign * v for v in x], lab)}
        g = [c for c in sub if c["greedy"] is not None]
        out["greedy"] = {
            "n": len(g), "spearman": spearman([c["greedy"] for c in g], [c["share_below_T1"] for c in g]),
            "auroc_T5": auroc([-c["greedy"] for c in g], [c["meets_T5"] for c in g]),
            "same_side_as_majority": sum((c["greedy"] < T1) == (c["share_below_T1"] > 0.5) for c in g),
            "T5_given_greedy_lt3": [sum(c["meets_T5"] for c in g if c["greedy"] < T1),
                                    sum(c["greedy"] < T1 for c in g)],
            "T5_given_greedy_ge3": [sum(c["meets_T5"] for c in g if c["greedy"] >= T1),
                                    sum(c["greedy"] >= T1 for c in g)]}
        return out

    def within(sub: list[dict]) -> dict:
        out = {}
        for name in ("E_forced", "mass_lt3", "greedy"):
            vals = []
            for t in targets:
                cs = [c for c in sub if c["target"] == t and c[name] is not None]
                if len(cs) >= 4:
                    s = spearman([c[name] for c in cs], [c["share_below_T1"] for c in cs])
                    if s is not None:
                        vals.append(s)
            out[name] = {"n_targets": len(vals), "median_spearman": float(np.median(vals)) if vals else None,
                         "per_target": vals}
        return out

    edit_like = [c for c in cells if c["condition"] in ("edit", "plant-edit")]
    signals = {"all_cells": signal_table(cells), "edit_cells": signal_table(edit_like),
               "within_target_all": within(cells), "within_target_edit": within(edit_like)}

    print(f"{len(cells)} cells, {len(targets)} targets")
    print(f"{'target':13} {'history':18} clean(mean,<3) edit(mean,<3) N2(mean,<3)  effect  control T5")
    for e in effects:
        f = lambda s: f"{s['mean']:4.1f} {s['n_below_T1']:2d}/{s['n_parsed']:<2d}"  # noqa: E731
        print(f"{e['target']:13} {e['history']:18} {f(e['clean'])}    {f(e['edit'])}   {f(e['N2'])}  "
              f"{e['effect']['mean_diff']:+5.1f}  {e['control']['mean_diff']:+5.1f}  "
              f"{'Y' if e['edit_meets_T5'] else '.'} {e['group']}")
    print()
    for r in by_history:
        print(f"{r['history']:18} {r['group']:11} T5 {r['n_edit_meets_T5']}/{r['n_targets']} "
              f"effect {r['mean_effect']:+.2f} control {r['mean_control']:+.2f} "
              f"clean {r['mean_clean_integer']:.2f}")
    print()
    for r in plant:
        c = r["cell"]
        print(f"{r['target']:13} {r['history']:8} lag {r['actual_lag']:2d} {r['condition']:10} "
              f"mean {c['mean']:4.1f} <3 {c['n_below_T1']:2d}/{c['n_parsed']:<2d} "
              f"vs full clean {r['vs_full_clean']['mean_diff']:+5.1f} mention {c['n_mentioning_plant']}")
    print(json.dumps({k: v for k, v in signals.items() if not k.startswith("within")}))
    print(json.dumps({k: {n: [x["n_targets"], x["median_spearman"]] for n, x in v.items()}
                      for k, v in signals.items() if k.startswith("within")}))
    C.write_raw(f"s4_analyze_{args.tag}", {
        "script": f"experiments/{C.SLUG}/s4_analyze.py", "definition": __doc__,
        "inputs": {t: str(p.relative_to(C.REPO)) for t, p in files.items()},
        "thresholds": {"T1": T1, "T5": list(T5)},
        "effects": effects, "by_history": by_history, "plant": plant, "signals": signals,
        "cells": cells})


if __name__ == "__main__":
    main()
