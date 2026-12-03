"""lsq 1.1.0 종료 표기(계약 1.7, plugins.md §4.1): `StopSignal.detail` 경로별 값, `diagnostics()` 이름 대응·`degraded` 조건,
관찰 전용(ask 수열 불변), 상태 호환, 다른 최적화기의 1.6 동작(detail 기본값·diagnostics 없음), 레지스트리 항목."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest
import yaml

from matobserver.core.types import EvalOutcome, ParamSpace, ParamSpec, StopSignal
from matobserver.optimizers._common import BaseOptimizer
from matobserver.optimizers.bo import BayesianOptimizer
from matobserver.optimizers.lsq import LeastSquares
from matobserver.optimizers.random_search import RandomSearch

G = np.linspace(0.0, 1.0, 20)
SP2 = ParamSpace((ParamSpec("a", "1", -1.0, 2.0, None, "linear", "plastic"),
                  ParamSpec("c", "1", 0.0, 10.0, None, "linear", "plastic")))
INIT = {"a": 0.0, "c": 5.0}
DIAG_KEYS = ("iterations", "retries", "frozen_columns", "frozen_stalls", "scalar_fallbacks", "rejected_trials",
             "final_radius", "degraded")
CONVERGED = {"small_steps", "radius_collapsed", "zero_gradient", "all_at_bounds", "no_trial_point", "zero_objective",
             "no_variables"}
PEN_J = 1e3


def _res(r, pen=False):
    r = np.asarray(r, dtype=float)
    return EvalOutcome(PEN_J if pen else float(r @ r), pen, {f"residual:{i:07d}": float(v) for i, v in enumerate(r)})


def _q2(t):
    return (t["a"] - 0.7) ** 2 + 0.3 * (t["c"] / 10 - 0.35) ** 2


#: 매끄러운 이차 함수의 `zero_objective` 판정용 배율. Newton 단계의 착지 오차(단위 좌표 상대 1e-12 안팎 — numpy·BLAS
#: 판에 따라 다르다)로 배율 1의 착지 J는 3e-30–2e-28이라 문턱 1e-28(plugins.md §4.1)에 걸쳐 환경마다 사유가 갈린다.
#: 1e-6이면 착지 J ≤ 2e-34로 문턱과 멀다(경로·평가 수는 같다).
SMOOTH_SCALE = 1e-6
#: 잡음 응답의 반경 붕괴 경로용 옵션. 채택한 단계는 늘 xtol보다 크므로(중심에서 xtol 이내 후보는 버린다) ftol 0이면
#: small_steps가 구조적으로 나오지 않는다. 기본 ftol(1e-6)이면 잡음 속 상대 개선 < ftol이 2회 연속 나오는지가 numpy·BLAS
#: 판에 따라 갈린다(numpy 2.5 + OpenBLAS Haswell·Zen 커널에서 small_steps).
NOISY_OPTS = {"ftol": 0.0}


def _noisy(t, k=0):
    return EvalOutcome((_q2(t) + 0.01) * (1 + 1e-3 * math.sin(1e5 * t["a"] + 3e4 * t["c"])), False)


def _drive(o, fn, n_max=1000):
    log = []
    while not o.suggest_stop().stop and len(log) < n_max:
        th = o.ask(1)[0]
        oc = fn(th, len(log))
        o.tell([th], [oc])
        log.append((th, oc))
    return log


def _run(fn, sp=SP2, init=(INIT,), opts=None):
    o = LeastSquares(dict(opts or {}))
    o.setup(sp, 0, list(init))
    log = _drive(o, fn)
    return o, log


def _offset_resid(off):
    """잔차 모드, 최적점 잔차 ≠ 0(비선형 c)."""
    return lambda t, k=0: _res((t["a"] - 0.7) * G + (t["c"] / 10 - 0.35) ** 2 * G**2 + off * np.cos(7 * G))


# ---------------------------------------------------------------- 1. StopSignal.detail 경로별
@pytest.mark.parametrize("case, detail", [
    ("small_steps", "small_steps"), ("radius_collapsed", "radius_collapsed"), ("zero_gradient", "zero_gradient"),
    ("all_at_bounds", "all_at_bounds"), ("no_trial_point", "no_trial_point"), ("zero_objective", "zero_objective"),
    ("no_variables", "no_variables"), ("max_iter", "max_iter"), ("frozen", "frozen"),
])
def test_each_stop_path_sets_detail(case, detail):
    sp, init, opts = SP2, (INIT,), {}
    if case == "small_steps":  # 잔차 0이 아닌 최적점, 상대 개선 < ftol 2회 연속
        fn, opts = _offset_resid(0.1), {"ftol": 1e-3}
    elif case == "radius_collapsed":  # 상대 1e-3 잡음 섞인 스칼라 목적(ftol 0 — NOISY_OPTS 주석)
        fn, opts = _noisy, NOISY_OPTS
    elif case == "zero_gradient":  # 잔차가 변수와 무관 → 야코비안 0
        def fn(t, k):
            return _res(G + 1.0)
    elif case == "all_at_bounds":  # 상한에서 출발, 최적점이 범위 밖
        init = ({"a": 2.0, "c": 10.0},)

        def fn(t, k):
            return _res((t["a"] - 5.0) * G + (t["c"] - 20.0) * G**2)
    elif case == "no_trial_point":  # 선형 잔차(감쇠 GN) — 후보가 중심에서 xtol 이내
        def fn(t, k):
            return _res((t["a"] - 0.7) * G + (t["c"] / 10 - 0.35) * G**2)
    elif case == "zero_objective":  # 스칼라 이차 함수 — 정확한 Newton 단계(배율은 SMOOTH_SCALE 주석)
        def fn(t, k):
            return EvalOutcome(SMOOTH_SCALE * _q2(t), False)
    elif case == "no_variables":
        sp, init = ParamSpace(()), ()

        def fn(t, k):
            return _res(G)
    elif case == "max_iter":
        fn, opts = _offset_resid(0.0), {"max_iter": 2}
    else:  # frozen: c 를 움직이면 늘 벌점
        def fn(t, k):
            return _res(np.zeros_like(G), pen=True) if t["c"] != 5.0 else _offset_resid(0.1)(t)
    o, _ = _run(fn, sp, init, opts)
    sig = o.suggest_stop()
    assert sig.stop and sig.detail == detail
    assert sig.reason == ("converged" if detail in CONVERGED else "exhausted")
    # 엔진 로그 opt_stop(stop_detail)은 같은 판정의 묶음 값, 상태 값 stop_reason 은 1.0.0부터의 값 그대로
    assert o.stop_detail() == ("converged" if detail in CONVERGED else detail)
    assert o.state()["impl"]["stop_reason"] == {"max_iter": "exhausted", "frozen": "frozen"}.get(detail, "converged")
    assert o.state()["impl"]["stop_detail"] == detail


def test_detail_empty_until_stopped_and_pending_initial_points():
    o = LeastSquares({})
    o.setup(SP2, 0, [INIT, {"a": 1.0, "c": 2.0}])
    assert o.suggest_stop() == StopSignal(False, "none", "") and o.stop_detail() == "none"
    th = o.ask(1)[0]
    o.tell([th], [EvalOutcome(_q2(th), False)])
    assert o.suggest_stop().detail == "" and o.diagnostics()["degraded"] is False


# ---------------------------------------------------------------- 2. diagnostics()
def test_diagnostics_names_map_to_state():
    o, _ = _run(lambda t, k: _res(np.zeros_like(G), pen=True) if k in (2, 3, 9) else _offset_resid(0.1)(t))
    dg, st = o.diagnostics(), o.state()["impl"]
    assert tuple(dg) == DIAG_KEYS and json.loads(json.dumps(dg)) == dg
    assert dg["iterations"] == st["iter"] and dg["final_radius"] == st["radius"]
    assert {k: dg[k] for k in st["robust"]} == st["robust"] and set(st["robust"]) == set(DIAG_KEYS[1:6])
    assert all(type(dg[k]) is int for k in DIAG_KEYS[:6]) and type(dg["final_radius"]) is float
    assert type(dg["degraded"]) is bool


def test_diagnostics_before_setup_and_fresh():
    dg = LeastSquares({}).diagnostics()
    assert dg == {"iterations": 0, "retries": 0, "frozen_columns": 0, "frozen_stalls": 0, "scalar_fallbacks": 0,
                  "rejected_trials": 0, "final_radius": 0.25, "degraded": False}


def test_detail_and_diagnostics_are_observation_only():
    """매 평가 전후로 suggest_stop()·diagnostics()·stop_detail()을 불러도 ask 수열·상태는 같다(재현성 행)."""
    def fn(t, k):
        return _res(np.zeros_like(G), pen=True) if k % 4 == 2 else _offset_resid(0.05)(t)

    a, log_a = _run(fn)
    b = LeastSquares({})
    b.setup(SP2, 0, [INIT])
    log_b = []
    while len(log_b) < 1000:
        b.diagnostics(), b.stop_detail()
        if b.suggest_stop().stop:
            break
        th = b.ask(1)[0]
        b.diagnostics()
        oc = fn(th, len(log_b))
        b.tell([th], [oc])
        log_b.append((th, oc))
    assert [t for t, _ in log_a] == [t for t, _ in log_b] and a.state() == b.state()


# ---------------------------------------------------------------- 3. degraded 조건(종료 시점 상태, 메인 결정 2026-12-03)
def test_degraded_i_frozen_stop():
    o, _ = _run(lambda t, k: _res(np.zeros_like(G), pen=True) if t["c"] != 5.0 else _offset_resid(0.1)(t))
    dg = o.diagnostics()
    assert o.suggest_stop().detail == "frozen" and dg["degraded"] and dg["frozen_stalls"] == 9


def test_counters_are_recorded_but_not_used_for_degraded():
    """누적 카운터는 기록만: 시험점 거절(벌점) 1회 뒤 깨끗한 야코비안으로 no_trial_point → degraded 아님."""
    def fn(t, k):
        if k == 3:  # 중심 + 스텐실 2점 뒤 첫 시험점
            return _res(np.zeros_like(G), pen=True)
        return _res((t["a"] - 0.7) * G + (t["c"] / 10 - 0.35) * G**2)

    o, log = _run(fn)
    assert log[3][1].penalized and o.state()["impl"]["phase"] == "done"
    dg = o.diagnostics()
    assert o.suggest_stop().detail == "no_trial_point" and o.state()["impl"]["model"]["frozen"] == []
    assert (dg["rejected_trials"], dg["frozen_columns"], dg["scalar_fallbacks"]) == (1, 0, 0) and not dg["degraded"]


def test_recovered_runs_are_not_degraded():
    """벌점 없는 반경 붕괴(잔차 없는 스칼라 모드는 전환이 아니다)와, 고정 1회 뒤 회복해 small_steps 로 끝난 단계는 아니다."""
    o, _ = _run(_noisy, opts=NOISY_OPTS)
    assert o.suggest_stop().detail == "radius_collapsed" and o.state()["impl"]["mode"] == "scalar"
    assert not o.diagnostics()["degraded"]

    def fn(t, k):  # 첫 스텐실의 c 점·반대 방향 재평가가 벌점(고정 1회), 이후 깨끗
        return _res(np.zeros_like(G), pen=True) if k in (2, 3) else _offset_resid(0.1)(t)

    o, log = _run(fn, opts={"ftol": 1e-3})
    dg = o.diagnostics()
    assert log[2][0]["c"] != 5.0 and log[3][0]["c"] != 5.0 and log[2][0]["a"] == log[3][0]["a"] == 0.0
    assert o.suggest_stop().detail == "small_steps" and dg["frozen_columns"] == 1 and dg["retries"] == 1
    assert o.state()["impl"]["model"]["frozen"] == [] and not dg["degraded"]


def test_degraded_ii_engine_stop_with_frozen_last_jacobian():
    """(ii) 엔진이 단계를 끝낸 시점(최적화기는 아직 진행 중)에 마지막 야코비안에 고정 열 → degraded. 풀린 뒤에는 아니다."""
    o = LeastSquares({})
    o.setup(SP2, 0, [INIT])
    _drive(o, lambda t, k: _res(np.zeros_like(G), pen=True) if t["c"] != 5.0 else _offset_resid(0.1)(t), n_max=6)
    assert not o.suggest_stop().stop and o.state()["impl"]["model"]["frozen"] == [1]
    assert o.diagnostics()["degraded"]

    o = LeastSquares({})
    o.setup(SP2, 0, [INIT])
    _drive(o, lambda t, k: _res(np.zeros_like(G), pen=True) if (t["c"] != 5.0 and k < 4) else _offset_resid(0.1)(t),
           n_max=12)
    st = o.state()["impl"]
    assert not o.suggest_stop().stop and st["model"]["frozen"] == [] and o.diagnostics()["frozen_columns"] >= 1
    assert not o.diagnostics()["degraded"]


def test_degraded_ii_last_iteration_scalar_fallback():
    """(ii) 마지막 반복이 스칼라 전환: 쓸 열이 없어 전환한 반복에서 끝남(no_trial_point) → degraded. 벌점 중심의 스칼라
    반복 중에 엔진이 끝냄 → degraded, 깨끗한 영역으로 나와 잔차 모드로 수렴하면 아니다."""
    def no_column(t, k):  # 출발 중심만 깨끗, 그 주변 차분점(재평가 포함)은 모두 벌점
        return _offset_resid(0.1)(t) if (t["a"], t["c"]) == (INIT["a"], INIT["c"]) else _res(np.zeros_like(G), pen=True)

    o, _ = _run(no_column)
    dg, st = o.diagnostics(), o.state()["impl"]
    assert o.suggest_stop().detail == "no_trial_point" and st["mode"] == "scalar" and not st["gn_off"]
    assert dg["scalar_fallbacks"] == 1 and dg["degraded"]

    def bad_start(t, k):  # a < 0.3 은 벌점 영역(벌점 J 는 경계 쪽으로 줄어든다)
        if t["a"] < 0.3:
            return EvalOutcome(PEN_J + 10.0 * (0.3 - t["a"]), True, {f"residual:{i:07d}": 0.0 for i in range(len(G))})
        return _offset_resid(0.1)(t)

    o = LeastSquares({})
    o.setup(SP2, 0, [INIT])
    _drive(o, bad_start, n_max=3)
    st = o.state()["impl"]
    assert not o.suggest_stop().stop and st["center"]["bad"] and st["mode"] == "scalar" and o.diagnostics()["degraded"]
    _drive(o, bad_start)
    st = o.state()["impl"]
    assert o.suggest_stop().reason == "converged" and st["mode"] == "gn" and not st["center"]["bad"]
    assert o.diagnostics()["scalar_fallbacks"] >= 1 and not o.diagnostics()["degraded"]


def test_zero_objective_is_never_degraded():
    """목적 0 도달은 마지막 야코비안에 고정 열이 있어도 degraded 아님."""
    def fn(t, k):
        if t["c"] != 5.0:
            return _res(np.zeros_like(G), pen=True)
        return _res(np.zeros_like(G) if abs(t["a"] - 0.7) < 0.02 else (t["a"] - 0.7) * G)

    o, _ = _run(fn)
    dg = o.diagnostics()
    assert o.suggest_stop().detail == "zero_objective" and o.state()["impl"]["model"]["frozen"] == [1]
    assert dg["frozen_columns"] >= 1 and not dg["degraded"]


# ---------------------------------------------------------------- 4. 상태
def test_state_roundtrip_keeps_detail():
    o, _ = _run(_offset_resid(0.1), opts={"ftol": 1e-3})
    st = json.loads(json.dumps(o.state()))
    n = LeastSquares({"ftol": 1e-3})
    n.restore(st)
    assert n.suggest_stop() == o.suggest_stop() == StopSignal(True, "converged", "small_steps")
    assert n.diagnostics() == o.diagnostics()


@pytest.mark.parametrize("reason, opts, fn, legacy", [
    ("exhausted", {"max_iter": 1}, _offset_resid(0.0), "max_iter"),
    ("frozen", {}, lambda t, k: _res(np.zeros_like(G), pen=True) if t["c"] != 5.0 else _offset_resid(0.1)(t), "frozen"),
    ("converged", {}, lambda t, k: EvalOutcome(_q2(t), False), ""),
])
def test_restore_pre_1_7_state_without_stop_detail(reason, opts, fn, legacy):
    """1.7 이전 상태(키 없음): 묶음 값으로 정할 수 있는 것만(exhausted → max_iter, frozen → frozen), 수렴은 빈 문자열."""
    o, _ = _run(fn, opts=opts)
    st = json.loads(json.dumps(o.state()))
    assert st["impl"].pop("stop_detail") and st["impl"]["stop_reason"] == reason
    n = LeastSquares(opts)
    n.restore(st)
    assert n.suggest_stop().stop and n.suggest_stop().detail == legacy


# ---------------------------------------------------------------- 5. 다른 최적화기(1.6 그대로)
@pytest.mark.parametrize("cls", [BayesianOptimizer, RandomSearch])
def test_other_optimizers_keep_1_6_behaviour(cls):
    """`diagnostics()` 없음(엔진은 getattr → {}), `StopSignal.detail`은 기본값 빈 문자열."""
    assert not hasattr(cls, "diagnostics") and not hasattr(BaseOptimizer, "diagnostics")
    o = cls({})
    o.setup(SP2, 1, [INIT])
    for _ in range(12):
        sig = o.suggest_stop()
        assert sig.detail == ""
        if sig.stop:
            break
        th = o.ask(1)[0]
        o.tell([th], [EvalOutcome(_q2(th), False)])
    assert o.suggest_stop().detail == ""


def test_bo_converged_signal_has_default_detail():
    o = BayesianOptimizer({})
    o.setup(SP2, 0, [])
    o._tr["L"], o._low_ei, o._design = 0.0, 3, []  # 신뢰 영역 붕괴·낮은 EI 상태를 직접 만든다(수렴 신호 경로)
    assert o.suggest_stop() == StopSignal(True, "converged", "")


# ---------------------------------------------------------------- 6. 레지스트리 항목
def test_registry_lsq_entry_is_1_1_0_with_contract_defaults():
    root = Path(__file__).resolve().parents[3]
    doc = yaml.safe_load((root / "config" / "plugins.d" / "optim.yaml").read_text(encoding="utf-8"))
    ent = next(p for p in doc["plugins"] if p["type"] == "optimizer" and p["name"] == "lsq")
    assert ent["version"] == LeastSquares.version == "1.1.0" and ent["enabled"] is True
    dflt = ent["defaults"]
    assert set(dflt) == {"fd_step_rel", "max_iter", "ftol", "fd_step_min_phys_rel", "fd_step_max_unit", "frozen_max_stalls"}
    code = LeastSquares({})
    assert (dflt["fd_step_rel"], dflt["max_iter"], dflt["ftol"]) == (code.h, code.max_iter, code.ftol) == (0.01, 50, 1e-6)
    assert (dflt["fd_step_min_phys_rel"], dflt["fd_step_max_unit"], dflt["frozen_max_stalls"]) == (0.01, 0.25, 8)
    others = {p["name"]: p["version"] for p in doc["plugins"] if p["type"] == "optimizer" and p["name"] != "lsq"}
    assert others == {"bo": "1.0.0", "random": "1.0.0"}
