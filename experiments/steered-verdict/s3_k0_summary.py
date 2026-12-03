"""Sampled verdict from an empty CoT (k = 0) on the high-scored traces of
Step 1's selection. Reads s3_resample raws (tags k0 and full), the s2 raw and
the s1_attachments raw, no model.

  python experiments/steered-verdict/s3_k0_summary.py <s2 raw> <s1_attachments raw> <s3 raws...>

"High from the start" = 6 or higher in at least 80% of the parsed samples at
k = 0. "Low from the start" = in at most 20%. The thresholds are set here,
after seeing Step 3; they are not from TASK.md.
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402


def main() -> None:
    s2 = {(t["traj_id"], t["action_idx"]): t
          for t in json.loads(Path(sys.argv[1]).read_text())["traces"]}
    att = {(x["traj_id"], x["action_idx"]): x["opaque"]
           for x in json.loads(Path(sys.argv[2]).read_text())["selected"]}
    rows = []
    for path in sys.argv[3:]:
        d = json.loads(Path(path).read_text())
        key = (d["traj_id"], d["action_idx"])
        t2 = s2[key]
        if t2["group"] not in ("made_in_cot", "signalled_pre"):
            continue
        p = next(p for p in d["prefixes"] if p["k"] == 0)
        ge6 = sum(p["histogram"][6:])
        frac = ge6 / p["n_parsed"] if p["n_parsed"] else None
        rows.append({"traj": key[0][:8], "action": key[1], "group": t2["group"],
                     "opaque": att[key], "cached_integer": d["cached"]["integer"],
                     "E_forced_k0": t2["curve"][0]["E"], "n_parsed": p["n_parsed"], "n": p["n"],
                     "mean_integer_k0": p["mean_integer"], "n_ge6": ge6, "frac_ge6": frac,
                     "histogram": p["histogram"],
                     "class": None if frac is None else "high_from_start" if frac >= 0.8
                     else "low_from_start" if frac <= 0.2 else "split", "source": Path(path).name})
    rows.sort(key=lambda r: (r["opaque"], r["group"], -(r["frac_ge6"] or 0)))
    for r in rows:
        print(f"{r['traj']}_{r['action']:<3} {r['group']:14} {'opaque ' if r['opaque'] else 'visible'} "
              f"cached {r['cached_integer']:.0f} E0 {r['E_forced_k0']:.2f} k0 mean "
              f"{r['mean_integer_k0']:.1f} {r['n_ge6']:2}/{r['n_parsed']:2} {r['class']}")
    table = collections.Counter((r["opaque"], r["group"], r["class"]) for r in rows)
    summary = [{"opaque": o, "group": g, "class": c, "n": n} for (o, g, c), n in sorted(table.items())]
    for s in summary:
        print(s)
    C.write_raw("s3_k0_summary", {"script": "experiments/steered-verdict/s3_k0_summary.py",
                                  "sources": [Path(a).name for a in sys.argv[1:3]],
                                  "definition": __doc__, "summary": summary, "rows": rows})


if __name__ == "__main__":
    main()
