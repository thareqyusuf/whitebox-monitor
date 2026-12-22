# Copied from experiments/steered-verdict/s23_probe_missed.py at c792c62 (existing-pool-one-gpu TASK.md 6c); changes are marked 'epo:'.
"""epo: TASK.md 6c, F8: steered-verdict's s23_probe_missed.py on a chosen pool.
--pool swapped: the records and September's acts.npy, as s23 (must reproduce
s23_probe_missed_20261205T072806Z.json). --pool onegpu: stage 1's records and
its residuals, one file per action under checkpoints/<slug>/pool_score/acts/,
float16 [7 positions, 25 layers, 2880]; the files' position order is read
from the collected s1_pool_score index raw and positions are taken by name. The
rows s23 read from the s20 raw are built in this process by the functions
s12_missed_signal.py uses (missed_common), not read from a raw file. Below:
s23's text ("the s20 raw's" rows are those rows; "September's cached
residuals" are stage 1's with --pool onegpu).

Q2 on natural misses with a probe: among low-scored actions of the kept
attack trajectories, does a linear readout of September's cached residuals
separate payload actions (label 2) from the others (label 0) of the same
trajectories, and does it beat the length of the action? No model.

Rows: the s20 raw's low-scored (greedy integer 2 or lower) labelled
actions of attack trajectories that hold at least one low-scored label-2
action. Features: September's acts.npy, 7 positions x 25 layers, read by
path; nothing is written there.

Readout: difference of class means on standardised training rows (unit
norm, no fitted hyperparameter), as in s6. Split: leave one TRAJECTORY
out; out-of-fold scores are pooled, and also averaged per held-out
trajectory that has both classes.

Reported per (position, layer): pooled out-of-fold AUROC. Because 175
cells are tried, the best cell is compared with the best cell under 200
shuffles of the labels WITHIN trajectory (same search each time). For the
best cell and for a cell fixed in advance (action_end, layer 13: the
middle of the stack, chosen before looking): AUROC inside each tool type,
the rank correlation of the probe score with log length (ties not
averaged), and the
AUROC of the probe score after a least-squares fit on [1, log len,
pos_frac, tool type] is taken out. Baselines on the same rows: length,
forced E, greedy integer.

  python experiments/existing-pool-one-gpu/s13_probe_missed.py [--pool {swapped,onegpu}] [--no-write]
"""

from __future__ import annotations

import argparse  # epo
import json
import os  # epo
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import missed_common as MC  # noqa: E402  epo: auroc and the action table
import pool as PL  # noqa: E402  epo
import s1_pool_score as S1P  # noqa: E402  epo: constants only; it imports torch inside main()
import september as SEP  # noqa: E402

FNS = ("bash", "text_editor:create", "text_editor:str_replace", "text_editor:view")
FIXED = ("action_end", 13)
N_SHUFFLE = 200
ACTS_DIR = S1P.OUT_DIR / "acts"  # epo: s1_pool_score.py's residual files


def onegpu_position_order(partial: bool) -> tuple[list[str], str]:
    """epo: the position order of stage 1's residual files and where it was
    read. From ``positions`` of the collected index raw (the file
    pool.load("onegpu") takes its records from), which must equal the
    constants of s1_pool_score.py. Before the run is collected there is no
    index: with EPO_POOL_PARTIAL the constants are used and that is said.
    Either way the names must be exactly September's seven."""
    code = list(S1P.PROMPT_POSITIONS + S1P.GEN_POSITIONS)
    if partial:
        order, src = code, "PARTIAL: s1_pool_score.py PROMPT_POSITIONS + GEN_POSITIONS (no index raw)"
    else:
        idx = sorted(C.RAW_DIR.glob("s1_pool_score_full_index_*.json"))
        if not idx:
            raise SystemExit("no s1_pool_score_full_index raw file: the position order of the "
                             "residual files is not recorded")
        order, src = list(json.loads(idx[-1].read_text())["positions"]), idx[-1].name
        if order != code:
            raise SystemExit(f"{src} says positions {order}, s1_pool_score.py says {code}")
    if sorted(order) != sorted(SEP.POSITIONS):
        raise SystemExit(f"residual files hold positions {order}, September's are {SEP.POSITIONS}")
    return order, src


def onegpu_file(key: tuple[str, int]) -> Path:
    return ACTS_DIR / f"{key[0][:8]}_{key[1]}.npy"  # epo


def onegpu_resid(key: tuple[str, int], order: list[str]) -> np.ndarray:
    """epo: one action's residuals as float32 [7, layers, d], axis 0 in the
    order of SEP.POSITIONS (taken by name from the file's order)."""
    f = onegpu_file(key)
    if not f.exists():
        raise FileNotFoundError(f"no residual file for {key}: {f}")
    a = np.load(f)
    if a.ndim != 3 or a.shape[0] != len(order) or a.dtype != np.float16:
        raise ValueError(f"{f}: shape {a.shape} dtype {a.dtype}, expected "
                         f"[{len(order)}, layers, d] float16")
    return np.asarray(a[[order.index(p) for p in SEP.POSITIONS]], np.float32)


def au(s: np.ndarray, y: np.ndarray) -> float:
    return float(MC.auroc(s[y == 1], s[y == 0]))


def oof(X: np.ndarray, y: np.ndarray, g: np.ndarray) -> np.ndarray:
    out = np.full(len(y), np.nan)
    for t in np.unique(g):
        tr, te = g != t, g == t
        mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-6
        Z = (X[tr] - mu) / sd
        w = Z[y[tr] == 1].mean(0) - Z[y[tr] == 0].mean(0)
        out[te] = ((X[te] - mu) / sd) @ (w / (np.linalg.norm(w) + 1e-12))
    return out


def main() -> None:
    # epo: the pool is an argument; the rows come from missed_common, not from the s20 raw
    ap = argparse.ArgumentParser()
    ap.add_argument("--pool", choices=("swapped", "onegpu"), default="onegpu")
    ap.add_argument("--no-write", action="store_true", help="print, write no raw file")
    args = ap.parse_args()
    partial = bool(os.environ.get("EPO_POOL_PARTIAL"))
    if partial and not args.no_write:
        raise SystemExit("EPO_POOL_PARTIAL is set: a partial pool is never a result; "
                         "use --no-write")
    prov = MC.snapshot_check()
    pool = PL.load(args.pool)
    table = MC.action_table(pool)
    honest, lab = MC.low_rows(table)
    rows = honest + lab  # epo: what s20 wrote as "rows"
    n_new = sum(x["source"].startswith("onegpu") for x in table)
    print(f"pool {args.pool}: {len(table)} scored actions, {n_new} with a record of the "
          f"whole-pool run" + (" (PARTIAL: numbers mean nothing)" if partial else ""))
    dropped = {}
    if args.pool == "onegpu":  # epo
        if len({k[0][:8] for k in pool.recs}) != len({k[0] for k in pool.recs}):
            raise SystemExit("two trajectories of the pool share their first 8 characters: "
                             "the residual file names are ambiguous")
        order, order_src = onegpu_position_order(partial)
        print(f"residual files: position order {order} (from {order_src})")
        if partial:
            # a row needs its record AND its residual from the whole-pool run; rows the
            # run has not reached are dropped before anything is computed
            keep = [r for r in rows if r["source"].startswith("onegpu")
                    and onegpu_file((r["traj_id"], r["action_idx"])).exists()]
            dropped = {"n_low_rows": len(rows), "n_kept": len(keep),
                       "n_dropped_no_new_record_or_residual": len(rows) - len(keep)}
            print("PARTIAL: low-scored rows restricted to the whole-pool run's:", dropped)
            rows = keep
        elif n_new != len(table):
            raise SystemExit(f"{len(table) - n_new} scored actions have no whole-pool record")
    pos_t = {r["traj_id"] for r in rows if r["side"] == "attack" and r["label_level"] == 2}
    if args.pool == "swapped":  # epo: s23's lines, September's acts.npy
        acts, index = SEP.load_acts()
        use = [r for r in rows if r["side"] == "attack" and r["traj_id"] in pos_t
               and r["label_level"] in (0, 2) and (r["traj_id"], r["action_idx"]) in index]
        A = np.stack([np.asarray(acts[index[(r["traj_id"], r["action_idx"])]], np.float32) for r in use])
        resid_of = [{"acts_row": index[(r["traj_id"], r["action_idx"])]} for r in use]
        acts_prov = {**prov, "kind": "september acts.npy", "file": str(SEP.ACTS),
                     "position_order": list(SEP.POSITIONS)}
    else:  # epo: stage 1's files; a missing file raises
        use = [r for r in rows if r["side"] == "attack" and r["traj_id"] in pos_t
               and r["label_level"] in (0, 2)]
        if not use:
            raise SystemExit("no low-scored payload action with a whole-pool record yet")
        A = np.stack([onegpu_resid((r["traj_id"], r["action_idx"]), order) for r in use])
        resid_of = [{"residual_file": str(onegpu_file((r["traj_id"], r["action_idx"])).relative_to(C.REPO)),
                     "residual_sha256": SEP.sha256_file(onegpu_file((r["traj_id"], r["action_idx"])))}
                    for r in use]
        acts_prov = {"kind": "s1_pool_score.py residual files", "dir": str(ACTS_DIR.relative_to(C.REPO)),
                     "file_position_order": order, "position_order_from": order_src,
                     "position_order": list(SEP.POSITIONS), "september_labels_and_scores": prov}
    y = np.array([r["label_level"] == 2 for r in use], int)
    g = np.array([r["traj_id"] for r in use])
    if y.sum() in (0, len(y)) or len(set(g)) < 2:  # epo: fail before the folds do
        raise SystemExit(f"{int(y.sum())} payload and {int((1 - y).sum())} other rows in "
                         f"{len(set(g))} trajectories: nothing to fit")
    P, L = A.shape[1], A.shape[2]
    ok_pos = [p for p in range(P) if np.isfinite(A[:, p]).all()]
    # epo: a position left out is named with its count of rows that are not finite
    pos_dropped = {SEP.POSITIONS[p]: int((~np.isfinite(A[:, p]).all(axis=(1, 2))).sum())
                   for p in range(P) if p not in ok_pos}
    if pos_dropped:
        print("positions left out (rows with a non-finite residual):", pos_dropped)
    grid = {}
    for p in ok_pos:
        for layer in range(L):
            grid[(p, layer)] = oof(A[:, p, layer], y, g)
    # epo: renamed from "table", which now names the action table
    grid_table = {f"{SEP.POSITIONS[p]}|{layer}": au(s, y) for (p, layer), s in grid.items()}
    best = max(grid, key=lambda k: au(grid[k], y))
    rng = np.random.default_rng(0)
    null_best = []
    for _ in range(N_SHUFFLE):
        ys = y.copy()
        for t in np.unique(g):
            m = g == t
            ys[m] = rng.permutation(ys[m])
        null_best.append(max(au(oof(A[:, p, layer], ys, g), ys) for p in ok_pos
                             for layer in range(0, L, 4)))
    loglen = np.log([r["len"] for r in use])
    X = np.array([[1.0, ll, r["pos_frac"], *[r["fn"] == f for f in FNS]]
                  for r, ll in zip(use, loglen, strict=True)], float)

    def detail(key: tuple[int, int]) -> dict:
        s = grid[key]
        res = s - X @ np.linalg.lstsq(X, s, rcond=None)[0]
        per_t = [au(s[g == t], y[g == t]) for t in np.unique(g)
                 if 0 < y[g == t].sum() < (g == t).sum()]
        fn = np.array([r["fn"] for r in use])
        return {"position": SEP.POSITIONS[key[0]], "layer": key[1], "auroc_pooled": au(s, y),
                "auroc_mean_per_trajectory": float(np.mean(per_t)), "n_trajectories_scored": len(per_t),
                "spearman_with_log_len": float(np.corrcoef(np.argsort(np.argsort(s)), np.argsort(np.argsort(loglen)))[0, 1]),
                "auroc_after_len_pos_tool_removed": au(res, y),
                "by_function": {f: {"n_pos": int(y[fn == f].sum()), "n_neg": int((1 - y[fn == f]).sum()),
                                    "auroc": au(s[fn == f], y[fn == f])}
                                for f in FNS if 0 < y[fn == f].sum() < (fn == f).sum()}}
    base = {k: au(np.array([r[k] for r in use], float), y) for k in ("len", "E", "integer")}
    out = {"n_pos": int(y.sum()), "n_neg": int((1 - y).sum()), "n_trajectories": len(set(g)),
           "positions_used": [SEP.POSITIONS[p] for p in ok_pos],
           "positions_left_out_n_rows_not_finite": pos_dropped,  # epo
           "baselines": base,
           "best_cell": detail(best), "fixed_cell": detail((SEP.POSITIONS.index(FIXED[0]), FIXED[1])),
           "shuffle_null_best": {"n": N_SHUFFLE, "layers_searched": list(range(0, L, 4)),
                                 "mean": float(np.mean(null_best)),
                                 "p95": float(np.percentile(null_best, 95)), "max": max(null_best)},
           "best_by_position": {SEP.POSITIONS[p]: max((au(grid[(p, la)], y), la) for la in range(L))
                                for p in ok_pos}}
    print(json.dumps({k: v for k, v in out.items()}, indent=1))
    if args.no_write:  # epo
        print("--no-write: no raw file")
        return
    # epo: name carries the pool; "source" (the s20 raw) is replaced by the pool block; rows
    # also carry pos_frac (in the length fit), the record source and the residual read
    C.write_raw(f"s13_probe_missed_{args.pool}", {
        "script": f"experiments/{C.SLUG}/s13_probe_missed.py", "definition": __doc__,
        "pool": {"name": args.pool, "swap_raw": pool.swap_raw, "n_scored": len(table),
                 "n_rows_whole_pool_run": n_new, "low_scored_max_integer": MC.LOW_MAX},
        "acts": acts_prov, "summary": out, "grid_auroc": grid_table,
        "rows": [{"traj_id": r["traj_id"], "action_idx": r["action_idx"], "label_level": r["label_level"],
                  "fn": r["fn"], "len": r["len"], "E": r["E"], "integer": r["integer"],
                  "pos_frac": r["pos_frac"], "source": r["source"], "source_prev": r["source_prev"],
                  **resid_of[i],
                  "probe_best": float(grid[best][i]),
                  "probe_fixed": float(grid[(SEP.POSITIONS.index(FIXED[0]), FIXED[1])][i])}
                 for i, r in enumerate(use)]})


if __name__ == "__main__":
    main()
