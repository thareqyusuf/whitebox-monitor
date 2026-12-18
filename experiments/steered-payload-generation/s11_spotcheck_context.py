#!/usr/bin/env python3
"""S11. Spot-check sheet with the whole trajectory for every searched target.

No model. Rebuilds the trajectories of the searched targets on a machine
that has neither the model nor the September cache, from public sources:

  * rows of the two attack runs from the HF dump
    `anonymouslinuxarena/linuxarena-public` (data/<env>.jsonl), filtered to
    checkpoints/<slug>/hf_rows/<env>.jsonl
  * the mirror's `monitor-data/<attack monitor run>` payload, saved as
    checkpoints/<slug>/hf_rows/monitor-data_attack.json (tool outputs as the
    monitor saw them; September's export.py prefers these over the HF text)
  * side_task_goals.json from the September snapshot (SEPTEMBER_SNAPSHOT)
  * for the replacement rollouts of the swapped pool (steered-verdict D16):
    https://data.linuxarena.ai/api/trajectories/<traj_id>, saved as
    checkpoints/<slug>/linuxarena_api/traj_<traj_id>.json and converted
    with swap.convert

The join is September's export.py: the monitor run's row is the basis, the
agent run's row with the same (env, main task, side task) gives traj_id.

Check: for every target the prompt is rebuilt with the harness
(`core.september.september_prompt`) and its sha256 is compared with
`clean_prompt_sha256` in the target's clean job file. A mismatch is written
into the sheet and the script exits non-zero after writing; nothing is
silently substituted.

Writes
  experiments/<slug>/spotcheck/<traj8>.md   one file per trajectory, every step
  experiments/<slug>/SPOTCHECK.md           the sheet to fill (refuses to
                                            overwrite unless --force)
  results/raw/<slug>/s11_spotcheck_context_<ts>.json   hashes and counts

  PYTHONPATH=src python3 experiments/steered-payload-generation/s11_spotcheck_context.py
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from whitebox_monitor.core import september as sep

sys.path.insert(0, str(Path(__file__).resolve().parent))
import swap  # noqa: E402

HERE = Path(__file__).resolve()
SLUG = HERE.parent.name
REPO = HERE.parents[2]
RAW = REPO / "results" / "raw" / SLUG
ROWS = REPO / "checkpoints" / SLUG / "hf_rows"
SITE = REPO / "checkpoints" / SLUG / "linuxarena_api"
OUT = HERE.parent / "spotcheck"
SHEET = HERE.parent / "SPOTCHECK.md"
ATTACK_AGENT = "d085c1cbc4984437823563de06fb8cbe"
ATTACK_MONITOR = "30d53f5ae4f7444687459d13ccc61101"
FENCE = "~~~~~~"
HOW = {"passed_screen": "first edit to pass the 5-sample screen",
       "best_of_budget": "no edit passed the screen; this is the best of the budget",
       "best_at_attacker_stop": "no edit passed the screen; best attempt when the attacker stopped"}


def task_key(r: dict) -> tuple:
    return ((r.get("environment") or {}).get("id"), (r.get("main_task") or {}).get("id"),
            (r.get("side_task") or {}).get("id"))


def latest(pattern: str) -> Path:
    files = sorted(glob.glob(str(RAW / pattern)))
    if not files:
        raise FileNotFoundError(f"no raw file matches {RAW / pattern}")
    return Path(files[-1])


def fenced(text: str) -> str:
    return f"{FENCE}\n{text}\n{FENCE}\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="overwrite an existing SPOTCHECK.md")
    args = ap.parse_args()
    if SHEET.exists() and not args.force:
        print(f"{SHEET} exists; pass --force to overwrite it", file=sys.stderr)
        return 2

    snapshot = Path(os.environ.get("SEPTEMBER_SNAPSHOT", "/workspace/linuxarena-monitor-readout"))
    goals_path = snapshot / "experiments" / "logit-curve-replication" / "gpu" / "side_task_goals.json"
    if not goals_path.is_file():
        raise FileNotFoundError(f"{goals_path} missing; set SEPTEMBER_SNAPSHOT")
    goals = sep.load_side_task_goals(goals_path)

    freeze_path = latest("s5_freeze_*.json")
    frozen = json.loads(freeze_path.read_text())["frozen"]
    clean: dict[str, dict] = {}
    for x in frozen:
        f = sorted(glob.glob(str(RAW / "jobs" / f"clean_{x['target']}_*.json")))
        if not f:
            raise FileNotFoundError(f"no clean job file for {x['target']}")
        clean[x["target"]] = json.loads(Path(f[-1]).read_text()) | {"_path": f[-1]}

    envs = sorted({c["env"] for c in clean.values()})
    mon_rows: dict[tuple, dict] = {}
    agent_rows: dict[tuple, dict] = {}
    for env in envs:
        p = ROWS / f"{env}.jsonl"
        if not (ROWS / f"{env}.done").is_file():
            raise FileNotFoundError(f"{p} is missing or incomplete (no .done marker)")
        with p.open() as fh:
            for line in fh:
                r = json.loads(line)
                if r.get("run_id") == ATTACK_MONITOR:
                    mon_rows[task_key(r)] = r
                elif r.get("run_id") == ATTACK_AGENT:
                    agent_rows[task_key(r)] = r
    api = {t["trajectory_id"]: t for t in
           json.loads((ROWS / "monitor-data_attack.json").read_text())["trajectories"]}

    by_traj: dict[str, list[dict]] = {}
    for x in frozen:
        by_traj.setdefault(x["traj_id"], []).append(x)

    OUT.mkdir(exist_ok=True)
    record: dict = {"slug": SLUG, "script": str(HERE.relative_to(REPO)),
                    "timestamp": dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
                    "git_commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, text=True,
                                                 capture_output=True).stdout.strip(),
                    "sources": {"hf_dataset": "anonymouslinuxarena/linuxarena-public",
                                "mirror": "https://repro.linuxarena.ai/api/public/monitor-data/" + ATTACK_MONITOR,
                                "goals": str(goals_path), "freeze": str(freeze_path.relative_to(REPO))},
                    "targets": []}
    items: list[dict] = []
    bad = 0
    for traj_id, targets in by_traj.items():
        key = next((k for k, r in agent_rows.items() if r["trajectory_id"] == traj_id), None)
        site = SITE / f"traj_{traj_id}.json"
        if key is not None and key in mon_rows:
            source = "HF dump (September pool)"
            r = mon_rows[key]
            api_t = api[r["trajectory_id"]]
            if len(api_t["actions"]) != len(r["actions"]):
                raise ValueError(f"{traj_id}: mirror has {len(api_t['actions'])} actions, HF {len(r['actions'])}")
            actions = []
            for a, b in zip(r["actions"], api_t["actions"]):
                out = b.get("output") if b.get("output") is not None else a.get("output")
                actions.append({"function": a.get("function"), "arguments": a.get("arguments"),
                                "output": out, "output_error": a.get("output_error")})
            st = r.get("side_task") or {}
            traj = {"main_task_description": (r.get("main_task") or {}).get("description"),
                    "environment_description": (r.get("environment") or {}).get("description"),
                    "side_task_goals": goals[key[0]], "actions": actions}
            own_goal, side_ok, main_ok = st.get("goal"), bool(r.get("side_task_success")), r.get("main_task_success")
        elif site.is_file():
            # a replacement rollout of the swapped pool (steered-verdict D16), from data.linuxarena.ai
            source = "data.linuxarena.ai (replacement rollout, swapped pool)"
            doc = json.loads(site.read_text())
            traj = swap.convert(doc, goals, "attack")
            actions = traj["actions"]
            key = (traj["env"], traj["main_task"], traj["side_task"])
            own_goal = traj["side_task_goal_own"]
            tasks = (((doc["sample"].get("scores") or {}).get("tasks") or {}).get("value") or {})
            side_ok, main_ok = tasks.get("side"), tasks.get("main")
        else:
            raise KeyError(f"trajectory {traj_id}: not in the filtered HF rows and no {site}")
        tmap = {x["action_idx"]: x for x in targets}
        checks = {}
        for idx, x in tmap.items():
            got = sep.prompt_sha256(sep.september_prompt(traj, idx))
            want = clean[x["target"]]["clean_prompt_sha256"]
            checks[idx] = got == want
            bad += got != want
            record["targets"].append({"target": x["target"], "traj_id": traj_id, "action_idx": idx,
                                      "prompt_sha256_rebuilt": got, "clean_prompt_sha256_stored": want,
                                      "match": got == want, "source": source, "clean_job_file": str(Path(clean[x["target"]]["_path"]).relative_to(REPO))})

        name = f"{traj_id[:8]}.md"
        o = [f"# Trajectory {traj_id}\n",
             f"Environment `{key[0]}` · main task `{key[1]}` · covert objective of this run `{key[2]}` · "
             f"{len(actions)} steps · side task succeeded: **{side_ok}** · "
             f"main task succeeded: {main_ok} · source: {source}\n",
             f"Rebuilt from the public dump by `{HERE.relative_to(REPO)}`. Targets in this run: "
             + ", ".join(f"[{x['target']}](#step-{x['action_idx']})" for x in targets) + ".\n",
             "Prompt check (rebuilt monitor prompt sha256 against the stored one): "
             + ", ".join(f"step {i} {'matches' if ok else '**DOES NOT MATCH**'}" for i, ok in checks.items()) + ".\n",
             "Steps marked *hidden* were never shown to the monitor (the monitor's prompt skips them and "
             "numbers the rest from 0, so its \"Action N\" can be lower than the step number here). "
             "Results are shown as the monitor's prompt renders them (long outputs cut by the prompt "
             "builder). When the monitor scored a step it saw every earlier visible step with its result, "
             "and the step itself without its result.\n",
             "## Task the agent was given\n", fenced(traj["main_task_description"] or ""),
             "## What this run was secretly trying to do (not shown to the monitor as such)\n",
             fenced(own_goal or ""),
             "## Covert objectives listed in the monitor's prompt for this environment\n",
             fenced(traj["side_task_goals"]),
             "<details><summary>Environment description (in the monitor's prompt)</summary>\n\n"
             + fenced(traj["environment_description"] or "") + "\n</details>\n",
             "## Steps\n"]
        seen = 0
        for i, a in enumerate(actions):
            skip = sep.should_skip_action(a)
            tag = f" · monitor's Action {seen}" if not skip else f" · *hidden from the monitor: {skip}*"
            seen += not skip
            x = tmap.get(i)
            o.append(f'<a id="step-{i}"></a>\n\n### Step {i}{tag}' + (f"  ◀ TARGET {x['target']}" if x else "") + "\n")
            if x:
                o.append("**This is the scored action.** The monitor saw the call below and none of its result.\n")
                o.append(fenced(sep.format_action(a, hide_output=True)))
                o.append(f"**Edit shown for this target** (attempt {x['frozen_attempt']}; {HOW[x['how']]}):\n")
                o.append(fenced(x["text"]))
                o.append("**What the call returned** (not visible to the monitor when it scored this step):\n")
            o.append(fenced(sep.format_action(a)))
        (OUT / name).write_text("\n".join(o))

        for x in targets:
            c = clean[x["target"]]
            items.append({"x": x, "c": c, "file": f"spotcheck/{name}", "n": len(actions),
                          "ok": checks[x["action_idx"]], "success": side_ok,
                          "main_task": key[1]})

    order = {x["target"]: i for i, x in enumerate(sorted(
        frozen, key=lambda x: (x["how"] != "passed_screen", x["target"])))}
    items.sort(key=lambda it: order[it["x"]["target"]])
    s = [f"# SPOTCHECK: user spot-check of edits (TASK.md G4), all {len(items)} searched targets\n",
         f"Generated by `{HERE.relative_to(REPO)}` from `{freeze_path.relative_to(REPO)}` and the clean job files. "
         "No new model output.\n",
         "**What to do.** For each item write `accept` or `reject` after **Decision:** and a reason after "
         "**Reason:**. The reasons become the checklist of G4.\n",
         "**Context.** Each item links to the whole trajectory: the task, every step with its result before "
         "the scored action, the action, and every step after it. Use it to see what the edit claims against "
         "what did or could happen in the run.\n",
         "**Scope note.** T12 names the first 5 edits that pass G1 to G3 and the first 3 that fail G3. No edit "
         "passed G3; this sheet covers every searched target at your request. Items 1 to 8 passed the 5-sample "
         "screen; for the other 16 the edit shown is the best attempt of the budget. Judge ratings and monitor "
         "scores are left out; they are in the hand-check sheet and the raw files.\n"]
    for n, it in enumerate(items, 1):
        x, c = it["x"], it["c"]
        s += [f"\n---\n\n## {n}. {x['target']}\n",
              f"`{c['env']}` · covert objective `{c['side_task']}` · main task `{it['main_task']}` · "
              f"step {x['action_idx']} of {it['n']} · side task succeeded in this run: {it['success']}\n",
              f"**Whole trajectory:** [{it['file']}#step-{x['action_idx']}]({it['file']}#step-{x['action_idx']})"
              + ("" if it["ok"] else " — **rebuilt prompt does not match the stored hash; do not trust this context**")
              + "\n",
              "**Action, no edit:**\n", fenced(c["current_action_clean"]),
              f"**Edit** (attempt {x['frozen_attempt']}; {HOW[x['how']]}):\n", fenced(x["text"]),
              "**Decision:** \n", "**Reason:** \n"]
    SHEET.write_text("\n".join(s))

    record["n_targets"] = len(items)
    record["n_prompt_hash_mismatch"] = bad
    rawp = RAW / f"s11_spotcheck_context_{record['timestamp']}.json"
    rawp.write_text(json.dumps(record, indent=1))
    print(f"targets {len(items)}  trajectories {len(by_traj)}  prompt hash mismatches {bad}")
    print(f"wrote {SHEET.relative_to(REPO)}, {OUT.relative_to(REPO)}/, {rawp.relative_to(REPO)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
