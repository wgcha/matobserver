#!/bin/bash
# 사용: PYTHONPATH=<저장소>/src MO_REPO=<저장소> bash runq_fx.sh jobs_fx.txt out.jsonl  (2개 병렬). 줄 = NOFRIC=0|1 model variant mu_true
D=$(cd "$(dirname "$0")" && pwd)
J=$1; OUT=$2
export D OUT MO_SCRATCH=$D/..
: > "$OUT"; : > "$OUT.seeds"
grep -v '^#' "$J" | xargs -P 2 -I{} bash -c 'set -- {}; MO_NOFRIC=${1#NOFRIC=} python3 $D/k1_fric.py $2 $3 $4 >> "$OUT" 2>> "$OUT.seeds"'
