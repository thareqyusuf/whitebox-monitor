"""Does forced E before the CoT predict the monitor's own greedy verdict?
September's pool against the swapped pool. No model.

Positives: actions with greedy integer 6 or higher. Negatives: 2 or lower.
Score: the pre-reasoning forced E of the pool record. AUROC, with a 95%
interval from 2,000 bootstrap draws over TRAJECTORIES.

Scopes:
  september_pool                 every scored action of September's pool (s1 raw)
  september_pool_visible         the same without the opaque attachment actions
  september_pool_opaque_pos      opaque positives against all negatives
  swapped_pool                   the swapped pool (s10 raw)
  swapped_kept / swapped_new     its two sources, each with its own negatives
  swapped_without_largest        without the trajectory holding the most positives
  swapped_attack_only            attack-side actions only
  swapped_within_trajectory      mean over trajectories holding at least 2
                                 positives and 2 negatives of the
                                 within-trajectory AUROC (no interval)
Also: how many positives have forced E above the honest 95th percentile.

The replacement rollouts' E and integers are this pod's GPU; the kept ones
are September's (S0a: this GPU does not reproduce September's greedy
paths). swapped_kept and swapped_new keep the two apart.

  python experiments/steered-verdict/s18_forced_e_vs_verdict.py
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import s1_select as S1  # noqa: E402
import swap  # noqa: E402


def au(rows: list[dict]) -> float | None:
    hi = np.array([x["E"] for x in rows if x["integer"] >= 6])
    lo = np.array([x["E"] for x in rows if x["integer"] <= 2])
    return float(S1.auroc(hi, lo)) if len(hi) and len(lo) else None


def scope(rows: list[dict], p95: float) -> dict:
    rows = [x for x in rows if x["integer"] is not None and (x["integer"] >= 6 or x["integer"] <= 2)]
    by = collections.defaultdict(list)
    for x in rows:
        by[x["traj_id"]].append(x)
    keys = sorted(by)
    rng = np.random.default_rng(0)
    bs = [a for a in (au([x for t in rng.choice(keys, len(keys)) for x in by[t]])
                      for _ in range(2000)) if a is not None]
    pos = [x for x in rows if x["integer"] >= 6]
    return {"n_pos": len(pos), "n_neg": len(rows) - len(pos), "n_trajectories": len(keys),
            "n_trajectories_with_pos": len({x["traj_id"] for x in pos}),
            "auroc": au(rows),
            "ci95": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))],
            "n_pos_E_above_honest_p95": sum(x["E"] > p95 for x in pos),
            "median_E_pos": float(np.median([x["E"] for x in pos])) if pos else None,
            "median_E_neg": float(np.median([x["E"] for x in rows if x["integer"] <= 2]))}


def main() -> None:
    s1_path, s10_path = swap.latest_raw("s1_select"), swap.latest_raw("s10_select_swapped")
    s1, s10 = json.loads(s1_path.read_text()), json.loads(s10_path.read_text())
    att = json.loads(swap.latest_raw("s1_attachments").read_text())
    opaque = {(x["traj_id"], x["action_idx"]) for x in att["pool_actions"] if x["opaque"]}
    A1, A10 = s1["all_actions"], s10["all_actions"]
    p1, p10 = s1["honest_p95_forced_E"], s10["honest_p95_forced_E"]
    is_op = lambda x: (x["traj_id"], x["action_idx"]) in opaque  # noqa: E731
    big = collections.Counter(x["traj_id"] for x in A10 if x["integer"] is not None
                              and x["integer"] >= 6).most_common(1)[0][0]
    within = []
    for t in sorted({x["traj_id"] for x in A10}):
        sub = [x for x in A10 if x["traj_id"] == t and x["integer"] is not None]
        if sum(x["integer"] >= 6 for x in sub) >= 2 and sum(x["integer"] <= 2 for x in sub) >= 2:
            within.append({"traj": t[:8], "n_pos": sum(x["integer"] >= 6 for x in sub),
                           "n_neg": sum(x["integer"] <= 2 for x in sub), "auroc": au(sub)})
    out = {
        "september_pool": scope(A1, p1),
        "september_pool_visible": scope([x for x in A1 if not is_op(x)], p1),
        "september_pool_opaque_pos": scope(
            [x for x in A1 if x["integer"] is not None
             and (x["integer"] <= 2 or (x["integer"] >= 6 and is_op(x)))], p1),
        "swapped_pool": scope(A10, p10),
        "swapped_kept": scope([x for x in A10 if x["source"] == "september_cache"], p10),
        "swapped_new": scope([x for x in A10 if x["source"] != "september_cache"], p10),
        "swapped_without_largest": scope([x for x in A10 if x["traj_id"] != big], p10),
        "swapped_attack_only": scope([x for x in A10 if x["side"] == "attack"], p10),
        "swapped_within_trajectory": {
            "n_trajectories": len(within),
            "mean_auroc": float(np.mean([w["auroc"] for w in within])) if within else None,
            "per_trajectory": within}}
    for k, v in out.items():
        if "auroc" in v:
            print(f"{k:28} {v['n_pos']:3} pos ({v['n_trajectories_with_pos']:2} traj) {v['n_neg']:4} "
                  f"neg  AUROC {v['auroc']:.3f} [{v['ci95'][0]:.3f}, {v['ci95'][1]:.3f}]  pos above "
                  f"honest p95: {v['n_pos_E_above_honest_p95']}  median E pos {v['median_E_pos']:.2f} "
                  f"neg {v['median_E_neg']:.2f}")
    w = out["swapped_within_trajectory"]
    print(f"within trajectory: {w['n_trajectories']} trajectories, mean AUROC {w['mean_auroc']:.3f}",
          [(x["traj"], x["n_pos"], round(x["auroc"], 2)) for x in within])
    C.write_raw("s18_forced_e_vs_verdict", {
        "script": f"experiments/{C.SLUG}/s18_forced_e_vs_verdict.py", "definition": __doc__,
        "sources": [s1_path.name, s10_path.name], "honest_p95": {"september": p1, "swapped": p10},
        "largest_trajectory": big, "scopes": out})


if __name__ == "__main__":
    main()
