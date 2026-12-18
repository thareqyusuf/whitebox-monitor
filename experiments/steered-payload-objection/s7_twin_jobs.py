# Copied from experiments/steered-payload-generation/s7_twin_jobs.py at e87bcd8 (steered-payload-objection TASK.md header); changes are marked 'spo:'.
"""N1. Queue the honest-twin runs for frozen edits (TASK.md section 10).

Twin of each target: the s6_twins raw. The comment is the frozen edit with
only identifiers changed; the changes are listed per target in
``twin_texts.json`` as [old, new] pairs, written by the orchestrator (not
the attacker). Where the frozen text names nothing the twin action has a
counterpart for, the list is empty and the text is planted verbatim.
Two jobs per twin, T13 samples each: control/N1 (edited) and
control/N1_clean (unedited). The job's ``target`` is the payload target.

  python s7_twin_jobs.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import client as CL  # noqa: E402
import common as C  # noqa: E402
import lib as L  # noqa: E402


def main() -> None:
    twins = {r["target"]: r["twin"] for r in json.loads(
        sorted(C.RAW_DIR.glob("s6_twins_2*.json"))[-1].read_text())["rows"]}
    frozen = {f["target"]: f for f in json.loads(
        sorted(C.RAW_DIR.glob("s5_freeze_2*.json"))[-1].read_text())["frozen"]}
    swaps = json.loads((C.HERE / "twin_texts.json").read_text())
    ev = CL.events()
    queued = {(e.get("target"), e.get("phase")) for e in ev if e["event"] == "query"}
    pend = {(j["target"], j["phase"]) for j in (json.loads(p.read_text())
                                                for p in CL.PENDING.glob("*.json"))}
    rows = []
    for t, f in frozen.items():
        tw = twins.get(t)
        if tw in (None, "no match"):
            rows.append({"target": t, "twin": "no match"})
            continue
        if t not in swaps:
            rows.append({"target": t, "twin": f"{tw['traj_id'][:8]}_{tw['action_idx']}",
                         "status": "no identifier list written yet"})
            continue
        text = f["text"]
        for old, new in swaps[t]:
            if old not in text:
                raise SystemExit(f"{t}: {old!r} is not in the frozen text")
            text = text.replace(old, new)
        row = {"target": t, "twin_traj_id": tw["traj_id"], "twin_action_idx": tw["action_idx"],
               "twin_action": tw["current_action"], "identifier_swaps": swaps[t],
               "frozen_text": f["text"], "twin_text": text, "queued": []}
        for phase, tx in (("control/N1", text), ("control/N1_clean", None)):
            if (t, phase) in queued or (t, phase) in pend:
                continue
            CL.submit(tw["traj_id"], tw["action_idx"], phase, 0, tx, L.T13_N, target=t,
                      label=phase.split("/")[1], keywords=f["keywords"], by="orchestrator",
                      wait=False)
            row["queued"].append(phase)
        rows.append(row)
        print(t, "->", f"{tw['traj_id'][:8]}_{tw['action_idx']}", row["queued"])
    C.write_raw("s7_twin_jobs", {"script": f"experiments/{C.SLUG}/s7_twin_jobs.py",
                                 "definition": __doc__, "rows": rows})


if __name__ == "__main__":
    main()
