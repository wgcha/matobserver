"""TestSpec 계약 테스트 T19–T21 (plugins.md §5.5, 1.8 탄성 직접 산정 선택 메서드 §4.5.1). 소유: Impl-Optim.

T19 = `bending`, T20 = `compression`, T21은 레지스트리의 모든 TestSpec과 선택 메서드가 없는 1.7 가짜 구현에 대해 돈다.
식 대조의 기준값은 `decimal`(40자리)로 따로 계산한다(구현과 같은 부동소수 식을 되풀이하지 않는다).
"""

from __future__ import annotations

import json
import math
import sys
from decimal import Decimal, getcontext

import numpy as np
import pytest

from matobserver.core import types as T
from matobserver.core.registry import PluginEntry, Registry

PLUGIN_TYPE = "test_spec"
getcontext().prec = 40

ON = T.ElasticKinematics("poisson", True, True)  # lsdyna 선언
OFF = T.ElasticKinematics("incompressible", False, False)  # 대리모델 선언
CORR_KEYS = {"nu_k", "friction_beta", "mu_used", "shear_factor"}


def _ei(x, y, dims, *, nu=0.38, mu=None, kin=ON, src="crosshead", xq="displacement", cb=0.7):
    return T.ElasticInput(x=np.asarray(x, dtype=float), y=np.asarray(y, dtype=float), dims=dict(dims), x_quantity=xq,
                          displacement_source=src, nu=nu, mu=mu, kinematics=kin, friction_beta_coeff=cb)


def _rel(a, b):
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    return float(np.max(np.abs(a - b) / np.abs(b)))


def _only(plugin_name, want):
    if plugin_name != want:
        pytest.skip(f"{want} 전용 항목")


# ======================================================================================
# T19 bending.elastic_conversion·elastic_support
# ======================================================================================
B, H, L = 0.0125, 0.004, 0.064  # b, h, L [m] — L/h = 16


def test_t19_bending_conversion_formula(plugin_name, make_plugin):
    _only(plugin_name, "bending")
    ts = make_plugin({})
    k = 2.44e4  # N/m
    s = np.linspace(1e-6, 1.2e-3, 61)
    F = k * s
    for kin, nu in ((ON, 0.38), (OFF, 0.38), (T.ElasticKinematics("poisson", False, True), 0.30)):
        cv = ts.elastic_conversion(_ei(s, F, {"width": B, "thickness": H, "span": L, "total_length": 0.08}, nu=nu,
                                       kin=kin))
        eps_ref = [float(Decimal(6) * Decimal(H) * Decimal(si) / Decimal(L) ** 2) for si in s]
        sig_ref = [float(Decimal(3) * Decimal(fi) * Decimal(L) / (Decimal(2) * Decimal(B) * Decimal(H) ** 2)) for fi in F]
        assert _rel(cv.strain, eps_ref) <= 1e-12 and _rel(cv.stress, sig_ref) <= 1e-12
        assert (cv.kind, cv.quantity, cv.default_window) == ("flexural_engineering", "youngs_modulus", "prop_limit")
        assert set(cv.corrections) == CORR_KEYS
        assert cv.corrections["nu_k"] is None and cv.corrections["friction_beta"] is None
        assert cv.corrections["mu_used"] is None
        if kin.beam_shear:
            ks = float(1 + Decimal("2.4") * (1 + Decimal(nu)) * (Decimal(H) / Decimal(L)) ** 2)
            assert abs(cv.factor / ks - 1) <= 1e-12 and cv.corrections["shear_factor"] == cv.factor
        else:
            assert cv.factor == 1.0 and cv.corrections["shear_factor"] is None
        # 회귀 기울기 = 보 이론 E(k·L³/(4bh³)) — 변환이 E를 그대로 옮긴다
        slope = np.polyfit(cv.strain, cv.stress, 1)[0]
        assert abs(slope / (k * L**3 / (4 * B * H**3)) - 1) <= 1e-9
    assert ts.elastic_conversion(_ei(s, F, {"width": B, "thickness": H, "span": L}, src="deflectometer",
                                     xq="deflection")).kind == "flexural_engineering"
    # 기본 창은 설정 testspec.bending.elastic_window(엔진이 옵션으로 주입)
    assert make_plugin({"elastic_window": "stress_band"}).elastic_conversion(
        _ei(s, F, {"width": B, "thickness": H, "span": L})).default_window == "stress_band"
    for dims in ({"width": B, "thickness": H}, {"width": B, "span": L}, {"width": 0.0, "thickness": H, "span": L}):
        with pytest.raises(ValueError):
            ts.elastic_conversion(_ei(s, F, dims))


def test_t19_bending_in_range_span_ratio(plugin_name, make_plugin):
    _only(plugin_name, "bending")
    s = np.linspace(1e-6, 1e-4, 10)
    h = 0.0625  # 2⁻⁴ — L/h 를 정확히 표현
    cv = lambda ts, L_: ts.elastic_conversion(_ei(s, 100 * s, {"width": 0.1, "thickness": h, "span": L_}))
    ts = make_plugin({})
    assert cv(ts, 0.625).in_range is True  # L/h = 10 (경계 포함)
    assert cv(ts, 0.625 * (1 - 1e-12)).in_range is False
    assert cv(ts, 1.0).in_range is True
    ts16 = make_plugin({"beam_theory_span_ratio": 16.0})
    assert cv(ts16, 0.625).in_range is False and cv(ts16, 1.0).in_range is True


def test_t19_bending_elastic_support(plugin_name, make_plugin):
    _only(plugin_name, "bending")
    ts = make_plugin({})
    ti = {"test_key": "t1", "test_type": "bending"}
    assert ts.elastic_support(ti, "box", "crosshead") is None
    assert ts.elastic_support(ti, "box", "deflectometer") is None
    assert ts.elastic_support(ti, "layered_box", "crosshead") == "geometry"
    assert ts.elastic_support(ti, "stp", "deflectometer") == "geometry"
    assert ts.elastic_support(ti, "box", "time") == "channel"
    assert ts.elastic_support(ti, "stp", "time") == "geometry"  # 형상을 먼저 본다


# ======================================================================================
# T20 compression.elastic_conversion·elastic_support
# ======================================================================================
H0, D0 = 0.010, 0.010
W, TH = 0.010, 0.008


def _cyl(**kw):
    return {"height": kw.get("h", H0), "diameter": kw.get("d", D0)}


def _box(**kw):
    return {"height": kw.get("h", H0), "width": kw.get("w", W), "thickness": kw.get("t", TH)}


def _ref_cmp(x, F, h0, A0, nu_k):
    eps, sig = [], []
    for xi, fi in zip(x, F):
        lam = Decimal(h0) / (Decimal(h0) - Decimal(xi))
        e = lam.ln()
        eps.append(float(e))
        sig.append(float(Decimal(fi) / (Decimal(A0) * (2 * Decimal(nu_k) * e).exp())))
    return eps, sig


@pytest.mark.parametrize("kind", ["cylinder", "box"])
def test_t20_compression_conversion_formula(plugin_name, make_plugin, kind):
    _only(plugin_name, "compression")
    ts = make_plugin({"test_input": {"test_key": "t1", "test_type": "compression", "geometry": {"kind": kind}}})
    dims = _cyl() if kind == "cylinder" else _box()
    A0 = math.pi * D0**2 / 4 if kind == "cylinder" else W * TH
    Deq = D0 if kind == "cylinder" else math.sqrt(4 * W * TH / math.pi)
    x = np.concatenate([np.geomspace(1e-8, 3e-3, 80), [H0, 1.2 * H0, np.nan]])
    F = 2.5e9 * A0 * np.log(H0 / np.where(x < H0, H0 - x, np.nan))
    F = np.where(np.isfinite(F), F, 123.0)
    ok = np.isfinite(x) & (x < H0)
    for kin, nu, nu_k in ((ON, 0.38, 0.38), (OFF, 0.38, 0.5), (T.ElasticKinematics("poisson", False, True), 0.3, 0.3)):
        for mu in (None, 0.0, 0.1, 0.3):
            cv = ts.elastic_conversion(_ei(x, F, dims, nu=nu, mu=mu, kin=kin))
            e_ref, s_ref = _ref_cmp(x[ok], F[ok], H0, A0, nu_k)
            assert _rel(cv.strain[ok], e_ref) <= 1e-12 and _rel(cv.stress[ok], s_ref) <= 1e-12
            assert np.all(np.isnan(cv.strain[~ok])) and np.all(np.isnan(cv.stress[~ok]))  # x' ≥ h₀·NaN → NaN
            assert (cv.kind, cv.quantity, cv.default_window) == ("true_log_poisson", "youngs_modulus", "max_slope_band")
            assert set(cv.corrections) == CORR_KEYS
            assert cv.corrections["nu_k"] == nu_k and cv.corrections["shear_factor"] is None
            if kin.end_friction and mu is not None:
                beta = float(Decimal("0.7") * Decimal(nu) * Decimal(mu) * Decimal(Deq) / Decimal(H0))
                assert cv.corrections["mu_used"] == mu
                assert abs(cv.corrections["friction_beta"] - beta) <= 1e-12 * max(beta, 1e-300)
                assert abs(cv.factor - 1 / (1 + beta)) <= 1e-12
                if mu == 0.0:
                    assert cv.factor == 1.0 and cv.corrections["friction_beta"] == 0.0
            else:
                assert cv.factor == 1.0 and cv.corrections["friction_beta"] is None and cv.corrections["mu_used"] is None
    # c_β 는 ElasticInput 값(설정 engine.elastic_direct.friction_beta_coeff)
    cv = ts.elastic_conversion(_ei(x, F, dims, mu=0.1, cb=0.9))
    assert abs(cv.factor - 1 / (1 + 0.9 * 0.38 * 0.1 * Deq / H0)) <= 1e-12
    # 무마찰 균일 압축 σ = E·ln λ(ν_k 단면) → 회귀 기울기 = E
    E0 = 2.5e9
    xs = np.geomspace(1e-7, 2e-4, 50)
    lam = H0 / (H0 - xs)
    Fs = E0 * np.log(lam) * A0 * lam ** (2 * 0.38)
    cv = ts.elastic_conversion(_ei(xs, Fs, dims, nu=0.38, mu=0.0))
    assert abs(np.polyfit(cv.strain, cv.stress, 1)[0] / E0 - 1) <= 1e-9


def test_t20_compression_in_range_boundaries(plugin_name, make_plugin):
    _only(plugin_name, "compression")
    ts = make_plugin({})  # 시험 입력 없음 → 치수 키로 형상 판별
    x = np.linspace(1e-6, 1e-4, 8)
    F = 1e3 * x
    d = 0.0078125  # 2⁻⁷ — h₀/D₀ 경계를 정확히 표현

    def ir(h=None, mu=0.1, nu=0.38, dims=None):
        return ts.elastic_conversion(_ei(x, F, dims or {"height": h, "diameter": d}, nu=nu, mu=mu)).in_range

    assert ir(h=d * 0.5) and ir(h=d * 2.0) and ir(h=d)  # h₀/D₀ 0.5·2 포함
    assert not ir(h=d * 0.5 * (1 - 1e-12)) and not ir(h=d * 2.0 * (1 + 1e-12))
    assert ir(h=d, mu=0.2) and not ir(h=d, mu=0.2 + 1e-12)  # μ ≤ 0.2
    assert not ir(h=d, mu=0.3) and not ir(h=d, mu=0.4)  # 권장 금속·고무류 μ — 범위 밖이어도 보정은 적용
    assert ir(h=d, mu=None) and ir(h=d, mu=0.0)
    assert ir(h=d, nu=0.30) and ir(h=d, nu=0.45)  # ν ∈ [0.30, 0.45]
    assert not ir(h=d, nu=0.30 - 1e-12) and not ir(h=d, nu=0.45 + 1e-12) and not ir(h=d, nu=0.49)
    cv = ts.elastic_conversion(_ei(x, F, {"height": d, "diameter": d}, nu=0.38, mu=0.3))
    assert cv.factor < 1.0 and cv.corrections["mu_used"] == 0.3  # 범위 밖도 β 그대로(사용자 결정 12-03)
    # box: 등가 지름 √(4WT/π)로 판정
    deq = math.sqrt(4 * W * TH / math.pi)
    assert ir(dims={"height": 1.9 * deq, "width": W, "thickness": TH})
    assert not ir(dims={"height": 2.1 * deq, "width": W, "thickness": TH})
    assert not ir(dims={"height": 0.45 * deq, "width": W, "thickness": TH})


def test_t20_compression_invalid_inputs(plugin_name, make_plugin):
    _only(plugin_name, "compression")
    ts = make_plugin({})
    x = np.linspace(1e-6, 1e-4, 8)
    for dims in ({"height": H0}, {"diameter": D0}, {"height": 0.0, "diameter": D0},
                 {"height": H0, "diameter": D0, "width": W, "thickness": TH}):  # 형상을 정할 수 없음
        with pytest.raises(ValueError):
            ts.elastic_conversion(_ei(x, x, dims))
    with pytest.raises(ValueError):
        ts.elastic_conversion(_ei(x, x, _cyl(), nu=float("nan")))
    with pytest.raises(ValueError):
        ts.elastic_conversion(_ei(x, x[:-1], _cyl()))
    # 시험 입력의 확정 kind가 치수 키보다 우선
    tsb = make_plugin({"test_input": {"geometry": {"kind": "box"}}})
    cv = tsb.elastic_conversion(_ei(x, x, {"height": H0, "diameter": D0, "width": W, "thickness": TH}))
    assert np.allclose(cv.stress, x * np.exp(-2 * 0.38 * cv.strain) / (W * TH), rtol=1e-14, atol=0)


def test_t20_compression_elastic_support(plugin_name, make_plugin):
    _only(plugin_name, "compression")
    ts = make_plugin({})
    ti = {"test_key": "t1", "test_type": "compression"}
    for kind in ("cylinder", "box"):
        assert ts.elastic_support(ti, kind, "crosshead") is None
        assert ts.elastic_support(ti, kind, "compressometer") is None
        assert ts.elastic_support(ti, kind, "extensometer") == "channel"
    for kind in ("frustum", "layered_box", "stp", "auto"):
        assert ts.elastic_support(ti, kind, "crosshead") == "geometry"
    assert ts.elastic_support(ti, "frustum", "extensometer") == "geometry"  # 형상을 먼저 본다


# ======================================================================================
# T21 modulus_kind·1.7 가짜 구현·결정성
# ======================================================================================
def test_t21_modulus_kind(plugin_name, make_plugin, registry):
    cls = registry.plugin_class(PLUGIN_TYPE, plugin_name)
    want = {"bending": "flexural", "compression": "compressive"}
    assert cls.modulus_kind == want[plugin_name]
    ts = make_plugin({})
    assert callable(getattr(ts, "elastic_support", None)) and callable(getattr(ts, "elastic_conversion", None))
    assert isinstance(ts, T.TestSpec)


_FAKE17 = '''
from matobserver.testspecs.bending import BendingTestSpec as _B

_DROP = {"modulus_kind", "elastic_support", "elastic_conversion", "__dict__", "__weakref__"}
Bending17 = type("Bending17", (), {k: v for k, v in vars(_B).items() if k not in _DROP})
Bending17.name = "bending17"
Bending17.version = "1.7.0"
'''


@pytest.fixture
def fake17(tmp_path, monkeypatch):
    mod = tmp_path / "fake_ts17"
    mod.mkdir()
    (mod / "fake_testspec_17.py").write_text(_FAKE17, encoding="utf-8")
    monkeypatch.syspath_prepend(str(mod))
    sys.modules.pop("fake_testspec_17", None)
    reg = Registry([PluginEntry(PLUGIN_TYPE, "bending17", "fake_testspec_17:Bending17", "1.7.0")])  # 클래스 검사 포함
    yield reg
    sys.modules.pop("fake_testspec_17", None)


def test_t21_fake_17_testspec_loads_and_is_not_supported(fake17, registry, fixtures_dir):
    """선택 메서드·속성이 없는 1.7 TestSpec: 레지스트리 로드·Protocol 통과, 엔진 규칙(getattr)으로 미지원·종류 = test_type 이름."""
    ts = fake17.create(PLUGIN_TYPE, "bending17", {})
    assert isinstance(ts, T.TestSpec)
    assert getattr(ts, "elastic_support", None) is None and getattr(ts, "elastic_conversion", None) is None
    assert getattr(type(ts), "modulus_kind", None) is None
    assert getattr(type(ts), "modulus_kind", "bending17") == "bending17"  # 엔진 대체 규칙: 종류 = test_type 이름
    # 기존 항목(T1·T3·T5·T7·T8·T10 요지)은 1.8 bending 과 같은 결과
    ref = registry.create(PLUGIN_TYPE, "bending", {})
    doc = json.loads((fixtures_dir / "optim" / "flexural_run.json").read_text(encoding="utf-8"))
    ch = {k: np.asarray(v["values"], dtype=float) for k, v in doc["channels"].items()}
    run = T.RunRecord(run_id="inline:" + doc["run_key"], test_type_key=doc["test_type_key"], channels=ch,
                      specimen_dimensions=doc["specimen_dimensions"], conditions=doc["conditions"],
                      instrument=doc["instrument"], specimen_id=doc["specimen_ref"], material_id=None,
                      source_sha256=None, fetched_hash="sha256:x")
    a, b = ts.map_run(run, "auto", 1.8e-7), ref.map_run(run, "auto", 1.8e-7)
    assert a.x_quantity == b.x_quantity and np.array_equal(a.x, b.x) and np.array_equal(a.y, b.y)
    assert ts.responses({}, "displacement") == ref.responses({}, "displacement")
    assert ts.param_space({}, {}).params == () and ts.param_targets() == {}
    assert ts.load_mode == ref.load_mode and ts.allowed_geometries() == ref.allowed_geometries()
    geo = T.GeometrySpec(kind="box", dimensions={"width": 0.0125, "thickness": 0.004, "total_length": 0.08},
                         placement={})
    assert ts.initial_hints([a], geo, {"span": 0.064}) == ref.initial_hints([b], geo, {"span": 0.064})


def _inputs(plugin_name):
    x = np.geomspace(1e-7, 4e-4, 120)
    if plugin_name == "bending":
        return _ei(x, 2.4e4 * x + 1e-3 * np.sin(x * 1e5), {"width": B, "thickness": H, "span": L}, mu=None)
    return _ei(x, 3e5 * x + 1e-3 * np.sin(x * 1e5), _cyl(), mu=0.12)


def test_t21_conversion_deterministic_and_pure(plugin_name, make_plugin):
    ts = make_plugin({})
    data = _inputs(plugin_name)
    x0, y0 = data.x.copy(), data.y.copy()
    dims0 = dict(data.dims)
    a = ts.elastic_conversion(data)
    b = make_plugin({}).elastic_conversion(data)
    assert np.array_equal(a.strain, b.strain, equal_nan=True) and np.array_equal(a.stress, b.stress, equal_nan=True)
    assert a.strain.tobytes() == b.strain.tobytes() and a.stress.tobytes() == b.stress.tobytes()
    assert (a.factor, a.kind, a.in_range, a.default_window, dict(a.corrections)) == \
           (b.factor, b.kind, b.in_range, b.default_window, dict(b.corrections))
    assert np.array_equal(data.x, x0) and np.array_equal(data.y, y0) and dict(data.dims) == dims0  # 입력 불변
    a.strain[:] = 0.0  # 출력이 입력을 가리키지 않는다
    a.stress[:] = 0.0
    assert np.array_equal(data.x, x0) and np.array_equal(data.y, y0)
    assert len(b.strain) == len(data.x) == len(b.stress)
