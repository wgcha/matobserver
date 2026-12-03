"""layered_box 종단 회귀(1.7부터 있던 결함, N-F 수정): 실제 API 요청 → Backend 검증(형상 정규화) → 실제 엔진 preflight →
워커의 실제 `run_calibration`(대리모델 `surrogate_beam`).

Backend 는 `ResolvedTest.geometry`를 GeometrySpec 원형 dict 로 넘긴다(module-boundaries.md §4.1) — `layers` =
`[["layer:{i}", 두께]]`(plugins.md GeometrySpec.layers 와 같은 (region, 두께) 쌍), 슬롯은 `region_slots`. 엔진
`context.geometry_spec`이 요청 모양(`{slot, thickness}`)만 읽어 preflight 에서 TypeError(500)가 났다(0.7.0 `dc5ba33`에서도 같음).
"""

from __future__ import annotations

import pytest

from matobserver.engine import context as CTX
from matobserver.recipes.repository import unlock_tree
from matobserver.validation.hooks import EngineHooks

from be_support import build_env, calibration_body, make_hooks


@pytest.fixture
def real_engine_env(tmp_path):
    h = EngineHooks.discover()
    assert h.run_calibration.__module__ == "matobserver.engine.run" and h.preflight.__module__ == "matobserver.engine.run"
    e = build_env(tmp_path / "e", hooks=make_hooks(run=h.run_calibration, preflight=h.preflight))
    e.activate_recipe()
    yield e
    e.client.close()
    if (e.root / "data" / "recipes").exists():
        unlock_tree(e.root / "data" / "recipes")


def test_layered_box_request_runs_through_preflight_and_engine(real_engine_env, monkeypatch):
    e = real_engine_env
    seen = []
    orig = CTX.geometry_spec

    def spy(tc, *a, **kw):
        g = orig(tc, *a, **kw)
        seen.append((dict(tc.geometry_raw), g))
        return g

    monkeypatch.setattr(CTX, "geometry_spec", spy)
    b = calibration_body(solver="surrogate_beam", budget={"max_evaluations": 30},
                         geometry={"kind": "layered_box", "layers": [{"slot": "body", "thickness": 0.004}]})
    r = e.post_job(b)
    assert r.status_code == 201, r.text  # 이전: preflight TypeError(500)
    raw, gs = seen[0]
    assert raw["layers"] == [["layer:0", 0.004]] and raw["region_slots"] == {"layer:0": "body"}  # Backend 계약 모양
    assert gs.kind == "layered_box" and gs.layers == (("layer:0", 0.004),) and gs.region_part_ids == {"layer:0": 1}
    jid = r.json()["job_id"]
    w = e.worker(None)
    while w.run_once():
        pass
    st = e.get(f"/v1/calibrations/{jid}").json()
    assert st["status"] == "succeeded", st.get("error")
    res = e.get(f"/v1/calibrations/{jid}/result").json()
    geom = res["metadata"]["tests"][0]["geometry"]
    assert geom["kind"] == "layered_box" and geom["layers"] == [{"region": "layer:0", "thickness": 0.004}]
    assert geom["stack_axis"] == "z" and res["slots"][0]["card_blocks"]["table"]
    # layered_box 굽힘은 탄성 직접 산정 적용 밖 — 설정 기본 direct 는 조용히 femu(testspec.md §8.9.1)
    assert res["metadata"]["elastic"]["method"] == "femu"
    assert res["metadata"]["elastic"]["not_applicable"] == {"reason": "geometry", "test_key": "t1"}
    assert all(g.region_part_ids == {"layer:0": 1} for _raw, g in seen)  # 워커 실행(메시)도 같은 형상


def test_geometry_spec_still_reads_the_request_shape_used_by_direct_engine_calls():
    """엔진을 직접 부르는 경로(시험 대역 `{slot, thickness}`)도 그대로 읽는다 — 계약 모양과 같은 GeometrySpec."""

    class TC:
        geometry_raw = {"kind": "layered_box", "layers": [{"slot": "a", "thickness": 0.001}, {"slot": "b", "thickness": 0.003}]}
        kind = "layered_box"
        manifest = {"material_slots": [{"slot": "a", "part_id": 1}, {"slot": "b", "part_id": 2}]}
        geo_keys = ("width", "thickness", "total_length")

        class spec:  # noqa: N801
            @staticmethod
            def reference_points(manifest, test_input=None):
                return ()

        test_input = {}

    req = CTX.geometry_spec(TC, {"width": 0.01, "thickness": 0.004}, [], None)
    TC.geometry_raw = {"kind": "layered_box", "layers": [["layer:0", 0.001], ["layer:1", 0.003]],
                       "region_slots": {"layer:0": "a", "layer:1": "b"}}
    con = CTX.geometry_spec(TC, {"width": 0.01, "thickness": 0.004}, [], None)
    assert req.layers == con.layers == (("layer:0", 0.001), ("layer:1", 0.003))
    assert req.region_part_ids == con.region_part_ids == {"layer:0": 1, "layer:1": 2}
