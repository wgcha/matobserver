"""GeometryMesher 계약 테스트 G1–G17 (plugins.md §5.4). 소유: Impl-Mesh.

G1–G12: 레지스트리 `geometry_mesher` 의 enabled 항목마다 매개변수화한다(conftest `plugin_name`).
항목별 대표 케이스(_CASES)를 돌리며, 해당 플러그인에 의미 없는 항목(예: 지그의 체적)은 skip 사유를 남긴다.
(1.4) 압축 케이스(box 압축 배치·cylinder·frustum·jig.compression_platens)도 같은 G1–G12 를 돈다.
G13–G17(1.4): 대상 플러그인이 정해져 있어 레지스트리에서 이름으로 만든다(매개변수화 없음).
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from matobserver.core import types as T
from matobserver.mesh import kfile

PLUGIN_TYPE = "geometry_mesher"

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "mesh"
REF = (T.ReferencePointRequest("midspan_bottom", {"x": 0.0, "y": 0.0, "z": "min"}),
       T.ReferencePointRequest("top_end", {"x": "max", "y": 0.0, "z": "max"}))
DIMS = {"width": 0.010, "thickness": 0.004, "total_length": 0.080}
SET_IDS = {"sym_x0": 901, "sym_y0": 902, "sym_z0": 903, "axis": 904}
#: (1.4) 압축 치수·참조점 (testspec.md §13.7)
CDIMS = {"width": 0.010, "thickness": 0.008, "height": 0.012}
CREF = (T.ReferencePointRequest("top_center", {"x": 0.0, "y": 0.0, "z": "max"}),
        T.ReferencePointRequest("bottom_corner", {"x": "max", "y": "max", "z": "min"}))
CYL = {"height": 0.010, "diameter": 0.010}
FRU = {"height": 0.008, "top_diameter": 0.007, "bottom_diameter": 0.010}


def ref(name: str, locate: dict, kind: str = "node") -> T.ReferencePointRequest:
    """ReferencePointRequest(kind) — core 타입에 1.4 `kind` 필드가 아직 없으면 인스턴스 속성으로 붙인다."""
    try:
        return T.ReferencePointRequest(name, locate, kind=kind)  # type: ignore[call-arg]
    except TypeError:
        rp = T.ReferencePointRequest(name, locate)
        object.__setattr__(rp, "kind", kind)
        return rp


AREF = (ref("top_center", {"x": 0.0, "y": "max"}), ref("outer_surface", {"x": "max"}, "node_set"),
        ref("gauge_top", {"x": "max", "y": 0.006}))


def _opts(topology="hex8", h=0.001, sym="quarter", max_elements=200_000, mins=4) -> T.MeshOptions:
    if topology == "quad4_axisym":
        sym = "axisym"
    return T.MeshOptions(topology=topology, target_size_m=h, min_elems_through_thickness=mins,
                         max_elements=max_elements, symmetry=sym, part_set_id=900, node_set_ids=SET_IDS)


def _specimen_cases(name: str) -> list[tuple[str, T.GeometrySpec, T.MeshOptions]]:
    if name == "box":
        spec = T.GeometrySpec(kind="box", dimensions=DIMS, region_part_ids={"specimen": 1}, reference_points=REF)
        comp = T.GeometrySpec(kind="box", dimensions=CDIMS, region_part_ids={"specimen": 1}, reference_points=CREF)
        return [(f"{s}-{t}", spec, _opts(t, sym=s)) for s, t in
                (("quarter", "hex8"), ("half", "tet4"), ("none", "tet10"))] + \
            [(f"comp-{s}-{t}", comp, _opts(t, sym=s)) for s, t in (("eighth", "hex8"), ("none", "tet10"))]
    if name == "layered_box":
        z = T.GeometrySpec(kind="layered_box", dimensions=DIMS, layers=(("layer:0", 0.001), ("layer:1", 0.003)),
                           stack_axis="z", region_part_ids={"layer:0": 11, "layer:1": 12}, reference_points=REF)
        y = T.GeometrySpec(kind="layered_box", dimensions=DIMS,
                           layers=(("layer:0", 0.001), ("layer:1", 0.002), ("layer:2", 0.001)), stack_axis="y",
                           region_part_ids={"layer:0": 11, "layer:1": 12, "layer:2": 13}, reference_points=REF)
        return [("z-quarter-hex8", z, _opts("hex8", sym="quarter")),
                ("y-none-tet4", y, _opts("tet4", h=0.0015, sym="none"))]
    if name in ("cylinder", "frustum"):
        spec = T.GeometrySpec(kind=name, dimensions=CYL if name == "cylinder" else FRU, region_part_ids={"specimen": 1},
                              reference_points=AREF)
        return [(f"{name}-h0.5", spec, _opts("quad4_axisym", h=0.0005)),
                (f"{name}-h1", spec, _opts("quad4_axisym", h=0.001))]
    if name == "stp":
        one = T.GeometrySpec(kind="stp", dimensions={}, stp_path=FIX / "block.stp",
                             region_part_ids={"body:0": 1}, reference_points=REF)
        two = T.GeometrySpec(kind="stp", dimensions={}, stp_path=FIX / "two_body.stp",
                             region_part_ids={"body:0": 21, "body:1": 22}, reference_points=REF)
        return [("block-tet10", one, _opts("tet10", h=0.002, sym="none", mins=2)),
                ("two_body-tet4", two, _opts("tet4", h=0.002, sym="none", mins=2))]
    return []


def _is_jig(make_plugin) -> bool:
    return make_plugin().role == "jig"


def _platen_cases(registry, tmp: Path) -> list[tuple[str, T.JigSpec, None]]:
    out = []
    box = registry.create(PLUGIN_TYPE, "box")
    for sym in ("eighth", "quarter", "none"):
        spec = T.GeometrySpec(kind="box", dimensions=CDIMS, region_part_ids={"specimen": 1}, reference_points=CREF)
        sm = box.mesh(spec, _opts("hex8", sym=sym), tmp / f"platen-{sym}")
        roles = ("platen_top",) if sym == "eighth" else ("platen_top", "platen_bottom")
        out.append((f"platen-{sym}", T.JigSpec(
            generator="jig.compression_platens", params_si={}, part_ids={r: 1001 + i for i, r in enumerate(roles)},
            mids={r: 2001 + i for i, r in enumerate(roles)}, rigid={"E": 2.1e11, "poisson": 0.3, "density": 7850.0},
            specimen=sm, symmetry=sym), None))
    cyl = registry.create(PLUGIN_TYPE, "cylinder")
    sm = cyl.mesh(T.GeometrySpec(kind="cylinder", dimensions=CYL, region_part_ids={"specimen": 1}),
                  _opts("quad4_axisym"), tmp / "platen-axisym")
    out.append(("platen-axisym", T.JigSpec(
        generator="jig.compression_platens", params_si={"section_elform": 14},
        part_ids={"platen_top": 1001, "platen_bottom": 1002}, mids={"platen_top": 2001, "platen_bottom": 2002},
        rigid={"E": 2.1e11, "poisson": 0.3, "density": 7850.0}, specimen=sm, symmetry="axisym"), None))
    return out


def _jig_cases(registry, tmp: Path, name: str = "jig.bending3p_rollers") -> list[tuple[str, T.JigSpec, None]]:
    if name == "jig.compression_platens":
        return _platen_cases(registry, tmp)
    box = registry.create(PLUGIN_TYPE, "box")
    out = []
    for sym in ("quarter", "none"):
        spec = T.GeometrySpec(kind="box", dimensions=DIMS, region_part_ids={"specimen": 1}, reference_points=REF)
        sm = box.mesh(spec, _opts("hex8", sym=sym), tmp / f"jigspec-{sym}")
        js = T.JigSpec(generator="jig.bending3p_rollers",
                       params_si={"span": 0.064, "indenter_radius": 0.005, "support_radius": 0.005},
                       part_ids={"indenter": 1001, "support": 1002}, mids={"indenter": 1001, "support": 1002},
                       rigid={"E": 2.1e11, "poisson": 0.3, "density": 7850.0}, specimen=sm, symmetry=sym)
        out.append((f"jig-{sym}", js, None))
    return out


@pytest.fixture
def cases(plugin_name, make_plugin, registry, tmp_path):
    if _is_jig(make_plugin):
        return _jig_cases(registry, tmp_path, plugin_name)
    c = _specimen_cases(plugin_name)
    assert c, f"no contract cases defined for {plugin_name}"
    return c


@pytest.fixture
def results(cases, make_plugin, tmp_path):
    plugin = make_plugin()
    return [(label, spec, opts, plugin.mesh(spec, opts, tmp_path / label)) for label, spec, opts in cases]


def _k(result, jig: bool):
    return kfile.read_k(result.mesh_path.read_bytes(), "jig" if jig else "specimen")


def _axisym(result) -> bool:
    return getattr(result, "symmetry", None) == "axisym"


def _elems(kf, jig: bool):
    return kf.shells if (jig or kf.header_fields()["topology"] == "quad4_axisym") else kf.solids


REQUIRED_JIG_REFS = {"jig.bending3p_rollers": lambda sym: {"indenter_ref", "support_top"},
                     "jig.compression_platens": lambda sym: {"platen_top_ref"} | (
                         set() if sym == "eighth" else {"platen_bottom_ref"})}


def _nodes_m(kf) -> tuple[np.ndarray, np.ndarray]:
    ids = np.array(sorted(kf.nodes))
    xyz = np.array([kf.nodes[i] for i in ids]) * 1e-3
    return ids, xyz


# ---------------------------------------------------------------------------------- G1
def test_g1_volume(plugin_name, make_plugin, results, config):
    if _is_jig(make_plugin):
        pytest.skip("jig: rigid shell, no volume")
    tol = config.get("mesh.volume_rel_tol_stp") if plugin_name == "stp" else config.get("mesh.volume_rel_tol_parametric")
    for label, _s, _o, r in results:
        rel = abs(r.volume_m3 - r.reference_volume_m3) / r.reference_volume_m3
        assert rel <= tol, (label, rel)


# ---------------------------------------------------------------------------------- G2
def test_g2_quality(make_plugin, results, config):
    if _is_jig(make_plugin):
        pytest.skip("jig: rigid shell, quality not applicable")
    for label, _s, opts, r in results:
        assert r.quality.min_scaled_jacobian >= config.get("mesh.min_scaled_jacobian"), label
        assert r.quality.max_aspect_ratio <= config.get("mesh.max_aspect_ratio"), label
        if r.quality.elems_through_thickness is not None:
            assert r.quality.elems_through_thickness >= opts.min_elems_through_thickness, label
        assert not any(w.code == "MESH_QUALITY_LOW" for w in r.warnings), label


# ---------------------------------------------------------------------------------- G3
def test_g3_part_ids(make_plugin, results):
    jig = _is_jig(make_plugin)
    for label, spec, _o, r in results:
        kf = _k(r, jig)
        elems = _elems(kf, jig)
        pids = [p for p, _c in elems.values()]
        if jig:
            assert set(pids) == set(spec.part_ids.values()), label
            assert dict(r.part_ids) == dict(spec.part_ids), label
            continue
        expected = set(spec.region_part_ids.values())
        assert set(pids) == expected, label
        assert sum(int(v["element_count"]) for v in r.regions.values()) == len(elems) == r.element_count
        for region, info in r.regions.items():
            assert info["part_id"] == spec.region_part_ids[region], (label, region)
        for pid in expected:  # PID 별 요소 수 = 그 PID 영역들의 element_count 합
            assert pids.count(pid) == sum(int(v["element_count"]) for v in r.regions.values()
                                          if int(v["part_id"]) == pid), (label, pid)


# ---------------------------------------------------------------------------------- G4
def test_g4_reference_nodes(make_plugin, results):
    jig = _is_jig(make_plugin)
    for label, spec, _o, r in results:
        kf = _k(r, jig)
        ids, xyz = _nodes_m(kf)
        if jig:
            assert set(r.reference_nodes) >= REQUIRED_JIG_REFS[spec.generator](spec.symmetry), label
            used = {n for _p, c in kf.shells.values() for n in c}
            for n in r.reference_nodes.values():
                assert n in used, (label, "reference node must belong to a rigid part")
            continue
        lo, hi = xyz.min(axis=0), xyz.max(axis=0)
        for rp in spec.reference_points:
            assert r.node_sets[rp.name] >= 4_900_001
            if getattr(rp, "kind", "node") == "node_set":
                assert rp.name not in r.reference_nodes and kf.node_sets[r.node_sets[rp.name]][1], (label, rp.name)
                continue
            nid = r.reference_nodes[rp.name]
            p = np.array(kf.nodes[nid]) * 1e-3
            for ax, key in enumerate("xyz"):
                if key not in rp.locate:
                    continue
                v = rp.locate[key]
                tgt = lo[ax] if v == "min" else hi[ax] if v == "max" else float(v)
                if _axisym(r) and key == "x" and v == "max":  # 축대칭 x max = 그 높이의 옆면(경사면 포함)
                    tgt = _outer_radius(spec, p[1])
                assert abs(p[ax] - tgt) <= 0.5 * r.target_size_used_m + 1e-12, (label, rp.name, key)
            assert kf.node_sets[r.node_sets[rp.name]][1] == (nid,)


# ---------------------------------------------------------------------------------- G5
def test_g5_reparse(make_plugin, results):
    jig = _is_jig(make_plugin)
    for label, _s, _o, r in results:
        raw = r.mesh_path.read_bytes()
        kf = _k(r, jig)  # 허용 키워드·고정 폭·머리 주석 검사 포함
        hf = kf.header_fields()
        assert hf["units"] == "mm-N-s-tonne"
        assert hf["generator"] == make_plugin().name
        assert raw.startswith(b"*KEYWORD\n") and raw.endswith(b"*END\n")
        if not jig:
            _ids, xyz = _nodes_m(kf)
            assert np.allclose(xyz.min(axis=0), r.bbox_m[0], atol=1e-12, rtol=0)
            assert np.allclose(xyz.max(axis=0), r.bbox_m[1], atol=1e-12, rtol=0)
            assert hf["topology"] == _o.topology
            elem_kw, other = ("*ELEMENT_SHELL", "*ELEMENT_SOLID") if _axisym(r) else ("*ELEMENT_SOLID", "*ELEMENT_SHELL")
            assert kf.keywords.count(elem_kw) == 1
            forbidden = {"*PART", "*MAT_RIGID", "*SECTION_SHELL", "*SECTION_SOLID", other}
            assert not forbidden & set(kf.keywords)
            if _axisym(r):
                assert hf["axisym_axis"] == "y"
        else:
            assert {"*NODE", "*ELEMENT_SHELL", "*PART", "*SECTION_SHELL", "*MAT_RIGID"} <= set(kf.keywords)


# ---------------------------------------------------------------------------------- G6
def test_g6_id_ranges(make_plugin, results):
    jig = _is_jig(make_plugin)
    for label, spec, opts, r in results:
        kf = _k(r, jig)
        nr = spec.node_id_range if jig else opts.node_id_range
        er = spec.element_id_range if jig else opts.element_id_range
        elems = _elems(kf, jig)
        assert nr[0] <= min(kf.nodes) and max(kf.nodes) <= nr[1], label
        assert er[0] <= min(elems) and max(elems) <= er[1], label


# ---------------------------------------------------------------------------------- G7
def test_g7_symmetry_sets(make_plugin, results):
    jig = _is_jig(make_plugin)
    checked = 0
    for label, spec, opts, r in results:
        kf = _k(r, jig)
        ids, xyz = _nodes_m(kf)
        sym = spec.symmetry if jig else opts.symmetry
        if jig:
            if sym in ("quarter", "eighth"):
                assert (xyz[:, 0] >= -1e-12).all() and (xyz[:, 1] >= -1e-12).all(), label
            elif sym == "half":
                assert (xyz[:, 1] >= -1e-12).all(), label
            elif sym == "axisym":
                assert (xyz[:, 0] >= 0).all() and (xyz[:, 2] == 0).all(), label
            checked += 1
            continue
        if r.symmetry == "axisym":  # 대칭축 세트(G13 에서 상세)
            sid = opts.node_set_ids["axis"]
            members = set(kf.node_sets[sid][1])
            assert r.node_sets["axis"] == sid and members == set(ids[xyz[:, 0] == 0].tolist()), label
            checked += 1
            continue
        planes = {"none": (), "half": ("y0",), "quarter": ("x0", "y0"), "eighth": ("x0", "y0", "z0")}[r.symmetry]
        for plane in planes:
            sid = opts.node_set_ids[f"sym_{plane}"]
            assert r.node_sets[f"sym_{plane}"] == sid
            members = np.array(kf.node_sets[sid][1])
            ax = {"x0": 0, "y0": 1, "z0": 2}[plane]
            coord = np.array([kf.nodes[n][ax] for n in members]) * 1e-3
            assert (np.abs(coord) <= 1e-9).all(), (label, plane)
            on_plane = set(ids[np.abs(xyz[:, ax]) <= 1e-9].tolist())
            assert on_plane == set(members.tolist()), (label, plane)
            checked += 1
        if r.symmetry != "none":
            assert (xyz[:, 1] >= 0).all(), label
        if r.symmetry in ("quarter", "eighth"):
            assert (xyz[:, 0] >= 0).all(), label
        if r.symmetry == "eighth":
            assert (xyz[:, 2] >= 0).all(), label
    if not checked:
        pytest.skip("no symmetric case for this plugin (STP is meshed without symmetry, recipe.md §4.3)")


def _outer_radius(spec: T.GeometrySpec, y: float) -> float:
    d = spec.dimensions
    if spec.kind == "cylinder":
        return 0.5 * d["diameter"]
    rb, rt, h = 0.5 * d["bottom_diameter"], 0.5 * d["top_diameter"], d["height"]
    return rb + (rt - rb) * y / h


# ---------------------------------------------------------------------------------- G8
def test_g8_determinism(make_plugin, cases, results, tmp_path):
    plugin = make_plugin()
    for (label, spec, opts), (_l, _s, _o, r) in zip(cases, results):
        again = plugin.mesh(spec, opts, tmp_path / "again" / label)
        assert again.mesh_path.read_bytes() == r.mesh_path.read_bytes(), label


# ---------------------------------------------------------------------------------- G9
def test_g9_invalid_spec_issues(plugin_name, make_plugin, cases):
    plugin = make_plugin()
    bad: list = []
    _label, spec, _opts0 = cases[0]
    if plugin.role == "jig":
        bad.append(T.JigSpec(generator=spec.generator, params_si={"span": -1.0, "platen_size": -1.0}, part_ids={},
                             mids={}, rigid={}, specimen=spec.specimen, symmetry=spec.specimen.symmetry))
        bad.append(T.GeometrySpec(kind="box", dimensions=DIMS))
    else:
        bad.append(T.GeometrySpec(kind=spec.kind, dimensions={"width": -1.0}, region_part_ids={},
                                  reference_points=(T.ReferencePointRequest("p", {"q": 1}),)))
        if plugin_name == "stp":
            bad.append(T.GeometrySpec(kind="stp", dimensions={}, stp_path=FIX / "corrupt.stp",
                                      region_part_ids={"body:0": 1}))
            bad.append(T.GeometrySpec(kind="stp", dimensions={}, stp_path=FIX / "does_not_exist.stp"))
        bad.append(T.GeometrySpec(kind="cylinder", dimensions={}))
    for b in bad:
        issues = plugin.validate(b)
        assert isinstance(issues, list) and issues, b
        assert all(isinstance(i, T.Issue) and i.code and i.severity in ("error", "warning") for i in issues)
        assert any(i.severity == "error" for i in issues)
    # 정상 spec 은 오류 없음
    assert not [i for i in plugin.validate(spec) if i.severity == "error"]


# ---------------------------------------------------------------------------------- G10
def test_g10_coarsen(make_plugin, cases, tmp_path):
    plugin = make_plugin()
    if plugin.role == "jig":
        pytest.skip("jig: element count follows specimen size, no max_elements")
    label, spec, opts = cases[0]
    first = plugin.mesh(spec, opts, tmp_path / "base")
    limit = max(50, first.element_count // 2)
    small = T.MeshOptions(**{**opts.__dict__, "max_elements": limit})
    r = plugin.mesh(spec, small, tmp_path / "coarse")
    assert r.element_count <= limit, (label, r.element_count, limit)
    assert r.target_size_used_m > first.target_size_used_m
    assert any(w.code == "MESH_COARSENED" and w.severity == "warning" for w in r.warnings)


# ---------------------------------------------------------------------------------- G11
def test_g11_layered(plugin_name, results):
    if plugin_name != "layered_box":
        pytest.skip("G11 applies to layered_box only")
    for label, spec, opts, r in results:
        total = sum(v["volume_m3"] for v in r.regions.values())
        assert math.isclose(total, r.volume_m3, rel_tol=1e-12), label
        kf = kfile.read_k(r.mesh_path.read_bytes())
        ax = 2 if spec.stack_axis == "z" else 1
        lo = -0.5 * sum(t for _n, t in spec.layers) if ax == 1 else 0.0
        bounds = np.cumsum([t for _n, t in spec.layers])[:-1] + lo
        pid_of = {name: spec.region_part_ids[name] for name, _t in spec.layers}
        names = [n for n, _t in spec.layers]
        for k, zb in enumerate(bounds):
            below, above = pid_of[names[k]], pid_of[names[k + 1]]
            nodes_by_pid: dict[int, set[int]] = {below: set(), above: set()}
            for pid, conn in kf.solids.values():
                if pid in nodes_by_pid:
                    nodes_by_pid[pid].update(conn)
            iface = {n for n, xyz in kf.nodes.items() if abs(xyz[ax] * 1e-3 - zb) <= 1e-12}
            assert iface, (label, k)
            assert iface <= nodes_by_pid[below] and iface <= nodes_by_pid[above], (label, "interface nodes shared")
        assert {int(v["part_id"]) for v in r.regions.values()} == set(spec.region_part_ids.values())


# ==================================================================================================
# (1.4) G13–G17 — 압축 메셔 (plugins.md §5.4). 대상 플러그인을 레지스트리에서 이름으로 만든다.
# ==================================================================================================
def _axisym_mesh(registry, tmp: Path, kind: str, dims: dict, h=0.0005, mins=4, refs=AREF):
    spec = T.GeometrySpec(kind=kind, dimensions=dims, region_part_ids={"specimen": 7}, reference_points=refs)
    opts = _opts("quad4_axisym", h=h, mins=mins)
    return spec, opts, registry.create(PLUGIN_TYPE, kind).mesh(spec, opts, tmp)


def _axisym_analytic_volume(spec: T.GeometrySpec) -> float:
    d = spec.dimensions
    if spec.kind == "cylinder":
        return math.pi * (0.5 * d["diameter"]) ** 2 * d["height"]
    rb, rt = 0.5 * d["bottom_diameter"], 0.5 * d["top_diameter"]
    return math.pi * d["height"] * (rb * rb + rb * rt + rt * rt) / 3.0


def _quad_signed(kf) -> np.ndarray:
    P = np.array([[kf.nodes[n][:2] for n in c] for _p, c in kf.shells.values()])
    nxt = np.roll(P, -1, axis=1) - P
    prv = np.roll(P, 1, axis=1) - P
    return nxt[..., 0] * prv[..., 1] - nxt[..., 1] * prv[..., 0]


AXI_CASES = [("cylinder", {"height": h * 0.010, "diameter": 0.010}) for h in (0.5, 1.0, 2.0)] + \
    [("frustum", {"height": 0.006, "bottom_diameter": 0.010,
                  "top_diameter": 0.010 - 2 * 0.006 * math.tan(math.radians(a))}) for a in (5.0, 30.0)]


@pytest.mark.parametrize("kind, dims", AXI_CASES, ids=[f"{k}-{i}" for i, (k, _d) in enumerate(AXI_CASES)])
def test_g13_axisym(registry, config, tmp_path, kind, dims):
    spec, opts, r = _axisym_mesh(registry, tmp_path, kind, dims)
    kf = kfile.read_k(r.mesh_path.read_bytes(), "specimen")
    ids, xyz = _nodes_m(kf)
    assert (xyz[:, 0] >= 0).all() and (xyz[:, 2] == 0.0).all()
    assert (_quad_signed(kf) > 0).all()  # 반시계
    axis = set(kf.node_sets[opts.node_set_ids["axis"]][1])
    assert axis and axis == set(ids[xyz[:, 0] == 0.0].tolist())
    assert r.node_sets["axis"] == opts.node_set_ids["axis"]
    assert getattr(r, "model_dimension") == "axisym" and getattr(r, "load_axis") == "y"
    assert r.symmetry == "axisym"
    ref_vol = _axisym_analytic_volume(spec)
    tol = config.get("mesh.volume_rel_tol_parametric")
    assert abs(r.reference_volume_m3 - ref_vol) <= 1e-12 * ref_vol
    assert abs(r.volume_m3 - ref_vol) <= tol * ref_vol
    assert abs(r.regions["specimen"]["volume_m3"] - r.volume_m3) <= 1e-15 * ref_vol
    n_radial = len(np.unique(xyz[xyz[:, 1] == 0.0, 0])) - 1
    n_height = len(np.unique(xyz[xyz[:, 0] == 0.0, 1])) - 1
    assert n_radial >= opts.min_elems_through_thickness and n_height >= opts.min_elems_through_thickness
    assert r.quality.elems_through_thickness == n_radial
    assert r.quality.max_aspect_ratio <= config.get("mesh.max_aspect_ratio")
    assert r.quality.min_scaled_jacobian >= config.get("mesh.min_scaled_jacobian")
    assert r.top_z_at_load_m == pytest.approx(dims["height"], abs=1e-15) and r.bottom_z_m == 0.0


@pytest.mark.parametrize("angle", [5.0, 30.0])
def test_g14_frustum(registry, tmp_path, angle):
    h, db = 0.006, 0.010
    dt = db - 2 * h * math.tan(math.radians(angle))
    spec, _o, r = _axisym_mesh(registry, tmp_path, "frustum", {"height": h, "top_diameter": dt, "bottom_diameter": db})
    kf = kfile.read_k(r.mesh_path.read_bytes(), "specimen")
    _ids, xyz = _nodes_m(kf)
    side = np.array(kf.node_sets[r.node_sets["outer_surface"]][1])
    P = np.array([kf.nodes[n] for n in side]) * 1e-3
    a, b = np.array([db / 2, 0.0]), np.array([dt / 2, h])
    u = (b - a) / np.linalg.norm(b - a)
    dist = np.abs((P[:, 0] - a[0]) * u[1] - (P[:, 1] - a[1]) * u[0])
    assert dist.max() <= 1e-12
    bottom = xyz[xyz[:, 1] == 0.0]
    top = xyz[np.isclose(xyz[:, 1], h, rtol=0, atol=1e-15)]
    assert 2 * bottom[:, 0].max() == pytest.approx(db, abs=1e-12)
    assert 2 * top[:, 0].max() == pytest.approx(dt, abs=1e-12)
    assert (xyz[:, 0] <= db / 2 + 1e-15).all()
    bad = T.GeometrySpec(kind="frustum", dimensions={"height": h, "top_diameter": db, "bottom_diameter": dt},
                         region_part_ids={"specimen": 1})
    assert any(i.code == "GEOMETRY_DIMENSION_INVALID" for i in registry.create(PLUGIN_TYPE, "frustum").validate(bad))


@pytest.mark.parametrize("sym", ["eighth", "quarter", "none"])
def test_g15_box_compression(registry, config, tmp_path, sym):
    box = registry.create(PLUGIN_TYPE, "box")
    spec = T.GeometrySpec(kind="box", dimensions=CDIMS, region_part_ids={"specimen": 1}, reference_points=CREF)
    opts = _opts("hex8", sym=sym)
    r = box.mesh(spec, opts, tmp_path / sym)
    W, Tk, H = CDIMS["width"], CDIMS["thickness"], CDIMS["height"]
    assert abs(r.volume_m3 - W * Tk * H) <= config.get("mesh.volume_rel_tol_parametric") * W * Tk * H
    kf = kfile.read_k(r.mesh_path.read_bytes())
    ids, xyz = _nodes_m(kf)
    lo, hi = xyz.min(axis=0), xyz.max(axis=0)
    if sym == "eighth":
        assert np.allclose(lo, 0.0, atol=0) and np.allclose(hi, [W / 2, Tk / 2, H / 2], rtol=0, atol=1e-15)
        members = set(kf.node_sets[opts.node_set_ids["sym_z0"]][1])
        assert members == set(ids[xyz[:, 2] == 0.0].tolist()) and r.node_sets["sym_z0"] == opts.node_set_ids["sym_z0"]
        assert r.top_z_at_load_m == pytest.approx(H / 2, abs=1e-15)
    else:
        assert "sym_z0" not in r.node_sets
        assert lo[2] == 0.0 and hi[2] == pytest.approx(H, abs=1e-15)
        assert r.top_z_at_load_m == pytest.approx(H, abs=1e-15)
        if sym == "quarter":
            assert lo[0] == 0.0 and lo[1] == 0.0
        else:
            assert lo[:2] == pytest.approx([-W / 2, -Tk / 2], abs=1e-15)
    assert r.bottom_z_m == 0.0 and getattr(r, "load_axis", "z") == "z" and getattr(r, "model_dimension", "3d") == "3d"
    # 굽힘·압축 치수 키 혼입 → Issue
    mixed = T.GeometrySpec(kind="box", dimensions={**CDIMS, "total_length": 0.08}, region_part_ids={"specimen": 1})
    assert any(i.code == "GEOMETRY_DIMENSION_INVALID" and i.severity == "error" for i in box.validate(mixed))


def test_g15_bending_bytes_unchanged(registry, tmp_path):
    """굽힘 배치 결과는 1.3과 바이트 동일: 1.3에서 만든 공유 샘플(fixtures/mesh/specimen_*.k)과 비교."""
    spec = T.GeometrySpec(kind="box", dimensions=DIMS, region_part_ids={"specimen": 1},
                          reference_points=(REF[0],))
    for topo in ("hex8", "tet4", "tet10"):
        opts = T.MeshOptions(topology=topo, target_size_m=0.001, min_elems_through_thickness=4, max_elements=200_000,
                             symmetry="quarter", part_set_id=900, node_set_ids={"sym_x0": 901, "sym_y0": 902})
        r = registry.create(PLUGIN_TYPE, "box").mesh(spec, opts, tmp_path / topo)
        assert r.mesh_path.read_bytes() == (FIX / f"specimen_{topo}.k").read_bytes().replace(b"\r\n", b"\n"), topo


def _platen_nodes(kf, pid):
    ids = sorted({n for p, c in kf.shells.values() if p == pid for n in c})
    return ids, np.array([kf.nodes[n] for n in ids]) * 1e-3


@pytest.mark.parametrize("case", ["eighth", "quarter", "none", "axisym", "frustum"])
def test_g16_platens(registry, config, tmp_path, case):
    jig = registry.create(PLUGIN_TYPE, "jig.compression_platens")
    factor = config.get("mesh.jig.platen_size_factor")
    if case in ("axisym", "frustum"):
        kind, dims = ("cylinder", CYL) if case == "axisym" else ("frustum", FRU)
        _s, _o, sm = _axisym_mesh(registry, tmp_path / "s", kind, dims)
        sym, params = "axisym", {"section_elform": 15}
        lateral = 0.5 * (dims.get("diameter") or dims["bottom_diameter"])
    else:
        spec = T.GeometrySpec(kind="box", dimensions=CDIMS, region_part_ids={"specimen": 1})
        sm = registry.create(PLUGIN_TYPE, "box").mesh(spec, _opts("hex8", sym=case), tmp_path / "s")
        sym, params = case, {}
        lateral = max(CDIMS["width"], CDIMS["thickness"])
    roles = ("platen_top",) if sym == "eighth" else ("platen_top", "platen_bottom")
    rigid = {"E": 2.0e11, "poisson": 0.29, "density": 7800.0}
    js = T.JigSpec(generator="jig.compression_platens", params_si=params,
                   part_ids={r: 1001 + i for i, r in enumerate(roles)}, mids={r: 2001 + i for i, r in enumerate(roles)},
                   rigid=rigid, specimen=sm, symmetry=sym)
    jr = jig.mesh(js, None, tmp_path / "j")
    kf = kfile.read_k(jr.mesh_path.read_bytes(), "jig")
    assert set(jr.reference_nodes) == {f"{r}_ref" for r in roles}
    assert set(kf.parts) == set(js.part_ids.values())
    for r_ in roles:  # *MAT_RIGID 값 규칙(매니페스트 jig.rigid → 파일 단위)
        ro, E_, pr = kf.rigid_mats[js.mids[r_]]
        assert ro == pytest.approx(7800.0e-12, rel=1e-6) and E_ == pytest.approx(2.0e5, rel=1e-6) and pr == 0.29
    t = jig.options["shell_thickness_m"]
    if sym == "axisym":
        _ids, P = _platen_nodes(kf, 1001)
        assert abs(P[:, 1].min() - sm.top_z_at_load_m) <= 1e-9          # 상판 띠 아랫변 = 시편 윗면
        assert abs(P[:, 0].max() - factor * lateral) <= 1e-12           # 반경 방향 길이 = 계수 × 최대 반경
        _ids, B = _platen_nodes(kf, 1002)
        assert abs(B[:, 1].max() - sm.bottom_z_m) <= 1e-9
        assert all(kf.sections[p][0] == 15 for p in js.part_ids.values())
        assert all(kf.sections[p][1] == pytest.approx(1.0) for p in js.part_ids.values())
        assert kf.header_fields()["axisym_axis"] == "y" and (_quad_signed(kf) > 0).all()
        top_ref = np.array(kf.nodes[jr.reference_nodes["platen_top_ref"]]) * 1e-3
        assert top_ref[0] == 0.0 and abs(top_ref[1] - sm.top_z_at_load_m) <= 1e-9
        # ELFORM 은 지정 값을 따른다
        jr14 = jig.mesh(T.JigSpec(**{**js.__dict__, "params_si": {"section_elform": 14}}), None, tmp_path / "j14")
        kf14 = kfile.read_k(jr14.mesh_path.read_bytes(), "jig")
        assert all(kf14.sections[p][0] == 14 for p in js.part_ids.values())
        bad = T.JigSpec(**{**js.__dict__, "params_si": {"section_elform": 2}})
        assert any(i.severity == "error" for i in jig.validate(bad))
        return
    _ids, P = _platen_nodes(kf, 1001)
    assert np.ptp(P[:, 2]) == 0.0
    assert abs((P[0, 2] - 0.5 * t) - sm.top_z_at_load_m) <= 1e-9   # 접촉면(셸 바깥면) = 시편 윗면
    planes = {"eighth": 2, "quarter": 2, "none": 1}[sym]
    side = (P[:, 0].max() - P[:, 0].min()) * (2 if planes == 2 else 1)
    assert side >= factor * lateral - 1e-12
    top_ref = np.array(kf.nodes[jr.reference_nodes["platen_top_ref"]]) * 1e-3
    assert top_ref[0] == 0.0 and top_ref[1] == 0.0
    if sym == "eighth":
        assert "platen_bottom_ref" not in jr.reference_nodes and set(kf.parts) == {1001}
    else:
        _ids, B = _platen_nodes(kf, 1002)
        assert abs((B[0, 2] + 0.5 * t) - sm.bottom_z_m) <= 1e-9 and np.ptp(B[:, 2]) == 0.0
    assert all(kf.sections[p][0] == 2 for p in js.part_ids.values())


@pytest.mark.parametrize("kind, dims", [("cylinder", CYL), ("frustum", FRU)])
def test_g17_outer_surface(registry, tmp_path, kind, dims):
    spec, _o, r = _axisym_mesh(registry, tmp_path, kind, dims)
    kf = kfile.read_k(r.mesh_path.read_bytes(), "specimen")
    ids, xyz = _nodes_m(kf)
    members = kf.node_sets[r.node_sets["outer_surface"]][1]
    assert len(members) == len(set(members))
    expected = {int(n) for n, p in zip(ids, xyz) if abs(p[0] - _outer_radius(spec, p[1])) <= 1e-12}
    assert set(members) == expected  # 빠짐·잉여 0
    assert "outer_surface" not in r.reference_nodes
