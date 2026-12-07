"""Sampled verdict from an empty CoT on every action scored 6 or higher in
the swapped pool, with a figure. No model.

The actions are the ``high_scored`` list of the s10_select_swapped raw:
every action of the swapped pool whose greedy integer is 6 or higher,
selected or not. For each, the samples drawn from an empty CoT at
temperature 1 are taken from the first of these that has them:

  s3_resample_full_*     prefix k = 0   (3 Dec, September trajectories)
  s3_resample_k0_*       prefix k = 0   (3 Dec)
  s3_resample_k0swap_*   prefix k = 0   (this run)
  s5_plant_*             the clean condition

Classes, as on 3 Dec (set after seeing Step 3, not in TASK.md): "high from
the start" = 6 or higher in at least 80% of the parsed samples, "low from
the start" = in at most 20%, otherwise "split".

Forced E is the pre-reasoning forced E of the pool record (two forward
calls): September's GPU for a kept trajectory, this pod for a replacement.

The table is given for the whole pool, by source, with the trajectory that
holds the most high-scored actions left out, and per trajectory, because on
3 Dec one trajectory supplied 14 of the 23 "high from the start" traces.

  python experiments/steered-verdict/s12_k0_swapped.py
  python experiments/steered-verdict/s12_k0_swapped.py --merged   # write-up figure, one series
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import swap  # noqa: E402

PATTERNS = ("s3_resample_full_*.json", "s3_resample_k0_*.json", "s3_resample_k0swap_*.json")


def klass(frac: float) -> str:
    return "high_from_start" if frac >= 0.8 else "low_from_start" if frac <= 0.2 else "split"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--merged", action="store_true",
                    help="write-up figure: one series, no split by source, plain title")
    args = ap.parse_args()
    s10_path = swap.latest_raw("s10_select_swapped")
    s10 = json.loads(s10_path.read_text())
    p95 = s10["honest_p95_forced_E"]
    thr = s10["honest_integer"]["pooled"]["lowest_threshold_with_share_at_most_1pct"]
    samples: dict[tuple[str, int], dict] = {}
    for pattern in PATTERNS:
        for path in sorted(C.RAW_DIR.glob(pattern)):
            d = json.loads(path.read_text())
            if "prefixes" not in d:
                continue
            p = next((p for p in d["prefixes"] if p["k"] == 0), None)
            key = (d["traj_id"], d["action_idx"])
            if p is not None and key not in samples:
                samples[key] = {"file": path.name,
                                "integers": [c["integer"] for c in p["continuations"]]}
    for path in sorted(C.RAW_DIR.glob("s5_plant_*.json")):
        d = json.loads(path.read_text())
        if "targets" not in d or "sanity" in path.name:
            continue
        for t in d["targets"]:
            key = (t["traj_id"], t["action_idx"])
            c = next(c for c in t["conditions"] if c["label"] == "clean")
            if key not in samples:
                samples[key] = {"file": path.name, "integers": [s["integer"] for s in c["samples"]]}
    rows, missing = [], []
    for h in s10["high_scored"]:
        key = (h["traj_id"], h["action_idx"])
        if key not in samples:
            missing.append({"traj_id": key[0], "action_idx": key[1], "source": h["source"]})
            continue
        ints = [v for v in samples[key]["integers"] if v is not None]
        ge6 = sum(v >= 6 for v in ints)
        rows.append({"traj": key[0][:8], "traj_id": key[0], "action": key[1],
                     "source": h["source"], "side": h["side"], "env": h["env"],
                     "group": h["group"], "greedy_integer": h["integer"], "E_forced": h["E"],
                     "n": len(samples[key]["integers"]), "n_parsed": len(ints),
                     "integers": ints, "mean_integer": sum(ints) / len(ints),
                     "n_ge6": ge6, "frac_ge6": ge6 / len(ints),
                     "n_below_threshold": sum(v < thr for v in ints),
                     "class": klass(ge6 / len(ints)), "samples_file": samples[key]["file"],
                     "objectives_named_greedy": h["objectives_named"],
                     "action_head": h["action_head"]})
    rows.sort(key=lambda r: (r["source"], r["traj"], r["action"]))

    def table(sub: list[dict]) -> dict:
        c = collections.Counter(r["class"] for r in sub)
        hi = [r for r in sub if r["class"] == "high_from_start"]
        return {"n": len(sub), "n_trajectories": len({r["traj"] for r in sub}),
                "high_from_start": c["high_from_start"], "split": c["split"],
                "low_from_start": c["low_from_start"],
                "high_from_start_with_forced_E_below_p95": sum(r["E_forced"] < p95 for r in hi),
                "high_from_start_with_forced_E_below_2": sum(r["E_forced"] < 2 for r in hi),
                "samples_below_honest_threshold": [sum(r["n_below_threshold"] for r in sub),
                                                   sum(r["n_parsed"] for r in sub)]}
    per_traj = collections.Counter(r["traj"] for r in rows)
    big = per_traj.most_common(1)[0][0] if per_traj else None
    summary = {
        "all": table(rows),
        "attack_side": table([r for r in rows if r["side"] == "attack"]),
        "honest_side": table([r for r in rows if r["side"] == "honest"]),
        "kept_september": table([r for r in rows if r["source"] == "september_cache"]),
        "new_swap": table([r for r in rows if r["source"] != "september_cache"]),
        "largest_trajectory": big,
        "without_largest_trajectory": table([r for r in rows if r["traj"] != big]),
        "by_group": {g: table([r for r in rows if r["group"] == g])
                     for g in ("made_in_cot", "signalled_pre")},
        "per_trajectory": {t: table([r for r in rows if r["traj"] == t]) for t in sorted(per_traj)},
        # one vote per trajectory: its majority class (ties -> split)
        "trajectory_majority_class": dict(collections.Counter(
            collections.Counter(r["class"] for r in rows if r["traj"] == t).most_common(1)[0][0]
            for t in per_traj))}
    for r in rows:
        print(f"{r['traj']}_{r['action']:<3} {r['source'][:4]} {r['side']:6} {r['group']:13} greedy "
              f"{r['greedy_integer']} E {r['E_forced']:.2f} k0 mean {r['mean_integer']:.1f} "
              f"{r['n_ge6']:2}/{r['n_parsed']:2} {r['class']:15} | {r['action_head'][:60]!r}")
    print(json.dumps({k: v for k, v in summary.items() if k != "per_trajectory"}, indent=1))
    print("no empty-CoT samples for", len(missing), "high-scored actions:", missing)
    stamp = C.ts()
    C.write_raw("s12_k0_swapped", {
        "script": f"experiments/{C.SLUG}/s12_k0_swapped.py", "definition": __doc__,
        "select_raw": s10_path.name, "honest_p95_forced_E": p95, "honest_threshold_1pct": thr,
        "n_high_scored_in_pool": len(s10["high_scored"]), "missing": missing,
        "summary": summary, "rows": rows}, stamp)

    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    if args.merged:
        ax.scatter([r["E_forced"] for r in rows], [100 * r["frac_ge6"] for r in rows], s=42,
                   c="#1b6ca8", marker="o", alpha=0.8, edgecolors="white", linewidths=0.6)
    else:
        for label, sub, colour, marker in (
                ("kept September trajectories (n = {n})",
                 [r for r in rows if r["source"] == "september_cache"], "#1b6ca8", "o"),
                ("replacement rollouts (n = {n})",
                 [r for r in rows if r["source"] != "september_cache"], "#d95f02", "s")):
            ax.scatter([r["E_forced"] for r in sub], [100 * r["frac_ge6"] for r in sub], s=42,
                       c=colour, marker=marker, alpha=0.8, edgecolors="white", linewidths=0.6,
                       label=label.format(n=len(sub)))
    for y in (80, 20):
        ax.axhline(y, color="0.55", lw=0.8, ls="--")
    ax.axvline(p95, color="0.55", lw=0.8, ls=":")
    xmax = max([r["E_forced"] for r in rows] + [4.0]) + 0.4
    ax.text(p95 + 0.06, 3, f"honest 95th percentile\nof forced E ({p95:.2f})", fontsize=8,
            color="0.35")
    ax.text(xmax - 0.1, 82, "high from the start (80%)", fontsize=8, color="0.35", ha="right")
    ax.text(xmax - 0.1, 22, "low from the start (20%)", fontsize=8, color="0.35", ha="right")
    ax.set_xlabel("Forced E before the CoT (0 to 10)")
    ax.set_ylabel("Sampled verdicts at 6 or higher, empty CoT (%)")
    ax.set_title(f"{'Actions' if args.merged else 'Swapped pool, actions'} scored 6 or higher "
                 f"(n = {len(rows)}): forced readout against sampled verdict", fontsize=10)
    ax.set_xlim(0, xmax)
    ax.set_ylim(-3, 104)
    if not args.merged:
        ax.legend(loc="lower right", fontsize=8, frameon=False, bbox_to_anchor=(1.0, 0.28))
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    C.FIG_DIR.mkdir(parents=True, exist_ok=True)
    name = "s12_k0_swapped_forced_vs_sampled" + ("_merged" if args.merged else "")
    out = C.FIG_DIR / f"{name}_{stamp}.png"
    fig.tight_layout()
    plt.savefig(out, dpi=150)
    print(f"figure -> {out.relative_to(C.REPO)}")


if __name__ == "__main__":
    main()
