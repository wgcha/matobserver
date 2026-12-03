"""B-6: MatNexus 클라이언트 — 기록된 응답(픽스처)으로 run·치수·curve 매핑, 5xx/타임아웃 -> 502 (api.md §2·§4.7)."""

from __future__ import annotations

import httpx
import numpy as np
import pytest

from matobserver.matnexus.client import MatNexusClient, RunNotFound, RunUnreadable, UpstreamUnavailable

from be_support import MN_BASE, RUN_ID, RUN_ID_BAD, RUN_ID_MISSING, SPECIMEN_ID, FakeMatNexus, calibration_body, load_json, make_config, mn_body


def client_for(mn: FakeMatNexus, **kw) -> MatNexusClient:
    return MatNexusClient(MN_BASE, "tok", 2.0, 5000, transport=httpx.MockTransport(mn.handler), **kw)


# ---------------------------------------------------------------- 매핑
def test_run_record_mapping_from_recorded_responses():
    mn = FakeMatNexus()
    rec = client_for(mn).fetch_run_record(RUN_ID)
    expected = load_json("matnexus", "curve_displacement_force.json")["points"]
    assert rec.run_id == RUN_ID and rec.test_type_key == "flexural"
    assert rec.instrument == "UTM-01" and rec.specimen_id == SPECIMEN_ID and rec.material_id == "3c3c3c3c-0000-4000-8000-000000000001"
    assert rec.source_sha256 == "ab" * 32
    assert set(rec.channels) == {"time", "displacement", "force"}
    np.testing.assert_allclose(rec.channels["displacement"], [p[0] for p in expected])
    np.testing.assert_allclose(rec.channels["force"], [p[1] for p in expected])
    assert len(rec.channels["time"]) == len(expected)
    assert rec.conditions == {"temperature": 296.15, "test_speed": 1.5e-4}


def test_specimen_dimensions_prefer_measured_over_nominal():
    rec = client_for(FakeMatNexus()).fetch_run_record(RUN_ID)
    assert rec.specimen_dimensions == {"width": 0.0101, "thickness": 0.004, "span": 0.064, "total_length": 0.080}
    assert "load_span" not in rec.specimen_dimensions  # measured·nominal 모두 null 이면 없다


def test_requests_use_documented_endpoints_and_auth():
    mn = FakeMatNexus()
    seen = []

    def spy(request: httpx.Request):
        seen.append(request)
        return mn.handler(request)

    c = MatNexusClient(MN_BASE + "/", "secret-pat", 2.0, 1234, transport=httpx.MockTransport(spy))
    c.fetch_run_record(RUN_ID)
    assert all(r.method == "GET" for r in seen)
    assert all(r.headers["authorization"] == "Bearer secret-pat" for r in seen)
    paths = [r.url.path for r in seen]
    assert paths[0] == f"/api/test-runs/{RUN_ID}" and paths[-1] == f"/api/specimens/{SPECIMEN_ID}/dimensions"
    curves = [r for r in seen if r.url.path.endswith("/curve")]
    assert {(r.url.params["x"], r.url.params["y"]) for r in curves} == {("time", "force"), ("displacement", "force")}
    assert all(r.url.params["max_points"] == "1234" for r in curves)


def test_status_imported_is_readable_and_others_are_not():
    mn = FakeMatNexus()
    mn.runs[RUN_ID]["status"] = "imported"
    assert client_for(mn).fetch_run_record(RUN_ID).run_id == RUN_ID
    for bad in ("failed", "parsing", "uploaded", None):
        mn.runs[RUN_ID]["status"] = bad
        with pytest.raises(RunUnreadable):
            client_for(mn).fetch_run_record(RUN_ID)


def test_unparsed_run_reports_parse_error():
    with pytest.raises(RunUnreadable, match="unexpected header"):
        client_for(FakeMatNexus()).fetch_run_record(RUN_ID_BAD)


def test_run_not_found():
    with pytest.raises(RunNotFound):
        client_for(FakeMatNexus()).fetch_run_record(RUN_ID_MISSING)


def test_missing_channel_curve_422_is_skipped():
    mn = FakeMatNexus()
    mn.runs[RUN_ID]["channels"] = ["time", "displacement", "deflection", "force"]  # deflection 곡선은 서버가 422
    rec = client_for(mn).fetch_run_record(RUN_ID)
    assert "deflection" not in rec.channels and "displacement" in rec.channels


def test_channel_with_different_force_samples_is_dropped_and_recorded():
    mn = FakeMatNexus()
    other = load_json("matnexus", "curve_displacement_force.json")
    other["points"] = [[x, y * 1.001] for x, y in other["points"]]  # LTTB 축약 어긋남을 흉내
    mn.curves[("displacement", "force")] = other
    rec = client_for(mn).fetch_run_record(RUN_ID)  # 첫 쌍(time, force)의 힘 배열이 기준
    assert "displacement" not in rec.channels and {"time", "force"} <= set(rec.channels)
    assert rec.conditions["_dropped_channels"] == ["displacement"]


def test_force_only_run():
    mn = FakeMatNexus()
    mn.runs[RUN_ID]["channels"] = ["force"]
    mn.curves[("force", "force")] = {"x": "force", "y": "force", "row_count": 3, "returned": 3, "points": [[1, 1], [2, 2], [3, 3]]}
    rec = client_for(mn).fetch_run_record(RUN_ID)
    assert list(rec.channels) == ["force"] and rec.channels["force"].tolist() == [1, 2, 3]


def test_run_without_specimen_has_no_dimensions():
    mn = FakeMatNexus()
    mn.runs[RUN_ID]["specimen_id"] = None
    assert client_for(mn).fetch_run_record(RUN_ID).specimen_dimensions == {}


def test_specimen_404_gives_empty_dimensions():
    mn = FakeMatNexus()
    mn.dimensions.clear()
    assert client_for(mn).fetch_run_record(RUN_ID).specimen_dimensions == {}


def test_no_specimen_dimension_without_values():
    mn = FakeMatNexus()
    mn.dimensions[SPECIMEN_ID] = load_json("matnexus", "dimensions_no_span.json")
    assert "span" not in client_for(mn).fetch_run_record(RUN_ID).specimen_dimensions


def test_fetched_hash_is_deterministic_and_content_sensitive():
    mn = FakeMatNexus()
    a, b = client_for(mn).fetch_run_record(RUN_ID), client_for(mn).fetch_run_record(RUN_ID)
    assert a.fetched_hash == b.fetched_hash and len(a.fetched_hash) >= 32
    mn.curves[("displacement", "force")] = {**mn.curves[("displacement", "force")],
                                            "points": [[x, y + 1.0] for x, y in mn.curves[("displacement", "force")]["points"]]}
    assert client_for(mn).fetch_run_record(RUN_ID).fetched_hash != a.fetched_hash


# ---------------------------------------------------------------- 실패 분류
@pytest.mark.parametrize("mode", ["5xx", "timeout", "401"])
def test_upstream_failures_raise_upstream_unavailable(mode):
    mn = FakeMatNexus()
    mn.mode = mode
    with pytest.raises(UpstreamUnavailable):
        client_for(mn).fetch_run_record(RUN_ID)


def test_connection_error_raises_upstream_unavailable():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(UpstreamUnavailable) as ei:
        MatNexusClient(MN_BASE, None, 1.0, 5000, transport=httpx.MockTransport(handler)).fetch_run_record(RUN_ID)
    assert "refused" not in str(ei.value)  # 내부 문구 비노출(예외 이름만)


def test_non_json_body_raises_upstream_unavailable():
    c = MatNexusClient(MN_BASE, None, 1.0, 5000, transport=httpx.MockTransport(lambda r: httpx.Response(200, text="<html>")))
    with pytest.raises(UpstreamUnavailable):
        c.get_run(RUN_ID)


def test_unexpected_status_raises_upstream_unavailable():
    c = MatNexusClient(MN_BASE, None, 1.0, 5000, transport=httpx.MockTransport(lambda r: httpx.Response(418)))
    with pytest.raises(UpstreamUnavailable):
        c.get_run(RUN_ID)


def test_missing_base_url_raises_upstream_unavailable():
    with pytest.raises(UpstreamUnavailable):
        MatNexusClient(None, None).get_run(RUN_ID)


def test_failure_in_curve_after_run_ok_is_upstream_unavailable():
    mn = FakeMatNexus()
    base = mn.handler

    def flaky(request):
        if request.url.path.endswith("/curve"):
            return httpx.Response(503)
        return base(request)

    with pytest.raises(UpstreamUnavailable):
        MatNexusClient(MN_BASE, None, 1.0, 5000, transport=httpx.MockTransport(flaky)).fetch_run_record(RUN_ID)


# ---------------------------------------------------------------- 설정
def test_from_config_resolves_env_token(monkeypatch, tmp_path):
    monkeypatch.setenv("MATNEXUS_TOKEN", "from-env")
    cfg = make_config(tmp_path, **{"matnexus.token": "env:MATNEXUS_TOKEN", "matnexus.curve_max_points": 777})
    c = MatNexusClient.from_config(cfg)
    assert (c.token, c.base_url, c.curve_max_points, c.timeout_s) == ("from-env", MN_BASE, 777, 2.0)


def test_from_config_tolerates_missing_env_token(monkeypatch, tmp_path):
    monkeypatch.delenv("MATNEXUS_TOKEN", raising=False)
    cfg = make_config(tmp_path, **{"matnexus.token": "env:MATNEXUS_TOKEN"})
    assert MatNexusClient.from_config(cfg).token is None


# ---------------------------------------------------------------- API 수준: 5xx/타임아웃 -> 502
@pytest.mark.parametrize("mode", ["5xx", "timeout", "401"])
def test_api_returns_502_when_matnexus_unreachable(active_env, mode):
    e = active_env
    e.mn.mode = mode
    r = e.post_job(mn_body())
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    assert "mn-test-token" not in r.text and "matnexus.test" not in r.text
    assert e.get("/v1/calibrations").json()["total"] == 0  # 잡이 만들어지지 않는다


def test_api_inline_runs_never_call_matnexus(active_env):
    e = active_env
    e.mn.mode = "5xx"
    assert e.post_job(calibration_body()).status_code == 201
    assert e.mn.calls == []


def test_api_maps_not_found_and_unreadable_to_400(active_env):
    assert active_env.post_job(mn_body(test_run_ids=[RUN_ID_MISSING])).json()["error"]["details"][0]["code"] == "RUN_NOT_FOUND"
    assert active_env.post_job(mn_body(test_run_ids=[RUN_ID_BAD])).json()["error"]["details"][0]["code"] == "RUN_UNREADABLE"


def test_api_fetches_each_run_once_per_request(active_env):
    e = active_env
    body = mn_body(test_run_ids=[RUN_ID, RUN_ID])
    assert e.post_job(body).status_code == 201
    assert sum(1 for m, p in e.mn.calls if p == f"/api/test-runs/{RUN_ID}") == 1


def test_api_missing_span_from_matnexus_is_specimen_dimension_missing(active_env):
    e = active_env
    e.mn.dimensions[SPECIMEN_ID] = load_json("matnexus", "dimensions_no_span.json")
    r = e.post_job(mn_body())
    assert r.status_code == 400 and "SPECIMEN_DIMENSION_MISSING" in [d["code"] for d in r.json()["error"]["details"]]
    # 요청의 recipe_params 로 span 을 주면 통과한다 (우선순위: recipe_params > 시편 치수 > 기본값)
    assert e.post_job(mn_body(recipe_params={"span": 0.064})).status_code == 201


# ---------------------------------------------------------------- (1.4) B-25·B-32: v1.352 보강, 시험 종류별 치수 출처
from be_support import COMP_RUN_ID, COMP_SPECIMEN_ID  # noqa: E402

COMP_SOURCES = {"flexural": "specimen", "compression": "run_effective"}


def comp_client(mn: FakeMatNexus, sources=None, seen=None) -> MatNexusClient:
    def handler(request: httpx.Request):
        if seen is not None:
            seen.append(request.url.path)
        return mn.handler(request)

    return MatNexusClient(MN_BASE, "tok", 2.0, 5000, transport=httpx.MockTransport(handler),
                          dimension_sources=COMP_SOURCES if sources is None else sources)


def test_compression_run_maps_strain_channel_and_run_effective_dimensions():
    rec = comp_client(FakeMatNexus()).fetch_run_record(COMP_RUN_ID)
    assert rec.test_type_key == "compression" and {"force", "displacement", "strain", "time"} <= set(rec.channels)
    # instrument-dimensions 의 run_m 만: 높이(source=run), 지름(measured). 두께는 source=material 이라 제외, 폭은 값 없음
    assert rec.specimen_dimensions == {"height": 0.0181, "diameter": 0.012}
    m = rec.specimen_meta
    assert m["dimension_sources"] == {"height": "run", "diameter": "measured"}
    assert m["cross_section"] == "circle" and m["standard"] == "ISO 604" and m["curve_origin"] == "measured"
    assert m["area_m2"] == pytest.approx(3.141592653589793 * 0.006 ** 2)


def test_compression_run_effective_wins_over_specimen_value():
    # 시편(`dimensions`)의 높이는 공칭 0.018 이지만 이 시험 파일이 잰 0.0181 을 쓴다
    sizes = FakeMatNexus().dimensions[COMP_SPECIMEN_ID]
    assert {f["key"]: f["nominal"] for f in sizes["fields"]}["height"] == 0.018
    assert comp_client(FakeMatNexus()).fetch_run_record(COMP_RUN_ID).specimen_dimensions["height"] == 0.0181


def test_compression_material_source_dimension_is_omitted_not_defaulted():
    mn = FakeMatNexus()
    mn.instrument_dims[COMP_RUN_ID]["items"][0] = {"field": "height", "label": "높이", "symbol": None, "value_m": None, "current_m": None,
                                                   "run_m": 0.0182, "source": "material"}
    rec = comp_client(mn).fetch_run_record(COMP_RUN_ID)
    assert "height" not in rec.specimen_dimensions and "height" not in rec.specimen_meta["dimension_sources"]


def test_compression_without_instrument_dimensions_endpoint_has_no_dimensions():
    mn = FakeMatNexus()
    mn.instrument_dims.clear()  # 404
    rec = comp_client(mn).fetch_run_record(COMP_RUN_ID)
    assert rec.specimen_dimensions == {} and rec.specimen_meta["dimension_sources"] == {}


def test_bending_uses_specimen_source_and_never_calls_instrument_dimensions():
    seen: list[str] = []
    rec = comp_client(FakeMatNexus(), seen=seen).fetch_run_record(RUN_ID)
    assert rec.specimen_dimensions == {"width": 0.0101, "thickness": 0.004, "span": 0.064, "total_length": 0.080}
    assert not any(p.endswith("/instrument-dimensions") for p in seen)
    assert rec.specimen_meta["dimension_sources"] == {"width": "measured", "thickness": "nominal", "span": "nominal", "total_length": "measured"}
    assert rec.specimen_meta["curve_origin"] == "measured" and rec.specimen_meta["standard"] == "ISO 178"


def test_bending_fetched_hash_is_unchanged_by_specimen_meta():
    """1.3 굽힘 픽스처의 fetched_hash 불변 (specimen_meta 는 해시에 넣지 않는다)."""
    from matobserver.core.hashing import sha256_json

    rec = comp_client(FakeMatNexus()).fetch_run_record(RUN_ID)
    legacy = sha256_json({"test_type_key": "flexural", "channels": rec.channels, "specimen_dimensions": dict(rec.specimen_dimensions)})
    assert rec.fetched_hash == legacy
    mn = FakeMatNexus()
    mn.runs[RUN_ID]["curve_origin"] = "digitized"
    other = comp_client(mn).fetch_run_record(RUN_ID)
    assert other.fetched_hash == rec.fetched_hash and other.specimen_meta["curve_origin"] == "digitized"


def test_dimension_source_is_configurable_per_test_type():
    # 압축도 `specimen` 으로 바꿀 수 있다(시편 값: height 공칭, diameter 실측, 두께는 from_material 이라 값 칸 없음)
    rec = comp_client(FakeMatNexus(), sources={"compression": "specimen"}).fetch_run_record(COMP_RUN_ID)
    assert rec.specimen_dimensions == {"height": 0.018, "diameter": 0.012}
    assert rec.specimen_meta["dimension_sources"] == {"height": "nominal", "diameter": "measured"}
    # 모르는 값·설정 없음은 1.3 동작(specimen)
    assert comp_client(FakeMatNexus(), sources={"compression": "bogus"}).dimension_source_for("compression") == "specimen"
    assert comp_client(FakeMatNexus(), sources={}).dimension_source_for("flexural") == "specimen"


def test_from_config_reads_dimension_source_keys(tmp_path):
    c = MatNexusClient.from_config(make_config(tmp_path))
    assert c.dimension_sources == {"flexural": "specimen", "compression": "run_effective"}
    c2 = MatNexusClient.from_config(make_config(tmp_path, **{"testspec.compression.dimension_source": "specimen"}))
    assert c2.dimension_source_for("compression") == "specimen"


def test_compression_requests_use_v1352_endpoints():
    seen: list[str] = []
    comp_client(FakeMatNexus(), seen=seen).fetch_run_record(COMP_RUN_ID)
    assert f"/api/test-runs/{COMP_RUN_ID}/instrument-dimensions" in seen and f"/api/specimens/{COMP_SPECIMEN_ID}/dimensions" in seen


def test_compression_curve_origin_non_measured_is_recorded():
    mn = FakeMatNexus()
    mn.runs[COMP_RUN_ID]["curve_origin"] = "digitized"
    assert comp_client(mn).fetch_run_record(COMP_RUN_ID).specimen_meta["curve_origin"] == "digitized"
    del mn.runs[COMP_RUN_ID]["curve_origin"]
    assert comp_client(mn).fetch_run_record(COMP_RUN_ID).specimen_meta["curve_origin"] == "measured"


# ---------------------------------------------------------------- (1.8 계약 명시) B-37: row_count 없는 /curve 응답 (api.md §4.5.1)
def _curve_without_row_count(n: int, x: str) -> dict:
    """구버전 MatNexus 모양: `row_count`·`returned` 없는 응답(점 n개)."""
    pts = [[i * 1e-6 if x == "displacement" else i * 0.01, 10.0 * i] for i in range(n)]
    return {"x": x, "y": "force", "points": pts}


@pytest.mark.parametrize("n,expected", [(4999, "original"), (5000, "downsampled")])
def test_b37_no_row_count_uses_point_count_against_limit(n, expected):
    """`row_count` 가 없으면 채널 쌍 응답 점 수의 최대 ≥ `curve_max_points`(5000)이면 축약(상한까지 찬 응답은 축약됐을 수 있음)."""
    mn = FakeMatNexus()
    mn.runs[RUN_ID] = dict(mn.runs[RUN_ID], channels=["time", "displacement", "force"])
    mn.curves = {("displacement", "force"): _curve_without_row_count(n, "displacement"),
                 ("time", "force"): _curve_without_row_count(n, "time")}
    rec = client_for(mn).fetch_run_record(RUN_ID, source_fetch="off")
    assert rec.specimen_meta["curve_source"] == expected and rec.specimen_meta["curve_fetch"] == "curve"
    assert len(rec.channels["force"]) == n
    assert not [c for c in mn.calls if c[1].endswith("/source")]


def test_b37_first_pair_with_integer_row_count_decides():
    """여러 채널 쌍이면 정수 `row_count` 가 있는 첫 쌍의 값을 쓴다 — 점 수가 상한이어도 row_count ≤ 상한이면 무손실."""
    mn = FakeMatNexus()
    mn.runs[RUN_ID] = dict(mn.runs[RUN_ID], channels=["time", "displacement", "force"])
    no_rc = _curve_without_row_count(5000, "time")  # 첫 쌍(time): row_count 없음, 점 5000
    with_rc = dict(_curve_without_row_count(5000, "displacement"), row_count=5000, returned=5000)
    over = dict(with_rc, row_count=20000)
    mn.curves = {("time", "force"): no_rc, ("displacement", "force"): with_rc}
    assert client_for(mn).fetch_run_record(RUN_ID).specimen_meta["curve_source"] == "original"
    mn.curves[("displacement", "force")] = over
    assert client_for(mn).fetch_run_record(RUN_ID).specimen_meta["curve_source"] == "downsampled"
    mn.curves[("displacement", "force")] = dict(with_rc, row_count=True)  # bool 은 정수 row_count 가 아니다 -> 점 수 규칙
    assert client_for(mn).fetch_run_record(RUN_ID).specimen_meta["curve_source"] == "downsampled"
