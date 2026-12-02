"""MAT_024 등가 탄소성 모델 — `mat024_coeff`(경화식 계수), `mat024_table`(테이블 노드). plugins.md §4.3, result.md §3.1.

`mat024_coeff` 경화식 (εp = 진소성변형률, σ = 진응력, SI):

* swift:       σ = K(ε0 + εp)^n,          SIGY = K·ε0^n
* voce:        σ = σy + Q(1 − e^(−b·εp))
* swift_voce:  σ = α·Swift + (1 − α)·Voce

`to_neutral`은 εp ∈ [0, `max_strain`]에서 `table_points`점을 샘플(첫 점 0, `table_spacing` geometric이면 첫 간격
`table_first_step`부터 기하 간격). 엔진은 결과 테이블을 εp_valid까지 다시 샘플하기 위해 같은 옵션 키로 인스턴스를 다시 만든다.

`mat024_table`: 노드 εp = 0 < εp_1(=`first_node_strain`, 1.1 기본 0.002) < … < εp_m(= `max_strain`), 노드 응력 = σy + Σ_{j≤i} dsig_j (dsig ≥ 0 → 단조성은 변수 정의로 보장, P-4).
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any, ClassVar, Mapping

import numpy as np

from matobserver.core.types import MaterialCapabilities, NeutralMaterial, ParamSpace, ParamSpec, TableRow

from ._base import MaterialBase, capabilities, clamp, flow_points, geo_mid

_LAWS = ("swift", "voce", "swift_voce")


def swift(eps_p: np.ndarray, K: float, eps0: float, n: float) -> np.ndarray:
    return K * np.power(eps0 + eps_p, n)


def voce(eps_p: np.ndarray, sigma_y: float, Q: float, b: float) -> np.ndarray:
    return sigma_y + Q * (1.0 - np.exp(-b * eps_p))


def strain_samples(max_strain: float, points: int, spacing: str, first_step: float) -> np.ndarray:
    """εp 샘플: 0 으로 시작, 엄격 증가, 마지막 = max_strain."""
    points = max(2, int(points))
    max_strain = float(max_strain)
    if max_strain <= 0:
        raise ValueError("max_strain must be > 0")
    if spacing == "linear" or points == 2 or first_step >= max_strain:
        return np.linspace(0.0, max_strain, points)
    tail = np.geomspace(first_step, max_strain, points - 1)
    tail[-1] = max_strain
    return np.concatenate([[0.0], tail])


class _Mat024Common(MaterialBase):
    def __init__(self, options: Mapping[str, Any] | None = None) -> None:
        super().__init__(options)

    def capabilities(self) -> MaterialCapabilities:
        return capabilities(
            solvers=frozenset({"lsdyna", "surrogate_beam", "surrogate_compression"}),
            solver_keyword={"lsdyna": "MAT_024", "surrogate_beam": "MAT_024", "surrogate_compression": "MAT_024"},
            stages=frozenset({"elastic", "plastic"}),
            produces_table=True,
            rate_dependent=False,
        )

    def _sigy_hint(self) -> float | None:
        return self._hints.get("sigma_y0")

    def _sigy_ref(self) -> float | None:
        if self._reference is not None and self._reference.table:
            return float(self._reference.table[0].true_stress)
        return None


class Mat024Coeff(_Mat024Common):
    name: ClassVar[str] = "mat024_coeff"
    version: ClassVar[str] = "1.0.0"

    def __init__(self, options: Mapping[str, Any] | None = None) -> None:
        super().__init__(options)
        law = self.options.get("hardening_law") or self.options.get("default_law") or "swift"
        if law not in _LAWS:
            raise ValueError(f"mat024_coeff: hardening_law must be one of {_LAWS}, got {law!r}")
        self.law = law
        self.table_points = int(self.options.get("table_points", 50))
        self.max_strain = float(self.options.get("max_strain", 0.2))
        self.table_spacing = str(self.options.get("table_spacing", "geometric"))
        self.first_step = float(self.options.get("table_first_step", 1e-4))
        if self.max_strain <= 0:
            raise ValueError("mat024_coeff: max_strain must be > 0")

    def capabilities(self) -> MaterialCapabilities:
        """(1.7, plugins.md §4.3·testspec.md §8.7) `plastic_phase1_fixed`: 모드 B plastic 2구간의 1구간에서 초기값으로 고정할
        지역 변수 — Swift는 곡선 모양(형상) 변수 ε₀(O-28 측정). Voce·Swift–Voce는 측정이 없어 `()`(단일 구간)."""
        base = super().capabilities()
        if self.law != "swift":
            return base
        from dataclasses import replace

        return replace(base, plastic_phase1_fixed=("eps0",))

    def initial_guess(self, hints):
        """(plugins.md §4.3, 1.6 명시) `max_strain_auto`(엔진이 요청·레지스트리에 max_strain이 없을 때 켬)이고 힌트에
        eps_p_max0가 있으면 max_strain = max(0.2(설정값), 1.2·(eps_p_max0 + sigma_y0/E0))로 **늘리기만** 한다(굽힘 G2는
        0.2 그대로). 압축은 εp가 0.2를 넘으므로 샘플 밖 선형 외삽이 해석을 왜곡하는 것을 막는다."""
        out = super().initial_guess(hints)
        if bool(self.options.get("max_strain_auto", False)) and "eps_p_max0" in self._hints:
            hi = self._hints["eps_p_max0"]
            if "sigma_y0" in self._hints and "E0" in self._hints:
                hi += self._hints["sigma_y0"] / self._hints["E0"]
            self.max_strain = max(float(self.options.get("max_strain", 0.2)), 1.2 * hi)
        return out

    # ---- 변수 ----
    def _swift_specs(self) -> list[ParamSpec]:
        s0 = self._sigy_hint()
        eps0_i, n_i = 0.005, 0.2
        if s0 is not None:
            K_lo, K_hi = s0, 20.0 * s0
            K_i = s0 / eps0_i**n_i
        else:
            K_lo, K_hi = self._sigy_range_default
            ref = self._sigy_ref()
            K_i = ref / eps0_i**n_i if ref is not None else geo_mid(K_lo, K_hi)
        return [
            ParamSpec("K", "Pa", K_lo, K_hi, clamp(K_i, K_lo, K_hi), "log", "plastic", "Swift strength coefficient"),
            ParamSpec("eps0", "1", 1e-4, 0.05, eps0_i, "log", "plastic", "Swift strain offset"),
            ParamSpec("n", "1", 0.01, 0.8, n_i, "linear", "plastic", "Swift hardening exponent"),
        ]

    def _voce_specs(self) -> list[ParamSpec]:
        s0 = self._sigy_hint()
        if s0 is not None:
            lo, hi, init = 0.3 * s0, 3.0 * s0, s0
            q_hi = 5.0 * s0
        else:
            lo, hi = self._sigy_range_default
            ref = self._sigy_ref()
            init = ref if ref is not None else geo_mid(lo, hi)
            q_hi = 5.0 * init
        return [
            ParamSpec("sigma_y", "Pa", lo, hi, clamp(init, lo, hi), "linear" if s0 is not None else "log", "plastic",
                      "Voce initial yield stress"),
            ParamSpec("Q", "Pa", 0.0, q_hi, 0.5 * clamp(init, lo, hi), "linear", "plastic", "Voce saturation increment"),
            ParamSpec("b", "1", 1.0, 500.0, 20.0, "log", "plastic", "Voce rate"),
        ]

    def _base_specs(self) -> list[ParamSpec]:
        specs = [self.E_spec()]
        if self.law in ("swift", "swift_voce"):
            specs += self._swift_specs()
        if self.law in ("voce", "swift_voce"):
            specs += self._voce_specs()
        if self.law == "swift_voce":
            specs.append(ParamSpec("alpha", "1", 0.0, 1.0, 0.5, "linear", "plastic", "Swift weight"))
        return specs

    def param_space(self) -> ParamSpace:
        specs = self._base_specs()
        if self._flow is not None:  # (1.4) 직접 환산 유동곡선 힌트 → 경화식 최소제곱 맞춤값을 initial로 (plugins.md §4.3, M12)
            fit = self.fit_flow(specs)
            if fit:
                specs = [replace(p, initial=clamp(fit[p.name], p.lower, p.upper)) if p.name in fit else p for p in specs]
        return ParamSpace(params=tuple(specs))

    def flow_rms(self, theta: Mapping[str, float]) -> float:
        """힌트 점에서 경화식의 상대 RMS 오차."""
        if self._flow is None:
            return math.nan
        e, s = self._flow
        return float(np.sqrt(np.mean((self.stress(e, theta) / s - 1.0) ** 2)))

    def fit_flow(self, specs: list[ParamSpec]) -> dict[str, float] | None:
        """선택 경화식을 힌트 점에 맞춘다(고정 비선형 계수 격자 × 선형 최소제곱). 맞춤이 기존 initial보다 나쁘면 None."""
        if self._flow is None:
            return None
        e, s = self._flow
        by = {p.name: p for p in specs}
        base = {p.name: float(p.initial) for p in specs if p.initial is not None}

        def cl(name: str, v: float) -> float:
            return clamp(v, by[name].lower, by[name].upper)

        cand: dict[str, float] = {}
        if self.law in ("swift", "swift_voce"):
            best = None
            for e0 in np.geomspace(by["eps0"].lower, by["eps0"].upper, 120):
                A = np.vstack([np.ones_like(e), np.log(e0 + e)]).T
                coef, *_ = np.linalg.lstsq(A, np.log(s), rcond=None)
                th = {"K": cl("K", float(np.exp(coef[0]))), "eps0": float(e0), "n": cl("n", float(coef[1]))}
                r = float(np.sqrt(np.mean((swift(e, th["K"], th["eps0"], th["n"]) / s - 1.0) ** 2)))
                if best is None or r < best[0]:
                    best = (r, th)
            cand.update(best[1])
        if self.law in ("voce", "swift_voce"):
            best = None
            for b in np.geomspace(by["b"].lower, by["b"].upper, 120):
                A = np.vstack([np.ones_like(e), 1.0 - np.exp(-b * e)]).T
                coef, *_ = np.linalg.lstsq(A / s[:, None], np.ones_like(s), rcond=None)
                th = {"sigma_y": cl("sigma_y", float(coef[0])), "Q": cl("Q", float(coef[1])), "b": float(b)}
                r = float(np.sqrt(np.mean((voce(e, th["sigma_y"], th["Q"], th["b"]) / s - 1.0) ** 2)))
                if best is None or r < best[0]:
                    best = (r, th)
            cand.update(best[1])
        if self.law == "swift_voce":
            S = swift(e, cand["K"], cand["eps0"], cand["n"])
            V = voce(e, cand["sigma_y"], cand["Q"], cand["b"])
            dv = (S - V) / s
            a = float(np.dot(dv, 1.0 - V / s) / max(float(np.dot(dv, dv)), 1e-300))
            cand["alpha"] = clamp(a, 0.0, 1.0)
        full = {**base, **cand}
        if self.flow_rms(full) <= self.flow_rms(base):
            return cand
        return None

    # ---- 응력 ----
    def stress(self, eps_p: np.ndarray, theta: Mapping[str, float]) -> np.ndarray:
        eps_p = np.asarray(eps_p, dtype=float)
        if self.law == "swift":
            return swift(eps_p, theta["K"], theta["eps0"], theta["n"])
        if self.law == "voce":
            return voce(eps_p, theta["sigma_y"], theta["Q"], theta["b"])
        a = float(theta["alpha"])
        return a * swift(eps_p, theta["K"], theta["eps0"], theta["n"]) + (1.0 - a) * voce(
            eps_p, theta["sigma_y"], theta["Q"], theta["b"])

    def strains(self) -> np.ndarray:
        return strain_samples(self.max_strain, self.table_points, self.table_spacing, self.first_step)

    def to_neutral(self, theta_local: Mapping[str, float]) -> NeutralMaterial:
        eps = self.strains()
        sig = self.stress(eps, theta_local)
        sig = np.maximum.accumulate(sig)  # 반올림 보호(해석식은 이미 비감소)
        rows = tuple(TableRow(float(e), float(s)) for e, s in zip(eps, sig))
        return NeutralMaterial(elastic=self.elastic_block(float(theta_local["E"])), table=rows)

    def resolved_options(self) -> Mapping[str, Any]:
        out = dict(self.options)
        out.update({"hardening_law": self.law, "table_points": self.table_points, "max_strain": float(self.max_strain),
                    "table_spacing": self.table_spacing, "table_first_step": self.first_step})
        return out

    def describe(self, theta_local: Mapping[str, float]) -> Mapping[str, Any]:
        keys = {"swift": ("K", "eps0", "n"), "voce": ("sigma_y", "Q", "b"),
                "swift_voce": ("K", "eps0", "n", "sigma_y", "Q", "b", "alpha")}[self.law]
        coeffs = {k: float(theta_local[k]) for k in keys if k in theta_local}
        if self.law == "swift" and all(k in coeffs for k in keys):
            coeffs_derived = {"sigy": coeffs["K"] * coeffs["eps0"] ** coeffs["n"]}
        else:
            coeffs_derived = {}
        return {"hardening": {"law": self.law, "coefficients": coeffs}, "derived": coeffs_derived,
                "table_points": self.table_points, "max_strain": self.max_strain}


class Mat024Table(_Mat024Common):
    name: ClassVar[str] = "mat024_table"
    version: ClassVar[str] = "1.0.0"

    def __init__(self, options: Mapping[str, Any] | None = None) -> None:
        super().__init__(options)
        self.table_nodes = int(self.options.get("table_nodes", 8))
        if self.table_nodes < 2:
            raise ValueError("mat024_table: table_nodes must be >= 2")
        self.node_spacing = str(self.options.get("node_spacing", "geometric"))
        self.max_strain = float(self.options.get("max_strain", 0.2))
        self._max_strain_auto = bool(self.options.get("max_strain_auto", False))
        self._build_nodes()

    def _build_nodes(self) -> None:
        if self.node_spacing == "explicit":
            nodes = [float(v) for v in self.options.get("strain_nodes") or []]
            if len(nodes) < 2 or nodes[0] != 0.0 or any(b <= a for a, b in zip(nodes, nodes[1:])):
                raise ValueError("mat024_table: strain_nodes must start at 0 and be strictly increasing (>= 2 nodes)")
            self.nodes = np.asarray(nodes)
            self.table_nodes = len(nodes)
            self.max_strain = nodes[-1]
            return
        m = self.table_nodes - 1
        first = float(self.options.get("first_node_strain") or 0.002)  # 1.1 기본 0.002
        if first >= self.max_strain:
            first = self.max_strain / 100.0
        if self.node_spacing == "linear" or m == 1:
            self.nodes = np.linspace(0.0, self.max_strain, m + 1)
        elif self.node_spacing == "geometric":
            tail = np.geomspace(first, self.max_strain, m)
            tail[-1] = self.max_strain
            self.nodes = np.concatenate([[0.0], tail])
        else:
            raise ValueError(f"mat024_table: node_spacing must be geometric|linear|explicit, got {self.node_spacing!r}")

    def initial_guess(self, hints):
        """힌트 저장 후, `max_strain_auto`(엔진이 요청에 max_strain이 없을 때 켬)이고 `node_spacing ≠ explicit`이고 힌트에
        eps_p_max0가 있으면 노드 상한을 사전 예상 유효 범위로 둔다(plugins.md §4.3, 1.6 정정):
        max_strain = max(eps_p_max0 + sigma_y0/E0, 2·first_node_strain) (sigma_y0·E0 힌트가 없으면 첫 항은 eps_p_max0).
        설정값 0.2는 auto의 상한이 아니다(압축 εp ≈ 0.5–0.9). 굽힘은 예상 범위가 0.2보다 작아 1.2–1.5와 같은 값."""
        self._hints = {k: float(v) for k, v in (hints or {}).items()
                       if k in ("E0", "sigma_y0", "eps_p_max0") and v is not None and float(v) > 0}
        self._flow = flow_points(hints)
        if self._max_strain_auto and self.node_spacing != "explicit" and "eps_p_max0" in self._hints:
            hi = self._hints["eps_p_max0"]
            if "sigma_y0" in self._hints and "E0" in self._hints:
                hi += self._hints["sigma_y0"] / self._hints["E0"]
            self.max_strain = max(hi, 2.0 * float(self.options.get("first_node_strain") or 0.002))
            self._build_nodes()
        return {p.name: float(p.initial) for p in self.param_space().params if p.initial is not None}

    @property
    def m(self) -> int:
        return len(self.nodes) - 1

    def param_space(self) -> ParamSpace:
        s0 = self._sigy_hint()
        if s0 is not None:
            lo, hi, init, scale = 0.3 * s0, 3.0 * s0, s0, "linear"
        else:
            lo, hi = self._sigy_range_default
            ref = self._sigy_ref()
            init = ref if ref is not None else geo_mid(lo, hi)
            scale = "log"
        init = clamp(init, lo, hi)
        d_hi = 2.0 * init
        specs = [self.E_spec(), ParamSpec("sigma_y", "Pa", lo, hi, init, scale, "plastic", "table yield stress (eps_p=0)")]
        # 초기 증분: Swift 모양 σ = σy(1 + εp/0.002)^0.15
        shape = init * np.power(1.0 + self.nodes / 0.002, 0.15)
        d0 = np.diff(shape)
        for i in range(1, self.m + 1):
            specs.append(ParamSpec(f"dsig_{i}", "Pa", 0.0, d_hi, float(clamp(d0[i - 1], 0.0, d_hi)), "linear", "plastic",
                                   f"stress increment to node eps_p={self.nodes[i]:.6g}"))
        if self._flow is not None:  # (1.4) 노드 응력 initial = 직접 환산 유동곡선 선형 보간(범위 밖 끝값), 경계 안으로 자름 (M12)
            fe, fs = self._flow
            ns = np.maximum.accumulate(np.interp(self.nodes, fe, fs))
            specs[1] = replace(specs[1], initial=float(clamp(float(ns[0]), lo, hi)))
            dd = np.diff(ns)
            for i in range(1, self.m + 1):
                specs[1 + i] = replace(specs[1 + i], initial=float(clamp(float(dd[i - 1]), 0.0, d_hi)))
        return ParamSpace(params=tuple(specs))

    def node_stresses(self, theta: Mapping[str, float]) -> np.ndarray:
        d = np.array([max(0.0, float(theta[f"dsig_{i}"])) for i in range(1, self.m + 1)])
        return float(theta["sigma_y"]) + np.concatenate([[0.0], np.cumsum(d)])

    def to_neutral(self, theta_local: Mapping[str, float]) -> NeutralMaterial:
        sig = self.node_stresses(theta_local)
        rows = tuple(TableRow(float(e), float(s)) for e, s in zip(self.nodes, sig))
        return NeutralMaterial(elastic=self.elastic_block(float(theta_local["E"])), table=rows)

    @property
    def smoothing_weight(self) -> float:
        v = self.options.get("smoothing_weight", self.options.get("smoothing", 0.01))
        return float(0.01 if v is None else v)

    def regularization_residuals(self, theta_local: Mapping[str, float]) -> np.ndarray:
        """testspec.md §8.3 인접 기울기 정칙화: r_i = √w·(s_{i+1} − s_i)/s_ref, s_i = 노드 구간 기울기,
        (1.6) s_ref = σ_y/ε₁(ε₁ = 첫 비영 노드 εp = 적용 노드 배치의 nodes[1]; 1.2–1.5의 σ_y/max_strain 대체, 계약 M10).
        w = `smoothing_weight`(0이면 빈 배열). 길이 m−1."""
        w = self.smoothing_weight
        if w <= 0:
            return np.array([])
        if self.m < 2:
            return np.zeros(0)
        sig = self.node_stresses(theta_local)
        k = np.diff(sig) / np.diff(self.nodes)
        s_ref = max(float(theta_local["sigma_y"]), 1e-300) / float(self.nodes[1])
        return math.sqrt(w) * np.diff(k) / s_ref

    def resolved_options(self) -> Mapping[str, Any]:
        out = dict(self.options)
        out.update({"table_nodes": int(self.table_nodes), "node_spacing": self.node_spacing,
                    "max_strain": float(self.max_strain), "max_strain_auto": bool(self._max_strain_auto),
                    "first_node_strain": float(self.options.get("first_node_strain") or 0.002),
                    "smoothing_weight": self.smoothing_weight})
        out.pop("smoothing", None)
        if self.node_spacing == "explicit":
            out["strain_nodes"] = [float(v) for v in self.nodes]
        return out

    def describe(self, theta_local: Mapping[str, float]) -> Mapping[str, Any]:
        return {"hardening": {"law": None, "coefficients": None}, "node_strains": [float(v) for v in self.nodes],
                "table_nodes": self.table_nodes, "max_strain": float(self.max_strain)}
