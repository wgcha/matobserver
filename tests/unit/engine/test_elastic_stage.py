"""(1.8) 탄성 직접 산정 — 엔진 통합 (module-boundaries.md O-50·O-51·O-52 (e)(f)·O-54(대표 시드)·O-55·O-56·O-57, B-41 ⑨ preflight).

계약: testspec.md §8.9(방법·단계·변환·창·품질·결합·순위·출처·joint), plugins.md §3 R13·§4.1, result.md §2·§4.8·§4.10·§4.14·§6.
솔버 대역(`cmp_g2.KinSpy` 계열)은 surrogate_compression에 운동학 선언만 바꾸고 케이스별 E를 기록한다 — `kin_none` =
대리모델 선언(`incompressible`, false, false), `kin_friction` = lsdyna 선언(`poisson`, true, true, 탄성 하중은 μ에 걸리지 않음 —
O-55 (e″) ② 「판정은 절차·기록」), `kin_shear` = (`poisson`, false, true), `kin_undeclared` = 선언 없음, `kin_card` = render_card.
O-44 (d) 겹침 사례는 `test_engine_17.py`, μ 입력 기본(O-58)·O-27f는 `test_friction_default.py`, O-49 분포는 `test_g2_*.py`.
"""

from __future__ import annotations

import dataclasses
import json
import math
from pathlib import Path

import jsonschema
import numpy as np
import pytest

import cmp_g2 as G
import cmp_g2_lttb as L
import g2_seeds as GB
import mo_cmp_doubles as CD
import mo_optim_doubles as D
import o54_snapshot as O54
from matobserver.core import errors as E
from matobserver.core.config import Config
from matobserver.core.errors import EngineFailure
from matobserver.engine import finalize as FZ
from matobserver.engine.context import preprocess
from matobserver.engine.result_schema import RESULT_SCHEMA
from matobserver.engine.run import budget_plan, preflight, run_calibration

C27 = G.F["o27"]["compression"]
MAT = G.MAT
O23, O24 = G.F["o23"], G.F["o24"]
H27 = C27["h_over_D"]
ELASTIC5 = sorted(E.ELASTIC_WARNING_CODES)
FEMU = {"engine.elastic_method": "femu"}


# ======================================================================================
# 잡 빌더
# ======================================================================================
def _spec(tests, *, model="mat024_coeff", solver="kin_none", budget=120, slot_kw=None, top_friction="keep", mode="A"):
    spec = D.make_spec(tests, [G.slot_input(model, **(slot_kw or {}))], optimizer=("", {}), elastic_optimizer=("", {}),
                       solver=(solver, {}), max_evaluations=budget, mode=mode)
    if top_friction != "keep":
        spec = dataclasses.replace(spec, friction=top_friction)
    return spec


def _cyl(key, root, *, hd=1.0, mu=0.1, friction=None, n=2000, noise=0.0, seed=0, barrel=False, C=None, strain_max=0.4):
    t, _ = G.cyl_test(key, hd=hd, mu_true=mu, strain_max=strain_max, noise=noise, seed=seed, root=root, barrel=barrel,
                      friction=friction, n=n, C=C)
    return t


def _o27(root, *, friction=None, n=2000, noise=0.0, seed=0, extra=()):
    tb = G.bending_test("t1", root, noise=noise, seed=seed)
    tc = _cyl("t2", root, hd=H27, mu=C27["mu_true"], friction=friction or {"mode": "identify"}, n=n, noise=noise,
              seed=seed, barrel=True)
    return [tb, tc, *extra]


def _run(root, tests, cfg=None, **kw):
    spec = _spec(tests, **kw)
    svc = G.svc_kin(root, cfg)
    return run_calibration(spec, svc), svc, spec


def _codes(res):
    return [w["code"] for w in res["metadata"]["warnings"]]


def _el(res):
    return res["metadata"]["elastic"]


def _stages(svc):
    return [h["stage"] for h in svc.evals]


def _spy(cls):
    cls.calls.clear()
    return cls.calls


def _validate(res):
    jsonschema.validate(res, RESULT_SCHEMA)


# ======================================================================================
# O-55 (a) 단계 구성·예산
# ======================================================================================
def test_o55a_stage_structure_and_budget(tmp_path):
    """direct: elastic 단계 없음(history·per_stage·J_stage), phase `elastic_direct`, elastic 상한 미적용, N_rec에 d_e·d_j 항 없음."""
    tests = [_cyl("t1", tmp_path, friction={"mode": "fixed", "value": 0.1})]
    res, svc, spec = _run(tmp_path, tests, budget=60)
    _validate(res)
    assert set(_stages(svc)) - {"diagnostics"} == {"plastic"}  # elastic 단계 평가 없음(사후 진단·유효 범위 평가는 예산 밖)
    stages = [s for s, _ in svc.progress_log]
    assert "elastic_direct" in stages and stages.index("elastic_direct") < stages.index("plastic")
    term = res["metadata"]["termination"]
    assert set(term["per_stage"]) == {"plastic", "elastic_direct"}
    assert term["per_stage"]["elastic_direct"] == {"evaluations": 0, "record_eval_index": None, "method": "direct",
                                                   "tests": ["t1"]}
    assert "elastic" not in res["metadata"]["residuals"]["J_stage"]
    prep = preprocess(spec, svc, with_meshes=False)
    plan = budget_plan(prep, svc.config, 60)
    d_p = len(prep.space.params)
    assert (plan.d_elastic, plan.d_plastic, plan.d_joint, plan.joint_on, plan.joint_reserve) == (0, d_p, 0, False, 0)
    assert term["budget_recommended"] == plan.recommended == 3 * (d_p + 1)
    assert all(not p.name.endswith(".E") for p in prep.space.params)  # E는 θ에 없다(단계 확정값)
    assert term["final_stage"] == "plastic" and res["metadata"]["elastic"]["method"] == "direct"


def test_o55a_all_initial_runs_failed_on_first_fe_stage(tmp_path):
    x, F_, _ = GB.curve(0.0, 0, plastic=True)
    t = D.make_test("t1", [D.make_run("r", x, F_, width=GB.W, thickness=GB.H, span=GB.L)], D.make_manifest(),
                    {"kind": "box", "dimensions": {"total_length": GB.TL}}, store_dir=tmp_path)
    spec = D.make_spec([t], [{"slot": "body", "role": "identify", "material_model": "mat024_coeff",
                              "reference": D.reference()}], solver=("flaky_beam", {"fail_rate": 1.0}), max_evaluations=30)
    svc = D.FakeServices(tmp_path, D.make_registry(D.double_entries()), Config({}))
    with pytest.raises(EngineFailure) as ei:
        run_calibration(spec, svc)
    assert ei.value.code == E.ALL_INITIAL_RUNS_FAILED
    assert set(_stages(svc)) == {"plastic"} and len(svc.evals) == 3


# ======================================================================================
# O-55 (b) joint 기본 끔·on·단계 설정 우선
# ======================================================================================
def test_o55b_joint_default_off_on_and_stage_setting(tmp_path):
    fr = {"mode": "fixed", "value": 0.1}
    res, svc, _ = _run(tmp_path / "off", [_cyl("t1", tmp_path / "off", friction=fr)], budget=60)
    assert "joint" not in res["metadata"]["termination"]["per_stage"]
    assert _el(res)["moduli"]["compressive"]["joint"]["reason"] == "config_off"
    res, svc, _ = _run(tmp_path / "on", [_cyl("t1", tmp_path / "on", friction=fr)], budget=60,
                       cfg={"engine.elastic_direct.joint": "on"})
    _validate(res)
    m = _el(res)["moduli"]["compressive"]
    Ed = m["direct"]["value"]
    assert "joint" in res["metadata"]["termination"]["per_stage"]
    assert m["joint"]["enabled"] is True and m["joint"]["reason"] == "config_on"
    assert m["joint"]["bound"] == pytest.approx([Ed * 0.98, Ed * 1.02], rel=1e-15)
    jt = [h["theta"] for h in svc.evals if h["stage"] == "joint"]
    assert jt and all("body.E" in th and Ed * 0.98 <= th["body.E"] <= Ed * 1.02 for th in jt)  # 단일 종류 = 1.7 이름
    assert m["used_source"] == ("direct_joint" if res["metadata"]["termination"]["per_stage"]["joint"]["accepted"]
                                else "direct")
    res, svc, _ = _run(tmp_path / "st", [_cyl("t1", tmp_path / "st", friction=fr)], budget=60,
                       cfg={"engine.elastic_direct.joint": "on", "engine.stages.joint.enabled": False})
    assert "joint" not in res["metadata"]["termination"]["per_stage"]
    assert _el(res)["moduli"]["compressive"]["joint"]["reason"] == "disabled_by_stage_setting"


# ======================================================================================
# O-55 (c) 순위 3 — 압축 단독 μ 식별: D4 joint, (i) 범위
# ======================================================================================
@pytest.mark.parametrize("solver", ["kin_none", "kin_friction"])
def test_o55c_rank3_joint_bounds(tmp_path, solver):
    t = _cyl("t1", tmp_path, hd=O24["h_over_D"], mu=0.15, friction={"mode": "identify"}, barrel=True)
    res, svc, spec = _run(tmp_path, [t], solver=solver, budget=120)
    _validate(res)
    m = _el(res)["moduli"]["compressive"]
    assert m["joint"]["reason"] == "friction_identified" and m["joint"]["enabled"] is True
    assert m["direct"]["friction_update"] is None and "joint" in res["metadata"]["termination"]["per_stage"]
    Ed = m["direct"]["value"]
    r = 0.02
    if solver == "kin_none":  # end_friction = false → (ii)와 같은 E_d·[1 − r, 1 + r]
        assert m["joint"]["bound"] == pytest.approx([Ed * (1 - r), Ed * (1 + r)], rel=1e-15)
    else:  # (i) [E_d(μ_hi)(1 − r), E_d(μ_lo)(1 + r)] — 독립 계산(run 1개: E_d(μ) = E_app·K(μ), K = 1/(1 + 0.7·ν·μ·D/h))
        pt = m["direct"]["per_test"][0]
        E_app = pt["runs"][0]["E_app"]
        lo, hi = 0.0, 0.5  # testspec.compression.mu_bounds
        K = lambda mu: 1.0 / (1.0 + 0.7 * MAT["nu"] * mu / O24["h_over_D"])  # noqa: E731
        want = [E_app * K(hi) * (1 - r), E_app * K(lo) * (1 + r)]
        assert m["joint"]["bound"] == pytest.approx(want, rel=1e-12)
        assert pt["corrections"]["friction_beta"] == pytest.approx(0.7 * MAT["nu"] * 0.1 / O24["h_over_D"], rel=1e-12)
        assert pt["corrections"]["mu_source"] == "initial" and pt["corrections"]["mu_used"] == 0.1


def test_o55d_friction_check_fixes_mu_releases_joint_reserve(tmp_path):
    """O-26 (i)형(h₀/D₀ 3, 공칭 0.01, 잡음 0.5%) — 체크가 μ를 고정 → 순위 없음(기본 경로), 압축 단독 (i) 예약 반환, joint 없음."""
    c = G.F["o26"]
    t, _ = G.cyl_test("t1", hd=3.0, mu_true=c["mu_true"], strain_max=0.01, noise=0.005, seed=1, root=tmp_path,
                      barrel=False, friction={"mode": "identify"}, C=0.0, E=c["E"], swift_p=tuple(c["swift"]), D0=c["D0"])
    spec = _spec([t], budget=40)
    svc = G.svc_kin(tmp_path)
    prep = preprocess(spec, svc, with_meshes=False)
    assert prep.elastic.rank == 3 and budget_plan(prep, svc.config, 40).joint_reserve > 0
    res = run_calibration(spec, svc)
    tm = res["metadata"]["tests"][0]
    assert tm["friction"]["check"]["decision"] == "fixed_insensitive"
    assert "joint" not in res["metadata"]["termination"]["per_stage"]
    m = _el(res)["moduli"]["compressive"]
    assert m["joint"]["enabled"] is False and m["joint"]["reason"] == "config_off" and m["used_source"] == "direct"
    pl = res["metadata"]["termination"]["per_stage"]["plastic"]["evaluations"]
    assert pl + 2 == res["metadata"]["termination"]["evaluations"]  # 예약 없이 남은 평가를 plastic이 쓸 수 있다


# ======================================================================================
# O-55 (e) 종류별 E — 케이스마다 자기 종류 E, θ에 E 없음, §8.5 자동 0 없음
# ======================================================================================
def test_o55e_per_kind_E_to_cases(tmp_path):
    calls = _spy(G.KinNoneSpy)
    res, svc, _ = _run(tmp_path, _o27(tmp_path), budget=60)
    _validate(res)
    mod = _el(res)["moduli"]
    Ef, Ec = mod["flexural"]["direct"]["value"], mod["compressive"]["direct"]["value"]
    assert Ef != Ec
    seen = {"t1": set(), "t2": set()}
    for tk, _cid, e in calls:
        seen[tk].add(e["body"])
    assert seen == {"t1": {Ef}, "t2": {Ec}}  # 전 평가 고정(비트 동일)
    assert all(not k.startswith("body.E") for h in svc.evals for k in h["theta"])
    assert {t["test_key"]: t["region_weights_applied"]["source"] for t in res["metadata"]["tests"]} == \
        {"t1": "default", "t2": "default"}
    assert E.COMPRESSION_ELASTIC_WEIGHT_ZEROED not in _codes(res)
    # joint on → 종류별 이름으로 joint에서만 θ에 들어간다
    calls = _spy(G.KinNoneSpy)
    res, svc, _ = _run(tmp_path / "j", _o27(tmp_path / "j"), budget=80, cfg={"engine.elastic_direct.joint": "on"})
    jn = [h["theta"] for h in svc.evals if h["stage"] == "joint"]
    assert jn and all({"body.E.flexural", "body.E.compressive"} <= set(th) for th in jn)
    assert all("body.E" not in th for th in jn)
    assert all(not any(k.startswith("body.E") for k in h["theta"]) for h in svc.evals
               if h["stage"] in ("plastic", "friction_check"))
    mod = _el(res)["moduli"]
    for k in ("flexural", "compressive"):
        b = mod[k]["joint"]["bound"]
        assert mod[k]["joint"]["reason"] == "config_on" and b[0] <= mod[k]["value_final"] <= b[1]
    cards = {c["kind"]: c for c in res["slots"][0]["cards"]}
    assert {k: cards[k]["card_blocks"]["elastic"]["youngs_modulus"] for k in cards} == \
        {k: mod[k]["value_final"] for k in mod}


# ======================================================================================
# O-55 (e′) 순위 1 — 사용자 입력 μ 압축 + μ 식별 압축 (joint 없음)
# ======================================================================================
@pytest.mark.parametrize("joint", ["off", "on"])
def test_o55e_prime_rank1_user_input_mu(tmp_path, joint):
    calls = _spy(G.KinNoneSpy)
    t1 = _cyl("t1", tmp_path, hd=1.0, mu=0.1, friction={"mode": "fixed", "value": 0.1})
    t2 = _cyl("t2", tmp_path, hd=O24["h_over_D"], mu=0.15, friction={"mode": "identify"}, barrel=True)
    res, svc, _ = _run(tmp_path, [t1, t2], budget=80, cfg={"engine.elastic_direct.joint": joint})
    _validate(res)
    m = _el(res)["moduli"]["compressive"]
    pt = {p["test_key"]: p for p in m["direct"]["per_test"]}
    assert m["direct"]["value"] == pt["t1"]["E"]  # 사용자 입력 μ 압축의 직접 E(비트 동일)
    assert m["direct"]["combine"]["used"] == ["t1"]
    assert [(x["test_key"], x["reason"]) for x in m["direct"]["combine"]["excluded"]] == [("t2", "friction_identified")]
    assert {e["body"] for tk, _c, e in calls if tk == "t2"} == {m["direct"]["value"]}
    assert m["joint"] == {"enabled": False, "reason": "mu_input_compression", "bound": None, "E_final": None,
                          "rel_change": None}
    assert "joint" not in res["metadata"]["termination"]["per_stage"]
    assert m["direct"]["friction_update"] is None and m["used_source"] == "direct"
    assert res["slots"][0]["card_blocks"]["elastic"]["youngs_modulus"] == m["direct"]["value"]
    assert res["metadata"]["tests"][1]["friction"]["mode"] == "identify"
    assert all(not k.startswith("body.E") for h in svc.evals for k in h["theta"])


# ======================================================================================
# O-55 (e″) 순위 2 — μ 식별 압축 + 다른 종류 시험(K1)
# ======================================================================================
def _k1_independent(m, mu):
    """E_d,compressive(μ) 독립 계산: run 1개 압축 → E_app·K(μ), K = 1/(1 + 0.7·ν·μ·D₀/h₀)(testspec.md §8.9.4)."""
    E_app = m["direct"]["per_test"][0]["runs"][0]["E_app"]
    return E_app / (1.0 + 0.7 * MAT["nu"] * mu / H27)


def _plastic_passes(svc, fu):
    """history의 plastic 평가를 회차별로 나눔(1회차 평가 수 = passes[0].evaluations)."""
    pl = [h for h in svc.evals if h["stage"] == "plastic"]
    n1 = fu["passes"][0]["evaluations"]
    return pl[:n1], pl[n1:]


def test_o55e_dprime_1_no_friction_correction(tmp_path):
    """① 대리모델 선언(end_friction = false): δ = 0 → plastic 1회, 예약·joint 없음, 경고 없음."""
    spec = _spec(_o27(tmp_path), budget=60)
    svc = G.svc_kin(tmp_path)
    prep = preprocess(spec, svc, with_meshes=False)
    plan = budget_plan(prep, svc.config, 60)
    d_p = len([p for p in prep.space.params if p.stage == "plastic"])
    assert prep.elastic.rank == 2 and (plan.d_joint, plan.joint_reserve) == (0, 0)
    assert plan.recommended == 3 * (d_p + 1) + 2 * 1  # d_e·d_j 항 없음, 체크 2·1
    res = run_calibration(spec, svc)
    m = _el(res)["moduli"]["compressive"]
    fu = m["direct"]["friction_update"]
    assert fu["status"] == "no_friction_correction" and fu["rel_change"] == 0.0 and len(fu["passes"]) == 1
    assert m["used_source"] == "direct" and m["joint"]["reason"] == "config_off"
    ps = res["metadata"]["termination"]["per_stage"]
    assert "joint" not in ps and "phases" not in ps["plastic"]
    assert ps["plastic"]["evaluations"] == len([h for h in svc.evals if h["stage"] == "plastic"])
    assert E.ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE not in _codes(res)


def test_o55e_dprime_2_rerun(tmp_path):
    """② (ⅰ)(ⅲ) 가짜 선언 end_friction = true: E(μ₀)·E(μ̂) 식, |δ| > tol → 2회차 1번(같은 초기점, 압축 케이스 E(μ̂)), 카드 E = E(μ̂)."""
    calls = _spy(G.KinFrictionSpy)
    res, svc, _ = _run(tmp_path, _o27(tmp_path), solver="kin_friction", budget=200)
    _validate(res)
    m = _el(res)["moduli"]["compressive"]
    fu = m["direct"]["friction_update"]
    mu0, mu_hat = fu["mu_initial"]["t2"], fu["mu_identified"]["t2"]
    assert mu0 == 0.1 and fu["status"] == "rerun" and abs(fu["rel_change"]) > fu["tol"] == 0.003
    assert fu["E_initial"] == pytest.approx(_k1_independent(m, mu0), rel=1e-12)
    assert fu["E_identified"] == pytest.approx(_k1_independent(m, mu_hat), rel=1e-12)
    assert fu["rel_change"] == pytest.approx(fu["E_identified"] / fu["E_initial"] - 1, rel=1e-12)
    assert [p["index"] for p in fu["passes"]] == [1, 2] and [p["E"] for p in fu["passes"]] == \
        [fu["E_initial"], fu["E_identified"]]
    p1, p2 = _plastic_passes(svc, fu)
    assert len(p2) == fu["passes"][1]["evaluations"] and p1[0]["theta"] == p2[0]["theta"]  # 같은 초기점
    ps = res["metadata"]["termination"]["per_stage"]
    assert ps["plastic"]["evaluations"] == len(p1) + len(p2) and "phases" not in ps["plastic"]
    assert ps["plastic"]["best_eval_index"] == fu["passes"][1]["best_eval_index"]
    assert all(h["stage_phase"] is None for h in p1 + p2)
    fc = [h["eval_index"] for h in svc.evals if h["stage"] == "friction_check"]
    assert fc and max(fc) < p1[0]["eval_index"]  # 체크는 1회차 전에만
    # 케이스별 E: 굽힘은 두 회차 모두 E_flex, 압축은 1회차 E(μ₀)·2회차 E(μ̂)
    Ef = _el(res)["moduli"]["flexural"]["direct"]["value"]
    ev_t2 = [e["body"] for tk, _c, e in calls if tk == "t2"]
    n_fc = len(fc)
    assert set(ev_t2[n_fc:n_fc + len(p1)]) == {fu["E_initial"]}
    assert set(ev_t2[n_fc + len(p1):n_fc + len(p1) + len(p2)]) == {fu["E_identified"]}
    assert {e["body"] for tk, _c, e in calls if tk == "t1"} == {Ef}
    cards = {c["kind"]: c["card_blocks"]["elastic"]["youngs_modulus"] for c in res["slots"][0]["cards"]}
    assert cards["compressive"] == m["value_final"] == m["direct"]["value"] == fu["E_identified"]
    pt = m["direct"]["per_test"][0]["corrections"]
    assert pt["mu_source"] == "identified_plastic" and pt["mu_used"] == mu_hat
    w = [x for x in res["metadata"]["warnings"] if x["code"] == E.ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE]
    mu_final = res["metadata"]["tests"][1]["friction"]["value"]
    assert len(w) == 1 and w[0]["test_key"] == "t2"
    assert w[0]["context"] == {"mu_identified": mu_final, "mu_initial": 0.1, "mu_in_range": mu_final <= 0.2,
                               "path": "direct", "update_status": "rerun"}
    fcw = [x for x in res["metadata"]["warnings"] if x["code"] == E.ELASTIC_FRICTION_CORRECTED]
    assert fcw and fcw[0]["context"]["mu"] == mu_hat and fcw[0]["context"]["mu_source"] == "identified_plastic"


def test_o55e_dprime_2_within_tol(tmp_path):
    res, svc, _ = _run(tmp_path, _o27(tmp_path), solver="kin_friction", budget=120,
                       cfg={"engine.elastic_direct.friction_update_tol": 0.5})
    m = _el(res)["moduli"]["compressive"]
    fu = m["direct"]["friction_update"]
    assert fu["status"] == "within_tol" and len(fu["passes"]) == 1
    assert m["value_final"] == fu["E_initial"] and m["direct"]["per_test"][0]["corrections"]["mu_source"] == "initial"
    w = [x for x in res["metadata"]["warnings"] if x["code"] == E.ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE]
    assert len(w) == 1 and w[0]["context"]["update_status"] == "within_tol"


def test_o55e_dprime_2_skipped_budget(tmp_path):
    """(ⅳ) 2회차 상한(N − 사용 수 − joint 예약) < 1회차 plastic 사용 수 → 2회차 없음, 카드 E = E(μ₀)."""
    res, svc, _ = _run(tmp_path, _o27(tmp_path), solver="kin_friction", budget=24)
    m = _el(res)["moduli"]["compressive"]
    fu = m["direct"]["friction_update"]
    assert fu["status"] == "skipped_budget" and len(fu["passes"]) == 1
    used = res["metadata"]["termination"]["evaluations"]
    assert 24 - used < fu["passes"][0]["evaluations"]
    assert m["value_final"] == fu["E_initial"] and abs(fu["rel_change"]) > fu["tol"]
    w = [x for x in res["metadata"]["warnings"] if x["code"] == E.ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE]
    assert len(w) == 1 and w[0]["context"]["update_status"] == "skipped_budget"


def test_o55e_dprime_6_warning_assembly_boundary():
    """(ⅵ) 조립 함수: μ̂ 0.2 → in_range true, 0.2 + 1e-9 → false, context 키 집합."""
    a = FZ.identified_approx_warning("t2", 0.2, 0.1, "direct", "rerun")
    b = FZ.identified_approx_warning("t2", 0.2 + 1e-9, 0.1, "direct_joint", "within_tol")
    assert a["code"] == b["code"] == E.ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE and a["test_key"] == "t2"
    assert set(a["context"]) == {"mu_identified", "mu_initial", "mu_in_range", "path", "update_status"}
    assert a["context"]["mu_in_range"] is True and b["context"]["mu_in_range"] is False


def test_o55e_dprime_6_path_direct_joint(tmp_path):
    """(ⅵ) `engine.elastic_direct.joint: on`으로 joint가 압축 E를 바꾸면 `path = direct_joint`."""
    res, svc, _ = _run(tmp_path, _o27(tmp_path), solver="kin_friction", budget=200,
                       cfg={"engine.elastic_direct.joint": "on"})
    m = _el(res)["moduli"]["compressive"]
    w = [x for x in res["metadata"]["warnings"] if x["code"] == E.ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE]
    acc = res["metadata"]["termination"]["per_stage"]["joint"]["accepted"]
    assert m["used_source"] == ("direct_joint" if acc else "direct") and w[0]["context"]["path"] == m["used_source"]
    if acc:
        assert m["value_final"] == m["joint"]["E_final"] and m["joint"]["bound"][0] <= m["value_final"] <= m["joint"]["bound"][1]


@pytest.mark.parametrize("case", ["rank2_recommended", "rank3_recommended", "rank2_recipe_17"])
def test_o55e_dprime_5_recommended_is_not_rank1(tmp_path, case):
    """(ⅴ) 권장값 압축(`recommended_polymer`) + μ 식별 압축 → 순위 1 아님: 굽힘이 있으면 순위 2, 없으면 순위 3. 1.7 재현 설정의
    값 없는 fixed(레시피 fric)도 같은 순위(`friction.source`는 1.7대로 `fixed_request`)."""
    r17 = case.endswith("_17")
    fr_rec = {"mode": "fixed"}
    t_rec = _cyl("t3", tmp_path, hd=1.0, mu=0.05, friction=(fr_rec if r17 else None))
    t_id = _cyl("t2", tmp_path, hd=O24["h_over_D"], mu=0.15, friction={"mode": "identify"}, barrel=True)
    tests = ([G.bending_test("t1", tmp_path, noise=0.0, seed=0)] if case.startswith("rank2") else []) + [t_id, t_rec]
    cfg = {"testspec.compression.friction_default": "identify"} if r17 else {}
    spec = _spec(tests, top_friction={}, slot_kw={"material_class": "polymer"}, budget=80)
    svc = G.svc_kin(tmp_path, cfg)
    prep = preprocess(spec, svc, with_meshes=False)
    t3 = next(t for t in prep.tests if t.key == "t3")
    assert prep.elastic.tests["t3"].mu_class == ("recipe" if r17 else "recommended")
    res = run_calibration(spec, svc)
    m = _el(res)["moduli"]["compressive"]
    tm = {t["test_key"]: t for t in res["metadata"]["tests"]}
    assert tm["t3"]["friction"]["source"] == ("fixed_request" if r17 else "recommended_polymer")
    assert t3.friction is not None
    assert "t3" in m["direct"]["combine"]["used"] and m["joint"]["reason"] != "mu_input_compression"
    if case.startswith("rank2"):
        assert m["direct"]["friction_update"] is not None and m["joint"]["reason"] == "config_off"
    else:
        assert m["direct"]["friction_update"] is None and m["joint"]["reason"] == "friction_identified"


@pytest.mark.parametrize("variant", ["ga", "na", "da_femu", "da_r17"])
def test_o55e_dprime_5_user_input_plus_recommended(tmp_path, variant):
    """(ⅴ) 메인 해석 ③: 사용자 입력 μ 압축 + 권장값 압축 — (가) E = 사용자 입력 시험만, 권장값은 `friction_recommended`,
    (나) + μ 식별 → 순위 1, (다) femu·1.7 재현 설정에서는 ③ 없음."""
    calls = _spy(G.KinNoneSpy)
    t_in = _cyl("t1", tmp_path, hd=1.0, mu=0.1, friction={"mode": "fixed", "value": 0.1})
    t_rec = _cyl("t2", tmp_path, hd=1.5, mu=0.05, friction=({"mode": "fixed"} if variant == "da_r17" else None))
    tests = [t_in, t_rec]
    if variant == "na":
        tests.append(_cyl("t3", tmp_path, hd=O24["h_over_D"], mu=0.15, friction={"mode": "identify"}, barrel=True))
    cfg = {"da_femu": dict(FEMU), "da_r17": {"testspec.compression.friction_default": "identify"}}.get(variant, {})
    res, svc, spec = _run(tmp_path, tests, top_friction={}, slot_kw={"material_class": "polymer"}, budget=60, cfg=cfg)
    _validate(res)
    m = _el(res)["moduli"]["compressive"]
    ex = {x["test_key"]: x["reason"] for x in m["direct"]["combine"]["excluded"]}
    pt = {p["test_key"]: p for p in m["direct"]["per_test"]}
    if variant in ("ga", "na"):
        assert m["direct"]["value"] == pt["t1"]["E"] and m["direct"]["combine"]["used"] == ["t1"]
        assert ex["t2"] == "friction_recommended"
        rec = next(x for x in m["direct"]["combine"]["excluded"] if x["test_key"] == "t2")
        assert rec["E"] == pt["t2"]["E"]
        assert {e["body"] for tk, _c, e in calls if tk == "t2"} == {m["direct"]["value"]}
        assert len(res["slots"][0]["cards"]) == 1 and res["slots"][0]["card_blocks"]["elastic"]["youngs_modulus"] == \
            m["direct"]["value"]
        if variant == "na":
            assert ex["t3"] == "friction_identified" and m["joint"]["reason"] == "mu_input_compression"
            assert {e["body"] for tk, _c, e in calls if tk == "t3"} == {m["direct"]["value"]}
    else:
        assert "friction_recommended" not in ex.values() and set(m["direct"]["combine"]["used"]) == {"t1", "t2"}


def test_o55e_dprime_5_user_input_dropped_by_uncalibrated(tmp_path):
    """(ⅴ)(라) 사용자 입력 μ 압축이 ①(미교정)로 빠지면 ③·② 미적용 — 권장값은 결합에 남고 μ 식별은 순위 2(굽힘 있음)."""
    t_in = _cyl("t1", tmp_path, hd=1.0, mu=0.1, friction={"mode": "fixed", "value": 0.1}, C=0.0)  # 크로스헤드·C 없음
    t_rec = _cyl("t2", tmp_path, hd=1.5, mu=0.05, C=2.0e-8)  # 교정 압축(권장값)
    t_id = _cyl("t3", tmp_path, hd=O24["h_over_D"], mu=0.15, friction={"mode": "identify"}, barrel=True, C=2.0e-8)
    tb = G.bending_test("t0", tmp_path, noise=0.0, seed=0)
    res, svc, _ = _run(tmp_path, [tb, t_in, t_rec, t_id], top_friction={}, slot_kw={"material_class": "polymer"},
                       budget=80)
    m = _el(res)["moduli"]["compressive"]
    ex = {x["test_key"]: x["reason"] for x in m["direct"]["combine"]["excluded"]}
    assert ex == {"t1": "uncalibrated_compression"} and set(m["direct"]["combine"]["used"]) == {"t2", "t3"}
    assert m["direct"]["friction_update"] is not None and m["joint"]["reason"] != "mu_input_compression"


# ======================================================================================
# O-55 (f) 외부 E·(g) 탄성 전용·(h) 초기값·e_by_stage
# ======================================================================================
def test_o55f_fixed_value_is_user_for_all_kinds(tmp_path):
    res, svc, _ = _run(tmp_path, _o27(tmp_path), budget=60, slot_kw={"params": {"E": {"fixed_value": MAT["E"]}}})
    _validate(res)
    el = _el(res)
    assert el["method"] == "direct" and {k: v["used_source"] for k, v in el["moduli"].items()} == \
        {"flexural": "user", "compressive": "user"}
    assert all(v["user"] == {"value": MAT["E"]} and v["direct"]["value"] is not None for v in el["moduli"].values())
    assert all(v["joint"]["reason"] == "external_E" for v in el["moduli"].values())
    cards = res["slots"][0]["cards"]
    assert len(cards) == 1 and cards[0]["kinds"] == ["flexural", "compressive"] and cards[0]["e_source"] == "user"
    assert not set(_codes(res)) & set(ELASTIC5)  # 외부 E의 직접 산정은 기록만(경고 없음)
    assert [a["modulus_kind"] for a in res["artifacts"] if a["kind"] == "card_blocks_json"] == [None]


def test_o55f_matnexus_adopted_per_kind(tmp_path):
    tests = _o27(tmp_path)
    ad = {tests[0].runs[0].run_id: {"result_id": "rf", "value": 2.4e9},
          tests[1].runs[0].run_id: {"result_id": "rc", "value": 2.6e9}}
    spec = dataclasses.replace(_spec(tests, budget=60), elastic={"method": "direct", "method_requested": None, "window": None,
                                                                 "user_window": None, "source": "matnexus_adopted",
                                                                 "adopted": ad})
    calls = _spy(G.KinNoneSpy)
    res = run_calibration(spec, G.svc_kin(tmp_path))
    _validate(res)
    mod = _el(res)["moduli"]
    assert {k: (v["used_source"], v["value_final"]) for k, v in mod.items()} == \
        {"flexural": ("matnexus_adopted", 2.4e9), "compressive": ("matnexus_adopted", 2.6e9)}
    assert all(v["direct"] is not None for v in mod.values())  # 직접 산정은 기록
    assert {tk: {e["body"] for t, _c, e in calls if t == tk} for tk in ("t1", "t2")} == {"t1": {2.4e9}, "t2": {2.6e9}}
    assert [c["card_blocks"]["elastic"]["youngs_modulus"] for c in res["slots"][0]["cards"]] == [2.4e9, 2.6e9]


@pytest.mark.parametrize("case", ["O-4", "O-22"])
def test_o55g_elastic_only_record_evaluation(tmp_path, case):
    if case == "O-4":
        r = GB.run_one("mat001", 0.0, 0, root=tmp_path)
    else:
        r = G.run_o22(0.0, 0, root=tmp_path)
    res = r["res"]
    _validate(res)
    term = res["metadata"]["termination"]
    ps = term["per_stage"]
    assert set(ps) == {"elastic_direct"} and ps["elastic_direct"]["evaluations"] == 0
    assert ps["elastic_direct"]["record_eval_index"] == 0 and term["evaluations"] == 0
    assert term["final_stage"] == "elastic" and term["reason"] in ("budget", "stagnation", "converged", "wall_time")
    m = next(iter(_el(res)["moduli"].values()))
    assert m["joint"]["reason"] == "elastic_only" and m["used_source"] == "direct"
    assert res["slots"][0]["card_blocks"]["elastic"]["youngs_modulus"] == m["direct"]["value"]
    assert {a["kind"] for a in res["artifacts"]} >= {"card_blocks_json", "curve_compare", "history"}
    assert abs(r["E_err"]) <= 0.001


def test_o55h_initial_and_e_by_stage(tmp_path):
    res, svc, spec = _run(tmp_path, _o27(tmp_path), budget=60)
    el = _el(res)
    idp = res["slots"][0]["identified_params"]["E"]
    Ef = el["moduli"]["flexural"]["direct"]["value"]
    assert idp["initial"] == Ef == idp["value"] and idp["stage"] == "elastic"  # 주 카드 종류(첫 시험 = 굽힘)
    eb = {e["kind"]: e for e in res["metadata"]["termination"]["e_by_stage"]}
    assert set(eb) == {"flexural", "compressive"}
    for k, e in eb.items():
        assert e["elastic"] == e["plastic"] == el["moduli"][k]["direct"]["value"] and e["joint"] is None
    assert all(p["stage"] != "elastic" for p in res["metadata"]["identifiability"]["post_fit"])
    femu_prep = preprocess(spec, G.svc_kin(tmp_path / "f", FEMU), with_meshes=False)
    dprep = preprocess(spec, G.svc_kin(tmp_path / "d"), with_meshes=False)
    assert dprep.hints["E0"] == Ef  # E0 힌트 = 주 카드 종류 E_d
    assert {k: v for k, v in dprep.hints.items() if k != "E0"} == {k: v for k, v in femu_prep.hints.items() if k != "E0"}


# ======================================================================================
# O-56 결과 조립 — 여섯 모양·F2·경고
# ======================================================================================
def test_o56_metadata_shapes(tmp_path):
    shapes = {}
    shapes["direct_single"], _, _ = _run(tmp_path / "a", [_cyl("t1", tmp_path / "a", friction={"mode": "fixed", "value": 0.1})],
                                         budget=40)
    shapes["direct_multi"], _, _ = _run(tmp_path / "b", _o27(tmp_path / "b"), budget=40)
    shapes["femu"], _, _ = _run(tmp_path / "c", _o27(tmp_path / "c"), budget=40, cfg=FEMU)
    spec_b, _ = G.o28_spec(tmp_path / "d", budget=30)
    shapes["mode_b"] = run_calibration(spec_b, G._svc(tmp_path / "d"))
    shapes["fallback"], _, _ = _run(tmp_path / "e", [_cyl("t1", tmp_path / "e", friction={"mode": "fixed", "value": 0.1})],
                                    budget=30, slot_kw={"params": {"E": {"lower": 3.0e9, "upper": 2.0e10}}})
    shapes["user"], _, _ = _run(tmp_path / "f", _o27(tmp_path / "f"), budget=30,
                                slot_kw={"params": {"E": {"fixed_value": MAT["E"]}}})
    for name, res in shapes.items():
        _validate(res)
        txt = json.dumps(res)
        assert "ELASTIC_MATNEXUS_MISMATCH" not in txt, name
    assert shapes["mode_b"]["metadata"]["elastic"] == {"method": "femu",
                                                       "not_applicable": {"reason": "mode_b", "test_key": None}, "moduli": {}}
    fe = _el(shapes["femu"])
    assert fe["method"] == "femu" and fe["not_applicable"] is None and fe["fallback"] is None
    assert {k: v["used_source"] for k, v in fe["moduli"].items()} == {"flexural": "fe", "compressive": "fe"}
    assert all(v["fe"]["value"] == shapes["femu"]["slots"][0]["card_blocks"]["elastic"]["youngs_modulus"]
               and v["direct"] is not None and v["joint"] is None for v in fe["moduli"].values())
    assert not set(_codes(shapes["femu"])) & set(E.WARNING_CODES_1_8)  # femu 결과에 1.8 경고 없음
    ex = [c["combine"]["excluded"] for c in (v["direct"] for v in fe["moduli"].values())]
    assert all(x["reason"] != "friction_recommended" for e in ex for x in e)
    fb = _el(shapes["fallback"])
    assert fb["method"] == "femu" and fb["fallback"]["reason"] == "out_of_bounds" and fb["fallback"]["kind"] == "compressive"
    w = [x for x in shapes["fallback"]["metadata"]["warnings"] if x["code"] == E.ELASTIC_DIRECT_FALLBACK]
    assert w and w[-1]["context"]["scope"] == "job" and w[-1]["context"]["reason"] == "out_of_bounds"
    assert "elastic" in shapes["fallback"]["metadata"]["termination"]["per_stage"]  # 1.7 단계로 돌았다
    assert _el(shapes["direct_single"])["primary_kind"] == "compressive"
    assert set(_el(shapes["direct_multi"])["moduli"]) == {"flexural", "compressive"}


def test_o56_quality_warnings_context(tmp_path):
    """run별 `ELASTIC_DIRECT_IMPRECISE`·`ELASTIC_WINDOW_NONLINEAR`의 context 키 집합(임계를 낮춰 발생시킨다)."""
    res, _, _ = _run(tmp_path / "a", [_cyl("t1", tmp_path / "a", friction={"mode": "fixed", "value": 0.1}, noise=0.005,
                                            seed=1)], budget=20, cfg={"engine.elastic_direct.se_rel_warn": 1e-6})
    ws = {w["code"]: w for w in res["metadata"]["warnings"]}
    assert set(ws[E.ELASTIC_DIRECT_IMPRECISE]["context"]) == {"se_rel", "points", "window_rule"}
    assert ws[E.ELASTIC_DIRECT_IMPRECISE]["run_id"] and ws[E.ELASTIC_DIRECT_IMPRECISE]["test_key"] == "t1"
    # 비선형: 창에 항복이 섞이게(응력 띠를 소성까지) — 창은 줄이지 않고 경고만
    res, _, _ = _run(tmp_path / "b", [_cyl("t1", tmp_path / "b", friction={"mode": "fixed", "value": 0.1})], budget=20,
                     cfg={"engine.elastic_direct.stress_band": [0.1, 0.95], "testspec.compression.elastic_window": "stress_band"})
    ws = {w["code"]: w for w in res["metadata"]["warnings"]}
    assert set(ws[E.ELASTIC_WINDOW_NONLINEAR]["context"]) == {"halves_ratio", "se_rel", "window_rule"}
    assert ws[E.ELASTIC_WINDOW_NONLINEAR]["context"]["window_rule"] == "stress_band"


def test_o56_matnexus_record_per_kind(tmp_path):
    """RunRecord.specimen_meta.matnexus_elastic → moduli.<k>.matnexus_adopted(run 시험 종류), traceability elastic_results."""
    tests = _o27(tmp_path)
    rec = {"status": "ok", "declared_status": "none", "result_id": "res-1", "kind": "flexural", "value": 2.2e9,
           "method": "regression", "strain_from": 0.0005, "strain_to": 0.0025, "points": 31, "r2": 0.998, "stale": False,
           "recipe_key": "k", "recipe_revision": 1, "warnings_count": 0, "strain_source": None,
           "declared_poisson_ratio": None, "declared_youngs_modulus": None, "eligible": True, "ineligible_reason": None}
    r0 = dataclasses.replace(tests[0].runs[0], specimen_meta={**dict(tests[0].runs[0].specimen_meta), "matnexus_elastic": rec})
    tests[0] = dataclasses.replace(tests[0], runs=(r0,))
    res, _, _ = _run(tmp_path, tests, budget=30)
    mod = _el(res)["moduli"]
    assert mod["flexural"]["matnexus_adopted"]["value"] == 2.2e9 and mod["compressive"]["matnexus_adopted"] is None
    assert mod["flexural"]["matnexus_adopted"]["runs"][0]["eligible"] is True
    assert mod["flexural"]["used_source"] == "direct"  # 기록만(비교·경고 없음, F2)
    assert res["metadata"]["traceability"]["matnexus"]["elastic_results"] == {r0.run_id: "res-1"}


# ======================================================================================
# O-57 종류별 카드
# ======================================================================================
def test_o57_cards_artifacts_and_render(tmp_path):
    G.KinCardSpy.RENDERED.clear()
    res, svc, _ = _run(tmp_path, _o27(tmp_path), solver="kin_card", budget=60)
    s = res["slots"][0]
    mod = _el(res)["moduli"]
    cards = s["cards"]
    assert [c["kind"] for c in cards] == ["flexural", "compressive"] and [c["primary"] for c in cards] == [True, False]
    assert [c["test_keys"] for c in cards] == [["t1"], ["t2"]]
    for c in cards:  # (b) 카드 E = 그 종류 직접 E(비트 동일), (c) 공통 블록 비트 동일
        assert c["card_blocks"]["elastic"]["youngs_modulus"] == mod[c["kind"]]["direct"]["value"] == mod[c["kind"]]["value_final"]
        assert c["card_blocks"]["table"] == cards[0]["card_blocks"]["table"]
        assert {k: v for k, v in c["card_blocks"]["elastic"].items() if k != "youngs_modulus"} == \
            {k: v for k, v in cards[0]["card_blocks"]["elastic"].items() if k != "youngs_modulus"}
        assert c["card_blocks"]["rate_table"] == cards[0]["card_blocks"]["rate_table"] and c["e_source"] == "direct"
    assert s["card_blocks"] == cards[0]["card_blocks"]  # (d) 1.7 필드 = 주 카드
    arts = [(a["kind"], a["filename"], a["modulus_kind"]) for a in res["artifacts"] if a["kind"].startswith("card")]
    assert arts == [("card_blocks_json", "body_flexural_card_blocks.json", "flexural"),
                    ("card_lsdyna", "body_flexural_card.k", "flexural"),
                    ("card_blocks_json", "body_compressive_card_blocks.json", "compressive"),
                    ("card_lsdyna", "body_compressive_card.k", "compressive")]
    assert [a["modulus_kind"] for a in svc.artifacts if a["kind"].startswith("card")] == [x[2] for x in arts]
    assert all(a["modulus_kind"] is None for a in res["artifacts"] if not a["kind"].startswith("card"))
    rendered = {r["options"]["title"].split()[-1]: r["neutral"] for r in G.KinCardSpy.RENDERED}
    for c in cards:  # (e) render_card 재파싱 E·공통 테이블 ≤1e-6
        nm = rendered[c["kind"]]
        assert abs(nm.elastic.youngs_modulus / c["card_blocks"]["elastic"]["youngs_modulus"] - 1) <= 1e-6
        assert [(r.plastic_strain, r.true_stress) for r in nm.table] == \
            [(r["plastic_strain"], r["true_stress"]) for r in c["card_blocks"]["table"]]
    rt = res["metadata"]["roundtrip"]["per_slot"]
    assert len(rt) == 1  # (f) 주 카드 1회
    js = [a for a in svc.artifacts if a["kind"] == "card_blocks_json"]
    assert all(set(json.loads(Path(a["path"]).read_text(encoding="utf-8"))) == {"elastic", "table", "rate_table"}
               for a in js) and len(js) == 2  # (g) MatNexus 반입 키 집합 = 1.7


@pytest.mark.parametrize("case", ["single", "single_kind_two_tests", "femu", "fixed_value"])
def test_o57_single_card(tmp_path, case):
    if case == "single":
        tests, kw = [_cyl("t1", tmp_path, friction={"mode": "fixed", "value": 0.1})], {}
    elif case == "single_kind_two_tests":
        tests = [_cyl("t1", tmp_path, hd=1.0, friction={"mode": "fixed", "value": 0.1}),
                 _cyl("t2", tmp_path, hd=1.5, friction={"mode": "fixed", "value": 0.1})]
        kw = {}
    elif case == "femu":
        tests, kw = _o27(tmp_path), {"cfg": FEMU}
    else:
        tests, kw = _o27(tmp_path), {"slot_kw": {"params": {"E": {"fixed_value": MAT["E"]}}}}
    res, svc, _ = _run(tmp_path, tests, solver="kin_card", budget=30, **kw)
    cards = res["slots"][0]["cards"]
    assert len(cards) == 1 and cards[0]["primary"] is True and cards[0]["card_blocks"] == res["slots"][0]["card_blocks"]
    assert cards[0]["kinds"] == list(dict.fromkeys(_el(res)["moduli"]))
    assert [(a["filename"], a["modulus_kind"]) for a in res["artifacts"] if a["kind"].startswith("card")] == \
        [("body_card_blocks.json", None), ("body_card.k", None)]


# ======================================================================================
# O-51 변환·보정·운동학 적용 (엔진 경로)
# ======================================================================================
@pytest.mark.parametrize("solver,lateral,friction,shear", [("kin_friction", "poisson", True, True),
                                                           ("kin_none", "incompressible", False, False),
                                                           ("kin_shear", "poisson", False, True)])
def test_o51_kinematics_switch_corrections(tmp_path, solver, lateral, friction, shear):
    spec = _spec(_o27(tmp_path, friction={"mode": "fixed", "value": 0.15}), solver=solver)
    prep = preprocess(spec, G.svc_kin(tmp_path), with_meshes=False)
    es = prep.elastic
    nu = MAT["nu"]
    b = G.F["o27"]["bending"]
    tb, tc = es.tests["t1"].first_ok.conv, es.tests["t2"].first_ok.conv
    want_shear = 1 + 2.4 * (1 + nu) * (b["thickness"] / b["span"]) ** 2
    assert tb.factor == pytest.approx(want_shear if shear else 1.0, abs=1e-12)
    assert tb.corrections["shear_factor"] == (pytest.approx(want_shear, abs=1e-12) if shear else None)
    beta = 0.7 * nu * 0.15 / H27
    assert tc.factor == pytest.approx(1 / (1 + beta) if friction else 1.0, abs=1e-12)
    assert tc.corrections["nu_k"] == (nu if lateral == "poisson" else 0.5)
    assert tc.corrections["friction_beta"] == (pytest.approx(beta, abs=1e-12) if friction else None)
    assert es.tests["t2"].mu_source == "fixed_request" and es.tests["t2"].mu_used == 0.15


def test_o51_mu_sources_and_zero(tmp_path):
    """μ 출처: 공유(share_with → 리더 μ 초기값), 식별 초기값(friction.initial), μ = 0이면 β = 0."""
    t2 = _cyl("t2", tmp_path, hd=1.0, friction={"mode": "identify", "initial": 0.12})
    t3 = _cyl("t3", tmp_path, hd=1.5, friction={"share_with": "t2"})
    t4 = _cyl("t4", tmp_path, hd=1.2, friction={"mode": "fixed", "value": 0.0})
    prep = preprocess(_spec([t2, t3, t4], solver="kin_friction"), G.svc_kin(tmp_path), with_meshes=False)
    es = prep.elastic
    assert (es.tests["t2"].mu_used, es.tests["t2"].mu_source) == (0.12, "initial")
    assert (es.tests["t3"].mu_used, es.tests["t3"].mu_source, es.tests["t3"].mu_param) == (0.12, "shared", "_test.t2.mu")
    c4 = es.tests["t4"].first_ok.conv
    assert c4.corrections["friction_beta"] == 0.0 and c4.factor == 1.0


def test_o51_nu_sources(tmp_path):
    """ν: 카드 → MatNexus 선언(`declared_poisson_ratio`) → 없으면 run 실패 `no_poisson_ratio`(카드 ν 없는 내부 경로)."""
    t = _cyl("t1", tmp_path, friction={"mode": "fixed", "value": 0.1})
    r0 = t.runs[0]
    rd = dataclasses.replace(r0, run_id="t1r_d", specimen_meta={**dict(r0.specimen_meta),
                                                                "matnexus_elastic": {"declared_poisson_ratio": 0.4}})
    t = dataclasses.replace(t, runs=(r0, rd))
    slot = G.slot_input("mat024_coeff", reference={"elastic": {"density": 1200.0}, "table": None})
    spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}), solver=("kin_friction", {}),
                       max_evaluations=30)
    prep = preprocess(spec, G.svc_kin(tmp_path), with_meshes=False)
    runs = {r.run_id: r for r in prep.elastic.tests["t1"].runs}
    assert runs["t1r"].est.fail_reason == "no_poisson_ratio" and not runs["t1r"].est.ok
    assert (runs["t1r_d"].nu, runs["t1r_d"].nu_source) == (0.4, "matnexus_declared") and runs["t1r_d"].est.ok
    w = [x for x in prep.warnings if x["code"] == E.ELASTIC_DIRECT_FALLBACK]
    assert [(x["run_id"], x["context"]) for x in w] == [("t1r", {"scope": "run", "reason": "no_poisson_ratio"})]
    prep2 = preprocess(D.make_spec([t], [G.slot_input("mat024_coeff")], solver=("kin_friction", {}), max_evaluations=30),
                       G.svc_kin(tmp_path), with_meshes=False)
    r2 = {r.run_id: r for r in prep2.elastic.tests["t1"].runs}
    assert (r2["t1r_d"].nu, r2["t1r_d"].nu_source, r2["t1r_d"].nu_declared) == (MAT["nu"], "card", 0.4)


@pytest.mark.parametrize("mu,nu,in_range", [(0.2, 0.38, True), (0.3, 0.38, False), (0.4, 0.38, False), (0.1, 0.49, False)])
def test_o51_friction_corrected_in_range(tmp_path, mu, nu, in_range):
    """`ELASTIC_FRICTION_CORRECTED`(β > 0.005): 검증 범위 밖(μ 0.3·0.4 — 권장 금속·고무류, ν 0.49)도 β를 그대로 적용한 direct E,
    femu 자동 전환 없음(사용자 결정 12-03)."""
    slot_kw = {"reference": D.reference(nu=nu, rho=1200.0)}
    res, _, _ = _run(tmp_path, [_cyl("t1", tmp_path, friction={"mode": "fixed", "value": mu})], solver="kin_friction",
                     budget=20, slot_kw=slot_kw)
    el = _el(res)
    assert el["method"] == "direct" and el["fallback"] is None
    w = [x for x in res["metadata"]["warnings"] if x["code"] == E.ELASTIC_FRICTION_CORRECTED]
    beta = 0.7 * nu * mu / 1.0
    assert len(w) == 1 and w[0]["context"]["in_range"] is in_range
    assert w[0]["context"]["beta"] == pytest.approx(beta, rel=1e-12)
    assert set(w[0]["context"]) == {"beta", "mu", "mu_source", "nu", "aspect_ratio", "in_range"}
    pt = el["moduli"]["compressive"]["direct"]["per_test"][0]
    assert pt["E"] == pytest.approx(pt["E_app"] / (1 + beta), rel=1e-12)


@pytest.mark.parametrize("with_c", [True, False])
def test_o51_compliance_correction_before_origin(tmp_path, with_c):
    """무잡음 선형 굽힘 δ_ch = s + C·F(C = 1.8e-7 m/N): 레시피 C가 있으면 직접 E 오차 ≤1e-9, 레시피 C를 지우면 1/(1 + C·k)."""
    x, F_, _ = GB.curve(0.0, 0, plastic=False)
    man = D.make_manifest(compliance=(GB.C if with_c else None))
    t = D.make_test("t1", [D.make_run("r", x, F_, width=GB.W, thickness=GB.H, span=GB.L)], man,
                    {"kind": "box", "dimensions": {"total_length": GB.TL}}, store_dir=tmp_path)
    spec = D.make_spec([t], [{"slot": "body", "role": "identify", "material_model": "mat001", "reference": D.reference()}])
    prep = preprocess(spec, D.FakeServices(tmp_path, D.make_registry(), Config({})), with_meshes=False)
    E_d = prep.elastic.combined["flexural"].value
    s = x - GB.C * F_
    k = float(np.polyfit(s[1:50], F_[1:50], 1)[0])
    want = 1.0 if with_c else 1.0 / (1.0 + GB.C * k)
    assert abs(E_d / GB.VE / want - 1) <= 1e-9, (E_d / GB.VE, want)


# ======================================================================================
# O-52 (e)(f) 실패 처리·결합(엔진 경로)
# ======================================================================================
@pytest.mark.parametrize("on_failure", ["femu", "error"])
def test_o52e_all_runs_failed_job_failure(tmp_path, on_failure):
    """전 run 실패(카드 ν 없음 + 선언 없음) → 시험 제외 → 결합 대상 0(`no_test`) → femu 전환(1.7 단계) 또는 ELASTIC_DIRECT_FAILED."""
    t = _cyl("t1", tmp_path, friction={"mode": "fixed", "value": 0.1})
    slot = G.slot_input("mat024_coeff", reference={"elastic": {"density": 1200.0}, "table": None})
    spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}), solver=("kin_friction", {}),
                       max_evaluations=30)
    svc = G.svc_kin(tmp_path, {"engine.elastic_direct.on_failure": on_failure})
    if on_failure == "error":
        with pytest.raises(EngineFailure) as ei:
            run_calibration(spec, svc)
        assert ei.value.code == E.ELASTIC_DIRECT_FAILED
        return
    res = run_calibration(spec, svc)
    el = _el(res)
    assert el["method"] == "femu" and el["fallback"] == {"reason": "no_test", "kind": "compressive"}
    assert "elastic" in {h["stage"] for h in svc.evals}
    ctx = [(w.get("run_id"), w["context"]) for w in res["metadata"]["warnings"] if w["code"] == E.ELASTIC_DIRECT_FALLBACK]
    assert ctx == [("t1r", {"scope": "run", "reason": "no_poisson_ratio"}),
                   (None, {"scope": "test", "reason": "all_runs_failed"}),
                   (None, {"scope": "job", "reason": "no_test", "kind": "compressive"})]
    assert el["moduli"]["compressive"]["direct"]["combine"]["excluded"] == [{"test_key": "t1", "reason": "all_runs_failed",
                                                                             "E": None}]


def test_o52f_uncalibrated_excluded_and_unreliable(tmp_path):
    """① 미교정 압축은 같은 종류에 교정 압축이 있을 때만 빠지고, 미교정만 남으면 `COMPRESSION_E_UNRELIABLE`(굽힘 유무 무관)."""
    t1 = _cyl("t1", tmp_path, hd=1.0, friction={"mode": "fixed", "value": 0.1}, C=0.0)
    t2 = _cyl("t2", tmp_path, hd=1.5, friction={"mode": "fixed", "value": 0.1}, C=2.0e-8)
    prep = preprocess(_spec([t1, t2]), G.svc_kin(tmp_path), with_meshes=False)
    c = prep.elastic.combined["compressive"]
    assert c.used == ("t2",) and [(x.test_key, x.reason) for x in c.excluded] == [("t1", "uncalibrated_compression")]
    assert E.COMPRESSION_E_UNRELIABLE not in [w["code"] for w in prep.warnings]
    tb = G.bending_test("t0", tmp_path, noise=0.0, seed=0)
    prep = preprocess(_spec([tb, t1]), G.svc_kin(tmp_path), with_meshes=False)
    assert prep.elastic.combined["compressive"].uncalibrated_only
    assert [w.get("test_key") for w in prep.warnings if w["code"] == E.COMPRESSION_E_UNRELIABLE] == ["t1"]
    assert prep.elastic.combined["flexural"].used == ("t0",)  # 종류가 다른 E는 결합하지 않는다


# ======================================================================================
# B-41 ⑨ preflight·적용 밖 femu 전환
# ======================================================================================
def _explicit(spec, method="direct"):
    return dataclasses.replace(spec, elastic={"method": method, "method_requested": method, "window": None,
                                              "user_window": None, "source": "computed", "adopted": None})


def test_preflight_explicit_direct_unsupported(tmp_path):
    spec_b, _ = G.o28_spec(tmp_path / "b", budget=30)
    iss = [i for i in preflight(_explicit(spec_b), G._svc(tmp_path / "b")) if i.code == E.ELASTIC_METHOD_UNSUPPORTED]
    assert [(i.severity, i.field, dict(i.context)) for i in iss] == [("error", "elastic.method",
                                                                     {"reason": "mode_b", "test_key": None})]
    spec = _spec([_cyl("t1", tmp_path, friction={"mode": "fixed", "value": 0.1})], solver="kin_undeclared")
    iss = [i for i in preflight(_explicit(spec), G.svc_kin(tmp_path)) if i.code == E.ELASTIC_METHOD_UNSUPPORTED]
    assert [dict(i.context) for i in iss] == [{"reason": "kinematics_undeclared", "test_key": None}]
    assert not [i for i in preflight(spec, G.svc_kin(tmp_path)) if i.code == E.ELASTIC_METHOD_UNSUPPORTED]  # 설정 기본
    assert not [i for i in preflight(_explicit(_spec([_cyl("t1", tmp_path, friction={"mode": "fixed", "value": 0.1})])),
                                     G.svc_kin(tmp_path)) if i.severity == "error"]


def test_default_direct_not_applicable_runs_femu(tmp_path):
    """설정 기본 direct: 운동학 미선언은 경고 `ELASTIC_DIRECT_FALLBACK`(kinematics_undeclared) 후 femu, 형상 적용 밖은 경고 없이 femu."""
    res, svc, _ = _run(tmp_path / "k", [_cyl("t1", tmp_path / "k", friction={"mode": "fixed", "value": 0.1})],
                       solver="kin_undeclared", budget=20)
    el = _el(res)
    assert el["method"] == "femu" and el["not_applicable"] == {"reason": "kinematics_undeclared", "test_key": None}
    w = [x for x in res["metadata"]["warnings"] if x["code"] == E.ELASTIC_DIRECT_FALLBACK]
    assert [x["context"] for x in w] == [{"scope": "job", "reason": "kinematics_undeclared"}]
    assert "elastic" in {h["stage"] for h in svc.evals} and el["moduli"]["compressive"]["direct"] is None
    spec_b, _ = G.o28_spec(tmp_path / "b", budget=30)
    prep = preprocess(spec_b, G._svc(tmp_path / "b"), with_meshes=False)
    assert prep.elastic.method == "femu" and prep.elastic.not_applicable == {"reason": "mode_b", "test_key": None}
    assert not [w for w in prep.warnings if w["code"] in E.ELASTIC_WARNING_CODES]


# ======================================================================================
# O-50 직접 E 정확도 (정렬·직접 산정만, FE 평가 없음 — 대리모델 운동학 선언)
# ======================================================================================
def _E_cmp(root, *, hd, mu, strain_max, noise, seed, n=None, curve=None):
    if curve is None:
        t = _cyl("t1", root, hd=hd, mu=mu, strain_max=strain_max, noise=noise, seed=seed, n=n or G.RAW_POINTS,
                 friction={"mode": "fixed", "value": mu})
        E_true = MAT["E"]
    else:
        m = L.MATERIALS[curve[0]]
        c = L.make_curve(curve[0], 0.4, noise, seed, curve[1])
        run = CD.cmp_run("t1r", c["x"], c["F"], dims={"height": c["h0"], "diameter": L.D0})
        man = CD.cmp_manifest(model="axisym", compliance=None, barrel=False)
        t = CD.cmp_test("t1", [run], man, {"kind": "cylinder"}, store_dir=root, friction={"mode": "fixed", "value": L.MU})
        E_true = m["E"]
    prep = preprocess(_spec([t], solver="surrogate_compression"), G._svc(root), with_meshes=False)
    assert prep.elastic.method == "direct" and prep.elastic.kinematics.lateral == "incompressible"
    return prep.elastic.combined["compressive"].value / E_true - 1


def _E_bend(root, model, noise, seed):
    x, F_, _ = GB.curve(noise, seed, plastic=model != "mat001")
    t = D.make_test("t1", [D.make_run("r", x, F_, width=GB.W, thickness=GB.H, span=GB.L)], D.make_manifest(),
                    {"kind": "box", "dimensions": {"total_length": GB.TL}}, store_dir=root)
    spec = D.make_spec([t], [{"slot": "body", "role": "identify", "material_model": model, "reference": D.reference()}])
    prep = preprocess(spec, D.FakeServices(root, D.make_registry(), Config({})), with_meshes=False)
    return prep.elastic.combined["flexural"].value / GB.VE - 1


_CMP = {"O-22": (1.5, 0.1, 0.02), "O-23-1.0": (1.0, 0.1, 0.4), "O-23-1.5": (1.5, 0.1, 0.4), "O-24-0.05": (1.0, 0.05, 0.4),
        "O-24-0.15": (1.0, 0.15, 0.4), "O-24-0.3": (1.0, 0.3, 0.4)}


@pytest.mark.parametrize("name", list(_CMP))
def test_o50_noise_free_compression(tmp_path, name):
    hd, mu, sm = _CMP[name]
    for n in (G.RAW_POINTS, 2000):
        e = _E_cmp(tmp_path, hd=hd, mu=mu, strain_max=sm, noise=0.0, seed=0, n=n)
        assert abs(e) <= 0.001, (name, n, e)


@pytest.mark.parametrize("model", ["mat001", "mat024_table"])
def test_o50_noise_free_bending(tmp_path, model):
    assert abs(_E_bend(tmp_path, model, 0.0, 0)) <= 0.001


@pytest.mark.slow
@pytest.mark.parametrize("name", list(_CMP))
@pytest.mark.parametrize("n", [G.RAW_POINTS, 2000])
def test_o50_compression_distribution(tmp_path, name, n):
    hd, mu, sm = _CMP[name]
    e = np.abs([_E_cmp(tmp_path, hd=hd, mu=mu, strain_max=sm, noise=0.005, seed=s, n=n) for s in G.SEEDS])
    med, mx = (0.005, 0.015) if n == G.RAW_POINTS else (0.0075, 0.020)
    print(f"\nO-50 {name} n={n}: |E| med {np.median(e) * 100:.3f}% max {e.max() * 100:.3f}%")
    assert np.median(e) <= med and e.max() <= mx, e


@pytest.mark.slow
@pytest.mark.parametrize("path,lim", [("raw", (0.005, 0.015)), ("lttb", (0.0075, 0.015))])
def test_o50_polymer_raw_lttb_distribution(tmp_path, path, lim):
    e = np.abs([_E_cmp(tmp_path, hd=None, mu=None, strain_max=None, noise=0.005, seed=s, curve=("polymer", path))
                for s in G.SEEDS])
    print(f"\nO-50 polymer 0.4 {path}: |E| med {np.median(e) * 100:.3f}% max {e.max() * 100:.3f}%")
    assert np.median(e) <= lim[0] and e.max() <= lim[1], e


@pytest.mark.slow
@pytest.mark.parametrize("model", ["mat001", "mat024_table"])
def test_o50_bending_distribution(tmp_path, model):
    e = np.abs([_E_bend(tmp_path, model, 0.005, s) for s in GB.SEEDS])
    print(f"\nO-50 bending {model}: |E| med {np.median(e) * 100:.3f}% max {e.max() * 100:.3f}%")
    assert np.median(e) <= 0.003 and e.max() <= 0.0075, e


# ======================================================================================
# O-54 femu 비트 재현 — v0.7.0(dc5ba33) 지문 대조 (대표 시드 1)
# ======================================================================================
_V070 = json.loads((Path(O54.__file__).with_name("o54_v070.json")).read_text(encoding="utf-8"))["jobs"]


def _o54(name, path):
    fp = O54.fingerprint(name, cfg=dict(O54.REPRO_CFG)) if path == "config" else \
        O54.fingerprint(name, elastic=dict(O54.REQUEST_FEMU))
    ref = _V070[name]
    assert (fp["result"], fp["history"]) == (ref["result"], ref["history"]), (name, path, fp, ref)


@pytest.mark.parametrize("path", ["config", "request"])
@pytest.mark.parametrize("name", ["O-4", "O-22"])
def test_o54_femu_bit_identical_fast(name, path):
    _o54(name, path)


@pytest.mark.slow
@pytest.mark.parametrize("path", ["config", "request"])
@pytest.mark.parametrize("name", [n for n in O54.JOB_NAMES if n not in ("O-4", "O-22")])
def test_o54_femu_bit_identical(name, path):
    """O-54: `engine.elastic_method: femu`(+ 재현 키 10번) / 요청 `elastic.method: "femu"` — 결과 JSON(제외 필드 뺌)·history θ·J·
    단계·상태가 v0.7.0과 비트 동일(지문 `o54_v070.json`, 생성 절차는 `o54_snapshot.py`)."""
    _o54(name, path)


# ======================================================================================
# (N-C 검증 ①) 순위 1은 friction_check 뒤에도 유지 — 체크가 μ 식별 압축의 μ를 고정해도 압축 E는 사용자 입력 μ 압축의 직접 E
# (testspec.md §8.9.9 ②·§8.9.2 첫 행, result.md §4.14 joint.reason 우선순위 — mu_input_compression은 설정보다 앞)
# ======================================================================================
def _rank1_check_fixed(root, *, bending):
    c = G.F["o26"]
    mat = {"E": c["E"], "swift_p": tuple(c["swift"]), "D0": c["D0"], "C": 0.0}
    t_in, _ = G.cyl_test("t1", hd=1.0, mu_true=0.1, strain_max=0.05, noise=0.0, seed=0, root=root, barrel=False,
                         friction={"mode": "fixed", "value": 0.1}, **mat)
    t_id, _ = G.cyl_test("t2", hd=3.0, mu_true=c["mu_true"], strain_max=0.01, noise=0.005, seed=1, root=root,
                         barrel=False, friction={"mode": "identify"}, **mat)  # O-26 (i) — 체크가 μ를 고정
    tests = ([G.bending_test("t0", root, noise=0.0, seed=0, E=c["E"], swift_p=tuple(c["swift"]))] if bending else []) \
        + [t_in, t_id]
    return tests


@pytest.mark.parametrize("bending,joint", [(True, "on"), (False, "on"), (True, "off")],
                         ids=["bending_input_identified_ii_on", "compression_only_ii_on", "bending_default_off"])
def test_rank1_kept_after_friction_check_fixes_mu(tmp_path, bending, joint):
    tests = _rank1_check_fixed(tmp_path, bending=bending)
    spec = _spec(tests, budget=60)
    svc = G.svc_kin(tmp_path, {"engine.elastic_direct.joint": joint})
    assert preprocess(spec, svc, with_meshes=False).elastic.rank == 1
    res = run_calibration(spec, svc)
    tm = {t["test_key"]: t for t in res["metadata"]["tests"]}
    assert tm["t2"]["friction"]["check"]["decision"] == "fixed_insensitive"  # 체크가 μ를 고정한 사례
    m = _el(res)["moduli"]["compressive"]
    assert m["joint"] == {"enabled": False, "reason": "mu_input_compression", "bound": None, "E_final": None,
                          "rel_change": None}
    assert m["used_source"] == "direct" and m["value_final"] == m["direct"]["value"] == \
        next(p["E"] for p in m["direct"]["per_test"] if p["test_key"] == "t1")
    assert all("body.E.compressive" not in h["theta"] and not (not bending and "body.E" in h["theta"]) for h in svc.evals)
    ps = res["metadata"]["termination"]["per_stage"]
    if bending and joint == "on":  # 굽힘 E만 (ii) joint
        assert "joint" in ps and _el(res)["moduli"]["flexural"]["joint"]["reason"] == "config_on"
        assert any("body.E.flexural" in h["theta"] for h in svc.evals if h["stage"] == "joint")
    else:
        assert "joint" not in ps


def test_mode_b_card_e_source_is_null(tmp_path):
    """(N-C 검증 ③) 모드 B: moduli = {} → 카드 `e_source` = null(result.md §2 「moduli.<k>.used_source와 같음」)."""
    spec_b, _ = G.o28_spec(tmp_path, budget=30)
    res = run_calibration(spec_b, G._svc(tmp_path))
    _validate(res)
    assert _el(res)["moduli"] == {}
    assert all(c["e_source"] is None for s in res["slots"] for c in s["cards"])


def test_history_csv_has_direct_joint_E_columns(tmp_path):
    """(N-C 검증 ⑤) direct joint가 푼 종류별 E(`body.E.flexural`·`body.E.compressive`)가 history.csv θ 열에 있다(joint 평가에서만 값)."""
    res, svc, _ = _run(tmp_path, _o27(tmp_path), budget=80, cfg={"engine.elastic_direct.joint": "on"})
    h = next(a for a in svc.artifacts if a["kind"] == "history")
    rows = Path(h["path"]).read_text(encoding="utf-8").splitlines()
    head = rows[0].split(",")
    assert head[-2:] == ["body.E.flexural", "body.E.compressive"]
    joint_rows = [r.split(",") for r in rows[1:] if r.split(",")[1] == "joint"]
    plastic_rows = [r.split(",") for r in rows[1:] if r.split(",")[1] == "plastic"]
    assert joint_rows and all(r[-1] and r[-2] for r in joint_rows) and all(r[-1] == r[-2] == "" for r in plastic_rows)
    res1, svc1, _ = _run(tmp_path / "s", [_cyl("t1", tmp_path / "s", friction={"mode": "fixed", "value": 0.1})], budget=60,
                         cfg={"engine.elastic_direct.joint": "on"})
    h1 = next(a for a in svc1.artifacts if a["kind"] == "history")
    assert Path(h1["path"]).read_text(encoding="utf-8").splitlines()[0].split(",")[-1] == "body.E"  # 단일 종류 = 1.7 이름
