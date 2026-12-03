"""G2 1.2 기준 (module-boundaries.md §5.3 O-4·O-5): Verifier 조건, 노이즈 0% 개별 + 0.5% 시드 1–13 분포.

노이즈 0%: O-4 E ≤1%, O-5 J ≤0.01·테이블 ≤3%. 노이즈 0.5%(가산 σ = 0.005·max|F|): E 오차 중앙값 ≤0.5%·최대 ≤1.5%,
테이블 노드 오차 중앙값 ≤3%·최대 ≤5%(coeff·table 각각), J/J(참값) ≤1.2 전 시드. 분포 시험은 `slow` 마커(기본 실행 포함,
`-m "not slow"`로 뺄 수 있음 — 그때도 노이즈 0% Verifier 조건 시험은 남는다).

(1.6) O-33 재설정 「수치 변경, 재판정」(module-boundaries.md §5.3): s_ref = σ_y/ε₁(testspec.md §8.3)·정렬 1단계 순서(§5, C가 있는
크로스헤드 곡선)로 굽힘 수치가 바뀌므로 1.3 대비 수치 동일 비교는 없다. 대신 O-40으로 O-4·O-5(기준 불변)를 1.6 구현으로
다시 판정하고 분포 수치를 출력(-s)으로 기록한다. 계약 개정 시 참고 측정: `mat024_table` 테이블 노드 오차 중앙/최대 2.18/4.42%.

(1.8) 탄성 방법 매개변수화 — `direct`(1.8 기본, O-49: 굽힘 E = 직접 E 고정, joint 끔)·`femu`(1.7 재현 키 9번, O-48). 기준 불변.
"""

from __future__ import annotations

import numpy as np
import pytest

import g2_seeds as G


def _summ(tag, **arrs):
    print("\nG2 굽힘(O-40)", tag, " ".join(f"{k}: med {np.median(v):.4g} max {np.max(v):.4g}" for k, v in arrs.items()))


METHODS = ("direct", "femu")


def _m(method):
    return {"engine.elastic_method": method}


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("model", ["mat001", "mat024_coeff", "mat024_table"])
def test_verifier_condition_noise_free(tmp_path, model, method):
    r = G.run_one(model, 0.0, 0, root=tmp_path, cfg=_m(method))
    if model == "mat001":
        assert abs(r["E_err"]) <= 0.01
        return
    assert r["J"] <= 0.01 and r["tab_err"] <= 0.03, r
    assert abs(r["res"]["slots"][0]["valid_range"]["max_plastic_strain"] / r["ep_true"] - 1) <= 0.07


@pytest.mark.slow
@pytest.mark.parametrize("method", METHODS)
def test_o4_distribution_mat001(method):
    E = np.abs([G.run_one("mat001", 0.005, s, cfg=_m(method))["E_err"] for s in G.SEEDS])
    _summ(f"O-4 {method} mat001", E=E)
    assert np.median(E) <= 0.005 and E.max() <= 0.015, E


@pytest.mark.slow
@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("model", ["mat024_coeff", "mat024_table"])
def test_o5_distribution(model, method):
    rows = [G.run_one(model, 0.005, s, cfg=_m(method)) for s in G.SEEDS]
    E = np.abs([r["E_err"] for r in rows])
    tab = np.array([r["tab_err"] for r in rows])
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    _summ(f"O-5 {method} {model}", E=E, tab=tab, ratio=ratio,
          ev=[r["res"]["metadata"]["termination"]["evaluations"] for r in rows])
    assert np.median(E) <= 0.005 and E.max() <= 0.015, E
    assert np.median(tab) <= 0.03 and tab.max() <= 0.05, tab
    assert np.all(ratio <= 1.2), ratio
