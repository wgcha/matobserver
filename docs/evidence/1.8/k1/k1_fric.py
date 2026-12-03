"""사용자 결정 K1(2026-12-03) 순서 확인 — O-27형(굽힘 + μ 식별 압축, μ 고정 압축 없음)에서 압축 E = 마찰 보정한 직접 E 고정, joint 없음.

G2 대리모델은 탄성 마찰이 없어(운동학 end_friction = false) μ 보정이 항등이다 — 설계 측정 `../f1/f1.py` 변형 `f1_off`(압축 E = 직접 E
fixed_value, plastic 1회, 끝난 뒤 E 갱신 없음, 70평가)가 그 경우다. 여기서는 `../elastic_direct/b1.py`의 「fric/」 패치(시험 곡선과
식별 해석 모두 탄성 F × (1 + (1−φ)·β_FE(μ, h/D)), β_FE = 독립 축대칭 FE 보간 `fe_friction.json`)로 탄성 구간이 μ에 걸리게 하고
보정 시점을 비교한다. 나머지는 f1.py와 같다(굽힘 케이스 E = 굽힘 직접 E, 압축 직접 E는 ν_k 0.5 진응력·로그변형률 대역 회귀,
elastic 단계 없음, §8.5 자동 0 끔, joint 끔). 마찰 보정 E(μ) = E_app/(1 + 0.7·ν·μ·D₀/h₀), ν = 카드 0.38.
  fc  : ① E(μ₀ = 0.1, testspec.compression.mu_initial) 고정 plastic 1회 → 기록 「fc0」(카드 E = E(μ₀))와 「fc0u」(같은 소성 결과에
        카드 E만 E(μ̂)로 바꿈 — 재실행 없음) → ② |E(μ̂)/E(μ₀) − 1| > 0.003이면 E(μ̂) 고정으로 다시(처음부터, 웜스타트 없음 —
        b1.py direct_fc2 절차, 평가 수 합) → 기록 「fc2」
  fcT : 참 μ로 보정한 E 고정(참고 상한)
  d4  : (2026-12-03 추가, 공정 비교) D4 경로 — 압축 E = E(μ₀) 시작(θ에 E, elastic 단계 건너뜀 — f1.py 변형 f1과 같음) → plastic
        (E = E(μ₀) 고정) → joint ±2%(engine.stages.joint.e_bound_rel 0.02, E(μ₀) 중심)
  d4w : 같은 D4 경로, joint E 범위 = testspec §8.9.11 (i) [E(μ_hi)·0.98, E(μ_lo)·1.02](μ 범위 testspec.compression.mu_bounds
        [0, 0.5]) — params.E lower·upper로 주고 e_bound_rel 0.5(교집합이 그 범위)
  fx<μ_in> : (2026-12-03 추가, 사용자 결정 「μ 입력 기본」) 기본 경로 — 압축 friction = fixed μ_in(μ 식별 없음, friction_check 없음),
        압축 E = E(μ_in)(입력 μ로 마찰 보정한 직접 E) 고정, joint 끔. μ_in ≠ μ_true는 μ 입력 오차 민감도
  환경 변수 MO_NOFRIC=1 → 탄성 마찰 패치를 끄고 G2 대리모델 그대로(운동학 end_friction = false라 마찰 보정 없음, E = E_app)
사용: PYTHONPATH=<저장소>/src MO_REPO=<저장소> MO_SCRATCH=<docs/evidence/1.8> k1_fric.py <model> <fc|fcT> <mu_true> [seeds]"""
import sys, json, math, time, tempfile, os
from pathlib import Path
from dataclasses import replace
ED = os.environ.get("MO_SCRATCH", ".") + "/elastic_direct"
sys.path.insert(0, os.environ.get("MO_REPO", ".") + "/tests/fixtures/optim")
sys.path.insert(0, ED)
import numpy as np
import cmp_g2 as G, mo_optim_doubles as D, mo_cmp_doubles as CD
from matobserver.engine import run_calibration
from matobserver.engine import run as RUN
from matobserver.engine import context as CTX
from matobserver.engine.context import preprocess
import matobserver.solvers.surrogate.compression as SC
import ed

model, variant, MU_TRUE = sys.argv[1], sys.argv[2], float(sys.argv[3])
SEEDS = [int(s) for s in sys.argv[4].split(",")] if len(sys.argv) > 4 else list(range(1, 14))
MU0, TOL, CB = 0.1, 0.003, 0.7

# ---- 탄성 마찰 패치(b1.py 「fric/」와 같음)
_FE = [r for r in json.load(open(Path(ED) / "fe_friction.json")) if abs(r["nu"] - 0.38) < 1e-9]
_HD = np.array(sorted({r["h_over_D"] for r in _FE}))
_MU = np.array([0.0, 0.05, 0.1, 0.2, 0.3])
def beta_fe(mu, hd):
    tab = np.array([[0.0] + [next(r for r in _FE if r["h_over_D"] == h)[f"mu{m}"] for m in (0.05, 0.1, 0.2, 0.3)] for h in _HD])
    b_h = np.array([np.interp(mu, _MU, row) for row in tab])
    return float(np.interp(1.0 / hd, 1.0 / _HD[::-1], b_h[::-1]))
_cu = SC.compress_uniform
def cu(uni, h0, A0, delta, mu, *, kind="cylinder", sticking_mu=0.5, ramp=0.002, barrel_coeff=0.25):
    r = _cu(uni, h0, A0, delta, mu, kind=kind, sticking_mu=sticking_mu, ramp=ramp, barrel_coeff=barrel_coeff)
    D0 = math.sqrt(4 * A0 / math.pi)
    b = beta_fe(max(float(mu), 0.0), h0 / D0)
    phi = r["eps_p"] / (r["eps_p"] + ramp)
    r["F"] = r["F"] * (1.0 + (1.0 - phi) * b)
    return r
NOFRIC = os.environ.get("MO_NOFRIC") == "1"
if not NOFRIC:
    SC.compress_uniform = cu
    CD.compress_uniform = cu

# ---- f1.py와 같은 몽키패치
STATE = {"E0": None, "E_flex": None, "bend_key": "t1", "skip_elastic": False}
_so = RUN.stages_of
def stages_of(space):
    st = _so(space)
    if STATE["skip_elastic"] and "elastic" in st and "plastic" in st:
        st = [s for s in st if s != "elastic"]
    return st
RUN.stages_of = stages_of
_agg = CTX.aggregate_hints
def agg(tests, cfg):
    h = _agg(tests, cfg)
    return {**h, "E0": float(STATE["E0"])} if STATE["E0"] is not None else h
CTX.aggregate_hints = agg
_prep = SC.SurrogateCompressionAdapter.prepare
def prepare(self, case, materials, workdir, mode=None, overrides=None):
    if STATE["E_flex"] is not None and case.test_key == STATE["bend_key"]:
        materials = {k: replace(m, elastic=replace(m.elastic, youngs_modulus=float(STATE["E_flex"]))) for k, m in materials.items()}
    return _prep(self, case, materials, workdir, mode=mode, overrides=overrides)
SC.SurrogateCompressionAdapter.prepare = prepare

def per_test_E(prep):
    out = {}
    for tc in prep.tests:
        Es = []
        for rc in tc.runs:
            at = next((a for a in rc.aligned.values() if a.ok), None)
            if tc.is_compression:
                e, s = ed.cmp_ss(at, rc.dims, 0.5, "true")
                r = ed.w_mask(e, s, ed.anchor_mask(at, e, s, "cmp"))
            else:
                dims = {**rc.dims, "span": rc.params_si.get("span", rc.dims.get("span"))}
                e, s = ed.bend_ss(at, dims)
                r = ed.w_plb(at, e, s, "bend", r=0.8)
            Es.append(r[0])
        out[tc.key] = float(np.mean(Es))
    return out

def with_E(spec, p):
    slots = []
    for s in spec.materials.slots:
        s = dict(s); s["params"] = {**dict(s.get("params") or {}), "E": p}; slots.append(s)
    return replace(spec, materials=replace(spec.materials, slots=tuple(slots)))

def one(seed):
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        c = dict(G.F["o27"]["compression"]); c["mu_true"] = MU_TRUE
        tb = G.bending_test("t1", root, noise=0.005, seed=seed)
        fr_req = {"mode": "fixed", "value": float(variant[2:])} if variant.startswith("fx") else {"mode": "identify"}
        tc_, info = G.cyl_test("t2", hd=c["h_over_D"], mu_true=c["mu_true"], strain_max=c["strain_max"], noise=0.005,
                               seed=seed, root=root, barrel=True, friction=fr_req, n=None)
        spec = D.make_spec([tb, tc_], [G.slot_input(model)], optimizer=("", {}), elastic_optimizer=("", {}),
                           solver=("surrogate_compression", {}), max_evaluations=200)
        svc = G._svc(root)
        prep = preprocess(spec, svc, with_meshes=False)
        Et = per_test_E(prep)
        E_true = G.MAT["E"]
        nu, hd = float(G.MAT["nu"]), float(c["h_over_D"])
        Ec = (lambda mu: Et["t2"]) if NOFRIC else (lambda mu: Et["t2"] / (1.0 + CB * nu * mu / hd))
        svc2 = replace(svc, config=svc.config.with_overrides({"engine.stages.joint.enabled": False,
                                                              "engine.multi_test.zero_uncalibrated_compression_elastic": False}))
        truth = D.make_spec([tb, tc_], [{"slot": "body", "role": "identify", "material_model": "mat024_coeff", "reference": G._ref()}],
                            solver=("surrogate_compression", {}))
        K, e0, nn = G.MAT["swift"]
        jt = G.j_true(truth, svc2, {"body.E": E_true, "body.K": K, "body.eps0": e0, "body.n": nn, "_test.t2.mu": c["mu_true"]})

        def run(E_c, eparam=None, svc_=None):
            STATE.update(E_flex=Et["t1"], E0=E_c, skip_elastic=eparam is not None)
            try:
                res = run_calibration(with_E(spec, eparam or {"fixed_value": E_c}), svc_ or svc2)
            finally:
                STATE.update(E_flex=None, E0=None, skip_elastic=False)
            E_card = float(res["slots"][0]["card_blocks"]["elastic"]["youngs_modulus"])
            s = res["slots"][0]
            mu_hat = float({t["test_key"]: t for t in res["metadata"]["tests"]}["t2"]["friction"]["value"])
            return {"E": E_card / E_true - 1, "joint": res["metadata"]["termination"]["final_stage"] == "joint", "tab": G.table_err(s, G.MAT["swift"]), "Jr": res["metadata"]["residuals"]["J"] / jt,
                    "dmu": abs(mu_hat - c["mu_true"]), "mu_hat": mu_hat, "evals": res["metadata"]["termination"]["evaluations"]}

        out = {"seed": seed, "Eapp": Et["t2"] / E_true - 1, "Eflex": Et["t1"] / E_true - 1}
        if variant == "fcT":
            out["fcT"] = run(Ec(c["mu_true"]))
        elif variant.startswith("fx"):
            out[variant] = run(Ec(float(variant[2:])))
        elif variant in ("d4", "d4w"):
            E0_ = Ec(MU0)
            if variant == "d4":
                sv = replace(svc, config=svc.config.with_overrides({"engine.stages.joint.e_bound_rel": 0.02,
                                                                   "engine.multi_test.zero_uncalibrated_compression_elastic": False}))
                out[variant] = run(E0_, {"initial": E0_}, sv)
            else:
                mlo, mhi = 0.0, 0.5
                sv = replace(svc, config=svc.config.with_overrides({"engine.stages.joint.e_bound_rel": 0.5,
                                                                   "engine.multi_test.zero_uncalibrated_compression_elastic": False}))
                out[variant] = run(E0_, {"initial": E0_, "lower": Ec(mhi) * 0.98, "upper": Ec(mlo) * 1.02}, sv)
        else:
            r0 = run(Ec(MU0))
            out["fc0"] = r0
            E1 = Ec(r0["mu_hat"])
            out["fc0u"] = {**r0, "E": E1 / E_true - 1, "Jr": None}
            rel = E1 / Ec(MU0) - 1
            out["rel"] = rel
            if abs(rel) > TOL:
                r2 = run(E1)
                out["fc2"] = {**r2, "evals": r0["evals"] + r2["evals"], "rerun": True}
            else:
                out["fc2"] = {**r0, "rerun": False}
        return out

rows = [one(s) for s in SEEDS]
mm = lambda a: [round(float(np.median(np.abs(a)) * 100), 2), round(float(np.max(np.abs(a)) * 100), 2)]
summ = {"model": model, "variant": variant, "mu_true": MU_TRUE, "elastic_friction": not NOFRIC, "mu0": MU0, "tol": TOL,
        "Eapp": mm([r["Eapp"] for r in rows]), "Eflex": mm([r["Eflex"] for r in rows])}
for k in ([variant] if (variant in ("fcT", "d4", "d4w") or variant.startswith("fx")) else ["fc0", "fc0u", "fc2"]):
    rr = [r[k] for r in rows]
    summ[k] = {"Ecomp": mm([x["E"] for x in rr]), "Ecomp_signed_med": round(float(np.median([x["E"] for x in rr])) * 100, 2),
               "tab": mm([x["tab"] for x in rr]),
               "Jr_max": (round(max(x["Jr"] for x in rr), 3) if rr[0]["Jr"] is not None else None),
               "dmu": [round(float(np.median([x["dmu"] for x in rr])), 4), round(max(x["dmu"] for x in rr), 4)],
               "evals_med": float(np.median([x["evals"] for x in rr])), "joint_final": sum(bool(x.get("joint")) for x in rr)}
if not (variant in ("fcT", "d4", "d4w") or variant.startswith("fx")):
    summ["rel_med_max"] = [round(float(np.median(np.abs([r["rel"] for r in rows]))) * 100, 2), round(float(np.max(np.abs([r["rel"] for r in rows]))) * 100, 2)]
    summ["reruns"] = sum(r["fc2"]["rerun"] for r in rows)
print(json.dumps(summ), flush=True)
print(json.dumps({"model": model, "variant": variant, "mu_true": MU_TRUE, "elastic_friction": not NOFRIC, "seeds": rows}), file=sys.stderr, flush=True)
