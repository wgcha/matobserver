#!/bin/bash
# jobs2.txt 를 큐 q0/q1 이 끝난 뒤 두 줄씩 나눠 실행 — 결과 b1_r<i>.jsonl
cd "$(dirname "$0")"
i=$1; k=0
while [ ! -f b1_q$i.done ]; do sleep 10; done
: > b1_r$i.jsonl; : > b1_r$i.err
while read -r line; do
  if [ $((k % 2)) -eq $i ]; then
    python b1.py $line >> b1_r$i.jsonl 2>> b1_r$i.err || echo "FAIL $line" >> b1_r$i.err
  fi
  k=$((k+1))
done < jobs2.txt
echo done > b1_r$i.done
