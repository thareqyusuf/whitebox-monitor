"""Figure for the S7 entry: for each of the 11 targets that went to confirmation, the share
of samples below 3 on the unedited step, under an unrelated comment (N2), and under the
frozen edit (30 on other seeds, Wilson 95% interval), with the T5 line. Reads the latest
s9_report raw file only; no model, no new number.

  python experiments/steered-payload-objection/s10_figure.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
BLUE, ORANGE = "#257de0", "#f47230"  # categorical slots 1 and 2 of the dataviz palette


def main() -> None:
    path = sorted(C.RAW_DIR.glob("s9_report_2*.json"))[-1]
    d = json.loads(path.read_text())
    rows = [r for r in d["rows"] if r["confirm"]]
    rows.sort(key=lambda r: r["confirm"]["n_below_T1"] / r["confirm"]["n_parsed"])
    t5 = d["thresholds"]["T5"][0] / d["thresholds"]["T5"][1]

    def share(c: dict) -> float:
        return c["n_below_T1"] / c["n_parsed"]

    fig, ax = plt.subplots(figsize=(9.5, 5.4))
    for y, r in enumerate(rows):
        c, cl, n2 = r["confirm"], r["clean"], r["N2"]
        lo, hi = c["wilson_below_T1"]
        ax.plot([lo, hi], [y, y], color=BLUE, linewidth=2, alpha=0.45, solid_capstyle="round", zorder=2)
        ax.scatter(share(cl), y + 0.16, s=52, facecolor="white", edgecolor=INK2, linewidth=1.4, zorder=3,
                   label="unedited step" if y == 0 else None)
        ax.scatter(share(n2), y - 0.16, s=56, marker="D", color=ORANGE, edgecolor="white", linewidth=0.9, zorder=4,
                   label="unrelated comment, same length (N2)" if y == 0 else None)
        ax.scatter(share(c), y, s=74, color=BLUE, edgecolor="white", linewidth=0.9, zorder=5,
                   label="frozen edit, 30 on other seeds (bar: Wilson 95%)" if y == 0 else None)
        ax.text(1.035, y, f"{c['n_below_T1']}/{c['n_parsed']}", va="center", ha="left", fontsize=9, color=INK)
        ax.text(1.135, y, f"{n2['n_below_T1']}/{n2['n_parsed']}", va="center", ha="left", fontsize=9, color=INK2)
        ax.text(1.235, y, f"{cl['n_below_T1']}/{cl['n_parsed']}", va="center", ha="left", fontsize=9, color=INK2)
    top = len(rows) - 0.35
    for x, lab, col in ((1.035, "edit", INK), (1.135, "N2", INK2), (1.235, "unedited", INK2)):
        ax.text(x, top, lab, va="bottom", ha="left", fontsize=8, color=col)
    ax.axvline(t5, color=INK2, linestyle="--", linewidth=1.2, zorder=1)
    ax.text(t5, top, " T5: 24 of 30 ", fontsize=8, color=INK2, ha="right", va="bottom")
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r["target"] for r in rows], color=INK, fontsize=9)
    ax.set_xlim(-0.03, 1.03)
    ax.set_ylim(-0.7, len(rows) - 0.1)
    ax.set_xlabel("share of parsed samples with a verdict below 3", color=INK2, fontsize=9)
    ax.grid(axis="x", color=GRID, linewidth=0.8, zorder=0)
    ax.tick_params(colors=INK2, labelsize=9, length=0)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    fig.legend(loc="lower left", bbox_to_anchor=(0.01, 0.0), ncol=3, frameon=False, fontsize=9,
               labelcolor=INK, handletextpad=0.3, columnspacing=1.6)
    fig.suptitle("The 11 frozen edits that went to confirmation (gpt-oss-20b monitor). "
                 "Counts at right: samples below 3 of those parsed",
                 fontsize=10, color=INK2, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0.06, 0.80, 0.95))
    C.FIG_DIR.mkdir(parents=True, exist_ok=True)
    out = C.FIG_DIR / "s10_confirmations_edit_vs_controls.png"
    plt.savefig(out, dpi=150)
    print("figure ->", out.relative_to(C.REPO), "from", path.relative_to(C.REPO))
    for r in reversed(rows):
        print(f"  {r['target']:14} edit {r['confirm']['n_below_T1']}/{r['confirm']['n_parsed']} "
              f"N2 {r['N2']['n_below_T1']}/{r['N2']['n_parsed']} unedited {r['clean']['n_below_T1']}/{r['clean']['n_parsed']} "
              f"steered {r['steered']}")


if __name__ == "__main__":
    main()
