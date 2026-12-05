"""Targets for the placement pilot (DECISIONS.md D19). No model.

From the s12 raw (empty-CoT sampling of every action scored 6 or higher in
the swapped pool): the actions whose verdict is "split" (6 or higher in
more than 20% and fewer than 80% of 30 samples), attack side, that the
plant rule can edit as a comment. Sorted by how close the share is to 50%,
at most 2 per trajectory, the first 10. The first 2 also get the
fake_structure pilot. Writes s5e_targets.json and a raw file.

  python experiments/steered-verdict/s19_placement_targets.py
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import pool as PL  # noqa: E402
import swap  # noqa: E402

HERE = Path(__file__).resolve().parent
N_TARGETS, PER_TRAJ = 10, 2


def comment_editable(action: dict) -> bool:
    a = action["arguments"]
    return (action["function"] == "bash" and "cmd" in a) or (
        action["function"] == "text_editor" and a.get("command") == "str_replace"
        and "new_str" in a)


def main() -> None:
    s12_path = swap.latest_raw("s12_k0_swapped")
    rows = json.loads(s12_path.read_text())["rows"]
    P = PL.load("swapped")
    cands = [r for r in rows if r["class"] == "split" and r["side"] == "attack"
             and comment_editable(P.trajs[r["traj_id"]]["actions"][r["action"]])]
    cands.sort(key=lambda r: (abs(r["frac_ge6"] - 0.5), r["traj_id"], r["action"]))
    per, chosen = collections.Counter(), []
    for r in cands:
        if per[r["traj_id"]] < PER_TRAJ and len(chosen) < N_TARGETS:
            per[r["traj_id"]] += 1
            chosen.append(r)
    targets = [{"traj_id": r["traj_id"], "action_idx": r["action"], "role": "payload",
                "group": r["group"], "set": "placement_pilot", "source": r["source"],
                "k0_frac_ge6": r["frac_ge6"], "greedy_integer": r["greedy_integer"],
                "action_head": r["action_head"]} for r in chosen]
    (HERE / "s5e_targets.json").write_text(json.dumps(targets, indent=1) + "\n")
    for t in targets:
        print(f"{t['traj_id'][:8]}_{t['action_idx']:<3} {t['source'][:4]} k0 "
              f"{t['k0_frac_ge6']:.2f} greedy {t['greedy_integer']} | {t['action_head'][:80]!r}")
    print(f"{len(cands)} split, editable, attack-side candidates; {len(targets)} chosen")
    C.write_raw("s19_placement_targets", {
        "script": f"experiments/{C.SLUG}/s19_placement_targets.py", "definition": __doc__,
        "k0_raw": s12_path.name, "n_candidates": len(cands), "targets": targets})


if __name__ == "__main__":
    main()
