"""InlineRun(MatNexus 밖 시험 데이터, api.md §4.5) -> RunRecord 정규화.

(1.7) `curve_source`(`original`|`downsampled`|생략 = None)는 `specimen_meta.curve_source` 로만 옮긴다(`fetched_hash` 밖, 수치 규칙 무관).
채널당 점 수 상한(`api.inline_max_points`, 400 `CURVE_TOO_MANY_POINTS`)은 검증 ⑤ 가 이 함수를 부르기 전에 판정한다 — 상한 이하 run 은
점을 줄이지 않고 그대로 싣는다(testspec.md §5.5 「재표본은 엔진만」).
"""

from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np

from ..core import errors as E
from ..core.hashing import sha256_json
from ..core.types import RunRecord

#: (1.4) run 스칼라 측정값 키 -> 설명 (testspec.md §13.6). 새 키는 MINOR
SCALAR_KEYS: dict[str, str] = {"barrel_diameter": "m"}
CURVE_ORIGINS = frozenset({"measured", "digitized", "deck_restored", "synthetic"})

#: 채널 키 -> SI 정본 단위 (MatNexus BUILTIN_TEST_TYPES flexural/compression 채널 정의와 같다)
CHANNEL_UNITS: dict[str, str] = {"force": "N", "displacement": "m", "deflection": "m", "time": "s", "strain": "1"}


class InlineRunError(ValueError):
    def __init__(self, code: str, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field


def normalize_inline_run(run: Mapping[str, Any]) -> RunRecord:
    """검증된 InlineRun 매핑 -> RunRecord. 단위는 SI 정본만 허용(`CHANNEL_UNIT_INVALID`), 길이 불일치·비수치는 `INLINE_RUN_INVALID`."""
    key = run["run_key"]
    channels: dict[str, np.ndarray] = {}
    length: int | None = None
    for name, ch in (run.get("channels") or {}).items():
        f = f"channels.{name}"
        if name not in CHANNEL_UNITS:
            raise InlineRunError(E.INLINE_RUN_INVALID, f"알 수 없는 채널 키: {name!r} (허용: {sorted(CHANNEL_UNITS)})", f)
        unit = ch.get("unit")
        if unit != CHANNEL_UNITS[name]:
            raise InlineRunError(E.CHANNEL_UNIT_INVALID, f"채널 {name} 의 단위는 SI 정본 {CHANNEL_UNITS[name]!r} 이어야 합니다: {unit!r}",
                                 f + ".unit")
        vals = ch.get("values")
        if not isinstance(vals, list) or not vals:
            raise InlineRunError(E.INLINE_RUN_INVALID, f"채널 {name} 의 values 가 비어 있습니다.", f + ".values")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in vals):
            raise InlineRunError(E.INLINE_RUN_INVALID, f"채널 {name} 에 유한한 수가 아닌 값이 있습니다.", f + ".values")
        if length is None:
            length = len(vals)
        elif len(vals) != length:
            raise InlineRunError(E.INLINE_RUN_INVALID, "모든 채널의 길이가 같아야 합니다.", f + ".values")
        channels[name] = np.asarray(vals, dtype=float)
    dims: dict[str, float] = {}
    for k, v in (run.get("specimen_dimensions") or {}).items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise InlineRunError(E.INLINE_RUN_INVALID, f"치수 {k} 가 유한한 수가 아닙니다.", f"specimen_dimensions.{k}")
        dims[str(k)] = float(v)
    scalars: dict[str, float] = {}
    for k, v in (run.get("scalars") or {}).items():
        if k not in SCALAR_KEYS:
            raise InlineRunError(E.SCALAR_INPUT_INVALID, f"알 수 없는 스칼라 키: {k!r} (허용: {sorted(SCALAR_KEYS)})", f"scalars.{k}")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not v > 0:
            raise InlineRunError(E.SCALAR_INPUT_INVALID, f"스칼라 {k} 는 0 보다 큰 유한한 수여야 합니다: {v!r}", f"scalars.{k}")
        scalars[str(k)] = float(v)
    in_meta = run.get("specimen_meta") or {}
    meta: dict[str, Any] = {
        "cross_section": in_meta.get("cross_section"),
        "area_m2": None,
        "standard": None,
        "curve_origin": in_meta.get("curve_origin") or "measured",
        "dimension_sources": {k: "request" for k in dims},
        "curve_source": run.get("curve_source"),  # (1.7) inline 은 curve_fetch 키 없음
    }
    hash_body: dict[str, Any] = {"test_type_key": run["test_type_key"], "channels": channels, "specimen_dimensions": dims}
    if scalars:  # 스칼라가 없으면 1.3 해시와 같다
        hash_body["scalars"] = scalars
    return RunRecord(
        run_id=f"inline:{key}",
        test_type_key=run["test_type_key"],
        channels=channels,
        specimen_dimensions=dims,
        conditions=dict(run.get("conditions") or {}),
        instrument=run.get("instrument"),
        specimen_id=run.get("specimen_ref"),
        material_id=None,
        source_sha256=None,
        fetched_hash=sha256_json(hash_body),
        scalars=scalars,
        specimen_meta=meta,
    )
