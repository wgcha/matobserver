"""식별성 사전 점검·사후 진단 (testspec.md §9.2·§9.3, result.md §4.5). 수치 부분은 순수 함수.

사후 진단의 상대 표준편차는 격자점 잔차 독립 가정에 따른 **하한 추정**이다(`relative_stdev_is_lower_bound: true`).
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

from matobserver.core import errors as E
from matobserver.core.hashing import sha256_json


def _layer(l: Any) -> list[Any]:
    if isinstance(l, Mapping):
        return [str(l.get("slot")), float(l.get("thickness", 0.0))]
    a, b = l
    return [str(a), float(b)]


def config_signature(test: Mapping[str, Any]) -> str:
    """시험 구성 해시: 레시피·노출 파라미터·형상·stack_axis (testspec.md §9.2 n_cfg)."""
    g = dict(test.get("geometry") or {})
    return sha256_json({
        "recipe": test.get("recipe_ref"),
        "params": {k: float(v) for k, v in sorted((test.get("params_si") or {}).items())},
        "geometry": {"kind": g.get("kind"), "dimensions": {k: float(v) for k, v in sorted((g.get("dimensions") or {}).items())
                                                           if isinstance(v, (int, float))},
                     "layers": [_layer(l) for l in (g.get("layers") or [])],
                     "stp": str(g.get("stp_path") or g.get("file_id") or "")},
        "stack_axis": g.get("stack_axis", "z"),
        **({"test_type": test["test_type"]} if test.get("test_type") else {}),  # (1.4) 시험 종류가 다르면 다른 구성
    })


def precheck(n_elastic: int, n_plastic: int, config_sigs: Sequence[str], n_points_plastic: int, cfg: Any, *,
             n_plastic_slots: int = 0) -> dict[str, Any]:
    """result.md §4.5 precheck. verdict: ok | warn | underdetermined.
    (1.4) 모드 B: 소성 슬롯 수 k_p > n_cfg도 underdetermined (testspec.md §8.6·§9.2)."""
    n_cfg = len(set(config_sigs))
    codes: list[str] = []
    verdict = "ok"
    if n_elastic > n_cfg or n_plastic_slots > n_cfg:
        codes.append(E.IDENTIFIABILITY_UNDERDETERMINED)
        verdict = "underdetermined"
    mpp = float(cfg.get("identifiability.min_points_per_param")) if cfg is not None else 5.0
    if n_plastic > 0 and n_plastic > n_points_plastic / max(mpp, 1e-12):
        codes.append(E.IDENTIFIABILITY_LOW_DATA)
        if verdict == "ok":
            verdict = "warn"
    return {"n_params": {"elastic": int(n_elastic), "plastic": int(n_plastic)}, "n_configs": int(n_cfg),
            "n_points_plastic": int(n_points_plastic), "verdict": verdict, "codes": codes,
            "n_plastic_slots": int(n_plastic_slots)}


def posterior(names: Sequence[str], S: np.ndarray, r: np.ndarray, cfg: Any, *, stage: str,
              evaluations: int) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """S: 상대 야코비안 (n_res × n_p) = ∂r/∂ln θ. r: θ*의 잔차. → (post_fit 원소, flags, recommendations)."""
    S = np.asarray(S, dtype=float)
    r = np.asarray(r, dtype=float)
    n_res, n_p = S.shape
    sens = np.linalg.norm(S, axis=0)
    F = S.T @ S
    dof = max(n_res - n_p, 1)
    sigma2 = float(r @ r) / dof
    try:
        cond = float(np.linalg.cond(F)) if n_p else 1.0
    except np.linalg.LinAlgError:  # pragma: no cover
        cond = math.inf
    Finv = np.linalg.pinv(F) if n_p else np.zeros((0, 0))
    cov = sigma2 * Finv
    d = np.sqrt(np.maximum(np.diag(cov), 0.0))
    with np.errstate(divide="ignore", invalid="ignore"):
        corr = cov / np.outer(d, d)
    corr = np.where(np.isfinite(corr), corr, 0.0)
    np.fill_diagonal(corr, 1.0)
    corr = np.clip(corr, -1.0, 1.0)
    corr_thr = float(cfg.get("identifiability.corr_threshold"))
    min_s = float(cfg.get("identifiability.min_sensitivity"))
    max_c = float(cfg.get("identifiability.max_condition"))
    flags: list[dict[str, Any]] = []
    recs: list[dict[str, Any]] = []
    for i in range(n_p):
        for j in range(i + 1, n_p):
            if abs(corr[i, j]) > corr_thr:
                flags.append({"code": E.HIGH_CORRELATION, "stage": stage, "params": [names[i], names[j]],
                              "value": float(corr[i, j])})
                low = names[i] if sens[i] < sens[j] else names[j]
                if not any(rc["param"] == low and rc["reason"] == E.HIGH_CORRELATION for rc in recs):
                    recs.append({"action": "fix_param", "param": low, "reason": E.HIGH_CORRELATION})
    for i in range(n_p):
        if sens[i] < min_s:
            flags.append({"code": E.INSENSITIVE_PARAM, "stage": stage, "params": [names[i]], "value": float(sens[i])})
            recs.append({"action": "fix_param", "param": names[i], "reason": E.INSENSITIVE_PARAM})
    if math.isfinite(cond) and cond > max_c or not math.isfinite(cond):
        flags.append({"code": E.ILL_CONDITIONED, "stage": stage, "params": list(names),
                      "value": float(cond) if math.isfinite(cond) else 1e308})
    entry = {
        "stage": stage,
        "params": list(names),
        "normalized_sensitivity": {n: float(s) for n, s in zip(names, sens)},
        "correlation": [[float(v) for v in row] for row in corr],
        "relative_stdev": {n: float(v) for n, v in zip(names, d)},
        "relative_stdev_is_lower_bound": True,
        "condition_number": float(cond) if math.isfinite(cond) else 1e308,
        "evaluations": int(evaluations),
    }
    return entry, flags, recs


def _cfgv(cfg: Any, key: str, default: float) -> float:
    try:
        if key in cfg:
            return float(cfg.get(key))
    except Exception:
        pass
    return default


def vif(R: np.ndarray, j: int) -> float:
    """VIF_j = (R⁻¹)_jj (다중 상관, testspec.md §9.3). 특이하면 pinv, 1 미만은 1로."""
    R = np.asarray(R, dtype=float)
    try:
        inv = np.linalg.inv(R)
    except np.linalg.LinAlgError:
        inv = np.linalg.pinv(R)
    v = float(inv[j, j])
    if not math.isfinite(v):
        return 1e308
    return max(v, 1.0)


def friction_diagnostics(names: Sequence[str], corr: Sequence[Sequence[float]], cfg: Any, *, stage: str,
                         barrel_tests: set[str] | None = None
                         ) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]] | None:
    """(1.4) μ–경화 상관 진단: 쌍별 |corr(μ, 재료 소성 변수)| > friction_corr_threshold 또는 R²_μ = 1 − 1/VIF_μ >
    friction_vif_r2_threshold → `FRICTION_HARDENING_CORRELATION` + 권고(add_barrel_diameter·add_aspect_ratio·fix_friction).
    μ 변수가 없으면 None. μ가 여럿이면 가장 나쁜 것을 entry로(플래그는 각각)."""
    R = np.asarray(corr, dtype=float)
    mus = [i for i, n in enumerate(names) if n.startswith("_test.") and n.endswith(".mu")]
    if not mus or R.size == 0:
        return None
    c_thr = _cfgv(cfg, "identifiability.friction_corr_threshold", 0.9)
    r2_thr = _cfgv(cfg, "identifiability.friction_vif_r2_threshold", 0.95)
    mat_pl = [i for i, n in enumerate(names) if not n.startswith("_test.") and not n.endswith(".E")]
    flags: list[dict[str, Any]] = []
    recs: list[dict[str, Any]] = []
    entries = []
    for i in mus:
        cs = [abs(float(R[i, j])) for j in mat_pl]
        mx = max(cs) if cs else 0.0
        jmax = mat_pl[int(np.argmax(cs))] if cs else None
        v = vif(R, i) if len(names) > 1 else 1.0
        r2 = 1.0 - 1.0 / v
        e = {"param": names[i], "max_abs_corr": float(mx), "vif": float(min(v, 1e308)), "r2": float(r2)}
        entries.append(e)
        if mx > c_thr or r2 > r2_thr:
            flags.append({"code": E.FRICTION_HARDENING_CORRELATION, "stage": stage,
                          "params": [names[i]] + ([names[jmax]] if jmax is not None else []),
                          "value": float(max(mx, r2))})
            tkey = names[i].split(".")[1]
            if tkey not in (barrel_tests or set()):
                recs.append({"action": "add_barrel_diameter", "param": names[i], "reason": E.FRICTION_HARDENING_CORRELATION})
            recs.append({"action": "add_aspect_ratio", "param": names[i], "reason": E.FRICTION_HARDENING_CORRELATION})
            recs.append({"action": "fix_friction", "param": names[i], "reason": E.FRICTION_HARDENING_CORRELATION})
    worst = max(entries, key=lambda e: max(e["max_abs_corr"], e["r2"]))
    return worst, flags, recs
