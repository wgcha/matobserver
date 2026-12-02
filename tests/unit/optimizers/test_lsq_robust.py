"""lsq 강건화(설계 검토 H4): 차분 간격 물리 하한, 벌점 평가의 야코비안 격리·고정 열 처리 — 대리 평가기(순수 함수)로 검증.

대리 평가기는 엔진의 규약을 흉내 낸다: 잔차는 `residual:NNNNNNN` 키, 실패 평가는 F_sim = 0 잔차 + 벌점 J + `penalized=True`.
explicit 폴백 평가는 구분하지 않는다(사용자 결정 2026-12-02, 폴백 격리 제거): 폴백 표시(`fallback_used`)가 있어도 1.0.0과
같은 ask 수열 — 1.0.0 기준 구현(tests/fixtures/optim/lsq_ref_1_0_0.py)과 비트 단위로 비교한다.
"""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

from lsq_ref_1_0_0 import LeastSquares as LeastSquares100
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


def _thetas(log):
    return [t for t, _ in log]


# ---------------------------------------------------------------- 2. 벌점 평가 격리(폴백 평가는 1.0.0과 같이 사용)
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
    log += _drive(o, fn)
    t, _ = o.best()
    assert o.suggest_stop().stop and t["d"] == d_init
    # d 고정 조건의 최적 E: min ‖(E/E0−1)G + (d−D0)/1e7·G²‖
    e_opt = E0 * (1.0 - (d_init - D0) / 1e7 * float(G**2 @ G) / float(G @ G))
    assert abs(t["E"] / e_opt - 1) < 1e-4
    assert o._robust["frozen_columns"] >= 1 and o._robust["scalar_fallbacks"] == 0
    # 고정이 끝내 풀리지 않음 → 수렴이 아니라 별도 사유(frozen)로 끝난다. 정체마다 d 만 줄인 간격으로 다시 잰다(E 열 재사용)
    assert o._stop_reason == "frozen" and o.suggest_stop().reason == "exhausted" and o.stop_detail() == "frozen"
    assert o._robust["frozen_stalls"] == o.frozen_max_stalls + 1 and len(log) < 120
    probes = [abs(th["d"] - d_init) for th, oc in log if oc.penalized]
    assert probes[-1] == pytest.approx(probes[0] / 16, rel=1e-6) and all(b <= a * (1 + 1e-9) for a, b in zip(probes, probes[1:]))


def test_no_usable_column_switches_to_scalar_mode_explicitly():
    """중심만 성공하고 주변이 전부 실패 → 잔차 모드로 단계를 만들지 않고 스칼라 모드로 전환, 깨끗한 중심을 유지한 채 끝난다."""
    c0 = {"E": 5e8, "d": 6e6}

    def fn(t):
        return _ok(t) if (t["E"] == c0["E"] and t["d"] == c0["d"]) else _failed()

    o = LeastSquares({})
    o.setup(SP_WIDE, 0, [c0])
    log = _drive(o, fn, n_max=5)  # 중심 + 스텐실 2 + 반대 방향 2
    assert o._mode == "scalar" and o._robust == {"retries": 2, "frozen_columns": 0, "frozen_stalls": 0,
                                                 "scalar_fallbacks": 1, "rejected_trials": 0}
    log += _drive(o, fn)
    assert o.suggest_stop().stop and len(log) < 40
    assert o._center["u"] == [float(v) for v in o.codec.to_unit(c0)] and not o._center["bad"]
    assert o.best()[0] == c0


def test_explicit_fallback_evaluation_is_used_like_1_0_0():
    """implicit 실패 뒤 explicit 폴백으로 얻은 평가(`fallback_used` 1, 잔차에 계통 편차)도 벌점이 아니면 다른 평가와 똑같이
    열에 쓴다 — 재평가 없음, 폴백 표시가 없는 실행·1.0.0과 같은 ask 수열(폴백 격리 제거, 사용자 결정 2026-12-02)."""
    bias = 0.05 * G  # 폴백(다른 해석 방식)의 계통 편차

    def fn_factory(flag: bool):
        def fn(t):
            if 5.2e8 < t["E"] < 5.3e8:  # 첫 스텐실의 +E 점만 폴백
                r = _model(t) - TRUTH + bias
                comp = {f"residual:{i:07d}": float(v) for i, v in enumerate(r)}
                return EvalOutcome(float(np.linalg.norm(r)), False, {**comp, **({"fallback_used": 1.0} if flag else {})})
            return _ok(t, {"fallback_used": 0.0} if flag else None)
        return fn

    runs = {}
    for key, cls, opts, flag in (("new", LeastSquares, {}, True), ("no_flag", LeastSquares, {}, False),
                                 ("old_key_option", LeastSquares, {"fallback_key": "fallback_used"}, True),
                                 ("1.0.0", LeastSquares100, {}, True)):
        o = cls(opts)
        o.setup(SP_WIDE, 0, [{"E": 5e8, "d": 6e6}])
        runs[key] = (o, _drive(o, fn_factory(flag), n_max=3))
    o, log = runs["new"]
    assert log[1][1].components["fallback_used"] == 1.0 and log[1][0]["E"] > 5e8
    assert o._robust["retries"] == 0 and o._model["frozen"] == []  # 반대 방향 재평가 없음
    col_fb = (np.asarray([v for k, v in sorted(log[1][1].components.items()) if k.startswith("residual:")])
              - np.asarray([v for k, v in sorted(log[0][1].components.items()) if k.startswith("residual:")])) \
        / (o.codec.to_unit(log[1][0])[0] - o.codec.to_unit(log[0][0])[0])
    assert np.allclose(_columns(o)[:, 0], col_fb, rtol=1e-12, atol=0.0)  # 폴백 점의 차분이 그대로 열(1.0.0과 같음)
    assert _columns(o).tolist() == runs["1.0.0"][0]._model["Jac"]
    for key in ("new", "no_flag", "old_key_option", "1.0.0"):
        o, _ = runs[key]
        runs[key] = (o, runs[key][1] + _drive(o, fn_factory(key != "no_flag")))
    for key in ("no_flag", "old_key_option", "1.0.0"):
        assert _thetas(runs[key][1]) == _thetas(runs["new"][1]), key
    o = runs["new"][0]
    assert o.suggest_stop().stop and abs(o.best()[0]["E"] / E0 - 1) < 1e-4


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
    for k in ("fd_scale", "frozen_streak", "reuse", "stop_detail"):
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


def test_restore_drops_fallback_keys_of_isolation_era_state():
    """폴백 격리가 있던 1.1.0 개발판 상태(plan `pen`·`fb`, center `fb`, robust `fallback_center_iterations`·`center_switches`)를
    복원하면 오염 표시는 벌점(`pen`)으로 되돌리고 폴백 키·집계는 버린다 → 같은 상태를 새 형식으로 복원한 것과 같은 수열."""
    n = {"k": 0}

    def fn(t):
        n["k"] += 1
        return _failed() if n["k"] == 2 else _ok(t)

    o = LeastSquares({})
    o.setup(SP_WIDE, 0, [{"E": 5e8, "d": 6e6}])
    _drive(o, fn, n_max=3)  # 중심, +E(벌점), +d → 반대 방향 재평가 1점 계획됨
    snap = json.loads(json.dumps(o.state()))
    old = json.loads(json.dumps(snap))
    for e in old["impl"]["plan"]:
        e["pen"], e["fb"] = e["bad"], True
        e["bad"] = True  # 개발판: 폴백 여부가 중심과 다르면 벌점이 아니어도 bad
    old["impl"]["center"]["fb"] = False
    old["impl"]["robust"].update({"fallback_center_iterations": 3, "center_switches": 1})
    ref, dev = LeastSquares({}), LeastSquares({})
    ref.restore(snap)
    dev.restore(old)
    assert dev.state()["impl"] == ref.state()["impl"]
    assert set(dev._robust) == {"retries", "frozen_columns", "frozen_stalls", "scalar_fallbacks", "rejected_trials"}
    assert any(e["bad"] for e in dev._plan) and not all(e["bad"] for e in dev._plan)  # 벌점 점만 bad
    assert _thetas(_drive(dev, _ok)) == _thetas(_drive(ref, _ok))


# ---------------------------------------------------------------- 3. 폴백 레시피·고정 열 처리 (I2)
_RNG6 = np.random.default_rng(0)
B6 = _RNG6.normal(size=(12, 6))
X6 = _RNG6.uniform(0.2, 0.8, 6)
SP6 = ParamSpace(tuple(ParamSpec(f"x{i}", "1", 0.0, 1.0, None, "linear", "elastic") for i in range(6)))


def _quad6(flag):
    """6변수 linear [0,1], r = B(x−x*) + 0.2(B(x−x*))², J = ‖r‖². `flag`: 모든 평가의 fallback_used(None = 키 없음)."""
    def fn(t):
        z = B6 @ (np.array([t[f"x{i}"] for i in range(6)]) - X6)
        r = z + 0.2 * z * z
        comp = {f"residual:{i:07d}": float(v) for i, v in enumerate(r)}
        if flag is not None:
            comp["fallback_used"] = flag
        return EvalOutcome(float(r @ r), False, comp)
    return fn


def test_all_fallback_recipe_runs_like_1_0_0():
    """I2(a): implicit 이 늘 실패해 모든 평가가 explicit 폴백인 레시피 — 폴백 표시가 없는 실행·1.0.0과 같은 수열로 수렴
    (1.0.0: 42평가 J ≈ 1e-18)."""
    runs = {}
    for key, cls, flag in (("all_fb", LeastSquares, 1.0), ("clean", LeastSquares, 0.0), ("no_key", LeastSquares, None),
                           ("1.0.0", LeastSquares100, 1.0)):
        o = cls({})
        o.setup(SP6, 0, [])
        runs[key] = (o, _drive(o, _quad6(flag), n_max=300))
    o, log = runs["all_fb"]
    assert o.suggest_stop().stop and o._stop_reason == "converged"
    assert len(log) == 42 and o.best()[1] < 1e-17, (len(log), o.best()[1])
    for key in ("clean", "no_key", "1.0.0"):
        assert _thetas(log) == _thetas(runs[key][1]), key
    assert o._robust == {"retries": 0, "frozen_columns": 0, "frozen_stalls": 0, "scalar_fallbacks": 0,
                         "rejected_trials": 0}


def test_biased_fallback_region_is_used_like_1_0_0():
    """출발점 주변이 폴백 영역(E < 1.2e9, 잔차에 계통 편차 0.02·G): 폴백·implicit 평가를 섞어 1.0.0과 같은 수열로 간다."""
    def fn(t):
        if t["E"] >= 1.2e9:
            return _ok(t, {"fallback_used": 0.0})
        r = _model(t) - TRUTH + 0.02 * G
        comp = {f"residual:{i:07d}": float(v) for i, v in enumerate(r)}
        return EvalOutcome(float(np.linalg.norm(r)), False, {**comp, "fallback_used": 1.0})

    runs = {}
    for cls in (LeastSquares, LeastSquares100):
        o = cls({})
        o.setup(SP_WIDE, 0, [{"E": 5e8, "d": 6e6}])
        runs[cls.version] = (o, _drive(o, fn))
    o, log = runs["1.1.0"]
    assert _thetas(log) == _thetas(runs["1.0.0"][1])
    assert {oc.components["fallback_used"] for _, oc in log} == {0.0, 1.0}
    t, _ = o.best()
    assert o._stop_reason == "converged" and abs(t["E"] / E0 - 1) < 1e-4 and abs(t["d"] / D0 - 1) < 1e-3


def test_temporarily_blocked_variable_is_not_declared_converged():
    """I2(b): 처음 30평가 동안 d 를 움직이면 해석 실패(벌점). 고정 열이 있는 반복에서는 수렴을 선언하지 않고 d 를 다시 재어,
    막힘이 풀린 뒤 참값으로 수렴한다(수정 전: 24평가에 J 0.14로 거짓 수렴. 1.0.0: 98평가 J 4e-7)."""
    n = {"k": 0}

    def fn(t):
        n["k"] += 1
        return _failed() if (n["k"] < 30 and abs(t["d"] - 6e6) > 1.0) else _ok(t)

    o = LeastSquares({})
    o.setup(SP_WIDE, 0, [])  # 시작 E 5e8, d 6e6 (ParamSpec.initial)
    log = _drive(o, fn, n_max=300)
    t, J = o.best()
    assert o.suggest_stop().stop and o._stop_reason == "converged"
    assert J < 1e-5 and abs(t["E"] / E0 - 1) < 1e-4 and abs(t["d"] / D0 - 1) < 1e-3, (len(log), J, o._robust)
    assert 30 < len(log) <= 100 and o._robust["frozen_stalls"] >= 1
    assert o._fd_scale == [1.0, 1.0]  # 고정이 풀린 뒤 간격 배율 복귀


def test_frozen_iteration_never_counts_small_steps():
    """고정 열이 있는 반복의 작은 개선은 수렴 근거(small_steps)가 아니다 — 정체로만 센다."""
    d_init = 6e6
    o = LeastSquares({})
    o.setup(SP_WIDE, 0, [{"E": 5e8, "d": d_init}])
    seen = []

    def fn(t):
        seen.append((o._small_steps, bool(o._frozen_now())))
        return _failed() if abs(t["d"] - d_init) > 1.0 else _ok(t)

    _drive(o, fn)
    assert o._stop_reason == "frozen" and all(s == 0 for s, _ in seen)


def test_state_roundtrip_during_frozen_reprobe_is_deterministic():
    """고정 변수만 다시 재는 중(직전 열 재사용)에 state → JSON → restore 해도 같은 수열(O4·O5)."""
    d_init = 6e6

    def fn(t):
        return _failed() if abs(t["d"] - d_init) > 1.0 else _ok(t)

    a = LeastSquares({})
    a.setup(SP_WIDE, 1, [{"E": 5e8, "d": d_init}])
    ref = _drive(a, fn)
    b = LeastSquares({})
    b.setup(SP_WIDE, 1, [{"E": 5e8, "d": d_init}])
    part = []
    while not b._reuse:
        part += _drive(b, fn, n_max=1)
    snap = json.loads(json.dumps(b.state()))
    assert snap["impl"]["reuse"] == [0] and snap["impl"]["frozen_streak"] >= 1
    c = LeastSquares({})
    c.restore(snap)
    part += _drive(c, fn)
    assert [t for t, _ in part] == [t for t, _ in ref]
    assert c.state()["impl"] == a.state()["impl"]


def test_stop_detail_names_internal_reason():
    """`stop_detail()`(엔진 `stage end` 로그 전용): 끝나기 전 none, max_iter 소진 max_iter, 수렴 converged."""
    o = LeastSquares({"max_iter": 1})
    o.setup(SP_WIDE, 0, [{"E": 5e8, "d": 6e6}])
    assert o.stop_detail() == "none"
    _drive(o, _ok)
    assert o.suggest_stop().reason == "exhausted" and o.stop_detail() == "max_iter"
    o = LeastSquares({})
    o.setup(SP_WIDE, 0, [{"E": 5e8, "d": 6e6}])
    _drive(o, _ok)
    assert o.suggest_stop().reason == "converged" and o.stop_detail() == "converged"


def test_yaml_defaults_match_code_defaults():
    """`fd_step_max_unit`·`frozen_max_stalls` 배포 기본값(optim.yaml)은 코드 기본값과 같다. 폴백 키 옵션은 없다(폴백 격리 제거)."""
    from pathlib import Path

    import yaml

    import matobserver.core.types as T

    root = Path(__file__).resolve().parents[3]
    doc = yaml.safe_load((root / "config" / "plugins.d" / "optim.yaml").read_text(encoding="utf-8"))
    dflt = next(p for p in doc["plugins"] if p["type"] == "optimizer" and p["name"] == "lsq")["defaults"]
    code = LeastSquares({})
    assert dflt["fd_step_max_unit"] == code.h_max == 0.25
    assert dflt["fd_step_min_phys_rel"] == code.h_min_phys and dflt["fd_step_rel"] == code.h
    assert dflt["frozen_max_stalls"] == code.frozen_max_stalls == 8
    assert "fallback_key" not in dflt and not hasattr(code, "fallback_key") and not hasattr(T, "FALLBACK_COMPONENT_KEY")


# ---------------------------------------------------------------- 4. 폴백 패턴별 1.0.0 동등성 (설계 검토 J1, 통합 Verifier 2·3차)
def _quad_run(d, m, seed, is_fb, start=None, bias=0.0, n_max=400, cls=LeastSquares):
    """Quad(d, m, seed): x ∈ [0,1]^d linear, B ~ N(0,1)^{m×d}, x* ~ U(0.2, 0.8)^d (`default_rng(seed)` 순서), z = B(x − x*),
    r = z + 0.2z², J = ‖r‖² (`_quad6` = Quad(6,12,0)). `is_fb(x, x*, k)`(k = 0부터 센 평가 번호)가 참이면 explicit 폴백 평가:
    `fallback_used` 1, 잔차에 계통 편차 bias·(0…1 선형). `start`: ParamSpec.initial(None 이면 범위 중앙 0.5).
    반환: (최적화기, ask 수열, 최종 중심의 참 J(편차 없는 ‖r‖²), 최종 중심 − x*)."""
    rng = np.random.default_rng(seed)
    B, xs = rng.normal(size=(m, d)), rng.uniform(0.2, 0.8, d)
    ramp = np.linspace(0.0, 1.0, m)
    sp = ParamSpace(tuple(ParamSpec(f"x{i}", "1", 0.0, 1.0, None if start is None else float(start(xs)[i]), "linear",
                                    "elastic") for i in range(d)))

    def true_r(x):
        z = B @ (x - xs)
        return z + 0.2 * z * z

    k = {"n": 0}

    def fn(t):
        x = np.array([t[f"x{i}"] for i in range(d)])
        fb = bool(is_fb(x, xs, k["n"]))
        k["n"] += 1
        r = true_r(x) + (bias * ramp if fb else 0.0)
        comp = {f"residual:{i:07d}": float(v) for i, v in enumerate(r)}
        return EvalOutcome(float(r @ r), False, {**comp, "fallback_used": float(fb)})

    o = cls({})
    o.setup(sp, 0, [])
    log = _drive(o, fn, n_max=n_max)
    c = o.codec.from_unit(np.asarray(o._center["u"]))
    xc = np.array([c[f"x{i}"] for i in range(d)])
    rc = true_r(xc)
    return o, _thetas(log), float(rc @ rc), xc - xs


def _vs_1_0_0(*args, **kw):
    """같은 Quad·폴백 패턴을 1.1.0과 1.0.0으로 돌려 ask 수열(비트 단위)·종료 사유·최종 중심이 같음을 확인한다."""
    o, seq, j, dx = _quad_run(*args, **kw)
    o0, seq0, j0, dx0 = _quad_run(*args, cls=LeastSquares100, **kw)
    assert seq == seq0 and o._stop_reason == o0._stop_reason and j == j0 and np.array_equal(dx, dx0), \
        (len(seq), len(seq0), j, j0, o._stop_reason, o0._stop_reason)
    return o, len(seq), j, dx


def _space_fb(x, xs, k):  # x₀ > x*₀ − 0.1 이면 implicit 실패 → 폴백(최적점이 폴백 영역 안)
    return x[0] > xs[0] - 0.1


def _start_left(xs):  # 출발 x₀ = x*₀ − 0.35(implicit 영역), 나머지 0.5
    return np.r_[xs[0] - 0.35, np.full(len(xs) - 1, 0.5)]


@pytest.mark.parametrize("d,m,seed,n_ref,j_ref", [(3, 12, 2, 20, 4.8e-15), (2, 10, 1, 12, 1.8e-14), (6, 12, 0, 42, 1.7e-15)])
def test_optimum_inside_fallback_region_is_reached_from_implicit_start(d, m, seed, n_ref, j_ref):
    """J1(2차 재현): 최적점이 폴백 영역(편차 없음) 안, 출발점은 implicit → 1.0.0과 같은 수열(n_ref·j_ref = 1.0.0)."""
    o, n, j, dx = _vs_1_0_0(d, m, seed, _space_fb, start=_start_left)
    assert o._stop_reason == "converged" and n == n_ref and j <= 10.0 * j_ref and np.max(np.abs(dx)) < 1e-5, (n, j, dx)


@pytest.mark.parametrize("d,m,seed,n_ref,j_ref", [(3, 12, 2, 24, 2.0e-3), (2, 10, 1, 18, 1.8e-3), (6, 12, 0, 41, 8.0e-3)])
def test_biased_fallback_region_matches_1_0_0(d, m, seed, n_ref, j_ref):
    """J1(2차 재현), 폴백 편차 있음(잔차에 0…0.05 선형): 폴백 모형의 최적점까지 1.0.0과 같은 수열."""
    o, n, j, dx = _vs_1_0_0(d, m, seed, _space_fb, start=_start_left, bias=0.05)
    assert o._stop_reason == "converged" and n == n_ref and j <= 1.1 * j_ref and np.max(np.abs(dx)) < 0.03, (n, j, dx)


_FB_PATTERNS = {  # 통합 Verifier 2·3차 재현: 평가 번호 k(0부터)에 따른 시간 구간·간헐 폴백
    "window_7_28": lambda x, xs, k: 7 <= k <= 28,
    "window_8_29": lambda x, xs, k: 8 <= k <= 29,
    "window_3_12": lambda x, xs, k: 3 <= k <= 12,
    "odd": lambda x, xs, k: k % 2 == 1,
    "every_3rd": lambda x, xs, k: k % 3 == 0,
    "blocks_of_5": lambda x, xs, k: (k // 5) % 2 == 1,
}
_QUADS = [(6, 12, 0), (3, 12, 2), (2, 10, 1)]
_NO_BIAS_REF = {(6, 12, 0): (42, 1.4e-18), (3, 12, 2): (16, 1.4e-13), (2, 10, 1): (12, 8.6e-20)}  # 1.0.0, 폴백 무관


@pytest.mark.parametrize("pattern", sorted(_FB_PATTERNS))
@pytest.mark.parametrize("bias", [0.0, 0.05, -0.05])
@pytest.mark.parametrize("quad", _QUADS, ids=lambda q: "Q%d-%d-%d" % q)
def test_time_varying_and_intermittent_fallback_runs_like_1_0_0(quad, bias, pattern):
    """3차 재현(시간 구간·간헐 폴백 × 편차 0·±5%): 폴백 여부를 보지 않으므로 ask 수열이 1.0.0과 비트 단위로 같다.
    편차가 없으면 폴백 패턴과 무관하게 폴백 없는 실행과도 같다(1.0.0 평가 수·J)."""
    o, n, j, _ = _vs_1_0_0(*quad, _FB_PATTERNS[pattern], bias=bias)
    if bias == 0.0:
        n_ref, j_ref = _NO_BIAS_REF[quad]
        assert o._stop_reason == "converged" and n == n_ref and j <= 1.01 * j_ref, (n, j)


@pytest.mark.parametrize("quad, pattern, bias, n_ref, j_max", [
    # 6변수 간헐 폴백: 1.0.0 42평가 J ≈ 1e-18 (격리 1.1.0: 132–135평가, 거짓 정지 사례 있음)
    ((6, 12, 0), "odd", 0.0, 42, 1e-17),
    # 시간 구간 + 편차 5%, 창 7–28: 1.0.0 56평가 8.5e-15 (격리 1.1.0: 69평가 J 8.0e-3)
    ((6, 12, 0), "window_7_28", 0.05, 56, 1e-14),
    ((6, 12, 0), "window_7_28", -0.05, 56, 2e-13),
    # 창 3–12 + 편차 5%: 1.0.0 42평가 1.6e-14 (격리 1.1.0: 118평가 frozen J 0.52)
    ((6, 12, 0), "window_3_12", 0.05, 42, 1e-13),
    # 2차 재현(J1 시간 구간, 편차 없음): 1.0.0 16평가 J 1.4e-13 (시험점 거절 1.1.0: 23평가 J 2.9e-3)
    ((3, 12, 2), "window_8_29", 0.0, 16, 1.4e-12),
])
def test_third_verifier_regressions_are_gone(quad, pattern, bias, n_ref, j_max):
    o, n, j, _ = _vs_1_0_0(*quad, _FB_PATTERNS[pattern], bias=bias)
    assert o._stop_reason == "converged" and n == n_ref and j <= j_max, (n, j, o._robust)
