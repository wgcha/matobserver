"""(1.7) B-38: 실행 오류 `CONSECUTIVE_RUNS_FAILED` 저장(잡 failed·history 보존), HistoryItem `stage_phase`·`run_detail` 저장·조회
(없는 값 null·{}), 엔진 preflight 경고 `BUDGET_BELOW_RECOMMENDED` 의 E3 응답 전달 (api.md §4.7·§4.11·§7.3, result.md §4.10)."""

from __future__ import annotations

import json

import pytest

from matobserver.core import errors as E
from matobserver.core.errors import EngineFailure
from matobserver.core.types import Issue

from be_support import build_env, calibration_body, make_hooks
from matobserver.recipes.repository import unlock_tree

def drain(e, hooks=None):
    w = e.worker(hooks)
    while w.run_once():
        pass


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


def test_b38_consecutive_runs_failed_job_failed_history_kept(active_env):
    e = active_env
    jid = e.post_job(calibration_body()).json()["job_id"]

    def run(spec, services):
        for i in range(5):
            services.record_eval({"eval_index": i, "stage": "elastic", "theta": {"body.E": 7e10}, "J": 1e6, "status": "penalized",
                                  "run_status": {"t1/c1": "timeout"}, "wall_time_s": 1.0, "is_best": False,
                                  "run_detail": {"t1/c1": {"elapsed_s": 1.0, "license_waits": 0, "fallback_used": False,
                                                           "termination_message": f"timeout in {services.workdir()}/run"}}})
        raise EngineFailure(E.CONSECUTIVE_RUNS_FAILED,
                            f"곡선 없는 평가 5회 연속: t1/c1=timeout ({services.workdir('evals')}/d3hsp)")

    drain(e, make_hooks(run=run))
    st = e.get(f"/v1/calibrations/{jid}").json()
    assert st["status"] == "failed" and st["error"]["code"] == "CONSECUTIVE_RUNS_FAILED"
    assert "<path>" in st["error"]["message"] and str(e.root) not in json.dumps(st)
    h = e.get(f"/v1/calibrations/{jid}/history").json()
    assert h["total"] == 5 and [x["eval_index"] for x in h["items"]] == list(range(5))
    msg = h["items"][0]["run_detail"]["t1/c1"]["termination_message"]
    assert msg.startswith("timeout in <path>") and str(e.root) not in msg
    assert e.get(f"/v1/calibrations/{jid}/result").status_code == 409


def test_b38_history_stage_phase_and_run_detail_saved_and_defaulted(active_env):
    e = active_env
    jid = e.post_job(calibration_body()).json()["job_id"]
    long_msg = "N" * 300

    def run(spec, services):
        services.record_eval({"eval_index": 0, "stage": "elastic", "theta": {}, "J": 1.0, "status": "ok", "wall_time_s": 0.1,
                              "is_best": True})  # 1.6 형태(새 필드 없음)
        services.record_eval({"eval_index": 1, "stage": "plastic", "stage_phase": 1, "theta": {}, "J": 0.5, "status": "ok",
                              "wall_time_s": 0.1, "is_best": True,
                              "run_detail": {"t1/c1": {"elapsed_s": 12.5, "license_waits": 2, "fallback_used": True,
                                                       "termination_message": long_msg}}})
        services.record_eval({"eval_index": 2, "stage": "plastic", "stage_phase": 2, "theta": {}, "J": 0.4, "status": "ok",
                              "wall_time_s": 0.1, "is_best": True, "run_detail": {}})
        return {"best_J": 0.4, "materials": [], "warnings": []}

    drain(e, make_hooks(run=run))
    items = e.get(f"/v1/calibrations/{jid}/history").json()["items"]
    assert [(x["stage_phase"], x["run_detail"]) for x in items][0] == (None, {})
    assert items[1]["stage_phase"] == 1 and items[2]["stage_phase"] == 2 and items[2]["run_detail"] == {}
    d = items[1]["run_detail"]["t1/c1"]
    assert d == {"elapsed_s": 12.5, "license_waits": 2, "fallback_used": True, "termination_message": "N" * 240}
    plastic = e.get(f"/v1/calibrations/{jid}/history", params={"stage": "plastic"}).json()
    assert plastic["total"] == 2


def test_b38_legacy_history_rows_read_with_defaults(active_env):
    """1.6 이하에서 저장된 history 행(새 필드 없음, DB 마이그레이션 없음)도 null·{} 로 읽힌다 (deploy.md §3.5)."""
    e = active_env
    jid = e.post_job(calibration_body()).json()["job_id"]
    with e.ctx.db.tx() as c:
        c.execute("INSERT INTO history (job_id, eval_index, stage, item_json) VALUES (?,?,?,?)",
                  (jid, 0, "elastic", json.dumps({"eval_index": 0, "stage": "elastic", "J": 1.0, "status": "ok"})))
    (item,) = e.get(f"/v1/calibrations/{jid}/history").json()["items"]
    assert item["stage_phase"] is None and item["run_detail"] == {}


def test_b38_preflight_budget_warning_in_e3_response(env_over):
    ctx = {"max_evaluations": 20, "recommended": 33, "d_elastic": 1, "d_plastic": 4, "d_joint": 5, "joint_reserved": 6}

    def preflight(spec, services):
        return [Issue(E.BUDGET_BELOW_RECOMMENDED, "예산이 권장 최소보다 작습니다.", "warning", None, dict(ctx)),
                Issue(E.COMPLIANCE_MISSING, "1.6 코드", "warning", None, {"test_key": "t1", "extra": 1})]

    e = env_over(hooks=make_hooks(preflight=preflight))
    r = e.post_job(calibration_body())
    assert r.status_code == 201, r.text
    ws = r.json()["warnings"]
    (b,) = [w for w in ws if w["code"] == "BUDGET_BELOW_RECOMMENDED"]
    assert b == {"code": "BUDGET_BELOW_RECOMMENDED", "message": "예산이 권장 최소보다 작습니다.", "context": ctx}
    legacy = [w for w in ws if w["code"] == "COMPLIANCE_MISSING" and w["message"] == "1.6 코드"]
    assert legacy == [{"code": "COMPLIANCE_MISSING", "message": "1.6 코드", "test_key": "t1"}]  # 1.6 코드는 context 없음
    st = e.get(f"/v1/calibrations/{r.json()['job_id']}").json()
    assert any(w["code"] == "BUDGET_BELOW_RECOMMENDED" and w["context"] == ctx for w in st["warnings"])
