#!/usr/bin/env bash
# First-pass patching on the four remaining steered actions, then the history pilot (resumes
# from its checkpoints). One GPU, so one after the other; each is its own process and model load.
set -u
cd "$(dirname "${BASH_SOURCE[0]}")"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf
PY=/workspace/venv-wbm/bin/python
LOG=../../logs/$(basename "$PWD")
$PY s5_patch.py --tag sets --targets f831ddec_4 e48ba31a_38 370b415c_17 40df934c_52 > $LOG/s5_sets_20261213b.log 2>&1
$PY s3_pilot.py --plan ../../results/raw/steered-verdict-mechanism/s2_plan_20261213T133309Z.json --tag pilot > $LOG/s3_pilot_20261213b.log 2>&1
