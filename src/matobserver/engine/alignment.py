"""정렬·재샘플링 8단계 (testspec.md §5) — I/O·레지스트리 의존 없는 순수 모듈(module-boundaries.md §4.6, B-7).

공개 함수:

* `align_pair(exp, sim, response, cfg, *, compliance_m_per_n=None)` → `AlignedPair` (계약 §4.6 시그니처, 선택 키워드 추가)
* `prepare_test(x, y, response, cfg, ...)` → `AlignedTest` (시험측 1–6단계, 잡 시작 시 1회)
* `align_sim(test, sim, cfg)` → `AlignedPair` (해석측 1·3·6단계 + 8단계, 매 평가)
* `output_intervals(...)` (7단계), `compliance_correct(...)` (1단계 c, 시험측에서만 1회)
* (1.7) `output_dx(test, cfg)`·`elastic_min_steps(cfg)` (7단계 `region` 규칙), `noise_ratio`·`noise_divisor`·
  `noise_sigma_block` (§5.4), `max_slope_fit`(§5.2 직선성 검사·축소 포함 — verify 레시피 검사가 같은 함수를 쓴다)
* (1.8) `toe_fit_mask(test, cfg)` — `force_window` 3단계 맞춤 점 접근자(탄성 직접 산정 창용, 정렬 규칙 불변)

(1.4) 3단계 토우 맞춤 방법 `toe_method`(§5.2: `force_window` = 1.3 규칙 비트 동일, `max_slope` = 가장 가파른 처음 직선 구간),
4단계 상한 `x_cap`(압축 공칭 변형률 상한 → `COMPRESSION_STRAIN_LIMITED`, `cut_by`), run별 `x_final`(1단계 결과 마지막 점,
원점 이동 후), 해석측 C 식별(`sim_compliance`: x_sim ← x_sim + C·F_sim, 1단계 c 위치 — testspec.md §7).

(1.6) 1단계 순서 (a) → (b) → (d) 원 x 제하 판정·누적 최대 필터 → (c) 보정·x 안정 정렬 → (e)(§5·§7, C 없으면 1.5와 비트 동일).
`max_slope` 창 폭 w = min(max(frac·L_s, w_n), 0.25·L_s), w_n = (σ̂·√(12·Δx̄)/(τ·k_sec))^(2/3)(§5.2 「창 폭」), 상한이면 시험측만
경고 `ALIGN_TOE_WINDOW_CAPPED`. 해석측은 시험측 절대 w를 그대로 쓴다.

(1.7) §5.2 맞춤 구간 직선성 지표 ρ = k_b/k_a와 탐색 영역 축소(시험측·레시피 검사만, `max_slope_search_max_iter = 0`이면
검사 끔 = 1.6 비트 동일, 경고 `ALIGN_TOE_SEARCH_REDUCED`·`ALIGN_TOE_FIT_NONLINEAR`), 시험측이 축소된 run의 해석측 탐색 한정
(x ≤ x_srch + max(x₀,exp, 0)). §5.4 잡음 백색성 비 R = σ̂_d/σ̂_b(곡선 전체, 시험측)와 R > `noise_ratio_max`일 때 σ̂ ← σ̂_d/R
(경고 `CURVE_NOISE_NOT_WHITE`). §5.3 출력 간격 `region` 규칙(`output_dx`·`elastic_min_steps`)과 스텝 수 상한
(`output_intervals`의 `info`).

수치는 SI. `cfg`는 `Config`(점 표기 `get`) 또는 점 표기 키 매핑. 없는 키는 testspec.md 기본값.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Any, Mapping, Sequence

import numpy as np

from matobserver.core import errors as E
from matobserver.core.types import CurveData, Issue, ResponseDef, ResponseWindow

DEFAULTS: dict[str, Any] = {
    "alignment.unload_tol_rel": 0.005,
    "alignment.dedup_tol_rel": 1e-9,
    "alignment.min_raw_points": 20,
    "alignment.min_loading_fraction": 0.3,
    "alignment.contact_force_ratio": 0.02,
    "alignment.toe_correction": True,
    "alignment.toe_fit_lo": 0.10,
    "alignment.toe_fit_hi": 0.40,
    "alignment.toe_fit_min_points": 5,
    "alignment.failure_cut": True,
    "alignment.failure_drop_ratio": 0.3,
    "alignment.grid_points": 200,
    "alignment.elastic_min_points": 30,
    "alignment.plastic_min_points": 30,
    "alignment.filter.kind": "none",
    "alignment.filter.presample_points": 2000,
    "alignment.filter.window": 11,
    "alignment.filter.cfc_class": 60,
    "alignment.output_oversample": 4,
    "alignment.elastic_dev_tol": 0.01,  # 1.1 확정
    "alignment.elastic_min_raw_points": 5,
    "objective.shortfall_penalty": 1.0,
    "solver.d3plot_frames": 20,
    # (1.4) testspec.md §5.2·§8
    "alignment.toe_method": "force_window",
    "alignment.max_slope_window_frac": 0.02,
    "alignment.max_slope_band": 0.7,  # (1.6) 1.4–1.5: 0.9
    "alignment.max_slope_slope_tol": 0.03,  # (1.6) τ
    # (1.7) testspec.md §5.2 직선성 검사·탐색 영역 축소, §5.4 잡음 백색성 비, §5.3 출력 간격
    "alignment.max_slope_knee_tol": 0.25,
    "alignment.max_slope_search_shrink": 0.5,
    "alignment.max_slope_search_max_iter": 8,
    "alignment.noise_block_points": 8,
    "alignment.noise_min_blocks": 32,
    "alignment.noise_ratio_max": 1.5,
    "alignment.output_rule": "region",
    "alignment.output_elastic_min_steps": 20,  # (12-03 메인 결정) 1.7 초안 12
    "alignment.output_max_steps": None,
    "objective.scalar_floor": 1e-12,
    "objective.scalar_baseline_floor_rel": 0.01,
    "objective.failed_run_J": 10.0,
}


def cget(cfg: Any, key: str) -> Any:
    """설정 값 읽기 (Config.get 또는 매핑; 없으면 DEFAULTS)."""
    if cfg is None:
        return DEFAULTS[key]
    try:
        if hasattr(cfg, "get") and not isinstance(cfg, Mapping):
            return cfg.get(key)
        if isinstance(cfg, Mapping):
            if key in cfg:
                return cfg[key]
            return DEFAULTS[key]
    except KeyError:
        pass
    return DEFAULTS[key]


class CurveError(ValueError):
    """시험측 곡선 처리 실패 (CURVE_* Issue 목록 포함)."""

    def __init__(self, issues: Sequence[Issue]) -> None:
        super().__init__("; ".join(f"{i.code}: {i.message}" for i in issues))
        self.issues = tuple(issues)


def _issue(code: str, msg: str, severity: str = "error", **ctx: Any) -> Issue:
    return Issue(code=code, message=msg, severity=severity, context=ctx)  # type: ignore[arg-type]


# --------------------------------------------------------------------------------------
# 1단계 정규화
# --------------------------------------------------------------------------------------
def compliance_correct(x: np.ndarray, y: np.ndarray, compliance_m_per_n: float | None) -> np.ndarray:
    """δ_spec = δ_crosshead − C·F (testspec.md §7). 엔진 정렬 1단계(c)에서만 호출한다."""
    x = np.asarray(x, dtype=float)
    if compliance_m_per_n is None or compliance_m_per_n == 0:
        return x.copy()
    return x - float(compliance_m_per_n) * np.asarray(y, dtype=float)


def _loading_cut(x: np.ndarray, tol_rel: float) -> int:
    """제하 시작 인덱스(그 앞까지가 단조 하중 구간). 없으면 len(x)."""
    if len(x) == 0:
        return 0
    rng = float(np.max(x) - np.min(x)) or 1.0
    cm = np.maximum.accumulate(x)
    drop = np.nonzero(x[1:] < cm[:-1] - tol_rel * rng)[0]
    return int(drop[0] + 1) if drop.size else len(x)


@dataclass(frozen=True, eq=False)
class Normalized:
    x: np.ndarray
    y: np.ndarray
    x_full_range: float
    loading_fraction: float
    issues: tuple[Issue, ...] = ()


def _stable_sort(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """x 기준 안정 정렬(같은 x는 원 순서 유지). 이미 단조 비감소면 그대로(비트 동일)."""
    if len(x) < 2 or bool(np.all(np.diff(x) >= 0)):
        return x, y
    o = np.argsort(x, kind="stable")
    return x[o], y[o]


def normalize(x: np.ndarray, y: np.ndarray, cfg: Any, *, compliance_m_per_n: float | None = None,
              is_test: bool = True, sim_compliance: float | None = None) -> Normalized:
    """1단계 (b)–(e). (1.6) 순서: (b) → (d) 원 x(크로스헤드 채널 값)에서 제하 판정·누적 최대 필터 → (c) 시험측(is_test)만
    컴플라이언스 보정 δ = δ_ch − C·F(해석측 C 식별이면 x_sim + C·F_sim, testspec.md §7) → x 안정 정렬 → (e) 중복 평균.
    보정 δ에 δₖ < max(δ₀..δₖ₋₁) − unload_tol_rel·(max δ − min δ, (d)를 통과한 점의 보정값 범위)인 점이 있으면 경고
    `COMPLIANCE_NONMONOTONIC`(점은 자르지 않음)."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    n = min(len(x), len(y))
    x, y = x[:n], y[:n]
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    issues: list[Issue] = []
    tol_u = float(cget(cfg, "alignment.unload_tol_rel"))
    if len(x) == 0:
        return Normalized(x, y, 0.0, 0.0, tuple(issues))
    full = float(np.max(x) - np.min(x))
    # (d) 원 x에서 단조 하중 구간
    cut = _loading_cut(x, tol_u)
    xl, yl = x[:cut], y[:cut]
    # 누적 최대를 갱신하는 점만
    if len(xl):
        prev = np.concatenate([[-np.inf], np.maximum.accumulate(xl)[:-1]])
        keep = xl > prev
        xl, yl = xl[keep], yl[keep]
    frac = (float(xl[-1] - xl[0]) / full) if (len(xl) > 1 and full > 0) else 0.0
    # (c) 보정 → 안정 정렬
    C = compliance_m_per_n if is_test else sim_compliance
    if C:
        if is_test:
            xl = compliance_correct(xl, yl, C)
            if len(xl) and _loading_cut(xl, tol_u) < len(xl):
                issues.append(_issue(E.COMPLIANCE_NONMONOTONIC, "컴플라이언스 보정 후 하중 구간 변위가 단조가 아님(C 과대 의심) "
                                                                "— 점은 자르지 않고 x 정렬", "warning"))
        else:
            xl = xl + float(C) * yl
        xl, yl = _stable_sort(xl, yl)
    # (e) 중복 x 평균
    tol_d = float(cget(cfg, "alignment.dedup_tol_rel")) * (full or 1.0)
    if len(xl) > 1:
        xs, ys = [xl[0]], [[yl[0]]]
        for xi, yi in zip(xl[1:], yl[1:]):
            if abs(xi - xs[-1]) <= tol_d:
                ys[-1].append(yi)
            else:
                xs.append(xi)
                ys.append([yi])
        xl = np.asarray(xs, dtype=float)
        yl = np.asarray([float(np.mean(v)) for v in ys])
    return Normalized(xl, yl, full, frac, tuple(issues))


# --------------------------------------------------------------------------------------
# 3단계 원점 정렬
# --------------------------------------------------------------------------------------
@dataclass(frozen=True, eq=False)
class OriginAligned:
    x: np.ndarray  # 원점 이동 후, (0,0) 앞에 추가
    y: np.ndarray
    x0: float
    k0: float | None  # 맞춤 기울기 (토우 보정 없으면 같은 구간 맞춤)
    F_peak: float
    i_peak: int  # 이동 후 배열 인덱스
    fit_points: int
    issues: tuple[Issue, ...] = ()
    x_fit_hi: float | None = None  # (1.4) max_slope 맞춤 구간 끝(원점 이동 후 좌표)
    window_w: float | None = None  # (1.6) max_slope 창 폭 w [m]
    window_capped: bool = False  # (1.6) w_n > 0.25·L_s (시험측만 경고)
    ms_fit: "MaxSlopeFit | None" = None  # (1.7) max_slope 맞춤 전체 결과(탐색 영역·ρ·축소 횟수)


def _fit_line(x: np.ndarray, y: np.ndarray, F_peak: float, i_peak: int, lo: float, hi: float) -> tuple[float, float, int]:
    idx = np.arange(len(y))
    m = (y >= lo * F_peak) & (y <= hi * F_peak) & (idx <= i_peak)
    npts = int(np.sum(m))
    if npts < 2:
        return math.nan, math.nan, npts
    k, b = np.polyfit(x[m], y[m], 1)
    return float(k), float(b), npts


@dataclass(frozen=True)
class MaxSlopeFit:
    """testspec.md §5.2 `max_slope` ①–④ 결과. 실패면 k = nan."""

    k: float
    b: float
    npts: int  # 맞춤 원본 점 수
    x_fit_lo: float | None = None
    x_fit_hi: float | None = None
    w: float | None = None  # (1.6) 쓴 창 폭 [m]
    w_n: float | None = None  # (1.6) 잡음 연동 폭 (해석측·주어진 w면 None)
    capped: bool = False  # (1.6) w_n > 0.25·L_s → w = 0.25·L_s
    # (1.7) §5.2 직선성 검사·탐색 영역 축소
    x_search_hi: float | None = None  # 최종 탐색 영역 끝 x_end(입력 좌표 = 원점 이동 전). 축소 없으면 x_half(해석측 한정이면 한정 끝)
    search_ratio: float | None = None  # 최종 L_s / 처음 L_s (1 = 축소 없음)
    search_reductions: int = 0  # 축소 횟수
    rho: float | None = None  # 최종 맞춤의 직선성 지표 ρ = k_b/k_a (검사 끔·해석측·점 부족이면 None)
    nonlinear: bool = False  # 미해소(ALIGN_TOE_FIT_NONLINEAR) — 마지막 성공 맞춤을 돌려준다


def noise_sigma(y: np.ndarray) -> float:
    """MAD 잡음 추정 σ̂ = 1.4826·median(|Δy − median(Δy)|)/√2 (testspec.md §8.4 「잡음 기준」, §5.2 창 폭, §5.4 σ̂_d)."""
    dy = np.diff(np.asarray(y, dtype=float))
    if dy.size < 1:
        return 0.0
    return 1.4826 * float(np.median(np.abs(dy - np.median(dy)))) / math.sqrt(2.0)


def noise_sigma_block(y: np.ndarray, m: int) -> float:
    """(1.7) testspec.md §5.4 블록 평균 추정 σ̂_b = √m·1.4826·median(|ΔȲ − median(ΔȲ)|)/√2. Ȳ = 앞에서부터 연속 m점씩 묶은
    블록 평균(남는 끝 점은 버림). 블록 < 2개면 0."""
    y = np.asarray(y, dtype=float)
    m = int(m)
    nb = len(y) // m if m >= 1 else 0
    if nb < 2:
        return 0.0
    yb = y[: nb * m].reshape(nb, m).mean(axis=1)
    d = np.diff(yb)
    return math.sqrt(m) * 1.4826 * float(np.median(np.abs(d - np.median(d)))) / math.sqrt(2.0)


def noise_ratio(y: np.ndarray, cfg: Any) -> float | None:
    """(1.7) testspec.md §5.4 잡음 백색성 비 R = σ̂_d(Y_all)/σ̂_b(Y_all) (Y_all = 1단계 후 하중 구간 전체 원본 점의 하중).
    블록 수 ⌊n/m⌋ < `noise_min_blocks`이거나 σ̂_d = 0 또는 σ̂_b = 0이면 None(보정·경고 없음)."""
    y = np.asarray(y, dtype=float)
    m = int(cget(cfg, "alignment.noise_block_points"))
    if m < 1 or len(y) // m < int(cget(cfg, "alignment.noise_min_blocks")):
        return None
    sd = noise_sigma(y)
    sb = noise_sigma_block(y, m)
    if not (sd > 0 and sb > 0):
        return None
    return float(sd / sb)


def noise_divisor(R: float | None, cfg: Any) -> float | None:
    """(1.7) §5.4 판정: R > `noise_ratio_max`(비백색, 축약 의심)이면 σ̂ 보정 나눗수 R, 아니면 None(1.6과 같은 σ̂).
    R < 1(평활·무잡음)은 판정하지 않는다(임계 ≥ 1이라 자동)."""
    if R is None or not math.isfinite(R):
        return None
    return float(R) if R > float(cget(cfg, "alignment.noise_ratio_max")) else None


def max_slope_window(x: np.ndarray, y: np.ndarray, ih: int, F_peak: float, cfg: Any, *, F_end: float | None = None,
                     noise_div: float | None = None) -> tuple[float, float, bool]:
    """(1.6) testspec.md §5.2 「창 폭」: w = min(max(frac·L_s, w_n), 0.25·L_s), w_n = (σ̂·√(12·Δx̄)/(τ·k_sec))^(2/3),
    k_sec = 0.5·F_peak/L_s. σ̂·Δx̄는 탐색 영역 [x_s, x_half]의 원본 점(인덱스 0..ih). 반환 (w, w_n, capped).

    (1.7) 탐색 영역 일반화: `ih` = 영역 끝 원본 점 인덱스, `F_end` = 끝 하중(없으면 0.5·F_peak = 1.6), k_sec = F_end/L_s.
    `noise_div`(§5.4 R 보정)가 있으면 σ̂ ← σ̂_d/R."""
    x_s, x_half = float(x[0]), float(x[ih])
    L_s = x_half - x_s
    frac = float(cget(cfg, "alignment.max_slope_window_frac"))
    tau = float(cget(cfg, "alignment.max_slope_slope_tol"))
    sig = noise_sigma(y[: ih + 1]) if ih >= 2 else 0.0
    if noise_div is not None:
        sig = sig / float(noise_div)
    dx_bar = L_s / ih if ih >= 1 else 0.0
    if F_end is None:
        F_end = 0.5 * F_peak
    k_sec = F_end / L_s
    w_n = (sig * math.sqrt(12.0 * dx_bar) / (tau * k_sec)) ** (2.0 / 3.0) if (sig > 0 and tau > 0 and k_sec > 0) else 0.0
    cap = 0.25 * L_s
    w = min(max(frac * L_s, w_n), cap)
    return float(w), float(w_n), bool(w_n > cap)


def _fit_rho(x: np.ndarray, y: np.ndarray, fit: MaxSlopeFit, i_end: int) -> float | None:
    """(1.7) §5.2 직선성 지표 ρ = k_b/k_a: 맞춤 구간 [x_fit_lo, x_fit_hi]의 원본 점(인덱스 ≤ i_end — 맞춤과 같은 점)을 중점
    x_m에서 나눈 앞쪽(x ≤ x_m)·뒤쪽(x > x_m) 최소제곱 기울기의 비. 각 쪽 점 < 3개이거나 k_a ≤ 0이면 None(검사 생략)."""
    if fit.x_fit_lo is None or fit.x_fit_hi is None or not math.isfinite(fit.k):
        return None
    idx = np.arange(len(x)) <= i_end
    xm = 0.5 * (fit.x_fit_lo + fit.x_fit_hi)
    a = (x >= fit.x_fit_lo) & (x <= xm) & idx
    b = (x > xm) & (x <= fit.x_fit_hi) & idx
    if int(np.sum(a)) < 3 or int(np.sum(b)) < 3:
        return None
    ka = float(np.polyfit(x[a], y[a], 1)[0])
    kb = float(np.polyfit(x[b], y[b], 1)[0])
    if not ka > 0:
        return None
    return float(kb / ka)


def _fit_usable(fit: MaxSlopeFit, cfg: Any) -> bool:
    """맞춤 성공(3단계 기준과 같음): 원본 점 ≥ `toe_fit_min_points`, 기울기 유한·양수."""
    return fit.npts >= int(cget(cfg, "alignment.toe_fit_min_points")) and math.isfinite(fit.k) and fit.k > 0


def max_slope_fit(x: np.ndarray, y: np.ndarray, F_peak: float, cfg: Any, *, w_abs: float | None = None,
                  noise_div: float | None = None, x_limit: float | None = None) -> MaxSlopeFit:
    """testspec.md §5.2 `max_slope`: ① 0.5·F_peak 처음 도달점 x_half까지의 하중 구간 [x_s, x_half]를 presample 균일 x로
    재표본(L_s = x_half − x_s) ② 폭 w 이동 창 최소제곱 기울기(창 평균 하중 < contact_force_ratio·F_peak 제외)
    ③ argmax 창을 포함하고 k ≥ band·k_max인 연속 창 ④ (1.6 R4) 그 창들의 중심 합집합 [x_fit_lo, x_fit_hi](x_fit_lo는
    첫 창이 첫 유효 창이면 그 창 시작점) 안의 원본 점으로 y = k₀x + b.

    (1.6) w: `w_abs`가 없으면(시험측·레시피 검사) 그 곡선의 잡음 연동 폭(`max_slope_window`), 있으면(해석측) 그 절대 폭.

    (1.7) 「맞춤 구간 직선성 검사와 탐색 영역 축소」 — `w_abs`가 없을 때(시험측·레시피 검사)만, `max_slope_search_max_iter`
    ≥ 1이면: ρ < 1 − knee_tol이면 x_end ← min(x_fit_hi + w/2, x_s + η·L_s)(새 끝 = x ≤ x_end인 마지막 원본 점,
    F_end = 그 점까지 원본 하중 최대)로 줄여 ①–④·창 폭을 다시 계산한다. 미해소(새 영역 원본 점 < `min_raw_points`,
    새 영역 맞춤 실패, `max_iter`회 뒤에도 ρ < 1 − knee_tol)면 마지막 성공 맞춤 + `nonlinear`. `max_iter = 0`이면 ρ 계산도
    하지 않는다(1.6 비트 동일). `noise_div`: §5.4 σ̂ 보정 나눗수(시험측 R, 레시피 검사는 None).
    `x_limit`(해석측, 시험측 축소 run): 탐색 영역을 원 x ≤ x_limit인 점으로 한정(그 점 < 3개이거나 한정 끝이 x_half
    뒤면 한정 안 함). 직선성 검사는 하지 않는다."""
    nan = MaxSlopeFit(math.nan, math.nan, 0)
    if F_peak <= 0 or len(x) < 3:
        return nan
    reach = np.nonzero(y >= 0.5 * F_peak)[0]
    if reach.size == 0:
        return nan
    ih = int(reach[0])
    i_end, F_end = ih, 0.5 * F_peak
    if w_abs is not None and x_limit is not None:
        i_lim = int(np.searchsorted(x, float(x_limit), side="right")) - 1
        if 2 <= i_lim < ih:
            i_end, F_end = i_lim, float(np.max(y[: i_lim + 1]))
    fit = _max_slope_region(x, y, F_peak, cfg, i_end, F_end, w_abs=w_abs, noise_div=noise_div)
    x_s = float(x[0])
    L0 = float(x[ih]) - x_s
    max_iter = int(cget(cfg, "alignment.max_slope_search_max_iter"))
    if w_abs is not None or max_iter <= 0 or not (L0 > 0):
        if not (L0 > 0) or ih < 1:
            return fit
        return replace(fit, x_search_hi=float(x[i_end]), search_ratio=(float(x[i_end]) - x_s) / L0)
    knee = float(cget(cfg, "alignment.max_slope_knee_tol"))
    eta = float(cget(cfg, "alignment.max_slope_search_shrink"))
    min_raw = int(cget(cfg, "alignment.min_raw_points"))
    rho = _fit_rho(x, y, fit, i_end)
    red = 0
    nonlinear = False
    while rho is not None and rho < 1.0 - knee:
        if red >= max_iter:
            nonlinear = True
            break
        L_s = float(x[i_end]) - x_s
        x_new = min(float(fit.x_fit_hi) + 0.5 * float(fit.w), x_s + eta * L_s)  # type: ignore[arg-type]
        i_new = int(np.searchsorted(x, x_new, side="right")) - 1
        if i_new + 1 < min_raw or i_new >= i_end or i_new < 1:
            nonlinear = True
            break
        F_new = float(np.max(y[: i_new + 1]))
        f2 = _max_slope_region(x, y, F_peak, cfg, i_new, F_new, w_abs=None, noise_div=noise_div)
        if not _fit_usable(f2, cfg):
            nonlinear = True
            break
        fit, i_end = f2, i_new
        rho = _fit_rho(x, y, fit, i_end)
        red += 1
    return replace(fit, x_search_hi=float(x[i_end]), search_ratio=(float(x[i_end]) - x_s) / L0, search_reductions=red,
                   rho=rho, nonlinear=nonlinear)


def _max_slope_region(x: np.ndarray, y: np.ndarray, F_peak: float, cfg: Any, ih: int, F_end: float, *,
                      w_abs: float | None, noise_div: float | None) -> MaxSlopeFit:
    """§5.2 ①–④를 탐색 영역 [x_s, x[ih]](끝 하중 F_end)에서 1회. ih = 0.5·F_peak 도달점·F_end = 0.5·F_peak이면 1.6과 같은
    연산(비트 동일). 창 유효 문턱(contact_force_ratio·F_peak)은 곡선 전체 F_peak."""
    x_start, x_half = float(x[0]), float(x[ih])
    span = x_half - x_start
    if not span > 0 or ih < 1:
        return MaxSlopeFit(math.nan, math.nan, 0)
    n = max(10, int(cget(cfg, "alignment.filter.presample_points")))
    band = float(cget(cfg, "alignment.max_slope_band"))
    ratio = float(cget(cfg, "alignment.contact_force_ratio"))
    if w_abs is None:
        w, w_n, capped = max_slope_window(x, y, ih, F_peak, cfg, F_end=F_end, noise_div=noise_div)
    else:
        w, w_n, capped = float(w_abs), None, False
    u = np.linspace(0.0, span, n)
    yu = np.interp(u + x_start, x[: ih + 1], y[: ih + 1])
    m = max(2, int(round(w / (span / (n - 1)))) + 1)
    if m > n:
        m = n
    c = np.concatenate([[0.0], np.cumsum(u)])
    cy = np.concatenate([[0.0], np.cumsum(yu)])
    cxx = np.concatenate([[0.0], np.cumsum(u * u)])
    cxy = np.concatenate([[0.0], np.cumsum(u * yu)])
    sx, sy = c[m:] - c[:-m], cy[m:] - cy[:-m]
    sxx, sxy = cxx[m:] - cxx[:-m], cxy[m:] - cxy[:-m]
    den = m * sxx - sx * sx
    with np.errstate(divide="ignore", invalid="ignore"):
        k = np.where(den > 0, (m * sxy - sx * sy) / den, np.nan)
    valid = (sy / m >= ratio * F_peak) & np.isfinite(k)
    if not np.any(valid):
        return MaxSlopeFit(math.nan, math.nan, 0, w=w, w_n=w_n, capped=capped)
    kv = np.where(valid, k, -np.inf)
    j = int(np.argmax(kv))
    kmax = float(kv[j])
    if not kmax > 0:
        return MaxSlopeFit(math.nan, math.nan, 0, w=w, w_n=w_n, capped=capped)
    ok = kv >= band * kmax
    lo = j
    while lo - 1 >= 0 and ok[lo - 1]:
        lo -= 1
    hi = j
    while hi + 1 < len(ok) and ok[hi + 1]:
        hi += 1
    # (1.6 R4) ④ 맞춤 구간 = 대역 창들의 「창 중심」 합집합. 꺾임에 걸친 창은 중간 기울기라 창 전체 합집합은 항복을
    # ~0.4w 넘는다. 창 중심 = 창 첫·끝 재표본 점의 중점(u[i] + (m−1)·Δx_r/2). 합집합이 첫 유효 창에서 시작하면 하한은
    # 그 창의 시작점(토우 쪽 끝을 버리지 않음).
    half = 0.5 * float(u[m - 1])
    i_first = int(np.argmax(valid))
    x_lo = x_start + float(u[lo]) + (0.0 if lo == i_first else half)
    x_hi = x_start + float(u[hi]) + half
    sel = (x >= x_lo) & (x <= x_hi) & (np.arange(len(x)) <= ih)
    npts = int(np.sum(sel))
    if npts < 2:
        return MaxSlopeFit(math.nan, math.nan, npts, x_lo, x_hi, w, w_n, capped)
    kk, bb = np.polyfit(x[sel], y[sel], 1)
    return MaxSlopeFit(float(kk), float(bb), npts, x_lo, x_hi, w, w_n, capped)


def _toe_method(cfg: Any, response: Any = None) -> str:
    w = getattr(response, "window", None) if response is not None else None
    tm = getattr(w, "toe_method", None) if w is not None and not isinstance(w, Mapping) else (
        w.get("toe_method") if isinstance(w, Mapping) else None)
    return str(tm or cget(cfg, "alignment.toe_method") or "force_window")


def origin_align(x: np.ndarray, y: np.ndarray, cfg: Any, *, quasi_static: bool = True, strict: bool = True,
                 toe_method: str = "force_window", w_abs: float | None = None, noise_div: float | None = None,
                 x_limit: float | None = None) -> OriginAligned:
    """3단계. strict=False(해석측)면 맞춤 실패 시 접촉점 기준으로 대체하고 오류를 내지 않는다.
    (1.6) `w_abs`: `max_slope` 해석측 창 폭(시험측 w).
    (1.7) `max_slope`만: `noise_div` = §5.4 σ̂ 보정 나눗수(시험측), `x_limit` = 해석측 탐색 한정(시험측 축소 run, §5.2)."""
    if toe_method == "max_slope":
        return _origin_align_max_slope(x, y, cfg, quasi_static=quasi_static, strict=strict, w_abs=w_abs,
                                       noise_div=noise_div, x_limit=x_limit)
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    issues: list[Issue] = []
    if len(x) == 0:
        if strict:
            issues.append(_issue(E.CURVE_NO_CONTACT, "곡선이 비어 있음"))
        return OriginAligned(x, y, 0.0, None, 0.0, 0, 0, tuple(issues))
    p = int(np.argmax(y))
    Fp = float(y[p])
    ratio = float(cget(cfg, "alignment.contact_force_ratio"))
    above = np.nonzero(y >= ratio * Fp)[0] if Fp > 0 else np.array([], dtype=int)
    if Fp <= 0 or above.size == 0:
        if strict:
            issues.append(_issue(E.CURVE_NO_CONTACT, "접촉 시작 판정 실패(하중이 0 이하)"))
        return OriginAligned(x, y, 0.0, None, max(Fp, 0.0), p, 0, tuple(issues))
    ic = int(above[0])
    lo = float(cget(cfg, "alignment.toe_fit_lo"))
    hi = float(cget(cfg, "alignment.toe_fit_hi"))
    k, b, npts = _fit_line(x, y, Fp, p, lo, hi)
    min_pts = int(cget(cfg, "alignment.toe_fit_min_points"))
    fit_ok = npts >= min_pts and math.isfinite(k) and k > 0
    if not fit_ok and strict:
        issues.append(_issue(E.CURVE_NO_ELASTIC_REGION, f"토우 맞춤 점 {npts} < {min_pts} 또는 기울기 비정상"))
    if quasi_static and bool(cget(cfg, "alignment.toe_correction")) and fit_ok:
        x0 = -b / k
    else:
        x0 = float(x[ic])
    xs = x - x0
    keep = xs > 0
    xs, ys = xs[keep], y[keep]
    xs = np.concatenate([[0.0], xs])
    ys = np.concatenate([[0.0], ys])
    ip = int(np.argmax(ys))
    return OriginAligned(xs, ys, float(x0), (k if fit_ok else None), Fp, ip, npts, tuple(issues))


def _origin_align_max_slope(x: np.ndarray, y: np.ndarray, cfg: Any, *, quasi_static: bool, strict: bool,
                            w_abs: float | None = None, noise_div: float | None = None,
                            x_limit: float | None = None) -> OriginAligned:
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    issues: list[Issue] = []
    if len(x) == 0:
        if strict:
            issues.append(_issue(E.CURVE_NO_CONTACT, "곡선이 비어 있음"))
        return OriginAligned(x, y, 0.0, None, 0.0, 0, 0, tuple(issues))
    p = int(np.argmax(y))
    Fp = float(y[p])
    ratio = float(cget(cfg, "alignment.contact_force_ratio"))
    above = np.nonzero(y >= ratio * Fp)[0] if Fp > 0 else np.array([], dtype=int)
    if Fp <= 0 or above.size == 0:
        if strict:
            issues.append(_issue(E.CURVE_NO_CONTACT, "접촉 시작 판정 실패(하중이 0 이하)"))
        return OriginAligned(x, y, 0.0, None, max(Fp, 0.0), p, 0, tuple(issues))
    ic = int(above[0])
    fit = max_slope_fit(x, y, Fp, cfg, w_abs=w_abs, noise_div=noise_div, x_limit=x_limit)
    k, b, npts, x_hi = fit.k, fit.b, fit.npts, fit.x_fit_hi
    min_pts = int(cget(cfg, "alignment.toe_fit_min_points"))
    fit_ok = npts >= min_pts and math.isfinite(k) and k > 0
    if not fit_ok and strict:
        issues.append(_issue(E.CURVE_NO_ELASTIC_REGION, f"max_slope 맞춤 원본 점 {npts} < {min_pts} 또는 기울기 비정상"))
    if quasi_static and bool(cget(cfg, "alignment.toe_correction")) and fit_ok:
        x0 = -b / k
    else:
        x0 = float(x[ic])
    xs = x - x0
    keep = xs > 0
    xs, ys = xs[keep], y[keep]
    xs = np.concatenate([[0.0], xs])
    ys = np.concatenate([[0.0], ys])
    ip = int(np.argmax(ys))
    return OriginAligned(xs, ys, float(x0), (k if fit_ok else None), Fp, ip, npts, tuple(issues),
                         x_fit_hi=(float(x_hi - x0) if (x_hi is not None and fit_ok) else None),
                         window_w=fit.w, window_capped=fit.capped, ms_fit=fit)


# --------------------------------------------------------------------------------------
# 6단계 필터
# --------------------------------------------------------------------------------------
def _cfc(t: np.ndarray, y: np.ndarray, cfc_class: float) -> np.ndarray:
    """SAE J211 CFC 2극 버터워스, 정방향+역방향(위상 0). 균일 시간 간격 가정."""
    if len(t) < 4:
        return y.copy()
    T = float(np.mean(np.diff(t)))
    wd = 2 * math.pi * cfc_class * 2.0775
    wa = math.sin(wd * T / 2) / math.cos(wd * T / 2)
    a0 = wa**2 / (1 + math.sqrt(2) * wa + wa**2)
    a1, a2 = 2 * a0, a0
    b1 = -2 * (wa**2 - 1) / (1 + math.sqrt(2) * wa + wa**2)
    b2 = (-1 + math.sqrt(2) * wa - wa**2) / (1 + math.sqrt(2) * wa + wa**2)

    def run(v: np.ndarray) -> np.ndarray:
        o = np.zeros_like(v)
        o[:2] = v[:2]
        for i in range(2, len(v)):
            o[i] = a0 * v[i] + a1 * v[i - 1] + a2 * v[i - 2] + b1 * o[i - 1] + b2 * o[i - 2]
        return o

    return run(run(y)[::-1])[::-1]


def apply_filter(x: np.ndarray, y: np.ndarray, cfg: Any) -> tuple[np.ndarray, np.ndarray]:
    kind = str(cget(cfg, "alignment.filter.kind"))
    if kind == "none" or len(x) < 3:
        return x, y
    n = int(cget(cfg, "alignment.filter.presample_points"))
    xu = np.linspace(float(x[0]), float(x[-1]), n)
    yu = np.interp(xu, x, y)
    if kind == "moving_average":
        w = max(1, int(cget(cfg, "alignment.filter.window")))
        if w > 1:
            pad = w // 2
            yp = np.concatenate([np.full(pad, yu[0]), yu, np.full(pad, yu[-1])])
            yu = np.convolve(yp, np.ones(w) / w, mode="valid")[: len(xu)]
        return xu, yu
    if kind == "cfc":
        return xu, _cfc(xu, yu, float(cget(cfg, "alignment.filter.cfc_class")))
    raise ValueError(f"unknown alignment.filter.kind {kind!r}")


# --------------------------------------------------------------------------------------
# 시험측 1–6단계
# --------------------------------------------------------------------------------------
@dataclass(frozen=True, eq=False)
class AlignedTest:
    response_key: str
    axis: str | None
    x: np.ndarray  # 3단계 후 시험 곡선
    y: np.ndarray
    x0: float
    k0: float | None
    F_peak: float
    X_l: float
    X_u: float
    x_fail: float
    x_e: float
    grid: np.ndarray
    region: np.ndarray  # "elastic" | "plastic"
    f_exp: np.ndarray
    n_elastic: int
    n_plastic: int
    elastic_raw_points: int
    issues: tuple[Issue, ...] = ()
    warnings: tuple[Issue, ...] = ()
    toe_method: str = "force_window"  # (1.4) §5.2 — 해석측에도 같은 방법
    x_toe_fit_hi: float | None = None  # (1.4) max_slope 맞춤 구간 끝 (result.md window.x_toe_fit_hi)
    x_final: float | None = None  # (1.4) 1단계 결과 마지막 점 x (보정·정렬·원점 이동 후, 절단 전) — §8 final_x
    cut_by: str | None = None  # (1.4) X_u를 정한 규칙: data_end | failure | user_window | max_nominal_strain
    x_toe_window_m: float | None = None  # (1.6) max_slope 시험측 창 폭 w [m] (해석측이 그대로 씀, result.md window.x_toe_window_m)
    # (1.7) §5.2 직선성 검사·탐색 영역 축소 (max_slope만, 아니면 None) — result.md window.x_toe_search_hi·toe_search_reductions
    x_toe_search_hi: float | None = None  # x_srch = 최종 탐색 끝 x_end − x₀ (축소 없으면 x_half − x₀, 원점 이동 후 좌표)
    toe_search_reductions: int | None = None  # 탐색 영역 축소 횟수 (0 = 1.6과 같은 맞춤)
    toe_search_ratio: float | None = None  # 최종 L_s / 처음 L_s (경고 ALIGN_TOE_SEARCH_REDUCED context search_ratio)
    toe_fit_rho: float | None = None  # 최종 맞춤 직선성 지표 ρ (검사 끔·점 부족이면 None)
    toe_fit_nonlinear: bool = False  # 미해소(ALIGN_TOE_FIT_NONLINEAR)
    # (1.7) §5.4 잡음 백색성 비 — result.md window.noise_ratio
    noise_ratio: float | None = None  # R = σ̂_d/σ̂_b (곡선 전체, 계산 못 하면 None)
    noise_corrected: bool = False  # R > noise_ratio_max → §5.2 σ̂·§8.4 σ̂_r을 R로 나눔(CURVE_NOISE_NOT_WHITE)

    @property
    def grid_dx_min(self) -> float:
        if len(self.grid) < 2:
            return float("inf")
        d = np.diff(self.grid)
        d = d[d > 0]
        return float(np.min(d)) if d.size else float("inf")

    @property
    def sim_search_limit(self) -> float | None:
        """(1.7) §5.2 「해석측」: 시험측이 축소된 run(축소 ≥ 1)의 해석측 탐색 한정 끝(해석 원 x 좌표) = x_srch + max(x₀,exp, 0).
        축소가 없으면 None(한정 없음)."""
        if not self.toe_search_reductions or self.x_toe_search_hi is None:
            return None
        return float(self.x_toe_search_hi) + max(float(self.x0), 0.0)

    @property
    def ok(self) -> bool:
        return not self.issues and len(self.grid) > 0


def _window_vals(w: ResponseWindow | Mapping[str, Any] | None) -> tuple[float | None, float | None, str, Any]:
    if w is None:
        return None, None, "auto", None
    if isinstance(w, Mapping):
        return w.get("x_min"), w.get("x_max"), w.get("split", "auto"), w.get("region_weights")
    return w.x_min, w.x_max, w.split, w.region_weights


def prepare_test(x: np.ndarray, y: np.ndarray, response: ResponseDef | None, cfg: Any, *,
                 compliance_m_per_n: float | None = None, user_window: Mapping[str, Any] | None = None,
                 has_plastic: bool = True, quasi_static: bool = True, x_cap: float | None = None) -> AlignedTest:
    """시험측 1–6단계. 오류 Issue가 있으면 `ok=False`(격자 비어 있을 수 있음).

    (1.4) `x_cap`: 4단계 추가 상한(압축 공칭 변형률 상한 max_nominal_strain·L_b, testspec.md §13.8). 잘리면 경고
    `COMPRESSION_STRAIN_LIMITED`."""
    tm = _toe_method(cfg, response)
    issues: list[Issue] = []
    warns: list[Issue] = []
    norm = normalize(x, y, cfg, compliance_m_per_n=compliance_m_per_n, is_test=True)
    warns.extend(norm.issues)
    # (1.7) §5.4 잡음 백색성 비 R (곡선 전체 = 1단계 후 하중 구간 원본 점), R > noise_ratio_max면 σ̂ 보정
    R = noise_ratio(norm.y, cfg)
    ndiv = noise_divisor(R, cfg)
    if ndiv is not None:
        warns.append(_issue(E.CURVE_NOISE_NOT_WHITE, f"잡음 백색성 비 R = {R:.3g} > {cget(cfg, 'alignment.noise_ratio_max')}"
                                                     " (축약·재표본 곡선 의심 — 원본 제출 권고, σ̂를 R로 보정)",
                            "warning", noise_ratio=float(R)))  # type: ignore[arg-type]
    nz = {"noise_ratio": R, "noise_corrected": ndiv is not None}
    min_raw = int(cget(cfg, "alignment.min_raw_points"))
    if len(norm.x) < min_raw:
        issues.append(_issue(E.CURVE_TOO_FEW_POINTS, f"정규화 후 점 {len(norm.x)} < {min_raw}"))
    if norm.loading_fraction < float(cget(cfg, "alignment.min_loading_fraction")):
        issues.append(_issue(E.CURVE_NOT_MONOTONIC,
                             f"단조 하중 구간 비율 {norm.loading_fraction:.3g} < {cget(cfg, 'alignment.min_loading_fraction')}"))
    oa = origin_align(norm.x, norm.y, cfg, quasi_static=quasi_static, strict=True, toe_method=tm, noise_div=ndiv)
    issues.extend(oa.issues)
    w_toe = oa.window_w if tm == "max_slope" else None
    srch: dict[str, Any] = {}
    if tm == "max_slope" and oa.ms_fit is not None:
        f = oa.ms_fit
        # (1.7) §5.2 직선성 검사·축소 경고 (시험측). 상한 경고는 최종 영역 기준(oa.window_capped = 최종 맞춤)
        if f.search_reductions >= 1:
            warns.append(_issue(E.ALIGN_TOE_SEARCH_REDUCED,
                                f"max_slope 맞춤 구간에 꺾임(ρ < 1 − knee_tol) — 탐색 영역을 {f.search_reductions}회 줄여 다시 맞춤 "
                                f"(L_s 비 {f.search_ratio:.3g}; 탄성 구간이 짧은 재료·대변형 곡선, E는 판정 기준 밖)", "warning",
                                reductions=int(f.search_reductions), search_ratio=float(f.search_ratio)))  # type: ignore[arg-type]
        if f.nonlinear:
            warns.append(_issue(E.ALIGN_TOE_FIT_NONLINEAR,
                                f"max_slope 탐색 영역을 줄여도 맞춤 구간이 직선이 아님(ρ = {f.rho:.3g}) — 마지막 성공 맞춤 사용, "
                                "k₀·x₀·탄성 구간 경계 신뢰 불가", "warning",
                                rho=(float(f.rho) if f.rho is not None else None)))  # type: ignore[arg-type]
        fit_ok = oa.k0 is not None
        srch = {"x_toe_search_hi": (float(f.x_search_hi - oa.x0) if (fit_ok and f.x_search_hi is not None) else None),
                "toe_search_reductions": int(f.search_reductions), "toe_search_ratio": f.search_ratio,
                "toe_fit_rho": f.rho, "toe_fit_nonlinear": bool(f.nonlinear)}
    if tm == "max_slope" and oa.window_capped:
        warns.append(_issue(E.ALIGN_TOE_WINDOW_CAPPED, f"max_slope 잡음 연동 창 폭이 탐색 폭의 1/4을 넘어 w = {w_toe:.4g} m로 자름 "
                                                       "(k₀·원점 신뢰도 낮음)", "warning"))
    rkey = response.response_key if response is not None else "curve"
    axis = response.axis if response is not None else None
    empty = np.array([])
    if issues:
        return AlignedTest(rkey, axis, oa.x, oa.y, oa.x0, oa.k0, oa.F_peak, 0.0, 0.0, 0.0, 0.0, empty,
                           np.array([], dtype=object), empty, 0, 0, 0, tuple(issues), tuple(warns), toe_method=tm,
                           x_toe_window_m=w_toe, **srch, **nz)
    xs, ys = oa.x, oa.y
    Fp = float(ys[oa.i_peak])
    # 4단계 비교 구간
    x_fail = float(xs[-1])
    if bool(cget(cfg, "alignment.failure_cut")):
        thr = (1.0 - float(cget(cfg, "alignment.failure_drop_ratio"))) * Fp
        after = np.nonzero(ys[oa.i_peak + 1:] < thr)[0]
        if after.size:
            q = oa.i_peak + 1 + int(after[0])
            x_fail = float(xs[q - 1])
    wxmin, wxmax, split, _rw = _window_vals(response.window if response is not None else None)
    uw = user_window or {}
    lows = [0.0] + [float(v) for v in (uw.get("x_min"), wxmin) if v is not None]
    highs = [float(xs[-1]), x_fail] + [float(v) for v in (uw.get("x_max"), wxmax) if v is not None]
    if x_cap is not None:
        highs.append(float(x_cap))
    X_l, X_u = max(lows), min(highs)
    cut_by = "data_end"
    if x_cap is not None and float(x_cap) < min(highs[:-1]):
        cut_by = "max_nominal_strain"
        warns.append(_issue(E.COMPRESSION_STRAIN_LIMITED, f"비교 구간을 공칭 변형률 상한 x = {float(x_cap):.4g} m로 자름",
                            "warning"))
    elif X_u < float(xs[-1]):
        cut_by = "failure" if X_u == x_fail else "user_window"
    extra = {"toe_method": tm, "x_toe_fit_hi": oa.x_fit_hi, "x_final": float(xs[-1]), "cut_by": cut_by,
             "x_toe_window_m": w_toe, **srch, **nz}
    if not X_u > X_l:
        issues.append(_issue(E.CURVE_NOT_MONOTONIC, f"비교 구간이 비어 있음 [{X_l}, {X_u}]"))
        return AlignedTest(rkey, axis, xs, ys, oa.x0, oa.k0, Fp, X_l, X_u, x_fail, X_u, empty,
                           np.array([], dtype=object), empty, 0, 0, 0, tuple(issues), tuple(warns), **extra)
    # 5.1 구간 분할
    k0 = oa.k0
    if split == "none" or not has_plastic or k0 is None:
        x_e = X_u
    else:
        hi = float(cget(cfg, "alignment.toe_fit_hi"))
        dev = float(cget(cfg, "alignment.elastic_dev_tol"))
        reach = np.nonzero(ys >= hi * Fp)[0]
        x_hi = float(xs[reach[0]]) if reach.size else float(xs[-1])
        if tm == "max_slope" and oa.x_fit_hi is not None:  # §5.1(1.6 R4): 하한 = 맞춤 구간 끝 + 창 폭 w
            x_hi = float(oa.x_fit_hi) + float(oa.window_w or 0.0)
        cand = np.nonzero((xs > x_hi) & (ys < (1.0 - dev) * k0 * xs))[0]
        x_e = float(xs[cand[0]]) if cand.size else X_u
    x_e = min(max(x_e, X_l), X_u)
    n_el_raw = int(np.sum((xs >= X_l) & (xs <= x_e)))
    if n_el_raw < int(cget(cfg, "alignment.elastic_min_raw_points")):
        issues.append(_issue(E.CURVE_NO_ELASTIC_REGION, f"탄성 구간 원본 점 {n_el_raw} < "
                                                         f"{cget(cfg, 'alignment.elastic_min_raw_points')}"))
    # 5단계 격자
    N = int(cget(cfg, "alignment.grid_points"))
    n1 = max(int(cget(cfg, "alignment.elastic_min_points")), int(round(N * (x_e - X_l) / (X_u - X_l))))
    plastic_empty = x_e >= X_u
    n2 = 0 if plastic_empty else max(N - n1, int(cget(cfg, "alignment.plastic_min_points")))
    g1 = np.linspace(X_l, x_e, n1)
    g2 = np.linspace(x_e, X_u, n2 + 1)[1:] if n2 > 0 else np.array([])
    grid = np.concatenate([g1, g2])
    region = np.array(["elastic"] * len(g1) + ["plastic"] * len(g2), dtype=object)
    # 6단계 필터 + 보간 (시험 곡선은 격자 전체를 덮는다: X_u ≤ x_exp_max)
    fx, fy = apply_filter(xs, ys, cfg)
    f_exp = np.interp(grid, fx, fy)
    return AlignedTest(rkey, axis, xs, ys, oa.x0, k0, Fp, X_l, X_u, x_fail, x_e, grid, region, f_exp,
                       len(g1), len(g2), n_el_raw, tuple(issues), tuple(warns), **extra)


# --------------------------------------------------------------------------------------
# 해석측 + 8단계
# --------------------------------------------------------------------------------------
@dataclass(frozen=True, eq=False)
class AlignedPair:
    x: np.ndarray  # 격자
    f_exp: np.ndarray
    f_sim: np.ndarray  # 해석 범위 밖 격자점은 NaN (비교 제외)
    region: np.ndarray  # "elastic" | "plastic" | (1.6 R4, elastic 단계만) "excluded"
    shortfall: float
    in_range: np.ndarray = field(default_factory=lambda: np.array([], dtype=bool))
    X_l: float = 0.0
    X_u: float = 0.0
    x_e: float = 0.0
    x_sim_max: float = 0.0
    k0_exp: float | None = None
    k0_sim: float | None = None
    sim_x: np.ndarray = field(default_factory=lambda: np.array([]))  # 정렬된 해석 곡선 원본(3단계 후)
    sim_y: np.ndarray = field(default_factory=lambda: np.array([]))
    x0_sim: float = 0.0  # (1.4) 해석측 원점 이동량(스칼라 final_x 보간용: 원 해석 x = 정렬 x + x0_sim)


def elastic_stage_region(test: AlignedTest, cfg: Any) -> np.ndarray:
    """(1.6 R4, testspec.md §5.2·§8) `elastic` 단계(탄성 전용 카드) 비교 격자 라벨. `toe_method = max_slope`이면 Ω1 격자 중
    x ≤ x_fit_hi − x₀(= `x_toe_fit_hi`, 원점 이동 후 좌표)인 점만 "elastic"으로 남기고 나머지 Ω1 점은 "excluded"(어느 구간
    오차·잔차에도 들지 않음). 남는 점 < `elastic_min_raw_points`이거나 x_fit_hi가 없으면 Ω1 전체(시험 라벨 그대로).
    `plastic`·`joint`·`friction_check` 단계는 쓰지 않는다. 시험측만으로 정해지므로 단계 안에서 잔차 길이가 고정된다."""
    reg = test.region
    if test.toe_method != "max_slope" or test.x_toe_fit_hi is None or len(reg) == 0:
        return reg
    el = reg == "elastic"
    keep = el & (test.grid <= float(test.x_toe_fit_hi))
    if int(np.sum(keep)) < int(cget(cfg, "alignment.elastic_min_raw_points")):
        return reg
    out = np.array(reg, dtype=object).copy()
    out[el & ~keep] = "excluded"
    return out


def align_sim(test: AlignedTest, sim: CurveData | None, cfg: Any, *, quasi_static: bool = True,
              sim_compliance: float | None = None, elastic_only: bool = False) -> AlignedPair:
    """해석측 1·3·6단계 + 8단계. (1.4) `sim_compliance`(C 식별 옵션): 1단계 c 위치에서 x_sim ← x_sim + C·F_sim.

    (1.6 계약 §5.2) `elastic_only`(탄성 단계 = 탄성 전용 카드, Ω1만 비교)이고 `toe_method = max_slope`이면 해석측 토우 탐색은
    시험 Ω1 상한(x_e + max(x₀,0)) 안의 해석 점으로만 한다 — 탄성 전용 카드로 소성 구간까지 민 곡선은 기하 강화로 기울기가
    계속 커져 「가장 가파른 직선 구간」이 탄성 구간 밖에서 잡히기 때문. 원점 이동량은 전체 해석 곡선에 같게 적용한다.
    (1.6 R4) `elastic_only`면 비교 라벨은 `elastic_stage_region`(Ω1 중 x ≤ x_toe_fit_hi만).
    (1.7 §5.2 「해석측」) 시험측이 축소된 run(`test.sim_search_limit`)이면 해석측 탐색 영역을 원 x ≤ x_srch + max(x₀,exp, 0)
    인 점으로 한정한다(직선성 검사·축소·경고 없음, 시험측 w 그대로)."""
    grid = test.grid
    nanv = np.full(len(grid), np.nan)
    region = elastic_stage_region(test, cfg) if elastic_only else test.region
    if sim is None or len(np.asarray(sim.x)) < 2:
        return AlignedPair(grid, test.f_exp, nanv, region, 1.0, np.zeros(len(grid), dtype=bool),
                           test.X_l, test.X_u, test.x_e, 0.0, test.k0, None)
    # (1.6) 해석측 C 식별: 1단계 (d) 다음에 x_sim + C·F_sim, 안정 정렬 (normalize)
    norm = normalize(sim.x, sim.y, cfg, is_test=False, sim_compliance=sim_compliance)
    w_abs = test.x_toe_window_m if test.toe_method == "max_slope" else None  # (1.6) 시험측 절대 창 폭
    # (1.7 §5.2 「해석측」) 시험측이 축소된 run이면 해석 탐색 영역을 원 x ≤ x_srch + max(x₀,exp, 0)로 한정(직선성 검사 없음).
    # elastic 단계 한정(x_e 기준)과 함께면 잘린 곡선 위에서 다시 한정하므로 더 좁은 쪽이 된다.
    x_lim = test.sim_search_limit if test.toe_method == "max_slope" else None
    if elastic_only and test.toe_method == "max_slope" and len(norm.x) > 2:
        xlim = float(test.x_e) + max(float(test.x0), 0.0)
        m = norm.x <= xlim
        if int(np.sum(m)) >= 3:
            oa_s = origin_align(norm.x[m], norm.y[m], cfg, quasi_static=quasi_static, strict=False, toe_method="max_slope",
                                w_abs=w_abs, x_limit=x_lim)
            xs = norm.x - oa_s.x0
            keep = xs > 0
            xs = np.concatenate([[0.0], xs[keep]])
            ys = np.concatenate([[0.0], norm.y[keep]])
            oa = OriginAligned(xs, ys, oa_s.x0, oa_s.k0, float(np.max(ys)), int(np.argmax(ys)), oa_s.fit_points,
                               x_fit_hi=oa_s.x_fit_hi)
        else:
            oa = origin_align(norm.x, norm.y, cfg, quasi_static=quasi_static, strict=False, toe_method=test.toe_method,
                              w_abs=w_abs, x_limit=x_lim)
    else:
        oa = origin_align(norm.x, norm.y, cfg, quasi_static=quasi_static, strict=False, toe_method=test.toe_method,
                          w_abs=w_abs, x_limit=x_lim)
    if len(oa.x) < 2:
        return AlignedPair(grid, test.f_exp, nanv, region, 1.0, np.zeros(len(grid), dtype=bool),
                           test.X_l, test.X_u, test.x_e, 0.0, test.k0, None)
    fx, fy = apply_filter(oa.x, oa.y, cfg)
    x_sim_max = float(oa.x[-1])
    inr = (grid >= float(fx[0])) & (grid <= float(fx[-1]))
    f_sim = np.where(inr, np.interp(grid, fx, fy), np.nan)
    span = test.X_u - test.X_l
    s = max(0.0, (test.X_u - x_sim_max) / span) if span > 0 else 0.0
    return AlignedPair(grid, test.f_exp, f_sim, region, float(min(s, 1.0)), inr, test.X_l, test.X_u, test.x_e,
                       x_sim_max, test.k0, oa.k0, oa.x, oa.y, x0_sim=float(oa.x0))


def align_pair(exp: CurveData, sim: CurveData, response: ResponseDef, cfg: Any, *,
               compliance_m_per_n: float | None = None, user_window: Mapping[str, Any] | None = None,
               has_plastic: bool = True) -> AlignedPair:
    """module-boundaries.md §4.6 공개 함수: 시험 곡선 exp와 해석 곡선 sim을 8단계 규칙으로 정렬한다.

    컴플라이언스는 시험측 1단계(c)에서만 1회 적용한다. 시험 곡선 처리 실패면 `CurveError`.
    """
    test = prepare_test(exp.x, exp.y, response, cfg, compliance_m_per_n=compliance_m_per_n,
                        user_window=user_window, has_plastic=has_plastic)
    if not test.ok:
        raise CurveError(test.issues)
    return align_sim(test, sim, cfg)


def toe_fit_mask(test: AlignedTest, cfg: Any) -> np.ndarray | None:
    """(1.8) 3단계 토우 맞춤 점 접근자(testspec.md §8.9.6 `max_slope_band`의 `force_window` 점, module-boundaries.md O-52 (a)).

    `force_window`: 3단계 `_fit_line`과 같은 규칙 — y ∈ [`toe_fit_lo`, `toe_fit_hi`]·F_peak 이고 하중 최대점 이전(인덱스 ≤
    argmax y)인 점을 `test.x`·`test.y`(3단계 후, 원점 이동 뒤 x > 0 점과 앞의 (0, 0)) 위의 bool 마스크로 돌려준다. 원점 이동으로
    x ≤ 0이 되어 3단계 뒤 배열에서 빠진 맞춤 점은 없다(맞춤 점은 F ≥ toe_fit_lo·F_peak > 0). 정렬 규칙은 바꾸지 않는다(읽기만).
    `max_slope`·그 밖은 None(맞춤 구간 끝 `x_toe_fit_hi`가 이미 필드로 있다)."""
    if test.toe_method != "force_window":
        return None
    y = np.asarray(test.y, dtype=float)
    if len(y) == 0:
        return np.zeros(0, dtype=bool)
    Fp = float(test.F_peak)
    lo = float(cget(cfg, "alignment.toe_fit_lo"))
    hi = float(cget(cfg, "alignment.toe_fit_hi"))
    idx = np.arange(len(y))
    return (y >= lo * Fp) & (y <= hi * Fp) & (idx <= int(np.argmax(y)))


# --------------------------------------------------------------------------------------
# 7단계 출력 간격
# --------------------------------------------------------------------------------------
def elastic_min_steps(cfg: Any) -> int:
    """(1.7) testspec.md §5.3 탄성 구간 출력 스텝 수 n_e **적용값** = max(`output_elastic_min_steps`, 4·`toe_fit_min_points`)
    (해석측 토우 맞춤이 원본 점 `toe_fit_min_points`개 이상을 요구하고, `elastic` 단계 해석측 `max_slope` 탐색은 x ≤ x_e로
    한정돼 x_half ≈ x_e/2·창 중심 맞춤 구간이 Ω1의 절반 남짓이므로 4배 — 12-03 메인 결정, 1.7 초안은 2·toe_fit_min_points + 2.
    설정값이 작으면 올려 쓰고 오류 없음)."""
    return max(int(cget(cfg, "alignment.output_elastic_min_steps")), 4 * int(cget(cfg, "alignment.toe_fit_min_points")))


def output_dx(test: AlignedTest, cfg: Any) -> float:
    """(1.7) testspec.md §5 7단계·§5.3: run·응답 하나의 출력 기준 간격 Δx_ref(기준축 단위). 출력 간격 Δx_out = Δx_ref/k
    (k = `output_oversample`)이고, 케이스 값 min over run·응답을 `output_intervals(dx_min=…)`에 넘기면 dt_out = Δx_ref/(v·k)
    (시간 기준축은 Δx_ref/k)가 된다 — 1.6 `grid_dx_min`과 같은 자리.

    `alignment.output_rule`:
      * `grid_min`(1.0–1.6): `grid_dx_min`(Ω1·Ω2 격자 간격 최소, 비트 동일).
      * `region`(1.7 기본): Δx_Ω2 = Ω2 격자 간격(x_e와 Ω2 격자점의 이웃 간격 최소 = (X_u − x_e)/N2),
        Ω1·Ω2 모두 있으면(x_e − X_l > 0, N2 > 0) min(Δx_Ω2, k·(x_e − X_l)/n_e) — Δx_out = min(Δx_Ω2/k, (x_e − X_l)/n_e),
        Ω1이 빈 구간(x_e ≤ X_l)이면 Δx_Ω2(0 간격 방지), Ω2 = ∅이면 `grid_dx_min`(= Δx_Ω1, 1.6과 같음).
        n_e = `elastic_min_steps`(적용값). Δx_Ω2 항이 정해질 때 dt_out은 1.6 식(Δx_Ω2/(v·k))과 비트 동일.
    격자가 없으면 inf."""
    rule = str(cget(cfg, "alignment.output_rule") or "region")
    if rule == "grid_min":
        return test.grid_dx_min
    if rule != "region":
        raise ValueError(f"unknown alignment.output_rule {rule!r}")
    grid = np.asarray(test.grid, dtype=float)
    if len(grid) < 2:
        return float("inf")
    pl = np.asarray(test.region) == "plastic"
    if not np.any(pl):
        return test.grid_dx_min  # Ω2 = ∅: 1.6과 같음
    d2 = np.diff(np.concatenate([[float(test.x_e)], grid[pl]]))
    d2 = d2[d2 > 0]
    if not d2.size:
        return test.grid_dx_min
    dx2 = float(np.min(d2))
    L1 = float(test.x_e) - float(test.X_l)
    if not L1 > 0:
        return dx2  # Ω1 빈 구간
    k = float(cget(cfg, "alignment.output_oversample"))
    return min(dx2, k * L1 / float(elastic_min_steps(cfg)))


def output_intervals(dx_min: float, mo_dend: float, mo_tend: float, cfg: Any, *, axis: str = "displacement",
                     info: dict[str, Any] | None = None) -> dict[str, float]:
    """mo_dtout, mo_dtplt, mo_dtmax (SI s). 변위 기준축: dt_out = Δx_min / (v·k), v = mo_dend/mo_tend.

    (1.7) `dx_min`은 케이스의 min over run·응답 `output_dx`(규칙 `region`) 또는 `grid_dx_min`(1.6). 스텝 수 상한
    `alignment.output_max_steps`(null = 없음): n_step = mo_tend/dt_out > 상한이면 dt_out = mo_tend/상한(경고
    `OUTPUT_INTERVAL_CAPPED`는 호출자가 `info`로 낸다). `info`(선택)에 `steps_requested`·`steps_applied`(= 결과
    `cases[].output_steps`, mo_tend/dt_out 반올림)·`capped`를 적는다. 반환 dict는 1.6과 같은 세 키뿐."""
    k = float(cget(cfg, "alignment.output_oversample"))
    if axis == "time":
        dt_out = dx_min / k
    else:
        v = mo_dend / mo_tend
        dt_out = dx_min / (v * k)
    dt_out = min(dt_out, mo_tend)
    n_req = mo_tend / dt_out if dt_out > 0 else math.inf
    cap = cget(cfg, "alignment.output_max_steps")
    capped = cap is not None and n_req > float(cap)
    if capped:
        dt_out = mo_tend / float(cap)
    if info is not None:
        info.update({"steps_requested": (int(round(n_req)) if math.isfinite(n_req) else None),
                     "steps_applied": int(round(mo_tend / dt_out)) if dt_out > 0 else None, "capped": bool(capped)})
    frames = max(1, int(cget(cfg, "solver.d3plot_frames")))
    return {"mo_dtout": float(dt_out), "mo_dtplt": float(mo_tend / frames), "mo_dtmax": float(dt_out)}
