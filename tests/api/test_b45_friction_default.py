"""B-45 (1.8) 압축 μ 입력 기본 — API (api.md §4.2·§4.3·§4.5.1·§4.6·§7.4, A-16).

μ 해석 규칙 자체(순서 1–4·권장값·슬롯 종류 결정)는 TestSpec 의 순수 함수(N-B, `testspecs.compression.resolve_friction`) 소관이다.
여기서는 Backend 가 그 함수를 ⑤ 직후 한 곳에서 부르고(validation/hooks.py 규약), 입력(슬롯 `material_class`·MatNexus 재료군 유도 —
재료당 1회 조회·별칭)과 결과(해석된 요청·400·E3 경고·502)를 계약대로 옮기는지 본다. N-B 병합 전에는 be_support 의 시험 대역
(`fake_resolve_friction` — 계약 표를 옮긴 것)이 그 함수 자리에 들어간다.
"""

from __future__ import annotations

import copy
import json

import pytest

from be_support import (COMP_RUN_ID, RECIPE_REF, SLOT_ANY, build_env, calibration_body, compression_inline_run, compression_manifest,
                        error_codes, load_processing, make_hooks, patch_recipe_manifest, recipe_zip)
from matobserver.core.errors import MatObserverError
from matobserver.recipes.repository import unlock_tree
from matobserver.validation.errors import ValidationFailed
from matobserver.validation.pipeline import validate_request

MAT_1 = "3c3c3c3c-0000-4000-8000-000000000001"
MAT_2 = "3c3c3c3c-0000-4000-8000-000000000002"
RUN_2 = "6f1c2a3b-0000-4000-8000-0000000000c2"
RUN_3 = "6f1c2a3b-0000-4000-8000-0000000000c3"
MATS = "/api/materials/"
BEND_REF = "bending3p-alt@1"
FRICTION_CTX = {"mu", "material_class", "class_source", "family"}


def material(mid: str, family: str) -> dict:
    m = load_processing("material_metal")
    m.update(id=mid, family=family)
    return m


@pytest.fixture
def menv(tmp_path):
    """1.8 기본 설정(`friction_default: fixed`)의 압축 환경 — MatNexus 압축 run 3개(재료 2종), 굽힘 레시피(혼합 잡용)."""
    e = build_env(tmp_path, extra_plugins=True)
    e.activate_recipe()
    e.activate_recipe(recipe_zip(recipe_id="bending3p-alt"))
    patch_recipe_manifest(e, RECIPE_REF, compression_manifest)
    base = e.mn.runs[COMP_RUN_ID]
    e.mn.runs[COMP_RUN_ID] = copy.deepcopy(base)
    e.mn.runs[RUN_2] = dict(copy.deepcopy(base), id=RUN_2)  # 같은 재료
    e.mn.runs[RUN_3] = dict(copy.deepcopy(base), id=RUN_3, material_id=MAT_2)  # 다른 재료
    for rid in (RUN_2, RUN_3):
        e.mn.instrument_dims[rid] = e.mn.instrument_dims[COMP_RUN_ID]
        for ch in ("displacement", "strain", "time"):
            e.mn.curves[(ch, "force", rid)] = e.mn.curves[(ch, "force", COMP_RUN_ID)]
    e.mn.materials[MAT_1] = material(MAT_1, "Metal")
    e.mn.materials[MAT_2] = material(MAT_2, "Metal")
    yield e
    e.client.close()
    unlock_tree(tmp_path / "data" / "recipes")


def ctest(key, runs=(COMP_RUN_ID,), **over):
    t = {"test_key": key, "test_type": "compression", "recipe": RECIPE_REF, "geometry": {"kind": "auto"}, "test_run_ids": list(runs)}
    t.update(over)
    return t


def body(*tests, slot=None, **over):
    b = {"schema_version": "1.8", "tests": list(tests) or [ctest("c1")], "materials": {"mode": "A", "slots": [slot or SLOT_ANY]},
         "solver": "axisym_solver", "budget": {"max_evaluations": 20}}
    b.update(over)
    return b


def slot_with(cls):
    s = copy.deepcopy(SLOT_ANY)
    s["material_class"] = cls
    return s


def validate(e, b):
    return validate_request(copy.deepcopy(b), e.ctx.validation, "cal_b45")


def details(e, b):
    with pytest.raises(ValidationFailed) as ei:
        validate(e, b)
    return ei.value.details


def friction_of(v, i=0):
    return v.spec.tests[i].friction


# ---------------------------------------------------------------- (a) 스키마
@pytest.mark.parametrize("cls", ["ceramic", "Metal", 1])
def test_a_material_class_schema(menv, cls):
    r = menv.post_job(body(slot=dict(SLOT_ANY, material_class=cls)))
    assert r.status_code == 400 and error_codes(r) == ["SCHEMA_INVALID"]
    assert r.json()["error"]["details"][0]["field"] == "materials.slots[0].material_class"


# ---------------------------------------------------------------- (b) 슬롯 값 -> 권장값, 재료 조회 0회
@pytest.mark.parametrize("cls,mu", [("polymer", 0.05), ("metal", 0.3), ("elastomer", 0.4)])
def test_b_slot_class_gives_recommended_mu_without_material_lookup(menv, cls, mu):
    r = menv.post_job(body(slot=slot_with(cls)))
    assert r.status_code == 201, r.text
    (w,) = [w for w in r.json()["warnings"] if w["code"] == "FRICTION_RECOMMENDED_USED"]
    assert w["test_key"] == "c1" and set(w["context"]) == FRICTION_CTX
    assert w["context"] == {"mu": mu, "material_class": cls, "class_source": "request", "family": None}
    assert menv.mn.count(MATS) == 0
    v = validate(menv, body(slot=slot_with(cls)))
    assert friction_of(v) == {"mode": "fixed", "value": mu, "source": f"recommended_{cls}", "material_class": cls,
                              "class_source": "request"}
    req = json.loads((menv.ctx.artifacts.work_root("job", r.json()["job_id"]) / "inputs" / "request.json").read_text("utf-8"))
    assert req["tests"][0]["friction"] == friction_of(v)


def test_b_mu_recommended_setting(tmp_path):
    e = build_env(tmp_path, extra_plugins=True, config_over={"testspec.compression.mu_recommended": {"metal": 0.25}})
    try:
        e.activate_recipe()
        patch_recipe_manifest(e, RECIPE_REF, compression_manifest)
        v = validate(e, body(slot=slot_with("metal")))
        assert friction_of(v)["value"] == 0.25
    finally:
        e.client.close()
        unlock_tree(tmp_path / "data" / "recipes")


# ---------------------------------------------------------------- (c) MatNexus 재료군 -> 종류(별칭), 호출 수
@pytest.mark.parametrize("label,cls", [("Metal", "metal"), (" steel ", "metal"), ("플라스틱", "polymer"), ("Rubber", "elastomer"),
                                       ("POLYMERS", "polymer"), ("고무", "elastomer")])
def test_c_family_alias(menv, label, cls):
    menv.mn.materials[MAT_1] = material(MAT_1, label)
    r = menv.post_job(body())
    assert r.status_code == 201, r.text
    (w,) = [w for w in r.json()["warnings"] if w["code"] == "FRICTION_RECOMMENDED_USED"]
    assert w["context"]["material_class"] == cls and w["context"]["class_source"] == "matnexus_family"
    assert w["context"]["family"] == label
    assert menv.mn.count(MATS) == 1
    run = json.loads((menv.ctx.artifacts.work_root("job", r.json()["job_id"]) / "inputs" / "runs" / f"{COMP_RUN_ID}.json")
                     .read_text("utf-8"))
    assert run["specimen_meta"]["material_family_label"] == label and run["specimen_meta"]["material_class"] == cls


def test_c_alias_setting_merges_by_label(tmp_path):
    e = build_env(tmp_path, extra_plugins=True,
                  config_over={"matnexus.material_class_aliases": {"plastic": "elastomer", "PC": "polymer"}})
    try:
        e.activate_recipe()
        patch_recipe_manifest(e, RECIPE_REF, compression_manifest)
        e.mn.runs[COMP_RUN_ID] = copy.deepcopy(e.mn.runs[COMP_RUN_ID])
        for label, cls in (("Plastic", "elastomer"), ("pc", "polymer"), ("plastics", "polymer"), ("Metal", "metal")):
            e.mn.materials[MAT_1] = material(MAT_1, label)
            assert friction_of(validate(e, body()))["material_class"] == cls, label
    finally:
        e.client.close()
        unlock_tree(tmp_path / "data" / "recipes")


def test_c_no_lookup_when_mu_or_slot_class_given(menv):
    validate(menv, body(ctest("c1", friction={"mode": "fixed", "value": 0.12})))
    validate(menv, body(friction={"mode": "fixed", "value": 0.12}))  # 최상위 μ
    validate(menv, body(slot=slot_with("polymer")))
    validate(menv, body(ctest("c1", friction={"mode": "identify"})))
    assert menv.mn.count(MATS) == 0
    v = validate(menv, body(ctest("c1", friction={"mode": "fixed", "value": 0.12})))
    assert friction_of(v) == {"mode": "fixed", "value": 0.12, "source": "fixed_request", "material_class": None, "class_source": None}


def test_c_one_lookup_per_material_per_request(menv):
    validate(menv, body(ctest("c1", runs=(COMP_RUN_ID, RUN_2)), ctest("c2", runs=(RUN_2,))))
    assert menv.mn.count(MATS) == 1  # 같은 재료: run·시험이 여럿이어도 1회
    n = menv.mn.count(MATS)
    validate(menv, body(ctest("c1", runs=(COMP_RUN_ID, RUN_3))))
    assert menv.mn.count(MATS) - n == 2  # 서로 다른 재료 2종
    assert {p for _, p in menv.mn.calls if p.startswith(MATS)} == {MATS + MAT_1, MATS + MAT_2}


# ---------------------------------------------------------------- (d) FRICTION_VALUE_REQUIRED
@pytest.mark.parametrize("label,reason,extra", [("", "no_material_class", {}), ("   ", "no_material_class", {}),
                                                ("Ceramic", "unmapped_family", {"family": "Ceramic"}),
                                                ("Composite", "unmapped_family", {"family": "Composite"})])
def test_d_value_required_reasons(menv, label, reason, extra):
    menv.mn.materials[MAT_1] = material(MAT_1, label)
    r = menv.post_job(body())
    assert r.status_code == 400 and error_codes(r) == ["FRICTION_VALUE_REQUIRED"], r.text
    (d,) = r.json()["error"]["details"]
    assert d["test_key"] == "c1" and d["field"] == "tests[0].friction" and d["context"] == {"reason": reason, **extra}
    assert "friction.value" in d["message"] and "material_class" in d["message"] and "c1" in d["message"]


def test_d_class_conflict_between_runs(menv):
    menv.mn.materials[MAT_2] = material(MAT_2, "Polymer")
    (d,) = details(menv, body(ctest("c1", runs=(COMP_RUN_ID, RUN_3))))
    assert d["code"] == "FRICTION_VALUE_REQUIRED" and d["context"] == {"reason": "class_conflict"}


def test_d_missing_material_is_no_material_class(menv):
    menv.mn.runs[COMP_RUN_ID]["material_id"] = None
    (d,) = details(menv, body())
    assert d["context"] == {"reason": "no_material_class"} and menv.mn.count(MATS) == 0
    menv.mn.runs[COMP_RUN_ID]["material_id"] = "3c3c3c3c-0000-4000-8000-0000000000ff"  # MatNexus 404
    (d,) = details(menv, body())
    assert d["context"] == {"reason": "no_material_class"}


def test_d_inline_runs_are_per_test(menv):
    inline = {"test_key": "c2", "test_type": "compression", "recipe": RECIPE_REF,
              "geometry": {"kind": "cylinder", "height": 0.018, "diameter": 0.012}, "inline_runs": [compression_inline_run()]}
    d = details(menv, body(ctest("c1"), inline))
    assert [(x["code"], x["test_key"], x["context"]) for x in d] == [("FRICTION_VALUE_REQUIRED", "c2", {"reason": "inline_runs"})]
    v = validate(menv, body(ctest("c1"), inline, slot=slot_with("polymer")))  # 슬롯 값이 있으면 inline 시험도 정해진다
    assert friction_of(v, 1)["source"] == "recommended_polymer"


def test_d_skips_later_steps_like_step5_failure(menv):
    menv.mn.materials[MAT_1] = material(MAT_1, "Ceramic")
    b = body(budget={"max_evaluations": 10**6}, elastic={"source": "matnexus_adopted"})  # ⑧ BUDGET·①–⑦ 출처 조건도 걸릴 요청
    assert [x["code"] for x in details(menv, b)] == ["FRICTION_VALUE_REQUIRED"]
    menv.mn.materials[MAT_1] = material(MAT_1, "Metal")
    codes = [x["code"] for x in details(menv, b)]
    assert codes == ["ELASTIC_SOURCE_UNAVAILABLE", "BUDGET_EXCEEDS_LIMIT"]  # μ 가 정해지면 뒤 단계로 간다


def test_d_prime_omitted_share_target_is_fixed(menv):
    b = body(ctest("c1"), ctest("c2", runs=(RUN_2,), friction={"share_with": "c1"}), slot=slot_with("metal"))
    d = details(menv, b)
    assert [(x["code"], x["test_key"]) for x in d] == [("FRICTION_SHARE_INVALID", "c2")]
    b = body(ctest("c1"), ctest("c2", runs=(RUN_2,), friction={"share_with": "c1"}))  # 대상 μ 도 못 정하면 그것이 먼저
    menv.mn.materials[MAT_1] = material(MAT_1, "Ceramic")
    assert [(x["code"], x["test_key"]) for x in details(menv, b)] == [("FRICTION_VALUE_REQUIRED", "c1")]
    b = body(ctest("c1", friction={"mode": "identify"}), ctest("c2", runs=(RUN_2,), friction={"share_with": "c1"}))
    assert friction_of(validate(menv, b), 1) == {"share_with": "c1"}


# ---------------------------------------------------------------- (e) 재료 조회 실패
@pytest.mark.parametrize("mode", ["5xx", "timeout", "403"])
def test_e_material_lookup_failure_is_502(menv, mode):
    menv.mn.path_modes[MATS] = mode
    r = menv.post_job(body())
    assert r.status_code == 502 and r.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    assert menv.post_job(body(slot=slot_with("metal"))).status_code == 201  # 조회가 필요 없으면 영향 없음


# ---------------------------------------------------------------- (f) request_hash
def test_f_request_hash_follows_resolved_friction(menv):
    h0 = validate(menv, body()).request_hash
    assert validate(menv, body()).request_hash == h0
    menv.mn.materials[MAT_1] = material(MAT_1, "steel")  # 라벨이 바뀌어도 종류가 같으면 같은 해시
    assert validate(menv, body()).request_hash == h0
    menv.mn.materials[MAT_1] = material(MAT_1, "plastic")  # 종류가 바뀌면 해시가 바뀐다
    assert validate(menv, body()).request_hash != h0
    assert validate(menv, body(slot=slot_with("metal"))).request_hash != h0  # class_source 가 다르다
    v = validate(menv, body(ctest("c1", friction={"mode": "fixed", "value": 0.3})))
    assert v.request_hash != h0 and v.request["tests"][0]["friction"]["source"] == "fixed_request"


# ---------------------------------------------------------------- (g) 굽힘·identify·share_with 는 1.7 과 같다
def test_g_bending_identify_share_unchanged(menv):
    bend = {"test_key": "b1", "test_type": "bending", "recipe": BEND_REF, "geometry": {"kind": "box"},
            "inline_runs": [json.loads(json.dumps(calibration_body()["inline_runs"][0]))]}
    v = validate(menv, body(bend, slot=dict(SLOT_ANY, material_model="mat001_any")))
    assert friction_of(v) == {"mode": "fixed"} and not [w for w in v.warnings if w["code"].startswith("FRICTION")]
    v = validate(menv, body(ctest("c1", friction={"mode": "identify", "lower": 0.0, "upper": 0.3})))
    assert friction_of(v) == {"mode": "identify", "lower": 0.0, "upper": 0.3}
    assert menv.mn.count(MATS) == 0
    r = menv.post_job(body(ctest("c1"), bend, slot=slot_with("metal")))  # 굽힘 + 압축: 압축만 해석
    assert r.status_code == 201, r.text


# ---------------------------------------------------------------- (h) 1.7 재현 설정(friction_default: identify)
def test_h_17_reproduction_setting(tmp_path):
    e = build_env(tmp_path, extra_plugins=True, config_over={"testspec.compression.friction_default": "identify"})
    try:
        e.activate_recipe()
        patch_recipe_manifest(e, RECIPE_REF, compression_manifest)
        e.mn.materials[MAT_1] = material(MAT_1, "Ceramic")  # 조회했다면 400
        v = validate(e, body())
        assert friction_of(v) == {"mode": "identify"} and v.request["tests"][0].get("friction") is None  # 생략 = 식별
        v = validate(e, body(ctest("c1", friction={"mode": "fixed"})))
        assert friction_of(v) == {"mode": "fixed"} and v.request["tests"][0]["friction"] == {"mode": "fixed"}  # 레시피 fric
        b = body(ctest("c1"), ctest("c2", runs=(COMP_RUN_ID,), friction={"share_with": "c1"}))
        assert friction_of(validate(e, b), 1) == {"share_with": "c1"}  # 생략된 대상 = 식별이라 통과
        r = e.post_job(body())
        assert r.status_code == 201 and not [w for w in r.json()["warnings"] if w["code"] == "FRICTION_RECOMMENDED_USED"]
        assert e.mn.count(MATS) == 0
    finally:
        e.client.close()
        unlock_tree(tmp_path / "data" / "recipes")


def test_resolver_missing_in_production_1_8_default_is_500(tmp_path):
    """운영 경로에는 해석 함수의 중복 구현이 없다: 함수가 없으면 1.8 기본은 서버 구성 오류, 1.7 재현 설정은 1.7 그대로."""
    e = build_env(tmp_path, extra_plugins=True, hooks=make_hooks(resolve_friction=None))
    try:
        e.activate_recipe()
        patch_recipe_manifest(e, RECIPE_REF, compression_manifest)
        with pytest.raises(MatObserverError) as ei:  # API 는 500 INTERNAL_ERROR (공통 예외 처리기)
            validate(e, body(slot=slot_with("metal")))
        assert ei.value.code == "INTERNAL_ERROR"
    finally:
        e.client.close()
        unlock_tree(tmp_path / "data" / "recipes")
    e = build_env(tmp_path / "r17", extra_plugins=True, hooks=make_hooks(resolve_friction=None),
                  config_over={"testspec.compression.friction_default": "identify"})
    try:
        e.activate_recipe()
        patch_recipe_manifest(e, RECIPE_REF, compression_manifest)
        assert e.post_job(body()).status_code == 201
    finally:
        e.client.close()
        unlock_tree(tmp_path / "r17" / "data" / "recipes")
