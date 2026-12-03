"""G2-압축 (module-boundaries.md §5.3 O-22–O-28·O-37, (1.6) O-40 재판정). 픽스처 tests/fixtures/optim/compression/g2_compression.json.

노이즈 0%는 개별 기준, 노이즈 0.5%(곡선 가산 σ = 0.005·max|F|, 배럴링 σ_D = 0.005·|D − D₀|, 시드 1–13)는 분포 기준(`slow`).

(1.6) **기본 설정 판정**(module-boundaries.md §5.3 G2-압축 주): 잡 설정·슬롯 옵션으로 `alignment.max_slope_*`·
`smoothing_weight`를 바꾸지 않는다(1.4–1.5의 창 0.05·대역 0.7(O-22)·smoothing 0·first_node 0.01 제거). 곡선 원시 점 수 =
MatNexus `curve_max_points` 5000점(기본), 2000점 변형을 함께 판정(O-39 점 수 민감도). O-28은 계약 §8.6 적층 비대칭(굽힘 1+3,
압축 3+1)을 픽스처로 쓴다.

판정 수치 추적: 분포 시험은 `-s`에서 `G2-압축 판정 …` 한 줄(항목마다 값/기준(여유 %))을 낸다. O-24·O-27 분포는
`mat024_coeff`·`mat024_table` 둘 다(「O-23 기준」), O-25 (a)는 J/J(참값) ≤1.2 포함, O-28 판정 코드는 `preflight`로 본다.

(1.7, O-48) 1.7 기본 설정으로 판정한다. O-23·O-24에 E 기준(사용자 결정 2026-12-02): 잡음 0.5% 13시드 |E| 5000점 중앙값
≤0.75%·최대 ≤1.5%, 2000점 변형 중앙값 ≤0.75%·최대 ≤2.0%. O-25 (a)는 두 층(시드별 판정 + (a) 집합 5개 이상일 때 중앙값 ≤3%,
미만이면 기록만). O-28은 plastic 2구간(testspec.md §8.7)으로 strict xfail 해제(O-45 (a), 기준 불변) + `max_slope` 창 폭 변형.

(1.8) 탄성 방법 매개변수화(module-boundaries.md O-49·O-48): `direct`(1.8 기본 — O-49 판정)·`femu`(1.7 재현 키 9번 — O-48 판정,
1.7과 같은 수치). 기준은 둘 다 그대로(완화 없음). O-27은 direct에서 카드별 E 기준(사용자 결정 F1·G1 — 굽힘 카드 E 중앙 ≤0.5%·
최대 ≤1.5%, 압축 카드 E = O-23·O-24 E 기준 중앙 ≤0.75%·최대 5000점 ≤1.5%·2000점 ≤2.0%), 압축 E는 K1 경로(joint 없음 —
대리모델 `no_friction_correction`), femu는 1.7 O-27 E 기준(공유 E). O-24·O-25(압축 단독 μ 식별)는 direct에서 D4 joint(순위 3).
O-26·O-37은 E 고정(외부 E), O-28은 모드 B라 두 방법이 같은 1.7 단계다(direct 설정이어도 femu — 적용 밖 `mode_b`).
"""

from __future__ import annotations

import functools

import numpy as np
import pytest

import cmp_g2 as G

MU3 = tuple(G.F["o24"]["mu_true"])
NPTS = (G.RAW_POINTS, 2000)
# (1.7) O-23·O-24 E 기준(점 수별, module-boundaries.md §5.3 O-23·O-24·O-48): (중앙값, 최대)
E_LIM = {G.RAW_POINTS: (0.0075, 0.015), 2000: (0.0075, 0.020)}
# (1.6 R4) 계약 §5.2 ④ 창 중심 합집합·§5.1 x_e 하한 x_fit_hi + w·elastic 단계 비교 x ≤ x_fit_hi − x₀로 기본 설정 통과.
# O-24 배럴링 잡음은 곡선 잡음과 독립 흐름(default_rng([seed, 1]), 계약 §5.3 주, 2026-12-01 사용자 결정).
# (1.7) O-28 테이블 strict xfail 해제 — plastic 2구간(O-45 (a)).


MODELS = ("mat024_coeff", "mat024_table")
#: (1.8) 탄성 방법(O-49 direct / O-48 femu)
METHODS = ("direct", "femu")


def _m(method):
    return {"engine.elastic_method": method}


def _summ(tag, **arrs):
    print("\nG2-압축", tag, " ".join(f"{k}: med {np.median(v):.4g} max {np.max(v):.4g}" for k, v in arrs.items()))


def _judge(tag, *items):
    """판정 수치 요약 한 줄(`-s`): 항목마다 `이름 값/기준(여유 %)`. 여유 = 1 − 값/기준. 기준은 계약 §5.3 원문 그대로."""
    print("G2-압축 판정", tag, " ".join(f"{k} {v:.4g}/{lim:g}({(1 - v / lim) * 100:.0f}%)" for k, v, lim in items))


# ---------------------------------------------------------------- O-22 탄성
@pytest.mark.parametrize("method", METHODS)
def test_o22_noise_free(tmp_path, method):
    r = G.run_o22(0.0, 0, root=tmp_path, cfg=_m(method))
    assert abs(r["E_err"]) <= 0.01, r["E_err"]


@pytest.mark.slow
@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("n", NPTS)
def test_o22_distribution(n, method):
    E = np.abs([G.run_o22(0.005, s, n=n, cfg=_m(method))["E_err"] for s in G.SEEDS])
    _summ(f"O-22 {method} n={n}", E=E)
    assert np.median(E) <= 0.005 and E.max() <= 0.015, E


# ---------------------------------------------------------------- O-23 탄소성 μ 고정
@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("model", ["mat024_coeff", "mat024_table"])
@pytest.mark.parametrize("hd", G.F["o23"]["h_over_D"])
def test_o23_noise_free(tmp_path, model, hd, method):
    r = G.run_cyl(model, 0.0, 0, hd=hd, mu_true=G.F["o23"]["mu"], mu_mode="fixed", barrel=False, root=tmp_path,
                  with_truth=False, cfg=_m(method))
    assert r["J"] <= 0.01 and r["tab_err"] <= 0.03, (r["J"], r["tab_err"])


@pytest.mark.slow
@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("n", NPTS)
@pytest.mark.parametrize("model", ["mat024_coeff", "mat024_table"])
@pytest.mark.parametrize("hd", G.F["o23"]["h_over_D"])
def test_o23_distribution(model, hd, n, method):
    rows = [G.run_cyl(model, 0.005, s, hd=hd, mu_true=G.F["o23"]["mu"], mu_mode="fixed", barrel=False, n=n,
                      cfg=_m(method)) for s in G.SEEDS]
    tab = np.array([r["tab_err"] for r in rows])
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    E = np.abs([r["E_err"] for r in rows])
    em, ex = E_LIM[n]
    _summ(f"O-23 {method} {model} h/D={hd} n={n}", E=E, tab=tab, ratio=ratio)
    _judge(f"O-23 {method} {model} h/D={hd} n={n} E최대시드={G.SEEDS[int(np.argmax(E))]}", ("E_med", np.median(E), em),
           ("E_max", E.max(), ex), ("tab_med", np.median(tab), 0.03), ("tab_max", tab.max(), 0.05),
           ("ratio_max", ratio.max(), 1.2))
    assert np.median(tab) <= 0.03 and tab.max() <= 0.05, tab
    assert np.all(ratio <= 1.2), ratio
    assert np.median(E) <= em and E.max() <= ex, E  # (1.7) O-23 E 기준


# ---------------------------------------------------------------- O-24 μ 식별 + 배럴링
@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("model", ["mat024_coeff", "mat024_table"])
@pytest.mark.parametrize("mu", MU3)
def test_o24_noise_free(tmp_path, model, mu, method):
    r = G.run_cyl(model, 0.0, 0, hd=G.F["o24"]["h_over_D"], mu_true=mu, mu_mode="identify", barrel=True, root=tmp_path,
                  with_truth=False, cfg=_m(method))
    assert r["J"] <= 0.01 and r["tab_err"] <= 0.03, (r["J"], r["tab_err"])
    assert r["mu_err"] <= 0.01 and r["decision"] == "identify", r


@functools.lru_cache(maxsize=None)
def _o24_rows(model, mu, n, method):
    return tuple(G.run_cyl(model, 0.005, s, hd=G.F["o24"]["h_over_D"], mu_true=mu, mu_mode="identify",
                           barrel=True, n=n, cfg=_m(method)) for s in G.SEEDS)


@pytest.mark.slow
@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("n", NPTS)
@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("mu", MU3)
def test_o24_distribution(mu, model, n, method):
    """테이블 오차·J/J(참값)·식별 판정(「테이블: O-23 기준」 = coeff·table 둘 다). Δμ는 `test_o24_distribution_dmu`
    (같은 실행 결과 재사용)."""
    rows = _o24_rows(model, mu, n, method)
    tab = np.array([r["tab_err"] for r in rows])
    dmu = np.array([r["mu_err"] for r in rows])
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    E = np.abs([r["E_err"] for r in rows])
    em, ex = E_LIM[n]
    _summ(f"O-24 {method} {model} mu={mu} n={n}", E=E, tab=tab, dmu=dmu, ratio=ratio,
          ev=[r["res"]["metadata"]["termination"]["evaluations"] for r in rows])
    if method == "direct":  # (1.8) 압축 단독 μ 식별 = 순위 3(D4 joint, O-55 (c))
        assert all(r["res"]["metadata"]["elastic"]["moduli"]["compressive"]["joint"]["reason"] == "friction_identified"
                   for r in rows)
    _judge(f"O-24 {method} {model} mu={mu} n={n} E최대시드={G.SEEDS[int(np.argmax(E))]}", ("E_med", np.median(E), em),
           ("E_max", E.max(), ex), ("tab_med", np.median(tab), 0.03), ("tab_max", tab.max(), 0.05),
           ("ratio_max", ratio.max(), 1.2))
    assert np.median(tab) <= 0.03 and tab.max() <= 0.05, tab
    assert np.all(ratio <= 1.2), ratio
    assert all(r["decision"] == "identify" for r in rows)
    assert np.median(E) <= em and E.max() <= ex, E  # (1.7) O-24 E 기준(O-23 E 기준, μ_true별)


@pytest.mark.slow
@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("n", NPTS)
@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("mu", [pytest.param(m, id=str(m)) for m in MU3])
def test_o24_distribution_dmu(mu, model, n, method):
    dmu = np.array([r["mu_err"] for r in _o24_rows(model, mu, n, method)])
    worst = G.SEEDS[int(np.argmax(dmu))]
    _summ(f"O-24 dmu {method} {model} mu={mu} n={n}", dmu=dmu)
    _judge(f"O-24 dmu {method} {model} mu={mu} n={n} 최악시드={worst}", ("dmu_med", np.median(dmu), 0.02),
           ("dmu_max", dmu.max(), 0.04))
    assert np.median(dmu) <= 0.02 and dmu.max() <= 0.04, dmu


# ---------------------------------------------------------------- O-25 배럴링 없음 (조용히 틀린 결과 금지)
def _o25_flagged(r) -> bool:
    return "FRICTION_HARDENING_CORRELATION" in r["codes"] and "add_barrel_diameter" in r["recs"]


def _o25_good(r) -> bool:
    """(a) 시드별 판정(1.7 문구 확정): 테이블 노드 오차 ≤5%, J/J(참값) ≤1.2, |Δμ| ≤0.04. J비는 `J_true`가 있을 때만
    (무잡음은 J(참값) = 0이라 비가 정의되지 않는다). 중앙값은 한 시드로 정의되지 않아 시드별 조건에 넣지 않는다 —
    (a) 집합 분포 판정(중앙값 ≤3%, 집합 5개 이상일 때만)은 `test_o25_distribution`."""
    ok = r["tab_err"] <= 0.05 and r["mu_err"] <= 0.04
    if "J_true" in r:
        ok = ok and r["J"] / r["J_true"] <= 1.2
    return ok


def _o25_ok(r) -> bool:
    return _o25_good(r) or _o25_flagged(r)


@pytest.mark.parametrize("method", METHODS)
def test_o25_noise_free(tmp_path, method):
    r = G.run_cyl("mat024_table", 0.0, 0, hd=G.F["o24"]["h_over_D"], mu_true=0.15, mu_mode="identify", barrel=False,
                  root=tmp_path, with_truth=False, cfg=_m(method))
    assert _o25_ok(r), r
    fd = r["friction_diag"]
    assert fd is not None and {"param", "max_abs_corr", "vif", "r2"} <= set(fd)


@pytest.mark.slow
@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("n", NPTS)
def test_o25_distribution(n, method):
    rows = [G.run_cyl("mat024_table", 0.005, s, hd=G.F["o24"]["h_over_D"], mu_true=0.15, mu_mode="identify",
                      barrel=False, n=n, cfg=_m(method)) for s in G.SEEDS]
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    _summ(f"O-25 n={n}", tab=[r["tab_err"] for r in rows], dmu=[r["mu_err"] for r in rows], ratio=ratio,
          r2=[r["friction_diag"]["r2"] for r in rows])
    a = [r for r in rows if _o25_good(r)]
    b = [r for r in rows if _o25_flagged(r)]
    silent = [s for s, r in zip(G.SEEDS, rows) if r["tab_err"] > 0.05 and not _o25_flagged(r)]
    a_only = [r for r in a if not _o25_flagged(r)]
    print(f"G2-압축 판정 O-25 {method} n={n} (a) {len(a)}/{len(rows)} (b) {len(b)}/{len(rows)} (a)만 {len(a_only)} "
          f"ratio_max {ratio.max():.4g}/1.2 조용히틀림 {silent}"
          + (f" (a)집합 tab_med {np.median([r['tab_err'] for r in a]):.4g}/0.03" if a else ""))
    bad = [(s, r["tab_err"], r["mu_err"], r["J"] / r["J_true"], r["friction_diag"])
           for s, r in zip(G.SEEDS, rows) if not _o25_ok(r)]
    assert not bad, bad
    assert not silent, silent  # 테이블 최대 오차 > 5%인데 (b)가 없는 시드 = 실패
    assert all(r["friction_diag"] is not None for r in rows)  # 시드별 |corr|·VIF·R² 기록
    # (1.7) (a) 분포 판정: (a)에 든 시드 집합의 테이블 중앙값 ≤3% — 집합 5개 이상일 때만(미만은 위 줄에 기록만, 비면 해당 없음)
    if len(a) >= 5:
        assert np.median([r["tab_err"] for r in a]) <= 0.03, [r["tab_err"] for r in a]


# ---------------------------------------------------------------- O-27 굽힘 + 압축 동시 피팅
@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("model", ["mat024_coeff", "mat024_table"])
def test_o27_noise_free(tmp_path, model, method):
    r = G.run_o27(model, 0.0, 0, root=tmp_path, cfg=_m(method))
    assert r["tab_err"] <= 0.03 and r["mu_err"] <= 0.01 and r["decision"] == "identify", r
    if method == "femu":
        assert abs(r["E_err"]) <= 0.01, r
        assert "COMPRESSION_ELASTIC_WEIGHT_ZEROED" in r["codes"]  # 압축 C 없음 + 굽힘 C 교정 (§8.5)
        return
    # (1.8) direct: 카드별 E, §8.5 자동 0 없음, 압축 E는 K1(대리모델 no_friction_correction — plastic 1회, joint 없음)
    assert set(r["E_err_kind"]) == {"flexural", "compressive"} and max(map(abs, r["E_err_kind"].values())) <= 0.01, r
    assert "COMPRESSION_ELASTIC_WEIGHT_ZEROED" not in r["codes"]
    m = r["res"]["metadata"]["elastic"]["moduli"]["compressive"]
    assert m["direct"]["friction_update"]["status"] == "no_friction_correction" and m["joint"]["reason"] == "config_off"
    assert "joint" not in r["res"]["metadata"]["termination"]["per_stage"]


@pytest.mark.slow
@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("n", NPTS)
@pytest.mark.parametrize("model", MODELS)
def test_o27_distribution(model, n, method):
    """femu = 1.7 O-27(공유 E 기준 중앙 ≤0.5%·최대 ≤1.5%). direct = O-49 O-27(카드별 E — 굽힘 카드 0.5/1.5%, 압축 카드
    O-23·O-24 E 기준 0.75%/점 수별 최대, K1 경로·joint 없음 — 대조값 계약 계획 §4.3 `f1_off` 0.21/0.84%)."""
    rows = [G.run_o27(model, 0.005, s, n=n, cfg=_m(method)) for s in G.SEEDS]
    tab = np.array([r["tab_err"] for r in rows])
    dmu = np.array([r["mu_err"] for r in rows])
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    ev = [r["res"]["metadata"]["termination"]["evaluations"] for r in rows]
    if method == "femu":
        E = np.abs([r["E_err"] for r in rows])
        e_items = [("E_med", np.median(E), 0.005), ("E_max", E.max(), 0.015)]
    else:
        Ef = np.abs([r["E_err_kind"]["flexural"] for r in rows])
        Ec = np.abs([r["E_err_kind"]["compressive"] for r in rows])
        e_items = [("Ef_med", np.median(Ef), 0.005), ("Ef_max", Ef.max(), 0.015),
                   ("Ec_med", np.median(Ec), E_LIM[n][0]), ("Ec_max", Ec.max(), E_LIM[n][1])]
        assert all(r["res"]["metadata"]["elastic"]["moduli"]["compressive"]["direct"]["friction_update"]["status"]
                   == "no_friction_correction" and "joint" not in r["res"]["metadata"]["termination"]["per_stage"]
                   for r in rows)
    _summ(f"O-27 {method} {model} n={n}", tab=tab, dmu=dmu, ratio=ratio, ev=ev,
          **{k: [abs(r["E_err_kind"].get(k, r["E_err"])) for r in rows] for k in ("flexural", "compressive")})
    _judge(f"O-27 {method} {model} n={n}", *e_items,
           ("tab_med", np.median(tab), 0.03), ("tab_max", tab.max(), 0.05), ("dmu_med", np.median(dmu), 0.02),
           ("dmu_max", dmu.max(), 0.04), ("ratio_max", ratio.max(), 1.2))
    assert all(r["decision"] == "identify" for r in rows)  # 「μ는 O-24 기준」
    for name, v, lim in e_items:
        assert v <= lim, (name, v, lim)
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
    """E 오차 ≤2%(슬롯별). 테이블 오차는 `test_o28_mode_b_plastic_table`."""
    r = _o28(tmp_path_factory)
    print("\nG2-압축 O-28", {s: r[s] for s in ("a", "b")})
    _judge("O-28", *[(f"E_{s}", abs(r[s]["E_err"]), 0.02) for s in ("a", "b")],
           *[(f"tab_{s}", r[s]["tab_err"], 0.05) for s in ("a", "b")])
    for s in ("a", "b"):
        assert abs(r[s]["E_err"]) <= 0.02, r[s]


@pytest.mark.slow
def test_o28_mode_b_plastic_table(tmp_path_factory):
    """(1.7) O-45 (a): plastic 2구간으로 테이블 ≤5%(슬롯 유효 범위, 기준 불변 — 개정 시 측정 0.03/0.23–0.28%). 1.6은
    a 9.0%·b 24%로 strict xfail이었다. 결과에 2구간 기록(`phases`, 1구간 고정 a.eps0·b.eps0)."""
    r = _o28(tmp_path_factory)
    for s in ("a", "b"):
        assert r[s]["tab_err"] <= 0.05, r[s]
    ph = r["res"]["metadata"]["termination"]["per_stage"]["plastic"]["phases"]
    assert [p["fixed_params"] for p in ph] == [["a.eps0", "b.eps0"], []]


@pytest.mark.slow
@pytest.mark.parametrize("frac", [0.019, 0.021, 0.025, 0.03])
def test_o28_window_frac_variants(frac):
    """(1.7) O-45 (a): `max_slope` 창 폭 변형에서도 기준 충족(슬롯별 E ≤2%, 테이블 ≤5%) — 1.6은 값에 따라 통과·실패 교대
    (개정 시 측정 0.04/0.30·0.03/0.05·0.03/0.34·0.05/0.45%)."""
    r = G.run_o28(cfg={"alignment.max_slope_window_frac": frac})
    _judge(f"O-28 frac={frac}", *[(f"E_{s}", abs(r[s]["E_err"]), 0.02) for s in ("a", "b")],
           *[(f"tab_{s}", r[s]["tab_err"], 0.05) for s in ("a", "b")])
    for s in ("a", "b"):
        assert abs(r[s]["E_err"]) <= 0.02 and r[s]["tab_err"] <= 0.05, (frac, r[s])


@pytest.mark.parametrize("only", ["bending", "compression"])
def test_o28_single_test_two_plastic_slots_underdetermined(only):
    """O-28 판정 코드: 단일 시험 2소성 슬롯 → `IDENTIFIABILITY_UNDERDETERMINED`(기본 reject = 오류, warn = 경고)."""
    assert G.o28_preflight() == []  # 기준 구성(굽힘 + 압축, 2슬롯)은 오류·경고 없음
    iss = G.o28_preflight(tests=(only,))
    assert ("IDENTIFIABILITY_UNDERDETERMINED", "error") in iss, iss
    assert "MODE_B_PLASTIC_SLOTS_EXCEEDED" not in [c for c, _ in iss]
    warn = G.o28_preflight(tests=(only,), cfg={"identifiability.precheck_mode": "warn"})
    assert ("IDENTIFIABILITY_UNDERDETERMINED", "warning") in warn and not [i for i in warn if i[1] == "error"], warn


@pytest.mark.parametrize("tests", [("bending", "compression"), ("bending",)], ids=["two_tests", "one_test"])
def test_o28_three_plastic_slots_exceeded(tests):
    """O-28 판정 코드: 3소성 슬롯 → `MODE_B_PLASTIC_SLOTS_EXCEEDED`(오류, precheck_mode와 무관)."""
    for cfg in (None, {"identifiability.precheck_mode": "warn"}):
        iss = G.o28_preflight(tests=tests, third_slot=True, cfg=cfg)
        assert ("MODE_B_PLASTIC_SLOTS_EXCEEDED", "error") in iss, iss


# ---------------------------------------------------------------- O-37 C 식별
def test_o37_compliance_identified(tmp_path):
    r = G.run_o37(root=tmp_path)
    assert abs(r["C_err"]) <= 0.02, r["C_err"]
    ci = r["compliance"]
    assert ci["applied"] is False and ci["reason"] == "identified" and ci["value_m_per_n"] == pytest.approx(r["C"])
