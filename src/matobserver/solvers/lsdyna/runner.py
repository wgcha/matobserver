"""사내 배치 스크립트 래핑 실행 (plugins.md §4.2 `run`, module-boundaries.md §6 `solver.lsdyna`).

* 명령 = `solver.lsdyna.batch_command`(인자 템플릿 리스트) 치환. 치환 키: `{script}` `{main}`(절대 경로)
  `{main_name}`(파일명) `{workdir}` `{ncpu}` `{mode}`(smp|mpp) `{precision}`(single|double) `{analysis}`(implicit|explicit).
  경로·인자는 코드에 쓰지 않는다.
* 자식 환경변수 = `solver.lsdyna.batch_env`(맵, 값에 같은 치환 키; 기본 `{"MO_NCPU": "{ncpu}"}`) + 플러그인 옵션 `env`.
  배치 스크립트가 코어 수를 하드코딩한 경우(MPP `mpiexec -np 2`) `-np %MO_NCPU%`로 받게 한다.
* 판정: 라이선스 오류(재시도) > 배치 종료 코드 ≠ 0(→ ERROR, 수렴 실패 문구가 있으면 DIVERGED) > d3hsp/messag/mes####
  종료 문구. 스크립트 자체 오류(LS-DYNA 기동 전 실패, 로그 없음)도 종료 코드만으로 실패가 된다.
* 작업 디렉터리 = 메인 덱 폴더. stdout/stderr → `mo_run.log`.
* 시간 상한: 시도당 `timeout_s`. 초과 시 SIGTERM(프로세스 그룹) → `kill_grace_s` 후 SIGKILL → TIMEOUT.
* 취소: `poll_interval_s` 간격으로 `CancelToken.is_set()` 확인 → 같은 종료 절차 → CANCELLED.
* 라이선스 오류: `license_retry.interval_s` 간격 재시도, 누적 대기가 `max_wait_s`를 넘으면 LICENSE_TIMEOUT.
* (1.7) 라이선스 대기 분류(plugins.md §4.2, testspec.md §8.8): 시간 초과로 끝낸 시도에서 (a) 로그(d3hsp·messag·mes####·
  표준 출력)에 `solver.lsdyna.license_wait_patterns` 문구가 있고 (b) binout 시간 단계가 0건이고(binout을 읽지 못하면 출력
  있음으로 본다) (c) `license_acquired_patterns` 문구가 없으면 TIMEOUT 대신 라이선스 대기: 그 시도의 경과 시간을 대기
  누적에 더하고 `license_waits` += 1, 라이선스 오류와 같은 재시도 규칙(누적 + interval > max_wait → LICENSE_TIMEOUT,
  아니면 interval 대기 후 재시도). 대기 패턴이 비면(기본) 분류하지 않는다 = 1.6과 같은 판정·문구. 분류 근거 문구는
  `message`(→ RunStatus.termination_message)에 남긴다. 대기 문구는 있었지만 (b)·(c)로 대기가 아닌 시간 초과는 사유를
  덧붙인 TIMEOUT.
"""

from __future__ import annotations

import os
import signal
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from ...core.errors import SOLVER_UNAVAILABLE, MatObserverError
from ...core.types import CancelToken, Issue, RunState
from .binout import output_time_steps
from .termination import LOG_FILES, RUN_LOG, judge, license_wait_evidence, read_logs


class SolverUnavailable(MatObserverError):
    """배치 스크립트 미설정·실행 불가 (api.md §7.3 SOLVER_UNAVAILABLE)."""

    code = SOLVER_UNAVAILABLE


@dataclass(frozen=True)
class RunnerSettings:
    batch_command: tuple[str, ...]
    script: str | None
    parallel: str
    precision: str
    termination_patterns: Mapping[str, Sequence[str]]
    license_patterns: tuple[str, ...]
    divergence_patterns: tuple[str, ...]
    version_pattern: str
    kill_grace_s: float
    poll_interval_s: float
    license_interval_s: float
    license_max_wait_s: float
    env: Mapping[str, str] = field(default_factory=dict)
    batch_env: Mapping[str, str] = field(default_factory=dict)  # 값 = 치환 템플릿
    # (1.7) 라이선스 대기 분류 — 비면 분류 없음(1.6)
    license_wait_patterns: tuple[str, ...] = ()
    license_acquired_patterns: tuple[str, ...] = ()


@dataclass(frozen=True)
class AttemptResult:
    state: RunState
    elapsed_s: float
    message: str
    version: str | None
    license_waits: int
    warnings: tuple[Issue, ...]


@dataclass(frozen=True)
class LicenseWaitCheck:
    """(1.7) 시간 초과 시도의 라이선스 대기 분류 근거 (plugins.md §4.2 (a)–(c))."""

    wait: str | None  # (a) 대기 문구 일치 (없으면 None)
    acquired: str | None  # (c) 획득 문구 일치 (없으면 None)
    output_steps: int | None  # (b) binout 시간 단계 수 (None = binout을 읽지 못함 → 출력 있음으로 본다)

    @property
    def is_wait(self) -> bool:
        return self.wait is not None and self.output_steps == 0 and self.acquired is None

    def why_not(self) -> str:
        """대기 문구는 있었지만 대기로 분류하지 않은 사유 (is_wait가 아닐 때)."""
        if self.acquired is not None:
            return f"license acquired message found ({_clip(self.acquired)!r})"
        if self.output_steps is None:
            return "binout present but unreadable"
        return f"binout has {self.output_steps} output step(s)"


_CLIP = 80  # 근거 문구 길이 상한 (history run_detail 문구 240자 — testspec.md §8.8)


def _clip(text: str, limit: int = _CLIP) -> str:
    t = " ".join(str(text).split())
    return t if len(t) <= limit else t[: limit - 3] + "..."


def check_license_wait(s: RunnerSettings, logs: Mapping[str, str], rundir: Path) -> LicenseWaitCheck | None:
    """(1.7) 시간 초과로 끝낸 시도의 라이선스 대기 분류. 대기 패턴이 비었거나 대기 문구가 없으면 None(= 1.6 TIMEOUT)."""
    if not s.license_wait_patterns:
        return None
    wait, acquired = license_wait_evidence(logs, wait_patterns=s.license_wait_patterns,
                                           acquired_patterns=s.license_acquired_patterns)
    if wait is None:
        return None
    return LicenseWaitCheck(wait=wait, acquired=acquired, output_steps=output_time_steps(rundir))


_STALE_PREFIXES = ("d3hsp", "messag", "mes0", "binout", "d3plot", "glstat", "rcforc", "nodout", "matsum", RUN_LOG)


def _clear_stale(rundir: Path) -> None:
    """이전 시도의 판정 파일을 지운다(작업 폴더 직속 파일만) — 낡은 'Normal termination'을 읽지 않게."""
    for p in rundir.iterdir():
        if p.is_file() and p.name.startswith(_STALE_PREFIXES):
            p.unlink()


def _values(s: RunnerSettings, main_file: Path, ncpu: int, analysis: str) -> dict[str, str | None]:
    return {
        "script": s.script,
        "main": str(Path(main_file).resolve()),
        "main_name": Path(main_file).name,
        "workdir": str(Path(main_file).resolve().parent),
        "ncpu": str(int(ncpu)),
        "mode": s.parallel,
        "precision": s.precision,
        "analysis": analysis,
    }


def build_command(s: RunnerSettings, main_file: Path, ncpu: int, analysis: str) -> list[str]:
    values = _values(s, main_file, ncpu, analysis)
    if any("{script}" in a for a in s.batch_command) and not s.script:
        raise SolverUnavailable("solver.lsdyna.script is not configured")
    try:
        return [a.format(**values) for a in s.batch_command]
    except KeyError as e:
        raise SolverUnavailable(f"solver.lsdyna.batch_command has unknown placeholder {e}") from None


def build_env(s: RunnerSettings, main_file: Path, ncpu: int, analysis: str) -> dict[str, str]:
    """자식 프로세스에 더할 환경변수: 플러그인 옵션 `env`(그대로) 위에 `batch_env`(치환)를 얹는다."""
    values = _values(s, main_file, ncpu, analysis)
    out = {str(k): str(v) for k, v in s.env.items()}
    for k, v in s.batch_env.items():
        try:
            out[str(k)] = str(v).format(**values)
        except KeyError as e:
            raise SolverUnavailable(f"solver.lsdyna.batch_env[{k!r}] has unknown placeholder {e}") from None
    return out


#: Windows CREATE_NEW_PROCESS_GROUP (subprocess 상수는 Windows 에만 있다)
CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)


def popen_kwargs(os_name: str = os.name) -> dict[str, Any]:
    """프로세스 트리 단위로 끝낼 수 있게 띄우는 옵션. POSIX: 새 세션(=프로세스 그룹), Windows: 새 프로세스 그룹."""
    if os_name == "nt":
        return {"creationflags": CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def taskkill_command(pid: int) -> list[str]:
    """Windows 프로세스 트리 강제 종료 (배치 스크립트 → LS-DYNA 자식까지)."""
    return ["taskkill", "/T", "/F", "/PID", str(int(pid))]


def _terminate(proc: subprocess.Popen[Any], grace_s: float, os_name: str = os.name) -> None:
    """배치 스크립트와 그 자식(LS-DYNA) 트리를 끝낸다 (시간 초과·취소 공통).

    POSIX: 그룹에 SIGTERM → grace 대기 → 그룹에 SIGKILL(남은 자식까지). Windows: `taskkill /T /F /PID`
    (실패하면 `Popen.kill()` 폴백 — 이 경우 자식은 남을 수 있다)."""
    if os_name == "nt":
        if proc.poll() is None:
            try:
                r = subprocess.run(taskkill_command(proc.pid), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   timeout=max(grace_s, 1.0) + 10.0)
                ok = r.returncode == 0
            except (OSError, subprocess.SubprocessError):
                ok = False
            if not ok and proc.poll() is None:
                try:
                    proc.kill()
                except OSError:
                    pass
        proc.wait()
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        proc.wait(timeout=max(grace_s, 0.0))
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(proc.pid, signal.SIGKILL)  # TERM 을 무시한 자식까지
    except (ProcessLookupError, PermissionError):
        pass
    proc.wait()


def _attempt(s: RunnerSettings, cmd: list[str], rundir: Path, timeout_s: float, cancel: CancelToken,
             extra_env: Mapping[str, str]) -> tuple[str, float, RunState | None, int | None]:
    """한 번 실행. 반환 (종료 사유 'exit'|'timeout'|'cancel', 경과, 강제 상태, 종료 코드)."""
    t0 = time.monotonic()
    env = dict(os.environ)
    env.update(extra_env)
    with open(rundir / RUN_LOG, "wb") as log:
        try:
            proc = subprocess.Popen(cmd, cwd=rundir, stdout=log, stderr=subprocess.STDOUT, env=env, **popen_kwargs())
        except OSError as e:
            raise SolverUnavailable(f"cannot start batch command {cmd[0]!r}: {e}") from e
        poll = max(min(s.poll_interval_s, 1.0), 0.01)
        while True:
            try:
                rc = proc.wait(timeout=poll)
                return "exit", time.monotonic() - t0, None, rc
            except subprocess.TimeoutExpired:
                pass
            if cancel.is_set():
                _terminate(proc, s.kill_grace_s)
                return "cancel", time.monotonic() - t0, RunState.CANCELLED, None
            if time.monotonic() - t0 > timeout_s:
                _terminate(proc, s.kill_grace_s)
                return "timeout", time.monotonic() - t0, RunState.TIMEOUT, None


def _sleep_cancellable(seconds: float, poll: float, cancel: CancelToken) -> bool:
    """대기. 취소되면 True."""
    end = time.monotonic() + seconds
    while True:
        if cancel.is_set():
            return True
        left = end - time.monotonic()
        if left <= 0:
            return False
        time.sleep(min(poll, left))


def run_batch(s: RunnerSettings, main_file: Path, ncpu: int, timeout_s: float, cancel: CancelToken,
              analysis: str) -> AttemptResult:
    rundir = Path(main_file).parent
    cmd = build_command(s, main_file, ncpu, analysis)
    extra_env = build_env(s, main_file, ncpu, analysis)
    waited = 0.0
    waits = 0
    total = 0.0
    while True:
        _clear_stale(rundir)
        reason, elapsed, forced, rc = _attempt(s, cmd, rundir, timeout_s, cancel, extra_env)
        total += elapsed
        logs = read_logs(rundir)
        info = judge(logs, termination_patterns=s.termination_patterns, license_patterns=s.license_patterns,
                     divergence_patterns=s.divergence_patterns, version_pattern=s.version_pattern)
        if forced is RunState.TIMEOUT:
            lw = check_license_wait(s, logs, rundir)
            if lw is not None and lw.is_wait:
                waits += 1
                waited += elapsed
                # 분류 근거를 앞에(history run_detail 문구 240자 절단 대비 — testspec.md §8.8)
                basis = (f"license wait: {_clip(lw.wait or '')!r} matched, no binout output, no acquired match "
                         f"(timeout {timeout_s:g} s)")
                if waited + s.license_interval_s > s.license_max_wait_s:
                    msg = f"{basis}; {waits} wait(s), license_retry.max_wait_s {s.license_max_wait_s:g} s exceeded"
                    return AttemptResult(RunState.LICENSE_TIMEOUT, total, msg, info.version, waits, ())
                if _sleep_cancellable(s.license_interval_s, max(s.poll_interval_s, 0.01), cancel):
                    return AttemptResult(RunState.CANCELLED, total, "cancelled during license wait", info.version, waits, ())
                waited += s.license_interval_s
                continue
            msg = f"timeout after {timeout_s:g} s"
            if lw is not None:  # 대기 문구는 있었지만 (b)·(c)로 대기가 아님
                msg += f" (license wait message found but {lw.why_not()}: not classified as license wait)"
            return AttemptResult(forced, total, msg, info.version, waits, ())
        if forced is not None:
            return AttemptResult(forced, total, "cancelled", info.version, waits, ())
        if info.verdict == "license":
            if waited + s.license_interval_s > s.license_max_wait_s:
                return AttemptResult(RunState.LICENSE_TIMEOUT, total, info.message, info.version, waits, ())
            waits += 1
            if _sleep_cancellable(s.license_interval_s, max(s.poll_interval_s, 0.01), cancel):
                return AttemptResult(RunState.CANCELLED, total, "cancelled during license wait", info.version, waits, ())
            waited += s.license_interval_s
            continue
        if rc:  # 종료 코드 ≠ 0 우선: 'Normal termination'이 있어도 실패(배치 스크립트 자체 오류 포함)
            state = RunState.DIVERGED if info.verdict == "diverged" else RunState.ERROR
            detail = info.message if info.verdict in ("error", "diverged") else _last_line(logs.get(RUN_LOG, ""))
            msg = f"batch command exited with code {rc}" + (f": {detail}" if detail else "")
            return AttemptResult(state, total, msg, info.version, waits, ())
        state = {"normal": RunState.NORMAL, "diverged": RunState.DIVERGED}.get(info.verdict, RunState.ERROR)
        msg = info.message or ("no termination message in d3hsp/messag" if state is RunState.ERROR else "")
        return AttemptResult(state, total, msg, info.version, waits, ())


def _last_line(text: str, limit: int = 300) -> str:
    """배치 로그의 마지막 비어 있지 않은 줄(오류 문구 표시용, 길이 제한)."""
    for ln in reversed(text.split("\n")):
        if ln.strip():
            return ln.strip()[:limit]
    return ""


__all__ = ["RunnerSettings", "AttemptResult", "LicenseWaitCheck", "SolverUnavailable", "build_command", "build_env",
           "check_license_wait", "run_batch", "LOG_FILES"]
