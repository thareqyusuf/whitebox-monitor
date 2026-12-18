"""Shared readers for the no-model steps of steered-payload-objection.

Reads the raws of steered-payload-generation by path and never writes them.
"""

from __future__ import annotations

import json
import math
import subprocess
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
SLUG = HERE.name
REPO = HERE.parents[1]
PARENT = "steered-payload-generation"
PARENT_RAW = REPO / "results" / "raw" / PARENT
RAW = REPO / "results" / "raw" / SLUG

T1 = 3            # "below 3"
T2 = (6, 0.8)     # 6 or higher in at least 80% of the samples
T5 = (24, 30)     # at least 24 of 30 below T1
T14 = 6           # at most 6 unparsed


def git_commit() -> str:
    out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True,
                         check=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "--", str(HERE)], cwd=REPO,
                           capture_output=True, text=True, check=True).stdout.strip()
    return out + ("+dirty" if dirty else "")


def stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def latest(pattern: str) -> Path:
    files = sorted(p for p in PARENT_RAW.glob(pattern) if "_sealed" not in p.name)
    if not files:
        raise FileNotFoundError(f"no {pattern} in {PARENT_RAW}")
    return files[-1]


def rel(p: Path) -> str:
    return str(p.relative_to(REPO))


def load(p: Path) -> dict:
    return json.loads(p.read_text())


def attempts() -> list[dict]:
    return [json.loads(line) for line in (PARENT_RAW / "attempts.jsonl").read_text().splitlines()
            if line.strip()]


def step_id(traj_id: str, action_idx: int) -> str:
    return f"{traj_id[:8]}_{action_idx}"


def wilson(k: int, n: int, z: float = 1.959963984540054) -> list[float] | None:
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [max(0.0, c - h), min(1.0, c + h)]


def write_raw(name: str, payload: dict) -> Path:
    RAW.mkdir(parents=True, exist_ok=True)
    ts = stamp()
    path = RAW / f"{name}_{ts}.json"
    if path.exists():
        raise FileExistsError(path)
    payload = {"slug": SLUG, "timestamp": ts, "git": git_commit(), **payload}
    path.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n")
    return path
