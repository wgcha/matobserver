"""O-49 사전 판정 측정(13시드) — 1.8 기본 설정(direct, joint 끔). 결과 JSON lines(한 줄 = 항목 1개, 시드별 행).

N-C 구현(브랜치 impl-1.8-nc)에서 돌린 기록 사본. 경로는 환경 변수로: MO_REPO = 저장소 루트(기본 `.`, 픽스처
tests/fixtures/optim 과 src 를 sys.path 에 넣는다), MO_SCRATCH = 출력 폴더(기본 `.`).
사용: python o49_measure.py [출력 파일(기본 $MO_SCRATCH/o49_direct.jsonl)] [항목(쉼표: bend,o22,o23,o24,o27,o27f,lttb)] [설정 JSON]
행 키: E = 카드 E 상대 오차(O-27·O-27f는 주 카드 = 굽힘), Ek = 종류별 카드 E 오차, tab = 테이블 노드 최대 오차(유효 범위),
ratio = J/J(참값), ev = 평가 수, dmu = |Δμ|, dec = friction_check 판정. 요약: o49_summ.py.
"""
import json, os, sys, time

REPO = os.environ.get("MO_REPO", ".")
sys.path.insert(0, os.path.join(REPO, "tests", "fixtures", "optim"))
sys.path.insert(0, os.path.join(REPO, "src"))

import numpy as np
import cmp_g2 as G, g2_seeds as GB, cmp_g2_lttb as L

out = open(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else
           os.path.join(os.environ.get("MO_SCRATCH", "."), "o49_direct.jsonl"), "a")
only = set(sys.argv[2].split(",")) if len(sys.argv) > 2 else None
CFG = json.loads(sys.argv[3]) if len(sys.argv) > 3 else None
SEEDS = G.SEEDS

def ev(res): return res["metadata"]["termination"]["evaluations"]
def kinds(res):
    s = res["slots"][0]
    return {c["kind"]: c["card_blocks"]["elastic"]["youngs_modulus"] for c in s.get("cards", []) if c.get("kind")}

def emit(item, rows):
    out.write(json.dumps({"item": item, "rows": rows}) + "\n"); out.flush()
    print(item, flush=True)

def want(k): return only is None or k in only

def kw(cfg): return {"cfg": cfg} if cfg else {}

if want("bend"):
    for m in ("mat001", "mat024_coeff", "mat024_table"):
        rows = []
        for s in SEEDS:
            r = GB.run_one(m, 0.005, s, **kw(CFG))
            rows.append({"seed": s, "E": r["E_err"], "tab": r.get("tab_err"), "ratio": (r["J"] / r["J_true"]) if "J" in r else None,
                         "ev": ev(r["res"])})
        emit(f"bend:{m}", rows)
if want("o22"):
    for n in (G.RAW_POINTS, 2000):
        emit(f"o22:n{n}", [{"seed": s, "E": G.run_o22(0.005, s, n=n, **kw(CFG))["E_err"]} for s in SEEDS])
if want("o23"):
    for hd in G.F["o23"]["h_over_D"]:
        for m in ("mat024_coeff", "mat024_table"):
            for n in (G.RAW_POINTS, 2000):
                rows = []
                for s in SEEDS:
                    r = G.run_cyl(m, 0.005, s, hd=hd, mu_true=G.F["o23"]["mu"], mu_mode="fixed", barrel=False, n=n, **kw(CFG))
                    rows.append({"seed": s, "E": r["E_err"], "tab": r["tab_err"], "ratio": r["J"] / r["J_true"], "ev": ev(r["res"])})
                emit(f"o23:{hd}:{m}:n{n}", rows)
if want("o24"):
    for mu in G.F["o24"]["mu_true"]:
        for m in ("mat024_coeff", "mat024_table"):
            for n in (G.RAW_POINTS, 2000):
                rows = []
                for s in SEEDS:
                    r = G.run_cyl(m, 0.005, s, hd=G.F["o24"]["h_over_D"], mu_true=mu, mu_mode="identify", barrel=True, n=n, **kw(CFG))
                    rows.append({"seed": s, "E": r["E_err"], "tab": r["tab_err"], "ratio": r["J"] / r["J_true"], "dmu": r["mu_err"],
                                 "dec": r["decision"], "ev": ev(r["res"])})
                emit(f"o24:{mu}:{m}:n{n}", rows)
if want("o27"):
    for m in ("mat024_coeff", "mat024_table"):
        for n in (G.RAW_POINTS, 2000):
            rows = []
            for s in SEEDS:
                r = G.run_o27(m, 0.005, s, n=n, **kw(CFG))
                ek = {k: v / G.MAT["E"] - 1 for k, v in kinds(r["res"]).items()}
                rows.append({"seed": s, "E": r["E_err"], "Ek": ek, "tab": r["tab_err"], "ratio": r["J"] / r["J_true"],
                             "dmu": r["mu_err"], "ev": ev(r["res"])})
            emit(f"o27:{m}:n{n}", rows)
if want("o27f"):
    for m in ("mat024_coeff", "mat024_table"):
        rows = []
        for s in SEEDS:
            r = G.run_o27(m, 0.005, s, friction={"mode": "fixed", "value": 0.15}, **kw(CFG))
            ek = {k: v / G.MAT["E"] - 1 for k, v in kinds(r["res"]).items()}
            rows.append({"seed": s, "E": r["E_err"], "Ek": ek, "tab": r["tab_err"], "ratio": r["J"] / r["J_true"], "ev": ev(r["res"])})
        emit(f"o27f:{m}", rows)
if want("lttb"):
    for mat, strain, path in (("metal", 0.4, "raw"), ("polymer", 0.4, "lttb")):
        rows = []
        for s in SEEDS:
            r = L.run_ident(mat, strain, 0.005, s, path, **kw(CFG))
            rows.append({"seed": s, "E": r["E_err"], "tab": r["tab_err"], "ratio": r["J"] / r["J_true"]})
        emit(f"ident:{mat}:{path}", rows)
