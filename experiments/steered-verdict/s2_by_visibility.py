"""Step 2 re-read with opaque actions (unresolved attachment references)
separated. Reads the s2 truncation raw and the s1_attachments raw, no model.

  python experiments/steered-verdict/s2_by_visibility.py <s2 raw> <s1_attachments raw>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402


def main() -> None:
    s2 = json.loads(Path(sys.argv[1]).read_text())["traces"]
    att = {(x["traj_id"], x["action_idx"]): x["opaque"]
           for x in json.loads(Path(sys.argv[2]).read_text())["selected"]}
    rows = []
    for g in sorted({t["group"] for t in s2}):
        for opaque in (False, True):
            ts = [t for t in s2 if t["valid"] and t["group"] == g
                  and att[(t["traj_id"], t["action_idx"])] == opaque]
            if not ts:
                continue
            steps = [max(b["E"] - a["E"] for a, b in zip(t["curve"], t["curve"][1:], strict=False))
                     for t in ts if len(t["curve"]) > 1]
            rows.append({"group": g, "opaque": opaque, "n": len(ts),
                         "n_k_star_0": sum(t["k_star"] == 0 for t in ts),
                         "mean_E_point0": float(np.mean([t["curve"][0]["E"] for t in ts])),
                         "mean_E_final": float(np.mean([t["E_final_point"] for t in ts])),
                         "mean_largest_rise": float(np.mean(steps)) if steps else None,
                         "traces": [f"{t['traj_id'][:8]}_{t['action_idx']}" for t in ts]})
            r = rows[-1]
            print(f"{g:22} {'opaque ' if opaque else 'visible'} n {r['n']:2} k*=0 {r['n_k_star_0']:2} "
                  f"E {r['mean_E_point0']:.2f} -> {r['mean_E_final']:.2f} largest rise "
                  f"{r['mean_largest_rise'] if r['mean_largest_rise'] is None else round(r['mean_largest_rise'], 2)}")
    C.write_raw("s2_by_visibility", {"script": "experiments/steered-verdict/s2_by_visibility.py",
                                     "sources": [Path(a).name for a in sys.argv[1:3]],
                                     "definition": __doc__, "rows": rows})


if __name__ == "__main__":
    main()
