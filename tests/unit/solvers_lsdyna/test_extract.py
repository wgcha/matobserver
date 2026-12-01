"""S-5 binout 추출: 기준 binout 픽스처(합성, 실제 LS-DYNA 디렉터리 모양)에서 RCFORC·NODOUT 곡선,
부호·대칭 배율·SI·공통 시간축 보간 — 기준 CSV와 ≤1e-9. 추출기 단위 규칙은 DictSource로."""

from __future__ import annotations

import dataclasses
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

from matobserver.core.types import ExtractorRef, ResponseDef, ResponseWindow
from matobserver.solvers.lsdyna.binout import DictSource, open_binout
from matobserver.solvers.lsdyna.extract import (
    ExtractSettings,
    extract_case,
    glstat_ratio,
    pair_on_time,
    rcforc_resultant,
)

_FIX = Path(__file__).resolve().parents[2] / "fixtures" / "solver"
REF = _FIX / "reference_binout"


def _support():
    if "solver_support" not in sys.modules:
        spec = importlib.util.spec_from_file_location("solver_support", _FIX / "solver_support.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["solver_support"] = mod
        spec.loader.exec_module(mod)
    return sys.modules["solver_support"]


ss = _support()
W = ResponseWindow(None, None, "auto", None)


def _ref(name, **args):
    return ExtractorRef(name=name, args=args)


def _case(tmp_path, responses):
    c = ss.make_case("bending3p-param", tmp_path)
    return dataclasses.replace(c, responses=tuple(responses))


def test_s5_reference_binout_against_csv(tmp_path):
    ref = np.loadtxt(REF / "reference_curve.csv", delimiter=",", comments="#")
    resp = [
        ResponseDef("force_disp", "curve", "force", "displacement",
                    {"y": _ref("rcforc_resultant", contact_id=7, side="master", component="z", sign=-1, scale="symmetry"),
                     "x": _ref("nodout_disp", node={"ref": "indenter_ref"}, component="z", sign=-1)}, 1.0, W),
        ResponseDef("force_defl", "curve", "force", "deflection",
                    {"y": _ref("rcforc_resultant", contact_id=7, side="master", component="z", sign=-1, scale="symmetry"),
                     "x": _ref("nodout_rel_disp", node={"ref": "midspan_bottom"}, ref_nodes=[{"ref": "support_top"}],
                               component="z", sign=-1)}, 1.0, W),
        ResponseDef("ke", "scalar", "ke", None, {"value": _ref("glstat_ratio", numerator="kinetic", denominator="internal")}, 1.0, W),
    ]
    case = _case(tmp_path, resp)
    src = open_binout(REF)
    assert src is not None
    ex = extract_case(src, case, REF, "explicit", ExtractSettings(), field_reader=lambda d, c: {})
    c = ex.curves["force_disp"]
    assert c.x_quantity == "displacement" and c.y_quantity == "force"
    np.testing.assert_allclose(c.x, ref[:, 1], rtol=0, atol=1e-9 * np.max(ref[:, 1]))
    np.testing.assert_allclose(c.y, ref[:, 2], rtol=1e-9, atol=1e-9)
    assert np.all(np.diff(c.x) > 0) and np.all(c.y[1:] > 0)  # 하중 구간 x 단조, 힘 양수(압입 방향)
    d = ex.curves["force_defl"]
    np.testing.assert_allclose(d.x, ref[:, 3], rtol=0, atol=1e-9 * np.max(ref[:, 3]))
    t = ref[:, 0]
    expected_ratio = np.max(0.002 * t ** 2 / (1.0 + t ** 2))
    assert ex.scalars["ke"] == pytest.approx(expected_ratio, rel=1e-12)
    assert ex.energy["ke_ie_ratio_max"] == pytest.approx(expected_ratio, rel=1e-12)


def test_rcforc_side_scale_component_rules(tmp_path):
    case = ss.make_case("bending3p-param", tmp_path)
    t = np.array([0.0, 1.0, 2.0])
    z = np.array([[0, 0], [10, -10], [20, -20]], dtype=float)
    src = DictSource({"rcforc": {"ids": [1, 1], "side": [0, 1], "time": t, "x_force": 0 * z, "y_force": 0 * z + 3.0,
                                 "z_force": z}})
    s = ExtractSettings()
    _, f = rcforc_resultant(src, {"contact_id": 1, "side": "master", "component": "z", "sign": -1, "scale": "symmetry"}, case, s)
    np.testing.assert_allclose(f, [0, 40, 80])
    _, f = rcforc_resultant(src, {"contact_id": 1, "side": "slave", "component": "z", "scale": 2.0}, case, s)
    np.testing.assert_allclose(f, [0, 20, 40])
    _, f = rcforc_resultant(src, {"contact_id": 1, "side": "slave", "component": "magnitude"}, case, s)
    np.testing.assert_allclose(f, np.hypot([0, 10, 20], 3.0))
    swapped = ExtractSettings(rcforc_side_codes={"slave": 1, "master": 0})
    _, f = rcforc_resultant(src, {"contact_id": 1, "side": "master", "component": "z"}, case, swapped)
    np.testing.assert_allclose(f, [0, 10, 20])
    no_side = DictSource({"rcforc": {"ids": [1, 1], "time": t, "z_force": z}})
    _, f = rcforc_resultant(no_side, {"contact_id": 1, "side": "master", "component": "z"}, case, s)
    np.testing.assert_allclose(f, [0, -10, -20])
    with pytest.raises(KeyError):
        rcforc_resultant(src, {"contact_id": 9, "component": "z"}, case, s)


def test_missing_blocks_give_empty_curves(tmp_path):
    case = ss.make_case("bending3p-param", tmp_path)
    ex = extract_case(DictSource({}), case, tmp_path, "implicit", ExtractSettings(), field_reader=lambda d, c: {})
    assert len(ex.curves["force_disp"].x) == 0 and ex.energy == {}
    ex = extract_case(None, case, tmp_path, "implicit", ExtractSettings(), field_reader=lambda d, c: {})
    assert len(ex.curves["force_disp"].y) == 0


def test_pair_on_time_overlap_only():
    x, y = pair_on_time(np.array([0.0, 1.0]), np.array([0.0, 2.0]), np.array([-1.0, 0.5, 1.0, 2.0]), np.array([9, 1, 2, 9.0]))
    np.testing.assert_allclose(x, [1.0, 2.0])
    np.testing.assert_allclose(y, [1.0, 2.0])


def test_glstat_ratio_ignores_zero_internal_energy():
    src = DictSource({"glstat": {"time": [0, 1, 2], "kinetic_energy": [1.0, 0.1, 0.2], "internal_energy": [0.0, 1.0, 4.0]}})
    assert glstat_ratio(src) == pytest.approx(0.1)


def test_field_max_reader_is_used(tmp_path):
    case = ss.make_case("bending3p-param", tmp_path)
    ex = extract_case(DictSource({}), case, tmp_path, "implicit", ExtractSettings(),
                      field_reader=lambda d, c: {"body": {"eff_plastic_strain": 0.031}})
    assert ex.field_max == {"body": {"eff_plastic_strain": 0.031}}


# ---------------------------------------------------------------- (1.4) S-21 / 계약 S18·S15: 대칭 배율 출처 = 메시
def _sym_src():
    t = np.array([0.0, 1.0, 2.0])
    z = np.array([[0, 0], [10, -10], [20, -20]], dtype=float)
    return DictSource({"rcforc": {"ids": [1, 1], "side": [0, 1], "time": t, "z_force": z},
                       "nodout": {"ids": [5, 6], "time": t,
                                  "z_displacement": np.array([[0, 0], [-1, -0.1], [-2, -0.2]], dtype=float)}})


def test_s21_stp_mesh_none_overrides_manifest_quarter(tmp_path):
    """1.3 굽힘 quarter 레시피(force_scale 4) + stp 메시(symmetry none) → 배율 1."""
    from matobserver.solvers.lsdyna.extract import nodout_disp, symmetry_scale

    case = ss.make_case("bending3p-param", tmp_path)
    assert case.manifest["symmetry"]["type"] == "quarter" and "stp" in case.manifest["specimen"]["geometry_kinds"]
    stp = dataclasses.replace(case, specimen_mesh=dataclasses.replace(case.specimen_mesh, symmetry="none"))
    args = {"contact_id": 1, "side": "master", "component": "z", "sign": -1, "scale": "symmetry"}
    _, f_q = rcforc_resultant(_sym_src(), args, case, ExtractSettings())
    _, f_n = rcforc_resultant(_sym_src(), args, stp, ExtractSettings())
    np.testing.assert_allclose(f_q, [0, 40, 80], rtol=0, atol=1e-9)
    np.testing.assert_allclose(f_n, [0, 10, 20], rtol=0, atol=1e-9)
    assert symmetry_scale(stp, "force_scale") == 1.0 and symmetry_scale(case, "force_scale") == 4.0
    # 변위 배율 disp_scale(기본 1; 메시 none 이면 매니페스트 2 여도 1)
    man2 = {**case.manifest, "symmetry": {**case.manifest["symmetry"], "disp_scale": 2.0}}
    d_args = {"node": {"id": 5}, "component": "z", "sign": -1, "scale": "symmetry"}
    _, u_q = nodout_disp(_sym_src(), d_args, dataclasses.replace(case, manifest=man2))
    _, u_n = nodout_disp(_sym_src(), d_args, dataclasses.replace(stp, manifest=man2))
    _, u_1 = nodout_disp(_sym_src(), d_args, case)
    np.testing.assert_allclose(u_q, [0, 2e-3, 4e-3], rtol=0, atol=1e-12)
    np.testing.assert_allclose(u_n, [0, 1e-3, 2e-3], rtol=0, atol=1e-12)
    np.testing.assert_allclose(u_1, u_n, rtol=0, atol=1e-12)


# ======================================================================================
# (1.4) S-13: 계약 S15(축대칭 force_scale·eighth disp_scale), S16(nodout_radial_max), S18(field_percentile)
# ======================================================================================
import json  # noqa: E402

from matobserver.core.types import SlotBinding  # noqa: E402
from matobserver.solvers.lsdyna import extract as X  # noqa: E402

REFC = _FIX / "reference_compression"
REFD = _FIX / "reference_d3plot"


def _ref_compression_case(tmp_path, **resp):
    """reference_compression 메시(R 5, h 10 mm, outer 세트 4900001) + 상판 참조 노드 5000001."""
    case = ss.make_case("compression-axisym", tmp_path)
    mesh = dataclasses.replace(case.specimen_mesh, mesh_path=REFC / "specimen_axisym.k")
    jig = dataclasses.replace(case.jig_mesh, reference_nodes={"platen_top_ref": 5000001, "platen_bottom_ref": 5000099})
    responses = ss.responses_from_manifest(case.manifest)
    return dataclasses.replace(case, specimen_mesh=mesh, jig_mesh=jig, responses=responses)


def test_s16_reference_binout_radial_max_and_axisym_force_scale(tmp_path):
    """계약 S15·S16(lsdyna 기준 binout): force_disp(축대칭 force_scale 2π), barrel_diameter(evaluate_at final_x →
    curves, x 단조·y > 0, 직경 = 2·max r), 기준 CSV 와 ≤1e-9."""
    case = _ref_compression_case(tmp_path)
    ex = extract_case(open_binout(REFC), case, REFC, "implicit", ExtractSettings(), field_reader=lambda d, c: {})
    ref = np.loadtxt(REFC / "expected.csv", delimiter=",", comments="#")
    t, x_ref, f_ref, d_ref = ref.T
    c = ex.curves["force_disp"]
    # rcforc 시간축(41점)에 x 보간: 기대값은 61점 → 같은 시간 위에서 비교
    t41 = np.linspace(0.0, 4.0, 41)
    np.testing.assert_allclose(c.x, 0.5 * t41 * 1e-3, rtol=0, atol=1e-12)
    np.testing.assert_allclose(c.y, 2 * np.pi * (100.0 * t41 + 20.0 * t41 ** 2), rtol=1e-12, atol=1e-9)
    b = ex.curves["barrel_diameter"]
    assert b.y_quantity == "diameter" and "barrel_diameter" not in ex.scalars
    assert np.all(np.diff(b.x) > 0) and np.all(b.y > 0)
    np.testing.assert_allclose(b.x, x_ref, rtol=0, atol=1e-12)
    np.testing.assert_allclose(b.y, d_ref, rtol=0, atol=1e-9)
    assert b.y[0] == pytest.approx(0.010, abs=1e-12)  # 초기 직경 = 2R
    # evaluate_at 없음 → 마지막 시점 스칼라
    r = case.responses[1]
    plain = dataclasses.replace(r, evaluate_at=None)
    ex2 = extract_case(open_binout(REFC), dataclasses.replace(case, responses=(plain,)), REFC, "implicit",
                       ExtractSettings(), field_reader=lambda d, c: {})
    assert ex2.scalars["barrel_diameter"] == pytest.approx(d_ref[-1], abs=1e-12) and "barrel_diameter" not in ex2.curves
    # force_scale 1(오선언)이면 정확히 1/2π
    man1 = {**case.manifest, "symmetry": {**case.manifest["symmetry"], "force_scale": 1.0}}
    ex3 = extract_case(open_binout(REFC), dataclasses.replace(case, manifest=man1), REFC, "implicit", ExtractSettings(),
                       field_reader=lambda d, c: {})
    np.testing.assert_allclose(ex3.curves["force_disp"].y * 2 * np.pi, c.y, rtol=1e-12)


def test_s16_radial_max_prefers_nodout_coordinates_and_3d_axis(tmp_path):
    """현재 좌표 변수가 있으면 그것(메시 초기 좌표 무시), 3D(axis z) r = √(x²+y²)."""
    case = _ref_compression_case(tmp_path)
    outer = X.resolve_node_set({"ref": "outer_surface"}, case)
    t = np.array([0.0, 1.0])
    xc = np.array([[5.0] * len(outer), [5.0, 5.5, 6.25, 5.5, 5.0]])
    src = DictSource({"nodout": {"ids": outer, "time": t, "x_coordinate": xc, "y_coordinate": np.zeros_like(xc),
                                 "z_coordinate": np.zeros_like(xc), "x_displacement": np.full_like(xc, 99.0)}})
    _, d = X.nodout_radial_max(src, {"node_set": {"ref": "outer_surface"}, "axis": "y"}, case)
    np.testing.assert_allclose(d, [0.010, 0.0125], rtol=0, atol=1e-15)
    src3 = DictSource({"nodout": {"ids": outer, "time": t, "x_coordinate": 3.0 * np.ones_like(xc),
                                  "y_coordinate": 4.0 * np.ones_like(xc), "z_coordinate": np.zeros_like(xc)}})
    _, d3 = X.nodout_radial_max(src3, {"node_set": {"ref": "outer_surface"}, "axis": "z"}, case)
    np.testing.assert_allclose(d3, [0.010, 0.010], rtol=0, atol=1e-15)
    with pytest.raises(KeyError):
        X.nodout_radial_max(DictSource({"nodout": {"ids": [1], "time": t}}), {"node_set": {"ref": "outer_surface"}}, case)


def test_s15_eighth_disp_scale_and_force_scale(tmp_path):
    """계약 S15: eighth — nodout_disp `scale: symmetry` = disp_scale 2, rcforc = force_scale 4 (배율만 다른 매니페스트 비교)."""
    case = ss.make_case("compression-eighth", tmp_path)
    src = _sym_src()
    f_args = {"contact_id": 1, "side": "master", "component": "z", "sign": -1, "scale": "symmetry"}
    d_args = {"node": {"id": 5}, "component": "z", "sign": -1, "scale": "symmetry"}
    _, f8 = rcforc_resultant(src, f_args, case, ExtractSettings())
    _, u8 = X.nodout_disp(src, d_args, case)
    man1 = {**case.manifest, "symmetry": {**case.manifest["symmetry"], "force_scale": 1.0, "disp_scale": 1.0}}
    _, f1 = rcforc_resultant(src, f_args, dataclasses.replace(case, manifest=man1), ExtractSettings())
    _, u1 = X.nodout_disp(src, d_args, dataclasses.replace(case, manifest=man1))
    np.testing.assert_allclose(f8, 4.0 * f1, rtol=0, atol=1e-9)
    np.testing.assert_allclose(u8, 2.0 * u1, rtol=0, atol=1e-15)
    _, r8 = X.nodout_rel_disp(src, {**d_args, "ref_nodes": [{"id": 6}]}, case)
    _, r1 = X.nodout_rel_disp(src, {**d_args, "ref_nodes": [{"id": 6}]}, dataclasses.replace(case, manifest=man1))
    np.testing.assert_allclose(r8, 2.0 * r1, rtol=0, atol=1e-15)


def _two_slot_case(tmp_path, recipe, p=90.0):
    case = ss.make_case(recipe, tmp_path, field_percentile=p)
    sec = dict(case.slots[0].section)
    slots = (SlotBinding("body", (1,), 101, 101, sec, 1101), SlotBinding("skin", (2,), 102, 102, sec, 1102))
    return dataclasses.replace(case, slots=slots)


@pytest.mark.parametrize("kind,recipe", [("axisym", "compression-axisym"), ("solid3d", "compression-eighth")])
def test_s18_field_percentile_reference_d3plot(tmp_path, kind, recipe):
    """계약 S18: 기준 d3plot 픽스처(축대칭 셸 배열·3D 고체) — 요소 체적(축대칭 2π·r̄·A), field_max(전 시점),
    field_percentile(마지막 시점 체적 가중 p90)이 기대값과 ≤1e-9(d3plot 단정밀도 값 기준)."""
    exp = json.loads((REFD / "expected.json").read_text())[kind]
    case = _two_slot_case(tmp_path, recipe)
    fields = X.read_d3plot_fields(REFD / kind, case)
    vols = np.concatenate([f.volumes for f in fields])
    np.testing.assert_allclose(vols, exp["volumes_mm3"], rtol=1e-6)  # 좌표 단정밀도
    ex = extract_case(None, case, REFD / kind, "implicit", ExtractSettings())
    f32 = lambda v: float(np.float32(v))  # noqa: E731
    for slot in ("body", "skin"):
        assert abs(ex.field_max[slot]["eff_plastic_strain"] - f32(exp["field_max"][slot])) <= 1e-9
        fp = ex.field_percentile[slot]
        assert fp["p"] == 90.0 and abs(fp["value"] - f32(exp["field_percentile"][slot])) <= 1e-9
    assert ex.field_percentile["body"]["value"] < ex.field_max["body"]["eff_plastic_strain"]
    # 요청 없음(None) → 빈 매핑, field_max 는 그대로
    none = extract_case(None, dataclasses.replace(case, output=ss.OutputRequest14(1, 1, 1, ())), REFD / kind, "implicit",
                        ExtractSettings())
    assert none.field_percentile == {} and none.field_max == ex.field_max


def test_weighted_percentile_definition_and_volumes():
    v = np.array([0.3, 0.1, 0.2, 0.4])
    w = np.array([1.0, 1.0, 1.0, 1.0])
    assert X.weighted_percentile(v, w, 50) == 0.2 and X.weighted_percentile(v, w, 50.0001) == 0.3
    assert X.weighted_percentile(v, w, 100) == 0.4 and X.weighted_percentile(v, w, 0) == 0.1
    assert X.weighted_percentile(v, [10, 0, 0, 0], 90) == 0.3  # 무게 쏠림
    assert X.weighted_percentile(np.full(5, 0.07), np.arange(1, 6), 90) == 0.07  # 균일 변형 = field_max
    with pytest.raises(ValueError):
        X.weighted_percentile([], [], 90)
    # 고체 체적: 단위 정육면체, 전단 평행육면체, 사면체 축퇴(N4..N8)
    cube = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], float)
    shear = cube @ np.array([[2.0, 0, 0], [0.5, 1.5, 0], [0.3, 0.2, 1.2]])
    coords = np.vstack([cube, shear, [[0, 0, 0], [3, 0, 0], [0, 2, 0], [0, 0, 4]]])
    conn = np.array([list(range(8)), list(range(8, 16)), [16, 17, 18, 19, 19, 19, 19, 19]])
    np.testing.assert_allclose(X.solid_volumes(coords, conn), [1.0, 3.6, 4.0], rtol=1e-12)
    # 축대칭: 직사각 고리 π(r2²−r1²)h, 경사 옆면 = 원뿔대 차
    quad = np.array([[[1.0, 0.0], [3.0, 0.0], [3.0, 2.0], [1.0, 2.0]], [[3.0, 2.0], [6.0, 2.0], [4.5, 5.0], [3.0, 5.0]]])
    fr = lambda a, b, h: np.pi * h / 3 * (a * a + a * b + b * b)  # noqa: E731
    np.testing.assert_allclose(X.axisym_volumes(quad), [np.pi * 8 * 2, fr(6, 4.5, 3) - fr(3, 3, 3)], rtol=1e-12)
