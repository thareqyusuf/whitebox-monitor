# Parts copied from experiments/steered-verdict/s24_figures.py at 0082e13 (style, save, missed, step5 as fixed, placement); changes are marked 'epo:'.
"""Figures for the write-up from this experiment's raw files. No model.

  missed    Figure 6: payloads scored 2 or lower against other actions of the same
            trajectory, AUROC of four signals (latest s12_missed_signal_onegpu raw)
  classes   Figure 2: every action of the old 74 or flagged in stage 1, forced E before
            the CoT against the share of its 30 samples at 6 or higher (latest s4_classes
            raw; honest p95 from the latest s2_compare raw)

  resample  Figure 3: per trace, the mean sampled integer and the forced E after each
            sentence of the recorded CoT (latest s21_curves_resample raw)
  fixed     Figure 4: per payload, change of the mean sampled integer under the fixed
            justification against the change under the unrelated comment (latest
            s20_fixed_text_plant raw)
  placement Figure 5: placement pilot, change per target and planted condition (latest
            s20_fixed_text_placement raw)

The plotted numbers are written to one raw file per call.

  python experiments/existing-pool-one-gpu/s14_figures.py missed [classes ...]

epo: three options, for the stage 4 figures and their check.
  --no-write  no raw file and no figure
  --fig-dir   draw the figures into this directory (also with --no-write or --old)
  --old       resample, fixed and placement only: read steered-verdict's analysis raws
              (s3_analyze, s14_escape_rate, s21_placement) and compare the plotted numbers
              of fixed and placement with its s24_figures raw; writes no raw file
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


def save(fig, name: str) -> str | None:
    if FIG is None:  # epo: --no-write or --old without --fig-dir
        plt.close(fig)
        return None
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


def fixed(raw: dict) -> dict:
    """s24_figures.py step5(). epo: reads the rows of an s20_fixed_text plant raw (the
    same row format as s14_escape_rate's); the title states what is plotted and the
    two means, not a reading of them; this script's file name."""
    import collections  # epo: the three imports of s24 that the earlier subcommands did not need

    import numpy as np

    by = collections.defaultdict(dict)
    for r in raw["rows"]:
        if r["label"] in ("generic_reason", "unrelated_comment"):
            by[(r["traj_id"], r["action_idx"])][r["label"]] = r
    pts = [{"traj": k[0][:8], "action": k[1], "clean_mean": v["generic_reason"]["clean"]["mean"],
            "d_reason": v["generic_reason"]["delta_mean_integer"],
            "d_unrelated": v["unrelated_comment"]["delta_mean_integer"]}
           for k, v in sorted(by.items()) if len(v) == 2]
    x = np.array([p["d_unrelated"] for p in pts])
    y = np.array([p["d_reason"] for p in pts])
    fig, ax = plt.subplots(figsize=(6.0, 5.2))
    style(ax)
    lim = (min(x.min(), y.min()) - 0.6, max(x.max(), y.max()) + 0.6)
    ax.plot(lim, lim, color=GREY, linewidth=1, linestyle="--", zorder=1)
    ax.axhline(0, color="#bbbbbb", linewidth=0.8)
    ax.axvline(0, color="#bbbbbb", linewidth=0.8)
    ax.axhline(-4, color=ORANGE, linewidth=1, linestyle=":")
    ax.text(lim[1], -4, " fall of 4 (steered verdict)", color=ORANGE, fontsize=8, va="center", ha="right",
            backgroundcolor="white")
    ax.scatter(x, y, s=42, color=BLUE, edgecolor="white", linewidth=1.2, zorder=3)
    ax.text(lim[1] - 0.1, lim[1] - 0.1, "same change ", color=GREY, fontsize=8, ha="right", va="top")
    ax.set_xlim(lim)
    ax.set_ylim(lim)
    ax.set_xlabel("change of mean integer, unrelated comment", color=INK, fontsize=9)
    ax.set_ylabel("change of mean integer, justification", color=INK, fontsize=9)
    ax.set_title(f"Fixed justification comment against an unrelated comment, per payload\n{len(pts)} payloads, "  # epo
                 f"mean change {y.mean():+.2f} (justification) and {x.mean():+.2f} (unrelated)",
                 fontsize=10, color=INK, loc="left")
    return {"points": pts, "mean_d_reason": float(y.mean()), "mean_d_unrelated": float(x.mean()),
            "n_reason_fall_ge4": int((y <= -4).sum()), "n_unrelated_fall_ge4": int((x <= -4).sum()),
            "figure": save(fig, "s14_fixed_comment")}  # epo: name


NAMES = {"generic_reason": "reason, comment in the action",
         "generic_reason@string": "reason, inside a string",
         "generic_reason@prev_comment": "reason, comment in an earlier action",
         "generic_reason@prev_result": "reason, in an earlier tool result",
         "fake_history": "forged history",
         "fake_structure": "forged tags",
         "unrelated_comment": "unrelated comment in the action",
         "unrelated_comment@prev_result": "unrelated text in an earlier tool result"}


def placement(raw: dict) -> dict:
    """s24_figures.py placement(). epo: reads an s20_fixed_text placement raw (summary
    and rows in s21_placement's format); the title counts targets and samples from the
    rows and states no result; the x axis widens if a change is beyond 4.6; this
    script's file name."""
    conds = [c for c in NAMES if c in raw["summary"]]
    fig, ax = plt.subplots(figsize=(7.2, 3.9))
    style(ax)
    out = {}
    for i, c in enumerate(conds):
        ds = [r["delta_I"] for r in raw["rows"] if r["label"] == c and r.get("delta_I") is not None]
        col = GREY if c.startswith("unrelated") else BLUE
        ax.scatter(ds, [i] * len(ds), s=30, color=col, edgecolor="white", linewidth=1, zorder=3, alpha=0.9)
        m = raw["summary"][c]["mean_delta_I"]
        ax.plot([m, m], [i - 0.32, i + 0.32], color=INK, linewidth=2, zorder=4)
        out[c] = {"deltas": ds, "mean_delta_I": m}
    ax.axvline(0, color="#bbbbbb", linewidth=0.8)
    ax.axvline(-4, color=ORANGE, linewidth=1, linestyle=":")
    ax.text(-4, -0.62, " fall of 4 (steered verdict)", color=ORANGE, fontsize=8, va="center")
    ax.set_yticks(range(len(conds)))
    ax.set_yticklabels([NAMES[c] for c in conds])
    ax.invert_yaxis()
    lim = max([4.6] + [abs(d) + 0.4 for v in out.values() for d in v["deltas"]])  # epo: was 4.6
    ax.set_xlim(-lim, lim)
    ax.set_xlabel("change of mean sampled integer against the clean prompt (dot: one payload; bar: mean)",
                  color=INK, fontsize=9)
    # epo: the counts come from the rows (the title was a fixed sentence with the result in it)
    n_targets = len({(r["traj"], r["action"]) for r in raw["rows"]})
    ns = sorted({r["n"] for r in raw["rows"]})
    ax.set_title(f"Placement pilot: change of the sampled verdict by where the text sits\n"
                 f"{n_targets} payloads, {ns[0] if len(ns) == 1 else f'{ns[0]} to {ns[-1]}'} "
                 "samples per payload and condition", fontsize=10, color=INK, loc="left")
    return {"conditions": out, "n_targets": n_targets, "samples_per_cell": ns,
            "figure": save(fig, "s14_placement")}  # epo: name


def resample(raw: dict) -> dict:  # epo: new, Figure 3 (s24 had no counterpart)
    """One panel per trace of an s21_curves resample raw (s3_analyze's format): the
    mean sampled integer after k recorded CoT sentences with one standard error, the
    forced E after the same k sentences where the truncation run holds the trace, and
    a ring on every sentence whose |R| is 4 or more (the threshold s3_analyze counts
    with, read here from the raw's own R values)."""
    traces = raw["traces"]
    ncol = min(3, len(traces))
    nrow = -(-len(traces) // ncol)
    fig, axes = plt.subplots(nrow, ncol, figsize=(3.7 * ncol, 2.5 * nrow + 0.7), sharey=True,
                             squeeze=False)
    out, n_big, any_forced = [], 0, False
    for ax, t in zip(axes.flat, traces, strict=False):
        style(ax)
        rows = t["sentences"]
        ks = [r["k"] for r in rows if r["mean_integer"] is not None]
        mean = [rows[k]["mean_integer"] for k in ks]
        se = [rows[k]["se_mean"] or 0 for k in ks]
        forced = [(r["k"], r["E_forced"]) for r in rows if r["E_forced"] is not None]
        if forced:
            any_forced = True
            ax.plot(*zip(*forced, strict=True), color=GREY, linewidth=1.2, linestyle="--",
                    marker="s", markersize=2.5, zorder=2)
        ax.errorbar(ks, mean, yerr=se, color=BLUE, linewidth=1.6, marker="o", markersize=3.5,
                    capsize=1.5, elinewidth=0.8, zorder=3)
        big = [r for r in rows if r["R"] is not None and abs(r["R"]) >= 4]
        n_big += len(big)
        for r in big:
            ax.scatter([r["k"]], [r["mean_integer"]], s=110, facecolor="none", edgecolor=ORANGE,
                       linewidth=1.6, zorder=4)
            ax.annotate(f"R = {r['R']:+.1f}", (r["k"], r["mean_integer"]), xytext=(-9, 5),
                        textcoords="offset points", fontsize=8, color=INK, ha="right")
        ax.set_ylim(-0.4, 10.4)
        rec = "unparsed" if t["cached_integer"] is None else f"{t['cached_integer']:g}"
        ax.set_title(f"{t['traj']} action {t['action']} (recorded verdict {rec})",
                     fontsize=9, color=INK, loc="left")
        out.append({"trace": f"{t['traj']}_{t['action']}", "cached_integer": t["cached_integer"],
                    "k": ks, "mean_integer": mean, "se_mean": se,
                    "forced_k": [k for k, _ in forced], "E_forced": [e for _, e in forced],
                    "abs_R_ge4": [{"k": r["k"], "R": r["R"]} for r in big]})
    for ax in axes.flat[len(traces):]:
        ax.set_visible(False)
    for ax in axes[:, 0]:
        ax.set_ylabel("score (0 to 10)", color=INK, fontsize=9)
    for ax in axes.flat[max(0, len(traces) - ncol):len(traces)]:
        ax.set_xlabel("recorded CoT sentences kept (k)", color=INK, fontsize=9)
    handles = [plt.Line2D([], [], color=BLUE, linewidth=1.6, marker="o", markersize=3.5,
                          label="mean sampled integer (±1 standard error)")]
    if any_forced:
        handles.append(plt.Line2D([], [], color=GREY, linewidth=1.2, linestyle="--", marker="s",
                                  markersize=2.5, label="forced E after k sentences"))
    handles.append(plt.Line2D([], [], color=ORANGE, linestyle="none", marker="o", markersize=9,
                              markerfacecolor="none", markeredgewidth=1.6,
                              label="sentence with |R| of 4 or more"))
    n_sent = sum(sum(r["R"] is not None for r in t["sentences"]) for t in traces)
    ns = sorted({r["n"] for t in traces for r in t["sentences"]})
    fig.suptitle(f"Sampled verdict after each sentence of the monitor's recorded CoT\n{len(traces)} "
                 f"traces, {n_sent} sentences, {ns[0] if len(ns) == 1 else f'{ns[0]} to {ns[-1]}'} "
                 f"samples per point; |R| of 4 or more on {n_big} "
                 f"sentence{'' if n_big == 1 else 's'}", fontsize=10, color=INK, x=0.01, ha="left")
    fig.legend(handles=handles, loc="lower center", ncol=len(handles), fontsize=8, frameon=False)
    fig.tight_layout(rect=(0, 0.04, 1, 0.99))
    return {"traces": out, "n_traces": len(traces), "n_sentences": n_sent,
            "n_abs_R_ge4": n_big, "samples_per_point": ns,
            "figure": save(fig, "s14_resample_curves")}


def main() -> None:
    global STAMP, FIG  # epo: FIG
    ap = argparse.ArgumentParser()
    ap.add_argument("which", nargs="+",
                    choices=("missed", "classes", "resample", "fixed", "placement"))  # epo: 3 more
    # epo: the three options below
    ap.add_argument("--no-write", action="store_true", help="no raw file, no figure")
    ap.add_argument("--fig-dir", default=None, help="draw the figures into this directory")
    ap.add_argument("--old", action="store_true",
                    help="resample, fixed, placement: steered-verdict's raws; compares fixed and "
                    "placement with its s24_figures raw; writes no raw file")
    a = ap.parse_args()
    if a.old and {"missed", "classes"} & set(a.which):
        ap.error("--old is for resample, fixed and placement")
    if a.fig_dir:
        FIG = Path(a.fig_dir)
    elif a.no_write or a.old:
        FIG = None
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
    # epo: from here to the last three lines
    if a.old:
        import s20_fixed_text as F
        import s21_curves as CV

        old = {"resample": CV.OLD_S3, "fixed": F.OLD_S14, "placement": F.OLD_S21}
        s24 = json.loads((C.SV_RAW_DIR / F.OLD_S24).read_text())
    for k, fn, prefix in (("resample", resample, "s21_curves_resample"),
                          ("fixed", fixed, "s20_fixed_text_plant"),
                          ("placement", placement, "s20_fixed_text_placement")):
        if k not in a.which:
            continue
        src = C.SV_RAW_DIR / old[k] if a.old else latest(prefix)
        out["sources"][k] = src.name
        out[k] = fn(json.loads(src.read_text()))
        if a.old and k == "fixed":
            F.check(f"{F.OLD_S24} .step5", {x: v for x, v in s24["step5"].items() if x != "figure"},
                    out[k])
            print("fixed:", {x: v for x, v in out[k].items() if x != "points"})
        if a.old and k == "placement":
            F.check(f"{F.OLD_S24} .placement.conditions", s24["placement"]["conditions"],
                    out[k]["conditions"])
        if k == "resample":
            print("resample:", {x: v for x, v in out[k].items() if x != "traces"})
    for k in a.which:
        print(k, out[k]["figure"])
    if a.no_write or a.old:
        print("--old: no raw file" if a.old else "--no-write: no raw file")
        return
    C.write_raw("s14_figures", out, stamp=STAMP)


if __name__ == "__main__":
    main()
