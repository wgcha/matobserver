"""(1.4) 2D 축대칭 시편 메셔 `cylinder`·`frustum` — topology `quad4_axisym`, symmetry `axisym` (plugins.md §4.4.1).

배치(recipe.md §4.3 압축·축대칭, module-boundaries.md §2.1):
* x = 반경 r ≥ 0, y = 축(하중축, 상판은 −y 로 이동), z = 0 정확히. 원점 = 바닥면 중심, y ∈ [0, h₀].
* frustum: 큰 지름(밑면 `bottom_diameter`)이 y = 0, 작은 지름(윗면 `top_diameter`)이 y = h₀.

메시: 구조(매핑) 사각 격자 nr × ny. 층 j(y_j = h₀·j/ny)의 반경 R_j = R_b + (R_t − R_b)·j/ny 를 nr 등분한다
(층마다 같은 분할 수, 옆면 노드가 경사선 위에 정확히). 요소 절점 (i,j)→(i+1,j)→(i+1,j+1)→(i,j+1) = 반시계.
* 반경·높이 방향 요소 수 ≥ `min_elems_through_thickness`, 목표 크기 `target_size_m·size_factor`,
  종횡비(최장 변/최단 변) 상한 `max_aspect_ratio`, `max_elements` 초과 시 조대화 + `MESH_COARSENED`.
* 체적 = 회전체 전체 2π∫r dA (직선 변 사각형 → 삼각형 2개의 면적 × 중심 반경, Pappus 정확식).
* 노드 세트: `axis`(x = 0 노드 전부, id = `node_set_ids["axis"]`), 참조점(4,900,001부터).
* 참조점 locate(축대칭 해석): "min"/"max"는 구조 격자 경계(x min = 축, x max = 옆면(경사면 포함), y min = 바닥,
  y max = 윗면), 수치는 좌표. node = 경계 조건을 만족하는 노드 중 수치 좌표에 가장 가까운 노드(동률은 작은 인덱스),
  node_set = 경계 조건과 수치 좌표(±1e-12 m)를 모두 만족하는 노드 전부(예: `outer_surface` {x: "max"} = 옆면 노드 전부).
  z 키는 무시(z = 0 평면).
* `elems_through_thickness` = 반경 방향 요소 수 nr(모든 단면 같음).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, ClassVar, Literal, Mapping

import numpy as np

from ..core import errors as E
from ..core import units
from ..core.types import GeometrySpec, Issue, JigSpec, MeshOptions, MeshQuality, MeshResult
from . import common, kfile
from .errors import MeshError

VERSION = "1.0.0"
TOPOLOGY = common.AXISYM_TOPOLOGY
SYMMETRY = "axisym"
LOCATE_TOL_M = 1e-12


# ----------------------------------------------------------------------------------------------
# 2D 사각형 기하
# ----------------------------------------------------------------------------------------------
def quad_area_and_moment(X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(E, 4, 2) → 면적, ∫r dA (삼각형 (0,1,2)+(0,2,3), 직선 변 다각형에 정확)."""
    def tri(a, b, c):
        ar = 0.5 * ((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]))
        return ar, ar * (a[:, 0] + b[:, 0] + c[:, 0]) / 3.0
    a1, m1 = tri(X[:, 0], X[:, 1], X[:, 2])
    a2, m2 = tri(X[:, 0], X[:, 2], X[:, 3])
    return a1 + a2, m1 + m2


def quad_quality(X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """scaled Jacobian(꼭짓점 cross / 두 변 길이 곱의 최소, 직사각형 1) · aspect(최장 변 / 최단 변)."""
    nxt = np.roll(X, -1, axis=1) - X
    prv = np.roll(X, 1, axis=1) - X
    cr = nxt[..., 0] * prv[..., 1] - nxt[..., 1] * prv[..., 0]
    ln, lp = np.linalg.norm(nxt, axis=-1), np.linalg.norm(prv, axis=-1)
    with np.errstate(divide="ignore", invalid="ignore"):
        sj = np.nan_to_num(cr / (ln * lp), nan=-1.0).min(axis=1)
        ar = ln.max(axis=1) / ln.min(axis=1)
    return sj, ar


# ----------------------------------------------------------------------------------------------
class _AxisymBase:
    name: ClassVar[str]
    version: ClassVar[str] = VERSION
    role: ClassVar[Literal["specimen", "jig"]] = "specimen"
    _dim_keys: ClassVar[tuple[str, ...]]

    def __init__(self, options: Mapping[str, Any] | None = None) -> None:
        self.options = common.merged_options(options)

    # ------------------------------------------------------------------ 치수
    def _radii(self, spec: GeometrySpec) -> tuple[float, float, float]:
        """(R_bottom, R_top, H)."""
        raise NotImplementedError

    def _reference_volume(self, rb: float, rt: float, h: float) -> float:
        return math.pi * h * (rb * rb + rb * rt + rt * rt) / 3.0

    # ------------------------------------------------------------------ validate
    def validate(self, spec: GeometrySpec | JigSpec) -> list[Issue]:
        if not isinstance(spec, GeometrySpec):
            return [common.issue(E.GEOMETRY_KIND_NOT_ALLOWED, f"{self.name} needs a GeometrySpec", "geometry")]
        out: list[Issue] = []
        if spec.kind != self.name:
            out.append(common.issue(E.GEOMETRY_KIND_NOT_ALLOWED, f"kind {spec.kind!r} != {self.name!r}",
                                    "geometry.kind"))
        out += common.check_dimensions(spec, self._dim_keys)
        extra = sorted(set(spec.dimensions or {}) - set(self._dim_keys))
        if extra:
            out.append(common.issue(E.GEOMETRY_DIMENSION_INVALID, f"{self.name} takes only {list(self._dim_keys)}, "
                                    f"got also {extra}", "geometry.dimensions", keys=extra))
        if spec.layers:
            out.append(common.issue(E.GEOMETRY_DIMENSION_INVALID, f"{self.name} takes no layers", "geometry.layers"))
        if not out:
            out += self._validate_shape(spec)
        out += common.check_reference_points(spec.reference_points)
        for i, rp in enumerate(spec.reference_points):
            loc = rp.locate if isinstance(rp.locate, Mapping) else {}
            if not any(k in loc for k in ("x", "y")):
                out.append(common.issue(E.GEOMETRY_DIMENSION_INVALID, "axisymmetric locate needs x and/or y",
                                        f"geometry.reference_points[{i}].locate"))
        rpi = spec.region_part_ids or {}
        for k, v in rpi.items():
            if not common.check_pid_value(v):
                out.append(common.issue(E.GEOMETRY_DIMENSION_INVALID, f"part id for {k!r} must be a positive int",
                                        f"geometry.region_part_ids.{k}", value=v))
        if common.resolve_pid(rpi, "specimen", True) is None:
            out.append(common.issue(E.SLOT_UNASSIGNED, "region 'specimen' has no part id", "geometry.region_part_ids",
                                    region="specimen"))
        return out

    def _validate_shape(self, spec: GeometrySpec) -> list[Issue]:
        return []

    # ------------------------------------------------------------------ mesh
    def _check_options(self, opts: MeshOptions | None) -> MeshOptions:
        if opts is None:
            raise MeshError(f"MeshOptions required for {self.name}")
        if opts.topology != TOPOLOGY:
            raise MeshError(f"{self.name} supports topology {TOPOLOGY!r} only, got {opts.topology!r}")
        if opts.symmetry != SYMMETRY:
            raise MeshError(f"{self.name} needs symmetry {SYMMETRY!r}, got {opts.symmetry!r}",
                            code=E.GEOMETRY_SYMMETRY_INCOMPATIBLE)
        if not common.is_pos_finite(opts.target_size_m) or not common.is_pos_finite(opts.size_factor):
            raise MeshError("target_size_m and size_factor must be positive")
        if int(opts.max_elements) < 1 or int(opts.min_elems_through_thickness) < 1:
            raise MeshError("max_elements and min_elems_through_thickness must be ≥ 1")
        for nm, (lo, hi) in (("node", opts.node_id_range), ("element", opts.element_id_range)):
            if not (0 < lo <= hi <= 99_999_999):
                raise MeshError(f"invalid {nm} id range {lo}..{hi}")
        return opts

    @staticmethod
    def max_aspect(rb: float, rt: float, H: float, nr: int, ny: int) -> tuple[float, bool]:
        """격자 (nr, ny)의 요소 최대 종횡비(정확식)와 「최단 변이 반경 방향」 여부(→ ny 를 늘려야 함)."""
        R = rb + (rt - rb) * np.arange(ny + 1) / ny
        dy = H / ny
        dR = np.abs(np.diff(R))
        r_lo = np.minimum(R[:-1], R[1:]) / nr
        r_hi = np.maximum(R[:-1], R[1:]) / nr
        side_hi = np.hypot(dy, dR)  # 옆면 쪽 경사 변(가장 김), 축 쪽 변 = dy(가장 짧음)
        lo = np.minimum(r_lo, dy)
        a = np.maximum(r_hi, side_hi) / lo
        j = int(np.argmax(a))
        return float(a[j]), bool(r_lo[j] < dy)

    def _counts(self, rb: float, rt: float, H: float, h: float, mins: int, cap: float) -> tuple[int, int]:
        r_max = max(rb, rt)
        nr = max(mins, math.ceil(r_max / h - 1e-9))
        ny = max(mins, math.ceil(H / h - 1e-9))
        for _ in range(10_000):  # 종횡비 상한: 짧은 변 방향이 아닌 쪽을 한 칸씩 세분
            a, radial_short = self.max_aspect(rb, rt, H, nr, ny)
            if a <= cap:
                break
            if radial_short:
                ny += 1
            else:
                nr += 1
        return nr, ny

    def mesh(self, spec: GeometrySpec | JigSpec, opts: MeshOptions | None, out_dir: Path) -> MeshResult:
        if not isinstance(spec, GeometrySpec):
            raise MeshError(f"{self.name} needs a GeometrySpec")
        opts = self._check_options(opts)
        errs = [i for i in self.validate(spec) if i.severity == "error"]
        if errs:
            raise MeshError("; ".join(f"{i.code}: {i.message}" for i in errs), code=errs[0].code)
        rb, rt, H = self._radii(spec)
        mins = int(opts.min_elems_through_thickness)
        h0 = float(opts.target_size_m) * float(opts.size_factor)
        cap_on = 0.999 * float(self.options["max_aspect_ratio"])
        step = float(self.options["coarsen_step"])
        h, cap, relaxed = h0, cap_on, False
        prev, stable = None, 0
        for _ in range(int(self.options["coarsen_max_iter"])):
            nr, ny = self._counts(rb, rt, H, h, mins, cap)
            count = nr * ny
            if count <= opts.max_elements:
                break
            stable = stable + 1 if count == prev else 0
            prev = count
            if stable >= 3 and not relaxed:
                cap, relaxed, stable = math.inf, True, 0
                continue
            h *= step
        else:
            raise MeshError(f"cannot reach max_elements={opts.max_elements} (minimum layout has {count} elements)")
        warnings: list[Issue] = []
        if h > h0 or relaxed:
            warnings.append(common.issue(
                E.MESH_COARSENED, f"element count limited to {opts.max_elements}: target size {h0:.4g} m → {h:.4g} m"
                + (" (aspect cap relaxed)" if relaxed else ""), severity="warning",
                requested_size_m=h0, used_size_m=h, element_count=count, max_elements=int(opts.max_elements),
                aspect_cap_relaxed=relaxed))

        # 노드: (i, j) → k = i + (nr+1)·j
        J, I = np.meshgrid(np.arange(ny + 1), np.arange(nr + 1), indexing="ij")
        I, J = I.ravel(), J.ravel()
        ys = H * np.arange(ny + 1) / ny
        ys[0], ys[-1] = 0.0, H
        Rj = rb + (rt - rb) * np.arange(ny + 1) / ny
        Rj[0], Rj[-1] = rb, rt
        x = Rj[J] * I / nr
        x[I == nr] = Rj[J[I == nr]]
        x[I == 0] = 0.0
        nodes = np.stack([x, ys[J], np.zeros_like(x)], axis=1)

        def k(i, j):
            return i + (nr + 1) * j

        JJ, II = (a.ravel() for a in np.meshgrid(np.arange(ny), np.arange(nr), indexing="ij"))
        quads = np.stack([k(II, JJ), k(II + 1, JJ), k(II + 1, JJ + 1), k(II, JJ + 1)], axis=1)

        payload = common.spec_payload(spec, opts)
        payload["generator"] = {"name": self.name, "version": self.version,
                                "options": {kk: self.options[kk] for kk in sorted(self.options)}}
        return self._finalize(spec=spec, opts=opts, out_dir=Path(out_dir), nodes=nodes, quads=quads, I=I, J=J,
                              nr=nr, ny=ny, ref_vol=self._reference_volume(rb, rt, H), h_used=h,
                              warnings=warnings, payload_hash=common.input_hash(payload))

    # ------------------------------------------------------------------ 참조점
    @staticmethod
    def _boundary_mask(locate: Mapping[str, Any], I: np.ndarray, J: np.ndarray, nr: int, ny: int) -> np.ndarray:
        m = np.ones(len(I), dtype=bool)
        for key, idx, n in (("x", I, nr), ("y", J, ny)):
            v = locate.get(key)
            if v == "min":
                m &= idx == 0
            elif v == "max":
                m &= idx == n
        return m

    def _locate(self, rp: Any, nodes: np.ndarray, I, J, nr: int, ny: int) -> np.ndarray:
        loc = dict(rp.locate)
        cand = self._boundary_mask(loc, I, J, nr, ny)
        num = [(ax, float(loc[key])) for ax, key in ((0, "x"), (1, "y"))
               if key in loc and loc[key] not in ("min", "max")]
        if common.ref_kind(rp) == "node_set":
            for ax, v in num:
                cand &= np.abs(nodes[:, ax] - v) <= LOCATE_TOL_M
            return np.nonzero(cand)[0]
        idx = np.nonzero(cand)[0]
        if not num:
            return idx[:1]
        d = np.sqrt(sum((nodes[idx, ax] - v) ** 2 for ax, v in num))
        return idx[[int(np.argmin(d))]]

    # ------------------------------------------------------------------ 조립
    def _finalize(self, *, spec: GeometrySpec, opts: MeshOptions, out_dir: Path, nodes: np.ndarray,
                  quads: np.ndarray, I, J, nr: int, ny: int, ref_vol: float, h_used: float,
                  warnings: list[Issue], payload_hash: str) -> MeshResult:
        n_nodes, n_elems = len(nodes), len(quads)
        nlo, nhi = opts.node_id_range
        elo, ehi = opts.element_id_range
        if nlo + n_nodes - 1 > nhi:
            raise MeshError(f"{n_nodes} nodes exceed node id range {nlo}..{nhi}")
        if elo + n_elems - 1 > ehi:
            raise MeshError(f"{n_elems} elements exceed element id range {elo}..{ehi}")
        coords_mm = kfile.quantize_mm(nodes)
        nodes_m = coords_mm / units.factor("length")
        X = nodes_m[quads][..., :2]
        area, moment = quad_area_and_moment(X)
        sj, ar = quad_quality(X)
        if (sj <= 0).any() or (area <= 0).any():
            raise MeshError("mesh has inverted or degenerate elements (non-positive signed area)")
        q = MeshQuality(min_scaled_jacobian=float(sj.min()), max_aspect_ratio=float(ar.max()),
                        elems_through_thickness=int(nr))
        if q.min_scaled_jacobian < float(self.options["min_scaled_jacobian"]) or \
                q.max_aspect_ratio > float(self.options["max_aspect_ratio"]):
            warnings.append(common.issue(
                "MESH_QUALITY_LOW", f"mesh quality below limits: min scaled Jacobian {q.min_scaled_jacobian:.3g} "
                f"(≥{self.options['min_scaled_jacobian']}), max aspect {q.max_aspect_ratio:.3g} "
                f"(≤{self.options['max_aspect_ratio']})", severity="warning",
                min_scaled_jacobian=q.min_scaled_jacobian, max_aspect_ratio=q.max_aspect_ratio))
        vol = 2.0 * math.pi * moment
        pid = int(common.resolve_pid(spec.region_part_ids or {}, "specimen", True))  # validate 가 보장
        regions = {"specimen": {"part_id": pid, "element_count": int(n_elems), "volume_m3": float(vol.sum())}}

        node_ids = np.arange(nlo, nlo + n_nodes)
        elem_ids = np.arange(elo, elo + n_elems)
        sets: list[kfile.NodeSet] = []
        node_sets: dict[str, int] = {}
        on_axis = np.nonzero(nodes_m[:, 0] == 0.0)[0]
        sid = int((opts.node_set_ids or {}).get("axis", common.FALLBACK_SYM_SET_IDS["axis"]))
        sets.append(kfile.NodeSet(sid, "axis", tuple(int(node_ids[i]) for i in on_axis)))
        node_sets["axis"] = sid
        reference_nodes: dict[str, int] = {}
        for kk, rp in enumerate(spec.reference_points):
            rsid = common.REF_SET_ID_START + kk
            members = self._locate(rp, nodes_m, I, J, nr, ny)
            if common.ref_kind(rp) != "node_set":
                if not len(members):
                    raise MeshError(f"reference point {rp.name!r}: no node matches {dict(rp.locate)}")
                reference_nodes[rp.name] = int(node_ids[members[0]])
            sets.append(kfile.NodeSet(rsid, rp.name, tuple(int(node_ids[i]) for i in members)))
            node_sets[rp.name] = rsid

        part_set = (int(opts.part_set_id), [pid]) if opts.part_set_id else None
        header = kfile.header_lines(self.name, self.version, TOPOLOGY, h_used, payload_hash)
        text = kfile.axisym_specimen_text(header=header, node_ids=node_ids, coords_mm=coords_mm, elem_ids=elem_ids,
                                          elem_pids=np.full(n_elems, pid), elem_idx=quads, node_sets=sets,
                                          part_set=part_set)
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / common.SPECIMEN_FILE
        path.write_bytes(text.encode("ascii"))
        lo, hi = nodes_m.min(axis=0), nodes_m.max(axis=0)
        top_on_axis = nodes_m[(I == 0) & (J == ny), 1]
        result = common.make_mesh_result(
            mesh_path=path, node_count=n_nodes, element_count=n_elems, regions=regions,
            volume_m3=float(vol.sum()), reference_volume_m3=float(ref_vol),
            bbox_m=(tuple(float(v) for v in lo), tuple(float(v) for v in hi)),
            reference_nodes=reference_nodes, node_sets=node_sets,
            top_z_at_load_m=float(top_on_axis[0]), bottom_z_m=float(lo[1]), symmetry=SYMMETRY, quality=q,
            target_size_used_m=float(h_used), warnings=tuple(warnings),
            model_dimension="axisym", load_axis="y",
        )
        doc = common.mesh_result_json(result)
        doc.update({"model_dimension": "axisym", "load_axis": "y", "radial_elements": int(nr),
                    "axial_elements": int(ny)})
        common.write_result_json(out_dir, "specimen", doc)
        return result


class CylinderMesher(_AxisymBase):
    """원기둥(`height`, `diameter`) 축대칭 2D 메시."""

    name: ClassVar[str] = "cylinder"
    _dim_keys: ClassVar[tuple[str, ...]] = ("height", "diameter")

    def _radii(self, spec: GeometrySpec) -> tuple[float, float, float]:
        d = spec.dimensions
        r = 0.5 * float(d["diameter"])
        return r, r, float(d["height"])


class FrustumMesher(_AxisymBase):
    """원뿔대(`height`, `top_diameter` < `bottom_diameter`) 축대칭 2D 메시. 밑면(큰 지름)이 y = 0."""

    name: ClassVar[str] = "frustum"
    _dim_keys: ClassVar[tuple[str, ...]] = ("height", "top_diameter", "bottom_diameter")

    def _validate_shape(self, spec: GeometrySpec) -> list[Issue]:
        d = spec.dimensions
        if float(d["top_diameter"]) >= float(d["bottom_diameter"]):
            return [common.issue(E.GEOMETRY_DIMENSION_INVALID,
                                 "frustum needs top_diameter < bottom_diameter (equal → use cylinder)",
                                 "geometry.dimensions.top_diameter", top_diameter=float(d["top_diameter"]),
                                 bottom_diameter=float(d["bottom_diameter"]))]
        return []

    def _radii(self, spec: GeometrySpec) -> tuple[float, float, float]:
        d = spec.dimensions
        return 0.5 * float(d["bottom_diameter"]), 0.5 * float(d["top_diameter"]), float(d["height"])
