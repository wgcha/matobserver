"""(1.4) M-12 축대칭 cylinder·frustum: 체적(회전체 해석값), 반경·높이 요소 수, 종횡비, 조대화, 검증·writer 규칙."""

from __future__ import annotations

import math

import numpy as np
import pytest

from matobserver.core import types as T
from matobserver.core.config import Config
from matobserver.mesh import kfile
from matobserver.mesh.axisym import CylinderMesher, FrustumMesher
from matobserver.mesh.errors import MeshError

CFG = Config()
TOL = CFG.get("mesh.volume_rel_tol_parametric")
MAX_AR = CFG.get("mesh.max_aspect_ratio")


def opts(h=0.0005, mins=4, max_elements=10**6, **kw) -> T.MeshOptions:
    base = dict(topology="quad4_axisym", target_size_m=h, min_elems_through_thickness=mins, max_elements=max_elements,
                symmetry="axisym", part_set_id=900, node_set_ids={"axis": 904})
    base.update(kw)
    return T.MeshOptions(**base)


def node_set_ref(name, locate) -> T.ReferencePointRequest:
    """1.4 kind="node_set" — core 타입에 kind 필드가 아직 없으면 인스턴스 속성으로 붙인다."""
    try:
        return T.ReferencePointRequest(name, locate, kind="node_set")  # type: ignore[call-arg]
    except TypeError:
        rp = T.ReferencePointRequest(name, locate)
        object.__setattr__(rp, "kind", "node_set")
        return rp


def cyl(h, d=0.010, refs=()):
    return T.GeometrySpec(kind="cylinder", dimensions={"height": h, "diameter": d}, region_part_ids={"specimen": 3},
                          reference_points=refs)


def fru(h, db, dt):
    return T.GeometrySpec(kind="frustum", dimensions={"height": h, "top_diameter": dt, "bottom_diameter": db},
                          region_part_ids={"specimen": 3})


def counts(r):
    kf = kfile.read_k(r.mesh_path.read_bytes())
    xyz = np.array(list(kf.nodes.values())) * 1e-3
    nr = len(np.unique(xyz[xyz[:, 1] == 0.0, 0])) - 1
    ny = len(np.unique(xyz[xyz[:, 0] == 0.0, 1])) - 1
    return kf, nr, ny


@pytest.mark.parametrize("hd", [0.5, 1.0, 2.0])
@pytest.mark.parametrize("mins", [4, 8])
def test_m12_cylinder(tmp_path, hd, mins):
    d = 0.010
    r = CylinderMesher({}).mesh(cyl(hd * d, d), opts(mins=mins), tmp_path)
    ref = math.pi * (d / 2) ** 2 * hd * d
    assert abs(r.volume_m3 - ref) <= TOL * ref and r.reference_volume_m3 == pytest.approx(ref, rel=1e-15)
    _kf, nr, ny = counts(r)
    assert nr >= mins and ny >= mins and r.quality.elems_through_thickness == nr
    assert r.quality.max_aspect_ratio <= MAX_AR and r.quality.min_scaled_jacobian > 0.99
    assert r.element_count == nr * ny and r.node_count == (nr + 1) * (ny + 1)
    assert not r.warnings


@pytest.mark.parametrize("angle", [5.0, 30.0])
@pytest.mark.parametrize("h", [0.004, 0.008])
def test_m12_frustum(tmp_path, angle, h):
    db = 0.010
    dt = db - 2 * h * math.tan(math.radians(angle))
    r = FrustumMesher({}).mesh(fru(h, db, dt), opts(), tmp_path)
    rb, rt = db / 2, dt / 2
    ref = math.pi * h * (rb * rb + rb * rt + rt * rt) / 3
    assert abs(r.volume_m3 - ref) <= TOL * ref
    _kf, nr, ny = counts(r)
    assert nr >= 4 and ny >= 4
    assert r.quality.max_aspect_ratio <= MAX_AR
    assert r.bbox_m[1][0] == pytest.approx(rb, abs=1e-15) and r.bbox_m[1][2] == 0.0


def test_aspect_cap_refines_slender_cells(tmp_path):
    """두께 방향 최소 요소 수가 반경 셀을 작게 만들어도 높이 셀은 종횡비 상한 안으로 세분된다."""
    r = CylinderMesher({"max_aspect_ratio": 3.0}).mesh(cyl(0.040, 0.004), opts(h=0.004, mins=8), tmp_path)
    assert r.quality.max_aspect_ratio <= 3.0
    _kf, nr, ny = counts(r)
    assert nr == 8 and ny >= math.ceil(0.040 / (3.0 * 0.002 / 8))


def test_coarsen(tmp_path):
    base = CylinderMesher({}).mesh(cyl(0.010), opts(), tmp_path / "a")
    r = CylinderMesher({}).mesh(cyl(0.010), opts(max_elements=base.element_count // 3), tmp_path / "b")
    assert r.element_count <= base.element_count // 3
    assert any(w.code == "MESH_COARSENED" for w in r.warnings) and r.target_size_used_m > base.target_size_used_m


def test_reference_points_and_sets(tmp_path):
    side = node_set_ref("outer_surface", {"x": "max"})
    refs = (T.ReferencePointRequest("top_center", {"x": 0.0, "y": "max"}), side,
            T.ReferencePointRequest("gauge_bottom", {"x": "max", "y": 0.0031}))
    r = CylinderMesher({}).mesh(cyl(0.010, refs=refs), opts(), tmp_path)
    kf = kfile.read_k(r.mesh_path.read_bytes())
    assert np.array(kf.nodes[r.reference_nodes["top_center"]]) == pytest.approx([0.0, 10.0, 0.0])
    g = np.array(kf.nodes[r.reference_nodes["gauge_bottom"]])
    assert g[0] == 5.0 and abs(g[1] - 3.1) <= 0.25
    assert r.node_sets == {"axis": 904, "top_center": 4_900_001, "outer_surface": 4_900_002,
                           "gauge_bottom": 4_900_003}
    members = kf.node_sets[4_900_002][1]
    assert set(members) == {n for n, p in kf.nodes.items() if p[0] == 5.0} and "outer_surface" not in r.reference_nodes


def test_validate_issues():
    m, f = CylinderMesher({}), FrustumMesher({})
    codes = lambda iss: {i.code for i in iss if i.severity == "error"}  # noqa: E731
    assert "GEOMETRY_DIMENSION_MISSING" in codes(m.validate(T.GeometrySpec("cylinder", {"height": 0.01},
                                                                           region_part_ids={"specimen": 1})))
    assert "GEOMETRY_DIMENSION_INVALID" in codes(m.validate(T.GeometrySpec(
        "cylinder", {"height": 0.01, "diameter": 0.01, "width": 0.01}, region_part_ids={"specimen": 1})))
    assert "GEOMETRY_DIMENSION_INVALID" in codes(f.validate(fru(0.01, 0.01, 0.01)))  # top = bottom → cylinder
    assert "SLOT_UNASSIGNED" in codes(m.validate(T.GeometrySpec("cylinder", {"height": 0.01, "diameter": 0.01})))
    assert "GEOMETRY_KIND_NOT_ALLOWED" in codes(m.validate(fru(0.01, 0.01, 0.005)))
    assert not codes(f.validate(fru(0.01, 0.01, 0.008)))


@pytest.mark.parametrize("bad", [dict(topology="hex8"), dict(symmetry="quarter"), dict(node_id_range=(5, 1))])
def test_bad_options_raise(tmp_path, bad):
    with pytest.raises(MeshError):
        CylinderMesher({}).mesh(cyl(0.01), opts(**bad), tmp_path)


def test_determinism_and_header(tmp_path):
    a = CylinderMesher({}).mesh(cyl(0.01), opts(), tmp_path / "a")
    b = CylinderMesher({}).mesh(cyl(0.01), opts(), tmp_path / "b")
    raw = a.mesh_path.read_bytes()
    assert raw == b.mesh_path.read_bytes() and b"\r" not in raw
    lines = raw.decode().split("\n")
    assert lines[4] == "$ axisym_axis=y" and "topology=quad4_axisym" in lines[2]


def test_writer_rejects_clockwise():
    header = kfile.header_lines("cylinder", "1.0.0", "quad4_axisym", 1e-3, "0" * 64)
    coords = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], dtype=float)
    ok = dict(header=header, node_ids=[1, 2, 3, 4], coords_mm=coords, elem_ids=[1], elem_pids=[1],
              node_sets=(), part_set=None)
    kfile.axisym_specimen_text(elem_idx=np.array([[0, 1, 2, 3]]), **ok)
    with pytest.raises(kfile.KFormatError):
        kfile.axisym_specimen_text(elem_idx=np.array([[0, 3, 2, 1]]), **ok)
    with pytest.raises(kfile.KFormatError):  # x < 0
        kfile.axisym_specimen_text(elem_idx=np.array([[0, 1, 2, 3]]), **{**ok, "coords_mm": coords - [0.5, 0, 0]})
    with pytest.raises(kfile.KFormatError):  # 축대칭 머리 주석 없음
        kfile.axisym_specimen_text(elem_idx=np.array([[0, 1, 2, 3]]), **{**ok, "header": header[:3]})
