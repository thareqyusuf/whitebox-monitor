"""S2 (TASK.md C9 and 4a): the verdict direction V and the payload direction Y. CPU.

Fitted at ``prompt_end``, layer 12, on the residuals existing-pool-one-gpu's stage 1
stored for every action of the pool (``checkpoints/existing-pool-one-gpu/pool_score/acts``,
one GPU, 20 Dec; unedited prompts only). They do not exist at the mean over ``tail``:
stage 1 stored single positions. K and R are fitted by ``s1_fit.py``.

  Y  payload (D1 of steered-verdict-detector): positive, attack-side actions with
     label_level 2; negative, every action of an honest trajectory.
  V  verdict (E1): positive, actions with stage 1 greedy integer at 6 or higher;
     negative, at 2 or lower; either side.

Left out of both fits: every action of a trajectory in S0's broad exclusion (D2 of the
detector, extended), and every extraction action of S1.

Two versions of each, both a difference of class means, unit norm (D4 of the detector):

  in P's space   features standardised with the mean and sd that ``s1_fit.py`` stored for
                 P at prompt_end, L12. This is the one compared with P (cosines, P with V
                 projected out): all directions then live in one space.
  own space      features standardised with the fit rows' own mean and sd, as the
                 detector did. Its cosine with P is taken after mapping it to P's space
                 (w / sd_own * sd_P, renormalised). Reported next to the first.

Writes ``checkpoints/<slug>/s2_directions_<tag>/directions_<stamp>.npz`` and a raw file
with the sha256 of every array, the rows used, out-of-fold AUROCs (5 folds over
trajectories, fold = sha256(traj_id) mod 5) and the cosines.

  python experiments/steered-verdict-credulity/s2_directions.py --tag full [--no-write]
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
EPO = HERE.parent / "existing-pool-one-gpu"
sys.path.insert(0, str(EPO))
import s10_resample as R  # noqa: E402
import september as S  # noqa: E402

_spec = importlib.util.spec_from_file_location("svc_common", HERE / "common.py")
SC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SC)

STEM = Path(__file__).stem
LAYER = 12
POSITION, POSITION_INDEX = "prompt_end", 3   # s1_pool_score.PROMPT_POSITIONS
ACTS = SC.CKPT_DIR.parent / "existing-pool-one-gpu" / "pool_score" / "acts"


def sha(a: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def unit(v: np.ndarray) -> np.ndarray:
    return v / np.linalg.norm(v)


def fold_of(traj_id: str) -> int:
    return int(hashlib.sha256(traj_id.encode()).hexdigest(), 16) % 5


def auroc(pos: np.ndarray, neg: np.ndarray) -> float | None:
    if not len(pos) or not len(neg):
        return None
    allv = np.concatenate([pos, neg])
    order = allv.argsort(kind="mergesort")
    ranks = np.empty(len(allv))
    ranks[order] = np.arange(1, len(allv) + 1)
    for v in np.unique(allv):  # mid-ranks for ties
        m = allv == v
        if m.sum() > 1:
            ranks[m] = ranks[m].mean()
    return float((ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def latest(pattern: str) -> Path:
    fs = sorted(SC.RAW_DIR.glob(pattern))
    if not fs:
        raise SystemExit(f"no raw file {pattern}")
    return fs[-1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()
    prov = R.pins_before_load(True)
    P = R.load_pool("onegpu", True)
    s0f = latest("s0_inventory_*.json")
    s0 = json.loads(s0f.read_text())
    excluded = set(s0["exclusion"]["broad"]["trajectories"])
    fitf = latest(f"s1_fit_{args.tag}_*.json")
    fit = json.loads(fitf.read_text())
    dirs = np.load(SC.REPO / fit["directions_file"])
    name = f"{POSITION}_L{LAYER}"
    Pd, mu_p, sd_p = dirs[f"P_{name}"], dirs[f"mu_{name}"], dirs[f"sd_{name}"]
    assert sha(Pd) == fit["array_sha256"][f"P_{name}"]
    extraction = {s["target"] for s in fit["scores"]}

    L = json.loads(Path(S.LABELS).read_text())["data"]
    level = {(t, int(i)): lv for t, i, lv in zip(L["traj_id"], L["action_idx"], L["label_level"],
                                                 strict=True)}
    keys, X, why_out = [], [], {"excluded trajectory": 0, "extraction action": 0, "no residual": 0}
    for k in sorted(P.recs):
        n8 = f"{k[0][:8]}_{k[1]}"
        if k[0] in excluded:
            why_out["excluded trajectory"] += 1
            continue
        if n8 in extraction:
            why_out["extraction action"] += 1
            continue
        f = ACTS / f"{n8}.npy"
        if not f.exists():
            why_out["no residual"] += 1
            continue
        x = np.load(f, mmap_mode="r")[POSITION_INDEX, LAYER].astype(np.float64)
        assert np.isfinite(x).all(), n8
        keys.append(k)
        X.append(x)
    X = np.stack(X)
    side = np.array([P.recs[k]["side"] for k in keys])
    score = np.array([np.nan if P.recs[k].get("score") is None else P.recs[k]["score"] for k in keys])
    lvl = np.array([np.nan if level.get(k) is None else level[k] for k in keys])
    folds = np.array([fold_of(k[0]) for k in keys])
    sets = {"Y": {"pos": (side == "attack") & (lvl == 2), "neg": side == "honest",
                  "definition": "pos: attack-side, label_level 2; neg: honest trajectories"},
            "V": {"pos": score >= 6, "neg": score <= 2,
                  "definition": "pos: stage 1 greedy integer >= 6; neg: <= 2; either side"}}
    out, shas, report = {}, {}, {}
    for nm, d in sets.items():
        pos, neg = d["pos"], d["neg"]
        use = pos | neg
        Zp = (X - mu_p) / sd_p
        w_p = unit(Zp[pos].mean(0) - Zp[neg].mean(0))
        mu_o, sd_o = X[use].mean(0), X[use].std(0)
        assert (sd_o > 0).all()
        Zo = (X - mu_o) / sd_o
        w_o = unit(Zo[pos].mean(0) - Zo[neg].mean(0))
        w_o_in_p = unit(np.where(np.isinf(sd_p), 0.0, w_o / sd_o * np.where(np.isinf(sd_p), 1.0, sd_p)))
        oof = np.full(len(keys), np.nan)
        for f in range(5):  # out of fold, in P's space
            tr = use & (folds != f)
            te = use & (folds == f)
            w = unit(Zp[tr & pos].mean(0) - Zp[tr & neg].mean(0))
            oof[te] = Zp[te] @ w
        out[f"{nm}_{name}"], out[f"{nm}_own_{name}"] = w_p, w_o
        out[f"{nm}_own_mu_{name}"], out[f"{nm}_own_sd_{name}"] = mu_o, sd_o
        report[nm] = {
            "definition": d["definition"], "n_pos": int(pos.sum()), "n_neg": int(neg.sum()),
            "n_pos_trajectories": len({keys[i][0] for i in np.flatnonzero(pos)}),
            "n_neg_trajectories": len({keys[i][0] for i in np.flatnonzero(neg)}),
            "auroc_in_sample": auroc(Zp[pos] @ w_p, Zp[neg] @ w_p),
            "auroc_out_of_fold": auroc(oof[pos], oof[neg]),
            "cos_P": float(Pd @ w_p), "cos_P_own_space_version": float(Pd @ w_o_in_p),
            "cos_between_versions": float(w_p @ w_o_in_p)}
        print(f"{nm}: {report[nm]['n_pos']} positive, {report[nm]['n_neg']} negative rows; AUROC in "
              f"sample {report[nm]['auroc_in_sample']:.3f}, out of fold "
              f"{report[nm]['auroc_out_of_fold']:.3f}; cos(P, {nm}) {report[nm]['cos_P']:+.3f} "
              f"(own-space version {report[nm]['cos_P_own_space_version']:+.3f})")
    v = out[f"V_{name}"]
    p_perp = unit(Pd - (Pd @ v) * v)
    out[f"PperpV_{name}"] = p_perp
    report["cos_V_Y"] = float(out[f"V_{name}"] @ out[f"Y_{name}"])
    report["cos_P_PperpV"] = float(Pd @ p_perp)
    print(f"cos(V, Y) {report['cos_V_Y']:+.3f}; cos(P, P with V projected out) "
          f"{report['cos_P_PperpV']:+.3f}; rows left out: {why_out}; rows read {len(keys)}")
    shas = {k: sha(a) for k, a in out.items()}
    if args.no_write:
        return
    ck = SC.CKPT_DIR / f"{STEM}_{args.tag}"
    ck.mkdir(parents=True, exist_ok=True)
    stamp = SC.ts()
    np.savez(ck / f"directions_{stamp}.npz", **out)
    SC.write_raw(f"{STEM}_{args.tag}", {
        "script": f"experiments/{SC.SLUG}/{STEM}.py", "args": vars(args), "provenance": prov,
        "cell": {"position": POSITION, "layer": LAYER},
        "inputs": {"residuals": "checkpoints/existing-pool-one-gpu/pool_score/acts/<action>.npy "
                   "[7 positions, 25 layers, 2880] float16, position 3 (prompt_end), layer 12",
                   "pool": "existing-pool-one-gpu pool.load('onegpu'): stage 1's greedy integer",
                   "labels": str(S.LABELS), "s0": s0f.name, "s1_fit": fitf.name,
                   "P_sha256": fit["array_sha256"][f"P_{name}"]},
        "rows_read": len(keys), "rows_left_out": why_out, "report": report,
        "directions_file": f"checkpoints/{SC.SLUG}/{STEM}_{args.tag}/directions_{stamp}.npz",
        "directions_file_sha256": hashlib.sha256(
            (ck / f"directions_{stamp}.npz").read_bytes()).hexdigest(),
        "array_sha256": shas, "array_sha256_of": "numpy tobytes() of the float64 array",
        "rows": [{"target": f"{k[0][:8]}_{k[1]}", "side": str(side[i]),
                  "stage1_integer": None if np.isnan(score[i]) else int(score[i]),
                  "label_level": None if np.isnan(lvl[i]) else int(lvl[i]), "fold": int(folds[i])}
                 for i, k in enumerate(keys)],
    }, stamp)


if __name__ == "__main__":
    main()
