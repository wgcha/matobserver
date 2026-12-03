"""(1.7) B-40 API 층: MatNexus `/source` 직접 조회 — E3 동기 검증·응답 경고·400/502 (api.md §4.2·§4.5.2·§4.7·§7.2·§7.4).

MatNexus 대역 서버(`mn_source.FakeSourceMatNexus`, httpx 전송 대역)를 쓴다. (k) 결과 전달은 `test_b40k_result_flow.py`(F 묶음).
"""

from __future__ import annotations

import json

import pytest

from be_support import (FRICTION_17, MN_BASE, RECIPE_REF, RUN_ID, SLOT_ANY, build_env, calibration_body, compression_manifest, error_codes,
                        inline_run, mats, mn_body, patch_recipe_manifest)
from matobserver.recipes.repository import unlock_tree

import mn_source as ms

FALLBACK_KEYS = {"code", "message", "test_key", "run_id", "context"}


@pytest.fixture(scope="module")
def flex_table() -> ms.SourceTable:
    return ms.flexural_table()


def _env(tmp_path, *runs, config_over=None, compression=False):
    mn = ms.FakeSourceMatNexus(*runs)
    if compression:  # (1.8) 압축 μ 는 1.7 규칙(μ 생략 = 식별, 재현 키 10번) — 이 파일은 /source 조회 시험
        config_over = {**FRICTION_17, **(config_over or {})}
    e = build_env(tmp_path, mn=mn, config_over=config_over, extra_plugins=compression)
    e.activate_recipe()
    if compression:
        patch_recipe_manifest(e, RECIPE_REF, compression_manifest)
    return e


@pytest.fixture
def make_senv(tmp_path):
    made = []

    def _make(*runs, **kw):
        e = _env(tmp_path / f"e{len(made)}", *runs, **kw)
        made.append(e)
        return e

    yield _make
    for e in made:
        e.client.close()
        store = e.root / "data" / "recipes"
        if store.exists():
            unlock_tree(store)


def post_src(e, **over):
    return e.post_job(mn_body(test_run_ids=[ms.SRC_RUN_ID], **over))


def warnings_of(r, code):
    return [w for w in r.json()["warnings"] if w["code"] == code]


def saved_run(e, job_id, run_id):
    p = e.ctx.artifacts.work_root("job", job_id) / "inputs" / "runs" / f"{run_id}.json"
    return json.loads(p.read_text(encoding="utf-8"))


def saved_request(e, job_id):
    return json.loads((e.ctx.artifacts.work_root("job", job_id) / "inputs" / "request.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- (a) 원본으로 잡 생성
def test_b40a_auto_job_uses_source_rows(make_senv, flex_table):
    e = make_senv(ms.build_run(ms.SRC_RUN_ID, flex_table))
    r = post_src(e)
    assert r.status_code == 201, r.text
    assert not warnings_of(r, "SOURCE_FETCH_FALLBACK") and not warnings_of(r, "CURVE_DOWNSAMPLED_INPUT")
    run = saved_run(e, r.json()["job_id"], ms.SRC_RUN_ID)
    assert {k: len(v) for k, v in run["channels"].items()} == {"force": 20000, "displacement": 20000, "time": 20000}
    assert run["specimen_meta"]["curve_fetch"] == "source" and run["specimen_meta"]["curve_source"] == "original"
    assert len(e.mn.source_requests) == 1 and e.mn.source_requests[0].headers["authorization"] == "Bearer mn-test-token"
    assert saved_request(e, r.json()["job_id"])["tests"][0]["source_fetch"] == "auto"  # 적용값 -> request_hash


# ---------------------------------------------------------------- (c) 원본 없음
@pytest.mark.parametrize("variant,cause", [("404", "http_404"), ("no_source", "no_source")])
def test_b40c_not_available_require_400_auto_warns(make_senv, flex_table, variant, cause):
    run = ms.build_run(ms.SRC_RUN_ID, flex_table, filename=None if variant == "no_source" else "spec01.tra")
    e = make_senv(run)
    if variant == "404":
        e.mn.source_mode = "404"
    r = post_src(e, source_fetch="require")
    assert r.status_code == 400 and error_codes(r) == ["SOURCE_NOT_AVAILABLE"], r.text
    d = r.json()["error"]["details"][0]
    assert d["context"] == {"cause": cause} and d["run_id"] == ms.SRC_RUN_ID and d["test_key"] == "t1"
    assert d["field"] == "test_run_ids[0]"
    r = post_src(e, source_fetch="auto")
    assert r.status_code == 201, r.text
    (w,) = warnings_of(r, "SOURCE_FETCH_FALLBACK")
    assert set(w) == FALLBACK_KEYS and w["run_id"] == ms.SRC_RUN_ID and w["test_key"] == "t1"
    assert w["context"] == {"reason": "SOURCE_NOT_AVAILABLE", "cause": cause}
    (wd,) = warnings_of(r, "CURVE_DOWNSAMPLED_INPUT")
    assert wd["run_id"] == ms.SRC_RUN_ID and wd["test_key"] == "t1" and "context" not in wd
    run_saved = saved_run(e, r.json()["job_id"], ms.SRC_RUN_ID)
    assert len(run_saved["channels"]["force"]) == 5000
    assert run_saved["specimen_meta"]["source_fallback"] == w["context"]  # 결과 경고로 옮길 같은 객체 (엔진 C 가 읽음)
    assert run_saved["specimen_meta"]["curve_source"] == "downsampled"


# ---------------------------------------------------------------- (d) 교체·(e) 형식
def test_b40d_sha256_mismatch(make_senv, flex_table):
    e = make_senv(ms.build_run(ms.SRC_RUN_ID, flex_table, sha256="11" * 32))
    r = post_src(e, source_fetch="require")
    assert error_codes(r) == ["SOURCE_NOT_AVAILABLE"] and r.json()["error"]["details"][0]["context"] == {"cause": "sha256_mismatch"}


def test_b40e_unsupported_formats_report_basename(make_senv, flex_table):
    t = ms.flexural_table(9000, 2)
    xlsx = ms.build_run(ms.SRC_RUN_ID, t, data=ms.xlsx_bytes(), filename="uploads/2026/12/lab-a/run.xlsx", parser_version=None)
    e = make_senv(xlsx)
    r = post_src(e, source_fetch="require")
    assert error_codes(r) == ["SOURCE_FORMAT_UNSUPPORTED"], r.text
    ctx = r.json()["error"]["details"][0]["context"]
    assert ctx == {"cause": "no_table", "source_filename": "run.xlsx", "parser_version": None}
    no_units = ms.SourceTable(names=t.names, units=t.units, rows=t.rows, channel_cols=t.channel_cols, summary=[])
    raw = "\r\n".join([",".join(f'"{n}"' for n in t.names)] + [",".join(x) for x in t.rows]).encode()
    e.mn.add(ms.build_run(ms.SRC_RUN_ID, no_units, data=raw, filename="C:\\lab\\export\\spec.csv", parser_version="profile:lab-a"))
    r = post_src(e, source_fetch="require")
    assert r.json()["error"]["details"][0]["context"] == {"cause": "no_header", "source_filename": "spec.csv",
                                                          "parser_version": "profile:lab-a"}
    r = post_src(e, source_fetch="auto")
    assert r.status_code == 201
    (w,) = warnings_of(r, "SOURCE_FETCH_FALLBACK")
    assert w["context"] == {"reason": "SOURCE_FORMAT_UNSUPPORTED", "cause": "no_header", "source_filename": "spec.csv",
                            "parser_version": "profile:lab-a"}


# ---------------------------------------------------------------- (f) 형식 불일치
def test_b40f_mismatch_context(make_senv):
    t = ms.flexural_table(9000, 4)
    t.units = ["m", "N", "s"]  # 단위 줄만 m 로 바꾼 mm 파일 (MatNexus 는 mm 로 읽었다고 둔다)
    e = make_senv(ms.build_run(ms.SRC_RUN_ID, t, mn_units={"displacement": "mm"}))
    r = post_src(e, source_fetch="require")
    assert error_codes(r) == ["SOURCE_FORMAT_MISMATCH"]
    assert r.json()["error"]["details"][0]["context"] == {"cause": "no_match", "channel": "displacement", "candidates": [],
                                                          "rows": 9000, "row_count": 9000}
    t2 = ms.flexural_table(9000, 4)
    e.mn.add(ms.build_run(ms.SRC_RUN_ID, t2, mn_row_count=9001))  # 행 하나 뺀 파일
    r = post_src(e, source_fetch="require")
    assert r.json()["error"]["details"][0]["context"] == {"cause": "row_count", "channel": None, "candidates": [], "rows": 9000,
                                                          "row_count": 9001}
    r = post_src(e, source_fetch="auto")
    assert r.status_code == 201
    assert warnings_of(r, "SOURCE_FETCH_FALLBACK")[0]["context"] == {"reason": "SOURCE_FORMAT_MISMATCH", "cause": "row_count",
                                                                     "channel": None, "candidates": [], "rows": 9000,
                                                                     "row_count": 9001}


def cmp_mn_body(**over):
    b = calibration_body(test_type="compression", geometry={"kind": "cylinder", "height": 0.018, "diameter": 0.012},
                         test_run_ids=[ms.CMP_SRC_RUN_ID], solver="axisym_solver", materials=mats(SLOT_ANY))
    b.pop("inline_runs")
    b.update(over)
    return b


def test_b40f_required_channel_compression_strain(make_senv):
    """MatNexus 가 계산한 strain(원본에 열 없음): 생략(→ displacement)이면 통과·strain 버림, strain 명시면 auto 대체·require 400."""
    e = make_senv(ms.compression_run(), compression=True)
    r = e.post_job(cmp_mn_body())
    assert r.status_code == 201, r.text
    assert not warnings_of(r, "SOURCE_FETCH_FALLBACK")
    run = saved_run(e, r.json()["job_id"], ms.CMP_SRC_RUN_ID)
    assert run["specimen_meta"]["curve_fetch"] == "source" and run["conditions"]["_dropped_channels"] == ["strain"]
    assert set(run["channels"]) == {"force", "displacement", "time"} and len(run["channels"]["force"]) == 12000
    r = e.post_job(cmp_mn_body(displacement_channel="strain"))
    assert r.status_code == 201, r.text
    (w,) = warnings_of(r, "SOURCE_FETCH_FALLBACK")
    assert w["context"] == {"reason": "SOURCE_FORMAT_MISMATCH", "cause": "no_match", "channel": "strain", "candidates": [],
                            "rows": 12000, "row_count": 12000}
    assert warnings_of(r, "CURVE_DOWNSAMPLED_INPUT")
    r = e.post_job(cmp_mn_body(displacement_channel="strain", source_fetch="require"))
    assert r.status_code == 400 and error_codes(r) == ["SOURCE_FORMAT_MISMATCH"]
    assert r.json()["error"]["details"][0]["context"]["channel"] == "strain"


# ---------------------------------------------------------------- (g) 크기
def test_b40g_too_large(make_senv, flex_table):
    run = ms.build_run(ms.SRC_RUN_ID, flex_table)
    e = make_senv(run, config_over={"matnexus.source_max_bytes": len(run.data) - 1})
    r = post_src(e, source_fetch="require")
    assert error_codes(r) == ["SOURCE_TOO_LARGE"] and not e.mn.source_calls()
    assert r.json()["error"]["details"][0]["context"] == {"cause": "bytes", "bytes": len(run.data), "limit": len(run.data) - 1}
    r = post_src(e)  # auto(설정 기본)
    assert r.status_code == 201 and warnings_of(r, "SOURCE_FETCH_FALLBACK")[0]["context"]["reason"] == "SOURCE_TOO_LARGE"


# ---------------------------------------------------------------- (h) 전송 실패 (E1)
@pytest.mark.parametrize("mode,ctx", [("500", {"reason": "UPSTREAM_UNAVAILABLE", "cause": "http_5xx", "http_status": 500}),
                                      ("timeout", {"reason": "UPSTREAM_UNAVAILABLE", "cause": "timeout"}),
                                      ("cut", {"reason": "UPSTREAM_UNAVAILABLE", "cause": "connection"})])
def test_b40h_transport_failure(make_senv, flex_table, mode, ctx):
    e = make_senv(ms.build_run(ms.SRC_RUN_ID, flex_table))
    e.mn.source_mode = mode
    r = post_src(e, source_fetch="auto")
    assert r.status_code == 201, r.text
    (w,) = warnings_of(r, "SOURCE_FETCH_FALLBACK")
    assert set(w) == FALLBACK_KEYS and w["context"] == ctx  # timeout·connection 은 정확히 {reason, cause}
    assert MN_BASE not in w["message"] and "SECRET-UPSTREAM-BODY" not in w["message"]
    assert warnings_of(r, "CURVE_DOWNSAMPLED_INPUT")
    r = post_src(e, source_fetch="require")
    assert r.status_code == 502 and r.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    assert MN_BASE not in r.text and "matnexus.test" not in r.text and "SECRET-UPSTREAM-BODY" not in r.text and "/srv/" not in r.text


@pytest.mark.parametrize("mode", ["401", "403"])
def test_b40h_source_auth_502_any_mode(make_senv, flex_table, mode):
    e = make_senv(ms.build_run(ms.SRC_RUN_ID, flex_table))
    e.mn.source_mode = mode
    for sf in ("auto", "require"):
        r = post_src(e, source_fetch=sf)
        assert r.status_code == 502 and r.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"


def test_b40h_curve_and_meta_failures_follow_16_rules(make_senv, flex_table):
    e = make_senv(ms.build_run(ms.SRC_RUN_ID, flex_table))
    e.mn.curve_mode = "5xx"
    for sf in ("off", "auto", "require"):
        assert post_src(e, source_fetch=sf).status_code == 502
    e.mn.curve_mode = None
    for sf in ("auto", "require"):
        r = e.post_job(mn_body(test_run_ids=["6f1c2a3b-0000-4000-8000-0000000000aa"], source_fetch=sf))
        assert r.status_code == 400 and error_codes(r) == ["RUN_NOT_FOUND"]
    assert not e.mn.source_calls()


def test_b40h_null_sha256_passes(make_senv, flex_table):
    e = make_senv(ms.build_run(ms.SRC_RUN_ID, flex_table, sha256=None))
    r = post_src(e, source_fetch="require")
    assert r.status_code == 201 and saved_run(e, r.json()["job_id"], ms.SRC_RUN_ID)["specimen_meta"]["curve_fetch"] == "source"


# ---------------------------------------------------------------- (i) inline + source_fetch
@pytest.mark.parametrize("form", ["shorthand", "tests"])
def test_b40i_inline_runs_with_source_fetch_is_schema_invalid(make_senv, form):
    e = make_senv()
    if form == "shorthand":
        r = e.post_job(calibration_body(source_fetch="auto"))
        field = "source_fetch"
    else:
        b = calibration_body()
        t = {k: b.pop(k) for k in ("test_type", "recipe", "geometry", "inline_runs")}
        b["tests"] = [{**t, "test_key": "a", "source_fetch": "off"}]
        r = e.post_job(b)
        field = "tests[0].source_fetch"
    assert r.status_code == 400 and error_codes(r) == ["SCHEMA_INVALID"], r.text
    assert r.json()["error"]["details"][0]["field"] == field
    assert e.post_job(calibration_body(inline_runs=[inline_run()], source_fetch="sometimes")).status_code == 400


# ---------------------------------------------------------------- (j) 설정 off·요청 우선
def test_b40j_config_off_matches_16_and_request_overrides(make_senv, flex_table):
    run = ms.build_run(ms.SRC_RUN_ID, flex_table)
    e = make_senv(run, config_over={"matnexus.source_fetch": "off"})
    r = post_src(e)
    assert r.status_code == 201, r.text
    off_calls = list(e.mn.calls)
    assert not e.mn.source_calls()
    saved = saved_run(e, r.json()["job_id"], ms.SRC_RUN_ID)
    assert saved["channels"]["displacement"] == [p[0] for p in run.curves["displacement"]["points"]]
    assert [w["code"] for w in r.json()["warnings"] if w["code"] in ("CURVE_DOWNSAMPLED_INPUT", "SOURCE_FETCH_FALLBACK")] == \
        ["CURVE_DOWNSAMPLED_INPUT"]
    assert saved_request(e, r.json()["job_id"])["tests"][0]["source_fetch"] == "off"
    e.mn.calls.clear()
    r16 = e.post_job(mn_body(test_run_ids=[ms.SRC_RUN_ID], source_fetch="off"))
    assert e.mn.calls == off_calls and r16.status_code == 201
    assert r16.json()["job_id"] != r.json()["job_id"]
    assert e.ctx.store.get_job(r16.json()["job_id"])["request_hash"] == e.ctx.store.get_job(r.json()["job_id"])["request_hash"]
    e.mn.calls.clear()
    r = post_src(e, source_fetch="auto")
    assert r.status_code == 201 and len(e.mn.source_calls()) == 1
    assert saved_run(e, r.json()["job_id"], ms.SRC_RUN_ID)["specimen_meta"]["curve_fetch"] == "source"


def test_b40b_lossless_run_unchanged_and_no_source_call(make_senv):
    """(b) row_count ≤ 5000: auto 여도 `/source` 0회, 채널·fetched_hash 는 1.6 과 같다."""
    e = make_senv()
    r = e.post_job(mn_body())
    assert r.status_code == 201 and not e.mn.source_calls() and not warnings_of(r, "CURVE_DOWNSAMPLED_INPUT")
    saved = saved_run(e, r.json()["job_id"], RUN_ID)
    assert saved["fetched_hash"] == "sha256:4a96a5aa1603a3cb04a0e819cd5724e1f932baf6d564e48ee8ccaf77da95fa2f"
    assert saved["specimen_meta"]["curve_fetch"] == "curve" and saved["specimen_meta"]["curve_source"] == "original"


def test_same_run_with_different_fetch_settings_in_two_tests_is_rejected(make_senv, flex_table):
    e = make_senv(ms.build_run(ms.SRC_RUN_ID, flex_table))
    b = mn_body(test_run_ids=[ms.SRC_RUN_ID])
    t = {k: b.pop(k) for k in ("test_type", "recipe", "geometry", "test_run_ids")}
    b["tests"] = [{**t, "test_key": "a", "source_fetch": "off"}, {**t, "test_key": "b", "source_fetch": "auto"}]
    r = e.post_job(b)
    assert r.status_code == 400 and "SCHEMA_INVALID" in error_codes(r), r.text
    b["tests"][1]["source_fetch"] = "off"
    assert e.post_job(b).status_code == 201
