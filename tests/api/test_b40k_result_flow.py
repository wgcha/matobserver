"""(1.7) B-40 (k): MatNexus `/source` 조회 결과가 종단 흐름(B-11, E3 → 워커 → E5·E6)으로 결과까지 전달된다.

module-boundaries.md §5.4 B-40 (k) — 결과 `metadata.tests[].runs[].curve_fetch`·`curve_source`(result.md §4.1)와 경고
`SOURCE_FETCH_FALLBACK`(context = E3가 저장한 `specimen_meta.source_fallback`, `run_id`·`test_key` 최상위)·
`CURVE_DOWNSAMPLED_INPUT`(result.md §4.10). 엔진 결과 기록과 결합된 항목이라 B-11의 가짜 `run_calibration` 대신 **실제 엔진**
(`matobserver.engine.run.run_calibration`, 솔버 `surrogate_beam`)을 워커 훅으로 쓴다. MatNexus는 B-40 대역 서버
(`mn_source.FakeSourceMatNexus`, 같은 원본에서 만든 `/curve` LTTB 응답)를 쓴다.
"""

from __future__ import annotations

import json

import pytest

from be_support import build_env, inline_run, make_hooks, mn_body
from matobserver.engine.run import preflight, run_calibration
from matobserver.recipes.repository import unlock_tree

import mn_source as ms

KEYS = ("code", "test_key", "run_id", "context")


@pytest.fixture(scope="module")
def flex_table() -> ms.SourceTable:
    return ms.flexural_table()


@pytest.fixture
def make_env(tmp_path):
    made = []

    def _make(*runs, config_over=None):
        mn = ms.FakeSourceMatNexus(*runs)
        e = build_env(tmp_path / f"e{len(made)}", mn=mn, config_over=config_over,
                      hooks=make_hooks(run=run_calibration, preflight=preflight))
        e.activate_recipe()
        made.append(e)
        return e

    yield _make
    for e in made:
        e.client.close()
        store = e.root / "data" / "recipes"
        if store.exists():
            unlock_tree(store)


def _run_job(e, body):
    """E3 → 워커(실제 엔진) → E5·E6. 반환 (E3 응답 JSON, 결과 JSON, 저장된 run 입력)."""
    r = e.post_job(body)
    assert r.status_code == 201, r.text
    jid = r.json()["job_id"]
    w = e.worker()
    while w.run_once():
        pass
    st = e.get(f"/v1/calibrations/{jid}").json()
    assert st["status"] == "succeeded", st
    res = e.get(f"/v1/calibrations/{jid}/result")
    assert res.status_code == 200, res.text
    runs_dir = e.ctx.artifacts.work_root("job", jid) / "inputs" / "runs"
    saved = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in runs_dir.glob("*.json")}
    return r.json(), res.json(), saved


def _src_body(**over):
    # 예산은 짧게(권장 최소 미만 경고는 이 시험과 무관) — 대리모델 굽힘이라 수 초
    return mn_body(test_run_ids=[ms.SRC_RUN_ID], solver="surrogate_beam", budget={"max_evaluations": 20}, **over)


def _picked(ws, code):
    return [{k: w.get(k) for k in KEYS} for w in ws if w["code"] == code]


def test_b40k_source_rows_reach_result(make_env, flex_table):
    """`auto` + 원본 조회 성공: 결과 run 의 `curve_fetch = source`·`curve_source = original`, 대체 경고 없음."""
    e = make_env(ms.build_run(ms.SRC_RUN_ID, flex_table))
    e3, res, saved = _run_job(e, _src_body())
    (run,) = res["metadata"]["tests"][0]["runs"]
    assert run["run_id"] == ms.SRC_RUN_ID
    assert (run["curve_fetch"], run["curve_source"]) == ("source", "original")
    meta = saved[ms.SRC_RUN_ID]["specimen_meta"]
    assert (meta["curve_fetch"], meta["curve_source"]) == (run["curve_fetch"], run["curve_source"])
    codes = {w["code"] for w in res["metadata"]["warnings"]}
    assert not codes & {"SOURCE_FETCH_FALLBACK", "CURVE_DOWNSAMPLED_INPUT"}
    assert not {w["code"] for w in e3["warnings"]} & {"SOURCE_FETCH_FALLBACK", "CURVE_DOWNSAMPLED_INPUT"}


@pytest.mark.parametrize("mode, reason, cause, status", [
    ("404", "SOURCE_NOT_AVAILABLE", "http_404", None),          # 원본 내용 실패 → auto 대체
    ("503", "UPSTREAM_UNAVAILABLE", "http_5xx", 503),           # (E1) 전송 실패 → auto 대체
    ("timeout", "UPSTREAM_UNAVAILABLE", "timeout", None),
])
def test_b40k_fallback_warning_reaches_result(make_env, flex_table, mode, reason, cause, status):
    """`auto` 대체: E3 응답 경고와 같은 `SOURCE_FETCH_FALLBACK`(code·test_key·run_id·context)과 `CURVE_DOWNSAMPLED_INPUT`이
    결과 `metadata.warnings`에 실리고, 결과 run 은 `curve_fetch = curve`·`curve_source = downsampled`."""
    e = make_env(ms.build_run(ms.SRC_RUN_ID, flex_table))
    e.mn.source_mode = mode
    e3, res, saved = _run_job(e, _src_body())
    ctx = {"reason": reason, "cause": cause, **({"http_status": status} if status else {})}
    (fb_e3,) = _picked(e3["warnings"], "SOURCE_FETCH_FALLBACK")
    (fb_res,) = _picked(res["metadata"]["warnings"], "SOURCE_FETCH_FALLBACK")
    assert fb_res == fb_e3 == {"code": "SOURCE_FETCH_FALLBACK", "test_key": "t1", "run_id": ms.SRC_RUN_ID, "context": ctx}
    assert saved[ms.SRC_RUN_ID]["specimen_meta"]["source_fallback"] == ctx  # 결과 경고 context = 저장된 같은 객체
    (dn_e3,) = _picked(e3["warnings"], "CURVE_DOWNSAMPLED_INPUT")
    (dn_res,) = _picked(res["metadata"]["warnings"], "CURVE_DOWNSAMPLED_INPUT")
    assert dn_res == dn_e3 == {"code": "CURVE_DOWNSAMPLED_INPUT", "test_key": "t1", "run_id": ms.SRC_RUN_ID, "context": None}
    (run,) = res["metadata"]["tests"][0]["runs"]
    assert (run["curve_fetch"], run["curve_source"]) == ("curve", "downsampled")


def test_b40k_source_fetch_off_and_inline(make_env, flex_table):
    """`source_fetch = off`: `/curve` 축약 run 은 `curve_fetch = curve` + `CURVE_DOWNSAMPLED_INPUT`만(대체 경고 없음).
    inline run 은 `curve_fetch` null(result.md §4.1), `curve_source`는 요청값."""
    e = make_env(ms.build_run(ms.SRC_RUN_ID, flex_table))
    _e3, res, _saved = _run_job(e, _src_body(source_fetch="off"))
    (run,) = res["metadata"]["tests"][0]["runs"]
    assert (run["curve_fetch"], run["curve_source"]) == ("curve", "downsampled")
    assert not _picked(res["metadata"]["warnings"], "SOURCE_FETCH_FALLBACK")
    assert len(_picked(res["metadata"]["warnings"], "CURVE_DOWNSAMPLED_INPUT")) == 1
    assert len(e.mn.source_requests) == 0
    body = mn_body(solver="surrogate_beam", budget={"max_evaluations": 20},
                   inline_runs=[dict(inline_run(), curve_source="original")])
    body.pop("test_run_ids")
    _e3, res, _saved = _run_job(e, body)
    (run,) = res["metadata"]["tests"][0]["runs"]
    assert (run["curve_fetch"], run["curve_source"]) == (None, "original")
    codes = {w["code"] for w in res["metadata"]["warnings"]}
    assert not codes & {"SOURCE_FETCH_FALLBACK", "CURVE_DOWNSAMPLED_INPUT"}
