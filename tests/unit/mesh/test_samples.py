"""M-8 §2 규격 샘플(tests/fixtures/mesh/*.k) 재파싱 + 현재 코드 출력과 바이트 동일(회귀).

Impl-Solver `.k` 리더가 아직 없어 자체 고정 폭 파서(kfile.read_k)로 검사한다(M-8 대체 경로). 샘플은 Solver 와 공유.
샘플이 의도적으로 바뀌면 `python tests/fixtures/mesh/make_k_samples.py`로 다시 만든다.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

from matobserver.mesh import elements, kfile

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "mesh"
SAMPLES = {"hex8": "specimen_hex8.k", "tet4": "specimen_tet4.k", "tet10": "specimen_tet10.k"}
#: (1.4) 압축 샘플 (M-11, module-boundaries.md §2.1)
COMPRESSION_SAMPLES = ("specimen_axisym_quad.k", "jig_axisym.k", "specimen_box_eighth.k", "jig_platens_eighth.k")


def _load_generator():
    spec = importlib.util.spec_from_file_location("make_k_samples", FIX / "make_k_samples.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


@pytest.mark.parametrize("topology", list(SAMPLES))
def test_specimen_samples_parse(topology):
    kf = kfile.read_k((FIX / SAMPLES[topology]).read_bytes(), "specimen")
    assert kf.header_fields()["topology"] == topology
    conns = np.array([c for _p, c in kf.solids.values()])
    assert {kfile.solid_topology(tuple(c)) for c in conns} == {topology}
    nodes = {k: np.array(v) * 1e-3 for k, v in kf.nodes.items()}
    X = np.array([[nodes[n] for n in c] for c in conns])
    k = {"hex8": 8, "tet4": 4, "tet10": 10}[topology]
    vol = elements.volumes(topology, X[:, :k])
    assert (vol > 0).all()
    assert vol.sum() * 4 == pytest.approx(0.08 * 0.01 * 0.004, rel=1e-9)  # quarter
    assert set(kf.node_sets) == {901, 902, 4_900_001} and kf.part_sets == {900: (1,)}


def test_jig_sample_parse():
    kf = kfile.read_k((FIX / "jig_quarter.k").read_bytes(), "jig")
    assert set(kf.parts) == {1001, 1002} and set(kf.rigid_mats) == {1001, 1002}
    assert min(kf.nodes) >= 5_000_000


def test_samples_match_current_writer(tmp_path):
    gen = _load_generator()
    out = gen.generate(tmp_path)
    assert set(COMPRESSION_SAMPLES) <= set(out)
    for key, path in out.items():
        name = SAMPLES.get(key, key if key.endswith(".k") else "jig_quarter.k")
        produced = path.read_bytes()
        assert b"\r" not in produced  # 쓰기는 OS 무관 LF
        expected = (FIX / name).read_bytes().replace(b"\r\n", b"\n")  # CRLF 체크아웃 허용
        assert produced == expected, f"{name} differs: regenerate samples if intended"


@pytest.mark.parametrize("topology", list(SAMPLES))
def test_crlf_sample_reads_same_mesh(tmp_path, topology):
    lf = (FIX / SAMPLES[topology]).read_bytes().replace(b"\r\n", b"\n")
    crlf_path = tmp_path / "crlf.k"
    crlf_path.write_bytes(lf.replace(b"\n", b"\r\n"))
    a, b = kfile.read_k(lf), kfile.read_k(crlf_path.read_bytes())
    assert b.line_endings_normalized
    assert (a.nodes, a.solids, a.node_sets, a.part_sets) == (b.nodes, b.solids, b.node_sets, b.part_sets)



@pytest.mark.parametrize("name", [*SAMPLES.values(), "jig_quarter.k", *COMPRESSION_SAMPLES])
def test_m8_solver_reader_cross_parse(name):
    """M-8: Impl-Solver `.k` 리더(matobserver.deck.kfile.read_mesh)로 재파싱 — 자체 파서와 내용 일치."""
    try:
        from matobserver.deck.kfile import read_mesh
    except (ImportError, AttributeError):
        pytest.skip("Impl-Solver .k reader not available")
    path = FIX / name
    md = read_mesh(path)
    kf = kfile.read_k(path.read_bytes(), "jig" if name.startswith("jig") else "specimen")
    assert md.nodes == kf.nodes
    assert md.solids == kf.solids and md.shells == kf.shells
    assert md.node_sets == {k: v for k, (_t, v) in kf.node_sets.items()}
    assert md.part_sets == kf.part_sets
    if md.solids:
        assert md.solid_kind() == kf.header_fields()["topology"]


# ------------------------------------------------------------------------------------- (1.4) M-11
def _ccw(kf) -> np.ndarray:
    P = np.array([[kf.nodes[n][:2] for n in c] for _p, c in kf.shells.values()])
    nxt = np.roll(P, -1, axis=1) - P
    prv = np.roll(P, 1, axis=1) - P
    return nxt[..., 0] * prv[..., 1] - nxt[..., 1] * prv[..., 0]


def test_m11_axisym_specimen_sample():
    kf = kfile.read_k((FIX / "specimen_axisym_quad.k").read_bytes(), "specimen")
    hf = kf.header_fields()
    assert hf["topology"] == "quad4_axisym" and hf["axisym_axis"] == "y"
    assert "*ELEMENT_SOLID" not in kf.keywords and kf.keywords.count("*ELEMENT_SHELL") == 1
    xyz = np.array(list(kf.nodes.values()))
    assert (xyz[:, 2] == 0.0).all() and (xyz[:, 0] >= 0.0).all()
    assert (_ccw(kf) > 0).all()
    axis = set(kf.node_sets[904][1])
    assert axis == {n for n, p in kf.nodes.items() if p[0] == 0.0}
    side = set(kf.node_sets[4_900_002][1])
    assert side == {n for n, p in kf.nodes.items() if p[0] == 5.0}
    assert kf.part_sets == {900: (1,)} and {p for p, _c in kf.shells.values()} == {1}
    # 회전체 체적 = π·5²·10 mm³ (Pappus)
    P = np.array([[kf.nodes[n][:2] for n in c] for _p, c in kf.shells.values()])
    def cross(u, v):
        return u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]

    a1 = 0.5 * cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    a2 = 0.5 * cross(P[:, 2] - P[:, 0], P[:, 3] - P[:, 0])
    m = a1 * (P[:, 0, 0] + P[:, 1, 0] + P[:, 2, 0]) / 3 + a2 * (P[:, 0, 0] + P[:, 2, 0] + P[:, 3, 0]) / 3
    assert 2 * np.pi * m.sum() == pytest.approx(np.pi * 25 * 10, rel=1e-12)


def test_m11_axisym_jig_sample():
    kf = kfile.read_k((FIX / "jig_axisym.k").read_bytes(), "jig")
    assert kf.header_fields()["topology"] == "quad4_axisym"
    assert set(kf.parts) == {1001, 1002} and {s[0] for s in kf.sections.values()} == {15}
    assert {s[1] for s in kf.sections.values()} == {1.0}
    assert (_ccw(kf) > 0).all() and all(p[2] == 0.0 for p in kf.nodes.values())
    top = [kf.nodes[n][1] for p, c in kf.shells.values() if p == 1001 for n in c]
    bot = [kf.nodes[n][1] for p, c in kf.shells.values() if p == 1002 for n in c]
    assert min(top) == 10.0 and max(bot) == 0.0  # 초기 간격 0 (mm)


def test_m11_eighth_samples():
    kf = kfile.read_k((FIX / "specimen_box_eighth.k").read_bytes(), "specimen")
    assert set(kf.node_sets) == {901, 902, 903, 4_900_001}
    assert set(kf.node_sets[903][1]) == {n for n, p in kf.nodes.items() if p[2] == 0.0}
    jk = kfile.read_k((FIX / "jig_platens_eighth.k").read_bytes(), "jig")
    assert set(jk.parts) == {1001} and min(jk.nodes) >= 5_000_000


@pytest.mark.parametrize("name", ["specimen_axisym_quad.k", "jig_axisym.k"])
def test_m11_axisym_reader_rejects_violations(name):
    """§2.1 위반(시계 방향 요소, z ≠ 0, *ELEMENT_SOLID 혼용)은 자체 리더가 거절한다."""
    kind = "jig" if name.startswith("jig") else "specimen"
    text = (FIX / name).read_bytes().decode("ascii").replace("\r\n", "\n")
    lines = text.split("\n")
    k = lines.index("*ELEMENT_SHELL") + 1
    ln = lines[k]
    lines_cw = list(lines)
    lines_cw[k] = ln[:16] + ln[40:48] + ln[32:40] + ln[24:32] + ln[16:24]  # 절점 순서 뒤집기 → 시계 방향
    with pytest.raises(kfile.KFormatError):
        kfile.read_k("\n".join(lines_cw), kind)
    n = lines.index("*NODE") + 1
    lines_z = list(lines)
    lines_z[n] = lines[n][:40] + kfile.e16(0.5) + lines[n][56:]
    with pytest.raises(kfile.KFormatError):
        kfile.read_k("\n".join(lines_z), kind)
    if kind == "specimen":
        with pytest.raises(kfile.KFormatError):
            kfile.read_k(text.replace("*SET_PART_LIST", "*ELEMENT_SOLID\n*SET_PART_LIST"), kind)
