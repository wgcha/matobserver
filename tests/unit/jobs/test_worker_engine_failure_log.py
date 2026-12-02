"""M5: 엔진 예외(EngineFailure)도 잡 작업 폴더 `worker_error.log`에 트레이스백을 남긴다. API 응답 스키마·문구는 그대로."""

from __future__ import annotations

import logging
from pathlib import Path

from matobserver.core import errors as E
from matobserver.core.errors import EngineFailure

from be_support import calibration_body, make_hooks


def drain(env, hooks=None):
    w = env.worker(hooks)
    while w.run_once():
        pass


def _inner(services):
    raise EngineFailure(E.MESH_FAILED, f"시편 메시 실패: {services.workdir()}/mesh.log")


def test_engine_failure_traceback_goes_to_job_log(active_env, caplog):
    e = active_env
    jid = e.post_job(calibration_body()).json()["job_id"]

    def run(spec, services):
        _inner(services)

    with caplog.at_level(logging.INFO, logger="matobserver.worker"):
        drain(e, make_hooks(run=run))
    st = e.get(f"/v1/calibrations/{jid}").json()
    # API 응답은 불변: 코드 + 경로를 가린 문구만
    assert st["status"] == "failed" and set(st["error"]) == {"code", "message"}
    assert st["error"]["code"] == "MESH_FAILED" and st["error"]["message"].startswith(("시편 메시 실패: <path>/", "시편 메시 실패: <path>\\"))
    assert str(e.root) not in str(st)
    # 트레이스백(예외 종류·호출 위치)은 작업 폴더 파일에만
    text = (Path(e.config.get("paths.work_dir")) / jid / "worker_error.log").read_text(encoding="utf-8")
    assert "Traceback (most recent call last)" in text and "EngineFailure" in text and "_inner" in text
    # 서버 로그 줄: 코드 포함, 경로 미노출
    lines = [r.getMessage() for r in caplog.records if r.name == "matobserver.worker" and r.levelno == logging.ERROR]
    assert len(lines) == 1 and jid in lines[0] and "MESH_FAILED" in lines[0] and str(e.root) not in lines[0]


def test_cancelled_engine_run_leaves_no_error_log(active_env):
    """취소 경로는 그대로: 오류 로그 파일을 만들지 않는다."""
    e = active_env
    jid = e.post_job(calibration_body()).json()["job_id"]

    def run(spec, services):
        e.client.post(f"/v1/calibrations/{jid}/cancel", headers=e.svc)
        raise EngineFailure(E.INTERNAL_ERROR, "after cancel")

    drain(e, make_hooks(run=run))
    assert e.get(f"/v1/calibrations/{jid}").json()["status"] == "cancelled"
    assert not (Path(e.config.get("paths.work_dir")) / jid / "worker_error.log").exists()
