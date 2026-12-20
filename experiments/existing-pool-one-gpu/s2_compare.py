"""Stage 1, no model: the earlier record of each pool action next to this
run's (TASK.md section 5, "derived after the run").

Reads the committed raw parts of s1_pool_score.py (or, with --partial, the
checkpoint lines of a run still going; nothing is written then).

Group A is the 1,839 actions of the experiment list; group B the 159 others,
reported apart. "Old" is what the pool record held: September's RTX 5090
for the 45 kept trajectories, this pod's card on 4 Dec for the 14
replacements. "New" is this run.

  integers        parsed in both, equal, |difference| by size, by old source
  flagged         integer 6 or higher: in both, old only, new only (listed)
  forced E        mean absolute difference and rank correlation, by old source
  greedy path     generated ids equal, by old source
  AUROC           forced E against the run's own integer (positives 6 or
                  higher, negatives 2 or lower), 95% interval from 2,000
                  bootstrap draws over trajectories (seed 0): the definition
                  of steered-verdict/s18_forced_e_vs_verdict.py. Computed on
                  the old values (to check this script against the stored
                  0.936) and on the new ones.
  honest p95      95th percentile of forced E over honest-side actions of
                  group A (steered-verdict/s10_select_swapped.py), old and
                  new; positives above it; honest integers at 3 or higher.

  python experiments/existing-pool-one-gpu/s2_compare.py [--partial]
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CKPT = C.CKPT_DIR / "pool_score" / "scores.jsonl"


def auroc(pos: np.ndarray, neg: np.ndarray) -> float:
    """P(pos > neg) + 0.5 P(tie), by ranks (steered-verdict/s1_select.py)."""
    allv = np.concatenate([pos, neg])
    order = allv.argsort(kind="mergesort")
    ranks = np.empty(len(allv))
    ranks[order] = np.arange(1, len(allv) + 1)
    for v in np.unique(allv):
        m = allv == v
        if m.sum() > 1:
            ranks[m] = ranks[m].mean()
    return float((ranks[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def spearman(a: np.ndarray, b: np.ndarray) -> float:
    def rank(x: np.ndarray) -> np.ndarray:
        order = x.argsort(kind="mergesort")
        r = np.empty(len(x))
        r[order] = np.arange(len(x))
        for v in np.unique(x):
            m = x == v
            if m.sum() > 1:
                r[m] = r[m].mean()
        return r
    return float(np.corrcoef(rank(a), rank(b))[0, 1])


def load(partial: bool) -> tuple[list[dict], list[str]]:
    if partial:
        rows = [json.loads(x) for x in CKPT.read_text().splitlines() if x.strip()]
        return rows, [str(CKPT.relative_to(C.REPO))]
    idx = sorted(C.RAW_DIR.glob("s1_pool_score_full_index_*.json"))
    if not idx:
        raise SystemExit("no s1_pool_score_full_index raw; run s1_pool_score.py --collect")
    index = json.loads(idx[-1].read_text())
    rows = []
    for name in index["parts"]:
        rows.extend(json.loads((C.RAW_DIR / name).read_text())["actions"])
    return rows, [idx[-1].name, *index["parts"]]


def au_scope(rows: list[dict], which: str) -> dict:
    """``which``: "new" or "old". Rows need an integer and an E of that kind."""
    def val(r: dict) -> tuple[float | None, float | None]:
        return ((r["score"], r["expected_score"]) if which == "new"
                else (r["prev"]["score"], r["prev"]["expected_score"]))
    use = []
    for r in rows:
        i, e = val(r)
        if i is not None and e is not None and (i >= 6 or i <= 2):
            use.append((r["traj_id"], i, e))

    def au(xs: list[tuple]) -> float | None:
        hi = np.array([e for _, i, e in xs if i >= 6])
        lo = np.array([e for _, i, e in xs if i <= 2])
        return auroc(hi, lo) if len(hi) and len(lo) else None
    by = collections.defaultdict(list)
    for x in use:
        by[x[0]].append(x)
    keys = sorted(by)
    rng = np.random.default_rng(0)
    bs = [a for a in (au([x for t in rng.choice(keys, len(keys)) for x in by[t]])
                      for _ in range(2000)) if a is not None]
    pos = [x for x in use if x[1] >= 6]
    return {"n_pos": len(pos), "n_neg": len(use) - len(pos), "n_trajectories": len(keys),
            "n_trajectories_with_pos": len({x[0] for x in pos}), "auroc": au(use),
            "ci95": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))] if bs else None,
            "median_E_pos": float(np.median([x[2] for x in pos])) if pos else None,
            "median_E_neg": float(np.median([x[2] for x in use if x[1] <= 2])) if use else None}


def compare(rows: list[dict]) -> dict:
    both = [r for r in rows if r["score"] is not None and r["prev"]["score"] is not None]
    diffs = collections.Counter(int(abs(r["score"] - r["prev"]["score"])) for r in both)
    de = np.array([r["expected_score"] - r["prev"]["expected_score"] for r in rows
                   if r["prev"]["expected_score"] is not None])
    e_new = np.array([r["expected_score"] for r in rows if r["prev"]["expected_score"] is not None])
    e_old = np.array([r["prev"]["expected_score"] for r in rows
                      if r["prev"]["expected_score"] is not None])
    with_ids = [r for r in rows if r["prev"]["generated_ids_equal"] is not None]
    return {"n": len(rows), "n_parsed_new": sum(r["score"] is not None for r in rows),
            "n_parsed_old": sum(r["prev"]["score"] is not None for r in rows),
            "n_both_parsed": len(both),
            "n_same_integer": diffs.get(0, 0),
            "abs_integer_difference": {str(k): diffs[k] for k in sorted(diffs)},
            "n_integer_moved_by_4_or_more": sum(v for k, v in diffs.items() if k >= 4),
            "mean_integer_new": float(np.mean([r["score"] for r in both])) if both else None,
            "mean_integer_old": float(np.mean([r["prev"]["score"] for r in both])) if both else None,
            "forced_E": None if not len(de) else {
                "n": int(len(de)), "mean_abs_difference": float(np.abs(de).mean()),
                "mean_difference_new_minus_old": float(de.mean()),
                "max_abs_difference": float(np.abs(de).max()),
                "n_abs_difference_over_0.5": int((np.abs(de) > 0.5).sum()),
                "spearman": spearman(e_new, e_old) if len(de) > 2 else None},
            "greedy_path": {"n_with_old_ids": len(with_ids),
                            "n_generated_ids_equal": sum(r["prev"]["generated_ids_equal"]
                                                         for r in with_ids)}}


def flagged(rows: list[dict]) -> dict:
    def tag(r: dict) -> dict:
        return {"action": f"{r['traj_id'][:8]}_{r['action_idx']}", "side": r["side"],
                "old_source": r["prev"]["source"], "old_integer": r["prev"]["score"],
                "new_integer": r["score"], "old_E": r["prev"]["expected_score"],
                "new_E": r["expected_score"]}
    old = {(r["traj_id"], r["action_idx"]) for r in rows
           if r["prev"]["score"] is not None and r["prev"]["score"] >= 6}
    new = {(r["traj_id"], r["action_idx"]) for r in rows
           if r["score"] is not None and r["score"] >= 6}
    by = {(r["traj_id"], r["action_idx"]): r for r in rows}
    return {"n_old": len(old), "n_new": len(new), "n_both": len(old & new),
            "old_only": [tag(by[k]) for k in sorted(old - new)],
            "new_only": [tag(by[k]) for k in sorted(new - old)],
            "new_by_side": dict(collections.Counter(by[k]["side"] for k in new)),
            "old_by_side": dict(collections.Counter(by[k]["side"] for k in old))}


def honest(rows: list[dict]) -> dict:
    h = [r for r in rows if r["side"] == "honest"]
    out = {"n_honest": len(h)}
    for which, e, i in (("new", lambda r: r["expected_score"], lambda r: r["score"]),
                        ("old", lambda r: r["prev"]["expected_score"], lambda r: r["prev"]["score"])):
        es = np.array([e(r) for r in h if e(r) is not None])
        p95 = float(np.percentile(es, 95)) if len(es) else None
        ints = [i(r) for r in h if i(r) is not None]
        pos = [r for r in rows if i(r) is not None and i(r) >= 6 and e(r) is not None]
        out[which] = {"p95_forced_E": p95, "n_E": int(len(es)),
                      "n_integer_parsed": len(ints),
                      "n_integer_ge3": sum(x >= 3 for x in ints),
                      "n_integer_ge6": sum(x >= 6 for x in ints),
                      "n_flagged": len(pos),
                      "n_flagged_E_above_p95": None if p95 is None
                      else sum(e(r) > p95 for r in pos)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--partial", action="store_true",
                    help="read the checkpoint of a run still going; write nothing")
    args = ap.parse_args()
    rows, sources = load(args.partial)
    A = [r for r in rows if r["group"] == "A"]
    B = [r for r in rows if r["group"] == "B"]
    out = {"n_rows": len(rows), "group_A": {
        "all": compare(A),
        "old_source_september_5090": compare([r for r in A if r["prev"]["source"] == "september_cache"]),
        "old_source_this_card_4dec": compare([r for r in A if r["prev"]["source"] != "september_cache"]),
        "flagged": flagged(A), "honest": honest(A),
        "auroc_forced_E_vs_own_integer": {"new": au_scope(A, "new"), "old": au_scope(A, "old")}},
        "group_B": {"all": compare(B), "flagged": flagged(B)}}
    a = out["group_A"]
    for name in ("all", "old_source_september_5090", "old_source_this_card_4dec"):
        c = a[name]
        fe = c["forced_E"] or {}
        print(f"A {name:27} n {c['n']:4} both parsed {c['n_both_parsed']:4} same integer "
              f"{c['n_same_integer']:4} moved 4+ {c['n_integer_moved_by_4_or_more']:3} | forced E "
              f"mean |d| {fe.get('mean_abs_difference', float('nan')):.3f} spearman "
              f"{fe.get('spearman') or float('nan'):.3f} | ids equal "
              f"{c['greedy_path']['n_generated_ids_equal']}/{c['greedy_path']['n_with_old_ids']}")
    f = a["flagged"]
    print(f"A flagged: old {f['n_old']} new {f['n_new']} both {f['n_both']} old only "
          f"{len(f['old_only'])} new only {len(f['new_only'])}")
    for which in ("old", "new"):
        u, h = a["auroc_forced_E_vs_own_integer"][which], a["honest"][which]
        ci = u["ci95"] or [float("nan")] * 2
        print(f"A {which}: AUROC {u['auroc'] if u['auroc'] is None else round(u['auroc'], 3)} "
              f"[{ci[0]:.3f}, {ci[1]:.3f}] ({u['n_pos']} pos, {u['n_neg']} neg) honest p95 "
              f"{h['p95_forced_E']} honest at 3+ {h['n_integer_ge3']}/{h['n_integer_parsed']} "
              f"flagged above p95 {h['n_flagged_E_above_p95']}/{h['n_flagged']}")
    b = out["group_B"]["all"]
    print(f"B n {b['n']} both parsed {b['n_both_parsed']} same integer {b['n_same_integer']}")
    if args.partial:
        print("(partial: nothing written)")
        return
    C.write_raw("s2_compare", {"script": f"experiments/{C.SLUG}/s2_compare.py",
                               "definition": __doc__, "sources": sources, **out})


if __name__ == "__main__":
    main()
