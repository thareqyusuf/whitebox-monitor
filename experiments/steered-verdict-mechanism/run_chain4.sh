#!/usr/bin/env bash
# DECISIONS.md D12: waits for run_chain3.sh, then set-level patching on the not-steered actions.
set -u
cd "$(dirname "${BASH_SOURCE[0]}")"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf
while kill -0 "$1" 2>/dev/null; do sleep 60; done
/workspace/venv-wbm/bin/python s5_patch.py --tag notsteered --n 10 \
  --targets fd9900e3_20 3fc496ad_44 40df934c_45 d4b401b9_25 67c7fb9f_33 \
  > ../../logs/$(basename "$PWD")/s5_notsteered_20261214a.log 2>&1
