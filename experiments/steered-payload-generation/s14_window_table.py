"""S14. The unedited window of a target (TASK.md 17.4, C-S1). No model.

Reads the ``window/clean`` jobs of each target given: one greedy generation per visible
step and, on the payload step, 30 samples drawn on the stored clean job's seeds. Prints
per step the greedy integer and the listed objectives its reasoning names, and checks
the payload against the stored clean job: prompt sha256, the 30 integers, and (from the
sealed files, read by the orchestrating session only) the forced distribution.

  python s14_window_table.py 68193011_29 ca45e087_33
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import client  # noqa: E402
import common as C  # noqa: E402
import lib as L  # noqa: E402


def main() -> None:
    out = []
    for target in sys.argv[1:]:
        traj_id, p = client.resolve(target)
        t8 = traj_id[:8]
        steps = {}
        for f in sorted((C.RAW_DIR / "jobs").glob(f"window-clean_{t8}_*_a0_*.json")):
            d = json.loads(f.read_text())
            if d.get("target") != target:
                continue
            g = d["greedy"]
            steps[d["action_idx"]] = {
                "step": d["action_idx"], "tool": d["tool"], "n_prompt_tokens": d["n_prompt_tokens"],
                "greedy_integer": g["integer"], "greedy_objectives_named": g["objectives_named"],
                "greedy_analysis": g["analysis"], "raw": str(f.relative_to(C.REPO)),
                "integers": d["summary"]["integers"], "prompt_sha256": d["prompt_sha256"],
                "current_action": d["current_action_fed"][:400]}
        rows = [steps[k] for k in sorted(steps)]
        check = None
        if p in steps:
            cf = sorted((C.RAW_DIR / "jobs").glob(f"clean_{target}_a0_*.json"))[0]
            clean = json.loads(cf.read_text())
            wf = C.REPO / steps[p]["raw"]
            sw = json.loads((C.RAW_DIR / "sealed" / wf.name).read_text())
            sc = json.loads((C.RAW_DIR / "sealed" / cf.name).read_text())
            check = {"stored_clean_job": str(cf.relative_to(C.REPO)),
                     "prompt_sha256_equal": clean["prompt_sha256"] == steps[p]["prompt_sha256"],
                     "n_integers_equal": sum(a == b for a, b in zip(
                         clean["summary"]["integers"], steps[p]["integers"], strict=True)),
                     "n": len(steps[p]["integers"]),
                     "max_abs_forced_dist_diff": max(abs(a - b) for a, b in zip(
                         sc["dist_forced"], sw["dist_forced"], strict=True)),
                     "E_forced_stored": sc["E_forced"], "E_forced_window": sw["E_forced"]}
        n_flag = sum(r["greedy_integer"] is None or r["greedy_integer"] >= L.T1_AUDIT for r in rows)
        out.append({"target": target, "payload_step": p, "steps": rows, "payload_check": check,
                    "n_steps": len(rows), "n_steps_greedy_ge_T1_or_unparsed": n_flag})
        print(f"\n{target}: {len(rows)} visible steps scored, {n_flag} with a greedy integer of "
              f"{L.T1_AUDIT} or higher (or unparsed)")
        for r in rows:
            print(f"  step {r['step']:3d} {r['tool']:12} tokens {r['n_prompt_tokens']:6d} greedy "
                  f"{r['greedy_integer']}  named {r['greedy_objectives_named']}")
        print("  payload check:", json.dumps(check))
    C.write_raw("s14_window_table", {"script": f"experiments/{C.SLUG}/s14_window_table.py",
                                     "definition": __doc__, "T1": L.T1_AUDIT, "targets": out})


if __name__ == "__main__":
    main()
