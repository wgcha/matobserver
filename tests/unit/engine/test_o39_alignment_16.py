"""(1.6) O-39 정렬 개정 (testspec.md §5 1단계 순서·§5.2 `max_slope` 창 폭·§7 보정 후 검사, recipe.md §7.2 verify 같은 규칙).

(a) 1단계 순서: 촘촘한 합성 크로스헤드 곡선(δ_ch = δ_spec + C·F, 하중 잡음 0.5%)에서 C ∈ {2e-8, 2e-7} m/N 모두 곡선이 남고
    보정 곡선 하중 편향 ≤0.03%(1.5 순서 편향은 기록), C 없음이면 1.5와 비트 동일, `COMPLIANCE_NONMONOTONIC` 후 점을 자르지 않음.
(b) `max_slope` 창: σ̂ = 0 → w = frac·L_s, 잡음 곡선 w = w_n 식(≤1e-12), w_n > 0.25·L_s → 상한·`ALIGN_TOE_WINDOW_CAPPED`,
    해석측이 시험측 w를 그대로 씀, `elastic` 단계 해석측 탐색이 시험 Ω1 안, verify `max_slope_fit` = 엔진 (k₀, x_fit_hi),
    결과 `window.x_toe_window_m`, 기본 band 0.7·slope_tol 0.03, 5000점·20000점 k₀ 차이 기록.
(c) (1.6 R4) §5.2 ④ 맞춤 구간 = 대역 창 중심의 합집합(첫 유효 창이면 시작점), §5.1 x_e 하한 x_fit_hi + w, `window.x_toe_fit_hi` =
    새 x_fit_hi(+w 없음), `elastic` 단계 비교 = Ω1 중 x ≤ x_fit_hi − x₀(점 < `elastic_min_raw_points`면 Ω1 전체).
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from matobserver.core import errors as E
from matobserver.core.config import Config
from matobserver.core.types import CurveData, ResponseDef, ResponseWindow
from matobserver.engine import alignment as AL
from matobserver.verify import recipe_checks as RC

CFG = Config()


def _resp(tm=None):
    return ResponseDef(response_key="force_disp", kind="curve", test_channel="force", axis="displacement", extractor={},
                       weight=1.0, window=ResponseWindow(x_min=None, x_max=None, split="auto", region_weights=None,
                                                         toe_method=tm))


# --------------------------------------------------------------------------------------
# 1.5 1단계(비교용 사본: (c) 보정 → (d) 누적 최대 필터 → (e))
# --------------------------------------------------------------------------------------
def _normalize_15(x, y, C, tol_u=0.005, tol_rel_d=1e-9):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    if C:
        x = x - C * y
    full = float(np.max(x) - np.min(x))
    cut = AL._loading_cut(x, tol_u)
    xl, yl = x[:cut], y[:cut]
    prev = np.concatenate([[-np.inf], np.maximum.accumulate(xl)[:-1]])
    keep = xl > prev
    xl, yl = xl[keep], yl[keep]
    tol_d = tol_rel_d * (full or 1.0)
    xs, ys = [xl[0]], [[yl[0]]]
    for xi, yi in zip(xl[1:], yl[1:]):
        if abs(xi - xs[-1]) <= tol_d:
            ys[-1].append(yi)
        else:
            xs.append(xi)
            ys.append([yi])
    return np.asarray(xs), np.asarray([float(np.mean(v)) for v in ys])


FMAX = 2.0e4  # 압축형 하중 규모 [N] — 점 간격 Δx(3e-7 m)가 C·(하중 잡음 100 N)과 같은 자릿수(C = 2e-8 → 2e-6 m)


def _f_true(d):
    """하중 곡선 [N] (최대 ≈ FMAX)."""
    return FMAX * np.tanh(np.asarray(d) / 1.5e-3)


def _xhead_curve(C, n=20000, noise=0.005, seed=3, d_max=6e-3):
    d = np.linspace(0.0, d_max, n)
    F = _f_true(d)
    Fm = F + np.random.default_rng(seed).normal(0.0, noise * float(np.max(F)), F.shape)
    Fm[0] = 0.0
    return d + C * F, Fm, d


def _bias(xn, yn):
    """보정 곡선 하중 편향 = mean(y − F_true(x)) / F_max."""
    return float(np.mean(yn - _f_true(xn)) / FMAX)


@pytest.mark.parametrize("C", [2e-8, 2e-7])
def test_o39a_step1_order_bias(C):
    x, F, d = _xhead_curve(C)
    nn = AL.normalize(x, F, CFG, compliance_m_per_n=C)
    assert len(nn.x) >= 0.9 * len(x), len(nn.x)  # 곡선이 남는다(1.6: 원 x에서 제하 판정 — 점을 거의 잃지 않음)
    assert np.all(np.diff(nn.x) > 0)
    b16 = _bias(nn.x, nn.y)
    x15, y15 = _normalize_15(x, F, C)
    b15 = _bias(x15, y15) if len(x15) > 10 else math.nan
    print(f"\nO-39(a) C={C:g}: 1.6 편향 {b16 * 100:+.4f}% (점 {len(nn.x)}), 1.5 순서 편향 {b15 * 100:+.4f}% (점 {len(x15)})")
    assert abs(b16) <= 3e-4, b16
    at = AL.prepare_test(x, F, _resp(), CFG, compliance_m_per_n=C)
    assert at.ok, at.issues


def test_o39a_no_compliance_bit_identical_to_15():
    x, F, _ = _xhead_curve(0.0, n=3000)
    # 제하·중복 포함
    x = np.concatenate([x, x[-1:] - np.linspace(0, 1e-3, 50)])
    F = np.concatenate([F, F[-1:] * np.linspace(1, 0.2, 50)])
    x = np.insert(x, 100, x[100])
    F = np.insert(F, 100, F[100] + 1.0)
    nn = AL.normalize(x, F, CFG)
    x15, y15 = _normalize_15(x, F, None)
    assert np.array_equal(nn.x, x15) and np.array_equal(nn.y, y15)


def test_o39a_nonmonotonic_warns_without_cutting():
    d = np.linspace(0.0, 6e-3, 2000)
    F = 400.0 * np.tanh(d / 1.5e-3) * (1 - 0.6 * np.clip((d - 3e-3) / 3e-3, 0, 1))  # 피크 후 하중 감소(굽힘형)
    C = 1e-5  # 과대 C: 보정 δ = d − C·F가 피크 근처에서 후퇴(≫ unload_tol)
    x = d + 1e-7 * F
    nn = AL.normalize(x, F, CFG, compliance_m_per_n=C)
    assert E.COMPLIANCE_NONMONOTONIC in {i.code for i in nn.issues}
    assert len(nn.x) == len(x)  # 점은 자르지 않고 정렬만
    assert np.all(np.diff(nn.x) > 0)
    xc = x - C * F
    o = np.argsort(xc, kind="stable")
    assert np.array_equal(nn.x, xc[o]) and np.array_equal(nn.y, F[o])
    # 1.5 순서는 같은 곡선을 앞부분에서 잘랐다(기록)
    x15, _ = _normalize_15(x, F, C)
    print(f"\nO-39(a) 과대 C: 1.6 점 {len(nn.x)}, 1.5 점 {len(x15)}")


def test_o39a_sim_compliance_after_step_d():
    """해석측 C 식별: (d) 다음에 x_sim + C·F_sim, 안정 정렬 (testspec.md §7)."""
    d = np.linspace(0.0, 6e-3, 500)
    F = _f_true(d)
    C = 2e-7
    nn = AL.normalize(d, F, CFG, is_test=False, sim_compliance=C)
    assert np.allclose(nn.x, d + C * F, rtol=0, atol=1e-18)


# --------------------------------------------------------------------------------------
# (b) max_slope 창 폭
# --------------------------------------------------------------------------------------
def _cmp_curve(n=5000, noise=0.0, seed=1, k=2.0e7, Fy=1000.0, toe=5e-6, xmax=2e-3):
    x = np.linspace(0.0, xmax, n)
    f_toe = 0.3 * k * toe
    xy = toe + (Fy - f_toe) / k
    el = np.where(x < toe, 0.3 * k * x, f_toe + k * (x - toe))
    hard = Fy + 4.0 * Fy * (1.0 - np.exp(-np.clip(x - xy, 0, None) / 3e-4))
    y = np.where(x < xy, el, hard)
    if noise:
        y = y + np.random.default_rng(seed).normal(0.0, noise * float(np.max(y)), y.shape)
        y[0] = 0.0
    return x, y, k


def _window_by_formula(x, y, cfg=CFG):
    Fp = float(np.max(y))
    ih = int(np.nonzero(y >= 0.5 * Fp)[0][0])
    L = float(x[ih] - x[0])
    dy = np.diff(y[: ih + 1])
    sig = 1.4826 * float(np.median(np.abs(dy - np.median(dy)))) / math.sqrt(2.0)
    dxb = L / ih
    k_sec = 0.5 * Fp / L
    tau = float(cfg.get("alignment.max_slope_slope_tol"))
    frac = float(cfg.get("alignment.max_slope_window_frac"))
    w_n = (sig * math.sqrt(12 * dxb) / (tau * k_sec)) ** (2 / 3) if sig > 0 else 0.0
    return min(max(frac * L, w_n), 0.25 * L), w_n, L


def test_o39b_defaults():
    assert CFG.get("alignment.max_slope_band") == 0.7 and CFG.get("alignment.max_slope_slope_tol") == 0.03
    assert AL.DEFAULTS["alignment.max_slope_band"] == 0.7 and AL.DEFAULTS["alignment.max_slope_slope_tol"] == 0.03


def test_o39b_window_noise_free_is_frac():
    """σ̂ = 0(탐색 영역이 등간격 직선 — 이웃 차분이 모두 같음) → w = frac·L_s."""
    x = np.linspace(0.0, 1e-3, 4001)
    k = 2.0e7
    y = np.where(x <= 6e-4, k * x, k * 6e-4 + 0.1 * k * (x - 6e-4))  # 0.5·F_peak 도달점까지 탄성
    fit = AL.max_slope_fit(x, y, float(np.max(y)), CFG)
    _, w_n, L = _window_by_formula(x, y)
    assert w_n < 1e-6 * L
    assert fit.w == pytest.approx(0.02 * L, rel=1e-12) and not fit.capped and fit.k == pytest.approx(k, rel=1e-9)


def test_o39b_window_noisy_is_wn():
    x, y, _ = _cmp_curve(noise=0.005)
    fit = AL.max_slope_fit(x, y, float(np.max(y)), CFG)
    w, w_n, L = _window_by_formula(x, y)
    assert 0.02 * L < w_n < 0.25 * L  # 이 곡선은 w_n 구간
    assert abs(fit.w - w_n) <= 1e-12 * w_n and abs(fit.w_n - w_n) <= 1e-12 * w_n
    at = AL.prepare_test(x, y, _resp("max_slope"), CFG)
    assert at.ok and at.x_toe_window_m == pytest.approx(w_n, rel=1e-12)
    assert E.ALIGN_TOE_WINDOW_CAPPED not in {i.code for i in at.warnings}


def test_o39b_window_capped_warning():
    x, y, _ = _cmp_curve(noise=0.05, seed=2)
    w, w_n, L = _window_by_formula(x, y)
    assert w_n > 0.25 * L
    fit = AL.max_slope_fit(x, y, float(np.max(y)), CFG)
    assert fit.capped and fit.w == pytest.approx(0.25 * L, rel=1e-12)
    at = AL.prepare_test(x, y, _resp("max_slope"), CFG)
    assert E.ALIGN_TOE_WINDOW_CAPPED in {i.code for i in at.warnings}
    # 해석측에는 경고를 내지 않는다(같은 곡선을 해석으로 줘도 AlignedPair에 경고 없음 — 해석측은 w를 받기만 함)
    pair = AL.align_sim(at, CurveData(x, y, "displacement", "force"), CFG)
    assert pair.k0_sim is not None


def test_o39b_sim_uses_test_window():
    xe, ye, k = _cmp_curve(noise=0.005)
    at = AL.prepare_test(xe, ye, _resp("max_slope"), CFG)
    w = at.x_toe_window_m
    xs, ys, _ = _cmp_curve(n=800)  # 무잡음·다른 점 간격 해석 곡선
    pair = AL.align_sim(at, CurveData(xs, ys, "displacement", "force"), CFG)
    nn = AL.normalize(xs, ys, CFG, is_test=False)
    want = AL.max_slope_fit(nn.x, nn.y, float(np.max(nn.y)), CFG, w_abs=w)
    own = AL.max_slope_fit(nn.x, nn.y, float(np.max(nn.y)), CFG)
    assert pair.k0_sim == want.k
    assert own.w != pytest.approx(w)  # 따로 계산하면 다른 폭(해석측 σ̂ = 0 → frac·L_s)


def test_o39b_elastic_stage_sim_search_within_omega1():
    """탄성 전용 카드 해석 곡선이 Ω1 밖에서 더 가팔라지면(기하 강화) elastic 단계 탐색은 Ω1 안으로 한정."""
    xe, ye, k = _cmp_curve()
    at = AL.prepare_test(xe, ye, _resp("max_slope"), CFG)
    xs = np.linspace(0.0, 2e-3, 2000)
    xl = float(at.x_e) + max(float(at.x0), 0.0)
    ys = np.where(xs <= xl, k * xs, k * xl + 3.0 * k * (xs - xl))  # Ω1 밖 기울기 3k
    sim = CurveData(xs, ys, "displacement", "force")
    p_el = AL.align_sim(at, sim, CFG, elastic_only=True)
    p_all = AL.align_sim(at, sim, CFG, elastic_only=False)
    assert p_el.k0_sim == pytest.approx(k, rel=1e-6)
    assert p_all.k0_sim > 1.5 * k


@pytest.mark.parametrize("noise", [0.0, 0.005])
def test_o39b_verify_same_as_engine(noise):
    x, y, _ = _cmp_curve(noise=noise)
    eng = AL.max_slope_fit(x, y, float(np.max(y)), CFG)
    ver = RC.max_slope_fit(x, y, CFG)
    assert ver is not None and ver[0] == eng.k and ver[3] == eng.x_fit_hi


def test_o39b_verify_cap_goes_to_detail_only():
    x, y, k = _cmp_curve(noise=0.05, seed=2)
    chk = RC.check_units(CurveData(x, y, "displacement", "force"), k, "parametric", CFG, method="max_slope")
    assert "capped" in chk.get("detail", "") and chk["code"] == E.VERIFY_UNITS


def test_o39b_points_5000_vs_20000_recorded():
    """같은 곡선(잡음 0.5%)을 5000점·20000점으로 표본화한 k₀ 차이 기록."""
    rows = []
    for seed in range(1, 6):
        k5 = AL.prepare_test(*_cmp_curve(n=5000, noise=0.005, seed=seed)[:2], _resp("max_slope"), CFG).k0
        k20 = AL.prepare_test(*_cmp_curve(n=20000, noise=0.005, seed=seed)[:2], _resp("max_slope"), CFG).k0
        rows.append((k5 / 2.0e7 - 1, k20 / 2.0e7 - 1))
    a = np.array(rows)
    print(f"\nO-39(b) k₀ 오차 5000점 {np.round(a[:, 0] * 100, 2)}%, 20000점 {np.round(a[:, 1] * 100, 2)}%")
    assert np.all(np.abs(a) < 0.1)


# --------------------------------------------------------------------------------------
# (c) (1.6 R4) ④ 창 중심 합집합 · §5.1 x_e 하한 x_fit_hi + w · elastic 단계 비교 x ≤ x_fit_hi − x₀
# --------------------------------------------------------------------------------------
def _fit_interval_ref(x, y, cfg=CFG):
    """testspec.md §5.2 ①–④를 창마다 np.polyfit으로 독립 계산 → (x_fit_lo, x_fit_hi, 창 합집합 끝)."""
    Fp = float(np.max(y))
    ih = int(np.nonzero(y >= 0.5 * Fp)[0][0])
    xs0, L = float(x[0]), float(x[ih] - x[0])
    w = _window_by_formula(x, y, cfg)[0]
    n = int(cfg.get("alignment.filter.presample_points"))
    u = np.linspace(0.0, L, n)
    yu = np.interp(u + xs0, x[: ih + 1], y[: ih + 1])
    m = max(2, int(round(w / (L / (n - 1)))) + 1)
    k = np.array([np.polyfit(u[i:i + m], yu[i:i + m], 1)[0] for i in range(n - m + 1)])
    mean = np.array([np.mean(yu[i:i + m]) for i in range(n - m + 1)])
    valid = mean >= float(cfg.get("alignment.contact_force_ratio")) * Fp
    kv = np.where(valid, k, -np.inf)
    j = int(np.argmax(kv))
    ok = kv >= float(cfg.get("alignment.max_slope_band")) * kv[j]
    lo = hi = j
    while lo > 0 and ok[lo - 1]:
        lo -= 1
    while hi + 1 < len(ok) and ok[hi + 1]:
        hi += 1
    half = 0.5 * (u[m - 1] - u[0])
    first = int(np.argmax(valid))
    x_lo = xs0 + u[lo] + (0.0 if lo == first else half)
    return x_lo, xs0 + u[hi] + half, xs0 + u[hi + m - 1]


@pytest.mark.parametrize("noise,seed", [(0.0, 1), (0.005, 1), (0.005, 3)])
def test_o39c_fit_interval_is_window_centers(noise, seed):
    x, y, k = _cmp_curve(noise=noise, seed=seed)
    fit = AL.max_slope_fit(x, y, float(np.max(y)), CFG)
    lo, hi, hi_union = _fit_interval_ref(x, y)
    L = float(x[np.nonzero(y >= 0.5 * np.max(y))[0][0]] - x[0])
    assert abs(fit.x_fit_lo - lo) <= 1e-9 * L and abs(fit.x_fit_hi - hi) <= 1e-9 * L
    assert hi_union - fit.x_fit_hi == pytest.approx(0.5 * fit.w, rel=0.05)  # 창 합집합 끝 − w/2
    sel = (x >= fit.x_fit_lo) & (x <= fit.x_fit_hi)
    assert fit.npts == int(np.sum(sel))
    if noise == 0.0:  # 무잡음: 항복점 초과가 창 합집합 끝보다 w/2 작고 k₀ 상대오차 ≤1e-3(O-29 기준)
        xy = 5e-6 + (1000.0 - 0.3 * k * 5e-6) / k
        assert fit.x_fit_hi - xy < 0.5 * fit.w and abs(fit.k / k - 1) <= 1e-3


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_o39c_xe_lower_bound_and_reported_fit_hi(seed):
    x, y, _ = _cmp_curve(noise=0.005, seed=seed)
    at = AL.prepare_test(x, y, _resp("max_slope"), CFG)
    nn = AL.normalize(x, y, CFG, is_test=True)
    fit = AL.max_slope_fit(nn.x, nn.y, float(np.max(nn.y)), CFG)
    assert at.ok and at.x_toe_fit_hi == pytest.approx(fit.x_fit_hi - at.x0, rel=1e-12)  # +w 없음
    assert at.x_e > at.x_toe_fit_hi + at.x_toe_window_m


def test_o39c_elastic_stage_compares_fit_interval_only():
    from dataclasses import replace

    x, y, k = _cmp_curve(noise=0.005, seed=2)
    at = AL.prepare_test(x, y, _resp("max_slope"), CFG)
    xs = np.linspace(0.0, 2e-3, 1500)
    sim = CurveData(xs, k * xs, "displacement", "force")
    el = at.region == "elastic"
    want = np.where(el & (at.grid > at.x_toe_fit_hi), "excluded", at.region)
    assert np.sum(el & (at.grid > at.x_toe_fit_hi)) > 0 and np.sum(want == "elastic") >= 5
    p_el = AL.align_sim(at, sim, CFG, elastic_only=True)
    assert list(p_el.region) == list(want)
    assert list(AL.align_sim(at, None, CFG, elastic_only=True).region) == list(want)  # 실패 평가도 같은 잔차 길이
    assert list(AL.align_sim(at, sim, CFG, elastic_only=False).region) == list(at.region)  # plastic·joint: Ω1 전체
    # 맞춤 구간 안 격자점 < elastic_min_raw_points → Ω1 전체
    tiny = replace(at, x_toe_fit_hi=float(at.grid[2]))
    assert list(AL.align_sim(tiny, sim, CFG, elastic_only=True).region) == list(at.region)
    # force_window는 영향 없음
    fw = AL.prepare_test(x, y, _resp("force_window"), CFG)
    assert list(AL.align_sim(fw, sim, CFG, elastic_only=True).region) == list(fw.region)


def test_o39c_elastic_stage_failed_run_same_label_via_evaluator(tmp_path):
    """(1.6 R4) Evaluator 경로: `elastic` 단계에서 해석 실패 run(곡선 없음)도 성공 run과 같은 라벨
    (`elastic_stage_region`)·같은 잔차 길이 — 실패 평가가 Ω1 전체 라벨을 받으면 GN 잔차 길이가 달라진다(lsq → scalar 강등)."""
    import cmp_g2 as G
    import mo_cmp_doubles as CD
    import mo_optim_doubles as D
    from matobserver.engine.context import preprocess
    from matobserver.engine.evaluate import Evaluator

    t, _ = G.cyl_test("t1", hd=1.0, mu_true=0.1, strain_max=0.3, noise=0.005, seed=2, root=tmp_path, barrel=False,
                      friction={"mode": "fixed", "value": 0.1}, manifest_kw={"toe_method": "max_slope"}, n=2000)
    spec = D.make_spec([t], [G.slot_input("mat024_coeff")], solver=("surrogate_compression", {}))
    svc = D.FakeServices(tmp_path, CD.make_registry(), Config(dict(G.CFG)))
    prep = preprocess(spec, svc)
    rc = prep.tests[0].runs[0]
    at = rc.aligned["force_disp"]
    want = AL.elastic_stage_region(at, svc.config)
    assert at.toe_method == "max_slope" and int(np.sum(want == "excluded")) > 0  # 라벨이 Ω1 전체와 실제로 다름
    ev = Evaluator(prep, svc, "surrogate_compression", {}, 60)
    th = {**prep.initial, **G._swift_truth()}
    ok = ev.evaluate(th, "elastic", elastic_only=True)
    orig = ev._run_case

    def _fail(case, mats, wd, test_key):  # 해석은 돌지만 곡선 추출 실패
        from dataclasses import replace
        return replace(orig(case, mats, wd, test_key), extracted=None)

    ev._run_case = _fail
    bad = ev.evaluate(th, "elastic", elastic_only=True)
    key = (rc.run.run_id, "force_disp")
    assert ok.valid and not bad.valid and bad.penalized
    assert list(ok.pairs[key].region) == list(want)
    assert list(bad.pairs[key].region) == list(want)
    assert len(bad.residual) == len(ok.residual) > 0
    # plastic 단계(elastic_only=False)는 실패해도 Ω1 전체 라벨
    bad_p = ev.evaluate(th, "plastic", elastic_only=False)
    assert list(bad_p.pairs[key].region) == list(at.region)
