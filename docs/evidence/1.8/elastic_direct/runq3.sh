#!/bin/bash
cd "$(dirname "$0")"
while [ ! -f b1_r0.done ] || [ ! -f b1_r1.done ]; do sleep 10; done
: > b1_s0.jsonl
while read -r line; do python b1.py $line >> b1_s0.jsonl 2>> b1_s0.err; done < jobs3.txt
echo done > b1_s0.done
