"""(1.7) 정렬 개정 — 계약 testspec.md §5.2(직선성 검사·탐색 영역 축소)·§5.3(출력 간격 `region`)·§5.4(잡음 백색성 비 R)·
§8.4(ν_t 보정), 완료 기준 module-boundaries.md §5.3 O-41 (a)–(e)(정렬 함수)·O-42 (a)–(c)(+(d) k₀)·O-43(함수).

* O-41 (a) 폴리머 불변: G2-압축 폴리머 픽스처 곡선(O-22–O-27 구성 8종 × 5000·2000점 × 시드 1–13 = 208)과 O-26 (i), 확장
  픽스처 polymer uniform·raw에서 축소 0회이고 시험측 정렬 전체가 1.6 동작 설정(`max_slope_search_max_iter = 0`,
  `noise_ratio_max = 1e9` — deploy.md §3.5 5·6번)과 비트 동일.
  (개발 중 git 2dca21b의 1.6 `alignment.py` 사본과도 208 곡선 전 필드 비트 동일을 따로 확인했다 — 시험은 저장소 밖 사본에
  기대지 않으려고 1.6 설정 경로와 비교한다.)
* O-41 (b)(c) 금속형 검출·정상화, (d) 미해소 분기와 `max_iter = 0`, (e) 해석측 탐색 한정·기록 필드.
* O-42 (a) σ̂_b·R 식, (b) 백색 곡선 비트 동일, (c) LTTB 검출·보정(§5.2 σ̂, §8.4 ν_t), (d) polymer lttb k₀.
* O-43 Δx_out 식·빈 Ω1·Ω2 = ∅·n_e 적용값·굽힘 같은 간격 조건·압축 스텝 수·`grid_min`·`output_max_steps`.

픽스처: `cmp_g2_lttb`(재료 polymer·metal × 경로 uniform·lttb·raw, 잡음 0.5%, 정렬 시드 1–5), `cmp_g2`/`mo_cmp_doubles`
(G2-압축 폴리머 곡선), `g2_seeds`(G2 굽힘 곡선).
"""

from __future__ import annotations

import functools
import math
import tempfile
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

import cmp_g2 as G
import cmp_g2_lttb as L
import g2_seeds as GS
import mo_cmp_doubles as CD
import mo_optim_doubles as D
from matobserver.core import errors as E
from matobserver.core.config import Config
from matobserver.core.types import CurveData
from matobserver.engine import alignment as AL
from matobserver.engine import friction_check as FC
from matobserver.engine.context import preprocess

#: 1.6 동작 설정(deploy.md §3.5 5·6번): 직선성 검사 끔 + R 보정 끔
OFF16 = {"alignment.max_slope_search_max_iter": 0, "alignment.noise_ratio_max": 1e9}
CFG = L._cfg()
CFG16 = L._cfg(OFF16)
NEW_CODES = {E.ALIGN_TOE_SEARCH_REDUCED, E.ALIGN_TOE_FIT_NONLINEAR, E.CURVE_NOISE_NOT_WHITE}
SEEDS13 = tuple(range(1, 14))

#: O-41 (a)·O-42 (b) G2-압축 폴리머 픽스처 구성 (h₀/D₀, μ, 공칭 변형률 상한) — O-22·O-23(1.0·1.5)·O-24(μ 3종)·h₀/D₀ 0.5·2.0
G2_POLY = [(1.5, 0.1, 0.02), (1.0, 0.1, 0.4), (1.5, 0.1, 0.4), (1.0, 0.05, 0.4), (1.0, 0.15, 0.4), (1.0, 0.3, 0.4),
           (0.5, 0.1, 0.4), (2.0, 0.1, 0.4)]

_SCALARS = ("x0", "k0", "F_peak", "X_l", "X_u", "x_fail", "x_e", "n_elastic", "n_plastic", "elastic_raw_points",
            "x_toe_fit_hi", "x_toe_window_m", "x_final", "cut_by", "toe_method")
_ARRAYS = ("x", "y", "grid", "f_exp")


def _diff16(a: AL.AlignedTest, b: AL.AlignedTest) -> str | None:
    """1.6 필드·배열·이슈·경고가 비트 동일하면 None, 아니면 처음 다른 이름."""
    for f in _SCALARS:
        va, vb = getattr(a, f), getattr(b, f)
        if not (va == vb or (va is None and vb is None)):
            return f
    for f in _ARRAYS:
        if not np.array_equal(getattr(a, f), getattr(b, f)):
            return f
    if not np.array_equal(a.region, b.region):
        return "region"
    if [i.code for i in a.issues] != [i.code for i in b.issues]:
        return "issues"
    if [w.code for w in a.warnings] != [w.code for w in b.warnings]:
        return "warnings"
    return None


def _g2_curve(hd, mu, st, n, seed, noise=0.005):
    m = G.MAT
    D0 = float(G.F["cylinder"]["D0"])
    x, F, *_ = CD.cmp_curve(E=m["E"], swift_p=tuple(m["swift"]), D0=D0, h0=hd * D0, mu=mu, strain_max=st, noise=noise,
                            seed=seed, C=0.0, n=n)
    return x, F


def _o26_curve(case, noise, seed):
    o = G.F["o26"]
    c = o["cases"][case]
    x, F, *_ = CD.cmp_curve(E=o["E"], swift_p=tuple(o["swift"]), D0=o["D0"], h0=c["h_over_D"] * o["D0"], mu=o["mu_true"],
                            strain_max=c["strain_max"], noise=noise, seed=seed, C=0.0, n=int(G.RAW_POINTS))
    return x, F


@functools.lru_cache(maxsize=None)
def _g2_rows():
    """(라벨, 1.7 기본, 1.6 동작 설정) AlignedTest — G2 폴리머 208 곡선 + O-26 (i) 무잡음·시드 1–13."""
    rows = []
    for n in (int(G.RAW_POINTS), 2000):
        for hd, mu, st in G2_POLY:
            for s in SEEDS13:
                x, F = _g2_curve(hd, mu, st, n, s)
                rows.append(((n, hd, mu, st, s), AL.prepare_test(x, F, None, CFG), AL.prepare_test(x, F, None, CFG16)))
    for nz, seeds in ((0.0, (0,)), (0.005, SEEDS13)):
        for s in seeds:
            x, F = _o26_curve("i", nz, s)
            rows.append((("o26i", nz, s), AL.prepare_test(x, F, None, CFG), AL.prepare_test(x, F, None, CFG16)))
    return tuple(rows)


@functools.lru_cache(maxsize=None)
def _ext(material, strain, path, noise=0.005, seeds=L.SEEDS, overrides=()):
    """확장 픽스처 곡선의 (곡선 dict, 1.7 AlignedTest) 시드별."""
    cfg = L._cfg(dict(overrides))
    out = []
    for s in seeds:
        c = L.make_curve(material, strain, noise, s, path)
        out.append((c, AL.prepare_test(c["x"], c["F"], None, cfg)))
    return tuple(out)


@functools.lru_cache(maxsize=None)
def _k_clean(material, strain):
    """무잡음 균일 5000점 곡선의 같은 규칙(1.7) k₀."""
    c = L.make_curve(material, strain, 0.0, 0, "uniform")
    return AL.prepare_test(c["x"], c["F"], None, CFG).k0


def _codes(at):
    return [w.code for w in at.warnings]


def _ctx(at, code):
    return next(dict(w.context) for w in at.warnings if w.code == code)


# ======================================================================================
# O-41 (a) 폴리머 불변 / O-42 (b) 백색 곡선
# ======================================================================================
def test_o41a_o42b_g2_polymer_bit_identical_to_16():
    rows = _g2_rows()
    assert len(rows) == 208 + 14
    diffs = [(lab, d) for lab, a, b in rows if (d := _diff16(a, b))]
    assert not diffs, diffs[:5]
    assert all(a.ok and a.toe_method == "max_slope" for _, a, _ in rows)
    assert all(a.toe_search_reductions == 0 and not a.toe_fit_nonlinear for _, a, _ in rows)
    assert not any(NEW_CODES & set(_codes(a)) for _, a, _ in rows)
    rho = np.array([a.toe_fit_rho for _, a, _ in rows if a.toe_fit_rho is not None])
    R = np.array([a.noise_ratio for _, a, _ in rows if a.noise_ratio is not None])
    print(f"\nO-41 (a) G2 폴리머 {len(rows)}곡선: ρ {rho.min():.3f}–{rho.max():.3f}, R {R.min():.2f}–{R.max():.2f}")
    assert rho.min() > 1.0 - CFG.get("alignment.max_slope_knee_tol")
    # O-42 (b): R < 1.5 → σ̂ 보정 없음, ν_t(§8.4)도 1.6과 비트 동일
    assert R.max() < 1.5 and not any(a.noise_corrected for _, a, _ in rows)
    assert all(FC.run_noise(a) == FC.run_noise(b) for _, a, b in rows)
    # 결과 기록 필드: 축소 없으면 x_srch = x_half − x₀, 해석측 한정 없음
    lab, a, _ = rows[0]
    x, F = _g2_curve(*lab[1:4], lab[0], lab[4])
    nm = AL.normalize(x, F, CFG, is_test=True)
    ih = int(np.argmax(nm.y >= 0.5 * float(np.max(nm.y))))
    assert a.x_toe_search_hi == float(nm.x[ih]) - a.x0 and a.sim_search_limit is None


@pytest.mark.parametrize("material", ["polymer", "metal"])
@pytest.mark.parametrize("path", ["uniform", "raw"])
def test_o41a_o42b_extended_white_paths(material, path):
    """확장 픽스처 균일·원시(백색 잡음) 곡선: R < 1.5(보정·경고 없음). polymer는 축소 0회·1.6과 비트 동일."""
    strain = 0.4
    cfg16 = L._cfg(OFF16)
    for c, at in _ext(material, strain, path, seeds=SEEDS13):
        assert at.noise_ratio is not None and at.noise_ratio < 1.5 and not at.noise_corrected
        assert E.CURVE_NOISE_NOT_WHITE not in _codes(at)
        if material == "polymer":
            assert at.toe_search_reductions == 0
            assert _diff16(at, AL.prepare_test(c["x"], c["F"], None, cfg16)) is None


# ======================================================================================
# O-41 (b) 금속형 검출 / (c) 정상화 수치
# ======================================================================================
@pytest.mark.parametrize("path", L.PATHS)
def test_o41b_metal_reduced_and_flagged(path):
    rows = _ext("metal", 0.4, path)
    for c, at in rows:
        assert at.ok and at.toe_search_reductions >= 1, (path, at.toe_search_reductions)
        ctx = _ctx(at, E.ALIGN_TOE_SEARCH_REDUCED)
        assert ctx["reductions"] == at.toe_search_reductions and 0.0 < ctx["search_ratio"] < 1.0
        assert ctx["search_ratio"] == at.toe_search_ratio
        # 조용히 틀린 k₀ 없음: 처음 영역 창 폭(축소 없었으면 쓰였을 폭)이 항복 변위를 넘는 시드는 반드시 표시
        nm = AL.normalize(c["x"], c["F"], CFG, is_test=True)
        Fp = float(np.max(nm.y))
        ih = int(np.argmax(nm.y >= 0.5 * Fp))
        w0 = AL.max_slope_window(nm.x, nm.y, ih, Fp, CFG, noise_div=(at.noise_ratio if at.noise_corrected else None))[0]
        assert w0 > c["x_yield"]  # 이 조합의 전제(1.6 측정: w/x_y 2.4–6.9)
        # 축소 후 x_srch·창 폭
        assert at.x_toe_search_hi is not None and at.x_toe_search_hi < float(nm.x[ih]) - at.x0
        assert at.sim_search_limit == at.x_toe_search_hi + max(at.x0, 0.0)


@pytest.mark.parametrize("path,med_max,max_max", [
    ("raw", 0.005, 0.015),  # 계약 O-41 (c): 중앙값 ≤0.5%·최대 ≤1.5% (개정 시 측정 +0.37%/1.09%)
    ("lttb", 0.005, 0.015),  # §5.4 보정 포함 같은 기준 (재측정 +0.45%/1.07% — 여유 0.05%p, 기준 완화 금지)
    ("uniform", None, 0.03),  # 균일 5000점은 최대 ≤3% (기록: −0.9%/2.0%)
])
def test_o41c_metal_k0_normalized(path, med_max, max_max):
    ref = _k_clean("metal", 0.4)
    rows = _ext("metal", 0.4, path)
    dev = np.array([at.k0 / ref - 1.0 for _, at in rows])
    x0 = np.array([at.x0 / c["x_yield"] for c, at in rows])
    print(f"\nO-41 (c) metal 0.4 {path}: k₀ 편차 {np.round(dev * 100, 3)}% 중앙 {np.median(dev) * 100:+.3f}% "
          f"최대 {np.abs(dev).max() * 100:.3f}%, |x₀|/x_y 최대 {np.abs(x0).max():.4f}")
    if med_max is not None:
        assert abs(float(np.median(dev))) <= med_max, dev
    assert np.abs(dev).max() <= max_max, dev
    assert np.abs(x0).max() <= 0.05, x0


# ======================================================================================
# O-41 (d) 미해소 분기·max_iter = 0
# ======================================================================================
def _metal06_uniform_seed1():
    c = L.make_curve("metal", 0.6, 0.005, 1, "uniform")
    nm = AL.normalize(c["x"], c["F"], CFG, is_test=True)
    return c, nm, float(np.max(nm.y))


def test_o41d_two_reductions_with_max_iter_1_is_nonlinear():
    """metal 공칭 0.6 균일 5000점 시드 1: 기본 설정 축소 2회(픽스처 고정). `max_iter = 1`이면 1회 축소 후 ρ가 여전히 꺾임 →
    `ALIGN_TOE_FIT_NONLINEAR`, 마지막 성공 맞춤(1회 축소 영역의 맞춤)을 유지."""
    c, nm, Fp = _metal06_uniform_seed1()
    full = AL.max_slope_fit(nm.x, nm.y, Fp, CFG)
    assert full.search_reductions == 2 and not full.nonlinear and full.rho >= 0.75
    cfg1 = L._cfg({"alignment.max_slope_search_max_iter": 1})
    one = AL.max_slope_fit(nm.x, nm.y, Fp, cfg1)
    assert one.search_reductions == 1 and one.nonlinear and one.rho < 0.75
    # 마지막 성공 맞춤 = 축소 1회 영역 [x_s, x_end1]의 ①–④ (축소 식을 따로 계산해 대조)
    f0 = AL.max_slope_fit(nm.x, nm.y, Fp, L._cfg({"alignment.max_slope_search_max_iter": 0}))
    ih = int(np.argmax(nm.y >= 0.5 * Fp))
    x_s = float(nm.x[0])
    x_end1 = min(f0.x_fit_hi + 0.5 * f0.w, x_s + 0.5 * (float(nm.x[ih]) - x_s))
    i1 = int(np.searchsorted(nm.x, x_end1, side="right")) - 1
    want = AL._max_slope_region(nm.x, nm.y, Fp, CFG, i1, float(np.max(nm.y[: i1 + 1])), w_abs=None, noise_div=None)
    assert (one.k, one.b, one.x_fit_hi, one.w) == (want.k, want.b, want.x_fit_hi, want.w)
    assert one.x_search_hi == float(nm.x[i1]) and one.search_ratio == (float(nm.x[i1]) - x_s) / (float(nm.x[ih]) - x_s)
    assert (one.k, one.b) != (full.k, full.b)
    at = AL.prepare_test(c["x"], c["F"], None, cfg1)
    assert at.ok and at.k0 == one.k and at.toe_fit_nonlinear
    assert _ctx(at, E.ALIGN_TOE_FIT_NONLINEAR) == {"rho": one.rho}
    assert _ctx(at, E.ALIGN_TOE_SEARCH_REDUCED)["reductions"] == 1


def test_o41d_max_iter_0_disables_check_bit_identical():
    """`max_iter = 0`: 검사 자체를 하지 않는다 — ρ 없음·축소 없음·경고 없음, 1.6 맞춤(축소 전 ①–④)과 비트 동일."""
    c, nm, Fp = _metal06_uniform_seed1()
    cfg0 = L._cfg({"alignment.max_slope_search_max_iter": 0})
    f = AL.max_slope_fit(nm.x, nm.y, Fp, cfg0)
    ih = int(np.argmax(nm.y >= 0.5 * Fp))
    base = AL._max_slope_region(nm.x, nm.y, Fp, cfg0, ih, 0.5 * Fp, w_abs=None, noise_div=None)
    assert (f.k, f.b, f.x_fit_lo, f.x_fit_hi, f.w, f.w_n, f.capped) == (base.k, base.b, base.x_fit_lo, base.x_fit_hi, base.w,
                                                                       base.w_n, base.capped)
    assert f.rho is None and f.search_reductions == 0 and not f.nonlinear and f.x_search_hi == float(nm.x[ih])
    at = AL.prepare_test(c["x"], c["F"], None, cfg0)
    assert at.ok and at.k0 == f.k and at.toe_search_reductions == 0 and at.toe_fit_rho is None
    assert not ({E.ALIGN_TOE_SEARCH_REDUCED, E.ALIGN_TOE_FIT_NONLINEAR} & set(_codes(at)))
    # 1.6 동작 설정(+ R 보정 끔)도 같다
    assert _diff16(at, AL.prepare_test(c["x"], c["F"], None, CFG16)) is None


def test_o41d_too_few_points_after_shrink_keeps_initial_fit():
    """점 부족 합성 곡선: 첫 맞춤 구간에 꺾임(ρ < 0.75)이 있지만 줄인 영역의 원본 점 < `min_raw_points` → 축소 없이
    `ALIGN_TOE_FIT_NONLINEAR`, 맞춤은 처음 것(1.6과 같음)."""
    x = np.linspace(0.0, 4.0, 2001)
    y = 1000.0 * np.minimum(x, 0.01) + 10.0 * np.maximum(x - 0.01, 0.0)  # 탄성 5칸, 창 폭(0.02·L_s)이 항복 변위의 3배
    Fp = float(np.max(y))
    cfg0 = L._cfg({"alignment.max_slope_search_max_iter": 0})
    f0 = AL.max_slope_fit(x, y, Fp, cfg0)
    ih = int(np.argmax(y >= 0.5 * Fp))
    rho0 = AL._fit_rho(x, y, f0, ih)
    assert rho0 is not None and rho0 < 0.75
    x_new = min(f0.x_fit_hi + 0.5 * f0.w, float(x[0]) + 0.5 * (float(x[ih]) - float(x[0])))
    assert int(np.searchsorted(x, x_new, side="right")) < int(CFG.get("alignment.min_raw_points"))  # 새 영역 점 수
    f = AL.max_slope_fit(x, y, Fp, CFG)
    assert f.nonlinear and f.search_reductions == 0 and f.rho == rho0 and (f.k, f.b) == (f0.k, f0.b)
    at = AL.prepare_test(x, y, None, CFG)
    assert _ctx(at, E.ALIGN_TOE_FIT_NONLINEAR) == {"rho": rho0}
    assert E.ALIGN_TOE_SEARCH_REDUCED not in _codes(at) and at.sim_search_limit is None


def test_o41d_rho_skipped_when_too_few_points_per_half():
    """앞·뒤 원본 점이 각각 3개 미만이면 ρ 없음 → 축소하지 않는다(1.6 결과 그대로)."""
    x = np.linspace(0.0, 4.0, 1001)
    y = 1000.0 * np.minimum(x, 0.01) + 10.0 * np.maximum(x - 0.01, 0.0)
    Fp = float(np.max(y))
    f = AL.max_slope_fit(x, y, Fp, CFG)
    f0 = AL.max_slope_fit(x, y, Fp, L._cfg({"alignment.max_slope_search_max_iter": 0}))
    assert f.rho is None and f.search_reductions == 0 and not f.nonlinear and (f.k, f.b) == (f0.k, f0.b)


def test_o41_linear_and_knee_rho_values():
    """ρ의 뜻: 직선 맞춤 구간 ≈ 1, 꺾임 포함 ≪ 1 (§5.2 표 측정 범위와 같은 쪽)."""
    for _, at in _ext("polymer", 0.4, "raw"):
        assert 0.92 <= at.toe_fit_rho <= 1.07
    c, nm, Fp = _metal06_uniform_seed1()
    f0 = AL.max_slope_fit(nm.x, nm.y, Fp, L._cfg({"alignment.max_slope_search_max_iter": 0}))
    assert AL._fit_rho(nm.x, nm.y, f0, int(np.argmax(nm.y >= 0.5 * Fp))) < 0.44


# ======================================================================================
# O-41 (e) 해석측 탐색 한정 (정렬 함수)
# ======================================================================================
def _metal_raw_test():
    c, at = _ext("metal", 0.4, "raw")[0]
    assert at.toe_search_reductions == 1
    return c, at


def _stiffening_sim(at):
    """해석 곡선(원 x): [0, 0.6·x_lim] 기울기 k₁, 0.05·k₁ 평탄, 2·x_lim부터 1.5·k₁ 강화(기하 강화 흉내) — 탐색을 한정하지
    않으면 「가장 가파른 직선 구간」이 한정 끝 뒤의 강화 구간에서 잡힌다."""
    lim = at.sim_search_limit
    k1 = at.k0
    xs = np.linspace(0.0, 8.0 * lim, 8001)
    a, b = 0.6 * lim, 2.0 * lim
    ys = k1 * np.minimum(xs, a) + 0.05 * k1 * np.clip(xs - a, 0.0, b - a) + 1.5 * k1 * np.maximum(xs - b, 0.0)
    return xs, ys, k1


def test_o41e_sim_search_limited_to_test_search_end():
    c, at = _metal_raw_test()
    nm_t = AL.normalize(c["x"], c["F"], CFG, is_test=True)
    # x_srch = 시험측 최종 x_end − x₀(원점 이동 후 좌표), 한정 끝 = x_srch + max(x₀,exp, 0)(해석 원 x)
    assert at.sim_search_limit == at.x_toe_search_hi + max(at.x0, 0.0)
    f_t = AL.max_slope_fit(nm_t.x, nm_t.y, float(np.max(nm_t.y)), CFG,
                           noise_div=(at.noise_ratio if at.noise_corrected else None))
    assert at.x_toe_search_hi == f_t.x_search_hi - at.x0
    xs, ys, k1 = _stiffening_sim(at)
    pair = AL.align_sim(at, CurveData(xs, ys, "displacement", "force"), CFG)
    nn = AL.normalize(xs, ys, CFG, is_test=False)
    Fp = float(np.max(nn.y))
    lim = AL.max_slope_fit(nn.x, nn.y, Fp, CFG, w_abs=at.x_toe_window_m, x_limit=at.sim_search_limit)
    free = AL.max_slope_fit(nn.x, nn.y, Fp, CFG, w_abs=at.x_toe_window_m)
    assert pair.k0_sim == lim.k
    assert lim.x_search_hi <= at.sim_search_limit < free.x_search_hi  # 한정이 실제로 걸림(x_half보다 앞)
    assert lim.k == pytest.approx(k1, rel=1e-6) and free.k > 1.3 * k1
    assert lim.rho is None and lim.search_reductions == 0  # 해석측은 직선성 검사·축소 없음


def test_o41e_sim_limit_combined_with_elastic_stage_takes_narrower():
    c, at = _metal_raw_test()
    xs, ys, k1 = _stiffening_sim(at)
    sim = CurveData(xs, ys, "displacement", "force")
    p_el = AL.align_sim(at, sim, CFG, elastic_only=True)
    nn = AL.normalize(xs, ys, CFG, is_test=False)
    m = nn.x <= float(at.x_e) + max(float(at.x0), 0.0)
    assert int(np.sum(m)) >= 3
    want = AL.max_slope_fit(nn.x[m], nn.y[m], float(np.max(nn.y[m])), CFG, w_abs=at.x_toe_window_m,
                            x_limit=at.sim_search_limit)
    assert p_el.k0_sim == want.k


def test_o41e_sim_limit_not_applied_cases():
    """한정 점 < 3개이거나 한정 끝이 해석 x_half 뒤면 한정하지 않는다. 축소 없는 시험측 run은 한정 없음."""
    x = np.linspace(0.0, 1e-3, 2001)
    y = 2e7 * np.minimum(x, 2e-4) + 1e6 * np.maximum(x - 2e-4, 0.0)
    Fp = float(np.max(y))
    w = 1e-5
    free = AL.max_slope_fit(x, y, Fp, CFG, w_abs=w)
    for lim in (float(x[1]) + 1e-12, 0.99e-3):  # 점 2개 / x_half 뒤
        f = AL.max_slope_fit(x, y, Fp, CFG, w_abs=w, x_limit=lim)
        assert (f.k, f.b, f.x_search_hi) == (free.k, free.b, free.x_search_hi)
    f3 = AL.max_slope_fit(x, y, Fp, CFG, w_abs=w, x_limit=float(x[2]))  # 점 3개면 한정
    assert f3.x_search_hi == float(x[2])
    _, at_p = _ext("polymer", 0.4, "raw")[0]
    assert at_p.toe_search_reductions == 0 and at_p.sim_search_limit is None


# ======================================================================================
# O-42 (a) σ̂_b·R 식 / (c) LTTB 검출·보정 / (d) polymer lttb k₀
# ======================================================================================
def test_o42a_formula_and_none_cases():
    y = np.array([0.0, 1.0, 3.0, 2.0, 5.0, 4.0, 7.0, 9.0, 8.0, 6.0, 10.0, 12.0])
    m = 3
    yb = y.reshape(4, 3).mean(axis=1)
    d = np.diff(yb)
    want = math.sqrt(3) * 1.4826 * float(np.median(np.abs(d - np.median(d)))) / math.sqrt(2.0)
    assert AL.noise_sigma_block(y, m) == want
    assert AL.noise_sigma_block(y[:11], m) == AL.noise_sigma_block(y[:9], m)  # 남는 끝 점 버림
    rng = np.random.default_rng(7)
    Rs = []
    for s in range(1, 11):
        yy = 5.0 * np.linspace(0.0, 1.0, 5000) + np.random.default_rng(s).normal(0.0, 0.01, 5000)  # 추세 + 백색 잡음
        R = AL.noise_ratio(yy, CFG)
        assert R == AL.noise_sigma(yy) / AL.noise_sigma_block(yy, 8)
        Rs.append(R)
    print(f"\nO-42 (a) 백색 잡음 R {np.round(Rs, 3)}")
    assert all(0.75 <= r <= 1.25 for r in Rs)
    # 블록 수 < noise_min_blocks(32) → None, 32개면 값
    yy = rng.normal(0.0, 1.0, 8 * 32)
    assert AL.noise_ratio(yy[:-1], CFG) is None and AL.noise_ratio(yy, CFG) is not None
    # σ̂ = 0 → None (등간격 직선: 이웃 차분이 모두 같음 / 상수)
    assert AL.noise_ratio(np.linspace(0.0, 1.0, 1000), CFG) is None
    assert AL.noise_ratio(np.zeros(1000), CFG) is None
    # 무잡음 매끈한 곡선은 R ≪ 1 (판정하지 않음)
    R0 = AL.noise_ratio(np.tanh(np.linspace(0.0, 3.0, 5000)), CFG)
    assert R0 is not None and R0 < 0.2 and AL.noise_divisor(R0, CFG) is None
    assert AL.noise_divisor(1.5, CFG) is None and AL.noise_divisor(1.5000001, CFG) == 1.5000001
    assert AL.noise_divisor(3.0, Config({"alignment.noise_ratio_max": 1e9})) is None


@pytest.mark.parametrize("material,strain", [("polymer", 0.4), ("polymer", 0.1), ("metal", 0.4), ("metal", 0.1)])
def test_o42c_lttb_detected_and_corrected(material, strain):
    rows = _ext(material, strain, "lttb", seeds=SEEDS13)
    ratios, nus = [], []
    for c, at in rows:
        assert at.noise_ratio > 1.5 and at.noise_corrected
        assert _ctx(at, E.CURVE_NOISE_NOT_WHITE) == {"noise_ratio": at.noise_ratio}
        nm = AL.normalize(c["x"], c["F"], CFG, is_test=True)
        assert at.noise_ratio == AL.noise_ratio(nm.y, CFG)
        ih = int(np.argmax(nm.y >= 0.5 * float(np.max(nm.y))))
        ratios.append(AL.noise_sigma(nm.y[: ih + 1]) / at.noise_ratio / c["sigma"])
        # §8.4 ν_t: 같은 보정 σ̂_r/R
        raw = FC.run_noise(replace(at, noise_corrected=False))
        assert FC.run_noise(at) == pytest.approx(raw / at.noise_ratio, rel=1e-12)
        nus.append(FC.run_noise(at))
    R = np.array([a.noise_ratio for _, a in rows])
    print(f"\nO-42 (c) {material} {strain} lttb: R {R.min():.2f}–{R.max():.2f}, 보정 후 탐색 영역 σ̂/σ 중앙 "
          f"{np.median(ratios):.3f}({min(ratios):.2f}–{max(ratios):.2f})")
    assert 0.8 <= float(np.median(ratios)) <= 1.25


def test_o42c_window_uses_corrected_sigma():
    """보정 σ̂는 §5.2 창 폭 w_n에 들어간다(보정 끔 설정과 비교)."""
    c, at = _ext("polymer", 0.4, "lttb")[0]
    at_off = AL.prepare_test(c["x"], c["F"], None, L._cfg({"alignment.noise_ratio_max": 1e9}))
    nm = AL.normalize(c["x"], c["F"], CFG, is_test=True)
    Fp = float(np.max(nm.y))
    ih = int(np.argmax(nm.y >= 0.5 * Fp))
    assert at.x_toe_window_m == AL.max_slope_window(nm.x, nm.y, ih, Fp, CFG, noise_div=at.noise_ratio)[0]
    assert at_off.x_toe_window_m == AL.max_slope_window(nm.x, nm.y, ih, Fp, CFG)[0]
    assert at.x_toe_window_m < at_off.x_toe_window_m
    assert not at_off.noise_corrected and E.CURVE_NOISE_NOT_WHITE not in _codes(at_off)


def test_o42d_polymer_lttb_k0():
    ref = _k_clean("polymer", 0.4)
    dev = np.array([at.k0 / ref - 1.0 for _, at in _ext("polymer", 0.4, "lttb")])
    print(f"\nO-42 (d) polymer 0.4 lttb k₀ 편차 {np.round(dev * 100, 3)}%")
    assert abs(float(np.median(dev))) <= 0.005 and np.abs(dev).max() <= 0.015


# ======================================================================================
# O-43 출력 간격 region (함수)
# ======================================================================================
#: O-43 합성 곡선용(토우 맞춤 max_slope) 설정
CMS = {"alignment.toe_method": "max_slope"}
X_Y_SHORT = 1.2e-5  # Ω1 ≈ 1.5%: (x_e − X_l)/n_e 항이 Δx_Ω2/k보다 작다(n_e 20·24 모두)


def _cms(**kw):
    return Config({**CMS, **{f"alignment.{k}": v for k, v in kw.items()}})


def _bilinear(n=3000, x_y=4e-4, x_max=2e-3, k=2e7, noise=0.0, seed=1):
    x = np.linspace(0.0, x_max, n)
    y = k * np.minimum(x, x_y) + 0.05 * k * np.maximum(x - x_y, 0.0)
    if noise:
        y = y + np.random.default_rng(seed).normal(0.0, noise * np.max(y), n)
        y[0] = 0.0
    return x, y


@pytest.mark.parametrize("x_y", [X_Y_SHORT, 4e-4])  # 탄성 항 지배 / Ω2 항 지배
def test_o43_formula(x_y):
    x, y = _bilinear(x_y=x_y)
    at = AL.prepare_test(x, y, None, _cms())
    assert at.ok and at.n_plastic > 0 and at.x_e > at.X_l
    k = 4.0
    dx2 = (at.X_u - at.x_e) / at.n_plastic
    for ne in (20, 30, 200):  # 적용값 하한 4·toe_fit_min_points = 20 이상
        cfg = _cms(output_elastic_min_steps=ne)
        want = min(dx2 / k, (at.x_e - at.X_l) / ne)
        assert AL.output_dx(at, cfg) / k == pytest.approx(want, rel=1e-12)
        o = AL.output_intervals(AL.output_dx(at, cfg), 0.002, 4.0, cfg)
        assert o["mo_dtout"] == pytest.approx(want / (0.002 / 4.0), rel=1e-12) and o["mo_dtmax"] == o["mo_dtout"]
    # 시간 기준축: dt_out = Δx_out(시간 격자) 그대로
    assert AL.output_intervals(AL.output_dx(at, _cms()), 1.0, 1.0, _cms(), axis="time")["mo_dtout"] == pytest.approx(
        min(dx2 / k, (at.x_e - at.X_l) / 20), rel=1e-12)


def test_o43_elastic_min_steps_applied_value():
    """(12-03 메인 결정) n_e 적용값 = max(설정값, 4·toe_fit_min_points), 기본 설정값 20(1.7 초안: 12, 2·toe_fit_min_points + 2)."""
    assert AL.elastic_min_steps(Config()) == 20
    assert AL.elastic_min_steps(Config({"alignment.toe_fit_min_points": 6})) == 24
    assert AL.elastic_min_steps(Config({"alignment.output_elastic_min_steps": 1})) == 20  # 4·5, 오류 없이 올려 씀
    assert AL.elastic_min_steps(Config({"alignment.output_elastic_min_steps": 30})) == 30
    x, y = _bilinear(x_y=X_Y_SHORT)
    at = AL.prepare_test(x, y, None, _cms())
    L1 = at.x_e - at.X_l
    assert 4.0 * L1 / 20 < (at.X_u - at.x_e) / at.n_plastic  # 이 곡선은 탄성 항이 지배
    assert AL.output_dx(at, _cms(toe_fit_min_points=6)) == pytest.approx(4.0 * L1 / 24, rel=1e-12)
    assert AL.output_dx(at, _cms()) == pytest.approx(4.0 * L1 / 20, rel=1e-12)
    assert AL.output_dx(at, _cms(output_elastic_min_steps=1)) == AL.output_dx(at, _cms())


def test_o43_empty_omega1_uses_omega2_interval():
    """Ω1이 빈 구간(x_e ≤ X_l) 합성 케이스: Δx_out = Δx_Ω2/k > 0 (0 간격·무한 스텝 없음)."""
    X_l, X_u, n1, n2 = 0.0, 2e-3, 30, 170
    g1 = np.linspace(X_l, X_l, n1)
    g2 = np.linspace(X_l, X_u, n2 + 1)[1:]
    grid = np.concatenate([g1, g2])
    region = np.array(["elastic"] * n1 + ["plastic"] * n2, dtype=object)
    at = AL.AlignedTest("r", "displacement", grid, grid, 0.0, 1.0, 1.0, X_l, X_u, X_u, X_l, grid, region, grid, n1, n2, 0)
    dx = AL.output_dx(at, Config())
    assert math.isfinite(dx) and dx > 0 and dx == pytest.approx((X_u - X_l) / n2, rel=1e-12)
    info: dict = {}
    o = AL.output_intervals(dx, X_u, 1.0, Config(), info=info)
    assert o["mo_dtout"] > 0 and info["steps_applied"] == round(4 * n2) and not info["capped"]


def test_o43_no_omega2_same_as_16():
    x, y = _bilinear()
    at = AL.prepare_test(x, y, None, _cms(), has_plastic=False)
    assert at.n_plastic == 0
    assert AL.output_dx(at, Config()) == at.grid_dx_min
    assert AL.output_intervals(AL.output_dx(at, Config()), 0.002, 4.0, Config()) == \
        AL.output_intervals(at.grid_dx_min, 0.002, 4.0, Config())


def test_o43_grid_min_rule_bit_identical_and_bad_rule():
    x, y = _bilinear(x_y=X_Y_SHORT)
    at = AL.prepare_test(x, y, None, _cms())
    g = _cms(output_rule="grid_min")
    assert AL.output_dx(at, g) == at.grid_dx_min
    assert AL.output_dx(at, _cms()) != at.grid_dx_min  # 이 곡선에서는 region이 다른 간격
    with pytest.raises(ValueError):
        AL.output_dx(at, {"alignment.output_rule": "nope"})


def _bending_aligned(noise, seed, root):
    x, F, _ = GS.curve(noise, seed)
    t = D.make_test("t1", [D.make_run("r", x, F, width=GS.W, thickness=GS.H, span=GS.L)], D.make_manifest(),
                    {"kind": "box", "dimensions": {"total_length": GS.TL}}, store_dir=root)
    slot = {"slot": "body", "role": "identify", "material_model": "mat024_table", "reference": D.reference()}
    svc = D.FakeServices(root, D.make_registry(), Config({}))
    prep = preprocess(D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {})), svc)
    return next(iter(prep.tests[0].runs[0].aligned.values())), svc.config


def test_o43_bending_g2_same_interval_as_16(tmp_path):
    """굽힘 G2 픽스처(엔진 전처리 시험측 정렬, 무잡음 + 시드 1–13): round(N·f) ≥ 30 → `region`과 1.6 `grid_min`의 mo_dtout 비트 동일."""
    N = 200
    for i, (noise, seed) in enumerate([(0.0, 0)] + [(0.005, s) for s in GS.SEEDS]):
        root = tmp_path / f"b{i}"
        root.mkdir()
        at, cfg = _bending_aligned(noise, seed, root)
        f = (at.x_e - at.X_l) / (at.X_u - at.X_l)
        assert round(N * f) >= int(cfg.get("alignment.elastic_min_points")) and at.n_elastic == round(N * f)
        assert AL.output_dx(at, cfg) == at.grid_dx_min
        assert AL.output_intervals(AL.output_dx(at, cfg), GS.VDMAX, 1.0, cfg) == AL.output_intervals(
            at.grid_dx_min, GS.VDMAX, 1.0, cfg)


def test_o43_short_elastic_bending_like_curve_differs():
    """round(N·f) < 30(탄성 구간이 짧은 곡선)이면 1.6은 Ω1 간격(하한 30점), 1.7은 Ω2 간격 → 출력 간격이 다르다."""
    x, y = _bilinear(x_y=1e-4)
    at = AL.prepare_test(x, y, None, Config())
    f = (at.x_e - at.X_l) / (at.X_u - at.X_l)
    assert round(200 * f) < 30 and at.n_elastic == 30
    dx2 = float(np.min(np.diff(np.concatenate([[at.x_e], at.grid[at.region == "plastic"]]))))
    assert at.grid_dx_min < dx2 and AL.output_dx(at, Config()) == dx2


def test_o43_compression_polymer_steps(tmp_path):
    """압축 폴리머 픽스처(O-23 구성 h₀/D₀ 1.0, 5000점, 잡음 0.5%, 시드 1–13, 엔진 전처리) 출력 스텝 수 중앙값(계산값
    X_u·k/Δx_ref): 1.6 1,711 → 1.7 729(±1), n_e 8·20(기본)·30 같은 값(Ω2 간격 지배)."""
    old, new = [], {8: [], 20: [], 30: []}
    for s in SEEDS13:
        root = tmp_path / f"c{s}"
        root.mkdir()
        t, _ = G.cyl_test("t1", hd=1.0, mu_true=0.1, strain_max=0.4, noise=0.005, seed=s, root=root, barrel=False,
                          friction={"mode": "fixed", "value": 0.1})
        spec = D.make_spec([t], [G.slot_input("mat024_table")], optimizer=("", {}), elastic_optimizer=("", {}),
                           solver=("surrogate_compression", {}), max_evaluations=160)
        prep = preprocess(spec, G._svc(root))
        at = next(iter(prep.tests[0].runs[0].aligned.values()))
        old.append(at.X_u * 4.0 / at.grid_dx_min)
        for ne in new:
            new[ne].append(at.X_u * 4.0 / AL.output_dx(at, Config({"alignment.output_elastic_min_steps": ne})))
    print(f"\nO-43 압축 폴리머 스텝 수 중앙값 1.6 {np.median(old):.1f} → 1.7 {np.median(new[20]):.1f}")
    assert abs(np.median(old) - 1711) <= 1 and abs(np.median(new[20]) - 729) <= 1
    assert new[8] == new[20] == new[30]


def test_o43_output_max_steps_cap():
    o0 = AL.output_intervals(1e-6, 0.002, 4.0, Config())  # 스텝 = 4·2e-3/1e-6 = 8000
    info: dict = {}
    o = AL.output_intervals(1e-6, 0.002, 4.0, Config({"alignment.output_max_steps": 1000}), info=info)
    assert info == {"steps_requested": 8000, "steps_applied": 1000, "capped": True}
    assert o["mo_dtout"] == 4.0 / 1000 and o["mo_dtmax"] == o["mo_dtout"] and o["mo_dtplt"] == o0["mo_dtplt"]
    info2: dict = {}
    o2 = AL.output_intervals(1e-6, 0.002, 4.0, Config({"alignment.output_max_steps": 9000}), info=info2)
    assert o2 == o0 and info2 == {"steps_requested": 8000, "steps_applied": 8000, "capped": False}
    assert set(o0) == {"mo_dtout", "mo_dtplt", "mo_dtmax"}  # 반환 키는 1.6과 같다(엔진 파라미터로 그대로 들어감)
