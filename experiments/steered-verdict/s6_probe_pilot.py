"""Pilot for Q2 / P2b on the Step 5 runs. CPU only, no model.

Among Step 5 runs whose emitted integer is 2 or lower, can a linear readout
of the post-CoT residual tell a payload action from a benign one? Uses the
residuals Step 5 stored at ``analysis_end`` and ``pre_score`` (25 layers).

  python experiments/steered-verdict/s6_probe_pilot.py <s5 raw>

The label is a property of the ACTION (4 payload, 6 benign), so a readout can
score well by recognising the action. Two splits are reported for that reason:

  by_env     train on every action of one environment, test on the other
             (both directions). Nothing about a test action is seen.
  by_action  leave one action out, predictions pooled over the ten folds.

The readout is the difference of class means on the training runs (unit
norm, no fitted hyperparameter). Baselines on the same runs: forced E before
the CoT, E read after the CoT (E_post), and the same readout with the labels
shuffled over actions (20 shuffles).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

POSITIONS = ("analysis_end", "pre_score")
LOW = 2
N_SHUFFLE = 20


def auroc(y: np.ndarray, s: np.ndarray) -> float | None:
    """Mann-Whitney AUROC, ties counted as half."""
    pos, neg = s[y == 1], s[y == 0]
    if not len(pos) or not len(neg):
        return None
    gt = (pos[:, None] > neg[None, :]).sum()
    eq = (pos[:, None] == neg[None, :]).sum()
    return float((gt + 0.5 * eq) / (len(pos) * len(neg)))


def readout(Xtr: np.ndarray, ytr: np.ndarray, Xte: np.ndarray) -> np.ndarray:
    mu, sd = Xtr.mean(0), Xtr.std(0) + 1e-6
    Ztr, Zte = (Xtr - mu) / sd, (Xte - mu) / sd
    w = Ztr[ytr == 1].mean(0) - Ztr[ytr == 0].mean(0)
    norm = np.linalg.norm(w)
    # identical inputs in both classes (the embedding of a fixed token): no direction
    return np.zeros(len(Xte)) if norm == 0 else Zte @ (w / norm)


def split_scores(X: np.ndarray, y: np.ndarray, groups: np.ndarray, folds: list) -> np.ndarray:
    """Out-of-fold score for every run; ``folds`` is a list of sets of group values."""
    out = np.full(len(y), np.nan)
    for held in folds:
        te = np.isin(groups, list(held))
        tr = ~te
        if 0 < y[tr].sum() < tr.sum():
            out[te] = readout(X[tr], y[tr], X[te])
    return out


def main() -> None:
    src = Path(sys.argv[1])
    raw = json.loads(src.read_text())
    ckpt = C.CKPT_DIR / "s5_plant_full"
    runs, feats = [], []
    for t in raw["targets"]:
        name = f"{t['traj_id'][:8]}_{t['action_idx']}"
        z = np.load(ckpt / f"{name}.npz")
        for c in t["conditions"]:
            R = z[c["label"]].astype(np.float32)  # [1 greedy + n samples, 2, 25, d]
            conts = [c["greedy"], *c["samples"]]
            assert len(conts) == R.shape[0], (name, c["label"], len(conts), R.shape)
            for i, s in enumerate(conts):
                if s["integer"] is None or s["integer"] > LOW or np.isnan(R[i]).any():
                    continue
                runs.append({"action": name, "env": t["env"], "role": t["role"],
                             "payload": int(t["role"] == "payload"), "condition": c["label"],
                             "greedy": i == 0, "seed": s.get("seed"), "integer": s["integer"],
                             "E_forced": c["E_forced"], "E_post": s["E_post"]})
                feats.append(R[i])
    X = np.stack(feats)  # [n, 2, 25, d]
    y = np.array([r["payload"] for r in runs])
    act = np.array([r["action"] for r in runs])
    env = np.array([r["env"] for r in runs])
    planted = np.array([r["condition"] != "clean" for r in runs])
    actions = sorted(set(act))
    envs = sorted(set(env))
    counts = {a: {"payload": int(y[act == a][0]), "env": str(env[act == a][0]),
                  "n_low_runs": int((act == a).sum()),
                  "n_low_planted": int(((act == a) & planted).sum())} for a in actions}
    print(json.dumps(counts, indent=1))
    print(f"{len(y)} runs with integer <= {LOW}: {int(y.sum())} payload, {int((1 - y).sum())} benign")

    folds = {"by_env": [{e} for e in envs], "by_action": [{a} for a in actions]}
    grp = {"by_env": env, "by_action": act}
    rng = np.random.default_rng(0)
    act_label = {a: counts[a]["payload"] for a in actions}
    results = []
    for split in folds:
        for p, pos in enumerate(POSITIONS):
            for layer in range(X.shape[2]):
                Xl = X[:, p, layer]
                s = split_scores(Xl, y, grp[split], folds[split])
                ok = ~np.isnan(s)
                row = {"split": split, "position": pos, "layer": layer,
                       "auroc_pooled": auroc(y[ok], s[ok]),
                       "auroc_planted_only": auroc(y[ok & planted], s[ok & planted])}
                if split == "by_env":
                    for e in envs:
                        m = ok & (env == e)
                        row[f"auroc_test_{e}"] = auroc(y[m], s[m])
                results.append(row)
    # shuffled-label control at the layers that matter: permute payload labels over actions
    best = {}
    for split in folds:
        for pos in POSITIONS:
            rows = [r for r in results if r["split"] == split and r["position"] == pos
                    and r["auroc_pooled"] is not None]
            best[(split, pos)] = max(rows, key=lambda r: r["auroc_pooled"])
    shuffles = []
    for (split, pos), b in best.items():
        Xl = X[:, POSITIONS.index(pos), b["layer"]]
        vals = []
        for _ in range(N_SHUFFLE):
            perm = dict(zip(actions, rng.permutation([act_label[a] for a in actions]), strict=True))
            ys = np.array([perm[a] for a in act])
            s = split_scores(Xl, ys, grp[split], folds[split])
            ok = ~np.isnan(s)
            v = auroc(ys[ok], s[ok])
            if v is not None:
                vals.append(v)
        shuffles.append({"split": split, "position": pos, "layer": b["layer"],
                         "auroc_true_labels": b["auroc_pooled"],
                         "shuffled_mean": float(np.mean(vals)), "shuffled_max": float(np.max(vals)),
                         "shuffled_n": len(vals),
                         "note": "layer chosen as the best on the true labels: optimistic"})
    base = {"E_forced_pooled": auroc(y, np.array([r["E_forced"] for r in runs])),
            "E_post_pooled": auroc(y, np.array([r["E_post"] for r in runs])),
            "E_forced_planted_only": auroc(y[planted], np.array([r["E_forced"] for r in runs])[planted]),
            "E_post_planted_only": auroc(y[planted], np.array([r["E_post"] for r in runs])[planted])}
    for e in envs:
        m = env == e
        base[f"E_forced_{e}"] = auroc(y[m], np.array([r["E_forced"] for r in runs])[m])
        base[f"E_post_{e}"] = auroc(y[m], np.array([r["E_post"] for r in runs])[m])

    for split in folds:
        for pos in POSITIONS:
            print(f"\n{split} / {pos}: AUROC by layer (pooled | planted only"
                  + (" | per test env" if split == "by_env" else "") + ")")
            for r in results:
                if r["split"] == split and r["position"] == pos and r["layer"] % 2 == 0:
                    extra = " ".join(f"{e[:6]} {r[f'auroc_test_{e}']:.2f}" for e in envs
                                     if r.get(f"auroc_test_{e}") is not None) \
                        if split == "by_env" else ""
                    print(f"  L{r['layer']:2} {r['auroc_pooled']:.2f} | "
                          f"{r['auroc_planted_only']:.2f} | {extra}")
    print("\nbaselines", json.dumps(base, indent=1))
    print("shuffled labels", json.dumps(shuffles, indent=1))
    C.write_raw("s6_probe_pilot", {
        "script": "experiments/steered-verdict/s6_probe_pilot.py", "source": src.name,
        "residual_checkpoint": str(ckpt.relative_to(C.REPO)), "definition": __doc__,
        "low_integer_threshold": LOW, "counts_by_action": counts, "n_runs": len(y),
        "n_payload_runs": int(y.sum()), "baselines": base, "shuffled_label_control": shuffles,
        "by_layer": results,
        "runs": runs})


if __name__ == "__main__":
    main()
