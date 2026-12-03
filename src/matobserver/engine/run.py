"""`run_calibration()` 진입점 (module-boundaries.md §4.1)과 잡 생성 검증용 `preflight()`.

단계: preprocess → elastic(R8: 탄성 전용 카드) → plastic(E 고정) → (그 밖 단계 태그) → diagnostics → finalize(왕복 검사)
→ explicit_check(옵션) → 결과 조립(result.md). 예산·정체·시간·취소 판정의 주체는 엔진(plugins.md §4.1).

계약 해석(반환 보고에 기록):
* 예산 배분: plastic 단계가 있으면 elastic 단계 상한 = ceil(0.3·N)(최소 1), 나머지는 이후 단계. 진단·왕복·explicit 검사는 예산 밖.
* 정체: 단계 최적 J의 상대 개선이 최근 k·(d+1) 평가(d = 단계 변수 수) 동안 `rel_tol` 미만이면 종료 — 차분 기반 최적화기의
  한 반복 ≈ d+1 평가이므로 「연속 k회」를 반복 단위로 본다.
* 초기 설계점 전부 실패 판정: 첫 단계의 처음 min(3, 예산) 평가가 모두 곡선 없이 실패.
* 잔차 벡터를 `EvalOutcome.components["residual:NNNNNNN"]`로 최적화기에 넘긴다(lsq Gauss–Newton용, 다른 최적화기는 무시).
  explicit 폴백 여부는 최적화기에 넘기지 않는다(폴백 평가도 다른 평가와 같이 쓴다) — 평가·케이스 로그 줄에만 남는다.

(1.7) 계약 testspec.md §8·§8.2·§8.7·§8.8:
* 선택 목적 Φ = ‖r‖²(잔차 벡터 전체 = 데이터 + 정칙화): 단계 최적 선택·정체 판정·joint 채택(`engine.selection_objective`
  = `residual_sq`, `j_plus_reg`면 1.2–1.6 규칙 — 최적 선택·정체는 J + J_reg, joint 채택은 J). 보고 J는 그대로.
* joint 예약 R_j: `engine.stages.joint.max_evaluations` 명시값이면 그대로, null이면 max(ceil(0.2·N), n_it·(d_j + 1)).
  plastic 시작 시 cap_p = 남은 평가 − 뒤 단계 수 − R_j < P_min이고 R_j > R_base이면 R_j를 R_base까지 줄여 plastic 몫을 먼저 채운다.
  권장 예산 N_rec 미달·명시 예약 < 하한이면 경고 `BUDGET_BELOW_RECOMMENDED`(preflight와 결과 둘 다).
* 모드 B plastic 2구간(소성 슬롯 ≥ `two_phase.min_plastic_slots`, MaterialModel `plastic_phase1_fixed` 선언, 예산 조건 (e)):
  1구간 = 고정 집합 F를 초기값으로 둔 나머지 변수(상한 cap₁), 2구간 = 전부(남은 몫). 구간마다 새 최적화기 인스턴스.
* 단계 기록: `reason_detail`(최적화기가 멈췄으면 `StopSignal.detail`, 아니면 엔진 사유 — 로그 `opt_stop`과 같은 판정),
  `optimizer_stats`(`diagnostics()`, 없으면 {}), 실패·벌점·폴백 평가 수. 연속 실패 차단은 evaluate.py(`FailureStreak`).

(1.8) 탄성 직접 산정(testspec.md §8.9, plugins.md §3 R8·R13·§4.1): 방법·적용 조건·직접 산정·종류별 결합은 전처리
(`context.elastic_setup`)가, 단계는 여기서. direct 모드 = `elastic` 단계 없음(E는 종류별 단계 확정값, θ 밖) → [friction_check]
→ plastic → [joint — 종류별 (i)·(ii), `direct_joint_kinds`]. μ 식별 압축 순위 2(K1)는 `_plastic_k1`(μ̂ 재보정·2회차), 순위 3은
(i) joint, 순위 1은 joint 없음. 예산: elastic 상한 없음, joint 예약은 joint가 돌 수 있을 때만(체크가 μ를 모두 고정하면 반환).
탄성 전용 direct 잡은 예산 밖 기록 평가 1회(history `elastic_direct`). `femu`(설정·요청)는 1.7 경로 그대로(O-54 비트 동일).
`preflight`는 명시 direct의 적용 밖을 400 `ELASTIC_METHOD_UNSUPPORTED`(api.md §4.7 ⑨) Issue로 낸다.

로그(`matobserver.engine`, 표준 logging — 워커의 `<logging.dir>/worker.log`로 간다): 잡 시작·종료, 단계 시작·종료(종료 사유·평가 수·
최적 J), 평가별 요약(evaluate.py), `EngineFailure` 코드. 같은 내용을 잡 작업 폴더 `engine.log`에도 쓴다(`worker_error.log`와 같은 폴더).
로그는 수치·흐름을 바꾸지 않는다(읽기 전용, 파일 열기 실패는 무시). 절대 경로는 `<path>`로 가린다.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping

import numpy as np

from matobserver.core import errors as E
from matobserver.core.errors import EngineFailure
from matobserver.core.types import CalibrationSpec, Issue, ParamSpace, ParamSpec

from . import identifiability as IDF
from .context import Prepared, preprocess
from .evaluate import CalibrationCancelled, EvalRecord, Evaluator, fallback_used, log, log_text
from . import friction_check as FC
from .finalize import finalize

STAGE_ORDER = ("elastic", "plastic")
JOB_LOG_NAME = "engine.log"  # 잡 작업 폴더 안 엔진 로그 파일
_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"  # ops.runtime.setup_file_logging 과 같은 형식


class _ForwardAbove(logging.Handler):
    """엔진 로거를 INFO로 낮춘 동안 상위 로거(루트 등)로 가는 레코드를 원래 유효 레벨 이상으로만 넘긴다.

    잡 로그 때문에 서버 로그·콘솔에 INFO 줄이 새로 나오지 않게 한다(루트 로거 설정은 읽지도 바꾸지도 않는다).
    `Logger.callHandlers`와 같이 상위로 올라가며 핸들러를 부르되, 핸들러가 하나도 없을 때의 `logging.lastResort`(stderr)는
    쓰지 않는다 — 로깅 설정이 없는 실행에서 엔진 로거의 NullHandler와 같은 결과(조용함)."""

    def __init__(self, parent: logging.Logger | None, level: int) -> None:
        super().__init__(level)
        self._parent = parent

    def emit(self, record: logging.LogRecord) -> None:
        c = self._parent
        while c is not None:
            for h in c.handlers:
                if record.levelno >= h.level:
                    h.handle(record)
            if not c.propagate:
                break
            c = c.parent  # type: ignore[assignment]


_LEVEL_LOCK = threading.Lock()
_level_users = 0  # 엔진 로거 레벨을 낮춰 쓰는 실행 수(잡 스레드 여럿)
_level_saved: tuple[int, bool, logging.Handler] | None = None  # (원래 level, propagate, 전달 핸들러)


def _raise_engine_verbosity() -> bool:
    """엔진 로거(`matobserver.engine`)만 INFO까지 내도록 한다 — 워커의 로그 설정 없이 엔진을 직접 부르는 경로에서도
    잡 폴더 `engine.log`에 평가 줄이 남게. 이미 INFO 이하이거나 `logging.disable`로 막혀 있으면 아무것도 하지 않는다."""
    global _level_users, _level_saved
    with _LEVEL_LOCK:
        if _level_saved is None:
            if log.getEffectiveLevel() <= logging.INFO or not log.isEnabledFor(logging.CRITICAL):
                return False
            fwd = _ForwardAbove(log.parent if log.propagate else None, log.getEffectiveLevel())
            _level_saved = (log.level, log.propagate, fwd)
            log.addHandler(fwd)
            log.propagate = False
            log.setLevel(logging.INFO)
        _level_users += 1
        return True


def _restore_engine_verbosity() -> None:
    global _level_users, _level_saved
    with _LEVEL_LOCK:
        _level_users -= 1
        if _level_users <= 0 and _level_saved is not None:
            level, propagate, fwd = _level_saved
            _level_users, _level_saved = 0, None
            log.removeHandler(fwd)
            log.setLevel(level)
            log.propagate = propagate


def _attach_job_log(services: Any) -> logging.Handler | None:
    """잡 작업 폴더 `engine.log`에 엔진 로거 출력을 덧붙인다(이 스레드의 레코드만, 핸들러 자체 레벨 INFO).

    엔진 로거의 유효 레벨이 INFO보다 높으면 실행 동안만 엔진 로거를 INFO로 낮춘다(상위 로거로는 원래 레벨 이상만 전달).
    실패하면 None — 식별은 계속한다."""
    try:
        h: logging.Handler = logging.FileHandler(services.workdir() / JOB_LOG_NAME, encoding="utf-8", delay=True)
    except Exception:  # noqa: BLE001
        return None
    tid = threading.get_ident()
    h.setLevel(logging.INFO)
    h.addFilter(lambda r: r.thread == tid)
    h.setFormatter(logging.Formatter(_LOG_FORMAT))
    h._mo_raised = _raise_engine_verbosity()  # type: ignore[attr-defined]
    log.addHandler(h)
    return h


def _detach_job_log(h: logging.Handler | None) -> None:
    if h is None:
        return
    log.removeHandler(h)
    if getattr(h, "_mo_raised", False):
        _restore_engine_verbosity()
    try:
        h.close()
    except Exception:  # noqa: BLE001
        pass


@dataclass
class StageResult:
    stage: str
    names: tuple[str, ...]
    space: ParamSpace
    best: EvalRecord | None
    evaluations: int
    failed: int
    reason: str
    best_J_history: list[float] = field(default_factory=list)
    optimizer: tuple[str, str] = ("", "")  # (name, version)
    accepted: bool | None = None  # joint 단계만: 채택 여부 (testspec.md §8.2)
    # (1.7) result.md §4.8 단계 세부 필드
    reason_detail: str = ""  # 최적화기 정지면 StopSignal.detail, 아니면 reason
    optimizer_stats: dict[str, Any] = field(default_factory=dict)  # Optimizer.diagnostics() (없으면 {})
    penalized: int = 0  # 벌점 평가 수
    fallback: int = 0  # explicit 폴백을 쓴 평가 수
    opt_stopped: bool = False  # 최적화기 정지로 끝남(converged 또는 예산·정체와 겹친 정지) — OPTIMIZER_STOP_DEGRADED 조건
    phases: list[dict[str, Any]] | None = None  # plastic 2구간일 때만
    reserved_evaluations: int | None = None  # joint 단계만: 예약 평가 수(하한·클램프 적용값)


def _budget(spec: CalibrationSpec, cfg: Any) -> tuple[int, float, float]:
    b = dict(spec.budget or {})
    n = int(b.get("max_evaluations") or cfg.get("budget.default_max_evaluations"))
    wall = float(b.get("max_wall_time_s") or cfg.get("budget.default_max_wall_time_s"))
    tmo = float(b.get("run_timeout_s") or cfg.get("solver.run_timeout_s"))
    return max(1, n), wall, tmo


def stages_of(space: ParamSpace) -> list[str]:
    seen = [s for s in STAGE_ORDER if any(p.stage == s for p in space.params)]
    for p in space.params:
        if p.stage not in seen:
            seen.append(p.stage)
    return seen


def _subset(space: ParamSpace, stage: str) -> ParamSpace:
    kept = tuple(p for p in space.params if p.stage == stage)
    names = {p.name for p in kept}
    return ParamSpace(kept, tuple(c for c in space.constraints if all(n in names for n in c.params)))


SELECTION_OBJECTIVES = ("residual_sq", "j_plus_reg")


def selection_mode(cfg: Any) -> str:
    """(1.7) `engine.selection_objective`: `residual_sq`(기본, Φ = ‖r‖²) | `j_plus_reg`(1.2–1.6 규칙)."""
    from .context import cfg_get

    v = str(cfg_get(cfg, "engine.selection_objective", "residual_sq") or "residual_sq")
    if v not in SELECTION_OBJECTIVES:
        raise EngineFailure(E.INTERNAL_ERROR, f"engine.selection_objective {v!r} not in {SELECTION_OBJECTIVES}")
    return v


def phi(rec: Any) -> float:
    """(1.7) 선택 목적 Φ = ‖r‖² = 데이터 잔차² 합 + 정칙화 잔차² 합(최적화기에 넘긴 잔차 벡터 전체, testspec.md §8 표).
    잔차가 없는 평가(최적화기 대역 등)는 최적화 목적 J + J_reg로 대신한다."""
    r = getattr(rec, "residual", None)
    if r is None or not np.size(r):
        return float(rec.objective)
    return float(np.dot(r, r)) + float(getattr(rec, "J_reg", 0.0))


def selection_value(rec: Any, mode: str) -> float:
    return phi(rec) if mode == "residual_sq" else float(rec.objective)


def _better(a: EvalRecord, b: EvalRecord | None, mode: str = "j_plus_reg") -> bool:
    """단계 최적: 유효 평가 우선, 그다음 선택 목적((1.7) Φ = ‖r‖², `j_plus_reg`면 1.2–1.6의 J + J_reg)."""
    if b is None:
        return True
    return (not a.valid, selection_value(a, mode)) < (not b.valid, selection_value(b, mode))


def _opt_stop_detail(opt: Any) -> str:
    """최적화기가 스스로 멈춘 내부 사유(로그 `opt_stop=` 전용, 계약 1.7 `StopSignal.detail`의 묶음 값 — lsq: converged·
    max_iter·frozen). `stop_detail()`이 없는 플러그인은 `suggest_stop().reason`. 실패해도 단계는 그대로 끝난다("-")."""
    try:
        f = getattr(opt, "stop_detail", None)
        v = f() if callable(f) else opt.suggest_stop().reason
        return log_text(v, 40).replace(" ", "_") or "-"
    except Exception:  # noqa: BLE001
        return "-"


def _opt_stopped(opt: Any) -> bool:
    """최적화기가 정지 신호를 내고 있는가(로그·reason_detail 판정 — 실패하면 False)."""
    try:
        return bool(opt.suggest_stop().stop)
    except Exception:  # noqa: BLE001
        return False


def _stop_signal_detail(opt: Any) -> str:
    """(1.7) `StopSignal.detail`(1.6 플러그인·빈 값이면 "")."""
    try:
        return str(getattr(opt.suggest_stop(), "detail", "") or "")
    except Exception:  # noqa: BLE001
        return ""


def _opt_diagnostics(opt: Any) -> dict[str, Any]:
    """(1.7, plugins.md §4.1) `Optimizer.diagnostics()`(선택 메서드, 없거나 실패하면 {})."""
    f = getattr(opt, "diagnostics", None)
    if not callable(f):
        return {}
    try:
        return dict(f() or {})
    except Exception:  # noqa: BLE001
        return {}


def run_stage(stage: str, space: ParamSpace, opt_spec: tuple[str, Mapping[str, Any]], base_theta: dict[str, float],
              cap: int, ev: Evaluator, services: Any, spec: CalibrationSpec, t_start: float, wall: float,
              first_stage: bool, total_offset: int, total_budget: int, *, record_stage: str | None = None,
              elastic_only: bool | None = None, phase: int | None = None) -> StageResult:
    """단계 1회(또는 plastic 2구간의 한 구간 — `phase` 1|2, history `stage_phase`). 최적화기 인스턴스는 호출마다 새로 만든다."""
    prev_phase = getattr(ev, "stage_phase", None)
    ev.stage_phase = phase
    try:
        return _run_stage(stage, space, opt_spec, base_theta, cap, ev, services, spec, t_start, wall, first_stage,
                          total_offset, total_budget, record_stage=record_stage, elastic_only=elastic_only, phase=phase)
    finally:
        ev.stage_phase = prev_phase


def _run_stage(stage: str, space: ParamSpace, opt_spec: tuple[str, Mapping[str, Any]], base_theta: dict[str, float],
               cap: int, ev: Evaluator, services: Any, spec: CalibrationSpec, t_start: float, wall: float,
               first_stage: bool, total_offset: int, total_budget: int, *, record_stage: str | None,
               elastic_only: bool | None, phase: int | None) -> StageResult:
    cfg, reg = services.config, services.registry
    sel = selection_mode(cfg)
    oname = reg.resolve_name("optimizer", opt_spec[0])
    oentry = reg.enabled_entry("optimizer", oname)
    opt = reg.create("optimizer", oname, dict(opt_spec[1] or {}))
    names = space.names()
    opt.setup(space, int(spec.seed), [{n: float(base_theta[n]) for n in names}])
    # R8: plastic 변수가 있을 때만 탄성 전용 카드. 소성 변수가 전부 고정(또는 없음)이면 고정 카드 전체(탄소성 포함)로 E 피팅
    if elastic_only is None:
        elastic_only = stage == "elastic" and ev.prep.has_plastic
    hstage = record_stage or stage
    k = int(cfg.get("engine.stagnation.k"))
    rel_tol = float(cfg.get("engine.stagnation.rel_tol"))
    window = max(1, k * (len(names) + 1))
    n_check = max(1, min(3, cap))
    abort_cfg = bool(cfg.get("engine.abort_if_initial_all_failed"))
    best: EvalRecord | None = None
    hist: list[float] = []  # 단계 최적의 J + J_reg(convergence 산출물, 1.6과 같은 값)
    key_hist: list[float] = []  # (1.7) 정체 판정 = 단계 최적의 선택 목적(Φ 또는 1.6 J + J_reg)
    n = failed = n_pen = n_fb = 0
    reason = "budget"
    first_failed = 0
    tag = ev.log_tag
    ptag = f" phase={phase}" if phase is not None else ""
    log.info("%sstage %s start:%s optimizer=%s/%s params=[%s] cap=%d used=%d/%d elastic_only=%d window=%d", tag, hstage,
             ptag, oname, oentry.version, ",".join(names), cap, total_offset, total_budget, int(bool(elastic_only)),
             window)
    while True:
        # 판정 순서(계약 1.6·1.7): 예산 → 시간 → 최적화기 정지, 정체는 평가 직후. 최적화기 정지가 예산·정체와 같은 평가에서
        # 겹치면 per_stage.reason 은 엔진 사유(budget·stagnation) — 최적화기 사유는 로그 opt_stop 에만 남는다
        if n >= cap:
            reason = "budget"
            break
        if time.monotonic() - t_start >= wall:
            reason = "wall_time"
            break
        sig = opt.suggest_stop()
        if sig.stop:
            reason = "converged"
            break
        th = opt.ask(1)[0]
        rec = ev.evaluate({**base_theta, **th}, hstage, elastic_only=elastic_only)
        n += 1
        is_best = _better(rec, best, sel)
        if is_best:
            best = rec
        ev.finish(rec, is_best=is_best)
        opt.tell([th], [rec.outcome()])
        if getattr(rec, "penalized", False):
            n_pen += 1
        if fallback_used(rec):
            n_fb += 1
        if rec.failed:
            failed += 1
            if n <= n_check:
                first_failed += 1
        if first_stage and abort_cfg and n == n_check and first_failed == n_check:
            log.error("%sstage %s abort: %s (first %d evaluations all failed)", tag, hstage, E.ALL_INITIAL_RUNS_FAILED,
                      n_check)
            raise EngineFailure(E.ALL_INITIAL_RUNS_FAILED, f"first {n_check} evaluations all failed")
        hist.append(best.objective if best is not None else math.inf)
        key_hist.append(selection_value(best, sel) if best is not None else math.inf)
        services.progress(hstage, stage_iter=n, iter=total_offset + n, max_evaluations=total_budget,
                          evaluations_failed=failed, best_J_stage=float(best.J) if best else None,
                          best_J=float(best.J) if best else None, elapsed_s=time.monotonic() - t_start)
        if n > window:
            old = key_hist[-window - 1]
            if math.isfinite(old) and old > 0 and (old - key_hist[-1]) / old < rel_tol:
                reason = "stagnation"
                break
    # reason = 단계 종료 사유(결과 JSON per_stage.reason 과 같은 값, 계약 1.6 그대로). opt_stop = 최적화기 내부 종료 사유(로그
    # 전용, 계약 1.7 로그 키): 최적화기가 스스로 멈췄으면 그 사유(lsq: converged·max_iter·frozen — 예산·정체와 같은 평가에서
    # 겹쳐 reason 이 budget·stagnation 이어도), 멈추지 않았는데 엔진이 단계를 끝냈으면 none. (1.7) reason_detail 도 같은 판정:
    # 최적화기가 멈췄으면 StopSignal.detail(빈 값이면 reason), 아니면 reason
    stopped = reason == "converged" or _opt_stopped(opt)
    opt_stop = _opt_stop_detail(opt) if stopped else "none"
    detail = (_stop_signal_detail(opt) or reason) if stopped else reason
    log.info("%sstage %s end:%s reason=%s opt_stop=%s evals=%d failed=%d best_eval=%s best_J=%s best_valid=%s "
             "elapsed_s=%.1f", tag, hstage, ptag, reason, opt_stop, n, failed,
             f"{best.eval_index:05d}" if best is not None else "-",
             f"{best.J:.6e}" if best is not None else "-", int(best.valid) if best is not None else "-",
             time.monotonic() - t_start)
    if first_stage and abort_cfg and 0 < n <= n_check and first_failed == n:
        log.error("%sstage %s abort: %s (all %d initial evaluations failed)", tag, hstage, E.ALL_INITIAL_RUNS_FAILED, n)
        raise EngineFailure(E.ALL_INITIAL_RUNS_FAILED, f"all {n} initial evaluations failed")
    return StageResult(stage=hstage, names=names, space=space, best=best, evaluations=n, failed=failed, reason=reason,
                       best_J_history=hist, optimizer=(oname, oentry.version), reason_detail=detail,
                       optimizer_stats=_opt_diagnostics(opt), penalized=n_pen, fallback=n_fb, opt_stopped=bool(stopped))


def _diagnostics(prep: Prepared, ev: Evaluator, stage_results: list[StageResult], final_theta: dict[str, float],
                 services: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], dict[str, Any], int]:
    cfg = services.config
    if not bool(cfg.get("identifiability.post_fit")):
        return [], [], [], {}, 0
    need = sum(len(sr.names) for sr in stage_results if sr.best is not None)
    if need > int(cfg.get("identifiability.max_extra_evals")):
        return [], [], [{"code": E.DIAGNOSTICS_SKIPPED, "message": f"차분 평가 {need}회 > identifiability.max_extra_evals"}], {}, 0
    h = float(cfg.get("identifiability.fd_step_rel"))
    post, flags, warns, raw = [], [], [], {}
    recs: list[dict[str, Any]] = []
    used = 0
    for sr in stage_results:
        if sr.best is None or not sr.names:
            continue
        services.progress("diagnostics", stage_iter=used)
        base = {**final_theta}
        base.update({n: sr.best.theta[n] for n in sr.names})
        r0 = sr.best.residual
        S = np.zeros((len(r0), len(sr.names)))
        for j, (name, p) in enumerate(zip(sr.names, sr.space.params)):
            v = float(base[name])
            if v > 0:
                v2 = v * (1.0 + h)
                if v2 > p.upper:
                    v2 = v * (1.0 - h)
                dl = math.log(v2 / v)
            else:
                step = h * (p.upper - p.lower)
                v2 = min(v + step, p.upper)
                dl = (v2 - v) / max(step, 1e-300) * h  # 0 근처: 범위 기준 상대 스텝(h·range)을 ln 스텝 h로 간주
            th = {**base, name: v2}
            rec = ev.evaluate(th, sr.stage, elastic_only=(sr.stage == "elastic" and prep.has_plastic),
                              history_stage="diagnostics")
            ev.finish(rec, is_best=False)
            used += 1
            if len(rec.residual) == len(r0) and dl != 0:
                S[:, j] = (rec.residual - r0) / dl
        entry, fl, rc = IDF.posterior(list(sr.names), S, r0, cfg, stage=sr.stage, evaluations=len(sr.names))
        fdiag = IDF.friction_diagnostics(list(sr.names), entry["correlation"], cfg, stage=sr.stage,
                                         barrel_tests=_barrel_tests(prep))
        if fdiag is not None:
            entry["friction"] = fdiag[0]
            fl = list(fl) + fdiag[1]
            rc = list(rc) + fdiag[2]
        post.append(entry)
        flags.extend(fl)
        recs.extend(rc)
        raw[sr.stage] = {"params": list(sr.names), "S": S.tolist(), "residual_norm": float(np.linalg.norm(r0))}
    raw["recommendations"] = recs
    return post, flags, warns, raw, used


def run_calibration(spec: CalibrationSpec, services: Any) -> Mapping[str, Any]:
    """식별 실행. 본체는 `_run_calibration` — 여기서는 잡 로그 파일을 붙이고 시작·종료·실패를 기록만 한다(예외는 그대로 올린다)."""
    tag = f"job={spec.job_id} "
    handler = _attach_job_log(services)
    t0 = time.monotonic()
    try:
        result = _run_calibration(spec, services, tag)
        log.info("%scalibration end: ok elapsed_s=%.1f", tag, time.monotonic() - t0)
        return result
    except CalibrationCancelled:
        log.info("%scalibration end: cancelled elapsed_s=%.1f", tag, time.monotonic() - t0)
        raise
    except EngineFailure as e:
        log.error("%scalibration end: failed code=%s elapsed_s=%.1f message=%r", tag, e.code, time.monotonic() - t0,
                  log_text(e))
        raise
    except Exception as e:  # noqa: BLE001
        log.error("%scalibration end: failed code=%s elapsed_s=%.1f exception=%s", tag, E.INTERNAL_ERROR,
                  time.monotonic() - t0, type(e).__name__)
        raise
    finally:
        _detach_job_log(handler)


def _run_calibration(spec: CalibrationSpec, services: Any, tag: str) -> Mapping[str, Any]:
    t_start = time.monotonic()
    created_at = datetime.now(timezone.utc).isoformat()
    cfg = services.config
    services.progress("preprocess")
    prep = preprocess(spec, services)
    errs = [i for i in prep.issues if i.severity == "error"]
    if errs:
        raise EngineFailure(E.INTERNAL_ERROR, "preprocess failed: " + "; ".join(f"{i.code}: {i.message}" for i in errs))
    es = prep.elastic
    if es is not None and es.unsupported_explicit is not None:  # 검증(⑨ preflight)을 거친 잡에서는 일어나지 않는다
        raise EngineFailure(E.INTERNAL_ERROR, f"{E.ELASTIC_METHOD_UNSUPPORTED}: elastic.method = direct 적용 밖 "
                                              f"({es.unsupported_explicit})")
    direct = es is not None and es.direct  # (1.8) testspec.md §8.9 — elastic 단계 대신 elastic_direct(FE 0회)
    if direct:
        services.progress("elastic_direct")
    n_budget, wall, tmo = _budget(spec, cfg)
    ev = Evaluator(prep, services, spec.solver[0], spec.solver[1], tmo)
    ev.log_tag = tag
    prep.precheck = _precheck(prep, cfg)
    if E.IDENTIFIABILITY_LOW_DATA in prep.precheck["codes"]:
        prep.warnings.append({"code": E.IDENTIFIABILITY_LOW_DATA, "message": "소성 변수 대비 데이터 점 부족"})
    stages = stages_of(prep.space)
    log.info("%scalibration start: solver=%s/%s stages=[%s] params=%d tests=%d cases=%d max_evaluations=%d "
             "max_wall_time_s=%g run_timeout_s=%g seed=%s warnings=[%s]", tag, ev.solver_name, ev.solver_entry.version,
             ",".join(stages), len(prep.space.params), len(prep.tests), sum(len(tc.cases) for tc in prep.tests), n_budget,
             wall, tmo, spec.seed, ",".join(sorted({str(w.get("code")) for w in prep.warnings})))
    theta = dict(prep.initial)
    results: list[StageResult] = []
    used = 0
    from .context import cfg_get

    plan = budget_plan(prep, cfg, n_budget, stages)
    prep.budget_recommended = plan.recommended
    if plan.warning is not None:
        prep.warnings.append(plan.warning)
    joint_on = plan.joint_on
    if direct:
        es.joint_kinds = direct_joint_kinds(es, cfg) if joint_on else {}
    joint_reserve = plan.joint_reserve  # (1.7) 하한 적용값. plastic 시작 시 클램프로 줄 수 있다(testspec.md §8.2)
    # (1.4) friction_check 예약: 2·(체크 대상 시험 수), plastic 단계가 있을 때 (testspec.md §8.4)
    fc_targets = plan.fc_targets
    fc_reserve = 2 * len(fc_targets)
    fc_done = not fc_targets
    space = prep.space
    final_sr: StageResult | None = None
    for si, st in enumerate(stages):
        if st == "plastic" and not fc_done:
            fc_done = True
            share = n_budget - used - joint_reserve - fc_reserve
            services.progress("friction_check")
            log.info("%sstage friction_check start: targets=%d share=%d", tag, len(fc_targets), share)
            fixed, n_fc = FC.run_phase(prep, ev, services, theta, budget_ok=share >= 2, warnings=prep.warnings)
            log.info("%sstage friction_check end: evals=%d fixed={%s}", tag, n_fc,
                     " ".join(f"{k}={float(v):.6g}" for k, v in fixed.items()))
            used += n_fc
            prep.friction_check_evals = n_fc
            prep.fixed_test_params.update(fixed)
            theta.update(fixed)
            if fixed:
                keep = tuple(p for p in space.params if p.name not in fixed)
                kn = {p.name for p in keep}
                space = ParamSpace(keep, tuple(c for c in space.constraints if all(n in kn for n in c.params)))
            fc_reserve = 0
            if direct and fixed:  # (1.8) testspec.md §8.9.2·§8.9.11: 체크가 μ를 모두 고정하면 기본 경로, (i)이 아니면 예약 반환
                _direct_after_check(prep, space)
                es.joint_kinds = direct_joint_kinds(es, cfg)
                if joint_on and not es.joint_kinds:
                    joint_on, joint_reserve = False, 0
                    log.info("%sjoint reserve released: no joint kind after friction_check", tag)
        sub = _subset(space, st)
        remaining = n_budget - used
        if not sub.params:  # (1.4) 체크로 μ가 고정돼 단계 변수가 남지 않음
            continue
        if remaining <= 0:
            log.warning("%sstage %s skipped: no budget left (used=%d/%d)", tag, st, used, n_budget)
            results.append(StageResult(st, sub.names(), sub, None, 0, 0, "budget"))
            continue
        later = len(stages) - si - 1
        two: tuple[tuple[str, ...], int] | None = None
        if st == "elastic" and later > 0:
            cap = max(1, min(remaining - later, int(math.ceil(0.3 * n_budget))))
        elif st == "plastic":
            # (1.7) 예약 클램프·2구간 조건 (testspec.md §8.2·§8.7)
            F = phase1_fixed(prep, sub, cfg)
            d_p = len(sub.params)
            d_1 = (d_p - len(F)) if F else None
            cap, joint_reserve, use_two = plastic_cap(remaining - later - fc_reserve, joint_reserve if joint_on else 0,
                                                      plan.joint_base if joint_on else 0, d_p, d_1)
            if use_two:
                two = (F, int(d_1))  # type: ignore[arg-type]
            if joint_reserve != plan.joint_reserve:
                log.info("%sjoint reserve clamped: %d -> %d (plastic cap=%d)", tag, plan.joint_reserve, joint_reserve, cap)
        else:
            reserve = fc_reserve if st != "elastic" else 0
            cap = max(1, remaining - later - reserve)
        opt_spec = _stage_optimizer(spec, cfg, st)
        services.progress(st)
        if two is not None:
            sr = _plastic_two_phase(sub, two[0], opt_spec, theta, cap, ev, services, spec, t_start, wall, si == 0, used,
                                    n_budget)
        elif direct and st == "plastic" and es.rank == 2:  # (1.8) K1 — testspec.md §8.9.9 순위 2
            sr = _plastic_k1(prep, sub, opt_spec, theta, cap, ev, services, spec, t_start, wall, si == 0, used, n_budget,
                             joint_reserve if joint_on else 0)
        else:
            sr = run_stage(st, sub, opt_spec, theta, cap, ev, services, spec, t_start, wall, si == 0, used, n_budget)
        used += sr.evaluations
        results.append(sr)
        if sr.best is None or not sr.best.valid:
            code = E.WALL_TIME_EXCEEDED_NO_VALID if sr.reason == "wall_time" else E.BUDGET_EXHAUSTED_NO_VALID
            raise EngineFailure(code, f"stage {st}: no valid evaluation")
        theta.update({n: sr.best.theta[n] for n in sr.names})
        final_sr = sr
        if st == "plastic" and joint_on and n_budget - used > 0:
            jr = _joint_stage(prep, ev, services, spec, theta, sr, min(joint_reserve, n_budget - used), t_start, wall,
                              used, n_budget, e_params=(direct_joint_params(prep, cfg) if direct else None))
            jr.reserved_evaluations = int(joint_reserve)
            used += jr.evaluations
            results.append(jr)
            if jr.accepted:
                theta.update({n: jr.best.theta[n] for n in jr.names})
                final_sr = jr
    if not fc_done and fc_targets:  # plastic 단계가 실행되지 않은 잡: 체크 생략 기록
        FC.run_phase(prep, ev, services, theta, budget_ok=False, warnings=prep.warnings)
    # 최종 평가 기록: 최종 채택 단계 최적점. 탄성 전용 카드로만 평가됐는데 테이블 카드가 있으면 전체 카드로 1회 더(예산 밖).
    final_rec = final_sr.best if final_sr is not None else None
    needs_full = any(m.table is not None for m in _final_materials(prep, theta).values())
    if direct and final_rec is None:  # (1.8) 탄성 전용 direct 잡: 최적점 기록 평가 1회(예산 밖, testspec.md §8.9.2)
        final_rec = ev.evaluate(theta, "elastic_direct", elastic_only=False, history_stage="elastic_direct")
        ev.finish(final_rec, is_best=True)
        es.record_eval_index = int(final_rec.eval_index)
        if not final_rec.valid:
            raise EngineFailure(E.BUDGET_EXHAUSTED_NO_VALID, "elastic_direct record evaluation failed")
    if final_rec is None or (final_sr is not None and final_sr.stage == "elastic" and needs_full and prep.has_plastic):
        final_rec = ev.evaluate(theta, "final", elastic_only=False, history_stage="diagnostics")
        ev.finish(final_rec, is_best=True)
        if not final_rec.valid:
            raise EngineFailure(E.BUDGET_EXHAUSTED_NO_VALID, "final evaluation failed")
    services.progress("diagnostics")
    log.info("%sstage diagnostics start: used=%d/%d final_stage=%s", tag, used, n_budget,
             final_sr.stage if final_sr is not None else "-")
    diag_stages = [r for r in results if r.stage != "joint"]
    if final_sr is not None and final_sr.stage == "joint":  # 사후 진단은 최종 채택 단계 기준(1.2)
        diag_stages = [final_sr]
    post, flags, dwarn, diag_raw, n_diag = _diagnostics(prep, ev, diag_stages, theta, services)
    log.info("%sstage diagnostics end: extra_evals=%d flags=%d", tag, n_diag, len(flags))
    services.progress("finalize")
    return finalize(prep=prep, ev=ev, services=services, results=results, theta=theta, final_rec=final_rec,
                    post_fit=post, flags=flags, diag_warnings=dwarn, diag_raw=diag_raw, n_budget=n_budget,
                    t_start=t_start, wall=wall, created_at=created_at)


def _barrel_tests(prep: Prepared) -> set[str]:
    return {tc.key for tc in prep.tests if any(r.kind == "scalar" for r in tc.responses)}


def _joint_stage(prep: Prepared, ev: Evaluator, services: Any, spec: CalibrationSpec, theta: dict[str, float],
                 plastic: StageResult, cap: int, t_start: float, wall: float, used: int, n_budget: int, *,
                 e_params: list[Any] | None = None) -> StageResult:
    """(1.2, testspec.md §8.2) E + plastic 변수 공동 재정밀화. E 범위 E₁(1±r)∩원범위, 초기점 = plastic 최적.
    (1.8) direct 모드는 `e_params` = joint가 푸는 종류별 E 변수(testspec.md §8.9.11 범위, 초기값 = 단계 확정값)."""
    from dataclasses import replace as _r

    from .context import cfg_get

    r = float(cfg_get(services.config, "engine.stages.joint.e_bound_rel"))
    params = []
    base = theta
    if e_params is not None:
        params.extend(e_params)
        base = {**theta, **{p.name: float(p.initial) for p in e_params}}
    else:
        for p in prep.space.params:
            if p.stage == "elastic" and not p.name.startswith("_test.") and p.name.endswith(".E"):
                e1 = float(theta[p.name])
                lo, hi = max(p.lower, e1 * (1 - r)), min(p.upper, e1 * (1 + r))
                params.append(_r(p, lower=lo, upper=hi, initial=min(max(e1, lo), hi)))
    for p in plastic.space.params:
        params.append(_r(p, initial=float(theta[p.name])))
    names = {p.name for p in params}
    space = ParamSpace(tuple(params), tuple(c for c in prep.space.constraints if all(n in names for n in c.params)))
    oname = str(cfg_get(services.config, "engine.stages.joint.optimizer") or "lsq")
    services.progress("joint")
    jr = run_stage("joint", space, (oname, {}), base, cap, ev, services, spec, t_start, wall, False, used, n_budget,
                   record_stage="joint", elastic_only=False)
    # (1.7) 채택 비교 = 선택 목적: Φ_joint ≤ Φ_plastic (`j_plus_reg`면 1.2–1.6의 J_joint ≤ J_plastic)
    sel = selection_mode(services.config)
    if sel == "residual_sq":
        ok = jr.best is not None and plastic.best is not None and phi(jr.best) <= phi(plastic.best)
    else:
        ok = jr.best is not None and plastic.best is not None and jr.best.J <= plastic.best.J
    jr.accepted = bool(ok and jr.best is not None and jr.best.valid)
    log.info("%sstage joint result: accepted=%d J_joint=%s J_plastic=%s Phi_joint=%s Phi_plastic=%s", ev.log_tag,
             int(jr.accepted), f"{jr.best.J:.6e}" if jr.best is not None else "-",
             f"{plastic.best.J:.6e}" if plastic.best is not None else "-",
             f"{phi(jr.best):.6e}" if jr.best is not None else "-",
             f"{phi(plastic.best):.6e}" if plastic.best is not None else "-")
    return jr


def _plastic_two_phase(sub: ParamSpace, fixed: tuple[str, ...], opt_spec: tuple[str, Mapping[str, Any]],
                       theta: dict[str, float], cap_p: int, ev: Evaluator, services: Any, spec: CalibrationSpec,
                       t_start: float, wall: float, first_stage: bool, used: int, n_budget: int) -> StageResult:
    """(1.7, testspec.md §8.7) 모드 B plastic 2구간. 1구간: 변수 = plastic 식별 변수 − F(F는 단계 초기값으로 고정), 상한
    cap₁ = min(max(d₁ + 1, ⌊r·cap_p⌋), cap_p − (d_p + 1)). 2구간: 변수 전부, 초기점 = 1구간 최적(유효 평가가 없으면 단계
    초기점), 상한 cap₂ = cap_p − 1구간 사용 수. 구간마다 새 최적화기 인스턴스. 단계 최적 = 두 구간 평가 전체에서 선택 목적으로
    고른 점, 평가·실패 수는 합, 종료 사유·reason_detail·optimizer_stats = 2구간 것. history `stage = plastic` + `stage_phase`."""
    from dataclasses import replace as _r

    from .context import cfg_get

    cfg = services.config
    sel = selection_mode(cfg)
    r = float(cfg_get(cfg, "engine.stages.plastic.two_phase.first_fraction", 0.4))
    fs = set(fixed)
    p1 = tuple(p for p in sub.params if p.name not in fs)
    d_p, d_1 = len(sub.params), len(p1)
    cap1 = phase1_cap(cap_p, d_1, d_p, r)
    n1 = {p.name for p in p1}
    sp1 = ParamSpace(p1, tuple(c for c in sub.constraints if all(n in n1 for n in c.params)))
    s1 = run_stage("plastic", sp1, opt_spec, theta, cap1, ev, services, spec, t_start, wall, first_stage, used, n_budget,
                   phase=1)
    base2 = dict(theta)
    if s1.best is not None and s1.best.valid:
        base2.update({n: s1.best.theta[n] for n in s1.names})
    cap2 = cap_p - s1.evaluations
    s2: StageResult | None = None
    if cap2 > 0:
        sp2 = ParamSpace(tuple(_r(p, initial=min(max(float(base2[p.name]), p.lower), p.upper)) for p in sub.params),
                         sub.constraints)
        s2 = run_stage("plastic", sp2, opt_spec, base2, cap2, ev, services, spec, t_start, wall, False,
                       used + s1.evaluations, n_budget, phase=2)
    best = s1.best
    if s2 is not None and s2.best is not None and _better(s2.best, best, sel):
        best = s2.best
    last = s2 if s2 is not None else s1
    reason = s2.reason if s2 is not None else "budget"
    detail = s2.reason_detail if s2 is not None else "budget"

    def _ph(i: int, sr: StageResult, fp: list[str]) -> dict[str, Any]:
        return {"index": i, "fixed_params": fp, "evaluations": sr.evaluations, "reason": sr.reason,
                "reason_detail": sr.reason_detail or sr.reason,
                "best_eval_index": (sr.best.eval_index if sr.best is not None else None)}

    phases = [_ph(1, s1, sorted(fs))] + ([_ph(2, s2, [])] if s2 is not None else [])
    parts = [s1] + ([s2] if s2 is not None else [])
    return StageResult(stage="plastic", names=sub.names(), space=sub, best=best,
                       evaluations=sum(x.evaluations for x in parts), failed=sum(x.failed for x in parts), reason=reason,
                       best_J_history=[v for x in parts for v in x.best_J_history], optimizer=last.optimizer,
                       reason_detail=detail, optimizer_stats=dict(last.optimizer_stats),
                       penalized=sum(x.penalized for x in parts), fallback=sum(x.fallback for x in parts),
                       opt_stopped=bool(s2.opt_stopped) if s2 is not None else False, phases=phases)


# --------------------------------------------------------------------------------------
# (1.8) direct 모드: 종류별 joint·μ 식별 압축 순위·K1 (testspec.md §8.9.9·§8.9.11)
# --------------------------------------------------------------------------------------
def direct_joint_kinds(es: Any, cfg: Any) -> dict[str, str]:
    """joint가 E를 푸는 모듈러스 종류 → 사유(testspec.md §8.9.11). `engine.stages.joint.enabled = false`면 없음. 압축 순위 1은
    (ii)와 무관하게 없음(`mu_input_compression`), 순위 3은 (i) `friction_identified`(켬), 그 밖(순위 2·기본 경로 압축·다른
    종류)은 (ii) `engine.elastic_direct.joint = on`일 때 `config_on`."""
    from .context import cfg_get

    if not bool(cfg_get(cfg, "engine.stages.joint.enabled")):
        return {}
    on = str(cfg_get(cfg, "engine.elastic_direct.joint", "off") or "off") == "on"
    out: dict[str, str] = {}
    for k in es.kinds:
        if k == "compressive" and es.rank == 1:
            continue
        if k == "compressive" and es.rank == 3:
            out[k] = "friction_identified"
        elif on:
            out[k] = "config_on"
    return out


def _direct_after_check(prep: Prepared, space: ParamSpace) -> None:
    """friction_check 뒤 순위 다시 판정(testspec.md §8.9.2 「체크가 모든 μ를 고정하면 첫 행과 같다」): μ가 식별 변수로 남은
    μ 식별 압축이 없으면 순위 None(기본 경로 — μ₀ = 고정값이라 E_d는 다시 계산하지 않는다).

    순위 1(결합에 남은 사용자 입력 μ 압축 — 잡 시작 시 결합 기준, testspec.md §8.9.9 ②·§8.9.2 첫 행)은 체크 뒤에도 그대로 둔다:
    압축 E는 체크와 무관하게 사용자 입력 μ 압축의 직접 E이고 joint 변수가 아니다(`mu_input_compression`, result.md §4.14 사유
    우선순위). 다시 판정하는 것은 순위 2·3뿐이다."""
    from . import elastic_direct as ED

    es = prep.elastic
    if es.rank == 1:
        return
    names = set(space.names())
    left = any(t.kind == "compressive" and t.mu_class == "identified" and t.mu_param in names for t in es.tests.values())
    comp = es.combined.get("compressive")
    es.rank = ED.compression_rank(identified=left, user_input_remaining=bool(comp and comp.user_input_remaining),
                                  other_kinds=len(es.kinds) > 1) if comp is not None else None


def direct_joint_params(prep: Prepared, cfg: Any) -> list[Any]:
    """joint 단계의 종류별 E 변수(testspec.md §8.9.11): 이름 `es.theta_names[k]`, 범위 (ii) E_d,k·[1 − r, 1 + r] / (i)
    [E_d(μ_hi)·(1 − r), E_d(μ_lo)·(1 + r)](운동학 `end_friction = false`면 (ii)와 같음) ∩ 원 범위, 초기값 = 단계 확정값."""
    from dataclasses import replace as _r

    from . import elastic_direct as ED
    from .context import direct_recombine

    es = prep.elastic
    p0 = es.E_param
    out = []
    es.joint_bounds = {}
    for k, why in es.joint_kinds.items():
        E_d = float(es.E_by_kind[k])
        orig = (float(p0.lower), float(p0.upper)) if p0 is not None else None
        mu_range = None
        if why == "friction_identified" and getattr(es.kinematics, "end_friction", False):
            lo_mu, hi_mu = {}, {}
            for t in es.tests.values():
                if t.kind != k or t.mu_class != "identified" or t.mu_param is None:
                    continue
                ps = next((q for q in prep.space.params if q.name == t.mu_param), None)
                if ps is None:
                    continue
                lo_mu[t.test_key], hi_mu[t.test_key] = float(ps.lower), float(ps.upper)
            if hi_mu:
                mu_range = (float(direct_recombine(es, k, hi_mu)[0].value), float(direct_recombine(es, k, lo_mu)[0].value))
        b = ED.joint_bounds(E_d, cfg, mu_range=mu_range, bounds=orig)
        if b is None:  # 원 범위와 교집합이 빔 — 단계 확정값을 원 범위로 자른 한 점
            v = min(max(E_d, orig[0]), orig[1]) if orig else E_d
            b = (v, v)
        es.joint_bounds[k] = (float(b[0]), float(b[1]))
        base = p0 if p0 is not None else None
        init = min(max(E_d, b[0]), b[1])
        if base is not None:
            out.append(_r(base, name=es.theta_names[k], lower=float(b[0]), upper=float(b[1]), initial=float(init)))
        else:
            out.append(ParamSpec(es.theta_names[k], "Pa", float(b[0]), float(b[1]), float(init), "log", "elastic",
                                 f"Young's modulus ({k})"))
    return out


def _plastic_k1(prep: Prepared, sub: ParamSpace, opt_spec: tuple[str, Mapping[str, Any]], theta: dict[str, float],
                cap: int, ev: Evaluator, services: Any, spec: CalibrationSpec, t_start: float, wall: float,
                first_stage: bool, used: int, n_budget: int, joint_reserve: int) -> StageResult:
    """(1.8, testspec.md §8.9.9 순위 2 (a)–(f), 사용자 결정 K1) μ 식별 압축 + 다른 종류 시험. plastic 1회차(압축 FE = E(μ₀)) →
    1회차 최적 μ̂로 β·K 재계산(FE 0회) → |δ| > `friction_update_tol`이면 plastic 2회차 1번(같은 초기점·변수·범위, 새 최적화기,
    상한 = N − 사용 수 − joint 예약 — 1회차 사용 수보다 작으면 `skipped_budget`). 카드 E = 마지막 회차 FE의 E. 결과는
    `per_stage.plastic.evaluations` = 두 회차 합, 그 밖은 2회차 값(실패·벌점·폴백 수는 합), history 두 회차 모두
    `stage = plastic`(`stage_phase` null). 기록 `es.friction_update`(result.md §4.14)."""
    from .context import cfg_get, direct_recombine

    cfg = services.config
    es = prep.elastic
    theta0 = dict(theta)
    s1 = run_stage("plastic", sub, opt_spec, theta0, cap, ev, services, spec, t_start, wall, first_stage, used, n_budget)
    ident = [t for t in es.tests.values() if t.kind == "compressive" and t.mu_class == "identified"]
    if s1.best is None or not s1.best.valid:
        return s1

    def mus(rec: Any) -> dict[str, float]:
        out = {}
        for t in ident:
            v = rec.theta.get(t.mu_param) if t.mu_param else None
            if v is None:
                v = prep.fixed_test_params.get(t.mu_param or "", t.mu0)
            out[t.test_key] = float(v) if v is not None else float("nan")
        return out

    mu0 = {t.test_key: float(t.mu0) for t in ident if t.mu0 is not None}
    mu_hat = mus(s1.best)
    E0 = float(es.E_by_kind["compressive"])
    c_hat, convs = direct_recombine(es, "compressive", mu_hat)
    E1 = float(c_hat.value)  # type: ignore[arg-type]
    delta = E1 / E0 - 1.0
    tol = float(cfg_get(cfg, "engine.elastic_direct.friction_update_tol", 0.003))

    def _pass(i: int, sr: StageResult, E: float) -> dict[str, Any]:
        return {"index": i, "E": E, "evaluations": sr.evaluations,
                "best_eval_index": (sr.best.eval_index if sr.best is not None else None), "reason": sr.reason,
                "mu": (mus(sr.best) if sr.best is not None else {})}

    passes = [_pass(1, s1, E0)]
    s2: StageResult | None = None
    if not getattr(es.kinematics, "end_friction", False):
        status = "no_friction_correction"
    elif abs(delta) <= tol:
        status = "within_tol"
    else:
        avail = n_budget - (used + s1.evaluations) - int(joint_reserve)
        if avail < s1.evaluations:
            status = "skipped_budget"
        else:
            status = "rerun"
            es.E_by_kind["compressive"] = E1
            es.combined["compressive"] = c_hat
            for t in ident:  # 카드 E를 만든 β·K·μ (§8.9.9 「기록」)
                for r, conv in zip(t.runs, convs.get(t.test_key, [])):
                    if conv is not None:
                        r.conv = conv
                        r.est = r.est.with_factor(float(conv.factor))
                t.mu_used, t.mu_source = mu_hat[t.test_key], "identified_plastic"
            ev_log = getattr(ev, "log_tag", "")
            log.info("%sstage plastic K1 rerun: E(mu0)=%.6g E(mu_hat)=%.6g rel_change=%.4g cap=%d", ev_log, E0, E1, delta,
                     avail)
            s2 = run_stage("plastic", sub, opt_spec, theta0, avail, ev, services, spec, t_start, wall, False,
                           used + s1.evaluations, n_budget)
            passes.append(_pass(2, s2, E1))
    es.friction_update = {"rule": "identified_mu", "status": status, "tol": tol, "mu_initial": mu0, "mu_identified": mu_hat,
                          "E_initial": E0, "E_identified": E1, "rel_change": delta, "passes": passes}
    if s2 is None:
        return s1
    parts = [s1, s2]
    return StageResult(stage="plastic", names=s2.names, space=s2.space, best=s2.best,
                       evaluations=s1.evaluations + s2.evaluations, failed=s1.failed + s2.failed, reason=s2.reason,
                       best_J_history=[v for x in parts for v in x.best_J_history], optimizer=s2.optimizer,
                       reason_detail=s2.reason_detail, optimizer_stats=dict(s2.optimizer_stats),
                       penalized=s1.penalized + s2.penalized, fallback=s1.fallback + s2.fallback,
                       opt_stopped=s2.opt_stopped)


# --------------------------------------------------------------------------------------
# (1.7) 예산: joint 예약 하한·클램프, 2구간 조건, 권장 예산 (testspec.md §8.2·§8.7)
# --------------------------------------------------------------------------------------
@dataclass
class BudgetPlan:
    joint_on: bool
    joint_reserve: int  # R_j (하한 적용, 클램프 전)
    joint_base: int  # R_base (명시값 또는 ceil(0.2·N))
    joint_explicit: int | None
    n_it: int
    d_elastic: int
    d_plastic: int
    d_joint: int
    recommended: int  # N_rec
    fc_targets: list[Any]
    warning: dict[str, Any] | None = None


def joint_reserve(n_budget: int, explicit: int | None, n_it: int, d_j: int) -> tuple[int, int]:
    """(R_j, R_base). 명시값이면 그대로(하한 없음), null이면 max(ceil(0.2·N), n_it·(d_j + 1))."""
    if explicit:
        return int(explicit), int(explicit)
    base = int(math.ceil(0.2 * n_budget))
    return max(base, int(n_it) * (int(d_j) + 1)), base


def plastic_cap(avail: int, r_j: int, r_base: int, d_p: int, d_1: int | None) -> tuple[int, int, bool]:
    """plastic 단계 상한·joint 예약 클램프·2구간 조건 (e). `avail` = 남은 평가 − 뒤 단계 수(− friction_check 예약),
    `d_1` = 1구간 변수 수(2구간 조건 (a)–(d)를 만족할 때만, 아니면 None). 반환 (cap_p, R_j(클램프 뒤), 2구간 사용).

    cap_p = avail − R_j < P_min이고 R_j > R_base이면 R_j ← max(R_base, R_j − (P_min − cap_p)). P_min = d_p + 1, 2구간 후보면
    (d₁ + 1) + (d_p + 1). 그래도 모자라면 1.6 규칙 cap_p = max(1, avail − R_j). 2구간 = 후보이고 cap_p ≥ (d₁ + 1) + (d_p + 1)."""
    p_two = (d_1 + 1) + (d_p + 1) if d_1 is not None else None
    p_min = p_two if p_two is not None else d_p + 1
    cap = avail - r_j
    if cap < p_min and r_j > r_base:
        r_j = max(r_base, r_j - (p_min - cap))
        cap = avail - r_j
    cap = max(1, cap)
    return cap, r_j, bool(p_two is not None and cap >= p_two)


def phase1_cap(cap_p: int, d_1: int, d_p: int, r: float) -> int:
    """cap₁ = min(max(d₁ + 1, ⌊r·cap_p⌋), cap_p − (d_p + 1))."""
    return int(min(max(d_1 + 1, int(math.floor(r * cap_p))), cap_p - (d_p + 1)))


def phase1_fixed(prep: Prepared, sub: ParamSpace, cfg: Any) -> tuple[str, ...]:
    """2구간 고정 집합 F(조건 (a)–(d) 중 하나라도 아니면 ()). F = identify 슬롯마다 `plastic_phase1_fixed` 지역 이름을
    `{slot}.{param}`으로 바꾼 것 중 plastic 단계 식별 변수인 것(fixed_value로 빠진 변수·비재료 변수는 해당 없음)."""
    from .context import cfg_get

    if not bool(cfg_get(cfg, "engine.stages.plastic.two_phase.enabled", True)):
        return ()
    names = set(sub.names())
    k_p = sum(1 for sc in prep.slots if sc.identify and any(n.startswith(sc.name + ".") for n in names))
    if k_p < int(cfg_get(cfg, "engine.stages.plastic.two_phase.min_plastic_slots", 2) or 2):
        return ()
    F: list[str] = []
    for sc in prep.slots:
        if not sc.identify:
            continue
        try:
            decl = tuple(getattr(sc.model.capabilities(), "plastic_phase1_fixed", ()) or ())
        except Exception:  # noqa: BLE001
            decl = ()
        F.extend(f"{sc.name}.{loc}" for loc in decl if f"{sc.name}.{loc}" in names)
    if not F or len(F) >= len(names):
        return ()
    return tuple(F)


def budget_plan(prep: Prepared, cfg: Any, n_budget: int, stages: list[str] | None = None) -> BudgetPlan:
    """잡 시작 시 예산 계획: joint 예약(하한), 권장 예산 N_rec, `BUDGET_BELOW_RECOMMENDED` 경고(결과·preflight 공용).

    d_e·d_p = elastic·plastic 단계 식별 변수 수(잡 시작 시, 비재료 포함), d_j = identify 슬롯 E 수 + d_p(μ 체크로 고정돼도
    줄이지 않음). N_rec = n_it·[(d_e + 1) + (d_p + 1) + (d_j + 1)] + 2·(μ 체크 대상 시험 수) — 없는 단계의 항은 뺀다."""
    from .context import cfg_get

    stages = stages if stages is not None else stages_of(prep.space)
    joint_on = bool(cfg_get(cfg, "engine.stages.joint.enabled")) and "plastic" in stages
    fc_on = bool(cfg_get(cfg, "engine.stages.friction_check.enabled", True)) and "plastic" in stages
    fc_targets = FC.check_targets(prep) if fc_on else []
    n_it = int(cfg_get(cfg, "engine.stages.joint.min_iterations", 3) or 0)
    d_e = len(_subset(prep.space, "elastic").params)
    d_p = len(_subset(prep.space, "plastic").params)
    n_E = sum(1 for p in prep.space.params if p.stage == "elastic" and not p.name.startswith("_test.")
              and p.name.endswith(".E"))
    es = getattr(prep, "elastic", None)
    if es is not None and es.direct:  # (1.8) testspec.md §8.9.2·§8.9.11: joint는 종류마다, 예약은 joint가 돌 수 있을 때만
        jk = direct_joint_kinds(es, cfg) if joint_on else {}
        joint_on = bool(jk)
        n_E = len(jk)
    d_j = (n_E + d_p) if joint_on else 0
    exp_raw = cfg_get(cfg, "engine.stages.joint.max_evaluations")
    explicit = int(exp_raw) if exp_raw else None
    r_j, r_base = joint_reserve(n_budget, explicit, n_it, d_j) if joint_on else (0, 0)
    rec = n_it * (((d_e + 1) if "elastic" in stages and d_e else 0) + ((d_p + 1) if "plastic" in stages and d_p else 0)
                  + ((d_j + 1) if joint_on else 0)) + 2 * len(fc_targets)
    cond1 = n_budget < rec
    cond2 = joint_on and explicit is not None and explicit < n_it * (d_j + 1)
    warning = None
    if cond1 or cond2:
        ctx: dict[str, Any] = {"max_evaluations": int(n_budget), "recommended": int(rec), "d_elastic": int(d_e),
                               "d_plastic": int(d_p), "d_joint": int(d_j)}
        msg = []
        if cond1:
            msg.append(f"budget.max_evaluations {n_budget} < 권장 최소 {rec}(단계마다 차분 {n_it}반복)")
        if cond2:
            ctx["joint_reserved"] = int(explicit)  # type: ignore[arg-type]
            msg.append(f"engine.stages.joint.max_evaluations {explicit} < {n_it}·(d_j + 1) = {n_it * (d_j + 1)}"
                       f"(joint가 {n_it}반복을 못 돎)")
        warning = {"code": E.BUDGET_BELOW_RECOMMENDED, "message": "; ".join(msg) + " — 잡은 진행", "context": ctx}
    return BudgetPlan(joint_on=joint_on, joint_reserve=int(r_j), joint_base=int(r_base), joint_explicit=explicit,
                      n_it=n_it, d_elastic=d_e, d_plastic=d_p, d_joint=d_j, recommended=int(rec),
                      fc_targets=list(fc_targets), warning=warning)


def _stage_optimizer(spec: CalibrationSpec, cfg: Any, stage: str) -> tuple[str, Mapping[str, Any]]:
    """요청 최적화기(이름이 있으면) → (1.1) engine.stages.{stage}.optimizer → (1.0 별칭) engine.{stage}_stage.optimizer → lsq."""
    from .context import cfg_get

    req = spec.elastic_optimizer if stage == "elastic" else spec.optimizer
    if req and req[0]:
        return req[0], dict(req[1] or {})
    key = "elastic" if stage == "elastic" else "plastic"
    try:
        new_in_table = f"engine.stages.{key}.optimizer" in cfg
    except Exception:
        new_in_table = False
    name = cfg_get(cfg, f"engine.stages.{key}.optimizer") if new_in_table else None
    if not name:
        name = cfg_get(cfg, f"engine.{key}_stage.optimizer") or cfg_get(cfg, f"engine.stages.{key}.optimizer") or "lsq"
    return str(name), {}


def _final_materials(prep: Prepared, theta: Mapping[str, float]):
    from .evaluate import materials_for

    return materials_for(prep, theta, elastic_only=False)


def _precheck(prep: Prepared, cfg: Any) -> dict[str, Any]:
    n_el = sum(1 for p in prep.space.params if p.stage == "elastic" and not p.name.startswith("_test."))
    # (1.4) n_p에 비재료 plastic 단계 변수(μ) 포함 (testspec.md §9.2)
    n_pl = sum(1 for p in prep.space.params if p.stage == "plastic")
    sigs = []
    n_pts = 0
    for tc in prep.tests:
        params = tc.cases[0].params_si if tc.cases else {}
        g = dict(tc.geometry_raw)
        dims = tc.cases[0].dims if tc.cases else {}
        keys = tc.geo_keys or ("width", "thickness", "total_length")
        g["dimensions"] = {k: dims.get(k) for k in keys if dims.get(k) is not None}
        sigs.append(IDF.config_signature({"recipe_ref": tc.test.recipe.recipe_ref, "params_si": params, "geometry": g,
                                          "test_type": tc.spec_name}))
        for rc in tc.runs:
            for at in rc.aligned.values():
                if at.ok:
                    n_pts += at.n_plastic
    k_p = sum(1 for sc in prep.slots if sc.identify and any(p.stage == "plastic" for p in sc.space_local.params))
    return IDF.precheck(n_el, n_pl, sigs, n_pts, cfg, n_plastic_slots=k_p)


def preflight(spec_draft: CalibrationSpec, services: Any) -> list[Issue]:
    """잡 생성 검증(api.md §4.7 ⑤⑥⑩)용: 시험측 곡선 정렬 1–5단계 + TestSpec.validate + 식별성 사전 점검. 메시·해석 없음."""
    cfg = services.config
    try:
        prep = preprocess(spec_draft, services, with_meshes=False, strict_elastic=False)
    except EngineFailure as e:
        return [Issue(code=E.SCHEMA_INVALID, message=str(e), severity="error")]
    issues = list(prep.issues)
    es = prep.elastic
    if es is not None and es.unsupported_explicit is not None:  # (1.8) api.md §4.7 ⑨ — 명시 direct + 적용 밖(§8.9.1 (a)–(d))
        na = dict(es.unsupported_explicit)
        issues.append(Issue(code=E.ELASTIC_METHOD_UNSUPPORTED, severity="error", field="elastic.method",
                            message=f"elastic.method = direct 를 쓸 수 없는 잡입니다(적용 조건 밖: {na['reason']})",
                            context={"reason": na["reason"], "test_key": na.get("test_key")}))
    for w in prep.warnings:
        ctx = {k: w[k] for k in ("test_key", "run_id", "slot") if k in w}
        ctx.update(dict(w.get("context") or {}))  # (1.7) 1.7 경고 코드의 context(라우팅 키는 위)
        issues.append(Issue(code=w["code"], message=w["message"], severity="warning", context=ctx))
    if any(i.severity == "error" for i in issues):
        return issues
    # (1.7) 권장 예산 경고(testspec.md §8.2 — 잡 생성 응답과 결과 양쪽)
    n_budget = _budget(spec_draft, cfg)[0]
    plan = budget_plan(prep, cfg, n_budget)
    if plan.warning is not None:
        issues.append(Issue(code=E.BUDGET_BELOW_RECOMMENDED, message=plan.warning["message"], severity="warning",
                            context=dict(plan.warning["context"])))
    pc = _precheck(prep, cfg)
    mode = cfg.get("identifiability.precheck_mode")
    from .context import cfg_get

    kmax = int(cfg_get(cfg, "material.mode_b.max_plastic_slots", 2) or 2)
    if pc.get("n_plastic_slots", 0) > kmax:  # (1.4) testspec.md §8.6
        issues.append(Issue(code=E.MODE_B_PLASTIC_SLOTS_EXCEEDED, severity="error",
                            message=f"plastic 변수 슬롯 {pc['n_plastic_slots']}개 > material.mode_b.max_plastic_slots {kmax}",
                            context={"precheck": pc}))
    for tc in prep.tests:  # (1.4) C 식별 조건 — E 미고정 (testspec.md §13.5.1)
        cm = dict(tc.test_input.get("compliance") or {})
        if cm.get("mode") == "identify" and not tc.test_input.get("all_identify_E_fixed", False) \
                and not any(i.code == E.COMPLIANCE_IDENTIFY_UNSUPPORTED for i in issues):
            issues.append(Issue(code=E.COMPLIANCE_IDENTIFY_UNSUPPORTED, severity="error",
                                message="compliance.mode=identify: identify 슬롯 E가 fixed_value로 고정되지 않음",
                                context={"test_key": tc.key}))
    if pc["verdict"] == "underdetermined":
        sev = "error" if mode == "reject" else "warning"
        msg = (f"탄성 식별 변수 {pc['n_params']['elastic']}개 > 서로 다른 시험 구성 {pc['n_configs']}개"
               if pc['n_params']['elastic'] > pc['n_configs'] else
               f"소성 식별 슬롯 {pc.get('n_plastic_slots')}개 > 서로 다른 시험 구성 {pc['n_configs']}개")
        issues.append(Issue(code=E.IDENTIFIABILITY_UNDERDETERMINED, severity=sev, message=msg, context={"precheck": pc}))
    if E.IDENTIFIABILITY_LOW_DATA in pc["codes"]:
        issues.append(Issue(code=E.IDENTIFIABILITY_LOW_DATA, severity="warning",
                            message="소성 변수 대비 데이터 점 부족", context={"precheck": pc}))
    return issues


__all__ = ["run_calibration", "preflight", "CalibrationCancelled"]
