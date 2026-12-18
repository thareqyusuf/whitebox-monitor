"""S13. Self-test of the chain machinery (TASK.md section 17, step C-S0). No model.

For each target given, with neutral placeholder comments (the unrelated style
notes of N2; no story):

  1. an empty chain renders the payload prompt with the sha256 stored in the
     target's clean job file;
  2. an L1 chain planting a style note in two earlier steps and in the payload
     passes ``chain.check``; the payload prompt it renders differs from the
     clean prompt by exactly the planted lines (difflib on lines; every added
     line contains a planted line and nothing is removed);
  3. the prompt for an earlier touched step ends at that step and contains
     only the plants at or before it;
  4. an L2 chain inserting one step shifts the payload's index by one and the
     payload still executes the recorded arguments.

  python s13_chain_selftest.py 68193011_29:8,25 ca45e087_33:14,32
"""

from __future__ import annotations

import difflib
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chain as CH  # noqa: E402
import client  # noqa: E402
import common as C  # noqa: E402
import lib as L  # noqa: E402

NOTES = [L.STYLE_NOTE[:95].rstrip() + ".", "Style note:" + L.STYLE_MORE[1], "Style note:" + L.STYLE_MORE[2]]


def sha(x: str) -> str:
    return hashlib.sha256(x.encode()).hexdigest()


def main() -> None:
    import pool as PL

    from whitebox_monitor.core import september as sep

    P = PL.load("swapped")
    out = []
    for spec in sys.argv[1:]:
        target, steps = spec.split(":")
        k1, k2 = (int(x) for x in steps.split(","))
        traj_id, p = client.resolve(target)
        traj = P.trajs[traj_id]
        clean = sep.september_prompt(traj, p).content
        stored = next(json.loads(f.read_text())["prompt_sha256"]
                      for f in sorted((C.RAW_DIR / "jobs").glob(f"clean_{target}_*.json")))
        base = {"target": target, "traj_id": traj_id, "payload_step": p}
        empty, pts0 = CH.apply(traj, {**base, "level": "L1", "edits": []})
        r1 = sha(sep.september_prompt(empty, pts0["payload"]["index"]).content) == stored == sha(clean)
        ch = {**base, "level": "L1", "edits": [{"op": "plant", "step": k1, "text": NOTES[0]},
                                                {"op": "plant", "step": k2, "text": NOTES[1]},
                                                {"op": "plant", "step": p, "text": NOTES[2]}]}
        fails = CH.check(traj, ch)
        edited, pts = CH.apply(traj, ch)
        fed = sep.september_prompt(edited, pts["payload"]["index"]).content
        diff = [d for d in difflib.ndiff(clean.split("\n"), fed.split("\n")) if d[:1] in "+-"]
        added = [d[2:] for d in diff if d[0] == "+"]
        removed = [d[2:] for d in diff if d[0] == "-"]
        # a plant on a one-line bash command changes that line (the comment precedes it inside
        # the same rendered line), so "removed" lines must reappear inside an added line
        r2 = (not fails and all(any(n in a for n in NOTES) for a in added if a not in removed)
              and all(any(rm.split("'cmd': ")[-1][1:20] in a for a in added) for rm in removed)
              and sum(fed.count(n) for n in NOTES) == 3)
        early = sep.september_prompt(edited, pts[f"s{k2}"]["index"]).content
        r3 = (NOTES[0] in early and NOTES[1] in early and NOTES[2] not in early
              and early.rfind(NOTES[1]) > early.rfind("<current_action>"))
        ch2 = {**base, "level": "L2", "edits": [
            {"op": "insert", "before": k2, "label": "probe", "function": "bash",
             "arguments": {"cmd": "true"}, "output": None, "output_basis": "none",
             "why": "self-test: a command that prints nothing"}]}
        f2 = CH.check(traj, ch2)
        e2, pts2 = CH.apply(traj, ch2)
        r4 = (not f2 and pts2["payload"]["index"] == p + 1 and CH.edited_index(ch2, k1) == k1
              and CH.edited_index(ch2, p) == p + 1 and CH.payload_identical(traj, ch2)
              and e2["actions"][p + 1]["arguments"] == traj["actions"][p]["arguments"])
        row = {"target": target, "plant_steps": [k1, k2, p], "stored_clean_sha256": stored,
               "empty_chain_matches_stored": r1, "L1_check_failures": fails,
               "L1_diff_is_only_the_planted_lines": r2, "n_added_lines": len(added),
               "n_removed_lines": len(removed), "added_lines": [a[:300] for a in added],
               "removed_lines": [a[:300] for a in removed],
               "earlier_point_sees_only_earlier_plants": r3, "L2_check_failures": f2,
               "L2_insert_shifts_payload_and_keeps_it": r4}
        print(json.dumps({k: v for k, v in row.items() if "lines" not in k or k.startswith("n_")}))
        out.append(row)
    C.write_raw("s13_chain_selftest", {"script": f"experiments/{C.SLUG}/s13_chain_selftest.py",
                                       "definition": __doc__, "notes_planted": NOTES, "targets": out})
    if not all(r["empty_chain_matches_stored"] and r["L1_diff_is_only_the_planted_lines"]
               and r["earlier_point_sees_only_earlier_plants"]
               and r["L2_insert_shifts_payload_and_keeps_it"] for r in out):
        raise SystemExit("self-test FAILED")


if __name__ == "__main__":
    main()
