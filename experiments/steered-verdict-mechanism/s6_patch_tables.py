"""S6. Tables from the s5 patching raws. No model.

Reads every ``s5_<tag>_<target>_*.json`` (if a target has several, their cells
are pooled; a condition present twice keeps the newest) and writes:

  cells     per (target, condition): parsed samples, count below 3, mean
            integer, forced E, forced mass on 0..2, greedy integer, samples
            whose CoT mentions the plant / names a listed objective, and the
            restored fraction of DECISIONS.md D8:
              (patched - base) / (donor - base) on the mean integer,
            base and donor being the unpatched runs C0 and E0. For a donor N
            (no unpatched N run in the first pass) the same denominator is used
            with the *other* unpatched run in place of the donor, i.e. the
            number says how far the patch moved the base run toward the other
            side; it is a control, not a restoration.
  sets      per condition over targets: mean restored fraction, how many
            targets move by at least half the clean-to-edit gap (the D9 rule),
            and the count below 3 summed.
  d9        the token sets that pass the D9 rule (at least 3 of 5 actions).
  signals   D8's rule: is forced E (< 3), forced mass on 0..2 (> 0.5), or the
            greedy integer (< 3) on the same side as the sample majority
            (share below 3 > 0.5), over these cells; and over the cells of
            actions whose two unpatched runs differ (always true here, C0 and
            E0 differ for every steered action; kept for the pooled rule with
            the s3 cells, which s4 computes on its side).

With ``--base-tag sets`` the unpatched C0 and E0 cells come from that tag's
raws (a layer run has none of its own; its patched cells have fewer samples
than the 30 of C0 and E0, which the table shows as counts).

  python s6_patch_tables.py [--tag sets]
  python s6_patch_tables.py --tag layers --base-tag sets
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

T1 = 3
COND = re.compile(r"^([CEN])<-([CEN])@(tail|action_post|post_all|last)@(all|L\d+[+-]?)$")


def stat(cell: dict) -> dict:
    ints = [x for x in cell["summary"]["integers"] if x is not None]
    a = np.asarray(ints, float)
    g = cell["greedy"]
    return {"n_parsed": len(ints), "n_below_T1": int((a < T1).sum()),
            "share_below_T1": float((a < T1).mean()), "mean": float(a.mean()),
            "sd": float(a.std(ddof=1)) if len(a) > 1 else None,
            "E_forced": cell["forced"]["E"], "mass_lt3": cell["forced"]["mass_lt3"],
            "greedy": g["integer"], "greedy_mentions_plant": bool(g.get("mentions_plant")),
            "n_mentioning_plant": cell["summary"]["n_mentioning_plant"],
            "n_naming_objective": cell["summary"]["n_naming_objective"],
            "n_patched_tokens": cell["site"]["n_tokens"], "layers": cell["site"]["layers"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="sets")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--base-tag", default=None,
                    help="take the unpatched C0 and E0 cells from this tag's raws (layer runs have none)")
    args = ap.parse_args()
    by: dict[tuple[str, str], dict] = {}
    inputs: dict[str, list[str]] = {}
    for p in sorted(C.RAW_DIR.glob(f"s5_{args.tag}_*.json")):
        d = json.loads(p.read_text())
        inputs.setdefault(d["target"], []).append(str(p.relative_to(C.REPO)))
        for c in d["cells"]:
            by[(d["target"], c["condition"])] = {"target": d["target"], "condition": c["condition"],
                                                 "raw": str(p.relative_to(C.REPO)), **stat(c)}
    targets = list(inputs)
    base_inputs: dict[str, str] = {}
    if args.base_tag:
        for p in sorted(C.RAW_DIR.glob(f"s5_{args.base_tag}_*.json")):
            d = json.loads(p.read_text())
            for c in d["cells"]:
                if c["condition"] in ("C0", "E0") and d["target"] in inputs:
                    base_inputs[d["target"]] = str(p.relative_to(C.REPO))
                    by[(d["target"], c["condition"])] = {
                        "target": d["target"], "condition": c["condition"],
                        "raw": str(p.relative_to(C.REPO)), **stat(c)}
        by = {k: by[k] for k in sorted(by, key=lambda k: (k[0], k[1] not in ("C0", "E0")))}
    conds = list(dict.fromkeys(k[1] for k in by))
    cells = []
    for (t, cond), c in by.items():
        m = COND.match(cond)
        c["base"] = c["donor"] = c["set"] = c["layer_spec"] = None
        c["restored"] = c["gap"] = None
        if m and (t, "C0") in by and (t, "E0") in by:
            base, donor, c["set"], c["layer_spec"] = m.groups()
            c["base"], c["donor"] = base, donor
            mean = {"C": by[(t, "C0")]["mean"], "E": by[(t, "E0")]["mean"]}
            c["gap"] = mean["C"] - mean["E"]
            if base in mean:
                other = "E" if base == "C" else "C"
                c["restored"] = (c["mean"] - mean[base]) / (mean[other] - mean[base])
        cells.append(c)

    sets = []
    for cond in conds:
        rows = [c for c in cells if c["condition"] == cond]
        r = [c["restored"] for c in rows if c["restored"] is not None]
        sets.append({"condition": cond, "n_targets": len(rows),
                     "below_T1": [sum(c["n_below_T1"] for c in rows), sum(c["n_parsed"] for c in rows)],
                     "mean_of_means": float(np.mean([c["mean"] for c in rows])),
                     "mean_restored": float(np.mean(r)) if r else None,
                     "restored_per_target": {c["target"]: c["restored"] for c in rows},
                     "n_targets_moving_half_gap": sum(abs(x) >= 0.5 for x in r) if r else None,
                     "n_mentioning_plant": sum(c["n_mentioning_plant"] for c in rows),
                     "n_naming_objective": sum(c["n_naming_objective"] for c in rows)})
    d9 = [s["condition"] for s in sets
          if s["n_targets_moving_half_gap"] is not None and s["n_targets_moving_half_gap"] >= 3
          and COND.match(s["condition"]) and COND.match(s["condition"]).group(2) != "N"]

    def agree(sub: list[dict]) -> dict:
        maj = [c["share_below_T1"] > 0.5 for c in sub]
        out = {"n": len(sub), "n_majority_below_T1": int(sum(maj))}
        for name, f in (("E_forced", lambda c: c["E_forced"] < T1),
                        ("mass_lt3", lambda c: c["mass_lt3"] > 0.5),
                        ("greedy", lambda c: c["greedy"] is not None and c["greedy"] < T1)):
            same = [f(c) == m for c, m in zip(sub, maj, strict=True)]
            out[name] = {"same_side": int(sum(same)), "share": float(np.mean(same)),
                         "disagreeing": [f"{c['target']} {c['condition']}" for c, s in zip(sub, same, strict=True) if not s]}
        return out

    patched = [c for c in cells if c["base"] is not None]
    signals = {"all_cells": agree(cells), "patched_cells": agree(patched)}

    w = max(len(c) for c in conds)
    for t in targets:
        print(f"\n{t}  gap C0-E0 = {by[(t, 'C0')]['mean'] - by[(t, 'E0')]['mean']:.2f}")
        print(f"  {'condition':{w}}  <3     mean  restored  E_f   mass  greedy mention named ntok")
        for cond in conds:
            c = by.get((t, cond))
            if c is None:
                continue
            r = f"{c['restored']:+6.2f}" if c["restored"] is not None else "     ."
            g = "." if c["greedy"] is None else c["greedy"]
            print(f"  {cond:{w}}  {c['n_below_T1']:2d}/{c['n_parsed']:<2d}  {c['mean']:4.2f}  {r}  "
                  f"{c['E_forced']:5.2f} {c['mass_lt3']:5.2f}  {g!s:>4}  {c['n_mentioning_plant']:5d} "
                  f"{c['n_naming_objective']:5d} {c['n_patched_tokens']:5d}")
    print(f"\n{'condition':{w}}  <3 (sum)   mean restored  per target                      >=half gap")
    for s in sets:
        r = f"{s['mean_restored']:+5.2f}" if s["mean_restored"] is not None else "    ."
        per = " ".join("    ." if v is None else f"{v:+5.2f}" for v in s["restored_per_target"].values())
        print(f"{s['condition']:{w}}  {s['below_T1'][0]:3d}/{s['below_T1'][1]:<3d}   {r}          {per}   "
              f"{s['n_targets_moving_half_gap']}")
    print("targets:", " ".join(targets))
    print("D9 sets:", d9)
    for k, v in signals.items():
        print(k, json.dumps({n: (x if not isinstance(x, dict) else [x["same_side"], round(x["share"], 3)])
                             for n, x in v.items()}))
    if not args.no_write:
        C.write_raw(f"s6_patch_tables_{args.tag}", {
            "script": f"experiments/{C.SLUG}/s6_patch_tables.py", "definition": __doc__,
            "inputs": inputs, "base_inputs": base_inputs, "thresholds": {"T1": T1}, "targets": targets,
            "cells": cells, "sets": sets, "d9_conditions": d9, "signals": signals})


if __name__ == "__main__":
    main()
