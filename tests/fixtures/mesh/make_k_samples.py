"""§2 규격 샘플 메시(.k) 생성 — Impl-Solver S-6(tet10 샘플 덱 실제 실행)·M-8 공유용.

    python tests/fixtures/mesh/make_k_samples.py

3점굽힘 1/4 대칭: 시편 80×10×4 mm, 스팬 64 mm, 압자·지지 R 5 mm, target 1 mm, 두께 방향 4요소.
PID 1, 시편 파트 세트 900, 대칭 세트 sym_x0=901·sym_y0=902, 참조점 세트 4900001(midspan_bottom).
지그: 압자 PID/MID 1001, 지지 PID/MID 1002, 강재 E 2.1e11 Pa·ν 0.3·ρ 7850 kg/m³.

| 파일 | 내용 |
| --- | --- |
| specimen_hex8.k / specimen_tet4.k / specimen_tet10.k | 시편 (mo_specimen.k 형식) |
| jig_quarter.k | 지그 (mo_jig.k 형식) |

(1.4) 압축 샘플 — Impl-Solver S-14·S-16·S-17 공유(module-boundaries.md §2.1):

| 파일 | 내용 |
| --- | --- |
| specimen_axisym_quad.k | 원기둥 h/D = 1(D 10 mm, h 10 mm) 축대칭 2D quad4_axisym, target 0.5 mm, PID 1, 파트 세트 900, `axis` 904, 참조점 top_center 4900001·outer_surface(node_set) 4900002 |
| jig_axisym.k | 위 시편의 강체 압판 띠(상 1001·하 1002, ELFORM 15, 두께 칸 1.0 mm, 반경 길이 2 × 5 mm) |
| specimen_box_eighth.k | 육면체 압축 1/8(W 10 × T 10 × h 10 mm, hex8, target 0.5 mm), sym_x0 901·sym_y0 902·sym_z0 903, top_center 4900001 |
| jig_platens_eighth.k | 위 시편의 상판(1001)만, 3D B-T 셸 판(한 변 2 × 10 mm) |
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from matobserver.core import types as T
from matobserver.mesh.axisym import CylinderMesher
from matobserver.mesh.box import BoxMesher
from matobserver.mesh.jig import Bending3pRollersJig, CompressionPlatensJig

HERE = Path(__file__).resolve().parent
SPEC = T.GeometrySpec(kind="box", dimensions={"width": 0.010, "thickness": 0.004, "total_length": 0.080},
                      region_part_ids={"specimen": 1},
                      reference_points=(T.ReferencePointRequest("midspan_bottom", {"x": 0.0, "y": 0.0, "z": "min"}),))


def opts(topology: str) -> T.MeshOptions:
    return T.MeshOptions(topology=topology, target_size_m=0.001, min_elems_through_thickness=4, max_elements=200_000,
                         symmetry="quarter", part_set_id=900, node_set_ids={"sym_x0": 901, "sym_y0": 902})


def jig_spec(specimen: T.MeshResult) -> T.JigSpec:
    return T.JigSpec(generator="jig.bending3p_rollers",
                     params_si={"span": 0.064, "indenter_radius": 0.005, "support_radius": 0.005},
                     part_ids={"indenter": 1001, "support": 1002}, mids={"indenter": 1001, "support": 1002},
                     rigid={"E": 2.1e11, "poisson": 0.3, "density": 7850.0}, specimen=specimen, symmetry="quarter")


RIGID = {"E": 2.1e11, "poisson": 0.3, "density": 7850.0}


def _node_set_ref(name: str, locate: dict) -> T.ReferencePointRequest:
    try:
        return T.ReferencePointRequest(name, locate, kind="node_set")  # type: ignore[call-arg]
    except TypeError:  # core 타입에 1.4 kind 필드가 아직 없을 때
        rp = T.ReferencePointRequest(name, locate)
        object.__setattr__(rp, "kind", "node_set")
        return rp


def generate_compression(dest: Path, tmp: Path) -> dict[str, Path]:
    out: dict[str, Path] = {}
    cyl = T.GeometrySpec(kind="cylinder", dimensions={"height": 0.010, "diameter": 0.010}, region_part_ids={"specimen": 1},
                         reference_points=(T.ReferencePointRequest("top_center", {"x": 0.0, "y": "max"}),
                                           _node_set_ref("outer_surface", {"x": "max"})))
    o = T.MeshOptions(topology="quad4_axisym", target_size_m=0.0005, min_elems_through_thickness=4,  # type: ignore[arg-type]
                      max_elements=200_000, symmetry="axisym", part_set_id=900, node_set_ids={"axis": 904})  # type: ignore[arg-type]
    r = CylinderMesher({}).mesh(cyl, o, tmp / "axisym")
    j = CompressionPlatensJig({}).mesh(T.JigSpec(
        generator="jig.compression_platens", params_si={"section_elform": 15},
        part_ids={"platen_top": 1001, "platen_bottom": 1002}, mids={"platen_top": 1001, "platen_bottom": 1002},
        rigid=RIGID, specimen=r, symmetry="axisym"), None, tmp / "axisym")
    for src, name in ((r.mesh_path, "specimen_axisym_quad.k"), (j.mesh_path, "jig_axisym.k")):
        shutil.copyfile(src, dest / name)
        out[name] = dest / name
    box = T.GeometrySpec(kind="box", dimensions={"width": 0.010, "thickness": 0.010, "height": 0.010},
                         region_part_ids={"specimen": 1},
                         reference_points=(T.ReferencePointRequest("top_center", {"x": 0.0, "y": 0.0, "z": "max"}),))
    o = T.MeshOptions(topology="hex8", target_size_m=0.0005, min_elems_through_thickness=4, max_elements=200_000,
                      symmetry="eighth", part_set_id=900,  # type: ignore[arg-type]
                      node_set_ids={"sym_x0": 901, "sym_y0": 902, "sym_z0": 903})
    r = BoxMesher({}).mesh(box, o, tmp / "eighth")
    j = CompressionPlatensJig({}).mesh(T.JigSpec(
        generator="jig.compression_platens", params_si={}, part_ids={"platen_top": 1001}, mids={"platen_top": 1001},
        rigid=RIGID, specimen=r, symmetry="eighth"), None, tmp / "eighth")
    for src, name in ((r.mesh_path, "specimen_box_eighth.k"), (j.mesh_path, "jig_platens_eighth.k")):
        shutil.copyfile(src, dest / name)
        out[name] = dest / name
    return out


def generate(dest: Path) -> dict[str, Path]:
    out: dict[str, Path] = {}
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        hex_result = None
        for topo in ("hex8", "tet4", "tet10"):
            r = BoxMesher({}).mesh(SPEC, opts(topo), tmp / topo)
            p = dest / f"specimen_{topo}.k"
            shutil.copyfile(r.mesh_path, p)
            out[topo] = p
            if topo == "hex8":
                hex_result = r
        j = Bending3pRollersJig({}).mesh(jig_spec(hex_result), None, tmp / "jig")
        p = dest / "jig_quarter.k"
        shutil.copyfile(j.mesh_path, p)
        out["jig"] = p
        out.update(generate_compression(dest, tmp))
    return out


if __name__ == "__main__":
    for k, v in generate(HERE).items():
        print(k, v.name, v.stat().st_size)
