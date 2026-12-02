#!/bin/bash
S=${MO_SCRATCH:-.}/plan17
cd $S
for n in 5000 2000; do
 for m in mat024_coeff mat024_table; do
  for hd in 1.5 1.0; do nice -n 5 python $S/e2.py o23 $m $hd $n; done
  for mu in 0.05 0.3 0.15; do nice -n 5 python $S/e2.py o24 $m $mu $n; done
 done
done > $S/e2.jsonl 2> $S/e2.err
echo done > $S/e2.done
