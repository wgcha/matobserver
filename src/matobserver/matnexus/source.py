"""(1.7) MatNexus 원본 파일 `/source` → 채널 (api.md §4.5.2, testspec.md §5.5).

MatNexus 는 원본 파일 형식을 정하지 않는다(장비 파일을 그대로 보관). 여기서는 계약의 1.7 지원 범위 — 「채널 이름 줄 + 단위 줄 +
수치 표」 구조의 구분자 텍스트 — 만 읽고, 열은 이름이 아니라 같은 run 의 `/curve` 응답과 **값으로** 대응시킨다.

* 표 읽기(`read_source_table`): 인코딩 UTF-8(BOM 허용) → (`parser_version` 이 `zwick_tra:` 로 시작하면 CP1252, 아니면 CP949 → CP1252).
  구분자 쉼표 → 세미콜론 → 탭 중 표 시작(모든 칸이 수인 2칸 이상 줄이 연속 두 줄)을 찾는 첫 구분자. 모든 칸이 공백인 줄은 버린다.
  표 시작 바로 위 줄 = 단위, 그 위 = 이름(칸 수가 표 첫 줄과 같아야 함). 표 본문은 파일 끝까지 칸 수가 같은 줄, 수로 읽히지 않는
  칸은 결측(NaN). 단위는 한 겹 괄호를 벗겨 단위 표로 SI 배율을 정하고, 표에 없는 단위의 열은 대응 후보에서 뺀다.
* 열 대응(`match_source_channels`): 허용치 |u − v| ≤ r·(|v| + S_c), 쌍 대응(`/curve` 점이 순서를 지키며 열 쌍 유효 행의 부분열이고
  첫·끝 점 = 첫·끝 유효 행), 같은 열(모든 행에서 허용치 안·결측 위치 같음 → 번호가 작은 열), 필수 채널 = force + TestSpec 이 고를 x 채널.

오류는 `SourceContentError`(원본 내용: `SOURCE_*` 코드 + 계약 context) 와 `SourceTransportError`(전송 실패: cause) 둘로 나눈다.
메시지에는 MatNexus 주소·응답 본문·서버 경로를 넣지 않는다.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np

from ..core import errors as E
from ..core.errors import MatObserverError

#: 요청 `tests[].source_fetch` / 설정 `matnexus.source_fetch` 값
SOURCE_FETCH_MODES: tuple[str, ...] = ("auto", "require", "off")
#: `specimen_meta.curve_fetch` 값
CURVE_FETCH_SOURCE = "source"
CURVE_FETCH_CURVE = "curve"
#: `specimen_meta.curve_source` 값
CURVE_ORIGINAL = "original"
CURVE_DOWNSAMPLED = "downsampled"

FORCE = "force"
#: 기록용 원본 파일명 길이 상한 (api.md §4.5.2 「기록 필드 가림」)
BASENAME_MAX = 255

# ---------------------------------------------------------------------- 단위 표 (api.md §4.5.2)
#: 대소문자를 무시하는 기호(소문자 키) -> SI 배율
_UNITS_CASELESS: dict[str, float] = {
    "m": 1.0, "cm": 1e-2, "mm": 1e-3,
    "n": 1.0, "kn": 1e3,
    "s": 1.0, "sec": 1.0, "ms": 1e-3, "min": 60.0,
}
#: 표기 그대로만 알아보는 기호 -> SI 배율 (빈 칸·`-`·`1` = 무차원 1)
_UNITS_EXACT: dict[str, float] = {
    "um": 1e-6, "µm": 1e-6, "μm": 1e-6,
    "%": 0.01, "mm/mm": 1.0,
    "": 1.0, "-": 1.0, "1": 1.0,
}
_DELIMITERS: tuple[str, ...] = (",", ";", "\t")
#: 십진 실수(부호·지수, 소수점 `.`). nan·inf·자릿수 밑줄·천 단위 쉼표는 수가 아니다.
_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_LINE_BREAK = re.compile(r"\r\n|\r|\n")


def source_basename(name: Any) -> str | None:
    """원본 파일명의 basename(마지막 `/`·`\\` 뒤, 255자 자름). 업로드 경로 조각을 기록에 남기지 않는다."""
    if name is None:
        return None
    s = str(name)
    base = re.split(r"[\\/]", s)[-1]
    return base[:BASENAME_MAX]


def unit_scale(raw: str) -> float | None:
    """단위 줄 칸 -> SI 배율. 한 겹 괄호 `(mm)`·`[mm]` 를 벗긴다. 단위 표에 없으면 None."""
    s = raw.strip()
    if len(s) >= 2 and ((s[0] == "(" and s[-1] == ")") or (s[0] == "[" and s[-1] == "]")):
        s = s[1:-1].strip()
    if s in _UNITS_EXACT:
        return _UNITS_EXACT[s]
    return _UNITS_CASELESS.get(s.lower())


def is_number(cell: str) -> bool:
    return _NUMBER.fullmatch(cell) is not None


# ---------------------------------------------------------------------- 오류
class SourceContentError(MatObserverError):
    """원본 내용 실패(api.md §4.5.2 3–6단계): `SOURCE_NOT_AVAILABLE`·`SOURCE_FORMAT_UNSUPPORTED`·`SOURCE_FORMAT_MISMATCH`·
    `SOURCE_TOO_LARGE`. `context` 는 §7.4 의 그 코드 context 키 전부."""

    def __init__(self, code: str, context: Mapping[str, Any], message: str) -> None:
        super().__init__(message, code=code)
        self.context: dict[str, Any] = dict(context)
        self.message = message


class SourceTransportError(MatObserverError):
    """`/source` 전송 실패(연결 오류·시간 초과·받는 중 끊김·5xx). `require` 는 502, `auto` 는 `/curve` 대체(사용자 결정 E1)."""

    code = E.UPSTREAM_UNAVAILABLE

    def __init__(self, cause: str, http_status: int | None = None) -> None:
        msg = {"timeout": "MatNexus 원본 파일을 받는 시간이 상한을 넘었습니다.",
               "connection": "MatNexus 원본 파일을 받는 중 연결이 끊겼습니다.",
               "http_5xx": f"MatNexus 가 원본 파일 요청에 서버 오류로 응답했습니다 (HTTP {http_status})."}.get(cause, "MatNexus 원본 파일을 받지 못했습니다.")
        super().__init__(msg)
        self.cause = cause
        self.http_status = http_status

    def fallback_context(self) -> dict[str, Any]:
        """경고 `SOURCE_FETCH_FALLBACK` context: `timeout`·`connection` 은 정확히 {reason, cause}, `http_5xx` 는 + http_status."""
        ctx: dict[str, Any] = {"reason": E.UPSTREAM_UNAVAILABLE, "cause": self.cause}
        if self.cause == "http_5xx" and self.http_status is not None:
            ctx["http_status"] = int(self.http_status)
        return ctx


def not_available(cause: str) -> SourceContentError:
    msg = {"no_source": "MatNexus run 에 원본 파일이 없습니다.",
           "http_404": "MatNexus 에 원본 파일이 없습니다 (404).",
           "sha256_mismatch": "받은 원본 파일의 sha256 이 MatNexus 메타와 다릅니다 (조회 사이에 원본이 교체됨)."}.get(cause, "원본 파일을 쓸 수 없습니다.")
    return SourceContentError(E.SOURCE_NOT_AVAILABLE, {"cause": cause}, msg)


def too_large_bytes(n: int, limit: int) -> SourceContentError:
    return SourceContentError(E.SOURCE_TOO_LARGE, {"cause": "bytes", "bytes": int(n), "limit": int(limit)},
                              f"원본 파일 크기 {int(n)} bytes 가 상한 {int(limit)} bytes 를 넘습니다.")


def _unsupported(cause: str, source_filename: str | None, parser_version: str | None) -> SourceContentError:
    msg = {"encoding": "원본 파일을 텍스트로 읽을 수 없습니다 (UTF-8·CP949·CP1252).",
           "no_table": "원본 파일에서 수치 표(모든 칸이 수인 줄 연속 두 줄)를 찾지 못했습니다.",
           "no_header": "원본 표 위에 채널 이름 줄·단위 줄이 없거나 칸 수가 표와 다릅니다.",
           "units": "원본 표의 단위 줄에서 알아본 단위가 2개 미만입니다."}[cause]
    return SourceContentError(E.SOURCE_FORMAT_UNSUPPORTED,
                              {"cause": cause, "source_filename": source_basename(source_filename), "parser_version": parser_version},
                              msg + " 지원 형식: 이름 줄 + 단위 줄 + 수치 표(api.md §4.5.2).")


def _mismatch(cause: str, channel: str | None, candidates: Sequence[int], rows: int, row_count: int | None) -> SourceContentError:
    msg = {"row_count": f"원본 표 행 수 {rows} 가 MatNexus row_count {row_count} 와 다릅니다.",
           "no_match": f"필수 채널 {channel!r} 에 대응하는 원본 열이 없습니다 (/curve 값 대조).",
           "ambiguous": f"필수 채널 {channel!r} 에 값이 다른 원본 열 {list(candidates)} 이 함께 대응합니다."}[cause]
    return SourceContentError(E.SOURCE_FORMAT_MISMATCH,
                              {"cause": cause, "channel": channel, "candidates": [int(c) for c in candidates], "rows": int(rows),
                               "row_count": None if row_count is None else int(row_count)}, msg)


# ---------------------------------------------------------------------- 설정
@dataclass(frozen=True)
class SourceOptions:
    """`/source` 조회 설정 (`matnexus.source_*`)."""

    max_bytes: int = 52428800
    max_points: int = 200000
    timeout_s: float = 120.0
    rel_tol: float = 1e-6


# ---------------------------------------------------------------------- 표 읽기
@dataclass
class SourceTable:
    names: list[str]
    units: list[str]
    scales: list[float | None]  # None = 단위 표에 없는 단위(대응 후보 아님)
    columns: list[np.ndarray]  # SI 값(알아본 단위), 결측 NaN. 단위 모르는 열은 원값
    rows: int
    delimiter: str
    encoding: str

    def candidate_columns(self) -> list[int]:
        return [i for i, s in enumerate(self.scales) if s is not None]


def decode_source(data: bytes, parser_version: str | None) -> tuple[str, str]:
    """(텍스트, 인코딩 이름). 실패 -> None 대신 UnicodeDecodeError 를 모아 `encoding` 사유로 바꾸는 것은 호출자 몫."""
    order = ["utf-8-sig"]
    if (parser_version or "").startswith("zwick_tra:"):
        order.append("cp1252")
    else:
        order += ["cp949", "cp1252"]
    for enc in order:
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("source", data[:1], 0, 1, "no supported encoding")


def _rows(lines: Sequence[str], delimiter: str) -> list[list[str]]:
    """구분자로 자른 칸(앞뒤 공백·따옴표를 걷음). 모든 칸이 공백인 줄은 버린다."""
    out: list[list[str]] = []
    for raw in csv.reader(lines, delimiter=delimiter):
        cells = [c.strip().strip('"').strip() for c in raw]
        if any(cells):
            out.append(cells)
    return out


def _numeric_row(cells: Sequence[str]) -> bool:
    return len(cells) >= 2 and all(_NUMBER.fullmatch(c) is not None for c in cells)


def _table_start(rows: Sequence[Sequence[str]]) -> int | None:
    prev = False
    for i, cells in enumerate(rows):
        cur = _numeric_row(cells)
        if cur and prev:
            return i - 1
        prev = cur
    return None


def read_source_table(data: bytes, *, parser_version: str | None, source_filename: str | None,
                      max_points: int) -> SourceTable:
    """원본 바이트 -> `SourceTable` (api.md §4.5.2 「지원 범위」). 범위 밖은 `SourceContentError`."""
    try:
        text, enc = decode_source(data, parser_version)
    except UnicodeDecodeError:
        raise _unsupported("encoding", source_filename, parser_version) from None
    lines = _LINE_BREAK.split(text)
    found: tuple[str, list[list[str]], int] | None = None
    for d in _DELIMITERS:
        try:
            rows = _rows(lines, d)
        except csv.Error:  # 칸 크기 상한 초과 등(이진 파일을 텍스트로 읽은 경우) -> 이 구분자로는 표가 없다
            continue
        start = _table_start(rows)
        if start is not None:
            found = (d, rows, start)
            break
    if found is None:
        raise _unsupported("no_table", source_filename, parser_version)
    delimiter, rows, start = found
    width = len(rows[start])
    if start < 2 or len(rows[start - 1]) != width or len(rows[start - 2]) != width:
        raise _unsupported("no_header", source_filename, parser_version)
    names = list(rows[start - 2])
    units = list(rows[start - 1])
    scales = [unit_scale(u) for u in units]
    if sum(s is not None for s in scales) < 2:
        raise _unsupported("units", source_filename, parser_version)
    body = [r for r in rows[start:] if len(r) == width]
    if len(body) > max_points:
        raise SourceContentError(E.SOURCE_TOO_LARGE, {"cause": "rows", "points": len(body), "limit": int(max_points)},
                                 f"원본 표 행 수 {len(body)} 가 상한 {int(max_points)} 을 넘습니다.")
    nan = float("nan")
    columns: list[np.ndarray] = []
    for j in range(width):
        vals = np.fromiter((float(r[j]) if _NUMBER.fullmatch(r[j]) else nan for r in body), dtype=float, count=len(body))
        s = scales[j]
        columns.append(vals * s if s is not None and s != 1.0 else vals)
    return SourceTable(names=names, units=units, scales=scales, columns=columns, rows=len(body), delimiter=delimiter,
                       encoding=enc)


# ---------------------------------------------------------------------- 열 대응 (testspec.md §5.5)
@dataclass(frozen=True)
class CurvePair:
    """`/curve(channel, force)` 응답 점 (MatNexus 정규화 SI)."""

    channel: str
    xs: np.ndarray
    ys: np.ndarray

    @staticmethod
    def from_points(channel: str, points: Sequence[Sequence[float]]) -> "CurvePair":
        arr = np.asarray(points, dtype=float).reshape(-1, 2) if len(points) else np.zeros((0, 2))
        return CurvePair(channel, arr[:, 0], arr[:, 1])


@dataclass
class MatchResult:
    channels: dict[str, np.ndarray]
    dropped: list[str] = field(default_factory=list)
    columns: dict[str, int] = field(default_factory=dict)  # 채널 -> 원본 열 번호(기록·시험용)


def _smax(v: np.ndarray) -> float:
    return float(np.max(np.abs(v))) if v.size else 0.0


def _pair_matches(a: np.ndarray, b: np.ndarray, cp: CurvePair, r: float) -> bool:
    """열 쌍 (a, b) 가 `/curve(c, force)` 에 대응하는가: 점 전부가 순서대로 유효 행의 부분열, 첫·끝 점 = 첫·끝 유효 행."""
    m = cp.xs.size
    if m == 0:
        return False
    valid = ~(np.isnan(a) | np.isnan(b))
    av, bv = a[valid], b[valid]
    n = av.size
    if m > n:
        return False
    tx = r * (np.abs(cp.xs) + _smax(cp.xs))
    ty = r * (np.abs(cp.ys) + _smax(cp.ys))

    def ok(row: int, k: int) -> bool:
        return abs(av[row] - cp.xs[k]) <= tx[k] and abs(bv[row] - cp.ys[k]) <= ty[k]

    if not (ok(0, 0) and ok(n - 1, m - 1)):
        return False
    if m == 1:
        return n == 1
    if m == n:  # 축약 없음: 행마다 같아야 한다
        return bool(np.all(np.abs(av - cp.xs) <= tx) and np.all(np.abs(bv - cp.ys) <= ty))
    order = np.argsort(av, kind="stable")
    sv = av[order]
    lo = np.searchsorted(sv, cp.xs - tx, side="left")
    hi = np.searchsorted(sv, cp.xs + tx, side="right")
    prev = 0
    for k in range(1, m - 1):
        if lo[k] >= hi[k]:
            return False
        cand = order[lo[k]:hi[k]]
        cand = cand[(cand > prev) & (cand < n - 1)]
        if cand.size == 0:
            return False
        cand = cand[np.abs(bv[cand] - cp.ys[k]) <= ty[k]]
        if cand.size == 0:
            return False
        prev = int(cand.min())
    return True


def _same_column(u: np.ndarray, w: np.ndarray, s: float, r: float) -> bool:
    """두 열이 표의 모든 행에서 허용치 안으로 같고 결측 위치가 같다 (testspec.md §5.5 「같은 열」)."""
    nu, nw = np.isnan(u), np.isnan(w)
    if not np.array_equal(nu, nw):
        return False
    k = ~nu
    return bool(np.all(np.abs(u[k] - w[k]) <= r * (np.abs(u[k]) + s)))


def _classes(cols: Sequence[int], table: SourceTable, s: float, r: float) -> list[int]:
    """열 번호 목록 -> 같은 열 묶음의 대표(번호가 가장 작은 열) 목록(오름차순)."""
    reps: list[int] = []
    for c in sorted(set(cols)):
        if not any(_same_column(table.columns[c], table.columns[p], s, r) for p in reps):
            reps.append(c)
    return reps


def match_source_channels(table: SourceTable, pairs: Mapping[str, CurvePair], *, required_x: str | None,
                          channel_order: Sequence[str], rel_tol: float, row_count: int | None) -> MatchResult:
    """원본 열 ↔ 채널 대응 (testspec.md §5.5). 필수 채널 실패는 `SourceContentError(SOURCE_FORMAT_MISMATCH)`.

    `pairs`: `/curve(c, force)` 응답(채널 c 별). `required_x`: TestSpec 이 고를 x 채널(없으면 None — force 만 필수).
    `channel_order`: MatNexus run 채널 목록 순서(비필수 채널·대응 실패 기록 순서).
    """
    rows = table.rows
    if row_count is None or rows != row_count:
        raise _mismatch("row_count", None, [], rows, row_count)
    cand = table.candidate_columns()
    r = float(rel_tol)

    def matches(cp: CurvePair, b_fixed: int | None = None) -> list[tuple[int, int]]:
        out = []
        bs = [b_fixed] if b_fixed is not None else cand
        for b in bs:
            for a in cand:
                if a != b and _pair_matches(table.columns[a], table.columns[b], cp, r):
                    out.append((a, b))
        return out

    anchor: str | None = required_x
    if anchor is not None and anchor not in pairs:
        raise _mismatch("no_match", anchor, [], rows, row_count)
    if anchor is None:  # x 채널이 없으면 force 열은 대응되는 첫 채널 쌍으로 정한다
        anchor = next((c for c in channel_order if c in pairs and c != FORCE and matches(pairs[c])), None)
        if anchor is None:
            raise _mismatch("no_match", FORCE, [], rows, row_count)
    cp = pairs[anchor]
    found = matches(cp)
    if not found:
        raise _mismatch("no_match", anchor, [], rows, row_count)
    a_reps = _classes([a for a, _ in found], table, _smax(cp.xs), r)
    if len(a_reps) > 1:
        raise _mismatch("ambiguous", anchor, a_reps, rows, row_count)
    b_reps = _classes([b for _, b in found], table, _smax(cp.ys), r)
    if len(b_reps) > 1:
        raise _mismatch("ambiguous", FORCE, b_reps, rows, row_count)
    a_col, b_col = a_reps[0], b_reps[0]
    mask = ~(np.isnan(table.columns[a_col]) | np.isnan(table.columns[b_col]))
    out = MatchResult(channels={FORCE: table.columns[b_col][mask].copy(), anchor: table.columns[a_col][mask].copy()},
                      columns={FORCE: b_col, anchor: a_col})
    for ch in channel_order:
        if ch in (FORCE, anchor) or ch in out.channels:
            continue
        cpc = pairs.get(ch)
        if cpc is None:
            out.dropped.append(ch)
            continue
        reps = _classes([a for a, _ in matches(cpc, b_col)], table, _smax(cpc.xs), r)
        if len(reps) != 1:  # 대응 없음·모호 -> 버림(오류 아님)
            out.dropped.append(ch)
            continue
        vals = table.columns[reps[0]][mask]
        if np.isnan(vals).any():  # 필수 채널 쌍의 유효 행에 결측이 있어 채널 길이를 맞출 수 없다
            out.dropped.append(ch)
            continue
        out.channels[ch] = vals.copy()
        out.columns[ch] = reps[0]
    return out


def normalized_sha256(v: Any) -> str | None:
    """`source_sha256` 표기 정규화(소문자 hex, `sha256:` 접두 허용). 없으면 None."""
    if not isinstance(v, str) or not v.strip():
        return None
    s = v.strip().lower()
    return s[len("sha256:"):] if s.startswith("sha256:") else s
