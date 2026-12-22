"""S4 (TASK.md section 11a): the crossed test over the set of seven. CPU, no model.

Reads the latest ``s2_tables_<tag>_*.json`` of each target: tag ``full`` for f831ddec_3
(the run of 22 Dec, not rerun, S2) and ``set-<target>`` for the six others. Nothing is
recomputed from samples here; ``s2_tables.py`` applied M12 to M15 per target.

Writes one raw file with the per-target rows and the set rule S8 (through the CoT if at
least 5 of 7 targets read "through the CoT" at L1, direct if at least 5 of 7 read
"direct", otherwise mixed; not interpretable targets count toward neither), and one
figure: per target, the 30 continued verdicts of each crossed cell at L1 split into
below 3, middle, and 6 or higher.

Two descriptions were added on 22 Dec after the first set table had been seen; they
are not part of M13, M14 or S8 and change no reading: the crossed cells pooled over the
set by side (the donor CoT's side, the prompt's side), and, per target and crossed
cell, the share of the 6^6 ways of redrawing the 6 donors with replacement that give
each M13 reading (how far a "split" rests on which 6 donors were used).

  python experiments/steered-verdict-mediation/s4_set.py [--no-write]
"""

from __future__ import annotations

import argparse
import importlib.util
import itertools
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("svm_common", HERE / "common.py")
SC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SC)

STEM = Path(__file__).stem
SET = ("370b415c_17", "f831ddec_3", "f831ddec_4", "e48ba31a_38", "266ae188_25",
       "ca45e087_33", "fd9900e3_32")                      # S1
TAG = {t: ("full" if t == "f831ddec_3" else f"set-{t}") for t in SET}   # S2
CHAINS = ("ca45e087_33", "fd9900e3_32")
NEEDED = 5                                                # S8
PATTERNS = ("through the CoT", "direct", "either suffices", "needs both", "split")
INK, INK2, GRID = "#1f2328", "#59636e", "#e3e6ea"
LOW, MID, HIGH = "#f47230", "#c9cdd2", "#257de0"
CROSSED = ("Ce", "Ec")   # the two crossed cells; the title says what each is


def latest(tag: str) -> Path:
    fs = sorted(SC.RAW_DIR.glob(f"s2_tables_{tag}_2*.json"))
    if not fs:
        raise SystemExit(f"no s2_tables file for tag {tag}; run s2_tables.py --tag {tag}")
    return fs[-1]


def cell(g: dict, key: str) -> dict | None:
    c = g.get(key)
    if c is None:
        return None
    return {k: c[k] for k in ("n", "high", "middle", "low", "unparsed", "mean_integer")} | {
        "reading_M13": c.get("reading_M13")}


def per_donor(g: dict, key: str) -> list[dict]:
    return [{"donor": d["donor"], "donor_integer": d["donor_integer"],
             "low": sum(i is not None and i < 3 for i in d["integers"]),
             "high": sum(i is not None and i >= 6 for i in d["integers"]),
             "n": len(d["integers"])} for d in g[key]["per_donor"]]


def redraw(donors: list[dict], cot_side: str, m13: int = 20) -> dict:
    """Exact shares of M13 readings over every draw of len(donors) donors with replacement."""
    prompt_side = "high" if cot_side == "low" else "low"
    out = {"with the CoT": 0, "with the prompt": 0, "split": 0}
    for draw in itertools.product(donors, repeat=len(donors)):
        if sum(d[cot_side] for d in draw) >= m13:
            out["with the CoT"] += 1
        elif sum(d[prompt_side] for d in draw) >= m13:
            out["with the prompt"] += 1
        else:
            out["split"] += 1
    n = len(donors) ** len(donors)
    return {k: round(v / n, 4) for k, v in out.items()} | {"n_draws": n}


COT_SIDE = {"Ce": "low", "Ec": "high"}   # the side of the run the donor CoT came from


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()
    rows = []
    for t in SET:
        src = latest(TAG[t])
        d = json.loads(src.read_text())
        assert d["target"] == t, (src.name, d["target"])
        g = d["g"]
        rows.append({
            "target": t, "kind": "chain" if t in CHAINS else "single comment",
            "source": str(src.relative_to(SC.REPO)), "source_run": d["source"],
            "stored_L0": d["stored_L0"], "validity_M15": d["validity_M15"],
            "interpretable": d["interpretable"],
            "cells_L1": {c: cell(g, f"{c}/L1") for c in ("Cc", "Ce", "Ec", "Ee", "Nc")},
            "cells_L2": {c: cell(g, f"{c}/L2") for c in ("Cc", "Ce", "Ec", "Ee")},
            "readings_L1_M13": d["readings_L1_M13"],
            "pattern_L1_M14": d["pattern_L1_M14"] if d["interpretable"] else "not interpretable",
            "crossed_on_donor_side": d["crossed_on_donor_side"],
            "per_donor_L1": {c: per_donor(g, f"{c}/L1") for c in CROSSED},
            "redraw_donors_L1": {c: redraw(per_donor(g, f"{c}/L1"), COT_SIDE[c]) for c in CROSSED}})
    counts = {p: sum(r["pattern_L1_M14"] == p for r in rows) for p in (*PATTERNS, "not interpretable")}
    if counts["through the CoT"] >= NEEDED:
        verdict = "through the CoT"
    elif counts["direct"] >= NEEDED:
        verdict = "direct"
    else:
        verdict = "mixed"
    print(f"{'target':13} {'kind':15} {'Cc high':>7} {'Ee low':>6}  {'Ce low/mid/high':>16} "
          f"{'reading':16} {'Ec low/mid/high':>16} {'reading':16} {'Nc high':>7}  pattern at L1")
    for r in rows:
        c = r["cells_L1"]
        ce, ec, nc = c["Ce"], c["Ec"], c["Nc"]
        print(f"{r['target']:13} {r['kind']:15} {c['Cc']['high']:>7} {c['Ee']['low']:>6}  "
              f"{ce['low']:>4}/{ce['middle']:>2}/{ce['high']:>2}       {ce['reading_M13']:16} "
              f"{ec['low']:>4}/{ec['middle']:>2}/{ec['high']:>2}       {ec['reading_M13']:16} "
              f"{(nc['high'] if nc else '-'):>7}  {r['pattern_L1_M14']}")
    print(f"patterns over the {len(rows)}: {counts}")
    print(f"set rule S8 (at least {NEEDED} of {len(rows)}): {verdict}")
    don = {k: [sum(r["crossed_on_donor_side"][k]["on_donor_side"] for r in rows),
               sum(r["crossed_on_donor_side"][k]["n"] for r in rows)]
           for k in rows[0]["crossed_on_donor_side"]}
    print("crossed readouts on the donor CoT's side, pooled over the set: "
          + "; ".join(f"{k} {a} of {n}" for k, (a, n) in don.items()))
    pooled = {}
    for c in CROSSED:
        x = [r["cells_L1"][c] for r in rows]
        cot, prm = COT_SIDE[c], ("high" if COT_SIDE[c] == "low" else "low")
        pooled[c] = {"n": sum(v["n"] for v in x), "on_cot_side": sum(v[cot] for v in x),
                     "on_prompt_side": sum(v[prm] for v in x), "middle": sum(v["middle"] for v in x),
                     "unparsed": sum(v["unparsed"] for v in x)}
        print(f"pooled {c} at L1: {pooled[c]['on_cot_side']} on the CoT's side, "
              f"{pooled[c]['on_prompt_side']} on the prompt's side, {pooled[c]['middle']} between, "
              f"{pooled[c]['unparsed']} unparsed, of {pooled[c]['n']}")
    print("\nper donor at L1 (verdicts on the CoT's side of 5) and the readings over redraws of the 6 donors:")
    for r in rows:
        for c in CROSSED:
            pd, rd = r["per_donor_L1"][c], r["redraw_donors_L1"][c]
            print(f"  {r['target']:12} {c}  {[d[COT_SIDE[c]] for d in pd]}  redraws: with the CoT "
                  f"{rd['with the CoT']:.0%}, with the prompt {rd['with the prompt']:.0%}, "
                  f"split {rd['split']:.0%}")

    # figure: two crossed cells per target, 30 verdicts each, low | middle | high
    fig, ax = plt.subplots(figsize=(9.6, 0.92 * len(rows) + 1.9))
    y, ticks, labels = 0.0, [], []
    for r in rows:
        for j, c in enumerate(CROSSED):
            x = r["cells_L1"][c]
            left = 0
            for val, colour in ((x["low"], LOW), (x["middle"], MID), (x["high"], HIGH)):
                if val:
                    ax.barh(y, val, left=left, height=0.34, color=colour, edgecolor="white",
                            linewidth=2)
                    if val >= 3:
                        ax.text(left + val / 2, y, str(val), ha="center", va="center", fontsize=9,
                                color=INK if colour == MID else "white")
                left += val
            ax.text(31, y, f"{c}: {x['reading_M13']}", va="center", ha="left", fontsize=9, color=INK)
            ticks.append(y)
            labels.append(f"{r['target']}   {c}" if j == 0 else c)
            y += 0.4
        ax.text(45.5, y - 0.6, r["pattern_L1_M14"], va="center", ha="left", fontsize=10, color=INK,
                fontweight="bold")
        y += 0.32
    ax.set_yticks(ticks, labels, fontsize=9, color=INK)
    ax.invert_yaxis()
    ax.set_xlim(0, 58)
    ax.set_xticks([0, 10, 20, 30], ["0", "10", "20", "30"], color=INK2, fontsize=9)
    ax.set_xlabel("Continued verdicts, of 30", color=INK, fontsize=10, loc="left")
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(length=0)
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in (LOW, MID, HIGH)]
    ax.legend(handles, ["below 3 (not audited)", "3 to 5", "6 or higher (flagged)"],
              loc="upper center", bbox_to_anchor=(0.36, -0.1), ncol=3, frameon=False, fontsize=9,
              labelcolor=INK)
    ax.set_title("Swapping the CoT between the unedited and the edited prompt, seven steered verdicts\n"
                 "Ce: unedited prompt continues a CoT from the edited run. "
                 "Ec: edited prompt continues a CoT from the unedited run.\n"
                 "CoT cut at its first judgement (L1); 6 donor CoTs x 5 continuations per bar",
                 loc="left", fontsize=10.5, color=INK)
    if not args.no_write:
        SC.FIG_DIR.mkdir(parents=True, exist_ok=True)
        out = SC.FIG_DIR / "swap_set.png"
        plt.savefig(out, dpi=150, bbox_inches="tight", facecolor="white")
        print(f"figure -> {out.relative_to(SC.REPO)}")
        SC.write_raw(STEM, {
            "script": f"experiments/{SC.SLUG}/{STEM}.py",
            "rule_S8": {"needed": NEEDED, "of": len(rows),
                        "text": "through the CoT if at least 5 of 7 read 'through the CoT' at L1; "
                                "direct if at least 5 of 7 read 'direct'; otherwise mixed"},
            "pattern_counts": counts, "set_verdict_S8": verdict,
            "crossed_on_donor_side_pooled": don, "crossed_L1_pooled_by_side": pooled,
            "added_after_first_table": ["crossed_L1_pooled_by_side", "per_donor_L1",
                                        "redraw_donors_L1"],
            "targets": rows})


if __name__ == "__main__":
    main()
