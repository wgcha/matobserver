"""G2-압축 확장: 금속형 재료·LTTB 축약 경로 (설계 검토 H1·H2, 「즉시 보완 묶음 C」). 픽스처 `cmp_g2_lttb`.

사용자 결정(2026-12-01): G4 압축 대상은 폴리머만, 곡선은 원본(`/source`). 따라서 아래 strict xfail은 **지원 범위 밖 조합의
알려진 한계**를 고정한 것이고, 계약 1.7(H1 창 폭 가드·경고, H2 σ̂ 추정 교체)의 통과 기준으로 쓴다 — 1.7 구현으로 XPASS가
되면 strict라 실패하므로 그때 xfail을 걷어낸다.

조합: 재료 polymer(G2 픽스처, σy/E 1.8%)·metal(E 70 GPa, Swift 500 MPa·0.01·0.2, σy/E 0.28%) × 공칭 변형률 0.4·0.1 ×
곡선 경로 uniform(균일 5000점 + 잡음, 기존 G2 경로)·lttb(원시 20000점 + 잡음 → LTTB 5000점)·raw(원시 20000점 + 잡음).
잡음 = N(0, (0.005·max|F|)²)(G2-압축 잡음 모델), 설정은 전부 기본값(`toe_method = max_slope`는 압축 기본).

판정 기준(module-boundaries.md §5.3, 새 기준을 만들지 않고 기존 G2-압축 기준을 적용):
* 전체 식별(O-23 구성: μ 고정 0.1, h₀/D₀ = 1.0, `mat024_table`) — 테이블 노드 오차 중앙값 ≤3%·최대 ≤5%, J/J(참값) ≤1.2
  전 시드(O-23). E는 O-23이 판정하지 않고(압축 단독·C 없음은 `COMPRESSION_E_UNRELIABLE` 경고 대상) 시드가 3개라
  O-22 잡음 기준 가운데 시드별 상한(최대 ≤1.5%)만 참고 기준으로 쓴다. 중앙값 ≤0.5%는 적용하지 않는다 — 13시드 측정에서
  폴리머·공칭 0.4는 |E| 중앙/최대 0.54/1.21%(raw)·0.64/2.46%(lttb), 금속·공칭 0.1은 0.33/0.73%(uniform)·0.33/0.81%(lttb)로,
  폴리머는 O-22 수치를 그대로 옮기면 넘는다(O-23 구성의 E 기준은 계약에 없음 — 1.7에서 정할 항목).
* 정렬 단계 k₀ — 잡음 없는 같은 곡선(균일 5000점)의 k₀ 대비 편차에 O-22 잡음 기준을 준용(E ∝ k₀). 잡음 없는 k₀ 자체는
  E·A₀/h₀ 대비 폴리머 +2–3%·금속 +0.4%로, 단면 증가·마찰의 기하 효과이지 알고리즘 오차가 아니다(O-29의 1e-3은 이 효과가
  없는 합성 곡선 기준이라 여기 적용하지 않는다).
* 기존 기준이 없는 항목(이 파일 한정): 원점 |x₀| ≤ 0.05·x_y(x_y = 항복 변위), σ̂/σ 중앙값 ∈ [0.8, 1.25],
  창 폭 w > x_y이면 `ALIGN_TOE_WINDOW_CAPPED` 또는 정렬 이슈가 있어야 함(「조용히 틀린 결과」 금지, O-25와 같은 취지).

측정값(2026-12-01, main 07dede4, 정렬 시드 1–5·식별 시드 1–3)은 각 xfail 사유와 `-s` 출력에 있다.
"""

from __future__ import annotations

import functools

import numpy as np
import pytest

import cmp_g2_lttb as L

NOISE = 0.005
ALIGN_SEEDS = L.SEEDS  # 1–5
IDENT_SEEDS = (1, 2, 3)


def _xf(reason):
    return pytest.mark.xfail(strict=True, reason=reason)


def _summ(tag, **arrs):
    print("\nG2-압축 확장", tag, " ".join(f"{k}: med {np.median(v):+.4g} min {np.min(v):+.4g} max {np.max(v):+.4g}"
                                       for k, v in arrs.items()))


# ---------------------------------------------------------------- LTTB 구현 자체
def test_lttb_keeps_ends_and_subset():
    x = np.linspace(0.0, 1.0, 2001)
    y = np.sin(7.0 * x) + 0.01 * np.random.default_rng(0).normal(size=x.size)
    xs, ys = L.lttb(x, y, 500)
    assert len(xs) == 500 and xs[0] == x[0] and xs[-1] == x[-1]
    assert np.all(np.diff(xs) > 0)
    idx = np.searchsorted(x, xs)
    assert np.array_equal(x[idx], xs) and np.array_equal(y[idx], ys)  # 원시 점의 부분집합
    xa, ya = L.lttb(x, y, 5000)
    assert np.array_equal(xa, x) and np.array_equal(ya, y)  # 점 수가 상한 이하면 그대로


# ---------------------------------------------------------------- 정렬 단계 (H1·H2)
@functools.lru_cache(maxsize=None)
def _align_rows(material, strain, path, noise=NOISE):
    return tuple(L.align_metrics(material, strain, noise, s, path) for s in ALIGN_SEEDS)


@functools.lru_cache(maxsize=None)
def _k0_clean(material, strain):
    return L.align_metrics(material, strain, 0.0, 0, "uniform")["k0_err"]


def _k0_dev(material, strain, path, noise=NOISE):
    """잡음 없는 곡선의 k₀ 대비 상대 편차(시드별)."""
    ref = 1.0 + _k0_clean(material, strain)
    return np.array([(1.0 + r["k0_err"]) / ref - 1.0 for r in _align_rows(material, strain, path, noise)])


@pytest.mark.parametrize("material,strain", [("polymer", 0.4), ("polymer", 0.1), ("metal", 0.4), ("metal", 0.1)])
def test_align_noise_free(material, strain):
    """잡음이 없으면 금속형·공칭 0.4도 정상(H1 표 「잡음 0」 행): k₀는 E·A₀/h₀ + 기하 효과, 창은 항복 변위 안."""
    r = L.align_metrics(material, strain, 0.0, 0, "uniform")
    print(f"\nG2-압축 확장 정렬 무잡음 {material} {strain}: k0 {r['k0_err']:+.4f} x0/x_y {r['x0_over_xy']:+.4f} "
          f"w/x_y {r['w_over_xy']:.3f}")
    assert 0.0 <= r["k0_err"] <= (0.035 if material == "polymer" else 0.01), r
    assert abs(r["x0_over_xy"]) <= 0.05 and r["w_over_xy"] <= 1.0 and not r["issues"], r


_M04 = "H1: 금속형(σy/E 0.28%)·공칭 0.4·잡음 0.5% — 잡음 연동 창 폭 w가 항복 변위를 넘는다(w/x_y {w}). 측정 k₀ 중앙값 {k}"
ALIGN_CASES = [
    pytest.param("polymer", 0.4, "uniform", id="polymer-0.4-uniform"),
    pytest.param("polymer", 0.4, "lttb", id="polymer-0.4-lttb"),
    pytest.param("polymer", 0.4, "raw", id="polymer-0.4-raw"),
    pytest.param("polymer", 0.1, "lttb", id="polymer-0.1-lttb"),
    pytest.param("metal", 0.1, "uniform", id="metal-0.1-uniform"),  # 대조: 공칭 0.1로 자르면 금속형도 정상
    pytest.param("metal", 0.1, "lttb", id="metal-0.1-lttb"),
    pytest.param("metal", 0.1, "raw", id="metal-0.1-raw"),
    pytest.param("metal", 0.4, "uniform", id="metal-0.4-uniform", marks=_xf(_M04.format(w="3.9", k="-51.8%, x₀ -0.55·x_y"))),
    pytest.param("metal", 0.4, "lttb", id="metal-0.4-lttb", marks=_xf(_M04.format(w="6.9", k="-77.0%, x₀ -2.16·x_y")
                                                                    + " (H2: σ̂ 2.4배로 창이 더 넓다)")),
    pytest.param("metal", 0.4, "raw", id="metal-0.4-raw", marks=_xf(_M04.format(w="2.4", k="-18.7%, x₀ -0.09·x_y")
                                                                  + " — 원본 해상도(/source)로도 해소되지 않는다")),
]


@pytest.mark.parametrize("material,strain,path", ALIGN_CASES)
def test_align_k0_x0(material, strain, path):
    rows = _align_rows(material, strain, path)
    dev = _k0_dev(material, strain, path)
    x0 = np.array([r["x0_over_xy"] for r in rows])
    _summ(f"정렬 {material} {strain} {path}", k0_dev=dev, k0_err=np.array([r["k0_err"] for r in rows]), x0_over_xy=x0,
          w_over_xy=np.array([r["w_over_xy"] for r in rows]))
    assert not any(r["issues"] for r in rows), rows
    assert np.median(np.abs(dev)) <= 0.005 and np.abs(dev).max() <= 0.015, dev
    assert np.abs(x0).max() <= 0.05, x0


@pytest.mark.parametrize("path", [
    pytest.param("uniform", id="uniform"),
    pytest.param("lttb", id="lttb", marks=_xf("H1·H2: 금속형·공칭 0.4·잡음 0.1% LTTB 경로 — 측정 k₀ 중앙값 -19.6%(균일 5000점은 정상)")),
])
def test_align_k0_metal_low_noise(path):
    """잡음 0.1%: 균일 5000점은 정상, LTTB는 σ̂ 과대로 창이 항복을 넘는다(H1 표 3행)."""
    dev = _k0_dev("metal", 0.4, path, 0.001)
    _summ(f"정렬 metal 0.4 {path} 잡음 0.1%", k0_dev=dev)
    assert np.median(np.abs(dev)) <= 0.005 and np.abs(dev).max() <= 0.015, dev


_SILENT = "H1: 창 폭이 항복 변위를 넘어도(w/x_y {w}) ALIGN_TOE_WINDOW_CAPPED·정렬 이슈가 없다(상한 0.25·L_s만 검사) — 1.7 가드 대상"


@pytest.mark.parametrize("material,strain,path", [
    pytest.param("polymer", 0.4, "raw", id="polymer-0.4-raw"),
    pytest.param("polymer", 0.4, "lttb", id="polymer-0.4-lttb"),
    pytest.param("metal", 0.1, "lttb", id="metal-0.1-lttb"),  # 상한 경고 5/5 (w/x_y 0.23)
    pytest.param("metal", 0.4, "uniform", id="metal-0.4-uniform", marks=_xf(_SILENT.format(w="3.9"))),
    pytest.param("metal", 0.4, "lttb", id="metal-0.4-lttb", marks=_xf(_SILENT.format(w="6.9"))),
    pytest.param("metal", 0.4, "raw", id="metal-0.4-raw", marks=_xf(_SILENT.format(w="2.4"))),
])
def test_align_window_beyond_yield_is_flagged(material, strain, path):
    """창 폭 w가 항복 변위 x_y를 넘으면 경고나 이슈가 있어야 한다(조용히 틀린 k₀ 금지)."""
    rows = _align_rows(material, strain, path)
    silent = [(s, r["w_over_xy"]) for s, r in zip(ALIGN_SEEDS, rows)
              if r["w_over_xy"] > 1.0 and not (r["capped"] or r["issues"])]
    print(f"\nG2-압축 확장 창 {material} {strain} {path}: w/x_y {[round(r['w_over_xy'], 2) for r in rows]} "
          f"capped {sum(r['capped'] for r in rows)}/{len(rows)}")
    assert not silent, silent


_SIG = "H2: LTTB는 버킷마다 잡음 극값을 골라 이웃 차분 MAD σ̂가 과대 — 측정 σ̂/σ 중앙값 {r}(원시 2만점 → 5천점)"


@pytest.mark.parametrize("material,strain,path", [
    pytest.param("polymer", 0.4, "uniform", id="polymer-0.4-uniform"),
    pytest.param("polymer", 0.4, "raw", id="polymer-0.4-raw"),
    pytest.param("metal", 0.4, "uniform", id="metal-0.4-uniform"),
    pytest.param("metal", 0.4, "raw", id="metal-0.4-raw"),
    pytest.param("metal", 0.1, "uniform", id="metal-0.1-uniform"),
    pytest.param("polymer", 0.4, "lttb", id="polymer-0.4-lttb", marks=_xf(_SIG.format(r="2.39"))),
    pytest.param("polymer", 0.1, "lttb", id="polymer-0.1-lttb", marks=_xf(_SIG.format(r="2.41"))),
    pytest.param("metal", 0.4, "lttb", id="metal-0.4-lttb", marks=_xf(_SIG.format(r="2.40"))),
    pytest.param("metal", 0.1, "lttb", id="metal-0.1-lttb", marks=_xf(_SIG.format(r="2.33"))),
])
def test_noise_sigma_ratio(material, strain, path):
    """탐색 영역 [x_s, x_half]의 σ̂(창 폭 w_n·μ 민감도 임계의 입력) / 실제 가한 σ."""
    ratio = np.array([r["sigma_ratio"] for r in _align_rows(material, strain, path)])
    _summ(f"σ̂/σ {material} {strain} {path}", ratio=ratio)
    assert 0.8 <= np.median(ratio) <= 1.25, ratio


# ---------------------------------------------------------------- 전체 식별 (O-23 구성, 시드 1–3)
@functools.lru_cache(maxsize=None)
def _ident_rows(material, strain, path):
    return tuple(L.run_ident(material, strain, NOISE, s, path) for s in IDENT_SEEDS)


_IE = "H1: 금속형·공칭 0.4 {p} — 정렬 k₀ 편향이 탄성 단계 E로 그대로 간다. 측정 E 오차 중앙값 {e}"
_IT = "H1: 금속형·공칭 0.4 {p} — E 편향으로 J/J(참값) {j}(기준 ≤1.2), 테이블 노드 오차 중앙/최대 {t}%"
IDENT_OK = [
    pytest.param("polymer", 0.4, "lttb", id="polymer-0.4-lttb"),
    pytest.param("polymer", 0.4, "raw", id="polymer-0.4-raw"),  # 사용자 결정의 지원 조합(폴리머 + /source)
    pytest.param("metal", 0.1, "uniform", id="metal-0.1-uniform"),  # 대조
    pytest.param("metal", 0.1, "lttb", id="metal-0.1-lttb"),
]


@pytest.mark.slow
@pytest.mark.parametrize("material,strain,path", IDENT_OK + [
    pytest.param("metal", 0.4, "uniform", id="metal-0.4-uniform", marks=_xf(_IE.format(p="균일 5000점", e="-49.0%"))),
    pytest.param("metal", 0.4, "lttb", id="metal-0.4-lttb", marks=_xf(_IE.format(p="LTTB 2만→5천점", e="-77.7%"))),
    pytest.param("metal", 0.4, "raw", id="metal-0.4-raw", marks=_xf(_IE.format(p="원시 2만점", e="-16.4%"))),
])
def test_ident_youngs_modulus(material, strain, path):
    rows = _ident_rows(material, strain, path)
    E = np.array([r["E_err"] for r in rows])
    _summ(f"식별 E {material} {strain} {path}", E=E)
    print("  경고:", sorted(set().union(*(r["codes"] for r in rows))))
    assert np.abs(E).max() <= 0.015, E


@pytest.mark.slow
@pytest.mark.parametrize("material,strain,path", IDENT_OK + [
    pytest.param("metal", 0.4, "uniform", id="metal-0.4-uniform", marks=_xf(_IT.format(p="균일 5000점", j="3.0–4.3", t="2.9/3.2"))),
    pytest.param("metal", 0.4, "lttb", id="metal-0.4-lttb", marks=_xf(_IT.format(p="LTTB 2만→5천점", j="5.8–6.2", t="12.0/12.7"))),
    pytest.param("metal", 0.4, "raw", id="metal-0.4-raw", marks=_xf(_IT.format(p="원시 2만점", j="1.7–2.0", t="3.1/5.2"))),
])
def test_ident_table(material, strain, path):
    rows = _ident_rows(material, strain, path)
    tab = np.array([r["tab_err"] for r in rows])
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    _summ(f"식별 테이블 {material} {strain} {path}", tab=tab, ratio=ratio)
    assert np.median(tab) <= 0.03 and tab.max() <= 0.05, tab
    assert np.all(ratio <= 1.2), ratio
