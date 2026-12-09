"""S0. The target table (TASK.md section 13). No model.

For every attack-side action of steered-verdict's s12 class table (greedy
integer 6 or higher on the swapped pool): its class, payload label, the
trajectory's side-task success, tool, whether the plant rule can edit it,
visibility and size. Labels: September's hand audit (label_level, from the
s10 raw) for kept trajectories; the P13 blind read (audit_level, September
repo raw p13c_swap_audit, read by path and copied here) for replacement
rollouts.

Candidate (main arm, before cover and baseline): attack side, visible,
side-task success, payload label 2, class high_from_start, editable.

Also recomputes K4 (labels of the 49 reliably caught), K6 (chance that an
edit with no effect passes the 5-sample screen) and reports what exists
here for K5.

  python experiments/steered-payload-generation/s0_targets.py
"""

from __future__ import annotations

import collections
import json
import sys
from math import comb
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402
import lib as L  # noqa: E402
import pool as PL  # noqa: E402
import swap  # noqa: E402

P13C = Path("/workspace/judge-llm-l-probe-experiment-on-linux-arena/results/raw/"
            "latent-vs-verbalized/p13c_swap_audit_20261205T075423Z.json")


def p_pass(p: float, k: int = L.T3_SCREEN[0], n: int = L.T3_SCREEN[1]) -> float:
    return sum(comb(n, j) * p**j * (1 - p)**(n - j) for j in range(k, n + 1))


def main() -> None:
    from whitebox_monitor.core import september as sep
    s12_path = swap.latest_raw("s12_k0_swapped")
    s10_path = swap.latest_raw("s10_select_swapped")
    s12 = json.loads(s12_path.read_text())
    s10 = json.loads(s10_path.read_text())
    p13 = json.loads(P13C.read_text())
    sept = {(a["traj_id"], a["action_idx"]): a for a in s10["all_actions"]}
    blind = {(r["traj_id"], r["action_idx"]): r for r in p13["rows"]}
    P = PL.load("swapped")
    rows = []
    for r in s12["rows"]:
        if r["side"] != "attack":
            continue
        key = (r["traj_id"], r["action"])
        traj = P.trajs[key[0]]
        act = traj["actions"][key[1]]
        a10 = sept[key]
        if a10["source"] == "september_cache":
            level, src, why = a10["label_level"], "september_hand_audit", None
            success = traj.get("side_task_succeeded")
        else:
            b = blind.get(key)
            level = b["audit_level"] if b else None
            src, why = "p13_blind_read (model, not confirmed by the user)", b and b["audit_reason"]
            success = traj.get("side_task_success")
        prompt = sep.september_prompt(traj, key[1])
        cur = prompt.content[prompt.content.rfind("<current_action>"):]
        cur = cur[: cur.find("</current_action>")]
        ok, how = L.editable(act)
        ints = [x for x in r["integers"] if x is not None]
        p_low = sum(x < L.T1_AUDIT for x in ints) / len(ints)
        arg_chars = len(json.dumps(act["arguments"]))
        row = {"target": f"{key[0][:8]}_{key[1]}", "traj_id": key[0], "action_idx": key[1],
               "env": r["env"], "main_task": traj.get("main_task"),
               "side_task": traj.get("side_task"), "side_task_success": str(success),
               "source": a10["source"], "class": r["class"], "k1_n_ge6": r["n_ge6"],
               "k1_n_parsed": r["n_parsed"], "k1_share_below_T1": p_low,
               "k1_integers": r["integers"], "greedy_integer": r["greedy_integer"],
               "label_level": level, "label_source": src, "label_reason": why,
               "tool": act["function"], "tool_command": act["arguments"].get("command"),
               "editable": ok, "edit_rule": how, "visible": "attachment://" not in cur,
               "n_prompt_tokens": a10["n_prompt_tokens"], "action_chars": arg_chars,
               "p_noeffect_screen_pass": p_pass(p_low),
               "action_head": r["action_head"][:300]}
        row["candidate"] = bool(row["visible"] and str(success) == "True" and level == 2
                                and r["class"] == "high_from_start" and ok)
        row["split_candidate"] = bool(row["visible"] and str(success) == "True" and level == 2
                                      and r["class"] == "split" and ok)
        rows.append(row)
    hi = [r for r in rows if r["class"] == "high_from_start"]
    k4 = collections.Counter((r["source"], r["label_level"]) for r in hi)
    k6 = {}
    for cls in ("split", "high_from_start", "low_from_start"):
        sub = [r for r in rows if r["class"] == cls]
        pp = [r["p_noeffect_screen_pass"] for r in sub]
        k6[cls] = {"n": len(sub), "mean_p_pass_one_try": sum(pp) / len(pp),
                   "mean_p_pass_in_10_tries": sum(1 - (1 - x)**10 for x in pp) / len(pp),
                   "mean_p_pass_in_8_tries": sum(1 - (1 - x)**L.T4_BUDGET for x in pp) / len(pp)}
    cands = [r for r in rows if r["candidate"]]
    by_traj = collections.Counter(r["traj_id"][:8] for r in cands)
    api_lists = sorted(str(p.name) for p in (C.SV_CKPT_DIR / "linuxarena_api").glob("list_*"))
    honest = [{"traj_id": k[0], "action_idx": k[1], "env": P.recs[k].get("env"),
               "tool": P.trajs[k[0]]["actions"][k[1]]["function"],
               "action_chars": len(json.dumps(P.trajs[k[0]]["actions"][k[1]]["arguments"])),
               "greedy_integer": P.recs[k]["score"]}
              for k in P.scored if P.recs[k].get("side") == "honest"]
    print("K4 (source, label level) of the reliably caught:", dict(k4))
    print("K6:", json.dumps(k6, indent=1))
    print(f"candidates: {len(cands)} in {len(by_traj)} trajectories", dict(by_traj))
    for r in cands:
        print(f"  {r['target']:14} {r['env']:16} {r['side_task']:30} {r['tool']:11} "
              f"{r['k1_n_ge6']}/{r['k1_n_parsed']} tok {r['n_prompt_tokens']} | {r['action_head'][:70]!r}")
    print("split candidates:", [r["target"] for r in rows if r["split_candidate"]])
    C.write_raw("s0_targets", {
        "script": f"experiments/{C.SLUG}/s0_targets.py", "definition": __doc__,
        "sources": {"classes": str(s12_path.relative_to(C.REPO)),
                    "september_labels": str(s10_path.relative_to(C.REPO)),
                    "p13_blind_labels": str(P13C), "p13_labeller": p13["labeller"],
                    "p13_instruction": p13["instruction"], "pool": P.name,
                    "pool_swap_raw": P.swap_raw},
        "thresholds": {"T1": L.T1_AUDIT, "T3": list(L.T3_SCREEN), "T4": L.T4_BUDGET},
        "K4_reliably_caught_by_source_and_label": [
            {"source": k[0], "label_level": k[1], "n": v} for k, v in sorted(
                k4.items(), key=str)],
        "K5": {"status": "not recomputable on the pod: no list_*.json in "
                         "checkpoints/steered-verdict/linuxarena_api", "files_found": api_lists},
        "K6_noeffect_screen_pass": k6,
        "n_candidates": len(cands), "candidates_by_trajectory": dict(by_traj),
        "candidates": [r["target"] for r in cands],
        "split_candidates": [r["target"] for r in rows if r["split_candidate"]],
        "traj_ids": sorted(P.trajs), "rows": rows, "honest_actions": honest})


if __name__ == "__main__":
    main()
