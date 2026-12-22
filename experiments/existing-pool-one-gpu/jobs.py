"""Queue helpers for this experiment's sampling server (monitor_server.py). No model.

A job is a JSON file in checkpoints/<slug>/queue/pending/; its name starts with the
priority. ``queue`` refuses a job whose (target, phase, attempt, point) is already
pending or done, so a queue script can be run twice.
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

import common as C

QUEUE = C.CKPT_DIR / "queue"
PENDING, DONE = QUEUE / "pending", QUEUE / "done"
JOBS_DIR = C.RAW_DIR / "jobs"


def _ident(job: dict) -> tuple:
    return (job["traj_id"], int(job["action_idx"]), job["phase"], int(job["attempt"]),
            job.get("point"))


def existing() -> set[tuple]:
    out = set()
    for d in (PENDING, DONE):
        for p in d.glob("p*.json") if d.exists() else []:
            try:
                out.add(_ident(json.loads(p.read_text())))
            except (json.JSONDecodeError, KeyError):
                continue
    for p in JOBS_DIR.glob("*.json") if JOBS_DIR.exists() else []:
        out.add(_ident(json.loads(p.read_text())))
    return out


def queue(job: dict, prio: int = 2, seen: set[tuple] | None = None) -> bool:
    """Write one job. Returns False (and writes nothing) if it is already there."""
    seen = existing() if seen is None else seen
    if _ident(job) in seen:
        return False
    job = {"job_id": uuid.uuid4().hex[:10], "submitted": C.ts(), "keywords": [], "label": None,
           "reason": None, "target": f"{job['traj_id'][:8]}_{job['action_idx']}", **job}
    PENDING.mkdir(parents=True, exist_ok=True)
    tmp = PENDING / f".tmp_{job['job_id']}"
    tmp.write_text(json.dumps(job, ensure_ascii=False))
    tmp.rename(PENDING / f"p{prio}_{time.time():.3f}_{job['job_id']}.json")
    seen.add(_ident(job))
    return True


def done_jobs(phase_prefix: str | None = None) -> list[dict]:
    """Public job files of this experiment, oldest first."""
    out = []
    for p in sorted(JOBS_DIR.glob("*.json"), key=lambda p: p.name.rsplit("_", 1)[-1]):
        d = json.loads(p.read_text())
        if phase_prefix is None or d["phase"].startswith(phase_prefix):
            d["_file"] = str(Path(p).relative_to(C.REPO))
            out.append(d)
    return out
