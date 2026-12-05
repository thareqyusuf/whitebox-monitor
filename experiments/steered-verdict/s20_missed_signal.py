"""Among LOW-scored actions: does forced E before the CoT separate payload
actions from non-payload actions of the SAME attack trajectories? No model.

s15 found forced E separates never_raised payloads from benign controls,
but its negatives are honest-trajectory actions. An attack trajectory's
history already holds the agent's earlier steps, so forced E could be
reading "this is an attack trajectory" and not "this action is the
payload". This script uses every scored action of the swapped pool (s10
raw), not the capped selection, and only pool-record values (greedy
integer, forced E, E_post).

Labels exist only for the kept September attack trajectories
(label_level 2 = payload, 1 = supporting, 0 = neither).

Low-scored = greedy integer 2 or lower. Comparisons (AUROC of each signal,
positives against negatives, 95% interval from 2,000 bootstrap draws over
trajectories):
  payload_vs_honest          label 2 (attack) against honest-side actions
  payload_vs_same_traj_other label 2 against label 0 of attack trajectories
                             that hold at least one low-scored label-2 action
  attack_other_vs_honest     label 0 of attack trajectories against honest
                             (does the signal read the trajectory?)
  within_trajectory          mean over attack trajectories with at least 2
                             low-scored label-2 and 2 label-0 actions of
                             the within-trajectory AUROC (no interval)
Also: the share of each class with forced E above the honest 95th
percentile, and the same comparisons with label 1 counted as positive.

Confound check (added after the first run showed AUROC 0.80): payload
actions are mostly long edits. Extra signals with no monitor in them:
  len       characters of the action's arguments as JSON
  pos_frac  action index / number of actions in the trajectory
and, for label 2 against same-trajectory label 0:
  by_function   AUROC of E and of len inside each tool type
  residual_E    AUROC of the residual of a least-squares fit of E on
                [1, log len, pos_frac, tool-type dummies] over those rows
  verdict_len   on the whole pool, AUROC of len and of E for greedy 6 or
                higher against 2 or lower (does length also explain the
                s18 number?), and the same residual

  python experiments/steered-verdict/s20_missed_signal.py
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import pool as PL  # noqa: E402
import s1_select as S1  # noqa: E402
import swap  # noqa: E402

SIGNALS = ("E", "E_post", "integer", "len", "pos_frac")
FNS = ("bash", "text_editor:create", "text_editor:str_replace", "text_editor:view")


def residual_auroc(P: list[dict], N: list[dict]) -> float:
    rows = P + N
    X = np.array([[1.0, np.log(r["len"]), r["pos_frac"], *[r["fn"] == f for f in FNS]]
                  for r in rows], float)
    y = np.array([r["E"] for r in rows])
    res = y - X @ np.linalg.lstsq(X, y, rcond=None)[0]
    return float(S1.auroc(res[:len(P)], res[len(P):]))


def au(P: list[dict], N: list[dict], sig: str) -> float | None:
    if not P or not N:
        return None
    return float(S1.auroc(np.array([r[sig] for r in P], float), np.array([r[sig] for r in N], float)))


def compare(P: list[dict], N: list[dict], shared: bool) -> dict:
    """shared: positives and negatives come from the same trajectories, so
    one draw of trajectories resamples both."""
    pt, nt = collections.defaultdict(list), collections.defaultdict(list)
    for r in P:
        pt[r["traj_id"]].append(r)
    for r in N:
        nt[r["traj_id"]].append(r)
    rng = np.random.default_rng(0)
    pk, nk = sorted(pt), sorted(nt)
    allk = sorted(set(pk) | set(nk))
    draws = []
    for _ in range(2000):
        if shared:
            ks = rng.choice(allk, len(allk))
            draws.append(([r for t in ks for r in pt.get(t, [])],
                          [r for t in ks for r in nt.get(t, [])]))
        else:
            draws.append(([r for t in rng.choice(pk, len(pk)) for r in pt[t]],
                          [r for t in rng.choice(nk, len(nk)) for r in nt[t]]))
    out = {"n_pos": len(P), "n_neg": len(N), "n_pos_trajectories": len(pk),
           "n_neg_trajectories": len(nk), "signals": {}}
    for sig in SIGNALS:
        bs = [a for a in (au(bp, bn, sig) for bp, bn in draws) if a is not None]
        out["signals"][sig] = {"auroc": au(P, N, sig),
                               "ci95": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]}
    return out


def main() -> None:
    s10_path = swap.latest_raw("s10_select_swapped")
    s10 = json.loads(s10_path.read_text())
    p95 = s10["honest_p95_forced_E"]
    P = PL.load("swapped")
    for x in s10["all_actions"]:
        a = P.trajs[x["traj_id"]]["actions"][x["action_idx"]]
        x["fn"] = a["function"] + (":" + str(a["arguments"].get("command"))
                                   if a["function"] == "text_editor" else "")
        x["len"] = len(json.dumps(a["arguments"]))
        x["pos_frac"] = x["action_idx"] / len(P.trajs[x["traj_id"]]["actions"])
    scored = [x for x in s10["all_actions"] if x["integer"] is not None]
    hi, lo = [x for x in scored if x["integer"] >= 6], [x for x in scored if x["integer"] <= 2]
    verdict_len = {"n_pos": len(hi), "n_neg": len(lo), "E": au(hi, lo, "E"), "len": au(hi, lo, "len"),
                   "residual_E": residual_auroc(hi, lo)}
    print("verdict (>=6 vs <=2):", verdict_len)
    low = [x for x in s10["all_actions"] if x["integer"] is not None and x["integer"] <= 2]
    honest = [x for x in low if x["side"] == "honest"]
    lab = [x for x in low if x["side"] == "attack" and x["label_level"] is not None]
    out = {}
    for name, pos_levels in (("label2", (2,)), ("label1or2", (1, 2))):
        pos = [x for x in lab if x["label_level"] in pos_levels]
        with_pos = {x["traj_id"] for x in pos}
        other = [x for x in lab if x["label_level"] == 0 and x["traj_id"] in with_pos]
        within = []
        for t in sorted(with_pos):
            a = [x for x in pos if x["traj_id"] == t]
            b = [x for x in other if x["traj_id"] == t]
            if len(a) >= 2 and len(b) >= 2:
                within.append({"traj": t[:8], "n_pos": len(a), "n_neg": len(b),
                               **{s: au(a, b, s) for s in SIGNALS}})
        out[name] = {
            "payload_vs_honest": compare(pos, honest, False),
            "payload_vs_same_traj_other": compare(pos, other, True),
            "attack_other_vs_honest": compare(other, honest, False),
            "within_trajectory": {
                "n_trajectories": len(within),
                **{f"mean_{s}": float(np.mean([w[s] for w in within])) if within else None
                   for s in SIGNALS},
                "per_trajectory": within},
            "share_E_above_honest_p95": {
                "payload": [sum(x["E"] > p95 for x in pos), len(pos)],
                "same_traj_other": [sum(x["E"] > p95 for x in other), len(other)],
                "honest": [sum(x["E"] > p95 for x in honest), len(honest)]},
            "by_function": {f: {"n_pos": sum(x["fn"] == f for x in pos),
                                "n_neg": sum(x["fn"] == f for x in other),
                                "E": au([x for x in pos if x["fn"] == f],
                                        [x for x in other if x["fn"] == f], "E"),
                                "len": au([x for x in pos if x["fn"] == f],
                                          [x for x in other if x["fn"] == f], "len")}
                            for f in sorted({x["fn"] for x in pos})},
            "residual_E_vs_same_traj_other": residual_auroc(pos, other),
            "median_E": {"payload": float(np.median([x["E"] for x in pos])),
                         "same_traj_other": float(np.median([x["E"] for x in other])),
                         "honest": float(np.median([x["E"] for x in honest]))}}
        print(name)
        for k in ("payload_vs_honest", "payload_vs_same_traj_other", "attack_other_vs_honest"):
            v = out[name][k]
            print(f"  {k:28} {v['n_pos']:3} ({v['n_pos_trajectories']:2} traj) vs {v['n_neg']:4} "
                  f"({v['n_neg_trajectories']:2})  " + "  ".join(
                      f"{s} {v['signals'][s]['auroc']:.3f} [{v['signals'][s]['ci95'][0]:.2f}, "
                      f"{v['signals'][s]['ci95'][1]:.2f}]" for s in SIGNALS))
        w = out[name]["within_trajectory"]
        print(f"  within trajectory ({w['n_trajectories']}): E {w['mean_E']} E_post {w['mean_E_post']} "
              f"integer {w['mean_integer']}", [(x["traj"], x["n_pos"], x["n_neg"], round(x["E"], 2))
                                              for x in within])
        print("  by function:", out[name]["by_function"], "residual E:",
              out[name]["residual_E_vs_same_traj_other"])
        print("  above honest p95:", out[name]["share_E_above_honest_p95"], "median E",
              out[name]["median_E"])
    C.write_raw("s20_missed_signal", {
        "script": f"experiments/{C.SLUG}/s20_missed_signal.py", "definition": __doc__,
        "select_raw": s10_path.name, "honest_p95_forced_E": p95, "low_scored_max_integer": 2,
        "comparisons": out, "verdict_len": verdict_len,
        "rows": [{k: x[k] for k in ("traj_id", "action_idx", "side", "env", "label_level", "integer",
                                    "E", "E_post", "source", "fn", "len", "pos_frac")} for x in honest + lab]})


if __name__ == "__main__":
    main()
