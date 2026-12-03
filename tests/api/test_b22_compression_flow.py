"""B-21·B-22·B-28·B-12(1.4): 압축 잡 종단 흐름 — 요청 수용, CalibrationSpec 1.4 필드, friction_check 단계, 결과 신규 필드 통과.

엔진·압축 TestSpec·축대칭 메셔·솔버는 대역이다(be_support). 실제 구현과의 결합은 소유자별 시험과 G2-압축 소관이다.
"""

from __future__ import annotations

import pytest

from matobserver.core.types import CalibrationSpec

from be_support import SLOT_ANY, COMP_RUN_ID, calibration_body, cmp_post, compression_inline_run, make_hooks, mats


def drain(e, hooks=None):
    w = e.worker(hooks)
    while w.run_once():
        pass


def _mn_post(e, **over):
    b = calibration_body(test_type="compression", geometry={"kind": "auto"}, test_run_ids=[COMP_RUN_ID], solver="axisym_solver",
                         materials=mats(SLOT_ANY))
    b.pop("inline_runs")
    b.update(over)
    return e.post_job(b)


# ---------------------------------------------------------------- B-21
@pytest.mark.parametrize("v,ok", [("1.0", True), ("1.3", True), ("1.4", True), ("1.5", True), ("1.6", True), ("1.7", True), ("1.8", True), ("1.9", False), ("2.0", False)])
def test_request_schema_version_range(ecmp, v, ok):
    r = cmp_post(ecmp, schema_version=v)
    if ok:
        assert r.status_code == 201, r.text
    else:
        assert r.status_code == 400 and r.json()["error"]["details"][0]["code"] == "SCHEMA_VERSION_UNSUPPORTED"


# ---------------------------------------------------------------- B-22: 요청 -> 엔진 경계
def test_engine_receives_1_4_fields(ecmp):
    e = ecmp
    seen = {}

    def run(spec, services):
        seen["spec"] = spec
        return {"best_J": 0.0}

    body_extra = {
        "run_scalars": {COMP_RUN_ID: {"barrel_diameter": 0.0135}},
        "region_weights": {"elastic": 0.0, "plastic": 1.0},
        "friction": {"mode": "identify", "lower": 0.0, "upper": 0.4, "initial": 0.15},
        "displacement_channel": "strain", "extensometer": {"gauge_length": 0.010},
    }
    r = _mn_post(e, **body_extra)
    assert r.status_code == 201, r.text
    drain(e, make_hooks(run=run))
    spec: CalibrationSpec = seen["spec"]  # 워커가 저장된 스냅샷·run 파일로 다시 만든 것
    t = spec.tests[0]
    assert t.test_type == "compression"
    assert t.geometry["kind"] == "cylinder" and t.geometry["kind_requested"] == "auto"
    assert t.geometry["dimensions"]["height"] == 0.0181 and t.geometry["dimensions"]["diameter"] == 0.012
    assert t.friction == {"mode": "identify", "lower": 0.0, "upper": 0.4, "initial": 0.15}
    assert t.extensometer == {"gauge_length": 0.010} and t.region_weights == {"elastic": 0.0, "plastic": 1.0} and t.compliance is None
    assert t.displacement_channel == "strain"
    rec = t.runs[0]
    assert rec.scalars == {"barrel_diameter": 0.0135}
    assert rec.specimen_dimensions == {"height": 0.0181, "diameter": 0.012}
    assert rec.specimen_meta["dimension_sources"] == {"height": "run", "diameter": "measured"} and rec.specimen_meta["cross_section"] == "circle"
    assert set(rec.channels) >= {"force", "displacement", "strain", "time"}


def test_job_spec_equals_validation_spec_for_1_4_fields(ecmp):
    """검증 단계의 spec(preflight 용)과 워커가 다시 만든 spec 의 1.4 필드가 같다."""
    e = ecmp
    got = {}
    e.ctx.hooks.preflight = lambda spec, svc: got.setdefault("v", spec) and []

    def run(spec, services):
        got["w"] = spec
        return {}

    assert _mn_post(e, friction={"mode": "fixed", "value": 0.2}).status_code == 201
    drain(e, make_hooks(run=run))
    a, b = got["v"].tests[0], got["w"].tests[0]
    assert (a.friction, a.geometry, a.extensometer, a.region_weights, a.compliance) == (b.friction, b.geometry, b.extensometer, b.region_weights, b.compliance)
    assert a.runs[0].specimen_meta == b.runs[0].specimen_meta and a.runs[0].scalars == b.runs[0].scalars
    assert got["v"].request_hash == got["w"].request_hash


def test_inline_compression_job_with_scalars(ecmp):
    e = ecmp
    seen = {}
    r = cmp_post(e, inline_runs=[compression_inline_run(scalars={"barrel_diameter": 0.0136})])
    assert r.status_code == 201, r.text
    drain(e, make_hooks(run=lambda spec, svc: seen.setdefault("spec", spec) and {}))
    assert seen["spec"].tests[0].runs[0].scalars == {"barrel_diameter": 0.0136}


# ---------------------------------------------------------------- B-28: friction_check 단계·스칼라 J 성분·결과 통과
RESULT_14 = {
    "best_J": 0.02,
    "materials": [{"slot": "body", "material_family": "j2_plasticity",
                   "card_blocks": {"elastic": {"youngs_modulus": 2.1e11, "poisson_ratio": 0.3, "density": 7800.0}}}],
    "metadata": {"tests": [{"test_key": "t1", "geometry": {"kind": "cylinder", "kind_requested": "auto"},
                            "dimension_sources": {COMP_RUN_ID: {"height": "run", "diameter": "measured"}},
                            "friction": {"mode": "identify", "value": 0.12, "source": "identified", "share_with": None,
                                         "check": {"decision": "identify", "noise_level": 0.0042, "tol": 0.0126}},
                            "window": {"axis": "displacement", "x_toe_fit_hi": 9e-05, "x_final": {COMP_RUN_ID: 0.0048}, "cut_by": "data_end"},
                            "region_weights_applied": {"elastic": 0.0, "plastic": 1.0, "source": "auto_uncalibrated_compression"}}]},
    "residuals": {"per_scalar": [{"test_key": "t1", "response_key": "barrel_diameter", "J": 0.01}]},
    "termination": {"per_stage": {"friction_check": {"reason": "converged", "evaluations": 2}}},
}


def test_friction_check_phase_history_and_result_fields(ecmp):
    e = ecmp
    seen = {}

    def run(spec, services):
        services.progress("friction_check", stage_iter=0, max_evaluations=2)
        seen["phase"] = e.get(f"/v1/calibrations/{jid}").json()["phase"]
        seen["stage"] = e.get(f"/v1/calibrations/{jid}").json()["progress"]["stage"]
        services.record_eval({"eval_index": 0, "stage": "elastic", "theta": {}, "J": 1.0, "status": "ok", "wall_time_s": 0.1, "is_best": True})
        for i in (1, 2):
            services.record_eval({"eval_index": i, "stage": "friction_check", "theta": {"_test.t1.mu": 0.0 if i == 1 else 0.3}, "J": 0.5,
                                  "J_components": {"t1": {"force_disp": {"elastic": 0.1, "plastic": 0.2, "shortfall": 0.0},
                                                          "barrel_diameter": {"scalar": 0.3}}},
                                  "status": "ok", "wall_time_s": 0.1, "is_best": False})
        services.progress("plastic")
        return dict(RESULT_14)

    jid = _mn_post(e).json()["job_id"]
    drain(e, make_hooks(run=run))
    assert seen == {"phase": "friction_check", "stage": "friction_check"}
    st = e.get(f"/v1/calibrations/{jid}").json()
    assert st["status"] == "succeeded" and st["iter"] == 3  # friction_check 평가도 예산(iter)에 포함
    items = e.get(f"/v1/calibrations/{jid}/history").json()["items"]
    assert [h["stage"] for h in items] == ["elastic", "friction_check", "friction_check"]
    assert items[1]["J_components"]["t1"]["barrel_diameter"] == {"scalar": 0.3}
    assert e.get(f"/v1/calibrations/{jid}/history", params={"stage": "friction_check"}).json()["total"] == 2
    res = e.get(f"/v1/calibrations/{jid}/result").json()
    for k in ("metadata", "residuals", "termination"):
        assert res[k] == RESULT_14[k]
    assert res["materials"][0]["material_family"] == "j2_plasticity"
    assert res["schema_version"] == "1.8"
