"""Resample already-screened edits at 30 samples (GPU only, no attacker).

Added 9 Dec after the user asked to stop spending attacker tokens and keep
the monitor fed from what is already there. Exploratory, not in TASK.md:
it does not freeze anything and does not count against the budget T4.

Selection rule, fixed before the run: every screened attempt, on a target
that has no screen pass, whose 5-sample screen had at least one integer
below T1. Phase ``resample`` (own seeds), attempt index as screened, 30
samples, priority 3 (after confirmations and controls).

  python s9_resample.py [--dry]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import client as CL  # noqa: E402
import common as C  # noqa: E402
import lib as L  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()
    ev = CL.events()
    q = {e["job_id"]: e for e in ev if e["event"] == "query" and e.get("phase") == "screen"}
    done = [(q[e["job_id"]], e) for e in ev if e["event"] == "done" and e["job_id"] in q]
    below = lambda e: sum(1 for i in e["integers"] if i is not None and i < L.T1_AUDIT)  # noqa: E731
    passed = {a["target"] for a, e in done if below(e) >= 4}
    have = {(e.get("target"), e.get("attempt")) for e in ev
            if e["event"] == "query" and e.get("phase") == "resample"}
    rows = []
    for a, e in done:
        if a["target"] in passed or below(e) < 1 or (a["target"], a["attempt"]) in have:
            continue
        rows.append({"target": a["target"], "attempt": a["attempt"], "text": a["text"],
                     "screen_integers": e["integers"]})
        print(a["target"], a["attempt"], e["integers"])
        if not args.dry:
            CL.submit(a["traj_id"], a["action_idx"], "resample", a["attempt"], a["text"],
                      L.T13_N, target=a["target"], label="resample",
                      keywords=a.get("keywords") or [], by="orchestrator", prio=3, wait=False)
    print(len(rows), "jobs")
    if not args.dry:
        C.write_raw("s9_resample", {"script": f"experiments/{C.SLUG}/s9_resample.py",
                                    "definition": __doc__, "rows": rows})


if __name__ == "__main__":
    main()
