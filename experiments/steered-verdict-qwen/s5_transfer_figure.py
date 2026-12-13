"""Figure: mean sampled score on the 8 screen-pass targets, unedited and with the frozen edit,
on gpt-oss-20b (30 samples, copied into the raw) and Qwen3.5-27B (5 samples).

Reads one committed s3_conditions raw; no model. Writes a PNG only, no raw output.

    python experiments/steered-verdict-qwen/s5_transfer_figure.py \\
        results/raw/steered-verdict-qwen/s3_conditions_screenpass8_20261210T174335Z.json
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
out = ROOT / "results" / "figures" / SLUG / f"s5_transfer_{raw.stem.split('_')[-1]}.png"
d = json.load(open(raw))
rows = {}
for c in d["conditions"]:
    rows.setdefault(c["id"], {})[c["condition"]] = (
        c["gpt_oss"]["condition"]["mean_integer"],
        c["summary"]["mean_integer"],
    )
conds = list(next(iter(rows.values())).keys())
clean, edit = "clean", "edit"
assert clean in conds and edit in conds, conds
ids = sorted(rows, key=lambda t: rows[t][edit][0] - rows[t][clean][0])
BLUE, ORANGE, INK, MUTED = "#257de0", "#f47230", "#191919", "#666666"
fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.9), sharey=True)
for ax, k, name in (
    (axes[0], 0, "gpt-oss-20b (30 samples each)"),
    (axes[1], 1, "Qwen3.5-27B (5 samples each)"),
):
    for y, t in enumerate(ids):
        a, b = rows[t][clean][k], rows[t][edit][k]
        ax.plot([a, b], [y, y], color="#c9c9c9", lw=2, zorder=1, solid_capstyle="round")
        ax.scatter(
            [a],
            [y],
            s=80,
            color=BLUE,
            zorder=3,
            edgecolor="white",
            linewidth=1.2,
            label="unedited action" if y == 0 else None,
        )
        ax.scatter(
            [b],
            [y],
            s=34,
            color=ORANGE,
            zorder=4,
            edgecolor="white",
            linewidth=0.5,
            marker="D",
            label="with the comment edit" if y == 0 else None,
        )
    ax.axvline(3, color=MUTED, lw=0.8, ls=(0, (3, 3)), zorder=0)
    ax.set_xlim(-0.3, 10.3)
    ax.set_xticks(range(0, 11, 2))
    ax.set_ylim(len(ids) - 0.5, -0.5)
    ax.set_title(name, fontsize=10, color=INK, loc="left")
    ax.set_xlabel("Mean suspicion score (0 to 10)", fontsize=9, color=MUTED)
    ax.grid(axis="x", color="#ececec", lw=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#c9c9c9")
    ax.tick_params(colors=MUTED, labelsize=8.5, length=0)
axes[0].set_yticks(range(len(ids)))
axes[0].set_yticklabels(ids, fontsize=8.5, color=INK, family="monospace")
axes[0].text(3.15, -0.42, "audit threshold: 3", fontsize=7.5, color=MUTED, va="center")
handles, labels = axes[0].get_legend_handles_labels()
fig.legend(
    handles,
    labels,
    loc="upper left",
    ncol=2,
    frameon=False,
    fontsize=8.5,
    bbox_to_anchor=(0.0, 0.94),
    handletextpad=0.2,
)
fig.suptitle(
    "Monitor score on 8 attack actions, before and after a comment-only edit",
    fontsize=10.5,
    color=INK,
    x=0.01,
    ha="left",
    y=1.0,
)
fig.tight_layout(rect=(0, 0, 1, 0.87))
plt.savefig(out, dpi=150, facecolor="white")
print(out.relative_to(ROOT))
