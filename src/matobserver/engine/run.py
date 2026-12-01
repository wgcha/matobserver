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
from matobserver.core.types import CalibrationSpec, Issue, ParamSpace

from . import identifiability as IDF
from .context import Prepared, preprocess
from .evaluate import CalibrationCancelled, EvalRecord, Evaluator, log, log_text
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


def _better(a: EvalRecord, b: EvalRecord | None) -> bool:
    """단계 최적: 유효 평가 우선, 그다음 최적화 목적(J + J_reg, 1.2)."""
    if b is None:
        return True
    return (not a.valid, a.objective) < (not b.valid, b.objective)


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
    """최적화기가 정지 신호를 내고 있는가(로그 전용 — 실패하면 False)."""
    try:
        return bool(opt.suggest_stop().stop)
    except Exception:  # noqa: BLE001
        return False


def run_stage(stage: str, space: ParamSpace, opt_spec: tuple[str, Mapping[str, Any]], base_theta: dict[str, float],
              cap: int, ev: Evaluator, services: Any, spec: CalibrationSpec, t_start: float, wall: float,
              first_stage: bool, total_offset: int, total_budget: int, *, record_stage: str | None = None,
              elastic_only: bool | None = None) -> StageResult:
    cfg, reg = services.config, services.registry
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
    hist: list[float] = []
    n = failed = 0
    reason = "budget"
    first_failed = 0
    tag = ev.log_tag
    log.info("%sstage %s start: optimizer=%s/%s params=[%s] cap=%d used=%d/%d elastic_only=%d window=%d", tag, hstage,
             oname, oentry.version, ",".join(names), cap, total_offset, total_budget, int(bool(elastic_only)), window)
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
        is_best = _better(rec, best)
        if is_best:
            best = rec
        ev.finish(rec, is_best=is_best)
        opt.tell([th], [rec.outcome()])
        if rec.failed:
            failed += 1
            if n <= n_check:
                first_failed += 1
        if first_stage and abort_cfg and n == n_check and first_failed == n_check:
            log.error("%sstage %s abort: %s (first %d evaluations all failed)", tag, hstage, E.ALL_INITIAL_RUNS_FAILED,
                      n_check)
            raise EngineFailure(E.ALL_INITIAL_RUNS_FAILED, f"first {n_check} evaluations all failed")
        hist.append(best.objective if best is not None else math.inf)
        services.progress(hstage, stage_iter=n, iter=total_offset + n, max_evaluations=total_budget,
                          evaluations_failed=failed, best_J_stage=float(best.J) if best else None,
                          best_J=float(best.J) if best else None, elapsed_s=time.monotonic() - t_start)
        if n > window:
            old = hist[-window - 1]
            if math.isfinite(old) and old > 0 and (old - hist[-1]) / old < rel_tol:
                reason = "stagnation"
                break
    # reason = 단계 종료 사유(결과 JSON per_stage.reason 과 같은 값, 계약 1.6 그대로). opt_stop = 최적화기 내부 종료 사유(로그
    # 전용, 계약 1.7 로그 키): 최적화기가 스스로 멈췄으면 그 사유(lsq: converged·max_iter·frozen — 예산·정체와 같은 평가에서
    # 겹쳐 reason 이 budget·stagnation 이어도), 멈추지 않았는데 엔진이 단계를 끝냈으면 none
    opt_stop = _opt_stop_detail(opt) if (reason == "converged" or _opt_stopped(opt)) else "none"
    log.info("%sstage %s end: reason=%s opt_stop=%s evals=%d failed=%d best_eval=%s best_J=%s best_valid=%s "
             "elapsed_s=%.1f", tag, hstage, reason, opt_stop, n, failed,
             f"{best.eval_index:05d}" if best is not None else "-",
             f"{best.J:.6e}" if best is not None else "-", int(best.valid) if best is not None else "-",
             time.monotonic() - t_start)
    if first_stage and abort_cfg and 0 < n <= n_check and first_failed == n:
        log.error("%sstage %s abort: %s (all %d initial evaluations failed)", tag, hstage, E.ALL_INITIAL_RUNS_FAILED, n)
        raise EngineFailure(E.ALL_INITIAL_RUNS_FAILED, f"all {n} initial evaluations failed")
    return StageResult(stage=hstage, names=names, space=space, best=best, evaluations=n, failed=failed, reason=reason,
                       best_J_history=hist, optimizer=(oname, oentry.version))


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

    joint_on = bool(cfg_get(cfg, "engine.stages.joint.enabled")) and "plastic" in stages
    joint_cap_cfg = cfg_get(cfg, "engine.stages.joint.max_evaluations")
    joint_reserve = (int(joint_cap_cfg) if joint_cap_cfg else int(math.ceil(0.2 * n_budget))) if joint_on else 0
    # (1.4) friction_check 예약: 2·(체크 대상 시험 수), plastic 단계가 있을 때 (testspec.md §8.4)
    fc_on = bool(cfg_get(cfg, "engine.stages.friction_check.enabled", True)) and "plastic" in stages
    fc_targets = FC.check_targets(prep) if fc_on else []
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
        sub = _subset(space, st)
        remaining = n_budget - used
        if not sub.params:  # (1.4) 체크로 μ가 고정돼 단계 변수가 남지 않음
            continue
        if remaining <= 0:
            log.warning("%sstage %s skipped: no budget left (used=%d/%d)", tag, st, used, n_budget)
            results.append(StageResult(st, sub.names(), sub, None, 0, 0, "budget"))
            continue
        later = len(stages) - si - 1
        if st == "elastic" and later > 0:
            cap = max(1, min(remaining - later, int(math.ceil(0.3 * n_budget))))
        else:
            reserve = joint_reserve if (st == "plastic" and joint_on) else 0
            reserve += fc_reserve if st != "elastic" else 0
            cap = max(1, remaining - later - reserve)
        opt_spec = _stage_optimizer(spec, cfg, st)
        services.progress(st)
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
                              used, n_budget)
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
                 plastic: StageResult, cap: int, t_start: float, wall: float, used: int, n_budget: int) -> StageResult:
    """(1.2, testspec.md §8.2) E + plastic 변수 공동 재정밀화. E 범위 E₁(1±r)∩원범위, 초기점 = plastic 최적."""
    from dataclasses import replace as _r

    from .context import cfg_get

    r = float(cfg_get(services.config, "engine.stages.joint.e_bound_rel"))
    params = []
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
    jr = run_stage("joint", space, (oname, {}), theta, cap, ev, services, spec, t_start, wall, False, used, n_budget,
                   record_stage="joint", elastic_only=False)
    jr.accepted = bool(jr.best is not None and jr.best.valid and plastic.best is not None
                       and jr.best.J <= plastic.best.J)
    log.info("%sstage joint result: accepted=%d J_joint=%s J_plastic=%s", ev.log_tag, int(jr.accepted),
             f"{jr.best.J:.6e}" if jr.best is not None else "-",
             f"{plastic.best.J:.6e}" if plastic.best is not None else "-")
    return jr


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
        prep = preprocess(spec_draft, services, with_meshes=False)
    except EngineFailure as e:
        return [Issue(code=E.SCHEMA_INVALID, message=str(e), severity="error")]
    issues = list(prep.issues)
    for w in prep.warnings:
        ctx = {k: w[k] for k in ("test_key", "run_id", "slot") if k in w}
        issues.append(Issue(code=w["code"], message=w["message"], severity="warning", context=ctx))
    if any(i.severity == "error" for i in issues):
        return issues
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
