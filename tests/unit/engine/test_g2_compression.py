"""G2-압축 (module-boundaries.md §5.3 O-22–O-28·O-37, 1.4). 픽스처 tests/fixtures/optim/compression/g2_compression.json.

노이즈 0%는 개별 기준, 노이즈 0.5%(곡선 가산 σ = 0.005·max|F|, 배럴링 σ_D = 0.005·|D − D₀|, 시드 1–13)는 분포 기준(`slow`).
G2 잡 설정: `alignment.max_slope_window_frac = 0.05`(허용 상한 — 기본 0.02는 0.5% 잡음에서 max_slope 선택 편향, O-22 탄성 전용은 대역 0.7 추가 — G3-8 보고),
테이블 슬롯 옵션 `smoothing_weight = 0`·`first_node_strain = 0.01`(§8.3 s_ref = σ_y/max_strain이 압축에서 데이터 항을 압도 — 보고).
"""

from __future__ import annotations

import numpy as np
import pytest

import cmp_g2 as G

MU3 = tuple(G.F["o24"]["mu_true"])


def _summ(tag, **arrs):
    print("\nG2-압축", tag, " ".join(f"{k}: med {np.median(v):.4g} max {np.max(v):.4g}" for k, v in arrs.items()))


# ---------------------------------------------------------------- O-22 탄성
def test_o22_noise_free(tmp_path):
    r = G.run_o22(0.0, 0, root=tmp_path)
    assert abs(r["E_err"]) <= 0.01, r["E_err"]


@pytest.mark.slow
def test_o22_distribution():
    E = np.abs([G.run_o22(0.005, s)["E_err"] for s in G.SEEDS])
    _summ("O-22", E=E)
    assert np.median(E) <= 0.005 and E.max() <= 0.015, E


# ---------------------------------------------------------------- O-23 탄소성 μ 고정
@pytest.mark.parametrize("model", ["mat024_coeff", "mat024_table"])
@pytest.mark.parametrize("hd", G.F["o23"]["h_over_D"])
def test_o23_noise_free(tmp_path, model, hd):
    r = G.run_cyl(model, 0.0, 0, hd=hd, mu_true=G.F["o23"]["mu"], mu_mode="fixed", barrel=False, root=tmp_path,
                  with_truth=False)
    assert r["J"] <= 0.01 and r["tab_err"] <= 0.03, (r["J"], r["tab_err"])


@pytest.mark.slow
@pytest.mark.parametrize("model", ["mat024_coeff", "mat024_table"])
@pytest.mark.parametrize("hd", G.F["o23"]["h_over_D"])
def test_o23_distribution(model, hd):
    rows = [G.run_cyl(model, 0.005, s, hd=hd, mu_true=G.F["o23"]["mu"], mu_mode="fixed", barrel=False) for s in G.SEEDS]
    tab = np.array([r["tab_err"] for r in rows])
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    _summ(f"O-23 {model} h/D={hd}", E=np.abs([r["E_err"] for r in rows]), tab=tab, ratio=ratio)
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


@pytest.mark.slow
@pytest.mark.parametrize("mu", MU3)
def test_o24_distribution(mu):
    rows = [G.run_cyl("mat024_table", 0.005, s, hd=G.F["o24"]["h_over_D"], mu_true=mu, mu_mode="identify", barrel=True)
            for s in G.SEEDS]
    tab = np.array([r["tab_err"] for r in rows])
    dmu = np.array([r["mu_err"] for r in rows])
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    _summ(f"O-24 mu={mu}", tab=tab, dmu=dmu, ratio=ratio)
    assert np.median(tab) <= 0.03 and tab.max() <= 0.05, tab
    assert np.median(dmu) <= 0.02 and dmu.max() <= 0.04, dmu
    assert np.all(ratio <= 1.2), ratio
    assert all(r["decision"] == "identify" for r in rows)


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
def test_o25_distribution():
    rows = [G.run_cyl("mat024_table", 0.005, s, hd=G.F["o24"]["h_over_D"], mu_true=0.15, mu_mode="identify",
                      barrel=False, with_truth=False) for s in G.SEEDS]
    _summ("O-25", tab=[r["tab_err"] for r in rows], dmu=[r["mu_err"] for r in rows],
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
def test_o27_distribution():
    rows = [G.run_o27("mat024_table", 0.005, s) for s in G.SEEDS]
    E = np.abs([r["E_err"] for r in rows])
    tab = np.array([r["tab_err"] for r in rows])
    dmu = np.array([r["mu_err"] for r in rows])
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    _summ("O-27", E=E, tab=tab, dmu=dmu, ratio=ratio)
    assert np.median(E) <= 0.005 and E.max() <= 0.015, E
    assert np.median(tab) <= 0.03 and tab.max() <= 0.05, tab
    assert np.median(dmu) <= 0.02 and dmu.max() <= 0.04, dmu
    assert np.all(ratio <= 1.2), ratio


# ---------------------------------------------------------------- O-28 모드 B 탄소성
@pytest.mark.slow
def test_o28_mode_b_plastic(tmp_path):
    r = G.run_o28(root=tmp_path)
    print("\nG2-압축 O-28", {s: r[s] for s in ("a", "b")})
    for s in ("a", "b"):
        assert abs(r[s]["E_err"]) <= 0.02 and r[s]["tab_err"] <= 0.05, r[s]


# ---------------------------------------------------------------- O-37 C 식별
def test_o37_compliance_identified(tmp_path):
    r = G.run_o37(root=tmp_path)
    assert abs(r["C_err"]) <= 0.02, r["C_err"]
    ci = r["compliance"]
    assert ci["applied"] is False and ci["reason"] == "identified" and ci["value_m_per_n"] == pytest.approx(r["C"])
