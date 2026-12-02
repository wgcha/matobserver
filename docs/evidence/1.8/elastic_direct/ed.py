"""직접(해석식) E 산정 후보 — 엔진 정렬 결과(AlignedTest: 1단계 정규화·컴플라이언스 보정·3단계 원점 이동 후 원본 점)에서
응력–변형률로 바꿔 창 안 최소제곱 기울기를 E로 낸다. 저장소 무수정(읽기 전용 import).

압축(원기둥/각기둥, 크로스헤드·압축계 L_b = h0):
  공칭  ε = x'/h0, σ = F/A0                                  (ISO 604·ASTM D695 정의)
  진·로그 ε = ln(h0/(h0 − x')), σ = F/A, A = A0·(h0/(h0 − x'))^(2ν)   (탄성 포아송 단면; ν=0.5면 체적 보존)
굽힘(3점, 크로스헤드 보정 후 처짐 s):
  ε_f = 6hs/L², σ_f = 3FL/(2bh²)                             (ISO 178·ASTM D790)
  전단 보정(Timoshenko, κ = 5/6): E = E_f·(1 + 2.4(1+ν)(h/L)²)

창 규칙(각각 함수):
  iso      : ε ∈ [5e-4, 2.5e-3] 회귀(ISO 604/178 코드 구간, 회귀 허용)
  k0       : 현행 3단계 k₀ 환산(초기값 힌트 E0와 같음)
  band     : 3단계 맞춤 구간(압축 max_slope 대역 끝 x_toe_fit_hi까지, 굽힘 force_window [0.1,0.4]·F_peak) 점, 하한 σ ≥ 0.1·σ(끝)
  pl(r)    : 비례한도 추정 σ_pl(1% 선 이탈, 잡음 평활) → σ ∈ [0.1, r]·σ_pl 회귀, 1회 재추정
  prec(s,r): ISO 창에서 시작해 상한을 키우며 SE(E)/E ≤ s가 되는 가장 작은 창, 상한 r·σ_pl
  oracle(f): ε ∈ [0.1, f]·ε_y(참값) — 창 폭 대 정밀도 기준선
"""
from __future__ import annotations

import math
import numpy as np

from matobserver.engine import alignment as AL


def _reg(e, s):
    """σ = E ε + c 최소제곱. 반환 (E, c, SE(E), n)."""
    n = len(e)
    if n < 3:
        return math.nan, math.nan, math.nan, n
    A = np.vstack([e, np.ones_like(e)]).T
    coef, res, *_ = np.linalg.lstsq(A, s, rcond=None)
    E, c = float(coef[0]), float(coef[1])
    r = s - (E * e + c)
    dof = max(n - 2, 1)
    s2 = float(r @ r) / dof
    sxx = float(np.sum((e - e.mean()) ** 2))
    se = math.sqrt(s2 / sxx) if sxx > 0 else math.nan
    return E, c, se, n


# ---------------------------------------------------------------- 변환
def cmp_ss(at, dims, nu, measure="true"):
    x, F = np.asarray(at.x), np.asarray(at.y)
    m = x > 0
    x, F = x[m], F[m]
    h0 = float(dims["height"])
    if "diameter" in dims:
        A0 = math.pi * float(dims["diameter"]) ** 2 / 4.0
    else:
        A0 = float(dims["width"]) * float(dims["thickness"])
    if measure == "eng":
        return x / h0, F / A0
    lam = h0 / (h0 - x)
    return np.log(lam), F / (A0 * lam ** (2.0 * nu))


def bend_ss(at, dims):
    x, F = np.asarray(at.x), np.asarray(at.y)
    m = x > 0
    x, F = x[m], F[m]
    b, h, L = float(dims["width"]), float(dims["thickness"]), float(dims["span"])
    return 6.0 * h * x / L**2, 3.0 * F * L / (2.0 * b * h**2)


def shear_factor(dims, nu):
    h, L = float(dims["thickness"]), float(dims["span"])
    return 1.0 + 2.4 * (1.0 + nu) * (h / L) ** 2


# ---------------------------------------------------------------- 창 규칙
def w_iso(e, s, lo=5e-4, hi=2.5e-3):
    m = (e >= lo) & (e <= hi)
    return _reg(e[m], s[m]) + ((lo, hi),)


def w_mask(e, s, m):
    r = _reg(e[m], s[m])
    lo_hi = (float(e[m].min()), float(e[m].max())) if np.any(m) else (math.nan, math.nan)
    return r + (lo_hi,)


def anchor_mask(at, e, s, kind):
    """3단계 맞춤 구간 점(원점 이동 후). 압축: x' ≤ x_toe_fit_hi, σ ≥ 0.1·σ(끝). 굽힘: F ∈ [lo, hi]·F_peak, 피크 이전."""
    x = np.asarray(at.x)
    x = x[x > 0]
    if kind == "cmp" and at.x_toe_fit_hi is not None:
        m = x <= float(at.x_toe_fit_hi)
        if np.any(m):
            s_end = float(np.max(s[m]))
            m &= s >= 0.1 * s_end
        return m
    F = np.asarray(at.y)[np.asarray(at.x) > 0]
    ip = int(np.argmax(F))
    idx = np.arange(len(F))
    return (F >= 0.10 * at.F_peak) & (F <= 0.40 * at.F_peak) & (idx <= ip)


def prop_limit(e, s, E, c, start_e, dev=0.01):
    """비례한도 추정: start_e 이후 평활 잔차가 −dev·(Eε+c)보다 처음 아래로 가는 ε. 평활 창 m은 잡음 σ̂에서
    평균 표준오차 ≤ dev·σ/3 이 되게(최소 5점). 반환 (ε_pl, σ_pl, m)."""
    r = s - (E * e + c)
    sig = AL.noise_sigma(s[: max(10, int(np.searchsorted(e, 2 * start_e)))])
    i0 = int(np.searchsorted(e, start_e))
    if i0 >= len(e) - 5:
        return float(e[-1]), float(s[-1]), 0
    ref = max(float(E * e[i0] + c), 1e-30)
    m = int(min(max(5, math.ceil((3.0 * sig / (dev * ref)) ** 2)), max(5, (len(e) - i0) // 4)))
    k = np.ones(m) / m
    rs = np.convolve(r, k, mode="same")
    line = E * e + c
    bad = np.nonzero((np.arange(len(e)) >= i0) & (rs < -dev * line))[0]
    if bad.size == 0:
        return float(e[-1]), float(s[-1]), m
    j = int(bad[0])
    return float(e[j]), float(s[j]), m


def w_pl(at, e, s, kind, r=0.8, lo=0.1, dev=0.01, iters=2):
    m0 = anchor_mask(at, e, s, kind)
    E, c, se, n = _reg(e[m0], s[m0])
    start = float(e[m0].max()) if np.any(m0) else float(e[len(e) // 10])
    out = None
    for _ in range(iters):
        e_pl, s_pl, mm = prop_limit(e, s, E, c, start, dev)
        m = (s >= lo * s_pl) & (s <= r * s_pl) & (e <= e_pl)
        E2, c2, se2, n2 = _reg(e[m], s[m])
        if not math.isfinite(E2):
            break
        out = (E2, c2, se2, n2, (float(e[m].min()), float(e[m].max())), e_pl, s_pl)
        E, c = E2, c2
        start = float(e[m].max())
    return out


def w_prec(at, e, s, kind, target=0.0025, r=0.8, e_lo=5e-4, e_hi0=2.5e-3, dev=0.01):
    """ISO 창 [e_lo, e_hi0]에서 시작, SE/E ≤ target이 될 때까지 상한을 키움(상한 r·σ_pl). 반환 + 'capped'."""
    pl = w_pl(at, e, s, kind, r=r, dev=dev)
    if pl is None:
        return None
    s_pl = pl[6]
    e_cap = float(np.max(e[s <= r * s_pl])) if np.any(s <= r * s_pl) else e_hi0
    hi = min(e_hi0, e_cap)
    grid = np.unique(np.concatenate([[hi], np.geomspace(max(hi, 1e-6), max(e_cap, hi), 25)]))
    best = None
    for h in grid:
        m = (e >= e_lo) & (e <= h)
        E, c, se, n = _reg(e[m], s[m])
        if not math.isfinite(E):
            continue
        best = (E, c, se, n, (e_lo, float(h)), False)
        if se / abs(E) <= target:
            return best
    return best[:5] + (True,) if best else None


def w_oracle(e, s, e_y, f=0.9, lo=0.1):
    m = (e >= lo * e_y) & (e <= f * e_y)
    return _reg(e[m], s[m])


def prop_limit_back(e, s, E, c, start_e, dev=0.01):
    """후행(backward) 평활: 창 (i−m, i] 평균 잔차 < −dev·선 이 처음인 i. 꺾임보다 늦게(≤ m점) 잡힌다."""
    r = s - (E * e + c)
    sig = AL.noise_sigma(s[: max(10, int(np.searchsorted(e, 2 * start_e)))])
    i0 = int(np.searchsorted(e, start_e))
    if i0 >= len(e) - 5:
        return float(e[-1]), float(s[-1]), 0
    ref = max(float(E * e[i0] + c), 1e-30)
    m = int(min(max(5, math.ceil((3.0 * sig / (dev * ref)) ** 2)), max(5, (len(e) - i0) // 4)))
    cs = np.concatenate([[0.0], np.cumsum(r)])
    rb = np.full(len(e), np.nan)
    rb[m - 1:] = (cs[m:] - cs[:-m]) / m
    line = E * e + c
    bad = np.nonzero((np.arange(len(e)) >= i0) & (rb < -dev * line))[0]
    if bad.size == 0:
        return float(e[-1]), float(s[-1]), m
    j = int(bad[0])
    return float(e[j]), float(s[j]), m


def knee_bilinear(e, s, e_lo, e_hi, n_cand=200):
    """연속 2직선 맞춤(σ = c + E·min(ε,k) + H·max(ε−k,0))의 SSE 최소 꺾임 k. 반환 (k, σ(k), E, H)."""
    m = (e >= e_lo) & (e <= e_hi)
    ee, ss = e[m], s[m]
    if len(ee) < 8:
        return math.nan, math.nan, math.nan, math.nan
    cands = np.unique(np.quantile(ee[2:-2], np.linspace(0.05, 0.95, n_cand)))
    best = (math.inf, None)
    for k in cands:
        A = np.vstack([np.ones_like(ee), np.minimum(ee, k), np.maximum(ee - k, 0.0)]).T
        coef, *_ = np.linalg.lstsq(A, ss, rcond=None)
        rr = ss - A @ coef
        sse = float(rr @ rr)
        if sse < best[0]:
            best = (sse, (float(k), float(coef[0] + coef[1] * k), float(coef[1]), float(coef[2])))
    return best[1]


def w_knee(at, e, s, kind, r=0.8, lo=0.1, span=2.0):
    """비례한도 = 2직선 꺾임(탐색 ε ∈ [0, span·ε(맞춤 구간 끝)]). 창 σ ∈ [lo, r]·σ_k, ε ≤ ε_k."""
    m0 = anchor_mask(at, e, s, kind)
    e_end = float(e[m0].max()) if np.any(m0) else float(np.median(e))
    k, sk, Ek, Hk = knee_bilinear(e, s, 0.0, span * e_end)
    if not math.isfinite(k):
        return None
    m = (s >= lo * sk) & (s <= r * sk) & (e <= k)
    E2, c2, se2, n2 = _reg(e[m], s[m])
    return (E2, c2, se2, n2, (float(e[m].min()), float(e[m].max())), k, sk)


def w_plb(at, e, s, kind, r=0.8, lo=0.1, dev=0.01, iters=2):
    m0 = anchor_mask(at, e, s, kind)
    E, c, se, n = _reg(e[m0], s[m0])
    start = float(e[m0].max()) if np.any(m0) else float(e[len(e) // 10])
    out = None
    for _ in range(iters):
        e_pl, s_pl, mm = prop_limit_back(e, s, E, c, start, dev)
        m = (s >= lo * s_pl) & (s <= r * s_pl) & (e <= e_pl)
        E2, c2, se2, n2 = _reg(e[m], s[m])
        if not math.isfinite(E2):
            break
        out = (E2, c2, se2, n2, (float(e[m].min()), float(e[m].max())), e_pl, s_pl)
        E, c = E2, c2
        start = float(e[m].max())
    return out


def w_hybrid(at, e, s, kind, r=0.8, lo=0.1, dev=0.01):
    """압축 권장 후보: 3단계 맞춤 구간(대역) 점 ∩ σ ≤ r·σ_pl(후행 평활 1% 이탈). σ_pl을 못 찾으면 대역 그대로."""
    m0 = anchor_mask(at, e, s, kind)
    if not np.any(m0):
        return None
    p = w_plb(at, e, s, kind, r=r, lo=lo, dev=dev)
    m = m0.copy()
    if p is not None and math.isfinite(p[6]):
        m &= s <= r * p[6]
    if int(np.sum(m)) < 5:
        m = m0
    E2, c2, se2, n2 = _reg(e[m], s[m])
    return (E2, c2, se2, n2, (float(e[m].min()), float(e[m].max())), int(np.sum(m0)), int(np.sum(m)))


def curvature_t(e, s):
    """2차 맞춤 σ = c + Eε + qε²의 q t-통계량(음수 = 오목 = 항복 혼입)."""
    n = len(e)
    if n < 6:
        return 0.0
    u = (e - e.mean()) / (e.std() or 1.0)
    A = np.vstack([np.ones_like(u), u, u * u]).T
    coef, *_ = np.linalg.lstsq(A, s, rcond=None)
    r = s - A @ coef
    s2 = float(r @ r) / max(n - 3, 1)
    cov = s2 * np.linalg.inv(A.T @ A)
    return float(coef[2] / math.sqrt(cov[2, 2])) if cov[2, 2] > 0 else 0.0


def w_trim(e, s, m0, t_crit=3.0, drop=0.1, min_frac=0.3, min_pts=10):
    """시작 창 m0에서 2차 항이 유의하게 오목(t < −t_crit)인 동안 상단(ε 큰 쪽) drop 비율씩 잘라낸다.
    하한: 처음 폭의 min_frac 또는 min_pts점. 반환 (E, c, SE, n, (lo,hi), t_final, trims)."""
    idx = np.nonzero(m0)[0]
    if idx.size < min_pts:
        return None
    lo_e = float(e[idx[0]])
    hi_e = float(e[idx[-1]])
    span0 = hi_e - lo_e
    trims = 0
    while True:
        m = m0 & (e <= hi_e)
        t = curvature_t(e[m], s[m])
        if t >= -t_crit:
            break
        new_hi = hi_e - drop * (hi_e - lo_e)
        if (new_hi - lo_e) < min_frac * span0 or int(np.sum(m0 & (e <= new_hi))) < min_pts:
            break
        hi_e = new_hi
        trims += 1
    m = m0 & (e <= hi_e)
    E, c, se, n = _reg(e[m], s[m])
    return (E, c, se, n, (lo_e, hi_e), t, trims)


def bend_start_mask(at, e, s, hi=0.6, lo=0.1):
    F = np.asarray(at.y)[np.asarray(at.x) > 0]
    ip = int(np.argmax(F))
    idx = np.arange(len(F))
    return (F >= lo * at.F_peak) & (F <= hi * at.F_peak) & (idx <= ip)
