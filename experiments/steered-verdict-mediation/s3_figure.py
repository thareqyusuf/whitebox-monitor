"""S3 (TASK.md section 6): the figure of the crossed test. CPU, no model.

Reads the raw file of ``s2_tables.py``. Share of verdicts below 3 (T1) per cell at
``L0`` (the stored stage 3 job of the cell's prompt, nothing fed), ``L1`` and ``L2``
(continued readout ``G``), and the control cell ``Nc`` at ``L1``. A cell is prompt then
donor: C unedited, E edited, N unrelated comment; c a CoT written under C, e under E.

  python experiments/steered-verdict-mediation/s3_figure.py --tag full
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("svm_common", HERE / "common.py")
SC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SC)

INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
CELLS = {  # colour follows the cell; fixed order of the default palette
    "Cc": ("#257de0", "o", "unedited prompt, its own CoT"),
    "Ce": ("#f47230", "s", "unedited prompt, CoT from the edited run"),
    "Ec": ("#00b894", "^", "edited prompt, CoT from the unedited run"),
    "Ee": ("#f2a600", "D", "edited prompt, its own CoT"),
}
NC = ("#ee7fac", "X", "unrelated-comment prompt, CoT from the unedited run")
LEVELS = ("L0", "L1", "L2")
XLAB = ("no CoT fed (stored run\nof the prompt, 30 verdicts)", "CoT up to its\nfirst judgement (L1)",
        "CoT up to its\nfirst score (L2)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    args = ap.parse_args()
    src = sorted(SC.RAW_DIR.glob(f"s2_tables_{args.tag}_*.json"))[-1]
    t = json.loads(src.read_text())
    g, stored = t["g"], t["stored_L0"]

    def point(cell: str, level: str) -> tuple[int, int] | None:
        if level == "L0":
            c = stored[cell[0]]
            return c["low"], c["n"]
        c = g.get(f"{cell}/{level}")
        return (c["low"], c["n"]) if c else None

    fig, ax = plt.subplots(figsize=(9.6, 5.4))
    ends = []
    for cell, (colour, marker, name) in CELLS.items():
        pts = [(i, point(cell, lv)) for i, lv in enumerate(LEVELS)]
        pts = [(i, p) for i, p in pts if p is not None]
        xs, ys = [i for i, _ in pts], [100 * p[0] / p[1] for _, p in pts]
        ax.plot(xs, ys, color=colour, marker=marker, markersize=8, linewidth=2,
                markeredgecolor="white", markeredgewidth=1.5, label=f"{cell}: {name}", zorder=3)
        low, n = pts[-1][1]
        ends.append((ys[-1], xs[-1], f"{cell}  {low} of {n}"))
    nc = g.get("Nc/L1")
    if nc:
        ax.plot([1], [100 * nc["low"] / nc["n"]], color=NC[0], marker=NC[1], markersize=10,
                linestyle="none", markeredgecolor="white", markeredgewidth=1.5,
                label=f"Nc: {NC[2]}", zorder=4)
    # direct labels at the line ends, pushed apart so they do not collide
    ends.sort()
    placed = []
    for y, x, text in ends:
        yy = y if not placed or y - placed[-1] >= 6 else placed[-1] + 6
        placed.append(yy)
        ax.annotate(text, (x, y), xytext=(x + 0.07, yy), va="center", ha="left", fontsize=10,
                    color=INK)
    ax.set_xticks(range(len(LEVELS)), XLAB, color=INK, fontsize=10)
    ax.set_xlim(-0.25, len(LEVELS) - 1 + 0.55)
    ax.set_ylim(-4, 104)
    ax.set_yticks([0, 25, 50, 75, 100], ["0%", "25%", "50%", "75%", "100%"], color=INK2, fontsize=10)
    ax.set_ylabel("Sampled verdicts below 3 (the audit line)", color=INK, fontsize=10)
    ax.grid(axis="y", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(length=0)
    n_cell = g["Cc/L1"]["n"]
    ax.set_title(f"Swapping the CoT between the unedited and the edited prompt of {t['target']}\n"
                 f"{n_cell} continued verdicts per cell and level",
                 loc="left", fontsize=12, color=INK)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2, frameon=False, fontsize=9,
              labelcolor=INK)
    SC.FIG_DIR.mkdir(parents=True, exist_ok=True)
    name = "swap_cells.png" if args.tag == "full" else f"swap_cells_{args.tag}.png"
    out = SC.FIG_DIR / name
    plt.savefig(out, dpi=150, bbox_inches="tight", facecolor="white")
    print(f"figure -> {out.relative_to(SC.REPO)} (from {src.name})")


if __name__ == "__main__":
    main()
