#!/bin/bash
# E2 후속: 2000점 초과 구성의 원인 분리 — base(1.6 규칙: Φ·joint 하한 끔)와 h3(1.7 출력 간격까지 켬)
S=${MO_SCRATCH:-.}/plan17
while [ ! -f $S/e2.done ]; do sleep 5; done
cd $S
for flag in base h3; do
  for m in mat024_coeff mat024_table; do
    for hd in 1.5 1.0; do nice -n 5 python $S/e2.py o23 $m $hd 2000 $flag; done
    nice -n 5 python $S/e2.py o24 $m 0.3 2000 $flag
  done
done > $S/e2b.jsonl 2> $S/e2b.err
echo done > $S/e2b.done
