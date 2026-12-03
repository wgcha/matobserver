"""G2-압축 확장: 금속형 재료·LTTB 축약 경로 (설계 검토 H1·H2, 「즉시 보완 묶음 C」). 픽스처 `cmp_g2_lttb`.

사용자 결정(2026-12-01): G4 압축 대상은 폴리머만, 곡선은 원본(`/source`). 따라서 아래 strict xfail은 **지원 범위 밖 조합의
알려진 한계**를 고정한 것으로, 계약 1.7(H1 창 폭 가드·경고, H2 σ̂ 추정 교체) 가드 설계의 근거 자료다. 아래 「이 파일
한정」 기준(|x₀|, σ̂/σ, 창 폭 경고, k₀ 편차, E 시드별 상한)은 계약 기준이 아니다. 1.7 구현으로 XPASS가 되면 strict라
실패하므로 그때 xfail을 걷어내고 기준을 계약에 맞춰 다시 정한다. xfail은 `raises=AssertionError`라 판정 실패만 XFAIL이고
예외로 깨지면 실패로 드러난다.

조합: 재료 polymer(G2 픽스처, σy/E 1.8%)·metal(E 70 GPa, Swift 500 MPa·0.01·0.2, σy/E 0.28%) × 공칭 변형률 0.4·0.1 ×
곡선 경로 uniform(균일 5000점 + 잡음, 기존 G2 경로)·lttb(원시 20000점 + 잡음 → LTTB 5000점)·raw(원시 20000점 + 잡음).
잡음 = N(0, (0.005·max|F|)²)(G2-압축 잡음 모델), 설정은 전부 기본값(`toe_method = max_slope`는 압축 기본).

판정 기준(module-boundaries.md §5.3의 기존 G2-압축 기준. 계약에 없는 항목은 「이 파일 한정」으로 표시):
* 전체 식별(O-23 구성: μ 고정 0.1, h₀/D₀ = 1.0, `mat024_table`) — 테이블 노드 오차 중앙값 ≤3%·최대 ≤5%, J/J(참값) ≤1.2
  전 시드(O-23).
* E(이 파일 한정, **시드 1–3에서만**): O-23은 E를 판정하지 않는다(압축 단독·C 없음은 `COMPRESSION_E_UNRELIABLE` 경고
  대상). O-22 잡음 기준의 시드별 상한 수치(|E| ≤1.5%)만 빌려 「시드 1–3에서 금속 0.4처럼 크게 틀리지 않는다」를 본다.
  이 통과는 시드 1–3 밖을 보증하지 않는다.
  기록(계약 기준 없음, 1.7에서 결정): 13시드(1–13)로 따로 잰 |E| 중앙/최대는 폴리머·공칭 0.4 raw 0.54/1.21%,
  lttb 0.64/2.46%, 금속·공칭 0.1 uniform 0.33/0.73%, lttb 0.33/0.81% — 폴리머 lttb는 시드 8·13에서 1.5%를 넘는다.
* 정렬 단계 k₀(이 파일 한정) — 잡음 없는 같은 곡선(균일 5000점)의 k₀ 대비 편차에 O-22 잡음 기준 수치를 빌림(E ∝ k₀). 잡음 없는 k₀ 자체는
  E·A₀/h₀ 대비 폴리머 +2–3%·금속 +0.4%로, 단면 증가·마찰의 기하 효과이지 알고리즘 오차가 아니다(O-29의 1e-3은 이 효과가
  없는 합성 곡선 기준이라 여기 적용하지 않는다).
* 기존 기준이 없는 항목(이 파일 한정): 원점 |x₀| ≤ 0.05·x_y(x_y = 항복 변위), σ̂/σ 중앙값 ∈ [0.8, 1.25],
  창 폭 w > x_y이면 `ALIGN_TOE_WINDOW_CAPPED` 또는 정렬 이슈가 있어야 함(「조용히 틀린 결과」 금지, O-25와 같은 취지).
  w ≤ x_y인 조합은 음성 대조(`test_align_window_within_yield`)로 따로 둔다.

측정값(2026-12-01, main 07dede4, 정렬 시드 1–5·식별 시드 1–3)은 각 xfail 사유와 `-s` 출력에 있다.

(1.7, 계약 testspec.md §5.2 직선성 검사·탐색 영역 축소, §5.4 R 보정 — 묶음 A) 정렬 단계 항목 중 새 규칙으로 이 파일 기준을
통과하게 된 것은 xfail을 걷어냈다(기준 수치는 그대로). 1.7 측정(정렬 시드 1–5, 무잡음 같은 규칙 k₀ 대비):
금속형·공칭 0.4·잡음 0.5% raw +0.37%/1.09%·lttb +0.45%/1.07%(축소 1회, |x₀| ≤ 0.007·x_y), 잡음 0.1% lttb +0.18%/0.31%(R 보정으로
축소 없음), 보정 후 σ̂/σ 중앙값 polymer 0.4 lttb 0.98·0.1 lttb 1.15·metal 0.4 lttb 0.95·0.1 lttb 0.90, 창 폭이 항복 변위를 넘던
금속형 0.4 세 경로는 전 시드 `ALIGN_TOE_SEARCH_REDUCED`. 남은 정렬 xfail은 metal-0.4-uniform(−0.91%/2.03% — 이 파일 기준
중앙 ≤0.5%·최대 ≤1.5% 미달, 「범위 밖, 경고 있음」. 계약 O-41 (c)의 uniform 기준 최대 ≤3%는
`test_alignment_17.py`가 판정)뿐이다. 계약 O-41·O-42 판정은 `test_alignment_17.py`, 전체 식별(slow) xfail은 묶음 C 이후 F에서 정리.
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
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason=reason)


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


_M04U = ("범위 밖, 경고 있음(1.7 O-41): 금속형·공칭 0.4·잡음 0.5% 균일 5000점 — 탐색 영역 축소 1회(ALIGN_TOE_SEARCH_REDUCED·"
         "ALIGN_TOE_WINDOW_CAPPED)로 k₀ 편차 중앙 −0.91%·최대 2.03%(1.6: −51.9%), 이 파일 기준(중앙 ≤0.5%·최대 ≤1.5%) 미달. "
         "계약 O-41 (c) uniform 기준(최대 ≤3%)은 test_alignment_17.py가 판정")
ALIGN_CASES = [
    pytest.param("polymer", 0.4, "uniform", id="polymer-0.4-uniform"),
    pytest.param("polymer", 0.4, "lttb", id="polymer-0.4-lttb"),
    pytest.param("polymer", 0.4, "raw", id="polymer-0.4-raw"),
    pytest.param("polymer", 0.1, "lttb", id="polymer-0.1-lttb"),
    pytest.param("metal", 0.1, "uniform", id="metal-0.1-uniform"),  # 대조: 공칭 0.1로 자르면 금속형도 정상
    pytest.param("metal", 0.1, "lttb", id="metal-0.1-lttb"),
    pytest.param("metal", 0.1, "raw", id="metal-0.1-raw"),
    pytest.param("metal", 0.4, "uniform", id="metal-0.4-uniform", marks=_xf(_M04U)),
    # (1.7) 1.6 측정: lttb k₀ −77.0%(w/x_y 6.9), raw −18.7%(w/x_y 2.4) → 축소 1회 + R 보정으로 통과(모듈 docstring 수치)
    pytest.param("metal", 0.4, "lttb", id="metal-0.4-lttb"),
    pytest.param("metal", 0.4, "raw", id="metal-0.4-raw"),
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
    pytest.param("lttb", id="lttb"),  # (1.7) 1.6 측정 k₀ −19.6% → §5.4 R 보정으로 +0.18%/0.31%(축소 없음)
])
def test_align_k0_metal_low_noise(path):
    """잡음 0.1%: 균일 5000점은 정상. LTTB는 1.6에서 σ̂ 과대로 창이 항복을 넘었고(H1 표 3행) 1.7 R 보정으로 정상."""
    dev = _k0_dev("metal", 0.4, path, 0.001)
    _summ(f"정렬 metal 0.4 {path} 잡음 0.1%", k0_dev=dev)
    assert np.median(np.abs(dev)) <= 0.005 and np.abs(dev).max() <= 0.015, dev


#: (1.7) 「조용히 틀린 k₀ 없음」의 표시: 이슈 또는 아래 경고(testspec.md §5.2)
_FLAGS = {"ALIGN_TOE_WINDOW_CAPPED", "ALIGN_TOE_SEARCH_REDUCED", "ALIGN_TOE_FIT_NONLINEAR"}


def _window_line(material, strain, path, rows):
    print(f"\nG2-압축 확장 창 {material} {strain} {path}: w/x_y 처음 {[round(r['w0_over_xy'], 2) for r in rows]} "
          f"최종 {[round(r['w_over_xy'], 2) for r in rows]} capped {sum(r['capped'] for r in rows)}/{len(rows)} "
          f"축소 {[r['reductions'] for r in rows]}")


@pytest.mark.parametrize("material,strain,path,capped", [
    pytest.param("polymer", 0.4, "raw", False, id="polymer-0.4-raw"),  # w/x_y 0.33
    pytest.param("polymer", 0.4, "lttb", False, id="polymer-0.4-lttb"),  # w/x_y 1.6: 0.93–0.96(σ̂ 2.4배) → 1.7 R 보정 0.49–0.54
    # w/x_y 0.18–0.20. 1.6은 σ̂ 2.3배로 w_n > 0.25·L_s(상한 경고 5/5)였고, 1.7 R 보정 σ̂로는 상한 아래(경고 0/5)
    pytest.param("metal", 0.1, "lttb", False, id="metal-0.1-lttb"),
])
def test_align_window_within_yield(material, strain, path, capped):
    """음성 대조: 창 폭이 항복 변위 안(w ≤ x_y)인 조합. 정렬 이슈·축소가 없고, 상한 경고는 기존 규칙(w_n > 0.25·L_s,
    1.7은 §5.4 보정 σ̂)대로만 난다."""
    rows = _align_rows(material, strain, path)
    _window_line(material, strain, path, rows)
    assert all(r["w_over_xy"] <= 1.0 for r in rows), [r["w_over_xy"] for r in rows]
    assert not any(r["issues"] for r in rows), rows
    assert all(r["reductions"] == 0 for r in rows), rows
    assert [r["capped"] for r in rows] == [capped] * len(rows), rows


@pytest.mark.parametrize("material,strain,path", [
    # 1.6: 창 폭 w/x_y 3.7–4.0·6.7–6.9·2.4–2.5인데 경고·이슈 없음(xfail). 1.7: 전 시드 축소 1회 + ALIGN_TOE_SEARCH_REDUCED
    pytest.param("metal", 0.4, "uniform", id="metal-0.4-uniform"),
    pytest.param("metal", 0.4, "lttb", id="metal-0.4-lttb"),
    pytest.param("metal", 0.4, "raw", id="metal-0.4-raw"),
])
def test_align_window_beyond_yield_is_flagged(material, strain, path):
    """창 폭 w가 항복 변위 x_y를 넘으면 경고나 이슈가 있어야 한다(조용히 틀린 k₀ 금지). 전제는 처음 탐색 영역의 창 폭
    (직선성 검사가 없으면 쓰였을 폭, §5.4 보정 σ̂) — 전 시드가 w > x_y인 조합만 둔다."""
    rows = _align_rows(material, strain, path)
    _window_line(material, strain, path, rows)
    if not all(r["w0_over_xy"] > 1.0 for r in rows):  # 전제가 깨지면 실패(Failed는 AssertionError가 아님)
        pytest.fail(f"전제 w > x_y 불성립: {[r['w0_over_xy'] for r in rows]}")
    silent = [(s, r["w0_over_xy"]) for s, r in zip(ALIGN_SEEDS, rows) if not (r["issues"] or _FLAGS & set(r["warnings"]))]
    assert not silent, silent


@pytest.mark.parametrize("material,strain,path", [
    pytest.param("polymer", 0.4, "uniform", id="polymer-0.4-uniform"),
    pytest.param("polymer", 0.4, "raw", id="polymer-0.4-raw"),
    pytest.param("metal", 0.4, "uniform", id="metal-0.4-uniform"),
    pytest.param("metal", 0.4, "raw", id="metal-0.4-raw"),
    pytest.param("metal", 0.1, "uniform", id="metal-0.1-uniform"),
    # (1.7) 1.6 측정 σ̂/σ 중앙값 2.39·2.41·2.40·2.33(H2, xfail) → §5.4 σ̂_d/R 보정 0.98·1.15·0.95·0.90
    pytest.param("polymer", 0.4, "lttb", id="polymer-0.4-lttb"),
    pytest.param("polymer", 0.1, "lttb", id="polymer-0.1-lttb"),
    pytest.param("metal", 0.4, "lttb", id="metal-0.4-lttb"),
    pytest.param("metal", 0.1, "lttb", id="metal-0.1-lttb"),
])
def test_noise_sigma_ratio(material, strain, path):
    """탐색 영역 [x_s, x_half]의 σ̂(창 폭 w_n·μ 민감도 임계의 입력, 1.7은 §5.4 보정 후) / 실제 가한 σ."""
    rows = _align_rows(material, strain, path)
    ratio = np.array([r["sigma_ratio"] for r in rows])
    _summ(f"σ̂/σ {material} {strain} {path}", ratio=ratio,
          before=np.array([r["sigma_ratio_raw"] for r in rows]))
    assert 0.8 <= np.median(ratio) <= 1.25, ratio


# ---------------------------------------------------------------- 전체 식별 (O-23 구성, 시드 1–3)
@functools.lru_cache(maxsize=None)
def _ident_rows(material, strain, path):
    return tuple(L.run_ident(material, strain, NOISE, s, path) for s in IDENT_SEEDS)


_IE = ("범위 밖, 경고 있음(1.7 O-41, E는 O-23 E 기준 준용 — 판정 기준 밖): 금속형·공칭 0.4 {p} — 탐색 영역 축소 1회"
       "(ALIGN_TOE_SEARCH_REDUCED)로 1.6의 E 오차 {e16}가 시드 1–3 중앙 {e}·최대 {m}로 줄었으나 이 파일 기준 |E| ≤1.5% 미달"
       "(1.7 기본 설정 — 묶음 C 규칙·출력 간격 n_e 20(12-03 메인 결정) 포함 — 측정)")
IDENT_OK = [
    pytest.param("polymer", 0.4, "lttb", id="polymer-0.4-lttb"),
    pytest.param("polymer", 0.4, "raw", id="polymer-0.4-raw"),  # 사용자 결정의 지원 조합(폴리머 + /source)
    pytest.param("metal", 0.1, "uniform", id="metal-0.1-uniform"),  # 대조
    pytest.param("metal", 0.1, "lttb", id="metal-0.1-lttb"),
]


@pytest.mark.slow
@pytest.mark.parametrize("material,strain,path", IDENT_OK + [
    pytest.param("metal", 0.4, "uniform", id="metal-0.4-uniform",
                 marks=_xf(_IE.format(p="균일 5000점", e16="−49.0%", e="+0.26%", m="2.24%"))),
    pytest.param("metal", 0.4, "lttb", id="metal-0.4-lttb",
                 marks=_xf(_IE.format(p="LTTB 2만→5천점", e16="−77.7%", e="+0.53%", m="2.22%"))),
    # (1.7) 1.6 E 오차 중앙값 −16.4%(xfail) → 축소 1회로 중앙 −0.12%·최대 0.70%(시드 1–3, 묶음 A 측정)
    pytest.param("metal", 0.4, "raw", id="metal-0.4-raw"),
])
def test_ident_youngs_modulus_seeds_1_3(material, strain, path):
    """시드 1–3 한정, 이 파일 한정 기준 |E| ≤1.5%(계약 기준 아님). 13시드에서는 polymer-0.4-lttb가 최대 2.46%로
    이 수치를 넘는다(모듈 docstring 기록) — 이 통과를 13시드 분포 판정으로 읽지 말 것."""
    assert IDENT_SEEDS == (1, 2, 3)
    rows = _ident_rows(material, strain, path)
    E = np.array([r["E_err"] for r in rows])
    _summ(f"식별 E {material} {strain} {path}", E=E)
    print("  경고:", sorted(set().union(*(r["codes"] for r in rows))))
    assert np.abs(E).max() <= 0.015, E


@pytest.mark.slow
@pytest.mark.parametrize("material,strain,path", IDENT_OK + [
    # (1.7) 1.6(xfail): J/J(참값) 3.0–4.3·5.8–6.2·1.7–2.0, 테이블 중앙/최대 2.9/3.2·12.0/12.7·3.1/5.2%(시드 1–3).
    # 축소 1회(+ lttb R 보정)로 J/J(참값) ≤1.035·≤1.005·≤1.035, 테이블 1.50/1.87·1.44/2.97·1.25/1.93%(묶음 A 측정,
    # 묶음 C 규칙 적용 전). 묶음 C(1.7 기본, 출력 간격 n_e 20): J/J(참값) ≤1.037·≤1.002·≤1.033, 테이블 1.63/1.92·
    # 1.44/2.85·1.48/1.88%. n_e 12(1.7 초안)에서는 uniform·lttb가 |E| −17 ~ −18%·J/J(참값) 3.3–4.9로 실패 → 12-03 메인 결정
    pytest.param("metal", 0.4, "uniform", id="metal-0.4-uniform"),
    pytest.param("metal", 0.4, "lttb", id="metal-0.4-lttb"),
    pytest.param("metal", 0.4, "raw", id="metal-0.4-raw"),
])
def test_ident_table_seeds_1_3(material, strain, path):
    """O-23 기준 수치를 시드 1–3에 적용(O-23 본 판정은 시드 1–13)."""
    rows = _ident_rows(material, strain, path)
    tab = np.array([r["tab_err"] for r in rows])
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    _summ(f"식별 테이블 {material} {strain} {path}", tab=tab, ratio=ratio)
    assert np.median(tab) <= 0.03 and tab.max() <= 0.05, tab
    assert np.all(ratio <= 1.2), ratio


# ======================================================================================
# (1.8) O-41 (f)·O-42 (d) 전체 식별 13시드 — direct·femu 매개변수화 (module-boundaries.md O-49·O-41 (f)·O-42 (d))
# ======================================================================================
@pytest.mark.slow
@pytest.mark.parametrize("method", ["direct", "femu"])
@pytest.mark.parametrize("material,path", [pytest.param("metal", "raw", id="O-41f-metal-0.4-raw"),
                                           pytest.param("polymer", "lttb", id="O-42d-polymer-0.4-lttb")])
def test_o41f_o42d_ident_13_seeds(material, path, method):
    """O-23 구성 `mat024_table` 공칭 0.4, 13시드: 테이블 노드 오차 중앙값 ≤3%·최대 ≤5%, J/J(참값) ≤1.2 전 시드. E는 기록만
    (금속형 E는 판정 기준 밖 — testspec.md T-18). 1.8 기본(direct) 재측정 참고: 금속 원시 1.69/2.63%·≤1.063, 폴리머 LTTB
    2.48/4.48%·≤1.037(계약 계획 §4.3)."""
    rows = [L.run_ident(material, 0.4, NOISE, s, path, cfg={"engine.elastic_method": method}) for s in range(1, 14)]
    tab = np.array([r["tab_err"] for r in rows])
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    _summ(f"O-41f/O-42d {method} {material} 0.4 {path}", tab=tab, ratio=ratio, E=[abs(r["E_err"]) for r in rows])
    assert np.median(tab) <= 0.03 and tab.max() <= 0.05, tab
    assert np.all(ratio <= 1.2), ratio
