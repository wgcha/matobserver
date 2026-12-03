"""N-C 독립 재측정(Verifier, 2026-12-04) — O-24 μ 0.15·O-27 K1·O-23 h0/D0 1.0·1.5, 1.8 기본 설정(direct), 잡음 0.5%, 13시드, 5000점.

기록 사본(원래 Verifier 작업 폴더의 스크립트 — 경로 인자를 환경 변수로 바꿈). MO_REPO = 저장소 루트(기본 `.`).
사용: python g2_verify_measure.py <out.jsonl> <job>...
job: o24:<model>:<mu>  |  o27:<model>  |  o23:<model>:<hd>[:<seed,seed>]. 요약: g2_verify_summ.py.
"""
import json
import os
import sys
import time
from pathlib import Path

wt = Path(os.environ.get("MO_REPO", "."))
sys.path.insert(0, str(wt / "src"))
sys.path.insert(0, str(wt / "tests" / "fixtures" / "optim"))
import cmp_g2 as G  # noqa: E402

out = Path(sys.argv[1])
DIRECT = {"engine.elastic_method": "direct"}


def emit(rec):
    with out.open("a") as f:
        f.write(json.dumps(rec) + "\n")


def card_errs(res):
    s = res["slots"][0]
    E_true = G.MAT["E"]
    cards = {c["kind"]: c["card_blocks"]["elastic"]["youngs_modulus"] / E_true - 1 for c in s.get("cards", [])}
    return s["card_blocks"]["elastic"]["youngs_modulus"] / E_true - 1, cards


for job in sys.argv[2:]:
    parts = job.split(":")
    kind = parts[0]
    seeds = list(G.SEEDS)
    if kind == "o23" and len(parts) > 3:
        seeds = [int(x) for x in parts[3].split(",")]
    for s in seeds:
        t0 = time.time()
        if kind == "o24":
            model, mu = parts[1], float(parts[2])
            r = G.run_cyl(model, 0.005, s, hd=G.F["o24"]["h_over_D"], mu_true=mu, mu_mode="identify", barrel=True,
                          n=G.RAW_POINTS, cfg=DIRECT)
        elif kind == "o27":
            model = parts[1]
            r = G.run_o27(model, 0.005, s, n=G.RAW_POINTS, cfg=DIRECT)
        elif kind == "o23":
            model, hd = parts[1], float(parts[2])
            r = G.run_cyl(model, 0.005, s, hd=hd, mu_true=G.F["o23"]["mu"], mu_mode="fixed", barrel=False,
                          n=G.RAW_POINTS, cfg=DIRECT)
        else:
            raise SystemExit(job)
        res = r["res"]
        e_main, e_cards = card_errs(res)
        el = res["metadata"]["elastic"]
        comp = el["moduli"].get("compressive") or {}
        rec = {"job": job, "seed": s, "E_err": e_main, "E_cards": e_cards, "tab": r["tab_err"],
               "J": r.get("J"), "J_true": r.get("J_true"), "mu_err": r.get("mu_err"), "decision": r.get("decision"),
               "evals": res["metadata"]["termination"]["evaluations"], "method": el["method"],
               "used_source": {k: v["used_source"] for k, v in el["moduli"].items()},
               "joint_reason": {k: (v.get("joint") or {}).get("reason") for k, v in el["moduli"].items()},
               "fu_status": ((comp.get("direct") or {}).get("friction_update") or {}).get("status"),
               "per_stage": sorted(res["metadata"]["termination"]["per_stage"]),
               "codes": sorted({w["code"] for w in res["metadata"]["warnings"]}), "sec": round(time.time() - t0, 1)}
        emit(rec)
