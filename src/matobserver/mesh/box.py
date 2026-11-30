"""`box`(육면체 시편)·`layered_box`(모드 B 층상) 정렬 격자 메셔.

배치(recipe.md §4.3): x = 길이(스팬), y = 폭, z = 하중축, 원점 = 스팬 중앙·폭 중앙·아랫면 z=0.
대칭: quarter = x≥0, y≥0 / half = y≥0 / none = 전체(x=0, y=0 위에 절점 줄을 둔다).

layered_box 의 `stack_axis`:
* `z`(기본): 층을 아래→위(z)로 쌓는다. z 범위 = Σ층 두께(=`thickness`), y 범위 = `width`.
* `y`(측면 하중): 같은 적층판을 옆으로 세운 배치. y 범위 = Σ층 두께(층 0이 y 최소 쪽), z 범위 = `width`.
  y=0 대칭면이 적층을 가르므로 half/quarter 는 거절(`MeshError`).

(1.4) 압축 배치(plugins.md §4.4.1, recipe.md §4.3 압축) — **치수 키로 배치를 고른다**:
{width, thickness, total_length} → 굽힘 배치(1.3 그대로, 바이트 동일), {width, thickness, height} → 압축 배치,
두 집합 혼입(`height`와 `total_length` 동시) → Issue `GEOMETRY_DIMENSION_INVALID`.
* 좌표: x = width, y = thickness, z = height(하중축, 상판은 −z 로 이동).
* eighth(x0·y0·z0): 원점 = 시편 중심, x ∈ [0, W/2], y ∈ [0, T/2], z ∈ [0, h₀/2] (z = 0 = 높이 중앙면, `sym_z0`).
  quarter: x·y ≥ 0, z ∈ [0, h₀]. half: y ≥ 0. none: 전체, z ∈ [0, h₀]. 대칭면이 없는 축은 0에 절점 줄(하중선 x=0).
* 요소 수: 각 축 전체 치수 환산 요소 수 ≥ `min_elems_through_thickness`(거울 축은 메시 구간 ×2로 센다),
  `elems_through_thickness` = 세 축 중 최소. 셀 크기 상한 = 종횡비 상한 × 최소 셀.
* layered_box 압축: `stack_axis` z = 높이 방향 적층(Σ층 = height), y = 두께 방향 적층(Σ층 = thickness, y = 0 중심).
  적층 축에 수직인 대칭면(z: eighth의 z0, y: half·quarter·eighth의 y0)은 **회문 적층**(층 i와 n−1−i의 PID·두께가
  같음)일 때만 허용, 아니면 `MeshError(GEOMETRY_SYMMETRY_INCOMPATIBLE)`. 회문이면 양(+) 쪽 절반만 메시하고
  거울 쪽 층은 요소 0개·체적 = 짝 층과 같은 값으로 `regions`에 보고한다.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, ClassVar, Literal, Mapping

import numpy as np

from ..core import errors as E
from ..core.types import GeometrySpec, Issue, JigSpec, MeshOptions, MeshResult
from . import common, structured
from .errors import MeshError

VERSION = "1.0.0"  # 굽힘 배치 출력 바이트 동일(M-15)을 위해 버전 문자열 유지
COMPRESSION_KEYS = ("width", "thickness", "height")


def _layer_plan(breaks: list[float], h: float, minimum_total: int) -> structured.AxisPlan:
    counts = [max(1, int(math.ceil((breaks[i + 1] - breaks[i]) / h - 1e-9))) for i in range(len(breaks) - 1)]
    while sum(counts) < minimum_total:  # 가장 굵은 셀을 가진 층부터 1개씩 추가(동률은 낮은 인덱스)
        sizes = [(breaks[i + 1] - breaks[i]) / counts[i] for i in range(len(counts))]
        counts[int(np.argmax(sizes))] += 1
    return structured.AxisPlan(tuple(breaks), tuple(counts))


def _span_plan(length: float, h: float, symmetric_half: bool, minimum: int = 1) -> structured.AxisPlan:
    """symmetric_half=True → [0, L/2] 한 구간, False → [-L/2, 0], [0, L/2] 두 구간(0에 절점)."""
    half = 0.5 * length
    n = structured.n_cells(half, h, minimum=minimum)
    if symmetric_half:
        return structured.AxisPlan((0.0, half), (n,))
    return structured.AxisPlan((-half, 0.0, half), (n, n))


class _BoxBase:
    name: ClassVar[str]
    version: ClassVar[str] = VERSION
    role: ClassVar[Literal["specimen", "jig"]] = "specimen"
    _layered: ClassVar[bool] = False

    def __init__(self, options: Mapping[str, Any] | None = None) -> None:
        self.options = common.merged_options(options, {"layer_sum_rel_tol": 1e-3})

    # ------------------------------------------------------------------ validate
    def validate(self, spec: GeometrySpec | JigSpec) -> list[Issue]:
        if not isinstance(spec, GeometrySpec):
            return [common.issue(E.GEOMETRY_KIND_NOT_ALLOWED, f"{self.name} needs a GeometrySpec", "geometry")]
        out: list[Issue] = []
        if spec.kind != self.name:
            out.append(common.issue(E.GEOMETRY_KIND_NOT_ALLOWED, f"kind {spec.kind!r} != {self.name!r}",
                                    "geometry.kind"))
        out += self._validate_shape(spec)
        out += common.check_reference_points(spec.reference_points)
        rpi = spec.region_part_ids or {}
        for k, v in rpi.items():
            if not common.check_pid_value(v):
                out.append(common.issue(E.GEOMETRY_DIMENSION_INVALID, f"part id for {k!r} must be a positive int",
                                        f"geometry.region_part_ids.{k}", value=v))
        regions = self._region_names(spec)
        for r in regions:
            if common.resolve_pid(rpi, r, len(regions) == 1) is None:
                out.append(common.issue(E.SLOT_UNASSIGNED, f"region {r!r} has no part id", "geometry.region_part_ids",
                                        region=r))
        return out

    def _region_names(self, spec: GeometrySpec) -> list[str]:
        return ["specimen"]

    @staticmethod
    def placement(spec: GeometrySpec) -> str:
        """"bending" | "compression" | "mixed" — 치수 키로 판정(plugins.md §4.4.1)."""
        d = spec.dimensions or {}
        if "height" in d and "total_length" in d:
            return "mixed"
        return "compression" if "height" in d else "bending"

    def _validate_placement(self, spec: GeometrySpec) -> list[Issue] | None:
        """압축·혼입이면 Issue 목록, 굽힘이면 None(1.3 경로)."""
        pl = self.placement(spec)
        if pl == "mixed":
            return [common.issue(E.GEOMETRY_DIMENSION_INVALID,
                                 "dimensions mix bending (total_length) and compression (height) keys",
                                 "geometry.dimensions", keys=sorted(spec.dimensions))]
        if pl == "compression":
            return self._validate_compression(spec)
        return None

    def _validate_compression(self, spec: GeometrySpec) -> list[Issue]:
        out = common.check_dimensions(spec, COMPRESSION_KEYS)
        if spec.layers:
            out.append(common.issue(E.GEOMETRY_DIMENSION_INVALID, "box takes no layers (use layered_box)",
                                    "geometry.layers"))
        return out

    def _validate_shape(self, spec: GeometrySpec) -> list[Issue]:
        comp = self._validate_placement(spec)
        if comp is not None:
            return comp
        out = common.check_dimensions(spec, ("width", "thickness", "total_length"))
        if spec.layers:
            out.append(common.issue(E.GEOMETRY_DIMENSION_INVALID, "box takes no layers (use layered_box)",
                                    "geometry.layers"))
        return out

    # ------------------------------------------------------------------ geometry
    def _extents(self, spec: GeometrySpec) -> tuple[float, float, float, list[float], str]:
        """(L, W_y, H_z, layer breaks along stack axis, stack axis)."""
        d = spec.dimensions
        return float(d["total_length"]), float(d["width"]), float(d["thickness"]), [0.0, float(d["thickness"])], "z"

    def _plans(self, spec: GeometrySpec, opts: MeshOptions, h: float, cap: float):
        L, W, H, breaks, axis = self._extents(spec)
        sym = opts.symmetry
        mins = int(opts.min_elems_through_thickness)
        if axis == "z":
            zp = _layer_plan(breaks, h, mins)
            hp = min(h, cap * zp.min_cell())
            xp = _span_plan(L, hp, sym == "quarter")
            yp = _span_plan(W, hp, sym in ("half", "quarter"))
        else:
            yb = [b - 0.5 * breaks[-1] for b in breaks]
            yp = _layer_plan(yb, h, 1)
            hz = min(h, cap * yp.min_cell())
            zp = structured.AxisPlan((0.0, H), (structured.n_cells(H, hz, minimum=mins),))
            hp = min(h, cap * min(yp.min_cell(), zp.min_cell()))
            xp = _span_plan(L, hp, sym == "quarter")
        return xp, yp, zp

    def mesh(self, spec: GeometrySpec | JigSpec, opts: MeshOptions | None, out_dir: Path) -> MeshResult:
        if not isinstance(spec, GeometrySpec):
            raise MeshError(f"{self.name} needs a GeometrySpec")
        common.check_options(opts, common.SOLID_TOPOLOGIES)
        assert opts is not None
        errs = [i for i in self.validate(spec) if i.severity == "error"]
        if errs:
            raise MeshError("; ".join(f"{i.code}: {i.message}" for i in errs), code=errs[0].code)
        if self.placement(spec) == "compression":
            return self._mesh_compression(spec, opts, Path(out_dir))
        if opts.symmetry == "eighth":
            raise MeshError("symmetry 'eighth' is for the compression placement (dimensions width, thickness, height)",
                            code=E.GEOMETRY_SYMMETRY_INCOMPATIBLE)
        L, W, H, breaks, axis = self._extents(spec)
        if axis == "y" and opts.symmetry != "none":
            raise MeshError("stack_axis='y' puts the layup across the y=0 symmetry plane; use symmetry 'none'",
                            code=E.GEOMETRY_DIMENSION_INVALID)

        h0 = float(opts.target_size_m) * float(opts.size_factor)
        epc = structured.elements_per_cell(opts.topology)
        cap_on = structured.aspect_cap(opts.topology, float(self.options["max_aspect_ratio"]))
        step = float(self.options["coarsen_step"])
        h, cap, relaxed = h0, cap_on, False
        prev, stable = None, 0
        for _ in range(int(self.options["coarsen_max_iter"])):
            xp, yp, zp = self._plans(spec, opts, h, cap)
            count = xp.n * yp.n * zp.n * epc
            if count <= opts.max_elements:
                break
            stable = stable + 1 if count == prev else 0
            prev = count
            if stable >= 3 and not relaxed:  # 면내 aspect 상한 때문에 더 줄지 않음 → 상한 해제
                cap, relaxed, stable = math.inf, True, 0
                continue
            h *= step
        else:
            raise MeshError(f"cannot reach max_elements={opts.max_elements} (minimum layout has {count} elements)")

        warnings: list[Issue] = []
        if h > h0 or relaxed:
            warnings.append(common.issue(
                E.MESH_COARSENED, f"element count limited to {opts.max_elements}: target size {h0:.4g} m → {h:.4g} m"
                + (" (in-plane aspect cap relaxed)" if relaxed else ""), severity="warning",
                requested_size_m=h0, used_size_m=h, element_count=count, max_elements=int(opts.max_elements),
                aspect_cap_relaxed=relaxed))

        xs, ys, zs = xp.points(), yp.points(), zp.points()
        nodes, elems, cells = structured.build(opts.topology, xs, ys, zs)
        if axis == "z":
            seg = zp.cell_segment()[cells[:, 2]]
        else:
            seg = yp.cell_segment()[cells[:, 1]]
        region_names = self._region_names(spec)
        raw = common.RawMesh(nodes=nodes, elems=elems, elem_region=seg if len(region_names) > 1 else np.zeros(
            len(elems), dtype=int), region_names=region_names, elems_through_thickness=zp.n)
        payload = common.spec_payload(spec, opts)
        payload["generator"] = {"name": self.name, "version": self.version,
                                "options": {k: self.options[k] for k in sorted(self.options)}}
        ref_vol = L * W * H if axis == "z" else L * breaks[-1] * H
        return common.finalize_specimen(
            raw=raw, spec=spec, opts=opts, out_dir=Path(out_dir), generator=self.name, version=self.version,
            payload_hash=common.input_hash(payload), reference_volume_m3=ref_vol, target_size_used_m=h,
            warnings=warnings, options=self.options)


    # ------------------------------------------------------------------ (1.4) 압축 배치
    def _compression_stack(self, spec: GeometrySpec) -> tuple[str | None, list[float], list[str]]:
        """(적층 축 | None, 층 두께, 층 이름). box 는 단일 영역."""
        return None, [], ["specimen"]

    def _palindrome_ok(self, spec: GeometrySpec, thick: list[float], names: list[str]) -> bool:
        rpi = spec.region_part_ids or {}
        n = len(thick)
        tol = float(self.options["layer_sum_rel_tol"]) * sum(thick)
        for i in range(n // 2):
            j = n - 1 - i
            if abs(thick[i] - thick[j]) > tol:
                return False
            if common.resolve_pid(rpi, names[i], False) != common.resolve_pid(rpi, names[j], False):
                return False
        return True

    def _mesh_compression(self, spec: GeometrySpec, opts: MeshOptions, out_dir: Path) -> MeshResult:
        sym = opts.symmetry
        planes = common.SYMMETRY_PLANES[sym]
        d = spec.dimensions
        W, T, H = float(d["width"]), float(d["thickness"]), float(d["height"])
        stack, thick, names = self._compression_stack(spec)
        if stack == "z":
            H = sum(thick)  # 메시 높이 = Σ층(허용오차 안에서 height 와 같음)
        elif stack == "y":
            T = sum(thick)
        mins = int(opts.min_elems_through_thickness)

        # 축별 구간(물리 좌표)과 구간 → 영역 인덱스
        def plain(length: float, mirrored: bool, base0: bool) -> tuple[list[float], list[int]]:
            if mirrored:
                return [0.0, 0.5 * length], [0]
            if base0:
                return [0.0, length], [0]
            return [-0.5 * length, 0.0, 0.5 * length], [0, 0]

        mirror_regions: dict[str, str] = {}

        def stacked(mirrored: bool, base0: bool) -> tuple[list[float], list[int]]:
            total = sum(thick)
            b = [0.0 if base0 else -0.5 * total]
            for t in thick:
                b.append(b[-1] + t)
            seg = list(range(len(thick)))
            if not mirrored:
                return b, seg
            if not self._palindrome_ok(spec, thick, names):
                raise MeshError(f"symmetry {sym!r} cuts the {stack}-stack; only palindromic layups (layer i ↔ n−1−i "
                                "same part id and thickness) may be mirrored", code=E.GEOMETRY_SYMMETRY_INCOMPATIBLE)
            c = 0.5 * total
            b = [x - c for x in b] if base0 else b
            kb, ks = [0.0], []
            for i in range(len(thick)):
                lo_, hi_ = b[i], b[i + 1]
                if hi_ <= 1e-15 * total:
                    continue
                kb.append(hi_ if i < len(thick) - 1 else 0.5 * total)
                ks.append(i)
                j = len(thick) - 1 - i
                if j != i:
                    mirror_regions[names[i]] = names[j]
            kb[-1] = 0.5 * total
            return kb, ks

        z_mir, y_mir, x_mir = "z0" in planes, "y0" in planes, "x0" in planes
        xb, xs_ = plain(W, x_mir, False)
        if stack == "y":
            yb, ys_ = stacked(y_mir, False)
        else:
            yb, ys_ = plain(T, y_mir, False)
        if stack == "z":
            zb, zs_ = stacked(z_mir, True)
        else:
            zb, zs_ = plain(H, z_mir, True)
        # 거울 축은 메시 요소 수 × 2 = 전체 환산
        mult = (2 if x_mir else 1, 2 if y_mir else 1, 2 if z_mir else 1)
        full = (W, T, H)
        segs = (xb, yb, zb)

        def counts_for(h: float, cap: float) -> list[list[int]]:
            out = []
            for ax in range(3):
                b = segs[ax]
                nseg = len(b) - 1
                need_total = math.ceil(mins / mult[ax])  # 메시 구간 전체 최소
                per = [max(1, math.ceil((b[i + 1] - b[i]) / h - 1e-9)) for i in range(nseg)]
                while sum(per) < need_total:
                    sizes = [(b[i + 1] - b[i]) / per[i] for i in range(nseg)]
                    per[int(np.argmax(sizes))] += 1
                out.append(per)
            for _ in range(3):  # 종횡비: 셀 ≤ cap × 최소 셀
                c_min = min((segs[ax][i + 1] - segs[ax][i]) / out[ax][i] for ax in range(3) for i in range(len(out[ax])))
                hp = min(h, cap * c_min)
                changed = False
                for ax in range(3):
                    for i in range(len(out[ax])):
                        n_ = max(out[ax][i], math.ceil((segs[ax][i + 1] - segs[ax][i]) / hp - 1e-9))
                        if n_ != out[ax][i]:
                            out[ax][i], changed = n_, True
                if not changed:
                    break
            return out

        h0 = float(opts.target_size_m) * float(opts.size_factor)
        epc = structured.elements_per_cell(opts.topology)
        cap_on = structured.aspect_cap(opts.topology, float(self.options["max_aspect_ratio"]))
        step = float(self.options["coarsen_step"])
        h, cap, relaxed = h0, cap_on, False
        prev, stable = None, 0
        for _ in range(int(self.options["coarsen_max_iter"])):
            cnt = counts_for(h, cap)
            count = sum(cnt[0]) * sum(cnt[1]) * sum(cnt[2]) * epc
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
                + (" (in-plane aspect cap relaxed)" if relaxed else ""), severity="warning",
                requested_size_m=h0, used_size_m=h, element_count=count, max_elements=int(opts.max_elements),
                aspect_cap_relaxed=relaxed))
        plans = [structured.AxisPlan(tuple(segs[ax]), tuple(cnt[ax])) for ax in range(3)]
        pts = [pl.points() for pl in plans]
        for ax in range(3):  # 대칭면·원점 좌표 정확히 0
            pts[ax][np.abs(pts[ax]) <= 1e-15 * full[ax]] = 0.0
        nodes, elems, cells = structured.build(opts.topology, pts[0], pts[1], pts[2])
        region_names = names
        if stack is not None:
            ax = 1 if stack == "y" else 2
            seg_layer = np.asarray(ys_ if stack == "y" else zs_)
            elem_region = seg_layer[plans[ax].cell_segment()[cells[:, ax]]]
        else:
            elem_region = np.zeros(len(elems), dtype=int)
        through = min(plans[ax].n * mult[ax] for ax in range(3))
        raw = common.RawMesh(nodes=nodes, elems=elems, elem_region=elem_region, region_names=region_names,
                             elems_through_thickness=int(through))
        if mirror_regions:  # 거울 쪽 층은 메시에 없음 → 그 영역 인덱스는 비어 있다: 제거하고 finalize 가 보고
            present = sorted(set(int(v) for v in np.unique(elem_region)))
            remap = {old: new for new, old in enumerate(present)}
            raw = common.RawMesh(nodes=nodes, elems=elems, elem_region=np.vectorize(remap.__getitem__)(elem_region),
                                 region_names=[names[i] for i in present], elems_through_thickness=int(through))
        payload = common.spec_payload(spec, opts)
        payload["generator"] = {"name": self.name, "version": self.version, "placement": "compression",
                                "options": {k: self.options[k] for k in sorted(self.options)}}
        return common.finalize_specimen(
            raw=raw, spec=spec, opts=opts, out_dir=out_dir, generator=self.name, version=self.version,
            payload_hash=common.input_hash(payload), reference_volume_m3=W * T * H, target_size_used_m=h,
            warnings=warnings, options=self.options, mirror_regions=mirror_regions or None,
            region_order=names if stack is not None else None)


class BoxMesher(_BoxBase):
    """육면체 시편 (hex8 정렬 격자, tet4/tet10 은 Kuhn 6분할). region = "specimen"."""

    name: ClassVar[str] = "box"


class LayeredBoxMesher(_BoxBase):
    """층상 육면체(모드 B). region = spec.layers 의 이름("layer:{i}"), 계면 절점 공유(연속 메시)."""

    name: ClassVar[str] = "layered_box"
    _layered: ClassVar[bool] = True

    def _region_names(self, spec: GeometrySpec) -> list[str]:
        return [str(n) for n, _t in spec.layers] or ["specimen"]

    def _compression_stack(self, spec: GeometrySpec) -> tuple[str | None, list[float], list[str]]:
        return spec.stack_axis, [float(t) for _n, t in spec.layers], [str(n) for n, _t in spec.layers]

    def _validate_compression(self, spec: GeometrySpec) -> list[Issue]:
        out = common.check_dimensions(spec, COMPRESSION_KEYS)
        out += self._validate_layers(spec, "height" if spec.stack_axis == "z" else "thickness")
        return out

    def _validate_shape(self, spec: GeometrySpec) -> list[Issue]:
        comp = self._validate_placement(spec)
        if comp is not None:
            return comp
        out = common.check_dimensions(spec, ("width", "total_length"))
        return out + self._validate_layers(spec, "thickness")

    def _validate_layers(self, spec: GeometrySpec, sum_key: str) -> list[Issue]:
        out: list[Issue] = []
        if spec.stack_axis not in ("z", "y"):
            out.append(common.issue(E.GEOMETRY_DIMENSION_INVALID, "stack_axis must be 'z' or 'y'",
                                    "geometry.stack_axis", value=spec.stack_axis))
        if not spec.layers:
            out.append(common.issue(E.GEOMETRY_DIMENSION_MISSING, "layered_box needs ≥1 layer", "geometry.layers"))
            return out
        names = [n for n, _ in spec.layers]
        if len(set(names)) != len(names):
            out.append(common.issue(E.GEOMETRY_DIMENSION_INVALID, "layer names must be unique", "geometry.layers"))
        total = 0.0
        for i, (n, t) in enumerate(spec.layers):
            if not isinstance(n, str) or not n:
                out.append(common.issue(E.GEOMETRY_DIMENSION_INVALID, "layer name must be a string",
                                        f"geometry.layers[{i}]"))
            if not common.is_pos_finite(t):
                out.append(common.issue(E.GEOMETRY_DIMENSION_INVALID, "layer thickness must be positive [m]",
                                        f"geometry.layers[{i}].thickness", value=t))
            else:
                total += float(t)
        th = (spec.dimensions or {}).get(sum_key)
        if th is not None and common.is_pos_finite(th) and total > 0:
            if abs(total - float(th)) > float(self.options["layer_sum_rel_tol"]) * float(th):
                out.append(common.issue(E.GEOMETRY_DIMENSION_INVALID,
                                        f"sum of layer thicknesses {total:.6g} m != {sum_key} {float(th):.6g} m",
                                        "geometry.layers", total=total, thickness=float(th)))
        return out

    def _extents(self, spec: GeometrySpec):
        d = spec.dimensions
        breaks = [0.0]
        for _n, t in spec.layers:
            breaks.append(breaks[-1] + float(t))
        L, W = float(d["total_length"]), float(d["width"])
        if spec.stack_axis == "y":
            return L, breaks[-1], W, breaks, "y"
        return L, W, breaks[-1], breaks, "z"
