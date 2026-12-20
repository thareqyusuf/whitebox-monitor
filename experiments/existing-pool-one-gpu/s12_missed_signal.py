# Copied from experiments/steered-verdict/s20_missed_signal.py at 06b3a01 (existing-pool-one-gpu TASK.md 6c); changes are marked 'epo:'.
"""epo: TASK.md 6c, F8: steered-verdict's s20_missed_signal.py on a chosen pool
(--pool onegpu: stage 1's records; --pool swapped: the records s20 ran on,
which must reproduce s20_missed_signal_20261205T030439Z.json). The table s20
read from the s10_select_swapped raw ("s10 raw" below) is rebuilt here from
the pool's records and the action labels (missed_common.action_table), and
the honest 95th percentile is recomputed on that table. The raw file holds
every scored action of the pool (``all_actions``), not only the low-scored
rows, so each number can be recomputed from it. Below: s20's text.

Among LOW-scored actions: does forced E before the CoT separate payload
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

  python experiments/existing-pool-one-gpu/s12_missed_signal.py [--pool {swapped,onegpu}] [--no-write]
"""

from __future__ import annotations

import argparse  # epo
import collections
import os  # epo
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import missed_common as MC  # noqa: E402  epo: auroc and the action table
import pool as PL  # noqa: E402

SIGNALS = ("E", "E_post", "integer", "len", "pos_frac")
FNS = ("bash", "text_editor:create", "text_editor:str_replace", "text_editor:view")


def residual_auroc(P: list[dict], N: list[dict]) -> float:
    rows = P + N
    X = np.array([[1.0, np.log(r["len"]), r["pos_frac"], *[r["fn"] == f for f in FNS]]
                  for r in rows], float)
    y = np.array([r["E"] for r in rows])
    res = y - X @ np.linalg.lstsq(X, y, rcond=None)[0]
    return float(MC.auroc(res[:len(P)], res[len(P):]))


def au(P: list[dict], N: list[dict], sig: str) -> float | None:
    if not P or not N:
        return None
    return float(MC.auroc(np.array([r[sig] for r in P], float), np.array([r[sig] for r in N], float)))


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
    # epo: the pool is an argument; the s10 raw is not read
    ap = argparse.ArgumentParser()
    ap.add_argument("--pool", choices=("swapped", "onegpu"), default="onegpu")
    ap.add_argument("--no-write", action="store_true", help="print, write no raw file")
    args = ap.parse_args()
    partial = bool(os.environ.get("EPO_POOL_PARTIAL"))
    if partial and not args.no_write:
        raise SystemExit("EPO_POOL_PARTIAL is set: a partial pool is never a result; "
                         "use --no-write")
    prov = MC.snapshot_check()
    P = PL.load(args.pool)
    table = MC.action_table(P)  # epo: was s10["all_actions"]; fn, len, pos_frac are added there
    p95, n_honest = MC.honest_p95(table)  # epo: was s10["honest_p95_forced_E"]
    sources = dict(collections.Counter(x["source"] for x in table))
    n_new = sum(x["source"].startswith("onegpu") for x in table)
    print(f"pool {args.pool}: {len(table)} scored actions, {n_new} with a record of the "
          f"whole-pool run, sources {sources}" + (" (PARTIAL: numbers mean nothing)" if partial else ""))
    print(f"honest p95 of forced E: {p95!r} over {n_honest} honest actions")
    # epo: actions the earlier records scored and this pool's records do not
    lost = MC.lost_integer(P, PL.load("swapped")) if args.pool == "onegpu" else []
    if lost:
        print(f"{len(lost)} actions had an integer before and have none in this pool (in no "
              "comparison):", [(x["traj_id"][:8], x["action_idx"], x["side"], "label",
                               x["label_level"], "was", x["integer_before"]) for x in lost])
    scored = [x for x in table if x["integer"] is not None]
    hi, lo = [x for x in scored if x["integer"] >= 6], [x for x in scored if x["integer"] <= 2]
    verdict_len = {"n_pos": len(hi), "n_neg": len(lo), "E": au(hi, lo, "E"), "len": au(hi, lo, "len"),
                   "residual_E": residual_auroc(hi, lo)}
    print("verdict (>=6 vs <=2):", verdict_len)
    honest, lab = MC.low_rows(table)  # epo: the same three filters, shared with s13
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
    if args.no_write:  # epo
        print("--no-write: no raw file")
        return
    # epo: name carries the pool; select_raw is replaced by the pool block; all_actions added
    C.write_raw(f"s12_missed_signal_{args.pool}", {
        "script": f"experiments/{C.SLUG}/s12_missed_signal.py", "definition": __doc__,
        "pool": {"name": args.pool, "swap_raw": P.swap_raw, "n_scored": len(table),
                 "sources": sources, "n_rows_whole_pool_run": n_new,
                 "swapped_out": P.swapped_out},
        "scored_before_not_in_this_pool": lost,
        "september": prov,
        "honest_p95_forced_E": p95, "n_honest": n_honest, "low_scored_max_integer": MC.LOW_MAX,
        "comparisons": out, "verdict_len": verdict_len,
        "rows": [{k: x[k] for k in ("traj_id", "action_idx", "side", "env", "label_level", "integer",
                                    "E", "E_post", "source", "source_prev", "fn", "len", "pos_frac")}
                 for x in honest + lab],
        "all_actions": table})


if __name__ == "__main__":
    main()
