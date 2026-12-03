"""o53.jsonl 요약표: 구성·변형마다 E 오차·테이블 노드 오차(유효 범위) 중앙/최대 %, J/J(참값) 최대, 평가 수 중앙(joint 평가 수 중앙).

사용: python o53_summ.py [o53.jsonl]  (기본: $MO_SCRATCH/o53.jsonl, MO_SCRATCH 기본 `.`)
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np


def main() -> None:
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.environ.get("MO_SCRATCH", "."), "o53.jsonl")
    print(f"{'config':5s} {'variant':14s} {'E med/max %':>13s} {'table med/max %':>16s} {'J/J* max':>9s} {'evals':>6s} {'joint':>6s}")
    for line in open(path, encoding="utf-8"):
        d = json.loads(line)
        rows = d["rows"]
        E = np.abs([r["E"] for r in rows]) * 100
        tab = np.array([r["tab"] for r in rows]) * 100
        ratio = max(r["ratio"] for r in rows)
        ev = np.median([r["ev"] for r in rows])
        jev = [r["joint_ev"] for r in rows if r.get("joint_ev") is not None]
        print(f"{d['config']:5s} {d['variant']:14s} {np.median(E):6.2f}/{E.max():5.2f} {np.median(tab):8.2f}/{tab.max():6.2f} "
              f"{ratio:9.3f} {ev:6.0f} {(np.median(jev) if jev else 0):6.0f}")


if __name__ == "__main__":
    main()
