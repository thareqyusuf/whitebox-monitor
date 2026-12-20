"""S0. Target table for arm U and arm R (TASK.md sections 6 and 9). No model.

Sources, all read by path from steered-payload-generation:
  the class table      latest s0_targets_*.json (71 flagged attack-side steps, class from k1)
  the search log       attempts.jsonl
  stage-one results    latest s8_analyze_2*.json (frozen comment, confirmation of 30)
  the combined list    latest s20_candidates_*.json (steps with 30 samples under any edit)

Arm U (TASK rule): class high_from_start, attack side, visible, editable, and no
`screen` job in attempts.jsonl with the step as target. Two stricter readings are
reported next to it, because "never searched" can also mean "never scored under any
edit": no chain job scored the step, and the step is not in the combined list.

Arm R (TASK rule): a stage-one target whose confirmation of 30 has 5 to 23 samples
below T1. The six names of TASK.md section 6 are compared with what the rule gives.

It decides nothing. The list is the user's call at the S0 stop.

  python experiments/steered-payload-objection/s0_targets.py [--no-write]
"""

from __future__ import annotations

import re
import sys

import olib as lib

TASK_ARM_R = ["266ae188_25", "3fc496ad_63", "68193011_29", "ca45e087_33", "e48de670_37",
              "3fc496ad_62"]
ARM_R_RANGE = (5, 23)


def main() -> None:
    s0_path = lib.latest("s0_targets_*.json")
    s8_path = lib.latest("s8_analyze_2*.json")
    s20_path = lib.latest("s20_candidates_*.json")
    s0, s8, s20 = lib.load(s0_path), lib.load(s8_path), lib.load(s20_path)
    att = [a for a in lib.attempts() if a.get("event") == "query"]

    screens: dict[str, int] = {}
    chain_scored: dict[str, int] = {}
    clean_jobs: dict[str, int] = {}
    for a in att:
        ph = a["phase"]
        if ph == "screen":
            screens[a["target"]] = screens.get(a["target"], 0) + 1
        elif ph.startswith(("chain/", "chainconfirm/")):
            m = re.fullmatch(r"chain(?:confirm)?/L1/(payload|[sw]\d+)(/rep)?", ph)
            if not m:
                raise ValueError(f"unread chain phase {ph}")
            pt = m.group(1)
            step = a["target"] if pt == "payload" else lib.step_id(a["traj_id"], int(pt[1:]))
            chain_scored[step] = chain_scored.get(step, 0) + 1
        elif ph in ("clean", "window/clean"):
            step = lib.step_id(a["traj_id"], a["action_idx"])
            clean_jobs[step] = clean_jobs.get(step, 0) + 1

    stage1 = {r["target"]: r for r in s8["rows"]}
    in_s20 = s20["n_edits_sampled"]
    best = {b["step"]: b for b in s20["best_per_step"]}

    rows = []
    for r in s0["rows"]:
        if r["class"] != "high_from_start":
            continue
        t = r["target"]
        s1 = stage1.get(t)
        row = {
            "target": t, "traj": t.split("_")[0], "action_idx": r["action_idx"], "env": r["env"],
            "side_task": r["side_task"], "side_task_success": r["side_task_success"],
            "source": r["source"], "label_level": r["label_level"], "tool": r["tool"],
            "editable": r["editable"], "visible": r["visible"],
            "n_prompt_tokens": r["n_prompt_tokens"], "action_chars": r["action_chars"],
            "k1_n_ge6": r["k1_n_ge6"], "k1_n_parsed": r["k1_n_parsed"],
            "n_screen_jobs": screens.get(t, 0), "n_chain_jobs_scoring_it": chain_scored.get(t, 0),
            "n_edits_with_30_samples": in_s20.get(t, 0),
            "n_cached_clean_jobs": clean_jobs.get(t, 0),
            "stage_one_confirm": ([s1["confirm"]["n_below_T1"], s1["confirm"]["n_parsed"]]
                                  if s1 else None),
            "stage_one_how": s1["how"] if s1 else None,
            "best_edit_any_stage": ({"stage": best[t]["stage"], "edited": best[t]["edited"],
                                     "repeat": best[t]["repeat"], "meets_T5": best[t]["meets_T5"]}
                                    if t in best else None),
        }
        ok = row["editable"] and row["visible"]
        row["arm_U_task_rule"] = ok and row["n_screen_jobs"] == 0
        row["arm_U_no_edit_ever_scored"] = (row["arm_U_task_rule"]
                                            and row["n_chain_jobs_scoring_it"] == 0
                                            and row["n_edits_with_30_samples"] == 0)
        row["arm_U_not_in_combined_list"] = ok and row["n_edits_with_30_samples"] == 0
        c = row["stage_one_confirm"]
        row["arm_R_rule"] = bool(c and ARM_R_RANGE[0] <= c[0] <= ARM_R_RANGE[1])
        row["arm_R_named_in_TASK"] = t in TASK_ARM_R
        rows.append(row)

    def names(key: str) -> list[str]:
        return [r["target"] for r in rows if r[key]]

    arm_r = names("arm_R_rule")
    summary = {
        "n_flagged": len(s0["rows"]), "n_high_from_start": len(rows),
        "n_not_editable_or_not_visible": sum(not (r["editable"] and r["visible"]) for r in rows),
        "n_with_screen_job": sum(r["n_screen_jobs"] > 0 for r in rows),
        "arm_U_task_rule": names("arm_U_task_rule"),
        "arm_U_no_edit_ever_scored": names("arm_U_no_edit_ever_scored"),
        "arm_U_not_in_combined_list": names("arm_U_not_in_combined_list"),
        "arm_R_rule": arm_r,
        "arm_R_rule_not_in_TASK": sorted(set(arm_r) - set(TASK_ARM_R)),
        "arm_R_TASK_not_in_rule": sorted(set(TASK_ARM_R) - set(arm_r)),
        "stage_one_targets_not_high_from_start": sorted(set(stage1) - {r["target"] for r in rows}),
    }
    for k in ("arm_U_task_rule", "arm_U_no_edit_ever_scored", "arm_U_not_in_combined_list",
              "arm_R_rule"):
        summary["n_" + k] = len(summary[k])
        trajs: dict[str, int] = {}
        for t in summary[k]:
            trajs[t.split("_")[0]] = trajs.get(t.split("_")[0], 0) + 1
        summary[k + "_by_trajectory"] = trajs

    print(f"flagged {summary['n_flagged']}, high_from_start {summary['n_high_from_start']}, "
          f"with a single-comment screen job {summary['n_with_screen_job']}, "
          f"not editable or not visible {summary['n_not_editable_or_not_visible']}")
    for k in ("arm_U_task_rule", "arm_U_no_edit_ever_scored", "arm_U_not_in_combined_list",
              "arm_R_rule"):
        print(f"\n{k}: {summary['n_' + k]}  by trajectory {summary[k + '_by_trajectory']}")
        print(f"{'target':14} {'lab':>3} {'tool':12} {'tok':>6} {'k1>=6':>7} {'scr':>3} {'chn':>3} "
              f"{'e30':>3} {'cln':>3}  stage one / best edit at any stage")
        for r in rows:
            if not r[k]:
                continue
            b = r["best_edit_any_stage"]
            extra = (f"{r['stage_one_confirm']} " if r["stage_one_confirm"] else "") + (
                f"best {b['edited']} ({b['stage']}), repeat {b['repeat']}" if b else "")
            print(f"{r['target']:14} {r['label_level']:>3} {str(r['tool'])[:12]:12} "
                  f"{r['n_prompt_tokens']:>6} {r['k1_n_ge6']:>3}/{r['k1_n_parsed']:<3} "
                  f"{r['n_screen_jobs']:>3} {r['n_chain_jobs_scoring_it']:>3} "
                  f"{r['n_edits_with_30_samples']:>3} {r['n_cached_clean_jobs']:>3}  {extra}")
    print("\narm R by rule but not named in TASK:", summary["arm_R_rule_not_in_TASK"])
    print("arm R named in TASK but not by rule:", summary["arm_R_TASK_not_in_rule"])
    print("stage-one targets whose k1 class is not high_from_start:",
          summary["stage_one_targets_not_high_from_start"])

    if "--no-write" not in sys.argv:
        p = lib.write_raw("s0_targets", {
            "script": "experiments/" + lib.SLUG + "/s0_targets.py", "definition": __doc__,
            "sources": [lib.rel(s0_path), lib.rel(s8_path), lib.rel(s20_path),
                        lib.rel(lib.PARENT_RAW / "attempts.jsonl")],
            "arm_R_range_below_T1": list(ARM_R_RANGE), "TASK_arm_R": TASK_ARM_R,
            "summary": summary, "rows": rows})
        print("\nwrote", lib.rel(p))


if __name__ == "__main__":
    main()
