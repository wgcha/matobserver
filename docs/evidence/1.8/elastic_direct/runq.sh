#!/bin/bash
# 사용: runq.sh <queue_index 0|1>  — jobs.txt 줄을 번갈아 나눠 실행, 결과 b1_q<i>.jsonl
cd "$(dirname "$0")"
i=$1; k=0
: > b1_q$i.jsonl; : > b1_q$i.err
while read -r line; do
  if [ $((k % 2)) -eq $i ]; then
    python b1.py $line >> b1_q$i.jsonl 2>> b1_q$i.err || echo "FAIL $line" >> b1_q$i.err
  fi
  k=$((k+1))
done < jobs.txt
echo done > b1_q$i.done
