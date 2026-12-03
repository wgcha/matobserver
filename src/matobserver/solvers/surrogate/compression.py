"""`surrogate_compression` SolverAdapter — 압축 대리모델 (plugins.md §4.2.1, 1.4, Impl-Optim).

LS-DYNA 없이 G2-압축(module-boundaries.md §5.3 O-22–O-28·O-37)을 통과시키기 위한 해석적 기준 구현. 물리 보정 모델이
아니다(Siebel형 평균 압력 보정 + 배럴링 근사, G3-6). 굽힘 케이스(`case.manifest.test_type == "bending"`)는 같은 패키지
`beam.py`를 쓰는 `surrogate_beam` 경로를 그대로 탄다(같은 소유자 패키지 import 예외, module-boundaries.md §1).

변위 δ ∈ [0, mo_dend·disp_scale] (SI, 슬롯 재료 = NeutralMaterial 테이블 선형 보간 + 마지막 기울기 외삽):

    h = h₀ − δ,  ε = ln(h₀/h)                         (진변형률, 균일)
    εp: E·(ε − εp) = σ_f(εp)  (σ < σ_y면 εp = 0),  σ = E·(ε − εp)
    A = A₀·h₀/h,  d_u = sqrt(4A/π)
    μ_eff = μ / (1 + μ/μ_s),  φ = εp / (εp + ε_t)
    F = σ·A·(1 + μ_eff·φ·d_u/(3h))
    D_max = d_u·(1 + c_b·μ_eff·(d_u/h)·εp)            (cylinder만)

(1.8) 탄성 운동학 선언(`ELASTIC_KINEMATICS`, plugins.md §4.2.1) = (`incompressible`, false, false): 탄성 구간도 체적 보존
단면(A = A₀·h₀/h)이고 εp = 0이면 φ = 0이라 마찰 항이 없다 — 탄성 구간 하중은 μ와 무관(계약 S20: μ 0·0.1·0.3 무잡음 곡선이
탄성 구간에서 비트 동일). `Uniaxial.plastic_strain`은 탄성 구간에서 ε − (E·ε)/E 반올림 잔차(≈1e-18)를 남겨 항복 직전 점에서
μ에 따라 1 ulp 달라질 수 있으므로, φ는 탄성 구간(`Uniaxial.elastic_mask` — 층상은 모든 층이 탄성)에서 정확히 0으로 둔다
(소성 구간의 φ·F와 반환 `eps_p`·배럴 지름은 그대로). 엔진은 이 선언대로 직접 산정 보정(ν_k = 0.5, K_fric = 1)을 고른다
(testspec.md §8.9.7).

층상(계약 해석, 반환 보고): stack z(직렬)는 층들이 같은 「무마찰 하중」 P = σ_i·A_i 를 받고 δ = Σ δ_i, 마찰 보정 계수는
전체 h = Σh_i, A = A₀·H₀/h, 두께 가중 평균 εp로 F = P·(1 + μ_eff·φ·d_u/(3h)). stack y(병렬)는 같은 ε에서
P = Σ σ_i·A₀_i·e^ε, φ는 면적 가중 평균 εp.

형상(case.specimen_mesh): 축대칭 cylinder D₀ = 2·x_max, h₀ = y 범위(체적이 원기둥과 다르면 frustum → IncompatibleCase).
3D box: eighth W = 2·x_max, T = 2·y_max, h₀ = 2·z_max / quarter W = 2·x_max, T = 2·y_max, h₀ = z 범위 / none 각 범위.
layered_box는 파트별 바운딩 박스(z 범위가 다르면 stack z, y 범위가 다르면 stack y). stp → IncompatibleCase.
"""

from __future__ import annotations

import json
import math
from dataclasses import fields
from pathlib import Path
from typing import Any, ClassVar, Literal, Mapping

import numpy as np

from matobserver.core import errors as _errors
from matobserver.core.errors import IncompatibleMaterial, IncompatibleOverride
from matobserver.core.types import (
    CurveData,
    Extracted,
    NeutralMaterial,
    PreparedRun,
    RunOverrides,
    RunState,
    RunStatus,
    SimulationCase,
    SolverCapabilities,
)
from matobserver.core.units import UNIT_SYSTEM

from .adapter import CASE_FILE, ELASTIC_KINEMATICS, MAX_POINTS, RESULT_FILE, SurrogateBeamAdapter, _dump, _plain
from .beam import Uniaxial
from .kfile import part_bboxes

from .adapter import IncompatibleCase  # noqa: E402  (core.errors.IncompatibleCase, 1.4)

EXTRACTORS = frozenset({"rcforc_resultant", "nodout_disp", "nodout_rel_disp", "nodout_radial_max", "field_max",
                        "field_percentile", "time"})
DEFAULTS = {"sticking_mu": 0.5, "friction_ramp_strain": 0.002, "barrel_coeff": 0.25, "n_steps": 400}


def _caps(**kw: Any) -> SolverCapabilities:
    have = {f.name for f in fields(SolverCapabilities)}
    base = {k: v for k, v in kw.items() if k in have}
    extra = {k: v for k, v in kw.items() if k not in have}
    if not extra:
        return SolverCapabilities(**base)
    from dataclasses import dataclass, field

    ns: dict[str, Any] = {"__annotations__": {k: Any for k in extra}, "__module__": SolverCapabilities.__module__,
                          "__qualname__": SolverCapabilities.__qualname__}
    for k, v in extra.items():
        ns[k] = field(default=v)
    sub = dataclass(frozen=True)(type("SolverCapabilities", (SolverCapabilities,), ns))
    return sub(**kw)


def _extracted(**kw: Any) -> Extracted:
    have = {f.name for f in fields(Extracted)}
    if all(k in have for k in kw):
        return Extracted(**kw)
    fp = kw.pop("field_percentile", {})
    ex = Extracted(**kw)
    object.__setattr__(ex, "field_percentile", fp)  # core 1.4 반영 전: 속성으로만 싣는다(getattr로 읽힘)
    return ex


# ======================================================================================
# 물리
# ======================================================================================
def mu_eff(mu: float, mu_s: float) -> float:
    mu = max(float(mu), 0.0)
    return mu / (1.0 + mu / mu_s) if mu_s > 0 else mu


def compress_uniform(uni: Uniaxial, h0: float, A0: float, delta: np.ndarray, mu: float, *, kind: str = "cylinder",
                     sticking_mu: float = 0.5, ramp: float = 0.002, barrel_coeff: float = 0.25) -> dict[str, np.ndarray]:
    """단일 재료 균일 압축(§4.2.1 식 그대로). 반환 {F, D, eps_p, eps, sigma, d_u, h}."""
    d = np.asarray(delta, dtype=float)
    h = h0 - d
    eps = np.log(h0 / h)
    sig = uni.stress(eps)
    ep = uni.plastic_strain(eps)
    A = A0 * h0 / h
    du = np.sqrt(4.0 * A / math.pi)
    me = mu_eff(mu, sticking_mu)
    phi = np.where(uni.elastic_mask(eps), 0.0, ep / (ep + ramp))  # (1.8) 탄성 구간 φ = 0 정확히(S20 — μ와 비트 무관)
    F = sig * A * (1.0 + me * phi * du / (3.0 * h))
    D = du * (1.0 + barrel_coeff * me * (du / h) * ep) if kind == "cylinder" else np.full_like(d, np.nan)
    return {"F": F, "D": D, "eps_p": ep, "eps": eps, "sigma": sig, "d_u": du, "h": h}


def compress_layers(layers: list[tuple[str, float, float]], unis: Mapping[str, Uniaxial], stack: str, delta: np.ndarray,
                    mu: float, *, sticking_mu: float = 0.5, ramp: float = 0.002,
                    n_grid: int = 4000) -> dict[str, Any]:
    """층상 압축. layers = [(slot, h0_i, A0_i)], stack ∈ {z(직렬), y(병렬)}. 반환 {F, eps_p_max{slot}, eps_p_avg}."""
    d = np.asarray(delta, dtype=float)
    me = mu_eff(mu, sticking_mu)
    if stack == "y":
        h0 = layers[0][1]
        h = h0 - d
        eps = np.log(h0 / h)
        P = np.zeros_like(d)
        A_tot0 = sum(a for _, _, a in layers)
        ep_avg = np.zeros_like(d)
        el = np.ones(d.shape, dtype=bool)  # (1.8) 모든 층이 탄성인 점
        epm: dict[str, float] = {}
        for s, _, a in layers:
            u = unis[s]
            P = P + u.stress(eps) * a * h0 / h
            ep = u.plastic_strain(eps)
            ep_avg = ep_avg + ep * a / A_tot0
            el &= u.elastic_mask(eps)
            epm[s] = max(epm.get(s, 0.0), float(np.max(ep)) if ep.size else 0.0)
        A = A_tot0 * h0 / h
        du = np.sqrt(4.0 * A / math.pi)
        phi = np.where(el, 0.0, ep_avg / (ep_avg + ramp))
        return {"F": P * (1.0 + me * phi * du / (3.0 * h)), "eps_p_max": epm, "eps_p_final": epm}
    # 직렬: 무마찰 하중 P 격자 → 층별 ε_i(P) 역보간
    H0 = sum(h for _, h, _ in layers)
    A0 = layers[0][2]
    dmax = float(np.max(d)) if d.size else 0.0
    e_hi = max(1.0, 2.0 * math.log(H0 / max(H0 - dmax, 1e-9 * H0)))
    egrid = np.linspace(0.0, e_hi, n_grid)
    gfun = {}
    for s, h0i, a in layers:
        g = unis[s].stress(egrid) * a * np.exp(egrid)
        gfun[s] = np.maximum.accumulate(g + 1e-300 * np.arange(len(g)))
    Pmax = min(float(g[-1]) for g in gfun.values())
    Pg = np.linspace(0.0, Pmax, n_grid)
    dg = np.zeros_like(Pg)
    ep_w = np.zeros_like(Pg)
    el = np.ones(Pg.shape, dtype=bool)  # (1.8) 모든 층이 탄성인 격자점
    eps_i = {}
    for s, h0i, a in layers:
        ei = np.interp(Pg, gfun[s], egrid)
        eps_i[s] = ei
        dg = dg + h0i * (1.0 - np.exp(-ei))
        ep_w = ep_w + h0i * unis[s].plastic_strain(ei) / H0
        el &= unis[s].elastic_mask(ei)
    h = H0 - dg
    A = A0 * H0 / h
    du = np.sqrt(4.0 * A / math.pi)
    phi = np.where(el, 0.0, ep_w / (ep_w + ramp))
    Fg = Pg * (1.0 + me * phi * du / (3.0 * h))
    F = np.interp(d, dg, Fg)
    epm = {}
    for s, _, _ in layers:
        e_end = float(np.interp(dmax, dg, eps_i[s]))
        epm[s] = max(epm.get(s, 0.0), float(unis[s].plastic_strain(np.array([e_end]))[0]))
    return {"F": F, "eps_p_max": epm, "eps_p_final": epm}


# ======================================================================================
# 어댑터
# ======================================================================================
class SurrogateCompressionAdapter(SurrogateBeamAdapter):
    name: ClassVar[str] = "surrogate_compression"
    version: ClassVar[str] = "1.1.0"  # (1.8) MINOR: capabilities().elastic_kinematics 선언

    def __init__(self, options: Mapping[str, Any] | None = None) -> None:
        super().__init__(options)
        for k, v in DEFAULTS.items():
            self.options.setdefault(k, v)

    def capabilities(self) -> SolverCapabilities:
        return _caps(analysis_modes=frozenset({"implicit", "explicit"}), extractors=EXTRACTORS,
                     material_keywords=frozenset({"MAT_001", "MAT_024"}), extension_keys=frozenset(),
                     unit_system=UNIT_SYSTEM, supports_overrides=False, card_format=None,
                     model_dimensions=frozenset({"3d", "axisym"}), material_families=frozenset({"j2_plasticity"}),
                     elastic_kinematics=ELASTIC_KINEMATICS)

    def solver_version(self) -> str | None:
        return f"surrogate_compression {self.version}"

    @staticmethod
    def _is_bending(case: SimulationCase) -> bool:
        return str((case.manifest or {}).get("test_type", "")) == "bending"

    # ---- 형상 ----
    def _geometry(self, case: SimulationCase) -> dict[str, Any]:
        mesh = case.specimen_mesh
        sym = str(mesh.symmetry or "none")
        md = getattr(mesh, "model_dimension", None) or ("axisym" if sym == "axisym" else "3d")
        (x0, y0, z0), (x1, y1, z1) = mesh.bbox_m
        pid_slot = {int(p): b.slot for b in case.slots for p in b.part_ids}
        slot0 = case.slots[0].slot if case.slots else "body"
        if md == "axisym":
            D0, h0 = 2.0 * float(x1), float(y1) - float(y0)
            vref = float(mesh.reference_volume_m3 or 0.0)
            vcyl = math.pi * D0**2 / 4.0 * h0
            if vref > 0 and abs(vref - vcyl) / vcyl > 1e-3:
                raise IncompatibleCase("surrogate_compression: axisymmetric non-cylinder (frustum) is not supported")
            return {"kind": "cylinder", "stack": "z", "layers": [[slot0, h0, math.pi * D0**2 / 4.0]], "D0": D0, "h0": h0}
        sx = 2.0 if sym in ("quarter", "eighth") else 1.0
        sy = 2.0 if sym in ("half", "quarter", "eighth") else 1.0
        sz = 2.0 if sym == "eighth" else 1.0
        try:
            bb = part_bboxes(Path(mesh.mesh_path))
        except Exception:
            bb = {}
        parts = [(pid_slot[p], b) for p, b in sorted(bb.items()) if p in pid_slot]
        if mesh.symmetry == "none" and (case.manifest.get("specimen") or {}).get("element", {}).get("topology") in (
                "tet4", "tet10"):
            raise IncompatibleCase("surrogate_compression: stp geometry is not supported")
        W = (x1 - x0) if sx == 1.0 else 2.0 * x1
        T = (y1 - y0) if sy == 1.0 else 2.0 * y1
        H = (z1 - z0) if sz == 1.0 else 2.0 * z1
        if len({s for s, _ in parts}) <= 1:
            return {"kind": "box", "stack": "z", "layers": [[parts[0][0] if parts else slot0, H, W * T]], "h0": H}
        zr = {round(b[4], 12) for _, b in parts} | {round(b[5], 12) for _, b in parts}
        if len(zr) > 2:  # z 범위가 다름 → 직렬
            layers = [[s, (b[5] - b[4]) * sz, W * T] for s, b in sorted(parts, key=lambda t: t[1][4])]
            return {"kind": "layered_box", "stack": "z", "layers": layers, "h0": H}
        layers = [[s, H, W * (b[3] - b[2]) * sy] for s, b in sorted(parts, key=lambda t: t[1][2])]
        return {"kind": "layered_box", "stack": "y", "layers": layers, "h0": H}

    # ---- 준비 ----
    def prepare(self, case: SimulationCase, materials: Mapping[str, NeutralMaterial], workdir: Path,
                mode: Literal["implicit", "explicit"] | None = None,
                overrides: RunOverrides | None = None) -> PreparedRun:
        self._check_case(case, materials)
        if self._is_bending(case):
            if overrides is not None:
                raise IncompatibleOverride("surrogate_compression: RunOverrides unsupported (supports_overrides=False)")
            return super().prepare(case, materials, workdir, mode, overrides)
        workdir = Path(workdir)
        workdir.mkdir(parents=True, exist_ok=True)
        if overrides is not None:
            raise IncompatibleOverride("surrogate_compression: RunOverrides unsupported (supports_overrides=False)")
        for slot, m in materials.items():
            if set(m.extensions):
                raise IncompatibleMaterial(f"surrogate_compression: unsupported extensions {sorted(m.extensions)}")
        geo = self._geometry(case)
        sim = self._sim_opts(case)
        sym = dict((case.manifest or {}).get("symmetry") or {})
        if str(case.specimen_mesh.symmetry or "none") == "none":
            fs, ds = 1.0, 1.0  # 대칭 배율 출처 = 메시 (plugins.md §4.2, 1.4)
        else:
            fs, ds = float(sym.get("force_scale", 1.0)), float(sym.get("disp_scale", 1.0) or 1.0)
        doc = {
            "format": "matobserver.surrogate_compression/1",
            "case_id": case.case_id, "test_key": case.test_key, "recipe_ref": case.recipe_ref,
            "mode": mode or case.analysis_primary, "fallback": case.analysis_fallback,
            "geometry": geo, "mu": float(case.params_si.get("fric", 0.0)),
            "symmetry_force_scale": fs, "symmetry_disp_scale": ds,
            "slots": [b.slot for b in case.slots],
            "materials": {k: v.to_card_blocks() for k, v in sorted(materials.items())},
            "engine_params_si": {k: dict(v) for k, v in case.engine_params_si.items()},
            "dt_out_s": float(case.output.dt_out_s),
            "responses": [_plain(r) for r in case.responses],
            "opts": {k: float(self.options[k]) for k in sorted(DEFAULTS)},
            "sim": {k: _plain(v) for k, v in sorted(sim.items()) if k in
                    ("force_state", "fail_implicit", "simulated_runtime_s", "gauge_length")},
        }
        main = workdir / CASE_FILE
        _dump(main, doc)
        return PreparedRun(workdir=workdir, case=case, main_file=main, mode=doc["mode"])

    # ---- 실행 ----
    def _solve(self, doc: Mapping[str, Any], mode: str) -> dict[str, Any]:
        if "geometry" not in doc:
            return super()._solve(doc, mode)
        eng = doc["engine_params_si"].get(mode) or doc["engine_params_si"].get("implicit") or {}
        dend, tend = float(eng["mo_dend"]), float(eng["mo_tend"])
        dtout = float(eng.get("mo_dtout", doc["dt_out_s"]))
        n = int(min(MAX_POINTS, max(2, math.floor(tend / dtout + 1e-9) + 1)))
        t = np.linspace(0.0, (n - 1) * dtout, n) if (n - 1) * dtout <= tend * (1 + 1e-9) else np.linspace(0.0, tend, n)
        if t[-1] < tend * (1 - 1e-9):
            t = np.append(t, tend)
        ds = float(doc.get("symmetry_disp_scale", 1.0))
        delta = dend * ds * t / tend  # 전체 변형량
        geo = doc["geometry"]
        o = doc["opts"]
        unis = {}
        for s, cb in doc["materials"].items():
            tb = cb["table"]
            unis[s] = Uniaxial.from_card(cb["elastic"]["youngs_modulus"],
                                         None if tb is None else [(r["plastic_strain"], r["true_stress"]) for r in tb])
        layers = [(str(l[0]), float(l[1]), float(l[2])) for l in geo["layers"]]
        if float(np.max(delta)) >= sum(l[1] for l in layers) * 0.999:
            raise ValueError("surrogate_compression: platen travel exceeds specimen height")
        mu = float(doc["mu"])
        if len(layers) == 1:
            s, h0, A0 = layers[0]
            r = compress_uniform(unis[s], h0, A0, delta, mu, kind=geo["kind"], sticking_mu=o["sticking_mu"],
                                 ramp=o["friction_ramp_strain"], barrel_coeff=o["barrel_coeff"])
            F, D = r["F"], r["D"]
            epm = {s: float(np.max(r["eps_p"]))}
        else:
            r = compress_layers(layers, unis, geo["stack"], delta, mu, sticking_mu=o["sticking_mu"],
                                ramp=o["friction_ramp_strain"])
            F, D = r["F"], np.full_like(delta, np.nan)
            epm = r["eps_p_max"]
        return {"t": t.tolist(), "delta": delta.tolist(), "force": F.tolist(),
                "diameter": [None if not math.isfinite(v) else float(v) for v in D],
                "eps_p_max": epm, "ke_ie": 0.0}

    # ---- 추출 ----
    def extract(self, prepared: PreparedRun, status: RunStatus) -> Extracted:
        doc = json.loads(Path(prepared.main_file).read_text(encoding="utf-8"))
        if "geometry" not in doc:
            ex = super().extract(prepared, status)
            return _extracted(curves=ex.curves, scalars=ex.scalars, field_max=ex.field_max, energy=ex.energy,
                              field_percentile={})
        p = Path(prepared.workdir) / RESULT_FILE
        empty = _extracted(curves={}, scalars={}, field_max={}, energy={}, field_percentile={})
        if not p.is_file():
            return empty
        body = json.loads(p.read_text(encoding="utf-8"))
        if "force" not in body:
            return _extracted(curves={r.response_key: CurveData(np.array([]), np.array([]), r.axis or "displacement",
                                                                "force")
                                      for r in prepared.case.responses if r.kind == "curve"},
                              scalars={}, field_max={}, energy={}, field_percentile={})
        t = np.asarray(body["t"], dtype=float)
        delta = np.asarray(body["delta"], dtype=float)
        F = np.asarray(body["force"], dtype=float)
        D = np.asarray([np.nan if v is None else v for v in body.get("diameter") or []], dtype=float)
        fs = float(doc.get("symmetry_force_scale", 1.0)) or 1.0
        ds = float(doc.get("symmetry_disp_scale", 1.0)) or 1.0
        h0 = float(doc["geometry"]["h0"])
        lg = (doc.get("sim") or {}).get("gauge_length")
        raw_force = -F / fs
        raw_disp = -delta / ds  # 상판 변위(대칭 모델 원시값)
        curves: dict[str, CurveData] = {}
        scalars: dict[str, float] = {}
        for r in prepared.case.responses:
            if r.kind == "curve":
                ey, ex = r.extractor["y"], r.extractor["x"]
                curves[r.response_key] = CurveData(x=self._apply2(ex, raw_disp, raw_force, t, fs, ds, h0, lg),
                                                   y=self._apply2(ey, raw_disp, raw_force, t, fs, ds, h0, lg),
                                                   x_quantity=r.axis or "displacement", y_quantity="force")
            elif "value" in r.extractor and r.extractor["value"].name == "nodout_radial_max":
                if D.size == 0 or not np.all(np.isfinite(D)):
                    continue
                if getattr(r, "evaluate_at", None) == "final_x" and "x" in r.extractor:
                    xx = self._apply2(r.extractor["x"], raw_disp, raw_force, t, fs, ds, h0, lg)
                    curves[r.response_key] = CurveData(x=xx, y=D.copy(), x_quantity=r.axis or "displacement",
                                                       y_quantity="diameter")
                else:
                    scalars[r.response_key] = float(D[-1])
        field_max = {s: {"eff_plastic_strain": float(v)} for s, v in (body.get("eps_p_max") or {}).items()}
        pct = prepared.case.output
        pval = getattr(pct, "field_percentile", None)
        fp = ({s: {"p": float(pval), "value": float(v["eff_plastic_strain"])} for s, v in field_max.items()}
              if pval is not None else {})  # 균일 변형: 백분위 = 최대
        return _extracted(curves=curves, scalars=scalars, field_max=field_max, energy={}, field_percentile=fp)

    @staticmethod
    def _apply2(ext, raw_disp: np.ndarray, raw_force: np.ndarray, t: np.ndarray, fs: float, ds: float, h0: float,
                gauge: float | None) -> np.ndarray:
        args = dict(ext.args)
        sign = float(args.get("sign", 1.0))
        scale = args.get("scale")
        if ext.name == "rcforc_resultant":
            k = fs if scale == "symmetry" else (float(scale) if isinstance(scale, (int, float)) else 1.0)
            return sign * k * raw_force
        if ext.name in ("nodout_disp", "nodout_rel_disp"):
            k = ds if scale == "symmetry" else (float(scale) if isinstance(scale, (int, float)) else 1.0)
            refs = [str((args.get("node") or {}).get("ref", ""))] + [str((n or {}).get("ref", ""))
                                                                     for n in args.get("ref_nodes") or []]
            if ext.name == "nodout_rel_disp" and "platen_bottom_ref" in refs:
                k = ds  # 압판 간 상대 변위 = 전체 변형량
            if any(r.startswith("gauge_") for r in refs):
                if not gauge:
                    raise IncompatibleCase("surrogate_compression: gauge extractor needs manifest surrogate.gauge_length")
                return sign * k * raw_disp * float(gauge) / h0  # 균일 변형 가정
            return sign * k * raw_disp
        if ext.name == "time":
            return t.copy()
        raise ValueError(f"surrogate_compression: unsupported extractor {ext.name!r}")

    def render_card(self, neutral: NeutralMaterial, slot: Any, options: Mapping[str, Any]) -> str:
        raise NotImplementedError("surrogate_compression has no card format (card_format=None)")
