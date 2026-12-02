"""(1.7) B-37·B-40 클라이언트: `/curve` 축약 판정(`row_count`), `/source` 직접 조회(api.md §4.5.1·§4.5.2) — MatNexus 대역 서버.

대역 서버(`mn_source.FakeSourceMatNexus`)는 같은 원본 파일에서 `TestRunDetailOut`·LTTB `/curve` 를 만들어 대조가 일관된다.
"""

from __future__ import annotations

import hashlib

import httpx
import numpy as np
import pytest

from matobserver.matnexus.client import MatNexusClient, UpstreamUnavailable
from matobserver.matnexus.source import SourceContentError, SourceOptions
from matobserver.testspecs.bending import select_displacement_channel as bend_select
from matobserver.testspecs.compression import select_displacement_channel as cmp_select

from be_support import COMP_RUN_ID, MN_BASE, RUN_ID, FakeMatNexus, load_json

import mn_source as ms

#: 1.6(기준 커밋 2dca21b) 클라이언트가 기록 응답 픽스처로 낸 fetched_hash — 1.7 에서 바뀌면 안 된다 (B-37)
HASH_16_FLEXURAL = "sha256:4a96a5aa1603a3cb04a0e819cd5724e1f932baf6d564e48ee8ccaf77da95fa2f"
HASH_16_COMPRESSION = "sha256:7bdebcd8a9f059db96d9af4012882ec713832728121202ac36d56fdb9671656f"


def client(mn, *, curve_max_points: int = 5000, **opts) -> MatNexusClient:
    return MatNexusClient(MN_BASE, "pat-secret", 2.0, curve_max_points, transport=httpx.MockTransport(mn.handler),
                          dimension_sources={"compression": "run_effective"}, source_options=SourceOptions(**opts))


def bend(dc="auto"):
    return lambda ch: bend_select(ch, dc)


@pytest.fixture(scope="module")
def flex_table() -> ms.SourceTable:
    return ms.flexural_table()


@pytest.fixture
def flex(flex_table):
    run = ms.build_run(ms.SRC_RUN_ID, flex_table)
    return run, ms.FakeSourceMatNexus(run)


# ---------------------------------------------------------------- B-37: row_count 판정, 1.6 픽스처 불변
def test_b37_row_count_within_limit_is_original_and_16_fixture_unchanged():
    mn = FakeMatNexus()
    rec = client(mn).fetch_run_record(RUN_ID)  # source_fetch 기본 off
    assert rec.fetched_hash == HASH_16_FLEXURAL
    assert rec.specimen_meta["curve_source"] == "original" and rec.specimen_meta["curve_fetch"] == "curve"
    expected = load_json("matnexus", "curve_displacement_force.json")
    assert expected["row_count"] == 80
    np.testing.assert_array_equal(rec.channels["displacement"], [p[0] for p in expected["points"]])
    assert rec.specimen_dimensions == {"width": 0.0101, "thickness": 0.004, "span": 0.064, "total_length": 0.080}
    rec_c = client(mn).fetch_run_record(COMP_RUN_ID)
    assert rec_c.fetched_hash == HASH_16_COMPRESSION and rec_c.specimen_meta["curve_source"] == "original"


def test_b37_row_count_over_limit_is_downsampled_with_off(flex):
    run, mn = flex
    body = run.curves["displacement"]
    assert body["row_count"] == 20000 and body["returned"] == 5000
    rec = client(mn).fetch_run_record(ms.SRC_RUN_ID, source_fetch="off", select_x=bend())
    assert rec.specimen_meta["curve_source"] == "downsampled" and rec.specimen_meta["curve_fetch"] == "curve"
    assert "source_fallback" not in rec.specimen_meta and not mn.source_calls()
    np.testing.assert_array_equal(rec.channels["displacement"], [p[0] for p in body["points"]])


def test_b37_recorded_lttb_curve_with_row_count_over_limit_is_downsampled():
    """기록된 `/curve` 응답(row_count 20000, LTTB 300점) — 점 수가 상한(5000)보다 적어도 row_count 로 축약 판정한다."""
    import json

    body = json.loads((ms.HERE / "curve_lttb_displacement_force.json").read_text(encoding="utf-8"))
    assert body["row_count"] == 20000 and body["returned"] == len(body["points"]) == 300
    mn = FakeMatNexus()
    mn.runs[RUN_ID]["channels"] = ["displacement", "force"]
    mn.curves[("displacement", "force")] = body
    rec = client(mn).fetch_run_record(RUN_ID, source_fetch="off")
    assert rec.specimen_meta["curve_source"] == "downsampled" and rec.specimen_meta["curve_fetch"] == "curve"
    np.testing.assert_array_equal(rec.channels["displacement"], [p[0] for p in body["points"]])
    np.testing.assert_array_equal(rec.channels["force"], [p[1] for p in body["points"]])
    assert [c for c in mn.calls if c[1].endswith("/source")] == []


def test_b37_curve_count_equal_to_limit_is_not_downsampled_when_row_count_says_so():
    """1.7 초안의 「점 수 = 상한」이 아니라 `row_count` 로 판정한다: 행 수 = 상한이면 무손실."""
    t = ms.flexural_table(300, 5)
    run = ms.build_run(ms.SRC_RUN_ID, t, max_points=300)
    mn = ms.FakeSourceMatNexus(run)
    rec = client(mn, curve_max_points=300).fetch_run_record(ms.SRC_RUN_ID, source_fetch="require", select_x=bend())
    assert rec.specimen_meta["curve_source"] == "original" and not mn.source_calls()


# ---------------------------------------------------------------- B-40 (a)(b)
def test_b40a_source_rows_values_and_single_authorized_request(flex, flex_table):
    run, mn = flex
    rec = client(mn).fetch_run_record(ms.SRC_RUN_ID, source_fetch="auto", select_x=bend())
    assert rec.specimen_meta["curve_fetch"] == "source" and rec.specimen_meta["curve_source"] == "original"
    assert "source_fallback" not in rec.specimen_meta and "_dropped_channels" not in rec.conditions
    assert {k: len(v) for k, v in rec.channels.items()} == {"force": 20000, "displacement": 20000, "time": 20000}
    raw = np.array([[float(c) for c in r] for r in flex_table.rows])
    for col, ch, scale in ((0, "displacement", 1e-3), (1, "force", 1.0), (2, "time", 1.0)):
        np.testing.assert_allclose(rec.channels[ch], raw[:, col] * scale, rtol=1e-12, atol=0)
    assert len(mn.source_requests) == 1
    req = mn.source_requests[0]
    assert req.method == "GET" and req.url.path == f"/api/test-runs/{ms.SRC_RUN_ID}/source"
    assert req.headers["authorization"] == "Bearer pat-secret"
    off = client(ms.FakeSourceMatNexus(run)).fetch_run_record(ms.SRC_RUN_ID, source_fetch="off")
    assert rec.fetched_hash != off.fetched_hash  # 원본 채널 -> 해시가 바뀐다 (testspec.md §5.5 「해시」)


def test_b40b_lossless_curve_never_calls_source():
    mn = ms.FakeSourceMatNexus()
    for mode in ("off", "auto", "require"):
        rec = client(mn).fetch_run_record(RUN_ID, source_fetch=mode, select_x=bend())
        assert rec.fetched_hash == HASH_16_FLEXURAL and rec.specimen_meta["curve_fetch"] == "curve"
    assert not mn.source_calls()


def test_b40j_off_makes_exactly_the_16_requests(flex):
    run, mn = flex
    client(mn).fetch_run_record(ms.SRC_RUN_ID, source_fetch="off", select_x=bend())
    off_calls = list(mn.calls)
    mn.calls.clear()
    client(mn).fetch_run_record(ms.SRC_RUN_ID)  # 1.6 호출 형태(인자 없음)
    assert mn.calls == off_calls and all(not p.endswith("/source") for _, p in off_calls)
    mn.calls.clear()
    client(mn).fetch_run_record(ms.SRC_RUN_ID, source_fetch="auto", select_x=bend())
    assert mn.calls == off_calls + [("GET", f"/api/test-runs/{ms.SRC_RUN_ID}/source")]


# ---------------------------------------------------------------- B-40 (c)(d) 원본 없음·교체
def _content_error(mn, mode="require", **kw):
    with pytest.raises(SourceContentError) as ei:
        client(mn, **kw).fetch_run_record(ms.SRC_RUN_ID, source_fetch=mode, select_x=bend())
    return ei.value


def test_b40c_d_not_available_causes(flex, flex_table):
    run, mn = flex
    mn.source_mode = "404"
    assert _content_error(mn).context == {"cause": "http_404"}
    mn.source_mode = None
    mn.calls.clear()
    mn.add(ms.build_run(ms.SRC_RUN_ID, flex_table, filename=None))
    e = _content_error(mn)
    assert e.code == "SOURCE_NOT_AVAILABLE" and e.context == {"cause": "no_source"} and not mn.source_calls()
    mn.add(ms.build_run(ms.SRC_RUN_ID, flex_table, sha256="00" * 32))
    assert _content_error(mn).context == {"cause": "sha256_mismatch"}
    # auto: /curve 대체 + 사유 기록
    rec = client(mn).fetch_run_record(ms.SRC_RUN_ID, source_fetch="auto", select_x=bend())
    assert rec.specimen_meta["source_fallback"] == {"reason": "SOURCE_NOT_AVAILABLE", "cause": "sha256_mismatch"}
    assert rec.specimen_meta["curve_source"] == "downsampled" and rec.specimen_meta["curve_fetch"] == "curve"
    assert len(rec.channels["force"]) == 5000


def test_b40h_null_sha256_skips_comparison(flex_table):
    mn = ms.FakeSourceMatNexus(ms.build_run(ms.SRC_RUN_ID, flex_table, sha256=None))
    rec = client(mn).fetch_run_record(ms.SRC_RUN_ID, source_fetch="require", select_x=bend())
    assert rec.specimen_meta["curve_fetch"] == "source"


def test_sha256_prefix_and_case_are_normalized(flex_table):
    run = ms.build_run(ms.SRC_RUN_ID, flex_table)
    run.detail["source_sha256"] = "sha256:" + hashlib.sha256(run.data).hexdigest().upper()
    rec = client(ms.FakeSourceMatNexus(run)).fetch_run_record(ms.SRC_RUN_ID, source_fetch="require", select_x=bend())
    assert rec.specimen_meta["curve_fetch"] == "source"


# ---------------------------------------------------------------- B-40 (e) 파서 동작 일치
def test_b40e_parser_behaviour_file_passes():
    """요약 줄 사이 수치 한 줄, 표 중간 빈 칸·Unknown, 잘린 마지막 줄, 단위 (mm)·[N]·sec — 행 수 = row_count 로 통과."""
    t = ms.flexural_table(9000, 21)
    t.summary = ['"Specimen number",1," "', "4,5", '"Yield strain","Unknown"']
    t.units = ["(mm)", "[N]", "sec"]
    t.rows[100][2] = "Unknown"
    t.rows[200][0] = ""
    t.trailer = ["8.0001,3"]
    run = ms.build_run(ms.SRC_RUN_ID, t)
    assert run.curves["displacement"]["row_count"] == 9000
    mn = ms.FakeSourceMatNexus(run)
    rec = client(mn).fetch_run_record(ms.SRC_RUN_ID, source_fetch="require", select_x=bend())
    assert rec.specimen_meta["curve_fetch"] == "source"
    assert len(rec.channels["displacement"]) == 8999  # 변위 결측 행은 (displacement, force) 쌍에서 빠진다
    assert "time" not in rec.channels and rec.conditions["_dropped_channels"] == ["time"]  # 남은 행에 시간 결측 -> 버림


def test_b40e_cp1252_micrometre_file_passes():
    t = ms.flexural_table(8000, 3)
    t.units = ["µm", "N", "s"]
    for r in t.rows:
        r[0] = format(float(r[0]) * 1000.0, ".8g")
    run = ms.build_run(ms.SRC_RUN_ID, t, encoding="cp1252", parser_version="zwick_tra:1")
    rec = client(ms.FakeSourceMatNexus(run)).fetch_run_record(ms.SRC_RUN_ID, source_fetch="require", select_x=bend())
    assert rec.specimen_meta["curve_fetch"] == "source"
    np.testing.assert_allclose(rec.channels["displacement"], [float(r[0]) * 1e-6 for r in t.rows], rtol=1e-12)


# ---------------------------------------------------------------- B-40 (f) 필수 채널
def test_b40f_compression_computed_strain_is_optional_unless_selected():
    run = ms.compression_run()
    mn = ms.FakeSourceMatNexus(run)
    c = client(mn)
    rec = c.fetch_run_record(ms.CMP_SRC_RUN_ID, source_fetch="require", select_x=lambda ch: cmp_select(ch, "auto"))
    assert rec.specimen_meta["curve_fetch"] == "source" and "strain" not in rec.channels
    assert rec.conditions["_dropped_channels"] == ["strain"]
    np.testing.assert_allclose(rec.channels["force"][-1], float(run.curves["displacement"]["points"][-1][1]), rtol=1e-12)
    with pytest.raises(SourceContentError) as ei:
        c.fetch_run_record(ms.CMP_SRC_RUN_ID, source_fetch="require", select_x=lambda ch: cmp_select(ch, "strain"))
    assert ei.value.context == {"cause": "no_match", "channel": "strain", "candidates": [], "rows": 12000, "row_count": 12000}
    rec = c.fetch_run_record(ms.CMP_SRC_RUN_ID, source_fetch="auto", select_x=lambda ch: cmp_select(ch, "auto", extensometer=True))
    assert rec.specimen_meta["source_fallback"]["channel"] == "strain" and rec.specimen_meta["curve_fetch"] == "curve"


def test_selector_failure_skips_source():
    """TestSpec 이 고를 x 채널이 없으면(ValueError) 원본을 받지 않는다 — 그 run 은 검증 ⑤ 채널 사유로 거절된다."""
    run = ms.build_run(ms.SRC_RUN_ID, ms.flexural_table(9000, 1))
    mn = ms.FakeSourceMatNexus(run)
    rec = client(mn).fetch_run_record(ms.SRC_RUN_ID, source_fetch="require", select_x=bend("deflection"))
    assert not mn.source_calls() and rec.specimen_meta["curve_fetch"] == "curve"


# ---------------------------------------------------------------- B-40 (g) 크기
def test_b40g_meta_bytes_over_limit_never_requests(flex):
    run, mn = flex
    e = _content_error(mn, max_bytes=len(run.data) - 1)
    assert e.code == "SOURCE_TOO_LARGE" and e.context == {"cause": "bytes", "bytes": len(run.data), "limit": len(run.data) - 1}
    assert not mn.source_calls()


def test_b40g_body_larger_than_meta_is_cut_while_receiving(flex):
    run, mn = flex
    mn.source_mode = "oversize"
    mn.oversize_bytes = 10 * 65536
    limit = len(run.data) + 65536
    e = _content_error(mn, max_bytes=limit)
    assert e.code == "SOURCE_TOO_LARGE" and e.context["cause"] == "bytes" and e.context["limit"] == limit
    assert limit < e.context["bytes"] <= limit + 65536
    total_chunks = -(-(len(run.data) + mn.oversize_bytes) // 65536)
    assert len(mn.streamed) < total_chunks  # 끝까지 받지 않고 끊었다


def test_b40g_rows_over_limit(flex):
    run, mn = flex
    e = _content_error(mn, max_points=19999)
    assert e.code == "SOURCE_TOO_LARGE" and e.context == {"cause": "rows", "points": 20000, "limit": 19999}


# ---------------------------------------------------------------- B-40 (h) 전송 실패
@pytest.mark.parametrize("mode,ctx", [("503", {"reason": "UPSTREAM_UNAVAILABLE", "cause": "http_5xx", "http_status": 503}),
                                      ("500", {"reason": "UPSTREAM_UNAVAILABLE", "cause": "http_5xx", "http_status": 500}),
                                      ("timeout", {"reason": "UPSTREAM_UNAVAILABLE", "cause": "timeout"}),
                                      ("cut", {"reason": "UPSTREAM_UNAVAILABLE", "cause": "connection"})])
def test_b40h_transport_failure_auto_falls_back_require_raises(flex, mode, ctx):
    run, mn = flex
    mn.source_mode = mode
    rec = client(mn).fetch_run_record(ms.SRC_RUN_ID, source_fetch="auto", select_x=bend())
    assert rec.specimen_meta["source_fallback"] == ctx
    assert rec.specimen_meta["curve_source"] == "downsampled" and len(rec.channels["force"]) == 5000
    with pytest.raises(UpstreamUnavailable) as ei:
        client(mn).fetch_run_record(ms.SRC_RUN_ID, source_fetch="require", select_x=bend())
    msg = str(ei.value)
    assert MN_BASE not in msg and "SECRET-UPSTREAM-BODY" not in msg and "/srv/" not in msg


def test_b40h_total_time_limit_counts_as_timeout(flex):
    run, mn = flex
    mn.chunk = 4096
    ticks = iter(range(10**6))
    c = MatNexusClient(MN_BASE, "t", 2.0, 5000, transport=httpx.MockTransport(mn.handler), source_options=SourceOptions(timeout_s=5.0),
                       monotonic=lambda: float(next(ticks)))
    rec = c.fetch_run_record(ms.SRC_RUN_ID, source_fetch="auto", select_x=bend())
    assert rec.specimen_meta["source_fallback"] == {"reason": "UPSTREAM_UNAVAILABLE", "cause": "timeout"}


@pytest.mark.parametrize("mode", ["401", "403"])
def test_b40h_source_auth_failure_is_502_in_both_modes(flex, mode):
    run, mn = flex
    mn.source_mode = mode
    for sf in ("auto", "require"):
        with pytest.raises(UpstreamUnavailable):
            client(mn).fetch_run_record(ms.SRC_RUN_ID, source_fetch=sf, select_x=bend())


def test_b40h_curve_failure_follows_16_rules(flex):
    run, mn = flex
    mn.curve_mode = "5xx"
    for sf in ("off", "auto", "require"):
        with pytest.raises(UpstreamUnavailable):
            client(mn).fetch_run_record(ms.SRC_RUN_ID, source_fetch=sf, select_x=bend())
    assert not mn.source_calls()
