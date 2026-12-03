"""엔진 전처리: 슬롯·θ 조립(plugins.md §3 R1–R9), 시험 데이터 매핑·정렬(testspec.md §5), 케이스(§9.1), 메시(§4.3),
SimulationCase 구성(§4.4). 플러그인 구현은 import하지 않고 `services.registry`로만 얻는다.

(1.8) 탄성 직접 산정 상(testspec.md §8.9 — `elastic_setup`): 방법 해석(요청 > 설정)·적용 조건 (a)–(d)·정렬 결과 → `ElasticInput`
→ TestSpec `elastic_conversion` → `engine.elastic_direct` 창·회귀·결합(종류별)·잡 실패 처리(femu 전환 또는 ELASTIC_DIRECT_FAILED)·
E0 힌트 = 주 카드 종류 E_d·E를 θ에서 뺌(종류별 E는 evaluate.materials_for), direct에서 §8.5 자동 0 없음. 압축 μ는 엔진 직접
호출이면 TestSpec 모듈의 순수 함수(`resolve_compression_friction`, 슬롯 `material_class`만 — testspec.md §13.5)로 해석한다.
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from matobserver.core import errors as E
from matobserver.core.errors import EngineFailure
from matobserver.core.types import (
    CalibrationSpec,
    ElasticBlock,
    ElasticInput,
    GeometrySpec,
    Issue,
    JigResult,
    JigSpec,
    MeshOptions,
    MeshResult,
    NeutralMaterial,
    OutputRequest,
    ParamSpace,
    ParamSpec,
    ResolvedTest,
    ResponseDef,
    RunRecord,
    SimulationCase,
    SlotBinding,
    TableRow,
    TestData,
)

from . import alignment as AL
from . import elastic_direct as ED
from .identifiability import config_signature

MATERIAL_CONFIG_OPTIONS = {  # 설정 → 재료 모델 옵션 (요청·레지스트리 옵션이 없을 때만)
    "default_E_range_pa": "material.default_E_range_pa",
    "default_sigma_y_range_pa": "material.default_sigma_y_range_pa",
    "default_density_kg_m3": "material.default_density_kg_m3",
    "max_strain": "material.mat024.max_strain",
    "default_law": "material.mat024_coeff.default_law",
    "table_points": "result.table_points",
    "table_nodes": "material.mat024_table.nodes",
    "table_spacing": "result.table_spacing",
    "table_first_step": "result.table_first_step",
    "first_node_strain": "material.mat024_table.first_node_strain",  # 1.1
    "smoothing_weight": "material.mat024_table.smoothing_weight",  # 1.2
}

CONTRACT_1_1_DEFAULTS = {  # core 설정 표에 아직 없을 때의 계약 기본값
    "material.mat024_table.first_node_strain": 0.002,
    "material.mat024_table.smoothing_weight": 0.01,
    "engine.stages.joint.enabled": True,
    "engine.stages.joint.optimizer": "lsq",
    "engine.stages.joint.max_evaluations": None,
    "engine.stages.joint.e_bound_rel": 0.05,
    "engine.stages.elastic.optimizer": "lsq",
    "engine.stages.plastic.optimizer": "lsq",
}


def cfg_get(cfg: Any, key: str, default: Any = None) -> Any:
    """설정 키가 core 표에 없을 수도 있는 1.1 키를 안전하게 읽는다."""
    try:
        if key in cfg:
            return cfg.get(key)
    except Exception:
        pass
    return CONTRACT_1_1_DEFAULTS.get(key, default)


def job_option(spec: Any, services: Any, key: str) -> Any:
    """(1.1) 잡 옵션 우선순위: CalibrationSpec 필드 → services.job_options[key] → None(호출자가 설정으로)."""
    v = getattr(spec, key, None)
    if v is not None:
        return v
    jo = getattr(services, "job_options", None)
    if jo:
        try:
            v = jo.get(key) if hasattr(jo, "get") else None
        except Exception:
            v = None
    return v


def warn(code: str, message: str, **kw: Any) -> dict[str, Any]:
    out = {"code": code, "message": message}
    out.update({k: v for k, v in kw.items() if v is not None})
    return out


ROUTING_KEYS = ("test_key", "run_id", "slot", "param")


def warning_context(code: str, ctx: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """(1.7, result.md §4.10) 결과 `Warning.context`: 1.7·(1.8) 1.8 경고 코드만 싣는다(1.6 이하 코드는 context 없음). 라우팅 키
    (test_key·run_id·slot·param)는 최상위 필드라 뺀다. 부가 정보가 없으면 None(키 없음)."""
    if code not in E.WARNING_CODES_1_7 and code not in E.WARNING_CODES_1_8:
        return None
    out = {k: v for k, v in dict(ctx or {}).items() if k not in ROUTING_KEYS}
    return out or None


def neutral_from_any(ref: Any, default_density: float) -> tuple[NeutralMaterial | None, bool]:
    """NeutralMaterial 또는 card_blocks dict → NeutralMaterial. (값, density 기본값 사용 여부)."""
    if ref is None:
        return None, False
    if isinstance(ref, NeutralMaterial):
        return ref, False
    el = dict(ref.get("elastic") or {})
    defaulted = el.get("density") is None
    E_ = el.get("youngs_modulus")
    elastic = ElasticBlock(
        youngs_modulus=float(E_) if E_ is not None else float("nan"),
        poisson_ratio=float(el.get("poisson_ratio", 0.3) if el.get("poisson_ratio") is not None else 0.3),
        density=float(default_density if defaulted else el["density"]),
    )
    table = ref.get("table")
    rows = None if not table else tuple(TableRow(float(r["plastic_strain"]), float(r["true_stress"])) for r in table)
    return NeutralMaterial(elastic=elastic, table=rows), defaulted


# ======================================================================================
# 슬롯·θ
# ======================================================================================
@dataclass
class SlotCtx:
    name: str
    role: str
    model_name: str
    model_version: str
    model: Any
    options: dict[str, Any]
    reference: NeutralMaterial | None
    overrides: dict[str, dict[str, Any]]
    member_position: int | None
    density_defaulted: bool
    fixed_values: dict[str, float] = field(default_factory=dict)
    space_local: ParamSpace = field(default_factory=lambda: ParamSpace(()))  # fixed_value 제거 후
    full_local: ParamSpace = field(default_factory=lambda: ParamSpace(()))  # 모델 param_space (덮어쓰기 적용)

    @property
    def identify(self) -> bool:
        return self.role == "identify"


def apply_overrides(space: ParamSpace, overrides: Mapping[str, Mapping[str, Any]]) -> tuple[ParamSpace, ParamSpace, dict[str, float]]:
    """요청 params(ParamOverride) 적용 → (전체, fixed 제거, fixed 값)."""
    names = set(space.names())
    unknown = set(overrides) - names
    if unknown:
        raise EngineFailure(E.INTERNAL_ERROR, f"{E.PARAM_UNKNOWN}: {sorted(unknown)}")
    params, fixed = [], {}
    for p in space.params:
        o = dict(overrides.get(p.name) or {})
        lo = float(o["lower"]) if o.get("lower") is not None else p.lower
        hi = float(o["upper"]) if o.get("upper") is not None else p.upper
        init = float(o["initial"]) if o.get("initial") is not None else p.initial
        if init is not None:
            init = min(max(init, lo), hi)
        q = replace(p, lower=lo, upper=hi, initial=init)
        params.append(q)
        if o.get("fixed_value") is not None:
            fixed[p.name] = float(o["fixed_value"])
    full = ParamSpace(tuple(params), space.constraints)
    kept = tuple(p for p in params if p.name not in fixed)
    kn = {p.name for p in kept}
    cons = tuple(c for c in space.constraints if all(n in kn for n in c.params))
    return full, ParamSpace(kept, cons), fixed


def center_value(p: ParamSpec) -> float:
    if p.initial is not None:
        return float(p.initial)
    if p.scale == "log" and p.lower > 0:
        return math.sqrt(p.lower * p.upper)
    return 0.5 * (p.lower + p.upper)


# ======================================================================================
# 시험·케이스
# ======================================================================================
@dataclass
class RunCtx:
    run: RunRecord
    data: TestData
    aligned: dict[str, AL.AlignedTest]
    params_si: dict[str, float]
    dims: dict[str, float]
    case_id: str = ""
    geo_dims: dict[str, float] = field(default_factory=dict)  # (1.4) TestSpec.geometry_dimensions 결과(케이스 키)
    scalar_excluded: set[str] = field(default_factory=set)  # (1.4) 상한 초과 등으로 쓰지 않는 스칼라 응답 키

    @property
    def x_final(self) -> float | None:
        at = next((a for a in self.aligned.values() if a.ok), None)
        return at.x_final if at is not None else None


@dataclass
class CaseCtx:
    case_id: str
    test_key: str
    run_ids: list[str]
    dims: dict[str, float]
    params_si: dict[str, float]
    geometry: GeometrySpec
    mesh: MeshResult | None = None
    jig: JigResult | None = None
    sim_case: SimulationCase | None = None
    X_u: float = 0.0
    dx_min: float = math.inf
    X_final_max: float | None = None  # (1.4) 배럴링 응답 활성 run의 max x_final (testspec.md §13.9 X_d)
    output_steps: int | None = None  # (1.7) 1차 해석 방식의 출력 스텝 수 mo_tend/dt_out 반올림 (result.md §4.1 cases[].output_steps)


@dataclass
class TestCtx:
    key: str
    test: ResolvedTest
    spec: Any
    spec_name: str
    spec_version: str
    manifest: Mapping[str, Any]
    compliance: float | None
    responses: tuple[ResponseDef, ...]
    x_quantity: str
    quasi_static: bool
    runs: list[RunCtx]
    cases: list[CaseCtx] = field(default_factory=list)
    space: ParamSpace = field(default_factory=lambda: ParamSpace(()))  # "_test.{key}." 접두
    targets: dict[str, str] = field(default_factory=dict)
    weight: float = 1.0
    hints: dict[str, float] = field(default_factory=dict)
    compliance_info: dict[str, Any] = field(default_factory=dict)
    geometry_raw: dict[str, Any] = field(default_factory=dict)
    # (1.4)
    test_input: dict[str, Any] = field(default_factory=dict)
    kind: str = "box"
    kind_requested: str | None = None
    friction: dict[str, Any] | None = None  # 해석값(시험별 > 최상위 > TestSpec 기본=None)
    share_from: str | None = None  # R10: 이 시험의 fric ← θ[_test.{share_from}.mu]
    rw_override: dict[str, float] | None = None  # 시험별 구간 가중(요청 또는 미교정 압축 자동 0)
    rw_source: str = "default"
    geo_keys: tuple[str, ...] = ()
    compliance_identify: bool = False
    barrel_disabled: list[dict[str, Any]] = field(default_factory=list)
    modulus_kind: str | None = None  # (1.8) TestSpec `modulus_kind`(plugins.md §4.5.1) — 없으면 None(직접 산정 미지원)
    friction_family: str | None = None  # (1.8) μ 권장값을 MatNexus 재료군으로 유도했을 때 그 라벨(result.md §4.1 `family`)

    @property
    def is_compression(self) -> bool:
        return getattr(self.spec, "load_mode", "") == "uniaxial_compression"

    def own_param(self, local: str) -> str | None:
        n = f"_test.{self.key}.{local}"
        return n if n in self.space.names() else None


@dataclass
class Prepared:
    spec: CalibrationSpec
    slots: list[SlotCtx]
    tests: list[TestCtx]
    space: ParamSpace  # 전역 θ 공간 (fixed_value 제외)
    initial: dict[str, float]
    has_plastic: bool
    warnings: list[dict[str, Any]]
    issues: list[Issue]
    hints: dict[str, float]
    precheck: dict[str, Any] | None = None
    friction_checks: dict[str, dict[str, Any]] = field(default_factory=dict)  # (1.4) test_key → check 기록
    friction_check_evals: int = 0
    fixed_test_params: dict[str, float] = field(default_factory=dict)  # (1.4) 체크로 고정된 비재료 변수 θ 값
    budget_recommended: int | None = None  # (1.7) 권장 최소 예산 N_rec (testspec.md §8.2, result.md §4.8)
    elastic: "ElasticState | None" = None  # (1.8) 탄성 방법·직접 산정·종류별 E (testspec.md §8.9)


def _plugin_options(services: Any, plugin_type: str, name: str, inject: Mapping[str, Any]) -> dict[str, Any]:
    return dict(inject)


def testspec_options(cfg: Any, name: str) -> dict[str, Any]:
    """설정 → TestSpec 옵션 주입: `testspec.{name}.*`, 정렬 맞춤 키, solver 하중 경로 키 (이름은 하드코딩하지 않음)."""
    out: dict[str, Any] = {}
    prefix = f"testspec.{name}."
    for k in cfg.keys():
        if k.startswith(prefix) and "." not in k[len(prefix):]:
            out[k[len(prefix):]] = cfg.get(k)
    for k in ("toe_fit_lo", "toe_fit_hi", "elastic_dev_tol"):
        out[k] = cfg.get(f"alignment.{k}")
    out["t_end_s"] = cfg.get("solver.implicit.t_end_s")
    out["loading_velocity_m_s"] = cfg.get("solver.explicit.loading_velocity_m_s")
    return out


def _manifest_param_defaults(manifest: Mapping[str, Any]) -> dict[str, float]:
    out = {}
    for p in manifest.get("parameters") or []:
        if p.get("default") is not None:
            out[str(p["name"])] = float(p["default"])
    return out


def _resolve_params(manifest: Mapping[str, Any], run: RunRecord, recipe_params_si: Mapping[str, float],
                    friction: Mapping[str, Any], mode_of: Any = None) -> dict[str, float]:
    """우선순위: 요청 recipe_params > MatNexus 시편 치수(matnexus_key) > 매니페스트 default (recipe.md §3.2).
    (1.8) `mode_of(friction)` = 그 TestSpec의 friction 방식 판정(`mode` 생략·null = TestSpec 기본 `friction_default` — N-B
    `friction_mode`). 없으면 1.7 규칙(`mode` 키 없을 때만 fixed)."""
    vals = _manifest_param_defaults(manifest)
    for p in manifest.get("parameters") or []:
        key = p.get("matnexus_key")
        if key and run.specimen_dimensions.get(key) is not None:
            vals[str(p["name"])] = float(run.specimen_dimensions[key])
    vals.update({k: float(v) for k, v in (recipe_params_si or {}).items()})
    mode = (mode_of(friction) if (friction and mode_of is not None) else (friction or {}).get("mode", "fixed"))
    if friction and friction.get("share_with") is None and mode == "fixed" \
            and friction.get("value") is not None and "fric" in vals:
        vals["fric"] = float(friction["value"])
    return vals


def friction_mode_fn(ts: Any) -> Any:
    """(1.8) TestSpec 모듈의 순수 함수 `friction_mode(friction, friction_default)`(N-B, testspec.md §13.5 — `mode` 생략·null =
    TestSpec 기본)를 그 인스턴스의 `friction_default`로 묶어 돌려준다. 함수·속성이 없는 TestSpec(굽힘·1.7 구현)은 None."""
    fn = getattr(sys.modules.get(type(ts).__module__), "friction_mode", None)
    fd = getattr(ts, "friction_default", None)
    if not callable(fn) or fd is None:
        return None
    return lambda fr: fn(fr, fd)


def _run_dims(test: ResolvedTest, run: RunRecord, params: Mapping[str, float]) -> dict[str, float]:
    g = dict(test.geometry or {})
    dims = {k: float(v) for k, v in run.specimen_dimensions.items() if isinstance(v, (int, float))}
    dims.update({k: float(v) for k, v in (g.get("dimensions") or {}).items() if v is not None})
    if "span" in params:
        dims["span"] = float(params["span"])
    if dims.get("total_length") is None and "span" in dims:
        dims["total_length"] = dims["span"] + 2.0 * float(params.get("overhang", 0.0))
    return dims


def _rel_close(a: Mapping[str, float], b: Mapping[str, float], tol: float) -> bool:
    for k in set(a) | set(b):
        va, vb = a.get(k), b.get(k)
        if va is None or vb is None:
            if va != vb:
                return False
            continue
        den = max(abs(va), abs(vb))
        if den > 0 and abs(va - vb) / den > tol:
            return False
    return True


def prepare_slots(spec: CalibrationSpec, services: Any, warnings: list[dict[str, Any]]) -> list[SlotCtx]:
    reg, cfg = services.registry, services.config
    out: list[SlotCtx] = []
    default_mode = job_option(spec, services, "plasticity_mode") or cfg.get("engine.default_plasticity_mode")
    dens = float(cfg.get("material.default_density_kg_m3"))
    for s in spec.materials.slots:
        s = dict(s)
        name = str(s["slot"])
        role = str(s.get("role", "identify"))
        ctx = {"plasticity_mode": s.get("plasticity_mode") or default_mode}
        mname = reg.resolve_name("material_model", str(s["material_model"]), ctx)
        entry = reg.enabled_entry("material_model", mname)
        opts = {k: cfg_get(cfg, v) for k, v in MATERIAL_CONFIG_OPTIONS.items()}
        opts = {k: v for k, v in opts.items() if v is not None}
        opts.update({k: v for k, v in entry.defaults.items()})
        req_opts = dict(s.get("options") or {})
        opts.update(req_opts)
        if "max_strain" not in req_opts and "max_strain" not in entry.defaults:
            opts["max_strain_auto"] = True  # 요청이 노드 상한을 주지 않으면 모델이 예상 유효 범위로 제한(table 모드)
        ref, defaulted = neutral_from_any(s.get("reference"), dens)
        if defaulted:
            warnings.append(warn(E.DENSITY_DEFAULTED, f"밀도 미입력: 기본값 {dens} kg/m^3 사용", slot=name))
        model = reg.plugin_class("material_model", mname)(opts)
        model.bind(ref)
        out.append(SlotCtx(name=name, role=role, model_name=mname, model_version=entry.version, model=model,
                           options=opts, reference=ref, overrides={k: dict(v) for k, v in (s.get("params") or {}).items()},
                           member_position=s.get("member_position"), density_defaulted=defaulted))
    return out


def finalize_slot_spaces(slots: list[SlotCtx], hints: Mapping[str, float]) -> None:
    for sc in slots:
        if not sc.identify:
            continue
        sc.model.initial_guess(dict(hints))
        full, kept, fixed = apply_overrides(sc.model.param_space(), sc.overrides)
        sc.full_local, sc.space_local, sc.fixed_values = full, kept, fixed


def has_plastic_vars(slots: Sequence[SlotCtx]) -> bool:
    for sc in slots:
        if not sc.identify:
            continue
        _, kept, _ = apply_overrides(sc.model.param_space(), sc.overrides)
        if any(p.stage == "plastic" for p in kept.params):
            return True
    return False


def prepare_tests(spec: CalibrationSpec, services: Any, has_plastic: bool, warnings: list[dict[str, Any]],
                  issues: list[Issue]) -> list[TestCtx]:
    reg, cfg = services.registry, services.config
    tests: list[TestCtx] = []
    frs = {t.test_key: engine_friction(spec, t, services) for t in spec.tests}  # (1.8) testspec.md §13.5 엔진 직접 호출
    job_tests = {t.test_key: {"test_type": t.test_type, "friction": frs[t.test_key]} for t in spec.tests}
    e_fixed = all_identify_E_fixed(spec)
    for t in spec.tests:
        sname = reg.resolve_name("test_spec", t.test_type)
        entry = reg.enabled_entry("test_spec", sname)
        opts = testspec_options(cfg, sname)
        opts.update(entry.defaults)
        manifest = dict(t.recipe.manifest or {})
        comp = manifest.get("compliance") or {}
        C = comp.get("value_m_per_n") if isinstance(comp, Mapping) else None
        C = float(C) if C is not None else None
        runs: list[RunCtx] = []
        datas: list[TestData] = []
        fr = frs[t.test_key]
        geometry = dict(t.geometry or {})
        kind_req = getattr(t, "kind_requested", None) or geometry.get("kind_requested") or geometry.get("kind")
        test_input = {"test_key": t.test_key, "test_type": t.test_type, "recipe": t.recipe.recipe_ref,
                      "geometry": geometry, "recipe_params": dict(t.recipe_params_si or {}),
                      "displacement_channel": t.displacement_channel}
        ext14 = {"friction": fr, "extensometer": getattr(t, "extensometer", None),
                 "compliance": getattr(t, "compliance", None), "region_weights": getattr(t, "region_weights", None),
                 "kind_requested": kind_req, "job_tests": job_tests, "all_identify_E_fixed": e_fixed}
        test_input.update({k: v for k, v in ext14.items() if v is not None})
        opts["test_input"] = test_input  # (1.4 계약 해석) 시험별 TestSpec 인스턴스가 요청 값(신율계·형상·마찰)을 쓴다
        ts = reg.plugin_class("test_spec", sname)(opts)
        if str(geometry.get("kind") or "auto") == "auto" and hasattr(ts, "resolve_geometry_kind"):
            geometry["kind"] = ts.resolve_geometry_kind(geometry, t.runs)  # §4.1: Backend 확정 전 대비
        kind = str(geometry.get("kind") or "box")
        cident = bool((test_input.get("compliance") or {}).get("mode") == "identify")
        for iss in ts.validate(test_input, t.runs, manifest):
            ctx_ = {**dict(iss.context), "test_key": t.test_key}
            if iss.severity == "error":
                issues.append(replace(iss, context=ctx_))
            else:
                warnings.append(warn(iss.code, iss.message, test_key=t.test_key, run_id=ctx_.get("run_id")))
        for r in t.runs:
            try:
                d = ts.map_run(r, t.displacement_channel, C)
            except ValueError as e:
                code = str(e).split(":")[0] if ":" in str(e) else E.CHANNEL_MISSING
                issues.append(Issue(code=code if code in E.VALIDATION_CODES else E.CHANNEL_MISSING, message=str(e),
                                    severity="error", context={"test_key": t.test_key, "run_id": r.run_id}))
                continue
            if cident and d.compliance_m_per_n is not None:  # C 식별: 시험측 보정 생략(해석측에 C·F, testspec.md §7)
                d = replace(d, compliance_m_per_n=None)
            datas.append(d)
            params = _resolve_params(manifest, r, t.recipe_params_si, fr, friction_mode_fn(ts))
            dims = _run_dims(t, r, params)
            geo = dict(ts.geometry_dimensions(kind, r, geometry, params)) if hasattr(ts, "geometry_dimensions") else {}
            dims.update(geo)
            runs.append(RunCtx(run=r, data=d, aligned={}, params_si=params, dims=dims, geo_dims=geo))
            origin = (getattr(r, "specimen_meta", None) or {}).get("curve_origin", "measured")
            if origin not in (None, "measured"):
                warnings.append(warn(E.RUN_CURVE_NOT_MEASURED, f"곡선 출처 {origin!r}(측정값 아님)", test_key=t.test_key,
                                     run_id=r.run_id))
        xq = datas[0].x_quantity if datas else "displacement"
        try:
            responses = ts.responses(manifest, xq)
        except ValueError as e:
            issues.append(Issue(code=E.DISPLACEMENT_CHANNEL_UNAVAILABLE, message=str(e), severity="error",
                                context={"test_key": t.test_key}))
            responses = ()
        qs = ts.analysis_mode({"test_key": t.test_key, "geometry": dict(t.geometry)}, datas) == "quasi_static"
        for rc in runs:
            for resp in responses:
                if resp.kind != "curve":
                    continue
                xcap = (rc.data.meta or {}).get("x_limit_m")
                at = AL.prepare_test(rc.data.x, rc.data.y, resp, cfg, compliance_m_per_n=rc.data.compliance_m_per_n,
                                     user_window=t.user_window, has_plastic=has_plastic, quasi_static=qs,
                                     x_cap=(float(xcap) if xcap is not None else None))
                rc.aligned[resp.response_key] = at
                for i in at.issues:
                    issues.append(replace(i, context={**dict(i.context), "test_key": t.test_key, "run_id": rc.run.run_id}))
                for w in at.warnings:  # (1.7) 1.7 경고 코드는 Issue.context를 결과 Warning.context로 옮긴다(result.md §4.10)
                    warnings.append(warn(w.code, w.message, test_key=t.test_key, run_id=rc.run.run_id,
                                         context=warning_context(w.code, w.context)))
        # 컴플라이언스 정보 (result.md §4.6)
        src = datas[0].displacement_source if datas else "crosshead"
        cinfo: dict[str, Any] = {"test_key": t.test_key, "displacement_channel": xq, "applied": False,
                                 "value_m_per_n": C, "source": "recipe" if C is not None else None,
                                 "recipe_ref": t.recipe.recipe_ref, "method": comp.get("method") if comp else None,
                                 "calibrated_at": comp.get("calibrated_at") if comp else None, "reason": None, "warnings": []}
        if src in ("deflectometer", "compressometer", "extensometer"):
            cinfo["reason"] = src
        elif cident:
            cinfo.update({"reason": "identified", "source": "identified"})
        elif C is None:
            cinfo["reason"] = "missing"
            warnings.append(warn(E.COMPLIANCE_MISSING, "컴플라이언스 C 미교정: E 신뢰도 낮음", test_key=t.test_key))
        else:
            cinfo["applied"] = True
            instr = comp.get("instruments") if comp else None
            if instr:
                bad = [rc.run.run_id for rc in runs if rc.run.instrument not in instr]
                if bad:
                    cinfo["warnings"].append(E.COMPLIANCE_INSTRUMENT_MISMATCH)
                    warnings.append(warn(E.COMPLIANCE_INSTRUMENT_MISMATCH, f"장비 불일치 run {bad}", test_key=t.test_key))
        if any(w["code"] == E.COMPLIANCE_NONMONOTONIC and w.get("test_key") == t.test_key for w in warnings):
            cinfo["warnings"].append(E.COMPLIANCE_NONMONOTONIC)
        tc = TestCtx(key=t.test_key, test=t, spec=ts, spec_name=sname, spec_version=entry.version, manifest=manifest,
                     compliance=C, responses=tuple(responses), x_quantity=xq, quasi_static=qs, runs=runs,
                     weight=float(t.weight or 1.0), compliance_info=cinfo, geometry_raw=geometry,
                     test_input=test_input, kind=kind, kind_requested=kind_req, friction=fr,
                     share_from=(str(fr["share_with"]) if fr and fr.get("share_with") is not None else None),
                     geo_keys=tuple(runs[0].geo_dims) if runs and runs[0].geo_dims else (), compliance_identify=cident,
                     modulus_kind=getattr(ts, "modulus_kind", None))
        if fr and fr.get("class_source") == "matnexus_family":  # (1.8) result.md §4.1 friction.family
            tc.friction_family = next((str(lbl) for r in t.runs
                                       if (lbl := (getattr(r, "specimen_meta", None) or {}).get("material_family_label"))),
                                      None)
        rw_req = getattr(t, "region_weights", None)
        if rw_req:
            tc.rw_override = {k: float(v) for k, v in dict(rw_req).items()}
            tc.rw_source = "request"
        # R9 비재료 변수
        tspace = ts.param_space(test_input, manifest)
        tc.space = tspace.qualify(f"_test.{t.test_key}")
        tc.targets = dict(ts.param_targets())
        _scalar_rules(tc, cfg, warnings)
        tests.append(tc)
    return tests


def resolved_friction(spec: CalibrationSpec, t: ResolvedTest) -> dict[str, Any] | None:
    """(1.4, module-boundaries.md §4.1) 시험별 friction > 최상위 friction > TestSpec 기본(None).
    core ResolvedTest에 friction 필드가 없으면 최상위 값."""
    f = getattr(t, "friction", None)
    if f:
        return dict(f)
    if spec.friction:
        return dict(spec.friction)
    return None


def _test_slot_classes(spec: CalibrationSpec, t: ResolvedTest) -> list[str | None]:
    """시험이 쓰는 슬롯(레시피 매니페스트 슬롯 중 요청에 있는 것)의 `material_class`(api.md §4.3, 값 없는 슬롯 None), 요청 순."""
    man = {str(m.get("slot")) for m in (dict(t.recipe.manifest or {}).get("material_slots") or [])}
    return [dict(sl).get("material_class") for sl in spec.materials.slots if str(dict(sl).get("slot")) in man]


def engine_friction(spec: CalibrationSpec, t: ResolvedTest, services: Any) -> dict[str, Any] | None:
    """(1.8) 엔진 직접 호출 경로의 압축 μ 해석(testspec.md §13.5 「해석은 Backend 검증 …. 엔진을 직접 부르는 경로는 같은 해석
    함수를 슬롯 `material_class`만으로 적용」, module-boundaries.md O-58 (e)).

    μ를 쓰는 TestSpec(그 모듈의 순수 함수 `resolve_compression_friction` — 레지스트리 클래스의 모듈에서 찾는다, 플러그인 구현을
    직접 import하지 않음)만. Backend 검증을 거친 해석값(`source` 키가 있는 `fixed`)은 그대로 쓴다. 해석 결과:
    `passthrough`(식별·공유·1.7 재현 설정의 생략·값 없는 fixed) → 1.7 규칙 그대로(`resolved_friction`), `resolved` → 해석된
    `{mode: fixed, value, source, material_class, class_source}`, `needs_family`·`error`(MatNexus 조회 없음) →
    `EngineFailure(INTERNAL_ERROR)`(검증을 거친 잡에서는 일어나지 않는다). 슬롯 값만 쓴다(`run_families=None`)."""
    fr = resolved_friction(spec, t)
    reg, cfg = services.registry, services.config
    try:
        sname = reg.resolve_name("test_spec", t.test_type)
        cls = reg.plugin_class("test_spec", sname)
    except Exception:  # noqa: BLE001 - 이름 오류는 prepare_tests 가 그대로 보고한다
        return fr
    fn = getattr(sys.modules.get(getattr(cls, "__module__", ""), None), "resolve_compression_friction", None)
    if not callable(fn):
        return fr
    if fr and fr.get("share_with") is None and fr.get("source") is not None:  # Backend 검증이 해석한 값(api.md §4.6)
        return fr
    opts = testspec_options(cfg, sname)
    fd = str(opts.get("friction_default") or "fixed")
    res = fn(dict(t.friction) if getattr(t, "friction", None) else None, dict(spec.friction) if spec.friction else None,
             friction_default=fd, mu_recommended=opts.get("mu_recommended"), slot_classes=_test_slot_classes(spec, t),
             run_families=None, test_key=t.test_key)
    if res.status == "passthrough":
        return fr
    if res.status == "resolved":
        return dict(res.friction)
    why = (f"{E.FRICTION_VALUE_REQUIRED}(needs_family — 슬롯 material_class 가 없어 MatNexus 재료군이 필요함)"
           if res.status == "needs_family" else f"{E.FRICTION_VALUE_REQUIRED}({res.reason})")
    raise EngineFailure(E.INTERNAL_ERROR, f"압축 시험 {t.test_key}의 μ를 정할 수 없음 — {why} (testspec.md §13.5 엔진 직접 호출)")


def all_identify_E_fixed(spec: CalibrationSpec) -> bool:
    """identify 슬롯의 E가 모두 fixed_value (C 식별 옵션 조건, testspec.md §13.5.1)."""
    ids = [dict(s) for s in spec.materials.slots if str(dict(s).get("role", "identify")) == "identify"]
    if not ids:
        return False
    return all(((s.get("params") or {}).get("E") or {}).get("fixed_value") is not None for s in ids)


def _scalar_rules(tc: TestCtx, cfg: Any, warnings: list[dict[str, Any]]) -> None:
    """(1.4) 스칼라 응답(evaluate_at=final_x): 값 없는 run 제외, x_final > 공칭 변형률 상한인 run 제외, 남은 run이 없으면
    응답 끔 + `BARREL_RESPONSE_DISABLED` (testspec.md §13.6). X_d용 case X_final_max는 build_cases에서."""
    keep: list[ResponseDef] = []
    for resp in tc.responses:
        if resp.kind != "scalar":
            keep.append(resp)
            continue
        over: list[str] = []
        have = 0
        for rc in tc.runs:
            if resp.response_key not in (rc.data.scalars or {}):
                rc.scalar_excluded.add(resp.response_key)
                continue
            xf = rc.x_final
            lim = (rc.data.meta or {}).get("x_limit_m")
            if getattr(resp, "evaluate_at", None) == "final_x" and xf is not None and lim is not None and xf > float(lim):
                rc.scalar_excluded.add(resp.response_key)
                over.append(rc.run.run_id)
                continue
            have += 1
        if over:
            w = warn(E.BARREL_RESPONSE_DISABLED, f"{resp.response_key}: x_final이 공칭 변형률 상한을 넘는 run 제외 {over}"
                     + ("" if have else " — 남은 run 없음, 응답 끔"), test_key=tc.key)
            w["context"] = {"run_ids": over, "reason": "x_final_beyond_strain_limit"}
            warnings.append(w)
            tc.barrel_disabled.append({"response_key": resp.response_key, "run_ids": over, "disabled": have == 0})
        if have:
            keep.append(resp)
    tc.responses = tuple(keep)


def scalar_active(tc: TestCtx, resp: ResponseDef) -> list[RunCtx]:
    return [rc for rc in tc.runs if resp.response_key not in rc.scalar_excluded
            and resp.response_key in (rc.data.scalars or {})]


def apply_multi_test_rules(tests: Sequence[TestCtx], cfg: Any, warnings: list[dict[str, Any]], *,
                           direct: bool = False) -> None:
    """(1.4) testspec.md §8.5 미교정 압축의 탄성 가중 자동 0 / 압축 단독 `COMPRESSION_E_UNRELIABLE`.
    (1.8) `direct`(탄성 직접 산정 모드)면 적용하지 않는다(testspec.md §8.9.2 — 압축 E는 압축 시험에서만 정하고 Ω1이 그 근거,
    미교정 압축 경고는 `direct_multi_test_warnings`)."""
    if direct:
        return
    on = bool(cfg_get(cfg, "engine.multi_test.zero_uncalibrated_compression_elastic", True))

    def elastic_w(tc: TestCtx) -> float:
        if tc.rw_override and "elastic" in tc.rw_override:
            return float(tc.rw_override["elastic"])
        w = dict(cfg_get(cfg, "objective.region_weights", None) or {"elastic": 1.0, "plastic": 1.0})
        for r in tc.responses:
            if r.kind == "curve" and r.window.region_weights:
                w.update(dict(r.window.region_weights))
                break
        return float(w.get("elastic", 1.0))

    def e_ref(tc: TestCtx) -> bool:
        ci = tc.compliance_info
        return (bool(ci.get("applied")) or ci.get("reason") in ("deflectometer", "compressometer", "extensometer")) \
            and elastic_w(tc) > 0

    for tc in tests:
        if not tc.is_compression or tc.compliance_info.get("reason") != "missing":
            continue
        refs = [u.key for u in tests if u is not tc and e_ref(u)]
        if refs and tc.rw_source != "request" and on:
            tc.rw_override = {"elastic": 0.0}
            tc.rw_source = "auto_uncalibrated_compression"
            w = warn(E.COMPRESSION_ELASTIC_WEIGHT_ZEROED, f"미교정 압축 시험 탄성 가중 0(E 기준 시험 {refs})", test_key=tc.key)
            w["context"] = {"reference_tests": refs}
            warnings.append(w)
        elif not refs:
            warnings.append(warn(E.COMPRESSION_E_UNRELIABLE,
                                 "크로스헤드·C 없음 압축 단독: E가 크게 과소 추정될 수 있음(C 교정·압축계·C 식별 권고)",
                                 test_key=tc.key))


def region_weights_applied(tc: TestCtx, cfg: Any) -> dict[str, Any]:
    w = dict(cfg_get(cfg, "objective.region_weights", None) or {"elastic": 1.0, "plastic": 1.0})
    for r in tc.responses:
        if r.kind == "curve" and r.window.region_weights:
            w.update(dict(r.window.region_weights))
            break
    if tc.rw_override:
        w.update(tc.rw_override)
    return {"elastic": float(w.get("elastic", 1.0)), "plastic": float(w.get("plastic", 1.0)), "source": tc.rw_source}


def aggregate_hints(tests: Sequence[TestCtx], cfg: Any) -> dict[str, float]:
    e0, sy, ep = [], [], []
    for tc in tests:
        h = tc.hints
        if h.get("E0"):
            e0.append(h["E0"])
        if h.get("sigma_y0"):
            sy.append(h["sigma_y0"])
        if h.get("eps_p_max0"):
            ep.append(h["eps_p_max0"])
    out: dict[str, float] = {}
    if e0:
        out["E0"] = float(math.exp(np.mean(np.log(e0))))
    if sy:
        out["sigma_y0"] = float(np.mean(sy))
    if ep:
        out["eps_p_max0"] = float(np.max(ep))
    for tc in tests:  # (1.4) 직접 환산 유동곡선 힌트: 처음 제공한 시험 것
        flow = {k: float(v) for k, v in tc.hints.items() if k.startswith("flow_")}
        if flow:
            out.update(flow)
            break
    return out


def geometry_spec(tc: TestCtx, dims: Mapping[str, float], slots: Sequence[SlotCtx], services: Any,
                  for_rate: bool = False) -> GeometrySpec:
    g = tc.geometry_raw
    kind = str(g.get("kind", "box"))
    if kind == "auto":
        kind = tc.kind
    manifest = tc.manifest
    mslots = {str(m["slot"]): m for m in manifest.get("material_slots") or []}
    region_pid: dict[str, int] = {}
    layers: tuple[tuple[str, float], ...] = ()
    if kind == "layered_box":
        region_slots = dict(g.get("region_slots") or {})
        given_pid = dict(g.get("region_part_ids") or {})
        lay = []
        for i, l in enumerate(g.get("layers") or []):
            if isinstance(l, Mapping):  # 요청 모양 {slot, thickness}(엔진 직접 호출·시험 대역)
                lay.append((f"layer:{i}", float(l["thickness"]), l.get("slot")))
            else:  # 계약 모양(module-boundaries.md §4.1 GeometrySpec 원형 dict, plugins.md GeometrySpec.layers):
                name, th = l  # (region 이름 "layer:{i}", 두께 m) — 슬롯은 Backend 의 region_slots
                lay.append((str(name), float(th), region_slots.get(str(name))))
        layers = tuple((name, th) for name, th, _sl in lay)
        for name, _th, sl in lay:
            if sl is None:
                for m in mslots.values():
                    if name in (m.get("regions") or []) or "*" in (m.get("regions") or []):
                        sl = m["slot"]
                        break
            if sl in mslots:
                region_pid[name] = int(mslots[sl]["part_id"])
            elif name in given_pid:
                region_pid[name] = int(given_pid[name])
    elif kind == "stp":
        for bs in g.get("body_slots") or []:
            sl = bs.get("slot")
            if sl in mslots:
                region_pid[f"body:{bs['body']}"] = int(mslots[sl]["part_id"])
        if not region_pid:
            for m in mslots.values():
                for reg_ in m.get("regions") or []:
                    region_pid[str(reg_)] = int(m["part_id"])
    else:
        for m in mslots.values():
            for reg_ in m.get("regions") or ["specimen"]:
                region_pid["specimen" if reg_ == "*" else str(reg_)] = int(m["part_id"])
    stp_path = None
    if kind == "stp":
        if g.get("stp_path"):
            stp_path = Path(g["stp_path"])
        elif g.get("file_id"):
            stp_path = Path(services.workdir("inputs", "stp")) / f"{g['file_id']}.stp"
    placement = dict((manifest.get("specimen") or {}).get("placement") or {})
    placement.update(dict(g.get("placement") or {}))
    keys = tc.geo_keys or ("width", "thickness", "total_length")
    gdims = {k: float(dims[k]) for k in keys if dims.get(k) is not None}
    try:
        rps = tuple(tc.spec.reference_points(manifest, tc.test_input))
    except TypeError:  # 1.3 시그니처
        rps = tuple(tc.spec.reference_points(manifest))
    return GeometrySpec(kind=kind, dimensions=gdims, layers=layers, stack_axis=g.get("stack_axis", "z") or "z",
                        stp_path=stp_path, placement=placement, region_part_ids=region_pid,
                        reference_points=rps)


def build_cases(tc: TestCtx, cfg: Any) -> None:
    tol = float(cfg.get("cases.dimension_merge_rel_tol"))
    groups: list[list[RunCtx]] = []
    keys = set(tc.geo_keys) | {"width", "thickness", "total_length", "span"}

    def ckey(r: RunCtx) -> dict[str, float]:
        return {**{k: v for k, v in r.dims.items() if k in keys}, **r.params_si}

    for rc in tc.runs:
        key = ckey(rc)
        for gr in groups:
            if all(_rel_close(key, ckey(o), tol) for o in gr):
                gr.append(rc)
                break
        else:
            groups.append([rc])
    tc.cases = []
    for n, gr in enumerate(groups, start=1):
        cid = f"{tc.key}-c{n}"
        dims = {k: float(np.mean([r.dims[k] for r in gr if k in r.dims])) for k in
                set().union(*[set(r.dims) for r in gr])}
        params = {k: float(np.mean([r.params_si[k] for r in gr if k in r.params_si])) for k in
                  set().union(*[set(r.params_si) for r in gr])}
        for r in gr:
            r.case_id = cid
        xu = max((at.X_u for r in gr for at in r.aligned.values() if at.ok), default=0.0)
        # (1.7) testspec.md §5.3: 케이스 출력 기준 간격 = min over run·응답 output_dx (`grid_min`이면 1.6 grid_dx_min 그대로)
        dx = min((AL.output_dx(at, cfg) for r in gr for at in r.aligned.values() if at.ok), default=math.inf)
        xf = [r.x_final for r in gr for resp in tc.responses
              if resp.kind == "scalar" and getattr(resp, "evaluate_at", None) == "final_x"
              and resp.response_key not in r.scalar_excluded and resp.response_key in (r.data.scalars or {})
              and r.x_final is not None]
        tc.cases.append(CaseCtx(case_id=cid, test_key=tc.key, run_ids=[r.run.run_id for r in gr], dims=dims,
                                params_si=dict(sorted(params.items())), geometry=GeometrySpec("box", {}), X_u=xu, dx_min=dx,
                                X_final_max=(float(max(xf)) if xf else None)))


def mesh_options(manifest: Mapping[str, Any], kind: str, cfg: Any) -> MeshOptions:
    sp = manifest.get("specimen") or {}
    el = sp.get("element") or {}
    topo = el.get("stp_topology", "tet10") if kind == "stp" else el.get("topology", "hex8")
    sym = "none" if kind == "stp" else str((manifest.get("symmetry") or {}).get("type", "none"))
    idr = sp.get("id_ranges") or {}
    return MeshOptions(
        topology=topo, target_size_m=float(el.get("target_size_m", 0.0005)),
        min_elems_through_thickness=int(el.get("min_elems_through_thickness", 4)),
        max_elements=int(cfg.get("mesh.max_elements")), symmetry=sym,  # type: ignore[arg-type]
        node_id_range=tuple(idr.get("node", (1, 4_999_999))), element_id_range=tuple(idr.get("element", (1, 4_999_999))),
        part_set_id=int(sp.get("part_set_id", 0) or 0), node_set_ids=dict(sp.get("node_sets") or {}))


def mesh_case(tc: TestCtx, cc: CaseCtx, slots: Sequence[SlotCtx], services: Any, warnings: list[dict[str, Any]]) -> None:
    reg, cfg = services.registry, services.config
    cc.geometry = geometry_spec(tc, cc.dims, slots, services)
    kind = cc.geometry.kind
    if kind == "stp" and (tc.manifest.get("symmetry") or {}).get("type", "none") != "none":
        warnings.append(warn(E.SYMMETRY_IGNORED_STP, "STP 형상은 대칭을 적용하지 않음", test_key=tc.key))
    try:
        mesher = reg.create("geometry_mesher", kind)
        vi = [i for i in mesher.validate(cc.geometry) if i.severity == "error"]
        if vi:
            raise EngineFailure(E.MESH_FAILED, "; ".join(f"{i.code}: {i.message}" for i in vi))
        out = Path(services.workdir("cases", cc.case_id, "mesh"))
        cc.mesh = mesher.mesh(cc.geometry, mesh_options(tc.manifest, kind, cfg), out)
    except EngineFailure:
        raise
    except Exception as e:
        raise EngineFailure(E.MESH_FAILED, f"specimen mesh failed for {cc.case_id}: {e!r}") from e
    for w in cc.mesh.warnings:
        warnings.append(warn(w.code, w.message, test_key=tc.key))
    jig = tc.manifest.get("jig")
    if tc.manifest.get("kind", "parametric") == "parametric" and jig:
        try:
            gen = str(jig["generator"])
            jm = reg.create("geometry_mesher", gen)
            pmap = dict(jig.get("params") or {})
            params_si: dict[str, float] = {}
            for k, v in pmap.items():
                if v == "auto":
                    if k == "roller_length":
                        params_si[k] = float(cc.dims.get("width", 0.0)) + 2.0 * float(
                            ((tc.manifest.get("specimen") or {}).get("element") or {}).get("target_size_m", 0.0005))
                    elif k == "platen_size":  # (1.4) recipe.md §4.5.1: factor × 시편 최대 횡치수
                        lat = [float(cc.dims[d]) for d in ("diameter", "bottom_diameter", "top_diameter", "width",
                                                             "thickness") if cc.dims.get(d)]
                        params_si[k] = float(cfg.get("mesh.jig.platen_size_factor")) * (max(lat) if lat else 0.0)
                    continue
                if isinstance(v, str) and v in cc.params_si:
                    params_si[k] = float(cc.params_si[v])
                elif isinstance(v, (int, float)):
                    params_si[k] = float(v)
            if getattr(cc.mesh, "model_dimension", "3d") == "axisym" and "section_elform" not in params_si:
                el = next((m.get("section", {}).get("elform") for m in tc.manifest.get("material_slots") or []
                           if (m.get("section") or {}).get("elform") is not None), None)
                if jig.get("section_elform") is not None:
                    el = jig["section_elform"]
                if el is not None:
                    params_si["section_elform"] = float(el)
            rigid = dict(jig.get("rigid") or {})
            rigid.setdefault("E", float(cfg.get("mesh.jig.rigid_E_pa")))
            rigid.setdefault("poisson", float(cfg.get("mesh.jig.rigid_poisson")))
            rigid.setdefault("density", float(cfg.get("mesh.jig.rigid_density_kg_m3")))
            idr = jig.get("id_ranges") or {}
            js = JigSpec(generator=gen, params_si=params_si, part_ids=dict(jig.get("part_ids") or {}),
                         mids=dict(jig.get("mids") or {}), rigid=rigid, specimen=cc.mesh, symmetry=cc.mesh.symmetry,
                         node_id_range=tuple(idr.get("node", (5_000_000, 5_999_999))),
                         element_id_range=tuple(idr.get("element", (5_000_000, 5_999_999))))
            cc.jig = jm.mesh(js, None, Path(services.workdir("cases", cc.case_id, "mesh")))
        except EngineFailure:
            raise
        except Exception as e:
            raise EngineFailure(E.MESH_FAILED, f"jig mesh failed for {cc.case_id}: {e!r}") from e


def slot_bindings(manifest: Mapping[str, Any], slot_names: Sequence[str]) -> tuple[SlotBinding, ...]:
    out = []
    for m in manifest.get("material_slots") or []:
        if m["slot"] not in slot_names:
            continue
        pids = m.get("part_ids") or [m["part_id"]]
        out.append(SlotBinding(slot=str(m["slot"]), part_ids=tuple(int(p) for p in pids), mid=int(m.get("mid", 0)),
                               secid=int(m.get("secid", 0)), section=dict(m.get("section") or {}),
                               lcid=(int(m["lcid"]) if m.get("lcid") is not None else None)))
    return tuple(out)


def _history_nodes(responses: Sequence[ResponseDef], mesh: MeshResult, jig: JigResult | None) -> tuple[int, ...]:
    refs = dict(mesh.reference_nodes)
    if jig is not None:
        refs.update(jig.reference_nodes)
    ids: set[int] = set()
    for r in responses:
        for ex in r.extractor.values():
            for key in ("node",):
                nd = ex.args.get(key)
                if isinstance(nd, Mapping):
                    if "id" in nd:
                        ids.add(int(nd["id"]))
                    elif nd.get("ref") in refs:
                        ids.add(int(refs[nd["ref"]]))
            for nd in ex.args.get("ref_nodes") or []:
                if isinstance(nd, Mapping):
                    if "id" in nd:
                        ids.add(int(nd["id"]))
                    elif nd.get("ref") in refs:
                        ids.add(int(refs[nd["ref"]]))
    return tuple(sorted(ids))


def engine_params_for(tc: TestCtx, cc: CaseCtx, mode: str, cfg: Any, *, velocity: float | None = None,
                      info: dict[str, Any] | None = None) -> dict[str, float]:
    """(1.7) `info`(선택): 7단계 출력 스텝 수(`steps_requested`·`steps_applied`·`capped`, alignment.output_intervals)."""
    assert cc.mesh is not None
    ep = dict(tc.spec.engine_params(engine_window(tc, cc), mode, cc.mesh))
    if velocity is not None:
        ep["mo_tend"] = ep["mo_dend"] / velocity
    axis = tc.responses[0].axis if tc.responses else "displacement"
    ep.update(AL.output_intervals(cc.dx_min, ep["mo_dend"], ep["mo_tend"], cfg, axis=axis or "displacement", info=info))
    return {k: float(v) for k, v in ep.items()}


def disp_scale(tc: TestCtx, cc: CaseCtx) -> float:
    """매니페스트 symmetry.disp_scale(기본 1). 메시 symmetry none이면 1 (plugins.md §4.2, 1.4)."""
    if cc.mesh is not None and str(cc.mesh.symmetry or "none") == "none":
        return 1.0
    return float((tc.manifest.get("symmetry") or {}).get("disp_scale", 1.0) or 1.0)


def length_basis_ratio(tc: TestCtx, cc: CaseCtx) -> float:
    vals = [float((r.data.meta or {}).get("length_basis_ratio", 1.0)) for r in tc.runs if r.case_id == cc.case_id]
    return float(np.mean(vals)) if vals else 1.0


def engine_window(tc: TestCtx, cc: CaseCtx) -> dict[str, float]:
    """TestSpec.engine_params window: 1.3 키 X_u(x_max) + (1.4) 선택 키(굽힘 등 모르는 TestSpec은 무시)."""
    w: dict[str, float] = {"X_u": cc.X_u, "x_max": cc.X_u}
    if cc.X_final_max is not None:
        w["X_final_max"] = float(cc.X_final_max)
    ds = disp_scale(tc, cc)
    if ds != 1.0:
        w["disp_scale"] = ds
    g = length_basis_ratio(tc, cc)
    if g != 1.0:
        w["length_basis_ratio"] = g
    return w


def field_percentile_p(tc: TestCtx, cfg: Any) -> float | None:
    """(1.4) 압축 유효 범위 p: 설정 `testspec.{name}.valid_range_volume_percentile`이 있는 시험만(testspec.md §13.13)."""
    k = f"testspec.{tc.spec_name}.valid_range_volume_percentile"
    try:
        if k in cfg:
            v = cfg.get(k)
            return float(v) if v is not None else None
    except Exception:
        return None
    return None


def build_sim_case(tc: TestCtx, cc: CaseCtx, slot_names: Sequence[str], cfg: Any,
                   warnings: list[dict[str, Any]] | None = None) -> SimulationCase:
    """(1.7) 1차 해석 방식의 출력 스텝 수를 `cc.output_steps`에 두고, 스텝 수 상한(`alignment.output_max_steps`)에 걸리면
    경고 `OUTPUT_INTERVAL_CAPPED`(test_key, context {steps_requested, steps_applied}, testspec.md §5.3)."""
    assert cc.mesh is not None
    an = (tc.manifest.get("solver") or {}).get("analysis") or {}
    primary = an.get("primary", "implicit")
    fallback = an.get("fallback", "none")
    modes = [primary] + ([fallback] if fallback not in (None, "none", primary) else [])
    infos: dict[str, dict[str, Any]] = {m: {} for m in modes}
    eng = {m: engine_params_for(tc, cc, m, cfg, info=infos[m]) for m in modes}
    p = eng[primary]
    info = infos[primary]
    cc.output_steps = info.get("steps_applied")
    if info.get("capped") and warnings is not None:
        w = warn(E.OUTPUT_INTERVAL_CAPPED, f"{cc.case_id}: 해석 출력 스텝 수 {info.get('steps_requested')} > "
                 f"alignment.output_max_steps — 간격을 늘려 {info.get('steps_applied')}스텝(Ω2 보간 오차가 늘 수 있음)",
                 test_key=tc.key)
        w["context"] = {"steps_requested": info.get("steps_requested"), "steps_applied": info.get("steps_applied")}
        warnings.append(w)
    kw: dict[str, Any] = {"dt_out_s": p["mo_dtout"], "dt_plot_s": p["mo_dtplt"], "dt_max_s": p["mo_dtmax"],
                          "history_nodes": _history_nodes(tc.responses, cc.mesh, cc.jig)}
    fp = field_percentile_p(tc, cfg)
    if fp is not None:
        kw["field_percentile"] = fp
    out = OutputRequest(**kw)
    return SimulationCase(case_id=cc.case_id, test_key=tc.key, recipe_ref=tc.test.recipe.recipe_ref,
                          recipe_dir=Path(tc.test.recipe.store_dir), manifest=tc.manifest, params_si=dict(cc.params_si),
                          engine_params_si=eng, specimen_mesh=cc.mesh, jig_mesh=cc.jig,
                          slots=slot_bindings(tc.manifest, slot_names), responses=tc.responses,
                          analysis_primary=primary, analysis_fallback=fallback, output=out)


def hint_data(tc: TestCtx) -> list[TestData]:
    """정렬 결과(1–4단계)를 담은 TestData — TestSpec.initial_hints 입력."""
    out = []
    for rc in tc.runs:
        at = next((a for a in rc.aligned.values() if a.ok), None)
        if at is None or at.k0 is None:
            continue
        d = rc.data
        out.append(TestData(run_id=d.run_id, x_quantity=d.x_quantity, x=at.x, y=at.y,
                            displacement_source=d.displacement_source, compliance_m_per_n=None, scalars=dict(d.scalars),
                            dimensions={**dict(d.dimensions), **{k: v for k, v in rc.dims.items()}},
                            meta={**dict(d.meta), "k0": at.k0, "x_elastic_end": at.x_e, "X_u": at.X_u, "aligned": True}))
    return out


# ======================================================================================
# (1.8) 탄성 직접 산정 상 — testspec.md §8.9 (방법 해석·적용 조건·직접 산정·종류별 결합·종류별 E)
# ======================================================================================
NOT_APPLICABLE_REASONS = ("mode_b", "geometry", "channel", "test_type", "dynamic", "kinematics_undeclared")


@dataclass
class DirectRun:
    """run 하나의 직접 산정(§8.9.3 ①–④). `inp`는 μ̂·μ 경계 재보정용 변환 입력(변환 전 실패 run은 None)."""

    run_id: str
    est: ED.RunEstimate
    inp: ElasticInput | None = None
    conv: Any = None  # ElasticConversion
    nu: float | None = None
    nu_source: str | None = None  # card | matnexus_declared
    nu_declared: float | None = None
    points: Any = None  # ED.RunPoints (변환 불가 점을 뺀 것)


@dataclass
class DirectTest:
    """시험 하나의 직접 산정·결합 입력(§8.9.9). μ는 압축만: `mu_class`(elastic_direct.MU_CLASSES), β에 쓴 μ·출처(카드 E를
    만든 값 — K1 2회차면 μ̂·`identified_plastic`), `mu_param` = 식별 μ 변수(공유 시험은 리더의 것), `mu0` = μ₀."""

    test_key: str
    kind: str
    runs: list[DirectRun]
    window_rule: str
    uncalibrated: bool = False
    mu_class: str | None = None
    mu_param: str | None = None
    mu0: float | None = None
    mu_source0: str | None = None
    mu_used: float | None = None
    mu_source: str | None = None
    aspect_ratio: float | None = None
    spec: Any = None  # TestSpec 인스턴스(μ̂·μ 경계 재보정의 elastic_conversion)

    def test_input(self) -> ED.TestInput:
        return ED.TestInput(self.test_key, self.kind, [r.est for r in self.runs], self.uncalibrated, self.mu_class)

    @property
    def first_ok(self) -> DirectRun | None:
        return next((r for r in self.runs if r.conv is not None), None)


@dataclass
class ElasticState:
    """잡의 탄성 방법과 종류별 E(testspec.md §8.9, result.md §4.14 `metadata.elastic`).

    `method` = 실제로 쓴 방법(`direct`|`femu`), `external` = `user`(identify 슬롯 `params.E.fixed_value`) | `matnexus_adopted` |
    None. `active` = 엔진이 평가마다 identify 슬롯 `NeutralMaterial.elastic.youngs_modulus`를 시험 종류의 E로 바꿈(direct의 직접
    산정 E 또는 MatNexus 채택 E — plugins.md §3 R13). `E_by_kind` = plastic 단계 FE가 쓰는 종류별 E(단계 확정값), joint가
    종류 E를 풀면 θ `theta_names[k]`가 우선. `rank` = μ 식별 압축의 압축 E 순위(§8.9.9, None = 기본 경로)."""

    method: str = "femu"
    method_requested: str | None = None
    not_applicable: dict[str, Any] | None = None
    unsupported_explicit: dict[str, Any] | None = None  # 명시 direct + 적용 밖 → preflight 400 ELASTIC_METHOD_UNSUPPORTED
    fallback: dict[str, Any] | None = None
    slot: str | None = None
    kinds: list[str] = field(default_factory=list)
    test_kind: dict[str, str] = field(default_factory=dict)
    primary_kind: str | None = None
    kinematics: Any = None
    window: str | None = None
    user_window: Mapping[str, Any] | None = None
    source: str = "computed"
    adopted: Mapping[str, Any] | None = None
    computed: bool = False
    tests: dict[str, DirectTest] = field(default_factory=dict)
    combined: dict[str, ED.KindCombined] = field(default_factory=dict)
    exclude_recommended: bool = False
    external: str | None = None
    active: bool = False
    E_by_kind: dict[str, float] = field(default_factory=dict)
    E_param: ParamSpec | None = None
    theta_names: dict[str, str] = field(default_factory=dict)
    rank: int | None = None
    friction_update: dict[str, Any] | None = None
    joint_kinds: dict[str, str] = field(default_factory=dict)  # 종류 → joint 사유(joint가 그 종류 E를 푸는 종류만)
    joint_bounds: dict[str, tuple[float, float]] = field(default_factory=dict)
    record_eval_index: int | None = None

    @property
    def direct(self) -> bool:
        """direct 모드이고 E를 직접 산정으로 정한다(외부 E 아님)."""
        return self.method == "direct" and self.external is None

    def E_for(self, kind: str | None, theta: Mapping[str, float]) -> float:
        k = kind if kind in self.E_by_kind else self.primary_kind
        n = self.theta_names.get(k)  # type: ignore[arg-type]
        if n is not None and n in theta:
            return float(theta[n])
        return float(self.E_by_kind[k])  # type: ignore[index]


def _slot_card_nu(spec: CalibrationSpec, slot: str | None) -> float | None:
    """슬롯 기준 카드 `reference.elastic.poisson_ratio`(입력값 그대로 — 기본값 0.3을 채우기 전, testspec.md §8.9.4 ν 출처 1)."""
    for s in spec.materials.slots:
        d = dict(s)
        if str(d.get("slot")) != slot:
            continue
        ref = d.get("reference")
        if isinstance(ref, NeutralMaterial):
            return float(ref.elastic.poisson_ratio)
        v = (dict((ref or {}).get("elastic") or {})).get("poisson_ratio") if isinstance(ref, Mapping) else None
        return float(v) if isinstance(v, (int, float)) and math.isfinite(float(v)) else None
    return None


def _declared_nu(rc: RunCtx) -> float | None:
    me = (getattr(rc.run, "specimen_meta", None) or {}).get("matnexus_elastic") or {}
    v = me.get("declared_poisson_ratio") if isinstance(me, Mapping) else None
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) else None


def _not_applicable(spec: CalibrationSpec, tests: Sequence[TestCtx], caps: Any) -> dict[str, Any] | None:
    """testspec.md §8.9.1 적용 조건 (a)–(d) — 첫 위반 `{reason, test_key}`(없으면 None). 순서는 Backend ⑧ 판정과 같다:
    (a) 모드 → (b) 시험마다 TestSpec `elastic_support`(run 변위 원천마다) → (c) 솔버 운동학 선언 → (d) 준정적."""
    if str(spec.materials.mode).upper() != "A":
        return {"reason": "mode_b", "test_key": None}
    for tc in tests:
        fn = getattr(tc.spec, "elastic_support", None)
        if not callable(fn) or tc.modulus_kind is None or not callable(getattr(tc.spec, "elastic_conversion", None)):
            return {"reason": "test_type", "test_key": tc.key}
        srcs = [rc.data.displacement_source for rc in tc.runs] or ["crosshead"]
        for src in dict.fromkeys(srcs):
            r = fn(tc.test_input, tc.kind, src)
            if r is not None:
                return {"reason": str(r), "test_key": tc.key}
    if getattr(caps, "elastic_kinematics", None) is None:
        return {"reason": "kinematics_undeclared", "test_key": None}
    for tc in tests:
        if not tc.quasi_static:
            return {"reason": "dynamic", "test_key": tc.key}
    return None


def _mu_for(tc: TestCtx, by_key: Mapping[str, TestCtx], rc: RunCtx | None) -> tuple[str | None, str | None, float | None, str | None]:
    """압축 μ 분류·β에 쓰는 μ (testspec.md §8.9.4 μ 출처, §8.9.9 정의) → (mu_class, mu_param, μ, mu_source).
    식별(자기 μ 변수) → 초기값·`initial`, 공유 → 리더 μ 변수 초기값·`shared`, 고정 + 값 → 그 값(`fixed_request` |
    `recommended` — 해석 출처 `recommended_<c>`), 값 없는 고정(1.7 재현 설정) → 레시피 `fric`·`fixed_request`."""
    if not tc.is_compression:
        return None, None, None, None
    if tc.share_from is not None:
        lead = by_key.get(tc.share_from)
        pn = lead.own_param("mu") if lead is not None else None
        p = next((q for q in lead.space.params if q.name == pn), None) if (lead is not None and pn) else None
        return "identified", pn, (float(p.initial) if p is not None and p.initial is not None else None), "shared"
    pn = tc.own_param("mu")
    if pn is not None:
        p = next(q for q in tc.space.params if q.name == pn)
        return "identified", pn, (float(p.initial) if p.initial is not None else None), "initial"
    fr = dict(tc.friction or {})
    v = fr.get("value")
    if v is not None:
        rec = str(fr.get("source") or "").startswith("recommended_")
        return ("recommended" if rec else "input"), None, float(v), ("recommended" if rec else "fixed_request")
    fv = (rc.params_si.get("fric") if rc is not None else None)
    return "recipe", None, (float(fv) if fv is not None else None), "fixed_request"


def _aspect_hd(dims: Mapping[str, float]) -> float | None:
    """압축 h₀/D₀(마찰 보정 경고 context — cylinder D₀ = diameter, box 등가 지름 √(4WT/π), testspec.md §8.9.4)."""
    h = dims.get("height")
    if not h:
        return None
    if dims.get("diameter"):
        return float(h) / float(dims["diameter"])
    if dims.get("width") and dims.get("thickness"):
        return float(h) / math.sqrt(4.0 * float(dims["width"]) * float(dims["thickness"]) / math.pi)
    return None


def _direct_run(tc: TestCtx, rc: RunCtx, es: ElasticState, cfg: Any, nu_card: float | None, mu: float | None,
                rule_req: str | None) -> tuple[DirectRun, str]:
    """run 하나: 정렬 결과(§8.9.3 ①) → `ElasticInput` → TestSpec 변환(②) → 창·회귀(③) → E_r = K·E_app(④)."""
    at = next((rc.aligned[r.response_key] for r in tc.responses
               if r.kind == "curve" and r.response_key in rc.aligned and rc.aligned[r.response_key].ok), None)
    rule0 = rule_req or "max_slope_band"
    nu_decl = _declared_nu(rc)
    if at is None:
        return DirectRun(rc.run.run_id, ED.RunEstimate.failure("empty_window", rule0), nu_declared=nu_decl), rule0
    pts = ED.RunPoints.from_aligned(at, fit_mask=AL.toe_fit_mask(at, cfg))
    nu, nu_src = (nu_card, "card") if nu_card is not None else ((nu_decl, "matnexus_declared") if nu_decl is not None
                                                                 else (None, None))
    if nu is None:
        return DirectRun(rc.run.run_id, ED.RunEstimate.failure("no_poisson_ratio", rule0), nu_declared=nu_decl,
                         points=pts), rule0
    inp = ElasticInput(x=pts.x, y=pts.F, dims=dict(rc.dims), x_quantity=rc.data.x_quantity,
                       displacement_source=rc.data.displacement_source, nu=float(nu), mu=mu, kinematics=es.kinematics,
                       friction_beta_coeff=float(cfg_get(cfg, "engine.elastic_direct.friction_beta_coeff", 0.7)))
    try:
        conv = tc.spec.elastic_conversion(inp)
    except (ValueError, KeyError, ZeroDivisionError):
        return DirectRun(rc.run.run_id, ED.RunEstimate.failure("conversion_failed", rule0), inp=inp, nu=nu,
                         nu_source=nu_src, nu_declared=nu_decl, points=pts), rule0
    rule = rule_req or str(conv.default_window)
    eps, sig = np.asarray(conv.strain, dtype=float), np.asarray(conv.stress, dtype=float)
    ok = np.isfinite(eps) & np.isfinite(sig)
    if not np.all(ok):  # 변환 불가 점(NaN)은 엔진이 뺀다(plugins.md §4.5.1)
        fm = pts.fit_mask[ok] if pts.fit_mask is not None else None
        pts = replace(pts, x=pts.x[ok], F=pts.F[ok], fit_mask=fm)
        eps, sig = eps[ok], sig[ok]
    if len(eps) == 0:
        return DirectRun(rc.run.run_id, ED.RunEstimate.failure("conversion_failed", rule), inp=inp, conv=None, nu=nu,
                         nu_source=nu_src, nu_declared=nu_decl, points=pts), rule
    est = ED.estimate_run(rule, eps, sig, pts, cfg, factor=float(conv.factor), user=es.user_window)
    return DirectRun(rc.run.run_id, est, inp=inp, conv=conv, nu=nu, nu_source=nu_src, nu_declared=nu_decl,
                     points=pts), rule


def compute_direct(es: ElasticState, spec: CalibrationSpec, tests: Sequence[TestCtx], cfg: Any) -> None:
    """§8.9.3 시험측 직접 산정(잡 시작 시 1회, FE 0회)과 §8.9.9 종류별 결합. `es.tests`·`es.combined`를 채운다."""
    nu_card = _slot_card_nu(spec, es.slot)
    by_key = {tc.key: tc for tc in tests}
    out: dict[str, DirectTest] = {}
    for tc in tests:
        kind = str(tc.modulus_kind)
        runs: list[DirectRun] = []
        rule = es.window or ""
        mc = mp = ms = None
        mu0 = None
        for rc in tc.runs:
            mc, mp, mu0, ms = _mu_for(tc, by_key, rc)
            dr, rule = _direct_run(tc, rc, es, cfg, nu_card, mu0, es.window)
            runs.append(dr)
        uncal = bool(tc.is_compression and not tc.compliance_info.get("applied")
                     and tc.compliance_info.get("reason") == "missing")
        dims0 = tc.runs[0].dims if tc.runs else {}
        out[tc.key] = DirectTest(tc.key, kind, runs, rule or (es.window or "max_slope_band"), uncal, mc, mp, mu0, ms, mu0,
                                 ms, (_aspect_hd(dims0) if tc.is_compression else None), tc.spec)
    es.tests = out
    es.combined = ED.combine([t.test_input() for t in out.values()], exclude_recommended=es.exclude_recommended)
    es.computed = True


def direct_recombine(es: ElasticState, kind: str,
                     mu_by_test: Mapping[str, float]) -> tuple[ED.KindCombined, dict[str, list[Any]]]:
    """§8.9.9 순위 2 (c)·§8.9.11 (i): 시험별 μ만 바꿔(창·E_app·SE_app·ν 그대로) TestSpec `elastic_conversion`으로 K를 다시 구하고
    같은 run 평균·결합 → (결합, 시험별 run마다 새 변환(변환 전 실패 run은 None)). μ를 주지 않은 시험은 그대로(권장값·레시피
    압축은 자기 μ로 고정한 E_t)."""
    inputs: list[ED.TestInput] = []
    convs: dict[str, list[Any]] = {}
    for t in es.tests.values():
        if t.kind != kind:
            continue
        if t.test_key not in mu_by_test:
            inputs.append(t.test_input())
            continue
        mu = float(mu_by_test[t.test_key])
        ests: list[ED.RunEstimate] = []
        cs: list[Any] = []
        for r in t.runs:
            if r.inp is None or r.conv is None or not r.est.ok:
                ests.append(r.est)
                cs.append(None)
                continue
            conv = t.spec.elastic_conversion(replace(r.inp, mu=mu))
            ests.append(r.est.with_factor(float(conv.factor)))
            cs.append(conv)
        convs[t.test_key] = cs
        inputs.append(ED.TestInput(t.test_key, t.kind, ests, t.uncalibrated, t.mu_class))
    return ED.combine(inputs, exclude_recommended=es.exclude_recommended)[kind], convs


def _elastic_warnings(es: ElasticState, warnings: list[dict[str, Any]]) -> None:
    """direct 모드(직접 산정 E)의 run·시험 경고(testspec.md §8.9.8, result.md §4.10 (1.8) 표)."""
    for t in es.tests.values():
        for r in t.runs:
            e = r.est
            if not e.ok:
                warnings.append(warn(E.ELASTIC_DIRECT_FALLBACK, f"탄성 직접 산정 run 제외({e.fail_reason})", test_key=t.test_key,
                                     run_id=r.run_id, context={"scope": "run", "reason": e.fail_reason}))
                continue
            if e.imprecise:
                warnings.append(warn(E.ELASTIC_DIRECT_IMPRECISE, f"직접 산정 기울기 상대 표준오차 {e.se_rel:.3g} > "
                                     "engine.elastic_direct.se_rel_warn", test_key=t.test_key, run_id=r.run_id,
                                     context={"se_rel": e.se_rel, "points": e.points, "window_rule": e.window_rule}))
            if e.nonlinear:
                warnings.append(warn(E.ELASTIC_WINDOW_NONLINEAR, f"창 반쪽 기울기 비 {e.halves_ratio:.3g} — 창에 꺾임·토우가 섞였을 "
                                     "수 있음(창은 줄이지 않음)", test_key=t.test_key, run_id=r.run_id,
                                     context={"halves_ratio": e.halves_ratio, "se_rel": e.se_rel,
                                              "window_rule": e.window_rule}))
        if t.runs and not any(r.est.ok for r in t.runs):
            warnings.append(warn(E.ELASTIC_DIRECT_FALLBACK, "탄성 직접 산정: 모든 run 제외 — 시험을 결합에서 뺌", test_key=t.test_key,
                                 context={"scope": "test", "reason": "all_runs_failed"}))


def _job_failure(es: ElasticState, slots: Sequence[SlotCtx]) -> dict[str, Any] | None:
    """§8.9.8 잡 실패: 어느 종류 k의 결합 대상이 비거나(`no_test`) 요청 `params.E`의 lower·upper 밖(`out_of_bounds`)."""
    for k in es.kinds:
        c = es.combined.get(k)
        if c is None or c.failure is not None or c.value is None:
            return {"reason": "no_test", "kind": k}
    sc = next((s for s in slots if s.name == es.slot), None)
    o = dict((sc.overrides.get("E") if sc is not None else None) or {})
    lo, hi = o.get("lower"), o.get("upper")
    for k in es.kinds:
        v = float(es.combined[k].value)  # type: ignore[arg-type]
        if (lo is not None and v < float(lo)) or (hi is not None and v > float(hi)):
            return {"reason": "out_of_bounds", "kind": k, "value": v,
                    "bounds": [float(lo) if lo is not None else None, float(hi) if hi is not None else None]}
    return None


def elastic_setup(spec: CalibrationSpec, services: Any, slots: Sequence[SlotCtx], tests: Sequence[TestCtx],
                  warnings: list[dict[str, Any]], *, compute: bool = True, strict: bool = True) -> ElasticState:
    """testspec.md §8.9.1 방법 해석·적용 조건, §8.9.3·§8.9.9 직접 산정(적용 조건을 맞추면 `femu`여도 기록용), §8.9.8 잡 실패 처리,
    §8.9.10 E 출처(외부 E), §8.9.9 순위. FE 평가 없음. `strict=False`(preflight)면 잡 실패 `error`도 예외를 내지 않는다."""
    cfg, reg = services.config, services.registry
    el = dict(spec.elastic or {})
    method = str(el.get("method") or cfg_get(cfg, "engine.elastic_method", "direct") or "direct")
    requested = el["method_requested"] if "method_requested" in el else el.get("method")
    es = ElasticState(method=method, method_requested=(str(requested) if requested is not None else None))
    es.window = el.get("window") or None
    es.user_window = el.get("user_window") or None
    es.source = str(el.get("source") or "computed")
    es.adopted = el.get("adopted")
    ident = [sc for sc in slots if sc.identify]
    es.slot = ident[0].name if ident else None
    for tc in tests:
        k = tc.modulus_kind
        if k is not None:
            es.test_kind[tc.key] = str(k)
            if k not in es.kinds:
                es.kinds.append(str(k))
    es.primary_kind = es.test_kind.get(tests[0].key) if tests else None
    multi = len(es.kinds) > 1
    es.theta_names = {k: (f"{es.slot}.E.{k}" if multi else f"{es.slot}.E") for k in es.kinds}
    try:
        caps = reg.create("solver", reg.resolve_name("solver", spec.solver[0]), dict(spec.solver[1] or {})).capabilities()
    except Exception:  # noqa: BLE001 - 솔버 오류는 Evaluator 가 보고한다
        caps = None
    es.kinematics = getattr(caps, "elastic_kinematics", None)
    na = _not_applicable(spec, tests, caps) if es.slot is not None else {"reason": "mode_b", "test_key": None}
    if method == "direct" and na is not None:
        if es.method_requested == "direct":
            es.unsupported_explicit = dict(na)
        es.method = "femu"
        es.not_applicable = dict(na)
        if na["reason"] == "kinematics_undeclared" and es.method_requested != "direct":
            warnings.append(warn(E.ELASTIC_DIRECT_FALLBACK, "선택 솔버가 탄성 운동학을 선언하지 않아 탄성 직접 산정 대신 femu(1.7 단계)로 "
                                 "돈다", context={"scope": "job", "reason": "kinematics_undeclared"}))
    sc = ident[0] if ident else None
    e_fixed = sc is not None and (sc.overrides.get("E") or {}).get("fixed_value") is not None
    if e_fixed:
        es.external = "user"
    elif es.method == "direct" and es.source == "matnexus_adopted":
        es.external = "matnexus_adopted"
    fd = str(cfg_get(cfg, "testspec.compression.friction_default", "fixed") or "fixed")
    es.exclude_recommended = es.method == "direct" and fd == "fixed"  # §8.9.9 ③ — femu·1.7 재현 설정(10번) 제외
    if na is None and compute and es.slot is not None:
        compute_direct(es, spec, tests, cfg)
    if es.method == "direct" and es.external is None and es.computed:
        _elastic_warnings(es, warnings)
        fail = _job_failure(es, slots)
        if fail is not None:
            on_fail = str(cfg_get(cfg, "engine.elastic_direct.on_failure", "femu") or "femu")
            if on_fail == "error" and strict:
                raise EngineFailure(E.ELASTIC_DIRECT_FAILED, f"탄성 직접 산정 잡 실패({fail['reason']}, 종류 {fail['kind']}) — "
                                                             "engine.elastic_direct.on_failure = error")
            es.method = "femu"
            es.fallback = dict(fail)
            es.exclude_recommended = False
            warnings.append(warn(E.ELASTIC_DIRECT_FALLBACK, f"탄성 직접 산정 잡 실패({fail['reason']}, 종류 {fail['kind']}) — "
                                 "1.7 단계(femu)로 전환", context={"scope": "job", **fail}))
    if es.method == "direct" and es.external is None and es.computed:
        es.E_by_kind = {k: float(es.combined[k].value) for k in es.kinds}  # type: ignore[arg-type]
        comp = es.combined.get("compressive")
        ident_c = any(t.kind == "compressive" and t.mu_class == "identified" for t in es.tests.values())
        es.rank = ED.compression_rank(identified=ident_c, user_input_remaining=bool(comp and comp.user_input_remaining),
                                      other_kinds=len(es.kinds) > 1) if comp is not None else None
        es.active = True
    elif es.external == "matnexus_adopted":
        es.E_by_kind = _adopted_by_kind(es, tests)
        es.active = True
    return es


def _adopted_by_kind(es: ElasticState, tests: Sequence[TestCtx]) -> dict[str, float]:
    """`elastic.source = matnexus_adopted`: 종류 k 시험 run들의 채택 탄성률 평균(같은 종류 값만 — testspec.md §8.9.10)."""
    ad = dict(es.adopted or {})
    out: dict[str, float] = {}
    for k in es.kinds:
        vals = [float(dict(ad[rc.run.run_id])["value"]) for tc in tests if es.test_kind.get(tc.key) == k
                for rc in tc.runs if rc.run.run_id in ad and dict(ad[rc.run.run_id]).get("value") is not None]
        if not vals:
            raise EngineFailure(E.INTERNAL_ERROR, f"elastic.source = matnexus_adopted: 종류 {k}의 채택 탄성률이 없음")
        out[k] = float(np.mean(vals))
    return out


def direct_multi_test_warnings(es: ElasticState, tests: Sequence[TestCtx], warnings: list[dict[str, Any]]) -> None:
    """(1.8) direct 모드 압축: 결합 U_compressive가 미교정 압축뿐이면 `COMPRESSION_E_UNRELIABLE`(다른 종류 시험 유무와 무관,
    testspec.md §8.9.9) — 그 압축 시험마다."""
    comp = es.combined.get("compressive")
    if comp is None or not comp.uncalibrated_only:
        return
    for tk in comp.used:
        warnings.append(warn(E.COMPRESSION_E_UNRELIABLE,
                             "크로스헤드·C 없음 압축만으로 압축 E 결합: 장비 변형이 포함된 겉보기 E(C 교정·압축계·C 식별 권고)",
                             test_key=tk))


def preprocess(spec: CalibrationSpec, services: Any, *, with_meshes: bool = True, strict_elastic: bool = True) -> Prepared:
    """(1.8) `strict_elastic=False`(preflight): 탄성 직접 산정 잡 실패를 `on_failure = error`여도 예외로 올리지 않는다."""
    cfg = services.config
    warnings: list[dict[str, Any]] = []
    issues: list[Issue] = []
    slots = prepare_slots(spec, services, warnings)
    has_plastic = has_plastic_vars(slots)
    tests = prepare_tests(spec, services, has_plastic, warnings, issues)
    es = elastic_setup(spec, services, slots, tests, warnings,
                       compute=not any(i.severity == "error" for i in issues), strict=strict_elastic)
    apply_multi_test_rules(tests, cfg, warnings, direct=es.method == "direct")
    if es.direct:
        direct_multi_test_warnings(es, tests, warnings)
    for tc in tests:
        build_cases(tc, cfg)
        dims0 = tc.cases[0].dims if tc.cases else {}
        params0 = tc.cases[0].params_si if tc.cases else {}
        gs = geometry_spec(tc, dims0, slots, services)
        try:
            tc.hints = {k: float(v) for k, v in tc.spec.initial_hints(hint_data(tc), gs, params0).items()}
        except Exception:
            tc.hints = {}
    hints = aggregate_hints(tests, cfg)
    if es.direct and es.primary_kind in es.E_by_kind:  # (1.8) testspec.md §8.9.10 초기값 힌트 E0 = 주 카드 종류 E_d,k
        hints["E0"] = float(es.E_by_kind[es.primary_kind])  # type: ignore[index]
    finalize_slot_spaces(slots, hints)
    if es.active:  # (1.8) E는 단계 확정값(종류별) — θ에서 뺀다(joint가 풀 때만 종류별 이름으로 들어감, plugins.md §3 R13)
        sc = next(s for s in slots if s.name == es.slot)
        es.E_param = next((p for p in sc.space_local.params if p.name == "E"), None)
        if es.E_param is not None:
            kept = tuple(p for p in sc.space_local.params if p.name != "E")
            kn = {p.name for p in kept}
            sc.space_local = ParamSpace(kept, tuple(c for c in sc.space_local.constraints if all(n in kn for n in c.params)))
    # 전역 θ 공간 (R2·R9)
    params: list[ParamSpec] = []
    cons = []
    fixed_all: dict[str, float] = {}
    for sc in slots:
        if not sc.identify:
            continue
        q = sc.space_local.qualify(sc.name)
        params.extend(q.params)
        cons.extend(q.constraints)
        fixed_all.update({f"{sc.name}.{k}": v for k, v in sc.fixed_values.items()})
    for tc in tests:
        params.extend(tc.space.params)
        cons.extend(tc.space.constraints)
    space = ParamSpace(tuple(params), tuple(cons))
    initial = {p.name: center_value(p) for p in space.params}
    prep = Prepared(spec=spec, slots=slots, tests=tests, space=space, initial=initial, has_plastic=has_plastic,
                    warnings=warnings, issues=issues, hints=hints, elastic=es)
    if with_meshes and not [i for i in issues if i.severity == "error"]:
        names = [s.name for s in slots]
        for tc in tests:
            for cc in tc.cases:
                mesh_case(tc, cc, slots, services, warnings)
                cc.sim_case = build_sim_case(tc, cc, names, cfg, warnings)
    return prep
