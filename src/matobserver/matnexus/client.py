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
"""

from __future__ import annotations

from typing import Any, Mapping

import httpx
import numpy as np

from ..core import errors as E
from ..core.config import Config
from ..core.errors import MatObserverError
from ..core.hashing import sha256_json
from ..core.types import RunRecord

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
    ) -> None:
        self.base_url = (base_url or "").rstrip("/")
        self.token = token
        self.timeout_s = float(timeout_s)
        self.curve_max_points = int(curve_max_points)
        self._client = client
        self._transport = transport
        #: MatNexus test_type_key -> "specimen" | "run_effective". 없는 키는 `specimen`(1.3 동작).
        self.dimension_sources: dict[str, str] = dict(dimension_sources or {})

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
        return cls(config.get("matnexus.base_url"), token, config.get("matnexus.timeout_s"),
                   config.get("matnexus.curve_max_points"), transport=transport, dimension_sources=sources)

    # ------------------------------------------------------------------ HTTP
    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=self.timeout_s, transport=self._transport)
        return self._client

    def _get(self, path: str, params: Mapping[str, Any] | None = None, *, missing_ok: bool = False) -> Any:
        if not self.base_url:
            raise UpstreamUnavailable("matnexus.base_url 이 설정되지 않았습니다.")
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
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
    def fetch_run_record(self, run_id: str) -> RunRecord:
        detail = self.get_run(run_id)
        status = detail.get("status")
        if status not in READY_STATUSES:
            why = detail.get("parse_error") or f"status={status}"
            raise RunUnreadable(f"{run_id}: {why}")
        channel_keys = [str(c) for c in (detail.get("channels") or [])]
        channels: dict[str, np.ndarray] = {}
        dropped: list[str] = []
        if FORCE in channel_keys:
            force: np.ndarray | None = None
            for ch in channel_keys:
                if ch == FORCE:
                    continue
                body = self.get_curve(run_id, ch, FORCE)
                pts = (body or {}).get("points") or []
                if not pts:
                    dropped.append(ch)
                    continue
                arr = np.asarray(pts, dtype=float)
                xs, ys = arr[:, 0], arr[:, 1]
                if force is None:
                    force = ys
                    channels[FORCE] = ys
                elif len(ys) != len(force) or not np.array_equal(ys, force):
                    dropped.append(ch)
                    continue
                channels[ch] = xs
            if force is None:  # force 외 채널이 없다: (force, force) 쌍으로 힘만 가져온다
                body = self.get_curve(run_id, FORCE, FORCE)
                pts = (body or {}).get("points") or []
                if pts:
                    channels[FORCE] = np.asarray(pts, dtype=float)[:, 1]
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
        meta: dict[str, Any] = {
            "cross_section": sizes.get("cross_section"),
            "area_m2": float(area) if isinstance(area, (int, float)) and not isinstance(area, bool) else None,
            "standard": sizes.get("standard"),
            "curve_origin": detail.get("curve_origin") or "measured",
            "dimension_sources": dim_sources,
        }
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
