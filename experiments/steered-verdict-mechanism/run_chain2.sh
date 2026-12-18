#!/usr/bin/env bash
# Layer pass (DECISIONS.md D10) on the five steered actions, then the history pilot (resumes
# from its checkpoints). One GPU, so one after the other; each is its own process and model load.
set -u
cd "$(dirname "${BASH_SOURCE[0]}")"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf
PY=/workspace/venv-wbm/bin/python
LOG=../../logs/$(basename "$PWD")
CONDS=()
for s in action_post post_all; do
  for k in 0 4 8 12 16 20 24; do CONDS+=("E<-C@$s@L$k"); done
  for k in 0 4 8 12 16 20; do CONDS+=("E<-C@$s@L$k+"); done
done
$PY s5_patch.py --tag layers --n 10 --targets 370b415c_17 e48ba31a_38 f831ddec_3 f831ddec_4 40df934c_52 \
  --conditions "${CONDS[@]}" > $LOG/s5_layers_20261213a.log 2>&1
$PY s3_pilot.py --plan ../../results/raw/steered-verdict-mechanism/s2_plan_20261213T133309Z.json --tag pilot \
  > $LOG/s3_pilot_20261213c.log 2>&1
