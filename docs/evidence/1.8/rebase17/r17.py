"""1.8 측정의 1.7 최종 구현 위 재측정(2026-12-03, 계약 1.8 재기준 작업). `elastic_direct/b1.py` 사본 + 아래 차이만:
  - 코드 = main `dc5ba33`(1.7 구현 0.7.0: 출력 간격 `region`·n_e 20, 선택 목적 Φ, joint 예산 하한, §5.2 직선성 가드·§5.4 R 보정
    최종 구현, lsq 1.1.0 종료 시점 degraded) — 저장소 무수정, 몽키패치만(b1과 같은 stages_of·aggregate_hints 패치).
  - `lt/` 구성에서 `h17`(1.7 H1·H2 후보 규칙 패치)을 설치하지 않는다 — 최종 규칙이 코드에 있다.
  - 변형 추가 `direct_nu05_j2`: 1.8 규칙(대리모델 운동학 ν_k = 0.5)의 직접 E를 시작값으로 elastic 단계 건너뜀 + joint ±2%
    (testspec §8.9.11 (i) — 대리모델 `end_friction = false`라 E_d·[0.98, 1.02]). b1의 `direct_j2`는 카드 ν(0.38) 시작값이었다.
  - `direct`·`direct_j2`는 b1 그대로(카드 ν), `direct_nu05`는 ν_k 0.5·joint 끔(1.8 기본 μ 고정 구성).
사용: r17.py <config> <model> <n|-> <variant> [seeds]  → stdout JSON 한 줄"""
import sys, json, math, time, tempfile
from pathlib import Path

sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim")
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "elastic_direct"))
import numpy as np

cfgname, model, n_arg, variant = sys.argv[1:5]
FRIC = cfgname.startswith("fric/")
if FRIC:
    cfgname = cfgname[len("fric/"):]
SEEDS = [int(s) for s in sys.argv[5].split(",")] if len(sys.argv) > 5 else list(range(1, 14))
# (r17) lt/ 구성도 h17을 설치하지 않는다 — 1.7 최종 규칙이 코드에 있다.

import cmp_g2 as G, g2_seeds as GS, mo_optim_doubles as D, mo_cmp_doubles as CD, cmp_g2_lttb as LT
from matobserver.core.config import Config
from matobserver.engine import run_calibration
from matobserver.engine import run as RUN
from matobserver.engine import context as CTX
from matobserver.engine.context import preprocess
import ed

if FRIC:
    # 탄성 마찰 편향을 넣은 대리모델(진실 모델 = 시험 곡선과 식별 해석 모두): F_el × (1 + (1−φ)·β(μ, h/D)),
    # β = 독립 축대칭 FE(fe_friction.json, ν 0.38, Coulomb μ) 보간. 소성 쪽 Siebel 항은 그대로.
    import matobserver.solvers.surrogate.compression as SC
    _FE = [r for r in json.load(open(Path(__file__).resolve().parent.parent / "elastic_direct" / "fe_friction.json")) if abs(r["nu"] - 0.38) < 1e-9]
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

    SC.compress_uniform = cu
    CD.compress_uniform = cu

N = None if n_arg == "-" else int(n_arg)
BEND_RULE = "band" if variant.endswith("_bband") else "plb"
if variant.endswith("_bband"):
    variant = variant[: -len("_bband")]
prep_cfg = [None]
STATE = {"skip_elastic": False, "E0": None}
_stages_of = RUN.stages_of


def stages_of(space):
    st = _stages_of(space)
    if STATE["skip_elastic"] and "elastic" in st and "plastic" in st:
        st = [s for s in st if s != "elastic"]
    return st


RUN.stages_of = stages_of
_agg = CTX.aggregate_hints


def agg(tests, cfg):
    h = _agg(tests, cfg)
    if STATE["E0"] is not None:
        h = {**h, "E0": float(STATE["E0"])}
    return h


CTX.aggregate_hints = agg


# ------------------------------------------------------------------ 직접 E
def direct_E(prep, nu_override=None):
    per_test = []
    for tc in prep.tests:
        Es, ses = [], []
        nu = float(prep.slots[0].reference.elastic.poisson_ratio) if nu_override is None else nu_override
        for rc in tc.runs:
            at = next((a for a in rc.aligned.values() if a.ok), None)
            if at is None:
                continue
            if tc.is_compression:
                e, s = ed.cmp_ss(at, rc.dims, nu, "true")
                r = ed.w_mask(e, s, ed.anchor_mask(at, e, s, "cmp"))
            else:
                dims = {**rc.dims, "span": rc.params_si.get("span", rc.dims.get("span"))}
                if BEND_RULE == "band":  # 압축과 같은 max_slope 대역(굽힘 곡선에 따로 적용, x₀도 그 맞춤)
                    from matobserver.engine import alignment as AL
                    nm = AL.normalize(rc.data.x, rc.data.y, prep_cfg[0], compliance_m_per_n=rc.data.compliance_m_per_n, is_test=True)
                    fit = AL.max_slope_fit(nm.x, nm.y, float(np.max(nm.y)), prep_cfg[0])
                    x0 = -fit.b / fit.k
                    mm_ = (nm.x >= fit.x_fit_lo) & (nm.x <= fit.x_fit_hi)
                    mm_ &= nm.y >= 0.1 * float(np.max(nm.y[mm_]))
                    b_, h_, L_ = dims["width"], dims["thickness"], dims["span"]
                    r = ed._reg(6 * h_ * (nm.x[mm_] - x0) / L_**2, 3 * nm.y[mm_] * L_ / (2 * b_ * h_**2))
                else:
                    e, s = ed.bend_ss(at, dims)
                    r = ed.w_plb(at, e, s, "bend", r=0.8)
            if r is None or not math.isfinite(r[0]):
                continue
            Es.append(r[0]); ses.append(r[2])
        if not Es:
            continue
        calibrated = bool(tc.compliance_info.get("applied")) or tc.compliance_info.get("reason") in (
            "deflectometer", "compressometer", "extensometer")
        per_test.append({"key": tc.key, "E": float(np.mean(Es)), "se": float(np.sqrt(np.mean(np.square(ses))) / math.sqrt(len(Es))),
                         "calibrated": calibrated, "comp": tc.is_compression})
    use = [t for t in per_test if t["calibrated"]] or per_test
    w = np.array([1.0 / t["se"] ** 2 for t in use])
    E = float(np.sum(w * np.array([t["E"] for t in use])) / np.sum(w))
    return E, per_test


# ------------------------------------------------------------------ 구성
def build(seed, root):
    """반환 (spec, svc, truth dict, E_true, swift_true, info)."""
    if cfgname.startswith("O-23") or cfgname.startswith("O-24") or cfgname.startswith("grad"):
        if cfgname.startswith("O-23"):
            hd = float(cfgname.split("/")[1]); mu = 0.1; fr = {"mode": "fixed", "value": mu}; barrel = False
        elif cfgname.startswith("grad"):
            hd = 1.0; mu = 0.1; fr = {"mode": "fixed", "value": mu}; barrel = False
        else:
            hd = 1.0; mu = float(cfgname.split("/")[1]); fr = {"mode": "identify"}; barrel = True
        sw = (90e6, 0.001, 0.15) if cfgname.startswith("grad") else tuple(G.MAT["swift"])
        t, info = G.cyl_test("t1", hd=hd, mu_true=mu, strain_max=0.4, noise=0.005, seed=seed, root=root, barrel=barrel,
                             friction=fr, n=N, swift_p=sw)
        slot = G.slot_input(model)
        spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}),
                           solver=("surrogate_compression", {}), max_evaluations=160)
        th = {"_test.t1.mu": mu} if fr["mode"] != "fixed" else {}
        return spec, G._svc(root), th, G.MAT["E"], sw, {"mu_true": mu if fr["mode"] != "fixed" else None,
                                                        "solver": "surrogate_compression", "tests": [t]}
    if cfgname.startswith("lt/"):
        _, mat, sm, path = cfgname.split("/")
        m = LT.MATERIALS[mat]
        c = LT.make_curve(mat, float(sm), 0.005, seed, path)
        run = CD.cmp_run("t1r", c["x"], c["F"], dims={"height": c["h0"], "diameter": LT.D0})
        man = CD.cmp_manifest(model="axisym", compliance=None, barrel=False)
        t = CD.cmp_test("t1", [run], man, {"kind": "cylinder"}, store_dir=root, friction={"mode": "fixed", "value": LT.MU})
        ref = D.reference(nu=m["nu"], rho=m["rho"])
        slot = {"slot": "body", "role": "identify", "material_model": model, "reference": ref}
        if model == "mat024_table":
            slot["options"] = dict(G.TABLE_OPTS)
        spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}),
                           solver=("surrogate_compression", {}), max_evaluations=160)
        return spec, G._svc(root), {}, m["E"], tuple(m["swift"]), {"mu_true": None, "solver": "surrogate_compression",
                                                                     "tests": [t], "ref": ref}
    if cfgname == "O-27":
        c = G.F["o27"]["compression"]
        tb = G.bending_test("t1", root, noise=0.005, seed=seed)
        tc_, info = G.cyl_test("t2", hd=c["h_over_D"], mu_true=c["mu_true"], strain_max=c["strain_max"], noise=0.005,
                               seed=seed, root=root, barrel=True, friction={"mode": "identify"}, n=N)
        spec = D.make_spec([tb, tc_], [G.slot_input(model)], optimizer=("", {}), elastic_optimizer=("", {}),
                           solver=("surrogate_compression", {}), max_evaluations=200)
        return spec, G._svc(root), {"_test.t2.mu": c["mu_true"]}, G.MAT["E"], tuple(G.MAT["swift"]), {
            "mu_true": c["mu_true"], "solver": "surrogate_compression", "tests": [tb, tc_]}
    if cfgname in ("O-5", "O-4"):
        x, F, _ = GS.curve(0.005, seed, plastic=model != "mat001")
        t = D.make_test("t1", [D.make_run("r", x, F, width=GS.W, thickness=GS.H, span=GS.L)], D.make_manifest(),
                        {"kind": "box", "dimensions": {"total_length": GS.TL}}, store_dir=root)
        slot = {"slot": "body", "role": "identify", "material_model": model, "reference": D.reference()}
        spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}))
        return spec, D.FakeServices(root, D.make_registry(), Config({})), {}, GS.VE, GS.VSW, {
            "mu_true": None, "solver": "surrogate_beam", "tests": [t]}
    if cfgname == "O-22":
        cc = G.F["o22"]
        t, _ = G.cyl_test("t1", hd=cc["h_over_D"], mu_true=cc["mu"], strain_max=cc["strain_max"], noise=0.005, seed=seed,
                          root=root, barrel=False, friction={"mode": "fixed", "value": cc["mu"]}, swift_p=None, n=N)
        slot = {"slot": "body", "role": "identify", "material_model": "mat001", "reference": G._ref()}
        spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}), solver=("surrogate_compression", {}))
        return spec, G._svc(root), {}, G.MAT["E"], None, {"mu_true": None, "solver": "surrogate_compression", "tests": [t]}
    raise SystemExit(cfgname)


def with_slot_params(spec, params):
    from dataclasses import replace
    slots = []
    for s in spec.materials.slots:
        s = dict(s)
        s["params"] = {**dict(s.get("params") or {}), **params}
        slots.append(s)
    return replace(spec, materials=replace(spec.materials, slots=tuple(slots)))


def svc_with(svc, overrides):
    if not overrides:
        return svc
    from dataclasses import replace
    return replace(svc, config=svc.config.with_overrides(overrides))


def one(seed):
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        spec, svc, th_extra, E_true, sw, info = build(seed, root)
        prep = preprocess(spec, svc, with_meshes=False)
        prep_cfg[0] = svc.config
        E_d, per_test = direct_E(prep)
        STATE["skip_elastic"] = False
        STATE["E0"] = None
        cfg_over = {}
        if variant == "femu":
            sp = spec
        elif variant == "direct":
            sp = with_slot_params(spec, {"E": {"fixed_value": E_d}})
            cfg_over = {"engine.stages.joint.enabled": False}
            STATE["E0"] = E_d
        elif variant == "direct_nu05":
            E_d, per_test = direct_E(prep, nu_override=0.5)
            sp = with_slot_params(spec, {"E": {"fixed_value": E_d}})
            cfg_over = {"engine.stages.joint.enabled": False}
            STATE["E0"] = E_d
        elif variant in ("direct_fc", "direct_fc2"):
            # 마찰 보정: E = E_app / (1 + 0.7·ν·μ·D0/h0), μ = 시험 friction 고정값 또는 초기값(0.1)
            tc0 = prep.tests[-1]
            fr = tc0.friction or {}
            mu0 = float(fr.get("value", 0.1)) if fr.get("mode") == "fixed" else 0.1
            dims = tc0.runs[0].dims
            nu0 = float(prep.slots[0].reference.elastic.poisson_ratio)
            E_app = E_d
            beta_of = lambda m_: 0.7 * nu0 * m_ * dims["diameter"] / dims["height"]
            E_d = E_app / (1.0 + beta_of(mu0))
            sp = with_slot_params(spec, {"E": {"fixed_value": E_d}})
            cfg_over = {"engine.stages.joint.enabled": False}
            STATE["E0"] = E_d
        elif variant == "direct_nu05_j2":
            E_d, per_test = direct_E(prep, nu_override=0.5)
            sp = with_slot_params(spec, {"E": {"initial": E_d}})
            cfg_over = {"engine.stages.joint.e_bound_rel": 0.02}
            STATE["skip_elastic"] = True
            STATE["E0"] = E_d
        elif variant.startswith("direct_j"):
            r = int(variant[len("direct_j"):]) / 100.0
            sp = with_slot_params(spec, {"E": {"initial": E_d}})
            cfg_over = {"engine.stages.joint.e_bound_rel": r}
            STATE["skip_elastic"] = True
            STATE["E0"] = E_d
        elif variant.startswith("biasj2"):
            b = float(variant[len("biasj2"):])
            E_b = E_true * (1 + b)
            sp = with_slot_params(spec, {"E": {"initial": E_b}})
            cfg_over = {"engine.stages.joint.e_bound_rel": 0.02}
            STATE["skip_elastic"] = True
            STATE["E0"] = E_b
        elif variant.startswith("bias"):
            b = float(variant[len("bias"):])
            E_b = E_true * (1 + b)
            sp = with_slot_params(spec, {"E": {"fixed_value": E_b}})
            cfg_over = {"engine.stages.joint.enabled": False}
            STATE["E0"] = E_b
        else:
            raise SystemExit(variant)
        svc = svc_with(svc, cfg_over)
        t0 = time.time()
        res = run_calibration(sp, svc)
        extra_evals = 0
        if variant == "direct_fc2":
            # μ 재보정 1회: plastic 결과 μ̂로 β를 다시 계산, |ΔE| > 0.3%면 E를 바꿔 plastic만 다시(처음부터 — 웜스타트 없음, 평가 수는 합)
            mu_hat = float(res["metadata"]["tests"][-1]["friction"]["value"])
            E_1 = E_app / (1.0 + beta_of(mu_hat))
            if abs(E_1 / E_d - 1) > 0.003:
                extra_evals = res["metadata"]["termination"]["evaluations"]
                E_d = E_1
                STATE["E0"] = E_d
                res = run_calibration(with_slot_params(spec, {"E": {"fixed_value": E_d}}), svc)
        dt = time.time() - t0
        STATE["skip_elastic"] = False
        STATE["E0"] = None
        s = res["slots"][0]
        out = {"seed": seed, "E_d_err": E_d / E_true - 1, "E_err": s["card_blocks"]["elastic"]["youngs_modulus"] / E_true - 1,
               "per_test": [{k: (v / E_true - 1 if k == "E" else v) for k, v in t.items()} for t in per_test]}
        if model != "mat001":
            out["tab_err"] = G.table_err(s, sw)
            out["J"] = res["metadata"]["residuals"]["J"]
            truth = D.make_spec(info["tests"], [{"slot": "body", "role": "identify", "material_model": "mat024_coeff",
                                                 "reference": info.get("ref") or (D.reference() if info["solver"] == "surrogate_beam" else G._ref())}],
                                solver=(info["solver"], {}))
            K, e0, nn = sw
            th = {"body.E": E_true, "body.K": K, "body.eps0": e0, "body.n": nn, **th_extra}
            out["J_true"] = G.j_true(truth, svc, th)
        term = res["metadata"]["termination"]
        out["evals"] = term["evaluations"] + extra_evals
        out["per_stage"] = {k: v.get("evaluations") for k, v in term["per_stage"].items()}
        out["final_stage"] = term["final_stage"]
        if info["mu_true"] is not None:
            tm = {t["test_key"]: t for t in res["metadata"]["tests"]}
            key = "t2" if cfgname == "O-27" else "t1"
            out["mu_err"] = abs(tm[key]["friction"]["value"] - info["mu_true"])
        out["t"] = round(dt, 2)
        return out


rows = [one(s) for s in SEEDS]


def mm(a):
    a = np.abs(np.asarray(a, float)) * 100
    return [round(float(np.median(a)), 3), round(float(np.max(a)), 3)]


summ = {"cfg": ("fric/" if FRIC else "") + cfgname, "model": model, "n": N, "variant": variant + ("_bband" if BEND_RULE == "band" else ""), "seeds": len(rows),
        "E": mm([r["E_err"] for r in rows]), "E_signed_med": round(float(np.median([r["E_err"] for r in rows])) * 100, 3),
        "E_direct": mm([r["E_d_err"] for r in rows])}
if model != "mat001":
    summ["tab"] = mm([r["tab_err"] for r in rows])
    summ["Jr_max"] = round(float(max(r["J"] / r["J_true"] for r in rows)), 4)
    summ["Jr_med"] = round(float(np.median([r["J"] / r["J_true"] for r in rows])), 4)
if rows and "mu_err" in rows[0]:
    summ["dmu"] = [round(float(np.median([r["mu_err"] for r in rows])), 4), round(float(max(r["mu_err"] for r in rows)), 4)]
summ["evals_med"] = float(np.median([r["evals"] for r in rows]))
st = {}
for r in rows:
    for k, v in r["per_stage"].items():
        st.setdefault(k, []).append(v)
summ["per_stage_med"] = {k: float(np.median(v)) for k, v in st.items()}
summ["final_joint"] = sum(r["final_stage"] == "joint" for r in rows)
summ["t_med"] = float(np.median([r["t"] for r in rows]))
summ["rows"] = rows
print(json.dumps(summ, default=float), flush=True)
