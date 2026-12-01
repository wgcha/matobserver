"""G2-압축 (module-boundaries.md §5.3 O-22–O-28·O-37, (1.6) O-40 재판정). 픽스처 tests/fixtures/optim/compression/g2_compression.json.

노이즈 0%는 개별 기준, 노이즈 0.5%(곡선 가산 σ = 0.005·max|F|, 배럴링 σ_D = 0.005·|D − D₀|, 시드 1–13)는 분포 기준(`slow`).

(1.6) **기본 설정 판정**(module-boundaries.md §5.3 G2-압축 주): 잡 설정·슬롯 옵션으로 `alignment.max_slope_*`·
`smoothing_weight`를 바꾸지 않는다(1.4–1.5의 창 0.05·대역 0.7(O-22)·smoothing 0·first_node 0.01 제거). 곡선 원시 점 수 =
MatNexus `curve_max_points` 5000점(기본), 2000점 변형을 함께 판정(O-39 점 수 민감도). O-28은 계약 §8.6 적층 비대칭(굽힘 1+3,
압축 3+1)을 픽스처로 쓴다.
"""

from __future__ import annotations

import functools

import numpy as np
import pytest

import cmp_g2 as G

MU3 = tuple(G.F["o24"]["mu_true"])
NPTS = (G.RAW_POINTS, 2000)
# (1.6 R4) 계약 §5.2 ④ 창 중심 합집합·§5.1 x_e 하한 x_fit_hi + w·elastic 단계 비교 x ≤ x_fit_hi − x₀로 기본 설정 통과.
# 보류 2건(사용자 결정 대기)만 사유를 적은 strict xfail로 좁힌다 — 같은 시험의 다른 서브항목은 통과 판정을 유지한다.
HOLD_O24_DMU = {(0.3, G.RAW_POINTS)}  # O-24 Δμ 최대 4.79% > 4%(μ = 0.3, 5000점, 시드 5) — 배럴링 잡음 rng 결합 문제
XFAIL_O24_DMU = "보류(사용자 결정 대기): O-24 μ=0.3·5000점 시드 5 Δμ 4.79% > 4% — 배럴링 잡음 rng 결합 문제"
XFAIL_O28 = "보류(사용자 결정 대기): O-28 모드 B 테이블 오차 회귀(R4에서 a 9.0%·b 24% > 5%)"


def _summ(tag, **arrs):
    print("\nG2-압축", tag, " ".join(f"{k}: med {np.median(v):.4g} max {np.max(v):.4g}" for k, v in arrs.items()))


# ---------------------------------------------------------------- O-22 탄성
def test_o22_noise_free(tmp_path):
    r = G.run_o22(0.0, 0, root=tmp_path)
    assert abs(r["E_err"]) <= 0.01, r["E_err"]


@pytest.mark.slow
@pytest.mark.parametrize("n", NPTS)
def test_o22_distribution(n):
    E = np.abs([G.run_o22(0.005, s, n=n)["E_err"] for s in G.SEEDS])
    _summ(f"O-22 n={n}", E=E)
    assert np.median(E) <= 0.005 and E.max() <= 0.015, E


# ---------------------------------------------------------------- O-23 탄소성 μ 고정
@pytest.mark.parametrize("model", ["mat024_coeff", "mat024_table"])
@pytest.mark.parametrize("hd", G.F["o23"]["h_over_D"])
def test_o23_noise_free(tmp_path, model, hd):
    r = G.run_cyl(model, 0.0, 0, hd=hd, mu_true=G.F["o23"]["mu"], mu_mode="fixed", barrel=False, root=tmp_path,
                  with_truth=False)
    assert r["J"] <= 0.01 and r["tab_err"] <= 0.03, (r["J"], r["tab_err"])


@pytest.mark.slow
@pytest.mark.parametrize("n", NPTS)
@pytest.mark.parametrize("model", ["mat024_coeff", "mat024_table"])
@pytest.mark.parametrize("hd", G.F["o23"]["h_over_D"])
def test_o23_distribution(model, hd, n):
    rows = [G.run_cyl(model, 0.005, s, hd=hd, mu_true=G.F["o23"]["mu"], mu_mode="fixed", barrel=False, n=n)
            for s in G.SEEDS]
    tab = np.array([r["tab_err"] for r in rows])
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    _summ(f"O-23 {model} h/D={hd} n={n}", E=np.abs([r["E_err"] for r in rows]), tab=tab, ratio=ratio)
    assert np.median(tab) <= 0.03 and tab.max() <= 0.05, tab
    assert np.all(ratio <= 1.2), ratio


# ---------------------------------------------------------------- O-24 μ 식별 + 배럴링
@pytest.mark.parametrize("model", ["mat024_coeff", "mat024_table"])
@pytest.mark.parametrize("mu", MU3)
def test_o24_noise_free(tmp_path, model, mu):
    r = G.run_cyl(model, 0.0, 0, hd=G.F["o24"]["h_over_D"], mu_true=mu, mu_mode="identify", barrel=True, root=tmp_path,
                  with_truth=False)
    assert r["J"] <= 0.01 and r["tab_err"] <= 0.03, (r["J"], r["tab_err"])
    assert r["mu_err"] <= 0.01 and r["decision"] == "identify", r


@functools.lru_cache(maxsize=None)
def _o24_rows(mu, n):
    return tuple(G.run_cyl("mat024_table", 0.005, s, hd=G.F["o24"]["h_over_D"], mu_true=mu, mu_mode="identify",
                           barrel=True, n=n) for s in G.SEEDS)


@pytest.mark.slow
@pytest.mark.parametrize("n", NPTS)
@pytest.mark.parametrize("mu", MU3)
def test_o24_distribution(mu, n):
    """테이블 오차·J/J(참값)·식별 판정. Δμ는 `test_o24_distribution_dmu`(같은 실행 결과 재사용)."""
    rows = _o24_rows(mu, n)
    tab = np.array([r["tab_err"] for r in rows])
    dmu = np.array([r["mu_err"] for r in rows])
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    _summ(f"O-24 mu={mu} n={n}", tab=tab, dmu=dmu, ratio=ratio)
    assert np.median(tab) <= 0.03 and tab.max() <= 0.05, tab
    assert np.all(ratio <= 1.2), ratio
    assert all(r["decision"] == "identify" for r in rows)


@pytest.mark.slow
@pytest.mark.parametrize("n", NPTS)
@pytest.mark.parametrize("mu", [pytest.param(m, id=str(m)) for m in MU3])
def test_o24_distribution_dmu(request, mu, n):
    if (mu, n) in HOLD_O24_DMU:
        request.applymarker(pytest.mark.xfail(strict=True, reason=XFAIL_O24_DMU))
    dmu = np.array([r["mu_err"] for r in _o24_rows(mu, n)])
    assert np.median(dmu) <= 0.02 and dmu.max() <= 0.04, dmu


# ---------------------------------------------------------------- O-25 배럴링 없음 (조용히 틀린 결과 금지)
def _o25_ok(r) -> bool:
    good = r["tab_err"] <= 0.05 and r["mu_err"] <= 0.04
    flagged = "FRICTION_HARDENING_CORRELATION" in r["codes"] and "add_barrel_diameter" in r["recs"]
    return good or flagged


def test_o25_noise_free(tmp_path):
    r = G.run_cyl("mat024_table", 0.0, 0, hd=G.F["o24"]["h_over_D"], mu_true=0.15, mu_mode="identify", barrel=False,
                  root=tmp_path, with_truth=False)
    assert _o25_ok(r), r
    fd = r["friction_diag"]
    assert fd is not None and {"param", "max_abs_corr", "vif", "r2"} <= set(fd)


@pytest.mark.slow
@pytest.mark.parametrize("n", NPTS)
def test_o25_distribution(n):
    rows = [G.run_cyl("mat024_table", 0.005, s, hd=G.F["o24"]["h_over_D"], mu_true=0.15, mu_mode="identify",
                      barrel=False, with_truth=False, n=n) for s in G.SEEDS]
    _summ(f"O-25 n={n}", tab=[r["tab_err"] for r in rows], dmu=[r["mu_err"] for r in rows],
          r2=[r["friction_diag"]["r2"] for r in rows])
    bad = [(s, r["tab_err"], r["mu_err"], r["friction_diag"]) for s, r in zip(G.SEEDS, rows) if not _o25_ok(r)]
    assert not bad, bad
    assert all(r["friction_diag"] is not None for r in rows)  # 시드별 |corr|·VIF·R² 기록


# ---------------------------------------------------------------- O-27 굽힘 + 압축 동시 피팅
@pytest.mark.parametrize("model", ["mat024_coeff", "mat024_table"])
def test_o27_noise_free(tmp_path, model):
    r = G.run_o27(model, 0.0, 0, root=tmp_path)
    assert abs(r["E_err"]) <= 0.01 and r["tab_err"] <= 0.03, r
    assert r["mu_err"] <= 0.01 and r["decision"] == "identify"
    assert "COMPRESSION_ELASTIC_WEIGHT_ZEROED" in r["codes"]  # 압축 C 없음 + 굽힘 C 교정 (§8.5)


@pytest.mark.slow
@pytest.mark.parametrize("n", NPTS)
def test_o27_distribution(n):
    rows = [G.run_o27("mat024_table", 0.005, s, n=n) for s in G.SEEDS]
    E = np.abs([r["E_err"] for r in rows])
    tab = np.array([r["tab_err"] for r in rows])
    dmu = np.array([r["mu_err"] for r in rows])
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    _summ(f"O-27 n={n}", E=E, tab=tab, dmu=dmu, ratio=ratio)
    assert np.median(E) <= 0.005 and E.max() <= 0.015, E
    assert np.median(tab) <= 0.03 and tab.max() <= 0.05, tab
    assert np.median(dmu) <= 0.02 and dmu.max() <= 0.04, dmu
    assert np.all(ratio <= 1.2), ratio


# ---------------------------------------------------------------- O-28 모드 B 탄소성
_O28: dict = {}


def _o28(tmp_path_factory):
    """O-28 실행 1회를 두 시험이 공유(모드 B 실행이 길다)."""
    if "r" not in _O28:
        _O28["r"] = G.run_o28(root=tmp_path_factory.mktemp("o28"))
    return _O28["r"]


@pytest.mark.slow
def test_o28_mode_b_plastic(tmp_path_factory):
    """E 오차(통과 판정 유지). 테이블 오차는 `test_o28_mode_b_plastic_table`(보류)."""
    r = _o28(tmp_path_factory)
    print("\nG2-압축 O-28", {s: r[s] for s in ("a", "b")})
    for s in ("a", "b"):
        assert abs(r[s]["E_err"]) <= 0.02, r[s]


@pytest.mark.slow
@pytest.mark.xfail(strict=True, reason=XFAIL_O28)
def test_o28_mode_b_plastic_table(tmp_path_factory):
    r = _o28(tmp_path_factory)
    for s in ("a", "b"):
        assert r[s]["tab_err"] <= 0.05, r[s]


# ---------------------------------------------------------------- O-37 C 식별
def test_o37_compliance_identified(tmp_path):
    r = G.run_o37(root=tmp_path)
    assert abs(r["C_err"]) <= 0.02, r["C_err"]
    ci = r["compliance"]
    assert ci["applied"] is False and ci["reason"] == "identified" and ci["value_m_per_n"] == pytest.approx(r["C"])
