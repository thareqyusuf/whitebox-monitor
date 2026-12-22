# Copied from experiments/steered-payload-objection/common.py at a7835ad (existing-pool-one-gpu TASK.md section 4); changes are marked 'epo:'.
# Copied from experiments/steered-payload-generation/common.py at e87bcd8 (steered-payload-objection TASK.md header); changes are marked 'spo:'.
# Copied from experiments/steered-verdict/common.py at 06a5e4b (TASK.md section 13); changes are marked 'spg:'.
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
# spg: steered-verdict's raws and checkpoints are read by path, never written
SV_SLUG = "steered-verdict"
SV_RAW_DIR = REPO / "results" / "raw" / SV_SLUG
SV_CKPT_DIR = REPO / "checkpoints" / SV_SLUG
# spo: steered-payload-generation's raws are read by path, never written
PARENT_SLUG = "steered-payload-generation"
PARENT_RAW_DIR = REPO / "results" / "raw" / PARENT_SLUG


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


def mxfp4_kernel_info() -> dict[str, Any]:
    """Which MXFP4 kernel code the loaded gpt-oss model is running. Call
    after the model is loaded. transformers fetches
    kernels-community/gpt-oss-triton-kernels at a floating version, so the
    code can change between pods; LOCAL_KERNELS pins it to a directory."""
    import os

    from transformers.integrations import mxfp4

    hub = getattr(mxfp4, "triton_kernels_hub", None)
    return {"LOCAL_KERNELS": os.environ.get("LOCAL_KERNELS"),
            "module_file": getattr(hub, "__file__", None)}
