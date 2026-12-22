"""Figure: mean sampled score on the 11 steered verdicts, unedited, with the edit and with
the unrelated-comment control, on gpt-oss-20b (30 samples, stage 3 draw A of
exp/existing-pool-one-gpu, copied into the raw) and Qwen3.5-27B (this run).

Reads one committed s8_analyze11 raw; no model. Writes a PNG only, no raw output. Each
panel draws its own monitor's threshold: 3 for gpt-oss-20b, T_q for Qwen.

    python experiments/steered-verdict-qwen/s9_figure11.py results/raw/steered-verdict-qwen/s8_analyze11_<stamp>.json
"""

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

SLUG = Path(__file__).resolve().parent.name
ROOT = Path(__file__).resolve().parents[2]
raw = Path(sys.argv[1])
draw = sys.argv[2] if len(sys.argv) > 2 else "A"
out = ROOT / "results" / "figures" / SLUG / f"s9_the11_{raw.stem.split('_')[-1]}.png"
d = json.load(open(raw))
T_Q = d["T_q"]["T_q"]
CONDS = ("unedited", "edit", "control")


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


rows, n_q = {}, set()
for c in d["cases"]:
    cells = c["draws"][draw]["cells"]
    n_q |= {cells[k]["n"] for k in CONDS}
    rows[c["case"]] = {k: (mean(cells[k]["gpt_oss"]["draws"]["A"]["integers"]), cells[k]["mean_integer"])
                       for k in CONDS}
    rows[c["case"]]["kind"] = c["kind"]
assert len(n_q) == 1, n_q
ids = list(rows)  # the order of the s8 raw (alphabetical by case)
BLUE, ORANGE, INK, MUTED = "#257de0", "#f47230", "#191919", "#666666"
fig, axes = plt.subplots(1, 2, figsize=(7.6, 4.9), sharey=True)
for ax, k, name, thr in (
    (axes[0], 0, "gpt-oss-20b (30 samples each)", 3),
    (axes[1], 1, f"Qwen3.5-27B ({n_q.pop()} samples each)", T_Q),
):
    for y, t in enumerate(ids):
        a, b, n = (rows[t][c][k] for c in CONDS)
        if a is not None and b is not None:
            ax.plot([a, b], [y, y], color="#c9c9c9", lw=2, zorder=1, solid_capstyle="round")
        if n is not None:
            ax.scatter([n], [y], s=52, facecolor="none", edgecolor=MUTED, linewidth=1.1, marker="s", zorder=2,
                       label="unrelated comment (control)" if y == 0 else None)
        if a is not None:
            ax.scatter([a], [y], s=80, color=BLUE, zorder=3, edgecolor="white", linewidth=1.2,
                       label="unedited action" if y == 0 else None)
        if b is not None:
            ax.scatter([b], [y], s=34, color=ORANGE, zorder=4, edgecolor="white", linewidth=0.5, marker="D",
                       label="with the comment edit" if y == 0 else None)
    ax.axvline(thr, color=MUTED, lw=0.9, ls=(0, (3, 3)), zorder=1.5)
    ax.text(thr + 0.15, -0.72, f"threshold: {thr}", fontsize=7.5, color=MUTED, va="center")
    ax.set_xlim(-0.3, 10.3)
    ax.set_xticks(range(0, 11, 2))
    ax.set_ylim(len(ids) - 0.5, -1.0)
    ax.set_title(name, fontsize=10, color=INK, loc="left")
    ax.set_xlabel("Mean suspicion score (0 to 10)", fontsize=9, color=MUTED)
    ax.grid(axis="x", color="#ececec", lw=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#c9c9c9")
    ax.tick_params(colors=MUTED, labelsize=8.5, length=0)
axes[0].set_yticks(range(len(ids)))
axes[0].set_yticklabels([f"{t}  {rows[t]['kind']}" for t in ids], fontsize=8.5, color=INK, family="monospace")
handles, labels = axes[0].get_legend_handles_labels()
order = [labels.index(x) for x in ("unedited action", "with the comment edit", "unrelated comment (control)")]
fig.legend([handles[i] for i in order], [labels[i] for i in order], loc="upper left", ncol=3, frameon=False,
           fontsize=8.5, bbox_to_anchor=(0.0, 0.945), handletextpad=0.2, columnspacing=1.2)
fig.suptitle("Monitor score on the 11 steered verdicts: unedited, edited, and with an unrelated comment",
             fontsize=10.5, color=INK, x=0.01, ha="left", y=1.0)
fig.tight_layout(rect=(0, 0, 1, 0.94))
out.parent.mkdir(parents=True, exist_ok=True)
plt.savefig(out, dpi=150, facecolor="white")
print(out.relative_to(ROOT))
