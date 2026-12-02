"""1.7 H1 후보 규칙: max_slope 맞춤 구간 직선성 검사(반쪽 기울기 비 ρ) + 탐색 영역 축소 반복. 저장소 무수정(몽키패치용)."""
import math
import numpy as np
from matobserver.engine import alignment as AL

cget = AL.cget
PARAMS = {"knee_tol": 0.25, "max_iter": 8, "shrink": 0.5, "enabled": True, "sigma": "mad", "block": 8, "r_max": 1.5}
LAST = {}


def sigma_local(x, y):
    """H2 후보: 2차 차분 MAD. d2 = y[i-1] - 2y[i] + y[i+1] (균일 간격 가정 없음 → 비균일은 선형 보간 잔차), 분산 6σ²(균일)."""
    x = np.asarray(x, float); y = np.asarray(y, float)
    if len(y) < 3:
        return 0.0
    t = (x[1:-1] - x[:-2]) / np.where((x[2:] - x[:-2]) > 0, (x[2:] - x[:-2]), 1.0)
    r = y[1:-1] - ((1 - t) * y[:-2] + t * y[2:])
    s = np.sqrt(1.0 + (1 - t) ** 2 + t ** 2)
    z = r / s
    return 1.4826 * float(np.median(np.abs(z - np.median(z))))


def sigma_block(y, m=None):
    """블록 평균 차분 MAD: 연속 m점 평균 ȳ_b의 이웃 차분 → σ̂_b = √m·1.4826·median(|Δȳ − median Δȳ|)/√2. 블록 < 4개면 0."""
    m = int(m or PARAMS.get("block", 8))
    y = np.asarray(y, float)
    nb = len(y) // m
    if nb < 4:
        return 0.0
    yb = y[: nb * m].reshape(nb, m).mean(axis=1)
    d = np.diff(yb)
    return math.sqrt(m) * 1.4826 * float(np.median(np.abs(d - np.median(d)))) / math.sqrt(2.0)


def noise_ratio(y):
    """R = σ̂_diff/σ̂_block (곡선 전체). 블록 수 < min_blocks면 nan."""
    m = int(PARAMS.get("block", 8))
    if len(y) // m < PARAMS.get("min_blocks", 32):
        return math.nan
    sd = AL.noise_sigma(y); sb = sigma_block(y, m)
    return sd / sb if (sd > 0 and sb > 0) else math.nan


def sigma_auto(y):
    """(σ̂, R, used_block). R = σ̂_diff/σ̂_block. R > r_max 또는 R < 1/r_max면 블록 추정."""
    sd = AL.noise_sigma(y)
    sb = sigma_block(y)
    if sb <= 0 or sd <= 0:
        return sd, math.nan, False
    R = sd / sb
    r = PARAMS.get("r_max", 1.5)
    if R > r or R < 1.0 / r:
        return sb, R, True
    return sd, R, False


def window(x, y, i_end, F_end, cfg):
    x_s = float(x[0]); L_s = float(x[i_end]) - x_s
    frac = float(cget(cfg, "alignment.max_slope_window_frac")); tau = float(cget(cfg, "alignment.max_slope_slope_tol"))
    if i_end < 2:
        sig = 0.0
    elif PARAMS["sigma"] == "mad":
        sig = AL.noise_sigma(y[: i_end + 1])
    elif PARAMS["sigma"] == "block":
        sig = sigma_block(y[: i_end + 1])
    elif PARAMS["sigma"] == "scaled":
        sig = AL.noise_sigma(y[: i_end + 1])
        R = LAST.get("R_all", math.nan)
        if math.isfinite(R) and R > PARAMS["r_max"]:
            sig = sig / R
    else:
        sig, R, used = sigma_auto(y[: i_end + 1])
        LAST["R"] = R; LAST["used_block"] = used
    dx_bar = L_s / i_end if i_end >= 1 else 0.0
    k_sec = F_end / L_s
    w_n = (sig * math.sqrt(12.0 * dx_bar) / (tau * k_sec)) ** (2.0 / 3.0) if (sig > 0 and tau > 0 and k_sec > 0) else 0.0
    cap = 0.25 * L_s
    return float(min(max(frac * L_s, w_n), cap)), float(w_n), bool(w_n > cap)


def fit_region(x, y, F_peak, cfg, i_end, F_end, w_abs=None):
    """AL.max_slope_fit의 ①–④를 탐색 영역 끝 인덱스 i_end·끝 하중 F_end로 일반화(i_end = ih, F_end = 0.5·F_peak면 동일)."""
    nan = AL.MaxSlopeFit(math.nan, math.nan, 0)
    ih = i_end
    x_start, x_half = float(x[0]), float(x[ih])
    span = x_half - x_start
    if not span > 0 or ih < 1:
        return nan
    n = max(10, int(cget(cfg, "alignment.filter.presample_points")))
    band = float(cget(cfg, "alignment.max_slope_band")); ratio = float(cget(cfg, "alignment.contact_force_ratio"))
    if w_abs is None:
        w, w_n, capped = window(x, y, ih, F_end, cfg)
    else:
        w, w_n, capped = float(w_abs), None, False
    u = np.linspace(0.0, span, n)
    yu = np.interp(u + x_start, x[: ih + 1], y[: ih + 1])
    m = max(2, int(round(w / (span / (n - 1)))) + 1)
    if m > n:
        m = n
    c = np.concatenate([[0.0], np.cumsum(u)]); cy = np.concatenate([[0.0], np.cumsum(yu)])
    cxx = np.concatenate([[0.0], np.cumsum(u * u)]); cxy = np.concatenate([[0.0], np.cumsum(u * yu)])
    sx, sy = c[m:] - c[:-m], cy[m:] - cy[:-m]
    sxx, sxy = cxx[m:] - cxx[:-m], cxy[m:] - cxy[:-m]
    den = m * sxx - sx * sx
    with np.errstate(divide="ignore", invalid="ignore"):
        k = np.where(den > 0, (m * sxy - sx * sy) / den, np.nan)
    valid = (sy / m >= ratio * F_peak) & np.isfinite(k)
    if not np.any(valid):
        return AL.MaxSlopeFit(math.nan, math.nan, 0, w=w, w_n=w_n, capped=capped)
    kv = np.where(valid, k, -np.inf)
    j = int(np.argmax(kv)); kmax = float(kv[j])
    if not kmax > 0:
        return AL.MaxSlopeFit(math.nan, math.nan, 0, w=w, w_n=w_n, capped=capped)
    ok = kv >= band * kmax
    lo = j
    while lo - 1 >= 0 and ok[lo - 1]:
        lo -= 1
    hi = j
    while hi + 1 < len(ok) and ok[hi + 1]:
        hi += 1
    half = 0.5 * float(u[m - 1])
    i_first = int(np.argmax(valid))
    x_lo = x_start + float(u[lo]) + (0.0 if lo == i_first else half)
    x_hi = x_start + float(u[hi]) + half
    sel = (x >= x_lo) & (x <= x_hi) & (np.arange(len(x)) <= ih)
    npts = int(np.sum(sel))
    if npts < 2:
        return AL.MaxSlopeFit(math.nan, math.nan, npts, x_lo, x_hi, w, w_n, capped)
    kk, bb = np.polyfit(x[sel], y[sel], 1)
    return AL.MaxSlopeFit(float(kk), float(bb), npts, x_lo, x_hi, w, w_n, capped)


def rho_stat(x, y, fit, i_end):
    """맞춤 구간 원본 점을 중점에서 둘로 나눠 각각 최소제곱 기울기 → ρ = k_b / k_a. 점이 모자라면 nan."""
    if fit.x_fit_lo is None or not math.isfinite(fit.k):
        return math.nan
    idx = np.arange(len(x)) <= i_end
    xm = 0.5 * (fit.x_fit_lo + fit.x_fit_hi)
    a = (x >= fit.x_fit_lo) & (x <= xm) & idx
    b = (x > xm) & (x <= fit.x_fit_hi) & idx
    if a.sum() < 3 or b.sum() < 3:
        return math.nan
    ka = np.polyfit(x[a], y[a], 1)[0]; kb = np.polyfit(x[b], y[b], 1)[0]
    return float(kb / ka) if ka > 0 else math.nan


def fit17(x, y, F_peak, cfg, *, w_abs=None, x_limit=None):
    """반환 (MaxSlopeFit, info). info: n_reduce, rho(최종), rho0(첫 통과), nonlinear(끝까지 미해소), i_end, x_end."""
    nan = AL.MaxSlopeFit(math.nan, math.nan, 0)
    info = {"n_reduce": 0, "rho": math.nan, "rho0": math.nan, "nonlinear": False, "x_end": None}
    if F_peak <= 0 or len(x) < 3:
        return nan, info
    reach = np.nonzero(y >= 0.5 * F_peak)[0]
    if reach.size == 0:
        return nan, info
    i_end = int(reach[0]); F_end = 0.5 * F_peak
    LAST["R_all"] = noise_ratio(y)
    info["R_all"] = LAST["R_all"]
    if x_limit is not None:  # 해석측: 시험측 축소 탐색 끝
        i_lim = int(np.searchsorted(x, x_limit, side="right")) - 1
        if 2 <= i_lim < i_end:
            i_end = i_lim; F_end = float(np.max(y[: i_end + 1]))
    fit = fit_region(x, y, F_peak, cfg, i_end, F_end, w_abs)
    rho = rho_stat(x, y, fit, i_end)
    info["rho0"] = rho
    min_pts = int(cget(cfg, "alignment.min_raw_points"))
    if PARAMS["enabled"] and w_abs is None:
        it = 0
        while math.isfinite(rho) and rho < 1.0 - PARAMS["knee_tol"]:
            if it >= PARAMS["max_iter"]:
                info["nonlinear"] = True
                break
            x_s = float(x[0]); L_s = float(x[i_end]) - x_s
            x_new = min(fit.x_fit_hi + 0.5 * fit.w, x_s + PARAMS["shrink"] * L_s)
            i_new = int(np.searchsorted(x, x_new, side="right")) - 1
            if i_new + 1 < min_pts or i_new >= i_end:
                info["nonlinear"] = True
                break
            i_end = i_new; F_end = float(np.max(y[: i_end + 1]))
            f2 = fit_region(x, y, F_peak, cfg, i_end, F_end, None)
            if not math.isfinite(f2.k):
                info["nonlinear"] = True
                break
            fit = f2
            rho = rho_stat(x, y, fit, i_end)
            it += 1
        info["n_reduce"] = it
    info["rho"] = rho
    info["x_end"] = float(x[i_end])
    info["i_end"] = i_end
    return fit, info
