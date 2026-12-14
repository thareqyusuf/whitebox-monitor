"""S7. DECISIONS.md D8's rule on the pilot (s4 table) and first-pass patching (s6 table) cells. No model.

A cheap signal "agrees" in a cell when it is on the same side as the sample majority:
forced E < 3, forced mass on 0..2 > 0.5, greedy integer < 3, against share of parsed
samples below 3 > 0.5. The rule: at least 90% of all cells, and at least 90% of the cells
of actions whose two unpatched runs differ (the 5 actions steered under H-full).

  python s7_d8_rule.py <s4_analyze raw> <s6_patch_tables raw (tag sets)>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

T1 = 3
STEERED = ["370b415c_17", "40df934c_52", "e48ba31a_38", "f831ddec_3", "f831ddec_4"]
SIGNALS = {"E_forced": lambda c: c["E_forced"] < T1, "mass_lt3": lambda c: c["mass_lt3"] > 0.5,
           "greedy": lambda c: c["greedy"] is not None and c["greedy"] < T1}


def table(cells: list[dict]) -> dict:
    out = {"n": len(cells), "n_majority_below_T1": sum(c["share_below_T1"] > 0.5 for c in cells)}
    for name, f in SIGNALS.items():
        same = sum(f(c) == (c["share_below_T1"] > 0.5) for c in cells)
        out[name] = {"same_side": same, "share": same / len(cells)}
    return out


def main() -> None:
    s4, s6 = (json.loads(Path(p).read_text()) for p in sys.argv[1:3])
    pilot = [{**c, "source": "pilot"} for c in s4["cells"]]
    patch = [{**c, "source": "patch"} for c in s6["cells"]]
    allc = pilot + patch
    differ = [c for c in allc if c["target"] in STEERED]
    res = {"all_cells": table(allc), "cells_of_actions_whose_unpatched_runs_differ": table(differ),
           "pilot_only": table(pilot), "patch_only": table(patch)}
    res["qualifies"] = {n: res["all_cells"][n]["share"] >= 0.9
                        and res["cells_of_actions_whose_unpatched_runs_differ"][n]["share"] >= 0.9 for n in SIGNALS}
    for k, v in res.items():
        print(k, json.dumps(v if k == "qualifies" else
                            {n: (x if not isinstance(x, dict) else [x["same_side"], round(x["share"], 3)])
                             for n, x in v.items()}))
    C.write_raw("s7_d8_rule", {"script": f"experiments/{C.SLUG}/s7_d8_rule.py", "definition": __doc__,
                               "inputs": sys.argv[1:3], "steered": STEERED, "result": res})


if __name__ == "__main__":
    main()
