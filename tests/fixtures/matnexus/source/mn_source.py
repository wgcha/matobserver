"""(1.7) MatNexus `/source` 대역 서버 픽스처 (B-40, api.md §4.5.2·testspec.md §5.5, 소유: Impl-Backend).

* 원본 파일(이름 줄 + 단위 줄 + 수치 표, Zwick `.tra` 꼴)을 결정적으로 만들고, **같은 원본**에서 MatNexus 가 공개 API 로 돌려줄
  `TestRunDetailOut`(1.7 필드: `source_filename`·`source_bytes`·`source_sha256`·`parser_version`·`curves[]`)과
  `CurvePointsOut`(`row_count` = 원본 표 행 수, 점 = LTTB 로 고른 원본 행)를 만든다 — 대조가 일관되게 성립한다.
* MatNexus 쪽 정규화 값은 우리 환산(`값 × 배율`)과 다른 연산(`값 / (1/배율)`)으로 만들어 부동소수 차를 일부러 남긴다(허용치 시험).
* LTTB 는 공개 알고리즘(Steinarsson 2013, Largest-Triangle-Three-Buckets)을 이 파일에 따로 구현했다.
* `FakeSourceMatNexus` 는 Backend 의 `FakeMatNexus`(기록 응답) 위에 `/source` 와 원본 run 을 더한 `httpx.MockTransport` 대역이다.
  전송 실패(5xx·시간 초과·받는 중 끊김)·401/403·메타보다 큰 본문을 `source_mode` 로 흉내 낸다.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence

import httpx
import numpy as np

from be_support import FakeMatNexus

HERE = Path(__file__).resolve().parent

SRC_RUN_ID = "6f1c2a3b-0000-4000-8000-00000000a001"  # 굽힘, 원본 2만 행
SRC_SPECIMEN_ID = "5a5a5a5a-0000-4000-8000-000000000001"  # be_support 굽힘 시편 치수 재사용
CMP_SRC_RUN_ID = "6f1c2a3b-0000-4000-8000-00000000a0c1"  # 압축, 원본 + MatNexus 계산 strain 채널
CMP_SPECIMEN_ID = "5a5a5a5a-0000-4000-8000-0000000000c1"
CMP_HEIGHT_M = 0.018

#: MatNexus 쪽 정규화(우리 환산과 다른 연산 — 부동소수 차를 남긴다): 단위 -> 원값 -> SI
MN_TO_SI: dict[str, Callable[[float], float]] = {
    "mm": lambda v: v / 1000.0, "(mm)": lambda v: v / 1000.0, "[mm]": lambda v: v / 1000.0, "MM": lambda v: v / 1000.0,
    "m": lambda v: v, "cm": lambda v: v / 100.0, "µm": lambda v: v / 1e6, "um": lambda v: v / 1e6,
    "N": lambda v: v, "[N]": lambda v: v, "kN": lambda v: v * 1000.0,
    "s": lambda v: v, "sec": lambda v: v, "(sec)": lambda v: v, "ms": lambda v: v / 1000.0, "min": lambda v: v * 60.0,
    "%": lambda v: v / 100.0, "1": lambda v: v, "": lambda v: v, "-": lambda v: v,
}


# ---------------------------------------------------------------------- LTTB (공개 알고리즘)
def lttb_indices(x: np.ndarray, y: np.ndarray, n_out: int) -> list[int]:
    """Largest-Triangle-Three-Buckets: 고른 점의 인덱스(첫·끝 점 포함, 오름차순)."""
    n = len(x)
    if n_out >= n or n_out < 3:
        return list(range(n))
    every = (n - 2) / (n_out - 2)
    a = 0
    out = [0]
    for i in range(n_out - 2):
        nxt_lo = int(math.floor((i + 1) * every)) + 1
        nxt_hi = min(int(math.floor((i + 2) * every)) + 1, n)
        ax = float(np.mean(x[nxt_lo:nxt_hi])) if nxt_hi > nxt_lo else float(x[-1])
        ay = float(np.mean(y[nxt_lo:nxt_hi])) if nxt_hi > nxt_lo else float(y[-1])
        lo = int(math.floor(i * every)) + 1
        hi = int(math.floor((i + 1) * every)) + 1
        area = np.abs((x[a] - ax) * (y[lo:hi] - y[a]) - (x[a] - x[lo:hi]) * (ay - y[a]))
        a = lo + int(np.argmax(area))
        out.append(a)
    out.append(n - 1)
    return out


# ---------------------------------------------------------------------- 원본 표
@dataclass
class SourceTable:
    """원본 파일의 표(문자열 칸)와 MatNexus 가 그 열을 무엇으로 부르는지."""

    names: list[str]
    units: list[str]
    rows: list[list[str]]  # 수치 칸 문자열("" · "Unknown" = 결측)
    channel_cols: dict[str, int]  # MatNexus 채널 키 -> 열 번호
    summary: list[str] = field(default_factory=lambda: ['"Specimen number",1," "', '"Test speed",5,"mm/min"',
                                                         '"Yield strain","Unknown"'])
    trailer: list[str] = field(default_factory=list)  # 표 뒤 줄(잘린 마지막 줄 등)
    delimiter: str = ","

    def text(self) -> str:
        d = self.delimiter
        q = lambda c: f'"{c}"'  # noqa: E731
        lines = list(self.summary)
        lines.append(d.join(q(n) for n in self.names))
        lines.append(d.join(q(u) for u in self.units))
        lines += [d.join(r) for r in self.rows]
        lines += self.trailer
        return "\r\n".join(lines) + "\r\n"

    def mn_column(self, col: int, unit: str | None = None) -> list[float | None]:
        """MatNexus 정규화 SI 값(결측 None). `unit` 을 주면 그 단위로 본다(단위 줄과 다른 「MatNexus 해석」 흉내)."""
        conv = MN_TO_SI[self.units[col] if unit is None else unit]
        out: list[float | None] = []
        for r in self.rows:
            try:
                v = float(r[col])
            except ValueError:
                out.append(None)
                continue
            out.append(conv(v))
        return out


def flexural_table(n: int = 20000, seed: int = 7) -> SourceTable:
    """굽힘 원본(크로스헤드 mm·하중 N·시간 s). 첫 행은 변위·하중 0."""
    rng = np.random.default_rng(seed)
    d = np.linspace(0.0, 8.0, n)  # mm
    f = 300.0 * (1.0 - np.exp(-d / 1.5)) + rng.normal(0.0, 0.4, n)
    f[0] = 0.0
    t = d / (5.0 / 60.0)  # 5 mm/min
    rows = [[format(float(d[i]), ".8g"), format(float(f[i]), ".7g"), format(float(t[i]), ".7g")] for i in range(n)]
    return SourceTable(names=["Standard travel", "Standard force", "Test time"], units=["mm", "N", "s"], rows=rows,
                       channel_cols={"displacement": 0, "force": 1, "time": 2})


def compression_table(n: int = 12000, seed: int = 11) -> SourceTable:
    """압축 원본(크로스헤드 mm·하중 kN·시간 s). strain 열은 없다(MatNexus 가 계산해 만든 채널)."""
    rng = np.random.default_rng(seed)
    d = np.linspace(0.0, 3.0, n)
    f = 20.0 * (1.0 - np.exp(-d / 0.4)) + rng.normal(0.0, 0.01, n)
    f[0] = 0.0
    t = d / (1.0 / 60.0)
    rows = [[format(float(d[i]), ".8g"), format(float(f[i]), ".7g"), format(float(t[i]), ".7g")] for i in range(n)]
    return SourceTable(names=["Standard travel", "Standard force", "Test time"], units=["mm", "kN", "s"], rows=rows,
                       channel_cols={"displacement": 0, "force": 1, "time": 2})


# ---------------------------------------------------------------------- MatNexus 응답
def curve_body(xs: Sequence[float | None], ys: Sequence[float | None], *, x: str, y: str, row_count: int,
               max_points: int) -> dict[str, Any]:
    """`CurvePointsOut`: 결측 행을 뺀 뒤 행 수가 max_points 를 넘으면 LTTB (점은 원본 행 중에서)."""
    pts = [(float(a), float(b)) for a, b in zip(xs, ys) if a is not None and b is not None]
    if len(pts) > max_points:
        arr = np.asarray(pts)
        pts = [pts[i] for i in lttb_indices(arr[:, 0], arr[:, 1], max_points)]
    return {"x": x, "y": y, "row_count": int(row_count), "returned": len(pts), "points": [list(p) for p in pts]}


def run_detail(run_id: str, *, test_type_key: str, channels: Sequence[str], data: bytes | None, row_count: int,
               specimen_id: str, filename: str | None = "spec01.tra", parser_version: str | None = "zwick_tra:1",
               sha256: str | None | bool = True, source_bytes: int | None | bool = True) -> dict[str, Any]:
    """`TestRunDetailOut`(기록 형식, 1.7 필드 포함). `sha256`/`source_bytes` = True 면 data 에서 계산."""
    base = json.loads((HERE / "run_detail_template.json").read_text(encoding="utf-8"))
    base.update({"id": run_id, "test_type_key": test_type_key, "channels": list(channels), "specimen_id": specimen_id,
                 "source_filename": filename, "parser_version": parser_version,
                 "source_sha256": (hashlib.sha256(data).hexdigest() if data is not None else None) if sha256 is True else sha256,
                 "source_bytes": (len(data) if data is not None else None) if source_bytes is True else source_bytes})
    cv = dict(base["curves"][0])
    cv.update({"row_count": int(row_count), "channels": list(channels)})
    base["curves"] = [cv]
    return base


@dataclass
class SourceRun:
    run_id: str
    detail: dict[str, Any]
    data: bytes
    curves: dict[str, dict[str, Any]]  # x 채널 -> CurvePointsOut (y = force)


def build_run(run_id: str, table: SourceTable, *, test_type_key: str = "flexural", specimen_id: str = SRC_SPECIMEN_ID,
              max_points: int = 5000, encoding: str = "utf-8", extra_channels: Mapping[str, list[float | None]] | None = None,
              mn_units: Mapping[str, str] | None = None, mn_row_count: int | None = None, data: bytes | None = None,
              **detail_kw: Any) -> SourceRun:
    """같은 원본 표에서 원본 바이트·run 메타·`/curve` 응답을 만든다.

    `extra_channels`: 원본 열이 없는 MatNexus 계산 채널(예: 압축 strain) -> 행별 SI 값. `mn_units`: MatNexus 가 그 채널을 단위 줄과
    다르게 해석했다고 둘 때(대조 실패 시험용). `mn_row_count`: MatNexus row_count 를 따로 줄 때. `data`: 원본 바이트를 직접 줄 때.
    """
    raw = data if data is not None else table.text().encode(encoding)
    n = len(table.rows) if mn_row_count is None else mn_row_count
    cols = {ch: table.mn_column(c, (mn_units or {}).get(ch)) for ch, c in table.channel_cols.items()}
    cols.update(extra_channels or {})
    channels = [c for c in ("time", "displacement", "deflection", "strain") if c in cols] + ["force"]
    curves = {ch: curve_body(cols[ch], cols["force"], x=ch, y="force", row_count=n, max_points=max_points)
              for ch in channels if ch != "force"}
    detail = run_detail(run_id, test_type_key=test_type_key, channels=channels, data=raw, row_count=n, specimen_id=specimen_id,
                        **detail_kw)
    return SourceRun(run_id=run_id, detail=detail, data=raw, curves=curves)


def compression_run(run_id: str = CMP_SRC_RUN_ID, table: SourceTable | None = None, **kw: Any) -> SourceRun:
    """압축 원본 run: MatNexus 가 변위/높이로 계산한 strain 채널을 함께 낸다(원본 파일에는 strain 열이 없다)."""
    table = table or compression_table()
    disp = table.mn_column(table.channel_cols["displacement"])
    strain = [None if v is None else v / CMP_HEIGHT_M for v in disp]
    return build_run(run_id, table, test_type_key="compression", specimen_id=CMP_SPECIMEN_ID, extra_channels={"strain": strain}, **kw)


def xlsx_bytes() -> bytes:
    """결정적 최소 xlsx(zip, 압축 없음, 고정 시각)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
        for name, body in (("[Content_Types].xml", '<?xml version="1.0"?><Types/>'),
                           ("xl/worksheets/sheet1.xml", '<worksheet><sheetData><row r="1"><c r="A1"><v>1.5</v></c></row></sheetData></worksheet>')):
            zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            zf.writestr(zi, body)
    return buf.getvalue()


# ---------------------------------------------------------------------- 대역 서버
class _ChunkStream(httpx.SyncByteStream):
    """조각 단위 본문. `fail_after` 조각 뒤 연결 끊김(httpx.ReadError)."""

    def __init__(self, data: bytes, chunk: int, fail_after: int | None = None, counter: list[int] | None = None) -> None:
        self.data, self.chunk, self.fail_after = data, chunk, fail_after
        self.counter = counter if counter is not None else []

    def __iter__(self) -> Iterator[bytes]:
        for k, i in enumerate(range(0, len(self.data), self.chunk)):
            if self.fail_after is not None and k >= self.fail_after:
                raise httpx.ReadError("connection reset by peer")
            self.counter.append(k)
            yield self.data[i:i + self.chunk]


class FakeSourceMatNexus(FakeMatNexus):
    """`FakeMatNexus` + 원본 run(`source_runs`)·`/source`.

    `source_mode`: None(정상) | "404" | "500" | "503" | "timeout" | "cut"(받는 중 끊김) | "401" | "403" | "oversize"(메타보다 큰 본문).
    `curve_mode`: None | "5xx" — `/curve` 만 실패. `source_requests`: `/source` 요청(httpx.Request) 목록.
    """

    def __init__(self, *runs: SourceRun) -> None:
        super().__init__()
        self.source_runs: dict[str, SourceRun] = {}
        self.source_mode: str | None = None
        self.curve_mode: str | None = None
        self.source_requests: list[httpx.Request] = []
        self.chunk = 65536
        self.oversize_bytes = 0
        self.streamed: list[int] = []  # 내보낸 조각 번호(받는 중 끊김·상한 시험용)
        for r in runs:
            self.add(r)

    def add(self, run: SourceRun) -> SourceRun:
        self.source_runs[run.run_id] = run
        self.runs[run.run_id] = run.detail
        for ch, body in run.curves.items():
            self.curves[(ch, "force", run.run_id)] = body
        if run.detail.get("test_type_key") == "compression":
            self.instrument_dims[run.run_id] = self.instrument_dims[next(iter(self.instrument_dims))]
        return run

    def source_calls(self) -> list[tuple[str, str]]:
        return [c for c in self.calls if c[1].endswith("/source")]

    def handler(self, request: httpx.Request) -> httpx.Response:
        parts = request.url.path.strip("/").split("/")
        if parts[:2] == ["api", "test-runs"] and len(parts) == 4 and parts[3] == "source":
            self.calls.append((request.method, request.url.path))
            self.source_requests.append(request)
            return self._source(parts[2], request)
        if self.curve_mode == "5xx" and parts[-1:] == ["curve"]:
            self.calls.append((request.method, request.url.path))
            return httpx.Response(503, json={"detail": "curve store down"})
        return super().handler(request)

    def _source(self, run_id: str, request: httpx.Request) -> httpx.Response:
        mode = self.source_mode
        run = self.source_runs.get(run_id)
        if mode == "timeout":
            raise httpx.ReadTimeout("timed out", request=request)
        if mode in ("401", "403"):
            return httpx.Response(int(mode), json={"detail": "SECRET-UPSTREAM-BODY forbidden"})
        if mode in ("500", "503"):  # 500: 메타에는 있는 원본 파일을 저장소에서 못 찾음
            return httpx.Response(int(mode), json={"detail": "SECRET-UPSTREAM-BODY storage missing /srv/matnexus/files/x"})
        if mode == "404" or run is None:
            return httpx.Response(404, json={"code": "MNX-TESTS-0014", "message": "원본 파일이 없습니다."})
        data = run.data
        if mode == "oversize":
            data = data + b"9" * self.oversize_bytes
        fail = 1 if mode == "cut" else None
        headers = {"content-type": "application/octet-stream",
                   "content-disposition": f'attachment; filename="{run.detail.get("source_filename") or "source.dat"}"'}
        return httpx.Response(200, headers=headers, stream=_ChunkStream(data, self.chunk, fail, self.streamed))


__all__ = [n for n in dir() if not n.startswith("_")]
