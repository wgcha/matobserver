"""(1.4) 압축 요청 검증: B-22·B-23·B-24·B-26·B-31 (Backend 소유 부분).

TestSpec `compression`·축대칭 메셔·축대칭 솔버는 대역 플러그인(be_support)이다 — 실제 구현은 다른 소유자가 만든다.
레시피는 굽힘 픽스처 매니페스트를 압축 모양으로 바꿔 끼운다(patch_recipe_manifest; 정적 검사는 test_static_check 소관).
"""

from __future__ import annotations

import copy

import pytest

from matobserver.validation.errors import ValidationFailed
from matobserver.validation.pipeline import validate_request

from be_support import (COMP_RUN_ID, COMP_RUN_ID_2, FRICTION_17, RECIPE_REF, build_env, calibration_body, compression_inline_run,
                        compression_manifest, patch_recipe_manifest, recipe_zip)

BEND_REF = "bending3p-alt@1"

SLOT = {"slot": "body", "role": "identify", "material_model": "mat001_any",
        "reference": {"elastic": {"poisson_ratio": 0.3, "density": 7800.0}}}


def cbody(**over):
    """검증을 통과하는 압축 cylinder 단일 시험 약식 요청 (축대칭 레시피·축대칭 솔버 대역)."""
    b = calibration_body(test_type="compression", geometry={"kind": "cylinder", "height": 0.018, "diameter": 0.012},
                         inline_runs=[compression_inline_run()], solver="axisym_solver",
                         materials={"mode": "A", "slots": [SLOT]})
    b.update(over)
    return b


def mbody(**over):
    """MatNexus run 으로 가져오는 압축 요청 (치수는 MatNexus 에서)."""
    b = cbody(geometry={"kind": "auto"}, test_run_ids=[COMP_RUN_ID])
    b.pop("inline_runs")
    b.update(over)
    return b


def mk_tests(*tests, **over):
    b = {"schema_version": "1.5", "tests": list(tests), "materials": {"mode": "A", "slots": [SLOT]}, "solver": "axisym_solver",
         "budget": {"max_evaluations": 20}}
    b.update(over)
    return b


def ctest(key, **over):
    t = {"test_key": key, "test_type": "compression", "recipe": RECIPE_REF, "geometry": {"kind": "cylinder", "height": 0.018, "diameter": 0.012},
         "inline_runs": [compression_inline_run(f"run_{key}")]}
    t.update(over)
    return t


@pytest.fixture
def cenv(tmp_path):
    # (1.8) 이 파일은 1.4 압축 규칙(μ 생략 = 식별)을 검증한다 — 1.7 재현 키 10번. 1.8 기본은 tests/api/test_b45_friction_default.py
    e = build_env(tmp_path, extra_plugins=True, config_over=FRICTION_17)
    e.activate_recipe()
    e.activate_recipe(recipe_zip(recipe_id="bending3p-alt"))  # 패치하지 않은 굽힘 레시피 (굽힘·압축 혼합 잡용)
    patch_recipe_manifest(e, RECIPE_REF, compression_manifest)
    yield e
    e.client.close()
    from matobserver.recipes.repository import unlock_tree

    if (tmp_path / "data" / "recipes").exists():
        unlock_tree(tmp_path / "data" / "recipes")


@pytest.fixture
def benv(tmp_path):
    """3D(eighth) 압축 레시피 + 3D 솔버 `surrogate_beam`."""
    e = build_env(tmp_path, extra_plugins=True, config_over=FRICTION_17)
    e.activate_recipe()
    patch_recipe_manifest(e, RECIPE_REF, lambda m: compression_manifest(m, axisym=False))
    yield e
    e.client.close()
    from matobserver.recipes.repository import unlock_tree

    if (tmp_path / "data" / "recipes").exists():
        unlock_tree(tmp_path / "data" / "recipes")


def validate(e, body, job_id="cal_unit"):
    return validate_request(copy.deepcopy(body), e.ctx.validation, job_id)


def codes_of(e, body):
    with pytest.raises(ValidationFailed) as ei:
        validate(e, body)
    return [d["code"] for d in ei.value.details]


def details_of(e, body):
    with pytest.raises(ValidationFailed) as ei:
        validate(e, body)
    return ei.value.details


# ---------------------------------------------------------------- B-22: 스키마·형상 필드
def test_compression_cylinder_request_validates_and_snapshot_has_1_4_fields(cenv):
    v = validate(cenv, cbody())
    t = v.snapshot["tests"][0]
    g = t["geometry"]
    assert g["kind"] == "cylinder" and g["kind_requested"] == "cylinder"
    assert g["dimensions"]["height"] == 0.018 and g["dimensions"]["diameter"] == 0.012
    assert g["dimension_overrides"] == {"height": 0.018, "diameter": 0.012}
    assert t["friction"] == {"mode": "identify"}  # 압축 TestSpec 기본
    assert t["extensometer"] is None and t["region_weights"] is None and t["compliance"] is None
    rt = v.spec.tests[0]
    assert rt.test_type == "compression" and rt.geometry["kind"] == "cylinder" and rt.friction == {"mode": "identify"}
    assert v.spec.schema_version == "1.8"
    assert v.runs["inline:cmp01"].specimen_meta["cross_section"] == "circle"


def test_displacement_channel_strain_and_strain_channel_check(cenv):
    assert validate(cenv, cbody(displacement_channel="strain")).spec.tests[0].displacement_channel == "strain"
    r = compression_inline_run()
    del r["channels"]["strain"]
    d = details_of(cenv, cbody(displacement_channel="strain", inline_runs=[r]))
    assert [x["code"] for x in d] == ["DISPLACEMENT_CHANNEL_UNAVAILABLE"] and d[0]["field"] == "displacement_channel"


def test_strain_channel_alone_satisfies_required_channels(cenv):
    r = compression_inline_run()
    del r["channels"]["displacement"]
    assert validate(cenv, cbody(inline_runs=[r])).spec.tests[0].runs[0].channels.keys() >= {"force", "strain"}


def test_frustum_requires_top_and_bottom_diameter(cenv):
    g = {"kind": "frustum", "height": 0.018}
    assert codes_of(cenv, cbody(geometry=g)).count("GEOMETRY_DIMENSION_MISSING") == 2
    ok = validate(cenv, cbody(geometry={**g, "top_diameter": 0.010, "bottom_diameter": 0.014}))
    assert ok.snapshot["tests"][0]["geometry"]["dimensions"]["top_diameter"] == 0.010
    assert ok.spec.tests[0].geometry["kind"] == "frustum"


@pytest.mark.parametrize("geometry,code,field", [
    ({"kind": "cylinder", "height": 0.018, "diameter": 0.012, "dimensions": {"height": 0.018}}, "SCHEMA_INVALID", "geometry.dimensions"),
    ({"kind": "frustum", "height": 0.018, "top_diameter": 0.01, "bottom_diameter": 0.014, "dimensions": {"height": 0.018}},
     "SCHEMA_INVALID", "geometry.dimensions"),
    ({"kind": "cylinder", "height": 0.018, "diameter": 0.012, "top_diameter": 0.01}, "SCHEMA_INVALID", "geometry.top_diameter"),
    ({"kind": "frustum", "height": 0.018, "top_diameter": 0.01, "bottom_diameter": 0.014, "diameter": 0.012}, "SCHEMA_INVALID",
     "geometry.diameter"),
    ({"kind": "cylinder", "height": 0.018, "diameter": -0.012}, "GEOMETRY_DIMENSION_INVALID", "geometry.diameter"),
    ({"kind": "cylinder", "height": 0.0, "diameter": 0.012}, "GEOMETRY_DIMENSION_INVALID", "geometry.height"),
])
def test_axisymmetric_geometry_field_rules(cenv, geometry, code, field):
    d = details_of(cenv, cbody(geometry=geometry))
    assert any(x["code"] == code and x["field"] == field for x in d), d


def test_box_rejects_axisymmetric_only_fields_and_bending_keys(benv):
    base = cbody(geometry={"kind": "box", "dimensions": {"height": 0.01, "width": 0.01, "thickness": 0.01}}, solver="surrogate_beam",
                 inline_runs=[compression_inline_run(specimen_dimensions={"height": 0.01, "width": 0.01, "thickness": 0.01})])
    assert validate(benv, base).spec.tests[0].geometry["kind"] == "box"
    bad = copy.deepcopy(base)
    bad["geometry"]["diameter"] = 0.01
    assert "SCHEMA_INVALID" in codes_of(benv, bad)
    bad = copy.deepcopy(base)
    bad["geometry"]["dimensions"]["total_length"] = 0.08  # 굽힘 키 혼입
    d = details_of(benv, bad)
    assert any(x["code"] == "GEOMETRY_DIMENSION_INVALID" and x["field"] == "geometry.dimensions.total_length" for x in d)


def test_kind_not_allowed_for_recipe_geometry_kinds(cenv):
    # 축대칭 레시피(cylinder·frustum)에 box
    b = cbody(geometry={"kind": "box", "dimensions": {"height": 0.01, "width": 0.01, "thickness": 0.01}})
    assert "GEOMETRY_KIND_NOT_ALLOWED" in codes_of(cenv, b)


# ---------------------------------------------------------------- B-31: kind auto
def test_auto_kind_resolved_from_matnexus_cross_section_before_geometry_step(cenv):
    v = validate(cenv, mbody())
    g = v.snapshot["tests"][0]["geometry"]
    assert g["kind"] == "cylinder" and g["kind_requested"] == "auto"
    assert g["dimensions"]["height"] == 0.0181 and g["dimensions"]["diameter"] == 0.012  # MatNexus 실효 치수(run_effective)
    assert v.request["tests"][0]["geometry"]["kind"] == "cylinder"  # 확정 kind 가 해석된 요청(request_hash)에 들어간다
    assert v.request["tests"][0]["geometry"]["kind_requested"] == "auto"
    assert v.spec.tests[0].geometry["kind_requested"] == "auto"
    assert v.runs[COMP_RUN_ID].specimen_meta["cross_section"] == "circle"


def test_auto_kind_request_hash_differs_from_explicit_kind_only_by_requested_marker(cenv):
    auto = validate(cenv, mbody())
    explicit = validate(cenv, mbody(geometry={"kind": "cylinder"}))
    assert auto.request_hash != explicit.request_hash  # 같은 형상이라도 요청 kind 는 기록된다
    assert auto.snapshot["tests"][0]["geometry"]["dimensions"] == explicit.snapshot["tests"][0]["geometry"]["dimensions"]


def test_auto_kind_ambiguous(cenv):
    r = compression_inline_run(specimen_meta={})  # 단면 모양 없음 + 지름·폭 둘 다 없음
    r["specimen_dimensions"] = {"height": 0.018}
    d = details_of(cenv, cbody(geometry={"kind": "auto"}, inline_runs=[r]))
    assert [x["code"] for x in d] == ["GEOMETRY_KIND_AMBIGUOUS"] and d[0]["field"] == "geometry.kind"


def test_auto_kind_ambiguous_blocks_later_steps(cenv):
    r = compression_inline_run(specimen_meta={})
    r["specimen_dimensions"] = {"height": 0.018}
    codes = codes_of(cenv, cbody(geometry={"kind": "auto"}, inline_runs=[r], budget={"max_evaluations": 10 ** 9}))
    assert "GEOMETRY_KIND_AMBIGUOUS" in codes and "BUDGET_EXCEEDS_LIMIT" not in codes


def test_auto_kind_unsupported_test_type_is_ambiguous(cenv):
    # 굽힘 레시피가 아니어도: auto 를 지원하지 않는 TestSpec 은 GEOMETRY_KIND_AMBIGUOUS
    e = cenv
    b = calibration_body(geometry={"kind": "auto"})
    e.ctx.recipes  # noqa: B018 - 굽힘 레시피는 compression 패치 대상이므로 레시피 불일치 오류도 함께 나온다
    assert "GEOMETRY_KIND_AMBIGUOUS" in codes_of(e, b) or "RECIPE_TEST_TYPE_MISMATCH" in codes_of(e, b)


# ---------------------------------------------------------------- B-23/B-26: 스칼라
def test_run_scalars_fill_runrecord_scalars_for_matnexus_runs(cenv):
    base = validate(cenv, mbody())
    v = validate(cenv, mbody(run_scalars={COMP_RUN_ID: {"barrel_diameter": 0.0135}}))
    rec = v.spec.tests[0].runs[0]
    assert rec.scalars == {"barrel_diameter": 0.0135}
    assert rec.fetched_hash != base.spec.tests[0].runs[0].fetched_hash  # 입력 해시에 반영
    assert v.request_hash != base.request_hash


def test_inline_run_scalars_are_passed(cenv):
    v = validate(cenv, cbody(inline_runs=[compression_inline_run(scalars={"barrel_diameter": 0.0136})]))
    assert v.spec.tests[0].runs[0].scalars == {"barrel_diameter": 0.0136}


@pytest.mark.parametrize("scalars,why", [
    ({"11111111-0000-4000-8000-000000000000": {"barrel_diameter": 0.0135}}, "run_id 가 시험 run 이 아님"),
    ({COMP_RUN_ID: {"bogus": 1.0}}, "모르는 키"),
    ({COMP_RUN_ID: {"barrel_diameter": 0.0}}, "0 이하"),
    ({COMP_RUN_ID: {"barrel_diameter": -0.01}}, "음수"),
    ({COMP_RUN_ID: {"barrel_diameter": 0.012}}, "배럴링 지름 <= 초기 지름"),
    ({COMP_RUN_ID: {"barrel_diameter": 0.011}}, "배럴링 지름 < 초기 지름"),
])
def test_scalar_input_invalid(cenv, scalars, why):
    assert "SCALAR_INPUT_INVALID" in codes_of(cenv, mbody(run_scalars=scalars)), why


def test_scalar_given_twice_for_an_inline_run(cenv):
    b = cbody(inline_runs=[compression_inline_run(scalars={"barrel_diameter": 0.0136})], run_scalars={"inline:cmp01": {"barrel_diameter": 0.0136}})
    assert "SCALAR_INPUT_INVALID" in codes_of(cenv, b)
    b = cbody(run_scalars={"cmp01": {"barrel_diameter": 0.0136}})  # inline run 은 InlineRun.scalars 로
    assert "SCALAR_INPUT_INVALID" in codes_of(cenv, b)


def test_inline_scalars_invalid_value(cenv):
    d = details_of(cenv, cbody(inline_runs=[compression_inline_run(scalars={"barrel_diameter": -1.0})]))
    assert d[0]["code"] == "SCALAR_INPUT_INVALID" and d[0]["run_id"] == "inline:cmp01"


def test_scalar_response_unsupported_for_non_cylinder(cenv):
    g = {"kind": "frustum", "height": 0.018, "top_diameter": 0.010, "bottom_diameter": 0.014}
    b = cbody(geometry=g, inline_runs=[compression_inline_run(scalars={"barrel_diameter": 0.02})])
    assert "SCALAR_RESPONSE_UNSUPPORTED" in codes_of(cenv, b)


def test_same_run_with_different_scalars_in_two_tests_is_rejected(cenv):
    t1 = {"test_key": "k1", "test_type": "compression", "recipe": RECIPE_REF, "geometry": {"kind": "cylinder"}, "test_run_ids": [COMP_RUN_ID],
          "run_scalars": {COMP_RUN_ID: {"barrel_diameter": 0.0135}}}
    t2 = {**t1, "test_key": "k2", "run_scalars": {COMP_RUN_ID: {"barrel_diameter": 0.0140}}}
    assert "SCALAR_INPUT_INVALID" in codes_of(cenv, mk_tests(t1, t2))
    t2 = {**t1, "test_key": "k2"}  # 같은 값이면 통과
    assert validate(cenv, mk_tests(t1, t2)).spec.tests[1].runs[0].scalars == {"barrel_diameter": 0.0135}


# ---------------------------------------------------------------- B-23: 신율계
def test_extensometer_valid_and_invalid(cenv):
    v = validate(cenv, cbody(displacement_channel="strain", extensometer={"gauge_length": 0.010}))
    assert v.spec.tests[0].extensometer == {"gauge_length": 0.010}
    for ext, dc in (({"gauge_length": 0.0}, "strain"), ({"gauge_length": -1.0}, "strain"), ({"gauge_length": 0.018}, "strain"),
                    ({"gauge_length": 0.02}, "auto"), ({"gauge_length": 0.010}, "displacement")):
        assert "EXTENSOMETER_INVALID" in codes_of(cenv, cbody(displacement_channel=dc, extensometer=ext)), (ext, dc)


def test_extensometer_on_non_compression_test(active_env):
    assert "EXTENSOMETER_INVALID" in codes_of(active_env, calibration_body(extensometer={"gauge_length": 0.01}))


# ---------------------------------------------------------------- B-24: 마찰 우선순위
#: (1.8) 해석된 압축 μ(api.md §4.6 「압축 μ 해석」 2번)가 friction 에 더하는 기록 키 — 1.4 규칙 비교에서는 뺀다
_FRICTION_18_KEYS = ("source", "material_class", "class_source")


def friction_of(v, i=0):
    fr = dict(v.spec.tests[i].friction)
    if fr.get("source") is not None:
        assert fr["source"] == "fixed_request" and fr["material_class"] is None and fr["class_source"] is None
    return {k: x for k, x in fr.items() if k not in _FRICTION_18_KEYS}


def test_friction_priority_test_over_top_over_default(cenv):
    t1 = ctest("k1")
    t2 = ctest("k2", friction={"mode": "fixed", "value": 0.2})
    t3 = ctest("k3")
    v = validate(cenv, mk_tests(t1, t2, t3, friction={"mode": "fixed", "value": 0.05}))
    assert friction_of(v, 0) == {"mode": "fixed", "value": 0.05}  # 최상위
    assert friction_of(v, 1) == {"mode": "fixed", "value": 0.2}  # 시험별 > 최상위
    assert friction_of(v, 2) == {"mode": "fixed", "value": 0.05}
    v = validate(cenv, mk_tests(ctest("k1"), ctest("k2", friction={"mode": "identify", "lower": 0.0, "upper": 0.4, "initial": 0.2})))
    assert friction_of(v, 0) == {"mode": "identify"}  # TestSpec 기본(압축)
    assert friction_of(v, 1) == {"mode": "identify", "lower": 0.0, "upper": 0.4, "initial": 0.2}


def test_top_level_identify_applies_to_compression_and_fails_for_bending(cenv):
    v = validate(cenv, cbody(friction={"mode": "identify", "lower": 0.0, "upper": 0.3, "initial": 0.1}))
    assert friction_of(v)["mode"] == "identify" and v.snapshot["friction"]["upper"] == 0.3


def test_top_level_identify_with_bending_is_rejected_as_in_1_3(active_env):
    d = details_of(active_env, calibration_body(friction={"mode": "identify"}))
    assert [x["code"] for x in d] == ["FRICTION_IDENTIFY_UNSUPPORTED"] and d[0]["field"] == "friction.mode"


def test_per_test_identify_with_bending_is_rejected(active_env):
    t = {"test_key": "b1", "test_type": "bending", "recipe": RECIPE_REF, "geometry": {"kind": "box"}, "inline_runs": [calibration_body()["inline_runs"][0]],
         "friction": {"mode": "identify"}}
    d = details_of(active_env, {"schema_version": "1.5", "tests": [t], "materials": calibration_body()["materials"]})
    assert d[0]["code"] == "FRICTION_IDENTIFY_UNSUPPORTED" and d[0]["field"] == "tests[0].friction.mode" and d[0]["test_key"] == "b1"


def test_bending_default_friction_is_fixed_and_top_fixed_value_needs_fric_param(active_env):
    v = validate(active_env, calibration_body())
    assert v.spec.tests[0].friction == {"mode": "fixed"}
    assert validate(active_env, calibration_body(friction={"mode": "fixed", "value": 0.2})).spec.tests[0].friction == {"mode": "fixed", "value": 0.2}


def test_identify_bounds_validated(cenv):
    assert "PARAM_RANGE_INVALID" in codes_of(cenv, cbody(friction={"mode": "identify", "lower": 0.4, "upper": 0.2}))
    assert "PARAM_RANGE_INVALID" in codes_of(cenv, cbody(friction={"mode": "identify", "lower": 0.0, "upper": 0.2, "initial": 0.3}))


def test_friction_requires_mode_unless_share_with(cenv):
    d = details_of(cenv, mk_tests(ctest("k1"), ctest("k2", friction={"lower": 0.1})))
    assert d[0]["code"] == "SCHEMA_INVALID" and d[0]["field"].startswith("tests[1].friction")


# ---------------------------------------------------------------- B-23: μ 공유
def test_friction_share_with_valid(cenv):
    v = validate(cenv, mk_tests(ctest("k1"), ctest("k2", friction={"share_with": "k1"})))
    assert friction_of(v, 1) == {"share_with": "k1"} and friction_of(v, 0) == {"mode": "identify"}


@pytest.mark.parametrize("t2_friction,t1_over", [
    ({"share_with": "zz"}, {}),  # 대상 없음
    ({"share_with": "k2"}, {}),  # 자기 참조
    ({"share_with": "k1", "mode": "identify"}, {}),  # mode 와 동시
    ({"share_with": "k1", "value": 0.1}, {}),  # 값 필드와 동시
    ({"share_with": "k1"}, {"friction": {"mode": "fixed", "value": 0.1}}),  # 대상이 fixed
    ({"share_with": "k1"}, {"friction": {"share_with": "k2"}}),  # 사슬
])
def test_friction_share_with_invalid(cenv, t2_friction, t1_over):
    b = mk_tests(ctest("k1", **t1_over), ctest("k2", friction=t2_friction))
    assert "FRICTION_SHARE_INVALID" in codes_of(cenv, b)


def test_friction_share_with_non_compression_target_or_source(cenv):
    # 굽힘 시험을 대상으로
    bend = {"test_key": "b1", "test_type": "bending", "recipe": BEND_REF, "geometry": {"kind": "box"},
            "inline_runs": [calibration_body()["inline_runs"][0]]}
    assert "FRICTION_SHARE_INVALID" in codes_of(cenv, mk_tests(bend, ctest("k2", friction={"share_with": "b1"})))
    # 굽힘 시험이 share_with
    bend2 = {**bend, "friction": {"share_with": "k1"}}
    assert "FRICTION_SHARE_INVALID" in codes_of(cenv, mk_tests(ctest("k1"), bend2))


def test_top_level_friction_share_with_is_rejected(cenv):
    b = cbody(friction={"mode": "identify", "share_with": "t1"})
    assert "FRICTION_SHARE_INVALID" in codes_of(cenv, b)


# ---------------------------------------------------------------- B-33: 컴플라이언스·구간 가중
E_FIXED = {"E": {"fixed_value": 2.1e11}}


def test_compliance_identify_conditions(cenv):
    slot = {**SLOT, "params": E_FIXED}
    ok = cbody(compliance={"mode": "identify", "lower": 1e-9, "upper": 1e-6, "initial": 1e-7}, materials={"mode": "A", "slots": [slot]})
    assert validate(cenv, ok).spec.tests[0].compliance == {"mode": "identify", "lower": 1e-9, "upper": 1e-6, "initial": 1e-7}
    assert validate(cenv, cbody(compliance={"mode": "recipe"})).spec.tests[0].compliance == {"mode": "recipe"}
    # E 가 고정되지 않음
    assert "COMPLIANCE_IDENTIFY_UNSUPPORTED" in codes_of(cenv, cbody(compliance={"mode": "identify"}))
    # 선택 채널이 strain
    assert "COMPLIANCE_IDENTIFY_UNSUPPORTED" in codes_of(cenv, {**ok, "displacement_channel": "strain"})
    # auto 이지만 신율계 -> strain
    assert "COMPLIANCE_IDENTIFY_UNSUPPORTED" in codes_of(cenv, {**ok, "extensometer": {"gauge_length": 0.01}})


def test_compliance_identify_on_non_compression(active_env):
    slot = {"slot": "body", "role": "identify", "material_model": "mat024", "params": E_FIXED,
            "reference": {"elastic": {"poisson_ratio": 0.33, "density": 2700.0}}}
    b = calibration_body(compliance={"mode": "identify"}, materials={"mode": "A", "slots": [slot]})
    assert "COMPLIANCE_IDENTIFY_UNSUPPORTED" in codes_of(active_env, b)


def test_compliance_bounds_schema(cenv):
    slot = {**SLOT, "params": E_FIXED}
    for comp in ({"mode": "identify", "lower": 1e-6, "upper": 1e-9}, {"mode": "identify", "lower": -1.0}):
        assert "SCHEMA_INVALID" in codes_of(cenv, cbody(compliance=comp, materials={"mode": "A", "slots": [slot]}))


def test_region_weights_priority_field_and_both_zero(cenv):
    v = validate(cenv, cbody(region_weights={"elastic": 0.0, "plastic": 2.0}))
    assert v.spec.tests[0].region_weights == {"elastic": 0.0, "plastic": 2.0}
    d = details_of(cenv, cbody(region_weights={"elastic": 0.0, "plastic": 0.0}))
    assert d[0]["code"] == "SCHEMA_INVALID" and "region_weights" in d[0]["field"]
    assert "SCHEMA_INVALID" in codes_of(cenv, cbody(region_weights={"elastic": -1.0, "plastic": 1.0}))
    assert "SCHEMA_INVALID" in codes_of(cenv, cbody(region_weights={"elastic": 1.0}))


# ---------------------------------------------------------------- B-23: 솔버·재료군·적층 대칭·explicit
def test_solver_model_unsupported_for_axisymmetric_recipe(cenv):
    d = details_of(cenv, cbody(solver="surrogate_beam"))  # 3D 만 지원하는 솔버
    assert any(x["code"] == "SOLVER_MODEL_UNSUPPORTED" and x["test_key"] == "t1" for x in d)


def test_material_family_unsupported_by_solver(benv):
    slot = {**SLOT, "material_model": "family_mat"}
    b = cbody(geometry={"kind": "box", "dimensions": {"height": 0.01, "width": 0.01, "thickness": 0.01}}, solver="surrogate_beam",
              inline_runs=[compression_inline_run(specimen_dimensions={"height": 0.01, "width": 0.01, "thickness": 0.01})],
              materials={"mode": "A", "slots": [slot]})
    d = details_of(benv, b)
    assert [x["code"] for x in d] == ["MATERIAL_FAMILY_UNSUPPORTED"] and d[0]["slot"] == "body"


def test_layered_box_eighth_requires_symmetric_layers(benv):
    dims = {"height": 0.006, "width": 0.01, "thickness": 0.01}  # 압축 layered_box: z 적층(기본)의 두께 합 = height
    runs = [compression_inline_run(specimen_dimensions=dims)]

    def body(layers):
        return cbody(geometry={"kind": "layered_box", "dimensions": dims, "layers": layers}, solver="surrogate_beam", inline_runs=runs)

    assert validate(benv, body([{"slot": "body", "thickness": 0.003}, {"slot": "body", "thickness": 0.003}])).spec.tests[0].geometry["kind"] == "layered_box"
    assert "GEOMETRY_SYMMETRY_INCOMPATIBLE" in codes_of(benv, body([{"slot": "body", "thickness": 0.002}, {"slot": "body", "thickness": 0.004}]))


def test_explicit_check_is_skipped_not_rejected_for_axisymmetric(cenv):
    b = cbody(explicit_check={"enabled": True})
    v = validate(cenv, b)
    assert any(w["code"] == "EXPLICIT_CHECK_SKIPPED" and w["test_key"] == "t1" for w in v.warnings)
    assert v.snapshot["explicit_check"]["tests"] == ["t1"]  # 엔진이 per_case skipped(axisymmetric_model) 로 기록한다
    v = validate(cenv, cbody())  # 설정 기본(꺼짐)도 거절 없음
    assert v.snapshot["explicit_check"] == {"enabled": False}


def test_mode_b_plastic_slot_rule_applies_to_compression_too(cenv):
    slots = [{**SLOT, "slot": f"s{i}", "material_model": "mat024"} for i in range(3)]
    assert "MODE_B_PLASTIC_SLOTS_EXCEEDED" in codes_of(cenv, cbody(materials={"mode": "B", "slots": slots}))


# ---------------------------------------------------------------- 정규화: 1.4 필드는 request_hash 에 들어간다
def test_new_fields_are_part_of_request_hash(cenv):
    base = validate(cenv, cbody())
    for over in ({"region_weights": {"elastic": 1.0, "plastic": 1.0}}, {"extensometer": {"gauge_length": 0.01}, "displacement_channel": "strain"},
                 {"friction": {"mode": "fixed", "value": 0.2}}):
        assert validate(cenv, cbody(**over)).request_hash != base.request_hash
    assert validate(cenv, cbody()).request_hash == base.request_hash


def test_run_ids_in_two_calls_use_cache_independent_hash(cenv):
    a = validate(cenv, mbody())
    b = validate(cenv, mbody(test_run_ids=[COMP_RUN_ID]), job_id="cal_other")
    assert a.request_hash == b.request_hash and COMP_RUN_ID_2 not in a.runs
