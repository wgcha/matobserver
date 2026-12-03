"""B-42 (1.8) MatNexus 채택 탄성률·선언 물성 조회 (api.md §4.5.3).

기록 픽스처 `tests/fixtures/matnexus/processing/`(공개 API `ProcessingResultOut[]`·`ProcessingScalarOut[]` 응답 모양만)와 대역 서버
(be_support.FakeMatNexus)로 (a)–(n)을 본다. 저장된 run(`inputs/runs/<run_id>.json`)의 `specimen_meta.matnexus_elastic` 과
해석된 요청(`request.json` — `request_hash`)·400 `ELASTIC_SOURCE_UNAVAILABLE`·502 를 확인한다.
"""

from __future__ import annotations

import copy
import json

import pytest

from be_support import (COMP_RUN_ID, FRICTION_17, RECIPE_REF, RUN_ID, SLOT_ANY, build_env, calibration_body, compression_manifest,
                        error_codes, inline_run, load_processing, mn_body, patch_recipe_manifest)
from matobserver.matnexus import elastic_reference as ER
from matobserver.recipes.repository import unlock_tree

ADOPT_F = "a1a1a1a1-0000-4000-8000-0000000000f1"
ADOPT_C = "a1a1a1a1-0000-4000-8000-0000000000c1"
SOURCE_CTX_KEYS = {"reason", "result_id", "method", "points", "strain_source"}
RES = "/api/processing/results"
INP = "/api/processing/inputs"


def saved_run(e, job_id, run_id):
    p = e.ctx.artifacts.work_root("job", job_id) / "inputs" / "runs" / f"{run_id}.json"
    return json.loads(p.read_text(encoding="utf-8"))


def saved_request(e, job_id):
    return json.loads((e.ctx.artifacts.work_root("job", job_id) / "inputs" / "request.json").read_text(encoding="utf-8"))


def meta_of(e, r, run_id=RUN_ID):
    assert r.status_code == 201, r.text
    return saved_run(e, r.json()["job_id"], run_id)["specimen_meta"]["matnexus_elastic"]


def adopt(e, run_id, result_id, results, inputs="inputs_declared"):
    e.mn.runs[run_id]["adopted_result_id"] = result_id
    e.mn.processing_results[run_id] = load_processing(results)
    if inputs:
        e.mn.processing_inputs[run_id] = load_processing(inputs)


#: 굽힘 잡 솔버 = 탄성 운동학을 선언한 대리모델(lsdyna 선언은 N-D) — matnexus_adopted 는 직접 산정 가능 잡에서만(⑧)
BEND_SOLVER = {"engine.default_solver": "surrogate_beam"}


@pytest.fixture
def fenv(tmp_path):
    e = build_env(tmp_path, config_over=BEND_SOLVER)
    e.activate_recipe()
    e.mn.runs[RUN_ID] = copy.deepcopy(e.mn.runs[RUN_ID])
    yield e
    e.client.close()
    unlock_tree(tmp_path / "data" / "recipes")


@pytest.fixture
def cenv(tmp_path):
    """압축 MatNexus run(축대칭 대역 레시피). μ 는 1.7 규칙(시험이 μ 를 명시) — 이 파일은 탄성 대조값 시험."""
    e = build_env(tmp_path, extra_plugins=True, config_over=FRICTION_17)
    e.activate_recipe()
    patch_recipe_manifest(e, RECIPE_REF, compression_manifest)
    e.mn.runs[COMP_RUN_ID] = copy.deepcopy(e.mn.runs[COMP_RUN_ID])
    yield e
    e.client.close()
    unlock_tree(tmp_path / "data" / "recipes")


def cmp_body(**over):
    b = calibration_body(test_type="compression", geometry={"kind": "auto"}, solver="axisym_solver",
                         materials={"mode": "A", "slots": [SLOT_ANY]}, friction={"mode": "fixed", "value": 0.1})
    b.pop("inline_runs")
    b["test_run_ids"] = [COMP_RUN_ID]
    b.update(over)
    return b


# ---------------------------------------------------------------- (a) 굽힘 채택 결과 필드 전부
def test_a_flexural_adopted_chord_record_fields(fenv):
    adopt(fenv, RUN_ID, ADOPT_F, "results_flexural_chord")
    m = meta_of(fenv, fenv.post_job(mn_body()))
    assert set(m) == set(ER.RECORD_KEYS) | {"eligible", "ineligible_reason"}
    assert m == {
        "status": "ok", "declared_status": "ok", "result_id": ADOPT_F, "kind": "flexural", "value": 2.30e9, "method": "chord",
        "strain_from": 0.0005, "strain_to": 0.0025, "points": 2, "r2": None, "stale": False, "recipe_key": "flexural-default",
        "recipe_revision": 3, "warnings_count": 1, "strain_source": None, "declared_poisson_ratio": 0.38,
        "declared_youngs_modulus": 2.4e9, "eligible": False, "ineligible_reason": "method",  # (d) 기본 현: ④ 가 ⑤ 보다 먼저
    }
    assert fenv.mn.count(RES) == 1 and fenv.mn.count(INP) == 1


# ---------------------------------------------------------------- (b) 채택 없음
def test_b_not_adopted_means_no_result_call(fenv):
    fenv.mn.processing_inputs[RUN_ID] = load_processing("inputs_declared_E_only")
    m = meta_of(fenv, fenv.post_job(mn_body()))
    assert m["status"] == "none" and m["result_id"] is None and m["value"] is None and m["ineligible_reason"] == "not_adopted"
    assert m["declared_status"] == "ok" and m["declared_poisson_ratio"] is None and m["declared_youngs_modulus"] == 2.4e9
    assert fenv.mn.count(RES) == 0 and fenv.mn.count(INP) == 1


# ---------------------------------------------------------------- (c) 압축 변형 원천
def test_c_compression_auto_source_follows_run_channels(cenv):
    adopt(cenv, COMP_RUN_ID, ADOPT_C, "results_compression_auto")
    m = meta_of(cenv, cenv.post_job(cmp_body()), COMP_RUN_ID)
    assert m["kind"] == "compressive" and m["strain_source"] == "strain" and m["value"] == 2.05e9 and m["eligible"] is True
    r = cenv.post_job(cmp_body(elastic={"source": "matnexus_adopted"}))
    assert r.status_code == 201, r.text
    # 채널에 strain 이 없으면 auto = displacement(크로스헤드) -> 출처 조건 ⑥ 위반
    cenv.mn.runs[COMP_RUN_ID]["channels"] = ["time", "displacement", "force"]
    m = meta_of(cenv, cenv.post_job(cmp_body()), COMP_RUN_ID)
    assert m["strain_source"] == "displacement" and m["ineligible_reason"] == "crosshead_strain"
    r = cenv.post_job(cmp_body(elastic={"source": "matnexus_adopted"}))
    assert r.status_code == 400 and error_codes(r) == ["ELASTIC_SOURCE_UNAVAILABLE"], r.text
    d = r.json()["error"]["details"][0]
    assert d["run_id"] == COMP_RUN_ID and d["test_key"] == "t1"
    assert d["context"] == {"reason": "crosshead_strain", "result_id": ADOPT_C, "method": "regression", "points": 30,
                            "strain_source": "displacement"}


def test_c_explicit_engineering_source_option(cenv):
    res = load_processing("results_compression_auto")
    res[0]["steps"][0]["options"] = {"source": "displacement"}
    cenv.mn.runs[COMP_RUN_ID]["adopted_result_id"] = ADOPT_C
    cenv.mn.processing_results[COMP_RUN_ID] = res
    m = meta_of(cenv, cenv.post_job(cmp_body()), COMP_RUN_ID)
    assert m["strain_source"] == "displacement" and m["ineligible_reason"] == "crosshead_strain"


# ---------------------------------------------------------------- (d)(e)(f) 방법·낡음·탄성률 키
@pytest.mark.parametrize("method,points,ok,why", [
    (None, 40, False, "method"),  # 굽힘 기본 chord
    ("chord", 2, False, "method"),  # ④ 가 ⑤ 보다 먼저
    ("secant", 40, False, "method"),
    ("regression", 40, True, None), ("tangent", 5, True, None), ("stress_window", 7, True, None),
    ("regression", 4, False, "too_few_points"),
])
def test_d_method_and_points(fenv, method, points, ok, why):
    res = load_processing("results_flexural_regression")
    res[0]["steps"][0]["options"] = {} if method is None else {"method": method}
    for s in res[0]["scalars"]:
        if s["key"] == "flexural_modulus_points":
            s["value"] = points
    fenv.mn.runs[RUN_ID]["adopted_result_id"] = ADOPT_F
    fenv.mn.processing_results[RUN_ID] = res
    m = meta_of(fenv, fenv.post_job(mn_body()))
    assert m["method"] == (method or "chord") and (m["eligible"], m["ineligible_reason"]) == (ok, why)


def test_e_stale(fenv):
    adopt(fenv, RUN_ID, ADOPT_F, "results_flexural_regression")
    fenv.mn.processing_results[RUN_ID][0]["stale"] = True
    m = meta_of(fenv, fenv.post_job(mn_body()))
    assert m["stale"] is True and m["ineligible_reason"] == "stale"
    r = fenv.post_job(mn_body(elastic={"source": "matnexus_adopted"}))
    assert r.status_code == 400 and r.json()["error"]["details"][0]["context"]["reason"] == "stale"


def test_f_no_modulus_key(fenv):
    adopt(fenv, RUN_ID, ADOPT_F, "results_flexural_regression")
    sc = fenv.mn.processing_results[RUN_ID][0]["scalars"]
    fenv.mn.processing_results[RUN_ID][0]["scalars"] = [s for s in sc if s["key"] != "flexural_modulus"]
    m = meta_of(fenv, fenv.post_job(mn_body()))
    assert m["status"] == "no_modulus" and m["value"] is None and m["ineligible_reason"] == "no_modulus"
    r = fenv.post_job(mn_body(elastic={"source": "matnexus_adopted"}))
    assert r.status_code == 400 and r.json()["error"]["details"][0]["context"]["reason"] == "no_modulus"


# ---------------------------------------------------------------- (g) 처리 결과 조회 실패
@pytest.mark.parametrize("mode", ["5xx", "timeout", "401", "403", "404", "422"])
def test_g_result_lookup_failure_is_harmless_unless_adopted_source(fenv, mode):
    adopt(fenv, RUN_ID, ADOPT_F, "results_flexural_regression")
    fenv.mn.path_modes[RES] = mode
    r = fenv.post_job(mn_body())
    m = meta_of(fenv, r)
    assert m["status"] == "failed" and m["value"] is None and m["declared_status"] == "ok"
    assert not [w for w in r.json()["warnings"] if w["code"].startswith("ELASTIC")]
    r = fenv.post_job(mn_body(elastic={"source": "matnexus_adopted"}))
    if mode in ("5xx", "timeout", "401", "403"):  # 전송 실패·인증 실패(서버 자격 문제) -> 502 (api.md §4.5.3·§7.2)
        assert r.status_code == 502 and r.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    else:  # 처리 결과 없음(404·인증 밖 4xx) -> ② not_adopted
        assert r.status_code == 400 and r.json()["error"]["details"][0]["context"]["reason"] == "not_adopted"


# ---------------------------------------------------------------- (h) matnexus_adopted 해석·위반
def test_h_adopted_source_goes_into_request_hash(fenv):
    adopt(fenv, RUN_ID, ADOPT_F, "results_flexural_regression")
    r1 = fenv.post_job(mn_body(elastic={"source": "matnexus_adopted"}))
    assert r1.status_code == 201, r1.text
    req = saved_request(fenv, r1.json()["job_id"])
    assert req["elastic"] == {"method": "direct", "method_requested": None, "window": None, "user_window": None,
                              "source": "matnexus_adopted", "adopted": {RUN_ID: {"result_id": ADOPT_F, "value": 2.24e9}}}
    spec = fenv.ctx.store.get_job(r1.json()["job_id"])
    h1 = spec["request_hash"]
    # 같은 요청 -> 같은 해시
    r2 = fenv.post_job(mn_body(elastic={"source": "matnexus_adopted"}))
    assert fenv.ctx.store.get_job(r2.json()["job_id"])["request_hash"] == h1
    # 채택 결과가 바뀌면 해시가 바뀐다
    new_id = "a1a1a1a1-0000-4000-8000-0000000000f9"
    fenv.mn.processing_results[RUN_ID][0]["id"] = new_id
    fenv.mn.runs[RUN_ID]["adopted_result_id"] = new_id
    r3 = fenv.post_job(mn_body(elastic={"source": "matnexus_adopted"}))
    assert fenv.ctx.store.get_job(r3.json()["job_id"])["request_hash"] != h1
    assert saved_request(fenv, r3.json()["job_id"])["elastic"]["adopted"] == {RUN_ID: {"result_id": new_id, "value": 2.24e9}}
    # computed(기본)에는 adopted 가 null 이고 해석된 요청이 다르다
    r4 = fenv.post_job(mn_body())
    assert saved_request(fenv, r4.json()["job_id"])["elastic"]["adopted"] is None


def test_h_violation_per_run_and_job_level(fenv):
    # ② 채택 없음: run 마다 1건, run_id·context 키 집합
    r = fenv.post_job(mn_body(elastic={"source": "matnexus_adopted"}))
    assert r.status_code == 400 and error_codes(r) == ["ELASTIC_SOURCE_UNAVAILABLE"]
    d = r.json()["error"]["details"][0]
    assert d["run_id"] == RUN_ID and set(d["context"]) == SOURCE_CTX_KEYS
    assert d["context"] == {"reason": "not_adopted", "result_id": None, "method": None, "points": None, "strain_source": None}
    # inline run -> ① inline_run
    r = fenv.post_job(calibration_body(elastic={"source": "matnexus_adopted"}))
    d = r.json()["error"]["details"][0]
    assert r.status_code == 400 and d["code"] == "ELASTIC_SOURCE_UNAVAILABLE" and d["context"]["reason"] == "inline_run"
    assert d["run_id"] == "inline:spec01" and set(d["context"]) == SOURCE_CTX_KEYS
    # ⑧ fixed_value 와 함께 -> 잡 단위(run_id 없음), 조회 전 판정
    adopt(fenv, RUN_ID, ADOPT_F, "results_flexural_regression")
    n = fenv.mn.count(RES)
    body = mn_body(elastic={"source": "matnexus_adopted"})
    body["materials"]["slots"][0]["params"] = {"E": {"fixed_value": 2.0e9}}
    r = fenv.post_job(body)
    (d,) = r.json()["error"]["details"]
    assert r.status_code == 400 and d["code"] == "ELASTIC_SOURCE_UNAVAILABLE" and "run_id" not in d
    assert d["context"] == {"reason": "conflicts_fixed_value", "result_id": None, "method": None, "points": None,
                            "strain_source": None}
    assert fenv.mn.count(RES) == n  # 조회하지 않았다


def test_h_two_runs_each_reported(fenv):
    second = "6f1c2a3b-0000-4000-8000-000000000002"
    fenv.mn.runs[second] = dict(copy.deepcopy(fenv.mn.runs[RUN_ID]), id=second)
    adopt(fenv, RUN_ID, ADOPT_F, "results_flexural_regression")
    fenv.mn.runs[second]["adopted_result_id"] = "a1a1a1a1-0000-4000-8000-0000000000f2"
    res = load_processing("results_flexural_chord")
    res[1]["id"] = "a1a1a1a1-0000-4000-8000-0000000000f2"
    fenv.mn.processing_results[second] = res
    r = fenv.post_job(mn_body(test_run_ids=[RUN_ID, second], elastic={"source": "matnexus_adopted"}))
    assert r.status_code == 400
    (d,) = r.json()["error"]["details"]  # 첫 run 은 충족, 둘째 run 만 위반
    assert d["run_id"] == second and d["context"]["reason"] == "method" and d["context"]["points"] == 2


# ---------------------------------------------------------------- (i) 선언 물성
def test_i_declared_properties(fenv):
    fenv.mn.processing_inputs[RUN_ID] = load_processing("inputs_declared")
    m = meta_of(fenv, fenv.post_job(mn_body()))
    assert (m["declared_status"], m["declared_poisson_ratio"], m["declared_youngs_modulus"]) == ("ok", 0.38, 2.4e9)
    fenv.mn.processing_inputs[RUN_ID] = [x for x in load_processing("inputs_declared") if x["source"] != "declared"]
    m = meta_of(fenv, fenv.post_job(mn_body()))
    assert (m["declared_status"], m["declared_poisson_ratio"], m["declared_youngs_modulus"]) == ("none", None, None)


# ---------------------------------------------------------------- (j) 끔
def test_j_fetch_disabled(tmp_path):
    e = build_env(tmp_path, config_over={"matnexus.elastic_reference_fetch": False, **BEND_SOLVER})
    try:
        e.activate_recipe()
        e.mn.runs[RUN_ID]["adopted_result_id"] = ADOPT_F
        m = meta_of(e, e.post_job(mn_body()))
        assert m["status"] == "disabled" and m["declared_status"] == "disabled" and m["eligible"] is False
        assert e.mn.count("/api/processing") == 0
        # 출처로 쓰려는 요청은 설정과 무관하게 조회한다(값이 있어야 쓸 수 있다)
        e.mn.processing_results[RUN_ID] = load_processing("results_flexural_regression")
        r = e.post_job(mn_body(elastic={"source": "matnexus_adopted"}))
        assert r.status_code == 201, r.text
        assert e.mn.count(RES) == 1
    finally:
        e.client.close()
        unlock_tree(tmp_path / "data" / "recipes")


# ---------------------------------------------------------------- (k) fetched_hash 불변·모드 B 조회 없음
def test_k_fetched_hash_unchanged_and_mode_b_not_queried(fenv):
    j0 = fenv.post_job(mn_body()).json()["job_id"]
    h0 = saved_run(fenv, j0, RUN_ID)["fetched_hash"]
    adopt(fenv, RUN_ID, ADOPT_F, "results_flexural_chord")
    j1 = fenv.post_job(mn_body()).json()["job_id"]
    assert saved_run(fenv, j1, RUN_ID)["fetched_hash"] == h0
    n = len(fenv.mn.calls)
    body = mn_body()
    body["materials"]["mode"] = "B"
    r = fenv.post_job(body)
    assert r.status_code == 201, r.text
    assert "matnexus_elastic" not in saved_run(fenv, r.json()["job_id"], RUN_ID)["specimen_meta"]
    assert not [p for _, p in fenv.mn.calls[n:] if p.startswith("/api/processing")]
    assert saved_run(fenv, r.json()["job_id"], RUN_ID)["fetched_hash"] == h0


# ---------------------------------------------------------------- (l) 값의 종류 = run 시험 종류
def test_l_kind_follows_run_test_type(fenv, cenv):
    adopt(fenv, RUN_ID, ADOPT_F, "results_flexural_chord")  # 원소에 compressive_modulus 도 있다 -> 무시
    m = meta_of(fenv, fenv.post_job(mn_body()))
    assert m["kind"] == "flexural" and m["value"] == 2.30e9 and m["points"] == 2
    adopt(cenv, COMP_RUN_ID, ADOPT_C, "results_compression_auto")  # 원소에 flexural_modulus 도 있다 -> 무시
    m = meta_of(cenv, cenv.post_job(cmp_body()), COMP_RUN_ID)
    assert m["kind"] == "compressive" and m["value"] == 2.05e9 and m["points"] == 30


# ---------------------------------------------------------------- (m) femu + matnexus_adopted
def test_m_femu_with_adopted_source_is_400_without_lookups(fenv, tmp_path):
    adopt(fenv, RUN_ID, ADOPT_F, "results_flexural_regression")
    fenv.mn.path_modes["/api/processing"] = "5xx"  # 조회했다면 502
    r = fenv.post_job(mn_body(elastic={"method": "femu", "source": "matnexus_adopted"}))
    assert r.status_code == 400
    (d,) = r.json()["error"]["details"]
    assert d["code"] == "ELASTIC_SOURCE_UNAVAILABLE" and "run_id" not in d and d["context"]["reason"] == "method_femu"
    assert d["field"] == "elastic.source"
    assert fenv.mn.count("/api/processing") == 0
    e = build_env(tmp_path / "femu", config_over={"engine.elastic_method": "femu", **BEND_SOLVER})  # 설정 femu
    try:
        e.activate_recipe()
        adopt(e, RUN_ID, ADOPT_F, "results_flexural_regression")
        e.mn.path_modes["/api/processing"] = "5xx"
        r = e.post_job(mn_body(elastic={"source": "matnexus_adopted"}))
        assert r.status_code == 400 and r.json()["error"]["details"][0]["context"]["reason"] == "method_femu"
        assert e.mn.count("/api/processing") == 0
        r = e.post_job(mn_body(elastic={"method": "direct", "source": "matnexus_adopted"}))  # 요청 direct 가 설정보다 우선
        assert r.status_code == 502  # 이제 조회한다(처리 결과 5xx)
    finally:
        e.client.close()
        unlock_tree(tmp_path / "femu" / "data" / "recipes")


def test_m_mode_b_with_adopted_source_is_not_applicable(fenv):
    body = mn_body(elastic={"source": "matnexus_adopted"})
    body["materials"]["mode"] = "B"
    r = fenv.post_job(body)
    assert r.status_code == 400 and r.json()["error"]["details"][0]["context"]["reason"] == "not_applicable"
    assert fenv.mn.count("/api/processing") == 0


# ---------------------------------------------------------------- (n) 처리 결과·입력 상태 독립
def test_n_result_and_input_status_are_independent(fenv):
    adopt(fenv, RUN_ID, ADOPT_F, "results_flexural_regression")
    fenv.mn.path_modes[INP] = "5xx"
    m = meta_of(fenv, fenv.post_job(mn_body()))
    assert (m["status"], m["value"], m["declared_status"]) == ("ok", 2.24e9, "failed")
    assert m["declared_poisson_ratio"] is None and m["declared_youngs_modulus"] is None
    r = fenv.post_job(mn_body(elastic={"source": "matnexus_adopted"}))  # 입력 조회 실패는 출처 선택을 막지 않는다
    assert r.status_code == 201, r.text
    fenv.mn.path_modes = {RES: "timeout"}
    m = meta_of(fenv, fenv.post_job(mn_body()))
    assert (m["status"], m["value"], m["declared_status"], m["declared_youngs_modulus"]) == ("failed", None, "ok", 2.4e9)


def test_inline_runs_have_no_record(fenv):
    r = fenv.post_job(calibration_body(inline_runs=[inline_run()]))
    assert r.status_code == 201
    run = saved_run(fenv, r.json()["job_id"], "inline_spec01")
    assert "matnexus_elastic" not in run["specimen_meta"] and fenv.mn.count("/api/processing") == 0


# ---------------------------------------------------------------- ⑧ not_applicable: ⑤ 전, 요청·레지스트리 정보만, 조회 0회
def _not_applicable(e, r):
    assert r.status_code == 400, r.text
    (d,) = [x for x in r.json()["error"]["details"] if x["code"] == "ELASTIC_SOURCE_UNAVAILABLE"]
    assert "run_id" not in d and d["field"] == "elastic.source"
    assert d["context"] == {"reason": "not_applicable", "result_id": None, "method": None, "points": None, "strain_source": None}
    assert e.mn.count("/api/processing") == 0  # 처리 결과·입력 조회 0회


def test_8_compression_extensometer_is_not_applicable_without_lookup(cenv):
    adopt(cenv, COMP_RUN_ID, ADOPT_C, "results_compression_auto")  # 조회했다면 채택 조건을 만족하는 run
    assert cenv.post_job(cmp_body(elastic={"source": "matnexus_adopted"})).status_code == 201  # 압축계(strain) — 적용
    n = cenv.mn.count("/api/processing")
    cenv.mn.calls.clear()
    r = cenv.post_job(cmp_body(elastic={"source": "matnexus_adopted"}, extensometer={"gauge_length": 0.01}))
    _not_applicable(cenv, r)
    assert n > 0


def test_8_unsupported_geometry_solver_and_dynamic(cenv, monkeypatch):
    adopt(cenv, COMP_RUN_ID, ADOPT_C, "results_compression_auto")
    cenv.mn.calls.clear()
    frustum = {"kind": "frustum", "height": 0.018, "top_diameter": 0.010, "bottom_diameter": 0.012}
    _not_applicable(cenv, cenv.post_job(cmp_body(elastic={"source": "matnexus_adopted"}, geometry=frustum)))  # (b) geometry
    _not_applicable(cenv, cenv.post_job(cmp_body(elastic={"source": "matnexus_adopted"}, solver="undeclared_solver")))  # (c)
    from be_support import FakeCompressionSpec

    monkeypatch.setattr(FakeCompressionSpec, "elastic_support", None)  # 1.7 TestSpec(탄성 직접 산정 메서드 없음) -> test_type
    _not_applicable(cenv, cenv.post_job(cmp_body(elastic={"source": "matnexus_adopted"})))
    monkeypatch.undo()
    patch_recipe_manifest(cenv, RECIPE_REF, lambda m: dict(m, analysis_mode="dynamic"))  # (d) 레시피 analysis_mode
    _not_applicable(cenv, cenv.post_job(cmp_body(elastic={"source": "matnexus_adopted"})))


def test_8_order_femu_before_not_applicable_before_fixed_value(cenv):
    b = cmp_body(elastic={"method": "femu", "source": "matnexus_adopted"}, extensometer={"gauge_length": 0.01})
    b["materials"]["slots"] = [dict(SLOT_ANY, params={"E": {"fixed_value": 2e9}})]
    reason = lambda r: [x for x in r.json()["error"]["details"] if x["code"] == "ELASTIC_SOURCE_UNAVAILABLE"][0]["context"]["reason"]  # noqa: E731
    assert reason(cenv.post_job(b)) == "method_femu"
    b["elastic"] = {"source": "matnexus_adopted"}
    assert reason(cenv.post_job(b)) == "not_applicable"
    b.pop("extensometer")
    assert reason(cenv.post_job(b)) == "conflicts_fixed_value"
    assert cenv.mn.count("/api/processing") == 0


# ---------------------------------------------------------------- E3 결합 대상 U_k 정적 근사 ②③ (testspec.md §8.9.9)
RUN_B = "6f1c2a3b-0000-4000-8000-0000000000cb"


@pytest.fixture
def ukenv(tmp_path):
    """1.8 기본 μ(입력·권장값) 압축 환경: COMP_RUN_ID = 채택 충족, RUN_B = 채택 없음(② not_adopted)."""
    e = build_env(tmp_path, extra_plugins=True)
    e.activate_recipe()
    patch_recipe_manifest(e, RECIPE_REF, compression_manifest)
    base = e.mn.runs[COMP_RUN_ID]
    e.mn.runs[COMP_RUN_ID] = copy.deepcopy(base)
    e.mn.runs[RUN_B] = dict(copy.deepcopy(base), id=RUN_B)
    e.mn.instrument_dims[RUN_B] = e.mn.instrument_dims[COMP_RUN_ID]
    for ch in ("displacement", "strain", "time"):
        e.mn.curves[(ch, "force", RUN_B)] = e.mn.curves[(ch, "force", COMP_RUN_ID)]
    adopt(e, COMP_RUN_ID, ADOPT_C, "results_compression_auto")
    yield e
    e.client.close()
    unlock_tree(tmp_path / "data" / "recipes")


def uk_body(t2_friction):
    def t(key, run, friction):
        x = {"test_key": key, "test_type": "compression", "recipe": RECIPE_REF, "geometry": {"kind": "auto"}, "test_run_ids": [run]}
        if friction is not None:
            x["friction"] = friction
        return x

    return {"schema_version": "1.8", "solver": "axisym_solver", "budget": {"max_evaluations": 20},
            "materials": {"mode": "A", "slots": [dict(SLOT_ANY, material_class="metal")]},
            "elastic": {"source": "matnexus_adopted"},
            "tests": [t("c1", COMP_RUN_ID, {"mode": "fixed", "value": 0.1}), t("c2", RUN_B, t2_friction)]}


@pytest.mark.parametrize("t2_friction,why", [
    ({"mode": "identify"}, "② μ 식별 압축은 사용자 입력 μ 압축이 있으면 결합에서 빠진다"),
    (None, "③ 권장값 압축(μ 생략 + 슬롯 metal)은 사용자 입력 μ 압축이 있으면 결합에서 빠진다"),
])
def test_uk_excluded_tests_need_not_satisfy_source_conditions(ukenv, t2_friction, why):
    r = ukenv.post_job(uk_body(t2_friction))
    assert r.status_code == 201, (why, r.text)
    req = saved_request(ukenv, r.json()["job_id"])
    assert req["elastic"]["adopted"] == {COMP_RUN_ID: {"result_id": ADOPT_C, "value": 2.05e9}}  # 빠진 시험의 run 은 없다


def test_uk_without_user_input_mu_all_tests_must_satisfy(ukenv):
    """사용자 입력 μ 압축이 없으면(권장값 + μ 식별) ②③ 을 적용하지 않는다 — 두 시험의 모든 run 이 조건을 만족해야 한다."""
    b = uk_body({"mode": "identify"})
    b["tests"][0].pop("friction")  # c1 = 권장값 압축
    r = ukenv.post_job(b)
    assert r.status_code == 400, r.text
    (d,) = r.json()["error"]["details"]
    assert d["code"] == "ELASTIC_SOURCE_UNAVAILABLE" and d["run_id"] == RUN_B and d["test_key"] == "c2"
    assert d["context"]["reason"] == "not_adopted"


@pytest.mark.parametrize("elastic,slot_over,reason", [
    ({"method": "femu", "source": "matnexus_adopted"}, {}, "method_femu"),
    ({"source": "matnexus_adopted"}, {"params": {"E": {"fixed_value": 2e9}}}, "conflicts_fixed_value"),
])
def test_8_violation_is_400_without_any_matnexus_call_even_if_down(fenv, elastic, slot_over, reason):
    """api.md §4.5.3(9efe547): ⑧ 위반이면 ⑤ 의 MatNexus 조회(시험 데이터 run·채택 E 모두)를 하지 않는다 — MatNexus 장애여도 400."""
    fenv.mn.mode = "5xx"
    fenv.mn.calls.clear()
    b = mn_body(elastic=elastic)
    b["materials"]["slots"][0].update(slot_over)
    r = fenv.post_job(b)
    assert r.status_code == 400 and error_codes(r) == ["ELASTIC_SOURCE_UNAVAILABLE"], r.text
    assert r.json()["error"]["details"][0]["context"]["reason"] == reason
    assert fenv.mn.calls == []
    fenv.mn.mode = None
    assert fenv.post_job(mn_body(elastic={"source": "matnexus_adopted"})).status_code == 400  # ⑧ 충족이면 조회한다
    assert fenv.mn.count("/api/test-runs/") >= 1


def test_8_not_applicable_with_matnexus_down(cenv):
    cenv.mn.mode = "timeout"
    cenv.mn.calls.clear()
    r = cenv.post_job(cmp_body(elastic={"source": "matnexus_adopted"}, extensometer={"gauge_length": 0.01}))
    assert r.status_code == 400 and r.json()["error"]["details"][0]["context"]["reason"] == "not_applicable", r.text
    assert cenv.mn.calls == []
