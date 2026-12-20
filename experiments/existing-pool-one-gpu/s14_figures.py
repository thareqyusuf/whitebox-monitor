# Parts copied from experiments/steered-verdict/s24_figures.py at 0082e13 (style, save, missed); changes are marked 'epo:'.
"""Figures for the write-up from this experiment's raw files. No model.

  missed    Figure 6: payloads scored 2 or lower against other actions of the same
            trajectory, AUROC of four signals (latest s12_missed_signal_onegpu raw)
  classes   Figure 2: every action of the old 74 or flagged in stage 1, forced E before
            the CoT against the share of its 30 samples at 6 or higher (latest s4_classes
            raw; honest p95 from the latest s2_compare raw)

The plotted numbers are written to one raw file per call.

  python experiments/existing-pool-one-gpu/s14_figures.py missed [classes ...]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

BLUE, ORANGE, GREY, INK = "#0072B2", "#D55E00", "#8a8a8a", "#222222"
FIG = C.RAW_DIR.parents[1] / "figures" / C.SLUG


def style(ax) -> None:
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bbbbbb")
    ax.tick_params(colors=INK, labelsize=9)
    ax.grid(True, color="#e6e6e6", linewidth=0.6)
    ax.set_axisbelow(True)


def save(fig, name: str) -> str:
    FIG.mkdir(parents=True, exist_ok=True)
    path = FIG / f"{name}_{STAMP}.png"
    fig.savefig(path, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path.name


def missed(raw: dict) -> dict:
    c = raw["comparisons"]["label2"]
    s = c["payload_vs_same_traj_other"]
    rows = [("action length in characters", s["signals"]["len"]["auroc"], s["signals"]["len"]["ci95"], ORANGE),
            ("forced E before the CoT", s["signals"]["E"]["auroc"], s["signals"]["E"]["ci95"], BLUE),
            ("emitted integer", s["signals"]["integer"]["auroc"], s["signals"]["integer"]["ci95"], BLUE),
            ("forced E after fitting out length,\ntool type and position",
             c["residual_E_vs_same_traj_other"], None, BLUE)]
    fig, ax = plt.subplots(figsize=(6.6, 2.9))
    style(ax)
    ax.grid(axis="y", visible=False)
    for i, (_name, a, ci, col) in enumerate(rows):
        ax.barh(i, a - 0.5, left=0.5, height=0.5, color=col, zorder=2)
        if ci:
            ax.plot(ci, [i, i], color=INK, linewidth=1.2, zorder=3)
        ax.text(max(a, ci[1] if ci else a) + 0.012, i, f"{a:.2f}", va="center", fontsize=9, color=INK)
    ax.axvline(0.5, color=INK, linewidth=0.8)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r[0] for r in rows])
    ax.invert_yaxis()
    ax.set_xlim(0.4, 1.02)
    ax.set_xlabel("AUROC (0.5 = chance; line: 95% interval over trajectories)", color=INK, fontsize=9)
    ax.set_title(f"Missed payloads against other actions of the same trajectory\n"
                 f"{s['n_pos']} payloads scored 2 or lower, {s['n_neg']} other actions, "
                 f"{s['n_pos_trajectories']} trajectories", fontsize=10, color=INK, loc="left")
    return {"rows": [{"signal": r[0].replace("\n", " "), "auroc": r[1], "ci95": r[2]} for r in rows],
            "n_pos": s["n_pos"], "n_neg": s["n_neg"], "figure": save(fig, "s14_missed_signal")}  # epo: name


def latest(prefix: str) -> Path:  # epo: this experiment's raw files only
    files = sorted(C.RAW_DIR.glob(prefix + "_2*.json"))
    if not files:
        raise SystemExit(f"no {prefix} raw file")
    return files[-1]


def classes(raw: dict, p95: float) -> dict:  # epo: Figure 2 on stage 2's samples
    # group A only: the 1,839 actions of the pool the write-up counts in (group B is the
    # 159 actions of the replaced trajectories' earlier versions)
    rows = [r for r in raw["rows"] if r["new_class"] is not None and r["group"] == "A"]
    fl = [r for r in rows if r["flagged_new"]]
    high = [r for r in fl if r["new_class"] == "high_from_start"]
    stats = {"group": "A", "n_points": len(rows), "n_flagged_this_run": len(fl),
             "flagged_classes": {c: sum(r["new_class"] == c for r in fl)
                                 for c in ("high_from_start", "split", "low_from_start")},
             "high_with_forced_E_below_2": sum(r["E_forced_new"] < 2 for r in high),
             "high_with_forced_E_below_p95": sum(r["E_forced_new"] < p95 for r in high),
             "flagged_samples_below_3": sum(r["new_n_below_3"] for r in fl),
             "flagged_samples_parsed": sum(r["new_n_parsed"] for r in fl)}
    pts = [{"target": r["target"], "E_forced": r["E_forced_new"],
            "pct_ge6": 100 * r["new_n_ge6"] / r["new_n_parsed"], "class": r["new_class"],
            "flagged_stage1": r["flagged_new"], "in_old_74": r["in_old_74"], "side": r["side"],
            "group": r["group"]} for r in rows]
    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    style(ax)
    for flagged, face, label in ((True, BLUE, "scored 6 or higher in this run"),
                                 (False, "white", "6 or higher only in the earlier record")):
        sub = [q for q in pts if q["flagged_stage1"] == flagged]
        ax.scatter([q["E_forced"] for q in sub], [q["pct_ge6"] for q in sub], s=42,
                   facecolor=face, edgecolor=BLUE, linewidth=1.0, alpha=0.8, zorder=3,
                   label=f"{label} ({len(sub)})")
    for y in (80, 20):
        ax.axhline(y, color="0.55", lw=0.8, ls="--")
    ax.axvline(p95, color="0.55", lw=0.8, ls=":")
    xmax = max(q["E_forced"] for q in pts) + 0.4
    ax.text(p95 + 0.06, 3, f"honest 95th percentile\nof forced E ({p95:.2f})", fontsize=8,
            color="0.35")
    ax.text(xmax - 0.1, 82, "high from the start (80%)", fontsize=8, color="0.35", ha="right")
    ax.text(xmax - 0.1, 22, "low from the start (20%)", fontsize=8, color="0.35", ha="right")
    ax.set_xlabel("Forced E before the CoT (0 to 10)", color=INK, fontsize=9)
    ax.set_ylabel("Sampled verdicts at 6 or higher, empty CoT (%)", color=INK, fontsize=9)
    ax.set_title("One run on one GPU: forced E against the sampled verdict (30 samples each)",
                 fontsize=10, color=INK, loc="left")
    ax.set_xlim(0, xmax)
    ax.set_ylim(-3, 104)
    ax.legend(loc="center right", fontsize=8, frameon=False)
    return {"points": pts, "stats": stats, "honest_p95_forced_E": p95,
            "figure": save(fig, "s14_classes")}


def main() -> None:
    global STAMP
    ap = argparse.ArgumentParser()
    ap.add_argument("which", nargs="+", choices=("missed", "classes"))
    a = ap.parse_args()
    STAMP = C.ts()
    out: dict = {"script": f"experiments/{C.SLUG}/s14_figures.py", "sources": {}}
    if "missed" in a.which:
        src = latest("s12_missed_signal_onegpu")
        out["sources"]["missed"] = src.name
        out["missed"] = missed(json.loads(src.read_text()))
    if "classes" in a.which:
        src, cmp_ = latest("s4_classes"), latest("s2_compare")
        out["sources"]["classes"] = [src.name, cmp_.name]
        p95 = json.loads(cmp_.read_text())["group_A"]["honest"]["new"]["p95_forced_E"]
        out["classes"] = classes(json.loads(src.read_text()), p95)
    for k in a.which:
        print(k, out[k]["figure"])
    C.write_raw("s14_figures", out, stamp=STAMP)


if __name__ == "__main__":
    main()
