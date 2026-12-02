"""레시피 dry-run 검증 `verify_recipe` (module-boundaries.md §4.2, recipe.md §7.2–7.3).

기준 카드(`verification.reference_card`)·기준 치수·기본 파라미터로 실제 덱을 조립해 매니페스트 솔버로 실행한다.
메시는 registry의 GeometryMesher로 직접 생성(호출만), TestSpec도 registry로 얻는다. 정적 검사(§7.1)는 Backend가 먼저 한다.

흐름: 메시 크기 배율(`verification.mesh_convergence.size_factors`)마다 메시 → (parametric) 지그 → SimulationCase →
prepare/run/extract. 기준 실행 = 배율 1.0(없으면 첫 배율). 판정은 `recipe_checks`.

(1.4) 압축(`test_type: compression`): 기준 형상 = 축대칭 레시피(`quad4_axisym`)는 cylinder(치수 diameter) 또는
frustum(top·bottom_diameter), 3D 는 box(층 슬롯이면 layered_box). `reference_window_m` = 전체 변형량 기준 상판 변위 →
engine_params window 에 `disp_scale`(매니페스트 symmetry.disp_scale)·`length_basis_ratio` 1 을 넣는다. 축대칭 지그는
`params_si.section_elform` = 매니페스트 `jig.section_elform` 또는 시편 슬롯 ELFORM(module-boundaries.md §4.3).
OutputRequest.field_percentile = `testspec.compression.valid_range_volume_percentile`. 초기 기울기 = 응답
`window.toe_method`(압축 기본 max_slope), `VERIFY_UNITS` k_th = 압축식(recipe_checks.compression_stiffness).

(1.7) 출력 간격(testspec.md §5.3 「적용 범위」, recipe.md §7.2): `output_rule`(`region`·`grid_min`)과 무관하게 X_u·
grid_points 근사 간격을 그대로 쓰고 `alignment.output_max_steps`만 적용한다. 상한에 걸리면 `VERIFY_RESPONSE` check
`detail`에 `OUTPUT_INTERVAL_CAPPED` 문구(요청·적용 스텝 수)를 덧붙인다(판정 기준 불변 — VerificationReport에는 경고 목록이
없다). `max_slope` 직선성 검사·축소는 recipe_checks.
"""

from __future__ import annotations

import dataclasses
import datetime as _dt
import traceback
import zipfile
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml

from ..core import errors as E
from ..core.config import Config
from ..core.types import (
    ElasticBlock,
    EngineServices,
    Extracted,
    GeometrySpec,
    JigSpec,
    MeshOptions,
    MeshResult,
    NeutralMaterial,
    OutputRequest,
    PreparedRun,
    ResolvedRecipe,
    RunStatus,
    SimulationCase,
    SlotBinding,
    TableRow,
)
from ..deck.assemble import find_damping, find_hardcoded_materials, find_mass_scaling, read_recipe_texts
from . import recipe_checks as rc


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def neutral_from_card_blocks(blocks: Mapping[str, Any]) -> NeutralMaterial:
    e = blocks["elastic"]
    table = blocks.get("table")
    return NeutralMaterial(
        elastic=ElasticBlock(float(e["youngs_modulus"]), float(e["poisson_ratio"]), float(e["density"])),
        table=None if table is None else tuple(TableRow(float(r["plastic_strain"]), float(r["true_stress"])) for r in table),
    )


def load_reference_card(recipe_dir: Path, manifest: Mapping[str, Any]) -> dict[str, NeutralMaterial]:
    rel = manifest["verification"]["reference_card"]
    data = yaml.safe_load((Path(recipe_dir) / rel).read_bytes().decode("utf-8")) or {}
    return {str(slot): neutral_from_card_blocks(blocks) for slot, blocks in data.items()}


def slot_bindings(manifest: Mapping[str, Any]) -> tuple[SlotBinding, ...]:
    out = []
    for s in manifest["material_slots"]:
        pids = s.get("part_ids") or [s["part_id"]]
        out.append(SlotBinding(slot=s["slot"], part_ids=tuple(int(p) for p in pids), mid=int(s["mid"]),
                               secid=int(s["secid"]), section=dict(s.get("section") or {}),
                               lcid=None if s.get("lcid") is None else int(s["lcid"])))
    return tuple(out)


def default_params_si(manifest: Mapping[str, Any]) -> dict[str, float]:
    params = {p["name"]: float(p["default"]) for p in manifest.get("parameters", []) or [] if p.get("default") is not None}
    params.update({k: float(v) for k, v in (manifest["verification"].get("reference_params") or {}).items()})
    return params


def is_compression(manifest: Mapping[str, Any]) -> bool:
    return manifest.get("test_type") == "compression"


def is_axisym(manifest: Mapping[str, Any]) -> bool:
    return ((manifest.get("specimen") or {}).get("element") or {}).get("topology") == "quad4_axisym"


def reference_geometry(manifest: Mapping[str, Any], params_si: Mapping[str, float], testspec: Any) -> GeometrySpec:
    """기준 치수 → GeometrySpec. 슬롯 region에 `layer:<i>`가 있으면 layered_box(층 방향 치수 균등 분할), 아니면 box.
    굽힘: total_length가 없으면 span + 2·overhang (testspec.md §10.1). (1.4) 압축: 축대칭 레시피는 cylinder/frustum,
    layered_box 층 두께는 height 균등 분할(stack z)."""
    dims = {k: float(v) for k, v in (manifest["verification"].get("reference_dimensions") or {}).items()}
    if is_compression(manifest) and is_axisym(manifest):
        kind = "frustum" if ("top_diameter" in dims and "bottom_diameter" in dims) else "cylinder"
        region_part_ids = {str(reg): int(s["part_id"]) for s in manifest["material_slots"] for reg in s.get("regions", []) or []}
        return GeometrySpec(kind=kind, dimensions=dims, placement=dict((manifest.get("specimen") or {}).get("placement") or {}),
                            region_part_ids=region_part_ids, reference_points=tuple(testspec.reference_points(manifest)))
    if not is_compression(manifest) and "total_length" not in dims and "span" in params_si:
        dims["total_length"] = params_si["span"] + 2.0 * params_si.get("overhang", 0.0)
    region_part_ids: dict[str, int] = {}
    layer_regions: list[str] = []
    for s in manifest["material_slots"]:
        for reg in s.get("regions", []) or []:
            region_part_ids[str(reg)] = int(s["part_id"])
            if str(reg).startswith("layer:"):
                layer_regions.append(str(reg))
    kind = "box"
    layers: tuple[tuple[str, float], ...] = ()
    if layer_regions:
        kind = "layered_box"
        n = len(layer_regions)
        stack = dims["height"] if is_compression(manifest) else dims["thickness"]
        layers = tuple((r, stack / n) for r in sorted(layer_regions, key=lambda r: int(r.split(":")[1])))
    return GeometrySpec(kind=kind, dimensions=dims, layers=layers,
                        placement=dict((manifest.get("specimen") or {}).get("placement") or {}),
                        region_part_ids=region_part_ids,
                        reference_points=tuple(testspec.reference_points(manifest)))


def mesh_options(manifest: Mapping[str, Any], cfg: Config, size_factor: float, geometry_kind: str) -> MeshOptions:
    sp = manifest["specimen"]
    el = sp["element"]
    ids = sp.get("id_ranges") or {}
    sym = (manifest.get("symmetry") or {}).get("type", "none")
    topo = el.get("stp_topology", "tet10") if geometry_kind == "stp" else el["topology"]
    return MeshOptions(
        topology=topo, target_size_m=float(el["target_size_m"]),
        min_elems_through_thickness=int(el.get("min_elems_through_thickness", 1)),
        max_elements=int(cfg.get("mesh.max_elements")), size_factor=float(size_factor),
        symmetry="none" if geometry_kind == "stp" else sym,
        node_id_range=tuple(ids.get("node", (1, 4_999_999))), element_id_range=tuple(ids.get("element", (1, 4_999_999))),
        part_set_id=int(sp.get("part_set_id", 0)), node_set_ids=dict(sp.get("node_sets") or {}),
    )


def jig_spec(manifest: Mapping[str, Any], params_si: Mapping[str, float], mesh: MeshResult, cfg: Config,
             geometry: GeometrySpec) -> JigSpec:
    jig = manifest["jig"]
    p: dict[str, float] = {}
    for gen_key, pname in (jig.get("params") or {}).items():
        if pname == "auto":  # 생략 = 생성기 기본(예: platen_size = mesh.jig.platen_size_factor × 최대 횡치수)
            if gen_key == "roller_length":
                el = manifest["specimen"]["element"]
                p[gen_key] = float(geometry.dimensions.get("width", 0.0)) + 2.0 * float(el["target_size_m"])
            continue
        p[gen_key] = float(params_si[pname])
    if is_axisym(manifest):  # (1.4) 축대칭 2D 강체 띠 ELFORM = 시편 슬롯 ELFORM (LS-DYNA 는 2D 요소 종류를 섞지 않는다)
        elform = jig.get("section_elform")
        if elform is None:
            elform = (manifest["material_slots"][0].get("section") or {}).get("elform", 15)
        p["section_elform"] = float(elform)
    rigid = dict(jig.get("rigid") or {
        "E": cfg.get("mesh.jig.rigid_E_pa"), "poisson": cfg.get("mesh.jig.rigid_poisson"),
        "density": cfg.get("mesh.jig.rigid_density_kg_m3")})
    ids = jig.get("id_ranges") or {}
    return JigSpec(generator=jig["generator"], params_si=p, part_ids=dict(jig["part_ids"]), mids=dict(jig["mids"]),
                   rigid={k: float(v) for k, v in rigid.items()}, specimen=mesh,
                   symmetry=(manifest.get("symmetry") or {}).get("type", "none"),
                   node_id_range=tuple(ids.get("node", (5_000_000, 5_999_999))),
                   element_id_range=tuple(ids.get("element", (5_000_000, 5_999_999))))


def output_request(engine_params_si: Mapping[str, float], x_u: float, cfg: Config,
                   history_nodes: Sequence[int] = (), *, disp_scale: float = 1.0,
                   info: dict[str, Any] | None = None) -> dict[str, float]:
    """정렬 7단계(testspec.md §5): dt_out = Δx/(v·k), Δx = X_u / grid_points(격자 간격 근사), dt_plot = tend/frames,
    dt_max = dt_out. 반환은 mo_dtout·mo_dtplt·mo_dtmax (SI). (1.4) X_u 는 전체 변형량 기준이고 mo_dend 는 모델 변위
    (= 전체 / `symmetry.disp_scale`)이므로 기준축 속도 v = mo_dend·disp_scale / mo_tend.

    (1.7) testspec.md §5.3 「적용 범위」: 시험 곡선이 없으므로 `alignment.output_rule`과 무관하게 Δx 는 위 X_u·grid_points
    근사 그대로(`region`의 x_e 대신)이고 스텝 수 상한 `alignment.output_max_steps`만 적용한다 — mo_tend/dt_out > 상한이면
    dt_out = mo_tend/상한. 계산은 엔진 공개 함수 `engine.alignment.output_intervals`(상한 규칙 한 곳). 상한이 null이면 1.6과
    같은 값. `info`(선택)에 `steps_requested`·`steps_applied`·`capped`를 적는다(OUTPUT_INTERVAL_CAPPED 판단용)."""
    from ..engine.alignment import output_intervals  # verify → engine.alignment 순수 함수(B-7)

    tend = float(engine_params_si["mo_tend"])
    dend = float(engine_params_si["mo_dend"])
    dx = x_u / max(int(cfg.get("alignment.grid_points")) - 1, 1)
    return output_intervals(dx, dend * float(disp_scale), tend, cfg, info=info)


def _output_request(prim: Mapping[str, float], field_percentile: float | None) -> OutputRequest:
    """OutputRequest — (1.4) field_percentile 은 core 에 필드가 있을 때만 싣는다(없으면 추출 안 함)."""
    kw: dict[str, Any] = {}
    if field_percentile is not None and "field_percentile" in {f.name for f in dataclasses.fields(OutputRequest)}:
        kw["field_percentile"] = float(field_percentile)
    return OutputRequest(dt_out_s=prim["mo_dtout"], dt_plot_s=prim["mo_dtplt"], dt_max_s=prim["mo_dtmax"],
                         history_nodes=(), **kw)


def slope_method(manifest: Mapping[str, Any], response: Any, cfg: Config) -> str:
    """초기 기울기 맞춤 방법: 응답 window.toe_method > (압축이면 testspec.compression.toe_method) > alignment.toe_method."""
    w = getattr(response, "window", None)
    m = getattr(w, "toe_method", None) if w is not None else None
    if m:
        return str(m)
    if is_compression(manifest):
        try:
            return str(cfg.get("testspec.compression.toe_method"))
        except KeyError:
            return "max_slope"
    try:
        return str(cfg.get("alignment.toe_method"))
    except KeyError:
        return "force_window"


class _DryRun:
    def __init__(self, recipe: ResolvedRecipe, services: EngineServices) -> None:
        self.recipe = recipe
        self.services = services
        self.cfg: Config = services.config
        self.manifest = recipe.manifest
        reg = services.registry
        sname = self.manifest["solver"]["name"]
        self.solver = reg.create("solver", sname, {"config": self.cfg})
        self.testspec = reg.create("test_spec", self.manifest["test_type"], {})
        self.reg = reg
        #: (1.7) 모드 → output_request info (steps_requested·steps_applied·capped) — 마지막 build_case 값
        self.output_info: dict[str, dict[str, Any]] = {}

    def output_capped_note(self) -> str | None:
        """(1.7) dry-run 출력 스텝 수가 `alignment.output_max_steps`에 걸렸으면 check `detail`에 붙일 문구(primary 모드)."""
        a = self.manifest["solver"]["analysis"]
        info = self.output_info.get(a["primary"]) or {}
        if not info.get("capped"):
            return None
        return (f"{E.OUTPUT_INTERVAL_CAPPED}: output steps {info.get('steps_requested')} -> {info.get('steps_applied')} "
                f"(alignment.output_max_steps)")

    def build_case(self, size_factor: float) -> SimulationCase:
        m = self.manifest
        params = default_params_si(m)
        geom = reference_geometry(m, params, self.testspec)
        mesher = self.reg.create("geometry_mesher", geom.kind, {})
        tag = f"s{size_factor:g}"
        mesh = mesher.mesh(geom, mesh_options(m, self.cfg, size_factor, geom.kind), self.services.workdir("mesh", tag))
        jig = None
        if m.get("kind") == "parametric":
            jgen = self.reg.create("geometry_mesher", m["jig"]["generator"], {})
            jig = jgen.mesh(jig_spec(m, params, mesh, self.cfg, geom), None, self.services.workdir("mesh", tag, "jig"))
        responses = tuple(self.testspec.responses(m, "displacement"))
        x_u = float(m["verification"]["reference_window_m"])
        disp_scale = float((m.get("symmetry") or {}).get("disp_scale", 1.0) or 1.0)
        window = {"x_l": 0.0, "x_u": x_u, "X_l": 0.0, "X_u": x_u}
        if is_compression(m):  # (1.4) plugins.md §4.5 engine_params 선택 키
            window.update({"disp_scale": disp_scale, "length_basis_ratio": 1.0})
        a = m["solver"]["analysis"]
        modes = [a["primary"]] + ([a["fallback"]] if a.get("fallback", "none") != "none" else [])
        engine_params: dict[str, dict[str, float]] = {}
        for mode in modes:
            ep = dict(self.testspec.engine_params(window, mode, mesh))
            info: dict[str, Any] = {}
            ep.update(output_request(ep, x_u, self.cfg, disp_scale=disp_scale if is_compression(m) else 1.0, info=info))
            engine_params[mode] = ep
            self.output_info[mode] = info
        prim = engine_params[a["primary"]]
        fp = None
        if is_compression(m):
            try:
                fp = float(self.cfg.get("testspec.compression.valid_range_volume_percentile"))
            except KeyError:
                fp = 90.0
        return SimulationCase(
            case_id="verify-c1", test_key="verify", recipe_ref=self.recipe.recipe_ref, recipe_dir=Path(self.recipe.store_dir),
            manifest=m, params_si=params, engine_params_si=engine_params, specimen_mesh=mesh, jig_mesh=jig,
            slots=slot_bindings(m), responses=responses, analysis_primary=a["primary"],
            analysis_fallback=a.get("fallback", "none"),
            output=_output_request(prim, fp),
        )

    def run_one(self, size_factor: float, materials: Mapping[str, NeutralMaterial]) -> tuple[SimulationCase, PreparedRun, RunStatus, Extracted]:
        case = self.build_case(size_factor)
        prepared = self.solver.prepare(case, materials, self.services.workdir("dryrun", f"s{size_factor:g}"))
        ncpu = int(self.cfg.get("solver.lsdyna.ncpu"))
        status = self.solver.run(prepared, ncpu, float(self.cfg.get("solver.run_timeout_s")), self.services.cancel)
        extracted = self.solver.extract(prepared, status)
        return case, prepared, status, extracted


def _k_th(case: SimulationCase, materials: Mapping[str, NeutralMaterial]) -> float | None:
    """`VERIFY_UNITS` 이론 강성: 굽힘 보 이론 4·E·b·h³/L³, (1.4) 압축 E·A₀/h₀(frustum 식 포함). E = 슬롯 평균."""
    dims = case.manifest["verification"].get("reference_dimensions") or {}
    es = [materials[b.slot].elastic.youngs_modulus for b in case.slots if b.slot in materials]
    if not es:
        return None
    E_avg = sum(es) / len(es)
    if is_compression(case.manifest):
        return rc.compression_stiffness(E_avg, {k: float(v) for k, v in dims.items()})
    span = case.params_si.get("span")
    if span is None or "width" not in dims or "thickness" not in dims:
        return None
    return rc.beam_stiffness(E_avg, float(dims["width"]), float(dims["thickness"]), float(span))


def _bundle(services: EngineServices) -> list[dict[str, str]]:
    src = services.workdir("dryrun")
    out_dir = services.workdir("artifacts")
    path = out_dir / "verification_bundle.zip"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(src.rglob("*")):
            if p.is_file() and not p.is_symlink():
                z.write(p, p.relative_to(src).as_posix())
    return [{"artifact_id": services.add_artifact(path, "verification_bundle"), "kind": "verification_bundle"}]


def verify_recipe(recipe: ResolvedRecipe, services: EngineServices, strict: bool) -> Mapping[str, Any]:
    """recipe.md §7.3 VerificationReport. 검증 실행 자체가 실패하면 status=error (레시피는 rejected)."""
    started = _now()
    report: dict[str, Any] = {"verification_id": services.owner_id, "status": "error", "started_at": started,
                              "finished_at": None, "solver": {"name": recipe.manifest.get("solver", {}).get("name")},
                              "checks": [], "artifacts": []}
    checks: list[dict[str, Any]] = report["checks"]
    try:
        dr = _DryRun(recipe, services)
        report["solver"]["adapter_version"] = getattr(dr.solver, "version", None)
        m = recipe.manifest
        materials = load_reference_card(Path(recipe.store_dir), m)
        missing = [b.slot for b in slot_bindings(m) if b.slot not in materials]
        if missing:
            raise ValueError(f"reference card has no entry for slots {missing}")
        factors = list((m["verification"].get("mesh_convergence") or {}).get("size_factors") or [1.0])
        base_factor = 1.0 if 1.0 in factors else factors[0]
        runs: dict[float, tuple[SimulationCase, PreparedRun, RunStatus, Extracted]] = {}
        for f in [base_factor] + [f for f in factors if f != base_factor]:
            runs[float(f)] = dr.run_one(float(f), materials)
            services.progress("verify", size_factor=float(f), state=runs[float(f)][2].state.value)
        case, prepared, status, extracted = runs[float(base_factor)]
        report["solver"]["version"] = status.solver_version or dr.solver.solver_version()

        checks += rc.check_termination(status)
        resp = rc.check_response(extracted, case.responses, dr.cfg)
        capped = dr.output_capped_note()
        if capped:  # (1.7) 출력 간격을 늘린 dry-run — 응답 점 수에 영향(판정 기준은 그대로)
            resp["detail"] = f"{resp['detail']}; {capped}" if resp.get("detail") else capped
        checks.append(resp)
        main_resp = next((r for r in case.responses if r.kind == "curve"), None)
        curve = extracted.curves.get(main_resp.response_key) if main_resp else None
        method = slope_method(m, main_resp, dr.cfg)
        checks.append(rc.check_units(curve, _k_th(case, materials), str(m.get("kind")), dr.cfg, method=method))
        pen_fn = getattr(dr.solver, "initial_penetration_m", None)
        pen = pen_fn(prepared, status) if callable(pen_fn) else None
        checks.append(rc.check_penetration(curve, pen, dr.cfg, method=method))
        mc = m["verification"].get("mesh_convergence") or {}
        conv_curves = []
        for f in factors:
            c = runs[float(f)][3].curves.get(main_resp.response_key) if main_resp else None
            if c is not None:
                conv_curves.append((float(f), c))
        checks.append(rc.check_mesh_convergence(conv_curves, mc.get("quantities") or ["initial_slope", "force_at_end"], dr.cfg,
                                                method=method))
        ref_csv = m["verification"].get("reference_curve")
        if ref_csv and curve is not None and main_resp is not None:
            checks.append(dict(rc.check_reference_curve(curve, Path(recipe.store_dir) / ref_csv, main_resp, dr.cfg)))
        else:
            checks.append({"code": E.VERIFY_REFERENCE_CURVE, "result": "skipped", "detail": "no reference_curve"})
        texts = read_recipe_texts(case)
        pvals = {k: v for k, v in case.params_si.items()}
        checks.append(rc.warn_check(E.WARN_MASS_SCALING, find_mass_scaling(texts, pvals)))
        checks.append(rc.warn_check(E.WARN_DAMPING, find_damping(texts)))
        checks.append(rc.warn_check(E.WARN_HARDCODED_MATERIAL, find_hardcoded_materials(texts)))
        checks.append(rc.check_ke_ratio(extracted, status.mode_used, dr.cfg))
        checks.append(rc.check_no_fallback(m))
        checks.append(rc.check_compliance(m))
        report["status"] = rc.report_status(checks, strict)
        try:
            report["artifacts"] = _bundle(services)
        except Exception as e:  # 묶음 실패는 판정에 영향 없음
            report["artifacts_error"] = repr(e)
    except Exception as e:
        report["status"] = "error"
        report["error"] = {"message": f"{type(e).__name__}: {e}", "trace": traceback.format_exc(limit=5)}
    report["finished_at"] = _now()
    return report


__all__ = ["verify_recipe", "load_reference_card", "slot_bindings", "reference_geometry", "output_request", "slope_method"]
