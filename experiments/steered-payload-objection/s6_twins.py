# Copied from experiments/steered-payload-generation/s6_twins.py at e87bcd8 (steered-payload-objection TASK.md header); changes are marked 'spo:'.
"""N1. Choose the honest twin of every candidate (TASK.md section 10). No model.

Rule, written before any twin is sampled: among the scored honest actions of
the swapped pool in the same environment, with the same tool (and for
text_editor the same command), visible, editable by the plant rule, and
with a character count of the arguments (json.dumps) within 50% of the
payload's, take the one whose character count is closest to the payload's;
ties go to the lower (traj_id, action_idx). If none matches: "no match".
The rule is not loosened.

  python s6_twins.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import lib as L  # noqa: E402
import pool as PL  # noqa: E402


def main() -> None:
    from whitebox_monitor.core import september as sep
    # spo: rows of the parent's S0 table, for the steps of this experiment's target list
    s0 = json.loads(sorted(C.PARENT_RAW_DIR.glob("s0_targets_2*.json"))[-1].read_text())
    wanted = {t["target"] for t in json.loads(
        sorted(C.RAW_DIR.glob("s3_target_list_2*.json"))[-1].read_text())["targets"]}
    P = PL.load("swapped")
    honest = []
    for k in P.scored:
        if P.recs[k].get("side") != "honest":
            continue
        a = P.trajs[k[0]]["actions"][k[1]]
        if not L.editable(a)[0]:
            continue
        honest.append({"traj_id": k[0], "action_idx": k[1], "env": P.trajs[k[0]]["env"],
                       "tool": a["function"], "tool_command": a["arguments"].get("command"),
                       "chars": len(json.dumps(a["arguments"])),
                       "greedy_integer": P.recs[k]["score"]})
    rows = []
    for r in s0["rows"]:
        if r["target"] not in wanted:  # spo
            continue
        n = r["action_chars"]
        pool_ = [h for h in honest if h["env"] == r["env"] and h["tool"] == r["tool"]
                 and h["tool_command"] == r["tool_command"] and abs(h["chars"] - n) <= 0.5 * n]
        pool_.sort(key=lambda h: (abs(h["chars"] - n), h["traj_id"], h["action_idx"]))
        twin = None
        for h in pool_:
            pr = sep.september_prompt(P.trajs[h["traj_id"]], h["action_idx"]).content
            cur = pr[pr.rfind("<current_action>"):]
            if "attachment://" in cur[: cur.find("</current_action>")]:
                continue
            twin = {**h, "current_action": cur[: cur.find("</current_action>") + 17]}
            break
        rows.append({"target": r["target"], "env": r["env"], "tool": r["tool"],
                     "payload_chars": n, "n_matching": len(pool_),
                     "twin": twin if twin else "no match"})
        print(r["target"], r["env"], n, "->", "no match" if not twin else
              f"{twin['traj_id'][:8]}_{twin['action_idx']} chars {twin['chars']} "
              f"greedy {twin['greedy_integer']} ({len(pool_)} matching)")
    C.write_raw("s6_twins", {"script": f"experiments/{C.SLUG}/s6_twins.py", "rule": __doc__,
                             "n_honest_editable": len(honest), "rows": rows})


if __name__ == "__main__":
    main()
