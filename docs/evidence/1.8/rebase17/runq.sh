#!/bin/bash
# 사용: PYTHONPATH=<저장소>/src MO_REPO=<저장소> bash runq.sh jobs.txt out.jsonl  (2개 병렬, 코드 = main dc5ba33)
# 줄 머리 "r17"은 r17.py, "f1"은 ../f1/f1.py(1.8 설계 스크립트 그대로 — 1.7 최종 코드 위에서 다시 돌림). # 줄은 건너뜀.
D=$(cd "$(dirname "$0")" && pwd)
J=$1; OUT=$2
run() {
  set -- $1
  if [ "$1" = f1 ]; then MO_SCRATCH=$D/.. python3 $D/../f1/f1.py $2 $3; else shift; python3 $D/r17.py "$@"; fi
}
export -f run; export D
: > "$OUT"
grep -v '^#' "$J" | xargs -P 2 -I{} bash -c 'run "{}" >> '"$OUT"' 2>>'"$OUT"'.err'
