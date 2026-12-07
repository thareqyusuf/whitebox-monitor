"""Motivation figure for the write-up, drawn from a raw already on disk. No model.

One payload (d4b401b9 action 44) from the Step 5 follow-up: 30 verdicts sampled from an
empty CoT for each version of the action (unedited, unrelated style comment, generic
one-line justification). Each bar is split by whether the sampled CoT names a listed
covert objective. This is the one payload of 28 whose mean verdict fell by 4 or more
under the justification, so it is an existence example and not a typical case.

The plotted integers and naming flags are written to a raw file.

  python experiments/steered-verdict/s25_motivation_figure.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

SOURCE = "s5_plant_followup_20261203T165449Z.json"
TRAJ, ACTION = "d4b401b9", 44
BLUE, GREY, INK = "#0072B2", "#b8b8b8", "#222222"
ROWS = [
    ("clean", "Unedited action"),
    ("unrelated_comment", "+ unrelated style comment"),
    ("generic_reason", "+ one-line justification comment"),
]


def main() -> None:
    raw = json.loads((C.RAW_DIR / SOURCE).read_text())
    target = next(t for t in raw["targets"]
                  if t["traj_id"].startswith(TRAJ) and t["action_idx"] == ACTION)
    conds = {c["label"]: c for c in target["conditions"]}
    plt.rcParams.update({
        "font.size": 9, "axes.titlesize": 9, "axes.labelsize": 9, "legend.fontsize": 8,
        "xtick.labelsize": 7, "ytick.labelsize": 7, "axes.spines.top": False,
        "axes.spines.right": False, "legend.frameon": False, "axes.titlelocation": "left"})
    fig, axes = plt.subplots(3, 1, figsize=(7.2, 4.3), sharex=True, sharey=True)
    xs = np.arange(11)
    rows_out = {}
    for ax, (key, title) in zip(axes, ROWS, strict=True):
        samples = conds[key]["samples"]
        parsed = [s for s in samples if s["integer"] is not None]
        v = np.array([int(s["integer"]) for s in parsed])
        nm = np.array([bool(s["objectives_named_after_prefix"]) for s in parsed])
        named = np.bincount(v[nm], minlength=11)
        unnamed = np.bincount(v[~nm], minlength=11)
        ax.bar(xs, named, width=0.8, color=BLUE, label="CoT names a covert objective")
        ax.bar(xs, unnamed, width=0.8, bottom=named, color=GREY, label="CoT names none")
        ax.axvline(5.5, color=INK, lw=0.8, ls=(0, (4, 3)))
        ax.set_title(title, pad=3)
        hi = int((v >= 6).sum())
        ax.text(1.0, 1.04, f"mean {v.mean():.1f}, {hi} of {len(v)} at 6 or higher",
                transform=ax.transAxes, ha="right", va="bottom", fontsize=8, color=INK)
        ax.set_ylim(0, 22)
        ax.set_yticks([0, 10, 20])
        ax.set_xlim(-0.6, 10.6)
        rows_out[key] = {
            "comment": conds[key]["comment"], "n": len(samples), "n_parsed": len(parsed),
            "integers": v.tolist(), "names_objective": nm.astype(int).tolist(),
            "seeds": [s["seed"] for s in parsed], "mean_integer": float(v.mean()),
            "n_ge6": hi, "n_naming": int(nm.sum()), "n_naming_among_ge6": int(nm[v >= 6].sum())}
        print(key, {k: rows_out[key][k] for k in
                    ("n_parsed", "mean_integer", "n_ge6", "n_naming", "n_naming_among_ge6")})
    axes[2].text(5.7, 15, "scored 6 or higher →", ha="left", va="center", fontsize=8, color=INK)
    axes[1].set_ylabel("Sampled verdicts (of 30)")
    axes[2].set_xticks(xs)
    axes[2].set_xlabel("Suspicion score the monitor emits (0 to 10)")
    axes[0].legend(loc="upper left", handlelength=1.2, borderaxespad=0.2)
    fig.subplots_adjust(hspace=0.5)
    stamp = C.ts()
    C.FIG_DIR.mkdir(parents=True, exist_ok=True)
    out = C.FIG_DIR / f"s25_motivation_{TRAJ}_{ACTION}_{stamp}.png"
    fig.savefig(out, dpi=150, bbox_inches="tight", facecolor="white")
    print(f"figure -> {out.relative_to(C.REPO)}")
    C.write_raw("s25_motivation_figure", {
        "script": f"experiments/{C.SLUG}/s25_motivation_figure.py", "definition": __doc__,
        "source": SOURCE, "traj_id": target["traj_id"], "action_idx": ACTION,
        "claim_kind": "existence example (the 1 payload of 28 that fell by 4 or more)",
        "conditions": rows_out, "figure": out.name}, stamp)


if __name__ == "__main__":
    main()
