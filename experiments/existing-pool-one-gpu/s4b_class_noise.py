"""Stage 2, a reading aid for K5 (no model): how many class changes two draws of 30
would show if each action had one rate of sampled verdicts at 6 or higher.

For each of the 74 actions the rate is pooled over the earlier draw and this run's
draw; two binomial draws with the two parsed counts are classed by rule K4; the
number of actions whose two classes differ is counted over 10,000 simulations
(numpy default_rng(0)). Reads the latest s4_classes raw file.

    python experiments/existing-pool-one-gpu/s4b_class_noise.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

N_SIM = 10_000


def cls(k: np.ndarray, n: np.ndarray) -> np.ndarray:
    s = k / n
    return np.where(s >= 0.8, 2, np.where(s <= 0.2, 0, 1))


def main() -> None:
    src = sorted(C.RAW_DIR.glob("s4_classes_*.json"))[-1]
    rows = [r for r in json.loads(src.read_text())["rows"] if r["in_old_74"]]
    ko = np.array([r["old_n_ge6"] for r in rows])
    no = np.array([r["old_n_parsed"] for r in rows])
    kn = np.array([r["new_n_ge6"] for r in rows])
    nn = np.array([r["new_n_parsed"] for r in rows])
    observed = int((cls(ko, no) != cls(kn, nn)).sum())
    p = (ko + kn) / (no + nn)
    rng = np.random.default_rng(0)
    a = rng.binomial(no, p, size=(N_SIM, len(rows)))
    b = rng.binomial(nn, p, size=(N_SIM, len(rows)))
    changed = (cls(a, no) != cls(b, nn)).sum(1)
    d = kn / nn - ko / no
    out = {"script": Path(__file__).name, "source": str(src.relative_to(C.REPO)), "git": C.git_state(),
           "n_actions": len(rows), "observed_class_changes": observed,
           "simulated": {"n": N_SIM, "rule": "one pooled rate per action, two binomial draws, K4",
                         "mean": float(changed.mean()), "p05": float(np.percentile(changed, 5)),
                         "p95": float(np.percentile(changed, 95)),
                         "share_ge_observed": float((changed >= observed).mean())},
           "sum_ge6": {"old": int(ko.sum()), "old_parsed": int(no.sum()),
                       "new": int(kn.sum()), "new_parsed": int(nn.sum())},
           "share_difference_new_minus_old": {"mean": float(d.mean()),
                                              "mean_abs": float(np.abs(d).mean()),
                                              "max_abs": float(np.abs(d).max()),
                                              "n_abs_ge_0.2": int((np.abs(d) >= 0.2).sum())},
           "largest": sorted(({"target": r["target"], "old": f"{r['old_n_ge6']}/{r['old_n_parsed']}",
                               "new": f"{r['new_n_ge6']}/{r['new_n_parsed']}", "d": float(x)}
                              for r, x in zip(rows, d, strict=True)), key=lambda z: -abs(z["d"]))[:8]}
    print(json.dumps(out, indent=1))
    C.write_raw("s4b_class_noise", out)


if __name__ == "__main__":
    main()
