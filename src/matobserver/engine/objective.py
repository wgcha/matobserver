"""목적함수와 다중 시험 결합 (testspec.md §8) — 순수 모듈(module-boundaries.md §4.6).

e_{r,i,k} = ‖F_sim − F_exp‖_{G_k^sim} / ‖F_exp‖_{G_k}            (Ω_k = ∅ 이면 0)
J_{r,i}   = Σ_k w_k·e_{r,i,k} + λ_s·s_r
J_t       = Σ_i w_i·mean_r(J_{r,i}) / Σ_i w_i
J         = Σ_t W_t·J_t / Σ_t W_t
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

from .alignment import AlignedPair, cget

REGIONS = ("elastic", "plastic")


def region_errors(pair: AlignedPair) -> dict[str, float]:
    """구간별 정규화 오차 e_k."""
    out: dict[str, float] = {}
    for k in REGIONS:
        m = pair.region == k
        if not np.any(m):
            out[k] = 0.0
            continue
        fe = pair.f_exp[m]
        den = math.sqrt(float(np.sum(fe * fe)))
        fs = pair.f_sim[m]
        ok = np.isfinite(fs)
        num = math.sqrt(float(np.sum((fs[ok] - fe[ok]) ** 2))) if np.any(ok) else 0.0
        out[k] = num / den if den > 0 else 0.0
    return out


def _weights(region_weights: Mapping[str, float] | None, cfg: Any) -> dict[str, float]:
    w = dict(cget(cfg, "objective.region_weights") or {"elastic": 1.0, "plastic": 1.0}) if cfg is not None else {
        "elastic": 1.0, "plastic": 1.0}
    if region_weights:
        w.update({k: float(v) for k, v in region_weights.items()})
    return {k: float(w.get(k, 1.0)) for k in REGIONS}


def curve_error(pair: AlignedPair, region_weights: Mapping[str, float], cfg: Any) -> float:
    """module-boundaries.md §4.6 공개 함수: J_{r,i} = Σ_k w_k e_k + λ_s·s."""
    w = _weights(region_weights, cfg)
    e = region_errors(pair)
    lam = float(cget(cfg, "objective.shortfall_penalty"))
    return float(sum(w[k] * e[k] for k in REGIONS) + lam * pair.shortfall)


def curve_terms(pair: AlignedPair, region_weights: Mapping[str, float], cfg: Any) -> dict[str, float]:
    """J와 구성요소 {J, elastic, plastic, shortfall}."""
    w = _weights(region_weights, cfg)
    e = region_errors(pair)
    lam = float(cget(cfg, "objective.shortfall_penalty"))
    J = float(sum(w[k] * e[k] for k in REGIONS) + lam * pair.shortfall)
    return {"J": J, "elastic": e["elastic"], "plastic": e["plastic"], "shortfall": float(pair.shortfall)}


def scalar_denominator(s_exp: float, cfg: Any, *, baseline: float | None = None) -> float:
    """testspec.md §8 스칼라 J 분모. baseline s₀가 있으면 max(|s_exp − s₀|, floor_rel·|s₀|, scalar_floor)(1.4),
    없으면 max(|s_exp|, scalar_floor)."""
    floor = float(cget(cfg, "objective.scalar_floor")) if cfg is not None else 1e-12
    if baseline is None:
        return max(abs(float(s_exp)), floor)
    rel = float(cget(cfg, "objective.scalar_baseline_floor_rel")) if cfg is not None else 0.01
    return max(abs(float(s_exp) - float(baseline)), rel * abs(float(baseline)), floor)


def scalar_error(s_sim: float, s_exp: float, cfg: Any, *, baseline: float | None = None) -> float:
    """module-boundaries.md §4.6 (1.4) 공개 함수: J_{r,i} = |s_sim − s_exp| / 분모(scalar_denominator)."""
    return abs(float(s_sim) - float(s_exp)) / scalar_denominator(s_exp, cfg, baseline=baseline)


def scalar_at_final_x(x_hist: np.ndarray, s_hist: np.ndarray, x_final: float) -> float | None:
    """(1.4) evaluate_at = final_x: 해석 이력 s(x)를 x_final에서 선형 보간. 해석이 x_final에 못 미치면 None(→ failed_run_J)."""
    x = np.asarray(x_hist, dtype=float)
    s = np.asarray(s_hist, dtype=float)
    ok = np.isfinite(x) & np.isfinite(s)
    x, s = x[ok], s[ok]
    if x.size < 2 or float(np.max(x)) < float(x_final) or float(np.min(x)) > float(x_final):
        return None
    order = np.argsort(x, kind="stable")
    xs, ss = x[order], s[order]
    xu, idx = np.unique(xs, return_index=True)
    return float(np.interp(float(x_final), xu, ss[idx]))


def residual_vector(pair: AlignedPair, region_weights: Mapping[str, float], cfg: Any, scale: float = 1.0) -> np.ndarray:
    """잔차 r_g = √(scale·w_k)·(F_sim − F_exp)/‖F_exp‖_{Ω_k} (testspec.md §9.3). 해석 범위 밖 격자점은 F_sim = 0.

    w_k = 0 인 구간(탄성 단계의 소성 구간)은 제외해 길이를 단계 안에서 고정한다.
    """
    w = _weights(region_weights, cfg)
    parts = []
    for k in REGIONS:
        if w[k] <= 0:
            continue
        m = pair.region == k
        if not np.any(m):
            continue
        fe = pair.f_exp[m]
        den = math.sqrt(float(np.sum(fe * fe))) or 1.0
        fs = np.where(np.isfinite(pair.f_sim[m]), pair.f_sim[m], 0.0)
        parts.append(math.sqrt(scale * w[k]) * (fs - fe) / den)
    return np.concatenate(parts) if parts else np.array([])


def combine_tests(per_test: Sequence[tuple[float, Mapping[str, tuple[float, float]]]]) -> tuple[float, list[float]]:
    """per_test: [(W_t, {response_key: (w_i, mean_r J_{r,i})})] → (J, [J_t])."""
    Jt_list = []
    num = den = 0.0
    for W, resp in per_test:
        sw = sum(w for w, _ in resp.values())
        Jt = sum(w * j for w, j in resp.values()) / sw if sw > 0 else 0.0
        Jt_list.append(Jt)
        num += W * Jt
        den += W
    return (num / den if den > 0 else 0.0), Jt_list
