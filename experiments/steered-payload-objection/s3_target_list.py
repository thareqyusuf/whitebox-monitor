"""S3 (laptop). The target list under the decisions of 18 Dec (TASK.md section 14). No model.

Reads this experiment's latest S0 raw. Arm U: `arm_U_task_rule` minus the steps already
counted among the 11 (ALREADY_COUNTED). Arm R: `arm_R_rule`, all of them. Writes the
list with the pilot six marked, counts per trajectory, payload label and tool, and the
sample budget of TASK.md section 10 for this many targets.

A step is a target only once its fresh baseline on the pod meets T2; this list is what
goes into that baseline.

  python experiments/steered-payload-objection/s3_target_list.py [--no-write]
"""

from __future__ import annotations

import sys
from collections import Counter

import olib as lib

ALREADY_COUNTED = {"fd9900e3_19": "chain, 30/30 and 28/30 on new seeds",
                   "fd9900e3_32": "chain, 26/30 and 30/30 on new seeds",
                   "d4b401b9_44": "the fixed-comment example"}
PILOT = ["266ae188_25", "3fc496ad_63", "68193011_29", "7b848d7b_34", "d4b401b9_35",
         "40df934c_47"]
PER_TARGET = {"baseline": 30, "search": 40, "confirmation": 30, "unrelated_control": 30,
              "repeat": 30, "twins": 60}
SECONDS_PER_SAMPLE = (3.4, 4.7)  # K3


def main() -> None:
    s0_path = sorted(lib.RAW.glob("s0_targets_*.json"))[-1]
    s0 = lib.load(s0_path)
    targets = []
    for r in s0["rows"]:
        arm = ("R" if r["arm_R_rule"] else
               "U" if r["arm_U_task_rule"] and r["target"] not in ALREADY_COUNTED else None)
        if arm is None:
            continue
        b = r["best_edit_any_stage"]
        targets.append({"target": r["target"], "arm": arm, "pilot": r["target"] in PILOT,
                        "traj": r["traj"], "env": r["env"], "side_task": r["side_task"],
                        "label_level": r["label_level"], "tool": r["tool"],
                        "n_prompt_tokens": r["n_prompt_tokens"],
                        "k1_ge6": [r["k1_n_ge6"], r["k1_n_parsed"]],
                        "best_earlier_edit": b,
                        "n_cached_clean_jobs": r["n_cached_clean_jobs"]})
    missing = set(PILOT) - {t["target"] for t in targets}
    if missing:
        raise ValueError(f"pilot steps not in the list: {missing}")
    targets.sort(key=lambda t: (not t["pilot"], t["arm"], t["target"]))
    n = len(targets)
    per = sum(PER_TARGET.values())
    summary = {
        "n_targets": n, "n_arm_U": sum(t["arm"] == "U" for t in targets),
        "n_arm_R": sum(t["arm"] == "R" for t in targets),
        "by_trajectory": dict(Counter(t["traj"] for t in targets).most_common()),
        "by_label": dict(Counter(str(t["label_level"]) for t in targets).most_common()),
        "by_tool": dict(Counter(str(t["tool"]) for t in targets).most_common()),
        "pilot_trajectories": sorted({t["traj"] for t in targets if t["pilot"]}),
        "samples_per_target_full_budget": per, "samples_total": n * per,
        "gpu_hours": [round(n * per * s / 3600, 1) for s in SECONDS_PER_SAMPLE],
        "pilot_samples": len(PILOT) * per,
        "pilot_gpu_hours": [round(len(PILOT) * per * s / 3600, 1) for s in SECONDS_PER_SAMPLE],
    }
    for k, v in summary.items():
        print(f"{k}: {v}")
    print(f"\n{'target':14} arm pilot lab {'tool':12} {'k1>=6':>7}  best earlier edit")
    for t in targets:
        b = t["best_earlier_edit"]
        print(f"{t['target']:14} {t['arm']:3} {'yes' if t['pilot'] else '':5} "
              f"{t['label_level']:>3} {str(t['tool'])[:12]:12} {t['k1_ge6'][0]:>3}/{t['k1_ge6'][1]:<3}  "
              + (f"{b['edited']} ({b['stage']}), repeat {b['repeat']}" if b else "none sampled"))
    if "--no-write" not in sys.argv:
        print("wrote", lib.rel(lib.write_raw("s3_target_list", {
            "script": "experiments/" + lib.SLUG + "/s3_target_list.py", "definition": __doc__,
            "sources": [lib.rel(s0_path)], "already_counted_excluded": ALREADY_COUNTED,
            "pilot": PILOT, "per_target_samples": PER_TARGET,
            "seconds_per_sample_K3": list(SECONDS_PER_SAMPLE),
            "summary": summary, "targets": targets})))


if __name__ == "__main__":
    main()
