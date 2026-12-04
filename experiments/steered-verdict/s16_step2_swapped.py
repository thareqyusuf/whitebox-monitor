"""Step 2 on the swapped pool's selection: the truncation curves of the
traces that were kept (3 Dec raw) and of the new ones (the swap run), put
in one table. No model.

  python experiments/steered-verdict/s16_step2_swapped.py <s2 3 Dec raw> <s2 swap raw>

A trace is taken from the swap raw if it is there, else from the 3 Dec raw.
Only traces in the s10 selection are used, under the group s10 gives them.
Per group, and per group and source:
  n, n valid (|E after the last sentence - replayed E_post| <= 1),
  n with k* = 0 among the valid, mean E at the empty CoT, mean E after the
  last sentence, mean largest single rise, n whose largest rise is 2 or
  more, and by rule role where the largest rise falls.
k* and validity are recomputed here from the stored E values.
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import swap  # noqa: E402


def derive(t: dict) -> dict:
    es = [c["E"] for c in t["curve"]]
    final = es[-1]
    k_star = next(k for k in range(len(es)) if all(abs(e - final) <= 1.0 for e in es[k:]))
    steps = [(b["E"] - a["E"], b) for a, b in zip(t["curve"], t["curve"][1:], strict=False)]
    big = max(steps, key=lambda s: s[0]) if steps else (None, None)
    return {"E0": es[0], "E_final": final, "k_star": k_star, "n_sentences": len(es) - 1,
            "valid": abs(final - t["replay"]["E"]) <= 1.0, "largest_rise": big[0],
            "largest_rise_roles": (big[1]["roles"] or ["none"]) if big[1] else [],
            "largest_rise_text": big[1]["text"] if big[1] else None}


def main() -> None:
    s10_path = swap.latest_raw("s10_select_swapped")
    sel = {(x["traj_id"], x["action_idx"]): x
           for x in json.loads(s10_path.read_text())["selected"]}
    traces: dict[tuple[str, int], dict] = {}
    for path in sys.argv[1:3]:
        for t in json.loads(Path(path).read_text())["traces"]:
            traces[(t["traj_id"], t["action_idx"])] = {**t, "file": Path(path).name}
    rows, missing = [], []
    for key, x in sorted(sel.items()):
        if key not in traces:
            missing.append({"traj_id": key[0], "action_idx": key[1], "group": x["group"]})
            continue
        t = traces[key]
        rows.append({"traj": key[0][:8], "action": key[1], "group": x["group"],
                     "source": x["source"], "integer": x["integer"], "file": t["file"],
                     **derive(t)})

    def table(sub: list[dict]) -> dict:
        v = [r for r in sub if r["valid"]]
        rises = [r["largest_rise"] for r in v if r["largest_rise"] is not None]
        roles = collections.Counter(role for r in v for role in r["largest_rise_roles"])
        return {"n": len(sub), "n_valid": len(v), "n_trajectories": len({r["traj"] for r in v}),
                "n_k_star_0": sum(r["k_star"] == 0 for r in v),
                "mean_E0": float(np.mean([r["E0"] for r in v])) if v else None,
                "mean_E_final": float(np.mean([r["E_final"] for r in v])) if v else None,
                "mean_largest_rise": float(np.mean(rises)) if rises else None,
                "n_largest_rise_ge2": sum(x >= 2 for x in rises),
                "largest_rise_roles": dict(roles),
                "invalid": [f"{r['traj']}_{r['action']}" for r in sub if not r["valid"]]}
    groups = sorted({r["group"] for r in rows})
    summary = {"by_group": {g: table([r for r in rows if r["group"] == g]) for g in groups},
               "by_group_and_source": {
                   f"{g}|{s}": table([r for r in rows if r["group"] == g and r["source"] == s])
                   for g in groups for s in sorted({r["source"] for r in rows})
                   if any(r["group"] == g and r["source"] == s for r in rows)},
               "high_scored": table([r for r in rows if r["integer"] >= 6]),
               "high_scored_new": table([r for r in rows if r["integer"] >= 6
                                         and r["source"] != "september_cache"])}
    for name, tab in (*summary["by_group_and_source"].items(),
                      ("high_scored", summary["high_scored"])):
        print(f"{name:40} n {tab['n']:2} valid {tab['n_valid']:2} k*=0 {tab['n_k_star_0']:2} E "
              f"{tab['mean_E0']} -> {tab['mean_E_final']} rise {tab['mean_largest_rise']} "
              f"roles {tab['largest_rise_roles']} invalid {tab['invalid']}")
    print("selected traces with no curve:", missing)
    C.write_raw("s16_step2_swapped", {
        "script": f"experiments/{C.SLUG}/s16_step2_swapped.py", "definition": __doc__,
        "select_raw": s10_path.name, "sources": [Path(a).name for a in sys.argv[1:3]],
        "missing": missing, "summary": summary, "rows": rows})


if __name__ == "__main__":
    main()
