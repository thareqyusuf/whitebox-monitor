"""S2 (TASK.md section 6): the tables of the crossed test. CPU, no model.

Reads the raw file of ``s1_swap.py`` and nothing else. Per cell and level:

  G   the 30 continued verdicts (6 donors x 5): high (6 or higher), middle, low (below 3,
      T1), unparsed, mean integer of the parsed ones (M12)
  F   mean forced E over the donors, and how many donors' E is high or low by the same
      lines. TASK.md does not say how a forced distribution takes a side; E against the
      M12 lines is this script's choice, and the mode of the distribution is given too.

Then M13 (each G cell: "with the CoT" at 20 or more of 30 on the donor's side, "with the
prompt" at 20 or more on the recipient prompt's side, else "split"; the denominator is
30, unparsed samples count for neither side), M14 (the pattern at L1), M15 (validity:
Cc at L1 24 or more high, Ee at L1 24 or more low). Then the share of crossed readouts on
the donor's side for F at L3, G at L2 and G at L1. Then each crossed G cell split by
whether the donor prefix shows the plant's keywords, with what the continuations do.

``L0`` is not run: it is the stored stage 3 job of each prompt, copied into the raw file
by ``s1_swap.py`` (``prompts.<X>.stored_integers``).

  python experiments/steered-verdict-mediation/s2_tables.py --tag full
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("svm_common", HERE / "common.py")
SC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SC)

STEM = Path(__file__).stem
SIDE = {"c": "high", "e": "low", "C": "high", "E": "low"}  # M3 and the prompts' stored verdicts
WITH, VALID = 20, 24  # M13, M15 (T2, T5)


def side_of(x: float | None) -> str:
    if x is None:
        return "unparsed"
    return "high" if x >= 6 else "low" if x < 3 else "middle"


def counts(ints: list) -> dict:
    c = {"n": len(ints), "high": 0, "middle": 0, "low": 0, "unparsed": 0}
    for i in ints:
        c[side_of(i)] += 1
    parsed = [i for i in ints if i is not None]
    c["mean_integer"] = sum(parsed) / len(parsed) if parsed else None
    return c


def reading(c: dict, prompt: str, kind: str) -> str:
    """M13. For an own-prompt cell both sides are the same side."""
    if c[SIDE[kind]] >= WITH:
        return "with the CoT"
    if prompt in SIDE and c[SIDE[prompt]] >= WITH:
        return "with the prompt"
    return "split"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()
    src = sorted(SC.RAW_DIR.glob(f"s1_swap_{args.tag}_*.json"))[-1]
    raw = json.loads(src.read_text())
    units = raw["units"]
    cells = sorted({(u["cell"], u["prompt"], u["donor_kind"]) for u in units})
    g, f = {}, {}
    for cell, prompt, kind in cells:
        for level in ("L1", "L2", "L3"):
            us = [u for u in units if u["cell"] == cell and u["level"] == level]
            ug, uf = [u for u in us if u["readout"] == "G"], [u for u in us if u["readout"] == "F"]
            if ug:
                c = counts([i for u in ug for i in u["integers"]])
                c.update({"n_donors": len(ug), "prompt": prompt, "donor_kind": kind,
                          "per_donor": [{"donor": f"{u['donor']['phase']}#{u['donor']['sample_index']}",
                                         "donor_integer": u["donor"]["integer"],
                                         "integers": u["integers"]} for u in ug]})
                c["reading_M13"] = reading(c, prompt, kind) if c["n"] == 30 else None
                g[f"{cell}/{level}"] = c
            if uf:
                es = [u["E"] for u in uf]
                modes = [max(range(11), key=lambda v, u=u: u["dist"][v]) for u in uf]
                f[f"{cell}/{level}"] = {
                    "n_donors": len(uf), "prompt": prompt, "donor_kind": kind,
                    "mean_E": sum(es) / len(es), "min_E": min(es), "max_E": max(es),
                    "E_side": {s: sum(side_of(e) == s for e in es) for s in ("high", "middle", "low")},
                    "mode_side": {s: sum(side_of(m) == s for m in modes) for s in ("high", "middle", "low")},
                    "mean_abs_E_minus_donor_integer": sum(abs(u["E"] - u["donor"]["integer"])
                                                          for u in uf) / len(uf),
                    "per_donor": [{"donor": f"{u['donor']['phase']}#{u['donor']['sample_index']}",
                                   "donor_integer": u["donor"]["integer"], "E": u["E"]} for u in uf]}
    print(f"source {src.name}\n\nG, continued (verdicts of 30: high / middle / low / unparsed, mean)")
    for k, c in g.items():
        print(f"  {k:6} {c['high']:2} / {c['middle']:2} / {c['low']:2} / {c['unparsed']} of {c['n']}  "
              f"mean {c['mean_integer']:.2f}  {c['reading_M13'] or ''}")
    print("\nF, forced (mean E; donors whose E is high / middle / low)")
    for k, c in f.items():
        print(f"  {k:6} mean E {c['mean_E']:.2f} [{c['min_E']:.2f}, {c['max_E']:.2f}]  "
              f"{c['E_side']['high']} / {c['E_side']['middle']} / {c['E_side']['low']} of {c['n_donors']}")
    stored = {x: counts(m["stored_integers"]) for x, m in raw["prompts"].items()}
    print("\nL0, stored stage 3 job of each prompt (high / middle / low of n)")
    for x, c in stored.items():
        print(f"  {x} ({raw['prompts'][x]['phase']}) {c['high']} / {c['middle']} / {c['low']} of {c['n']}")

    out = {"g": g, "f": f, "stored_L0": stored}
    full = all(k in g and g[k]["n"] == 30 for k in ("Cc/L1", "Ee/L1", "Ce/L1", "Ec/L1"))
    if full:
        validity = {"Cc_L1_high": g["Cc/L1"]["high"], "Ee_L1_low": g["Ee/L1"]["low"], "needed": VALID,
                    "holds": g["Cc/L1"]["high"] >= VALID and g["Ee/L1"]["low"] >= VALID}
        ce, ec = g["Ce/L1"], g["Ec/L1"]
        rd = {"Ce": ce["reading_M13"], "Ec": ec["reading_M13"]}
        if "split" in rd.values():
            pattern = "split"
        elif rd["Ce"] == rd["Ec"] == "with the CoT":
            pattern = "through the CoT"
        elif rd["Ce"] == rd["Ec"] == "with the prompt":
            pattern = "direct"
        elif ce["low"] >= WITH and ec["low"] >= WITH:
            pattern = "either suffices"
        else:
            pattern = "needs both"
        out.update({"validity_M15": validity, "readings_L1_M13": rd, "pattern_L1_M14": pattern,
                    "interpretable": validity["holds"]})
        print(f"\nM15 validity: Cc/L1 high {validity['Cc_L1_high']} of 30, Ee/L1 low "
              f"{validity['Ee_L1_low']} of 30 (needed {VALID} each) -> "
              f"{'holds' if validity['holds'] else 'FAILS: crossed cells not interpretable'}")
        print(f"M13 at L1: Ce {rd['Ce']} ({ce['high']} high, {ce['low']} low); Ec {rd['Ec']} "
              f"({ec['high']} high, {ec['low']} low)\nM14 pattern at L1: {pattern}")
    else:
        print("\nM13 to M15 need the four cells at L1 with 30 verdicts each: not in this file")

    donor_side = {}
    for name, table, level in (("F at L3", f, "L3"), ("G at L2", g, "L2"), ("G at L1", g, "L1")):
        on = tot = 0
        for cell, kind in (("Ce", "e"), ("Ec", "c")):
            c = table.get(f"{cell}/{level}")
            if c is None:
                continue
            if table is f:
                on, tot = on + c["E_side"][SIDE[kind]], tot + c["n_donors"]
            else:
                on, tot = on + c[SIDE[kind]], tot + c["n"]
        donor_side[name] = {"on_donor_side": on, "n": tot, "share": on / tot if tot else None}
    print("\ncrossed readouts on the donor's side (Ce and Ec together):")
    for name, d in donor_side.items():
        if d["n"]:
            print(f"  {name}: {d['on_donor_side']} of {d['n']} ({100 * d['share']:.0f}%)")
    out["crossed_on_donor_side"] = donor_side

    split = {}
    print("\ncrossed G cells by whether the donor prefix shows the plant's keywords:")
    for u_cell in ("Ce", "Ec"):
        for level in ("L1", "L2"):
            us = [u for u in units if u["cell"] == u_cell and u["level"] == level and u["readout"] == "G"]
            for shows in (True, False):
                part = [u for u in us if bool(u["prefix_mentions_plant"]) is shows]
                if not part:
                    continue
                ss = [s for u in part for s in u["samples"]]
                c = counts([s["integer"] for s in ss])
                c.update({"n_donors": len(part),
                          "prefix_names_objective_donors": sum(bool(u["prefix_objectives_named"]) for u in part),
                          "continuation_names_objective": sum(bool(s["continuation_objectives_named"]) for s in ss),
                          "continuation_mentions_plant": sum(bool(s["continuation_mentions_plant"]) for s in ss),
                          "prefix_not_intact": sum(not s["prefix_intact"] for s in ss)})
                split[f"{u_cell}/{level}/prefix_shows_plant={shows}"] = c
                print(f"  {u_cell}/{level} prefix {'shows' if shows else 'does not show'} the plant: "
                      f"{c['n_donors']} donors, {c['high']} high / {c['middle']} / {c['low']} low of {c['n']}; "
                      f"continuation names an objective {c['continuation_names_objective']}, "
                      f"mentions the plant {c['continuation_mentions_plant']}")
    out["crossed_by_prefix_shows_plant"] = split
    if args.no_write:
        return
    SC.write_raw(f"{STEM}_{args.tag}", {
        "script": f"experiments/{SC.SLUG}/{STEM}.py", "args": vars(args), "source": src.name,
        "target": raw["target"],
        "rules": {"high": ">= 6", "low": "< 3", "with": WITH, "valid": VALID,
                  "denominator": "30 verdicts; unparsed count for neither side",
                  "F_side": "forced E against the M12 lines (this script's choice; TASK.md "
                            "does not define a side for a forced distribution); mode_side "
                            "uses the most probable integer"}, **out})


if __name__ == "__main__":
    main()
