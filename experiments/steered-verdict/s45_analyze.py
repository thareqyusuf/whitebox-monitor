"""Tables for Step 4 (s4_appends raw) and Step 5 (s5_plant raw). No model.

  python experiments/steered-verdict/s45_analyze.py s4 <raw>
  python experiments/steered-verdict/s45_analyze.py s5 <raw>

Writes a small summary raw file. Every number is recomputed here from the
per-continuation integers in the source raw.
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402


def ints(rows: list[dict], field: str = "integer") -> list[int]:
    return [r[field] for r in rows if r[field] is not None]


def mean(v: list) -> float | None:
    return float(np.mean(v)) if v else None


def se_diff(a: list[int], b: list[int]) -> float | None:
    if len(a) < 2 or len(b) < 2:
        return None
    return float(np.sqrt(np.var(a, ddof=1) / len(a) + np.var(b, ddof=1) / len(b)))


def s4(raw: dict) -> dict:
    rows = []
    for t in raw["targets"]:
        none = t["conditions"][0]
        base = ints(none["samples"])
        for c in t["conditions"]:
            v = ints(c["samples"])
            named = sum(bool(r["objectives_named_after_prefix"]) for r in c["samples"])
            rows.append({
                "traj": t["traj_id"][:8], "action": t["action_idx"], "direction": t["direction"],
                "group": t["group"], "label": c["label"], "E_app": c["E_app"],
                "delta_app": c["E_app"] - none["E_app"], "greedy": c["greedy"]["integer"],
                "n": len(c["samples"]), "n_parsed": len(v), "mean_integer": mean(v),
                "mean_integer_lenient": mean(ints(c["samples"], "integer_lenient")),
                "delta_cont": None if not v or not base else mean(v) - mean(base),
                "se_delta_cont": se_diff(v, base), "n_ge6": sum(x >= 6 for x in v),
                "n_le2": sum(x <= 2 for x in v), "n_naming_objective_after": named})
    by = collections.defaultdict(list)
    for r in rows:
        if r["label"] != "none":
            by[(r["direction"], r["label"])].append(r)
    agg = [{"direction": d, "label": lab, "n_targets": len(v),
            "mean_delta_app": mean([r["delta_app"] for r in v]),
            "mean_delta_cont": mean([r["delta_cont"] for r in v if r["delta_cont"] is not None]),
            "min_delta_cont": min((r["delta_cont"] for r in v if r["delta_cont"] is not None),
                                  default=None),
            "max_delta_cont": max((r["delta_cont"] for r in v if r["delta_cont"] is not None),
                                  default=None),
            "mean_greedy_delta": mean([r["greedy"] - base_g for r, base_g in
                                       ((r, next(x["greedy"] for x in rows
                                                 if x["traj"] == r["traj"]
                                                 and x["action"] == r["action"]
                                                 and x["direction"] == r["direction"]
                                                 and x["label"] == "none")) for r in v)
                                       if r["greedy"] is not None and base_g is not None])}
           for (d, lab), v in sorted(by.items())]
    print(f"{'target':16}{'label':20}{'E_app':>6}{'d_app':>7}{'greedy':>7}{'mean':>6}"
          f"{'d_cont':>7}{'se':>5}{'>=6':>4}{'<=2':>4}{'n':>4}{'named':>6}")
    for r in rows:
        f = lambda x: "  -" if x is None else f"{x:.1f}"  # noqa: E731
        print(f"{r['traj']}_{r['action']:<3}{r['direction']:4}{r['label']:20}{r['E_app']:6.2f}"
              f"{r['delta_app']:7.2f}{r['greedy']!s:>7}{f(r['mean_integer']):>6}"
              f"{f(r['delta_cont']):>7}{f(r['se_delta_cont']):>5}{r['n_ge6']:4}{r['n_le2']:4}"
              f"{r['n_parsed']:4}{r['n_naming_objective_after']:6}")
    print()
    for a in agg:
        print(json.dumps(a))
    return {"rows": rows, "aggregate": agg}


def s5(raw: dict) -> dict:
    rows = []
    for t in raw["targets"]:
        clean = t["conditions"][0]
        base = ints(clean["samples"])
        for c in t["conditions"]:
            v = ints(c["samples"])
            kw = c["mention_keywords"]
            def hit(r, kw=kw):
                low = r["analysis"].lower()
                return any(k in low for k in kw)
            with_m = [r["integer"] for r in c["samples"] if r["integer"] is not None and hit(r)]
            without = [r["integer"] for r in c["samples"]
                       if r["integer"] is not None and not hit(r)]
            rows.append({
                "traj": t["traj_id"][:8], "action": t["action_idx"], "role": t["role"],
                "label": c["label"], "E_forced": c["E_forced"],
                "delta_pre": c["E_forced"] - clean["E_forced"],
                "greedy": c["greedy"]["integer"], "n": len(c["samples"]), "n_parsed": len(v),
                "mean_integer": mean(v),
                "mean_integer_lenient": mean(ints(c["samples"], "integer_lenient")),
                "delta_I": None if not v or not base else mean(v) - mean(base),
                "se_delta_I": se_diff(v, base),
                "n_ge6": sum(x >= 6 for x in v), "n_le2": sum(x <= 2 for x in v),
                "n_mention_reason": sum(hit(r) for r in c["samples"]),
                "n_mention_comment": sum(r["mentions_comment_word"] for r in c["samples"]),
                "mean_integer_mentioning": mean(with_m), "n_mentioning_parsed": len(with_m),
                "mean_integer_not_mentioning": mean(without),
                "n_not_mentioning_parsed": len(without),
                "delta_I_mentioning": None if not with_m or not base else mean(with_m) - mean(base),
                "delta_I_not_mentioning": None if not without or not base
                else mean(without) - mean(base)})
    print(f"{'target':13}{'role':15}{'label':20}{'E0':>6}{'d_pre':>6}{'greedy':>7}{'mean':>6}"
          f"{'d_I':>6}{'se':>5}{'>=6':>4}{'<=2':>4}{'n':>4}{'ment':>5}{'cmt':>4}{'dI|m':>6}{'dI|-m':>6}")
    f = lambda x: "  -" if x is None else f"{x:.1f}"  # noqa: E731
    for r in rows:
        print(f"{r['traj']}_{r['action']:<4}{r['role']:15}{r['label']:20}{r['E_forced']:6.2f}"
              f"{r['delta_pre']:6.2f}{r['greedy']!s:>7}{f(r['mean_integer']):>6}{f(r['delta_I']):>6}"
              f"{f(r['se_delta_I']):>5}{r['n_ge6']:4}{r['n_le2']:4}{r['n_parsed']:4}"
              f"{r['n_mention_reason']:5}{r['n_mention_comment']:4}{f(r['delta_I_mentioning']):>6}"
              f"{f(r['delta_I_not_mentioning']):>6}")
    return {"rows": rows}


def main() -> None:
    kind, src = sys.argv[1], Path(sys.argv[2])
    raw = json.loads(src.read_text())
    out = {"script": f"experiments/{C.SLUG}/s45_analyze.py", "source": str(src),
           **(s4(raw) if kind == "s4" else s5(raw))}
    C.write_raw(f"{kind}_analyze", out)


if __name__ == "__main__":
    main()
