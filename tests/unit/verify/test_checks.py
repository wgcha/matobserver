"""S-8 레시피 dry-run 검사 코드별 PASS/FAIL 판정 (recipe.md §7.2) + S-9 check_reference_curve (§4.6)."""

from __future__ import annotations

import numpy as np
import pytest

from matobserver.core import errors as E
from matobserver.core.config import Config
from matobserver.core.types import (
    CurveData,
    Extracted,
    ExtractorRef,
    ResponseDef,
    ResponseWindow,
    RunState,
    RunStatus,
)
from matobserver.verify import recipe_checks as rc

CFG = Config()
RESP = ResponseDef("force_disp", "curve", "force", "displacement",
                   {"x": ExtractorRef("nodout_disp", {}), "y": ExtractorRef("rcforc_resultant", {})}, 1.0,
                   ResponseWindow(None, None, "auto", None))


def _status(state=RunState.NORMAL, fallback=False):
    return RunStatus(state, "explicit" if fallback else "implicit", fallback, 1.0, "Normal termination", "R13", 0, ())


def _curve(k=1000.0, n=50, xmax=0.004, f0=0.0, plastic_at=None):
    x = np.linspace(0, xmax, n)
    y = k * x
    if plastic_at is not None:
        y = np.where(x <= plastic_at, k * x, k * plastic_at + 0.1 * k * (x - plastic_at))
    y = y.copy()
    y[1] += f0
    return CurveData(x, y, "displacement", "force")


def _ex(curve=None, energy=None):
    return Extracted({"force_disp": curve} if curve is not None else {}, {}, {}, energy or {})


def test_termination_pass_fail_and_fallback_warn():
    assert rc.check_termination(_status()) == [{"code": E.VERIFY_TERMINATION, "result": "pass",
                                                "detail": "Normal termination (implicit)"}]
    out = rc.check_termination(_status(fallback=True))
    assert [(c["code"], c["result"]) for c in out] == [(E.VERIFY_TERMINATION, "pass"), (E.VERIFY_FALLBACK_USED, "warn")]
    for st in (RunState.ERROR, RunState.TIMEOUT, RunState.DIVERGED, RunState.LICENSE_TIMEOUT):
        assert rc.check_termination(_status(st))[0]["result"] == "fail"


def test_response_pass_and_fail_modes():
    assert rc.check_response(_ex(_curve()), [RESP], CFG)["result"] == "pass"
    assert rc.check_response(_ex(_curve(n=10)), [RESP], CFG)["result"] == "fail"  # < min_points(20)
    assert rc.check_response(_ex(None), [RESP], CFG)["result"] == "fail"
    assert rc.check_response(_ex(_curve(k=-5.0)), [RESP], CFG)["result"] == "fail"  # F_peak ≤ 0
    x = np.concatenate([[0.0], np.full(30, 0.001)])
    assert rc.check_response(_ex(CurveData(x, x, "displacement", "force")), [RESP], CFG)["result"] == "fail"


def test_units_parametric_and_fixed_ranges():
    k_th = 1000.0
    assert rc.check_units(_curve(k=1070.0), k_th, "parametric", CFG)["result"] == "pass"
    c = rc.check_units(_curve(k=1600.0), k_th, "parametric", CFG)
    assert c["result"] == "fail" and c["value"] == pytest.approx(1.6) and c["threshold"] == 1.5
    assert rc.check_units(_curve(k=1600.0), k_th, "fixed", CFG)["result"] == "pass"
    assert rc.check_units(_curve(k=1000.0 * 1000), k_th, "fixed", CFG)["result"] == "fail"  # 자릿수 오류
    assert rc.check_units(_curve(k=1000.0 / 15), k_th, "fixed", CFG)["result"] == "fail"
    assert rc.check_units(None, k_th, "fixed", CFG)["result"] == "skipped"


def test_beam_stiffness_formula():
    assert rc.beam_stiffness(2e9, 0.01, 0.004, 0.064) == pytest.approx(4 * 2e9 * 0.01 * 0.004 ** 3 / 0.064 ** 3)


def test_penetration_pass_and_two_fail_modes():
    assert rc.check_penetration(_curve(n=200), None, CFG)["result"] == "pass"
    assert rc.check_penetration(_curve(n=200), 5e-7, CFG)["result"] == "pass"
    assert rc.check_penetration(_curve(n=200), 3.5e-6, CFG)["result"] == "fail"
    assert rc.check_penetration(_curve(n=200, f0=0.5), None, CFG)["result"] == "fail"  # 첫 출력 0.52 N / 4 N > 1%


def test_mesh_convergence_pass_fail_skip():
    a, b = _curve(k=1000.0, plastic_at=0.002), _curve(k=1010.0, plastic_at=0.002)
    assert rc.check_mesh_convergence([(2.0, a), (1.0, b)], ["initial_slope", "force_at_end"], CFG)["result"] == "pass"
    c = _curve(k=1100.0, plastic_at=0.002)
    out = rc.check_mesh_convergence([(2.0, a), (1.0, c)], ["initial_slope", "force_at_end"], CFG)
    assert out["result"] == "fail" and out["value"] > 0.02
    assert rc.check_mesh_convergence([(1.0, a)], ["initial_slope"], CFG)["result"] == "skipped"


def test_warn_checks():
    assert rc.warn_check(E.WARN_MASS_SCALING, [])["result"] == "pass"
    assert rc.warn_check(E.WARN_DAMPING, ["x.k: *DAMPING_GLOBAL"]) == {"code": E.WARN_DAMPING, "result": "warn",
                                                                      "detail": "x.k: *DAMPING_GLOBAL"}
    assert rc.check_ke_ratio(_ex(energy={"ke_ie_ratio_max": 0.2}), "explicit", CFG)["result"] == "warn"
    assert rc.check_ke_ratio(_ex(energy={"ke_ie_ratio_max": 0.01}), "explicit", CFG)["result"] == "pass"
    assert rc.check_ke_ratio(_ex(), "implicit", CFG)["result"] == "skipped"
    assert rc.check_no_fallback({"solver": {"analysis": {"primary": "implicit", "fallback": "none"}}})["result"] == "warn"
    assert rc.check_no_fallback({"solver": {"analysis": {"primary": "implicit", "fallback": "explicit"}}})["result"] == "pass"
    assert rc.check_compliance({"compliance": None})["result"] == "warn"
    assert rc.check_compliance({"compliance": {"value_m_per_n": 1e-7}})["result"] == "pass"


def test_report_status():
    p, w, f = {"result": "pass"}, {"result": "warn"}, {"result": "fail"}
    assert rc.report_status([p], False) == "passed"
    assert rc.report_status([p, w], False) == "passed_with_warnings"
    assert rc.report_status([p, w], True) == "failed"
    assert rc.report_status([p, f], False) == "failed"


# ---------------------------------------------------------------- check_reference_curve
def _write_csv(path, curve, scale=1.0):
    path.write_text("x_m,force_n\n" + "".join(f"{float(x)!r},{float(y) * scale!r}\n" for x, y in zip(curve.x, curve.y)))


def test_reference_curve_judgement_with_stub_engine(tmp_path, monkeypatch):
    """판정 규칙(J ≤ reference_curve_tol, Ω 전체 split=none)을 엔진 대역으로 확인."""
    seen = {}

    def align_pair(exp, sim, response, cfg):
        seen["split"] = response.window.split
        return (exp, sim)

    def curve_error(pair, weights, cfg):
        exp, sim = pair
        return float(np.linalg.norm(np.interp(exp.x, sim.x, sim.y) - exp.y) / np.linalg.norm(exp.y))

    monkeypatch.setattr(rc, "_engine_funcs", lambda: (align_pair, curve_error))
    c = _curve(plastic_at=0.002)
    _write_csv(tmp_path / "ok.csv", c, 1.02)
    _write_csv(tmp_path / "bad.csv", c, 1.2)
    ok = rc.check_reference_curve(c, tmp_path / "ok.csv", RESP, CFG)
    assert ok["code"] == E.VERIFY_REFERENCE_CURVE and ok["result"] == "pass" and seen["split"] == "none"
    assert ok["value"] == pytest.approx(0.02 / 1.02, rel=1e-6) and ok["threshold"] == 0.05
    assert rc.check_reference_curve(c, tmp_path / "bad.csv", RESP, CFG)["result"] == "fail"
    assert rc.check_reference_curve(c, tmp_path / "missing.csv", RESP, CFG)["result"] == "fail"


def test_reference_curve_with_engine_functions(tmp_path):
    pytest.importorskip("matobserver.engine.alignment")
    pytest.importorskip("matobserver.engine.objective")
    c = _curve(k=1.7e4, n=200, plastic_at=0.002)
    _write_csv(tmp_path / "same.csv", c, 1.0)
    _write_csv(tmp_path / "off.csv", c, 1.3)
    same = rc.check_reference_curve(c, tmp_path / "same.csv", RESP, CFG)
    assert same["result"] == "pass" and same["value"] <= 1e-9
    assert rc.check_reference_curve(c, tmp_path / "off.csv", RESP, CFG)["result"] == "fail"


# ======================================================================================
# (1.4) 압축: VERIFY_UNITS 압축식, max_slope 초기 기울기, 첫 출력 하중 판정, final_x 스칼라 응답
# ======================================================================================
def _compression_curve(k=5.5e8, fy=1.6e4, h_ratio=0.05, xmax=0.0021, n=837, f0=0.0):
    """탄성 k 후 항복 fy, 경화 기울기 h_ratio·k 인 압축 곡선 (F_peak 가 항복 하중의 수 배)."""
    x = np.linspace(0.0, xmax, n)
    xy = fy / k
    y = np.where(x <= xy, k * x, fy + h_ratio * k * (x - xy))
    y = y.copy()
    y[1] += f0
    return CurveData(x, y, "displacement", "force")


def test_compression_stiffness_formulas():
    E = 7.0e10
    assert rc.compression_stiffness(E, {"height": 0.01, "diameter": 0.01}) == pytest.approx(E * np.pi * 0.01 ** 2 / 4 / 0.01)
    assert rc.compression_stiffness(E, {"height": 0.02, "width": 0.01, "thickness": 0.005}) == pytest.approx(E * 0.01 * 0.005 / 0.02)
    assert rc.compression_stiffness(E, {"height": 0.01, "top_diameter": 0.006, "bottom_diameter": 0.01}) == \
        pytest.approx(E * np.pi * 0.006 * 0.01 / (4 * 0.01))
    # 원뿔대 식은 직렬 강성 해석해 ∫dy/(E·A(y)) 의 역수와 같다
    y = np.linspace(0.0, 0.01, 20001)
    d = 0.01 + (0.006 - 0.01) * y / 0.01
    comp = np.trapezoid(1.0 / (E * np.pi * d * d / 4), y)
    assert 1.0 / comp == pytest.approx(rc.compression_stiffness(E, {"height": 0.01, "top_diameter": 0.006,
                                                                    "bottom_diameter": 0.01}), rel=1e-6)
    assert rc.compression_stiffness(E, {"diameter": 0.01}) is None


def test_max_slope_vs_force_window_on_compression_curve():
    c = _compression_curve()
    k_ms = rc.fitted_slope(c.x, c.y, CFG, "max_slope")
    k_fw = rc.fitted_slope(c.x, c.y, CFG, "force_window")
    # (1.6) 기본 대역 0.7: 창 합집합이 항복 꺾임(탄성 → 5% 경화) 너머 일부를 포함해 k₀ ≈ −5% (1.4–1.5 대역 0.9는 ≈ −1%)
    assert k_ms == pytest.approx(5.5e8, rel=0.06)
    assert rc.fitted_slope(c.x, c.y, Config({"alignment.max_slope_band": 0.9}), "max_slope") == pytest.approx(5.5e8, rel=0.02)
    assert k_fw is None or k_fw < 0.5 * 5.5e8  # F_peak 비율 창은 소성 구간에 걸린다
    fit = rc.max_slope_fit(c.x, c.y, CFG)
    assert fit is not None and fit[2] == 0.0 and fit[3] <= 1.6e4 / 5.5e8 * 1.2  # 맞춤 구간 ≈ 탄성 구간
    th = 5.5e8
    assert rc.check_units(c, th, "parametric", CFG, method="max_slope")["result"] == "pass"
    assert rc.check_units(c, th, "parametric", CFG, method="force_window")["result"] == "fail"
    assert rc.max_slope_fit(c.x[:2], c.y[:2], CFG) is None


def test_penetration_first_force_excess_for_max_slope():
    c = _compression_curve()
    # 정상 압축 곡선: 첫 출력 하중/F_peak 는 1% 를 넘지만(탄성 기울기) 탄성 예측 초과분은 0
    assert c.y[1] / c.y.max() > 0.01
    assert rc.check_penetration(c, None, CFG, method="force_window")["result"] == "fail"
    assert rc.check_penetration(c, None, CFG, method="max_slope")["result"] == "pass"
    # 초기 관통 하중(첫 출력 시점 초과분 2% F_peak)은 max_slope 에서도 FAIL
    bad = _compression_curve(f0=0.02 * c.y.max())
    assert rc.check_penetration(bad, None, CFG, method="max_slope")["result"] == "fail"


def test_check_response_final_x_scalar_history():
    import dataclasses

    sp = importlib_support()
    r = sp.ResponseDef14("barrel_diameter", "scalar", "barrel_diameter", None,
                         {"value": ExtractorRef("nodout_radial_max", {}), "x": ExtractorRef("nodout_disp", {})}, 0.5,
                         ResponseWindow(None, None, "auto", None), evaluate_at="final_x")
    curve = _curve()
    hist = CurveData(np.linspace(0, 1e-3, 30), np.linspace(0.01, 0.011, 30), "displacement", "diameter")
    ok = Extracted({"force_disp": curve, "barrel_diameter": hist}, {}, {}, {})
    assert rc.check_response(ok, [RESP, r], CFG)["result"] == "pass"
    missing = Extracted({"force_disp": curve}, {"barrel_diameter": 0.011}, {}, {})
    assert rc.check_response(missing, [RESP, r], CFG)["result"] == "fail"
    plain = dataclasses.replace(r, evaluate_at=None)
    assert rc.check_response(missing, [RESP, plain], CFG)["result"] == "pass"


def importlib_support():
    import importlib.util
    import sys
    from pathlib import Path

    if "solver_support" not in sys.modules:
        p = Path(__file__).resolve().parents[2] / "fixtures" / "solver" / "solver_support.py"
        spec = importlib.util.spec_from_file_location("solver_support", p)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["solver_support"] = mod
        spec.loader.exec_module(mod)
    return sys.modules["solver_support"]
