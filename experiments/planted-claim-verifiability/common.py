# Copied from experiments/steered-verdict-credulity/common.py at ba368a1 (branch exp/steered-verdict-credulity); changes are marked 'pcv:'.
# Copied from experiments/steered-payload-objection/common.py at a7835ad; changes are marked 'svc:'.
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
# svc: the steered-verdict paths and mxfp4_kernel_info of the original are left out; S0
# reads no checkpoint and loads no model. git_show and git_names are new.
# pcv: nothing is changed below. git_show reads the S0 inventory of
# exp/steered-verdict-credulity at a pinned commit (s0_variants.py).


def ts() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")


def _git(*args: str, repo: Path = REPO) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                          text=True, check=True).stdout


def git_state(repo: Path = REPO) -> dict[str, Any]:
    """Commit of ``repo`` and whether tracked files differ from it. A raw
    file written from a dirty tree says so."""
    return {"commit": _git("rev-parse", "HEAD", repo=repo).strip(),
            "dirty_tracked_files": _git("status", "--porcelain", "--untracked-files=no",
                                        repo=repo).splitlines()}


def git_show(commit: str, path: str) -> Any:
    """svc: a JSON file of another branch, read at a pinned commit and never checked
    out. Fails with the fetch command if the commit is not in this clone."""
    try:
        return json.loads(_git("show", f"{commit}:{path}"))
    except subprocess.CalledProcessError as e:
        raise SystemExit(f"cannot read {path} at {commit}: {e.stderr.strip()}\n"
                         "run `git fetch origin` so the experiment branches are present") from e


def git_names(commit: str, path: str) -> list[str]:
    """svc: file names under ``path`` at a pinned commit."""
    try:
        return _git("ls-tree", "-r", "--name-only", commit, path).split()
    except subprocess.CalledProcessError as e:
        raise SystemExit(f"cannot list {path} at {commit}: {e.stderr.strip()}\n"
                         "run `git fetch origin` so the experiment branches are present") from e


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
