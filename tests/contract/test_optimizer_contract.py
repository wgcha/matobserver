"""Optimizer 계약 테스트 O1–O13 (plugins.md §5.1) — 레지스트리 enabled 구현마다 매개변수화. 소유: Impl-Optim.

O11–O13은 `lsq` 1.1.0 전용 항목이라 레지스트리의 `lsq`로만 돈다(`make_lsq`). O12·O13의 평가 분류(중심·차분점·재평가·시험점)는 `lsq`의
`state()["impl"]`(JSON)로 읽는다 — 계약이 `diagnostics()` 이름 대응을 `state()["impl"]`로 정하므로 같은 상태를 근거로 쓴다.
"""

from __future__ import annotations

import importlib.util
import json
import math
from pathlib import Path

import numpy as np

import pytest

from matobserver.core.types import Constraint, EvalOutcome, ParamSpace, ParamSpec

PLUGIN_TYPE = "optimizer"


def _space(constrained: bool = False) -> ParamSpace:
    ps = (ParamSpec("a", "1", -1.0, 2.0, None, "linear", "plastic"),
          ParamSpec("b", "Pa", 1e6, 1e12, None, "log", "plastic"))
    cons = (Constraint("linear_le", ("a",), (1.0,), 1.5),) if constrained else ()
    return ParamSpace(ps, cons)


def _quad(t) -> float:
    return (t["a"] - 0.7) ** 2 + 0.5 * (math.log10(t["b"]) - 8.2) ** 2


def _ok(space: ParamSpace, t) -> bool:
    for p in space.params:
        if not (p.lower <= t[p.name] <= p.upper):
            return False
    for c in space.constraints:
        if sum(k * t[n] for k, n in zip(c.coeffs, c.params)) > c.bound + 1e-12:
            return False
    return True


def test_o1_bounds_and_constraints(make_plugin):
    sp = _space(constrained=True)
    opt = make_plugin({})
    opt.setup(sp, 1, [{"a": 0.0, "b": 1e9}])
    pts = []
    for _ in range(40):  # 최적화 경로(tell 포함)
        th = opt.ask(1)
        pts += th
        opt.tell(th, [EvalOutcome(_quad(th[0]), False)])
    while len(pts) < 1000:  # tell 없이 연속 ask (표본기·상태 기계)
        pts += opt.ask(min(opt.max_batch, 1000 - len(pts)))
    assert len(pts) == 1000
    assert sum(not _ok(sp, t) for t in pts) == 0


def test_o2_initial_points_first(make_plugin):
    init = [{"a": 0.123456789, "b": 3.3e8}, {"a": -0.5, "b": 2.0e10}]
    opt = make_plugin({})
    opt.setup(_space(), 3, init)
    got = [opt.ask(1)[0] for _ in init]
    assert got == init


def test_o3_penalized_and_huge_J(make_plugin):
    opt = make_plugin({})
    opt.setup(_space(), 5, [])
    for i in range(25):
        th = opt.ask(1)
        J = 1e30 if i % 3 == 0 else _quad(th[0])
        opt.tell(th, [EvalOutcome(J, i % 3 == 0, {"x": 1.0})])
    assert opt.best() is not None


def _sequence(make_plugin, seed: int, n: int = 20):
    opt = make_plugin({})
    opt.setup(_space(), seed, [])
    out = []
    for _ in range(n):
        th = opt.ask(1)
        out.append(th[0])
        opt.tell(th, [EvalOutcome(_quad(th[0]), False)])
    return out


def test_o4_determinism(make_plugin):
    assert _sequence(make_plugin, 11) == _sequence(make_plugin, 11)


def test_o5_state_restore(make_plugin):
    a = make_plugin({})
    a.setup(_space(), 7, [{"a": 0.0, "b": 1e9}])
    for _ in range(9):
        th = a.ask(1)
        a.tell(th, [EvalOutcome(_quad(th[0]), False)])
    st = json.loads(json.dumps(a.state()))
    b = make_plugin({})
    b.setup(_space(), 999, [])
    b.restore(st)
    for _ in range(5):
        ta, tb = a.ask(1), b.ask(1)
        assert ta == tb
        a.tell(ta, [EvalOutcome(_quad(ta[0]), False)])
        b.tell(tb, [EvalOutcome(_quad(tb[0]), False)])


def _converge(make_plugin, plugin_name, space, f, init):
    budget = {"bo": 40, "lsq": 20}.get(plugin_name)
    if budget is None:
        pytest.skip(f"{plugin_name}: 수렴 기준 없음(시험용 최적화기)")
    opt = make_plugin({})
    opt.setup(space, 2026, [init])
    best = math.inf
    for _ in range(budget):
        if opt.suggest_stop().stop:
            break
        th = opt.ask(1)
        J = f(th[0])
        best = min(best, J)
        opt.tell(th, [EvalOutcome(J, False)])
    return best


def test_o6_quadratic_convergence(make_plugin, plugin_name):
    sp = ParamSpace((ParamSpec("a", "1", -1.0, 2.0, None, "linear", "plastic"),
                     ParamSpec("c", "1", 0.0, 10.0, None, "linear", "plastic")))
    best = _converge(make_plugin, plugin_name, sp, lambda t: (t["a"] - 0.7) ** 2 + 0.3 * (t["c"] / 10 - 0.35) ** 2,
                     {"a": 0.0, "c": 5.0})
    assert best < 1e-3


def test_o7_log_scale_normalization(make_plugin, plugin_name):
    best = _converge(make_plugin, plugin_name, _space(), _quad, {"a": 0.0, "b": 1e9})
    assert best < 1e-3


def test_o8_max_batch(make_plugin):
    opt = make_plugin({})
    opt.setup(_space(), 1, [])
    with pytest.raises(ValueError):
        opt.ask(opt.max_batch + 1)


def test_o9_residual_components(make_plugin, plugin_name):
    """(1.1) components 의 residual: 키가 있으면 사용(lsq), 없으면 스칼라 모드. 다른 최적화기는 무시해도 예외 없음."""
    sp = _space()
    g = np.linspace(0, 1, 30)
    for with_r in (True, False):
        opt = make_plugin({})
        opt.setup(sp, 4, [{"a": 0.0, "b": 1e9}])
        best = math.inf
        for _ in range(30):
            if opt.suggest_stop().stop:
                break
            th = opt.ask(1)[0]
            r = (th["a"] - 0.7) * g + (math.log10(th["b"]) - 8.2) * g**2
            J = float(np.linalg.norm(r))
            comp = {f"residual:{i:07d}": float(v) for i, v in enumerate(r)} if with_r else {}
            opt.tell([th], [EvalOutcome(J, False, comp)])
            best = min(best, J)
        if plugin_name == "lsq":
            assert best < 1e-3


# ================================================================ (1.7) O10–O13
_LSQ_DIAG_KEYS = ("iterations", "retries", "frozen_columns", "frozen_stalls", "scalar_fallbacks", "rejected_trials",
                  "final_radius", "degraded")
_LSQ_DETAILS = {"converged": {"small_steps", "radius_collapsed", "zero_gradient", "all_at_bounds", "no_trial_point",
                              "zero_objective", "no_variables"},
                "exhausted": {"max_iter", "frozen"}}
_COUNTERS = ("retries", "frozen_columns", "frozen_stalls", "scalar_fallbacks", "rejected_trials")
_REF_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "optim"
PEN_J = 1e3  # 벌점 평가의 J(엔진의 실패 벌점 꼴: 상수)


@pytest.fixture
def make_lsq(registry):
    """O11–O13(`lsq` 1.1.0 전용 항목): 레지스트리의 `lsq`(defaults ← options 병합). 다른 최적화기로 매개변수화하지 않는다."""
    if "lsq" not in registry.names(PLUGIN_TYPE, enabled_only=True):
        pytest.skip("lsq 비활성")

    def _make(options=None):
        return registry.create(PLUGIN_TYPE, "lsq", options)

    return _make


def _load_ref(stem: str):
    """tests/fixtures/optim 의 기준 구현(레지스트리 밖)을 이 모듈 전용 이름으로 읽는다."""
    spec = importlib.util.spec_from_file_location(f"_o_contract_{stem}", _REF_DIR / f"{stem}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.LeastSquares


def _comp(r) -> dict[str, float]:
    return {f"residual:{i:07d}": float(v) for i, v in enumerate(r)}


def _drive(opt, fn, n_max=2000):
    """ask/tell 루프. fn(theta, k) → EvalOutcome. 반환: [(theta, outcome)]."""
    log = []
    while not opt.suggest_stop().stop and len(log) < n_max:
        th = opt.ask(1)[0]
        oc = fn(th, len(log))
        opt.tell([th], [oc])
        log.append((th, oc))
    return log


def _quad_problem(d: int, m: int, seed: int, initial=None):
    """Quad(d, m, seed): x ∈ [0,1]^d linear(단위 좌표 = 물리값), B ~ N(0,1)^{m×d}, x* ~ U(0.2, 0.8)^d, z = B(x − x*),
    r = z + 0.2z². 반환: (공간, 잔차 함수, x*)."""
    rng = np.random.default_rng(seed)
    B, xs = rng.normal(size=(m, d)), rng.uniform(0.2, 0.8, d)
    init = initial(xs) if initial is not None else [None] * d
    sp = ParamSpace(tuple(ParamSpec(f"x{i}", "1", 0.0, 1.0, init[i], "linear", "elastic") for i in range(d)))

    def resid(th):
        z = B @ (np.array([th[f"x{i}"] for i in range(d)]) - xs)
        return z + 0.2 * z * z

    return sp, resid, xs


# ---------------------------------------------------------------- O10
@pytest.mark.parametrize("with_r", [True, False], ids=["residual", "scalar"])
def test_o10_penalized_mix_detail_and_diagnostics(make_plugin, plugin_name, with_r):
    """벌점 평가(연속 실패·0 잔차·큰 J)가 섞여도 예외 없음. `suggest_stop().detail`은 늘 문자열, `diagnostics()`가 있으면
    매 평가 뒤 JSON 직렬화 가능(왕복 동일). lsq: 키 8개, 멈췄으면 detail이 reason의 어휘, 아니면 빈 문자열."""
    g = np.linspace(0, 1, 12)
    opt = make_plugin({})
    opt.setup(_space(), 9, [{"a": 0.0, "b": 1e9}])
    diag = getattr(opt, "diagnostics", None)
    for i in range(40):
        sig = opt.suggest_stop()
        assert isinstance(sig.detail, str)
        if sig.stop:
            break
        th = opt.ask(1)[0]
        pen = i % 5 in (2, 3)
        r = np.zeros_like(g) if pen else (th["a"] - 0.7) * g + (math.log10(th["b"]) - 8.2) * g**2
        opt.tell([th], [EvalOutcome(1e6 if pen else float(r @ r), pen, _comp(r) if with_r else {})])
        if callable(diag):
            dg = diag()
            assert json.loads(json.dumps(dg)) == dg
    sig = opt.suggest_stop()
    assert isinstance(sig.detail, str)
    if plugin_name == "lsq":
        dg = opt.diagnostics()
        assert tuple(dg) == _LSQ_DIAG_KEYS
        assert sig.detail in _LSQ_DETAILS[sig.reason] if sig.stop else sig.detail == ""


# ---------------------------------------------------------------- O11
_E1 = 2.25e9
_SP_O11 = ParamSpace((ParamSpec("E", "Pa", _E1 * 0.95, _E1 * 1.05, _E1, "log", "elastic"),
                      ParamSpec("d", "Pa", 0.0, 1e7, 6e6, "linear", "plastic"),
                      ParamSpec("w", "Pa", 1e8, 1e10, 5e8, "log", "elastic")))
_G20 = np.linspace(0, 1, 20)


def _unit(p: ParamSpec, v: float) -> float:
    if p.scale == "log":
        return (math.log(v) - math.log(p.lower)) / (math.log(p.upper) - math.log(p.lower))
    return (v - p.lower) / (p.upper - p.lower)


def _o11_outcome(with_r):
    def fn(th, k=0):
        r = (th["E"] / 2.3e9 - 1.0) * _G20 + (th["d"] / 1e7 - 0.4) * _G20**2 + math.log(th["w"] / 7e8) * _G20**3
        return EvalOutcome(float(r @ r), False, _comp(r) if with_r else {})
    return fn


@pytest.mark.parametrize("with_r", [True, False], ids=["residual", "scalar"])
def test_o11_fd_step_floor(make_lsq, with_r):
    """범위 [E₁·0.95, E₁·1.05] log 변수의 첫 스텐실 물리 상대 간격 ≥ 0.01·(1 − 1e-9), 넓은 변수(linear·log)는 단위 간격
    `fd_step_rel`(0.01) 그대로. `fd_step_min_phys_rel = 0`이면 1.0.0과 같은 ask 수열(비트 동일), 기본값이면 다르다."""
    fn = _o11_outcome(with_r)
    opt = make_lsq({})
    opt.setup(_SP_O11, 0, [])
    c = opt.ask(1)[0]
    opt.tell([c], [fn(c)])
    moved: dict[str, list[float]] = {}
    for _ in range(3 if with_r else 6):  # 잔차 모드 전진 차분 d점, 스칼라 모드 변수마다 2점
        th = opt.ask(1)[0]
        opt.tell([th], [fn(th)])
        diff = [n for n in th if th[n] != c[n]]
        assert len(diff) == 1, diff
        moved.setdefault(diff[0], []).append(th[diff[0]])
    assert set(moved) == {"E", "d", "w"}
    for v in moved["E"]:
        assert max(v / c["E"], c["E"] / v) - 1.0 >= 0.01 * (1.0 - 1e-9), v / c["E"]
    for p in _SP_O11.params[1:]:
        for v in moved[p.name]:
            assert abs(abs(_unit(p, v) - _unit(p, c[p.name])) - 0.01) <= 1e-9, (p.name, v)

    ref_cls = _load_ref("lsq_ref_1_0_0")
    seqs = {}
    for key, opts in (("floor0", {"fd_step_min_phys_rel": 0.0}), ("default", {})):
        o = make_lsq(opts)
        o.setup(_SP_O11, 0, [])
        seqs[key] = [t for t, _ in _drive(o, fn, n_max=300)]
        if key == "floor0":
            ref = ref_cls(dict(o.options))
            ref.setup(_SP_O11, 0, [])
            seqs["1.0.0"] = [t for t, _ in _drive(ref, fn, n_max=300)]
    assert seqs["floor0"] == seqs["1.0.0"] and len(seqs["floor0"]) > 10
    assert seqs["default"] != seqs["1.0.0"]  # 하한이 실제로 간격을 바꾼다(E ±5%)


# ---------------------------------------------------------------- O12
def _run_events(opt, resid, inject, pen_outcome=None, n_max=3000):
    """ask/tell 루프 + 평가 분류. 각 평가를 묻은 직후 `state()["impl"]`에서 그 점의 계획 항목(단계 phase·잔차/스칼라
    mode·변수 var·재평가 retry·중심)을 읽고, `inject(rec)`가 참이면 벌점 평가(기본: J = PEN_J, 0 잔차)로 답한다."""
    ev = []
    while len(ev) < n_max and not opt.suggest_stop().stop:
        th = opt.ask(1)[0]
        st = opt.state()["impl"]
        plan = st["plan"]
        idx = next(k for k, e in enumerate(plan) if e["asked"] and e["J"] is None and e["theta"] == th)
        e = plan[idx]
        rec = {"theta": th, "u": list(e["u"]), "kind": st["phase"], "mode": st["mode"], "idx": idx, "n_plan": len(plan),
               "var": e["var"], "retry": bool(e["retry"]), "center": None if st["center"] is None else dict(st["center"]),
               "model": st["model"], "diag": opt.diagnostics()}
        pen = bool(inject(rec))
        r = resid(th)
        if pen:
            oc = pen_outcome(th) if pen_outcome is not None else EvalOutcome(PEN_J, True, _comp(np.zeros_like(r)))
        else:
            oc = EvalOutcome(float(r @ r), False, _comp(r))
        opt.tell([th], [oc])
        rec.update(pen=pen, J=oc.J, r=np.asarray([v for _, v in sorted(oc.components.items())]))
        ev.append(rec)
    return ev


def _groups(ev):
    """같은 계획끼리 묶는다: 차분 라운드(stencil — 재평가 포함)·시험점 묶음(trial). 계획의 첫 항목(idx 0)이 새 묶음."""
    out = []
    for e in ev:
        if e["kind"] == "center":
            out.append({"kind": "center", "ev": [e]})
            continue
        if e["idx"] == 0 or out[-1]["kind"] != e["kind"]:
            out.append({"kind": e["kind"], "mode": e["mode"], "center": e["center"], "ev": [], "n_plan": e["n_plan"]})
        out[-1]["ev"].append(e)
        out[-1]["n_plan"] = e["n_plan"]
    return out


def _expected_counters(opt, ev, d):
    """주입 기록만으로 계약(plugins.md §4.1 「스텐실 격리」·「시험점」·「고정 열이 있는 반복」)대로 기대 카운터를 센다.
    동시에 벌점 점이 야코비안 열에 쓰이지 않았는지(열 = 깨끗한 점의 차분, 고정 열 = 0, 재측정 라운드의 나머지 열 =
    직전 열) 확인한다."""
    ftol, xtol = opt.ftol, opt.xtol
    gs = _groups(ev)
    by_u = {}
    for e in ev:
        by_u.setdefault(tuple(e["u"]), e)
    exp = dict.fromkeys(_COUNTERS, 0)
    cur_frozen = None  # 이번 반복 잔차 모형의 고정 열(None = 스칼라 반복)
    prev_jac = None
    last_small_stall = False
    for gi, g in enumerate(gs):
        if g["kind"] == "center":
            continue
        nxt = gs[gi + 1] if gi + 1 < len(gs) else None
        c = np.asarray(g["center"]["u"])
        ce = by_u[tuple(g["center"]["u"])]
        if g["kind"] == "stencil":
            last_small_stall = False
            if g["mode"] == "scalar":  # 벌점 중심 또는 직전 라운드에 쓸 열이 없음 → 이 반복만 스칼라
                exp["scalar_fallbacks"] += 1
                cur_frozen = None
                continue
            base = [e for e in g["ev"] if not e["retry"]]
            probed = [e["var"] for e in base]
            reused = sorted(set(range(d)) - set(probed))
            if reused:  # 같은 중심에서 고정 변수만 다시 재는 라운드 = 시험점을 채택하지 못한 정체 1회 뒤
                exp["frozen_stalls"] += 1
                assert g["center"]["u"] == gs[gi - 1]["center"]["u"]  # 같은 중심(직전 시험점 묶음·라운드와 같다)
            frozen, clean = [], {}
            for s in base:
                i = s["var"]
                rts = [e for e in g["ev"] if e["retry"] and e["var"] == i]
                if not s["pen"]:
                    assert not rts
                    clean[i] = s
                    continue
                mirror = 2.0 * c[i] - s["u"][i]
                assert len(rts) == (1 if -1e-12 <= mirror <= 1.0 + 1e-12 else 0), (i, mirror)  # 반대 방향 1회
                if rts:
                    assert abs(rts[0]["u"][i] - mirror) <= 1e-12 and rts[0]["u"][:i] + rts[0]["u"][i + 1:] == \
                        s["u"][:i] + s["u"][i + 1:]
                exp["retries"] += len(rts)
                if rts and not rts[0]["pen"]:
                    clean[i] = rts[0]
                else:
                    frozen.append(i)
            if len(frozen) == len(probed) and not reused:  # 쓸 수 있는 열 없음 → 같은 중심의 스칼라 라운드
                assert nxt["kind"] == "stencil" and nxt["mode"] == "scalar" and nxt["center"]["u"] == g["center"]["u"]
                cur_frozen = None
                continue
            exp["frozen_columns"] += len(frozen)
            cur_frozen = sorted(frozen)
            model = nxt["ev"][0]["model"] if nxt is not None else opt.state()["impl"]["model"]
            assert model["kind"] == "gn" and model["frozen"] == cur_frozen
            jac = np.asarray(model["Jac"])
            for i in range(d):
                if i in frozen:
                    assert not np.any(jac[:, i])
                elif i in clean:
                    p = clean[i]
                    assert np.array_equal(jac[:, i], (p["r"] - ce["r"]) / (p["u"][i] - c[i])), i
                else:
                    assert np.array_equal(jac[:, i], prev_jac[:, i]), i
            prev_jac = jac
            continue
        # 시험점 묶음(중간에 끊긴 묶음은 최적화기도 아직 판정하지 않았다)
        if len(g["ev"]) < g["n_plan"]:
            continue
        guard = not g["center"]["bad"]
        gn = g["mode"] == "gn" and cur_frozen is not None

        def obj(e, gn=gn):
            return float(e["r"] @ e["r"]) if gn else e["J"]

        if guard and all(e["pen"] for e in g["ev"]):
            exp["rejected_trials"] += 1
        f = [math.inf if (guard and e["pen"]) else obj(e) for e in g["ev"]]
        k = int(np.argmin(f))
        f_new, f_old = f[k], obj(ce)
        last_small_stall = False
        if f_new < f_old:  # 채택
            if nxt is not None:
                assert nxt["ev"][0]["center"]["u"] == g["ev"][k]["u"]
            step = float(np.linalg.norm(np.asarray(g["ev"][k]["u"]) - c))
            rel = (f_old - f_new) / max(abs(f_old), 1e-300)
            if f_new > 1e-28 and gn and cur_frozen and (rel < ftol or step < xtol):  # 고정 반복의 작은 단계 = 정체
                exp["frozen_stalls"] += 1
                last_small_stall = True
    sig = opt.suggest_stop()
    if sig.stop and sig.detail == "frozen" and not last_small_stall:
        exp["frozen_stalls"] += 1  # 마지막 정체(재측정 없이 종료)
    return exp


def _check_counters(opt, ev, d):
    exp = _expected_counters(opt, ev, d)
    dg = opt.diagnostics()
    assert {k: dg[k] for k in _COUNTERS} == exp
    st = opt.state()["impl"]
    assert dg["iterations"] == st["iter"] and dg["final_radius"] == st["radius"]
    assert {k: dg[k] for k in _COUNTERS} == {k: st["robust"][k] for k in _COUNTERS}
    # degraded 정의(§4.1 표, 종료 시점 상태): (i) frozen, (ii) 마지막 반복이 스칼라 전환이거나 마지막 야코비안에 고정 열,
    # 단 zero_objective는 거짓. 누적 카운터는 판정에 쓰지 않는다
    sig = opt.suggest_stop()
    detail = sig.detail if sig.stop else ""
    last_frozen = bool(st["model"] and st["model"]["kind"] == "gn" and st["model"]["frozen"])
    last_scalar = st["mode"] == "scalar" and not st["gn_off"]
    assert dg["degraded"] == (detail != "zero_objective" and (detail == "frozen" or last_scalar or last_frozen))
    return dg


_O12_QUADS = [(2, 10, 1), (3, 12, 2), (4, 12, 3)]


@pytest.mark.parametrize("quad", _O12_QUADS, ids=lambda q: "Q{}-{}-{}".format(*q))
def test_o12_penalty_isolation_counters_and_convergence(make_lsq, quad):
    """스텐실 점의 30%를 벌점(+ 0 잔차)으로 주입(주입 난수 12가지): 벌점 점은 야코비안 열에 쓰이지 않고 `diagnostics()`
    카운터가 주입 기록과 일치, 주입 없는 경우의 최적점에 도달(‖r‖² ≤ 1e-6 × 초기값, 주입 없는 평가 수의 4배 이내)하고
    회복해 수렴했으므로 `degraded = false`(종료 시점 판정 — 누적 카운터는 판정에 쓰지 않는다, 12-03).
    주입이 없으면 같은 seed·같은 응답 → 같은 수열."""
    d = quad[0]
    sp, resid, _ = _quad_problem(*quad)
    runs = []
    for _ in range(2):
        o = make_lsq({})
        o.setup(sp, 0, [])
        runs.append(_run_events(o, resid, lambda e: False))
    assert [e["theta"] for e in runs[0]] == [e["theta"] for e in runs[1]]
    n_clean = len(runs[0])
    f0 = float(runs[0][0]["r"] @ runs[0][0]["r"])
    seen = dict.fromkeys(_COUNTERS, 0)
    for iseed in range(12):
        rng = np.random.default_rng(iseed)
        o = make_lsq({})
        o.setup(sp, 0, [])
        ev = _run_events(o, resid, lambda e, rng=rng: e["kind"] == "stencil" and rng.random() < 0.3)
        assert o.suggest_stop().stop and o.suggest_stop().reason == "converged"
        dg = _check_counters(o, ev, d)
        assert not dg["degraded"], (iseed, dg)
        for k in _COUNTERS:
            seen[k] += dg[k]
        hit = next((k + 1 for k, e in enumerate(ev) if not e["pen"] and float(e["r"] @ e["r"]) <= 1e-6 * f0), None)
        assert hit is not None and hit <= 4 * n_clean, (iseed, hit, n_clean, dg)
    # 재평가·고정 열·정체가 모두 실제로 일어났다(시험점은 주입하지 않았으므로 거절 0)
    assert seen["retries"] > 0 and seen["frozen_columns"] > 0 and seen["frozen_stalls"] > 0
    assert seen["rejected_trials"] == 0


def test_o12_rejected_trials_counted_per_batch(make_lsq):
    """시험점도 30% 벌점: 깨끗한 중심에서 한 번에 낸 시험점 묶음이 모두 벌점이면 묶음마다 `rejected_trials` + 1. 끝날 때
    깨끗한 야코비안이면 거절 이력이 있어도 `degraded = false`."""
    seen = 0
    for quad in _O12_QUADS:
        sp, resid, _ = _quad_problem(*quad)
        for iseed in range(4):
            rng = np.random.default_rng(100 + iseed)
            o = make_lsq({})
            o.setup(sp, 0, [])
            ev = _run_events(o, resid, lambda e, rng=rng: e["kind"] in ("stencil", "trial") and rng.random() < 0.3)
            dg = _check_counters(o, ev, quad[0])
            assert not dg["degraded"], (quad, iseed, dg)
            seen += dg["rejected_trials"]
    assert seen > 0


def test_o12_no_usable_column_switches_to_scalar(make_lsq):
    """첫 중심 주변의 차분점(재평가 포함)이 모두 벌점 → 그 반복만 스칼라 모드(`scalar_fallbacks` 1), 열은 만들지 않는다.
    그 스칼라 반복에서 끝나면(마지막 반복이 스칼라 전환) `degraded = true`.

    그 중심의 시험점도 벌점으로 답한다(깨끗한 중심이므로 묶음마다 `rejected_trials` + 1). 차분점 J가 모두 같은 벌점이면
    d = 3 완전 이차 모형은 정확히 특이(곡률 0 방향 (1, 1, 1), 기울기 0)라 시험점 방향이 반올림 잡음이다 — numpy·BLAS
    판(예: py3.11의 numpy 2.4)에 따라 깨끗한 시험점이 우연히 채택되면 스칼라 반복에서 끝나지 않는다. 시험점을 벌점으로
    두면 어느 환경에서도 그 스칼라 반복에서 끝난다(시험점 없음 또는 반경 붕괴)."""
    for quad in _O12_QUADS:
        sp, resid, _ = _quad_problem(*quad)
        o = make_lsq({})
        o.setup(sp, 0, [])
        c0 = [0.5] * quad[0]
        ev = _run_events(o, resid, lambda e, c0=c0: e["kind"] in ("stencil", "trial") and e["center"]["u"] == c0)
        dg = _check_counters(o, ev, quad[0])
        assert dg["scalar_fallbacks"] == 1 and dg["retries"] == quad[0] and dg["frozen_columns"] == 0
        assert o.suggest_stop().stop and o.state()["impl"]["mode"] == "scalar" and dg["degraded"]


def test_o12_penalized_center_accepts_penalized_trial(make_lsq):
    """벌점 중심: 출발점이 벌점 영역(x₀ < x*₀ − 0.15, 벌점 J는 경계 쪽으로 줄어든다)이면 스칼라 모드로 돌고, 벌점 시험점도
    J 비교로 채택될 수 있으며 그때 `rejected_trials`는 늘지 않는다. 깨끗한 영역에 닿으면 최적점에 도달(`degraded = false`).
    벌점 중심의 스칼라 반복 중에 단계가 끝나면(엔진 예산) `degraded = true`."""
    for quad in _O12_QUADS:
        _, m = quad[0], quad[1]
        sp, resid, xs = _quad_problem(*quad, initial=lambda xs: [max(0.0, xs[0] - 0.5)] + [None] * (len(xs) - 1))
        b = xs[0] - 0.15

        def pen_out(th, b=b, m=m):
            return EvalOutcome(PEN_J + 100.0 * (b - th["x0"]), True, _comp(np.zeros(m)))

        o = make_lsq({})
        o.setup(sp, 0, [])
        ev = _run_events(o, resid, lambda e, b=b: e["theta"]["x0"] < b, pen_outcome=pen_out)
        _check_counters(o, ev, quad[0])
        assert ev[0]["pen"] and o.diagnostics()["scalar_fallbacks"] >= 1
        gs = _groups(ev)
        accepted_pen = 0
        for gi, g in enumerate(gs[:-1]):
            if g["kind"] == "trial" and g["center"]["bad"] and len(g["ev"]) == g["n_plan"]:
                after = gs[gi + 1]["ev"][0]
                assert after["diag"]["rejected_trials"] == g["ev"][0]["diag"]["rejected_trials"]
                if after["center"]["u"] != g["center"]["u"] and after["center"]["bad"]:
                    accepted_pen += 1
        assert accepted_pen >= 1
        assert o.best()[1] < 1e-12 and not o.state()["impl"]["center"]["bad"] and not o.diagnostics()["degraded"]
        mid = next(e for e in ev if e["kind"] == "stencil" and e["mode"] == "scalar")  # 벌점 중심 스칼라 반복 진행 중
        assert mid["center"]["bad"] and mid["diag"]["degraded"]


_FB_PATTERNS = {  # 엔진이 explicit 폴백으로 얻은 평가: 공간 구간·시간 구간·간헐
    "space": lambda x, xs, k: x[0] > xs[0] - 0.1,
    "window_7_28": lambda x, xs, k: 7 <= k <= 28,
    "odd": lambda x, xs, k: k % 2 == 1,
}


@pytest.mark.parametrize("pattern", sorted(_FB_PATTERNS))
@pytest.mark.parametrize("bias", [0.0, 0.05, -0.05])
def test_o12_fallback_evaluations_not_distinguished(make_lsq, pattern, bias):
    """폴백 평가(벌점 없음, `fallback_used` 1, 잔차에 계통 편차)를 섞은 응답: `fd_step_min_phys_rel = 0`이면 같은 응답의
    1.0.0과 ask 수열 비트 동일, 카운터는 모두 0(폴백은 오염이 아니다)."""
    ref_cls = _load_ref("lsq_ref_1_0_0")
    for quad in ((6, 12, 0), (3, 12, 2)):
        rng = np.random.default_rng(quad[2])
        B, xs = rng.normal(size=(quad[1], quad[0])), rng.uniform(0.2, 0.8, quad[0])
        start = [xs[0] - 0.35] + [None] * (quad[0] - 1)  # implicit 쪽 출발(공간 구간 폴백이 최적점을 덮는다)
        sp = ParamSpace(tuple(ParamSpec(f"x{i}", "1", 0.0, 1.0, start[i], "linear", "elastic") for i in range(quad[0])))
        ramp = np.linspace(0.0, 1.0, quad[1])

        def fn(th, k, B=B, xs=xs, ramp=ramp, d=quad[0]):
            x = np.array([th[f"x{i}"] for i in range(d)])
            fb = bool(_FB_PATTERNS[pattern](x, xs, k))
            z = B @ (x - xs)
            r = z + 0.2 * z * z + (bias * ramp if fb else 0.0)
            return EvalOutcome(float(r @ r), False, {**_comp(r), "fallback_used": float(fb)})

        o = make_lsq({"fd_step_min_phys_rel": 0.0})
        o.setup(sp, 0, [])
        ref = ref_cls(dict(o.options))
        ref.setup(sp, 0, [])
        seq, seq0 = _drive(o, fn, n_max=400), _drive(ref, fn, n_max=400)
        assert [t for t, _ in seq] == [t for t, _ in seq0]
        assert {oc.components["fallback_used"] for _, oc in seq} == {0.0, 1.0}
        dg = o.diagnostics()
        assert all(dg[k] == 0 for k in _COUNTERS) and not dg["degraded"]


# ---------------------------------------------------------------- O13
_SP2 = ParamSpace((ParamSpec("a", "1", -1.0, 2.0, None, "linear", "plastic"),
                   ParamSpec("c", "1", 0.0, 10.0, None, "linear", "plastic")))


def _q2(t) -> float:
    return (t["a"] - 0.7) ** 2 + 0.3 * (t["c"] / 10 - 0.35) ** 2


def test_o13_stop_detail_noise_smooth_max_iter(make_lsq):
    """잡음(상대 1e-3)이 섞인 목적은 반경 붕괴(`radius_collapsed`, 최종 반경 < xtol), 매끄러운 이차 함수는 `small_steps`
    또는 `zero_objective`, `max_iter` 도달은 reason `exhausted`·detail `max_iter`(`iterations` = max_iter)."""
    init = [{"a": 0.0, "c": 5.0}]

    def noisy(t, k=0):
        return EvalOutcome((_q2(t) + 0.01) * (1.0 + 1e-3 * math.sin(1e5 * t["a"] + 3e4 * t["c"])), False)

    # ftol 0: 채택한 단계는 늘 xtol보다 크므로(중심에서 xtol 이내 후보는 버린다) small_steps가 구조적으로 나오지 않아 잡음
    # 응답은 반경 붕괴로 끝난다. 기본 ftol(1e-6)이면 잡음 속 상대 개선 < ftol이 2회 연속 나오는지가 numpy·BLAS 판에 따라
    # 갈린다(numpy 2.5 + OpenBLAS Haswell·Zen 커널에서 small_steps)
    o = make_lsq({"ftol": 0.0})
    o.setup(_SP2, 0, init)
    _drive(o, noisy, n_max=500)
    sig, dg = o.suggest_stop(), o.diagnostics()
    assert (sig.stop, sig.reason, sig.detail) == (True, "converged", "radius_collapsed")
    assert dg["final_radius"] < o.xtol and not dg["degraded"]

    # 매끄러운 이차 함수는 1e-6배: 배율 1이면 Newton 착지 J(3e-30–2e-28, numpy·BLAS 판마다 다름)가 `zero_objective` 문턱
    # 1e-28에 걸쳐 환경에 따라 사유가 갈린다(착지 뒤 잡음 시험점 → radius_collapsed). 1e-6이면 착지 J ≤ 2e-34
    o = make_lsq({})
    o.setup(_SP2, 0, init)
    _drive(o, lambda t, k: EvalOutcome(1e-6 * _q2(t), False), n_max=500)
    sig = o.suggest_stop()
    assert sig.stop and sig.reason == "converged" and sig.detail in ("small_steps", "zero_objective")
    assert not o.diagnostics()["degraded"]

    rosen = ParamSpace((ParamSpec("a", "1", -2.0, 2.0, None, "linear", "plastic"),
                        ParamSpec("c", "1", -1.0, 3.0, None, "linear", "plastic")))

    def rosenbrock(t, k=0, with_r=True):
        r = [10.0 * (t["c"] - t["a"] ** 2), 1.0 - t["a"]]
        return EvalOutcome(r[0] ** 2 + r[1] ** 2, False, _comp(r) if with_r else {})

    for with_r in (True, False):
        o = make_lsq({"max_iter": 3})
        o.setup(rosen, 0, [{"a": -1.2, "c": 1.0}])
        _drive(o, lambda t, k, w=with_r: rosenbrock(t, k, w))
        sig = o.suggest_stop()
        assert (sig.stop, sig.reason, sig.detail) == (True, "exhausted", "max_iter")
        assert o.diagnostics()["iterations"] == 3 and not o.diagnostics()["degraded"]


def _frozen_problem(quad, k_max=None):
    """마지막 변수 x_j를 움직인 점은 늘(또는 처음 k_max 평가 동안) 벌점(+ 0 잔차). 출발점 = 범위 중앙(x_j = 0.5)."""
    d = quad[0]
    sp, resid, _ = _quad_problem(*quad)
    j = d - 1

    def fn(th, k):
        r = resid(th)
        if abs(th[f"x{j}"] - 0.5) > 1e-12 and (k_max is None or k < k_max):
            return EvalOutcome(PEN_J, True, _comp(np.zeros_like(r)))
        return EvalOutcome(float(r @ r), False, _comp(r))

    return sp, resid, fn, j


def _probe_pairs(log, j, d):
    """벌점 평가 = x_j만 움직인 차분점과 그 반대 방향 재평가(연속 2점). 반환: [(평가 번호, 중심, 반간격)]."""
    pen = [(k, th) for k, (th, oc) in enumerate(log) if oc.penalized]
    assert len(pen) % 2 == 0
    out = []
    for (k1, a), (k2, b) in zip(pen[::2], pen[1::2]):
        assert k2 == k1 + 1 and all(a[f"x{i}"] == b[f"x{i}"] for i in range(d) if i != j)
        mid = tuple(a[f"x{i}"] if i != j else 0.5 * (a[f"x{i}"] + b[f"x{i}"]) for i in range(d))
        assert abs(mid[j] - 0.5) <= 1e-15
        out.append((k1, mid, abs(a[f"x{j}"] - 0.5)))
    return out


@pytest.mark.parametrize("quad", [(2, 10, 1), (3, 12, 2), (3, 8, 5)], ids=lambda q: "Q{}-{}-{}".format(*q))
@pytest.mark.parametrize("max_stalls", [8, 3, 0])
def test_o13_frozen_column_stalls_then_stops(make_lsq, quad, max_stalls):
    """한 변수(x_j)의 양방향 스텐실이 늘 벌점: (a) 고정 열이 있는 반복은 converged를 내지 않고, (b) 시험점을 채택하지 못한
    정체 뒤 다음 평가들이 같은 중심에서 x_j만 움직인 점(간격 배율 1/2, 1/4, …, 하한 1/16), (c) 연속 정체
    `frozen_max_stalls` + 1회째에 reason `exhausted`·detail `frozen`, `frozen_stalls` = `frozen_max_stalls` + 1,
    `degraded`, (d) `frozen_max_stalls` = 0이면 첫 정체에서 종료."""
    d = quad[0]
    sp, _, fn, j = _frozen_problem(quad)
    o = make_lsq({"frozen_max_stalls": max_stalls})
    o.setup(sp, 0, [])
    log = []
    while not o.suggest_stop().stop and len(log) < 2000:
        th = o.ask(1)[0]
        oc = fn(th, len(log))
        o.tell([th], [oc])
        log.append((th, oc))
        assert o.suggest_stop().reason != "converged"  # (a)
    sig, dg = o.suggest_stop(), o.diagnostics()
    assert (sig.stop, sig.reason, sig.detail) == (True, "exhausted", "frozen")  # (c)
    assert dg["frozen_stalls"] == max_stalls + 1 and dg["degraded"]
    pairs = _probe_pairs(log, j, d)
    h = 0.01  # x_j 단위 간격(fd_step_rel, 물리 하한 0.01·0.5 < 0.01)
    assert [p[2] for p in pairs] == pytest.approx([h * max(0.5**n, 1.0 / 16) for n in range(len(pairs))], rel=1e-9)  # (b)
    same = [n for n in range(1, len(pairs)) if pairs[n][1] == pairs[n - 1][1]]
    for n in same:  # 같은 중심의 재측정: 사이에 다른 변수의 차분점(그 중심에서 한 좌표만 움직인 점)이 없다
        k_prev, k_now, mid = pairs[n - 1][0], pairs[n][0], pairs[n][1]
        for th, _ in log[k_prev + 2:k_now]:
            moved = [i for i in range(d) if th[f"x{i}"] != mid[i]]
            assert len(moved) != 1, moved
    if max_stalls >= 3:
        assert same
    if max_stalls == 0:  # (d)
        o8 = make_lsq({})
        o8.setup(sp, 0, [])
        assert len(log) < len(_drive(o8, fn))


@pytest.mark.parametrize("quad, k_max", [((2, 10, 1), 20), ((3, 12, 2), 20), ((3, 8, 5), 40)],
                         ids=lambda v: "Q{}-{}-{}".format(*v) if isinstance(v, tuple) else str(v))
def test_o13_transient_frozen_column_recovers(make_lsq, quad, k_max):
    """(e) 벌점이 처음 k_max 평가 동안만이면, 같은 중심의 재측정에서 고정이 풀린 뒤 신뢰 반경이 `initial_radius` 이상으로
    돌아가고 주입 없는 경우의 최적점에 도달한다. 회복해 수렴했으므로 `degraded = false`(고정 이력은 카운터에만)."""
    sp, resid, fn, j = _frozen_problem(quad, k_max)
    o = make_lsq({})
    o.setup(sp, 0, [])
    log, radius_after = [], None
    unfrozen_at = None
    while not o.suggest_stop().stop and len(log) < 2000:
        th = o.ask(1)[0]
        if unfrozen_at is not None and radius_after is None:
            radius_after = o.diagnostics()["final_radius"]
        reprobe = bool(o.state()["impl"]["reuse"])  # 같은 중심에서 고정 변수만 다시 재는 라운드
        oc = fn(th, len(log))
        o.tell([th], [oc])
        log.append((th, oc))
        if unfrozen_at is None and not oc.penalized and abs(th[f"x{j}"] - 0.5) > 1e-12:
            unfrozen_at = len(log) - 1
            assert reprobe  # 고정된 변수의 같은 중심 재측정에서 풀렸다
    assert unfrozen_at is not None and radius_after >= o.radius0
    ref = make_lsq({})
    ref.setup(sp, 0, [])
    _drive(ref, lambda t, k: EvalOutcome(float(resid(t) @ resid(t)), False, _comp(resid(t))))
    (t, J), (t0, J0) = o.best(), ref.best()
    assert o.suggest_stop().stop and o.suggest_stop().reason == "converged"
    assert J <= max(1e-12, 10 * J0) and max(abs(t[n] - t0[n]) for n in t) < 1e-5, (J, J0)
    dg = o.diagnostics()
    assert dg["frozen_columns"] >= 1 and dg["frozen_stalls"] >= 1 and not dg["degraded"]


def test_o13_zero_objective_while_frozen(make_lsq):
    """목적 0(≤ 1e-28) 도달은 고정 중에도 reason `converged`·detail `zero_objective`이고, 마지막 야코비안에 고정 열이
    있어도 `degraded = false`(§4.1 표 — zero_objective 예외)."""
    sp = ParamSpace(tuple(ParamSpec(f"x{i}", "1", 0.0, 1.0, None, "linear", "elastic") for i in range(3)))
    B = np.random.default_rng(4).normal(size=(8, 2))
    xs = np.array([0.3, 0.65])

    def fn(th, k):
        if th["x2"] != 0.5:
            return EvalOutcome(PEN_J, True, _comp(np.zeros(8)))
        dx = np.array([th["x0"], th["x1"]]) - xs
        r = np.zeros(8) if np.linalg.norm(dx) < 0.02 else B @ dx  # 최적점 근방은 정확히 0
        return EvalOutcome(float(r @ r), False, _comp(r))

    o = make_lsq({})
    o.setup(sp, 0, [])
    _drive(o, fn)
    sig, dg = o.suggest_stop(), o.diagnostics()
    assert (sig.stop, sig.reason, sig.detail) == (True, "converged", "zero_objective")
    assert o.state()["impl"]["model"]["frozen"] == [2] and dg["frozen_columns"] >= 1 and not dg["degraded"]
    assert o.best()[1] == 0.0


@pytest.mark.parametrize("with_r", [True, False], ids=["residual", "scalar"])
def test_o13_clean_responses_match_pre_frozen_1_1_0(make_lsq, with_r):
    """고정·폴백·벌점이 없는 응답(기본 옵션, 차분 간격 하한 켬)에서는 ask 수열이 고정 열 규칙 도입 전 1.1.0(통합 브랜치
    `7f544a8` 이전)과 비트 동일."""
    ref_cls = _load_ref("lsq_ref_1_1_0_pre_frozen")
    cases = [(_SP_O11, _o11_outcome(with_r))]
    for quad in ((2, 10, 1), (3, 12, 2), (6, 12, 0)):
        sp, resid, _ = _quad_problem(*quad)
        cases.append((sp, lambda t, k=0, resid=resid: EvalOutcome(float(resid(t) @ resid(t)), False,
                                                                  _comp(resid(t)) if with_r else {})))
    for sp, fn in cases:
        o = make_lsq({})
        o.setup(sp, 0, [])
        ref = ref_cls(dict(o.options))
        ref.setup(sp, 0, [])
        seq, seq0 = _drive(o, fn, n_max=400), _drive(ref, fn, n_max=400)
        assert [t for t, _ in seq] == [t for t, _ in seq0] and len(seq) > 5
