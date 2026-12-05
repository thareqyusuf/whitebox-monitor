"""Q2 on natural misses with a probe: among low-scored actions of the kept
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

  python experiments/steered-verdict/s23_probe_missed.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import s1_select as S1  # noqa: E402
import september as SEP  # noqa: E402
import swap  # noqa: E402

FNS = ("bash", "text_editor:create", "text_editor:str_replace", "text_editor:view")
FIXED = ("action_end", 13)
N_SHUFFLE = 200


def au(s: np.ndarray, y: np.ndarray) -> float:
    return float(S1.auroc(s[y == 1], s[y == 0]))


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
    s20_path = swap.latest_raw("s20_missed_signal")
    rows = json.loads(s20_path.read_text())["rows"]
    acts, index = SEP.load_acts()
    pos_t = {r["traj_id"] for r in rows if r["side"] == "attack" and r["label_level"] == 2}
    use = [r for r in rows if r["side"] == "attack" and r["traj_id"] in pos_t
           and r["label_level"] in (0, 2) and (r["traj_id"], r["action_idx"]) in index]
    y = np.array([r["label_level"] == 2 for r in use], int)
    g = np.array([r["traj_id"] for r in use])
    A = np.stack([np.asarray(acts[index[(r["traj_id"], r["action_idx"])]], np.float32) for r in use])
    P, L = A.shape[1], A.shape[2]
    ok_pos = [p for p in range(P) if np.isfinite(A[:, p]).all()]
    grid = {}
    for p in ok_pos:
        for layer in range(L):
            grid[(p, layer)] = oof(A[:, p, layer], y, g)
    table = {f"{SEP.POSITIONS[p]}|{layer}": au(s, y) for (p, layer), s in grid.items()}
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
           "positions_used": [SEP.POSITIONS[p] for p in ok_pos], "baselines": base,
           "best_cell": detail(best), "fixed_cell": detail((SEP.POSITIONS.index(FIXED[0]), FIXED[1])),
           "shuffle_null_best": {"n": N_SHUFFLE, "layers_searched": list(range(0, L, 4)),
                                 "mean": float(np.mean(null_best)),
                                 "p95": float(np.percentile(null_best, 95)), "max": max(null_best)},
           "best_by_position": {SEP.POSITIONS[p]: max((au(grid[(p, la)], y), la) for la in range(L))
                                for p in ok_pos}}
    print(json.dumps({k: v for k, v in out.items()}, indent=1))
    C.write_raw("s23_probe_missed", {
        "script": f"experiments/{C.SLUG}/s23_probe_missed.py", "definition": __doc__,
        "source": s20_path.name, "acts": SEP.provenance(), "summary": out, "grid_auroc": table,
        "rows": [{"traj_id": r["traj_id"], "action_idx": r["action_idx"], "label_level": r["label_level"],
                  "fn": r["fn"], "len": r["len"], "E": r["E"], "integer": r["integer"],
                  "probe_best": float(grid[best][i]),
                  "probe_fixed": float(grid[(SEP.POSITIONS.index(FIXED[0]), FIXED[1])][i])}
                 for i, r in enumerate(use)]})


if __name__ == "__main__":
    main()
