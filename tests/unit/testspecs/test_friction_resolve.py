"""(1.8) O-58 (a)(b)(f) — 압축 μ 입력 기본(사용자 결정 2026-12-03, testspec.md §13.5, api.md §4.6 「압축 μ 해석」·§7.4).

μ 해석 순수 함수 `testspecs.compression.resolve_compression_friction`·`resolve_material_class`(Backend 검증 ⑤ 직후와 엔진 직접
호출이 함께 쓴다)와 압축 TestSpec의 friction 기본(`friction_default` 옵션 = 설정 `testspec.compression.friction_default`).
(c)–(e)·(g)의 엔진 경로(기본 경로 단계·결과 `friction`·엔진 직접 호출 `INTERNAL_ERROR`·O-27f)는 엔진 통합 묶음 시험이 맡는다.
"""

from __future__ import annotations

import copy
import dataclasses
from pathlib import Path

import numpy as np
import pytest

import cmp_g2 as G
import mo_cmp_doubles as CD
import mo_optim_doubles as D
from matobserver.core import errors as E
from matobserver.core.config import MATERIAL_CLASS_ALIASES_DEFAULT, MATERIAL_CLASSES, SPECS_BY_KEY, Config
from matobserver.engine import run_calibration
from matobserver.testspecs import compression as C

REC = {"polymer": 0.05, "metal": 0.3, "elastomer": 0.4}
CONTRACT_MSG = ("압축 시험 t1의 마찰계수 μ를 정할 수 없습니다 — `tests[].friction.value`(예: 플라스틱 0.05, 금속 0.3, 고무 0.4) "
                "또는 `materials.slots[].material_class`(`polymer` | `metal` | `elastomer`)를 입력하세요")


def res(tf=None, top=None, **kw):
    kw.setdefault("test_key", "t1")
    return C.resolve_compression_friction(tf, top, **kw)


def fixed(value, source="fixed_request", mc=None, cs=None):
    return {"mode": "fixed", "value": value, "source": source, "material_class": mc, "class_source": cs}


# ======================================================================================
# 기본값 — 설정 표와 같다
# ======================================================================================
def test_defaults_match_config():
    cfg = Config()
    assert cfg.get("testspec.compression.mu_recommended") == REC == dict(C.MU_RECOMMENDED_DEFAULT)
    assert cfg.get("testspec.compression.friction_default") == "fixed"
    assert tuple(SPECS_BY_KEY["testspec.compression.friction_default"].choices) == C.FRICTION_DEFAULTS
    assert set(REC) == set(MATERIAL_CLASSES)
    ts = C.CompressionTestSpec({})
    assert ts.friction_default == "fixed" and ts.mu_recommended == REC and ts.elastic_window == "max_slope_band"
    with pytest.raises(ValueError):
        C.CompressionTestSpec({"friction_default": "guess"})


# ======================================================================================
# O-58 (a) 순서 1–4 (1.8 기본 friction_default = fixed)
# ======================================================================================
@pytest.mark.parametrize("fr", [{"mode": "identify"}, {"mode": "identify", "lower": 0.0, "upper": 0.3, "initial": 0.1},
                                {"share_with": "t2"}])
def test_o58a_order1_identify_share_passthrough(fr):
    for kw in ({}, {"slot_classes": ["metal"]}, {"run_families": ["Ceramic"]}):
        r = res(fr, **kw)
        assert r.status == "passthrough" and r.friction == fr and r.issues == () and r.source is None
    r = res(None, {"mode": "identify"})  # 최상위 identify
    assert r.status == "passthrough" and r.friction == {"mode": "identify"}


@pytest.mark.parametrize("fr", [{"mode": "fixed", "value": 0.12}, {"value": 0.12}])
def test_o58a_order2_request_value(fr):
    for kw in ({}, {"slot_classes": ["metal"]}, {"run_families": None}, {"inline_runs": True}):
        r = res(fr, **kw)
        assert r.status == "resolved" and r.source == "fixed_request" and r.issues == ()
        assert r.friction == fixed(0.12)
        assert r.material_class is None and r.class_source is None and r.family is None
    assert res({"mode": "fixed", "value": 0}).friction == fixed(0.0)  # μ = 0 도 사용자 입력
    with pytest.raises(ValueError):
        res({"mode": "fixed", "value": -0.1})


def test_friction_mode_null_mode_is_default():
    """`mode` 가 null 인 friction(엔진 직접 호출·해석된 기록 등)은 생략과 같다 — TestSpec 기본 friction_default (ValueError 아님)."""
    assert C.friction_mode({"mode": None, "value": 0.1}) == "fixed"
    assert C.friction_mode({"mode": None}, "identify") == "identify"
    assert C.friction_mode({"mode": None, "share_with": "t1"}) == "shared"
    r = res({"mode": None, "value": 0.12})
    assert r.status == "resolved" and r.friction == fixed(0.12)
    assert res({"mode": None}, friction_default="identify").status == "passthrough"


@pytest.mark.parametrize("c", ["polymer", "metal", "elastomer"])
@pytest.mark.parametrize("fr", [None, {"mode": "fixed"}, {}])
def test_o58a_order3_recommended_from_slot(c, fr):
    r = res(fr, slot_classes=[c])
    assert r.status == "resolved" and r.source == f"recommended_{c}"
    assert r.friction == fixed(REC[c], f"recommended_{c}", c, "request")
    assert (r.material_class, r.class_source, r.family) == (c, "request", None)
    (w,) = r.issues
    assert (w.code, w.severity) == (E.FRICTION_RECOMMENDED_USED, "warning")
    assert w.context == {"test_key": "t1", "mu": REC[c], "material_class": c, "class_source": "request", "family": None}
    assert {k for k in w.context if k != "test_key"} == {"mu", "material_class", "class_source", "family"}


@pytest.mark.parametrize("label,c", [("Metal", "metal"), ("  plastics ", "polymer"), ("플라스틱", "polymer"),
                                     ("Rubber", "elastomer"), ("엘라스토머", "elastomer"), ("STEEL", "metal")])
def test_o58a_order3_recommended_from_matnexus_family(label, c):
    r = res(None, run_families=[label, label])
    assert r.status == "resolved" and r.friction == fixed(REC[c], f"recommended_{c}", c, "matnexus_family")
    assert r.family == label
    (w,) = r.issues
    assert w.context == {"test_key": "t1", "mu": REC[c], "material_class": c, "class_source": "matnexus_family",
                         "family": label}


@pytest.mark.parametrize("kw,reason,family", [
    ({"run_families": [None]}, "no_material_class", None),
    ({"run_families": ["  "]}, "no_material_class", None),
    ({"run_families": []}, "no_material_class", None),
    ({"slot_classes": ["metal", "polymer"]}, "class_conflict", None),
    ({"run_families": ["Metal", "Plastic"]}, "class_conflict", None),
    ({"run_families": ["Ceramic"]}, "unmapped_family", "Ceramic"),
    ({"inline_runs": True}, "inline_runs", None),
    ({"slot_classes": [None], "inline_runs": True}, "inline_runs", None),
])
def test_o58a_order4_value_required(kw, reason, family):
    r = res(None, field_path="tests[0].friction", **kw)
    assert r.status == "error" and r.reason == reason and r.source is None
    (e,) = r.issues
    assert (e.code, e.severity, e.field) == (E.FRICTION_VALUE_REQUIRED, "error", "tests[0].friction")
    want = {"test_key": "t1", "reason": reason}
    if reason == "unmapped_family":
        want["family"] = family
    assert e.context == want
    assert reason in C.FRICTION_VALUE_REASONS
    assert e.message == CONTRACT_MSG  # api.md §7.4 문구(기본 권장값)


def test_o58a_needs_family_then_lookup():
    """슬롯 값이 없으면 MatNexus 재료군이 필요하다(호출자가 조회) — 조회 전 `needs_family`(오류·경고 없음), 조회 뒤 다시 해석."""
    r = res({"mode": "fixed"}, slot_classes=[None, None])
    assert r.status == "needs_family" and r.issues == () and r.friction == {"mode": "fixed"}
    r = res({"mode": "fixed"}, slot_classes=[None, None], run_families=["Metals"])
    assert r.status == "resolved" and r.friction == fixed(0.3, "recommended_metal", "metal", "matnexus_family")


def test_o58a_test_level_over_top_level():
    assert res({"mode": "fixed", "value": 0.2}, {"mode": "identify"}).friction == fixed(0.2)
    assert res(None, {"mode": "fixed", "value": 0.15}).friction == fixed(0.15)
    r = res({"mode": "identify"}, {"mode": "fixed", "value": 0.15})
    assert r.status == "passthrough" and r.friction == {"mode": "identify"}
    r = res({}, {"mode": "fixed", "value": 0.15}, slot_classes=["polymer"])  # 시험별 객체가 있으면 최상위는 보지 않는다
    assert r.friction == fixed(0.05, "recommended_polymer", "polymer", "request")
    # 최상위 share_with 는 쓰지 않는다(시험별 전용)
    r = res(None, {"share_with": "t2", "mode": "fixed", "value": 0.1})
    assert r.friction == fixed(0.1)
    assert C.effective_friction(None, None) is None


def test_o58a_configured_recommended_values():
    cfg = Config({"testspec.compression.mu_recommended": {"metal": 0.25}})
    rec = cfg.get("testspec.compression.mu_recommended")
    assert rec == {"polymer": 0.05, "metal": 0.25, "elastomer": 0.4}  # 사전 키는 기본값 위에 병합
    assert res(None, slot_classes=["metal"], mu_recommended=rec).friction["value"] == 0.25
    assert res(None, slot_classes=["polymer"], mu_recommended={"metal": 0.25}).friction["value"] == 0.05
    r = res(None, run_families=["foam"], mu_recommended={"polymer": 0.07, "metal": 0.2, "elastomer": 0.5})
    assert "플라스틱 0.07, 금속 0.2, 고무 0.5" in r.issues[0].message


def test_o58a_pure_and_deterministic():
    tf = {"mode": "fixed"}
    top = {"mode": "identify", "initial": 0.2}
    slots = [None, "elastomer"]
    fams = ["Rubber"]
    snap = copy.deepcopy((tf, top, slots, fams))
    a = res(tf, top, slot_classes=slots, run_families=fams)
    b = res(tf, top, slot_classes=slots, run_families=fams)
    assert a == b and (tf, top, slots, fams) == snap
    a.friction["value"] = 9.0  # 결과를 바꿔도 다음 호출에 영향 없음
    assert res(tf, top, slot_classes=slots).friction["value"] == 0.4


def test_o58a_friction_default_invalid():
    with pytest.raises(ValueError):
        res(None, friction_default="recommended")
    with pytest.raises(ValueError):
        res({"mode": "guess"})


# ======================================================================================
# O-58 (b) 슬롯 종류 — 값이 있는 슬롯끼리만 비교
# ======================================================================================
@pytest.mark.parametrize("slots,want", [
    (["metal"], ("metal", None)),
    ([None, "metal"], ("metal", None)),          # 모드 B 두 층 중 하나만 값 → 그 값
    (["metal", None, "metal"], ("metal", None)),
    (["metal", "polymer"], (None, "class_conflict")),   # 층마다 다른 종류 → class_conflict
    (["elastomer", "elastomer", None, "polymer"], (None, "class_conflict")),
])
def test_o58b_slot_classes_valued_only(slots, want):
    mc = C.resolve_material_class(slots)
    assert (mc.material_class, mc.reason) == want
    if want[0]:
        assert mc.class_source == "request" and mc.family is None and not mc.needs_family


def test_o58b_slot_value_beats_matnexus_and_inline():
    mc = C.resolve_material_class(["polymer"], run_families=["Metal"])
    assert (mc.material_class, mc.class_source, mc.family) == ("polymer", "request", None)
    mc = C.resolve_material_class([None, "metal"], inline_runs=True)
    assert (mc.material_class, mc.class_source) == ("metal", "request")
    assert C.resolve_material_class([None]).needs_family
    assert C.resolve_material_class([], run_families=None).needs_family


def test_o58b_family_aliases_and_order():
    mc = C.resolve_material_class([], run_families=["Metal", "steel", " ALLOY "])  # 같은 종류의 다른 라벨
    assert (mc.material_class, mc.class_source, mc.family) == ("metal", "matnexus_family", "Metal")
    # run 순서대로: 빈 라벨 > 별칭 밖 > 종류 다름
    assert C.resolve_material_class([], run_families=["Metal", "Ceramic", None]).reason == "no_material_class"
    mc = C.resolve_material_class([], run_families=["Metal", "Ceramic", "Foam"])
    assert (mc.reason, mc.family) == ("unmapped_family", "Ceramic")
    assert C.resolve_material_class([], run_families=["Metal", "Rubber"]).reason == "class_conflict"


def test_o58b_configured_aliases_label_merge():
    """설정 `matnexus.material_class_aliases`는 기본 표와 라벨 단위 병합(설정 우선) — 해석 함수는 병합된 표를 받는다."""
    aliases = Config({"matnexus.material_class_aliases": {"Ceramic": "metal", "Plastic": "elastomer"}}).get(
        "matnexus.material_class_aliases")
    assert C.resolve_material_class([], run_families=["ceramic"], aliases=aliases).material_class == "metal"
    assert C.resolve_material_class([], run_families=["PLASTIC"], aliases=aliases).material_class == "elastomer"
    assert C.resolve_material_class([], run_families=["고무"], aliases=aliases).material_class == "elastomer"  # 기본 라벨 유지
    assert C.resolve_material_class([], run_families=["Ceramic"]).reason == "unmapped_family"  # 기본 표만
    # 정규화 안 된 키를 직접 넘겨도 같은 규칙
    assert C.resolve_material_class([], run_families=["glass"], aliases={" Glass ": "polymer"}).material_class == "polymer"
    assert all(C.resolve_material_class([], run_families=[k]).material_class == v
               for k, v in MATERIAL_CLASS_ALIASES_DEFAULT.items())


# ======================================================================================
# O-58 (f) 1.7 재현 설정 friction_default = identify
# ======================================================================================
def test_o58f_identify_setting_resolution():
    kw = {"friction_default": "identify"}
    r = res(None, **kw)  # 생략 = 식별(TestSpec 기본) — 해석하지 않음
    assert r.status == "passthrough" and r.friction is None and r.issues == ()
    for fr in ({"mode": "fixed"}, {}):  # 값 없는 fixed·mode 없는 객체: 해석·권장값·400·재료군 조회 없음
        for extra in ({}, {"slot_classes": ["metal"]}, {"run_families": None}, {"inline_runs": True}):
            r = res(fr, **kw, **extra)
            assert r.status == "passthrough" and r.friction == fr and r.issues == () and r.source is None
    assert res({}, **kw).friction == {}  # mode 없는 객체 = identify 행(1.7)
    assert C.friction_mode({}, "identify") == "identify" and C.friction_mode({}, "fixed") == "fixed"
    r = res({"mode": "fixed", "value": 0.2}, **kw)  # 값 있는 fixed = 2번
    assert r.status == "resolved" and r.friction == fixed(0.2)
    assert res({"share_with": "t2"}, **kw).status == "passthrough"


_TI = {"test_key": "t1", "test_type": "compression", "geometry": {"kind": "cylinder"}}


def _ts(friction_default=None, **ti):
    o = {"test_input": {**_TI, **ti}}
    if friction_default is not None:
        o["friction_default"] = friction_default
    return C.CompressionTestSpec(o)


def test_o58f_testspec_friction_default_param_space():
    """TestSpec 기본(시험별 > 최상위 > TestSpec 기본): 1.8 기본 fixed = μ 변수 없음, identify = 1.4–1.7 식별 변수."""
    for fd in (None, "fixed"):
        ts = _ts(fd)
        assert ts.param_space({"friction": None}, {}).params == () and ts.param_targets() == {}
        assert ts.param_space({}, {}).params == ()
    ts = _ts("identify")
    (p,) = ts.param_space({"friction": None}, {}).params
    assert (p.name, p.stage, p.lower, p.upper, p.initial) == ("mu", "plastic", 0.0, 0.5, 0.1)
    assert ts.param_targets() == {"mu": "recipe:fric"}
    # 명시한 mode 는 기본과 무관
    for fd in ("fixed", "identify"):
        ts = _ts(fd)
        assert [q.name for q in ts.param_space({"friction": {"mode": "identify"}}, {}).params] == ["mu"]
        assert ts.param_space({"friction": {"mode": "fixed", "value": 0.1}}, {}).params == ()
        assert ts.param_space({"friction": fixed(0.3, "recommended_metal", "metal", "request")}, {}).params == ()


def test_o58f_testspec_share_with_omitted_target():
    """`friction`을 생략한 시험을 share_with 대상으로: identify 설정 = 1.7처럼 통과, 1.8 기본 = FRICTION_SHARE_INVALID."""
    jt = {"t1": {"test_type": "compression", "friction": {"share_with": "t2"}},
          "t2": {"test_type": "compression", "friction": None}}
    ti = {"friction": {"share_with": "t2"}, "job_tests": jt}

    def codes(ts):
        return {i.code for i in ts.validate({**_TI, **ti}, [], {})}

    assert E.FRICTION_SHARE_INVALID not in codes(_ts("identify"))
    assert E.FRICTION_SHARE_INVALID in codes(_ts("fixed"))
    assert E.FRICTION_SHARE_INVALID in codes(_ts(None))
    jt["t2"]["friction"] = {"mode": "identify"}
    assert E.FRICTION_SHARE_INVALID not in codes(_ts("fixed"))


# ---- 엔진 경로: identify 설정에서 생략 = 명시 identify 와 θ·결과 비트 동일, 값 없는 fixed = 레시피 fric ----
def _svc(root, cfg=None):
    return D.FakeServices(Path(root), CD.make_registry(), Config({**G.CFG, **(cfg or {})}))


def _job(root, friction, *, top=None, recipe_fric=None, budget=16):
    t, _ = G.cyl_test("t1", hd=1.0, mu_true=0.12, strain_max=0.3, noise=0.0, seed=0, root=root, barrel=False,
                      friction=friction, n=600)
    if recipe_fric is not None:
        t = dataclasses.replace(t, recipe_params_si={"fric": recipe_fric})
    spec = D.make_spec([t], [G.slot_input("mat024_coeff")], optimizer=("", {}), elastic_optimizer=("", {}),
                       solver=("surrogate_compression", {}), max_evaluations=budget)
    return dataclasses.replace(spec, friction=top)


def _trace(svc):
    return [(h["stage"], h["theta"], h["J"]) for h in svc.evals]


IDENTIFY_CFG = {"testspec.compression.friction_default": "identify"}


def test_o58f_engine_identify_setting_omitted_equals_identify(tmp_path):
    runs = {}
    for name, fr in (("omitted", None), ("explicit", {"mode": "identify"})):
        svc = _svc(tmp_path / name, IDENTIFY_CFG)
        out = run_calibration(_job(tmp_path / name, fr), svc)
        runs[name] = (out, _trace(svc))
    (a, ta), (b, tb) = runs["omitted"], runs["explicit"]
    assert ta == tb and len(ta) > 0
    assert any("_test.t1.mu" in th for _, th, _ in ta)  # μ 식별 변수(1.7 생략 = 식별)
    fa, fb = a["metadata"]["tests"][0]["friction"], b["metadata"]["tests"][0]["friction"]
    assert fa == fb and fa["source"] in ("identified", "fixed_insensitive")
    assert a["slots"][0]["card_blocks"] == b["slots"][0]["card_blocks"]


def test_o58f_engine_identify_setting_valueless_fixed_uses_recipe_fric(tmp_path):
    svc = _svc(tmp_path, IDENTIFY_CFG)
    out = run_calibration(_job(tmp_path, {"mode": "fixed"}, recipe_fric=0.17), svc)
    assert not any("_test.t1.mu" in h["theta"] for h in svc.evals)
    assert not any(h["stage"] == "friction_check" for h in svc.evals)
    fr = out["metadata"]["tests"][0]["friction"]
    assert (fr["mode"], fr["value"], fr["source"]) == ("fixed", 0.17, "fixed_request")
    codes = {w["code"] for w in out["metadata"]["warnings"]}
    assert not codes & {E.FRICTION_RECOMMENDED_USED, E.FRICTION_VALUE_REQUIRED}
    assert np.isfinite(out["slots"][0]["card_blocks"]["elastic"]["youngs_modulus"])
