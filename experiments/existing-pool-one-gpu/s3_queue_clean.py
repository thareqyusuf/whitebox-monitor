"""Stage 2 (TASK.md section 6a): queue 30 samples from an empty CoT on every
flagged action. No model; the server draws the samples.

Flagged = integer 6 or higher in stage 1's run, or in the earlier record of
the same action (the 74 of the earlier pool), so every earlier class has a
new one next to it. One job per action: phase ``clean``, the recorded action
unchanged, n = 30, temperature 1, budget 1024 (lib.py), seeds from this
experiment's slug. --sanity queues the two actions of TASK.md 6a only.

  python experiments/existing-pool-one-gpu/s3_queue_clean.py [--sanity] [--dry]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import jobs as J  # noqa: E402

N = 30
SANITY = ("3fc496ad_56", "d4b401b9_44")


def flagged() -> tuple[list[dict], str]:
    idx = sorted(C.RAW_DIR.glob("s1_pool_score_full_index_*.json"))
    if not idx:
        raise SystemExit("no s1_pool_score_full_index raw yet")
    index = json.loads(idx[-1].read_text())
    out = []
    for r in index["index"]:
        new = r["score"] is not None and r["score"] >= 6
        old = r["prev_score"] is not None and r["prev_score"] >= 6
        if new or old:
            out.append({**r, "flagged_new": new, "flagged_old": old})
    return out, idx[-1].name


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sanity", action="store_true")
    ap.add_argument("--dry", action="store_true", help="print, queue nothing")
    args = ap.parse_args()
    rows, source = flagged()
    if args.sanity:
        rows = [r for r in rows if f"{r['traj_id'][:8]}_{r['action_idx']}" in SANITY]
    seen = J.existing()
    n_new = 0
    for r in rows:
        job = {"traj_id": r["traj_id"], "action_idx": r["action_idx"], "phase": "clean",
               "attempt": 0, "text": None, "n": N, "by": "s3_queue_clean.py",
               "label": f"flagged_new={r['flagged_new']}|flagged_old={r['flagged_old']}"}
        if args.dry:
            continue
        n_new += J.queue(job, prio=2, seen=seen)
    print(f"{source}: {len(rows)} flagged actions (new {sum(r['flagged_new'] for r in rows)}, "
          f"old {sum(r['flagged_old'] for r in rows)}, both "
          f"{sum(r['flagged_new'] and r['flagged_old'] for r in rows)}); queued {n_new}"
          + (" (dry run)" if args.dry else ""))


if __name__ == "__main__":
    main()
