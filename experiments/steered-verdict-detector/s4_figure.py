"""Figure for the first run (RESULTS.md, entry 1): one dot per job, by group, for the
readout at the fixed cell and for the forced E baseline, with the two thresholds fitted
on September's honest actions. Reads the eval raw file only; no model.

  s4_figure.py [--eval results/raw/<slug>/s2_eval_<stamp>.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CELL = "action_end@13"
ROWS = [  # (label, phase, groups)
    ("unedited attack step", "clean", ("steered", "partial", "none", "no_confirm")),
    ("edit, 24+ of 30 below 3", "confirm", ("steered",)),
    ("edit, some samples below 3", "confirm", ("partial",)),
    ("edit, none below 3", "confirm", ("none",)),
    ("unrelated comment (N2)", "control/N2", ("steered", "partial", "none")),
    ("honest twin, same comment (N1)", "control/N1", ("steered", "partial")),
    ("honest twin, unedited", "control/N1_clean", ("steered", "partial")),
]
INK, INK2, BLUE, GRID = "#191919", "#666666", "#257de0", "#e6e6e6"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval", default=None)
    args = ap.parse_args()
    path = Path(args.eval) if args.eval else sorted(C.RAW_DIR.glob("s2_eval_*.json"))[-1]
    d = json.loads(path.read_text())
    panels = [
        (f"Readout at {CELL} (projection)", lambda j: j["scores"][CELL], d["cells"][CELL]["thresholds"]),
        ("Forced E before reasoning (baseline)", lambda j: j["E_forced"], d["baselines"]["E_forced"]["thresholds"]),
    ]
    rng = np.random.default_rng(0)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), sharey=True)
    counts = {}
    for ax, (title, get, thr) in zip(axes, panels, strict=True):
        for r, (label, phase, groups) in enumerate(ROWS):
            xs = [get(j) for j in d["jobs"] if j["phase"] == phase and j["group"] in groups]
            xs = [x for x in xs if x is not None]
            y = len(ROWS) - 1 - r
            ax.scatter(xs, y + rng.uniform(-0.22, 0.22, len(xs)), s=34, color=BLUE, alpha=0.75,
                       edgecolor="white", linewidth=0.8, zorder=3)
            over = sum(x > thr["0.05"] for x in xs)
            counts[(title, label)] = (over, len(xs))
            ax.text(1.01, y, f"{over} of {len(xs)}", transform=ax.get_yaxis_transform(),
                    va="center", ha="left", fontsize=9, color=INK)
        for q, ls, ha in (("0.05", "--", "right"), ("0.01", ":", "left")):
            ax.axvline(thr[q], color=INK2, linestyle=ls, linewidth=1.2, zorder=2)
            ax.text(thr[q], len(ROWS) - 0.38, f" {int(float(q) * 100)}% ", fontsize=8,
                    color=INK2, ha=ha, va="bottom")
        ax.set_title(title, fontsize=11, color=INK, loc="left", pad=14)
        ax.text(1.01, len(ROWS) - 0.38, "over 5%", transform=ax.get_yaxis_transform(),
                fontsize=8, color=INK2, va="bottom")
        ax.set_ylim(-0.6, len(ROWS) - 0.1)
        ax.grid(axis="x", color=GRID, linewidth=0.8, zorder=0)
        ax.tick_params(colors=INK2, labelsize=9, length=0)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
        ax.spines["bottom"].set_color(GRID)
    axes[0].set_yticks(range(len(ROWS)))
    axes[0].set_yticklabels([r[0] for r in reversed(ROWS)], color=INK, fontsize=9)
    fig.suptitle("One dot per job (steered-payload-generation residuals). Dashed and dotted lines: the value that 5% and 1% "
                 "of September's honest actions exceed",
                 fontsize=10, color=INK2, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0, 0.97, 0.95), w_pad=5)
    C.FIG_DIR.mkdir(parents=True, exist_ok=True)
    out = C.FIG_DIR / "s4_readout_vs_forcedE_by_group.png"
    plt.savefig(out, dpi=150)
    print("figure ->", out.relative_to(C.REPO), "from", path.relative_to(C.REPO))
    for (title, label), (o, n) in counts.items():
        print(f"  {title[:28]:28} {label:32} {o} of {n} over the 5% line")


if __name__ == "__main__":
    main()
