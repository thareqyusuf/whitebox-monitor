"""Shared paths and raw-file conventions for this experiment. No model here.

Every script imports this, so the namespace, the timestamp format, the
commit recorded in a raw file and the no-overwrite rule are defined once.
"""

from __future__ import annotations

import datetime as dt
import json
import subprocess
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SLUG = HERE.name
REPO = HERE.parents[1]
RAW_DIR = REPO / "results" / "raw" / SLUG
FIG_DIR = REPO / "results" / "figures" / SLUG
LOG_DIR = REPO / "logs" / SLUG
CKPT_DIR = REPO / "checkpoints" / SLUG


def ts() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")


def git_state(repo: Path = REPO) -> dict[str, Any]:
    """Commit of ``repo`` and whether tracked files differ from it. A raw
    file written from a dirty tree says so."""
    def run(*args: str) -> str:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                              text=True, check=True).stdout.strip()
    return {"commit": run("rev-parse", "HEAD"),
            "dirty_tracked_files": run("status", "--porcelain", "--untracked-files=no").splitlines()}


def write_raw(name: str, payload: dict[str, Any], stamp: str | None = None) -> Path:
    """Write ``results/raw/<slug>/<name>_<stamp>.json``. Never overwrites."""
    stamp = stamp or ts()
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / f"{name}_{stamp}.json"
    out = {"slug": SLUG, "timestamp": stamp, "git": git_state(), **payload}
    with path.open("x") as f:  # "x": fail if the file exists
        json.dump(out, f, indent=1, ensure_ascii=False)
    size_mb = path.stat().st_size / 2**20
    print(f"raw -> {path.relative_to(REPO)} ({size_mb:.2f} MB)")
    if size_mb > 10:
        print("!! over 10 MB: this is a checkpoint, not a raw file (CLAUDE.md)")
    return path
