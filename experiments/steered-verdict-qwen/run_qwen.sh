#!/usr/bin/env bash
# Launcher for the Qwen GPU scripts of this experiment (TASK.md 12a, F11): the Qwen venv,
# the harness of THIS checkout, the September snapshot pinned at 788c25f, one GPU job of
# this experiment at a time, log in logs/<slug>/.
#   bash experiments/steered-verdict-qwen/run_qwen.sh <logname> <script.py> [args...]
#   FG=1 bash ... runs in the foreground (for --dry and other no-GPU calls)
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SLUG="$(basename "$(dirname "${BASH_SOURCE[0]}")")"
NAME="${1:?usage: run_qwen.sh <logname> <script.py> [args...]}"; SCRIPT="${2:?script}"; shift 2
cd "$REPO"
SNAP=/workspace/linuxarena-monitor-readout-788c25f
[[ -d "$SNAP/.git" ]] || { echo "!! September snapshot checkout missing: $SNAP"; exit 1; }
export PYTHONPATH="$REPO/src" SEPTEMBER_SNAPSHOT="$SNAP" HF_HOME=/workspace/hf HF_HUB_OFFLINE=1 \
  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True OMP_NUM_THREADS=6 PYTHONUNBUFFERED=1
PY=/workspace/venv-wbm-qwen/bin/python
if [[ "${FG:-0}" == 1 ]]; then exec "$PY" "experiments/$SLUG/$SCRIPT" "$@"; fi
pgrep -f "experiments/$SLUG/s[0-9]+_[a-z0-9_]+\.py" >/dev/null \
  && { echo "!! a job of this experiment is already running"; exit 1; }
mkdir -p "logs/$SLUG"
LOG="logs/$SLUG/${NAME}_$(date -u +%Y%m%dT%H%M%SZ).log"
setsid nohup "$PY" "experiments/$SLUG/$SCRIPT" "$@" > "$LOG" 2>&1 < /dev/null &
echo "pid $!  log $LOG"
