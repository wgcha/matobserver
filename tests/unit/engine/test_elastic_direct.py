"""(1.8) 탄성 직접 산정 순수 모듈 `engine/elastic_direct.py` — 계약 testspec.md §8.9.3·§8.9.6·§8.9.8·§8.9.9·§8.9.11,
완료 기준 module-boundaries.md O-52 (a)–(d)·(f)(구현 묶음 N-A). (e)(잡 실패 처리·femu 전환)는 엔진 통합(N-C) 몫이고
여기서는 그 앞 단계인 run 실패 사유와 시험 실패·`no_test` 판정까지만 본다.

* (a) `max_slope_band` 점 집합 = 3단계 맞춤 구간(1.7 정렬 `AlignedTest.x_toe_fit_hi`, 직선성 가드·축소 뒤 최종 값) ∩
  σ ≥ f_b·σ_end. 정렬 1·3단계를 독립으로 다시 돌린 맞춤 끝·원점으로 대조(축소된 금속형·LTTB 곡선 포함). `force_window`는
  같은 규칙(y ∈ [toe_fit_lo, toe_fit_hi]·F_peak, 피크 이전)으로 고른 점 = 정렬이 k₀ 맞춤에 쓴 점.
* (b) `prop_limit` ①–⑤를 독립 구현(`elastic_direct_curves.ref_prop_limit` — 루프·`math.fsum`)과 대조(창·σ_pl·m 일치,
  E ≤1e-12), σ̂_σ R 보정(정렬이 R > 1.5로 보정한 run은 σ̂/R).
* (c) `iso_chord`·`stress_band`(5점 연속 도달)·`user`(세 축).
* (d) se_rel·ρ_E 식(독립 구현 ≤1e-12), 경고 임계 양쪽, 창 자동 축소 없음. §8.9.8 run 실패 사유.
* (f) 종류별 결합(서로 섞이지 않음), run 평균·se_t²·역분산(독립 구현 ≤1e-12), 제외 ①②③과 「비면 적용 안 함」, 결합에 남은
  사용자 입력 μ 압축 한정(N1), 미교정 압축만 남음, `combine.excluded` 기록. §8.9.9 순위·§8.9.11 joint E 범위.

픽스처: `elastic_direct_curves`(합성 선형·꺾임·완만한 꺾임·토우 곡선과 독립 구현), `cmp_g2_lttb`(G2-압축 폴리머·금속형 ×
균일·LTTB 곡선 — 1.7 정렬 시험과 같은 곡선).
"""

from __future__ import annotations

import ast
import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

import cmp_g2_lttb as L
import elastic_direct_curves as C
from matobserver.engine import alignment as AL
from matobserver.engine import elastic_direct as ED

TOL = 1e-12


def _rel(a: float, b: float) -> float:
    return abs(a / b - 1.0)


def _bend_points(e: np.ndarray, s: np.ndarray) -> ED.RunPoints:
    """합성 (ε, σ)를 굽힘 (x', F)로 되돌린 원본 점 — `force_window` 3단계(맞춤 점은 같은 규칙으로 고름)."""
    x, F = C.bend_xF(e, s)
    return ED.RunPoints(x=x, F=F, toe_method="force_window", F_peak=float(np.max(F)))


# ======================================================================================
# (a) max_slope_band = 3단계 맞춤 점
# ======================================================================================
CMP_CASES = [("polymer", 0.4, "uniform", 1), ("polymer", 0.4, "uniform", 2), ("polymer", 0.4, "lttb", 1),
             ("metal", 0.6, "uniform", 1), ("metal", 0.6, "uniform", 3), ("metal", 0.6, "lttb", 2)]


@pytest.mark.parametrize("material,strain,path,seed", CMP_CASES)
def test_o52a_max_slope_band_is_stage3_fit_region(material, strain, path, seed):
    cfg = L._cfg()
    c = L.make_curve(material, strain, 0.005, seed, path)
    at = AL.prepare_test(c["x"], c["F"], None, cfg)
    assert at.ok and at.toe_method == "max_slope" and at.x_toe_fit_hi is not None
    # 정렬 1·3단계를 독립으로 다시: 정규화 → R 보정 → max_slope 맞춤(직선성 가드·축소 포함) → 원점
    nm = AL.normalize(c["x"], c["F"], cfg, is_test=True)
    div = AL.noise_divisor(AL.noise_ratio(nm.y, cfg), cfg)
    fit = AL.max_slope_fit(nm.x, nm.y, float(np.max(nm.y)), cfg, noise_div=div)
    x0 = -fit.b / fit.k
    assert at.x0 == x0
    expect = nm.x[(nm.x - x0 > 0) & (nm.x <= fit.x_fit_hi)] - x0  # 3단계 맞춤 구간 끝까지의 원본 점(원점 이동 후)

    pts = ED.RunPoints.from_aligned(at)
    ip = int(np.argmax(at.y))
    keep = (at.x > 0) & (np.arange(len(at.x)) <= ip)
    assert np.array_equal(pts.x, at.x[keep]) and np.array_equal(pts.F, at.y[keep])
    eps, sig = C.cmp_conv(pts.x, pts.F, {"height": c["h0"], "diameter": L.D0})
    base = (pts.x > 0) & (pts.x <= at.x_toe_fit_hi)
    assert np.array_equal(pts.x[base], expect)
    band = ED.window_points("max_slope_band", eps, sig, pts, cfg)
    fb = ED.DEFAULTS["engine.elastic_direct.band_stress_floor"]
    assert np.array_equal(band, base & (sig >= fb * float(np.max(sig[base]))))
    assert 0 < np.count_nonzero(band) < np.count_nonzero(base)  # 하한 문턱이 토우 쪽 점을 뺀다


def test_o52a_reduced_search_and_lttb_fields_are_used():
    """축소된 run(금속형 — 탐색 영역 2회 축소)은 최종 맞춤 끝, LTTB run은 R 보정된 정렬 결과 필드를 그대로 쓴다."""
    cfg = L._cfg()
    c = L.make_curve("metal", 0.6, 0.005, 1, "uniform")
    at = AL.prepare_test(c["x"], c["F"], None, cfg)
    assert at.toe_search_reductions >= 1
    pts = ED.RunPoints.from_aligned(at)
    assert pts.x_toe_fit_hi == at.x_toe_fit_hi and pts.noise_divisor is None
    c2 = L.make_curve("polymer", 0.4, 0.005, 1, "lttb")
    at2 = AL.prepare_test(c2["x"], c2["F"], None, cfg)
    assert at2.noise_corrected and at2.noise_ratio > 1.5
    assert ED.RunPoints.from_aligned(at2).noise_divisor == at2.noise_ratio


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_o52a_force_window_band_is_stage3_fit_points(seed):
    e, s = C.toe(300, eps_t=0.003, noise=0.005, seed=seed)
    x, F = C.bend_xF(e, s)
    x = x + 2.0e-5  # 접촉 전 이동
    cfg: dict = {}
    at = AL.prepare_test(x, F, None, cfg)
    assert at.ok and at.toe_method == "force_window"
    nm = AL.normalize(x, F, cfg, is_test=True)
    p = int(np.argmax(nm.y))
    Fp = float(nm.y[p])
    sel = (nm.y >= 0.10 * Fp) & (nm.y <= 0.40 * Fp) & (np.arange(len(nm.y)) <= p)
    assert at.k0 == pytest.approx(float(np.polyfit(nm.x[sel], nm.y[sel], 1)[0]), rel=1e-12)  # 정렬이 k₀에 쓴 점
    xs = nm.x[sel] - at.x0
    assert np.all(xs > 0)
    pts = ED.RunPoints.from_aligned(at)
    eps, sig = C.bend_conv(pts.x, pts.F)
    band = ED.window_points("max_slope_band", eps, sig, pts, cfg)
    assert np.array_equal(pts.x[band], xs)
    # 접근자(N-C)가 맞춤 점을 주면 그대로 쓴다
    fm = np.zeros(len(at.x), dtype=bool)
    fm[np.flatnonzero((at.x > 0) & (at.y >= 0.10 * Fp) & (at.y <= 0.40 * Fp))[:7]] = True
    pts2 = ED.RunPoints.from_aligned(at, fit_mask=fm)
    assert np.count_nonzero(ED.window_points("max_slope_band", eps, sig, pts2, cfg)) == 7


def test_o52a_no_stage3_fit_gives_empty_window():
    e, s = C.linear(100)
    x, F = C.cmp_xF(e, s)
    pts = ED.RunPoints(x=x, F=F, toe_method="max_slope", x_toe_fit_hi=None, F_peak=float(F.max()))
    for rule in ("max_slope_band", "prop_limit"):
        assert not np.any(ED.window_points(rule, e, s, pts))
        r = ED.estimate_run(rule, e, s, pts)
        assert not r.ok and r.fail_reason == "empty_window" and r.window is None
    with pytest.raises(ValueError):
        ED.window_points("max_slope_band", e, s, replace(pts, toe_method="other"))


# ======================================================================================
# (b) prop_limit ①–⑤ — 독립 구현 대조
# ======================================================================================
CURVES = {
    "linear": lambda n, z, sd: C.linear(n, noise=z, seed=sd),
    "sharp": lambda n, z, sd: C.sharp_knee(n, noise=z, seed=sd),
    "gentle": lambda n, z, sd: C.gentle_knee(n, k=3.0, noise=z, seed=sd),
    "toe": lambda n, z, sd: C.toe(n, noise=z, seed=sd),
}
CFG_VARIANTS = [
    {},
    {"engine.elastic_direct.prop_limit_iterations": 1},
    {"engine.elastic_direct.prop_limit_iterations": 3, "engine.elastic_direct.prop_limit_dev": 0.02,
     "engine.elastic_direct.prop_limit_window": [0.2, 0.7]},
]


def _check_prop_limit(e, s, pts, cfg, divisor=None):
    start = ED.band_points(e, s, pts, cfg)
    pl = ED.prop_limit(e, s, start, cfg, noise_divisor=divisor)
    a, b = ED.cget(cfg, "engine.elastic_direct.prop_limit_window")
    ref = C.ref_prop_limit(e, s, start, d=ED.cget(cfg, "engine.elastic_direct.prop_limit_dev"), a=a, b=b,
                           iterations=ED.cget(cfg, "engine.elastic_direct.prop_limit_iterations"), divisor=divisor)
    assert np.array_equal(pl.mask, np.asarray(ref["mask"]))
    assert (pl.eps_pl, pl.sig_pl, pl.m, pl.iterations) == (ref["eps_pl"], ref["sig_pl"], ref["m"], ref["iterations"])
    if ref["sigma_noise"] > 0:
        assert _rel(pl.sigma_noise, ref["sigma_noise"]) <= TOL
    run = ED.estimate_run("prop_limit", e, s, pts, cfg)
    if divisor is None:
        assert np.array_equal(run.mask, pl.mask) and run.sigma_pl == pl.sig_pl
    E_ref = C.ref_fit(e[pl.mask], s[pl.mask])[0]
    assert _rel(ED.fit_line(e[pl.mask], s[pl.mask]).E, E_ref) <= TOL
    return pl


@pytest.mark.parametrize("ci", range(len(CFG_VARIANTS)))
@pytest.mark.parametrize("name", sorted(CURVES))
def test_o52b_prop_limit_matches_independent(name, ci):
    cfg = CFG_VARIANTS[ci]
    for noise, seeds in ((0.0, (1,)), (0.005, (1, 2, 3))):
        for sd in seeds:
            e, s = CURVES[name](400, noise, sd)
            _check_prop_limit(e, s, _bend_points(e, s), cfg)


@pytest.mark.parametrize("material,path,seed", [("polymer", "uniform", 1), ("polymer", "lttb", 2),
                                                ("metal", "uniform", 1)])
def test_o52b_prop_limit_on_aligned_compression(material, path, seed):
    cfg = L._cfg()
    c = L.make_curve(material, 0.4 if material == "polymer" else 0.6, 0.005, seed, path)
    at = AL.prepare_test(c["x"], c["F"], None, cfg)
    pts = ED.RunPoints.from_aligned(at)
    e, s = C.cmp_conv(pts.x, pts.F, {"height": c["h0"], "diameter": L.D0})
    pl = _check_prop_limit(e, s, pts, cfg, pts.noise_divisor)
    run = ED.estimate_run("prop_limit", e, s, pts, cfg)
    assert np.array_equal(run.mask, pl.mask) and run.ok


def test_o52b_trailing_mean_detects_after_knee():
    """④ 후행 평균: 무잡음 이선형에서 σ_pl은 꺾임(ε_y) 뒤 첫 이탈점 — 앞선 점이 아니다. 비례한도 창은 꺾임 앞만."""
    e, s = C.sharp_knee(400, eps_y=0.01)
    pts = _bend_points(e, s)
    pl = ED.prop_limit(e, s, ED.band_points(e, s, pts), None)
    assert pl.m == 5 and pl.eps_pl > 0.01
    assert np.all(e[pl.mask] <= pl.eps_pl) and _rel(ED.fit_line(e[pl.mask], s[pl.mask]).E, 2.5e9) <= 1e-9


def test_o52b_noise_ratio_correction():
    """② R 보정: 정렬이 R > noise_ratio_max로 보정한 run(`noise_corrected`)만 σ̂_σ/R. 보정 여부는 정렬 판정을 그대로 쓴다."""
    e, s = C.gentle_knee(400, k=6.0, noise=0.005, seed=4)
    pts = _bend_points(e, s)
    base = _check_prop_limit(e, s, pts, {})
    corr = replace(pts, noise_ratio=2.0, noise_corrected=True)
    assert corr.noise_divisor == 2.0
    pl = _check_prop_limit(e, s, corr, {}, corr.noise_divisor)
    assert pl.m < base.m
    run = ED.estimate_run("prop_limit", e, s, corr, {})
    assert np.array_equal(run.mask, pl.mask) and run.sigma_pl == pl.sig_pl
    # 1회차(같은 시작 직선·ε_s)에서 σ̂_σ가 정확히 1/R
    one = {"engine.elastic_direct.prop_limit_iterations": 1}
    p0 = _check_prop_limit(e, s, pts, one)
    p1 = _check_prop_limit(e, s, corr, one, corr.noise_divisor)
    assert _rel(p1.sigma_noise, p0.sigma_noise / 2.0) <= TOL and p1.m < p0.m
    # R이 기록돼 있어도 보정하지 않은 run(R ≤ 1.5)은 그대로
    assert replace(pts, noise_ratio=1.2, noise_corrected=False).noise_divisor is None


def test_o52b_sigma_ref_is_current_line():
    """③ σ_ref = 그 반복의 현재 직선(Eε_{i_s} + c — 1회차는 ① 시작 직선, 2회차는 ⑤에서 갱신한 직선). 2회차에도 ① 시작
    직선 E⁽⁰⁾·c⁽⁰⁾를 쓰는 해석과 m·창이 다른 곡선에서 구현이 현재 직선 쪽과 같다."""
    e, s = C.toe(400, k=3.0, noise=0.01, seed=12)
    pts = _bend_points(e, s)
    start = ED.band_points(e, s, pts)
    pl = ED.prop_limit(e, s, start)
    cur = C.ref_prop_limit(e, s, start, sigma_ref="current")
    ini = C.ref_prop_limit(e, s, start, sigma_ref="initial")
    assert cur["mask"] != ini["mask"] and cur["m"] != ini["m"]  # 두 해석이 갈리는 곡선
    assert np.array_equal(pl.mask, np.asarray(cur["mask"])) and pl.m == cur["m"] and pl.sig_pl == cur["sig_pl"]
    assert not np.array_equal(pl.mask, np.asarray(ini["mask"]))
    E_cur = ED.fit_line(e[pl.mask], s[pl.mask]).E
    E_ini = C.ref_fit(e[np.asarray(ini["mask"])], s[np.asarray(ini["mask"])])[0]
    assert _rel(E_cur, C.ref_fit(e[pl.mask], s[pl.mask])[0]) <= TOL and _rel(E_cur, E_ini) > 1e-3


def test_o52b_m_formula_bounds():
    """③ m = min(max(5, ⌈(3σ̂_σ/(d·σ_ref))²⌉), max(5, ⌊(n − i_s)/4⌋))."""
    assert ED._smooth_points(0.0, 0.01, 1.0e7, 50) == 5
    assert ED._smooth_points(1.0e5, 0.01, 1.0e7, 50) == 9  # (3·1e5/1e5)² = 9
    assert ED._smooth_points(1.0e6, 0.01, 1.0e7, 50) == 50  # 900 → 상한
    assert ED._smooth_points(1.0e4, 0.01, 1.0e7, 50) == 5  # 0.09 → 하한 5
    # σ_ref ≤ 0 → 상한. |σ_ref|로 식을 쓰면 (3·1e5/(0.01·1e9))² = 9e-4 → 5가 되는 값으로 두 분기를 가른다
    assert ED._smooth_points(1.0e5, 0.01, -1.0e9, 50) == 50
    assert ED._smooth_points(1.0e5, 0.01, 1.0e9, 50) == 5
    assert ED._smooth_points(1.0e5, 0.01, 0.0, 50) == 50


# ======================================================================================
# (c) iso_chord · stress_band · user
# ======================================================================================
def test_o52c_iso_chord():
    e = np.round(np.arange(1, 61) * 1e-4, 12)
    s = 2.5e9 * e
    pts = _bend_points(e, s)
    m = ED.window_points("iso_chord", e, s, pts)
    assert np.array_equal(m, (e >= 5e-4) & (e <= 2.5e-3)) and m[4] and m[24] and not m[3] and not m[25]
    m2 = ED.window_points("iso_chord", e, s, pts, {"engine.elastic_direct.iso_strain_window": [0.001, 0.002]})
    assert np.array_equal(m2, (e >= 0.001) & (e <= 0.002))


def test_o52c_stress_band_five_consecutive():
    _e, s = C.sharp_knee(400, noise=0.0)
    s = s.copy()
    smax = float(s.max())
    i_spike = int(np.argmax(s >= 0.2 * smax))
    s[i_spike] = 0.45 * smax  # 위 문턱(0.4)을 한 점만 넘는 튄 점 — 구간을 끊지 않는다
    s[3] = 0.15 * smax  # 아래 문턱(0.1)을 한 점만 넘는 튄 점 — 시작으로 잡지 않는다
    m = ED.stress_band_points(s)
    assert np.array_equal(m, np.asarray(C.ref_stress_band(s)))
    idx = np.flatnonzero(m)
    assert idx[0] > 3 and idx[-1] > i_spike
    assert idx[0] == int(np.argmax(s[4:] >= 0.1 * smax)) + 4
    assert s[idx[-1]] >= 0.4 * smax and np.all(s[idx[-1]: idx[-1] + 5] >= 0.4 * smax)
    # 연속 5점이 없으면(문턱이 최대 바로 아래) 한 점 첫 도달
    t = np.array([0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 10.0])
    assert ED._first_reach(t, 9.5) == 9 == C.ref_first_reach(t, 9.5)
    assert ED._first_reach(t, 11.0) is None
    m2 = ED.stress_band_points(t, {"engine.elastic_direct.stress_band": [0.1, 0.95]})
    assert np.array_equal(m2, np.asarray(C.ref_stress_band(t, 0.1, 0.95)))
    # 하중 최대점 뒤(σ가 내려가는 가지)는 보지 않는다
    for name in sorted(CURVES):
        ee, ss = CURVES[name](400, 0.005, 2)
        assert np.array_equal(ED.window_points("stress_band", ee, ss, _bend_points(ee, ss)),
                              np.asarray(C.ref_stress_band(ss)))


def test_o52c_stress_band_upper_searched_from_lower():
    """위 문턱에 5점 연속이 없고(한 점 첫 도달로 물러섬) 아래 경계 앞에 b·σ_max를 넘는 튄 점이 있어도 창이 비지 않는다 —
    위 경계는 아래 경계 점부터 찾는다."""
    s = np.linspace(0.0, 1.0, 30)
    s[1] = 0.97  # 아래 경계(5점 연속 ≥ 0.1 → 3번 점) 앞의 튄 점
    cfg = {"engine.elastic_direct.stress_band": [0.1, 0.95]}  # ≥ 0.95는 1·28·29번 점뿐 — 5점 연속 없음
    m = ED.stress_band_points(s, cfg)
    assert np.array_equal(np.flatnonzero(m), np.arange(3, 29))
    assert np.array_equal(m, np.asarray(C.ref_stress_band(s, 0.1, 0.95)))


def test_o52c_user_window_axes():
    e, s = C.gentle_knee(200, noise=0.002, seed=5)
    pts = _bend_points(e, s)
    cases = {"strain": (e, [0.001, 0.004]), "stress": (s, [2.0e6, 1.2e7]),
             "displacement": (pts.x, [float(pts.x[10]), float(pts.x[60])])}
    for axis, (v, (lo, hi)) in cases.items():
        expect = (v >= lo) & (v <= hi)
        assert np.array_equal(ED.window_points("user", e, s, pts, user={axis: [lo, hi]}), expect)
        assert np.array_equal(ED.window_points("user", e, s, pts, user={"axis": axis, "lo": lo, "hi": hi}), expect)
    assert np.count_nonzero(ED.window_points("user", e, s, pts, user={"displacement": [pts.x[10], pts.x[60]]})) == 51
    for bad in ({"strain": [0, 1], "stress": [0, 1]}, {"force": [0, 1]}):
        with pytest.raises(ValueError):
            ED.window_points("user", e, s, pts, user=bad)
    with pytest.raises(ValueError):
        ED.window_points("user", e, s, pts)
    with pytest.raises(ValueError):
        ED.window_points("chord", e, s, pts)


# ======================================================================================
# (d) 회귀·SE·ρ_E·경고·run 실패
# ======================================================================================
@pytest.mark.parametrize("name", sorted(CURVES))
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_o52d_fit_line_matches_independent(name, seed):
    e, s = CURVES[name](400, 0.005, seed)
    for rule in ("prop_limit", "max_slope_band", "stress_band"):
        m = ED.window_points(rule, e, s, _bend_points(e, s))
        f = ED.fit_line(e[m], s[m])
        E, c, se, rho = C.ref_fit(e[m], s[m])
        assert f.n == int(np.count_nonzero(m))
        assert _rel(f.E, E) <= TOL and abs(f.c - c) <= TOL * abs(E) * float(np.max(e[m]))
        assert _rel(f.se, se) <= TOL and _rel(f.se_rel, se / E) <= TOL
        assert rho is not None and _rel(f.rho, rho) <= TOL


def test_o52d_halves_ratio_none_cases():
    e = np.linspace(1e-4, 1e-3, 5)
    assert ED.fit_line(e, 2e9 * e).rho is None  # 한쪽 점 < 3
    e = np.linspace(1e-4, 1e-3, 8)
    assert ED.fit_line(e, 2e9 * e).rho == pytest.approx(1.0, rel=1e-12)
    s = np.where(e <= e.mean(), 1.0e6 - 1e9 * e, 2e9 * e)  # 앞쪽 기울기 ≤ 0
    assert ED.fit_line(e, s).rho is None and C.ref_rho(list(e), list(s)) is None
    # 중점 (1 + 5)/2 = 3.0에 점이 있는 경우: 그 점은 앞쪽(ε ≤ 중점) — 앞 1·1.5·2·3, 뒤 4·4.5·5
    e = np.array([1.0, 1.5, 2.0, 3.0, 4.0, 4.5, 5.0])
    s = np.array([1.0, 1.6, 2.1, 3.5, 4.0, 4.3, 4.9])
    front, back = e <= 3.0, e > 3.0
    k_front = float(np.polyfit(e[front], s[front], 1)[0])
    k_back = float(np.polyfit(e[back], s[back], 1)[0])
    rho = ED.fit_line(e, s).rho
    assert rho == pytest.approx(k_back / k_front, rel=1e-12)
    assert rho == pytest.approx(C.ref_rho(list(e), list(s)), rel=1e-12)
    # 중점 점을 뒤쪽에 넣으면(앞 1·1.5·2, 뒤 3·4·4.5·5) 다른 값 — 위 단언이 경계 배정을 가른다
    alt = float(np.polyfit(e[e >= 3.0], s[e >= 3.0], 1)[0]) / float(np.polyfit(e[e < 3.0], s[e < 3.0], 1)[0])
    assert abs(alt / rho - 1.0) > 0.05
    f2 = ED.fit_line(np.array([1.0, 2.0]), np.array([1.0, 2.0]))
    assert f2.E == pytest.approx(1.0) and math.isnan(f2.se) and math.isnan(f2.se_rel)
    assert math.isnan(ED.fit_line(np.ones(5), np.arange(5.0)).E)  # ε 퍼짐 없음


def test_o52d_warning_thresholds_both_sides():
    e, s = C.linear(120, noise=0.01, seed=7)
    f = ED.fit_line(e, s)
    k = "engine.elastic_direct.se_rel_warn"
    assert ED.quality(f, {k: f.se_rel * (1 - 1e-9)})[0] is True
    assert ED.quality(f, {k: f.se_rel * (1 + 1e-9)})[0] is False
    assert ED.quality(f, {k: f.se_rel})[0] is False  # 같으면 경고 없음(>)
    # 직선성: |ρ_E − 1| > max(halves_tol, 3·se_rel)
    h = "engine.elastic_direct.halves_tol"
    for se_rel, tol in ((0.01, 0.15), (0.06, 0.15)):  # 앞은 halves_tol, 뒤는 3·se_rel이 임계
        lim = max(tol, 3 * se_rel)
        for side, expect in ((1 + 1e-9, True), (1 - 1e-9, False)):
            for sign in (1.0, -1.0):
                fit = ED.LineFit(1.0e9, 0.0, se_rel * 1.0e9, 100, 1.0 + sign * lim * side)
                assert ED.quality(fit, {h: tol})[1] is expect
    assert ED.quality(ED.LineFit(1.0e9, 0.0, 1.0e6, 100, None))[1] is False  # ρ 없음
    # 실제 곡선: 완만한 꺾임이 섞인 창(대역 하한까지 넓힌 user 창)은 nonlinear, 기본 임계에서
    e, s = C.gentle_knee(400, k=3.0)
    r = ED.estimate_run("user", e, s, _bend_points(e, s), user={"strain": [0.0, 0.02]})
    assert r.ok and r.nonlinear and abs(r.halves_ratio - 1) > 0.15


def test_o52d_no_automatic_window_shrink():
    """경고가 나도 창은 그대로 — E는 창 전체 회귀."""
    e, s = C.gentle_knee(400, k=3.0, noise=0.01, seed=2)
    pts = _bend_points(e, s)
    user = {"strain": [0.0, 0.02]}
    r = ED.estimate_run("user", e, s, pts, {"engine.elastic_direct.se_rel_warn": 1e-6}, user=user)
    assert r.ok and r.imprecise and r.nonlinear
    m = ED.window_points("user", e, s, pts, user=user)
    assert np.array_equal(r.mask, m) and r.points == int(np.count_nonzero(m))
    assert r.E_app == ED.fit_line(e[m], s[m]).E
    assert r.window == {"eps_lo": float(e[m].min()), "eps_hi": float(e[m].max()), "sig_lo": float(s[m].min()),
                        "sig_hi": float(s[m].max()), "x_lo": float(pts.x[m].min()), "x_hi": float(pts.x[m].max())}


def test_run_failure_reasons():
    """§8.9.8 run 실패: 빈 창 → n_W < min_points → E_app ≤ 0·비유한 순서. 변환 실패는 엔진이 사유로 만든다."""
    e, s = C.linear(100, noise=0.001, seed=1)
    pts = _bend_points(e, s)

    def run(user, cfg=None, sig=s):
        return ED.estimate_run("user", e, sig, pts, cfg, user={"strain": user})

    assert run([1.0, 2.0]).fail_reason == "empty_window"
    four = [float(e[10]), float(e[13])]
    five = [float(e[10]), float(e[14])]
    r4, r5 = run(four), run(five)
    assert (r4.ok, r4.fail_reason, r4.points) == (False, "too_few_points", 4)
    assert r5.ok and r5.points == 5
    assert run(five, {"engine.elastic_direct.min_points": 6}).fail_reason == "too_few_points"
    assert run(four, {"engine.elastic_direct.min_points": 3}).ok
    assert run([float(e[10]), float(e[11])], {"engine.elastic_direct.min_points": 2}).fail_reason == "too_few_points"
    neg = s.copy()
    neg[10:30] = -2.5e9 * e[10:30]
    assert run([float(e[10]), float(e[29])], sig=neg).fail_reason == "nonpositive_slope"
    flat = s.copy()
    flat[10:30] = 1.0e6
    assert run([float(e[10]), float(e[29])], sig=flat).fail_reason == "nonpositive_slope"
    for reason in ("no_poisson_ratio", "conversion_failed"):
        f = ED.RunEstimate.failure(reason, "max_slope_band")
        assert not f.ok and f.fail_reason == reason and math.isnan(f.E) and f.points == 0
    with pytest.raises(ValueError):
        ED.RunEstimate.failure("bad", "max_slope_band")
    assert set(ED.RUN_FAIL_REASONS) == {"too_few_points", "nonpositive_slope", "empty_window", "no_poisson_ratio",
                                        "conversion_failed"}


def test_run_factor_applies_correction():
    """④ E_r = K·E_app, SE_r = K·SE_app. `with_factor`는 창·E_app·SE_app를 바꾸지 않는다(μ̂ 재보정)."""
    e, s = C.toe(400, noise=0.005, seed=3)
    pts = _bend_points(e, s)
    r = ED.estimate_run("prop_limit", e, s, pts, factor=1.0129)
    assert r.ok and r.factor == 1.0129
    assert r.E == 1.0129 * r.E_app and r.SE == 1.0129 * r.SE_app and r.se_rel == r.SE_app / r.E_app
    r2 = r.with_factor(0.97)
    assert r2.E_app == r.E_app and r2.SE_app == r.SE_app and r2.mask is r.mask and r2.E == 0.97 * r.E_app


# ======================================================================================
# (f) 종류별 결합
# ======================================================================================
def _run(E: float, SE: float, K: float = 1.0) -> ED.RunEstimate:
    return ED.RunEstimate("max_slope_band", factor=K, fit=ED.LineFit(E, 0.0, SE, 50, 1.0))


def _fail() -> ED.RunEstimate:
    return ED.RunEstimate.failure("too_few_points", "max_slope_band")


def _t(key, kind, E, SE=2.0e6, *, n=1, **kw) -> ED.TestInput:
    return ED.TestInput(key, kind, [_run(E * (1 + 0.001 * i), SE) for i in range(n)], **kw)


def _direct(tests):
    """direct 모드 1.8 기본 결합(③ 적용)."""
    return ED.combine(tests, exclude_recommended=True)


def test_o52f_run_mean_and_se():
    for Es, SEs in (([2.30e9, 2.35e9, 2.28e9], [1.0e6, 1.2e6, 0.9e6]),  # 시편 간 산포가 큼
                    ([2.30e9, 2.301e9], [4.0e7, 5.0e7]),  # 곡선 안 잡음이 큼
                    ([2.31e9], [3.0e6])):  # run 1개 — 둘째 항 없음
        runs = [_run(E, SE) for E, SE in zip(Es, SEs)] + [_fail()]
        te = ED.estimate_test(runs)
        Et, se = C.ref_test_mean(Es, SEs)
        assert _rel(te.E, Et) <= TOL and _rel(te.se, se) <= TOL
        assert (te.n_runs, te.n_failed) == (len(Es), 1)
        assert (te.s_runs is None) == (len(Es) == 1)
    big, small = ED.estimate_test([_run(2.30e9, 4e7), _run(2.301e9, 5e7)]), ED.estimate_test(
        [_run(2.30e9, 1e6), _run(2.35e9, 1e6)])
    assert big.se == big.se_curve and _rel(small.se, small.s_runs / math.sqrt(2)) <= TOL
    assert ED.estimate_test([_fail(), _fail()]) is None
    # K를 곱한 run 값으로 평균
    te = ED.estimate_test([_run(2.0e9, 1e6, K=1.01), _run(2.1e9, 2e6, K=1.01)])
    assert _rel(te.E, C.ref_test_mean([2.02e9, 2.121e9], [1.01e6, 2.02e6])[0]) <= TOL


def test_o52f_kinds_are_combined_separately():
    tests = [_t("b1", "flexural", 2.40e9, 3e6, n=2), _t("c1", "compressive", 2.20e9, 5e6, n=3),
             _t("b2", "flexural", 2.45e9, 6e6), _t("c2", "compressive", 2.26e9, 4e6, n=2)]
    out = _direct(tests)
    assert list(out) == ["flexural", "compressive"]
    for kind, keys in (("flexural", ("b1", "b2")), ("compressive", ("c1", "c2"))):
        k = out[kind]
        assert k.used == keys and k.excluded == () and k.failure is None and k.rule == "inverse_variance"
        pairs = [C.ref_test_mean([r.E for r in t.runs], [r.SE for r in t.runs]) for t in tests if t.test_key in keys]
        assert _rel(k.value, C.ref_combine(pairs)) <= TOL
        assert _rel(k.se, 1.0 / math.sqrt(math.fsum(1.0 / (se * se) for _E, se in pairs))) <= TOL
    # 압축 값이 바뀌어도 굽힘 E는 그대로(서로 결합·대체하지 않음)
    tests2 = [t if t.kind == "flexural" else _t(t.test_key, "compressive", 3.0e9) for t in tests]
    assert _direct(tests2)["flexural"].value == out["flexural"].value
    assert _direct(tests2)["compressive"].value != out["compressive"].value


def test_o52f_exclusion_uncalibrated():
    cal, unc = _t("c1", "compressive", 2.30e9), _t("c2", "compressive", 2.10e9, uncalibrated=True)
    k = _direct([cal, unc])["compressive"]
    assert k.used == ("c1",) and k.value == ED.estimate_test(cal.runs).E and not k.uncalibrated_only
    assert k.excluded == (ED.Excluded("c2", "uncalibrated_compression", ED.estimate_test(unc.runs).E),)
    # 교정 압축이 없으면 빼지 않는다(비면 적용 안 함) — 미교정만 남으면 COMPRESSION_E_UNRELIABLE
    k = _direct([unc, _t("c3", "compressive", 2.12e9, uncalibrated=True)])["compressive"]
    assert k.used == ("c2", "c3") and k.excluded == () and k.uncalibrated_only
    # 교정 압축이 시험 실패로 빠지면 ① 적용 안 함
    dead = ED.TestInput("c1", "compressive", [_fail()])
    k = _direct([dead, unc])["compressive"]
    assert k.used == ("c2",) and k.uncalibrated_only
    assert k.excluded == (ED.Excluded("c1", "all_runs_failed", None),)
    # 굽힘 종류에는 영향 없음
    assert not _direct([_t("b1", "flexural", 2.4e9), unc])["flexural"].uncalibrated_only


def test_o52f_exclusion_friction_identified():
    inp = _t("c1", "compressive", 2.30e9, mu_class="input")
    ide = _t("c2", "compressive", 2.40e9, mu_class="identified")
    rec = _t("c3", "compressive", 2.35e9, mu_class="recommended")
    k = _direct([inp, ide])["compressive"]
    assert k.used == ("c1",) and k.user_input_remaining and k.identified_present
    assert k.excluded == (ED.Excluded("c2", "friction_identified", ED.estimate_test(ide.runs).E),)
    # 권장값 압축만으로는 μ 식별 압축을 빼지 않는다(순위 2·3)
    k = _direct([rec, ide])["compressive"]
    assert k.used == ("c3", "c2") and k.excluded == () and not k.user_input_remaining
    # (N1) 사용자 입력 μ 압축이 시험 실패·①로 빠지면 「없음」 — ②·③ 미적용
    k = _direct([ED.TestInput("c1", "compressive", [_fail()], mu_class="input"), ide, rec])["compressive"]
    assert k.used == ("c2", "c3") and not k.user_input_remaining
    assert k.excluded == (ED.Excluded("c1", "all_runs_failed", None),)
    unc_inp = replace(inp, uncalibrated=True)
    k = _direct([unc_inp, ide, rec])["compressive"]
    assert k.used == ("c2", "c3") and not k.user_input_remaining
    assert [x.reason for x in k.excluded] == ["uncalibrated_compression"]


def test_o52f_exclusion_friction_recommended():
    inp = _t("c1", "compressive", 2.30e9, mu_class="input")
    inp2 = _t("c4", "compressive", 2.32e9, 3e6, mu_class="input")
    rec = _t("c2", "compressive", 2.36e9, mu_class="recommended")
    ide = _t("c3", "compressive", 2.40e9, mu_class="identified")
    rcp = _t("c5", "compressive", 2.33e9, mu_class="recipe")
    k = _direct([inp, rec, inp2])["compressive"]
    assert k.used == ("c1", "c4")
    assert k.excluded == (ED.Excluded("c2", "friction_recommended", ED.estimate_test(rec.runs).E),)
    pairs = [C.ref_test_mean([r.E for r in t.runs], [r.SE for r in t.runs]) for t in (inp, inp2)]
    assert _rel(k.value, C.ref_combine(pairs)) <= TOL
    # femu 기록용·1.7 재현 설정은 ③ 없음
    k = ED.combine([inp, rec], exclude_recommended=False)["compressive"]
    assert k.used == ("c1", "c2") and k.excluded == ()
    # 순위 1: 사용자 입력 μ + 권장값 + μ 식별 → 압축 E = 사용자 입력 μ 압축들만, 판정 순서 ② → ③
    k = _direct([ide, rec, inp])["compressive"]
    assert k.used == ("c1",) and [x.reason for x in k.excluded] == ["friction_identified", "friction_recommended"]
    assert k.value == ED.estimate_test(inp.runs).E
    # 레시피 fric 압축(1.7 재현 설정)은 ③ 대상이 아니다
    k = _direct([inp, rcp])["compressive"]
    assert k.used == ("c1", "c5") and k.excluded == ()
    # 권장값끼리는 그대로 결합
    assert _direct([rec, replace(rec, test_key="c6")])["compressive"].excluded == ()


def test_o52f_no_test_and_edge_cases():
    out = _direct([_t("b1", "flexural", 2.4e9), ED.TestInput("c1", "compressive", [_fail(), _fail()])])
    assert out["flexural"].failure is None
    k = out["compressive"]
    assert (k.value, k.se, k.used, k.failure) == (None, None, (), "no_test")
    assert k.excluded == (ED.Excluded("c1", "all_runs_failed", None),)
    # se_t = 0(무잡음 극한)이면 그 시험들의 산술평균
    z = _direct([ED.TestInput("b1", "flexural", [_run(2.0e9, 0.0)]),
                 ED.TestInput("b2", "flexural", [_run(2.2e9, 0.0)]), _t("b3", "flexural", 9.9e9)])["flexural"]
    assert z.value == pytest.approx(2.1e9, rel=1e-15) and z.se == 0.0
    with pytest.raises(ValueError):
        _direct([_t("a", "flexural", 1e9), _t("a", "compressive", 1e9)])
    with pytest.raises(ValueError):
        _t("a", "compressive", 1e9, mu_class="fixed")
    # ③ 적용 여부는 호출자가 반드시 정한다(femu에서 실수로 적용하지 않게)
    with pytest.raises(TypeError):
        ED.combine([_t("b1", "flexural", 2.4e9)])  # type: ignore[call-arg]


def test_o52f_nonfinite_se_rejected_before_zero_branch():
    """se_t 비유한은 se 0인 시험이 함께 있어도 ValueError(무잡음 극한 분기보다 먼저 검사)."""
    nan_t = ED.TestInput("b2", "flexural", [_run(2.2e9, math.nan)])
    zero_t = ED.TestInput("b1", "flexural", [_run(2.0e9, 0.0)])
    for tests in ([zero_t, nan_t], [nan_t, zero_t], [nan_t, _t("b3", "flexural", 2.1e9)]):
        with pytest.raises(ValueError):
            _direct(tests)


def test_compression_rank():
    """§8.9.9 순위: 1 = 결합에 남은 사용자 입력 μ 압축, 2 = 다른 종류 시험과 결합(K1), 3 = 압축 단독(D4)."""
    for ui in (False, True):
        for ok in (False, True):
            assert ED.compression_rank(identified=False, user_input_remaining=ui, other_kinds=ok) is None
            assert ED.compression_rank(identified=True, user_input_remaining=True, other_kinds=ok) == 1
    assert ED.compression_rank(identified=True, user_input_remaining=False, other_kinds=True) == 2
    assert ED.compression_rank(identified=True, user_input_remaining=False, other_kinds=False) == 3
    # combine 결과에서 바로
    out = _direct([_t("b1", "flexural", 2.4e9), _t("c1", "compressive", 2.3e9, mu_class="recommended"),
                   _t("c2", "compressive", 2.4e9, mu_class="identified")])
    kc = out["compressive"]
    assert ED.compression_rank(identified=kc.identified_present, user_input_remaining=kc.user_input_remaining,
                               other_kinds=len(out) > 1) == 2


def test_joint_bounds():
    """§8.9.11 E 범위: (ii) E_d·[1 − r, 1 + r], (i) [E_d(μ_hi)·(1 − r), E_d(μ_lo)·(1 + r)], 원 범위와 교집합."""
    lo, hi = ED.joint_bounds(2.0e9)
    assert (lo, hi) == (2.0e9 * 0.98, 2.0e9 * 1.02)
    assert ED.joint_bounds(2.0e9, {"engine.elastic_direct.joint_e_bound_rel": 0.05}) == (2.0e9 * 0.95, 2.0e9 * 1.05)
    assert ED.joint_bounds(2.0e9, mu_range=(1.9e9, 2.0e9)) == (1.9e9 * 0.98, 2.0e9 * 1.02)
    assert ED.joint_bounds(2.0e9, mu_range=(2.0e9, 1.9e9)) == (1.9e9 * 0.98, 2.0e9 * 1.02)
    assert ED.joint_bounds(2.0e9, bounds=(1.97e9, None)) == (1.97e9, 2.0e9 * 1.02)
    assert ED.joint_bounds(2.0e9, bounds=(None, 2.01e9)) == (2.0e9 * 0.98, 2.01e9)
    assert ED.joint_bounds(2.0e9, bounds=(2.1e9, 3.0e9)) is None


# ======================================================================================
# 기본값 사본·순수 모듈
# ======================================================================================
def test_defaults_copy_matches_contract():
    """B-43 사본 규칙: 이 모듈의 `DEFAULTS` = module-boundaries.md §6·deploy.md §3.6 1.8 기본값(N-0 시험이 core/config.py와
    다시 대조)."""
    assert ED.DEFAULTS == {
        "engine.elastic_direct.min_points": 5,
        "engine.elastic_direct.se_rel_warn": 0.0125,
        "engine.elastic_direct.halves_tol": 0.15,
        "engine.elastic_direct.band_stress_floor": 0.1,
        "engine.elastic_direct.prop_limit_dev": 0.01,
        "engine.elastic_direct.prop_limit_window": [0.1, 0.8],
        "engine.elastic_direct.prop_limit_iterations": 2,
        "engine.elastic_direct.iso_strain_window": [0.0005, 0.0025],
        "engine.elastic_direct.stress_band": [0.1, 0.4],
        "engine.elastic_direct.joint_e_bound_rel": 0.02,
    }
    assert ED.cget(None, "engine.elastic_direct.min_points") == 5
    assert ED.cget({"engine.elastic_direct.min_points": 7}, "engine.elastic_direct.min_points") == 7

    class _Cfg:  # Config 모양(모르는 키는 KeyError) — 1.8 키가 아직 없는 설정에서도 사본으로 대체
        def get(self, key):
            raise KeyError(key)

    assert ED.cget(_Cfg(), "engine.elastic_direct.halves_tol") == 0.15


def test_module_is_pure():
    """I/O·레지스트리 의존 없음(module-boundaries.md §4.6): import는 표준 수치·타입과 `engine.alignment`뿐."""
    src = Path(ED.__file__).read_text(encoding="utf-8")
    mods = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            mods.add(node.module or "")
    assert mods <= {"__future__", "math", "collections.abc", "dataclasses", "typing", "numpy", "matobserver.engine"}
    assert "import alignment as AL" in src
