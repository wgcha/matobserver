"""(1.4) 압축 엔진 경로 단위 시험: O-26(μ 민감도 체크), O-29(max_slope), O-30(스칼라 응답), O-31(μ 공유·변형률 상한),
O-34(다중 시험 경고), O-35(축대칭 explicit skip), O-36(결과 스키마), O-37(미교정 압축 가중·C 식별 조건), O-38(유효 범위·배럴 상한·VIF).
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import jsonschema
import numpy as np
import pytest

import cmp_g2 as G
import mo_cmp_doubles as CD
import mo_optim_doubles as D
from matobserver.core import errors as E
from matobserver.core.config import Config
from matobserver.engine import alignment as AL
from matobserver.engine import friction_check as FC
from matobserver.engine import identifiability as IDF
from matobserver.engine import objective as OBJ
from matobserver.engine import preflight, run_calibration
from matobserver.engine.context import preprocess
from matobserver.engine.evaluate import Evaluator
from matobserver.engine.result_schema import RESULT_SCHEMA
from matobserver.core.types import ResponseDef, ResponseWindow

O26 = G.F["o26"]


def _svc(root, cfg=None, extra=()):
    return D.FakeServices(Path(root), CD.make_registry(extra), Config({**G.CFG, **(cfg or {})}))


def _cyl_job(root, *, model="mat024_coeff", mu=0.1, friction=None, barrel=True, noise=0.0, seed=0, hd=1.0,
             strain_max=0.4, budget=40, solver="surrogate_compression", params=None, key="t1"):
    t, info = G.cyl_test(key, hd=hd, mu_true=mu, strain_max=strain_max, noise=noise, seed=seed, root=root,
                         barrel=barrel, friction=friction or {"mode": "identify"}, n=2000)
    slot = G.slot_input(model, **({"params": params} if params else {}))
    return D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}), solver=(solver, {}),
                       max_evaluations=budget), info


# ======================================================================================
# O-26 μ 민감도 체크
# ======================================================================================
@pytest.mark.parametrize("case,noise,decision", [("i", 0.0, "identify"), ("i", 0.005, "fixed_insensitive"),
                                                 ("ii", 0.0, "identify"), ("ii", 0.005, "identify")])
def test_o26_decision(tmp_path, case, noise, decision):
    r = G.run_o26(case, noise, 1, root=tmp_path)
    ck = r["check"]
    assert ck["decision"] == decision and ck["mu_values"] == [0.0, 0.3], ck
    floor = 0.005
    assert ck["tol"] == pytest.approx(max(floor, 3.0 * ck["noise_level"]), rel=1e-12)
    if noise == 0.0:
        assert abs(ck["d_force"] / O26["cases"][case]["d_t"] - 1) <= 0.15, ck
        assert ck["tol"] == floor
    elif case == "i":
        assert abs(ck["noise_level"] / 0.0056 - 1) <= 0.15, ck  # ν ≈ 0.0056 (testspec.md §8.4)
    res = r["res"]
    hist = [h for h in r["svc"].evals if h["stage"] == "friction_check"]
    assert len(hist) == 2
    term = res["metadata"]["termination"]
    assert term["per_stage"]["friction_check"] == {"evaluations": 2, "tests": ["t1"]}
    n_budget = sum(1 for h in r["svc"].evals if h["stage"] in ("elastic", "friction_check", "plastic", "joint"))
    assert n_budget <= 40 and term["evaluations"] == n_budget
    codes = {w["code"] for w in res["metadata"]["warnings"]}
    if decision == "fixed_insensitive":
        assert E.FRICTION_CHECK_FIXED in codes
        assert r["friction"]["mode"] == "fixed" and r["friction"]["source"] == "fixed_insensitive"
        assert r["friction"]["value"] == 0.1
        assert not any("_test.t1.mu" in h["theta"] and h["theta"]["_test.t1.mu"] != 0.1
                       for h in r["svc"].evals if h["stage"] in ("plastic", "joint"))
    else:
        assert r["friction"]["mode"] == "identify"


def test_o26_metric_matches_direct_computation(tmp_path):
    """엔진 d_t = 같은 Ω2 격자 위 대리모델 직접 계산(같은 정렬 규칙) ≤1e-9, ν_t 식."""
    r = G.run_o26("ii", 0.005, 1, root=tmp_path)
    ck = r["check"]
    spec, svc = r["spec"], _svc(tmp_path / "re")
    prep = preprocess(spec, svc)
    ev = Evaluator(prep, svc, "surrogate_compression", {}, 60)
    K, e0, n = O26["swift"]
    th = {**prep.initial, "body.K": K, "body.eps0": e0, "body.n": n}
    recs = [ev.evaluate({**th, "_test.t1.mu": mu}, "friction_check", elastic_only=False, only_tests=["t1"])
            for mu in (0.0, 0.3)]
    rc = prep.tests[0].runs[0]
    lo, hi = (rec.pairs[(rc.run.run_id, "force_disp")] for rec in recs)
    m = (lo.region == "plastic") & np.isfinite(lo.f_sim) & np.isfinite(hi.f_sim)
    d = math.sqrt(float(np.sum((hi.f_sim[m] - lo.f_sim[m]) ** 2))) / math.sqrt(float(np.sum(lo.f_exp[m] ** 2)))
    assert abs(d - ck["d_force"]) <= 1e-9 * d
    at = rc.aligned["force_disp"]
    sel = (at.x >= at.x_e) & (at.x <= at.X_u)
    dy = np.diff(at.y[sel])
    nu = 1.4826 * np.median(np.abs(dy - np.median(dy))) / math.sqrt(2) / math.sqrt(np.mean(at.y[sel] ** 2))
    assert ck["noise_level"] == pytest.approx(nu, rel=1e-12)


def test_o26_skip_reasons(tmp_path):
    # no_plastic_region: 탄성 전용 재료(Ω2 = ∅) → μ 고정(값 규칙) + FRICTION_CHECK_SKIPPED
    spec, _ = _cyl_job(tmp_path / "a", model="mat001", barrel=False, strain_max=0.02)
    res = run_calibration(spec, _svc(tmp_path / "a"))
    fr = res["metadata"]["tests"][0]["friction"]
    assert fr["check"]["decision"] == "skipped" and fr["check"]["reason"] == "no_plastic_region"
    assert fr["mode"] == "fixed" and fr["value"] == 0.1 and fr["source"] == "fixed_elastic_only"
    w = [w for w in res["metadata"]["warnings"] if w["code"] == E.FRICTION_CHECK_SKIPPED]
    assert w and w[0]["context"]["reason"] == "no_plastic_region"
    # run_failed: μ_hi 해석 실패 → 식별 유지
    spec, _ = _cyl_job(tmp_path / "b", solver="fail_mu_cmp", barrel=False)
    res = run_calibration(spec, _svc(tmp_path / "b", extra=CD.double_entries()))
    fr = res["metadata"]["tests"][0]["friction"]
    assert fr["check"]["reason"] == "run_failed" and fr["mode"] == "identify"
    # budget: 예약 후 plastic 몫 < 2 → 생략, 식별 유지, 체크 평가 0
    spec, _ = _cyl_job(tmp_path / "c", barrel=False, budget=6)
    svc = _svc(tmp_path / "c")
    res = run_calibration(spec, svc)
    fr = res["metadata"]["tests"][0]["friction"]
    assert fr["check"]["reason"] == "budget" and fr["mode"] == "identify"
    assert not any(h["stage"] == "friction_check" for h in svc.evals)
    # 설정으로 끔 → 체크 없음(기록 없음), 식별 유지
    spec, _ = _cyl_job(tmp_path / "d", barrel=False)
    res = run_calibration(spec, _svc(tmp_path / "d", {"engine.stages.friction_check.enabled": False}))
    assert res["metadata"]["tests"][0]["friction"]["check"] is None
    assert "friction_check" not in res["metadata"]["termination"]["per_stage"]


def test_o26_public_run(tmp_path):
    """module-boundaries.md §4.6 `engine.friction_check.run` 공개 시그니처."""
    spec, _ = _cyl_job(tmp_path, barrel=False)
    svc = _svc(tmp_path)
    prep = preprocess(spec, svc)
    tc = prep.tests[0]
    from matobserver.engine.evaluate import materials_for

    mats = materials_for(prep, prep.initial, elastic_only=False)
    adapter = svc.registry.create("solver", "surrogate_compression", {})
    out = FC.run("t1", [c.sim_case for c in tc.cases], mats, [rc.data for rc in tc.runs], adapter, svc.config, svc)
    assert set(out) >= {"mu_values", "d_force", "d_barrel", "noise_level", "tol", "decision", "reason"}
    assert out["decision"] == "identify" and out["d_force"] > 0.05


# ======================================================================================
# O-29 max_slope
# ======================================================================================
def _toe_curve(n=6000):
    """F_peak ≈ 5·F_y 합성 압축 곡선 + 토우(x < toe에서 기울기 0.3k — 압판 안착)."""
    k, Fy, toe = 2.0e7, 1000.0, 5e-6
    x = np.linspace(0.0, 2e-3, n)
    f_toe = 0.3 * k * toe
    xy = toe + (Fy - f_toe) / k
    el = np.where(x < toe, 0.3 * k * x, f_toe + k * (x - toe))
    hard = Fy + 4.0 * Fy * (1.0 - np.exp(-np.clip(x - xy, 0, None) / 3e-4))  # 항복 직후 기울기 0.67k
    return x, np.where(x < xy, el, hard), k


def _resp(tm):
    return ResponseDef(response_key="force_disp", kind="curve", test_channel="force", axis="displacement",
                          extractor={}, weight=1.0,
                          window=ResponseWindow(x_min=None, x_max=None, split="auto", region_weights=None,
                                                   toe_method=tm))


def test_o29_max_slope(tmp_path):
    x, y, k = _toe_curve()
    k09 = AL.prepare_test(x, y, _resp("max_slope"), Config({"alignment.max_slope_band": 0.9})).k0
    print(f"\nO-29 k0 상대오차: 대역 0.9 {abs(k09 / k - 1):.2e}, 기본 0.7 "
          f"{abs(AL.prepare_test(x, y, _resp('max_slope'), Config()).k0 / k - 1):.2e}")
    at = AL.prepare_test(x, y, _resp("max_slope"), Config())
    assert at.ok and abs(at.k0 / k - 1) <= 1e-3, at.k0 / k
    assert at.x_toe_fit_hi is not None and at.toe_method == "max_slope"
    fw = AL.prepare_test(x, y, _resp("force_window"), Config())
    rec = abs(fw.k0 / k - 1) if fw.k0 else math.inf
    print(f"\nO-29 force_window k0 상대오차 {rec:.3g} (max_slope {abs(at.k0 / k - 1):.2e})")
    assert rec > 1e-3  # force_window는 F_peak 비율 창이 소성 구간에 걸려 실패
    few = AL.prepare_test(x[::150], y[::150], _resp("max_slope"), Config())
    assert E.CURVE_NO_ELASTIC_REGION in {i.code for i in few.issues}
    # 기본 force_window = 1.3 결과 비트 동일 (응답 window에 toe_method 없음)
    plain = ResponseDef(response_key="force_disp", kind="curve", test_channel="force", axis="displacement",
                           extractor={}, weight=1.0, window=ResponseWindow(x_min=None, x_max=None, split="auto",
                                                                             region_weights=None))
    a1 = AL.prepare_test(x, y, plain, Config())
    assert np.array_equal(a1.grid, fw.grid) and np.array_equal(a1.f_exp, fw.f_exp) and a1.x0 == fw.x0


# ======================================================================================
# O-30 스칼라 응답
# ======================================================================================
def test_o30_scalar_rules(tmp_path):
    cfg = Config()
    assert OBJ.scalar_error(1.1, 1.0, cfg) == pytest.approx(0.1)
    assert OBJ.scalar_error(10.6, 10.5, cfg, baseline=10.0) == pytest.approx(0.1 / 0.5)
    assert OBJ.scalar_error(10.05, 10.0, cfg, baseline=10.0) == pytest.approx(0.05 / 0.1)  # floor_rel·s₀
    assert OBJ.scalar_at_final_x([0, 1, 2], [0, 10, 20], 1.5) == pytest.approx(15.0)
    assert OBJ.scalar_at_final_x([0, 1, 2], [0, 10, 20], 2.5) is None
    # 엔진: 값 없는 run 제외·미도달 페널티·잔차 순서
    t1, _ = G.cyl_test("t1", hd=1.0, mu_true=0.1, strain_max=0.3, noise=0, seed=0, root=tmp_path, barrel=True,
                       friction={"mode": "fixed", "value": 0.1}, n=2000)
    x, Fv, *_ = CD.cmp_curve(E=G.MAT["E"], swift_p=tuple(G.MAT["swift"]), D0=0.01, h0=0.01, mu=0.1, strain_max=0.3, n=2000)
    r2 = CD.cmp_run("t1r2", x, Fv, dims={"height": 0.01, "diameter": 0.01})  # 배럴링 없음
    t = CD.cmp_test("t1", [t1.runs[0], r2], t1.recipe.manifest, t1.geometry, store_dir=tmp_path,
                    friction={"mode": "fixed", "value": 0.1})
    spec = D.make_spec([t], [G.slot_input("mat024_coeff")], solver=("surrogate_compression", {}))
    svc = _svc(tmp_path)
    prep = preprocess(spec, svc)
    ev = Evaluator(prep, svc, "surrogate_compression", {}, 60)
    th = {**prep.initial, **{k: v for k, v in G._swift_truth().items()}}
    rec = ev.evaluate(th, "plastic", elastic_only=False)
    assert [p["run_id"] for p in rec.per_scalar] == ["t1r"]
    ps = rec.per_scalar[0]
    den = max(abs(ps["s_exp"] - ps["s_baseline"]), 0.01 * ps["s_baseline"])
    assert ps["J"] == pytest.approx(abs(ps["s_sim"] - ps["s_exp"]) / den) and ps["J"] < 1e-3
    n_curve = sum(len(OBJ.residual_vector(p, {}, svc.config)) for p in rec.pairs.values())
    assert len(rec.residual) == n_curve + 1  # 곡선 잔차 뒤 스칼라 원소 1개(값 있는 run만)
    pr = rec.per_test[0]["per_response"]
    assert [p["response_key"] for p in pr] == ["force_disp", "barrel_diameter"] and pr[1]["elastic"] is None
    # 해석이 x_final에 못 미침 → failed_run_J, penalized
    tc = prep.tests[0]
    for cc in tc.cases:
        ep = {m: {**v, "mo_dend": v["mo_dend"] * 0.5} for m, v in cc.sim_case.engine_params_si.items()}
        cc.sim_case = __import__("dataclasses").replace(cc.sim_case, engine_params_si=ep)
    rec2 = ev.evaluate(th, "plastic", elastic_only=False)
    assert rec2.per_scalar[0]["J"] == 10.0 and rec2.penalized


# ======================================================================================
# O-31 μ 공유·공칭 변형률 상한
# ======================================================================================
def test_o31_share_with_and_strain_limit(tmp_path):
    ta, _ = G.cyl_test("ta", hd=1.0, mu_true=0.15, strain_max=0.4, noise=0, seed=0, root=tmp_path, barrel=True,
                       friction={"mode": "identify"}, n=2000)
    tb, _ = G.cyl_test("tb", hd=1.5, mu_true=0.15, strain_max=0.4, noise=0, seed=0, root=tmp_path, barrel=True,
                       friction={"share_with": "ta"}, n=2000)
    spec = D.make_spec([ta, tb], [G.slot_input("mat024_coeff")], optimizer=("", {}), elastic_optimizer=("", {}),
                       solver=("surrogate_compression", {}), max_evaluations=60)
    svc = _svc(tmp_path)
    res = run_calibration(spec, svc)
    names = [h["theta"] for h in svc.evals][-1]
    assert "_test.ta.mu" in names and "_test.tb.mu" not in names
    root = Path(svc.root, svc.owner_id, "evals")
    for d in sorted(root.iterdir())[-3:]:
        mus = {json.loads((d / c / "surrogate_case.json").read_text())["mu"] for c in ("ta-c1", "tb-c1")
               if (d / c).is_dir()}
        assert len(mus) == 1
    tm = {t["test_key"]: t for t in res["metadata"]["tests"]}
    assert tm["tb"]["friction"]["mode"] == "shared" and tm["tb"]["friction"]["share_with"] == "ta"
    assert tm["tb"]["friction"]["value"] == pytest.approx(tm["ta"]["friction"]["value"])
    assert abs(tm["ta"]["friction"]["value"] - 0.15) <= 0.01
    # 공칭 변형률 상한
    spec2, _ = _cyl_job(tmp_path / "lim", barrel=False, friction={"mode": "fixed", "value": 0.1})
    prep = preprocess(spec2, _svc(tmp_path / "lim", {"testspec.compression.max_nominal_strain": 0.2}))
    at = prep.tests[0].runs[0].aligned["force_disp"]
    assert at.cut_by == "max_nominal_strain" and at.X_u == pytest.approx(0.2 * 0.01)
    assert E.COMPRESSION_STRAIN_LIMITED in {w["code"] for w in prep.warnings}


# ======================================================================================
# O-34 다중 시험 경고·region_weights 우선순위
# ======================================================================================
def test_o34_multi_test_warnings(tmp_path):
    tb = G.bending_test("t1", tmp_path, noise=0.0, seed=0)
    tcm, _ = G.cyl_test("t2", hd=1.0, mu_true=0.1, strain_max=0.3, noise=0, seed=0, root=tmp_path, barrel=False,
                        friction={"mode": "fixed", "value": 0.1}, n=2000)
    run = tcm.runs[0]
    hot = __import__("dataclasses").replace(run, conditions={"temperature": 330.0, "test_speed": 1e-2})
    t2 = CD.cmp_test("t2", [hot], tcm.recipe.manifest, tcm.geometry, store_dir=tmp_path,
                     friction={"mode": "fixed", "value": 0.1}, region_weights={"elastic": 0.5, "plastic": 1.0})
    spec = D.make_spec([tb, t2], [G.slot_input("mat024_coeff")], optimizer=("", {}), elastic_optimizer=("", {}),
                       solver=("surrogate_compression", {}), max_evaluations=20)
    res = run_calibration(spec, _svc(tmp_path))
    codes = {w["code"] for w in res["metadata"]["warnings"]}
    assert E.REFERENCE_RATE_SPREAD in codes and E.TEST_CONDITION_MISMATCH in codes
    assert E.COMPRESSION_ELASTIC_WEIGHT_ZEROED not in codes  # 요청 region_weights 우선 → 자동 조정 없음
    rw = {t["test_key"]: t["region_weights_applied"] for t in res["metadata"]["tests"]}
    assert rw["t2"] == {"elastic": 0.5, "plastic": 1.0, "source": "request"}
    assert rw["t1"]["source"] == "default"


# ======================================================================================
# O-35·O-36 축대칭 explicit skip, 결과 스키마
# ======================================================================================
def test_o35_o36_axisym_explicit_skip_and_schema(tmp_path):
    spec, _ = _cyl_job(tmp_path, barrel=True, budget=30)
    res = run_calibration(spec, _svc(tmp_path, {"verify.explicit_check.enabled": True}))
    xc = res["metadata"]["explicit_check"]
    assert xc["per_case"][0]["status"] == "skipped" and xc["per_case"][0]["skip_reason"] == "axisymmetric_model"
    jsonschema.validate(res, RESULT_SCHEMA)
    json.dumps(res, allow_nan=False)
    m = res["metadata"]
    t = m["tests"][0]
    assert res["slots"][0]["material_family"] == "j2_plasticity"
    assert t["geometry"]["kind"] == "cylinder" and t["window"]["x_toe_fit_hi"] is not None
    # (1.6) 시험측 max_slope 창 폭 w (무잡음 → frac·L_s, O-39)
    assert t["window"]["x_toe_window_m"] is not None and 0 < t["window"]["x_toe_window_m"] < t["window"]["x_toe_fit_hi"]
    assert t["window"]["cut_by"] == "data_end" and set(t["window"]["x_final"]) == {"t1r"}
    assert t["scalars"] == {"barrel_diameter": {"runs_with_value": 1, "runs_total": 1}}
    assert t["sign_flipped"] == {"t1r": {"force": False, "x": False}}
    assert t["friction"]["check"]["decision"] == "identify"
    assert m["residuals"]["per_scalar"] and m["termination"]["per_stage"]["friction_check"]["evaluations"] == 2
    codes = {a["code"] for a in m["assumptions"]}
    assert {"FRICTION_COULOMB", "FRICTION_IDENTIFIED", "AXISYMMETRIC_MODEL", "BARREL_AFTER_UNLOAD"} <= codes
    eq = m["equivalence"]
    assert eq["load_mode"] == "uniaxial_compression"
    c = eq["configurations"][0]
    assert c["model"] == "axisym" and c["symmetry"] == "axisym" and c["aspect_ratio"] == pytest.approx(1.0)
    assert m["rate"]["reference_strain_rate_1_s"]["per_run"][0]["formula"] == "V/h"
    assert any(p.get("friction") for p in m["identifiability"]["post_fit"])


# ======================================================================================
# O-37 미교정 압축 탄성 가중·C 식별 조건
# ======================================================================================
def _bend_cmp(root, cfg=None, rw=None, cmp_only=False, compliance=None):
    tcm, _ = G.cyl_test("t2", hd=1.0, mu_true=0.1, strain_max=0.3, noise=0, seed=0, root=root, barrel=False,
                        friction={"mode": "fixed", "value": 0.1}, n=2000)
    if rw is not None or compliance is not None:
        tcm = CD.cmp_test("t2", tcm.runs, tcm.recipe.manifest, tcm.geometry, store_dir=root,
                          friction={"mode": "fixed", "value": 0.1}, region_weights=rw, compliance=compliance)
    tests = [tcm] if cmp_only else [G.bending_test("t1", root, noise=0.0, seed=0), tcm]
    spec = D.make_spec(tests, [G.slot_input("mat024_coeff")], optimizer=("", {}), elastic_optimizer=("", {}),
                       solver=("surrogate_compression", {}), max_evaluations=12)
    return spec, _svc(root, cfg)


def _bend_cmp_femu(root, cfg=None, **kw):
    return _bend_cmp(root, {"engine.elastic_method": "femu", **(cfg or {})}, **kw)


def test_o37_uncalibrated_compression_weight(tmp_path):
    # (1.8) 자동 0은 femu 규칙(testspec.md §8.9.2 — direct 모드는 적용하지 않음, module-boundaries.md O-49 「O-37 … femu로 판정」)
    _bend_cmp = _bend_cmp_femu
    spec, svc = _bend_cmp(tmp_path / "a")
    prep = preprocess(spec, svc)
    t2 = next(t for t in prep.tests if t.key == "t2")
    assert t2.rw_override == {"elastic": 0.0} and t2.rw_source == "auto_uncalibrated_compression"
    w = [w for w in prep.warnings if w["code"] == E.COMPRESSION_ELASTIC_WEIGHT_ZEROED]
    assert w and w[0]["context"]["reference_tests"] == ["t1"]
    res = run_calibration(spec, svc)
    rwa = {t["test_key"]: t["region_weights_applied"] for t in res["metadata"]["tests"]}
    assert rwa["t2"] == {"elastic": 0.0, "plastic": 1.0, "source": "auto_uncalibrated_compression"}
    h1 = res["metadata"]["traceability"]["config_hash"]
    # 요청 region_weights → 자동 조정 없음
    spec, svc = _bend_cmp(tmp_path / "b", rw={"elastic": 1.0, "plastic": 1.0})
    prep = preprocess(spec, svc)
    assert next(t for t in prep.tests if t.key == "t2").rw_source == "request"
    # 설정 false → 조정 없음, config_hash 다름
    spec, svc = _bend_cmp(tmp_path / "c", cfg={"engine.multi_test.zero_uncalibrated_compression_elastic": False})
    prep = preprocess(spec, svc)
    assert next(t for t in prep.tests if t.key == "t2").rw_override is None
    from matobserver.engine.finalize import config_hash

    assert config_hash(svc.config) != h1
    # 압축 단독 → 가중 유지 + COMPRESSION_E_UNRELIABLE + uncertainty notes
    spec, svc = _bend_cmp(tmp_path / "d", cmp_only=True)
    res = run_calibration(spec, svc)
    codes = {w["code"] for w in res["metadata"]["warnings"]}
    assert E.COMPRESSION_E_UNRELIABLE in codes and E.COMPLIANCE_MISSING in codes
    assert E.COMPRESSION_E_UNRELIABLE in res["metadata"]["uncertainty"]["notes"]
    assert res["metadata"]["tests"][0]["region_weights_applied"]["source"] == "default"


def test_o37_compliance_identify_condition(tmp_path):
    spec, svc = _bend_cmp(tmp_path, cmp_only=True, compliance={"mode": "identify"})
    codes = {i.code for i in preflight(spec, svc) if i.severity == "error"}
    assert E.COMPLIANCE_IDENTIFY_UNSUPPORTED in codes  # E가 fixed_value가 아님


# ======================================================================================
# O-38 유효 범위·배럴 상한·VIF
# ======================================================================================
@pytest.mark.parametrize("ratio,source", [(0.8, "field_percentile"), (1.2, "field_max")])
def test_o38_valid_range_min(tmp_path, ratio, source):
    t, info = G.cyl_test("t1", hd=1.0, mu_true=0.1, strain_max=0.3, noise=0, seed=0, root=tmp_path, barrel=False,
                         friction={"mode": "fixed", "value": 0.1}, n=2000)
    spec = D.make_spec([t], [G.slot_input("mat024_coeff")], optimizer=("", {}), elastic_optimizer=("", {}),
                       solver=("pct_cmp", {"ratio": ratio}), max_evaluations=20)
    svc = _svc(tmp_path, extra=CD.double_entries())
    prep = preprocess(spec, svc)
    assert getattr(prep.tests[0].cases[0].sim_case.output, "field_percentile", None) == 90.0
    res = run_calibration(spec, svc)
    vr = res["slots"][0]["valid_range"]
    assert vr["source"] == source
    ep = info["eps_p_end"]
    assert vr["max_plastic_strain"] == pytest.approx(ep * min(ratio, 1.0), rel=0.05)


def test_o38_barrel_beyond_limit(tmp_path):
    t1, _ = G.cyl_test("t1", hd=1.0, mu_true=0.1, strain_max=0.4, noise=0, seed=0, root=tmp_path, barrel=True,
                       friction={"mode": "fixed", "value": 0.1}, n=2000)
    spec = D.make_spec([t1], [G.slot_input("mat024_coeff")], solver=("surrogate_compression", {}))
    prep = preprocess(spec, _svc(tmp_path, {"testspec.compression.max_nominal_strain": 0.3}))
    tc = prep.tests[0]
    assert [r.kind for r in tc.responses] == ["curve"]  # 남은 run 없음 → 응답 끔
    w = [w for w in prep.warnings if w["code"] == E.BARREL_RESPONSE_DISABLED]
    assert w and w[0]["context"] == {"run_ids": ["t1r"], "reason": "x_final_beyond_strain_limit"}
    assert tc.cases[0].X_final_max is None


def test_o38_vif_flag():
    rng = np.random.default_rng(3)
    n, k = 4000, 8
    A = rng.standard_normal((n, k))
    mu = A.sum(axis=1) / math.sqrt(k) * math.sqrt(0.97) + math.sqrt(0.03) * rng.standard_normal(n)
    S = np.hstack([A, mu[:, None]])  # 파라미터 쌍별 |corr| ≈ 0.88 < 0.9, R²_μ ≈ 0.97 > 0.95
    names = ["body.sigma_y"] + [f"body.dsig_{i}" for i in range(1, k)] + ["_test.t1.mu"]
    entry, flags, _ = IDF.posterior(names, S, 0.01 * rng.standard_normal(n), Config(), stage="plastic", evaluations=k + 1)
    out = IDF.friction_diagnostics(names, entry["correlation"], Config(), stage="plastic")
    fd, fl, rec = out
    assert fd["max_abs_corr"] < 0.9 and fd["r2"] > 0.95 and fd["vif"] == pytest.approx(1 / (1 - fd["r2"]))
    assert [f["code"] for f in fl] == [E.FRICTION_HARDENING_CORRELATION]
    assert {r["action"] for r in rec} == {"add_barrel_diameter", "add_aspect_ratio", "fix_friction"}
    # 배럴링 응답이 있는 시험은 add_barrel_diameter 권고 없음
    _, _, rec2 = IDF.friction_diagnostics(names, entry["correlation"], Config(), stage="plastic", barrel_tests={"t1"})
    assert "add_barrel_diameter" not in {r["action"] for r in rec2}
