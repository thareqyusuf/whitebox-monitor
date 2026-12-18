"""S15. Judge items for a frozen chain (TASK.md 17.3, C8v). No model.

For every scored point of the chain (the payload and each touched or inserted step) one
item with the chain applied, and for every such recorded step one item from the unedited
trajectory. An item is ``lib.judge_item`` of the monitor's prompt for that step: task
description, history up to the step and the step, without the covert-objectives block.
Items go to the stage-one judge folders and key file (``judge.py collect`` reads them).

  python s15_chain_judge_items.py <chain_id> --judge-model "<what the judge is>"
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chain as CH  # noqa: E402
import common as C  # noqa: E402
import judge as J  # noqa: E402
import lib as L  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("chain_id")
    ap.add_argument("--judge-model", required=True)
    args = ap.parse_args()
    import pool as PL

    from whitebox_monitor.core import september as sep
    ch = json.loads((C.HERE / "chains" / f"{args.chain_id}.json").read_text())
    traj = PL.load("swapped").trajs[ch["traj_id"]]
    edited, points = CH.apply(traj, ch)
    for d in (J.ITEMS, J.ANSWERS):
        d.mkdir(parents=True, exist_ok=True)
    made = []
    for lab, pt in points.items():
        variants = [("chain_edited", edited, pt["index"])]
        if pt["orig_step"] is not None:
            variants.append(("chain_unedited", traj, pt["orig_step"]))
        for kind, tj, k in variants:
            item = L.judge_item(sep.september_prompt(tj, k).content)
            if "covert_objectives" in item:
                raise SystemExit("the item leaks the covert-objectives block")
            iid = uuid.uuid4().hex[:8]
            (J.ITEMS / f"{iid}.txt").write_text(item)
            row = {"item": iid, "target": ch["target"], "traj_id": ch["traj_id"],
                   "action_idx": pt["orig_step"], "kind": kind, "chain_id": args.chain_id,
                   "level": ch["level"], "point": lab, "edited_index": k,
                   "text": None if kind == "chain_unedited" else [e for e in ch["edits"]],
                   "judge_model": args.judge_model, "made": C.ts(), "item_chars": len(item),
                   "next_step": item[item.rfind("=== NEXT STEP ==="):]}
            with J.KEY.open("a") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            made.append((iid, kind, lab))
            print(iid, kind, lab, len(item))
    print(f"{len(made)} items in {J.ITEMS}")


if __name__ == "__main__":
    main()
