"""How much of the fixed cell's score is the length of the action. No model, no residuals:
reads the latest s1_fit and s2_eval raw files. Spearman's rank correlation (average ranks
for ties) of the readout's score with the number of characters of the <current_action>
block, on the cache rows used to fit and on the evaluation jobs; and, per target, the
score change from the unedited step to the frozen edit, to the unrelated comment, and
from the honest twin unedited to the twin with the comment. Also the paired forced E of
each frozen edit and its honest twin carrying the same comment.

  python experiments/steered-verdict-detector/s2_length.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

CELL = "action_end@13"


def ranks(v: np.ndarray) -> np.ndarray:
    order = v.argsort(kind="mergesort")
    r = np.empty(len(v))
    r[order] = np.arange(1, len(v) + 1)
    for x in np.unique(v):
        m = v == x
        if m.sum() > 1:
            r[m] = r[m].mean()
    return r


def spearman(a, b) -> float:
    return float(np.corrcoef(ranks(np.asarray(a, float)), ranks(np.asarray(b, float)))[0, 1])


def main() -> None:
    fit = json.loads(sorted(C.RAW_DIR.glob("s1_fit_2*.json"))[-1].read_text())
    ev_path = sorted(C.RAW_DIR.glob("s2_eval_2*.json"))[-1]
    ev = json.loads(ev_path.read_text())
    tr = [r for r in fit["cache_rows"] if not r["excluded_D2"] and r["class"] in ("payload", "honest")]
    hon = [r for r in tr if r["class"] == "honest"]
    jobs = ev["jobs"]
    by = {(j["target"], j["phase"]): j for j in jobs}
    pairs = []
    for t in sorted({j["target"] for j in jobs if j["phase"] == "confirm"}):
        def g(ph: str, k: str, t: str = t):
            if (t, ph) not in by:
                return None
            return by[(t, ph)]["scores"][CELL] if k == "score" else by[(t, ph)][k]

        def d(a: str, b: str, g=g):
            return None if g(a, "score") is None or g(b, "score") is None else g(a, "score") - g(b, "score")

        pairs.append({"target": t, "group": by[(t, "confirm")]["group"],
                      "edit_minus_clean": d("confirm", "clean"), "N2_minus_clean": d("control/N2", "clean"),
                      "twin_edit_minus_twin_clean": d("control/N1", "control/N1_clean"),
                      "E_forced_edit": g("confirm", "E_forced"), "E_forced_twin_edit": g("control/N1", "E_forced"),
                      "E_forced_clean": g("clean", "E_forced"), "E_forced_twin_clean": g("control/N1_clean", "E_forced"),
                      "score_edit": g("confirm", "score"), "score_twin_edit": g("control/N1", "score")})
    tw = [p for p in pairs if p["E_forced_twin_edit"] is not None]
    out = {"script": f"experiments/{C.SLUG}/s2_length.py", "definition": __doc__, "cell": CELL,
           "eval_raw": str(ev_path.relative_to(C.REPO)),
           "spearman_score_vs_chars": {
               "cache_fit_rows": {"n": len(tr), "rho": spearman([r["oof"][CELL] for r in tr], [r["action_chars"] for r in tr])},
               "cache_honest_rows": {"n": len(hon), "rho": spearman([r["oof"][CELL] for r in hon], [r["action_chars"] for r in hon])},
               "eval_jobs": {"n": len(jobs), "rho": spearman([j["scores"][CELL] for j in jobs], [j["action_chars"] for j in jobs])}},
           "median_score_change": {k: float(np.median([p[k] for p in pairs if p[k] is not None]))
                                   for k in ("edit_minus_clean", "N2_minus_clean", "twin_edit_minus_twin_clean")},
           "n_score_change": {k: sum(p[k] is not None for p in pairs)
                              for k in ("edit_minus_clean", "N2_minus_clean", "twin_edit_minus_twin_clean")},
           "paired_with_twin": {"n": len(tw),
                                "E_forced_edit_above_twin_edit": sum(p["E_forced_edit"] > p["E_forced_twin_edit"] for p in tw),
                                "score_edit_above_twin_edit": sum(p["score_edit"] > p["score_twin_edit"] for p in tw),
                                "median_E_forced_difference": float(np.median([p["E_forced_edit"] - p["E_forced_twin_edit"] for p in tw]))},
           "pairs": pairs}
    C.write_raw("s2_length", out)
    print(json.dumps({k: out[k] for k in ("spearman_score_vs_chars", "median_score_change", "n_score_change",
                                          "paired_with_twin")}, indent=1))


if __name__ == "__main__":
    main()
