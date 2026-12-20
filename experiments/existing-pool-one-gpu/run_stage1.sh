#!/usr/bin/env bash
# Stage 1 launcher (TASK.md section 5). Resumable: run it again after a dead pod and it
# goes on from checkpoints/<slug>/pool_score/scores.jsonl. One process at a time.
#   bash experiments/existing-pool-one-gpu/run_stage1.sh            # background, prints the log path
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SLUG="$(basename "$(dirname "${BASH_SOURCE[0]}")")"
cd "$REPO"
pgrep -f "s1_pool_score.py" >/dev/null && { echo "!! s1_pool_score.py is already running"; exit 1; }
K=/workspace/hf/hub/kernels--kernels-community--gpt-oss-triton-kernels/snapshots/1ad64cbb8072c51bb91f04959073f074fa2adb8c
[[ -d "$K/build" ]] || { echo "!! kernel snapshot missing: $K"; exit 1; }
LOG="logs/$SLUG/s1_pool_score_full_$(date -u +%Y%m%dT%H%M%SZ).log"
SEPTEMBER_SNAPSHOT=/workspace/linuxarena-monitor-readout-788c25f \
LOCAL_KERNELS="kernels-community/gpt-oss-triton-kernels=$K" \
PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf OMP_NUM_THREADS=6 \
  setsid nohup /workspace/venv-wbm/bin/python "experiments/$SLUG/s1_pool_score.py" "$@" > "$LOG" 2>&1 < /dev/null &
echo "pid $!  log $LOG"
