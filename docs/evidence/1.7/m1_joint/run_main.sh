#!/bin/bash
# main 체크아웃(lsq 1.1.0 병합본) src·픽스처로: O-28 2구간·선택 목적 결합, 모드 A G2 영향
S=${MO_SCRATCH:-.}/plan17
export PYTHONPATH=${MO_REPO:-.}/src
export FX=${MO_REPO:-.}/tests/fixtures/optim
for c in "base base" "seq base" "seq sq" "base sq"; do timeout 900 python $S/o28c/o28run.py $c o28; done > $S/o28_main.jsonl 2> $S/o28_main.err
for w in bend_table bend_coeff o23_table; do python $S/m1obj.py base $w; python $S/m1obj.py sq $w; done > $S/main_g2.jsonl 2> $S/main_g2.err
echo done > $S/run_main.done
