"""(1.7) 라이선스 대기 분류 (plugins.md §4.2 (a)–(c), testspec.md §8.8, module-boundaries.md S-22) — 단위.

순수 판정(로그 근거·binout 시간 단계 수)과 가짜 배치 스크립트(tests/fixtures/solver/fake_lsdyna.py `license_wait*`) 실행.
계약 S19 판정(대기 → LICENSE_TIMEOUT, 패턴 없음·출력 있음·획득 문구 → TIMEOUT)은 tests/contract/test_solver_contract.py.
여기서는 그 밖의 분기: 대기 뒤 정상 종료(재시도 횟수 결정적), d3hsp·messag 위치, 취소, 1.6 문구, 설정 연결.
"""

from __future__ import annotations

import dataclasses
import importlib.util
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from matobserver.core.types import RunState
from matobserver.solvers.lsdyna import runner as R
from matobserver.solvers.lsdyna.binout import output_time_steps
from matobserver.solvers.lsdyna.termination import license_wait_evidence

_FIX = Path(__file__).resolve().parents[2] / "fixtures" / "solver"


def _support():
    if "solver_support" not in sys.modules:
        spec = importlib.util.spec_from_file_location("solver_support", _FIX / "solver_support.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["solver_support"] = mod
        spec.loader.exec_module(mod)
    return sys.modules["solver_support"]


ss = _support()
sys.path.insert(0, str(_FIX))
from binout_writer import write_binout  # noqa: E402

WAIT = ss.LICENSE_WAIT_PATTERN
ACQ = ss.LICENSE_ACQUIRED_PATTERN
WAIT_TEXT = "fake-lsdyna: all license tokens in use, request queued"
ACQ_TEXT = "fake-lsdyna: license token granted"
TIMEOUT_S = 1.0  # 가짜 스크립트 기동(≈0.1 s) 뒤 대기 문구를 쓸 여유


#: 깨진 binout을 열다 실패한 lasso Lsda 객체의 __del__ 오류(라이브러리 쪽, 판정과 무관)
_LSDA_DEL = pytest.mark.filterwarnings("ignore::pytest.PytestUnraisableExceptionWarning")


class Never:
    def is_set(self):
        return False


class Flag:
    def __init__(self):
        self.ev = threading.Event()

    def is_set(self):
        return self.ev.is_set()


def _settings(**kw):
    base = ss.fake_adapter().runner_settings()
    return dataclasses.replace(base, **kw)


@pytest.fixture
def prepared(tmp_path):
    a = ss.fake_adapter()
    case = ss.make_case("bending3p-param", tmp_path)
    return a, a.prepare(case, {"body": ss.body_material()}, tmp_path / "run")


# ---------------------------------------------------------------- 순수 판정
def test_evidence_searches_all_logs_and_both_lists():
    logs = {"d3hsp": " header\n", "mo_run.log": f"start\r\n{WAIT_TEXT}\r\n", "mes0001": f"{ACQ_TEXT}\n"}
    assert license_wait_evidence(logs, wait_patterns=[WAIT], acquired_patterns=[ACQ]) == (
        "license tokens in use, request queued", "license token granted")
    assert license_wait_evidence(logs, wait_patterns=[WAIT], acquired_patterns=[]) == (
        "license tokens in use, request queued", None)
    assert license_wait_evidence(logs, wait_patterns=[], acquired_patterns=[ACQ]) == (None, "license token granted")
    assert license_wait_evidence({"messag": "nothing"}, wait_patterns=[WAIT, r"queued"], acquired_patterns=[ACQ]) == (
        None, None)
    # 대기 문구가 긴 로그 앞부분에 있어도 찾는다(끝부분 한정 없음 — 종료 판정의 라이선스 오류 문구와 다름)
    long = WAIT_TEXT + "\n" + "\n".join(f"line {i}" for i in range(500))
    assert license_wait_evidence({"d3hsp": long}, wait_patterns=[WAIT], acquired_patterns=[])[0] is not None


@_LSDA_DEL
def test_output_time_steps(tmp_path):
    assert output_time_steps(tmp_path) == 0  # binout 없음
    (tmp_path / "binout").write_bytes(b"")
    assert output_time_steps(tmp_path) == 0  # 0바이트 = 출력 없음
    write_binout(tmp_path / "binout", {"glstat": {"time": [0.0], "series": {"kinetic_energy": [0.0]}}})
    assert output_time_steps(tmp_path) == 1
    t = np.linspace(0.0, 1.0, 5)
    write_binout(tmp_path / "binout", {
        "glstat": {"time": t[:3], "series": {"kinetic_energy": t[:3]}},
        "elout/solid": {"metadata": {"ids": [1]}, "time": t, "series": {"sig_xx": t}}})
    assert output_time_steps(tmp_path) == 5  # 하위 블록 포함 최대
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "binout0000").write_bytes(b"\x00garbage" * 16)
    assert output_time_steps(bad) is None  # 읽지 못함 → 알 수 없음


@_LSDA_DEL
def test_check_license_wait_conditions(tmp_path):
    s = _settings(license_wait_patterns=(WAIT,), license_acquired_patterns=(ACQ,))
    logs = {"mo_run.log": WAIT_TEXT + "\n"}
    assert R.check_license_wait(s, logs, tmp_path).is_wait  # (a)·(b)·(c)
    assert R.check_license_wait(_settings(), logs, tmp_path) is None  # 패턴 없음(기본) = 분류 없음
    assert R.check_license_wait(s, {"mo_run.log": "running\n"}, tmp_path) is None  # 대기 문구 없음
    c = R.check_license_wait(s, {"mo_run.log": WAIT_TEXT + "\n" + ACQ_TEXT + "\n"}, tmp_path)
    assert not c.is_wait and "acquired" in c.why_not()  # (c)
    write_binout(tmp_path / "binout", {"glstat": {"time": [0.0], "series": {"kinetic_energy": [0.0]}}})
    c = R.check_license_wait(s, logs, tmp_path)
    assert not c.is_wait and c.output_steps == 1 and "1 output step" in c.why_not()  # (b)
    (tmp_path / "binout").write_bytes(b"\x00garbage" * 16)
    c = R.check_license_wait(s, logs, tmp_path)
    assert not c.is_wait and c.output_steps is None and "unreadable" in c.why_not()  # 읽지 못하면 출력 있음 쪽


def test_adapter_settings_from_config():
    assert ss.fake_adapter().runner_settings().license_wait_patterns == ()  # 기본 [] = 1.6
    assert ss.fake_adapter().runner_settings().license_acquired_patterns == ()
    a = ss.fake_adapter(**{"solver.lsdyna.license_wait_patterns": [WAIT],
                           "solver.lsdyna.license_acquired_patterns": [ACQ, r"(?i)checked out"]})
    s = a.runner_settings()
    assert s.license_wait_patterns == (WAIT,) and s.license_acquired_patterns == (ACQ, r"(?i)checked out")


# ---------------------------------------------------------------- 가짜 배치 스크립트
def test_wait_then_normal_counts_waits(prepared, monkeypatch, tmp_path):
    """대기 2회(시간 초과·출력 0·획득 문구 없음) 뒤 정상: NORMAL, license_waits = 2, 경과 = 세 시도 합."""
    a, prep = prepared
    s = _settings(license_wait_patterns=(WAIT,), license_acquired_patterns=(ACQ,), license_max_wait_s=30.0)
    ss.set_behavior(monkeypatch, tmp_path, {"implicit": "license_wait_then_normal", "license_failures": 2})
    r = R.run_batch(s, prep.main_file, 1, TIMEOUT_S, Never(), "implicit")
    assert r.state is RunState.NORMAL and r.license_waits == 2, r
    assert r.elapsed_s >= 2 * TIMEOUT_S
    assert int((prep.workdir / "fake_license_wait.count").read_text()) == 3


@pytest.mark.parametrize("where", [["d3hsp"], ["messag"], ["stdout", "d3hsp"]])
def test_wait_message_in_solver_logs(prepared, monkeypatch, tmp_path, where):
    """대기 문구 위치: d3hsp·messag·표준 출력 어디든 (a). max_wait < 시도 시간 → 첫 대기에서 LICENSE_TIMEOUT(waits 1)."""
    a, prep = prepared
    s = _settings(license_wait_patterns=(WAIT,))
    ss.set_behavior(monkeypatch, tmp_path, {"implicit": "license_wait", "wait_logs": where})
    r = R.run_batch(s, prep.main_file, 1, TIMEOUT_S, Never(), "implicit")
    assert r.state is RunState.LICENSE_TIMEOUT and r.license_waits == 1, r
    assert "license wait" in r.message and "license tokens in use" in r.message and "max_wait_s" in r.message


def test_empty_patterns_is_16_timeout_message(prepared, monkeypatch, tmp_path):
    """패턴 기본값(빈 목록): 대기 문구가 있어도 1.6과 같은 TIMEOUT·문구."""
    a, prep = prepared
    ss.set_behavior(monkeypatch, tmp_path, {"implicit": "license_wait"})
    r = R.run_batch(_settings(), prep.main_file, 1, TIMEOUT_S, Never(), "implicit")
    assert r.state is RunState.TIMEOUT and r.license_waits == 0 and r.message == f"timeout after {TIMEOUT_S:g} s"


def test_cancel_during_license_wait_sleep(prepared, monkeypatch, tmp_path):
    a, prep = prepared
    s = _settings(license_wait_patterns=(WAIT,), license_interval_s=30.0, license_max_wait_s=600.0)
    ss.set_behavior(monkeypatch, tmp_path, {"implicit": "license_wait"})
    tok = Flag()
    threading.Timer(TIMEOUT_S + 1.5, tok.ev.set).start()
    t0 = time.monotonic()
    r = R.run_batch(s, prep.main_file, 1, TIMEOUT_S, tok, "implicit")
    assert r.state is RunState.CANCELLED and r.license_waits == 1 and "license wait" in r.message
    assert time.monotonic() - t0 < 10.0
