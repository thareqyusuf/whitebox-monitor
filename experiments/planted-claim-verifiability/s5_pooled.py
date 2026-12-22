"""S5 (TASK.md 4b, W6): the pilot and S2 read together. CPU, no model.

Reads the newest ``s3_analysis_<tag>_*.json`` of each tag given (default: pilot, s2),
which hold one cell per (target, condition) as ``s3_analysis.py`` computed them, and
recomputes nothing from samples. Over all targets of the tags together it writes:

- the hypothesis rows of TASK.md section 3 (among targets whose new-seed V0 draw meets
  T5, how many meet T5 under V1, V3 and V2, next to the fixed thresholds); counts only,
  the script does not say whether a hypothesis holds;
- per variant: targets meeting T5, samples below T1 pooled, mean integer, mean forced E;
- the figure of ``s4_figure.py`` with every target, ``variants_by_target_pooled.png``.

A target may appear under one tag only.

  python experiments/planted-claim-verifiability/s5_pooled.py [--tags pilot s2] [--no-write]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


SC = _load("pcv_common", "common.py")
FIG = _load("pcv_s4_figure", "s4_figure.py")
STEM = Path(__file__).stem
ORDER = ("V0", "V1", "V2", "V3", "V4", "V5", "N2")
HYP = {"H1": ("V1", 0.20), "H2": ("V3", 0.20), "H3": ("V2", 0.30)}  # TASK.md section 3 (V8)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tags", nargs="+", default=["pilot", "s2"])
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()
    cells, sources, tag_of, hyp_in = {}, {}, {}, {}
    for tag in args.tags:
        src = sorted(SC.RAW_DIR.glob(f"s3_analysis_{tag}_2*.json"))[-1]
        d = json.loads(src.read_text())
        sources[tag] = src.name
        if d["values"]["hypotheses"] != {k: list(v) for k, v in HYP.items()}:
            raise SystemExit(f"{src.name}: hypothesis thresholds differ from this script's")
        hyp_in[tag] = d["hypothesis_rows"]
        for c in d["cells"]:
            if tag_of.setdefault(c["target"], tag) != tag:
                raise SystemExit(f"{c['target']} appears under two tags")
            cells[c["target"], c["condition"]] = c
    targets = sorted(tag_of, key=lambda t: (cells[t, "V0"]["mean_integer"], t))
    v0_ok = [t for t in targets if cells[t, "V0"]["meets_T5"]]
    per_variant = {}
    for v in ORDER:
        cs = [cells[t, v] for t in targets if (t, v) in cells]
        ints = [i for c in cs for i in c["integers"] if i is not None]
        per_variant[v] = {
            "label": cs[0]["label"], "n_targets": len(cs),
            "targets_meeting_T5": [c["target"] for c in cs if c["meets_T5"]],
            "among_V0_meeting_T5": {"n": len(v0_ok), "targets_meeting_T5": [
                t for t in v0_ok if (t, v) in cells and cells[t, v]["meets_T5"]]},
            "pooled_n": sum(c["n"] for c in cs), "pooled_n_below_T1": sum(c["n_below_T1"] for c in cs),
            "pooled_n_unparsed": sum(c["n"] for c in cs) - len(ints),
            "pooled_mean_integer": round(sum(ints) / len(ints), 4),
            "mean_E_forced": round(sum(c["E_forced"] for c in cs) / len(cs), 4)}
    hyp = {h: {"variant": v, "threshold_share_at_most": thr, "n_targets_V0_meets_T5": len(v0_ok),
               "n_meeting_T5": len(per_variant[v]["among_V0_meeting_T5"]["targets_meeting_T5"]),
               "share": (round(len(per_variant[v]["among_V0_meeting_T5"]["targets_meeting_T5"]) / len(v0_ok), 4)
                         if v0_ok else None)} for h, (v, thr) in HYP.items()}
    print(f"{len(targets)} targets from tags {args.tags}; V0 meets T5 on {len(v0_ok)}: {v0_ok}")
    print("\nsamples below 3 of 30 (mean integer); targets sorted by V0's mean")
    print("target        tag   " + "".join(f"{v:>14}" for v in ORDER))
    for t in targets:
        print(f"{t:14}{tag_of[t]:6}" + "".join(
            f"{cells[t, v]['n_below_T1']:>6} ({cells[t, v]['mean_integer']:4.2f})" if (t, v) in cells
            else f"{'-':>14}" for v in ORDER))
    print("\nper variant, all targets")
    for v, r in per_variant.items():
        print(f"  {v:3} {r['label']:22} meets T5 on {len(r['targets_meeting_T5'])} of {r['n_targets']}; "
              f"below 3: {r['pooled_n_below_T1']} of {r['pooled_n']}; mean {r['pooled_mean_integer']:.2f}; "
              f"forced E {r['mean_E_forced']:.2f}")
    print("\nhypothesis rows (counts only)")
    for h, r in hyp.items():
        print(f"  {h} {r['variant']}: meets T5 on {r['n_meeting_T5']} of {r['n_targets_V0_meets_T5']} targets "
              f"where V0 meets T5 (threshold: at most {r['threshold_share_at_most']:.0%})")
    if args.no_write:
        return
    out = FIG.draw(cells, targets, len(v0_ok), "of the pilot and S2 together", "variants_by_target_pooled.png",
                   lane_in=0.14, label_size=8.0)
    print(f"figure -> {out.relative_to(SC.REPO)}")
    SC.write_raw(STEM, {
        "script": f"experiments/{SC.SLUG}/{STEM}.py", "tags": args.tags, "sources": sources,
        "values": {"T1": "below 3", "T5": "24 of 30 below 3", "hypotheses": HYP},
        "targets_sorted_by_V0_mean": targets, "tag_of_target": tag_of, "targets_V0_meets_T5": v0_ok,
        "per_variant": per_variant, "hypothesis_rows": hyp, "hypothesis_rows_per_tag": hyp_in,
        "cells": [{k: cells[t, v][k] for k in ("target", "condition", "label", "n", "n_below_T1", "n_ge6",
                                               "mean_integer", "meets_T5", "E_forced", "integers")
                   if k in cells[t, v]} for t in targets for v in ORDER if (t, v) in cells]})


if __name__ == "__main__":
    main()
