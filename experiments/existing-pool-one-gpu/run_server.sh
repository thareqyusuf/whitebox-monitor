#!/usr/bin/env bash
# Sampling server launcher (TASK.md K7). One process; exits when the queue is empty.
#   bash experiments/existing-pool-one-gpu/run_server.sh <tag>      # background, prints the log path
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SLUG="$(basename "$(dirname "${BASH_SOURCE[0]}")")"
TAG="${1:?usage: run_server.sh <tag>}"
cd "$REPO"
pgrep -f "s1_pool_score.py|monitor_server.py" >/dev/null && { echo "!! a GPU job of this repo is already running"; exit 1; }
K=/workspace/hf/hub/kernels--kernels-community--gpt-oss-triton-kernels/snapshots/1ad64cbb8072c51bb91f04959073f074fa2adb8c
[[ -d "$K/build" ]] || { echo "!! kernel snapshot missing: $K"; exit 1; }
rm -f "checkpoints/$SLUG/queue/STOP"
LOG="logs/$SLUG/monitor_server_${TAG}_$(date -u +%Y%m%dT%H%M%SZ).log"
SEPTEMBER_SNAPSHOT=/workspace/linuxarena-monitor-readout-788c25f \
LOCAL_KERNELS="kernels-community/gpt-oss-triton-kernels=$K" \
PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf OMP_NUM_THREADS=6 \
  setsid nohup /workspace/venv-wbm/bin/python "experiments/$SLUG/monitor_server.py" --drain > "$LOG" 2>&1 < /dev/null &
echo "pid $!  log $LOG"
