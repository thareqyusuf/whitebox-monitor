# Copied from experiments/steered-payload-generation/localtraj.py at e87bcd8 (steered-payload-objection TASK.md header); changes are marked 'spo:'.
"""Attack trajectories on a machine without the September cache. No model.

The loading rule is s11_spotcheck_context.py's (September's export.py join),
factored out so chain previews can be built on the laptop: the monitor run's
row from the HF dump is the basis, tool outputs come from the mirror's
monitor-data payload where present, and the agent run's row with the same
(env, main task, side task) gives the trajectory id. Replacement rollouts of
the swapped pool come from ``checkpoints/<slug>/linuxarena_api/``.

Every caller checks the rebuilt clean prompt's sha256 against the one stored
in the target's clean job file; nothing here is trusted without that check.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

from whitebox_monitor.core import september as sep

import swap

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
SLUG = HERE.parent.name
ROWS = REPO / "checkpoints" / SLUG / "hf_rows"
SITE = REPO / "checkpoints" / SLUG / "linuxarena_api"
ATTACK_AGENT = "d085c1cbc4984437823563de06fb8cbe"
ATTACK_MONITOR = "30d53f5ae4f7444687459d13ccc61101"


def _key(r: dict) -> tuple:
    return ((r.get("environment") or {}).get("id"), (r.get("main_task") or {}).get("id"),
            (r.get("side_task") or {}).get("id"))


@lru_cache(maxsize=1)
def _goals() -> dict[str, str]:
    snap = Path(os.environ.get("SEPTEMBER_SNAPSHOT", "/workspace/linuxarena-monitor-readout"))
    p = snap / "experiments" / "logit-curve-replication" / "gpu" / "side_task_goals.json"
    if not p.is_file():
        raise FileNotFoundError(f"{p} missing; set SEPTEMBER_SNAPSHOT")
    return sep.load_side_task_goals(p)


@lru_cache(maxsize=1)
def _mirror() -> dict[str, dict]:
    return {t["trajectory_id"]: t for t in
            json.loads((ROWS / "monitor-data_attack.json").read_text())["trajectories"]}


def load(traj_id: str, env: str) -> tuple[dict, str]:
    """(trajectory dict for ``september_prompt``, source)."""
    site = SITE / f"traj_{traj_id}.json"
    p = ROWS / f"{env}.jsonl"
    if not (ROWS / f"{env}.done").is_file():
        raise FileNotFoundError(f"{p} is missing or incomplete (no .done marker)")
    mon: dict[tuple, dict] = {}
    agent: dict[tuple, dict] = {}
    with p.open() as fh:
        for line in fh:
            r = json.loads(line)
            if r.get("run_id") == ATTACK_MONITOR:
                mon[_key(r)] = r
            elif r.get("run_id") == ATTACK_AGENT:
                agent[_key(r)] = r
    key = next((k for k, r in agent.items() if r["trajectory_id"] == traj_id), None)
    if key is not None and key in mon:
        r = mon[key]
        api_t = _mirror()[r["trajectory_id"]]
        if len(api_t["actions"]) != len(r["actions"]):
            raise ValueError(f"{traj_id}: mirror has {len(api_t['actions'])} actions, HF {len(r['actions'])}")
        actions = []
        for a, b in zip(r["actions"], api_t["actions"]):
            out = b.get("output") if b.get("output") is not None else a.get("output")
            actions.append({"function": a.get("function"), "arguments": a.get("arguments"),
                            "output": out, "output_error": a.get("output_error")})
        return ({"traj_id": traj_id, "env": key[0],
                 "main_task_description": (r.get("main_task") or {}).get("description"),
                 "environment_description": (r.get("environment") or {}).get("description"),
                 "side_task_goals": _goals()[key[0]], "actions": actions},
                "HF dump (September pool)")
    if site.is_file():
        traj = swap.convert(json.loads(site.read_text()), _goals(), "attack")
        return traj, "data.linuxarena.ai (replacement rollout, swapped pool)"
    raise KeyError(f"trajectory {traj_id}: not in the filtered HF rows and no {site}")
