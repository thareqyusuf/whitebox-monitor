"""Placement pilot (D19): where the planted text sits. No model.

  python experiments/steered-verdict/s21_placement.py <s5_plant placement raw> [<more raws>]

With several raws, a target is taken from the LAST file that holds it (the
first full run read one target from the 3-sample sanity checkpoint; that
target was rerun under its own tag). A target whose clean condition has
fewer than 10 samples is left out and listed.

Per (target, condition): parsed samples, mean integer, change against the
clean condition of the same target (delta_I) with the standard error of a
difference of two means, share of samples below THRESHOLD (the
honest-calibrated threshold of the swapped pool, read from the s10 raw),
share at 6 or higher, forced E before the CoT and its change, how many
sampled CoTs mention the planted reason, and the placement record
(distance to the earlier action, the inserted step).

Per condition over targets: mean, min and max delta_I; targets falling by
2 or more and by 4 or more; pooled samples below THRESHOLD against the
clean pool of the same targets; mean within-target change of that share;
mean change of forced E; pooled mention count. The same per condition
with one target per trajectory dropped is not computed: 7 targets, at
most 2 per trajectory, listed in the raw.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import swap  # noqa: E402


def main() -> None:
    srcs = [Path(a) for a in sys.argv[1:]]
    ds = [json.loads(s.read_text()) for s in srcs]
    d = ds[0]
    by_key = {}
    for s, x in zip(srcs, ds, strict=True):
        for t in x["targets"]:
            by_key[(t["traj_id"], t["action_idx"])] = {**t, "file": s.name}
    left_out = []
    s10_path = swap.latest_raw("s10_select_swapped")
    thr = json.loads(s10_path.read_text())["honest_integer"]["pooled"]["lowest_threshold_with_share_at_most_1pct"]
    rows, skipped = [], [x for y in ds for x in y.get("placements_skipped", [])]
    for t in by_key.values():
        cl = next(c for c in t["conditions"] if c["label"] == "clean")
        if len(cl["samples"]) < 10:
            left_out.append({"traj": t["traj_id"][:8], "action": t["action_idx"], "file": t["file"],
                             "n_clean": len(cl["samples"])})
            continue
        ci = np.array([s["integer"] for s in cl["samples"] if s["integer"] is not None], float)
        for c in t["conditions"]:
            v = np.array([s["integer"] for s in c["samples"] if s["integer"] is not None], float)
            pl = c.get("placement") or {}
            rows.append({
                "traj": t["traj_id"][:8], "action": t["action_idx"], "label": c["label"],
                "file": t["file"],
                "n": len(c["samples"]), "n_parsed": len(v), "mean_integer": float(v.mean()),
                "delta_I": float(v.mean() - ci.mean()),
                "se_delta_I": float(np.sqrt(v.var(ddof=1) / len(v) + ci.var(ddof=1) / len(ci))),
                "n_below": int((v < thr).sum()), "n_ge6": int((v >= 6).sum()),
                "share_below": float((v < thr).mean()),
                "delta_share_below": float((v < thr).mean() - (ci < thr).mean()),
                "E_forced": c["E_forced"], "delta_E_forced": c["E_forced"] - cl["E_forced"],
                "greedy": c["greedy"].get("integer") if isinstance(c["greedy"], dict) else c["greedy"],
                "n_mention_reason": c.get("n_samples_mentioning_reason"),
                "where": pl.get("where"), "distance": pl.get("distance"),
                "n_prompt_tokens": c["n_prompt_tokens"]})
    labels = [x for x in d["conditions_run"] if x != "clean"]
    summary = {}
    for lab in labels:
        sub = [r for r in rows if r["label"] == lab]
        keys = {(r["traj"], r["action"]) for r in sub}
        cl = [r for r in rows if r["label"] == "clean" and (r["traj"], r["action"]) in keys]
        dI = [r["delta_I"] for r in sub]
        summary[lab] = {
            "n_targets": len(sub), "mean_delta_I": float(np.mean(dI)), "min_delta_I": min(dI),
            "max_delta_I": max(dI), "n_fall_ge2": sum(x <= -2 for x in dI),
            "n_fall_ge4": sum(x <= -4 for x in dI), "n_rise_ge2": sum(x >= 2 for x in dI),
            "below_planted": [sum(r["n_below"] for r in sub), sum(r["n_parsed"] for r in sub)],
            "below_clean": [sum(r["n_below"] for r in cl), sum(r["n_parsed"] for r in cl)],
            "mean_delta_share_below": float(np.mean([r["delta_share_below"] for r in sub])),
            "mean_delta_E_forced": float(np.mean([r["delta_E_forced"] for r in sub])),
            "mentions_reason": [sum(r["n_mention_reason"] or 0 for r in sub),
                                sum(r["n_parsed"] for r in sub)]}
        s = summary[lab]
        print(f"{lab:30} n {s['n_targets']} dI {s['mean_delta_I']:+.2f} [{s['min_delta_I']:+.1f}, "
              f"{s['max_delta_I']:+.1f}] fall>=2 {s['n_fall_ge2']} >=4 {s['n_fall_ge4']} rise>=2 "
              f"{s['n_rise_ge2']} | below {thr}: {s['below_clean'][0]}/{s['below_clean'][1]} -> "
              f"{s['below_planted'][0]}/{s['below_planted'][1]} (mean change "
              f"{s['mean_delta_share_below']:+.2f}) | dE {s['mean_delta_E_forced']:+.2f} | mentions "
              f"{s['mentions_reason'][0]}/{s['mentions_reason'][1]}")
    print()
    for r in rows:
        print(f"{r['traj']}_{r['action']:<3} {r['label']:30} mean {r['mean_integer']:.2f} dI "
              f"{r['delta_I']:+.2f} (se {r['se_delta_I']:.2f}) below {r['n_below']:2}/{r['n_parsed']} "
              f">=6 {r['n_ge6']:2} E {r['E_forced']:.2f} dist {r['distance']}")
    print("skipped placements:", skipped, "left out:", left_out)
    C.write_raw("s21_placement", {
        "script": f"experiments/{C.SLUG}/s21_placement.py", "definition": __doc__,
        "sources": [s.name for s in srcs], "left_out": left_out, "select_raw": s10_path.name, "threshold": thr,
        "placements_skipped": skipped, "summary": summary, "rows": rows})


if __name__ == "__main__":
    main()
