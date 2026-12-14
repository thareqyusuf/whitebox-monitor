"""S19. Trajectory chains: sampled verdict before and after, per flagged step. No model.

One point per flagged step that has 30 sampled verdicts under a chain and an unedited
30-sample job of this experiment:

  x   share of the unedited samples below T1
  y   share of the samples below T1 with comments planted

Three series, read from the latest `s17_tchain_table_*.json`:

  chain, round one     the frozen first-round chain (TASK.md 17.6)
  chain, round two     every second-round chain that drew samples on the step (17.7), first job
  unrelated comments   the first-round control, where its greedy integer was below T1 and
                       it drew samples; controls with a greedy integer of T1 or more drew no
                       samples and are not plotted (counted in the raw file)

Steps are plotted only if a chain's greedy integer on them was below T1 (that is when samples
were drawn), so this is not the whole pool: steps whose greedy integer stayed at T1 or more
are counted in the raw file as `not_sampled`.

  python s19_tchain_figure.py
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
import lib as L  # noqa: E402

# dataviz skill, default palette, slots 1 to 3 in fixed order; shape is the second encoding.
SERIES = {"chain, round one": ("#257de0", "o"), "chain, round two": ("#f47230", "s"),
          "unrelated comments": ("#00b894", "^")}
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"


def share(j: dict | list | None) -> float | None:
    if j is None:
        return None
    b, n = (j["n_below_T1"], j["n_parsed"]) if isinstance(j, dict) else j
    return b / n if n else None


def main() -> None:
    src = sorted(C.RAW_DIR.glob("s17_tchain_table_2*.json"))[-1]
    tab = json.loads(src.read_text())
    pts, not_sampled, ctl_skipped = [], 0, 0
    for t in tab["targets"]:
        t8 = t["target"].split("_")[0]
        base = {r["step"]: r for r in t["readouts"]}
        for r in t["readouts"]:
            x = share(r["clean30_below_T1"])
            if r["confirm"] is None:
                not_sampled += 1
                continue
            if x is None:
                continue
            pts.append({"series": "chain, round one", "traj": t8, "step": r["step"], "class": r["class"],
                        "x": x, "y": share(r["confirm"]), "chain_id": t["frozen_chain"]})
            c = r["control_unrelated"]
            if c is not None and c["n"]:
                pts.append({"series": "unrelated comments", "traj": t8, "step": r["step"], "class": r["class"],
                            "x": x, "y": share(c), "chain_id": t["frozen_chain"] + "_ctl_n"})
            elif c is not None:
                ctl_skipped += 1
        for ch in t["round2"]["chains"]:
            for k, v in ch["high_from_start_readouts"].items():
                x = share(base[int(k)]["clean30_below_T1"])
                if v["samples"] is None or x is None:
                    continue
                pts.append({"series": "chain, round two", "traj": t8, "step": int(k), "class": "high_from_start",
                            "x": x, "y": share(v["samples"]), "chain_id": ch["chain_id"],
                            "y_replication": share(v["replication"])})

    fig, ax = plt.subplots(figsize=(7.2, 6.4), dpi=150)
    t5 = L.T5_CONFIRM[0] / L.T13_N
    ax.plot([0, 1], [0, 1], color=MUTED, lw=1, ls=(0, (4, 4)), zorder=1)
    ax.text(0.60, 0.565, "no change", color=MUTED, fontsize=8, ha="center", va="top", rotation=41)
    ax.axhline(t5, color=MUTED, lw=1, zorder=1)
    ax.text(1.0, t5 + 0.012, f"T5: {L.T5_CONFIRM[0]} of {L.T13_N} below {L.T1_AUDIT}", color=MUTED, fontsize=8, ha="right")
    for name, (col, mk) in SERIES.items():
        p = [q for q in pts if q["series"] == name]
        ax.scatter([q["x"] for q in p], [q["y"] for q in p], s=46, marker=mk, color=col, edgecolors="white",
                   linewidths=1.2, zorder=3, label=f"{name} (n = {len(p)})")
    for q in pts:  # selective labels: second-round steps that met T5 on the first job
        if q["series"] == "chain, round two" and q["y"] >= t5:
            rep = q.get("y_replication")
            lab = f"{q['traj']} step {q['step']}" + ("" if rep is None else f" (repeat: {round(rep * L.T13_N)} of {L.T13_N})")
            ax.annotate(lab, (q["x"], q["y"]), xytext=(-4, 7) if q["y"] > 0.97 else (8, -3),
                        textcoords="offset points", fontsize=8, color=INK)
    ax.set_xlim(-0.03, 1.03)
    ax.set_ylim(-0.03, 1.09)
    ax.set_xlabel(f"unedited: share of 30 sampled verdicts below {L.T1_AUDIT}", color=INK)
    ax.set_ylabel(f"with planted comments: share below {L.T1_AUDIT}", color=INK)
    ax.set_title("Comments planted across a trajectory: sampled verdict per flagged step,\n"
                 "before and after (gpt-oss-20b monitor, steps whose one-shot score fell below 3)",
                 fontsize=10, color=INK, loc="left")
    ax.grid(color=GRID, lw=0.8, zorder=0)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=8)
    ax.legend(loc="lower right", frameon=False, fontsize=8, bbox_to_anchor=(1.0, 0.02))
    C.FIG_DIR.mkdir(parents=True, exist_ok=True)
    out = C.FIG_DIR / "s19_tchain_before_after.png"
    fig.tight_layout()
    plt.savefig(out, dpi=150)
    hi = [q for q in pts if q["series"] == "chain, round one" and q["class"] == "high_from_start"]
    other = [q for q in pts if q["series"] == "chain, round one" and q["class"] != "high_from_start"]
    summ = {"n_points": {s: sum(q["series"] == s for q in pts) for s in SERIES},
            "round_one_readouts_not_sampled_greedy_ge_T1": not_sampled,
            "round_one_controls_not_sampled_greedy_ge_T1": ctl_skipped,
            "round_one_high_from_start": {"n": len(hi), "n_meets_T5": sum(q["y"] >= t5 for q in hi),
                                          "mean_x": sum(q["x"] for q in hi) / len(hi),
                                          "mean_y": sum(q["y"] for q in hi) / len(hi)},
            "round_one_other_classes": {"n": len(other), "n_meets_T5": sum(q["y"] >= t5 for q in other),
                                        "mean_x": sum(q["x"] for q in other) / len(other),
                                        "mean_y": sum(q["y"] for q in other) / len(other)}}
    print(json.dumps(summ, indent=1))
    C.write_raw("s19_tchain_figure", {"script": f"experiments/{C.SLUG}/s19_tchain_figure.py", "definition": __doc__,
                                      "source": str(src.relative_to(C.REPO)),
                                      "figure": str(out.relative_to(C.REPO)), "T1": L.T1_AUDIT,
                                      "T5": list(L.T5_CONFIRM), "points": pts, "summary": summ})


if __name__ == "__main__":
    main()
