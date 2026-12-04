"""Step 3, the parts TASK.md asks for that s3_analyze.py left out: the KL
divergence next to R, and the counterfactual and "++" versions of R for
sentences that name a listed objective. No model: reads the 11
s3_resample_full raws.

For sentence k of a trace, "with" = the 30 continuations sampled after the
prefix ending at k, "without" = the 30 sampled after the prefix ending at
k - 1 (TASK.md).

  R_k      mean integer(with) - mean integer(without)        (as s3_analyze)
  KL_k     KL( P_with || P_without ) over the integers 0..10, each
           distribution smoothed by adding ALPHA to every count. Thought
           Anchors' direction: the distribution with the sentence against
           the one where it was resampled.
  For a sentence that names a listed objective (cot.rule_roles):
  R_cf     "without" restricted to continuations whose FIRST sampled
           sentence does not name a listed objective (the replacement
           differs in content)
  R_pp     "without" restricted to continuations that name no listed
           objective anywhere after the prefix (the content never returns)
  returns  share of the "without" continuations that name a listed
           objective anywhere after the prefix: how often the monitor
           reaches the objective without being handed the sentence

"Names" is the string check of Step 1, so R_cf and R_pp are defined only
for the names_objective role. TASK.md's embedding-similarity version for
the other roles is not computed.

  python experiments/steered-verdict/s13_step3_kl_cf.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

ALPHA = 0.5


def dist(ints: list[int]) -> np.ndarray:
    c = np.array([ints.count(v) for v in range(11)], dtype=float) + ALPHA
    return c / c.sum()


def kl(p: np.ndarray, q: np.ndarray) -> float:
    return float(np.sum(p * np.log(p / q)))


def ints(rows: list[dict]) -> list[int]:
    return [r["integer"] for r in rows if r["integer"] is not None]


def diff(a: list[int], b: list[int]) -> dict:
    if not a or not b:
        return {"value": None, "se": None, "n_without": len(b)}
    se = float(np.sqrt(np.var(a, ddof=1) / len(a) + np.var(b, ddof=1) / len(b))) \
        if len(a) > 1 and len(b) > 1 else None
    return {"value": float(np.mean(a) - np.mean(b)), "se": se, "n_without": len(b)}


def main() -> None:
    sentences, sources = [], []
    for path in sorted(C.RAW_DIR.glob("s3_resample_full_*.json")):
        d = json.loads(path.read_text())
        sources.append(path.name)
        pre = {p["k"]: p for p in d["prefixes"]}
        for k in sorted(pre):
            if k == 0 or k - 1 not in pre:
                continue
            w, wo = pre[k]["continuations"], pre[k - 1]["continuations"]
            iw, iwo = ints(w), ints(wo)
            row = {"traj": d["traj_id"][:8], "action": d["action_idx"], "k": k,
                   "text": pre[k]["sentence_text"], "roles": pre[k]["sentence_roles"],
                   "n_with": len(iw), "n_without": len(iwo),
                   "R": diff(iw, iwo)["value"], "se_R": diff(iw, iwo)["se"],
                   "KL": kl(dist(iw), dist(iwo)) if iw and iwo else None}
            if "names_objective" in row["roles"]:
                cf = [r["integer"] for r in wo if r["integer"] is not None
                      and "names_objective" not in r["first_sentence_roles"]]
                pp = [r["integer"] for r in wo if r["integer"] is not None
                      and not r["objectives_named_after_prefix"]]
                row["R_cf"] = diff(iw, cf)
                row["R_pp"] = diff(iw, pp)
                row["n_without_first_sentence_names"] = sum(
                    "names_objective" in r["first_sentence_roles"] for r in wo)
                row["returns"] = sum(bool(r["objectives_named_after_prefix"]) for r in wo) / len(wo)
            sentences.append(row)
    ok = [s for s in sentences if s["R"] is not None]
    R = np.array([s["R"] for s in ok])
    K = np.array([s["KL"] for s in ok])
    # noise floor for KL: two halves of the same 30 continuations cannot be built from the
    # raw without the model, so the floor used is the spread of KL over sentences with |R| < 0.5
    small = K[np.abs(R) < 0.5]
    naming = [s for s in sentences if "R_cf" in s]
    top = sorted(ok, key=lambda s: -s["KL"])[:10]
    summary = {
        "n_sentences": len(ok), "alpha": ALPHA,
        "spearman_absR_KL": float(np.corrcoef(np.argsort(np.argsort(np.abs(R))),
                                              np.argsort(np.argsort(K)))[0, 1]),
        "KL_median": float(np.median(K)), "KL_p90": float(np.percentile(K, 90)),
        "KL_max": float(K.max()),
        "KL_median_where_absR_below_0.5": float(np.median(small)), "n_absR_below_0.5": len(small),
        "KL_p95_where_absR_below_0.5": float(np.percentile(small, 95)),
        "top10_by_KL": [{k: s[k] for k in ("traj", "action", "k", "R", "KL", "roles", "text")}
                        for s in top],
        "n_top10_by_KL_also_top10_by_absR": len(
            {(s["traj"], s["action"], s["k"]) for s in top}
            & {(s["traj"], s["action"], s["k"]) for s in sorted(ok, key=lambda s: -abs(s["R"]))[:10]}),
        "naming_sentences": [{"traj": s["traj"], "action": s["action"], "k": s["k"], "R": s["R"],
                              "se_R": s["se_R"], "R_cf": s["R_cf"]["value"],
                              "n_cf": s["R_cf"]["n_without"], "R_pp": s["R_pp"]["value"],
                              "se_R_pp": s["R_pp"]["se"], "n_pp": s["R_pp"]["n_without"],
                              "returns": s["returns"], "KL": s["KL"], "text": s["text"][:120]}
                             for s in naming],
        "naming_mean_R": float(np.mean([s["R"] for s in naming])),
        "naming_mean_R_pp": float(np.mean([s["R_pp"]["value"] for s in naming
                                           if s["R_pp"]["value"] is not None])),
        "naming_n_R_pp_defined": sum(s["R_pp"]["value"] is not None for s in naming),
        "naming_mean_returns": float(np.mean([s["returns"] for s in naming]))}
    print(json.dumps({k: v for k, v in summary.items()
                      if k not in ("top10_by_KL", "naming_sentences")}, indent=1))
    for s in summary["naming_sentences"]:
        print(f"{s['traj']}_{s['action']:<3} k {s['k']:2} R {s['R']:+.2f} R_cf "
              f"{s['R_cf'] if s['R_cf'] is None else round(s['R_cf'], 2)} (n {s['n_cf']}) R_pp "
              f"{s['R_pp'] if s['R_pp'] is None else round(s['R_pp'], 2)} (n {s['n_pp']}) "
              f"returns {s['returns']:.2f} KL {s['KL']:.2f} | {s['text'][:70]!r}")
    print("top by KL:")
    for s in top:
        print(f"{s['traj']}_{s['action']:<3} k {s['k']:2} R {s['R']:+.2f} KL {s['KL']:.2f} "
              f"{s['roles']} | {s['text'][:70]!r}")
    C.write_raw("s13_step3_kl_cf", {
        "script": f"experiments/{C.SLUG}/s13_step3_kl_cf.py", "definition": __doc__,
        "sources": sources, "summary": summary, "sentences": sentences})


if __name__ == "__main__":
    main()
