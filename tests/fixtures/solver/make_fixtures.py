"""픽스처 재생성 스크립트 (Impl-Solver). `python tests/fixtures/solver/make_fixtures.py` — 결정적 출력.

* reference_binout/binout + reference_curve.csv (S-5): 합성 binout(실제 LS-DYNA 디렉터리 모양)과 해석적 기대 곡선.
  rcforc 시간축(41점)과 nodout 시간축(61점)을 다르게 둬 공통 시간축 보간을 검사한다. 변위는 시간에 선형이라
  보간이 정확하다. 기대값: x = 0.8·t [mm] → m, y = −(−F_q)·4 [N] (master z, sign −1, quarter 배율 4).
* logs/*.txt (S-4): 종료 판정 로그 샘플.
* (1.4) reference_compression/ (S16·S-13): 축대칭 원기둥 메시(specimen_axisym.k, R 5 mm·h 10 mm, 반경 2·높이 4 분할) +
  binout(rcforc 41점 = 라디안당 반력, nodout 61점 = outer_surface 노드·상판 참조 노드 변위, 좌표 변수 없음) + 해석적
  기대값 expected.csv: x = 0.5·t [mm] → m, F = 2π·F_rad, D = 2·(5 + 0.15·t) [mm] → m (옆면 노드 u_x = 0.05t + 0.1t(1 − ζ²),
  ζ = 2y/h − 1 → 중앙 노드 최대).
* (1.4) reference_d3plot/{axisym,solid3d}/d3plot + expected.json (S18): lasso writer 로 만든 합성 d3plot. 체적은 이 파일이
  독립 공식(원뿔대 차·평행육면체 행렬식·사면체 1/6)으로 계산하고, field_max(전 시점)·field_percentile(마지막 시점, 체적
  가중 p90 역 CDF)를 기대값으로 기록한다.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from binout_writer import write_binout  # noqa: E402

CID = 7
INDENTER = 5000001
SUPPORT = 5000031
MIDSPAN = 1


def f_quarter(t: np.ndarray) -> np.ndarray:
    """quarter 모델 압자 반력 크기 [N] (비선형, 단조)."""
    return 25.0 * t + 3.0 * t ** 2 - 0.2 * t ** 3


def make_reference_binout() -> None:
    out = HERE / "reference_binout"
    out.mkdir(exist_ok=True)
    ty = np.linspace(0.0, 5.0, 41)
    tx = np.linspace(0.0, 5.0, 61)
    fq = f_quarter(ty)
    ids = [3, 3, CID, CID]  # 다른 접촉(3) 섞음
    side = [0, 1, 0, 1]
    z = np.stack([0.5 * fq, -0.5 * fq, fq, -fq], axis=1)
    rc = {"metadata": {"ids": ids, "side": side}, "time": ty,
          "series": {"x_force": 0.01 * z, "y_force": -0.02 * z, "z_force": z}}
    nodes = [MIDSPAN, INDENTER, SUPPORT]
    uz = np.stack([-0.7 * tx, -0.8 * tx, -0.05 * tx], axis=1)  # mm
    nd = {"metadata": {"ids": nodes}, "time": tx,
          "series": {"x_displacement": 0.0 * uz, "y_displacement": 0.0 * uz, "z_displacement": uz}}
    ke = 0.002 * ty ** 2
    ie = 1.0 + ty ** 2
    gl = {"time": ty, "series": {"kinetic_energy": ke, "internal_energy": ie}}
    write_binout(out / "binout", {"rcforc": rc, "nodout": nd, "glstat": gl})
    x_m = 0.8 * ty * 1e-3
    y_n = 4.0 * fq
    rel_m = (0.7 - 0.05) * ty * 1e-3  # midspan − support, sign −1
    with open(out / "reference_curve.csv", "w", newline="\n") as f:
        f.write("# S-5 expected: t[s], x_crosshead[m], force[N], x_deflection[m]\n")
        for row in zip(ty, x_m, y_n, rel_m):
            f.write(",".join(repr(float(v)) for v in row) + "\n")


LOGS = {
    "normal_implicit.txt": " Version : smp d R13.1.1\n ...\n N o r m a l    t e r m i n a t i o n   11/08/26 10:00:00\n",
    "normal_mpp.txt": "     |  Version : mpp s R12.0.0                      |\n Normal termination\n",
    # R16.1 MPP double (Windows, Intel MPI 2018) d3hsp 머리말 형태 — 실제 문구는 G3에서 대조(추정)
    "normal_mpp_r16.txt": ("     |  Version : mpp d R16.1.0    Date: 06/27/2025    |\n"
                           "     |  Revision: R16.1-117-g4b5b2b2   Time: 10:00:00  |\n"
                           "     |  Features enabled in this version:              |\n"
                           "     |    Distributed Memory Parallel                  |\n"
                           "     |  Precision  : Double precision (I8R8)           |\n"
                           "     |  Licensed to: ANSYS2024R1 license               |\n"
                           " N o r m a l    t e r m i n a t i o n   11/30/26 10:00:00\n"),
    # 사내 .bat 환경 초기화 실패 (LS-DYNA 기동 전) — mo_run.log 에만 남는다
    "batch_init_fail.txt": "E r r o r: Failed to initialize the LS-DYNA environment (lsdynaintelvar.bat).\n",
    "error.txt": " Version : smp d R13.1.1\n *** Error 10111 (KEY+111)\n E r r o r    t e r m i n a t i o n   11/08/26\n",
    "license.txt": " Version : smp d R13.1.1\n ***  LICENSE ERROR : Unable to checkout license (FlexNet)\n E r r o r    t e r m i n a t i o n\n",
    "license_no_term.txt": "lmgrd is not running: License server machine is down or not responding.\n",
    "diverged.txt": " Version : smp d R13.1.1\n *** Error 70031: nonlinear solver failed to converge\n E r r o r    t e r m i n a t i o n\n",
    "truncated.txt": " Version : smp d R13.1.1\n cycle 1000 t 0.4\n",
    "penetration.txt": (" Version : smp d R13.1.1\n *** Warning 40513 (SOL+513)\n"
                        "   initial penetration of node 12 = 1.2000E-03\n"
                        "   initially penetrating node 14 penetration = 3.5000E-03\n"
                        " N o r m a l    t e r m i n a t i o n\n"),
}


def make_reference_compression() -> None:
    """S16: 축대칭 원기둥 outer_surface 기준 binout + 메시 + 기대 CSV."""
    out = HERE / "reference_compression"
    out.mkdir(exist_ok=True)
    R, H, nr, ny = 5.0, 10.0, 2, 4
    nid = {}
    lines = ["*KEYWORD", "$ matobserver mesh",
             "$ generator=solver_fixture version=1 topology=quad4_axisym target_size_mm=2.5 units=mm-N-s-tonne",
             "$ input_sha256=fixture", "$ axisym_axis=y", "*NODE"]
    k = 0
    for j in range(ny + 1):
        for i in range(nr + 1):
            k += 1
            nid[(i, j)] = k
            lines.append(f"{k:>8d}{R * i / nr:>16.9e}{H * j / ny:>16.9e}{0.0:>16.9e}{0:>8d}{0:>8d}")
    lines.append("*ELEMENT_SHELL")
    e = 0
    for j in range(ny):
        for i in range(nr):
            e += 1
            ns = (nid[(i, j)], nid[(i + 1, j)], nid[(i + 1, j + 1)], nid[(i, j + 1)])
            lines.append(f"{e:>8d}{1:>8d}" + "".join(f"{n:>8d}" for n in ns))
    axis = [nid[(0, j)] for j in range(ny + 1)]
    outer = [nid[(nr, j)] for j in range(ny + 1)]
    for sid, title, mem in ((904, "axis", axis), (4900001, "outer_surface", outer)):
        lines += ["*SET_NODE_LIST_TITLE", title, f"{sid:>10d}", "".join(f"{m:>10d}" for m in mem)]
    lines += ["*SET_PART_LIST_TITLE", "specimen", f"{900:>10d}", f"{1:>10d}", "*END"]
    (out / "specimen_axisym.k").write_text("\n".join(lines) + "\n", newline="\n")

    ty = np.linspace(0.0, 4.0, 41)
    tx = np.linspace(0.0, 4.0, 61)
    f_rad = 100.0 * ty + 20.0 * ty ** 2  # 라디안당 반력 크기 [N/rad]
    rc = {"metadata": {"ids": [1, 1], "side": [0, 1]}, "time": ty,  # 접촉 1 = 상판–시편(매니페스트 contact_id)
          "series": {"x_force": np.zeros((41, 2)), "y_force": np.stack([f_rad, -f_rad], axis=1), "z_force": np.zeros((41, 2))}}
    platen = 5000001
    nodes = outer + [platen]
    ux, uy = np.zeros((61, len(nodes))), np.zeros((61, len(nodes)))
    for c, n in enumerate(outer):
        zeta = 2.0 * (H * outer.index(n) / ny) / H - 1.0
        ux[:, c] = 0.05 * tx + 0.1 * tx * (1.0 - zeta * zeta)
        uy[:, c] = -0.5 * tx * (H * outer.index(n) / ny) / H
    uy[:, -1] = -0.5 * tx
    nd = {"metadata": {"ids": nodes}, "time": tx,
          "series": {"x_displacement": ux, "y_displacement": uy, "z_displacement": np.zeros_like(ux)}}
    write_binout(out / "binout", {"rcforc": rc, "nodout": nd})
    with open(out / "expected.csv", "w", newline="\n") as f:
        f.write("# S16 expected: t[s], x_platen[m] (sign -1), force[N] (2*pi*F_rad), diameter[m] (2*(5+0.15t) mm)\n")
        for t in tx:
            fr = 100.0 * t + 20.0 * t ** 2
            f.write(",".join(repr(float(v)) for v in (t, 0.5 * t * 1e-3, 2.0 * np.pi * fr, 2.0 * (5.0 + 0.15 * t) * 1e-3)) + "\n")


def _p_inverse_cdf(values, weights, p):
    """기대값 계산용(독립 구현): 오름차순 누적 가중 비율이 처음 p/100 이상이 되는 값."""
    pairs = sorted(zip(values, weights))
    total = sum(w for _, w in pairs)
    acc = 0.0
    for v, w in pairs:
        acc += w
        if acc / total >= p / 100.0 - 1e-12:
            return v
    return pairs[-1][0]


def make_reference_d3plot() -> None:
    """S18: 축대칭(셸 배열)·3D(고체) 합성 d3plot 과 기대값."""
    import json

    from lasso.dyna import ArrayType as A, D3plot

    root = HERE / "reference_d3plot"
    expected = {}
    # ---- 축대칭: (r, y) 사각 6개(직사각 4 + 경사 옆면 2) + skin(pid 2) 1개
    coords = [(0.0, 0.0), (1.0, 0.0), (3.0, 0.0), (6.0, 0.0), (0.0, 2.0), (1.0, 2.0), (3.0, 2.0), (6.0, 2.0),
              (0.0, 5.0), (1.0, 5.0), (3.0, 5.0), (4.5, 5.0), (6.5, 5.0), (6.5, 0.0), (6.5, 2.0)]
    quads = [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (4, 5, 9, 8), (5, 6, 10, 9), (6, 7, 11, 10), (3, 13, 14, 7)]
    pids_ax = [1, 1, 1, 1, 1, 1, 2]

    def ring(q):  # 원뿔대 차: 바깥 변 (r_o1→r_o2), 안쪽 변 (r_i1→r_i2), 높이 h (위·아래 변이 수평)
        (ri1, y1), (ro1, _), (ro2, y2), (ri2, _) = (coords[i] for i in q)
        h = y2 - y1
        fr = lambda a, b: np.pi * h / 3.0 * (a * a + a * b + b * b)
        return fr(ro1, ro2) - fr(ri1, ri2)

    vol_ax = [ring(q) for q in quads]
    last_ax = [0.40, 0.30, 0.10, 0.25, 0.20, 0.05, 0.90]
    early_ax = [0.10, 0.50, 0.05, 0.10, 0.10, 0.02, 0.10]  # 2번 요소는 이전 시점이 최대(field_max 는 전 시점)
    d = root / "axisym"
    d.mkdir(parents=True, exist_ok=True)
    xyz = np.array([(r, y, 0.0) for r, y in coords])
    d3 = D3plot()
    d3.arrays[A.node_coordinates] = xyz
    d3.arrays[A.node_ids] = np.arange(1, len(xyz) + 1)
    d3.arrays[A.part_ids] = np.array([1, 2])
    d3.arrays[A.global_timesteps] = np.array([0.0, 0.5, 1.0])
    d3.arrays[A.node_displacement] = np.repeat(xyz[None], 3, axis=0)
    d3.arrays[A.element_shell_node_indexes] = np.array(quads)
    d3.arrays[A.element_shell_ids] = np.arange(1, len(quads) + 1)
    d3.arrays[A.element_shell_part_indexes] = np.array([p - 1 for p in pids_ax])
    eps = np.array([np.zeros(len(quads)), early_ax, last_ax])
    d3.arrays[A.element_shell_effective_plastic_strain] = np.stack([eps, 0.5 * eps, 0.25 * eps], axis=2)
    d3.write_d3plot(str(d / "d3plot"))
    body = [i for i, p in enumerate(pids_ax) if p == 1]
    expected["axisym"] = {
        "volumes_mm3": vol_ax,
        "field_max": {"body": max(max(last_ax[i], early_ax[i]) for i in body), "skin": max(last_ax[6], early_ax[6])},
        "field_percentile": {"body": _p_inverse_cdf([last_ax[i] for i in body], [vol_ax[i] for i in body], 90.0),
                             "skin": last_ax[6]},
    }
    # ---- 3D: 직육면체 3개(크기 다름), 전단 평행육면체 1개, 축퇴 사면체(N4 반복) 1개 + skin(pid 2) 1개
    nodes: list[tuple[float, float, float]] = []

    def add(p):
        nodes.append(tuple(float(v) for v in p))
        return len(nodes) - 1

    def box(o, a, b, c):
        o, a, b, c = (np.array(v, float) for v in (o, a, b, c))
        pts = [o, o + a, o + a + b, o + b, o + c, o + a + c, o + a + b + c, o + b + c]
        return [add(p) for p in pts], abs(float(np.linalg.det(np.stack([a, b, c]))))

    elems, vols = [], []
    for o, a, b, c in (((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)), ((2, 0, 0), (2, 0, 0), (0, 1, 0), (0, 0, 1)),
                       ((5, 0, 0), (1, 0, 0), (0, 3, 0), (0, 0, 2)), ((0, 5, 0), (2, 0, 0), (0.5, 1.5, 0), (0.3, 0.2, 1.2)),
                       ((9, 9, 9), (1, 0, 0), (0, 1, 0), (0, 0, 1))):
        idx, v = box(o, a, b, c)
        elems.append(idx)
        vols.append(v)
    t = [add(p) for p in ((0, 0, 10), (3, 0, 10), (0, 2, 10), (0, 0, 14))]
    elems.insert(4, [t[0], t[1], t[2], t[3], t[3], t[3], t[3], t[3]])
    vols.insert(4, 3.0 * 2.0 * 4.0 / 6.0)
    pids_3d = [1, 1, 1, 1, 1, 2]
    last_3d = [0.60, 0.20, 0.35, 0.05, 0.15, 0.70]
    early_3d = [0.30, 0.05, 0.10, 0.02, 0.65, 0.10]  # 사면체: 이전 시점 최대
    d = root / "solid3d"
    d.mkdir(parents=True, exist_ok=True)
    xyz = np.array(nodes)
    d3 = D3plot()
    d3.arrays[A.node_coordinates] = xyz
    d3.arrays[A.node_ids] = np.arange(1, len(xyz) + 1)
    d3.arrays[A.part_ids] = np.array([1, 2])
    d3.arrays[A.global_timesteps] = np.array([0.0, 0.5, 1.0])
    d3.arrays[A.node_displacement] = np.repeat(xyz[None], 3, axis=0)
    d3.arrays[A.element_solid_node_indexes] = np.array(elems)
    d3.arrays[A.element_solid_ids] = np.arange(1, len(elems) + 1)
    d3.arrays[A.element_solid_part_indexes] = np.array([p - 1 for p in pids_3d])
    d3.arrays[A.element_solid_effective_plastic_strain] = np.array([np.zeros(len(elems)), early_3d, last_3d])[:, :, None]
    d3.write_d3plot(str(d / "d3plot"))
    body = [i for i, p in enumerate(pids_3d) if p == 1]
    expected["solid3d"] = {
        "volumes_mm3": vols,
        "field_max": {"body": max(max(last_3d[i], early_3d[i]) for i in body), "skin": max(last_3d[5], early_3d[5])},
        "field_percentile": {"body": _p_inverse_cdf([last_3d[i] for i in body], [vols[i] for i in body], 90.0),
                             "skin": last_3d[5]},
    }
    (root / "expected.json").write_text(json.dumps(expected, indent=2, sort_keys=True) + "\n", newline="\n")


def make_logs() -> None:
    d = HERE / "logs"
    d.mkdir(exist_ok=True)
    for name, text in LOGS.items():
        (d / name).write_text(text, newline="\n")


if __name__ == "__main__":
    make_reference_binout()
    make_logs()
    make_reference_compression()
    make_reference_d3plot()
