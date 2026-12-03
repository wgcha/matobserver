"""G2-압축 확장 픽스처 (설계 검토 H1·H2, 「즉시 보완 묶음 C」) — 금속형 재료·LTTB 축약 경로.

G2-압축 기본 픽스처(`cmp_g2`, `compression/g2_compression.json`)는 폴리머형(σy/E ≈ 1.8%)·균일 격자 i.i.d. 잡음만 다룬다.
여기서는 같은 대리모델·같은 잡음 모델(가산 N(0, (level·max|F|)²), F[0] = 0)로

* 재료: ``polymer``(G2 픽스처 그대로) · ``metal``(E 70 GPa, Swift 500 MPa·0.01·0.2 → σy/E ≈ 0.28%, O-26 픽스처와 같은 값)
* 곡선 경로: ``uniform``(균일 5000점에 잡음 — 기존 G2 경로) · ``lttb``(원시 20000점에 잡음 → LTTB 5000점. MatNexus
  `/curve`가 주는 축약 곡선과 같은 종류) · ``raw``(원시 20000점 그대로 — `/source` 경로)

조합을 만든다. `align_metrics`는 정렬 단계(시험측 `prepare_test`, `toe_method = max_slope`, 기본 설정 — 1.7 §5.2 직선성
검사·탐색 영역 축소와 §5.4 R 보정 포함)의 k₀·x₀·σ̂·창 폭·경고를, `run_ident`는 O-23과 같은 구성(μ 고정 0.1, h₀/D₀ = 1.0,
`mat024_table`)의 전체 식별 결과를 돌려준다.

LTTB(Largest-Triangle-Three-Buckets, Steinarsson 2013)는 공개 알고리즘을 여기서 독립 구현한 것이다.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np

import cmp_g2 as G
import mo_cmp_doubles as CD
import mo_optim_doubles as D
from matobserver.core.config import load_config
from matobserver.engine import alignment as AL
from matobserver.engine import run_calibration

MATERIALS: dict[str, dict[str, Any]] = {
    "polymer": {"E": G.MAT["E"], "swift": tuple(G.MAT["swift"]), "nu": G.MAT["nu"], "rho": G.MAT["rho"]},
    "metal": {"E": 70.0e9, "swift": (500.0e6, 0.01, 0.2), "nu": 0.33, "rho": 2700.0},
}
D0 = float(G.F["cylinder"]["D0"])
HD = 1.0
MU = 0.1
N_OUT = int(G.RAW_POINTS)  # MatNexus curve_max_points 기본 5000
N_RAW = 20000
SEEDS = (1, 2, 3, 4, 5)
PATHS = ("uniform", "lttb", "raw")


def yield_ratio(material: str) -> float:
    """σy/E (Swift 초기 항복 K·ε0ⁿ)."""
    m = MATERIALS[material]
    K, e0, n = m["swift"]
    return K * e0**n / m["E"]


def lttb(x, y, n_out: int) -> tuple[np.ndarray, np.ndarray]:
    """Largest-Triangle-Three-Buckets 축약. 첫·끝 점은 유지하고 가운데를 n_out − 2개 버킷으로 나눠, 버킷마다
    (직전 선택점, 후보, 다음 버킷 평균)이 이루는 삼각형 넓이가 최대인 점을 고른다."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    n = len(x)
    if n_out < 3 or n <= n_out:
        return x.copy(), y.copy()
    edges = (1 + np.arange(n_out - 1) * (n - 2) / (n_out - 2)).astype(int)  # 버킷 b = [edges[b], edges[b+1])
    edges[-1] = n - 1
    keep = np.empty(n_out, dtype=int)
    keep[0], keep[-1] = 0, n - 1
    a = 0
    for b in range(n_out - 2):
        lo, hi = edges[b], edges[b + 1]
        if b + 2 < n_out - 1:
            nlo, nhi = edges[b + 1], edges[b + 2]
            cx, cy = x[nlo:nhi].mean(), y[nlo:nhi].mean()
        else:
            cx, cy = x[-1], y[-1]
        area = np.abs((x[a] - cx) * (y[lo:hi] - y[a]) - (x[a] - x[lo:hi]) * (cy - y[a]))
        a = lo + int(np.argmax(area))
        keep[b + 1] = a
    return x[keep], y[keep]


def make_curve(material: str, strain_max: float, noise: float, seed: int, path: str = "uniform") -> dict[str, Any]:
    """가상 압축 시험 곡선. 반환 x·F(식별 입력), sigma(가한 잡음 표준편차 [N]), k_ref = E·A₀/h₀, x_yield(항복 변위)."""
    if path not in PATHS:
        raise ValueError(path)
    m = MATERIALS[material]
    h0 = HD * D0
    n = N_OUT if path == "uniform" else N_RAW
    x, F, _, _, ep_end = CD.cmp_curve(E=m["E"], swift_p=m["swift"], D0=D0, h0=h0, mu=MU, strain_max=strain_max,
                                      noise=0.0, seed=seed, C=0.0, n=n)
    sigma = noise * float(np.max(np.abs(F)))
    if noise > 0:  # cmp_curve와 같은 잡음 모델(점 수만 원시 격자 기준)
        F = F + np.random.default_rng(seed).normal(0.0, sigma, F.shape)
        F[0] = 0.0
    if path == "lttb":
        x, F = lttb(x, F, N_OUT)
    return {"x": x, "F": F, "sigma": sigma, "k_ref": m["E"] * math.pi * D0**2 / 4.0 / h0,
            "x_yield": yield_ratio(material) * h0, "h0": h0, "eps_p_end": ep_end, "material": material}


def _cfg(overrides: dict[str, Any] | None = None):
    return load_config().with_overrides({"alignment.toe_method": "max_slope", **dict(overrides or {})})


def align_metrics(material: str, strain_max: float, noise: float, seed: int, path: str = "uniform",
                  overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """정렬 단계만(시험측 `prepare_test`, 기본 설정 + `overrides`): k₀ 오차(E·A₀/h₀ 대비), x₀/항복 변위, σ̂/σ(처음 탐색 영역
    [x_s, x_half] — `sigma_ratio`는 §5.4 R 보정 후, `sigma_ratio_raw`는 보정 전), 창 폭 w/항복 변위(`w_over_xy` = 최종 영역,
    `w0_over_xy` = 처음 영역 — 직선성 검사가 없으면 쓰였을 폭), 상한 걸림(최종 영역), 이슈·경고 코드, 축소 횟수·ρ·R."""
    c = make_curve(material, strain_max, noise, seed, path)
    cfg = _cfg(overrides)
    at = AL.prepare_test(c["x"], c["F"], None, cfg)
    nm = AL.normalize(c["x"], c["F"], cfg, is_test=True)
    Fp = float(np.max(nm.y))
    ih = int(np.argmax(nm.y >= 0.5 * Fp))
    div = float(at.noise_ratio) if at.noise_corrected else None
    w0, _, _ = AL.max_slope_window(nm.x, nm.y, ih, Fp, cfg, noise_div=div)
    sig_raw = AL.noise_sigma(nm.y[: ih + 1])
    sig = sig_raw / div if div else sig_raw
    k0 = at.k0 if at.k0 is not None else math.nan
    codes = [w.code for w in at.warnings]
    xy = c["x_yield"]
    return {"k0_err": k0 / c["k_ref"] - 1.0, "x0_over_xy": at.x0 / xy,
            "sigma_ratio": (sig / c["sigma"]) if c["sigma"] > 0 else math.nan,
            "sigma_ratio_raw": (sig_raw / c["sigma"]) if c["sigma"] > 0 else math.nan,
            "w_over_xy": (at.x_toe_window_m or math.nan) / xy, "w0_over_xy": w0 / xy,
            "capped": "ALIGN_TOE_WINDOW_CAPPED" in codes, "issues": [i.code for i in at.issues], "warnings": codes,
            "reductions": at.toe_search_reductions, "rho": at.toe_fit_rho, "noise_ratio": at.noise_ratio,
            "x_srch_over_xy": (at.x_toe_search_hi / xy) if at.x_toe_search_hi is not None else math.nan,
            "x0": at.x0, "k0": k0, "w": at.x_toe_window_m, "x_fit_hi": at.x_toe_fit_hi}


@G.with_root
def run_ident(material: str, strain_max: float, noise: float, seed: int, path: str = "uniform", *, root=None,
              model: str = "mat024_table", budget: int = 160, cfg=None) -> dict[str, Any]:
    """O-23 구성(μ 고정, 배럴링 없음, 기본 설정)의 전체 식별. E·테이블 오차, J/J(참값), 경고 코드.
    (1.8) `cfg` = 잡 설정 덮어쓰기(`engine.elastic_method` — O-41 (f)·O-42 (d) direct·femu 매개변수화)."""
    root = Path(root)
    m = MATERIALS[material]
    c = make_curve(material, strain_max, noise, seed, path)
    run = CD.cmp_run("t1r", c["x"], c["F"], dims={"height": c["h0"], "diameter": D0})
    man = CD.cmp_manifest(model="axisym", compliance=None, barrel=False)
    t = CD.cmp_test("t1", [run], man, {"kind": "cylinder"}, store_dir=root, friction={"mode": "fixed", "value": MU})
    ref = D.reference(nu=m["nu"], rho=m["rho"])
    slot = {"slot": "body", "role": "identify", "material_model": model, "reference": ref}
    if model == "mat024_table":
        slot["options"] = dict(G.TABLE_OPTS)
    spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}), solver=("surrogate_compression", {}),
                       max_evaluations=budget)
    svc = G._svc(root, cfg)
    res = run_calibration(spec, svc)
    s = res["slots"][0]
    truth = D.make_spec([t], [{"slot": "body", "role": "identify", "material_model": "mat024_coeff", "reference": ref}],
                        solver=("surrogate_compression", {}))
    K, e0, n = m["swift"]
    J_true = G.j_true(truth, svc, {"body.E": m["E"], "body.K": K, "body.eps0": e0, "body.n": n})
    return {"E_err": s["card_blocks"]["elastic"]["youngs_modulus"] / m["E"] - 1.0,
            "tab_err": G.table_err(s, m["swift"]), "J": res["metadata"]["residuals"]["J"], "J_true": J_true,
            "codes": sorted({w["code"] for w in res["metadata"]["warnings"]}),
            "valid_ep": (s.get("valid_range") or {}).get("max_plastic_strain")}
