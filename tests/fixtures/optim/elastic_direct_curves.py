"""(1.8) 탄성 직접 산정 시험 픽스처 — 합성 곡선과 독립 구현(module-boundaries.md O-52, testspec.md §8.9).

합성 곡선 (ε, σ) — 변형률·응력(SI), ε 증가 순:

* `linear`: σ = E·ε
* `sharp_knee`: 이선형 σ = E·ε (ε ≤ ε_y), σ_y + H·(ε − ε_y)
* `gentle_knee`: 매끄러운 꺾임 σ = E·u/(1 + (E·u/σ_y)^k)^(1/k) (k가 작을수록 완만, u = ε)
* `toe`: 앞 ε_t 구간이 2차(기울기 0 → E)인 토우 + 그 뒤 직선(선택: `gentle_knee`와 같은 꺾임). u = ε²/(2ε_t) (ε ≤ ε_t),
  ε − ε_t/2 (ε > ε_t)

잡음은 σ에 N(0, (noise·max σ)²)을 더한다(시드 고정). 변위–하중 (x, F) 역변환(정렬 파이프라인을 거치는 시험용):
굽힘 공학 변환 ε_f = 6hs/L², σ_f = 3FL/(2bh²)의 역, 압축 진·로그 변환 ε = ln λ, σ = F/(A₀λ^(2ν)), λ = h₀/(h₀ − x)의 역.
같은 식의 정변환(`bend_conv`·`cmp_conv`)은 TestSpec 변환(plugins.md §4.5.1)이 생기기 전 시험 대역이다.

독립 구현 — 엔진 모듈을 import하지 않고 파이썬 루프·`math.fsum`·`statistics.median`으로 계약 식을 다시 쓴 것
(O-52 (b)(d)(f) 대조, 허용 1e-12): `ref_fit`(회귀·SE·ρ_E), `ref_noise_sigma`(§5.4 σ̂_d), `ref_prop_limit`(§8.9.6
`prop_limit` ①–⑤), `ref_first_reach`·`ref_stress_band`(5점 연속 도달), `ref_test_mean`(§8.9.9 se_t), `ref_combine`(역분산).
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence

import numpy as np


# --------------------------------------------------------------------------------------
# 합성 곡선
# --------------------------------------------------------------------------------------
def _noisy(sig: np.ndarray, noise: float, seed: int) -> np.ndarray:
    if noise <= 0:
        return sig
    rng = np.random.default_rng(seed)
    return sig + rng.normal(0.0, noise * float(np.max(np.abs(sig))), size=len(sig))


def _knee(lin: np.ndarray, sig_y: float | None, k: float) -> np.ndarray:
    if sig_y is None:
        return lin
    return lin / (1.0 + (np.abs(lin) / sig_y) ** k) ** (1.0 / k)


def linear(n: int = 400, E: float = 2.5e9, eps_max: float = 0.01, *, noise: float = 0.0, seed: int = 1
           ) -> tuple[np.ndarray, np.ndarray]:
    e = np.linspace(eps_max / n, eps_max, n)
    return e, _noisy(E * e, noise, seed)


def sharp_knee(n: int = 400, E: float = 2.5e9, eps_y: float = 0.01, H: float = 2.5e7, eps_max: float = 0.04, *,
               noise: float = 0.0, seed: int = 1) -> tuple[np.ndarray, np.ndarray]:
    e = np.linspace(eps_max / n, eps_max, n)
    s = np.where(e <= eps_y, E * e, E * eps_y + H * (e - eps_y))
    return e, _noisy(s, noise, seed)


def gentle_knee(n: int = 400, E: float = 2.5e9, sig_y: float = 3.0e7, k: float = 3.0, eps_max: float = 0.04, *,
                noise: float = 0.0, seed: int = 1) -> tuple[np.ndarray, np.ndarray]:
    e = np.linspace(eps_max / n, eps_max, n)
    return e, _noisy(_knee(E * e, sig_y, k), noise, seed)


def toe(n: int = 400, E: float = 2.5e9, eps_t: float = 0.002, eps_max: float = 0.04, *, sig_y: float | None = 3.0e7,
        k: float = 8.0, noise: float = 0.0, seed: int = 1) -> tuple[np.ndarray, np.ndarray]:
    e = np.linspace(eps_max / n, eps_max, n)
    u = np.where(e <= eps_t, e * e / (2.0 * eps_t), e - 0.5 * eps_t)
    return e, _noisy(_knee(E * u, sig_y, k), noise, seed)


# --------------------------------------------------------------------------------------
# 변위–하중 변환 (정·역)
# --------------------------------------------------------------------------------------
BEND_DIMS = {"width": 0.010, "thickness": 0.004, "span": 0.064}  # L/h = 16
CMP_DIMS = {"height": 0.010, "diameter": 0.010}


def bend_conv(x: np.ndarray, F: np.ndarray, d: dict[str, float] = BEND_DIMS) -> tuple[np.ndarray, np.ndarray]:
    b, h, L = d["width"], d["thickness"], d["span"]
    return 6.0 * h * np.asarray(x) / L**2, 3.0 * np.asarray(F) * L / (2.0 * b * h**2)


def bend_xF(eps: np.ndarray, sig: np.ndarray, d: dict[str, float] = BEND_DIMS) -> tuple[np.ndarray, np.ndarray]:
    b, h, L = d["width"], d["thickness"], d["span"]
    return np.asarray(eps) * L**2 / (6.0 * h), np.asarray(sig) * 2.0 * b * h**2 / (3.0 * L)


def cmp_conv(x: np.ndarray, F: np.ndarray, d: dict[str, float] = CMP_DIMS, nu: float = 0.5
             ) -> tuple[np.ndarray, np.ndarray]:
    h0 = d["height"]
    A0 = math.pi * d["diameter"] ** 2 / 4.0
    lam = h0 / (h0 - np.asarray(x))
    return np.log(lam), np.asarray(F) / (A0 * lam ** (2.0 * nu))


def cmp_xF(eps: np.ndarray, sig: np.ndarray, d: dict[str, float] = CMP_DIMS, nu: float = 0.5
           ) -> tuple[np.ndarray, np.ndarray]:
    h0 = d["height"]
    A0 = math.pi * d["diameter"] ** 2 / 4.0
    lam = np.exp(np.asarray(eps))
    return h0 * (1.0 - 1.0 / lam), np.asarray(sig) * A0 * lam ** (2.0 * nu)


# --------------------------------------------------------------------------------------
# 독립 구현
# --------------------------------------------------------------------------------------
def _ref_line(e: Sequence[float], s: Sequence[float]) -> tuple[float, float, float]:
    n = len(e)
    em = math.fsum(e) / n
    sm = math.fsum(s) / n
    sxx = math.fsum((a - em) ** 2 for a in e)
    sxy = math.fsum((a - em) * (b - sm) for a, b in zip(e, s))
    E = sxy / sxx
    return E, sm - E * em, sxx


def ref_rho(e: Sequence[float], s: Sequence[float]) -> float | None:
    """반쪽 기울기 비(뒤/앞), 중점 = (ε_min + ε_max)/2, 앞 = ε ≤ 중점."""
    mid = (min(e) + max(e)) / 2.0
    fe = [a for a in e if a <= mid]
    fs = [b for a, b in zip(e, s) if a <= mid]
    be = [a for a in e if a > mid]
    bs = [b for a, b in zip(e, s) if a > mid]
    if len(fe) < 3 or len(be) < 3:
        return None
    ka = _ref_line(fe, fs)[0]
    kb = _ref_line(be, bs)[0]
    if not ka > 0:
        return None
    return kb / ka


def ref_fit(e: Sequence[float], s: Sequence[float]) -> tuple[float, float, float, float | None]:
    """(E, c, SE, ρ_E) — testspec.md §8.9.8 식 그대로."""
    e = [float(v) for v in e]
    s = [float(v) for v in s]
    E, c, sxx = _ref_line(e, s)
    ssr = math.fsum((b - (E * a + c)) ** 2 for a, b in zip(e, s))
    se = math.sqrt(ssr / (len(e) - 2) / sxx)
    return E, c, se, ref_rho(e, s)


def ref_noise_sigma(y: Sequence[float]) -> float:
    """§5.4 σ̂_d = 1.4826·median(|ΔY − median(ΔY)|)/√2."""
    d = [float(y[i + 1]) - float(y[i]) for i in range(len(y) - 1)]
    if not d:
        return 0.0
    med = statistics.median(d)
    return 1.4826 * statistics.median([abs(v - med) for v in d]) / math.sqrt(2.0)


def ref_prop_limit(e: Sequence[float], s: Sequence[float], start: Sequence[bool], *, d: float = 0.01,
                   a: float = 0.1, b: float = 0.8, iterations: int = 2, divisor: float | None = None,
                   sigma_ref: str = "current") -> dict:
    """§8.9.6 `prop_limit` ①–⑤를 루프로 다시 쓴 것. 반환 {mask, eps_pl, sig_pl, m, sigma_noise, iterations}.

    `sigma_ref`: ③ σ_ref를 그 반복의 현재 직선으로(`current` — 구현 해석) 또는 ① 시작 직선 E⁽⁰⁾·c⁽⁰⁾로(`initial` — 대조용
    다른 해석) 계산한다."""
    e = [float(v) for v in e]
    s = [float(v) for v in s]
    n = len(e)
    se_ = [e[i] for i in range(n) if start[i]]
    ss_ = [s[i] for i in range(n) if start[i]]
    E, c, _ = _ref_line(se_, ss_)
    E0, c0 = E, c
    eps_s = max(se_)
    res: dict = {"mask": list(start), "iterations": 0}
    for it in range(iterations):
        i_s = next(i for i in range(n) if e[i] >= eps_s)
        cnt = sum(1 for v in e if v <= 2.0 * eps_s)
        sn = ref_noise_sigma(s[: min(n, max(10, cnt))])
        if divisor is not None:
            sn /= divisor
        upper = max(5, (n - i_s) // 4)
        ref = (E if sigma_ref == "current" else E0) * e[i_s] + (c if sigma_ref == "current" else c0)
        m = 5 if sn == 0 else min(max(5, math.ceil((3.0 * sn / (d * ref)) ** 2)), upper)
        j = n - 1
        for i in range(max(i_s, m - 1), n):
            rbar = math.fsum(s[q] - (E * e[q] + c) for q in range(i - m + 1, i + 1)) / m
            if rbar < -d * (E * e[i] + c):
                j = i
                break
        eps_pl, sig_pl = e[j], s[j]
        mask = [(a * sig_pl <= s[i] <= b * sig_pl) and e[i] <= eps_pl for i in range(n)]
        res = {"mask": mask, "eps_pl": eps_pl, "sig_pl": sig_pl, "m": m, "sigma_noise": sn, "iterations": it + 1}
        we = [e[i] for i in range(n) if mask[i]]
        ws = [s[i] for i in range(n) if mask[i]]
        if len(we) < 2:
            break
        E, c, _ = _ref_line(we, ws)
        eps_s = max(we)
    return res


def ref_first_reach(v: Sequence[float], thr: float, run: int = 5) -> int | None:
    n = len(v)
    for i in range(n - run + 1):
        if all(v[q] >= thr for q in range(i, i + run)):
            return i
    for i in range(n):
        if v[i] >= thr:
            return i
    return None


def ref_stress_band(s: Sequence[float], a: float = 0.1, b: float = 0.4) -> list[bool]:
    s = [float(v) for v in s]
    ip = max(range(len(s)), key=lambda i: (s[i], -i))
    peak = s[ip]
    rising = s[: ip + 1]
    lo = ref_first_reach(rising, a * peak)
    lo = 0 if lo is None else lo
    hi = ref_first_reach(rising[lo:], b * peak)  # 위 경계는 아래 경계 점부터
    hi = ip if hi is None else lo + hi
    return [lo <= i <= hi for i in range(len(s))]


def ref_test_mean(E: Sequence[float], SE: Sequence[float]) -> tuple[float, float]:
    """§8.9.9 E_t = mean, se_t² = max(Σ SE²/n², s_t²/n)(n ≥ 2일 때만 둘째 항)."""
    n = len(E)
    Et = math.fsum(E) / n
    v = math.fsum(x * x for x in SE) / (n * n)
    if n >= 2:
        s2 = math.fsum((x - Et) ** 2 for x in E) / (n - 1)
        v = max(v, s2 / n)
    return Et, math.sqrt(v)


def ref_combine(pairs: Sequence[tuple[float, float]]) -> float:
    """역분산 가중 평균 Σ(E/se²)/Σ(1/se²)."""
    return math.fsum(E / (se * se) for E, se in pairs) / math.fsum(1.0 / (se * se) for _E, se in pairs)
