"""(1.8) `matnexus.elastic_reference` 순수 함수·`MatNexusClient.elastic_reference`/`material_family` (api.md §4.5.1·§4.5.3, B-42 단위)."""

from __future__ import annotations

import copy

import httpx
import pytest

from matobserver.matnexus import elastic_reference as ER
from matobserver.matnexus.client import MatNexusClient, UpstreamUnavailable

from be_support import MN_BASE, RUN_ID, FakeMatNexus, load_processing

ADOPT_F = "a1a1a1a1-0000-4000-8000-0000000000f1"


def client_for(mn: FakeMatNexus) -> MatNexusClient:
    return MatNexusClient(MN_BASE, "tok", 2.0, 5000, transport=httpx.MockTransport(mn.handler))


def test_kind_of_run_test_type():
    assert ER.kind_of("flexural") == "flexural" and ER.kind_of("compression") == "compressive"
    assert ER.kind_of("tensile") is None and ER.kind_of(None) is None


def test_adopted_element_prefers_id_then_flag():
    res = load_processing("results_flexural_chord")
    assert ER.adopted_element(ADOPT_F, res)["id"] == ADOPT_F
    assert ER.adopted_element("nope", res)["id"] == ADOPT_F  # id 가 없으면 is_adopted 원소
    res[1]["is_adopted"] = False
    assert ER.adopted_element("nope", res) is None and ER.adopted_element(None, []) is None


def test_from_result_defaults_and_kind_keys():
    el = load_processing("results_flexural_chord")[1]
    rec = ER.from_result("flexural", el, ["displacement", "force"])
    assert (rec["status"], rec["method"], rec["points"], rec["value"], rec["strain_source"]) == ("ok", "chord", 2, 2.3e9, None)
    rec = ER.from_result("compressive", el, ["displacement", "force"])  # 같은 원소의 압축 키(종류 = run 시험 종류일 때만 쓴다)
    assert rec["value"] == 9.9e9 and rec["method"] == "secant" and rec["strain_source"] == "displacement"
    assert ER.from_result("flexural", None, [])["status"] == "none"
    assert ER.from_result(None, el, [])["status"] == "none"


@pytest.mark.parametrize("patch,why", [
    ({"status": "none"}, "not_adopted"), ({"status": "failed"}, "not_adopted"), ({"stale": True}, "stale"),
    ({"stale": True, "method": "chord"}, "stale"), ({"method": "secant"}, "method"), ({"method": "chord", "points": 2}, "method"),
    ({"points": 4}, "too_few_points"), ({"points": None}, "too_few_points"), ({"strain_source": "displacement"}, "crosshead_strain"),
    ({"value": 0.0}, "no_modulus"), ({"value": -1.0}, "no_modulus"), ({"status": "no_modulus", "value": None}, "no_modulus"),
    ({"status": "no_modulus", "method": "chord"}, "method"), ({}, None),
])
def test_eligibility_first_violation_in_order(patch, why):
    base = {"status": "ok", "kind": "compressive", "stale": False, "method": "regression", "points": 30, "strain_source": "strain",
            "value": 2.0e9}
    ok, reason = ER.eligibility({**base, **patch})
    assert (ok, reason) == (why is None, why)


def test_eligibility_inline_disabled_and_flexural_strain():
    assert ER.eligibility(None, inline=True) == (False, "inline_run")
    assert ER.eligibility({"status": "disabled"}) == (False, None)
    flex = {"status": "ok", "kind": "flexural", "stale": False, "method": "tangent", "points": 5, "strain_source": None, "value": 1e9}
    assert ER.eligibility(flex) == (True, None)  # 굽힘에는 ⑥ 이 없다


def test_declared_and_context():
    assert ER.declared_of(load_processing("inputs_declared")) == ("ok", 0.38, 2.4e9)
    assert ER.declared_of([{"key": "declared_poisson_ratio", "value": 0.3, "source": "measured"}]) == ("none", None, None)
    assert ER.source_context(None, "method_femu") == {"reason": "method_femu", "result_id": None, "method": None, "points": None,
                                                      "strain_source": None}


def test_client_modes_and_calls():
    mn = FakeMatNexus()
    mn.runs[RUN_ID] = dict(copy.deepcopy(mn.runs[RUN_ID]), adopted_result_id=ADOPT_F)
    mn.processing_results[RUN_ID] = load_processing("results_flexural_regression")
    c = client_for(mn)
    detail = c.get_run(RUN_ID)
    n = len(mn.calls)
    assert c.elastic_reference(RUN_ID, detail, mode="disabled", channel_keys=[])["status"] == "disabled"
    assert len(mn.calls) == n
    rec = c.elastic_reference(RUN_ID, detail, mode="record", channel_keys=["displacement", "force"])
    assert rec["status"] == "ok" and rec["eligible"] is True and len(mn.calls) == n + 2
    mn.path_modes["/api/processing/results"] = "5xx"
    assert c.elastic_reference(RUN_ID, detail, mode="record", channel_keys=[])["status"] == "failed"
    with pytest.raises(UpstreamUnavailable):
        c.elastic_reference(RUN_ID, detail, mode="require", channel_keys=[])
    with pytest.raises(ValueError):
        c.elastic_reference(RUN_ID, detail, mode="yes", channel_keys=[])
    rec = c.fetch_run_record(RUN_ID)  # 기본(None): 1.7 동작 — 조회·기록 없음
    assert "matnexus_elastic" not in rec.specimen_meta


def test_client_material_family():
    mn = FakeMatNexus()
    mid = "3c3c3c3c-0000-4000-8000-000000000001"
    mn.materials[mid] = dict(load_processing("material_metal"), family="  플라스틱 ")
    c = client_for(mn)
    assert c.material_family(mid) == "  플라스틱 "  # 정규화는 별칭 대조 쪽(검증)이 한다
    assert c.material_family("3c3c3c3c-0000-4000-8000-0000000000ff") is None  # 404
    mn.path_modes["/api/materials/"] = "5xx"
    with pytest.raises(UpstreamUnavailable):
        c.material_family(mid)


@pytest.mark.parametrize("st", ["401", "403"])
def test_client_auth_failure_is_502_only_for_adopted_source(st):
    """api.md §4.5.3·§7.2: 처리 결과 조회 401/403 — 기록용(record)은 status failed, 출처(require)는 502(서버 자격 문제)."""
    mn = FakeMatNexus()
    mn.runs[RUN_ID] = dict(copy.deepcopy(mn.runs[RUN_ID]), adopted_result_id=ADOPT_F)
    mn.path_modes["/api/processing/results"] = st
    c = client_for(mn)
    detail = c.get_run(RUN_ID)
    assert c.elastic_reference(RUN_ID, detail, mode="record", channel_keys=[])["status"] == "failed"
    with pytest.raises(UpstreamUnavailable):
        c.elastic_reference(RUN_ID, detail, mode="require", channel_keys=[])
    mn.path_modes = {"/api/processing/results": "404"}  # 처리 결과 없음은 require 여도 failed -> ② not_adopted
    rec = c.elastic_reference(RUN_ID, detail, mode="require", channel_keys=[])
    assert rec["status"] == "failed" and rec["ineligible_reason"] == "not_adopted"
