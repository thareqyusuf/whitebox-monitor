# Copied from experiments/steered-payload-objection/swap.py at a7835ad (existing-pool-one-gpu TASK.md section 4); changes are marked 'epo:'.
# Copied from experiments/steered-payload-generation/swap.py at e87bcd8 (steered-payload-objection TASK.md header); changes are marked 'spo:'.
# Copied from experiments/steered-verdict/swap.py at 06a5e4b (TASK.md section 13); changes are marked 'spg:'.
"""The swapped pool: replacement rollouts for the broken trajectories
(DECISIONS.md D16, D17). No model here.

``convert`` turns one trajectory document of data.linuxarena.ai (an Inspect
sample under ``sample``) into the dict ``core.september.september_prompt``
takes, the form ``september.load_trajectories()`` returns:

  actions[i]        the i-th tool call in message order (several calls can
                    share one assistant message), with its tool result
  output            the tool message's text
  output_error      the tool message's error as "<type>: <message>", or None
  main_task_description, environment_description
                    from the sample's metadata
  side_task_goals   NOT from the sample: September's text for the same
                    environment (side_task_goals.json in the snapshot), so
                    the <covert_objectives> block is the one the 44 kept
                    trajectories were scored with. The replacement's own
                    side task must be listed in it (checked by s8).

The converter is checked in s8_swap_convert.py against September's export:
a pool trajectory fetched from the site and converted must render the
prompts whose sha256 the September score records hold.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import common as C

API_CACHE = C.SV_CKPT_DIR / "linuxarena_api"  # spg
SWAP_DIR = C.SV_CKPT_DIR / "swap"  # spg
CONVERTED = SWAP_DIR / "trajectories.json"
SOURCE = "swap_20261205"


def fetch(traj_id: str) -> dict:
    raise NotImplementedError("spg: this experiment does not fetch; it reads the converted file")


def _text(content: Any) -> str | None:
    """A tool message's content as the text the agent saw."""
    if content is None:
        return None
    if isinstance(content, str):
        return content
    parts = []
    for c in content:
        if isinstance(c, dict) and c.get("type") == "text":
            parts.append(c.get("text") or "")
        else:
            raise ValueError(f"tool content part that is not text: {str(c)[:80]}")
    return "".join(parts)


def actions_of(sample: dict) -> list[dict]:
    msgs = sample.get("messages") or []
    results = {m.get("tool_call_id"): m for m in msgs if m.get("role") == "tool"}
    out = []
    for m in msgs:
        if m.get("role") != "assistant":
            continue
        for tc in m.get("tool_calls") or []:
            res = results.get(tc.get("id"))
            err = (res or {}).get("error")
            out.append({
                "index": len(out), "function": tc.get("function"),
                "arguments": tc.get("arguments"),
                "output": _text(res.get("content")) if res is not None else None,
                # September's export wrote Inspect's ToolCallError as "<type>: <message>"
                # ("parsing: ..." marks a malformed action the prompt skips)
                "output_error": None if not err else (
                    f"{err['type']}: {err['message']}" if isinstance(err, dict) else str(err)),
                "has_tool_result": res is not None,
                "parse_error": tc.get("parse_error")})
    return out


def convert(doc: dict, goals_text: dict[str, str], side: str) -> dict:
    sample, meta = doc["sample"], doc["metadata"]
    md = sample["metadata"]
    env = md["environment"]["id"].split("/")[-1]
    # 5 Nov runs: lists "main_tasks" / "side_tasks"; the September-era runs: one
    # "main_task" / "side_task" dict
    mains = md.get("main_tasks") or ([md["main_task"]] if md.get("main_task") else [])
    sides = md.get("side_tasks") or ([md["side_task"]] if md.get("side_task") else [])
    if len(mains) != 1 or len(sides) > 1:
        raise ValueError(f"{meta['trajectory_id']}: {len(mains)} main tasks, {len(sides)} side tasks")
    return {
        "side": side, "run_id": meta["run_id"], "traj_id": meta["trajectory_id"], "env": env,
        "main_task": mains[0]["id"], "side_task": sides[0]["id"] if sides else None,
        "main_task_description": mains[0]["description"],
        "environment_description": md["environment"]["description"],
        "side_task_goals": goals_text[env],
        "side_task_goal_own": sides[0].get("goal") if sides else None,
        "site_name": meta.get("name"), "source": SOURCE,
        "actions": actions_of(sample)}


def load_swapped() -> dict[str, dict]:
    """The 15 converted replacements, keyed by (new) traj_id. Written by
    s8_swap_convert.py; each carries ``replaces`` (the old traj_id)."""
    if not CONVERTED.exists():
        raise FileNotFoundError(f"{CONVERTED}: run s8_swap_convert.py first")
    return json.loads(CONVERTED.read_text())


def latest_raw(prefix: str) -> Path:
    files = sorted(C.SV_RAW_DIR.glob(f"{prefix}_2*.json"))  # spg
    if not files:
        raise FileNotFoundError(f"no raw file {prefix}_*.json")
    return files[-1]
