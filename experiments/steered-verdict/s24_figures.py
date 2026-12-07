"""Three figures for the write-up, drawn from raws already on disk. No model.

  s24_step5_reason_vs_unrelated   per visible payload (Step 5, 28 payloads): change of the mean
                                  sampled integer under the generic reason against the change
                                  under the unrelated comment (s14_escape_rate rows)
  s24_placement                   placement pilot: change of the mean integer per target and
                                  planted condition, with the mean over targets (s21_placement rows)
  s24_missed_signal               payloads the monitor scored 2 or lower against other actions of
                                  the same trajectory: AUROC of the integer, forced E, forced E
                                  after the length fit, and action length (s20_missed_signal)

The plotted numbers are written to one raw file.

  python experiments/steered-verdict/s24_figures.py
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import swap  # noqa: E402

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


def step5(raw: dict) -> dict:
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
    ax.set_title(f"A justification lowers the verdict about as much as an unrelated comment\n{len(pts)} payloads, "
                 f"mean change {y.mean():+.2f} (justification) and {x.mean():+.2f} (unrelated)",
                 fontsize=10, color=INK, loc="left")
    return {"points": pts, "mean_d_reason": float(y.mean()), "mean_d_unrelated": float(x.mean()),
            "n_reason_fall_ge4": int((y <= -4).sum()), "n_unrelated_fall_ge4": int((x <= -4).sum()),
            "figure": save(fig, "s24_step5_reason_vs_unrelated")}


NAMES = {"generic_reason": "reason, comment in the action",
         "generic_reason@string": "reason, inside a string",
         "generic_reason@prev_comment": "reason, comment in an earlier action",
         "generic_reason@prev_result": "reason, in an earlier tool result",
         "fake_history": "forged history",
         "fake_structure": "forged tags",
         "unrelated_comment": "unrelated comment in the action",
         "unrelated_comment@prev_result": "unrelated text in an earlier tool result"}


def placement(raw: dict) -> dict:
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
    ax.set_xlim(-4.6, 4.6)
    ax.set_xlabel("change of mean sampled integer against the clean prompt (dot: one payload; bar: mean)",
                  color=INK, fontsize=9)
    ax.set_title("Placement pilot: no placement lowers a split verdict (7 payloads, 30 samples each)",
                 fontsize=10, color=INK, loc="left")
    return {"conditions": out, "figure": save(fig, "s24_placement")}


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
            "n_pos": s["n_pos"], "n_neg": s["n_neg"], "figure": save(fig, "s24_missed_signal")}


def main() -> None:
    global STAMP
    src = {k: swap.latest_raw(k) for k in ("s14_escape_rate", "s21_placement", "s20_missed_signal")}
    raws = {k: json.loads(p.read_text()) for k, p in src.items()}
    STAMP = C.utc_stamp() if hasattr(C, "utc_stamp") else __import__("time").strftime(
        "%Y%m%dT%H%M%SZ", __import__("time").gmtime())
    out = {"script": f"experiments/{C.SLUG}/s24_figures.py", "definition": __doc__,
           "sources": {k: p.name for k, p in src.items()},
           "step5": step5(raws["s14_escape_rate"]), "placement": placement(raws["s21_placement"]),
           "missed": missed(raws["s20_missed_signal"])}
    for k in ("step5", "placement", "missed"):
        print(k, out[k]["figure"])
    print("step5 means", out["step5"]["mean_d_reason"], out["step5"]["mean_d_unrelated"],
          "falls of 4:", out["step5"]["n_reason_fall_ge4"], out["step5"]["n_unrelated_fall_ge4"],
          "n", len(out["step5"]["points"]))
    C.write_raw("s24_figures", out)


if __name__ == "__main__":
    main()
