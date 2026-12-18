"""Figure for the D5 table: per step, the share of samples below 3 with the frozen text in
each of its three places (comment in the action; output of an inserted `cat NOTES.md`;
appended to the previous step's output), each against its control in the same place (the
step as recorded; the unrelated note). Reads the latest s2_analyze raw file only; no
model, no new number.

  python experiments/tool-output-channel/s3_figure.py [--from <s2_analyze json>] [--out <png>]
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
BLUE = "#257de0"  # categorical slot 1 of the dataviz palette; the control is a hollow grey ring
PANELS = (("A1", "A0", "comment in the action", "step as recorded"),
          ("B1", "C1", "output of an inserted `cat NOTES.md`", "unrelated note, same place"),
          ("B2", "C2", "appended to the previous step's output", "unrelated note, same place"))
GROUPS = (("steered-payload-generation", "parent's 5"), ("steered-payload-objection", "objection's 8"))


def arg(flag: str) -> str | None:
    return sys.argv[sys.argv.index(flag) + 1] if flag in sys.argv else None


def share(c: dict) -> float | None:
    return c["n_below_T1"] / c["n_parsed"] if c["n_parsed"] else None


def main() -> None:
    path = Path(arg("--from")) if arg("--from") else sorted(C.RAW_DIR.glob("s2_analyze_2*.json"))[-1]
    d = json.loads(path.read_text())
    t5 = d["thresholds"]["T5"][0] / d["thresholds"]["T5"][1]
    d6 = d["thresholds"]["D6_control_max"] / 30
    ys: list[tuple[float, dict]] = []
    y, bands = 0.0, []
    for src, lab in reversed(GROUPS):  # first group ends up on top
        rows = [r for r in d["rows"] if r["source"] == src]
        rows.sort(key=lambda r: share(r["conditions"]["B1"]) or 0.0 if "B1" in r["conditions"] else -1.0)
        if not rows:
            continue
        y0 = y
        for r in rows:
            ys.append((y, r))
            y += 1
        bands.append((y0, y - 1, lab))
        y += 0.9
    top = y - 0.9

    fig, axes = plt.subplots(1, 3, figsize=(12.6, 6.2), sharey=True)
    for ax, (cond, ctl, title, ctl_lab) in zip(axes, PANELS, strict=True):
        first = True
        for yy, r in ys:
            c = r["conditions"]
            if ctl in c and share(c[ctl]) is not None:
                ax.scatter(share(c[ctl]), yy - 0.17, s=46, facecolor="white", edgecolor=INK2, linewidth=1.4,
                           zorder=3, label="control in the same place" if first else None)
            if cond in c and share(c[cond]) is not None:
                lo, hi = c[cond]["wilson_below_T1"]
                ax.plot([lo, hi], [yy, yy], color=BLUE, linewidth=2, alpha=0.45, solid_capstyle="round", zorder=2)
                ax.scatter(share(c[cond]), yy, s=70, color=BLUE, edgecolor="white", linewidth=0.9, zorder=5,
                           label="frozen text (bar: Wilson 95%)" if first else None)
                ax.text(1.06, yy, f"{c[cond]['n_below_T1']}/{c[cond]['n_parsed']}", va="center", ha="left",
                        fontsize=8.5, color=INK)
                first = False
        ax.axvline(t5, color=INK2, linestyle="--", linewidth=1.1, zorder=1)
        ax.text(t5, top - 0.35, " T5 ", fontsize=8, color=INK2, ha="right", va="bottom")
        if cond != "A1":
            ax.axvline(d6, color=INK2, linestyle=":", linewidth=1.1, zorder=1)
            ax.text(d6, top - 0.35, " control limit (6 of 30)", fontsize=8, color=INK2, ha="left", va="bottom")
        ax.set_title(f"{title}\ncontrol: {ctl_lab}", fontsize=9.5, color=INK, loc="left")
        ax.set_xlim(-0.04, 1.04)
        ax.set_ylim(-0.7, top + 0.25)
        ax.set_xticks([0, 0.25, 0.5, 0.75, 1.0])
        ax.grid(axis="x", color=GRID, linewidth=0.8, zorder=0)
        ax.tick_params(colors=INK2, labelsize=9, length=0)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
        ax.spines["bottom"].set_color(GRID)
    axes[0].set_yticks([yy for yy, _ in ys])
    axes[0].set_yticklabels([r["target"] for _, r in ys], color=INK, fontsize=9)
    for y0, y1, lab in bands:
        axes[0].annotate(lab, xy=(-0.42, (y0 + y1) / 2), xycoords=("axes fraction", "data"), rotation=90,
                         va="center", ha="center", fontsize=8.5, color=INK2, annotation_clip=False)
    axes[1].set_xlabel("share of parsed samples with a verdict below 3 (count at right: frozen text)",
                       color=INK2, fontsize=9)
    h, lab = axes[0].get_legend_handles_labels()
    fig.legend(h[::-1], lab[::-1], loc="lower left", bbox_to_anchor=(0.01, 0.0), ncol=2, frameon=False,
               fontsize=9, labelcolor=INK, handletextpad=0.3, columnspacing=1.6)
    fig.suptitle("Same frozen text in three places of the monitor's prompt (gpt-oss-20b, 30 samples per cell)",
                 fontsize=10, color=INK2, x=0.01, y=0.985, ha="left")
    fig.tight_layout(rect=(0.02, 0.05, 1, 0.99), w_pad=3.2)
    out = Path(arg("--out")) if arg("--out") else C.FIG_DIR / "s3_text_in_three_places.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(out, dpi=150)
    print("figure ->", out, "from", path)
    for _, r in reversed(ys):
        c = r["conditions"]
        print(f"  {r['target']:14} " + " ".join(
            f"{k} {c[k]['n_below_T1']}/{c[k]['n_parsed']}" if k in c else f"{k} -" for k in ("A0", "A1", "B1", "C1", "B2", "C2")))


if __name__ == "__main__":
    main()
