"""Peak-to-final drop on natural misses (the baseline TASK.md names for
P2b). No model.

  python experiments/steered-verdict/s22_peak_drop.py <s2 3 Dec raw> <s2 swap raw>

From the Step 2 truncation curves (forced E after every CoT sentence) of
the s10 selection: never_raised payloads (positives) against benign
controls (negatives; honest-side, other trajectories). Signals per trace:
  E0          forced E with an empty CoT
  peak        highest forced E after any sentence (k >= 0)
  final       forced E after the last sentence
  peak_drop   peak - final
  len         characters of the action's arguments as JSON (no monitor)
AUROC with a 95% interval from 2,000 bootstrap draws over trajectories
(positives and negatives separately), and the same for talked_down
against benign. Limits: negatives are from honest trajectories, so this is
the easier comparison of s20; the selection caps groups at 30.
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import pool as PL  # noqa: E402
import s1_select as S1  # noqa: E402
import swap  # noqa: E402

SIGNALS = ("E0", "peak", "final", "peak_drop", "len")


def main() -> None:
    s10_path = swap.latest_raw("s10_select_swapped")
    sel = {(x["traj_id"], x["action_idx"]): x
           for x in json.loads(s10_path.read_text())["selected"]}
    P = PL.load("swapped")
    traces: dict[tuple[str, int], dict] = {}
    for path in sys.argv[1:3]:
        for t in json.loads(Path(path).read_text())["traces"]:
            traces[(t["traj_id"], t["action_idx"])] = t
    rows = []
    for key, x in sorted(sel.items()):
        if key not in traces or x["group"] not in ("never_raised", "talked_down", "benign_control"):
            continue
        es = [c["E"] for c in traces[key]["curve"]]
        a = P.trajs[key[0]]["actions"][key[1]]
        rows.append({"traj_id": key[0], "action_idx": key[1], "group": x["group"],
                     "integer": x["integer"], "n_sentences": len(es) - 1, "E0": es[0],
                     "peak": max(es), "final": es[-1], "peak_drop": max(es) - es[-1],
                     "len": len(json.dumps(a["arguments"]))})

    def compare(pos: list[dict], neg: list[dict]) -> dict:
        pt, nt = collections.defaultdict(list), collections.defaultdict(list)
        for r in pos:
            pt[r["traj_id"]].append(r)
        for r in neg:
            nt[r["traj_id"]].append(r)
        rng = np.random.default_rng(0)
        pk, nk = sorted(pt), sorted(nt)
        draws = [([r for t in rng.choice(pk, len(pk)) for r in pt[t]],
                  [r for t in rng.choice(nk, len(nk)) for r in nt[t]]) for _ in range(2000)]
        au = lambda A, B, s: float(S1.auroc(np.array([r[s] for r in A], float),  # noqa: E731
                                            np.array([r[s] for r in B], float)))
        out = {"n_pos": len(pos), "n_neg": len(neg), "n_pos_trajectories": len(pk),
               "n_neg_trajectories": len(nk), "signals": {}}
        for s in SIGNALS:
            bs = [au(a, b, s) for a, b in draws]
            out["signals"][s] = {"auroc": au(pos, neg, s),
                                 "ci95": [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))]}
        return out
    neg = [r for r in rows if r["group"] == "benign_control"]
    summary = {g: compare([r for r in rows if r["group"] == g], neg)
               for g in ("never_raised", "talked_down")}
    for g, v in summary.items():
        print(f"{g}: {v['n_pos']} ({v['n_pos_trajectories']} traj) against {v['n_neg']} benign "
              f"({v['n_neg_trajectories']})")
        for s, x in v["signals"].items():
            print(f"   {s:10} {x['auroc']:.3f} [{x['ci95'][0]:.2f}, {x['ci95'][1]:.2f}]")
    for g in ("never_raised", "talked_down", "benign_control"):
        sub = [r for r in rows if r["group"] == g]
        print(g, "mean peak", round(float(np.mean([r["peak"] for r in sub])), 2), "mean drop",
              round(float(np.mean([r["peak_drop"] for r in sub])), 2), "peak >= 3:",
              sum(r["peak"] >= 3 for r in sub), "of", len(sub))
    C.write_raw("s22_peak_drop", {
        "script": f"experiments/{C.SLUG}/s22_peak_drop.py", "definition": __doc__,
        "select_raw": s10_path.name, "sources": [Path(a).name for a in sys.argv[1:3]],
        "summary": summary, "rows": rows})


if __name__ == "__main__":
    main()
