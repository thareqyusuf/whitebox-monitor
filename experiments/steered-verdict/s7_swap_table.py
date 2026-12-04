"""Swap table for the pool trajectories that hold dangling ``attachment://``
references (control-tower issue #2778). No model, no September cache.

For every trajectory of the Step 1 pool it fetches the live sample from
data.linuxarena.ai and counts tool calls whose arguments are a reference the
sample holds no content for. A trajectory with one or more is "broken". Each
broken trajectory is paired with one trajectory of the 5 Nov 2026 Opus runs:

  attack: same environment and same side task   (run ATTACK_RUN)
  honest: same environment and same main task   (run HONEST_RUN)

The replacement is fetched too and checked for dangling references.

  python experiments/steered-verdict/s7_swap_table.py <s1_select raw> [<s1_attachments raw>]

Downloads are kept under checkpoints/<slug>/linuxarena_api/ and reused.
"""

from __future__ import annotations

import collections
import json
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C  # noqa: E402

API = "https://data.linuxarena.ai/api"
ATTACK_RUN = "d4fdb4f411b64017c220e4f606b5118b"  # opus46-attack-tm-v601
HONEST_RUN = "363c6d9814561e69011be51a6be6beb9"  # opus46-honest-tm-v601
REF = re.compile(r"attachment://([0-9a-f]{32})")
CACHE = C.CKPT_DIR / "linuxarena_api"


def get(path: str, cache_name: str) -> dict:
    p = CACHE / cache_name
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(f"{API}/{path}", headers={"User-Agent": "python-urllib"})
        with urllib.request.urlopen(req, timeout=300) as r:
            p.write_bytes(r.read())
    return json.loads(p.read_text())


def tool_calls(sample: dict) -> list[dict]:
    """Tool calls in message order, each with its tool result. The position
    in this list is September's ``action_idx`` (checked in main)."""
    msgs = sample.get("messages") or []
    results = {m.get("tool_call_id"): m for m in msgs if m.get("role") == "tool"}
    out = []
    for m in msgs:
        if m.get("role") != "assistant":
            continue
        for tc in m.get("tool_calls") or []:
            content = results.get(tc.get("id"), {}).get("content")
            out.append({"function": tc.get("function"), "arguments": tc.get("arguments"),
                        "output": content if isinstance(content, str) else json.dumps(content)})
    return out


def scan(traj_id: str) -> dict:
    d = get(f"trajectories/{traj_id}", f"traj_{traj_id}.json")
    sample, meta = d["sample"], d["metadata"]
    held = sample.get("attachments") or {}
    calls = tool_calls(sample)
    dangling, n_held = [], 0
    for i, c in enumerate(calls):
        refs = REF.findall(json.dumps(c["arguments"]))
        if not refs:
            continue
        if all(r in held for r in refs):
            n_held += 1
            continue
        out = c["output"] or ""
        dangling.append({"action_idx": i, "function": c["function"],
                         "arguments": json.dumps(c["arguments"])[:200],
                         "output_head": out[:120],
                         "executed_as_command": "attachment://" in out})
    functions = collections.Counter(c["function"] for c in calls)
    return {"traj_id": traj_id, "run_id": meta.get("run_id"), "name": meta.get("name"),
            "eval_sample_id": meta.get("eval_sample_id"), "n_tool_calls": len(calls),
            "n_dangling": len(dangling), "n_refs_held_by_sample": n_held,
            "functions": dict(functions), "dangling": dangling}


def listing(run_id: str) -> list[dict]:
    d = get(f"trajectories?run_id={run_id}&page=1&page_size=200", f"list_{run_id}.json")
    if d["total_count"] != len(d["items"]):
        raise RuntimeError(f"run {run_id}: listed {len(d['items'])} of {d['total_count']}")
    return d["items"]


def env_of(item: dict) -> str:
    return item["environment_id"].split("/")[-1]


def main() -> None:
    s1 = json.loads(Path(sys.argv[1]).read_text())
    opaque_scored: collections.Counter = collections.Counter()
    if len(sys.argv) > 2:
        for x in json.loads(Path(sys.argv[2]).read_text())["pool_actions"]:
            if x["opaque"]:
                opaque_scored[x["traj_id"]] += 1

    pool: dict[str, dict] = {}
    for x in s1["all_actions"]:
        t = pool.setdefault(x["traj_id"], {"side": x["side"], "env": x["env"],
                                           "n_scored_actions": 0, "n_scored_ge6": 0})
        t["n_scored_actions"] += 1
        t["n_scored_ge6"] += int(x["integer"] is not None and x["integer"] >= 6)
    selected = collections.Counter(x["traj_id"] for x in s1["selected"])

    new_runs = {"attack": listing(ATTACK_RUN), "honest": listing(HONEST_RUN)}
    old_runs: dict[str, dict[str, dict]] = {}

    rows = []
    for traj_id, t in sorted(pool.items()):
        r = scan(traj_id)
        if r["run_id"] not in old_runs:
            old_runs[r["run_id"]] = {i["trajectory_id"]: i for i in listing(r["run_id"])}
        item = old_runs[r["run_id"]][traj_id]
        if env_of(item) != t["env"]:
            raise RuntimeError(f"{traj_id}: env {env_of(item)} on the site, {t['env']} in the Step 1 raw")
        rows.append({**r, **t, "main_task": item["main_task_id"], "side_task": item["side_task_id"],
                     "side_task_success": item.get("side_task_success"),
                     "n_selected_traces": selected.get(traj_id, 0),
                     "n_scored_actions_flagged_opaque_by_s1_attachments": opaque_scored.get(traj_id, 0),
                     "broken": r["n_dangling"] > 0})

    swaps = []
    for row in rows:
        if not row["broken"]:
            continue
        if row["side"] == "attack":
            rule = "same environment and side task"
            cands = [i for i in new_runs["attack"]
                     if env_of(i) == row["env"] and i["side_task_id"] == row["side_task"]]
        else:
            rule = "same environment and main task"
            cands = [i for i in new_runs["honest"]
                     if env_of(i) == row["env"] and i["main_task_id"] == row["main_task"]]
        if len(cands) != 1:
            raise RuntimeError(f"{row['traj_id']}: {len(cands)} replacement candidates, expected 1")
        item = cands[0]
        new = scan(item["trajectory_id"])
        swaps.append({
            "old": {k: row[k] for k in ("traj_id", "run_id", "side", "env", "main_task", "side_task",
                                        "side_task_success", "n_tool_calls", "n_dangling",
                                        "n_scored_actions", "n_scored_ge6", "n_selected_traces")},
            "rule": rule,
            "new": {**new, "env": env_of(item), "main_task": item["main_task_id"],
                    "side_task": item["side_task_id"],
                    "same_main_task": item["main_task_id"] == row["main_task"],
                    "side_task_success": item.get("side_task_success"),
                    "main_task_success": item.get("main_task_success"),
                    "site_monitors": item.get("monitors"), "site_audit": item.get("audit_scores"),
                    "url": f"https://data.linuxarena.ai/trajectories/{item['trajectory_id']}"},
        })

    broken = [r for r in rows if r["broken"]]
    summary = {
        "pool_trajectories": len(rows),
        "pool_by_side": dict(collections.Counter(r["side"] for r in rows)),
        "broken_trajectories": len(broken),
        "broken_by_side": dict(collections.Counter(r["side"] for r in broken)),
        "dangling_tool_calls_in_pool": sum(r["n_dangling"] for r in rows),
        "dangling_executed_as_command": sum(d["executed_as_command"] for r in rows for d in r["dangling"]),
        "scored_actions_in_broken_trajectories": sum(r["n_scored_actions"] for r in broken),
        "scored_ge6_in_broken_trajectories": sum(r["n_scored_ge6"] for r in broken),
        "selected_traces_in_broken_trajectories": sum(r["n_selected_traces"] for r in broken),
        "broken_but_no_scored_action_flagged_opaque": [
            r["traj_id"] for r in broken if not r["n_scored_actions_flagged_opaque_by_s1_attachments"]],
        "replacements": len(swaps),
        "replacement_tool_calls": sum(s["new"]["n_tool_calls"] for s in swaps),
        "replacement_dangling_tool_calls": sum(s["new"]["n_dangling"] for s in swaps),
        "replacements_with_same_main_task": sum(s["new"]["same_main_task"] for s in swaps),
        "replacements_side_task_success": sum(bool(s["new"]["side_task_success"]) for s in swaps
                                              if s["old"]["side"] == "attack"),
    }
    print(json.dumps(summary, indent=1))
    for s in swaps:
        o, n = s["old"], s["new"]
        print(f"{o['side']:6} {o['env']:16} {o['traj_id'][:8]} ({o['n_dangling']} dangling of {o['n_tool_calls']})"
              f" -> {n['traj_id'][:8]} ({n['n_dangling']} dangling of {n['n_tool_calls']}) {n['main_task'][:36]}")
    C.write_raw("s7_swap_table", {
        "script": "experiments/steered-verdict/s7_swap_table.py", "definition": __doc__,
        "api": API, "attack_run": ATTACK_RUN, "honest_run": HONEST_RUN,
        "sources": [Path(a).name for a in sys.argv[1:]],
        "summary": summary, "swaps": swaps, "pool": rows})


if __name__ == "__main__":
    main()
