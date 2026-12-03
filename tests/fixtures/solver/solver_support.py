"""Impl-Solver 시험 공용 도우미 (tests/{contract,unit}에서 importlib로 읽는다).

* 시편 hex8/tet4 메시·지그 롤러 강체 셸 메시 생성(module-boundaries.md §2 규격) — Impl-Mesh 구현 전 대역.
* 픽스처 레시피(parametric·fixed) → SimulationCase.
* 가짜 배치 스크립트 설정(Config)·동작 지정.
* verify_recipe용 가짜 registry·services.
* (1.4) 압축: 축대칭 원기둥(quad4_axisym)·1/8 육면체 시편, 강체 압판 지그, 압축 레시피 케이스, 가짜 압축 메셔·TestSpec.
  core 1.4 필드(`MeshResult.model_dimension` 등)가 아직 없으면 같은 이름의 필드를 더한 하위 클래스 스텁을 쓴다
  (module-boundaries.md §1 `core/` 규칙: 반영 전 tests/ 안 임시 스텁, 반영 후 core 클래스를 그대로 쓴다).
"""

from __future__ import annotations

import dataclasses
import json
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import yaml

from matobserver.core.config import Config
from matobserver.core.types import (
    ElasticBlock,
    ExtractorRef,
    JigResult,
    MeshQuality,
    MeshResult,
    NeutralMaterial,
    OutputRequest,
    ReferencePointRequest,
    ResponseDef,
    ResponseWindow,
    SimulationCase,
    TableRow,
)
from matobserver.verify.dryrun import output_request, slot_bindings

FIX = Path(__file__).resolve().parent
RECIPES = FIX / "recipes"
FAKE_SCRIPT = FIX / "fake_lsdyna.py"

# 기준 시편(SI): span 64 mm, b 10 mm, h 4 mm, L 80 mm
SPAN, WIDTH, THICK, LENGTH = 0.064, 0.010, 0.004, 0.080
# (1.4) 압축 기준 시편(SI): 원기둥 D 10 mm·h 10 mm(h/D = 1), 육면체 10×10×10 mm
CYL_D, CYL_H = 0.010, 0.010
BOX_W, BOX_T, BOX_H = 0.010, 0.010, 0.010
OUTER_SET_ID = 4_900_001  # 참조 노드 세트 ID 는 4,900,001부터 (module-boundaries.md §2)
# (1.7) 가짜 배치 스크립트의 라이선스 대기·획득 문구(fake_lsdyna.WAIT_MESSAGE·ACQUIRED_MESSAGE)에 맞는 정규식 — 실제 LS-DYNA
# 문구가 아니다(G3-16: 실제 문구는 사내 설정에만)
LICENSE_WAIT_PATTERN = r"license tokens in use, request queued"
LICENSE_ACQUIRED_PATTERN = r"license token granted"


# ======================================================================================
# (1.4) core 타입 스텁 — core 에 필드가 생기면 core 클래스를 그대로 쓴다
# ======================================================================================
from matobserver.core import types as _T  # noqa: E402


def _has(cls: type, name: str) -> bool:
    return name in {f.name for f in dataclasses.fields(cls)}


CORE_14 = all(_has(c, f) for c, f in ((_T.MeshResult, "model_dimension"), (_T.OutputRequest, "field_percentile"),
                                      (_T.Extracted, "field_percentile"), (_T.NeutralMaterial, "family"),
                                      (_T.ResponseDef, "evaluate_at"), (_T.SolverCapabilities, "model_dimensions")))

if _has(MeshResult, "model_dimension"):
    MeshResult14 = MeshResult
else:
    @dataclass(frozen=True)
    class MeshResult14(MeshResult):  # type: ignore[no-redef]
        model_dimension: str = "3d"
        load_axis: str = "z"

if _has(OutputRequest, "field_percentile"):
    OutputRequest14 = OutputRequest
else:
    @dataclass(frozen=True)
    class OutputRequest14(OutputRequest):  # type: ignore[no-redef]
        field_percentile: float | None = None

if _has(ResponseDef, "evaluate_at"):
    ResponseDef14 = ResponseDef
else:
    @dataclass(frozen=True)
    class ResponseDef14(ResponseDef):  # type: ignore[no-redef]
        evaluate_at: str | None = None
        scalar_baseline: float | None = None

if _has(ResponseWindow, "toe_method"):
    ResponseWindow14 = ResponseWindow
else:
    @dataclass(frozen=True)
    class ResponseWindow14(ResponseWindow):  # type: ignore[no-redef]
        toe_method: str | None = None

if _has(NeutralMaterial, "family"):
    NeutralMaterial14 = NeutralMaterial
else:
    @dataclass(frozen=True)
    class NeutralMaterial14(NeutralMaterial):  # type: ignore[no-redef]
        family: str = "j2_plasticity"
        blocks: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)


# ======================================================================================
# 메시 (파일 단위 mm)
# ======================================================================================
def _node_line(nid: int, x: float, y: float, z: float) -> str:
    return f"{nid:>8d}{x:>16.9e}{y:>16.9e}{z:>16.9e}{0:>8d}{0:>8d}"


def specimen_text(nx: int = 8, ny: int = 2, nz: int = 2, *, length_mm: float = LENGTH * 1e3,
                  width_mm: float = WIDTH * 1e3, thick_mm: float = THICK * 1e3, pid: int = 1,
                  topology: str = "hex8", sym_ids=(901, 902), part_set_id: int = 900) -> tuple[str, dict]:
    """quarter 시편 x∈[0,L/2], y∈[0,b/2], z∈[0,h]. 반환 (텍스트, 정보)."""
    lx, ly = length_mm / 2.0, width_mm / 2.0
    nid = {}
    lines = ["*KEYWORD", "$ matobserver mesh",
             f"$ generator=solver_fixture version=1 topology={topology} target_size_mm={lx / nx:g} units=mm-N-s-tonne",
             "$ input_sha256=fixture", "*NODE"]
    k = 0
    for kz in range(nz + 1):
        for jy in range(ny + 1):
            for ix in range(nx + 1):
                k += 1
                nid[(ix, jy, kz)] = k
                lines.append(_node_line(k, lx * ix / nx, ly * jy / ny, thick_mm * kz / nz))
    lines.append("*ELEMENT_SOLID")
    e = 0
    for kz in range(nz):
        for jy in range(ny):
            for ix in range(nx):
                c = [nid[(ix, jy, kz)], nid[(ix + 1, jy, kz)], nid[(ix + 1, jy + 1, kz)], nid[(ix, jy + 1, kz)],
                     nid[(ix, jy, kz + 1)], nid[(ix + 1, jy, kz + 1)], nid[(ix + 1, jy + 1, kz + 1)], nid[(ix, jy + 1, kz + 1)]]
                if topology == "hex8":
                    e += 1
                    lines += [f"{e:>8d}{pid:>8d}", "".join(f"{n:>8d}" for n in c)]
                else:  # tet4: 육면체 하나를 5개 사면체로
                    for t in ((0, 1, 3, 4), (1, 2, 3, 6), (1, 4, 5, 6), (3, 4, 6, 7), (1, 3, 4, 6)):
                        e += 1
                        n4 = [c[i] for i in t]
                        lines += [f"{e:>8d}{pid:>8d}", "".join(f"{n:>8d}" for n in n4 + [n4[3]] * 4)]

    def nset(sid, title, members):
        out = ["*SET_NODE_LIST_TITLE", title, f"{sid:>10d}"]
        for i in range(0, len(members), 8):
            out.append("".join(f"{m:>10d}" for m in members[i:i + 8]))
        return out

    x0 = sorted(v for (i, j, kk), v in nid.items() if i == 0)
    y0 = sorted(v for (i, j, kk), v in nid.items() if j == 0)
    lines += nset(sym_ids[0], "sym_x0", x0) + nset(sym_ids[1], "sym_y0", y0)
    lines += ["*SET_PART_LIST_TITLE", "specimen", f"{part_set_id:>10d}", f"{pid:>10d}", "*END"]
    info = {"node_count": k, "element_count": e, "midspan_bottom": nid[(0, 0, 0)],
            "volume_m3": length_mm * width_mm * thick_mm * 1e-9, "target_size_m": lx / nx * 1e-3}
    return "\n".join(lines) + "\n", info


def write_specimen(out_dir: Path, **kw) -> MeshResult:
    out_dir.mkdir(parents=True, exist_ok=True)
    text, info = specimen_text(**kw)
    p = out_dir / "specimen.k"
    p.write_text(text, newline="\n")
    h = kw.get("thick_mm", THICK * 1e3) * 1e-3
    return MeshResult(
        mesh_path=p, node_count=info["node_count"], element_count=info["element_count"],
        regions={"specimen": {"part_id": kw.get("pid", 1), "element_count": info["element_count"], "volume_m3": info["volume_m3"]}},
        volume_m3=info["volume_m3"], reference_volume_m3=info["volume_m3"],
        bbox_m=((0.0, 0.0, 0.0), (LENGTH / 2, WIDTH / 2, h)),
        reference_nodes={"midspan_bottom": info["midspan_bottom"]}, node_sets={"sym_x0": 901, "sym_y0": 902},
        top_z_at_load_m=h, bottom_z_m=0.0, symmetry="quarter",
        quality=MeshQuality(1.0, 1.0, kw.get("nz", 2)), target_size_used_m=info["target_size_m"], warnings=())


def jig_text(*, span_mm: float = SPAN * 1e3, r_ind: float = 5.0, r_sup: float = 5.0, h_top: float = THICK * 1e3,
             roller_half: float = 6.0, n_arc: int = 6, ny: int = 2, node0: int = 5_000_001, elem0: int = 5_000_001,
             pids=(1001, 1002), mids=(1001, 1002), rigid=(2.1e11, 0.3, 7850.0), with_materials: bool = True,
             indenter_z0: float | None = None) -> tuple[str, dict]:
    """quarter 지그: 압자(중심 x=0, z=h_top+R, 1/4 원호) + 지지 롤러(중심 x=span/2, z=−R, 반원호). 강체 셸."""
    lines = ["*KEYWORD", "$ matobserver mesh",
             "$ generator=solver_fixture.jig version=1 topology=shell4 target_size_mm=1 units=mm-N-s-tonne",
             "$ input_sha256=fixture", "*NODE"]
    nid = node0
    eid = elem0
    elems = []
    refs = {}
    z_ind = h_top if indenter_z0 is None else indenter_z0
    for which, (pid, cx, cz, r, th0, th1) in enumerate(
            [(pids[0], 0.0, z_ind + r_ind, r_ind, 0.0, math.pi / 2), (pids[1], span_mm / 2, -r_sup, r_sup, -math.pi / 2, math.pi / 2)]):
        grid = {}
        for i in range(n_arc + 1):
            th = th0 + (th1 - th0) * i / n_arc
            if which == 0:
                x, z = cx + r * math.sin(th), cz - r * math.cos(th)
            else:
                x, z = cx + r * math.sin(th), cz + r * math.cos(th)
            for j in range(ny + 1):
                grid[(i, j)] = nid
                lines.append(_node_line(nid, x, roller_half * j / ny, z))
                nid += 1
        ref_i = 0 if which == 0 else n_arc // 2
        refs["indenter_ref" if which == 0 else "support_top"] = grid[(ref_i, 0)]
        for i in range(n_arc):
            for j in range(ny):
                elems.append((eid, pid, grid[(i, j)], grid[(i + 1, j)], grid[(i + 1, j + 1)], grid[(i, j + 1)]))
                eid += 1
    lines.append("*ELEMENT_SHELL")
    lines += ["".join(f"{v:>8d}" for v in el) for el in elems]
    if with_materials:
        for pid, mid in zip(pids, mids):
            lines += ["*PART", f"jig {pid}", "".join(f"{v:>10d}" for v in (pid, pid, mid))]
            lines += ["*SECTION_SHELL", "".join(f"{v:>10d}" for v in (pid, 2)) + f"{1.0:>10.4f}" + f"{2.0:>10.1f}",
                      "".join(f"{0.5:>10.1f}" for _ in range(4))]
            lines += ["*MAT_RIGID", f"{mid:>10d}{rigid[2] * 1e-12:>10.3E}{rigid[0] * 1e-6:>10.1f}{rigid[1]:>10.3f}",
                      f"{0.0:>10.1f}{0:>10d}{0:>10d}", f"{0.0:>10.1f}"]
    lines.append("*END")
    return "\n".join(lines) + "\n", refs


def write_jig(out_dir: Path, **kw) -> JigResult:
    out_dir.mkdir(parents=True, exist_ok=True)
    text, refs = jig_text(**kw)
    p = out_dir / "jig.k"
    p.write_text(text, newline="\n")
    return JigResult(mesh_path=p, reference_nodes=refs, part_ids={"indenter": 1001, "support": 1002})


# ======================================================================================
# 레시피 → SimulationCase
# ======================================================================================
def load_manifest(recipe: str | Path) -> dict:
    d = RECIPES / recipe if isinstance(recipe, str) else Path(recipe)
    return yaml.safe_load((d / "manifest.yaml").read_text())


def responses_from_manifest(manifest: Mapping[str, Any], axis: str = "displacement", *,
                            include_scalars: bool = True) -> tuple[ResponseDef, ...]:
    """매니페스트 responses → ResponseDef. (1.4) scalar(`evaluate_at`)·`window.toe_method` 포함(core 반영 전에는 스텁)."""
    out = []
    for r in manifest["responses"]:
        kind = r.get("kind", "curve")
        if kind == "scalar" and not include_scalars:
            continue
        alt = (r.get("alt_axes") or {}).get(axis) if axis != "displacement" else None
        ex = {**r["extractor"], **(alt or {})}
        refs = {k: ExtractorRef(name=v["name"], args={a: b for a, b in v.items() if a != "name"}) for k, v in ex.items()}
        w = r.get("window") or {}
        win_kw = {"toe_method": w["toe_method"]} if w.get("toe_method") else {}
        window = ResponseWindow14(w.get("x_min"), w.get("x_max"), w.get("split", "auto"), w.get("region_weights"), **win_kw)
        extra = {}
        if kind == "scalar":
            extra = {"evaluate_at": r.get("evaluate_at"), "scalar_baseline": r.get("scalar_baseline")}
        out.append(ResponseDef14(response_key=r["response_key"], kind=kind, test_channel=r["test_channel"],
                                 axis=None if kind == "scalar" else axis, extractor=refs, weight=float(r.get("weight", 1.0)),
                                 window=window, **extra))
    return tuple(out)


def engine_params(mode: str, x_u: float, h: float, cfg: Config | None = None, *, disp_scale: float = 1.0) -> dict[str, float]:
    """mo_dend = 1.05·X_u / disp_scale (압축 eighth: 모델 상판 변위 = 전체 변형량 / 2, testspec.md §13.9)."""
    cfg = cfg or Config()
    dend = x_u * 1.05 / disp_scale
    tend = 1.0 if mode == "implicit" else dend / 0.5
    ep = {"mo_dend": dend, "mo_tend": tend, "mo_htop": h, "mo_hbot": 0.0}
    ep.update(output_request(ep, x_u, cfg, disp_scale=disp_scale))
    return ep


def body_material(E: float = 2.0e9, sy: float | None = 4.0e7) -> NeutralMaterial:
    el = ElasticBlock(E, 0.38, 1200.0)
    if sy is None:
        return NeutralMaterial(elastic=el)
    return NeutralMaterial(elastic=el, table=(TableRow(0.0, sy), TableRow(0.01, sy * 1.2), TableRow(0.05, sy * 1.5)))


def make_case(recipe: str, tmp: Path, *, recipe_dir: Path | None = None, mesh: MeshResult | None = None,
              jig: JigResult | None = None, x_u: float | None = None, cfg: Config | None = None,
              params: Mapping[str, float] | None = None, field_percentile: float | None | str = "auto",
              include_scalars: bool = True) -> SimulationCase:
    """픽스처 레시피 → SimulationCase. (1.4) 압축 레시피는 매니페스트(topology·symmetry)로 시편·압판 메시를 고르고,
    `field_percentile`("auto": 압축이면 90)을 OutputRequest 에 싣는다."""
    rdir = recipe_dir or (RECIPES / recipe)
    m = load_manifest(rdir)
    compression = m.get("test_type") == "compression"
    if mesh is None:
        if not compression:
            mesh = write_specimen(tmp / "mesh")
        elif m["specimen"]["element"]["topology"] == "quad4_axisym":
            mesh = write_axisym_specimen(tmp / "mesh")
        elif m["symmetry"]["type"] == "quarter":
            mesh = write_quarter_box(tmp / "mesh")
        else:
            mesh = write_eighth_box(tmp / "mesh")
    if m["kind"] == "parametric" and jig is None:
        jig = write_platen_jig(tmp / "mesh" / "jig", mesh) if compression else write_jig(tmp / "mesh" / "jig")
    if m["kind"] == "fixed":
        jig = None
    if x_u is None:
        x_u = float(m["verification"]["reference_window_m"]) if compression else 0.004
    disp_scale = float((m.get("symmetry") or {}).get("disp_scale", 1.0))
    a = m["solver"]["analysis"]
    modes = {a["primary"]} | ({a["fallback"]} if a.get("fallback", "none") != "none" else set())
    eps = {mode: engine_params(mode, x_u, mesh.top_z_at_load_m, cfg, disp_scale=disp_scale) for mode in sorted(modes)}
    prim = eps[a["primary"]]
    p = {pp["name"]: float(pp["default"]) for pp in m["parameters"]}
    p.update(params or {})
    if field_percentile == "auto":
        field_percentile = 90.0 if compression else None
    out_kw = {"field_percentile": field_percentile} if field_percentile is not None else {}
    return SimulationCase(
        case_id="t1-c1", test_key="t1", recipe_ref=f"{m['recipe_id']}@{m['version']}", recipe_dir=rdir, manifest=m,
        params_si=p, engine_params_si=eps, specimen_mesh=mesh, jig_mesh=jig, slots=slot_bindings(m),
        responses=responses_from_manifest(m, include_scalars=include_scalars), analysis_primary=a["primary"],
        analysis_fallback=a.get("fallback", "none"),
        output=OutputRequest14(prim["mo_dtout"], prim["mo_dtplt"], prim["mo_dtmax"], (), **out_kw))


# ======================================================================================
# 가짜 배치 스크립트
# ======================================================================================
def fake_config(**overrides: Any) -> Config:
    base = {
        "solver.lsdyna.script": str(FAKE_SCRIPT),
        # 사내 .bat 형태(%* → LS-DYNA 키워드 인자, 코어 수는 batch_env MO_NCPU)
        "solver.lsdyna.batch_command": [sys.executable, "{script}", "i={main}", "memory=20m"],
        "solver.poll_interval_s": 0.05,
        "solver.kill_grace_s": 1.0,
        "solver.license_retry.interval_s": 0.1,
        "solver.license_retry.max_wait_s": 0.35,
        "solver.run_timeout_s": 60,
    }
    base.update(overrides)
    return Config(base)


def set_behavior(monkeypatch, tmp: Path, behavior: Mapping[str, Any]) -> Path:
    p = tmp / "fake_behavior.json"
    p.write_text(json.dumps(behavior))
    monkeypatch.setenv("FAKE_LSDYNA_BEHAVIOR", str(p))
    return p


def fake_adapter(**cfg_overrides: Any):
    from matobserver.core.registry import Registry

    reg = Registry.from_paths([FIX.parents[2] / "config" / "plugins.d"])
    return reg.create("solver", "lsdyna", {"config": fake_config(**cfg_overrides)})


# ======================================================================================
# verify_recipe 용 가짜 registry·services
# ======================================================================================
class FakeBoxMesher:
    name = "box"
    version = "0.0.0"
    role = "specimen"

    def __init__(self, options=None) -> None:
        self.calls = []

    def validate(self, spec):
        return []

    def mesh(self, spec, opts, out_dir):
        self.calls.append(opts.size_factor)
        nx = max(2, int(round(8 / opts.size_factor)))
        return write_specimen(Path(out_dir), nx=nx)


class FakeJigMesher:
    name = "jig.bending3p_rollers"
    version = "0.0.0"
    role = "jig"

    def __init__(self, options=None) -> None:
        pass

    def validate(self, spec):
        return []

    def mesh(self, spec, opts, out_dir):
        return write_jig(Path(out_dir), span_mm=spec.params_si["span"] * 1e3, r_ind=spec.params_si["indenter_radius"] * 1e3,
                         r_sup=spec.params_si["support_radius"] * 1e3)


class FakeBending:
    name = "bending"
    version = "0.0.0"

    def __init__(self, options=None) -> None:
        pass

    def reference_points(self, manifest):
        return (ReferencePointRequest("midspan_bottom", {"x": 0.0, "y": 0.0, "z": "min"}),)

    def responses(self, manifest, x_quantity):
        return responses_from_manifest(manifest, x_quantity)

    def engine_params(self, window, mode, mesh):
        return {k: v for k, v in engine_params(mode, window["X_u"], mesh.top_z_at_load_m).items()
                if k in ("mo_dend", "mo_tend", "mo_htop", "mo_hbot")}


class FakeRegistry:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.box = FakeBoxMesher()

    def create(self, plugin_type, name, options=None, **kw):
        if plugin_type == "solver":
            from matobserver.solvers.lsdyna.adapter import LsDynaAdapter

            return LsDynaAdapter({**(options or {}), "config": self.cfg})
        if plugin_type == "test_spec":
            return FakeBending()
        if plugin_type == "geometry_mesher":
            return self.box if name == "box" else FakeJigMesher()
        raise KeyError((plugin_type, name))


class _Never:
    def is_set(self) -> bool:
        return False


@dataclass
class FakeServices:
    root: Path
    config: Config
    registry: Any = None
    owner_kind: str = "recipe_verification"
    owner_id: str = "ver_fixture"
    cancel: Any = field(default_factory=_Never)
    artifacts: list = field(default_factory=list)
    progress_calls: list = field(default_factory=list)

    def workdir(self, *parts: str) -> Path:
        p = self.root / "_recipes" / self.owner_id
        for x in parts:
            p = p / x
        p.mkdir(parents=True, exist_ok=True)
        return p

    def add_artifact(self, path, kind, *, slot=None, test_key=None, modulus_kind=None):  # (1.8) EngineServices 시그니처
        self.artifacts.append((Path(path), kind))
        return f"art_{len(self.artifacts)}"

    def record_eval(self, item):
        pass

    def progress(self, stage, **fields):
        self.progress_calls.append((stage, fields))


# ======================================================================================
# (1.4) 압축 시편·압판 (파일 단위 mm) — Impl-Mesh 구현 전 대역 (module-boundaries.md §2·§2.1)
# ======================================================================================
def _nset(sid: int, title: str, members: list[int]) -> list[str]:
    out = ["*SET_NODE_LIST_TITLE", title, f"{sid:>10d}"]
    for i in range(0, len(members), 8):
        out.append("".join(f"{m:>10d}" for m in members[i:i + 8]))
    return out


def axisym_specimen_text(nr: int = 4, ny: int = 4, *, radius_mm: float = CYL_D * 500.0, height_mm: float = CYL_H * 1e3,
                         top_radius_mm: float | None = None, pid: int = 1, axis_set: int = 904,
                         outer_set: int = OUTER_SET_ID, part_set_id: int = 900) -> tuple[str, dict]:
    """축대칭 원기둥(또는 원뿔대: top_radius_mm) x = r ∈ [0, R(y)], y ∈ [0, h], z = 0. 요소 반시계(§2.1)."""
    rt = radius_mm if top_radius_mm is None else top_radius_mm
    nid: dict[tuple[int, int], int] = {}
    lines = ["*KEYWORD", "$ matobserver mesh",
             f"$ generator=solver_fixture version=1 topology=quad4_axisym target_size_mm={height_mm / ny:g} units=mm-N-s-tonne",
             "$ input_sha256=fixture", "$ axisym_axis=y", "*NODE"]
    k = 0
    for j in range(ny + 1):
        y = height_mm * j / ny
        r_edge = radius_mm + (rt - radius_mm) * j / ny
        for i in range(nr + 1):
            k += 1
            nid[(i, j)] = k
            lines.append(_node_line(k, r_edge * i / nr, y, 0.0))
    lines.append("*ELEMENT_SHELL")
    e = 0
    for j in range(ny):
        for i in range(nr):
            e += 1
            ns = (nid[(i, j)], nid[(i + 1, j)], nid[(i + 1, j + 1)], nid[(i, j + 1)])
            lines.append(f"{e:>8d}{pid:>8d}" + "".join(f"{n:>8d}" for n in ns))
    axis = [nid[(0, j)] for j in range(ny + 1)]
    outer = [nid[(nr, j)] for j in range(ny + 1)]
    lines += _nset(axis_set, "axis", axis) + _nset(outer_set, "outer_surface", outer)
    lines += ["*SET_PART_LIST_TITLE", "specimen", f"{part_set_id:>10d}", f"{pid:>10d}", "*END"]
    vol = math.pi * height_mm / 3.0 * (radius_mm ** 2 + radius_mm * rt + rt ** 2) * 1e-9
    info = {"node_count": k, "element_count": e, "top_center": nid[(0, ny)], "outer": outer, "volume_m3": vol,
            "target_size_m": height_mm / ny * 1e-3}
    return "\n".join(lines) + "\n", info


def write_axisym_specimen(out_dir: Path, **kw) -> MeshResult:
    out_dir.mkdir(parents=True, exist_ok=True)
    text, info = axisym_specimen_text(**kw)
    p = out_dir / "specimen.k"
    p.write_text(text, newline="\n")
    h = kw.get("height_mm", CYL_H * 1e3) * 1e-3
    r = kw.get("radius_mm", CYL_D * 500.0) * 1e-3
    return MeshResult14(
        mesh_path=p, node_count=info["node_count"], element_count=info["element_count"],
        regions={"specimen": {"part_id": kw.get("pid", 1), "element_count": info["element_count"], "volume_m3": info["volume_m3"]}},
        volume_m3=info["volume_m3"], reference_volume_m3=info["volume_m3"], bbox_m=((0.0, 0.0, 0.0), (r, h, 0.0)),
        reference_nodes={"top_center": info["top_center"]},
        node_sets={"axis": kw.get("axis_set", 904), "outer_surface": kw.get("outer_set", OUTER_SET_ID)},
        top_z_at_load_m=h, bottom_z_m=0.0, symmetry="axisym", quality=MeshQuality(1.0, 1.0, kw.get("nr", 4)),
        target_size_used_m=info["target_size_m"], warnings=(), model_dimension="axisym", load_axis="y")


def eighth_box_text(nx: int = 3, ny: int = 3, nz: int = 3, *, width_mm: float = BOX_W * 1e3, thick_mm: float = BOX_T * 1e3,
                    height_mm: float = BOX_H * 1e3, pid: int = 1, sym_ids=(901, 902, 903), part_set_id: int = 900,
                    full_height: bool = False) -> tuple[str, dict]:
    """1/8 육면체 x ∈ [0, W/2], y ∈ [0, T/2], z ∈ [0, h/2] (원점 = 시편 중심, z0 = 높이 중앙면).
    `full_height`: 1/4 전 높이 z ∈ [0, h] (원점 = 바닥면 중심, z0 세트 없음)."""
    lx, ly, lz = width_mm / 2.0, thick_mm / 2.0, height_mm if full_height else height_mm / 2.0
    nid = {}
    lines = ["*KEYWORD", "$ matobserver mesh",
             f"$ generator=solver_fixture version=1 topology=hex8 target_size_mm={lz / nz:g} units=mm-N-s-tonne",
             "$ input_sha256=fixture", "*NODE"]
    k = 0
    for kz in range(nz + 1):
        for jy in range(ny + 1):
            for ix in range(nx + 1):
                k += 1
                nid[(ix, jy, kz)] = k
                lines.append(_node_line(k, lx * ix / nx, ly * jy / ny, lz * kz / nz))
    lines.append("*ELEMENT_SOLID")
    e = 0
    for kz in range(nz):
        for jy in range(ny):
            for ix in range(nx):
                c = [nid[(ix, jy, kz)], nid[(ix + 1, jy, kz)], nid[(ix + 1, jy + 1, kz)], nid[(ix, jy + 1, kz)],
                     nid[(ix, jy, kz + 1)], nid[(ix + 1, jy, kz + 1)], nid[(ix + 1, jy + 1, kz + 1)], nid[(ix, jy + 1, kz + 1)]]
                e += 1
                lines += [f"{e:>8d}{pid:>8d}", "".join(f"{n:>8d}" for n in c)]
    planes = ((sym_ids[0], "sym_x0", 0), (sym_ids[1], "sym_y0", 1)) + (() if full_height else ((sym_ids[2], "sym_z0", 2),))
    for sid, title, sel in planes:
        lines += _nset(sid, title, sorted(v for key, v in nid.items() if key[sel] == 0))
    lines += ["*SET_PART_LIST_TITLE", "specimen", f"{part_set_id:>10d}", f"{pid:>10d}", "*END"]
    info = {"node_count": k, "element_count": e, "top_center": nid[(0, 0, nz)],
            "volume_m3": width_mm * thick_mm * height_mm * 1e-9, "target_size_m": lz / nz * 1e-3}
    return "\n".join(lines) + "\n", info


def write_eighth_box(out_dir: Path, **kw) -> MeshResult:
    out_dir.mkdir(parents=True, exist_ok=True)
    text, info = eighth_box_text(**kw)
    p = out_dir / "specimen.k"
    p.write_text(text, newline="\n")
    w, t, h = (kw.get(k, d) * 1e-3 for k, d in (("width_mm", BOX_W * 1e3), ("thick_mm", BOX_T * 1e3), ("height_mm", BOX_H * 1e3)))
    full = bool(kw.get("full_height"))
    top = h if full else h / 2
    sets = {"sym_x0": 901, "sym_y0": 902} if full else {"sym_x0": 901, "sym_y0": 902, "sym_z0": 903}
    return MeshResult14(
        mesh_path=p, node_count=info["node_count"], element_count=info["element_count"],
        regions={"specimen": {"part_id": kw.get("pid", 1), "element_count": info["element_count"], "volume_m3": info["volume_m3"]}},
        volume_m3=info["volume_m3"], reference_volume_m3=info["volume_m3"], bbox_m=((0.0, 0.0, 0.0), (w / 2, t / 2, top)),
        reference_nodes={"top_center": info["top_center"]}, node_sets=sets,
        top_z_at_load_m=top, bottom_z_m=0.0, symmetry="quarter" if full else "eighth",
        quality=MeshQuality(1.0, 1.0, kw.get("nz", 3)), target_size_used_m=info["target_size_m"], warnings=(),
        model_dimension="3d", load_axis="z")


def write_quarter_box(out_dir: Path, **kw) -> MeshResult:
    """(1.4) 압축 육면체 1/4 대칭 전 높이(하판 포함) — G3-11 비교 기준."""
    return write_eighth_box(out_dir, full_height=True, **kw)


def platen_jig_text(mesh: MeshResult, *, size_factor: float = 2.0, n: int = 4, elform: int = 15, node0: int = 5_000_001,
                    elem0: int = 5_000_001, pids=(1001, 1002), rigid=(2.1e11, 0.3, 7850.0),
                    thick_mm: float = 1.0) -> tuple[str, dict]:
    """강체 압판(plugins.md §4.4.1): 축대칭 = 2D 띠(*SECTION_SHELL ELFORM = 시편 ELFORM), 3D = 정사각 셸판(B-T).
    상판 접촉면 = 시편 윗면, 하판 = 바닥(eighth 는 하판 없음). 참조 노드 = 각 판 첫 노드."""
    axisym = getattr(mesh, "model_dimension", "3d") == "axisym"
    (x0, y0, z0), (x1, y1, z1) = mesh.bbox_m
    top = mesh.top_z_at_load_m * 1e3
    plates = [("platen_top", pids[0], top, +1.0)]
    if mesh.symmetry != "eighth":
        plates.append(("platen_bottom", pids[1], mesh.bottom_z_m * 1e3, -1.0))
    lines = ["*KEYWORD", "$ matobserver mesh",
             f"$ generator=solver_fixture.platens version=1 topology={'quad4_axisym' if axisym else 'shell4'} "
             "target_size_mm=1 units=mm-N-s-tonne", "$ input_sha256=fixture"] + (["$ axisym_axis=y"] if axisym else []) + ["*NODE"]
    nid, eid = node0, elem0
    elems, refs, node_lines = [], {}, []
    for name, pid, face, out_sign in plates:
        if axisym:
            length = size_factor * x1 * 1e3
            grid = {}
            for j, yy in enumerate((face, face + out_sign * thick_mm)):
                for i in range(n + 1):
                    grid[(i, j)] = nid
                    node_lines.append(_node_line(nid, length * i / n, yy, 0.0))
                    nid += 1
            for i in range(n):
                a, b, c, d = grid[(i, 0)], grid[(i + 1, 0)], grid[(i + 1, 1)], grid[(i, 1)]
                elems.append((eid, pid, a, b, c, d) if out_sign > 0 else (eid, pid, a, d, c, b))  # 반시계
                eid += 1
            refs[f"{name}_ref"] = grid[(0, 0)]
        else:
            length = size_factor * max(x1, y1) * 1e3
            grid = {}
            for j in range(n + 1):
                for i in range(n + 1):
                    grid[(i, j)] = nid
                    node_lines.append(_node_line(nid, length * i / n, length * j / n, face))
                    nid += 1
            for j in range(n):
                for i in range(n):
                    elems.append((eid, pid, grid[(i, j)], grid[(i + 1, j)], grid[(i + 1, j + 1)], grid[(i, j + 1)]))
                    eid += 1
            refs[f"{name}_ref"] = grid[(0, 0)]
    lines += node_lines + ["*ELEMENT_SHELL"] + ["".join(f"{v:>8d}" for v in el) for el in elems]
    for name, pid, _, _ in plates:
        lines += ["*PART", f"jig {name}", "".join(f"{v:>10d}" for v in (pid, pid, pid))]
        lines += ["*SECTION_SHELL", "".join(f"{v:>10d}" for v in (pid, elform if axisym else 2)),
                  "".join(f"{thick_mm:>10.1f}" for _ in range(4))]
        lines += ["*MAT_RIGID", f"{pid:>10d}{rigid[2] * 1e-12:>10.3E}{rigid[0] * 1e-6:>10.1f}{rigid[1]:>10.3f}",
                  f"{0.0:>10.1f}{0:>10d}{0:>10d}", f"{0.0:>10.1f}"]
    lines.append("*END")
    return "\n".join(lines) + "\n", refs


def write_platen_jig(out_dir: Path, mesh: MeshResult, **kw) -> JigResult:
    out_dir.mkdir(parents=True, exist_ok=True)
    text, refs = platen_jig_text(mesh, **kw)
    p = out_dir / "jig.k"
    p.write_text(text, newline="\n")
    parts = {"platen_top": 1001} if mesh.symmetry == "eighth" else {"platen_top": 1001, "platen_bottom": 1002}
    return JigResult(mesh_path=p, reference_nodes=refs, part_ids=parts)


def compression_material(E: float = 7.0e10, sy: float | None = 2.0e8) -> NeutralMaterial:
    el = ElasticBlock(E, 0.33, 2700.0)
    if sy is None:
        return NeutralMaterial(elastic=el)
    return NeutralMaterial(elastic=el, table=(TableRow(0.0, sy), TableRow(0.05, sy * 1.25), TableRow(0.2, sy * 1.6),
                                              TableRow(0.5, sy * 2.0)))


class FakeCylinderMesher:
    name = "cylinder"
    version = "0.0.0"
    role = "specimen"

    def __init__(self, options=None) -> None:
        self.calls = []
        self.specs = []

    def validate(self, spec):
        return []

    def mesh(self, spec, opts, out_dir):
        self.calls.append(opts.size_factor)
        self.specs.append((spec, opts))
        n = max(2, int(round(4 / opts.size_factor)))
        d = spec.dimensions
        return write_axisym_specimen(Path(out_dir), nr=n, ny=n, radius_mm=d["diameter"] * 500.0, height_mm=d["height"] * 1e3)


class FakeEighthBoxMesher:
    name = "box"
    version = "0.0.0"
    role = "specimen"

    def __init__(self, options=None) -> None:
        self.calls = []

    def validate(self, spec):
        return []

    def mesh(self, spec, opts, out_dir):
        self.calls.append(opts.size_factor)
        n = max(2, int(round(3 / opts.size_factor)))
        d = spec.dimensions
        return write_eighth_box(Path(out_dir), nx=n, ny=n, nz=n, width_mm=d["width"] * 1e3, thick_mm=d["thickness"] * 1e3,
                                height_mm=d["height"] * 1e3, full_height=opts.symmetry == "quarter")


class FakePlatenMesher:
    name = "jig.compression_platens"
    version = "0.0.0"
    role = "jig"

    def __init__(self, options=None) -> None:
        self.specs = []

    def validate(self, spec):
        return []

    def mesh(self, spec, opts, out_dir):
        self.specs.append(spec)
        return write_platen_jig(Path(out_dir), spec.specimen, elform=int(spec.params_si.get("section_elform", 15)))


class FakeCompression:
    """compression TestSpec 대역 (testspec.md §13: 응답·참조점·engine_params — 검증용 최소 구현)."""

    name = "compression"
    version = "0.0.0"

    def __init__(self, options=None) -> None:
        self.windows = []

    def reference_points(self, manifest, test_input=None):
        axisym = manifest["specimen"]["element"]["topology"] == "quad4_axisym"
        pts = [ReferencePointRequest("top_center", {"x": 0.0, "y": "max"} if axisym else {"x": 0.0, "y": 0.0, "z": "max"})]
        if axisym:
            pts.append(ReferencePointRequest("outer_surface", {"x": "max"}, **({"kind": "node_set"} if _has(ReferencePointRequest, "kind") else {})))
        return tuple(pts)

    def responses(self, manifest, x_quantity):
        return responses_from_manifest(manifest, x_quantity, include_scalars=False)

    def engine_params(self, window, mode, mesh):
        self.windows.append(dict(window))
        ds = float(window.get("disp_scale", 1.0))
        return {k: v for k, v in engine_params(mode, window["X_u"], mesh.top_z_at_load_m, disp_scale=ds).items()
                if k in ("mo_dend", "mo_tend", "mo_htop", "mo_hbot")}


class FakeCompressionRegistry(FakeRegistry):
    def __init__(self, cfg: Config) -> None:
        super().__init__(cfg)
        self.cyl = FakeCylinderMesher()
        self.box8 = FakeEighthBoxMesher()
        self.platens = FakePlatenMesher()
        self.testspec = FakeCompression()

    def create(self, plugin_type, name, options=None, **kw):
        if plugin_type == "test_spec":
            return self.testspec
        if plugin_type == "geometry_mesher":
            return {"cylinder": self.cyl, "box": self.box8, "jig.compression_platens": self.platens}[name]
        return super().create(plugin_type, name, options, **kw)
