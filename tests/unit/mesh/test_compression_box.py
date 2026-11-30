"""(1.4) M-13 box 압축 eighth·quarter·none, layered_box 압축(stack z·y): 체적·sym_z0 세트·층 PID·계면 공유·회문 규칙."""

from __future__ import annotations

import math

import numpy as np
import pytest

from matobserver.core import types as T
from matobserver.core.config import Config
from matobserver.mesh import kfile
from matobserver.mesh.box import BoxMesher, LayeredBoxMesher
from matobserver.mesh.errors import MeshError

TOL = Config().get("mesh.volume_rel_tol_parametric")
SETS = {"sym_x0": 901, "sym_y0": 902, "sym_z0": 903}
W, TH, H = 0.010, 0.006, 0.012


def opts(sym, topo="hex8", h=0.001, mins=4) -> T.MeshOptions:
    return T.MeshOptions(topology=topo, target_size_m=h, min_elems_through_thickness=mins, max_elements=10**6,
                         symmetry=sym, part_set_id=900, node_set_ids=SETS)


def read(r):
    kf = kfile.read_k(r.mesh_path.read_bytes())
    ids = np.array(sorted(kf.nodes))
    return kf, ids, np.array([kf.nodes[i] for i in ids]) * 1e-3


@pytest.mark.parametrize("sym", ["eighth", "quarter", "half", "none"])
@pytest.mark.parametrize("topo", ["hex8", "tet4", "tet10"])
def test_m13_box(tmp_path, sym, topo):
    spec = T.GeometrySpec("box", {"width": W, "thickness": TH, "height": H}, region_part_ids={"specimen": 5})
    r = BoxMesher({}).mesh(spec, opts(sym, topo), tmp_path)
    assert abs(r.volume_m3 - W * TH * H) <= TOL * W * TH * H
    kf, ids, xyz = read(r)
    planes = {"eighth": "xyz", "quarter": "xy", "half": "y", "none": ""}[sym]
    for k, ax in (("x", 0), ("y", 1), ("z", 2)):
        if k in planes:
            sid = SETS[f"sym_{k}0"]
            assert set(kf.node_sets[sid][1]) == set(ids[xyz[:, ax] == 0.0].tolist())
            assert (xyz[:, ax] >= 0).all()
        else:
            assert f"sym_{k}0" not in r.node_sets
    assert r.top_z_at_load_m == pytest.approx(H / 2 if sym == "eighth" else H, abs=1e-15)
    assert r.bottom_z_m == 0.0
    assert r.quality.elems_through_thickness >= 4


def test_m13_min_elements_full_equivalent(tmp_path):
    """eighth: 각 축 메시 구간 요소 수 × 2 ≥ min (전체 치수 환산)."""
    spec = T.GeometrySpec("box", {"width": W, "thickness": TH, "height": H}, region_part_ids={"specimen": 1})
    r = BoxMesher({}).mesh(spec, opts("eighth", h=0.05, mins=6), tmp_path)
    _kf, _ids, xyz = read(r)
    for ax in range(3):
        assert (len(np.unique(xyz[:, ax])) - 1) * 2 >= 6
    assert r.quality.elems_through_thickness >= 6


def test_bending_eighth_rejected(tmp_path):
    spec = T.GeometrySpec("box", {"width": W, "thickness": TH, "total_length": 0.08}, region_part_ids={"specimen": 1})
    with pytest.raises(MeshError):
        BoxMesher({}).mesh(spec, opts("eighth"), tmp_path)


def test_mixed_keys_issue():
    spec = T.GeometrySpec("box", {"width": W, "thickness": TH, "height": H, "total_length": 0.08},
                          region_part_ids={"specimen": 1})
    iss = BoxMesher({}).validate(spec)
    assert [i.code for i in iss if i.severity == "error"] == ["GEOMETRY_DIMENSION_INVALID"]
    lay = T.GeometrySpec("layered_box", {"width": W, "height": H, "total_length": 0.08}, layers=(("layer:0", H),),
                         region_part_ids={"layer:0": 1})
    assert any(i.code == "GEOMETRY_DIMENSION_INVALID" for i in LayeredBoxMesher({}).validate(lay))


def layered(stack, thick, pids, total_key_value=None):
    layers = tuple((f"layer:{i}", t) for i, t in enumerate(thick))
    s = sum(thick)
    dims = {"width": W, "thickness": s if stack == "y" else TH, "height": s if stack == "z" else H}
    return T.GeometrySpec("layered_box", dims, layers=layers, stack_axis=stack,
                          region_part_ids={f"layer:{i}": p for i, p in enumerate(pids)})


def _check_layered(r, spec, sym):
    kf, ids, xyz = read(r)
    total = sum(v["volume_m3"] for v in r.regions.values())
    assert math.isclose(total, r.volume_m3, rel_tol=1e-12)
    full = W * spec.dimensions["thickness"] * spec.dimensions["height"]
    assert abs(r.volume_m3 - full) <= TOL * full
    # 층별 체적 = 단면적 × 층 두께
    area = W * (spec.dimensions["thickness"] if spec.stack_axis == "z" else spec.dimensions["height"])
    for name, t in spec.layers:
        assert r.regions[name]["volume_m3"] == pytest.approx(area * t, rel=1e-9), name
        assert r.regions[name]["part_id"] == spec.region_part_ids[name]
    # PID 별 요소 수
    pids = [p for p, _c in kf.solids.values()]
    for pid in set(spec.region_part_ids.values()):
        assert pids.count(pid) == sum(v["element_count"] for v in r.regions.values() if v["part_id"] == pid)
    # 계면 공유: 서로 다른 PID 가 만나는 계면의 노드는 양쪽 요소에 모두 속한다
    ax = 2 if spec.stack_axis == "z" else 1
    by_pid: dict[int, set[int]] = {}
    for pid, conn in kf.solids.values():
        by_pid.setdefault(pid, set()).update(conn)
    order = [spec.region_part_ids[n] for n, _t in spec.layers if r.regions[n]["element_count"] > 0]
    for a, b in zip(order, order[1:]):  # 메시에 있는 이웃 층
        if a == b:
            continue
        shared = by_pid[a] & by_pid[b]
        assert shared, (a, b, "adjacent layers must share interface nodes")
        coord = {round(kf.nodes[n][ax], 9) for n in shared}
        assert len(coord) == 1  # 공유 노드는 한 평면(계면) 위
    return kf, ids, xyz


@pytest.mark.parametrize("sym", ["quarter", "none"])
def test_m13_layered_stack_z(tmp_path, sym):
    spec = layered("z", [0.003, 0.004, 0.005], [11, 12, 13])
    r = LayeredBoxMesher({}).mesh(spec, opts(sym), tmp_path)
    _check_layered(r, spec, sym)
    assert r.top_z_at_load_m == pytest.approx(0.012, abs=1e-15)


def test_m13_layered_stack_y_none(tmp_path):
    spec = layered("y", [0.002, 0.003, 0.001], [11, 12, 13])
    r = LayeredBoxMesher({}).mesh(spec, opts("none"), tmp_path)
    _check_layered(r, spec, "none")


@pytest.mark.parametrize("stack, sym, thick, pids", [
    ("z", "eighth", [0.003, 0.006, 0.003], [11, 12, 11]),       # 홀수: 가운데 층이 z0 에 잘림
    ("z", "eighth", [0.002, 0.004, 0.004, 0.002], [11, 12, 12, 11]),  # 짝수: 계면이 z0
    ("y", "quarter", [0.002, 0.002, 0.002], [11, 12, 11]),
    ("y", "eighth", [0.001, 0.004, 0.001], [11, 12, 11]),
])
def test_m13_layered_palindrome(tmp_path, stack, sym, thick, pids):
    spec = layered(stack, thick, pids)
    r = LayeredBoxMesher({}).mesh(spec, opts(sym), tmp_path)
    kf, ids, xyz = _check_layered(r, spec, sym)
    n = len(thick)
    for i in range(n // 2):  # 거울 쪽 층: 요소 0, 체적 = 짝 층
        assert r.regions[f"layer:{i}"]["element_count"] == 0
        assert r.regions[f"layer:{i}"]["volume_m3"] == pytest.approx(r.regions[f"layer:{n - 1 - i}"]["volume_m3"])
    assert list(r.regions) == [f"layer:{i}" for i in range(n)]
    if sym == "eighth":
        assert set(kf.node_sets[903][1]) == set(ids[xyz[:, 2] == 0.0].tolist())


@pytest.mark.parametrize("stack, sym, thick, pids", [
    ("z", "eighth", [0.003, 0.009], [11, 12]),
    ("z", "eighth", [0.004, 0.004, 0.004], [11, 12, 13]),       # 두께 회문, PID 아님
    ("y", "quarter", [0.002, 0.004], [11, 12]),
])
def test_m13_layered_non_palindrome_rejected(tmp_path, stack, sym, thick, pids):
    with pytest.raises(MeshError) as ei:
        LayeredBoxMesher({}).mesh(layered(stack, thick, pids), opts(sym), tmp_path)
    assert ei.value.code == "GEOMETRY_SYMMETRY_INCOMPATIBLE"


def test_layer_sum_checked_against_height():
    spec = T.GeometrySpec("layered_box", {"width": W, "thickness": TH, "height": 0.020},
                          layers=(("layer:0", 0.003), ("layer:1", 0.004)), stack_axis="z",
                          region_part_ids={"layer:0": 1, "layer:1": 2})
    assert any(i.code == "GEOMETRY_DIMENSION_INVALID" for i in LayeredBoxMesher({}).validate(spec))


def test_compression_determinism(tmp_path):
    spec = layered("z", [0.003, 0.006, 0.003], [11, 12, 11])
    a = LayeredBoxMesher({}).mesh(spec, opts("eighth"), tmp_path / "a")
    b = LayeredBoxMesher({}).mesh(spec, opts("eighth"), tmp_path / "b")
    assert a.mesh_path.read_bytes() == b.mesh_path.read_bytes()
