"""E2: O-23·O-24 E 기준(중앙 ≤0.75%·최대 ≤1.5%) 전 구성 측정. 코드 = 메인 체크아웃 integ/review-fixes(lsq 1.1.0) +
1.7 규칙 몽키패치: 선택 목적 Φ(m1obj.py 'sq'와 같음) + joint 예산 하한 max(ceil(0.2·N), 3·(d_j+1))(jf.py와 같이 설정 키로 동치 재현).
선택: H3 출력 간격(region, n_e 12, h3.py와 같음) — 4번째 인자 'h3'.
사용: e2.py <o23|o24> <mat024_coeff|mat024_table> <hd|mu> <n> [h3]"""
import sys, json, math, time
sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim")
import numpy as np
import cmp_g2 as G
from matobserver.engine import run as RUN
from matobserver.engine import alignment as AL

case, model, par, n = sys.argv[1], sys.argv[2], float(sys.argv[3]), int(sys.argv[4])
FLAGS = set(sys.argv[5:])
h3 = "h3" in FLAGS
base = "base" in FLAGS  # 1.6 규칙(Φ 끔·joint 하한 끔) 대조
KEY = "engine.stages.joint.max_evaluations"
N = 160


def sq(rec):
    return float(np.dot(rec.residual, rec.residual)) + rec.J_reg


def better(a, b):
    if b is None:
        return True
    return (not a.valid, sq(a)) < (not b.valid, sq(b))


if not base:
    RUN._better = better
_joint = RUN._joint_stage
FLIP = [0]


def joint(prep, ev, services, spec, theta, plastic, *a, **k):
    jr = _joint(prep, ev, services, spec, theta, plastic, *a, **k)
    old = jr.accepted
    jr.accepted = bool(jr.best is not None and jr.best.valid and plastic.best is not None and sq(jr.best) <= sq(plastic.best))
    FLIP[0] += int(old != jr.accepted)
    return jr


if not base:
    RUN._joint_stage = joint

if h3:
    _orig = AL.AlignedTest.grid_dx_min.fget

    def dxmin(self):
        old = _orig(self)
        if self.n_plastic <= 0 or len(self.grid) < 2:
            return old
        g2 = self.grid[self.region == "plastic"]
        d2 = float(np.min(np.diff(np.concatenate([[self.x_e], g2]))))
        return min(d2, 4.0 * (self.x_e - self.X_l) / 12.0)

    AL.AlignedTest.grid_dx_min = property(dxmin)

# joint d_j: table = E + σy + Δσ 8 = 10, coeff = E,K,ε0,n = 4; O-24는 μ +1
d_j = (10 if model == "mat024_table" else 4) + (1 if case == "o24" else 0)
floor = 3 * (d_j + 1)
dflt = int(math.ceil(0.2 * N))
cfg = {KEY: floor} if (floor > dflt and not base) else None

t0 = time.time()
rows = []
for s in G.SEEDS:
    if case == "o23":
        r = G.run_cyl(model, 0.005, s, hd=par, mu_true=G.F["o23"]["mu"], mu_mode="fixed", barrel=False, n=n, cfg=cfg)
    else:
        r = G.run_cyl(model, 0.005, s, hd=G.F["o24"]["h_over_D"], mu_true=par, mu_mode="identify", barrel=True, n=n, cfg=cfg)
    rows.append(r)
E = np.abs([r["E_err"] for r in rows])
tab = np.array([r["tab_err"] for r in rows])
ratio = np.array([r["J"] / r["J_true"] for r in rows])
out = {"case": case, "model": model, "par": par, "n": n, "h3": h3, "base": base, "joint_cap": cfg[KEY] if cfg else dflt,
       "E_med": round(float(np.median(E)), 5), "E_max": round(float(E.max()), 5), "E_worst_seed": int(G.SEEDS[int(np.argmax(E))]),
       "E_seeds": [round(float(v), 5) for v in [r["E_err"] for r in rows]],
       "tab_med": round(float(np.median(tab)), 5), "tab_max": round(float(tab.max()), 5), "Jr_max": round(float(ratio.max()), 4),
       "flip": FLIP[0], "final_joint": [r["res"]["metadata"]["termination"]["final_stage"] for r in rows].count("joint")}
if case == "o24":
    mu = np.array([r["mu_err"] for r in rows])
    out.update(dmu_med=round(float(np.median(mu)), 5), dmu_max=round(float(mu.max()), 5),
               ident=[r["decision"] for r in rows].count("identify"))
out["t"] = round(time.time() - t0, 1)
print(json.dumps(out), flush=True)
