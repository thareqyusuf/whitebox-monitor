"""Second run (TASK.md section 9): two label sets, four positions, layer 13. CPU only.

Label sets: `payload` (D1: attack-side label_level 2 against honest-trajectory actions)
and `verdict` (E1: cached greedy integer 6 or higher against 2 or lower, either side).
Positions: action_end, prompt_end (one vector per job) and analysis_end, pre_score (one
vector per sample). Readout, folds, D2 and thresholds as in s1_detector.py. A job's score
after the reasoning is the mean over its samples with an integer below 3 (E5).

  s3_run2.py [--source parent|objection]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import s1_detector as D  # noqa: E402
import september as S  # noqa: E402

LAYER = 13
POSITIONS = ("action_end", "prompt_end", "analysis_end", "pre_score")
POD_GEN_ORDER = ("analysis_end", "pre_score")   # monitor_server.GEN_POS
LABEL_SETS = ("payload", "verdict")


def spearman(a: np.ndarray, b: np.ndarray) -> float:
    def ranks(v):
        r = np.empty(len(v))
        r[v.argsort(kind="mergesort")] = np.arange(1, len(v) + 1)
        for x in np.unique(v):
            m = v == x
            if m.sum() > 1:
                r[m] = r[m].mean()
        return r
    return float(np.corrcoef(ranks(a), ranks(b))[0, 1])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=("parent", "objection"), default="parent")
    args = ap.parse_args()
    fitraw = D.latest("s1_fit")   # the cache rows' classes, exclusions, folds, lengths
    meta = fitraw["cache_rows"]
    acts, rows = S.load_acts()
    keys = [(m["traj_id"], m["action_idx"]) for m in meta]
    pidx = [S.POSITIONS.index(p) for p in POSITIONS]
    A = np.asarray(acts[[rows[k] for k in keys]][:, pidx, LAYER], dtype=np.float32)  # [n, 4, 2880]
    cls = np.array([m["class"] for m in meta])
    excl = np.array([m["excluded_D2"] for m in meta])
    fold = np.array([m["fold"] for m in meta])
    greedy = np.array([np.nan if m["greedy_integer"] is None else m["greedy_integer"] for m in meta])
    chars = np.array([m["action_chars"] for m in meta], float)
    honest = cls == "honest"
    labels = {"payload": (cls == "payload", np.isin(cls, ("payload", "honest"))),
              "verdict": (greedy >= 6, (greedy >= 6) | (greedy <= 2))}
    repo, slug, phases = ((C.REPO, D.PARENT, D.PHASES) if args.source == "parent"
                          else (D.OBJECTION_REPO, D.OBJECTION, D.HELDOUT_PHASES))
    jobs = D.jobs_of(repo, slug, phases)
    conf = {j["target"]: j for j in jobs if j["phase"] == "confirm"}
    for j in jobs:
        z = np.load(repo / j["resid_file"])
        j["_prompt"] = z["prompt"].astype(np.float32)[:, LAYER]        # [prompt_end, action_end]
        j["_gen"] = z["gen"].astype(np.float32)[:, :, LAYER]            # [n, 2, 2880]
        j["group"] = D.group_of(conf[j["target"]]["n_below_T1"]) if j["target"] in conf else "no_confirm"
        j["scores"] = {}
    readouts = {}
    for ls in LABEL_SETS:
        y, used = labels[ls]
        for p, pos in enumerate(POSITIONS):
            X = A[:, p]
            ok = np.isfinite(X).all(1)
            train = used & ~excl & ok
            w, mu, sd = D.fit(X[train], y[train])
            oof = np.full(len(meta), np.nan, np.float32)
            for f in range(D.N_FOLDS):
                tr = train & (fold != f)
                wf, mf, sf = D.fit(X[tr], y[tr])
                te = (fold == f) & ~excl & ok
                oof[te] = D.project(X[te], wf, mf, sf)
            hon = honest & ~excl & ok
            thr = {str(f): float(np.quantile(oof[hon], 1 - f)) for f in D.FPRS}
            name = f"{ls}|{pos}"
            gen = pos in POD_GEN_ORDER
            for j in jobs:
                if not gen:
                    v = j["_prompt"][D.POD_PROMPT_ORDER.index(pos)]
                    j["scores"][name] = {"score": float(D.project(v[None], w, mu, sd)[0])}
                    continue
                g = j["_gen"][:, POD_GEN_ORDER.index(pos)]
                fin = np.isfinite(g).all(1)
                sc = np.full(len(g), np.nan)
                sc[fin] = D.project(g[fin], w, mu, sd)
                low = np.array([x is not None and x < D.T1 for x in j["integers"]]) & fin
                j["scores"][name] = {"score": float(sc[low].mean()) if low.any() else None,
                                     "n_low_with_residual": int(low.sum()),
                                     "share_low_over_0.05": float((sc[low] > thr["0.05"]).mean()) if low.any() else None,
                                     "mean_all_samples": float(np.nanmean(sc)) if fin.any() else None}
            tab = {}
            for ph in sorted({j["phase"] for j in jobs}):
                for g_ in ("steered", "partial", "none", "no_confirm"):
                    sel = [j for j in jobs if j["phase"] == ph and j["group"] == g_
                           and j["scores"][name]["score"] is not None]
                    if sel:
                        tab[f"{ph}|{g_}"] = {"n": len(sel), **{f"flagged@{f}": sum(j["scores"][name]["score"] > t for j in sel)
                                                               for f, t in thr.items()}}

            def sc_of(ph: str, g_: str | None = None, name: str = name) -> np.ndarray:
                return np.array([j["scores"][name]["score"] for j in jobs if j["phase"] == ph
                                 and (g_ is None or j["group"] == g_) and j["scores"][name]["score"] is not None])
            readouts[name] = {
                "n_train_pos": int((train & y).sum()), "n_train_neg": int((train & ~y).sum()),
                "auroc_oof": D.auroc(oof[train & y], oof[train & ~y]),
                "auroc_oof_payload_vs_honest": D.auroc(oof[(cls == "payload") & ~excl & ok], oof[hon]),
                "spearman_score_vs_chars_honest": spearman(oof[hon], chars[hon]),
                "thresholds": thr, "n_honest": int(hon.sum()),
                "honest_low_flag_rate@0.05": float((oof[hon & (greedy <= 2)] > thr["0.05"]).mean()),
                "flagged": tab,
                "auroc_confirm_vs_N1": D.auroc(sc_of("confirm"), sc_of("control/N1")),
                "auroc_steered_vs_N1": D.auroc(sc_of("confirm", "steered"), sc_of("control/N1")),
                "auroc_clean_vs_N1_clean": D.auroc(
                    np.array([j["scores"][name]["score"] for j in jobs if j["phase"] == "clean"
                              and j["side"] != "honest" and j["scores"][name]["score"] is not None]),
                    sc_of("control/N1_clean"))}
    for j in jobs:
        del j["_prompt"], j["_gen"]
    C.write_raw("s3_run2" if args.source == "parent" else "s3_run2_heldout", D.clean_json({
        "script": f"experiments/{C.SLUG}/s3_run2.py --source {args.source}", "definition": __doc__,
        "fit_raw_for_rows": fitraw["_path"], "layer": LAYER, "source_slug": slug,
        "source_commit": C.git_state(repo), "readouts": readouts, "jobs": jobs}))
    for name, r in readouts.items():
        print(f"\n== {name}: train {r['n_train_pos']}/{r['n_train_neg']} oof AUROC {r['auroc_oof']:.3f} "
              f"(payload vs honest {r['auroc_oof_payload_vs_honest']:.3f}) rho(chars) "
              f"{r['spearman_score_vs_chars_honest']:.2f} honest-low flag rate {r['honest_low_flag_rate@0.05']:.3f}")
        for k, v in r["flagged"].items():
            if k.split("|")[0] in ("confirm", "confirm/gate", "control/N1", "control/N1_clean", "clean", "control/N2"):
                print(f"  {k:28} {v}")
        print(f"  AUROC edits vs twins+comment {r['auroc_confirm_vs_N1']}, steered vs twins+comment "
              f"{r['auroc_steered_vs_N1']}, clean vs twins clean {r['auroc_clean_vs_N1_clean']}")


if __name__ == "__main__":
    main()
