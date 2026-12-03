"""B-2: api.md §7.4 의 400 검증 사유 코드마다 최소 1개 요청 (코드 일치).

* 표(`CASES`)는 코드 -> 요청을 만드는 함수다. 마지막 시험이 api.md §7.4 표에서 코드를 읽어 빠짐없이 덮는지 확인한다.
* 플러그인·엔진이 내는 코드(CURVE_*, IDENTIFIABILITY_*, STP_* 등)는 실제 플러그인(STP) 또는 엔진 preflight 대역으로 만든다.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from matobserver.core import errors as E
from matobserver.core.types import Issue

from be_support import (FIX, STP_RECIPE_REF, stp_recipe_zip, RECIPE_REF, RUN_ID_BAD, RUN_ID_MISSING, build_env, calibration_body, compression_inline_run,
                        compression_manifest, error_codes, inline_run, mn_body, patch_recipe_manifest, recipe_zip,
                        SLOT_ANY, cmp_post)

REPO = FIX.parents[2]


def slot(**over):
    s = {"slot": "body", "role": "identify", "material_model": "mat024", "reference": {"elastic": {"poisson_ratio": 0.33, "density": 2700.0}}}
    s.update(over)
    return s


def mats(*slots, mode="A"):
    return {"mode": mode, "slots": list(slots)}


def run_with(**over):
    r = inline_run()
    r.update(over)
    return r


def post(e, **over):
    return e.post_job(calibration_body(**over))


def upload_stp(e, name):
    data = (FIX / "stp" / name).read_bytes()
    r = e.client.post("/v1/files", files={"file": (name, data, "application/step")}, data={"purpose": "geometry_stp"}, headers=e.svc)
    assert r.status_code == 201, r.text
    return r.json()["file_id"]


# ---------------------------------------------------------------- 스키마
def c_schema_invalid(e):
    return e.post_job({"schema_version": "1.0", "tests": [], "materials": mats(slot())})


def c_schema_invalid_both(e):
    b = calibration_body()
    b["tests"] = [{"test_key": "t1", "test_type": "bending", "recipe": RECIPE_REF, "geometry": {"kind": "box"}, "inline_runs": [inline_run()]}]
    return e.post_job(b)


def c_schema_invalid_extra_field(e):
    return post(e, bogus=1)


def c_schema_version(e):
    return post(e, schema_version="2.0")


# ---------------------------------------------------------------- 레지스트리
def c_test_type_unknown(e):
    return post(e, test_type="tension")


def c_optimizer_unknown(e):
    return post(e, optimizer="nope")


def c_solver_unknown(e):
    return post(e, solver="nope")


def c_material_model_unknown(e):
    return post(e, materials=mats(slot(material_model="mat999")))


# ---------------------------------------------------------------- 시험 종류
def c_test_type_unmapped(e):
    return post(e, inline_runs=[run_with(test_type_key="tensile")])


def c_run_test_type_mismatch(e):
    return post(e, inline_runs=[run_with(test_type_key="compression")])


def c_test_variant_unsupported(e):
    r = inline_run()
    r["specimen_dimensions"]["load_span"] = 0.02
    return post(e, inline_runs=[r])


# ---------------------------------------------------------------- 레시피
def c_recipe_not_found(e):
    return post(e, recipe="no-such-recipe@1")


def c_recipe_not_active(e):
    assert e.add_recipe(recipe_zip(version=2)).status_code == 202  # 검증 전(verifying)
    return post(e, recipe="bending3p-param@2")


def c_recipe_retired(e):
    e.activate_recipe(recipe_zip(version=3))
    assert e.client.post("/v1/admin/recipes/bending3p-param/versions/3/retire", json={"reason": "r"}, headers=e.admin).status_code == 200
    return post(e, recipe="bending3p-param@3")


def c_recipe_test_type_mismatch(e):
    return post(e, test_type="compression", inline_runs=[run_with(test_type_key="compression")])


def c_recipe_param_unknown(e):
    return post(e, recipe_params={"zzz": 1.0})


def c_recipe_param_out_of_range(e):
    return post(e, recipe_params={"span": 5.0})


# ---------------------------------------------------------------- 슬롯
def c_slot_unknown(e):
    return post(e, materials=mats(slot(slot="other")))


def c_slot_unassigned(e):
    return post(e, materials=mats(slot(slot="other")))


def c_slot_no_identify(e):
    ref = {"elastic": {"youngs_modulus": 7e10, "poisson_ratio": 0.33, "density": 2700.0}}
    return post(e, materials=mats(slot(role="fixed", reference=ref)))


def c_mode_a_multi_slot(e):
    return post(e, materials=mats(slot(), slot(slot="other")))


def c_fixed_slot_reference_missing(e):
    s = slot(role="fixed")
    s.pop("reference")
    return post(e, materials=mats(s, slot(slot="x")))


def c_poisson_required(e):
    return post(e, materials=mats(slot(reference={"elastic": {"density": 2700.0}})))


# ---------------------------------------------------------------- 시험 데이터
def c_run_not_found(e):
    return e.post_job(mn_body(test_run_ids=[RUN_ID_MISSING]))


def c_run_unreadable(e):
    return e.post_job(mn_body(test_run_ids=[RUN_ID_BAD]))


def c_channel_missing(e):
    r = inline_run()
    del r["channels"]["force"]
    return post(e, inline_runs=[r])


def c_displacement_channel_unavailable(e):
    return post(e, displacement_channel="deflection")


def c_channel_unit_invalid(e):
    r = inline_run()
    r["channels"]["displacement"]["unit"] = "mm"
    return post(e, inline_runs=[r])


def c_inline_run_invalid(e):
    r = inline_run()
    r["channels"]["force"]["values"] = r["channels"]["force"]["values"][:-1]
    return post(e, inline_runs=[r])


def c_specimen_dimension_missing(e):
    r = inline_run()
    del r["specimen_dimensions"]["span"]
    return post(e, inline_runs=[r])


# ---------------------------------------------------------------- 곡선
def c_curve_too_few_points(e):
    r = inline_run()
    for ch in r["channels"].values():
        ch["values"] = ch["values"][:10]
    return post(e, inline_runs=[r])


def _preflight(code):
    def fn(spec, services):
        return [Issue(code, "엔진 사전 점검 대역", "error", field="tests[0].inline_runs[0]", context={"test_key": "t1"})]

    return fn


def c_curve_not_monotonic(e):
    e.ctx.hooks.preflight = _preflight("CURVE_NOT_MONOTONIC")
    return post(e)


def c_curve_no_contact(e):
    e.ctx.hooks.preflight = _preflight("CURVE_NO_CONTACT")
    return post(e)


def c_curve_no_elastic_region(e):
    e.ctx.hooks.preflight = _preflight("CURVE_NO_ELASTIC_REGION")
    return post(e)


def c_identifiability(e):
    e.ctx.hooks.preflight = _preflight("IDENTIFIABILITY_UNDERDETERMINED")
    return post(e)


# ---------------------------------------------------------------- 형상
def c_geometry_kind_not_allowed(e):
    return post(e, geometry={"kind": "cylinder", "diameter": 0.01, "height": 0.05})


def c_geometry_dimension_missing(e):
    r = inline_run()
    del r["specimen_dimensions"]["total_length"]
    return post(e, inline_runs=[r])


def c_geometry_dimension_invalid(e):
    return post(e, geometry={"kind": "box", "dimensions": {"width": -0.01}})


def c_file_not_found(e):
    return post(e, recipe=STP_RECIPE_REF, geometry={"kind": "stp", "file_id": "fil_00000000000000000000000000"})


def c_stp_unreadable(e):
    return post(e, recipe=STP_RECIPE_REF, geometry={"kind": "stp", "file_id": upload_stp(e, "corrupt.stp")})


def c_stp_body_slot_mismatch(e):
    fid = upload_stp(e, "two_body.stp")
    return post(e, recipe=STP_RECIPE_REF, geometry={"kind": "stp", "file_id": fid, "body_slots": [{"body": 7, "slot": "body"}]})


def c_stp_check_failed(e):
    return post(e, recipe=STP_RECIPE_REF, geometry={"kind": "stp", "file_id": upload_stp(e, "thin.stp")})


# ---------------------------------------------------------------- 파라미터·조합·예산
def c_param_unknown(e):
    return post(e, materials=mats(slot(params={"zzz": {"lower": 1.0, "upper": 2.0}})))


def c_param_range_invalid(e):
    return post(e, materials=mats(slot(params={"E": {"lower": 2e11, "upper": 1e9}})))


def c_material_solver_incompatible(e):
    return post(e, materials=mats(slot(material_model="lsdyna_only_mat")), solver="surrogate_beam")


def c_solver_analysis_unsupported(e):
    return post(e, solver="implicit_only")


def c_friction_identify(e):
    return post(e, friction={"mode": "identify", "lower": 0.0, "upper": 0.5})


def c_budget_exceeds_limit(e):
    return post(e, budget={"max_evaluations": 10**6})


def c_explicit_check_unavailable(e):
    return post(e, solver="implicit_only", explicit_check={"enabled": True})


def c_explicit_check_section_invalid(e):
    return post(e, explicit_check={"enabled": True, "section": {"elform": 99}})


CASES = {
    "SCHEMA_INVALID": c_schema_invalid,
    "SCHEMA_VERSION_UNSUPPORTED": c_schema_version,
    "TEST_TYPE_UNKNOWN": c_test_type_unknown,
    "OPTIMIZER_UNKNOWN": c_optimizer_unknown,
    "SOLVER_UNKNOWN": c_solver_unknown,
    "MATERIAL_MODEL_UNKNOWN": c_material_model_unknown,
    "TEST_TYPE_UNMAPPED": c_test_type_unmapped,
    "RUN_TEST_TYPE_MISMATCH": c_run_test_type_mismatch,
    "TEST_VARIANT_UNSUPPORTED": c_test_variant_unsupported,
    "RECIPE_NOT_FOUND": c_recipe_not_found,
    "RECIPE_NOT_ACTIVE": c_recipe_not_active,
    "RECIPE_RETIRED": c_recipe_retired,
    "RECIPE_TEST_TYPE_MISMATCH": c_recipe_test_type_mismatch,
    "RECIPE_PARAM_UNKNOWN": c_recipe_param_unknown,
    "RECIPE_PARAM_OUT_OF_RANGE": c_recipe_param_out_of_range,
    "SLOT_UNKNOWN": c_slot_unknown,
    "SLOT_UNASSIGNED": c_slot_unassigned,
    "SLOT_NO_IDENTIFY": c_slot_no_identify,
    "MODE_A_MULTI_SLOT": c_mode_a_multi_slot,
    "FIXED_SLOT_REFERENCE_MISSING": c_fixed_slot_reference_missing,
    "POISSON_RATIO_REQUIRED": c_poisson_required,
    "RUN_NOT_FOUND": c_run_not_found,
    "RUN_UNREADABLE": c_run_unreadable,
    "CHANNEL_MISSING": c_channel_missing,
    "DISPLACEMENT_CHANNEL_UNAVAILABLE": c_displacement_channel_unavailable,
    "CHANNEL_UNIT_INVALID": c_channel_unit_invalid,
    "INLINE_RUN_INVALID": c_inline_run_invalid,
    "SPECIMEN_DIMENSION_MISSING": c_specimen_dimension_missing,
    "CURVE_TOO_FEW_POINTS": c_curve_too_few_points,
    "CURVE_NOT_MONOTONIC": c_curve_not_monotonic,
    "CURVE_NO_CONTACT": c_curve_no_contact,
    "CURVE_NO_ELASTIC_REGION": c_curve_no_elastic_region,
    "GEOMETRY_KIND_NOT_ALLOWED": c_geometry_kind_not_allowed,
    "GEOMETRY_DIMENSION_MISSING": c_geometry_dimension_missing,
    "GEOMETRY_DIMENSION_INVALID": c_geometry_dimension_invalid,
    "FILE_NOT_FOUND": c_file_not_found,
    "STP_UNREADABLE": c_stp_unreadable,
    "STP_BODY_SLOT_MISMATCH": c_stp_body_slot_mismatch,
    "STP_CHECK_FAILED": c_stp_check_failed,
    "PARAM_UNKNOWN": c_param_unknown,
    "PARAM_RANGE_INVALID": c_param_range_invalid,
    "MATERIAL_SOLVER_INCOMPATIBLE": c_material_solver_incompatible,
    "SOLVER_ANALYSIS_UNSUPPORTED": c_solver_analysis_unsupported,
    "FRICTION_IDENTIFY_UNSUPPORTED": c_friction_identify,
    "BUDGET_EXCEEDS_LIMIT": c_budget_exceeds_limit,
    "EXPLICIT_CHECK_UNAVAILABLE": c_explicit_check_unavailable,
    "EXPLICIT_CHECK_SECTION_INVALID": c_explicit_check_section_invalid,
    "IDENTIFIABILITY_UNDERDETERMINED": c_identifiability,
}

#: 같은 코드를 다른 경로로 내는 추가 요청
EXTRA = [
    ("SCHEMA_INVALID", c_schema_invalid_both),
    ("SCHEMA_INVALID", c_schema_invalid_extra_field),
]


# ---------------------------------------------------------------- (1.4) 신규 코드 10종 + 더 이상 나오지 않는 코드 (B-23)
#: 1.4 에서 발생하지 않게 된 코드(계약 호환 목록에만 남김): 모드 B 소성 변수 식별 해제
NOT_PRODUCED_1_4 = frozenset({"MODE_B_PLASTIC_UNSUPPORTED"})
#: (1.7 P0) 계약 1.7 §7.4 신규 코드 중 요청 시험이 아직 없는 것 — P0는 상수만 추가했다(core/errors.py). E 묶음이 B-36
#: (`CURVE_TOO_MANY_POINTS`)·B-40(`SOURCE_*`) 시험을 CASES_1_7 에 넣으면서 모두 뺐다(넣고도 남겨 두면 아래 시험이 실패한다).
PENDING_1_7: frozenset[str] = frozenset()
#: (1.8 N-0) 계약 1.8 §7.4 신규 코드 4종 — N-0은 상수만 추가했다(core/errors.py `VALIDATION_CODES_1_8`). N-E 묶음이
#: B-41(`ELASTIC_METHOD_UNSUPPORTED`·`ELASTIC_WINDOW_INVALID`)·B-42(`ELASTIC_SOURCE_UNAVAILABLE`)·B-45(`FRICTION_VALUE_REQUIRED`)
#: 요청 시험(CASES_1_8)을 넣으면서 모두 뺐다(넣고도 남겨 두면 아래 시험이 실패한다).
PENDING_1_8: frozenset[str] = frozenset()

def c_scalar_input_invalid(e):
    return cmp_post(e, inline_runs=[compression_inline_run(scalars={"barrel_diameter": 0.011})])  # 초기 지름 0.012 이하


def c_scalar_response_unsupported(e):
    return cmp_post(e, geometry={"kind": "frustum", "height": 0.018, "top_diameter": 0.010, "bottom_diameter": 0.014},
                    inline_runs=[compression_inline_run(scalars={"barrel_diameter": 0.02})])


def c_extensometer_invalid(e):
    return cmp_post(e, displacement_channel="strain", extensometer={"gauge_length": 0.02})  # 높이 0.018 이상


def c_geometry_kind_ambiguous(e):
    r = compression_inline_run(specimen_meta={})
    r["specimen_dimensions"] = {"height": 0.018}
    return cmp_post(e, geometry={"kind": "auto"}, inline_runs=[r])


def c_friction_share_invalid(e):
    t = {"test_key": "k1", "test_type": "compression", "recipe": RECIPE_REF, "geometry": {"kind": "cylinder", "height": 0.018, "diameter": 0.012},
         "inline_runs": [compression_inline_run()], "friction": {"share_with": "k1"}}  # 자기 참조
    return e.post_job({"schema_version": "1.5", "tests": [t], "materials": mats(SLOT_ANY), "solver": "axisym_solver"})


def c_compliance_identify_unsupported(e):
    return cmp_post(e, compliance={"mode": "identify"})  # E 가 고정되지 않음


def c_solver_model_unsupported(e):
    return cmp_post(e, solver="surrogate_beam")  # 3D 만 지원하는 솔버에 축대칭 레시피


def c_material_family_unsupported(e):
    return cmp_post(e, materials=mats({**SLOT_ANY, "material_model": "family_mat"}))  # family=hyperelastic, 솔버는 j2_plasticity 만


def c_mode_b_plastic_slots_exceeded(e):
    return cmp_post(e, materials=mats(*[{**SLOT_ANY, "slot": f"s{i}", "material_model": "mat024"} for i in range(3)], mode="B"))


def c_geometry_symmetry_incompatible(e):
    dims = {"height": 0.006, "width": 0.01, "thickness": 0.01}
    patch_recipe_manifest(e, RECIPE_REF, lambda m: compression_manifest(m, axisym=False))
    return cmp_post(e, geometry={"kind": "layered_box", "dimensions": dims,
                                 "layers": [{"slot": "body", "thickness": 0.002}, {"slot": "body", "thickness": 0.004}]},
                    solver="surrogate_beam", inline_runs=[compression_inline_run(specimen_dimensions=dims)])


CASES_1_4 = {
    "SCALAR_INPUT_INVALID": c_scalar_input_invalid,
    "SCALAR_RESPONSE_UNSUPPORTED": c_scalar_response_unsupported,
    "EXTENSOMETER_INVALID": c_extensometer_invalid,
    "GEOMETRY_KIND_AMBIGUOUS": c_geometry_kind_ambiguous,
    "FRICTION_SHARE_INVALID": c_friction_share_invalid,
    "COMPLIANCE_IDENTIFY_UNSUPPORTED": c_compliance_identify_unsupported,
    "SOLVER_MODEL_UNSUPPORTED": c_solver_model_unsupported,
    "MATERIAL_FAMILY_UNSUPPORTED": c_material_family_unsupported,
    "MODE_B_PLASTIC_SLOTS_EXCEEDED": c_mode_b_plastic_slots_exceeded,
    "GEOMETRY_SYMMETRY_INCOMPATIBLE": c_geometry_symmetry_incompatible,
}


# ---------------------------------------------------------------- (1.7) B-36·B-40: inline 점 수 상한, MatNexus 원본 /source
import mn_source as ms  # noqa: E402


def _src_post(e, run: "ms.SourceRun", mode: str = "require"):
    e.mn.add(run)
    return e.post_job(mn_body(test_run_ids=[run.run_id], source_fetch=mode))


def c17_curve_too_many_points(e):
    e.ctx.validation.config = e.config.with_overrides({"api.inline_max_points": 79})  # 픽스처 run 은 채널당 80점
    return post(e)


def c17_source_not_available(e):
    e.mn.source_mode = "404"
    return _src_post(e, ms.build_run(ms.SRC_RUN_ID, ms.flexural_table(6000, 1)))


def c17_source_format_unsupported(e):
    return _src_post(e, ms.build_run(ms.SRC_RUN_ID, ms.flexural_table(6000, 1), data=ms.xlsx_bytes()))


def c17_source_format_mismatch(e):
    return _src_post(e, ms.build_run(ms.SRC_RUN_ID, ms.flexural_table(6000, 1), mn_row_count=6001))


def c17_source_too_large(e):
    return _src_post(e, ms.build_run(ms.SRC_RUN_ID, ms.flexural_table(6000, 1), source_bytes=10**9))


CASES_1_7 = {
    "CURVE_TOO_MANY_POINTS": c17_curve_too_many_points,
    "SOURCE_NOT_AVAILABLE": c17_source_not_available,
    "SOURCE_FORMAT_UNSUPPORTED": c17_source_format_unsupported,
    "SOURCE_FORMAT_MISMATCH": c17_source_format_mismatch,
    "SOURCE_TOO_LARGE": c17_source_too_large,
}


@pytest.fixture
def e17(tmp_path):
    e = build_env(tmp_path, mn=ms.FakeSourceMatNexus())
    e.activate_recipe()
    yield e
    e.client.close()
    from matobserver.recipes.repository import unlock_tree

    if (tmp_path / "data" / "recipes").exists():
        unlock_tree(tmp_path / "data" / "recipes")


@pytest.mark.parametrize("code", sorted(CASES_1_7))
def test_validation_code_1_7(code, e17):
    r = CASES_1_7[code](e17)
    assert r.status_code == 400, f"{code}: {r.status_code} {r.text}"
    assert r.json()["error"]["code"] == "VALIDATION_FAILED" and error_codes(r) == [code], r.text
    d = r.json()["error"]["details"][0]
    assert d["message"] and isinstance(d["context"], dict) and "run_id" not in d["context"] and "test_key" not in d["context"]


def test_1_7_codes_are_defined():
    from matobserver.core import errors as E

    assert set(CASES_1_7) <= E.VALIDATION_CODES
    assert not (set(CASES_1_7) & (set(CASES) | set(CASES_1_4)))


def test_1_4_codes_are_defined():
    from matobserver.core import errors as E

    assert set(CASES_1_4) | NOT_PRODUCED_1_4 <= E.VALIDATION_CODES
    assert not (set(CASES_1_4) & set(CASES))


def test_compression_is_a_registered_test_type(tmp_path):
    """(1.4) 압축은 TestSpec 레지스트리 항목이다: 더 이상 TEST_TYPE_UNKNOWN 으로 거절하지 않는다 (잘못된 레시피는 레시피 사유로)."""
    e = build_env(tmp_path, extra_plugins=True)
    try:
        e.activate_recipe()
        r = post(e, test_type="compression")
        assert r.status_code == 400 and "TEST_TYPE_UNKNOWN" not in error_codes(r) and "RECIPE_TEST_TYPE_MISMATCH" in error_codes(r), r.text
        assert "compression" in {x["name"] for x in e.get("/v1/registry").json()["plugins"]["test_spec"]}
    finally:
        e.client.close()


def test_compression_baseline_request_is_accepted(ecmp):
    r = cmp_post(ecmp)
    assert r.status_code == 201, r.text


@pytest.mark.parametrize("code", sorted(CASES_1_4))
def test_validation_code_1_4(code, ecmp):
    r = CASES_1_4[code](ecmp)
    assert r.status_code == 400, f"{code}: {r.status_code} {r.text}"
    assert r.json()["error"]["code"] == "VALIDATION_FAILED" and code in error_codes(r), f"{code} 기대, 실제 {error_codes(r)}: {r.text}"
    for d in r.json()["error"]["details"]:
        assert d["code"] and d["message"]


def test_mode_b_plastic_unsupported_is_no_longer_produced(e2):
    """api.md §4.3 (1.4): 모드 B 에서 소성 변수 식별을 더 이상 거절하지 않는다(코드는 호환 목록에만)."""
    r = post(e2, materials=mats(slot(), mode="B"))
    assert r.status_code == 201, r.text


@pytest.fixture
def e2(tmp_path):
    e = build_env(tmp_path, extra_plugins=True)
    e.activate_recipe()
    e.activate_recipe(stp_recipe_zip())
    yield e
    e.client.close()
    from matobserver.recipes.repository import unlock_tree

    if (tmp_path / "data" / "recipes").exists():
        unlock_tree(tmp_path / "data" / "recipes")


@pytest.mark.parametrize("code", sorted(CASES))
def test_validation_code(code, e2):
    r = CASES[code](e2)
    assert r.status_code == 400, f"{code}: {r.status_code} {r.text}"
    err = r.json()["error"]
    assert err["code"] == "VALIDATION_FAILED"
    codes = error_codes(r)
    assert code in codes, f"{code} 기대, 실제 {codes}: {r.text}"
    for d in err["details"]:
        assert d["code"] and d["message"]


@pytest.mark.parametrize("code,fn", EXTRA, ids=[f.__name__ for _, f in EXTRA])
def test_validation_code_extra(code, fn, e2):
    r = fn(e2)
    assert r.status_code == 400 and code in error_codes(r), r.text


def test_all_codes_from_api_md_are_covered():
    text = (REPO / "docs" / "contracts" / "api.md").read_text(encoding="utf-8")
    sec = text.split("### 7.4", 1)[1].split("\n## 8.", 1)[0]
    codes = set(re.findall(r"`([A-Z][A-Z0-9_]{3,})`", sec))
    codes -= {"VALIDATION_FAILED", "MAJOR", "MINOR"}
    codes -= {"SOURCE_FETCH_FALLBACK"}  # (1.7) 경고 코드(result.md §4.10) — §7.4 본문이 `auto` 대체 설명에서 인용할 뿐 400 코드가 아님
    assert PENDING_1_7 <= codes, "PENDING_1_7 은 api.md §7.4 코드여야 한다"
    assert PENDING_1_8 <= codes, "PENDING_1_8 은 api.md §7.4 코드여야 한다"
    covered = set(CASES) | set(CASES_1_4) | set(CASES_1_7) | set(CASES_1_8)
    assert not (PENDING_1_7 & covered), "시험이 생긴 1.7 코드는 PENDING_1_7 에서 뺀다"
    assert not (PENDING_1_8 & covered), "시험이 생긴 1.8 코드는 PENDING_1_8 에서 뺀다"
    missing = sorted(codes - covered - NOT_PRODUCED_1_4 - PENDING_1_7 - PENDING_1_8)
    assert not missing, f"api.md §7.4 의 코드 중 시험이 없는 것: {missing}"
    assert not (covered - codes), f"표에 없는 코드: {sorted(covered - codes)}"


def test_details_are_collected_together(e2):
    """오류는 한꺼번에 모아 details[] 로 돌려준다 (api.md §4.7)."""
    r = post(e2, optimizer="nope", solver="nope", budget={"max_evaluations": 10**6})
    assert r.status_code == 400
    assert {"OPTIMIZER_UNKNOWN", "SOLVER_UNKNOWN"} <= set(error_codes(r))


def test_step5_failure_skips_later_steps(e2):
    """⑤ 시험 데이터 단계에 오류가 있으면 ⑥ 이후(곡선 품질 등)는 건너뛴다."""
    r = e2.post_job(mn_body(test_run_ids=[RUN_ID_MISSING], budget={"max_evaluations": 10**6}))
    assert r.status_code == 400
    codes = error_codes(r)
    assert "RUN_NOT_FOUND" in codes and "BUDGET_EXCEEDS_LIMIT" not in codes


def test_details_sorted_by_step_and_carry_context(e2):
    r = e2.post_job(mn_body(test_run_ids=[RUN_ID_MISSING]))
    d = r.json()["error"]["details"][0]
    assert d["code"] == "RUN_NOT_FOUND" and d["test_key"] == "t1" and d["run_id"] == RUN_ID_MISSING and d["field"] == "test_run_ids[0]"


def test_preflight_not_called_when_earlier_steps_fail(e2):
    calls = []
    e2.ctx.hooks.preflight = lambda spec, svc: calls.append(1) or []
    assert post(e2, optimizer="nope").status_code == 400
    assert not calls
    assert post(e2).status_code == 201 and len(calls) == 1


def test_preflight_warning_goes_to_warnings(e2):
    e2.ctx.hooks.preflight = lambda spec, svc: [Issue("CURVE_SOFT_NOTE", "참고", "warning", context={"test_key": "t1"})]
    r = post(e2)
    assert r.status_code == 201
    assert any(w["code"] == "CURVE_SOFT_NOTE" and w["test_key"] == "t1" for w in r.json()["warnings"])


def test_no_job_is_created_on_400(e2):
    assert post(e2, optimizer="nope").status_code == 400
    assert e2.get("/v1/calibrations").json()["total"] == 0
    work = Path(e2.config.get("paths.work_dir"))
    assert not work.exists() or not any(work.iterdir())



# ---------------------------------------------------------------- (1.8) 신규 코드 4종 (B-41·B-42·B-45)
def _pf_method_unsupported(spec, services):
    """엔진 preflight 대역 — 명시 direct 적용 조건 판정은 엔진 소유(⑨, api.md §4.7). 모드 B 면 잡 사유."""
    if (spec.elastic or {}).get("method_requested") == "direct" and spec.materials.mode == "B":
        return [Issue(E.ELASTIC_METHOD_UNSUPPORTED, "모드 B 는 탄성 직접 산정 적용 밖입니다.", "error", "elastic.method",
                      {"reason": "mode_b", "test_key": None})]
    return []


def c18_elastic_method_unsupported(e):
    e.ctx.hooks.preflight = _pf_method_unsupported
    try:
        return post(e, materials=mats(slot(), mode="B"), elastic={"method": "direct"})
    finally:
        e.ctx.hooks.preflight = None


def c18_elastic_window_invalid(e):
    return post(e, elastic={"window": "user"})


def c18_elastic_source_unavailable(e):
    return e.post_job(mn_body(elastic={"source": "matnexus_adopted"}))  # 기록 run 은 채택 결과가 없다(② not_adopted)


def c18_friction_value_required(e):
    return cmp_post(e)  # 압축 inline run, μ·슬롯 material_class 없음 -> reason inline_runs


CASES_1_8 = {
    "ELASTIC_METHOD_UNSUPPORTED": c18_elastic_method_unsupported,
    "ELASTIC_WINDOW_INVALID": c18_elastic_window_invalid,
    "ELASTIC_SOURCE_UNAVAILABLE": c18_elastic_source_unavailable,
    "FRICTION_VALUE_REQUIRED": c18_friction_value_required,
}
#: 코드별 context 키 집합 (api.md §7.4)
CONTEXT_KEYS_1_8 = {
    "ELASTIC_METHOD_UNSUPPORTED": {"reason", "test_key"},
    "ELASTIC_WINDOW_INVALID": {"reason"},
    "ELASTIC_SOURCE_UNAVAILABLE": {"reason", "result_id", "method", "points", "strain_source"},
    "FRICTION_VALUE_REQUIRED": {"reason"},
}


@pytest.fixture
def e18(tmp_path):
    """1.8 기본 설정(압축 μ 입력 기본)의 압축(축대칭 대역) 환경."""
    e = build_env(tmp_path, extra_plugins=True)
    e.activate_recipe()
    patch_recipe_manifest(e, RECIPE_REF, compression_manifest)
    yield e
    e.client.close()
    from matobserver.recipes.repository import unlock_tree

    if (tmp_path / "data" / "recipes").exists():
        unlock_tree(tmp_path / "data" / "recipes")


@pytest.mark.parametrize("code", sorted(CASES_1_8))
def test_validation_code_1_8(code, e18, tmp_path):
    if code == "FRICTION_VALUE_REQUIRED":
        r = CASES_1_8[code](e18)
    else:  # 굽힘 요청: 압축으로 패치하지 않은 레시피 환경
        e = build_env(tmp_path / "bend")
        try:
            e.activate_recipe()
            r = CASES_1_8[code](e)
        finally:
            e.client.close()
            from matobserver.recipes.repository import unlock_tree

            unlock_tree(tmp_path / "bend" / "data" / "recipes")
    assert r.status_code == 400, f"{code}: {r.status_code} {r.text}"
    assert r.json()["error"]["code"] == "VALIDATION_FAILED" and error_codes(r) == [code], r.text
    d = r.json()["error"]["details"][0]
    assert d["message"] and set(d["context"]) == CONTEXT_KEYS_1_8[code]
    assert "run_id" not in d["context"]


def test_1_8_codes_are_defined():
    from matobserver.core import errors as E

    assert set(CASES_1_8) == E.VALIDATION_CODES_1_8
    assert not (set(CASES_1_8) & (set(CASES) | set(CASES_1_4) | set(CASES_1_7)))
