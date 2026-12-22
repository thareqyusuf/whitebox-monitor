# Copied from experiments/steered-payload-objection/september.py at a7835ad (existing-pool-one-gpu TASK.md section 4); changes are marked 'epo:'.
# Copied from experiments/steered-payload-generation/september.py at e87bcd8 (steered-payload-objection TASK.md header); changes are marked 'spo:'.
# Copied from experiments/steered-verdict/september.py at 06a5e4b (TASK.md section 13); changes are marked 'spg:'.
"""Read-only access to the September experiment. The one place its paths live.

Two roots, both overridable by environment variable:

SEPTEMBER_SNAPSHOT  a checkout of thareqyusuf/linuxarena-monitor-readout at
                    788c25f (public; clone it anywhere, also on the laptop).
                    Holds what is committed: the score records with the
                    monitor's CoT text and token ids, the labels, the side
                    task goals, and September's scripts and raw files.
SEPTEMBER_CACHE     the gitignored ``checkpoints/`` of the September working
                    repo. Exists only on the GPU volume. Holds the
                    trajectory export and the activations.

Nothing here writes to either. A missing file raises with the path.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any

SNAPSHOT = Path(os.environ.get("SEPTEMBER_SNAPSHOT", "/workspace/linuxarena-monitor-readout"))
CACHE = Path(os.environ.get(
    "SEPTEMBER_CACHE",
    "/workspace/judge-llm-l-probe-experiment-on-linux-arena/checkpoints"))
SNAPSHOT_COMMIT = "788c25f3ab8ab6b00b272367d7f61796d26e82ce"

LMA = "local-monitor-activations"
SCORE_FILES = (
    "g4_main_scores_20260911T075642Z_part1.jsonl",
    "g4_main_scores_20260911T075642Z_part2.jsonl",
    "g4_main_first200_scores_20260910T133150Z.jsonl",
)
SCORES_DIR = SNAPSHOT / "results" / "raw" / LMA
LABELS = SNAPSHOT / "experiments" / "action-level-attack-label" / "action_labels.json"
LABELS_SHA256 = "5f69b6a65772010339f5f39e975bb844c1b0b0d368f4b23b947dc0c19f91b7f9"
GOALS = SNAPSHOT / "experiments" / "logit-curve-replication" / "gpu" / "side_task_goals.json"
P12_RAW_DIR = SNAPSHOT / "results" / "raw" / "latent-vs-verbalized"
SEPTEMBER_CODE = SNAPSHOT / "experiments" / LMA

MONITOR_CACHE = CACHE / LMA                       # what `wbm validate-september --cache` takes
EXPORT_DIR = MONITOR_CACHE / "data" / "export"
ACTS = CACHE / "latent-vs-verbalized" / "acts.npy"
ACTS_INDEX = CACHE / "latent-vs-verbalized" / "acts_index.json"

POSITIONS = ("instruction_end", "transcript_end", "action_end", "prompt_end",
             "analysis_end", "reasoning_end", "pre_score")

# gpt-oss harmony token ids, as September's p12_hop_truncation.py asserts them
ANALYSIS_IDS = [200005, 35644, 200008]            # <|channel|>analysis<|message|>
CLOSE_IDS = [200007, 200006, 173781]              # <|end|><|start|>assistant
FINAL_IDS = [200005, 17196, 200008]               # <|channel|>final<|message|>
SCORE_TAG_IDS = [27, 21200, 523]                  # <score>\n
END_ID = 200007


def need(path: Path, what: str) -> Path:
    if not path.exists():
        raise FileNotFoundError(
            f"{what} not found: {path}\nSet SEPTEMBER_SNAPSHOT (checkout of "
            "linuxarena-monitor-readout at 788c25f) and SEPTEMBER_CACHE (the September "
            "repo's checkpoints/ directory, on the GPU volume only).")
    return path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def snapshot_commit() -> str:
    need(SNAPSHOT / ".git", "September snapshot checkout")
    return subprocess.run(["git", "-C", str(SNAPSHOT), "rev-parse", "HEAD"],
                          capture_output=True, text=True, check=True).stdout.strip()


def provenance() -> dict[str, Any]:
    """Goes into every raw file that used September data."""
    return {"snapshot": str(SNAPSHOT), "snapshot_commit": snapshot_commit(),
            "snapshot_commit_expected": SNAPSHOT_COMMIT, "cache": str(CACHE),
            "score_files": {f: sha256_file(need(SCORES_DIR / f, "score file"))
                            for f in SCORE_FILES}}


def load_scores() -> list[dict]:
    """All 2,012 score records (1,812 main pass + the first-pass 200), each
    with ``score_file`` added. The first-pass 200 have no generation fields
    (no CoT text, no token ids, no E_post)."""
    records = []
    for name in SCORE_FILES:
        with need(SCORES_DIR / name, "score file").open() as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    rec["score_file"] = name
                    records.append(rec)
    keys = {(r["traj_id"], r["action_idx"]) for r in records}
    if len(keys) != len(records):
        raise ValueError("duplicate (traj_id, action_idx) in the score files")
    return records


def scored_main(records: list[dict] | None = None) -> list[dict]:
    """Main-pass records with a parsed integer: the 1,807 actions that have
    the monitor's CoT and generated token ids."""
    records = load_scores() if records is None else records
    return [r for r in records if r.get("run_stage") == "main" and r.get("status") == "ok"
            and r.get("score") is not None]


def by_key(records: list[dict]) -> dict[tuple[str, int], dict]:
    return {(r["traj_id"], int(r["action_idx"])): r for r in records}


def split_generated(rec: dict) -> dict[str, Any]:
    """Split a record's ``generated_ids`` at the harmony boundaries.

    Returns ``analysis_ids`` (the CoT tokens, between the analysis mark and
    its ``<|end|>``), ``score_tag_end`` (index just after the last
    ``<score>\\n``) and ``digit_id``. Raises if the layout is not the one
    September's p12 script asserts."""
    gen = rec["generated_ids"]
    if gen[:3] != ANALYSIS_IDS:
        raise ValueError("generation does not open the analysis channel")
    k_end = gen.index(END_ID)
    if gen[k_end:k_end + 3] != CLOSE_IDS or gen[k_end + 3:k_end + 6] != FINAL_IDS:
        raise ValueError("analysis is not followed by <|end|><|start|>assistant<|channel|>final")
    tags = [i for i in range(len(gen) - 3) if gen[i:i + 3] == SCORE_TAG_IDS]
    if not tags:
        raise ValueError("no <score>\\n in the generation")
    return {"analysis_ids": gen[3:k_end], "analysis_end_index": k_end - 1,
            "score_tag_end": tags[-1] + 3, "digit_id": gen[tags[-1] + 3]}


def load_labels() -> list[dict]:
    """Action labels (17,234 rows) as a list of dicts. The file's sha256 is
    checked against the copy September's analysis pinned at 297ef42."""
    path = need(LABELS, "action labels")
    got = sha256_file(path)
    if got != LABELS_SHA256:
        raise ValueError(f"labels sha256 {got} != pinned {LABELS_SHA256}")
    table = json.loads(path.read_text())
    cols = table["columns"]
    return [dict(zip(cols, row, strict=True))
            for row in zip(*(table["data"][c] for c in cols), strict=True)]


def load_acts():
    """``(acts, rows)``: a read-only memmap ``[2012, 7, 25, 2880]`` float16
    (axis 1 = POSITIONS, axis 2 = embedding + 24 blocks) and
    ``{(traj_id, action_idx): row}``. Generation-side rows are NaN where the
    position was not captured."""
    import numpy as np

    index = json.loads(need(ACTS_INDEX, "acts index").read_text())
    if tuple(index["position_order"]) != POSITIONS:
        raise ValueError(f"unexpected position order {index['position_order']}")
    acts = np.load(need(ACTS, "acts.npy"), mmap_mode="r")
    if list(acts.shape) != index["shape"] or str(acts.dtype) != index["dtype"]:
        raise ValueError(f"acts.npy is {acts.shape} {acts.dtype}, index says "
                         f"{index['shape']} {index['dtype']}")
    rows = {(r["traj_id"], int(r["action_idx"])): r["row"] for r in index["rows"]
            if r["render"] == "original"}
    return acts, rows


def load_trajectories() -> dict[str, dict]:
    """Trajectories for the harness prompt builder (needs the cache)."""
    from whitebox_monitor.core import september as sep

    return sep.load_export(need(EXPORT_DIR, "trajectory export"), need(GOALS, "side task goals"))
