"""B-41 (1.8) 요청 `elastic`·검증 위치·enum `elastic_direct`·실행 오류 `ELASTIC_DIRECT_FAILED` (api.md §4.2·§4.6.2·§4.7·§7.3·§7.4).

명시 `elastic.method = direct` 의 적용 조건(⑨ `ELASTIC_METHOD_UNSUPPORTED`)은 엔진 `preflight` 가 판정한다(module-boundaries.md §11 —
적용 조건 판정 함수는 Impl-Optim). 여기서는 preflight 대역으로 Backend 쪽만 본다: `CalibrationSpec.elastic` 전달(명시 여부 포함),
Issue -> 400 (⑨ 단계, context `{reason, test_key}`). 실제 판정의 종단 시험은 N-F(B-41 ⑨ 종단).
"""

from __future__ import annotations

import json

import pytest

from matobserver.core import errors as E
from matobserver.core.errors import EngineFailure
from matobserver.core.types import Issue

from be_support import RUN_ID, build_env, calibration_body, error_codes, make_hooks, mn_body
from matobserver.recipes.repository import unlock_tree

#: 해석된 요청 elastic 키 전부(api.md §4.6.2, module-boundaries.md §4.1) — window null = 시험 종류별 설정 기본, adopted null = 외부 E 없음
DEFAULT_ELASTIC = {"method": "direct", "method_requested": None, "window": None, "user_window": None, "source": "computed",
                   "adopted": None}


def drain(e, hooks=None):
    w = e.worker(hooks)
    while w.run_once():
        pass


def saved_request(e, job_id):
    return json.loads((e.ctx.artifacts.work_root("job", job_id) / "inputs" / "request.json").read_text(encoding="utf-8"))


@pytest.fixture
def env_over(tmp_path):
    made = []

    def _make(**kw):
        e = build_env(tmp_path / f"e{len(made)}", **kw)
        e.activate_recipe()
        made.append(e)
        return e

    yield _make
    for e in made:
        e.client.close()
        if (e.root / "data" / "recipes").exists():
            unlock_tree(e.root / "data" / "recipes")


# ---------------------------------------------------------------- 스키마
@pytest.mark.parametrize("elastic,field", [
    ({"method": "fe"}, "elastic.method"), ({"window": "chord"}, "elastic.window"), ({"source": "user"}, "elastic.source"),
    ({"window": "user", "user_window": {"time": [0, 1]}}, "elastic.user_window.time"),
    ({"window": "user", "user_window": {"strain": [0.001]}}, "elastic.user_window.strain"),
    ({"window": "user", "user_window": {"strain": ["0", "1"]}}, None),
    ({"joint": "on"}, "elastic.joint"),  # joint 는 설정 전용(요청 필드 없음)
    ("direct", "elastic"),
])
def test_schema_invalid(active_env, elastic, field):
    r = active_env.post_job(calibration_body(elastic=elastic))
    assert r.status_code == 400 and set(error_codes(r)) == {"SCHEMA_INVALID"}, r.text
    if field:
        assert field in [d.get("field") for d in r.json()["error"]["details"]]


# ---------------------------------------------------------------- ① ELASTIC_WINDOW_INVALID 사유 4종
@pytest.mark.parametrize("elastic,reason", [
    ({"window": "user"}, "missing_user_window"),
    ({"user_window": {"strain": [0.0005, 0.0025]}}, "unexpected_user_window"),
    ({"window": "prop_limit", "user_window": {"strain": [0.0005, 0.0025]}}, "unexpected_user_window"),
    ({"window": "user", "user_window": {}}, "axis"),
    ({"window": "user", "user_window": {"strain": [0.0005, 0.0025], "stress": [1e6, 2e7]}}, "axis"),
    ({"window": "user", "user_window": {"strain": [0.0025, 0.0005]}}, "range"),
    ({"window": "user", "user_window": {"stress": [2e7, 2e7]}}, "range"),
    ({"window": "user", "user_window": {"displacement": [-1e-4, 1e-3]}}, "range"),
])
def test_window_invalid_reasons(active_env, elastic, reason):
    r = active_env.post_job(calibration_body(elastic=elastic))
    assert r.status_code == 400 and error_codes(r) == ["ELASTIC_WINDOW_INVALID"], r.text
    (d,) = r.json()["error"]["details"]
    assert d["context"] == {"reason": reason} and d["field"].startswith("elastic.")


def test_window_invalid_non_finite(active_env):
    raw = json.dumps(calibration_body(elastic={"window": "user", "user_window": {"strain": [0.0, 1.0]}})).replace(
        "[0.0, 1.0]", "[0.0, 1e999]")
    r = active_env.client.post("/v1/calibrations", content=raw, headers={**active_env.svc, "Content-Type": "application/json"})
    assert r.status_code == 400 and r.json()["error"]["details"][0]["context"] == {"reason": "range"}


def test_window_invalid_is_step_1(active_env):
    r = active_env.post_job(calibration_body(elastic={"window": "user"}, test_run_ids=None, recipe="nope-recipe@1"))
    assert r.status_code == 400 and error_codes(r) == ["ELASTIC_WINDOW_INVALID"]  # ① 실패면 ② 이후를 보지 않는다


@pytest.mark.parametrize("elastic", [
    {"window": "user", "user_window": {"strain": [0.0005, 0.0025]}}, {"window": "user", "user_window": {"stress": [0, 2e7]}},
    {"window": "user", "user_window": {"displacement": [1e-5, 2e-4]}}, {"window": "iso_chord"}, {"window": "stress_band"},
    {"method": "femu", "window": "prop_limit"}, {"source": "computed"},
])
def test_valid_elastic_requests(active_env, elastic):
    r = active_env.post_job(calibration_body(elastic=elastic))
    assert r.status_code == 201, r.text
    req = saved_request(active_env, r.json()["job_id"])
    assert req["elastic"] == {**DEFAULT_ELASTIC, **elastic, "method": elastic.get("method", "direct"),
                              "method_requested": elastic.get("method")}


# ---------------------------------------------------------------- 해석된 요청·CalibrationSpec.elastic
def test_resolved_elastic_in_request_hash_and_spec(env_over):
    seen = []

    def run(spec, services):
        seen.append(spec.elastic)
        return {"best_J": 0.0, "materials": [], "warnings": []}

    e = env_over(hooks=make_hooks(run=run))
    r0 = e.post_job(calibration_body())
    assert saved_request(e, r0.json()["job_id"])["elastic"] == DEFAULT_ELASTIC
    r1 = e.post_job(calibration_body(elastic={"method": "direct"}))  # 명시 direct 는 생략과 다른 해석된 요청
    assert saved_request(e, r1.json()["job_id"])["elastic"] == {**DEFAULT_ELASTIC, "method_requested": "direct"}
    h0, h1 = (e.ctx.store.get_job(r.json()["job_id"])["request_hash"] for r in (r0, r1))
    assert h0 != h1
    drain(e)
    assert seen == [DEFAULT_ELASTIC, {**DEFAULT_ELASTIC, "method_requested": "direct"}]
    snap = json.loads(e.ctx.store.get_job(r0.json()["job_id"])["spec_json"])
    assert snap["elastic"] == DEFAULT_ELASTIC
    f = env_over(config_over={"engine.elastic_method": "femu"})  # 1.7 재현 키 9번
    r = f.post_job(calibration_body())
    assert saved_request(f, r.json()["job_id"])["elastic"] == {**DEFAULT_ELASTIC, "method": "femu"}
    r = f.post_job(calibration_body(elastic={"method": "direct"}))  # 요청이 설정보다 우선
    assert saved_request(f, r.json()["job_id"])["elastic"]["method"] == "direct"


# ---------------------------------------------------------------- ⑨ 명시 direct 적용 조건 (preflight 대역)
def fake_preflight(spec, services):
    """엔진 preflight 대역: 명시 direct + 모드 B -> 잡 사유, 명시 direct + 시험 사유(geometry 표기) -> 그 시험."""
    el = spec.elastic or {}
    if el.get("method_requested") != "direct":
        return []  # 설정 기본 direct 는 거절하지 않는다(엔진이 femu 로 돈다)
    if spec.materials.mode == "B":
        return [Issue(E.ELASTIC_METHOD_UNSUPPORTED, "모드 B 는 직접 산정 적용 밖", "error", "elastic.method",
                      {"reason": "mode_b", "test_key": None})]
    if any(t.geometry.get("kind") == "layered_box" for t in spec.tests):
        tk = spec.tests[0].test_key
        return [Issue(E.ELASTIC_METHOD_UNSUPPORTED, "형상 적용 밖", "error", "elastic.method", {"reason": "geometry", "test_key": tk})]
    return []


def test_explicit_direct_unsupported_from_preflight(env_over):
    e = env_over(hooks=make_hooks(preflight=fake_preflight))
    b = calibration_body(elastic={"method": "direct"})
    b["materials"]["mode"] = "B"
    r = e.post_job(b)
    assert r.status_code == 400 and error_codes(r) == ["ELASTIC_METHOD_UNSUPPORTED"], r.text
    (d,) = r.json()["error"]["details"]
    assert d["context"] == {"reason": "mode_b", "test_key": None} and "test_key" not in d and d["field"] == "elastic.method"
    b.pop("elastic")
    assert e.post_job(b).status_code == 201  # 같은 잡을 요청 생략(설정 direct)으로 내면 201
    b = calibration_body(elastic={"method": "direct"}, geometry={"kind": "layered_box", "layers": [{"slot": "body", "thickness": 0.004}]})
    r = e.post_job(b)
    (d,) = r.json()["error"]["details"]
    assert d["code"] == "ELASTIC_METHOD_UNSUPPORTED" and d["context"] == {"reason": "geometry", "test_key": "t1"}
    assert d["test_key"] == "t1"
    b = calibration_body(elastic={"method": "direct"})
    b["materials"]["slots"][0]["params"] = {"E": {"fixed_value": 2.0e9}}
    assert e.post_job(b).status_code == 201  # params.E.fixed_value + direct 명시는 거절하지 않는다


def test_details_order_puts_method_unsupported_at_step_9(env_over):
    def pf(spec, services):
        return [Issue(E.IDENTIFIABILITY_UNDERDETERMINED, "y", "error", None, {}),
                Issue(E.ELASTIC_METHOD_UNSUPPORTED, "x", "error", None, {"reason": "dynamic", "test_key": None})]

    e = env_over(hooks=make_hooks(preflight=pf))
    r = e.post_job(calibration_body())
    assert error_codes(r) == ["ELASTIC_METHOD_UNSUPPORTED", "IDENTIFIABILITY_UNDERDETERMINED"]


# ---------------------------------------------------------------- enum elastic_direct·ELASTIC_DIRECT_FAILED
def test_elastic_direct_phase_stage_history(active_env):
    e = active_env
    jid = e.post_job(calibration_body()).json()["job_id"]
    seen = {}

    def run(spec, services):
        services.progress("elastic_direct", stage_iter=0)
        seen["phase"] = e.get(f"/v1/calibrations/{jid}").json()
        services.record_eval({"eval_index": 0, "stage": "elastic_direct", "theta": {"body.E": 2.2e9}, "J": 0.01, "status": "ok",
                              "wall_time_s": 0.1, "is_best": True})
        return {"best_J": 0.01, "materials": [], "warnings": []}

    drain(e, make_hooks(run=run))
    st = seen["phase"]
    assert st["phase"] == "elastic_direct" and st["progress"]["stage"] == "elastic_direct"
    h = e.get(f"/v1/calibrations/{jid}/history", params={"stage": "elastic_direct"}).json()
    assert h["total"] == 1 and h["items"][0]["stage"] == "elastic_direct"
    assert e.get(f"/v1/calibrations/{jid}").json()["iter"] == 0  # 기록 평가는 예산 밖(api.md §4.11)


def test_elastic_direct_failed_job(active_env):
    e = active_env
    jid = e.post_job(calibration_body()).json()["job_id"]

    def run(spec, services):
        raise EngineFailure(E.ELASTIC_DIRECT_FAILED, "탄성 직접 산정 실패: 결합 대상 시험 없음")

    drain(e, make_hooks(run=run))
    st = e.get(f"/v1/calibrations/{jid}").json()
    assert st["status"] == "failed" and st["error"]["code"] == "ELASTIC_DIRECT_FAILED"


def test_17_reproduction_keys_keep_17_api_behaviour(env_over):
    """1.7 재현 키 9·10번(deploy.md §3.6): 1.8 경고·거절이 없고 요청 처리는 1.7 과 같다(더해지는 키 — 해석된 elastic·대조값 기록 — 뿐)."""
    e = env_over(config_over={"engine.elastic_method": "femu", "testspec.compression.friction_default": "identify"})
    for b in (calibration_body(), mn_body()):
        r = e.post_job(b)
        assert r.status_code == 201, r.text
        assert not {w["code"] for w in r.json()["warnings"]} & E.WARNING_CODES_1_8
        snap = json.loads(e.ctx.store.get_job(r.json()["job_id"])["spec_json"])
        assert snap["tests"][0]["friction"] == {"mode": "fixed"} and snap["elastic"]["method"] == "femu"
    assert e.mn.count("/api/materials") == 0
    run = json.loads((e.ctx.artifacts.work_root("job", r.json()["job_id"]) / "inputs" / "runs" / f"{RUN_ID}.json").read_text("utf-8"))
    assert run["specimen_meta"]["matnexus_elastic"]["status"] == "none"  # femu 여도 기록용 조회(실패해도 무해)
