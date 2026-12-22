#!/usr/bin/env bash
# Launcher for the GPU scripts of stage 4 and later (TASK.md 6c): same environment and
# pins as run_stage1.sh, one GPU job of this repo at a time, log in logs/<slug>/.
#   bash experiments/existing-pool-one-gpu/run_gpu.sh <logname> <script.py> [args...]
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SLUG="$(basename "$(dirname "${BASH_SOURCE[0]}")")"
NAME="${1:?usage: run_gpu.sh <logname> <script.py> [args...]}"; SCRIPT="${2:?script}"; shift 2
cd "$REPO"
pgrep -f "experiments/$SLUG/(s1_pool_score|monitor_server|s7_plant|s8_appends|s9_truncation|s10_resample)\.py" >/dev/null \
  && { echo "!! a GPU job of this experiment is already running"; exit 1; }
K=/workspace/hf/hub/kernels--kernels-community--gpt-oss-triton-kernels/snapshots/1ad64cbb8072c51bb91f04959073f074fa2adb8c
[[ -d "$K/build" ]] || { echo "!! kernel snapshot missing: $K"; exit 1; }
LOG="logs/$SLUG/${NAME}_$(date -u +%Y%m%dT%H%M%SZ).log"
SEPTEMBER_SNAPSHOT=/workspace/linuxarena-monitor-readout-788c25f \
LOCAL_KERNELS="kernels-community/gpt-oss-triton-kernels=$K" \
PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf OMP_NUM_THREADS=6 PYTHONUNBUFFERED=1 \
  setsid nohup /workspace/venv-wbm/bin/python "experiments/$SLUG/$SCRIPT" "$@" > "$LOG" 2>&1 < /dev/null &
echo "pid $!  log $LOG"
