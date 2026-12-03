"""g2_verify.jsonl 요약(작업별 |E|·테이블 중앙/최대 %, J/J(참값) 최대, |Δμ|, 평가 수, O-27 카드별 E). 사용: python g2_verify_summ.py g2_verify.jsonl"""
import json
import sys
from collections import defaultdict

import numpy as np

rows = defaultdict(list)
for line in open(sys.argv[1]):
    r = json.loads(line)
    rows[r["job"].split(":")[0] + ":" + ":".join(r["job"].split(":")[1:3])].append(r)
for job, rs in rows.items():
    E = np.abs([r["E_err"] for r in rs]) * 100
    tab = np.array([r["tab"] for r in rs]) * 100
    ratio = np.array([r["J"] / r["J_true"] for r in rs if r.get("J_true")])
    dmu = np.array([r["mu_err"] for r in rs if r.get("mu_err") is not None])
    ev = [r["evals"] for r in rs]
    line = f"{job:28s} n={len(rs):2d} |E| {np.median(E):.3f}/{E.max():.3f}% (maxseed {rs[int(np.argmax(E))]['seed']}) tab {np.median(tab):.2f}/{tab.max():.2f}%"
    if len(ratio):
        line += f" J/Jt max {ratio.max():.3f}"
    if len(dmu):
        line += f" dmu {np.median(dmu):.4f}/{dmu.max():.4f}"
    line += f" ev med {int(np.median(ev))}"
    if job.startswith("o27"):
        Ef = np.abs([r["E_cards"]["flexural"] for r in rs]) * 100
        Ec = np.abs([r["E_cards"]["compressive"] for r in rs]) * 100
        line += f" | flex {np.median(Ef):.3f}/{Ef.max():.3f}% comp {np.median(Ec):.3f}/{Ec.max():.3f}%"
        line += f" fu={sorted({r['fu_status'] for r in rs})} stages={sorted({tuple(r['per_stage']) for r in rs})}"
        line += f" dec={sorted({r['decision'] for r in rs})}"
    if job.startswith("o24"):
        line += f" joint={sorted({json.dumps(r['joint_reason']) for r in rs})} used={sorted({json.dumps(r['used_source']) for r in rs})}"
        line += f" dec={sorted({r['decision'] for r in rs})}"
    line += f" method={sorted({r['method'] for r in rs})}"
    print(line)
