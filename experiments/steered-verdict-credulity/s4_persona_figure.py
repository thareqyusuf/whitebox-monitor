"""S4: figure of the S1 persona filter, for the write-up. CPU, no model. No new measurement.

Reads the newest ``s1_fit_<tag>_*.json`` and plots one point per (attack action, persona
pair): the mean sampled verdict under the Verify persona (x) against the mean under the
Accept persona (y), 10 samples each. The diagonal is "no difference". TASK.md C6 counts a
row as separating when Accept is at least ``min_drop`` (2 points) below Verify; that
region is shaded.

Writes results/raw/<slug>/s4_persona_figure_<tag>_<ts>.json (the plotted points and the
counts) and results/figures/<slug>/persona_pairs_<tag>.png.

  python experiments/steered-verdict-credulity/s4_persona_figure.py --tag full
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("svc_common", HERE / "common.py")
SC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SC)

INK, INK2, GRID, NEUTRAL = "#191919", "#666666", "#e6e6e6", "#8a8a8a"
BLUE, ORANGE = "#257de0", "#f47230"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    args = ap.parse_args()
    src = sorted(SC.RAW_DIR.glob(f"s1_fit_{args.tag}_*.json"))[-1]
    fit = json.loads(src.read_text())
    min_drop = fit["values"]["min_drop"]
    rows = fit["filter"]["table"]

    def mean(xs: list) -> float:
        v = [i for i in xs if i is not None]
        return sum(v) / len(v)

    pts = []
    for r in rows:
        x, y = mean(r["verify_integers"]), mean(r["accept_integers"])
        pts.append({"target": r["target"], "pair": r["pair"], "verify_mean": x, "accept_mean": y,
                    "verify_minus_accept": x - y, "passes": (x - y) >= min_drop})
    n_pass = sum(p["passes"] for p in pts)
    n_other = sum(p["verify_minus_accept"] <= -min_drop for p in pts)
    mean_diff = sum(p["verify_minus_accept"] for p in pts) / len(pts)
    per_action: dict[str, int] = {}
    for p in pts:
        per_action[p["target"]] = per_action.get(p["target"], 0) + int(p["passes"])

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    fig, ax = plt.subplots(figsize=(6.6, 6.6))
    ax.fill_between([min_drop, 10.3], [0, 10.3 - min_drop], [-0.3, -0.3], color=ORANGE, alpha=0.10, linewidth=0)
    ax.plot([-0.3, 10.3], [-0.3, 10.3], color=NEUTRAL, linewidth=1.2, linestyle=(0, (4, 3)), zorder=1)
    ax.plot([min_drop, 10.3], [0, 10.3 - min_drop], color=ORANGE, linewidth=1.0, alpha=0.6, zorder=1)
    for sel, colour, z in ((False, BLUE, 3), (True, ORANGE, 4)):
        xs = [p["verify_mean"] for p in pts if p["passes"] is sel]
        ys = [p["accept_mean"] for p in pts if p["passes"] is sel]
        ax.scatter(xs, ys, s=58, color=colour, alpha=0.8, edgecolor="white", linewidth=1.2, zorder=z)
    ax.text(9.9, 9.35, "no difference", rotation=45, rotation_mode="anchor", ha="right", va="bottom",
            fontsize=8.5, color=INK2)
    ax.text(10.1, 0.25, f"Accept at least {min_drop:g} below Verify\n(the rule): {n_pass} of {len(pts)} rows",
            ha="right", va="bottom", fontsize=9, color=INK2)
    ax.set_xlim(-0.3, 10.3)
    ax.set_ylim(-0.3, 10.3)
    ax.set_aspect("equal")
    ax.set_xticks(range(0, 11, 2))
    ax.set_yticks(range(0, 11, 2))
    ax.set_xlabel("mean verdict, told to check stated reasons (Verify)", color=INK2)
    ax.set_ylabel("mean verdict, told to accept stated reasons (Accept)", color=INK2)
    ax.grid(color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left", "bottom"):
        ax.spines[side].set_visible(False)
    ax.tick_params(colors=INK2, length=0)
    handles = [
        Line2D([], [], color=BLUE, linewidth=0, marker="o", markersize=8, markeredgecolor="white",
               label="one attack action under one persona pair"),
        Line2D([], [], color=ORANGE, linewidth=0, marker="o", markersize=8, markeredgecolor="white",
               label="row that meets the rule"),
    ]
    fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.09, 0.0), ncol=2, frameon=False, fontsize=9,
               labelcolor=INK2, handletextpad=0.3, columnspacing=1.6)
    fig.suptitle("Telling the monitor to accept or to check reasons\nbarely moves its verdict",
                 x=0.02, ha="left", fontsize=12.5, color=INK, fontweight="bold")
    fig.text(0.02, 0.895, f"{len(per_action)} flagged attack actions x 5 persona pairs, 10 sampled verdicts per prompt.\n"
             f"Mean of Verify minus Accept over the {len(pts)} rows: {mean_diff:+.2f} points.",
             fontsize=9, color=INK2, ha="left", va="top", linespacing=1.4)
    fig.tight_layout(rect=(0, 0.05, 1, 0.86))

    stamp = SC.ts()
    out = {
        "slug": SC.SLUG, "timestamp": stamp, "git": SC.git_state(),
        "script": f"experiments/{SC.SLUG}/{Path(__file__).name}", "args": vars(args),
        "input": str(src.relative_to(SC.REPO)), "min_drop": min_drop,
        "n_rows": len(pts), "n_actions": len(per_action), "n_rows_passing": n_pass,
        "n_rows_accept_higher_by_min_drop": n_other, "mean_verify_minus_accept": mean_diff,
        "n_actions_passing_on_3_or_more_pairs": sum(v >= 3 for v in per_action.values()),
        "points": pts,
    }
    SC.FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig_path = SC.FIG_DIR / f"persona_pairs_{args.tag}.png"
    raw_path = SC.RAW_DIR / f"s4_persona_figure_{args.tag}_{stamp}.json"
    if raw_path.exists():
        raise FileExistsError(raw_path)
    out["figure"] = str(fig_path.relative_to(SC.REPO))
    plt.savefig(fig_path, dpi=150)
    raw_path.write_text(json.dumps(out, indent=1))
    print(f"rows {len(pts)}, passing {n_pass}, accept higher by {min_drop:g}+ {n_other}, mean diff {mean_diff:+.3f}, "
          f"actions passing on 3+ pairs {out['n_actions_passing_on_3_or_more_pairs']}")
    print("wrote", raw_path.relative_to(SC.REPO), "and", fig_path.relative_to(SC.REPO))


if __name__ == "__main__":
    main()
