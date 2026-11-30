"""(1.4) M-14 압판 지그 `jig.compression_platens`: 위치(간격 0), eighth 하판 없음, 축대칭 ELFORM, *MAT_RIGID, 크기 규칙,
STP 압축 시편(tet10, 대칭 없음)과의 조합."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from matobserver.core import types as T
from matobserver.mesh import kfile
from matobserver.mesh.axisym import CylinderMesher, FrustumMesher
from matobserver.mesh.box import BoxMesher
from matobserver.mesh.errors import MeshError
from matobserver.mesh.jig import Bending3pRollersJig, CompressionPlatensJig

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "mesh"
T_SHELL = 1e-4


def box_specimen(tmp, sym, dims=None):
    dims = dims or {"width": 0.010, "thickness": 0.006, "height": 0.012}
    o = T.MeshOptions(topology="hex8", target_size_m=0.001, min_elems_through_thickness=4, max_elements=10**6,
                      symmetry=sym, node_set_ids={"sym_x0": 901, "sym_y0": 902, "sym_z0": 903})
    return BoxMesher({}).mesh(T.GeometrySpec("box", dims, region_part_ids={"specimen": 1}), o, tmp / f"s-{sym}")


def axi_specimen(tmp, kind="cylinder"):
    dims = {"height": 0.010, "diameter": 0.010} if kind == "cylinder" else \
        {"height": 0.008, "top_diameter": 0.006, "bottom_diameter": 0.010}
    o = T.MeshOptions(topology="quad4_axisym", target_size_m=0.0005, min_elems_through_thickness=4,
                      max_elements=10**6, symmetry="axisym", node_set_ids={"axis": 904})
    m = CylinderMesher({}) if kind == "cylinder" else FrustumMesher({})
    return m.mesh(T.GeometrySpec(kind, dims, region_part_ids={"specimen": 1}), o, tmp / f"s-{kind}")


def jspec(sm, sym, params=None, rigid=None, roles=None):
    roles = roles or (("platen_top",) if sym == "eighth" else ("platen_top", "platen_bottom"))
    return T.JigSpec(generator="jig.compression_platens", params_si=params or {},
                     part_ids={r: 1001 + i for i, r in enumerate(roles)}, mids={r: 3001 + i for i, r in enumerate(roles)},
                     rigid=rigid or {}, specimen=sm, symmetry=sym)


def pts(kf, pid):
    return np.array([kf.nodes[n] for n in sorted({n for p, c in kf.shells.values() if p == pid for n in c})]) * 1e-3


@pytest.mark.parametrize("sym", ["eighth", "quarter", "half", "none"])
def test_m14_3d_positions(tmp_path, sym):
    sm = box_specimen(tmp_path, sym)
    r = CompressionPlatensJig({}).mesh(jspec(sm, sym), None, tmp_path / "j")
    kf = kfile.read_k(r.mesh_path.read_bytes(), "jig")
    top = pts(kf, 1001)
    assert abs(top[:, 2].min() - 0.5 * T_SHELL - sm.top_z_at_load_m) <= 1e-9
    side = 2.0 * 0.010  # auto = 2 × max(W, T)
    planes = {"eighth": "xy", "quarter": "xy", "half": "y", "none": ""}[sym]
    for ax, k in ((0, "x"), (1, "y")):
        lo, hi = top[:, ax].min(), top[:, ax].max()
        if k in planes:
            assert lo == 0.0 and hi == pytest.approx(side / 2, abs=1e-12)
        else:
            assert lo == pytest.approx(-side / 2, abs=1e-12) and hi == pytest.approx(side / 2, abs=1e-12)
    if sym == "eighth":
        assert set(kf.parts) == {1001} and set(r.reference_nodes) == {"platen_top_ref"}
    else:
        bot = pts(kf, 1002)
        assert abs(bot[:, 2].max() + 0.5 * T_SHELL - sm.bottom_z_m) <= 1e-9
        b = np.array(kf.nodes[r.reference_nodes["platen_bottom_ref"]]) * 1e-3
        assert b[:2].tolist() == [0.0, 0.0] and b[2] == pytest.approx(-0.5 * T_SHELL, abs=1e-15)
    t = np.array(kf.nodes[r.reference_nodes["platen_top_ref"]]) * 1e-3
    assert t[:2].tolist() == [0.0, 0.0]
    # 법선: 상판 −z, 하판 +z (시편 쪽)
    for pid, sign in ((1001, -1.0), (1002, 1.0)):
        if pid not in kf.parts:
            continue
        for _p, c in [v for v in kf.shells.values() if v[0] == pid][:5]:
            P = np.array([kf.nodes[n] for n in c])
            nrm = np.cross(P[1] - P[0], P[2] - P[0])
            assert np.sign(nrm[2]) == sign


def test_m14_rigid_values_and_defaults(tmp_path):
    sm = box_specimen(tmp_path, "quarter")
    r = CompressionPlatensJig({}).mesh(jspec(sm, "quarter"), None, tmp_path / "d")
    kf = kfile.read_k(r.mesh_path.read_bytes(), "jig")
    assert kf.rigid_mats[3001] == pytest.approx((7.85e-9, 2.1e5, 0.3))
    assert kf.sections[1001] == (2, pytest.approx(0.1))
    r = CompressionPlatensJig({}).mesh(jspec(sm, "quarter", rigid={"E": 7.0e10, "poisson": 0.33, "density": 2700.0}),
                                       None, tmp_path / "m")
    kf = kfile.read_k(r.mesh_path.read_bytes(), "jig")
    assert kf.rigid_mats[3002] == pytest.approx((2.7e-9, 7.0e4, 0.33))


@pytest.mark.parametrize("kind", ["cylinder", "frustum"])
@pytest.mark.parametrize("elform", [14, 15])
def test_m14_axisym(tmp_path, kind, elform):
    sm = axi_specimen(tmp_path, kind)
    r = CompressionPlatensJig({}).mesh(jspec(sm, "axisym", {"section_elform": elform}), None, tmp_path / "j")
    kf = kfile.read_k(r.mesh_path.read_bytes(), "jig")
    assert {s[0] for s in kf.sections.values()} == {elform} and {s[1] for s in kf.sections.values()} == {1.0}
    top, bot = pts(kf, 1001), pts(kf, 1002)
    assert abs(top[:, 1].min() - sm.top_z_at_load_m) <= 1e-9 and abs(bot[:, 1].max() - sm.bottom_z_m) <= 1e-9
    assert top[:, 0].min() == 0.0 and top[:, 0].max() == pytest.approx(2 * 0.005, abs=1e-12)
    assert (top[:, 2] == 0).all() and (bot[:, 2] == 0).all()
    ref = np.array(kf.nodes[r.reference_nodes["platen_top_ref"]]) * 1e-3
    assert ref[0] == 0.0 and abs(ref[1] - sm.top_z_at_load_m) <= 1e-9
    assert kf.header_fields()["topology"] == "quad4_axisym"


def test_axisym_default_elform(tmp_path):
    sm = axi_specimen(tmp_path)
    r = CompressionPlatensJig({}).mesh(jspec(sm, "axisym"), None, tmp_path / "j")
    assert {s[0] for s in kfile.read_k(r.mesh_path.read_bytes(), "jig").sections.values()} == {15}


def test_platen_size_explicit_and_too_small(tmp_path):
    sm = box_specimen(tmp_path, "none")
    j = CompressionPlatensJig({})
    r = j.mesh(jspec(sm, "none", {"platen_size": 0.030}), None, tmp_path / "e")
    top = pts(kfile.read_k(r.mesh_path.read_bytes(), "jig"), 1001)
    assert np.ptp(top[:, 0]) == pytest.approx(0.030, abs=1e-12)
    assert any(i.severity == "error" for i in j.validate(jspec(sm, "none", {"platen_size": 0.005})))
    with pytest.raises(MeshError):
        j.mesh(jspec(sm, "none", {"platen_size": 0.005}), None, tmp_path / "x")


def test_validate_rules(tmp_path):
    j = CompressionPlatensJig({})
    sm8 = box_specimen(tmp_path, "eighth")
    iss = j.validate(jspec(sm8, "eighth", roles=("platen_top", "platen_bottom")))
    assert iss and all(i.severity == "warning" for i in iss)  # eighth 하판 ID 는 무시(경고)
    assert any(i.severity == "error" for i in j.validate(jspec(sm8, "quarter")))  # 시편과 대칭 불일치
    smq = box_specimen(tmp_path, "quarter")
    assert any(i.severity == "error" for i in j.validate(jspec(smq, "quarter", roles=("platen_top",))))
    sma = axi_specimen(tmp_path)
    assert any(i.severity == "error" for i in j.validate(jspec(sma, "axisym", {"section_elform": 2})))
    # 굽힘 지그는 eighth·axisym 을 받지 않는다
    bj = T.JigSpec(generator="jig.bending3p_rollers", params_si={"span": 0.004, "indenter_radius": 0.001,
                                                                 "support_radius": 0.001},
                   part_ids={"indenter": 1, "support": 2}, mids={"indenter": 1, "support": 2}, rigid={},
                   specimen=sm8, symmetry="eighth")
    assert any(i.severity == "error" for i in Bending3pRollersJig({}).validate(bj))


def test_determinism(tmp_path):
    sm = axi_specimen(tmp_path)
    a = CompressionPlatensJig({}).mesh(jspec(sm, "axisym"), None, tmp_path / "a")
    b = CompressionPlatensJig({}).mesh(jspec(sm, "axisym"), None, tmp_path / "b")
    assert a.mesh_path.read_bytes() == b.mesh_path.read_bytes()


def test_stp_compression_specimen_with_platens(tmp_path):
    """STP 압축 시편: tet10, 대칭 none, 최저 z = 0·x·y 중심(기존 배치), 압판 간격 0."""
    pytest.importorskip("gmsh")
    from matobserver.mesh.stp import StpMesher
    spec = T.GeometrySpec(kind="stp", dimensions={}, stp_path=FIX / "block.stp", region_part_ids={"body:0": 1},
                          reference_points=(T.ReferencePointRequest("top_center", {"x": 0.0, "y": 0.0, "z": "max"}),))
    o = T.MeshOptions(topology="tet10", target_size_m=0.002, min_elems_through_thickness=2, max_elements=200_000,
                      symmetry="none")
    sm = StpMesher({}).mesh(spec, o, tmp_path / "stp")
    assert sm.symmetry == "none" and sm.bottom_z_m == 0.0
    assert abs(sm.volume_m3 - sm.reference_volume_m3) <= 0.01 * sm.reference_volume_m3
    assert getattr(sm, "model_dimension", "3d") == "3d" and getattr(sm, "load_axis", "z") == "z"
    lo, hi = sm.bbox_m
    assert lo[0] == pytest.approx(-hi[0], abs=1e-12) and lo[1] == pytest.approx(-hi[1], abs=1e-12)
    r = CompressionPlatensJig({}).mesh(jspec(sm, "none"), None, tmp_path / "j")
    kf = kfile.read_k(r.mesh_path.read_bytes(), "jig")
    assert abs(pts(kf, 1001)[:, 2].min() - 0.5 * T_SHELL - sm.top_z_at_load_m) <= 1e-9
    assert abs(pts(kf, 1002)[:, 2].max() + 0.5 * T_SHELL) <= 1e-9
    # STP + eighth 요청 → 대칭 무시 경고(기존 규칙), none 으로 메시
    o8 = T.MeshOptions(**{**o.__dict__, "symmetry": "eighth"})
    s8 = StpMesher({}).mesh(spec, o8, tmp_path / "stp8")
    assert s8.symmetry == "none" and any(w.code == "SYMMETRY_IGNORED_STP" for w in s8.warnings)
