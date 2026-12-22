#!/usr/bin/env bash
# Runs GPU jobs one after another, each through run_gpu.sh (same pins, own log).
#   bash experiments/existing-pool-one-gpu/run_chain.sh <file>     # one job per line: <logname> <script.py> [args...]
# A job that fails does not stop the chain; its exit is only visible in its own log.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FILE="${1:?usage: run_chain.sh <file of jobs>}"
while IFS= read -r line || [[ -n "$line" ]]; do
  [[ -z "$line" || "$line" == \#* ]] && continue
  eval "set -- $line"
  out="$(bash "$HERE/run_gpu.sh" "$@")" || { echo "$(date -u +%FT%TZ) NOT STARTED: $line :: $out"; continue; }
  pid="$(sed -n 's/^pid \([0-9]*\).*/\1/p' <<<"$out")"
  echo "$(date -u +%FT%TZ) started $out :: $line"
  while kill -0 "$pid" 2>/dev/null; do sleep 20; done
  echo "$(date -u +%FT%TZ) ended pid $pid"
done < "$FILE"
echo "$(date -u +%FT%TZ) chain done"
