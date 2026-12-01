"""lsq 강건화(설계 검토 H4): 차분 간격 물리 하한, 벌점·폴백 평가의 야코비안 격리 — 대리 평가기(순수 함수)로 검증.

대리 평가기는 엔진의 규약을 흉내 낸다: 잔차는 `residual:NNNNNNN` 키, 실패 평가는 F_sim = 0 잔차 + 벌점 J + `penalized=True`.
"""

from __future__ import annotations

import json
import math

import numpy as np

from matobserver.core.types import EvalOutcome, ParamSpace, ParamSpec
from matobserver.optimizers.lsq import LeastSquares

G = np.linspace(0.0, 1.0, 50)
E0, D0 = 2.3e9, 4.0e6
FAILED_J = 10.0

# joint 단계 꼴: E 는 E₁(1±5%) log, d 는 넓은 linear
E1 = 2.25e9
SP_JOINT = ParamSpace((ParamSpec("E", "Pa", E1 * 0.95, E1 * 1.05, E1, "log", "elastic"),
                       ParamSpec("d", "Pa", 0.0, 1e7, 6e6, "linear", "plastic")))
SP_WIDE = ParamSpace((ParamSpec("E", "Pa", 1e8, 1e10, 5e8, "log", "elastic"),
                      ParamSpec("d", "Pa", 0.0, 1e7, 6e6, "linear", "plastic")))


def _model(t):
    return t["E"] / E0 * G + t.get("d", D0) / 1e7 * G**2


TRUTH = _model({"E": E0, "d": D0})


def _ok(t, extra=None, ripple=None):
    r = _model(t) - TRUTH
    if ripple is not None:
        r = r + ripple(t)
    comp = {f"residual:{i:07d}": float(v) for i, v in enumerate(r)}
    comp.update(extra or {})
    return EvalOutcome(float(np.linalg.norm(r)), False, comp)


def _failed():
    """해석 실패: F_sim = 0 → 잔차 = −F_exp, J = 벌점."""
    return EvalOutcome(FAILED_J, True, {f"residual:{i:07d}": float(-v) for i, v in enumerate(TRUTH)})


def _drive(o, fn, n_max=200):
    """ask/tell 루프. 반환: [(theta, outcome)]."""
    log = []
    while not o.suggest_stop().stop and len(log) < n_max:
        th = o.ask(1)[0]
        oc = fn(th)
        o.tell([th], [oc])
        log.append((th, oc))
    return log


# ---------------------------------------------------------------- 1. 차분 간격 하한
def _first_stencil(o):
    th0 = o.ask(1)[0]
    o.tell([th0], [_ok(th0)])
    pts = []
    for _ in range(2):
        th = o.ask(1)[0]
        o.tell([th], [_ok(th)])
        pts.append(th)
    return th0, pts


def test_fd_step_floor_narrow_log_range():
    """E ±5%(log): 단위 1% 간격은 물리 0.1% → 하한(기본 1%)까지 키운다. 넓은 변수는 그대로."""
    o = LeastSquares({})
    o.setup(SP_JOINT, 0, [])
    th0, (pe, pd) = _first_stencil(o)
    assert math.isclose(abs(pe["E"] / th0["E"] - 1.0), 0.01, rel_tol=1e-6)
    assert pe["d"] == th0["d"]
    # d: 값 6e6, 범위 1e7 → 1% 물리 = 단위 0.006 < fd_step_rel 0.01 → 단위 0.01 유지
    assert math.isclose(abs(pd["d"] - th0["d"]), 0.01 * 1e7, rel_tol=1e-9) and pd["E"] == th0["E"]

    legacy = LeastSquares({"fd_step_min_phys_rel": 0.0})
    legacy.setup(SP_JOINT, 0, [])
    th0, (pe, _) = _first_stencil(legacy)
    assert abs(pe["E"] / th0["E"] - 1.0) < 0.0011  # 1.0.0: 물리 0.1%


def test_fd_step_floor_inactive_on_wide_range_and_capped():
    o = LeastSquares({})
    o.setup(SP_WIDE, 0, [])
    c = np.array([0.5, 0.6])
    assert np.allclose(o._steps(c), 0.01)  # 넓은 범위: 1.0.0 과 같은 간격
    # 범위가 하한보다 좁으면 단위 간격 상한(0.25)으로 제한
    tiny = ParamSpace((ParamSpec("E", "Pa", E1 * 0.999, E1 * 1.001, E1, "log", "elastic"),))
    o = LeastSquares({})
    o.setup(tiny, 0, [])
    assert np.allclose(o._steps(np.array([0.5])), 0.25)
    # linear 변수: rel·|값|/범위
    lin = ParamSpace((ParamSpec("s", "Pa", 9.0e7, 1.1e8, 1.0e8, "linear", "plastic"),))
    o = LeastSquares({"fd_step_min_phys_rel": 0.02})
    o.setup(lin, 0, [])
    assert np.allclose(o._steps(np.array([0.5])), 0.02 * 1.0e8 / 2.0e7)


def _ripple(amp, period_ln):
    """솔버 잡음 대역: ln E 에 대해 주기 `period_ln`, 진폭 `amp`인 결정적 잔물결(수렴 허용오차·접촉 잡음 흉내)."""
    def f(t):
        return amp * np.sin(2.0 * math.pi * math.log(t["E"]) / period_ln + 7.0 * G)
    return f


def test_fd_step_floor_survives_solver_noise():
    """E ±5% 범위, 잔물결 진폭 2e-3(주기 = ln 0.4%): 0.1% 간격 차분은 잡음 기울기를 재고, 1% 간격은 추세를 잰다."""
    rip = _ripple(2e-3, 0.004)
    sp = ParamSpace((ParamSpec("E", "Pa", E0 * 0.97 * 0.95, E0 * 0.97 * 1.05, E0 * 0.97, "log", "elastic"),))
    errs = {}
    for key, opts in (("floor", {}), ("legacy", {"fd_step_min_phys_rel": 0.0})):
        o = LeastSquares(opts)
        o.setup(sp, 0, [])
        _drive(o, lambda t: _ok(t, ripple=rip))
        assert o.suggest_stop().stop
        errs[key] = abs(o.best()[0]["E"] / E0 - 1.0)
    assert errs["floor"] < 0.004, errs  # 잡음 수준(진폭 2e-3 / 기울기 1) 안
    assert errs["legacy"] > 0.02, errs  # 1.0.0: 출발점 근처(참값 −3%)에서 거짓 수렴


# ---------------------------------------------------------------- 2. 벌점·폴백 평가 격리
def _columns(o):
    return np.asarray(o._model["Jac"])


def test_penalized_stencil_point_is_reevaluated_on_opposite_side():
    """첫 스텐실의 +E 점이 실패 → −E 로 1회 재평가해 올바른 열을 얻고 참값으로 수렴한다."""
    o = LeastSquares({})
    o.setup(SP_WIDE, 0, [{"E": 5e8, "d": 6e6}])
    state = {"n": 0}

    def fn(t):
        state["n"] += 1
        return _failed() if state["n"] == 2 else _ok(t)  # 2번째 평가 = E 스텐실 점

    log = _drive(o, fn, n_max=4)
    assert log[1][1].penalized and log[1][0]["E"] > 5e8
    assert log[3][0]["E"] < 5e8 and log[3][0]["d"] == 6e6  # 반대 방향 재평가(스텐실 끝에 추가)
    # 열은 깨끗한 재평가 점에서: dr/du_E = (E/E0)·ln(범위비)·G (차분 오차 5% 이내). 실패 잔차(−F_exp)가 섞이면 부호부터 다르다
    exact = 5e8 / E0 * math.log(100.0) * G
    assert np.allclose(_columns(o)[:, 0], exact, rtol=0.05, atol=1e-12)
    assert o._model["frozen"] == [] and o._robust["retries"] == 1
    _drive(o, fn)
    t, J = o.best()
    assert o.suggest_stop().stop and abs(t["E"] / E0 - 1) < 1e-4 and abs(t["d"] / D0 - 1) < 1e-3 and J < 1e-4


def test_both_sides_penalized_freezes_variable_for_that_iteration():
    """d 를 움직인 점이 양쪽 다 실패 → d 열 무효(고정), E 는 계속 최적화. 실패 잔차가 열에 들어가지 않는다."""
    d_init = 6e6

    def fn(t):
        return _failed() if abs(t["d"] - d_init) > 1.0 else _ok(t)

    o = LeastSquares({})
    o.setup(SP_WIDE, 0, [{"E": 5e8, "d": d_init}])
    log = _drive(o, fn, n_max=5)  # 중심, E+, d+(실패), d−(실패), 시험점
    assert [oc.penalized for _, oc in log[:4]] == [False, False, True, True]
    assert o._model["frozen"] == [1] and not np.any(_columns(o)[:, 1])
    assert log[4][0]["d"] == d_init and log[4][0]["E"] > 5e8  # 시험점은 d 고정, E 만 이동
    _drive(o, fn)
    t, _ = o.best()
    assert o.suggest_stop().stop and t["d"] == d_init
    # d 고정 조건의 최적 E: min ‖(E/E0−1)G + (d−D0)/1e7·G²‖
    e_opt = E0 * (1.0 - (d_init - D0) / 1e7 * float(G**2 @ G) / float(G @ G))
    assert abs(t["E"] / e_opt - 1) < 1e-4
    assert o._robust["frozen_columns"] >= 1 and o._robust["scalar_fallbacks"] == 0


def test_no_usable_column_switches_to_scalar_mode_explicitly():
    """중심만 성공하고 주변이 전부 실패 → 잔차 모드로 단계를 만들지 않고 스칼라 모드로 전환, 깨끗한 중심을 유지한 채 끝난다."""
    c0 = {"E": 5e8, "d": 6e6}

    def fn(t):
        return _ok(t) if (t["E"] == c0["E"] and t["d"] == c0["d"]) else _failed()

    o = LeastSquares({})
    o.setup(SP_WIDE, 0, [c0])
    log = _drive(o, fn, n_max=5)  # 중심 + 스텐실 2 + 반대 방향 2
    assert o._mode == "scalar" and o._robust == {"retries": 2, "frozen_columns": 0, "scalar_fallbacks": 1,
                                                 "rejected_trials": 0}
    log += _drive(o, fn)
    assert o.suggest_stop().stop and len(log) < 40
    assert o._center["u"] == [float(v) for v in o.codec.to_unit(c0)] and not o._center["bad"]
    assert o.best()[0] == c0


def test_explicit_fallback_evaluation_is_not_mixed_into_jacobian():
    """implicit 실패 뒤 explicit 폴백으로 얻은 평가(`fallback_used` > 0)는 벌점이 아니어도 열에 쓰지 않는다."""
    bias = 0.05 * G  # 폴백(다른 해석 방식)의 계통 편차

    def fn(t):
        if 5.2e8 < t["E"] < 5.3e8:  # 첫 스텐실의 +E 점만 폴백
            r = _model(t) - TRUTH + bias
            comp = {f"residual:{i:07d}": float(v) for i, v in enumerate(r)}
            return EvalOutcome(float(np.linalg.norm(r)), False, {**comp, "fallback_used": 1.0})
        return _ok(t, {"fallback_used": 0.0})

    o = LeastSquares({})
    o.setup(SP_WIDE, 0, [{"E": 5e8, "d": 6e6}])
    log = _drive(o, fn, n_max=4)
    assert log[1][1].components["fallback_used"] == 1.0 and log[3][0]["E"] < 5e8
    exact = 5e8 / E0 * math.log(100.0) * G
    assert np.allclose(_columns(o)[:, 0], exact, rtol=0.05, atol=1e-12)  # 편차 0.05·G/0.01 이 섞이면 5배 이상 틀린다
    _drive(o, fn)
    assert abs(o.best()[0]["E"] / E0 - 1) < 1e-4

    # 키 이름은 옵션 `fallback_key`
    o2 = LeastSquares({"fallback_key": "fb"})
    o2.setup(SP_WIDE, 0, [{"E": 5e8, "d": 6e6}])
    th = o2.ask(1)[0]
    o2.tell([th], [_ok(th, {"fb": 1.0})])
    o2.ask(1)  # 중심 확정 + 스텐실 계획
    assert o2._center["bad"] and o2._mode == "scalar"


def test_tainted_trial_never_replaces_clean_center():
    """벌점 시험점의 잔차 제곱합이 우연히 더 작아도(예: 범위 부족으로 잘린 곡선) 깨끗한 중심을 대체하지 않는다."""
    def fn(t):
        if t["E"] > 1.5e9:  # 참값 쪽 영역 전체가 벌점, 잔차는 0 으로 위장
            return EvalOutcome(1e-6, True, {f"residual:{i:07d}": 0.0 for i in range(len(G))})
        return _ok(t)

    o = LeastSquares({})
    o.setup(SP_WIDE, 0, [{"E": 5e8, "d": 6e6}])
    _drive(o, fn)
    assert o.suggest_stop().stop
    assert not o._center["bad"] and o.codec.from_unit(np.asarray(o._center["u"]))["E"] <= 1.5e9
    assert o._robust["rejected_trials"] >= 1


def test_penalized_center_uses_scalar_mode_then_returns_to_residual_mode():
    """출발점이 벌점이면 그 잔차로 차분하지 않고(스칼라 모드), 깨끗한 점에 닿으면 잔차 모드로 돌아와 수렴한다."""
    def fn(t):
        if t["E"] < 6e8:  # 출발점 주변은 실패 영역. 벌점 J 는 경계까지의 거리에 따라 줄어든다(범위 부족 벌점 꼴)
            return EvalOutcome(FAILED_J + math.log(6e8 / t["E"]), True,
                               {f"residual:{i:07d}": float(-v) for i, v in enumerate(TRUTH)})
        return _ok(t)

    o = LeastSquares({})
    o.setup(SP_WIDE, 0, [{"E": 5e8, "d": 6e6}])
    _drive(o, fn, n_max=2)
    assert o._mode == "scalar" and o._robust["scalar_fallbacks"] == 1 and o._center["bad"]
    _drive(o, fn)
    t, J = o.best()
    assert o._mode == "gn" and not o._center["bad"]
    assert o.suggest_stop().stop and abs(t["E"] / E0 - 1) < 1e-4 and J < 1e-4


def test_intermittent_failures_do_not_cause_false_convergence():
    """평가의 일부가 간헐적으로 실패(결정적 패턴)해도 참값으로 수렴한다."""
    state = {"n": 0}

    def fn(t):
        state["n"] += 1
        return _failed() if state["n"] % 4 == 2 else _ok(t)

    o = LeastSquares({})
    o.setup(SP_WIDE, 0, [{"E": 5e8, "d": 6e6}])
    _drive(o, fn)
    t, J = o.best()
    assert o.suggest_stop().stop and abs(t["E"] / E0 - 1) < 1e-3 and abs(t["d"] / D0 - 1) < 1e-2, (t, J, o._robust)


def test_state_roundtrip_during_retry_is_deterministic():
    """재평가 대기 중(스텐실에 반대 방향 점이 추가된 상태)에 state → JSON → restore 해도 같은 수열(O4·O5)."""
    def fn_factory():
        state = {"n": 0}

        def fn(t):
            state["n"] += 1
            return _failed() if state["n"] in (2, 3, 9) else _ok(t)
        return fn

    fa = fn_factory()
    a = LeastSquares({})
    a.setup(SP_WIDE, 3, [{"E": 5e8, "d": 6e6}])
    ref = _drive(a, fa, n_max=30)

    fb = fn_factory()
    b = LeastSquares({})
    b.setup(SP_WIDE, 3, [{"E": 5e8, "d": 6e6}])
    part = _drive(b, fb, n_max=3)  # 스텐실 2점 모두 실패 → 재평가 2점 계획됨
    snap = json.loads(json.dumps(b.state()))
    assert snap["impl"]["robust"]["retries"] == 2
    c = LeastSquares({})
    c.restore(snap)
    part += _drive(c, fb, n_max=27)
    assert [t for t, _ in part] == [t for t, _ in ref]
    assert c.state()["impl"] == a.state()["impl"]


def test_restore_accepts_1_0_0_state_without_new_keys():
    o = LeastSquares({})
    o.setup(SP_WIDE, 0, [{"E": 5e8, "d": 6e6}])
    _drive(o, _ok, n_max=4)
    st = json.loads(json.dumps(o.state()))
    for k in ("gn_off", "robust"):
        st["impl"].pop(k)
    for e in st["impl"]["plan"]:
        for k in ("bad", "var", "retry"):
            e.pop(k, None)
    st["impl"]["center"].pop("bad")
    st["impl"]["model"].pop("frozen", None)
    n = LeastSquares({})
    n.restore(st)
    _drive(n, _ok)
    assert n.suggest_stop().stop and abs(n.best()[0]["E"] / E0 - 1) < 1e-4
