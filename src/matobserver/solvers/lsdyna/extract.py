"""추출기 카탈로그 구현 (testspec.md §4) — binout(RCFORC·NODOUT·GLSTAT) → SI 곡선.

* 단위: binout 값은 덱 단위(mm·N·s) → SI(m·N·s)로 환산(module-boundaries.md §3).
* 부호 `sign`, 대칭 배율 `scale: symmetry` 또는 수치를 여기서 적용. (1.4) `scale: symmetry` 는 rcforc → 매니페스트
  `symmetry.force_scale`, nodout → `symmetry.disp_scale`(기본 1). 배율의 출처는 메시다: `case.specimen_mesh.symmetry`
  가 `none`(stp 등)이면 매니페스트와 무관하게 1 (plugins.md §4.2, 계약 S18).
* x·y가 다른 블록이면 y(보통 힘)의 시간축에 x를 선형 보간해 짝짓는다(두 시간축의 공통 구간만).
* 블록·변수·ID가 없으면 그 응답은 빈 곡선(부분 결과 허용, plugins.md §4.2 `extract`).
* (1.4) `nodout_radial_max`: 노드 세트(`node_set: {ref}`)의 현재 좌표에서 대칭축 거리 r 의 최대 ×2 = 직경 이력.
  현재 좌표는 nodout `{c}_coordinate`가 있으면 그것, 없으면 시편 메시 초기 좌표 + `{c}_displacement`. 축대칭(axis y):
  r = x, 3D(axis z): r = √(x² + y²). 응답 `evaluate_at = final_x`면 같은 응답 `extractor.x`와 짝지은 곡선
  (`y_quantity = "diameter"`), 아니면 마지막 시점 스칼라(testspec.md §4, plugins.md §4.2).
* (1.4) d3plot 필드(`read_d3plot_fields`): 슬롯 요소의 유효소성변형률(적분층 최대)과 **초기 형상** 요소 체적.
  `field_max` = 전 시점 최대, `field_percentile` = 마지막 출력 시점 값의 체적 가중 p-백분위(아래 정의) — 요청
  `OutputRequest.field_percentile`(p)이 있을 때만. 축대칭 2D 요소(d3plot 셸 배열) 체적 = 2π·r̄·A(Pappus, r̄ = 면적 중심
  반경), 3D 고체 = 삼선형 사상 2×2×2 Gauss 적분(사면체 축퇴 N4…N8 반복은 행렬식/6).
* 체적 가중 백분위(이 구현의 정의): 값 오름차순 정렬, 누적 체적 비율이 처음 p/100 이상이 되는 요소의 값(역 CDF,
  보간 없음). 균일 변형이면 field_max 와 같다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

import numpy as np

import dataclasses
import math

from ...core import units
from ...core.types import CurveData, Extracted, ExtractorRef, SimulationCase
from ...deck.assemble import mesh_data, model_dimension, resolve_node, resolve_node_set
from .binout import ResultSource, series

SUPPORTED_EXTRACTORS = frozenset({"rcforc_resultant", "nodout_disp", "nodout_rel_disp", "time", "field_max", "glstat_ratio",
                                  "nodout_radial_max", "field_percentile"})

#: (1.4) `Extracted.field_percentile` — core 반영 전에는 같은 필드를 더한 하위 클래스(isinstance Extracted 유지)
if "field_percentile" in {f.name for f in dataclasses.fields(Extracted)}:
    ExtractedOut = Extracted
else:
    @dataclass(frozen=True, eq=False)
    class ExtractedOut(Extracted):  # type: ignore[no-redef]
        field_percentile: Mapping[str, Mapping[str, float]] = field(default_factory=dict)

_COMPONENTS = ("x", "y", "z")


@dataclass(frozen=True)
class ExtractSettings:
    rcforc_side_codes: Mapping[str, int] = field(default_factory=lambda: {"slave": 0, "master": 1})


class ExtractionError(KeyError):
    pass


def _time(src: ResultSource, block: str) -> np.ndarray:
    return np.asarray(src.read(block, "time"), dtype=float).reshape(-1)


def rcforc_resultant(src: ResultSource, args: Mapping[str, Any], case: SimulationCase,
                     settings: ExtractSettings) -> tuple[np.ndarray, np.ndarray]:
    cid = int(args["contact_id"])
    side = str(args.get("side", "master"))
    ids = np.asarray(src.read("rcforc", "ids"), dtype=int).reshape(-1)
    try:
        sides = np.asarray(src.read("rcforc", "side"), dtype=int).reshape(-1)
    except KeyError:
        sides = None
    cols = np.flatnonzero(ids == cid)
    if sides is not None:
        code = settings.rcforc_side_codes.get(side)
        if code is None:
            raise ExtractionError(f"unknown rcforc side {side!r}")
        cols = cols[sides[cols] == int(code)]
    elif len(cols) >= 2:  # side 정보가 없으면 (slave, master) 순서로 본다
        cols = cols[[0 if side == "slave" else 1]]
    if len(cols) == 0:
        raise ExtractionError(f"rcforc: contact id {cid} side {side} not found")
    col = int(cols[0])
    t = _time(src, "rcforc")
    comp = str(args.get("component", "z"))
    if comp == "magnitude":
        f = np.sqrt(sum(series(src, "rcforc", f"{c}_force", len(ids))[:, col] ** 2 for c in _COMPONENTS))
    elif comp in _COMPONENTS:
        f = series(src, "rcforc", f"{comp}_force", len(ids))[:, col]
    else:
        raise ExtractionError(f"rcforc: unknown component {comp!r}")
    k = _scale(args, case, "force_scale")
    f_si = units.to_si("force", f)
    return t, float(args.get("sign", 1)) * k * f_si


def symmetry_scale(case: SimulationCase, key: str) -> float:
    """매니페스트 `symmetry.<key>`(force_scale|disp_scale, 기본 1). 메시가 대칭 미적용(`none`)이면 1."""
    mesh = getattr(case, "specimen_mesh", None)
    if mesh is not None and str(getattr(mesh, "symmetry", "none") or "none") == "none":
        return 1.0
    return float((case.manifest.get("symmetry") or {}).get(key, 1.0))


def _scale(args: Mapping[str, Any], case: SimulationCase, key: str) -> float:
    scale = args.get("scale")
    if scale is None:
        return 1.0
    if scale == "symmetry":
        return symmetry_scale(case, key)
    return float(scale)


def _nodout_disp(src: ResultSource, node_id: int, comp: str) -> np.ndarray:
    ids = np.asarray(src.read("nodout", "ids"), dtype=int).reshape(-1)
    hit = np.flatnonzero(ids == node_id)
    if len(hit) == 0:
        raise ExtractionError(f"nodout: node {node_id} not found")
    if comp == "magnitude":
        return np.sqrt(sum(series(src, "nodout", f"{c}_displacement", len(ids))[:, hit[0]] ** 2 for c in _COMPONENTS))
    if comp not in _COMPONENTS:
        raise ExtractionError(f"nodout: unknown component {comp!r}")
    return series(src, "nodout", f"{comp}_displacement", len(ids))[:, hit[0]]


def nodout_disp(src: ResultSource, args: Mapping[str, Any], case: SimulationCase) -> tuple[np.ndarray, np.ndarray]:
    node = resolve_node(args["node"], case)
    u = _nodout_disp(src, node, str(args.get("component", "z")))
    return _time(src, "nodout"), float(args.get("sign", 1)) * _scale(args, case, "disp_scale") * units.mm_to_m(u)


def nodout_rel_disp(src: ResultSource, args: Mapping[str, Any], case: SimulationCase) -> tuple[np.ndarray, np.ndarray]:
    comp = str(args.get("component", "z"))
    node = resolve_node(args["node"], case)
    refs = [resolve_node(r, case) for r in args.get("ref_nodes", ())]
    if not refs:
        raise ExtractionError("nodout_rel_disp needs ref_nodes")
    u = _nodout_disp(src, node, comp)
    u_ref = np.mean([_nodout_disp(src, r, comp) for r in refs], axis=0)
    return _time(src, "nodout"), float(args.get("sign", 1)) * _scale(args, case, "disp_scale") * units.mm_to_m(u - u_ref)


def _nodout_current_coords(src: ResultSource, nodes: list[int], case: SimulationCase) -> dict[str, np.ndarray]:
    """노드별 현재 좌표 [mm] {c: (n_t, n_nodes)}. nodout `{c}_coordinate` 우선, 없으면 메시 초기 좌표 + 변위."""
    ids = np.asarray(src.read("nodout", "ids"), dtype=int).reshape(-1)
    pos = {int(n): i for i, n in enumerate(ids)}
    missing = [n for n in nodes if n not in pos]
    if missing:
        raise ExtractionError(f"nodout: nodes {missing[:5]} not found")
    cols = [pos[n] for n in nodes]
    out: dict[str, np.ndarray] = {}
    md = None
    for k, c in enumerate(_COMPONENTS):
        try:
            cur = series(src, "nodout", f"{c}_coordinate", len(ids))
            if cur.shape[0] > 0:  # lasso 는 없는 변수에 빈 배열을 주기도 한다
                out[c] = cur[:, cols]
                continue
        except (KeyError, ValueError):
            pass
        if md is None:
            md = mesh_data(case.specimen_mesh.mesh_path)
        x0 = np.array([md.nodes[n][k] for n in nodes], dtype=float)
        out[c] = x0[None, :] + series(src, "nodout", f"{c}_displacement", len(ids))[:, cols]
    return out


def nodout_radial_max(src: ResultSource, args: Mapping[str, Any], case: SimulationCase) -> tuple[np.ndarray, np.ndarray]:
    """(1.4) 시간별 최대 직경 [m] = 2·max_i r_i(t). `axis: y`(축대칭 대칭축, r = x) | `z`(3D 하중축, r = √(x²+y²))."""
    spec = args.get("node_set")
    if spec is None:
        raise ExtractionError("nodout_radial_max needs node_set")
    nodes = resolve_node_set(spec, case)
    if not nodes:
        raise ExtractionError("nodout_radial_max: empty node set")
    axis = str(args.get("axis", "y" if model_dimension(case) == "axisym" else "z"))
    xyz = _nodout_current_coords(src, nodes, case)
    if axis == "y":
        r = np.abs(xyz["x"])
    elif axis == "z":
        r = np.hypot(xyz["x"], xyz["y"])
    elif axis == "x":
        r = np.hypot(xyz["y"], xyz["z"])
    else:
        raise ExtractionError(f"nodout_radial_max: unknown axis {axis!r}")
    return _time(src, "nodout"), units.mm_to_m(2.0 * np.max(r, axis=1))


def glstat_ratio(src: ResultSource, args: Mapping[str, Any] | None = None) -> float:
    num = str((args or {}).get("numerator", "kinetic"))
    den = str((args or {}).get("denominator", "internal"))
    a = np.asarray(src.read("glstat", f"{num}_energy"), dtype=float).reshape(-1)
    b = np.asarray(src.read("glstat", f"{den}_energy"), dtype=float).reshape(-1)
    if len(b) == 0:
        raise ExtractionError("glstat: empty")
    floor = 1e-6 * float(np.max(np.abs(b))) if np.max(np.abs(b)) > 0 else 0.0
    mask = np.abs(b) > floor
    if not mask.any():
        return 0.0
    return float(np.max(np.abs(a[mask]) / np.abs(b[mask])))


def _series_for(ref: ExtractorRef, src: ResultSource, case: SimulationCase,
                settings: ExtractSettings) -> tuple[np.ndarray, np.ndarray]:
    if ref.name == "rcforc_resultant":
        return rcforc_resultant(src, ref.args, case, settings)
    if ref.name == "nodout_disp":
        return nodout_disp(src, ref.args, case)
    if ref.name == "nodout_rel_disp":
        return nodout_rel_disp(src, ref.args, case)
    if ref.name == "nodout_radial_max":
        return nodout_radial_max(src, ref.args, case)
    if ref.name == "time":
        block = str(ref.args.get("block", "rcforc"))
        t = _time(src, block)
        return t, t.copy()
    raise ExtractionError(f"extractor {ref.name!r} does not give a time series")


def pair_on_time(tx: np.ndarray, x: np.ndarray, ty: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """y 시간축(공통 구간)에 x를 선형 보간."""
    tx, x, ty, y = (np.asarray(a, dtype=float).reshape(-1) for a in (tx, x, ty, y))
    if len(tx) == 0 or len(ty) == 0:
        return np.array([]), np.array([])
    if len(tx) == len(ty) and np.array_equal(tx, ty):
        return x.copy(), y.copy()
    lo, hi = max(tx[0], ty[0]), min(tx[-1], ty[-1])
    m = (ty >= lo) & (ty <= hi)
    return np.interp(ty[m], tx, x), y[m]


FieldReader = Callable[[Path, SimulationCase], Mapping[str, Mapping[str, float]]]


# ======================================================================================
# d3plot 필드 (field_max, (1.4) field_percentile)
# ======================================================================================
@dataclass(frozen=True, eq=False)
class ElementField:
    """요소 묶음(같은 종류) 하나의 필드 값. 체적은 초기 형상 기준 [mm³](비율만 쓰므로 단위 무관)."""

    kind: str  # "solid" | "shell"
    part_ids: np.ndarray  # (n_el,) 요소 PID
    volumes: np.ndarray  # (n_el,) 초기 체적 (축대칭 셸은 회전체 체적, 3D 셸은 0)
    eps_last: np.ndarray  # (n_el,) 마지막 출력 시점 유효소성변형률(적분층 최대)
    eps_max: np.ndarray  # (n_el,) 전 시점 최대


FieldDataReader = Callable[[Path, SimulationCase], "list[ElementField] | None"]

# 삼선형 8절점 고체(LS-DYNA 절점 순서: 아랫면 N1–N4, 윗면 N5–N8) 자연 좌표
_HEX_NAT = np.array([[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
                     [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]], dtype=float)
_GAUSS = 1.0 / math.sqrt(3.0)


def hex8_volumes(xyz: np.ndarray) -> np.ndarray:
    """(n_el, 8, 3) 절점 좌표 → 체적. 2×2×2 Gauss 적분(삼선형 사상의 det J 는 각 방향 2차 이하라 정확,
    쐐기형 모서리 축퇴 포함). 좌표 축퇴 검사는 `solid_volumes`가 한다(사면체 N1 N2 N3 N4 N4 N4 N4 N4)."""
    xyz = np.asarray(xyz, dtype=float)
    vol = np.zeros(xyz.shape[0])
    for gx in (-_GAUSS, _GAUSS):
        for gy in (-_GAUSS, _GAUSS):
            for gz in (-_GAUSS, _GAUSS):
                xi, et, ze = _HEX_NAT[:, 0], _HEX_NAT[:, 1], _HEX_NAT[:, 2]
                dn = np.stack([xi * (1 + et * gy) * (1 + ze * gz), et * (1 + xi * gx) * (1 + ze * gz),
                               ze * (1 + xi * gx) * (1 + et * gy)], axis=0) / 8.0  # (3, 8)
                jac = np.einsum("an,enb->eab", dn, xyz)  # (n_el, 3, 3)
                vol += np.linalg.det(jac)
    return np.abs(vol)


def solid_volumes(coords: np.ndarray, conn: np.ndarray) -> np.ndarray:
    """d3plot 고체 요소(8칸 절점 인덱스) 체적. 사면체 축퇴(N4 = N5 = … = N8, module-boundaries.md §2 tet4 형식)는
    |det(p2−p1, p3−p1, p4−p1)|/6, 그 밖(육면체·쐐기)은 삼선형 Gauss 적분."""
    conn = np.asarray(conn, dtype=int)[:, :8]
    vol = hex8_volumes(coords[conn])
    tet = np.all(conn[:, 3:] == conn[:, [3]], axis=1)
    if tet.any():
        p = coords[conn[tet][:, :4]]
        vol[tet] = np.abs(np.linalg.det(np.stack([p[:, 1] - p[:, 0], p[:, 2] - p[:, 0], p[:, 3] - p[:, 0]], axis=1))) / 6.0
    return vol


def axisym_volumes(xy: np.ndarray) -> np.ndarray:
    """(n_el, 4, 2) 2D 사각(x = r, y = 축) → 회전체 체적 2π·r̄·A (Pappus, 직선 변 다각형이라 정확)."""
    xy = np.asarray(xy, dtype=float)
    x, y = xy[..., 0], xy[..., 1]
    x1, y1 = np.roll(x, -1, axis=1), np.roll(y, -1, axis=1)
    cross = x * y1 - x1 * y
    return np.abs(math.pi / 3.0 * np.sum((x + x1) * cross, axis=1))


def _eps_by_element(a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    a = np.asarray(a, dtype=float)
    a = a.reshape(a.shape[0], a.shape[1], -1).max(axis=2)  # 적분층·적분점 최대
    return a[-1], a.max(axis=0)


def read_d3plot_fields(rundir: Path, case: SimulationCase) -> list[ElementField] | None:
    """d3plot(lasso-python)의 고체·셸 요소 유효소성변형률과 초기 체적. d3plot·lasso 가 없으면 None."""
    if not (Path(rundir) / "d3plot").is_file():
        return None
    try:
        from lasso.dyna import ArrayType as A, D3plot

        d3 = D3plot(str(Path(rundir) / "d3plot"))
        arrays = d3.arrays
        coords = np.asarray(arrays[A.node_coordinates], dtype=float)
        part_ids = np.asarray(arrays[A.part_ids], dtype=int)
    except Exception:
        return None
    axisym = model_dimension(case) == "axisym"
    out: list[ElementField] = []
    for kind, conn_key, part_key, eps_key in (
            ("solid", A.element_solid_node_indexes, A.element_solid_part_indexes, A.element_solid_effective_plastic_strain),
            ("shell", A.element_shell_node_indexes, A.element_shell_part_indexes, A.element_shell_effective_plastic_strain)):
        if conn_key not in arrays or eps_key not in arrays or part_key not in arrays:
            continue
        try:
            conn = np.asarray(arrays[conn_key], dtype=int)
            pids = part_ids[np.asarray(arrays[part_key], dtype=int)]
            last, peak = _eps_by_element(arrays[eps_key])
        except Exception:
            continue
        if kind == "solid":
            vol = solid_volumes(coords, conn)
        elif axisym:
            vol = axisym_volumes(coords[conn[:, :4]][..., :2])
        else:
            vol = np.zeros(len(conn))
        out.append(ElementField(kind=kind, part_ids=pids, volumes=vol, eps_last=last, eps_max=peak))
    return out


def _slot_select(fields: list[ElementField], part_ids: tuple[int, ...]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    v, last, peak = [], [], []
    for f in fields:
        m = np.isin(f.part_ids, list(part_ids))
        if m.any():
            v.append(f.volumes[m])
            last.append(f.eps_last[m])
            peak.append(f.eps_max[m])
    if not v:
        return np.array([]), np.array([]), np.array([])
    return np.concatenate(v), np.concatenate(last), np.concatenate(peak)


def weighted_percentile(values: np.ndarray, weights: np.ndarray, p: float) -> float:
    """체적 가중 p-백분위(역 CDF, 보간 없음): 오름차순 누적 가중 비율이 처음 p/100 이상이 되는 값."""
    v = np.asarray(values, dtype=float).reshape(-1)
    w = np.asarray(weights, dtype=float).reshape(-1)
    if len(v) == 0:
        raise ValueError("no values")
    if not (0.0 <= p <= 100.0):
        raise ValueError(f"percentile must be in [0, 100], got {p}")
    if not np.all(np.isfinite(w)) or np.any(w < 0) or w.sum() <= 0:
        w = np.ones_like(v)
    order = np.argsort(v, kind="stable")
    cw = np.cumsum(w[order]) / w.sum()
    i = int(np.searchsorted(cw, p / 100.0 * (1.0 - 1e-12), side="left"))
    return float(v[order][min(i, len(v) - 1)])


def field_max_from(fields: list[ElementField] | None, case: SimulationCase) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for b in case.slots:
        _, _, peak = _slot_select(fields or [], b.part_ids)
        if len(peak):
            out[b.slot] = {"eff_plastic_strain": float(peak.max())}
    return out


def field_percentile_from(fields: list[ElementField] | None, case: SimulationCase, p: float) -> dict[str, dict[str, float]]:
    """(1.4) slot → {"p": p, "value": 마지막 시점 체적 가중 p-백분위 εp} (plugins.md §4.2 `Extracted.field_percentile`)."""
    out: dict[str, dict[str, float]] = {}
    for b in case.slots:
        vol, last, _ = _slot_select(fields or [], b.part_ids)
        if len(last):
            out[b.slot] = {"p": float(p), "value": weighted_percentile(last, vol, float(p))}
    return out


def d3plot_field_max(rundir: Path, case: SimulationCase) -> Mapping[str, Mapping[str, float]]:
    """d3plot 의 슬롯별 유효소성변형률 최대값(전 시점, 고체·셸). d3plot·lasso 가 없으면 빈 매핑."""
    return field_max_from(read_d3plot_fields(rundir, case), case)


def requested_percentile(case: SimulationCase) -> float | None:
    p = getattr(case.output, "field_percentile", None)
    return None if p is None else float(p)


def _scalar_response(r: Any, src: ResultSource, case: SimulationCase, settings: ExtractSettings,
                     curves: dict[str, CurveData], scalars: dict[str, float]) -> None:
    ref = r.extractor.get("value")
    if ref.name == "glstat_ratio":
        scalars[r.response_key] = glstat_ratio(src, ref.args)
        return
    t, v = _series_for(ref, src, case, settings)
    if ref.name == "nodout_radial_max":
        if getattr(r, "evaluate_at", None) == "final_x" and "x" in r.extractor:
            tx, xv = _series_for(r.extractor["x"], src, case, settings)
            x, y = pair_on_time(tx, xv, t, v)
            curves[r.response_key] = CurveData(x=x, y=y, x_quantity=r.axis or "displacement", y_quantity="diameter")
        elif len(v):
            scalars[r.response_key] = float(v[-1])  # 마지막 시점 값
        return
    if len(v):
        scalars[r.response_key] = float(np.max(v))


def extract_case(src: ResultSource | None, case: SimulationCase, rundir: Path, mode_used: str,
                 settings: ExtractSettings, field_reader: FieldReader | None = None,
                 field_data_reader: FieldDataReader = read_d3plot_fields) -> Extracted:
    """응답 곡선·스칼라·에너지·필드. `field_reader`(시험용, 1.3 형)가 주어지면 field_max 는 그것으로, 아니면
    `field_data_reader`(d3plot) 결과로 계산한다. field_percentile 은 `case.output.field_percentile`이 있을 때만."""
    curves: dict[str, CurveData] = {}
    scalars: dict[str, float] = {}
    for r in case.responses:
        xq = r.axis or "displacement"
        if r.kind == "curve":
            x = y = np.array([])
            if src is not None:
                try:
                    tx, xv = _series_for(r.extractor["x"], src, case, settings)
                    ty, yv = _series_for(r.extractor["y"], src, case, settings)
                    x, y = pair_on_time(tx, xv, ty, yv)
                except (KeyError, ValueError, IndexError):
                    x = y = np.array([])
            curves[r.response_key] = CurveData(x=x, y=y, x_quantity=xq, y_quantity=r.test_channel)
        else:
            if src is None or r.extractor.get("value") is None:
                continue
            try:
                _scalar_response(r, src, case, settings, curves, scalars)
            except (KeyError, ValueError, IndexError):
                pass
    energy: dict[str, float] = {}
    if mode_used == "explicit" and src is not None:
        try:
            energy["ke_ie_ratio_max"] = glstat_ratio(src, {"numerator": "kinetic", "denominator": "internal"})
        except (KeyError, ValueError, IndexError):
            pass
    p = requested_percentile(case)
    fields = None
    if field_reader is None or p is not None:
        fields = field_data_reader(rundir, case)
    field_max = dict(field_reader(rundir, case)) if field_reader is not None else field_max_from(fields, case)
    kw: dict[str, Any] = {}
    if p is not None:
        kw["field_percentile"] = field_percentile_from(fields, case, p)
    return ExtractedOut(curves=curves, scalars=scalars, field_max=field_max, energy=energy, **kw)
