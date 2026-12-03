"""계약 1.7 묶음 C 엔진 단계 (module-boundaries.md §5.3): O-44(연속 실패 차단·종료 사유 기록), O-45 (b)–(d)(모드 B plastic
2구간 — (a) O-28 판정은 test_g2_compression.py), O-46(joint 예산 하한·클램프·`BUDGET_BELOW_RECOMMENDED`), O-43 적용(케이스
`output_steps`·`OUTPUT_INTERVAL_CAPPED`), O-41 (e)(결과 기록)·(g), O-42 (e)(f), 결과 1.7 필드(result.md §4.1·§4.8·§4.10).

1.6 규칙 키(deploy.md §3.5 중 엔진 묶음 C 키 + 정렬·출력 규칙)로 되돌리면 묶음 C 적용 전(HEAD 8f43260) 결과와 수치가 같다 —
`test_o44f_rules_16_bit_identical_to_head`의 기준값은 그 커밋으로 같은 요청을 돌려 얻은 값이다.
"""

from __future__ import annotations

import dataclasses
import json
import math
import sys
import types
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import jsonschema
import numpy as np
import pytest

import cmp_g2 as G
import cmp_g2_lttb as LT
import mo_optim_doubles as D
import numeric_env as NE
from matobserver.core import errors as E
from matobserver.core.config import Config
from matobserver.core.errors import EngineFailure
from matobserver.core.registry import PluginEntry
from matobserver.core.types import EvalOutcome, ParamSpace, ParamSpec, RunState, RunStatus, StopSignal
from matobserver.engine import alignment as AL
from matobserver.engine import preflight, run_calibration
from matobserver.engine import run as RUN
from matobserver.engine.context import preprocess
from matobserver.engine.evaluate import FailureStreak
from matobserver.engine.finalize import degraded_warnings
from matobserver.engine.result_schema import RESULT_SCHEMA
from matobserver.solvers.surrogate.adapter import SurrogateBeamAdapter

W, H, L, E_TRUE = 0.010, 0.004, 0.064, 2.3e9
RULES_16 = {"engine.selection_objective": "j_plus_reg", "engine.stages.joint.min_iterations": 0,
            "engine.stages.plastic.two_phase.enabled": False, "alignment.output_rule": "grid_min",
            "engine.abort_consecutive_failures": 0,
            "engine.elastic_method": "femu"}  # (1.8) 1.6 재현 = 8키 + femu(deploy.md §3.6)
LONG_PATH = "/srv/matobserver/work/jobs/cal_TEST/evals/00001/t1-c1/d3hsp"


# ======================================================================================
# 대역: 지정한 run 호출 순번만 곡선 없이 실패(ERROR)하는 굽힘 어댑터 (O-44)
# ======================================================================================
class StreakAdapter(SurrogateBeamAdapter):
    """옵션 `fail_calls`(run 호출 순번, 0부터)의 해석을 ERROR(곡선 없음)로 돌려준다. 종료 문구에 절대 경로(가림 확인용)."""

    name: ClassVar[str] = "streak_beam"
    version: ClassVar[str] = "0.0.1"

    def __init__(self, options=None):
        super().__init__(options)
        self.calls = {int(i) for i in self.options.get("fail_calls", ())}
        self.n_run = 0

    def run(self, prepared, ncpu, timeout_s, cancel):
        i, self.n_run = self.n_run, self.n_run + 1
        if i in self.calls:
            (Path(prepared.workdir) / "surrogate_result.json").write_text('{"state": "error"}', encoding="utf-8")
            msg = f"*** Error 10246 (OBJ+1) license server not responding, see {LONG_PATH} (code 2) " + "x" * 300
            return RunStatus(RunState.ERROR, prepared.mode, False, 1.5, msg, None, 0, ())
        return super().run(prepared, ncpu, timeout_s, cancel)


_MOD = sys.modules.setdefault("mo_c17_doubles", types.ModuleType("mo_c17_doubles"))
_MOD.StreakAdapter = StreakAdapter  # type: ignore[attr-defined]
STREAK = PluginEntry("solver", "streak_beam", "mo_c17_doubles:StreakAdapter", "0.0.1")


def _registry():
    return D.make_registry([*D.double_entries(), STREAK])


def _svc(tmp: Path, sub: str, cfg=None):
    # (1.8) 1.7 규칙(elastic 단계·joint 예약·Φ)을 본다 — femu(1.7 재현 키 9번) 고정. direct 경로는 test_elastic_stage.py
    return D.FakeServices(tmp / sub, _registry(), Config({"engine.elastic_method": "femu", **dict(cfg or {})}))


def _bend_spec(tmp: Path, *, model="mat024_coeff", solver=("surrogate_beam", {}), n_eval=30, n_runs=1,
               width_step=0.002, optimizer=("", {}), noise=0.003, options=None):
    runs = []
    for i in range(n_runs):
        x, F = D.synthetic_curve({"body": (E_TRUE, D.swift_table(1e8, 0.02, 0.2))}, width=W, thickness=H, span=L,
                                 d_max=0.008, compliance=1.8e-7, noise=noise, seed=i + 1)
        runs.append(D.make_run(f"r{i}", x, F, width=W * (1 + width_step * i), thickness=H, span=L))
    t = D.make_test("t1", runs, D.make_manifest(), {"kind": "box", "dimensions": {"total_length": 0.08}}, store_dir=tmp)
    slot = {"slot": "body", "role": "identify", "material_model": model, "reference": D.reference()}
    if options:
        slot["options"] = dict(options)
    return D.make_spec([t], [slot], optimizer=optimizer, elastic_optimizer=optimizer, solver=solver,
                       max_evaluations=n_eval)


TIME_KEYS = {"created_at", "finished_at", "started_at", "wall_time_s", "elapsed_s", "config_hash", "input_hash"}


def _strip(obj):
    if isinstance(obj, dict):
        return {k: _strip(v) for k, v in obj.items() if k not in TIME_KEYS}
    if isinstance(obj, list):
        return [_strip(v) for v in obj]
    return obj


def _longest_streak(evals) -> int:
    best = cur = 0
    for h in evals:
        if h["stage"] not in ("elastic", "friction_check", "plastic", "joint"):
            continue
        cur = cur + 1 if all(s == "error" for s in h["run_status"].values()) else 0
        best = max(best, cur)
    return best


# ======================================================================================
# O-44 (a) 연속 실패 차단
# ======================================================================================
def test_o44a_consecutive_failures_abort_across_stage_boundary(tmp_path):
    """초기 설계점 뒤 곡선 없는 평가 5회 연속(탄성 3 + 소성 2 — 단계 경계를 넘어 통산) → 기본 n_f = 5에서
    `EngineFailure(CONSECUTIVE_RUNS_FAILED)`. 메시지는 마지막 실패 평가의 케이스별 종료 상태(경로 가림·문구 240자)."""
    solver = ("streak_beam", {"fail_calls": [1, 2, 3, 4, 5]})
    svc = _svc(tmp_path, "a")
    with pytest.raises(EngineFailure) as ei:
        run_calibration(_bend_spec(tmp_path, solver=solver, n_eval=12), svc)
    assert ei.value.code == E.CONSECUTIVE_RUNS_FAILED
    msg = str(ei.value)
    assert "t1/t1-c1: state=error" in msg and "<path>" in msg and "/srv/matobserver" not in msg
    assert "x" * 240 not in msg  # 문구 240자 자름
    stages = [h["stage"] for h in svc.evals]
    assert stages == ["elastic"] * 4 + ["plastic"] * 2  # 실패 평가도 history 에 남는다(보존)
    assert _longest_streak(svc.evals) == 5
    # n_f = 0 → 끔: 1.6처럼 회복해 성공(deploy.md §3.5 8번)
    res = run_calibration(_bend_spec(tmp_path, solver=solver, n_eval=12),
                          _svc(tmp_path, "off", {"engine.abort_consecutive_failures": 0}))
    assert res["metadata"]["termination"]["evaluations_failed"] == 5


def test_o44a_partial_curve_and_success_reset_streak(tmp_path):
    """케이스 2개(치수 5% 차) 중 하나만 실패한 평가(부분 곡선)는 「곡선 없는 평가」가 아니다 → 5회 이상 이어져도 차단 없음.
    성공 평가가 끼면 카운터 0: 4회 실패 → 성공 → 4회 실패는 통과."""
    # 평가 k의 run 호출 = (2k, 2k + 1) = (c1, c2). 평가 1–6에서 c1만 실패
    part = [2 * k for k in range(1, 7)]
    svc = _svc(tmp_path, "p")
    res = run_calibration(_bend_spec(tmp_path, solver=("streak_beam", {"fail_calls": part}), n_eval=16, n_runs=2,
                                     width_step=0.05), svc)
    assert len(res["metadata"]["tests"][0]["cases"]) == 2
    assert [h["run_status"]["t1/t1-c1"] for h in svc.evals[1:7]] == ["error"] * 6
    assert all(h["status"] == "penalized" for h in svc.evals[1:7])
    # 단일 케이스: 실패 4 → 성공 1 → 실패 4
    svc2 = _svc(tmp_path, "r")
    run_calibration(_bend_spec(tmp_path, solver=("streak_beam", {"fail_calls": [1, 2, 3, 4, 6, 7, 8, 9]}),
                               n_eval=20), svc2)
    assert _longest_streak(svc2.evals) == 4


def test_o44a_streak_counter_rules():
    """세는 단계(elastic·friction_check·plastic·joint 통산), 진단·최종 평가 제외, 곡선을 얻은 평가에서 0, 0 = 끔."""
    def rec(stage, failed, i=0):
        return SimpleNamespace(stage=stage, failed=failed, eval_index=i, cases={})

    s = FailureStreak(5)
    for st in ("elastic", "elastic", "friction_check", "plastic"):
        s.update(rec(st, True))
    for _ in range(10):
        s.update(rec("diagnostics", True))  # 사후 진단·최종 평가(history stage diagnostics)는 세지 않는다
    assert s.count == 4
    with pytest.raises(EngineFailure) as ei:
        s.update(rec("joint", True, 9))
    assert ei.value.code == E.CONSECUTIVE_RUNS_FAILED and "00009" in str(ei.value)
    s = FailureStreak(5)
    for _ in range(4):
        s.update(rec("plastic", True))
    s.update(rec("plastic", False))
    assert s.count == 0
    off = FailureStreak(0)
    for _ in range(50):
        off.update(rec("plastic", True))
    assert off.count == 50


def test_o44a_o9_passes_with_default_and_longest_streak(tmp_path):
    """기존 O-9(무작위 30% 실패, seed 4, 40평가)는 기본값 n_f = 5로 통과한다(개정 시 측정: 최장 연속 1)."""
    svc = _svc(tmp_path, "o9")
    spec = _bend_spec(tmp_path, solver=("flaky_beam", {"fail_rate": 0.3, "seed": 4}), n_eval=40, n_runs=2,
                      optimizer=("bo", {}))
    spec = dataclasses.replace(spec, elastic_optimizer=("lsq", {}))
    res = run_calibration(spec, svc)
    assert res["metadata"]["termination"]["evaluations"] == 40
    assert _longest_streak(svc.evals) == 1


# ======================================================================================
# O-44 (c)(e) 단계 기록·history
# ======================================================================================
def test_o44ce_stage_fields_and_history(tmp_path):
    svc = _svc(tmp_path, "a")
    res = run_calibration(_bend_spec(tmp_path, solver=("streak_beam", {"fail_calls": [3]}), n_eval=40), svc)
    jsonschema.validate(res, RESULT_SCHEMA)
    term = res["metadata"]["termination"]
    keys = {"reason", "evaluations", "best_eval_index", "reason_detail", "optimizer_stats", "evaluations_failed",
            "evaluations_penalized", "evaluations_fallback", "best_objective_sq"}
    for st in ("elastic", "plastic", "joint"):
        e = term["per_stage"][st]
        assert keys <= set(e), (st, e)
        hs = [h for h in svc.evals if h["stage"] == st]
        assert e["evaluations_failed"] == sum(all(v == "error" for v in h["run_status"].values()) for h in hs)
        assert e["evaluations_penalized"] == sum(h["status"] == "penalized" for h in hs)
        assert e["evaluations_fallback"] == 0
        if e["reason"] in ("budget", "stagnation", "wall_time") and e["reason_detail"] in ("budget", "stagnation"):
            assert e["reason_detail"] == e["reason"]  # 엔진이 끝낸 단계(최적화기 정지 없음)
        assert e["best_objective_sq"] > 0 and set(e["optimizer_stats"]) >= {"iterations", "degraded"}
        assert "phases" not in e  # 모드 A
    assert term["per_stage"]["elastic"]["evaluations_failed"] == 1
    assert term["per_stage"]["joint"]["reserved_evaluations"] == 15 and term["budget_recommended"] == 33
    # history (api.md §4.11): stage_phase null(모드 A), run_detail 케이스별, 문구 경로 가림·240자
    for h in svc.evals:
        assert h["stage_phase"] is None
        assert set(h["run_detail"]) == {"t1/t1-c1"}
        d = h["run_detail"]["t1/t1-c1"]
        assert set(d) == {"elapsed_s", "license_waits", "fallback_used", "termination_message"}
        assert d["fallback_used"] is False and d["license_waits"] == 0
    bad = svc.evals[3]["run_detail"]["t1/t1-c1"]
    assert bad["elapsed_s"] == 1.5 and "<path>" in bad["termination_message"]
    assert len(bad["termination_message"]) == 240 and "/srv/" not in bad["termination_message"]


# ======================================================================================
# O-44 (d) OPTIMIZER_STOP_DEGRADED
# ======================================================================================
class _StubOpt:
    def __init__(self, stop_after, degraded, detail="frozen"):
        self.k, self.n, self.degraded, self.detail = stop_after, 0, degraded, detail

    def setup(self, space, seed, initial_points):
        pass

    def ask(self, n=1):
        return [{"x": 0.5}]

    def tell(self, thetas, outcomes):
        self.n += 1

    def suggest_stop(self):
        stop = self.n >= self.k
        return StopSignal(stop=stop, reason="exhausted" if stop else "none", detail=self.detail if stop else "")

    def diagnostics(self):
        return {"iterations": self.n, "retries": 1, "frozen_columns": 2, "frozen_stalls": 9, "scalar_fallbacks": 0,
                "rejected_trials": 3, "final_radius": 0.1, "degraded": self.degraded}


def _stub_stage(opt, cap, records=None, cfg=None, *, wall=3600.0, clock=None):
    """`clock`(선택): 평가마다 1초씩 가는 가짜 시계 [t] — 호출자가 `RUN.time`을 그 시계로 바꿔 둔다(시간 종료 겹침 시험)."""
    import time

    reg = SimpleNamespace(resolve_name=lambda t, n: n, enabled_entry=lambda t, n: SimpleNamespace(version="0"),
                          create=lambda t, n, o: opt)
    svc = SimpleNamespace(config=Config(dict(cfg or {})), registry=reg, progress=lambda *a, **k: None)
    it = iter(records) if records is not None else None
    counter = iter(range(10_000))

    def evaluate(theta, stage, elastic_only):
        if clock is not None:
            clock[0] += 1.0
        if it is not None:
            return next(it)
        return SimpleNamespace(eval_index=next(counter), J=1.0, objective=1.0, valid=True, failed=False,
                               penalized=False, cases={}, residual=np.array([1.0]), J_reg=0.0,
                               outcome=lambda: EvalOutcome(1.0, False, {}))

    ev = SimpleNamespace(evaluate=evaluate, finish=lambda rec, is_best: None, log_tag="",
                         prep=SimpleNamespace(has_plastic=False))
    space = ParamSpace((ParamSpec("x", "1", 0.0, 1.0, 0.5, "linear", "elastic"),))
    t0 = clock[0] if clock is not None else time.monotonic()
    return RUN.run_stage("elastic", space, ("stub", {}), {"x": 0.5}, cap, ev, svc, SimpleNamespace(seed=0),
                         t0, wall, False, 0, cap)


@pytest.mark.parametrize("stop_after,cap,degraded,warned,reason", [
    (3, 100, True, True, "converged"),  # 최적화기 정지(frozen) + degraded
    (4, 4, True, True, "budget"),  # 예산 소진 평가와 겹친 최적화기 정지 → 최적화기 정지 우선
    (10, 4, True, False, "budget"),  # 엔진이 끝냄(최적화기 정지 없음) → 경고 없음
    (3, 100, False, False, "converged"),  # 회복해 수렴(degraded false)
])
def test_o44d_degraded_warning(stop_after, cap, degraded, warned, reason):
    sr = _stub_stage(_StubOpt(stop_after, degraded), cap)
    assert sr.reason == reason
    assert sr.reason_detail == ("frozen" if sr.opt_stopped else reason)
    assert sr.optimizer_stats["frozen_stalls"] == 9
    ws = degraded_warnings([sr])
    assert bool(ws) == warned
    if warned:
        assert ws[0]["code"] == E.OPTIMIZER_STOP_DEGRADED and ws[0]["context"] == {
            "stage": "elastic", "reason_detail": "frozen", "frozen_columns": 2, "frozen_stalls": 9,
            "scalar_fallbacks": 0, "rejected_trials": 3}


@pytest.mark.parametrize("stop_after,warned", [(5, True), (6, False)])
def test_o44d_overlap_with_stagnation(stop_after, warned):
    """(1.8 문구 정리 — 1.7 구현 동작, plugins.md §4.1 「겹침」) 정체 종료와 같은 평가에서 최적화기도 정지하면 `reason` =
    `stagnation`(엔진 사유), `reason_detail` = `StopSignal.detail`, `OPTIMIZER_STOP_DEGRADED` 대상. 정지가 겹치지 않으면
    `reason_detail` = `stagnation`·경고 없음. 정체 창 = k·(d + 1) = 2·2 = 4 → 5번째 평가에서 정체(J 일정)."""
    sr = _stub_stage(_StubOpt(stop_after, True), 100, cfg={"engine.stagnation.k": 2})
    assert sr.reason == "stagnation" and sr.evaluations == 5
    assert sr.opt_stopped is warned and sr.reason_detail == ("frozen" if warned else "stagnation")
    ws = degraded_warnings([sr])
    assert bool(ws) == warned
    if warned:
        assert ws[0]["context"]["reason_detail"] == "frozen" and ws[0]["context"]["stage"] == "elastic"


@pytest.mark.parametrize("stop_after,warned", [(3, True), (10, False)])
def test_o44d_overlap_with_wall_time(monkeypatch, stop_after, warned):
    """시간 종료(`wall_time`) 시점에 최적화기도 정지 신호를 내면 `reason_detail` = `StopSignal.detail`·경고 대상, `reason`은
    `wall_time` 그대로. 가짜 시계: 평가마다 1초, wall 3초 → 3평가 뒤 루프 머리에서 시간 종료."""
    clock = [0.0]
    monkeypatch.setattr(RUN, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    sr = _stub_stage(_StubOpt(stop_after, True), 100, wall=3.0, clock=clock)
    assert sr.reason == "wall_time" and sr.evaluations == 3
    assert sr.opt_stopped is warned and sr.reason_detail == ("frozen" if warned else "wall_time")
    assert bool(degraded_warnings([sr])) == warned


def test_o44d_no_diagnostics_method_gives_empty_stats():
    class NoDiag(_StubOpt):
        diagnostics = None  # 1.6 플러그인(bo·random): 메서드 없음 → {}

    sr = _stub_stage(NoDiag(2, True, detail=""), 100)
    assert sr.optimizer_stats == {} and sr.reason_detail == "converged" and not degraded_warnings([sr])


# ======================================================================================
# O-44 (f) 선택 목적 Φ
# ======================================================================================
def _rec(i, J, jreg, r):
    r = np.asarray(r, dtype=float)
    return SimpleNamespace(eval_index=i, J=J, objective=J + jreg, J_reg=jreg, residual=r, valid=True, failed=False,
                           penalized=False, cases={}, outcome=lambda: EvalOutcome(J + jreg, False, {}))


def test_o44f_selection_objective_phi_vs_16():
    """단계 최적 = Φ = ‖r‖²(데이터 + 정칙화). J + J_reg 순서와 다른 두 평가로 선택이 갈린다(`j_plus_reg` = 1.6)."""
    a = _rec(0, 0.30, 0.0, [0.1, 0.1])  # J+J_reg 0.30, Φ 0.02
    b = _rec(1, 0.20, 0.05, [0.2, 0.1])  # J+J_reg 0.25, Φ 0.05 + 0.05 = 0.10
    assert RUN.phi(a) == pytest.approx(0.02) and RUN.phi(b) == pytest.approx(0.10)
    sr = _stub_stage(_StubOpt(2, False, detail="small_steps"), 100, records=[a, b])
    assert sr.best is a
    sr16 = _stub_stage(_StubOpt(2, False, detail="small_steps"), 100, records=[a, b],
                       cfg={"engine.selection_objective": "j_plus_reg"})
    assert sr16.best is b
    assert RUN._better(a, b, "residual_sq") and not RUN._better(a, b, "j_plus_reg")


def test_o44f_stagnation_and_joint_acceptance_use_phi(tmp_path):
    """joint 채택은 Φ_joint ≤ Φ_plastic(결과 best_objective_sq 비교와 같은 판정)."""
    res = run_calibration(_bend_spec(tmp_path, n_eval=60), _svc(tmp_path, "a"))
    per = res["metadata"]["termination"]["per_stage"]
    assert per["joint"]["accepted"] == (per["joint"]["best_objective_sq"] <= per["plastic"]["best_objective_sq"])


# HEAD 8f43260(묶음 C 적용 전)으로 같은 요청을 RULES_16 설정에서 돌린 값(J, per_stage (reason, evaluations, best_eval_index,
# accepted), history 길이). 1.6 규칙 키로 되돌린 1.7 구현이 이것과 같아야 한다(module-boundaries.md §5.3 G2 1.7 주).
HEAD_16 = {
    "bend_coeff": (0.006011403428688194, {"elastic": ["converged", 6, 2, None], "plastic": ["budget", 18, 20, None],
                                          "joint": ["budget", 6, 29, True]}, 35),
    "o23_coeff_s1": (0.02131291645423817, {"elastic": ["converged", 10, 8, None], "plastic": ["converged", 34, 30, None],
                                           "joint": ["converged", 22, 49, True]}, 71),
}
# HEAD_16이 비트 단위로 재현되는 수치 환경(numeric_env.py — 개발 컨테이너). 다른 환경(CI 러너의 CPU별 BLAS 커널·numpy 판·
# OS)에서는 J가 상대 1e-14 안팎 달라지므로 이산 값(사유·평가 수·best 순번·채택·history 길이)은 그대로, J는 상대 REL_TOL
HEAD_16_ENV = {"os": "Linux", "machine": "x86_64", "libc": "glibc 2.39", "python": "3.13", "numpy": "2.5.3",
               "scipy": "1.18.1", "blas": "openblas 0.3.31.dev SkylakeX; openblas 0.3.34.106.0 SkylakeX",
               "simd": "X86_V3 X86_V4 AVX512_ICL AVX512_SPR"}


def _core(res, evals):
    per = {k: [v.get("reason"), v.get("evaluations"), v.get("best_eval_index"), v.get("accepted")]
           for k, v in res["metadata"]["termination"]["per_stage"].items()}
    return res["metadata"]["residuals"]["J"], per, len(evals)


def test_o44f_rules_16_bit_identical_to_head_bending(tmp_path):
    runs = []
    for i in range(2):
        x, F = D.synthetic_curve({"body": (E_TRUE, D.swift_table(1e8, 0.02, 0.2))}, width=W, thickness=H, span=L,
                                 d_max=0.008, compliance=1.8e-7, noise=0.003, seed=i + 1)
        runs.append(D.make_run(f"r{i}", x, F, width=W * (1 + 0.002 * i), thickness=H, span=L))
    t = D.make_test("t1", runs, D.make_manifest(), {"kind": "box", "dimensions": {"total_length": 0.08}},
                    store_dir=tmp_path)
    spec = D.make_spec([t], [{"slot": "body", "role": "identify", "material_model": "mat024_coeff",
                              "reference": D.reference()}], optimizer=("", {}), elastic_optimizer=("", {}),
                       max_evaluations=30)
    svc = D.FakeServices(tmp_path, D.make_registry(D.double_entries()), Config(dict(RULES_16)))
    NE.assert_matches_reference(_core(run_calibration(spec, svc), svc.evals), HEAD_16["bend_coeff"], HEAD_16_ENV,
                                "O-44 (f) bend_coeff")


@pytest.mark.slow
def test_o44f_rules_16_bit_identical_to_head_compression(tmp_path):
    t, _ = G.cyl_test("t1", hd=1.0, mu_true=0.1, strain_max=0.4, noise=0.005, seed=1, root=tmp_path, barrel=False,
                      friction={"mode": "fixed", "value": 0.1})
    spec = D.make_spec([t], [G.slot_input("mat024_coeff")], optimizer=("", {}), elastic_optimizer=("", {}),
                       solver=("surrogate_compression", {}), max_evaluations=160)
    svc = G._svc(tmp_path, dict(RULES_16))
    NE.assert_matches_reference(_core(run_calibration(spec, svc), svc.evals), HEAD_16["o23_coeff_s1"], HEAD_16_ENV,
                                "O-44 (f) o23_coeff_s1")


# ======================================================================================
# O-45 (b)–(d) 모드 B plastic 2구간
# ======================================================================================
MB_LAYERS = (("a", 0.0016), ("b", 0.0024))
MB_MATS = {"a": (3.0e9, (1.2e8, 0.02, 0.2)), "b": (1.2e9, (5.0e7, 0.01, 0.25))}


def _mode_b_spec(tmp: Path, n_eval: int, *, params=None, noise=0.0):
    mats = {s: (Ev, D.swift_table(*sw, max_strain=0.3)) for s, (Ev, sw) in MB_MATS.items()}
    x, F = D.synthetic_curve(mats, width=W, thickness=H, span=L, d_max=0.008, layers=MB_LAYERS, stack_axis="z",
                             compliance=1.8e-7, noise=noise, seed=1)
    man = D.make_manifest(slots=("a", "b"), layered_regions=True)
    geo = {"kind": "layered_box", "dimensions": {"total_length": 0.08}, "stack_axis": "z",
           "layers": [{"slot": s, "thickness": t} for s, t in MB_LAYERS]}
    t = D.make_test("t1", [D.make_run("r", x, F, width=W, thickness=H, span=L)], man, geo, store_dir=tmp)
    slots = []
    for s in ("a", "b"):
        sl = {"slot": s, "role": "identify", "material_model": "mat024_coeff", "reference": D.reference()}
        if params and s in params:
            sl["params"] = params[s]
        slots.append(sl)
    return D.make_spec([t], slots, mode="B", optimizer=("", {}), elastic_optimizer=("", {}), max_evaluations=n_eval)


def _expected_plastic(res, n_budget, d_j, d_p, d_1, cfg=None):
    per = res["metadata"]["termination"]["per_stage"]
    u_e = per["elastic"]["evaluations"]
    r_j, r_base = RUN.joint_reserve(n_budget, None, 3, d_j)
    return RUN.plastic_cap(n_budget - u_e, r_j, r_base, d_p, d_1)


def test_o45b_two_phase_mode_b(tmp_path):
    """적용 조건 (a)–(e) 충족(소성 슬롯 2, swift ε₀ 선언, 예산 충분): 1구간 변수 = plastic − F(F = {a.eps0, b.eps0} 단계
    초기값 고정), cap₁ = min(max(d₁ + 1, ⌊0.4·cap_p⌋), cap_p − (d_p + 1)), 2구간 = 남은 몫·전체 변수, history stage_phase,
    결과 phases."""
    svc = _svc(tmp_path, "a")
    n_budget = 60
    res = run_calibration(_mode_b_spec(tmp_path, n_budget), svc)
    jsonschema.validate(res, RESULT_SCHEMA)
    per = res["metadata"]["termination"]["per_stage"]
    cap_p, r_j, two = _expected_plastic(res, n_budget, d_j=8, d_p=6, d_1=4)
    assert two and per["joint"]["reserved_evaluations"] == r_j
    ph = per["plastic"]["phases"]
    assert [p["index"] for p in ph] == [1, 2]
    assert ph[0]["fixed_params"] == ["a.eps0", "b.eps0"] and ph[1]["fixed_params"] == []
    cap1 = RUN.phase1_cap(cap_p, 4, 6, 0.4)
    assert cap1 == min(max(5, math.floor(0.4 * cap_p)), cap_p - 7)
    assert ph[0]["evaluations"] <= cap1 and (ph[0]["reason"] != "budget" or ph[0]["evaluations"] == cap1)
    assert ph[0]["evaluations"] + ph[1]["evaluations"] == per["plastic"]["evaluations"] <= cap_p
    assert per["plastic"]["reason"] == ph[1]["reason"] and per["plastic"]["reason_detail"] == ph[1]["reason_detail"]
    pl = [h for h in svc.evals if h["stage"] == "plastic"]
    assert [h["stage_phase"] for h in pl] == [1] * ph[0]["evaluations"] + [2] * ph[1]["evaluations"]
    assert all(h["stage_phase"] is None for h in svc.evals if h["stage"] != "plastic")
    p1 = pl[: ph[0]["evaluations"]]
    for s in ("a", "b"):
        assert len({h["theta"][f"{s}.eps0"] for h in p1}) == 1  # 1구간: F 고정
        assert len({h["theta"][f"{s}.K"] for h in p1}) > 1
    # 2구간 초기점 = 1구간 최적
    b1 = next(h for h in svc.evals if h["eval_index"] == ph[0]["best_eval_index"])
    first2 = pl[ph[0]["evaluations"]]
    assert {k: first2["theta"][k] for k in first2["theta"] if k.endswith((".K", ".n"))} == \
        {k: b1["theta"][k] for k in b1["theta"] if k.endswith((".K", ".n"))}
    # 단계 최적 = 두 구간 전체에서 Φ 최소(유효 평가)
    assert per["plastic"]["best_eval_index"] in (ph[0]["best_eval_index"], ph[1]["best_eval_index"])


@pytest.mark.slow
def test_o45b_fixed_set_excludes_fixed_value(tmp_path):
    """F에서 요청 fixed_value로 빠진 변수는 제외(a.eps0 고정 → F = {b.eps0})."""
    res = run_calibration(_mode_b_spec(tmp_path, 40, params={"a": {"eps0": {"fixed_value": 0.02}}}),
                          _svc(tmp_path, "a"))
    assert res["metadata"]["termination"]["per_stage"]["plastic"]["phases"][0]["fixed_params"] == ["b.eps0"]


def test_o45b_budget_condition_e_single_phase(tmp_path):
    """(e) 미달 예산(N = 14: cap_p ≤ 10 < (d₁ + 1) + (d_p + 1) = 12) → 경고 없이 단일 구간, `phases` 키 없음."""
    svc = _svc(tmp_path, "a")
    res = run_calibration(_mode_b_spec(tmp_path, 14), svc)
    per = res["metadata"]["termination"]["per_stage"]
    cap_p, r_j, two = _expected_plastic(res, 14, d_j=8, d_p=6, d_1=4)
    assert not two and "phases" not in per["plastic"] and per["plastic"]["evaluations"] <= cap_p
    assert per["joint"]["reserved_evaluations"] == r_j
    assert all(h["stage_phase"] is None for h in svc.evals)
    assert not [w for w in res["metadata"]["warnings"] if "phase" in w["message"]]


@pytest.mark.slow
def test_o45d_disabled_mode_b_single_phase(tmp_path):
    svc = _svc(tmp_path, "a", {"engine.stages.plastic.two_phase.enabled": False})
    res = run_calibration(_mode_b_spec(tmp_path, 30), svc)
    assert "phases" not in res["metadata"]["termination"]["per_stage"]["plastic"]
    assert all(h["stage_phase"] is None for h in svc.evals)


def test_o45b_condition_functions():
    """조건 (a)–(d)·F 구성(선언·identify 슬롯·plastic 변수만 — 비재료 변수 제외)·(e)·cap 식."""
    def slot(name, decl, identify=True):
        caps = SimpleNamespace(plastic_phase1_fixed=decl)
        return SimpleNamespace(name=name, identify=identify, model=SimpleNamespace(capabilities=lambda: caps))

    def sub(*names):
        return ParamSpace(tuple(ParamSpec(n, "1", 0.0, 1.0, 0.5, "linear", "plastic") for n in names))

    prep = SimpleNamespace(slots=[slot("a", ("eps0",)), slot("b", ("eps0",)), slot("c", ("eps0",), identify=False)])
    sp = sub("a.K", "a.eps0", "a.n", "b.K", "b.eps0", "b.n", "_test.t2.mu")
    assert RUN.phase1_fixed(prep, sp, Config()) == ("a.eps0", "b.eps0")
    assert RUN.phase1_fixed(prep, sp, Config({"engine.stages.plastic.two_phase.enabled": False})) == ()  # (b)
    assert RUN.phase1_fixed(prep, sub("a.K", "a.eps0", "a.n", "_test.t2.mu"), Config()) == ()  # (a) k_p = 1
    assert RUN.phase1_fixed(prep, sp, Config({"engine.stages.plastic.two_phase.min_plastic_slots": 3})) == ()
    nodecl = SimpleNamespace(slots=[slot("a", ()), slot("b", ())])
    assert RUN.phase1_fixed(nodecl, sp, Config()) == ()  # (c) F = ∅ (table·voce 선언 없음)
    only_f = SimpleNamespace(slots=[slot("a", ("eps0",)), slot("b", ("eps0",))])
    assert RUN.phase1_fixed(only_f, sub("a.eps0", "b.eps0"), Config()) == ()  # (d) 1구간 변수 없음
    # (e)·클램프: avail 15, R_j 27(R_base 8), d_p 6, d₁ 4 → P_min 12 → R_j = 27 − (12 − (15 − 27)) = 3 → max(8, 3) = 8
    assert RUN.plastic_cap(15, 27, 8, 6, 4) == (7, 8, False)
    assert RUN.plastic_cap(40, 27, 8, 6, 4) == (13, 27, True)
    assert RUN.plastic_cap(30, 27, 8, 6, 4) == (12, 18, True)  # 3 < 12 → 27 − 9 = 18
    assert RUN.phase1_cap(12, 4, 6, 0.4) == 5 and RUN.phase1_cap(200, 4, 6, 0.4) == 80
    assert RUN.phase1_cap(13, 4, 6, 0.9) == 6  # cap_p − (d_p + 1) 상한 → 2구간 몫 ≥ d_p + 1


@pytest.mark.slow
@pytest.mark.parametrize("which", ["bending", "compression"])
def test_o45c_mode_a_bit_identical_two_phase_on_off(tmp_path, which):
    """모드 A(k_p = 1)는 `two_phase.enabled` true/false 결과가 같다(O-5·O-23 대표 케이스)."""
    out = []
    for on in (True, False):
        root = tmp_path / str(on)
        root.mkdir()
        cfg = {"engine.stages.plastic.two_phase.enabled": on}
        if which == "bending":
            import g2_seeds as GB

            r = GB.run_one("mat024_coeff", 0.005, 1, root=root, cfg=cfg)
            out.append(json.dumps(_strip(r["res"]), sort_keys=True, default=str))
        else:
            r = G.run_cyl("mat024_coeff", 0.005, 1, hd=1.0, mu_true=0.1, mu_mode="fixed", barrel=False, root=root,
                          cfg=cfg, with_truth=False, n=2000)
            out.append(json.dumps(_strip(r["res"]), sort_keys=True, default=str))
    assert out[0] == out[1]


# ======================================================================================
# O-46 joint 예산 하한·클램프·권장 예산 경고
# ======================================================================================
def test_o46_reserve_functions():
    # 모드 B 2슬롯 테이블(d_j 19)·N 60: 예약 max(12, 3·20) = 60, elastic 18 사용 뒤 남은 42 → cap −18 < P_min 18
    # → 예약 60 − 36 = 24(R_base 12 위), plastic 18
    assert RUN.joint_reserve(60, None, 3, 19) == (60, 12)
    assert RUN.plastic_cap(42, 60, 12, 17, None) == (18, 24, False)
    assert RUN.plastic_cap(20, 60, 12, 17, None) == (8, 12, False)  # R_base 아래로는 안 줆 → 1.6 규칙 cap = 20 − 12
    assert RUN.plastic_cap(3, 60, 12, 17, None) == (1, 12, False)  # max(1, …)
    assert RUN.joint_reserve(60, None, 0, 19) == (12, 12)  # min_iterations 0 = 1.6
    assert RUN.joint_reserve(60, 10, 3, 10) == (10, 10)  # 명시값 우선(하한 없음) → 클램프 없음
    assert RUN.plastic_cap(5, 10, 10, 9, None) == (1, 10, False)
    assert RUN.joint_reserve(120, None, 3, 10) == (33, 24)  # 굽힘 O-5 table N 120: 24 → 33


def test_o46_explicit_joint_max_and_warning(tmp_path):
    """명시 `max_evaluations` 10·d_j 10(굽힘 mat024_table 노드 9개: E + σ_y + 증분 8) → 예약 10(하한 없음), 경고 context
    joint_reserved. (기본 노드 8개는 d_j = 9 → null이면 예약 max(ceil(0.2·120), 30) = 30.)"""
    svc = _svc(tmp_path, "a", {"engine.stages.joint.max_evaluations": 10})
    spec = _bend_spec(tmp_path, model="mat024_table", n_eval=120, options={"table_nodes": 9})
    prep = preprocess(spec, svc, with_meshes=False)
    plan = RUN.budget_plan(prep, svc.config, 120)
    assert (plan.d_elastic, plan.d_plastic, plan.d_joint, plan.joint_reserve) == (1, 9, 10, 10)
    p8 = RUN.budget_plan(preprocess(_bend_spec(tmp_path, model="mat024_table", n_eval=120), _svc(tmp_path, "d"),
                                    with_meshes=False), Config(), 120)
    assert (p8.d_joint, p8.joint_reserve, p8.joint_base) == (9, 30, 24)
    res = run_calibration(spec, svc)
    term = res["metadata"]["termination"]
    assert term["per_stage"]["joint"]["reserved_evaluations"] == 10 and term["per_stage"]["joint"]["evaluations"] <= 10
    bw = [w for w in res["metadata"]["warnings"] if w["code"] == E.BUDGET_BELOW_RECOMMENDED]
    rec = 3 * ((1 + 1) + (9 + 1) + (10 + 1))
    assert term["budget_recommended"] == rec == 69
    assert len(bw) == 1 and bw[0]["context"] == {"max_evaluations": 120, "recommended": 69, "d_elastic": 1,
                                                 "d_plastic": 9, "d_joint": 10, "joint_reserved": 10}
    # 잡 생성(preflight)에도 같은 경고
    iss = [i for i in preflight(spec, _svc(tmp_path, "pf", {"engine.stages.joint.max_evaluations": 10}))
           if i.code == E.BUDGET_BELOW_RECOMMENDED]
    assert len(iss) == 1 and iss[0].severity == "warning" and dict(iss[0].context) == bw[0]["context"]


def test_o46_budget_below_recommended_preflight_only_condition_1(tmp_path):
    spec = _bend_spec(tmp_path, n_eval=20)
    iss = [i for i in preflight(spec, _svc(tmp_path, "a")) if i.code == E.BUDGET_BELOW_RECOMMENDED]
    assert len(iss) == 1 and dict(iss[0].context) == {"max_evaluations": 20, "recommended": 33, "d_elastic": 1,
                                                       "d_plastic": 3, "d_joint": 4}
    assert not [i for i in preflight(_bend_spec(tmp_path, n_eval=33), _svc(tmp_path, "b"))
                if i.code == E.BUDGET_BELOW_RECOMMENDED]
    assert not [i for i in preflight(spec, _svc(tmp_path, "c", {"engine.stages.joint.min_iterations": 0}))
                if i.code == E.BUDGET_BELOW_RECOMMENDED]


def test_o46_reserve_kept_after_mu_fixed(tmp_path):
    """d_j는 잡 시작 시 joint 변수 수(μ 포함) — μ 민감도 체크로 μ가 고정돼도 예약을 줄이지 않는다(O-26 (i) 잡음 0.5%:
    E 고정, K·ε₀·n·μ → d_j 4 → 예약 max(ceil(0.2·40), 3·5) = 15)."""
    r = G.run_o26("i", 0.005, 1, root=tmp_path)
    assert r["check"]["decision"] == "fixed_insensitive"
    term = r["res"]["metadata"]["termination"]
    assert term["per_stage"]["joint"]["reserved_evaluations"] == 15
    assert term["budget_recommended"] == 3 * ((4 + 1) + (4 + 1)) + 2


def test_o46_clamp_in_engine(tmp_path):
    """모드 B 2슬롯 계수(d_j 8)·N 30: 예약 27이 plastic 시작 시 cap_p ≥ P_min(2구간 12)이 되도록 줄고(R_base 6 아래로는 안 줆),
    결과 reserved_evaluations·2구간 판정이 식과 일치."""
    res = run_calibration(_mode_b_spec(tmp_path, 30), _svc(tmp_path, "a"))
    per = res["metadata"]["termination"]["per_stage"]
    cap_p, r_j, two = _expected_plastic(res, 30, d_j=8, d_p=6, d_1=4)
    assert 6 <= r_j < 27 and per["joint"]["reserved_evaluations"] == r_j
    assert ("phases" in per["plastic"]) == two
    assert per["plastic"]["evaluations"] <= cap_p
    assert res["metadata"]["termination"]["evaluations"] <= 30


# ======================================================================================
# O-43 적용(케이스 구성) — 결과 cases[].output_steps, OUTPUT_INTERVAL_CAPPED
# ======================================================================================
def _o23_spec(root, *, seed=1, n=None, model="mat024_table"):
    t, _ = G.cyl_test("t1", hd=1.0, mu_true=0.1, strain_max=0.4, noise=0.005, seed=seed, root=root, barrel=False,
                      friction={"mode": "fixed", "value": 0.1}, n=n)
    return D.make_spec([t], [G.slot_input(model)], optimizer=("", {}), elastic_optimizer=("", {}),
                       solver=("surrogate_compression", {}), max_evaluations=160)


def test_o43_case_output_steps_and_cap(tmp_path):
    out = {}
    for rule in ("region", "grid_min"):
        root = tmp_path / rule
        root.mkdir()
        prep = preprocess(_o23_spec(root), G._svc(root, {"alignment.output_rule": rule}))
        cc = prep.tests[0].cases[0]
        at = next(iter(prep.tests[0].runs[0].aligned.values()))
        ref = AL.output_dx(at, Config({"alignment.output_rule": rule}))
        assert cc.dx_min == ref
        p = cc.sim_case.engine_params_si[cc.sim_case.analysis_primary]
        assert cc.output_steps == round(p["mo_tend"] / p["mo_dtout"])
        out[rule] = cc.output_steps
    assert out["region"] < out["grid_min"]  # Ω2 간격 지배(폴리머 픽스처 1,711 → 729 계산값 급)
    root = tmp_path / "cap"
    root.mkdir()
    prep = preprocess(_o23_spec(root), G._svc(root, {"alignment.output_max_steps": 300}))
    cc = prep.tests[0].cases[0]
    assert cc.output_steps == 300
    w = [x for x in prep.warnings if x["code"] == E.OUTPUT_INTERVAL_CAPPED]
    assert len(w) == 1 and w[0]["test_key"] == "t1" and w[0]["context"] == {"steps_requested": out["region"],
                                                                             "steps_applied": 300}


def test_o43_result_output_steps_and_bending_same_as_16(tmp_path):
    res = run_calibration(_bend_spec(tmp_path, n_eval=12), _svc(tmp_path, "a"))
    res16 = run_calibration(_bend_spec(tmp_path, n_eval=12), _svc(tmp_path, "b", {"alignment.output_rule": "grid_min"}))
    c, c16 = res["metadata"]["tests"][0]["cases"][0], res16["metadata"]["tests"][0]["cases"][0]
    assert isinstance(c["output_steps"], int) and c["output_steps"] == c16["output_steps"]  # 굽힘 G2: 같은 간격


# ======================================================================================
# O-41 (e)(결과)·(g), O-42 (e)(f), 결과 1.7 필드
# ======================================================================================
def _ident(root, material, path, *, budget=24, meta=None, seed=1):
    m = LT.MATERIALS[material]
    c = LT.make_curve(material, 0.4, 0.005, seed, path)
    import mo_cmp_doubles as CD

    run = CD.cmp_run("t1r", c["x"], c["F"], dims={"height": c["h0"], "diameter": LT.D0})
    if meta:
        run = dataclasses.replace(run, specimen_meta={**dict(run.specimen_meta or {}), **meta})
    man = CD.cmp_manifest(model="axisym", compliance=None, barrel=False)
    t = CD.cmp_test("t1", [run], man, {"kind": "cylinder"}, store_dir=root, friction={"mode": "fixed", "value": LT.MU})
    slot = {"slot": "body", "role": "identify", "material_model": "mat024_coeff",
            "reference": D.reference(nu=m["nu"], rho=m["rho"])}
    spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}),
                       solver=("surrogate_compression", {}), max_evaluations=budget)
    return spec, G._svc(root)


def test_o41e_result_window_search_fields_and_warning_context(tmp_path):
    """시험측 축소 run(금속형 공칭 0.4 raw): 결과 `window.x_toe_search_hi`(= 시험측 x_srch)·`toe_search_reductions`(= 1),
    경고 `ALIGN_TOE_SEARCH_REDUCED` context {reductions, search_ratio}(정렬 Issue.context 전달 — result·preflight 둘 다)."""
    spec, svc = _ident(tmp_path, "metal", "raw")
    prep = preprocess(spec, svc, with_meshes=False)
    at = next(iter(prep.tests[0].runs[0].aligned.values()))
    assert at.toe_search_reductions == 1
    res = run_calibration(spec, svc)
    win = res["metadata"]["tests"][0]["window"]
    assert win["toe_search_reductions"] == 1 and win["x_toe_search_hi"] == pytest.approx(at.x_toe_search_hi, rel=1e-12)
    assert win["noise_ratio"] == pytest.approx(at.noise_ratio, rel=1e-12)
    ws = [w for w in res["metadata"]["warnings"] if w["code"] == E.ALIGN_TOE_SEARCH_REDUCED]
    assert len(ws) == 1 and ws[0]["run_id"] == "t1r" and ws[0]["test_key"] == "t1"
    assert ws[0]["context"] == {"reductions": 1, "search_ratio": pytest.approx(at.toe_search_ratio)}
    assert all("context" not in w for w in res["metadata"]["warnings"] if w["code"] not in E.WARNING_CODES_1_7)
    pf = [i for i in preflight(spec, G._svc(tmp_path / "pf")) if i.code == E.ALIGN_TOE_SEARCH_REDUCED]
    assert len(pf) == 1 and pf[0].context["reductions"] == 1 and pf[0].context["run_id"] == "t1r"


def test_o41e_polymer_window_fields_no_reduction(tmp_path):
    spec, svc = _ident(tmp_path, "polymer", "uniform", budget=12)
    res = run_calibration(spec, svc)
    win = res["metadata"]["tests"][0]["window"]
    assert win["toe_search_reductions"] == 0 and win["x_toe_search_hi"] > 0 and win["noise_ratio"] < 1.5
    bend = run_calibration(_bend_spec(tmp_path, n_eval=8), _svc(tmp_path, "b"))["metadata"]["tests"][0]["window"]
    assert bend["toe_search_reductions"] is None and bend["x_toe_search_hi"] is None  # force_window(굽힘 기본)


def test_o41g_o26_ii_metal_decision_and_dt(tmp_path):
    """O-26 (ii)(금속형 공칭 0.4, 잡음 0.5%, 탐색 영역 축소 발동): d_t 기준값 0.19 ±15%, 판정 identify."""
    r = G.run_o26("ii", 0.005, 1, root=tmp_path)
    ck = r["check"]
    assert ck["decision"] == "identify" and abs(ck["d_force"] / G.F["o26"]["cases"]["ii"]["d_t"] - 1) <= 0.15, ck
    assert E.ALIGN_TOE_SEARCH_REDUCED in {w["code"] for w in r["res"]["metadata"]["warnings"]}


def test_o42e_curve_source_label_only_changes_records(tmp_path):
    """`curve_source` 표기 → 결과 `runs[].curve_source`, downsampled면 `CURVE_DOWNSAMPLED_INPUT`. 표기를 바꿔도 수치는 같다.
    `source_fallback` → `SOURCE_FETCH_FALLBACK`(context = 그 객체, run_id·test_key 최상위), `curve_fetch` 기록."""
    out = {}
    fb = {"reason": "UPSTREAM_UNAVAILABLE", "cause": "http_5xx", "http_status": 503}
    metas = {"none": None, "orig": {"curve_source": "original", "curve_fetch": "source"},
             "down": {"curve_source": "downsampled", "curve_fetch": "curve", "source_fallback": fb}}
    for k, meta in metas.items():
        root = tmp_path / k
        root.mkdir()
        spec, svc = _ident(root, "polymer", "lttb", budget=10, meta=meta)
        out[k] = run_calibration(spec, svc)
    for k, res in out.items():
        jsonschema.validate(res, RESULT_SCHEMA)
        run = res["metadata"]["tests"][0]["runs"][0]
        want = metas[k] or {}
        assert (run["curve_source"], run["curve_fetch"]) == (want.get("curve_source"), want.get("curve_fetch"))
    codes = {k: [w for w in r["metadata"]["warnings"] if w["code"] in (E.CURVE_DOWNSAMPLED_INPUT,
                                                                       E.SOURCE_FETCH_FALLBACK)]
             for k, r in out.items()}
    assert codes["none"] == [] and codes["orig"] == []
    d = {w["code"]: w for w in codes["down"]}
    assert set(d) == {E.CURVE_DOWNSAMPLED_INPUT, E.SOURCE_FETCH_FALLBACK}
    assert d[E.SOURCE_FETCH_FALLBACK]["context"] == fb and d[E.SOURCE_FETCH_FALLBACK]["run_id"] == "t1r"
    assert d[E.SOURCE_FETCH_FALLBACK]["test_key"] == "t1" and "run_id" not in d[E.SOURCE_FETCH_FALLBACK]["context"]
    assert d[E.CURVE_DOWNSAMPLED_INPUT]["run_id"] == "t1r"
    # 수치 결과는 표기와 무관(R 규칙만)
    num = {k: (r["slots"][0]["card_blocks"], r["metadata"]["residuals"]["J"]) for k, r in out.items()}
    assert num["none"] == num["orig"] == num["down"]
    # 축약 곡선(LTTB)은 R > 1.5 → CURVE_NOISE_NOT_WHITE(context noise_ratio), 결과 window.noise_ratio
    nw = [w for w in out["none"]["metadata"]["warnings"] if w["code"] == E.CURVE_NOISE_NOT_WHITE]
    win = out["none"]["metadata"]["tests"][0]["window"]
    assert len(nw) == 1 and nw[0]["context"]["noise_ratio"] == pytest.approx(win["noise_ratio"]) and win["noise_ratio"] > 1.5


def test_o42f_noise_ratio_run_mean(tmp_path):
    """`window.noise_ratio` = run 평균(R 없는 run 제외). 굽힘 2 run."""
    spec = _bend_spec(tmp_path, n_eval=8, n_runs=2)
    svc = _svc(tmp_path, "a")
    prep = preprocess(spec, svc, with_meshes=False)
    rs = [at.noise_ratio for rc in prep.tests[0].runs for at in rc.aligned.values()]
    res = run_calibration(spec, svc)
    win = res["metadata"]["tests"][0]["window"]
    vals = [r for r in rs if r is not None]
    assert win["noise_ratio"] == (pytest.approx(float(np.mean(vals))) if vals else None)


# ======================================================================================
# O-41 (f)·O-42 (d) 전체 식별(13시드, slow) — 픽스처 cmp_g2_lttb(O-23 구성: μ 고정 0.1, h₀/D₀ 1.0, mat024_table)
# ======================================================================================
def _ident13(material, path):
    rows = [LT.run_ident(material, 0.4, 0.005, s, path) for s in G.SEEDS]
    E = np.abs([r["E_err"] for r in rows])
    tab = np.array([r["tab_err"] for r in rows])
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    print(f"\nG2-압축 판정 {material}-0.4-{path} 13시드 |E| {np.median(E):.4g}/{E.max():.4g}(기록) tab_med "
          f"{np.median(tab):.4g}/0.03 tab_max {tab.max():.4g}/0.05 ratio_max {ratio.max():.4g}/1.2")
    return rows, E, tab, ratio


_O41F: dict = {}


def _o41f_rows():
    if "r" not in _O41F:
        _O41F["r"] = _ident13("metal", "raw")
    return _O41F["r"]


@pytest.mark.slow
def test_o41f_metal_raw_full_identification_13_seeds_table():
    """O-41 (f): 금속형 공칭 0.4 raw 2만 점, 13시드 — 테이블 노드 오차 중앙값 ≤3%·최대 ≤5%(측정 1.76/2.88%).
    E는 기록만(금속형 E는 판정 기준 밖). 전 시드 ALIGN_TOE_SEARCH_REDUCED. J/J(참값)는 아래 시험."""
    rows, E, tab, ratio = _o41f_rows()
    assert np.median(tab) <= 0.03 and tab.max() <= 0.05, tab
    assert all("ALIGN_TOE_SEARCH_REDUCED" in r["codes"] for r in rows)


@pytest.mark.slow
def test_o41f_metal_raw_full_identification_13_seeds_j_ratio():
    """O-41 (f): J/J(참값) ≤1.2 전 시드(기준 불변). 1.7 초안 n_e 12에서는 시드 12가 4.24(해석측 탄성 단계 맞춤 점 4개 <
    toe_fit_min_points)였고, 12-03 메인 결정(n_e 하한 4·toe_fit_min_points, 기본 20)으로 1.06."""
    rows, E, tab, ratio = _o41f_rows()
    assert np.all(ratio <= 1.2), ratio


@pytest.mark.slow
def test_o42d_polymer_lttb_full_identification_13_seeds():
    """O-42 (d): 폴리머 공칭 0.4 LTTB(2만 → 5천 점), 13시드 — 테이블 중앙값 ≤3%·최대 ≤5%, J/J(참값) ≤1.2(개정 시 측정 |E|
    0.42/1.37%, 테이블 2.57/4.15%). 전 시드 CURVE_NOISE_NOT_WHITE(σ̂ 보정)."""
    rows, E, tab, ratio = _ident13("polymer", "lttb")
    assert np.median(tab) <= 0.03 and tab.max() <= 0.05, tab
    assert np.all(ratio <= 1.2), ratio
    assert all("CURVE_NOISE_NOT_WHITE" in r["codes"] for r in rows)
