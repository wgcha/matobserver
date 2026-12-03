"""MatNexus 읽기 전용 HTTP 클라이언트 (api.md §2·A-5, result.md §7.1).

MatNexus 는 수정하지 않는다. 쓰는 엔드포인트(openapi.json 기준):

* `GET /api/test-runs/{run_id}` -> `TestRunDetailOut` (status, parse_error, channels[], conditions, instrument,
  specimen_id, material_id, source_sha256, test_type_key)
* `GET /api/test-runs/{run_id}/curve?x=&y=&max_points=` -> `CurvePointsOut` (`points` [[x, y]], LTTB 축약, max_points ≤ 5000)
* `GET /api/specimens/{specimen_id}/dimensions` -> `SpecimenSizesOut` (`fields[]` 의 measured ?? nominal, SI, (1.4) `cross_section`·`area`·`standard`)
* (1.4, v1.352) `GET /api/test-runs/{run_id}/instrument-dimensions` -> `InstrumentDimensionsOut` (`items[]` 의 `run_m`·`source`: 그 시험의 실효 치수)

치수 출처(api.md §4.5.1, 시험 종류별): `specimen`(굽힘 기본, 1.3 동작) = `fields[].measured ?? nominal`, `run_effective`(압축 기본) = `instrument-dimensions`
의 `run_m`(`source = material`(재료 스펙 두께)인 치수는 넣지 않는다). `RunRecord.specimen_meta` 는 `fetched_hash` 에 들어가지 않는다.

실패 분류: 404 -> `RunNotFound`(400 `RUN_NOT_FOUND`), 파싱 안 된 run -> `RunUnreadable`(400 `RUN_UNREADABLE`),
네트워크·타임아웃·5xx·401/403 -> `UpstreamUnavailable`(502 `UPSTREAM_UNAVAILABLE`).

곡선 채널은 `(채널, force)` 쌍으로 가져온다. LTTB 축약은 쌍마다 달라 길이가 `max_points` 를 넘는 곡선에서는 채널 간 표본이 어긋날 수 있다.
힘 배열이 첫 쌍과 같지 않은 채널은 버리고 `conditions["_dropped_channels"]` 에 기록한다 (행 수 ≤ `matnexus.curve_max_points` 면 무손실).

(1.7, api.md §4.5.1·§4.5.2) `/curve` 응답 `row_count`(축약 전 원본 행 수) ≤ `curve_max_points` 면 무손실(`curve_source = original`),
넘으면 축약(`downsampled`). 축약이고 `source_fetch` 가 `auto`·`require` 면 원본 파일 `GET /api/test-runs/{id}/source` 를 받아
(`matnexus.source.*` — 크기 사전·받는 중 검사, sha256 대조, 표 읽기, `/curve` 값 대조) 채널을 원본 행으로 바꾼다(`curve_fetch = source`).
원본 내용 실패는 `require` 면 `SourceContentError`(400), `auto` 면 `/curve` 로 대체하고 `specimen_meta.source_fallback` 에 사유를 남긴다.
전송 실패(연결·시간 초과·끊김·5xx)는 `require` 면 `UpstreamUnavailable`(502), `auto` 면 대체(사용자 결정 E1). `/source` 401/403 은 모드 무관 502.

(1.7 규칙, 1.8 계약 명시 — api.md §4.5.1) `/curve` 응답에 정수 `row_count` 가 없으면(구버전 MatNexus 등) 채널 쌍 응답 점 수의 최대가
`curve_max_points` 이상이면 축약으로 본다(상한까지 찬 응답은 축약됐을 수 있으므로). 여러 쌍이면 정수 `row_count` 가 있는 첫 쌍의 값.

(1.8, api.md §4.5.3) `fetch_run_record(..., elastic_reference=)`: MatNexus 채택 탄성률·선언 물성 조회 — `GET /api/processing/results
?test_run_id=`(run 상세 `adopted_result_id` 가 null 이면 부르지 않음)·`GET /api/processing/inputs?test_run_id=`, 추출·출처 조건은
`matnexus.elastic_reference`. 결과는 `specimen_meta["matnexus_elastic"]`(fetched_hash 밖). 조회 실패(연결·시간 초과·4xx·5xx)는
`status`·`declared_status` = `failed` 로 남기고 진행 — 단 `require`(요청 `elastic.source = matnexus_adopted`)에서 처리 결과 조회의 전송 실패
(연결·시간 초과·5xx)와 401/403 은 `UpstreamUnavailable`(502, §7.2). 처리 결과가 없거나 채택 불가(404·그 밖 4xx·채택 원소 없음)는
`status: failed`·`none` 그대로 두고 출처 조건 ② `not_adopted` 가 된다. 처리 입력 조회 실패는 모드와 무관하게 `declared_status: failed`. (1.8, §4.5.1) `material_family(material_id)`: `GET /api/materials/{id}` 의 `family`
(압축 μ 권장값의 재료군, 404 면 None, 그 밖 실패 502).
"""

from __future__ import annotations

import hashlib
import time
from typing import Any, Callable, Mapping, Sequence

import httpx
import numpy as np

from ..core import errors as E
from ..core.config import Config
from ..core.errors import MatObserverError
from ..core.hashing import sha256_json
from ..core.types import RunRecord
from . import elastic_reference as ER
from .source import (CURVE_DOWNSAMPLED, CURVE_FETCH_CURVE, CURVE_FETCH_SOURCE, CURVE_ORIGINAL, CurvePair, SourceContentError,
                     SourceOptions, SourceTransportError, match_source_channels, normalized_sha256, not_available,
                     read_source_table, too_large_bytes)

READY_STATUSES = frozenset({"parsed", "imported"})
FORCE = "force"
#: 치수 출처 값
SOURCE_SPECIMEN = "specimen"
SOURCE_RUN_EFFECTIVE = "run_effective"
DIMENSION_SOURCES = (SOURCE_SPECIMEN, SOURCE_RUN_EFFECTIVE)
#: MatNexus `test_type_key` -> 설정 키(`testspec.<name>.dimension_source`)의 `<name>`
DIMENSION_SOURCE_CONFIG_NAME = {"flexural": "bending", "compression": "compression"}
#: 설정 키가 없는 시험 종류의 기본(1.3 동작)
DEFAULT_DIMENSION_SOURCE = SOURCE_SPECIMEN


class UpstreamUnavailable(MatObserverError):
    code = E.UPSTREAM_UNAVAILABLE


class RunNotFound(MatObserverError):
    code = E.RUN_NOT_FOUND


class RunUnreadable(MatObserverError):
    code = E.RUN_UNREADABLE


class _Transport(Exception):
    """(1.8) 대조값 조회의 전송 실패(연결·시간 초과·5xx) — `require` 면 502, 그 밖은 `status: failed`."""


#: (1.8) `fetch_run_record(elastic_reference=)` 값 — None = 조회·기록 없음(1.7 동작, 모드 B·대조값 대상 밖)
ELASTIC_REFERENCE_MODES = ("disabled", "record", "require")


class MatNexusClient:
    def __init__(
        self,
        base_url: str | None,
        token: str | None,
        timeout_s: float = 30.0,
        curve_max_points: int = 5000,
        *,
        transport: httpx.BaseTransport | None = None,
        client: httpx.Client | None = None,
        dimension_sources: Mapping[str, str] | None = None,
        source_options: SourceOptions | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.base_url = (base_url or "").rstrip("/")
        self.token = token
        self.timeout_s = float(timeout_s)
        self.curve_max_points = int(curve_max_points)
        self._client = client
        self._transport = transport
        #: MatNexus test_type_key -> "specimen" | "run_effective". 없는 키는 `specimen`(1.3 동작).
        self.dimension_sources: dict[str, str] = dict(dimension_sources or {})
        #: (1.7) `/source` 조회 설정 (`matnexus.source_max_bytes`·`source_max_points`·`source_timeout_s`·`source_match_rel_tol`)
        self.source_options = source_options or SourceOptions()
        self._mono = monotonic

    @classmethod
    def from_config(cls, config: Config, *, transport: httpx.BaseTransport | None = None) -> "MatNexusClient":
        # 토큰이 `env:VAR` 참조인데 환경변수가 없으면 ConfigError 가 나므로, 호출 시점(요청 처리)이 아니라 여기서 풀지 않고 지연한다.
        try:
            token = config.secret("matnexus.token")
        except Exception:
            token = None
        sources: dict[str, str] = {}
        for tt_key, name in DIMENSION_SOURCE_CONFIG_NAME.items():
            try:
                sources[tt_key] = str(config.get(f"testspec.{name}.dimension_source"))
            except Exception:  # noqa: BLE001 - 키가 없는 설정(구버전)은 기본값
                pass
        opts = SourceOptions(max_bytes=int(config.get("matnexus.source_max_bytes")),
                             max_points=int(config.get("matnexus.source_max_points")),
                             timeout_s=float(config.get("matnexus.source_timeout_s")),
                             rel_tol=float(config.get("matnexus.source_match_rel_tol")))
        return cls(config.get("matnexus.base_url"), token, config.get("matnexus.timeout_s"),
                   config.get("matnexus.curve_max_points"), transport=transport, dimension_sources=sources, source_options=opts)

    # ------------------------------------------------------------------ HTTP
    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=self.timeout_s, transport=self._transport)
        return self._client

    def _headers(self, accept: str) -> dict[str, str]:
        headers = {"Accept": accept}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _get(self, path: str, params: Mapping[str, Any] | None = None, *, missing_ok: bool = False) -> Any:
        if not self.base_url:
            raise UpstreamUnavailable("matnexus.base_url 이 설정되지 않았습니다.")
        headers = self._headers("application/json")
        try:
            resp = self._http().get(self.base_url + path, params=dict(params or {}), headers=headers, timeout=self.timeout_s)
        except httpx.HTTPError as e:  # 타임아웃·연결 실패 등
            raise UpstreamUnavailable(f"MatNexus 에 연결할 수 없습니다: {type(e).__name__}") from e
        if resp.status_code == 200:
            try:
                return resp.json()
            except ValueError as e:
                raise UpstreamUnavailable("MatNexus 응답이 JSON 이 아닙니다.") from e
        if resp.status_code == 404:
            if missing_ok:
                return None
            raise RunNotFound(path)
        if resp.status_code == 422 and missing_ok:
            return None
        if resp.status_code in (401, 403):
            raise UpstreamUnavailable(f"MatNexus 인증 실패 (HTTP {resp.status_code})")
        if resp.status_code >= 500:
            raise UpstreamUnavailable(f"MatNexus 오류 (HTTP {resp.status_code})")
        raise UpstreamUnavailable(f"MatNexus 가 예상하지 못한 응답을 보냈습니다 (HTTP {resp.status_code})")

    def _try_get(self, path: str, params: Mapping[str, Any] | None = None) -> tuple[int, Any]:
        """(1.8) (HTTP 상태, JSON 본문 | None). 연결·시간 초과·5xx 는 `_Transport`. 4xx 는 상태 그대로 돌려준다(호출자가 판단)."""
        if not self.base_url:
            raise _Transport("matnexus.base_url 이 설정되지 않았습니다.")
        try:
            resp = self._http().get(self.base_url + path, params=dict(params or {}), headers=self._headers("application/json"),
                                    timeout=self.timeout_s)
        except httpx.HTTPError as e:
            raise _Transport(type(e).__name__) from e
        if resp.status_code >= 500:
            raise _Transport(f"HTTP {resp.status_code}")
        if resp.status_code != 200:
            return resp.status_code, None
        try:
            return 200, resp.json()
        except ValueError:
            return 200, None

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    # ------------------------------------------------------------------ 엔드포인트
    def get_run(self, run_id: str) -> dict[str, Any]:
        return self._get(f"/api/test-runs/{run_id}")

    def get_curve(self, run_id: str, x: str, y: str) -> dict[str, Any] | None:
        """(x, y) 채널 쌍. 채널이 없으면 None (MatNexus 422)."""
        return self._get(f"/api/test-runs/{run_id}/curve",
                         {"x": x, "y": y, "max_points": self.curve_max_points}, missing_ok=True)

    def get_source(self, run_id: str) -> bytes:
        """(1.7) 원본 파일 바이트 `GET /api/test-runs/{id}/source` (api.md §4.5.2 4단계).

        스트리밍으로 받으며 누적 바이트가 `source_max_bytes` 를 넘는 순간 끊는다(`SOURCE_TOO_LARGE`), 전체 시간 상한 `source_timeout_s`.
        404 -> `SOURCE_NOT_AVAILABLE`(`http_404`), 401/403·그 밖의 4xx -> `UpstreamUnavailable`(모드 무관 502),
        연결 오류·시간 초과·받는 중 끊김·5xx -> `SourceTransportError`.
        """
        if not self.base_url:
            raise UpstreamUnavailable("matnexus.base_url 이 설정되지 않았습니다.")
        opts = self.source_options
        deadline = self._mono() + float(opts.timeout_s)
        url = self.base_url + f"/api/test-runs/{run_id}/source"
        try:
            with self._http().stream("GET", url, headers=self._headers("application/octet-stream"),
                                     timeout=httpx.Timeout(float(opts.timeout_s))) as resp:
                st = resp.status_code
                if st == 404:
                    raise not_available("http_404")
                if st in (401, 403):
                    raise UpstreamUnavailable(f"MatNexus 인증 실패 (HTTP {st})")
                if st >= 500:
                    raise SourceTransportError("http_5xx", st)
                if st != 200:
                    raise UpstreamUnavailable(f"MatNexus 가 예상하지 못한 응답을 보냈습니다 (HTTP {st})")
                buf = bytearray()
                for chunk in resp.iter_bytes():
                    buf += chunk
                    if len(buf) > opts.max_bytes:
                        raise too_large_bytes(len(buf), opts.max_bytes)
                    if self._mono() > deadline:
                        raise SourceTransportError("timeout")
                return bytes(buf)
        except httpx.TimeoutException as e:
            raise SourceTransportError("timeout") from e
        except httpx.HTTPError as e:  # 연결 실패·받는 중 끊김(프로토콜 오류 포함)
            raise SourceTransportError("connection") from e

    def material_family(self, material_id: str) -> str | None:
        """(1.8) 재료군 라벨 `GET /api/materials/{id}` -> `family`(MatNexus 기준정보 값, 부서마다 표기가 다른 자유 라벨, api.md §4.5.1).
        재료가 없으면(404) None, 연결·시간 초과·5xx·401/403 은 `UpstreamUnavailable`(502)."""
        body = self._get(f"/api/materials/{material_id}", missing_ok=True)
        fam = body.get("family") if isinstance(body, Mapping) else None
        return fam if isinstance(fam, str) else None

    def elastic_reference(self, run_id: str, detail: Mapping[str, Any], *, mode: str,
                          channel_keys: Sequence[str]) -> dict[str, Any]:
        """(1.8) api.md §4.5.3 — `specimen_meta["matnexus_elastic"]` 값. `mode`: `disabled`(호출 0회) | `record` | `require`."""
        if mode not in ELASTIC_REFERENCE_MODES:
            raise ValueError(f"elastic_reference mode {mode!r}")
        kind = ER.kind_of(detail.get("test_type_key"))
        if mode == "disabled":
            return ER.empty_record(kind, ER.DISABLED, ER.DISABLED)
        adopted = detail.get("adopted_result_id")
        if adopted is None:  # 채택 없음: 처리 결과 조회를 하지 않는다
            rec = ER.from_result(kind, None, channel_keys)
        else:
            try:
                st, body = self._try_get("/api/processing/results", {"test_run_id": run_id})
            except _Transport as e:
                if mode == "require":
                    raise UpstreamUnavailable(f"MatNexus 처리 결과 조회 실패: {e}") from e
                st, body = -1, None
            if mode == "require" and st in (401, 403):  # 서버의 MatNexus 자격 문제 — 요청 문제가 아니다(api.md §4.5.3·§7.2)
                raise UpstreamUnavailable(f"MatNexus 처리 결과 조회 인증 실패 (HTTP {st})")
            if st != 200 or not isinstance(body, list):
                rec = ER.from_result(kind, None, channel_keys)
                rec["status"] = ER.FAILED
            else:
                rec = ER.from_result(kind, ER.adopted_element(adopted, body), channel_keys)
        try:  # 선언 물성 — 처리 결과와 독립(실패해도 탄성률 값은 그대로)
            st, body = self._try_get("/api/processing/inputs", {"test_run_id": run_id})
        except _Transport:
            st, body = -1, None
        if st != 200 or not isinstance(body, list):
            rec.update(declared_status=ER.FAILED, declared_poisson_ratio=None, declared_youngs_modulus=None)
        else:
            ds, nu, E_ = ER.declared_of(body)
            rec.update(declared_status=ds, declared_poisson_ratio=nu, declared_youngs_modulus=E_)
        return ER.judged({k: rec.get(k) for k in ER.RECORD_KEYS})

    def get_specimen_sizes(self, specimen_id: str) -> dict[str, Any]:
        """`SpecimenSizesOut` 원본(없으면 빈 매핑)."""
        body = self._get(f"/api/specimens/{specimen_id}/dimensions", missing_ok=True)
        return dict(body) if isinstance(body, dict) else {}

    @staticmethod
    def specimen_dimensions_of(sizes: Mapping[str, Any]) -> tuple[dict[str, float], dict[str, str]]:
        """`fields[]` -> ({key: measured ?? nominal}, {key: "measured"|"nominal"}) (SI)."""
        dims: dict[str, float] = {}
        sources: dict[str, str] = {}
        for f in sizes.get("fields", []) or []:
            v, src = f.get("measured"), "measured"
            if v is None:
                v, src = f.get("nominal"), "nominal"
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                dims[str(f["key"])] = float(v)
                sources[str(f["key"])] = src
        return dims, sources

    def get_specimen_dimensions(self, specimen_id: str) -> dict[str, float]:
        """시편 치수 {key: measured ?? nominal} (SI). 시편·치수가 없으면 빈 매핑."""
        return self.specimen_dimensions_of(self.get_specimen_sizes(specimen_id))[0]

    def get_run_effective_dimensions(self, run_id: str) -> tuple[dict[str, float], dict[str, str]]:
        """(1.4) 그 시험이 실제로 쓰는 치수 ({key: run_m}, {key: source}). `source = material`(재료 스펙 두께)은 넣지 않는다.

        MatNexus 가 엔드포인트를 모르거나(404) 값이 없으면 빈 매핑 — 호출한 쪽이 치수 누락으로 처리한다.
        """
        body = self._get(f"/api/test-runs/{run_id}/instrument-dimensions", missing_ok=True)
        dims: dict[str, float] = {}
        sources: dict[str, str] = {}
        for it in (body or {}).get("items", []) or []:
            v = it.get("run_m")
            src = it.get("source")
            if isinstance(v, bool) or not isinstance(v, (int, float)) or src is None or src == "material":
                continue
            dims[str(it["field"])] = float(v)
            sources[str(it["field"])] = str(src)
        return dims, sources

    def dimension_source_for(self, test_type_key: str) -> str:
        v = self.dimension_sources.get(test_type_key, DEFAULT_DIMENSION_SOURCE)
        return v if v in DIMENSION_SOURCES else DEFAULT_DIMENSION_SOURCE

    # ------------------------------------------------------------------ RunRecord
    @staticmethod
    def channel_keys_of(detail: Mapping[str, Any]) -> list[str]:
        """run 채널 목록: (1.7) `curves[0].channels`(첫 곡선 = 압축·굽힘 파일의 단일 표), 없으면 1.4 `channels`."""
        curves = detail.get("curves") or []
        if curves and isinstance(curves[0], Mapping) and curves[0].get("channels"):
            return [str(c) for c in curves[0]["channels"]]
        return [str(c) for c in (detail.get("channels") or [])]

    def _curve_channels(self, run_id: str, channel_keys: Sequence[str]
                        ) -> tuple[dict[str, np.ndarray], list[str], dict[str, CurvePair], int | None, int]:
        """1.6 `/curve` 경로: (channels, dropped, 쌍별 응답, row_count, 최대 점 수)."""
        channels: dict[str, np.ndarray] = {}
        dropped: list[str] = []
        pairs: dict[str, CurvePair] = {}
        row_count: int | None = None
        n_max = 0

        def take(body: Mapping[str, Any] | None) -> list[Any]:
            nonlocal row_count, n_max
            pts = (body or {}).get("points") or []
            rc = (body or {}).get("row_count")
            if row_count is None and isinstance(rc, int) and not isinstance(rc, bool):
                row_count = int(rc)
            n_max = max(n_max, len(pts))
            return pts

        if FORCE in channel_keys:
            force: np.ndarray | None = None
            for ch in channel_keys:
                if ch == FORCE:
                    continue
                pts = take(self.get_curve(run_id, ch, FORCE))
                if not pts:
                    dropped.append(ch)
                    continue
                cp = CurvePair.from_points(ch, pts)
                pairs[ch] = cp
                xs, ys = cp.xs, cp.ys
                if force is None:
                    force = ys
                    channels[FORCE] = ys
                elif len(ys) != len(force) or not np.array_equal(ys, force):
                    dropped.append(ch)
                    continue
                channels[ch] = xs
            if force is None:  # force 외 채널이 없다: (force, force) 쌍으로 힘만 가져온다
                pts = take(self.get_curve(run_id, FORCE, FORCE))
                if pts:
                    channels[FORCE] = np.asarray(pts, dtype=float)[:, 1]
        return channels, dropped, pairs, row_count, n_max

    def _is_downsampled(self, row_count: int | None, n_points: int) -> bool:
        """(1.7) `/curve` 축약 판정: 응답 `row_count`(축약 전 행 수) > `curve_max_points`. row_count 가 없는 응답은 점 수 = 상한."""
        if row_count is not None:
            return row_count > self.curve_max_points
        return n_points >= self.curve_max_points

    def _source_channels(self, run_id: str, detail: Mapping[str, Any], pairs: Mapping[str, CurvePair], required_x: str | None,
                         channel_keys: Sequence[str], row_count: int | None) -> tuple[dict[str, np.ndarray], list[str]]:
        """api.md §4.5.2 3–7단계. 원본 내용 실패 `SourceContentError`, 전송 실패 `SourceTransportError`."""
        opts = self.source_options
        sb = detail.get("source_bytes")
        if isinstance(sb, int) and not isinstance(sb, bool) and sb > opts.max_bytes:
            raise too_large_bytes(sb, opts.max_bytes)
        fname = detail.get("source_filename")
        if not fname:
            raise not_available("no_source")
        data = self.get_source(run_id)
        want = normalized_sha256(detail.get("source_sha256"))
        if want is not None and hashlib.sha256(data).hexdigest() != want:
            raise not_available("sha256_mismatch")
        table = read_source_table(data, parser_version=detail.get("parser_version"), source_filename=str(fname),
                                  max_points=opts.max_points)
        res = match_source_channels(table, pairs, required_x=required_x, channel_order=channel_keys, rel_tol=opts.rel_tol,
                                    row_count=row_count)
        return res.channels, res.dropped

    def fetch_run_record(self, run_id: str, *, source_fetch: str = "off",
                         select_x: Callable[[Sequence[str]], str | None] | None = None,
                         elastic_reference: str | None = None) -> RunRecord:
        """MatNexus run -> RunRecord.

        (1.7) `source_fetch`: `off`(1.6 동작, 기본) | `auto` | `require` (api.md §4.5.2). `select_x(채널 목록)`: TestSpec 변위 채널
        선택 함수로 필수 x 채널을 정한다(규칙은 TestSpec 소관, ValueError 면 고를 채널이 없음 -> 원본 조회를 하지 않는다 — 그 run 은
        검증 ⑤ 의 채널 사유로 거절된다).
        (1.8) `elastic_reference`: None(조회·기록 없음 — 1.7 동작) | `disabled` | `record` | `require` (api.md §4.5.3, `elastic_reference()`).
        """
        detail = self.get_run(run_id)
        status = detail.get("status")
        if status not in READY_STATUSES:
            why = detail.get("parse_error") or f"status={status}"
            raise RunUnreadable(f"{run_id}: {why}")
        channel_keys = self.channel_keys_of(detail)
        channels, dropped, pairs, row_count, n_max = self._curve_channels(run_id, channel_keys)
        dims: dict[str, float] = {}
        dim_sources: dict[str, str] = {}
        specimen_id = detail.get("specimen_id")
        sizes: dict[str, Any] = {}
        if specimen_id:
            sizes = self.get_specimen_sizes(str(specimen_id))
            dims, dim_sources = self.specimen_dimensions_of(sizes)
        test_type_key = str(detail.get("test_type_key", ""))
        if self.dimension_source_for(test_type_key) == SOURCE_RUN_EFFECTIVE:
            dims, dim_sources = self.get_run_effective_dimensions(run_id)
        area = sizes.get("area")
        downsampled = self._is_downsampled(row_count, n_max)
        meta: dict[str, Any] = {
            "cross_section": sizes.get("cross_section"),
            "area_m2": float(area) if isinstance(area, (int, float)) and not isinstance(area, bool) else None,
            "standard": sizes.get("standard"),
            "curve_origin": detail.get("curve_origin") or "measured",
            "dimension_sources": dim_sources,
            "curve_source": CURVE_DOWNSAMPLED if downsampled else CURVE_ORIGINAL,
            "curve_fetch": CURVE_FETCH_CURVE,
        }
        if downsampled and source_fetch in ("auto", "require"):
            try:
                required_x = select_x(channel_keys) if select_x is not None else None
            except ValueError:
                required_x = None
                select_ok = False
            else:
                select_ok = True
            if select_ok:
                try:
                    channels, dropped = self._source_channels(run_id, detail, pairs, required_x, channel_keys, row_count)
                    meta["curve_source"] = CURVE_ORIGINAL
                    meta["curve_fetch"] = CURVE_FETCH_SOURCE
                except SourceContentError as e:
                    if source_fetch == "require":
                        raise
                    meta["source_fallback"] = {"reason": e.code, **e.context}
                except SourceTransportError as e:
                    if source_fetch == "require":
                        raise UpstreamUnavailable(str(e)) from e
                    meta["source_fallback"] = e.fallback_context()
        if elastic_reference is not None:
            meta["matnexus_elastic"] = self.elastic_reference(run_id, detail, mode=elastic_reference, channel_keys=channel_keys)
        conditions = dict(detail.get("conditions") or {})
        if dropped:
            conditions["_dropped_channels"] = dropped
        material_id = detail.get("material_id")
        return RunRecord(
            run_id=str(detail.get("id", run_id)),
            test_type_key=str(detail.get("test_type_key", "")),
            channels=channels,
            specimen_dimensions=dims,
            conditions=conditions,
            instrument=detail.get("instrument"),
            specimen_id=None if specimen_id is None else str(specimen_id),
            material_id=None if material_id is None else str(material_id),
            source_sha256=detail.get("source_sha256"),
            fetched_hash=sha256_json({"test_type_key": detail.get("test_type_key"), "channels": channels,
                                      "specimen_dimensions": dims}),
            specimen_meta=meta,
        )
