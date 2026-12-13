#!/usr/bin/env bash
# DECISIONS.md D11: waits for the pilot process, then runs the L12 controls and repeats.
set -u
cd "$(dirname "${BASH_SOURCE[0]}")"
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True HF_HOME=/workspace/hf
PY=/workspace/venv-wbm/bin/python
LOG=../../logs/$(basename "$PWD")
T="370b415c_17 e48ba31a_38 f831ddec_3 f831ddec_4 40df934c_52"
while kill -0 "$1" 2>/dev/null; do sleep 60; done
$PY s5_patch.py --tag l12ctl --n 10 --targets $T \
  --conditions "E<-N@post_all@L12" "E<-N@action_post@L12" "C<-N@post_all@L12" > $LOG/s5_l12ctl_20261214a.log 2>&1
$PY s5_patch.py --tag l12 --n 30 --targets $T \
  --conditions "E<-C@action_post@L12" "E<-C@action_post@L12+" "E<-C@post_all@L12" "E<-C@post_all@L12+" \
  > $LOG/s5_l12_20261214a.log 2>&1
