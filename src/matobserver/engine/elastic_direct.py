"""(1.8) 탄성 직접 산정 순수 모듈 — testspec.md §8.9.3·§8.9.6·§8.9.8·§8.9.9·§8.9.11 (module-boundaries.md §4.6, O-52).

I/O·레지스트리 의존이 없다(`engine.alignment`처럼 Impl-Solver가 import해도 순환이 생기지 않는다). 입력은 시험측 정렬
결과(`engine.alignment.AlignedTest`)의 원본 점·필드 값과, TestSpec 변환(plugins.md §4.5.1 `elastic_conversion` — 엔진이
불러 결과 배열만 넘긴다)이 그 점에서 낸 (ε, σ) 배열이다. 보정 계수 K(마찰·전단·기하)도 TestSpec이 정하고 여기서는 곱하기만
한다(§8.9.3 ④).

공개 함수·타입:

* `RunPoints.from_aligned(aligned)` — §8.9.3 ① 원본 점 (x' > 0, 하중 구간, 피크 이전)과 3단계 맞춤 필드 값
* `window_points(rule, eps, sig, pts, cfg, *, user=None)` → bool 마스크 — §8.9.6 창 규칙 5종
* `prop_limit(eps, sig, start, cfg, *, noise_divisor=None)` → `PropLimit` — §8.9.6 `prop_limit` ①–⑤
* `fit_line(eps, sig)` → `LineFit`(E_app·c·SE·n·ρ_E) — §8.9.8 회귀·반쪽 기울기 비
* `quality(fit, cfg)` → (imprecise, nonlinear) — §8.9.8 경고 판정(`ELASTIC_DIRECT_IMPRECISE`·`ELASTIC_WINDOW_NONLINEAR`)
* `estimate_run(rule, eps, sig, pts, cfg, *, factor=1.0, user=None)` → `RunEstimate` — §8.9.3 ③④와 run 실패 사유
* `estimate_test(runs)` → `TestEstimate | None` — §8.9.9 run 평균·se_t
* `combine(tests, *, exclude_recommended)` → `{kind: KindCombined}` — §8.9.9 종류별 역분산 결합·제외 ①②③
  (`exclude_recommended`는 필수 — direct 모드 1.8 기본 True, `femu` 기록용·1.7 재현 설정 False)
* `compression_rank(...)` — §8.9.9 μ 식별 압축의 압축 E 순위, `joint_bounds(...)` — §8.9.11 종류별 joint E 범위 (i)·(ii)

수치는 SI. `cfg`는 `Config`(점 표기 `get`) 또는 점 표기 키 매핑. 없는 키는 `DEFAULTS`(계약 module-boundaries.md §6
「(1.8)」 기본값의 사본 — B-43 사본 일치 시험이 `core/config.py`와 대조한다).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from matobserver.engine import alignment as AL

#: 설정 없는 호출·시험 대역용 기본값 사본(이 모듈이 읽는 키만). 값 = module-boundaries.md §6·deploy.md §3.6 1.8 기본값.
DEFAULTS: dict[str, Any] = {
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

#: §8.9.6 창 규칙 (`user`는 요청 전용)
WINDOW_RULES: tuple[str, ...] = ("max_slope_band", "prop_limit", "iso_chord", "stress_band", "user")
#: §8.9.8 run 실패 사유 (`no_poisson_ratio`·`conversion_failed`는 변환 단계 — 엔진이 `RunEstimate.failure`로 만든다)
RUN_FAIL_REASONS: tuple[str, ...] = ("too_few_points", "nonpositive_slope", "empty_window", "no_poisson_ratio",
                                     "conversion_failed")
#: §8.9.9 결합에서 뺀 시험의 사유(result.md §4.14 `combine.excluded[].reason`)
EXCLUDE_REASONS: tuple[str, ...] = ("all_runs_failed", "uncalibrated_compression", "friction_identified",
                                    "friction_recommended")
#: §8.9.9 압축 시험의 μ 분류(`TestInput.mu_class`). `input` = 사용자 입력 μ(요청 `friction.value`, μ 고정),
#: `recommended` = 재료 종류별 권장값, `identified` = 잡 시작 시 μ가 식별 변수(`identify`와 그 μ를 쓰는 `share_with`),
#: `recipe` = 1.7 재현 설정의 값 없는 `fixed`(레시피 `fric`). μ가 없는 시험(굽힘 등)은 None.
MU_CLASSES: tuple[str, ...] = ("input", "recommended", "identified", "recipe")
#: §8.9.6 `stress_band` 「5점 연속 도달」의 점 수
REACH_RUN = 5
_USER_AXES = ("strain", "stress", "displacement")


def cget(cfg: Any, key: str) -> Any:
    """설정 값 읽기(Config.get 또는 매핑; 없으면 `DEFAULTS`). `engine.alignment.cget`과 같은 규칙."""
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


def _pair(cfg: Any, key: str) -> tuple[float, float]:
    v = cget(cfg, key)
    return float(v[0]), float(v[1])


# --------------------------------------------------------------------------------------
# §8.9.3 ① 원본 점
# --------------------------------------------------------------------------------------
@dataclass(frozen=True, eq=False)
class RunPoints:
    """직접 산정의 원본 점 (x'_i, F_i)과 1.7 정렬 결과 필드 값(testspec.md §8.9.3 ①, §8.9.6).

    `x`·`F`: x' = x − x₀ > 0, 하중 구간·피크 이전(인덱스 ≤ 하중 최대점)의 원본 점(재표본 점 아님, x' 비감소).
    `toe_method`·`x_toe_fit_hi`·`F_peak`·`noise_ratio`·`noise_corrected`: `AlignedTest`의 같은 이름 필드.
    `fit_mask`: `force_window` 3단계 맞춤 점(이 점 배열 기준). None이면 같은 규칙(y ∈ [toe_fit_lo, toe_fit_hi]·F_peak,
    피크 이전)으로 고른다.
    """

    x: np.ndarray
    F: np.ndarray
    toe_method: str = "force_window"
    x_toe_fit_hi: float | None = None
    F_peak: float = 0.0
    noise_ratio: float | None = None
    noise_corrected: bool = False
    fit_mask: np.ndarray | None = None

    def __post_init__(self) -> None:
        if len(self.x) != len(self.F):
            raise ValueError("RunPoints: x·F 길이가 다름")
        if self.fit_mask is not None and len(self.fit_mask) != len(self.x):
            raise ValueError("RunPoints: fit_mask 길이가 점 수와 다름")

    @property
    def noise_divisor(self) -> float | None:
        """§8.9.6 `prop_limit` ②의 σ̂ 보정 나눗수 — 정렬이 R 보정을 한 run(`noise_corrected`)이면 그 R, 아니면 None.
        (`engine.alignment.noise_divisor`가 같은 설정으로 이미 판정한 값을 그대로 쓴다.)"""
        if self.noise_corrected and self.noise_ratio is not None and math.isfinite(self.noise_ratio):
            return float(self.noise_ratio)
        return None

    @classmethod
    def from_aligned(cls, aligned: Any, *, fit_mask: np.ndarray | None = None) -> RunPoints:
        """`AlignedTest`(3단계 후 x·y, (0, 0) 앞 점 포함)에서 x' > 0·인덱스 ≤ argmax(y)인 점을 고른다.
        `fit_mask`(선택): `aligned.x`와 같은 길이의 `force_window` 3단계 맞춤 점 — 같은 점 집합으로 줄여 담는다."""
        x = np.asarray(aligned.x, dtype=float)
        y = np.asarray(aligned.y, dtype=float)
        if len(y) == 0:
            keep = np.zeros(0, dtype=bool)
        else:
            ip = int(np.argmax(y))
            keep = (x > 0) & (np.arange(len(x)) <= ip)
        fm = None
        if fit_mask is not None:
            fm_all = np.asarray(fit_mask, dtype=bool)
            if len(fm_all) != len(x):
                raise ValueError("RunPoints.from_aligned: fit_mask 길이가 aligned.x와 다름")
            fm = fm_all[keep]
        hi = getattr(aligned, "x_toe_fit_hi", None)
        R = getattr(aligned, "noise_ratio", None)
        return cls(x=x[keep], F=y[keep], toe_method=str(getattr(aligned, "toe_method", "force_window")),
                   x_toe_fit_hi=(float(hi) if hi is not None else None), F_peak=float(aligned.F_peak),
                   noise_ratio=(float(R) if R is not None else None),
                   noise_corrected=bool(getattr(aligned, "noise_corrected", False)), fit_mask=fm)


# --------------------------------------------------------------------------------------
# §8.9.8 회귀·SE·ρ_E
# --------------------------------------------------------------------------------------
def _lsq(e: np.ndarray, s: np.ndarray) -> tuple[float, float]:
    """σ = E·ε + c 최소제곱(중심화 합). 점 < 2 또는 Σ(ε − ε̄)² = 0이면 (nan, nan)."""
    if len(e) < 2:
        return math.nan, math.nan
    em = float(np.mean(e))
    sm = float(np.mean(s))
    de = e - em
    sxx = float(np.dot(de, de))
    if not sxx > 0:
        return math.nan, math.nan
    E = float(np.dot(de, s - sm)) / sxx
    return E, sm - E * em


def _halves_ratio(e: np.ndarray, s: np.ndarray) -> float | None:
    """반쪽 기울기 비 ρ_E = k_뒤/k_앞 — ε 중점 (ε_min + ε_max)/2에서 앞쪽(ε ≤ 중점)·뒤쪽(ε > 중점)으로 나눈 회귀 기울기
    (§5.2 ρ와 같은 계산). 한쪽이라도 점 < 3이거나 앞쪽 기울기 ≤ 0(또는 비유한)이면 None."""
    if len(e) < 6:
        return None
    mid = 0.5 * (float(np.min(e)) + float(np.max(e)))
    a = e <= mid
    b = e > mid
    if int(np.count_nonzero(a)) < 3 or int(np.count_nonzero(b)) < 3:
        return None
    ka, _ = _lsq(e[a], s[a])
    kb, _ = _lsq(e[b], s[b])
    if not (math.isfinite(ka) and ka > 0) or not math.isfinite(kb):
        return None
    return kb / ka


@dataclass(frozen=True)
class LineFit:
    """§8.9.8 창 회귀 결과. E = E_app(겉보기 기울기), se = SE_app = √(s²/Σ(ε − ε̄)²), s² = 잔차 제곱합/(n − 2),
    rho = ρ_E(없으면 None). 점 < 2·ε 퍼짐 없음이면 E·c = nan, 점 2개면 se = nan."""

    E: float
    c: float
    se: float
    n: int
    rho: float | None = None

    @property
    def se_rel(self) -> float:
        """se_rel = SE_app/E_app (E ≤ 0·비유한이면 nan)."""
        if not (math.isfinite(self.E) and self.E > 0 and math.isfinite(self.se)):
            return math.nan
        return self.se / self.E


def fit_line(eps: np.ndarray, sig: np.ndarray) -> LineFit:
    """창 원본 점으로 σ = E_app·ε + c 최소제곱 + SE_app·ρ_E (testspec.md §8.9.8)."""
    e = np.asarray(eps, dtype=float)
    s = np.asarray(sig, dtype=float)
    if len(e) != len(s):
        raise ValueError("fit_line: eps·sig 길이가 다름")
    n = len(e)
    E, c = _lsq(e, s)
    if not math.isfinite(E):
        return LineFit(math.nan, math.nan, math.nan, n, None)
    se = math.nan
    if n > 2:
        de = e - float(np.mean(e))
        sxx = float(np.dot(de, de))
        r = s - (E * e + c)
        se = math.sqrt(float(np.dot(r, r)) / (n - 2) / sxx)
    return LineFit(E, c, se, n, _halves_ratio(e, s))


def quality(fit: LineFit, cfg: Any = None) -> tuple[bool, bool]:
    """§8.9.8 경고 판정 → (imprecise, nonlinear).

    imprecise ⇔ se_rel > `se_rel_warn`(`ELASTIC_DIRECT_IMPRECISE`), nonlinear ⇔ ρ_E가 있고 |ρ_E − 1| >
    max(`halves_tol`, 3·se_rel)(`ELASTIC_WINDOW_NONLINEAR`). 둘 다 경고만 — 창을 줄이지 않는다."""
    se_rel = fit.se_rel
    warn = float(cget(cfg, "engine.elastic_direct.se_rel_warn"))
    tol = float(cget(cfg, "engine.elastic_direct.halves_tol"))
    imprecise = math.isfinite(se_rel) and se_rel > warn
    lim = max(tol, 3.0 * se_rel) if math.isfinite(se_rel) else tol
    nonlinear = fit.rho is not None and abs(fit.rho - 1.0) > lim
    return bool(imprecise), bool(nonlinear)


# --------------------------------------------------------------------------------------
# §8.9.6 창 규칙
# --------------------------------------------------------------------------------------
def _check_arrays(eps: np.ndarray, sig: np.ndarray, pts: RunPoints) -> tuple[np.ndarray, np.ndarray]:
    e = np.asarray(eps, dtype=float)
    s = np.asarray(sig, dtype=float)
    if not (len(e) == len(s) == len(pts.x)):
        raise ValueError("창 규칙: eps·sig 길이가 원본 점 수와 다름")
    return e, s


def _toe_fit_points(pts: RunPoints, cfg: Any) -> np.ndarray:
    """3단계 토우 맞춤 구간의 원본 점(§8.9.6 `max_slope_band` 앞부분, 하한 문턱 전).

    `max_slope`: 0 < x' ≤ `x_toe_fit_hi`(맞춤 실패로 없으면 빈 집합). `force_window`: `fit_mask`가 있으면 그것, 없으면
    y ∈ [`alignment.toe_fit_lo`, `alignment.toe_fit_hi`]·F_peak(원본 점이 이미 피크 이전)."""
    n = len(pts.x)
    if pts.toe_method == "max_slope":
        if pts.x_toe_fit_hi is None:
            return np.zeros(n, dtype=bool)
        return (pts.x > 0) & (pts.x <= float(pts.x_toe_fit_hi))
    if pts.toe_method == "force_window":
        if pts.fit_mask is not None:
            return np.asarray(pts.fit_mask, dtype=bool).copy()
        lo = float(AL.cget(cfg, "alignment.toe_fit_lo"))
        hi = float(AL.cget(cfg, "alignment.toe_fit_hi"))
        Fp = float(pts.F_peak)
        if not Fp > 0:
            return np.zeros(n, dtype=bool)
        return (pts.F >= lo * Fp) & (pts.F <= hi * Fp)
    raise ValueError(f"알 수 없는 toe_method {pts.toe_method!r}")


def band_points(eps: np.ndarray, sig: np.ndarray, pts: RunPoints, cfg: Any = None) -> np.ndarray:
    """§8.9.6 `max_slope_band`: 3단계 토우 맞춤 구간의 원본 점. `max_slope`이면 그중 σ ≥ f_b·σ_end(σ_end = 그 점들의
    σ 최대값, f_b = `band_stress_floor`), `force_window`이면 맞춤 점 그대로."""
    _e, s = _check_arrays(eps, sig, pts)
    m = _toe_fit_points(pts, cfg)
    if pts.toe_method == "max_slope" and np.any(m):
        fb = float(cget(cfg, "engine.elastic_direct.band_stress_floor"))
        s_end = float(np.max(s[m]))
        m &= s >= fb * s_end
    return m


@dataclass(frozen=True, eq=False)
class PropLimit:
    """§8.9.6 `prop_limit` 결과. `mask` = 마지막 ⑤ 창. `eps_pl`·`sig_pl`·`m`·`sigma_noise` = 마지막 반복의 비례한도·평활
    점 수·σ̂_σ. `iterations` = 수행한 ②–⑤ 횟수(시작 직선을 못 맞추면 0, 빈 창). `E0`·`c0` = ① 시작 직선."""

    mask: np.ndarray
    eps_pl: float | None = None
    sig_pl: float | None = None
    m: int | None = None
    sigma_noise: float | None = None
    iterations: int = 0
    E0: float = math.nan
    c0: float = math.nan


def _smooth_points(sigma_noise: float, d: float, ref: float, upper: int) -> int:
    """③ m = min(max(5, ⌈(3σ̂_σ/(d·σ_ref))²⌉), upper). σ̂_σ = 0이면 5, σ_ref ≤ 0(비정상 시작 직선)이면 upper."""
    if not sigma_noise > 0:
        return min(5, upper)
    if not (ref > 0 and math.isfinite(ref)) or not d > 0:
        return upper
    q = (3.0 * sigma_noise / (d * ref)) ** 2
    if not q < upper:
        return upper
    return min(max(5, math.ceil(q)), upper)


def prop_limit(eps: np.ndarray, sig: np.ndarray, start: np.ndarray, cfg: Any = None, *,
               noise_divisor: float | None = None) -> PropLimit:
    """§8.9.6 비례한도 창(ε는 비감소 순서).

    ① 시작 직선: `start`(= `max_slope_band` 점)로 σ = E⁽⁰⁾ε + c⁽⁰⁾, ε_s = 그 점들의 ε 최대값. 반복(`prop_limit_iterations`회)
    마다 i_s = ε ≥ ε_s인 첫 점, ② σ̂_σ = §5.4 σ̂_d(처음부터 ε ≤ 2ε_s인 점, 최소 10점의 σ) — `noise_divisor`(R 보정 run의
    R)가 있으면 /R, ③ m = min(max(5, ⌈(3σ̂_σ/(d·σ_ref))²⌉), max(5, ⌊(n − i_s)/4⌋)), σ_ref = Eε_{i_s} + c, ④ 후행 평균 잔차
    r̄_i = mean(r_{i−m+1..i}) < −d·(Eε_i + c)인 첫 i ≥ i_s의 (ε_i, σ_i) = (ε_pl, σ_pl)(없으면 마지막 점), ⑤ 창 =
    {σ ∈ [a, b]·σ_pl, ε ≤ ε_pl}로 다시 회귀해 (E, c)·ε_s 갱신.

    시작 직선을 맞출 수 없으면(맞춤 점 < 2) 빈 창. 반복 중 ⑤ 창을 회귀할 수 없으면(점 < 2) 반복을 멈추고 그 창을 낸다
    (run 실패 판정은 `estimate_run`)."""
    e = np.asarray(eps, dtype=float)
    s = np.asarray(sig, dtype=float)
    st = np.asarray(start, dtype=bool)
    n = len(e)
    if not (len(s) == len(st) == n):
        raise ValueError("prop_limit: eps·sig·start 길이가 다름")
    empty = np.zeros(n, dtype=bool)
    E, c = _lsq(e[st], s[st])
    if not math.isfinite(E):
        return PropLimit(empty)
    E0, c0 = E, c
    d = float(cget(cfg, "engine.elastic_direct.prop_limit_dev"))
    a, b = _pair(cfg, "engine.elastic_direct.prop_limit_window")
    iters = int(cget(cfg, "engine.elastic_direct.prop_limit_iterations"))
    eps_s = float(np.max(e[st]))
    idx = np.arange(n)
    out = PropLimit(st.copy(), iterations=0, E0=E0, c0=c0)
    for it in range(iters):
        i_s = int(np.argmax(e >= eps_s))
        # ② 잡음
        n_noise = min(n, max(10, int(np.count_nonzero(e <= 2.0 * eps_s))))
        sn = AL.noise_sigma(s[:n_noise])
        if noise_divisor is not None:
            sn = sn / float(noise_divisor)
        # ③ 평활 점 수
        m = _smooth_points(sn, d, E * float(e[i_s]) + c, max(5, (n - i_s) // 4))
        # ④ 후행 평균 잔차의 첫 이탈
        line = E * e + c
        r = s - line
        rb = np.full(n, np.nan)
        if m <= n:
            cs = np.concatenate([[0.0], np.cumsum(r)])
            rb[m - 1:] = (cs[m:] - cs[:-m]) / m
        with np.errstate(invalid="ignore"):
            bad = np.nonzero((idx >= i_s) & (rb < -d * line))[0]
        j = int(bad[0]) if bad.size else n - 1
        eps_pl, sig_pl = float(e[j]), float(s[j])
        # ⑤ 창
        w = (s >= a * sig_pl) & (s <= b * sig_pl) & (e <= eps_pl)
        out = PropLimit(w, eps_pl, sig_pl, m, sn, it + 1, E0, c0)
        E2, c2 = _lsq(e[w], s[w])
        if not math.isfinite(E2):
            break
        E, c = E2, c2
        eps_s = float(np.max(e[w]))
    return out


def _first_reach(v: np.ndarray, thr: float, run: int = REACH_RUN) -> int | None:
    """「5점 연속 도달」: v ≥ thr가 `run`점 연속으로 이어지는 첫 자리(그 연속의 첫 점). 연속이 없으면 한 점 첫 도달,
    그것도 없으면 None(MatNexus 응력 띠와 같은 규칙)."""
    above = v >= thr
    hits = np.flatnonzero(above)
    if hits.size == 0:
        return None
    if len(above) >= run:
        full = np.convolve(above.astype(np.int64), np.ones(run, dtype=np.int64), "valid")
        runs = np.flatnonzero(full == run)
        if runs.size:
            return int(runs[0])
    return int(hits[0])


def stress_band_points(sig: np.ndarray, cfg: Any = None) -> np.ndarray:
    """§8.9.6 `stress_band`: σ_max = 원본 점(피크 이전) σ 최대값, 오르는 가지(인덱스 ≤ argmax σ)에서 a·σ_max·b·σ_max의
    「5점 연속 도달」 첫 점 사이 전부(양 끝 포함). 위 문턱은 아래 경계 점부터 찾는다(아래 경계 앞의 튄 점이 위 경계가 되어
    창이 비지 않게). 아래 문턱을 못 찾으면 첫 점, 위 문턱을 못 찾으면 σ 최대점."""
    s = np.asarray(sig, dtype=float)
    n = len(s)
    out = np.zeros(n, dtype=bool)
    if n == 0:
        return out
    a, b = _pair(cfg, "engine.elastic_direct.stress_band")
    end = int(np.argmax(s)) + 1
    peak = float(s[end - 1])
    if not peak > 0:
        return out
    rising = s[:end]
    lo = _first_reach(rising, a * peak) or 0
    hi_rel = _first_reach(rising[lo:], b * peak)
    hi = lo + hi_rel if hi_rel is not None else end - 1
    out[lo: hi + 1] = True
    return out


def _user_axis(user: Mapping[str, Any]) -> tuple[str, float, float]:
    """요청 `elastic.user_window`(api.md §4.6.2 — `{strain|stress|displacement: [lo, hi]}`, 키 하나) 또는
    `{axis, lo, hi}`."""
    if "axis" in user:
        axis, lo, hi = str(user["axis"]), float(user["lo"]), float(user["hi"])
    else:
        keys = [k for k in user if k in _USER_AXES]
        if len(keys) != 1 or len(user) != 1:
            raise ValueError(f"user_window 축은 {_USER_AXES} 중 하나: {dict(user)!r}")
        axis = keys[0]
        lo, hi = float(user[axis][0]), float(user[axis][1])
    if axis not in _USER_AXES:
        raise ValueError(f"user_window 축은 {_USER_AXES} 중 하나: {axis!r}")
    return axis, lo, hi


def _window(rule: str, eps: np.ndarray, sig: np.ndarray, pts: RunPoints, cfg: Any,
            user: Mapping[str, Any] | None) -> tuple[np.ndarray, PropLimit | None]:
    e, s = _check_arrays(eps, sig, pts)
    if rule == "max_slope_band":
        return band_points(e, s, pts, cfg), None
    if rule == "prop_limit":
        pl = prop_limit(e, s, band_points(e, s, pts, cfg), cfg, noise_divisor=pts.noise_divisor)
        return pl.mask, pl
    if rule == "iso_chord":
        lo, hi = _pair(cfg, "engine.elastic_direct.iso_strain_window")
        return (e >= lo) & (e <= hi), None
    if rule == "stress_band":
        return stress_band_points(s, cfg), None
    if rule == "user":
        if user is None:
            raise ValueError("창 규칙 user에는 user_window가 필요함")
        axis, lo, hi = _user_axis(user)
        v = e if axis == "strain" else (s if axis == "stress" else np.asarray(pts.x, dtype=float))
        return (v >= lo) & (v <= hi), None
    raise ValueError(f"알 수 없는 창 규칙 {rule!r} (허용: {WINDOW_RULES})")


def window_points(rule: str, eps: np.ndarray, sig: np.ndarray, pts: RunPoints, cfg: Any = None, *,
                  user: Mapping[str, Any] | None = None) -> np.ndarray:
    """§8.9.6 창 W(원본 점 bool 마스크). `rule` ∈ `WINDOW_RULES`, `user`는 `rule = "user"`일 때 필수."""
    return _window(rule, eps, sig, pts, cfg, user)[0]


# --------------------------------------------------------------------------------------
# §8.9.3 ③④ run 산정·§8.9.8 run 실패
# --------------------------------------------------------------------------------------
@dataclass(frozen=True, eq=False)
class RunEstimate:
    """run 하나의 직접 산정(result.md §4.14 `runs[]`). `status` = `ok` | `failed`, `fail_reason` ∈ `RUN_FAIL_REASONS`.

    E = K·E_app, SE = K·SE_app(§8.9.3 ④ — `factor` = K). `with_factor(K)`는 창·E_app·SE_app를 그대로 두고 K만 바꾼다
    (§8.9.9 순위 2 μ̂ 재보정, §8.9.11 (i) E_d(μ) 재계산)."""

    window_rule: str
    status: str = "ok"
    fail_reason: str | None = None
    factor: float = 1.0
    fit: LineFit | None = None
    mask: np.ndarray | None = None
    window: dict[str, float] | None = None
    eps_pl: float | None = None
    sigma_pl: float | None = None
    imprecise: bool = False
    nonlinear: bool = False

    @classmethod
    def failure(cls, reason: str, window_rule: str, **kw: Any) -> RunEstimate:
        """실패 run(§8.9.8). 변환 단계 실패(`no_poisson_ratio`·`conversion_failed`)는 엔진이 이것으로 만든다."""
        if reason not in RUN_FAIL_REASONS:
            raise ValueError(f"알 수 없는 run 실패 사유 {reason!r}")
        return cls(window_rule=window_rule, status="failed", fail_reason=reason, **kw)

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    @property
    def E_app(self) -> float:
        return self.fit.E if self.fit is not None else math.nan

    @property
    def SE_app(self) -> float:
        return self.fit.se if self.fit is not None else math.nan

    @property
    def E(self) -> float:
        return float(self.factor) * self.E_app

    @property
    def SE(self) -> float:
        return float(self.factor) * self.SE_app

    @property
    def se_rel(self) -> float:
        return self.fit.se_rel if self.fit is not None else math.nan

    @property
    def points(self) -> int:
        if self.fit is not None:
            return self.fit.n
        return int(np.count_nonzero(self.mask)) if self.mask is not None else 0

    @property
    def halves_ratio(self) -> float | None:
        return self.fit.rho if self.fit is not None else None

    def with_factor(self, factor: float) -> RunEstimate:
        return replace(self, factor=float(factor))


def _window_bounds(mask: np.ndarray, e: np.ndarray, s: np.ndarray, x: np.ndarray) -> dict[str, float] | None:
    if not np.any(mask):
        return None
    return {"eps_lo": float(np.min(e[mask])), "eps_hi": float(np.max(e[mask])),
            "sig_lo": float(np.min(s[mask])), "sig_hi": float(np.max(s[mask])),
            "x_lo": float(np.min(x[mask])), "x_hi": float(np.max(x[mask]))}


def estimate_run(rule: str, eps: np.ndarray, sig: np.ndarray, pts: RunPoints, cfg: Any = None, *,
                 factor: float = 1.0, user: Mapping[str, Any] | None = None) -> RunEstimate:
    """§8.9.3 ③④: 창 W 원본 점 회귀 → E_app·SE_app·n_W·ρ_E, E_r = K·E_app. §8.9.8 run 실패(판정 순서): 창이 빔 →
    `empty_window`, n_W < `min_points` → `too_few_points`, E_app ≤ 0·비유한 → `nonpositive_slope`. 성공 run만 경고
    판정(`quality`). SE_app는 n_W ≥ 3이어야 정의되므로 `min_points` < 3 설정에서도 3점을 요구한다(설정 범위 B-43은 ≥ 3)."""
    e, s = _check_arrays(eps, sig, pts)
    mask, pl = _window(rule, e, s, pts, cfg, user)
    extra: dict[str, Any] = {"factor": float(factor), "mask": mask,
                             "window": _window_bounds(mask, e, s, np.asarray(pts.x, dtype=float)),
                             "eps_pl": (pl.eps_pl if pl is not None else None),
                             "sigma_pl": (pl.sig_pl if pl is not None else None)}
    n_w = int(np.count_nonzero(mask))
    if n_w == 0:
        return RunEstimate.failure("empty_window", rule, **extra)
    fit = fit_line(e[mask], s[mask])
    min_points = max(3, int(cget(cfg, "engine.elastic_direct.min_points")))
    if n_w < min_points:
        return RunEstimate.failure("too_few_points", rule, fit=fit, **extra)
    if not (math.isfinite(fit.E) and fit.E > 0):
        return RunEstimate.failure("nonpositive_slope", rule, fit=fit, **extra)
    imprecise, nonlinear = quality(fit, cfg)
    return RunEstimate(window_rule=rule, fit=fit, imprecise=imprecise, nonlinear=nonlinear, **extra)


# --------------------------------------------------------------------------------------
# §8.9.9 run·시험 결합
# --------------------------------------------------------------------------------------
@dataclass(frozen=True)
class TestEstimate:
    """시험 t의 E_t = mean_r E_r, se_t² = max(Σ_r SE_r²/n², s_t²/n)(s_t = run E의 표본표준편차, n ≥ 2일 때만 둘째 항).
    `se_curve` = √(Σ SE_r²)/n(곡선 안 잡음 항), `s_runs` = s_t(n < 2면 None)."""

    __test__ = False  # pytest 수집 대상 아님

    E: float
    se: float
    n_runs: int
    n_failed: int
    se_curve: float
    s_runs: float | None


def estimate_test(runs: Sequence[RunEstimate]) -> TestEstimate | None:
    """§8.9.9 run 평균(남은 run — 실패 run 제외). 남은 run이 없으면 None(§8.9.8 시험 실패 `all_runs_failed`)."""
    good = [r for r in runs if r.ok]
    n = len(good)
    if n == 0:
        return None
    Es = np.asarray([r.E for r in good], dtype=float)
    SEs = np.asarray([r.SE for r in good], dtype=float)
    E_t = float(np.mean(Es))
    v_curve = float(np.sum(SEs * SEs)) / (n * n)
    s_t = float(np.std(Es, ddof=1)) if n >= 2 else None
    v = max(v_curve, s_t * s_t / n) if s_t is not None else v_curve
    return TestEstimate(E_t, math.sqrt(v), n, len(runs) - n, math.sqrt(v_curve), s_t)


@dataclass(frozen=True)
class TestInput:
    """결합 입력 — 시험 하나. `kind` = 모듈러스 종류(TestSpec `modulus_kind`: `flexural`·`compressive`·…),
    `uncalibrated` = 미교정 압축(크로스헤드·C 없음 — `compliance.applied = false`, `reason = missing`), `mu_class` ∈
    `MU_CLASSES` 또는 None(§8.9.9 ②③·순위의 분류 — 호출자가 요청·설정으로 정한다)."""

    __test__ = False  # pytest 수집 대상 아님

    test_key: str
    kind: str
    runs: Sequence[RunEstimate]
    uncalibrated: bool = False
    mu_class: str | None = None

    def __post_init__(self) -> None:
        if self.mu_class is not None and self.mu_class not in MU_CLASSES:
            raise ValueError(f"알 수 없는 mu_class {self.mu_class!r} (허용: {MU_CLASSES})")


@dataclass(frozen=True)
class Excluded:
    """결합에서 뺀 시험(result.md §4.14 `combine.excluded[]` — `{test_key, reason, E}`, `all_runs_failed`면 E = None)."""

    test_key: str
    reason: str
    E: float | None


@dataclass(frozen=True)
class KindCombined:
    """종류 k의 결합(§8.9.9). `value` = E_d,k(결합 대상이 비면 None·`failure = "no_test"` — §8.9.8 잡 실패),
    `se` = 1/√Σ(1/se_t²), `used` = U_k 시험 키(입력 순서), `excluded` = 뺀 시험(판정 순서: 시험 실패 → ① → ② → ③),
    `per_test` = 시험별 `TestEstimate`(시험 실패면 없음), `uncalibrated_only` = U_k가 미교정 압축뿐
    (`COMPRESSION_E_UNRELIABLE`), `user_input_remaining` = 결합에 남은 사용자 입력 μ 압축(시험 실패·① 뒤)이 있음
    (②·③·순위 1의 조건), `identified_present` = 종류 k에 μ 식별 압축이 있음(결합 제외 여부와 무관)."""

    kind: str
    value: float | None
    se: float | None
    used: tuple[str, ...]
    excluded: tuple[Excluded, ...]
    per_test: dict[str, TestEstimate] = field(default_factory=dict)
    uncalibrated_only: bool = False
    user_input_remaining: bool = False
    identified_present: bool = False
    failure: str | None = None
    rule: str = "inverse_variance"


def _inverse_variance(ests: Sequence[TestEstimate]) -> tuple[float, float]:
    """역분산 가중 평균. se_t가 하나라도 비유한이면 ValueError(se 0과 섞여도). se_t = 0인 시험이 있으면(무잡음 극한)
    그 시험들의 산술평균·se 0."""
    se = np.asarray([t.se for t in ests], dtype=float)
    if not np.all(np.isfinite(se)):
        raise ValueError("결합: se_t가 비유한(창 점 < 3?)")
    zero = [t for t in ests if t.se == 0.0]
    if zero:
        return float(np.mean([t.E for t in zero])), 0.0
    w = 1.0 / (se * se)
    E = np.asarray([t.E for t in ests], dtype=float)
    return float(np.sum(w * E) / np.sum(w)), float(1.0 / math.sqrt(float(np.sum(w))))


def select_targets(tests: Sequence[TestInput], *, exclude_recommended: bool
                   ) -> tuple[list[TestInput], list[tuple[TestInput, str]], bool]:
    """§8.9.9 결합 대상 U_k 의 제외 규칙 ①–③ — 시험 실패(§8.9.8)로 빠진 시험을 뺀 같은 종류 시험(입력 순서)에 적용하는 순수 함수.
    엔진 결합(`combine`)과 Backend E3 출처 조건의 U_k(api.md §4.5.3 — 시험 실패는 E3 에서 모르므로 모든 시험)가 함께 쓴다.

    ① 미교정 압축(`uncalibrated`) — 같은 종류에 교정 시험이 남아 있을 때만(빼면 비는 경우 적용 안 함) → ② μ 식별 압축
    (`mu_class = identified`) — 결합에 남은 사용자 입력 μ 압축(`input`, ① 뒤)이 있을 때만 → ③ 권장값 압축(`recommended`) — 같은
    조건이고 `exclude_recommended`(direct 모드 1.8 기본)일 때만. 반환 (U_k, [(뺀 시험, 사유)] 판정 순, 사용자 입력 μ 압축이 남았는가)."""
    U = list(tests)
    dropped: list[tuple[TestInput, str]] = []

    def drop(pred: Any, reason: str) -> None:
        nonlocal U
        dropped.extend((t, reason) for t in U if pred(t))
        U = [t for t in U if not pred(t)]

    if any(t.uncalibrated for t in U) and not all(t.uncalibrated for t in U):  # ①
        drop(lambda t: t.uncalibrated, "uncalibrated_compression")
    user_input = any(t.mu_class == "input" for t in U)  # 결합에 남은 사용자 입력 μ 압축(시험 실패·① 뒤)
    if user_input:
        drop(lambda t: t.mu_class == "identified", "friction_identified")  # ②
        if exclude_recommended:
            drop(lambda t: t.mu_class == "recommended", "friction_recommended")  # ③
    return U, dropped, user_input


def _combine_kind(kind: str, tests: Sequence[TestInput], exclude_recommended: bool) -> KindCombined:
    est: dict[str, TestEstimate] = {}
    excluded: list[Excluded] = []
    U: list[TestInput] = []
    for t in tests:  # §8.9.8 시험 실패
        te = estimate_test(t.runs)
        if te is None:
            excluded.append(Excluded(t.test_key, "all_runs_failed", None))
        else:
            est[t.test_key] = te
            U.append(t)
    U, dropped, user_input = select_targets(U, exclude_recommended=exclude_recommended)  # ①–③
    excluded.extend(Excluded(t.test_key, reason, est[t.test_key].E) for t, reason in dropped)
    identified_present = any(t.mu_class == "identified" for t in tests)
    if not U:
        return KindCombined(kind, None, None, (), tuple(excluded), est, False, user_input, identified_present,
                            failure="no_test")
    value, se = _inverse_variance([est[t.test_key] for t in U])
    return KindCombined(kind, value, se, tuple(t.test_key for t in U), tuple(excluded), est,
                        uncalibrated_only=all(t.uncalibrated for t in U), user_input_remaining=user_input,
                        identified_present=identified_present)


def combine(tests: Sequence[TestInput], *, exclude_recommended: bool) -> dict[str, KindCombined]:
    """§8.9.9 종류별 결합. 같은 모듈러스 종류의 시험끼리만 결합하고(종류가 다른 E는 결합·대체하지 않음), 종류마다
    시험 실패 → ① 미교정 압축(같은 종류에 교정 시험이 남을 때) → ② μ 식별 압축(결합에 남은 사용자 입력 μ 압축이 있을 때)
    → ③ 권장값 압축(같은 조건, `exclude_recommended`일 때 — direct 모드 1.8 기본만. `femu` 기록용 결합·1.7 재현 설정은
    False) 순서로 뺀 뒤 역분산 1/se_t² 가중. 반환 키 순서 = 입력에서 종류가 처음 나온 순서."""
    keys = [t.test_key for t in tests]
    if len(set(keys)) != len(keys):
        raise ValueError("결합: test_key 중복")
    kinds: list[str] = []
    for t in tests:
        if t.kind not in kinds:
            kinds.append(t.kind)
    return {k: _combine_kind(k, [t for t in tests if t.kind == k], exclude_recommended) for k in kinds}


def compression_rank(*, identified: bool, user_input_remaining: bool, other_kinds: bool) -> int | None:
    """§8.9.9 μ 식별 압축의 압축 E 순위(위에서부터 처음 맞는 하나). `identified` = 압축 종류에 μ 식별 압축이 있음
    (`friction_check`가 모든 μ를 고정하면 호출자가 False — §8.9.2 첫 행), `user_input_remaining` =
    `KindCombined.user_input_remaining`, `other_kinds` = 잡에 다른 모듈러스 종류의 시험이 있음.
    1 = 사용자 입력 μ 압축들의 직접 E(joint 없음), 2 = plastic 뒤 μ̂ 재보정(K1), 3 = 압축 단독 joint (i)(D4). μ 식별
    압축이 없으면 None(기본 경로 — 순위 없음)."""
    if not identified:
        return None
    if user_input_remaining:
        return 1
    return 2 if other_kinds else 3


def joint_bounds(E_d: float, cfg: Any = None, *, mu_range: tuple[float, float] | None = None,
                 bounds: tuple[float | None, float | None] | None = None) -> tuple[float, float] | None:
    """§8.9.11 종류 k의 joint E 범위(r = `joint_e_bound_rel`), 원 범위 `bounds`(θ 변수 [lo, hi], 없는 쪽 None)와 교집합.

    (ii)·`end_friction = false`인 (i): `mu_range` 없이 [E_d·(1 − r), E_d·(1 + r)]. (i): `mu_range` = (E_d(μ_hi), E_d(μ_lo))
    — μ 식별 시험의 μ를 그 변수의 상한·하한으로 두고 다시 계산한 결합 E — 이면 [E_d(μ_hi)·(1 − r), E_d(μ_lo)·(1 + r)]
    (K_fric = 1/(1 + β)가 μ에 감소하므로 E_d(μ_hi) ≤ E_d(μ_lo); 순서가 바뀌어 들어와도 작은 쪽을 하한에 쓴다).
    교집합이 비면 None."""
    r = float(cget(cfg, "engine.elastic_direct.joint_e_bound_rel"))
    if mu_range is None:
        lo, hi = float(E_d) * (1.0 - r), float(E_d) * (1.0 + r)
    else:
        e_hi_mu, e_lo_mu = float(mu_range[0]), float(mu_range[1])
        lo, hi = min(e_hi_mu, e_lo_mu) * (1.0 - r), max(e_hi_mu, e_lo_mu) * (1.0 + r)
    if bounds is not None:
        if bounds[0] is not None:
            lo = max(lo, float(bounds[0]))
        if bounds[1] is not None:
            hi = min(hi, float(bounds[1]))
    if not lo <= hi:
        return None
    return lo, hi
