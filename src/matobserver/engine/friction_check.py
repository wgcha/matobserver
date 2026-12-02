"""마찰 μ 민감도 체크 phase `friction_check` (testspec.md §8.4, plugins.md R12, 1.4).

`elastic` 직후·`plastic` 전. 자기 μ 변수(`_test.{key}.mu`)가 θ에 있는 시험(공유 묶음은 리더 하나로, 묶음 전 시험 케이스를 함께
해석)마다 μ ∈ {μ_lo, μ_hi}(μ_hi는 변수 상한으로 자름) 각 1회 = history 평가 1건(`stage=friction_check`, 예산 포함).
재료는 identify 슬롯 E = elastic 추정 E₁, 소성 변수 = plastic 초기점(탄소성 카드 전체).

지표
    d_t = mean_r ‖F_sim(μ_hi) − F_sim(μ_lo)‖₂,Ω2,r / ‖F_exp‖₂,Ω2,r   (두 해석 모두 범위 안인 Ω2 격자점)
    d_b = mean_r |D(μ_hi) − D(μ_lo)| / max(|D_exp − D₀|, scalar_baseline_floor_rel·D₀)   (배럴링 응답이 있을 때)
    ν_t = mean_r σ̂_r / RMS(y_r),  σ̂_r = 1.4826·median(|Δy − median(Δy)|)/√2  (Ω2 범위 안 1단계 정규화 원본 점)
          (1.7) 그 run의 백색성 비 R > alignment.noise_ratio_max(시험측 정렬 `noise_corrected`)면 σ̂_r ← σ̂_r/R (§5.4)
    τ_t = max(mu_sensitivity_tol_floor, mu_sensitivity_noise_factor·ν_t)
판정: max(d_t, d_b) ≤ τ_t → μ 고정(요청 friction.initial, 없으면 testspec.compression.mu_initial) + `FRICTION_CHECK_FIXED`.
생략: Ω2 = ∅ → μ 고정(no_plastic_region), 체크 해석 실패 → 식별 유지(run_failed), 예산 → 식별 유지(budget).

공개 함수 `run(...)`(module-boundaries.md §4.6 시그니처)는 어댑터로 직접 두 해석을 돌려 같은 지표를 낸다. 엔진은 history·예산
기록을 위해 Evaluator 경로(`run_phase`)를 쓴다(지표 계산 함수는 공통).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from matobserver.core import errors as E
from matobserver.core.types import NeutralMaterial, RunState, SimulationCase, TestData

from . import alignment as AL
from . import objective as OBJ


def _cfg(cfg: Any, key: str, default: Any) -> Any:
    try:
        if key in cfg:
            v = cfg.get(key)
            return default if v is None else v
    except Exception:
        pass
    return default


def run_noise(at: AL.AlignedTest) -> float | None:
    """run 하나의 ν_r = σ̂_r / RMS(y_r) (Ω2 범위 [x_e, X_u] 안 원본 점, 정렬 후 좌표).
    (1.7, testspec.md §8.4·§5.4) 시험측 정렬이 비백색(R > noise_ratio_max)으로 판정한 run이면 σ̂_r ← σ̂_r/R — 판정은
    `prepare_test` 한 곳(`at.noise_corrected`), R ≤ 임계면 1.6과 비트 동일."""
    if not at.ok or at.n_plastic == 0:
        return None
    x, y = np.asarray(at.x), np.asarray(at.y)
    m = (x >= at.x_e) & (x <= at.X_u)
    yy = y[m]
    if yy.size < 3:
        return None
    dy = np.diff(yy)
    sig = 1.4826 * float(np.median(np.abs(dy - np.median(dy)))) / math.sqrt(2.0)
    if at.noise_corrected and at.noise_ratio:
        sig = sig / float(at.noise_ratio)
    rms = math.sqrt(float(np.mean(yy * yy)))
    return sig / rms if rms > 0 else None


def noise_level(ats: Sequence[AL.AlignedTest]) -> float:
    v = [n for n in (run_noise(a) for a in ats) if n is not None]
    return float(np.mean(v)) if v else 0.0


def force_distance(pairs: Sequence[tuple[AL.AlignedPair, AL.AlignedPair]]) -> float | None:
    """d_t: run별 (μ_lo 쌍, μ_hi 쌍) — 같은 시험 격자."""
    ds = []
    for lo, hi in pairs:
        m = (lo.region == "plastic") & np.isfinite(lo.f_sim) & np.isfinite(hi.f_sim)
        if not np.any(m):
            continue
        den = math.sqrt(float(np.sum(lo.f_exp[m] ** 2)))
        if den <= 0:
            continue
        ds.append(math.sqrt(float(np.sum((hi.f_sim[m] - lo.f_sim[m]) ** 2))) / den)
    return float(np.mean(ds)) if ds else None


def barrel_distance(vals: Sequence[tuple[float | None, float | None, float, float]], cfg: Any) -> float | None:
    """d_b: run별 (D(μ_lo), D(μ_hi), D_exp, D₀)."""
    rel = float(_cfg(cfg, "objective.scalar_baseline_floor_rel", 0.01))
    out = []
    for dlo, dhi, dexp, d0 in vals:
        if dlo is None or dhi is None:
            continue
        out.append(abs(dhi - dlo) / max(abs(dexp - d0), rel * abs(d0), 1e-300))
    return float(np.mean(out)) if out else None


def decide(d_force: float | None, d_barrel: float | None, nu: float, cfg: Any, prefix: str = "testspec.compression"
           ) -> tuple[float, str]:
    floor = float(_cfg(cfg, f"{prefix}.mu_sensitivity_tol_floor", 0.005))
    fac = float(_cfg(cfg, f"{prefix}.mu_sensitivity_noise_factor", 3.0))
    tau = max(floor, fac * nu)
    d = max(v for v in (d_force, d_barrel, 0.0) if v is not None)
    return tau, ("fixed_insensitive" if d <= tau else "identify")


def record(mu_values, d_force, d_barrel, nu, tau, decision, reason=None) -> dict[str, Any]:
    return {"mu_values": [float(v) for v in mu_values], "d_force": d_force, "d_barrel": d_barrel,
            "noise_level": (float(nu) if nu is not None else None), "tol": (float(tau) if tau is not None else None),
            "decision": decision, "reason": reason}


# ======================================================================================
# 엔진 phase (Evaluator 경로)
# ======================================================================================
def check_targets(prep: Any) -> list[Any]:
    """체크 대상 시험(리더): 자기 μ 변수가 θ 공간에 있는 시험."""
    names = set(prep.space.names())
    return [tc for tc in prep.tests if tc.share_from is None and f"_test.{tc.key}.mu" in names]


def bundle(prep: Any, leader: Any) -> list[Any]:
    return [leader] + [tc for tc in prep.tests if tc.share_from == leader.key]


def mu_fixed_value(tc: Any, cfg: Any) -> float:
    fr = dict(tc.friction or {})
    if fr.get("initial") is not None:
        return float(fr["initial"])
    return float(_cfg(cfg, f"testspec.{tc.spec_name}.mu_initial", 0.1))


def run_phase(prep: Any, ev: Any, services: Any, theta: dict[str, float], *, budget_ok: bool,
              warnings: list[dict[str, Any]]) -> tuple[dict[str, float], int]:
    """체크 실행. 반환 (고정할 θ 이름 → 값, 사용 평가 수). prep.friction_checks에 시험별 기록."""
    cfg = services.config
    fixed: dict[str, float] = {}
    used = 0
    for lead in check_targets(prep):
        mname = f"_test.{lead.key}.mu"
        spec_p = next(p for p in prep.space.params if p.name == mname)
        grp = bundle(prep, lead)
        mv = [float(v) for v in _cfg(cfg, f"testspec.{lead.spec_name}.mu_check_values", [0.0, 0.3])][:2]
        mu_lo, mu_hi = mv[0], min(mv[1], float(spec_p.upper))
        ats = [rc.aligned.get(r.response_key) for t in grp for rc in t.runs for r in t.responses[:1]
               if r.kind == "curve" and rc.aligned.get(r.response_key) is not None]
        ats = [a for a in ats if a is not None and a.ok]
        if not ats or all(a.n_plastic == 0 for a in ats):
            v = mu_fixed_value(lead, cfg)
            fixed[mname] = v
            prep.friction_checks[lead.key] = record([mu_lo, mu_hi], None, None, None, None, "skipped",
                                                    "no_plastic_region")
            prep.friction_checks[lead.key]["fixed_value"] = v
            warnings.append({"code": E.FRICTION_CHECK_SKIPPED, "message": "μ 민감도 체크 생략(소성 구간 없음) — μ 고정",
                             "test_key": lead.key, "context": {"reason": "no_plastic_region"}})
            continue
        if not budget_ok:
            prep.friction_checks[lead.key] = record([mu_lo, mu_hi], None, None, None, None, "skipped", "budget")
            warnings.append({"code": E.FRICTION_CHECK_SKIPPED, "message": "μ 민감도 체크 생략(예산) — 식별 유지",
                             "test_key": lead.key, "context": {"reason": "budget"}})
            continue
        services.progress("friction_check", test_key=lead.key)
        keys = [t.key for t in grp]
        recs = []
        for mu in (mu_lo, mu_hi):
            th = {**theta, mname: mu}
            rec = ev.evaluate(th, "friction_check", elastic_only=False, history_stage="friction_check", only_tests=keys)
            ev.finish(rec, is_best=False)
            used += 1
            recs.append(rec)
        failed = any(not r.valid for r in recs)
        nu = noise_level(ats)
        if failed:
            prep.friction_checks[lead.key] = record([mu_lo, mu_hi], None, None, nu, None, "skipped", "run_failed")
            warnings.append({"code": E.FRICTION_CHECK_SKIPPED, "message": "μ 민감도 체크 생략(체크 해석 실패) — 식별 유지",
                             "test_key": lead.key, "context": {"reason": "run_failed"}})
            continue
        pp = []
        bv = []
        for t in grp:
            fk = next((r.response_key for r in t.responses if r.kind == "curve"), None)
            bk = next((r for r in t.responses if r.kind == "scalar"), None)
            for rc in t.runs:
                lo = recs[0].pairs.get((rc.run.run_id, fk))
                hi = recs[1].pairs.get((rc.run.run_id, fk))
                if lo is not None and hi is not None:
                    pp.append((lo, hi))
                if bk is not None:
                    s = {r["run_id"]: r for r in recs[0].per_scalar if r["response_key"] == bk.response_key}
                    s2 = {r["run_id"]: r for r in recs[1].per_scalar if r["response_key"] == bk.response_key}
                    if rc.run.run_id in s and rc.run.run_id in s2:
                        a, b = s[rc.run.run_id], s2[rc.run.run_id]
                        bv.append((a["s_sim"], b["s_sim"], float(a["s_exp"]),
                                   float(a["s_baseline"] if a["s_baseline"] is not None else a["s_exp"])))
        d_f = force_distance(pp)
        d_b = barrel_distance(bv, cfg) if bv else None
        tau, decision = decide(d_f, d_b, nu, cfg, f"testspec.{lead.spec_name}")
        prep.friction_checks[lead.key] = record([mu_lo, mu_hi], d_f, d_b, nu, tau, decision, None)
        prep.friction_checks[lead.key]["eval_indices"] = [r.eval_index for r in recs]
        if decision == "fixed_insensitive":
            v = mu_fixed_value(lead, cfg)
            fixed[mname] = v
            prep.friction_checks[lead.key]["fixed_value"] = v
            warnings.append({"code": E.FRICTION_CHECK_FIXED,
                             "message": f"μ 민감도 max(d_t, d_b) = {max(x for x in (d_f, d_b, 0.0) if x is not None):.3g} "
                                        f"≤ τ = {tau:.3g}: μ = {v} 고정",
                             "test_key": lead.key})
    return fixed, used


# ======================================================================================
# 공개 함수 (module-boundaries.md §4.6)
# ======================================================================================
def run(test_key: str, cases: Sequence[SimulationCase], materials: Mapping[str, NeutralMaterial],
        exp: Sequence[TestData], adapter: Any, cfg: Any, services: Any) -> Mapping[str, Any]:
    """μ_lo·μ_hi로 그 시험 케이스를 직접 해석해 result.md §4.1 `friction.check`를 돌려준다(history 기록 없음).

    exp[i]는 cases에 순서대로 대응한다(케이스가 1개면 모든 run이 그 케이스). 응답 = 케이스 첫 곡선 응답."""
    mv = [float(v) for v in _cfg(cfg, "testspec.compression.mu_check_values", [0.0, 0.3])][:2]
    if not cases:
        return record(mv, None, None, None, None, "skipped", "no_plastic_region")
    resp = next(r for r in cases[0].responses if r.kind == "curve")
    ats = [AL.prepare_test(d.x, d.y, resp, cfg, compliance_m_per_n=d.compliance_m_per_n,
                           x_cap=(d.meta or {}).get("x_limit_m")) for d in exp]
    if not any(a.ok and a.n_plastic for a in ats):
        return record(mv, None, None, None, None, "skipped", "no_plastic_region")
    curves: dict[float, list[Any]] = {}
    for mu in mv:
        out = []
        for i, case in enumerate(cases):
            from dataclasses import replace as _r

            c2 = _r(case, params_si={**dict(case.params_si), "fric": mu})
            wd = Path(services.workdir("friction_check", test_key, f"mu_{mu:g}", case.case_id))
            pr = adapter.prepare(c2, materials, wd)
            st = adapter.run(pr, 1, float(_cfg(cfg, "solver.run_timeout_s", 3600)), services.cancel)
            if st.state != RunState.NORMAL:
                return record(mv, None, None, noise_level(ats), None, "skipped", "run_failed")
            out.append(adapter.extract(pr, st))
        curves[mu] = out
    pairs = []
    for i, at in enumerate(ats):
        if not at.ok:
            continue
        ci = i if len(cases) == len(ats) else 0
        lo = AL.align_sim(at, curves[mv[0]][ci].curves.get(resp.response_key), cfg)
        hi = AL.align_sim(at, curves[mv[1]][ci].curves.get(resp.response_key), cfg)
        pairs.append((lo, hi))
    nu = noise_level(ats)
    d_f = force_distance(pairs)
    tau, decision = decide(d_f, None, nu, cfg)
    return record(mv, d_f, None, nu, tau, decision, None)


__all__ = ["run", "run_phase", "force_distance", "barrel_distance", "noise_level", "decide", "OBJ"]
