#!/bin/bash
# 사용: PYTHONPATH=<저장소>/src MO_REPO=<저장소> bash runq.sh jobs.txt out.jsonl  (2개 병렬, 코드 = main dc5ba33 — 이후 docs만 바뀜)
# 줄 = k1_fric.py 인자(model variant mu_true). 요약은 out.jsonl, 시드별은 out.jsonl.seeds
D=$(cd "$(dirname "$0")" && pwd)
J=$1; OUT=$2
export D OUT MO_SCRATCH=$D/..
: > "$OUT"; : > "$OUT.seeds"
grep -v '^#' "$J" | xargs -P 2 -I{} bash -c 'python3 $D/k1_fric.py {} >> "$OUT" 2>> "$OUT.seeds"'
