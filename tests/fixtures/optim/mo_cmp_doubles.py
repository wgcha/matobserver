"""Impl-Optim 압축(1.4) 테스트 더블·픽스처 빌더 — LS-DYNA·실제 메셔 없이 엔진 G2-압축을 검증.

* 메셔 더블: `cylinder`(축대칭 quad4, MeshResult.model_dimension="axisym"), `box`·`layered_box`(굽힘/압축 배치 겸용),
  `jig.compression_platens`, `jig.bending3p_rollers`.
* `cmp_manifest(...)`: 압축 레시피 매니페스트(축대칭 cylinder 또는 3D eighth/quarter box), `fric` 노출 파라미터.
* `cmp_curve(...)`: `surrogate_compression` 물리로 가상 시험 곡선(G2 노이즈 모델: 가산 N(0, (0.005·max|F|)²), 배럴링
  N(0, (0.005·|D − D₀|)²), 곡선 잡음과 독립 흐름 default_rng([seed, 1]) — module-boundaries.md §5.3 주), `cmp_run`, `cmp_test`.
픽스처 수치(형상·Swift 참값·μ 참값)는 `compression/g2_compression.json`.
"""

from __future__ import annotations

import json
import math
from dataclasses import fields
from pathlib import Path
from typing import Any, ClassVar, Mapping, Sequence

import numpy as np

import mo_optim_doubles as D
from matobserver.core.hashing import sha256_json
from matobserver.core.registry import PluginEntry, Registry, parse_plugin_file
from matobserver.core.types import (
    GeometrySpec,
    Issue,
    JigResult,
    JigSpec,
    MeshOptions,
    MeshQuality,
    MeshResult,
    ResolvedRecipe,
    ResolvedTest,
    RunRecord,
)
from matobserver.core.units import m_to_mm
from matobserver.solvers.surrogate.beam import Uniaxial
from matobserver.solvers.surrogate.compression import compress_layers, compress_uniform

FIX = json.loads((Path(__file__).resolve().parent / "compression" / "g2_compression.json").read_text(encoding="utf-8"))
SEEDS = tuple(range(1, 14))


def _mesh_result(**kw: Any) -> MeshResult:
    have = {f.name for f in fields(MeshResult)}
    extra = {k: kw.pop(k) for k in list(kw) if k not in have}
    m = MeshResult(**kw)
    for k, v in extra.items():  # core 1.4 이전: 속성 부착(엔진·대리모델은 getattr로 읽음)
        object.__setattr__(m, k, v)
    return m


def _write_k(path: Path, nodes, elems, solid: bool = True) -> None:
    lines = ["*KEYWORD", "$ matobserver mesh", "$ generator=double version=0 units=mm-N-s-tonne", "*NODE"]
    for nid, x, y, z in nodes:
        lines.append(f"{nid:8d}{m_to_mm(x):16.9e}{m_to_mm(y):16.9e}{m_to_mm(z):16.9e}{0:8d}{0:8d}")
    lines.append("*ELEMENT_SOLID" if solid else "*ELEMENT_SHELL")
    for eid, pid, ns in elems:
        if solid:
            lines.append(f"{eid:8d}{pid:8d}")
            lines.append("".join(f"{n:8d}" for n in ns))
        else:
            lines.append(f"{eid:8d}{pid:8d}" + "".join(f"{n:8d}" for n in ns))
    lines.append("*END")
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


class CylinderMesherDouble:
    name: ClassVar[str] = "cylinder"
    version: ClassVar[str] = "0.0.1"
    role: ClassVar[str] = "specimen"

    def __init__(self, options=None) -> None:
        self.options = dict(options or {})

    def validate(self, spec) -> list[Issue]:
        d = spec.dimensions
        return [Issue("GEOMETRY_DIMENSION_MISSING", f"missing {k}", "error") for k in ("height", "diameter")
                if not d.get(k) or d[k] <= 0]

    def mesh(self, spec: GeometrySpec, opts: MeshOptions | None, out_dir: Path) -> MeshResult:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        R, h = spec.dimensions["diameter"] / 2.0, spec.dimensions["height"]
        pid = int(spec.region_part_ids.get("specimen", 1))
        rs, ys = np.linspace(0.0, R, 3), np.linspace(0.0, h, 3)
        nodes, idx, nid = [], {}, 0
        for j, y in enumerate(ys):
            for i, r in enumerate(rs):
                nid += 1
                idx[(i, j)] = nid
                nodes.append((nid, float(r), float(y), 0.0))
        elems, eid = [], 0
        for j in range(2):
            for i in range(2):
                eid += 1
                elems.append((eid, pid, [idx[(i, j)], idx[(i + 1, j)], idx[(i + 1, j + 1)], idx[(i, j + 1)]]))
        p = out_dir / "specimen.k"
        _write_k(p, nodes, elems, solid=False)
        vol = math.pi * R * R * h
        return _mesh_result(mesh_path=p, node_count=len(nodes), element_count=len(elems),
                            regions={"specimen": {"part_id": float(pid), "element_count": 4.0, "volume_m3": vol}},
                            volume_m3=vol, reference_volume_m3=vol, bbox_m=((0.0, 0.0, 0.0), (R, h, 0.0)),
                            reference_nodes={"top_center": idx[(0, 2)]}, node_sets={"outer_surface": 4900001},
                            top_z_at_load_m=h, bottom_z_m=0.0, symmetry="axisym", quality=MeshQuality(1.0, 1.0, 2),
                            target_size_used_m=R / 2, warnings=(), model_dimension="axisym", load_axis="y")


class BoxCmpMesherDouble(D.BoxMesherDouble):
    """{width, thickness, height} → 압축 배치(eighth: z ∈ [0, h/2]), 그 밖은 굽힘 더블."""

    name: ClassVar[str] = "box"

    def validate(self, spec) -> list[Issue]:
        if "height" in spec.dimensions:
            return [Issue("GEOMETRY_DIMENSION_MISSING", f"missing {k}", "error") for k in ("height", "width", "thickness")
                    if not spec.dimensions.get(k)]
        return super().validate(spec)

    def mesh(self, spec, opts, out_dir):
        if "height" not in spec.dimensions:
            return super().mesh(spec, opts, out_dir)
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        W, T, H = spec.dimensions["width"], spec.dimensions["thickness"], spec.dimensions["height"]
        sym = opts.symmetry if opts is not None else "none"
        x0 = 0.0 if sym in ("quarter", "eighth") else -W / 2
        y0 = 0.0 if sym in ("quarter", "eighth", "half") else -T / 2
        ztop = H / 2 if sym == "eighth" else H
        regions = []
        if spec.layers:
            acc = 0.0
            total = sum(t for _, t in spec.layers)
            for name, t in spec.layers:
                pid = spec.region_part_ids[name]
                if spec.stack_axis == "z":
                    regions.append((name, pid, y0, T / 2, acc, acc + t))
                else:
                    ylo = -T / 2 + acc
                    regions.append((name, pid, max(ylo, y0), max(ylo + t, y0), 0.0, ztop))
                acc += t
            regions = [r for r in regions if r[3] > r[2] and r[5] > r[4]]
            assert sym != "eighth" or spec.stack_axis != "z", "double: eighth layered z unsupported"
            del total
        else:
            regions.append(("specimen", spec.region_part_ids.get("specimen", 1), y0, T / 2, 0.0, ztop))
        nodes, elems, nid, eid, info = [], [], 0, 0, {}
        xs = np.linspace(x0, W / 2, 3)
        fac = {"quarter": 4.0, "eighth": 8.0, "half": 2.0}.get(sym, 1.0)
        for name, pid, ylo, yhi, zlo, zhi in regions:
            idx = {}
            for i, x in enumerate(xs):
                for j, y in enumerate(np.linspace(ylo, yhi, 3)):
                    for k, z in enumerate(np.linspace(zlo, zhi, 3)):
                        nid += 1
                        idx[(i, j, k)] = nid
                        nodes.append((nid, float(x), float(y), float(z)))
            for i in range(2):
                for j in range(2):
                    for k in range(2):
                        eid += 1
                        elems.append((eid, pid, [idx[(i, j, k)], idx[(i + 1, j, k)], idx[(i + 1, j + 1, k)],
                                                 idx[(i, j + 1, k)], idx[(i, j, k + 1)], idx[(i + 1, j, k + 1)],
                                                 idx[(i + 1, j + 1, k + 1)], idx[(i, j + 1, k + 1)]]))
            info[name] = {"part_id": float(pid), "element_count": 8.0,
                          "volume_m3": float((W / 2 - x0) * (yhi - ylo) * (zhi - zlo) * fac)}
        p = out_dir / "specimen.k"
        _write_k(p, nodes, elems)
        return _mesh_result(mesh_path=p, node_count=len(nodes), element_count=len(elems), regions=info,
                            volume_m3=W * T * H, reference_volume_m3=W * T * H,
                            bbox_m=((x0, y0, 0.0), (W / 2, T / 2, ztop)), reference_nodes={"top_center": 1},
                            node_sets={}, top_z_at_load_m=ztop, bottom_z_m=0.0, symmetry=sym,
                            quality=MeshQuality(1.0, 1.0, 2), target_size_used_m=H / 4, warnings=(),
                            model_dimension="3d", load_axis="z")


class LayeredBoxCmpMesherDouble(BoxCmpMesherDouble):
    name: ClassVar[str] = "layered_box"


class PlatenJigDouble:
    name: ClassVar[str] = "jig.compression_platens"
    version: ClassVar[str] = "0.0.1"
    role: ClassVar[str] = "jig"
    SPECS: list[JigSpec] = []

    def __init__(self, options=None) -> None:
        self.options = dict(options or {})

    def validate(self, spec) -> list[Issue]:
        return []

    def mesh(self, spec: JigSpec, opts, out_dir: Path) -> JigResult:
        PlatenJigDouble.SPECS.append(spec)
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        p = out_dir / "jig.k"
        p.write_text("*KEYWORD\n*END\n", encoding="ascii")
        refs = {"platen_top_ref": 5000001}
        if spec.symmetry != "eighth":
            refs["platen_bottom_ref"] = 5000002
        return JigResult(mesh_path=p, reference_nodes=refs, part_ids=dict(spec.part_ids))


def make_registry(extra: Sequence[PluginEntry] = ()) -> Registry:
    entries = parse_plugin_file(D.OPTIM_YAML)
    m = "mo_cmp_doubles"
    entries += [
        PluginEntry("geometry_mesher", "box", f"{m}:BoxCmpMesherDouble", "0.0.1"),
        PluginEntry("geometry_mesher", "layered_box", f"{m}:LayeredBoxCmpMesherDouble", "0.0.1"),
        PluginEntry("geometry_mesher", "cylinder", f"{m}:CylinderMesherDouble", "0.0.1"),
        PluginEntry("geometry_mesher", "jig.compression_platens", f"{m}:PlatenJigDouble", "0.0.1"),
        PluginEntry("geometry_mesher", "jig.bending3p_rollers", "mo_optim_doubles:JigDouble", "0.0.1"),
    ]
    entries += list(extra)
    return Registry(entries)


# ======================================================================================
# 매니페스트·요청
# ======================================================================================
def cmp_manifest(*, model: str = "axisym", slots: Sequence[str] = ("body",), compliance: float | None = None,
                 layered: bool = False, symmetry: str | None = None, barrel: bool = True,
                 toe_method: str | None = None) -> dict[str, Any]:
    axisym = model == "axisym"
    sym = symmetry or ("axisym" if axisym else "eighth")
    comp = "y" if axisym else "z"
    fs = {"axisym": 2.0 * math.pi, "eighth": 4.0, "quarter": 4.0, "none": 1.0}[sym]
    ds = 2.0 if sym == "eighth" else 1.0
    mslots = []
    for i, s in enumerate(slots):
        sec = {"keyword": "SECTION_SHELL", "elform": 15} if axisym else {"keyword": "SECTION_SOLID", "elform": -2}
        mslots.append({"slot": s, "regions": ([f"layer:{i}"] if layered else ["specimen"]), "part_id": i + 1,
                       "mid": 101 + i, "secid": 101 + i, "lcid": 1101 + i, "section": sec})
    xs = {"name": "nodout_disp", "node": {"ref": "platen_top_ref"}, "component": comp, "sign": -1}
    if sym == "eighth":
        xs["scale"] = "symmetry"
    window = {"split": "auto"}
    if toe_method:
        window["toe_method"] = toe_method
    resp = [{"response_key": "force_disp", "test_channel": "force", "axis": "displacement",
             "extractor": {"y": {"name": "rcforc_resultant", "contact_id": 1, "side": "master", "component": comp,
                                 "sign": -1, "scale": "symmetry"}, "x": xs},
             "alt_axes": {"strain_platen": {"x": ({"name": "nodout_rel_disp", "node": {"ref": "platen_top_ref"},
                                                   "ref_nodes": [{"ref": "platen_bottom_ref"}], "component": comp,
                                                   "sign": -1} if sym != "eighth" else dict(xs))}},
             "weight": 1.0, "window": window}]
    if barrel:
        resp.append({"response_key": "barrel_diameter", "kind": "scalar", "test_channel": "barrel_diameter",
                     "extractor": {"value": {"name": "nodout_radial_max", "node_set": {"ref": "outer_surface"},
                                             "axis": "y"}, "x": dict(xs)}, "evaluate_at": "final_x"})
    m = {
        "schema_version": "1.0", "recipe_id": f"cmp-{sym}-test", "version": 1, "kind": "parametric",
        "test_type": "compression", "title": "compression test", "unit_system": "mm-N-s-tonne",
        "solver": {"name": "surrogate_compression", "analysis": {"primary": "implicit", "fallback": "explicit"}},
        "deck": {"main": "deck/main.k", "controls": {"implicit": "deck/controls_implicit.k"}, "files": []},
        "symmetry": {"type": sym, "planes": [], "force_scale": fs, "disp_scale": ds},
        "specimen": {"geometry_kinds": (["cylinder", "frustum"] if axisym else ["box", "layered_box", "stp"]),
                     "element": {"topology": "quad4_axisym" if axisym else "hex8", "target_size_m": 0.0005,
                                 "min_elems_through_thickness": 4},
                     "part_set_id": 900,
                     "node_sets": ({"axis": 904} if axisym else {"sym_x0": 901, "sym_y0": 902, "sym_z0": 903}),
                     "placement": ({"radial_axis": "x", "load_axis": "-y", "origin": "axis_bottom"} if axisym else
                                   {"load_axis": "-z", "origin": "centroid"})},
        "material_slots": mslots,
        "parameters": [{"name": "fric", "type": "R", "dimension": "dimensionless", "unit_si": "1", "default": 0.1,
                        "range": [0.0, 1.0], "matnexus_key": None}],
        "responses": resp,
        "compliance": ({"value_m_per_n": compliance, "method": "rigid_block", "calibrated_at": "2026-11-01"}
                       if compliance is not None else None),
        "jig": {"generator": "jig.compression_platens",
                "part_ids": ({"platen_top": 1001} if sym == "eighth" else {"platen_top": 1001, "platen_bottom": 1002}),
                "mids": ({"platen_top": 1001} if sym == "eighth" else {"platen_top": 1001, "platen_bottom": 1002}),
                "params": {"platen_size": "auto"},
                "reference_nodes": (["platen_top_ref"] if sym == "eighth" else ["platen_top_ref", "platen_bottom_ref"])},
    }
    return m


def swift(ep, K, e0, n):
    return K * (e0 + np.asarray(ep)) ** n


def swift_card(E, K, e0, n, max_strain=2.0, points=600):
    ep = np.concatenate([[0.0], np.geomspace(1e-6, max_strain, points)])
    return Uniaxial.from_card(E, list(zip(ep, swift(ep, K, e0, n))))


def cmp_curve(*, E: float, swift_p: tuple[float, float, float] | None, D0: float, h0: float, mu: float,
              strain_max: float, noise: float = 0.0, seed: int = 0, C: float = 0.0, n: int = 2000,
              opts: Mapping[str, float] | None = None, kind: str = "cylinder", A0: float | None = None):
    """(x_crosshead, F, D_true, D_noisy, εp_end). x = δ + C·F_true. 곡선 잡음 default_rng(seed), 배럴링 잡음 default_rng([seed, 1])(독립 흐름)."""
    o = {"sticking_mu": 0.5, "friction_ramp_strain": 0.002, "barrel_coeff": 0.25, **dict(opts or {})}
    uni = swift_card(E, *swift_p) if swift_p else Uniaxial.from_card(E, None)
    d = np.linspace(0.0, strain_max * h0, n)
    A0 = A0 if A0 is not None else math.pi * D0**2 / 4.0
    r = compress_uniform(uni, h0, A0, d, mu, kind=kind, sticking_mu=o["sticking_mu"], ramp=o["friction_ramp_strain"],
                         barrel_coeff=o["barrel_coeff"])
    F = r["F"].copy()
    D_true = float(r["D"][-1]) if kind == "cylinder" else None
    D_noisy = D_true
    if noise > 0:
        F = F + np.random.default_rng(seed).normal(0.0, noise * float(np.max(np.abs(F))), F.shape)
        F[0] = 0.0
        if D_true is not None:  # 배럴링 잡음: 곡선 잡음과 독립 흐름(점 수와 무관, 계약 §5.3 주)
            D_noisy = D_true + np.random.default_rng([seed, 1]).normal(0.0, noise * abs(D_true - D0))
    x = d + C * r["F"]
    return x, F, D_true, D_noisy, float(r["eps_p"][-1])


def cmp_run(run_id: str, x, F, *, dims: Mapping[str, float], barrel: float | None = None, test_speed: float = 1e-5,
            specimen_meta: Mapping[str, Any] | None = None, channel: str = "displacement",
            temperature: float = 296.15) -> RunRecord:
    ch = {"force": np.asarray(F, dtype=float), channel: np.asarray(x, dtype=float)}
    kw = dict(run_id=run_id, test_type_key="compression", channels=ch, specimen_dimensions=dict(dims),
              conditions={"temperature": temperature, "test_speed": test_speed}, instrument="UTM-02",
              specimen_id=f"C-{run_id}", material_id=None, source_sha256=None,
              fetched_hash=sha256_json({"x": list(map(float, x)), "F": list(map(float, F))}),
              scalars=({"barrel_diameter": float(barrel)} if barrel is not None else {}))
    if any(f.name == "specimen_meta" for f in fields(RunRecord)):
        kw["specimen_meta"] = dict(specimen_meta or {"curve_origin": "measured"})
    return RunRecord(**kw)


def cmp_test(test_key: str, runs, manifest, geometry, *, store_dir: Path, friction=None, weight: float = 1.0,
             displacement_channel: str = "auto", region_weights=None, compliance=None, extensometer=None,
             test_type: str = "compression") -> ResolvedTest:
    rr = ResolvedRecipe(recipe_ref=f"{manifest['recipe_id']}@{manifest['version']}",
                        content_hash=sha256_json(manifest), store_dir=store_dir, manifest=manifest)
    kw = dict(test_key=test_key, test_type=test_type, recipe=rr, geometry=dict(geometry), runs=tuple(runs),
              displacement_channel=displacement_channel, recipe_params_si={}, user_window={}, weight=weight)
    have = {f.name for f in fields(ResolvedTest)}
    ext = {"friction": friction, "region_weights": region_weights, "compliance": compliance, "extensometer": extensometer}
    for k, v in ext.items():
        if v is not None and k in have:
            kw[k] = v
    t = ResolvedTest(**kw)
    for k, v in ext.items():
        if v is not None and k not in have:
            object.__setattr__(t, k, v)
    return t


# ======================================================================================
# 엔진 경로 시험용 어댑터 더블 (O-26 생략 사유, O-38 유효 범위)
# ======================================================================================
from matobserver.solvers.surrogate.compression import SurrogateCompressionAdapter as _SC  # noqa: E402


class FailAtMuAdapter(_SC):
    """옵션 fail_mu(기본 0.3)인 fric 케이스를 ERROR로 (friction_check run_failed)."""

    name: ClassVar[str] = "fail_mu_cmp"
    version: ClassVar[str] = "0.0.1"

    def prepare(self, case, materials, workdir, mode=None, overrides=None):
        fm = float(self.options.get("fail_mu", 0.3))
        if abs(float(case.params_si.get("fric", -1.0)) - fm) < 1e-12:
            case = __import__("dataclasses").replace(case, manifest={**case.manifest, "surrogate": {"force_state": "error"}})
        return super().prepare(case, materials, workdir, mode, overrides)


class PercentileAdapter(_SC):
    """field_percentile = 옵션 ratio × field_max (O-38: min(field_max, p90) 두 경우)."""

    name: ClassVar[str] = "pct_cmp"
    version: ClassVar[str] = "0.0.1"

    def extract(self, prepared, status):
        ex = super().extract(prepared, status)
        r = float(self.options.get("ratio", 0.8))
        fp = getattr(ex, "field_percentile", {}) or {}
        new = {s: {"p": v["p"], "value": v["value"] * r} for s, v in fp.items()}
        try:
            object.__setattr__(ex, "field_percentile", new)
        except Exception:
            pass
        return ex


def double_entries() -> list[PluginEntry]:
    m = "mo_cmp_doubles"
    return [PluginEntry("solver", "fail_mu_cmp", f"{m}:FailAtMuAdapter", "0.0.1"),
            PluginEntry("solver", "pct_cmp", f"{m}:PercentileAdapter", "0.0.1"),
            PluginEntry("solver", "spy_beam", "mo_optim_doubles:SpyAdapter", "0.0.1")]
