"""B-41 ⑨ 종단 (1.8, N-F): 명시 `elastic.method = direct` 의 적용 조건을 **실제 엔진 preflight** 로 판정한다.

test_b41_elastic_request.py 는 preflight 대역으로 Backend 쪽(Issue → 400 변환, details 순서)만 본다. 여기서는 hooks 의 preflight 를
운영과 같은 발견 경로(`EngineHooks.discover()` → `matobserver.engine.preflight`)로 두고, 실제 API 요청 → 엔진 적용 조건 판정
(testspec.md §8.9.1 (a)–(d), 엔진 `ElasticState.unsupported_explicit`) → preflight Issue → 400 `ELASTIC_METHOD_UNSUPPORTED`
(api.md §4.7 ⑨·§7.4, context `{reason, test_key}`)를 끝까지 확인한다. 같은 잡을 요청 생략(설정 기본 `direct`)으로 내면 거절하지 않고
201(엔진이 `femu`로 돈다 — 운동학 미선언은 경고 `ELASTIC_DIRECT_FALLBACK`).
"""

from __future__ import annotations

import pytest

from matobserver.core import errors as E
from matobserver.recipes.repository import unlock_tree
from matobserver.validation.hooks import EngineHooks

from be_support import SLOT_ANY, build_env, calibration_body, error_codes, make_hooks, mats


@pytest.fixture
def real_env(tmp_path):
    """실제 엔진 preflight(발견 경로) + 기본 플러그인과 시험 플러그인(운동학 미선언 솔버 `undeclared_solver`)."""
    preflight = EngineHooks.discover().preflight
    assert preflight is not None and preflight.__module__ == "matobserver.engine.run", preflight
    e = build_env(tmp_path / "e", hooks=make_hooks(preflight=preflight), extra_plugins=True)
    e.activate_recipe()
    yield e
    e.client.close()
    if (e.root / "data" / "recipes").exists():
        unlock_tree(e.root / "data" / "recipes")


def _jobs(e) -> int:
    return len(e.get("/v1/calibrations").json()["items"])


def _only_detail(r) -> dict:
    assert r.status_code == 400, r.text
    body = r.json()["error"]
    assert body["code"] == "VALIDATION_FAILED" and error_codes(r) == [E.ELASTIC_METHOD_UNSUPPORTED], r.text
    (d,) = body["details"]
    return d


def test_explicit_direct_mode_b_is_rejected_by_the_real_preflight(real_env):
    e = real_env
    n0 = _jobs(e)
    b = calibration_body(elastic={"method": "direct"})
    b["materials"]["mode"] = "B"
    d = _only_detail(e.post_job(b))
    assert d["field"] == "elastic.method" and d["context"] == {"reason": "mode_b", "test_key": None} and "test_key" not in d
    assert _jobs(e) == n0  # 400 이면 잡을 만들지 않는다
    b.pop("elastic")  # 같은 잡을 요청 생략(설정 기본 direct)으로 → 거절하지 않는다(엔진이 femu 로 돈다)
    r = e.post_job(b)
    assert r.status_code == 201, r.text
    assert E.ELASTIC_METHOD_UNSUPPORTED not in {w["code"] for w in r.json()["warnings"]}
    b["elastic"] = {"method": "femu"}  # femu 명시도 그대로
    assert e.post_job(b).status_code == 201
    assert _jobs(e) == n0 + 2


def test_explicit_direct_with_a_solver_without_kinematics_is_rejected(real_env):
    e = real_env
    b = calibration_body(elastic={"method": "direct"}, solver="undeclared_solver", materials=mats(SLOT_ANY))
    d = _only_detail(e.post_job(b))
    assert d["field"] == "elastic.method" and d["context"] == {"reason": "kinematics_undeclared", "test_key": None}
    b.pop("elastic")
    r = e.post_job(b)
    assert r.status_code == 201, r.text
    (w,) = [w for w in r.json()["warnings"] if w["code"] == E.ELASTIC_DIRECT_FALLBACK]
    assert w["context"] == {"scope": "job", "reason": "kinematics_undeclared"}


def test_explicit_direct_inside_the_conditions_is_accepted(real_env):
    """모드 A·box 굽힘·운동학 선언 솔버(레시피 lsdyna)는 명시 direct 도 201. `params.E.fixed_value` + direct 명시도 거절하지 않는다."""
    e = real_env
    r = e.post_job(calibration_body(elastic={"method": "direct"}))
    assert r.status_code == 201, r.text
    assert not {w["code"] for w in r.json()["warnings"]} & {E.ELASTIC_METHOD_UNSUPPORTED, E.ELASTIC_DIRECT_FALLBACK}
    b = calibration_body(elastic={"method": "direct"})
    b["materials"]["slots"][0]["params"] = {"E": {"fixed_value": 2.0e9}}
    assert e.post_job(b).status_code == 201


def test_unsupported_reason_wins_over_other_preflight_codes_in_details_order(real_env):
    """⑨ 은 ⑩(식별성) 앞이다 — 실제 preflight 가 적용 조건 Issue 를 낸 요청은 그 코드가 details 의 처음이다."""
    e = real_env
    b = calibration_body(elastic={"method": "direct"}, budget={"max_evaluations": 5})
    b["materials"]["mode"] = "B"
    r = e.post_job(b)
    assert r.status_code == 400 and error_codes(r)[0] == E.ELASTIC_METHOD_UNSUPPORTED, r.text
