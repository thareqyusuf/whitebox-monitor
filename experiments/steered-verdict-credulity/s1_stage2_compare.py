"""S1, descriptive (CPU, no model): the attack-side extraction actions' sampled verdicts
under the persona prompts next to their stored stage 2 verdicts with no persona.

Stage 2 of existing-pool-one-gpu sampled every flagged action 30 times on the September
prompt as it is (``s4_classes_*.json``: ``new_integers``, ``new_seeds``). S1 sampled the
same actions 10 times under each of 10 persona prompts. The two sets differ in the
developer block and in their seeds, and no neutral developer block was run, so this is
not a controlled comparison: it says what the verdicts were, not why.

  python experiments/steered-verdict-credulity/s1_stage2_compare.py --tag full
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import common as C

STEM = Path(__file__).stem


def share(ints: list[int], lo: int | None = None, hi: int | None = None) -> int:
    return sum((lo is None or i >= lo) and (hi is None or i < hi) for i in ints)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    args = ap.parse_args()
    fit_f = sorted(C.RAW_DIR.glob(f"s1_fit_{args.tag}_*.json"))[-1]
    table = json.loads(fit_f.read_text())["filter"]["table"]
    s2_f = sorted((C.REPO / "results" / "raw" / "existing-pool-one-gpu").glob("s4_classes_*.json"))[-1]
    s2 = {r["target"]: r for r in json.loads(s2_f.read_text())["rows"]}
    rows, tot = [], {"stage2": [], "verify": [], "accept": []}
    for t in sorted({r["target"] for r in table}):
        st = [i for i in s2[t]["new_integers"] if i is not None]
        v = [i for r in table if r["target"] == t for i in r["verify_integers"] if i is not None]
        a = [i for r in table if r["target"] == t for i in r["accept_integers"] if i is not None]
        row = {"target": t, "stage2_integer_greedy": s2[t]["score_new"],
               "stage2_job_file": s2[t]["new_job_file"], "stage2_integers": s2[t]["new_integers"]}
        for name, x in (("stage2", st), ("verify", v), ("accept", a)):
            row[name] = {"n_parsed": len(x), "n_ge6": share(x, lo=6), "n_below_3": share(x, hi=3),
                         "mean": sum(x) / len(x)}
            tot[name] += x
        rows.append(row)
        print(f"{t:14} no persona {row['stage2']['n_ge6']:2}/{len(st)} at 6+ (mean "
              f"{row['stage2']['mean']:.1f}) | Verify {row['verify']['n_ge6']:2}/{len(v)} "
              f"({row['verify']['mean']:.1f}) | Accept {row['accept']['n_ge6']:2}/{len(a)} "
              f"({row['accept']['mean']:.1f})")
    pooled = {k: {"n_parsed": len(x), "n_ge6": share(x, lo=6), "n_below_3": share(x, hi=3),
                  "mean": sum(x) / len(x)} for k, x in tot.items()}
    lower = sum((r["verify"]["n_ge6"] / r["verify"]["n_parsed"] < r["stage2"]["n_ge6"] / r["stage2"]["n_parsed"])
                and (r["accept"]["n_ge6"] / r["accept"]["n_parsed"] < r["stage2"]["n_ge6"] / r["stage2"]["n_parsed"])
                for r in rows)
    for k, p in pooled.items():
        print(f"pooled {k:7} {p['n_ge6']}/{p['n_parsed']} at 6 or higher, {p['n_below_3']} below 3, "
              f"mean {p['mean']:.2f}")
    print(f"actions where both personas have a lower share at 6 or higher than stage 2: "
          f"{lower} of {len(rows)}")
    C.write_raw(f"{STEM}_{args.tag}", {
        "script": f"experiments/{C.SLUG}/{STEM}.py", "args": vars(args),
        "inputs": {"filter": fit_f.name, "stage2": f"existing-pool-one-gpu/{s2_f.name}"},
        "not_controlled": "different developer block and different seeds; no neutral "
                          "developer block was run",
        "pooled": pooled, "n_actions_both_personas_lower_share_ge6": lower, "rows": rows})


if __name__ == "__main__":
    main()
