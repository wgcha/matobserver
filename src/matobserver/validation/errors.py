"""검증 실패 예외와 detail 정렬 (api.md §7.1·§4.7)."""

from __future__ import annotations

from typing import Any, Mapping

from ..core import errors as E
from ..core.errors import MatObserverError

#: 코드 -> 검증 순서 단계 (api.md §4.7 ①–⑩). details[] 는 단계 순으로 정렬된다.
#: (1.8) ⑤ 직후 단계는 5 와 6 사이 값으로 둔다 — `FRICTION_VALUE_REQUIRED` 는 ⑤ 실패처럼 뒤 단계를 건너뛰게 하므로 5,
#: 탄성 출처 조건(`ELASTIC_SOURCE_UNAVAILABLE`)은 그 뒤(5.5 — 뒤 단계를 막지 않는다).
STEP_AFTER_5: float = 5.5
_STEP_BY_CODE: dict[str, float] = {}
for _c in (E.SCHEMA_INVALID, E.SCHEMA_VERSION_UNSUPPORTED, E.ELASTIC_WINDOW_INVALID):
    _STEP_BY_CODE[_c] = 1
for _c in (E.TEST_TYPE_UNKNOWN, E.OPTIMIZER_UNKNOWN, E.SOLVER_UNKNOWN, E.MATERIAL_MODEL_UNKNOWN):
    _STEP_BY_CODE[_c] = 2
for _c in (E.RECIPE_NOT_FOUND, E.RECIPE_NOT_ACTIVE, E.RECIPE_RETIRED, E.RECIPE_TEST_TYPE_MISMATCH,
           E.RECIPE_PARAM_UNKNOWN, E.RECIPE_PARAM_OUT_OF_RANGE):
    _STEP_BY_CODE[_c] = 3
for _c in (E.SLOT_UNKNOWN, E.SLOT_UNASSIGNED, E.SLOT_NO_IDENTIFY, E.MODE_A_MULTI_SLOT, E.MODE_B_PLASTIC_UNSUPPORTED,
           E.MODE_B_PLASTIC_SLOTS_EXCEEDED, E.FIXED_SLOT_REFERENCE_MISSING, E.POISSON_RATIO_REQUIRED):
    _STEP_BY_CODE[_c] = 4
for _c in (E.TEST_TYPE_UNMAPPED, E.RUN_TEST_TYPE_MISMATCH, E.TEST_VARIANT_UNSUPPORTED, E.RUN_NOT_FOUND, E.RUN_UNREADABLE,
           E.CHANNEL_MISSING, E.DISPLACEMENT_CHANNEL_UNAVAILABLE, E.CHANNEL_UNIT_INVALID, E.INLINE_RUN_INVALID,
           E.SPECIMEN_DIMENSION_MISSING, E.SCALAR_INPUT_INVALID, E.SCALAR_RESPONSE_UNSUPPORTED, E.EXTENSOMETER_INVALID,
           E.GEOMETRY_KIND_AMBIGUOUS,
           # (1.7) ⑤ 시험 데이터 조회에서 판정: inline 점 수 상한(run 을 싣지 않음), MatNexus 원본 /source (api.md §4.5.2)
           E.CURVE_TOO_MANY_POINTS, E.SOURCE_NOT_AVAILABLE, E.SOURCE_FORMAT_UNSUPPORTED, E.SOURCE_FORMAT_MISMATCH,
           E.SOURCE_TOO_LARGE,
           # (1.8) ⑤ 직후 압축 μ 해석 — ⑤ 실패와 같이 뒤 단계(탄성 출처 조건·⑥–⑩)를 건너뛴다 (api.md §4.7)
           E.FRICTION_VALUE_REQUIRED):
    _STEP_BY_CODE[_c] = 5
_STEP_BY_CODE[E.ELASTIC_SOURCE_UNAVAILABLE] = STEP_AFTER_5
for _c in (E.CURVE_TOO_FEW_POINTS, E.CURVE_NOT_MONOTONIC, E.CURVE_NO_CONTACT, E.CURVE_NO_ELASTIC_REGION):
    _STEP_BY_CODE[_c] = 6
for _c in (E.GEOMETRY_KIND_NOT_ALLOWED, E.GEOMETRY_DIMENSION_MISSING, E.GEOMETRY_DIMENSION_INVALID, E.FILE_NOT_FOUND,
           E.STP_UNREADABLE, E.STP_BODY_SLOT_MISMATCH, E.STP_CHECK_FAILED, E.GEOMETRY_SYMMETRY_INCOMPATIBLE):
    _STEP_BY_CODE[_c] = 7
for _c in (E.PARAM_UNKNOWN, E.PARAM_RANGE_INVALID, E.BUDGET_EXCEEDS_LIMIT):
    _STEP_BY_CODE[_c] = 8
for _c in (E.MATERIAL_SOLVER_INCOMPATIBLE, E.SOLVER_ANALYSIS_UNSUPPORTED, E.FRICTION_IDENTIFY_UNSUPPORTED,
           E.EXPLICIT_CHECK_UNAVAILABLE, E.EXPLICIT_CHECK_SECTION_INVALID, E.SOLVER_MODEL_UNSUPPORTED,
           E.MATERIAL_FAMILY_UNSUPPORTED, E.FRICTION_SHARE_INVALID, E.COMPLIANCE_IDENTIFY_UNSUPPORTED,
           E.ELASTIC_METHOD_UNSUPPORTED):  # (1.8) 명시 direct 적용 조건 — 엔진 preflight Issue (api.md §4.7)
    _STEP_BY_CODE[_c] = 9
_STEP_BY_CODE[E.IDENTIFIABILITY_UNDERDETERMINED] = 10


def step_of(code: str) -> float:
    """알 수 없는 코드(플러그인이 새로 낸 코드)는 9단계(조합)로 본다. (1.8) ⑤ 직후 코드는 5.5."""
    return _STEP_BY_CODE.get(code, 9)


class ValidationFailed(MatObserverError):
    """잡 생성 검증 실패 -> 400 VALIDATION_FAILED, `details[]` 에 사유 전부."""

    code = E.VALIDATION_FAILED

    def __init__(self, details: list[dict[str, Any]]) -> None:
        super().__init__(f"요청 검증 실패 {len(details)}건")
        self.details = details


#: (1.7) `details[].context` 를 싣는 코드 (api.md §7.1·§7.4 — 1.6 코드는 context 가 없다). (1.8) 400 4종도 context 가 있다
CONTEXT_CODES: frozenset[str] = frozenset({E.CURVE_TOO_MANY_POINTS}) | E.SOURCE_CONTENT_CODES | E.VALIDATION_CODES_1_8
#: 최상위 필드라 context 에 다시 넣지 않는 키 (api.md §7.1, result.md §4.10)
ROUTING_KEYS: tuple[str, ...] = ("test_key", "run_id", "slot", "param")
#: (1.8) 코드 행이 context 키로 정의한 라우팅 키 — 그 코드만 context 에도 남긴다(api.md §7.4 `ELASTIC_METHOD_UNSUPPORTED`
#: context `{reason, test_key}`, 시험 사유가 아니면 test_key null). 최상위 `test_key` 는 그대로 둔다.
CONTEXT_ROUTING_KEEP: dict[str, tuple[str, ...]] = {E.ELASTIC_METHOD_UNSUPPORTED: ("test_key",)}


def context_of(code: str, ctx: Mapping[str, Any]) -> dict[str, Any]:
    """`details[].context`·경고 context: 라우팅 키를 뺀다(코드 행이 정의한 키는 남긴다)."""
    keep = CONTEXT_ROUTING_KEEP.get(code, ())
    return {k: v for k, v in ctx.items() if k not in ROUTING_KEYS or k in keep}


def make_detail(code: str, message: str, *, field: str | None = None, context: Mapping[str, Any] | None = None,
                **ctx: Any) -> dict[str, Any]:
    d: dict[str, Any] = {"code": code, "message": message}
    if field:
        d["field"] = field
    for k in ROUTING_KEYS:
        if ctx.get(k) is not None:
            d[k] = ctx[k]
    if context is not None:
        d["context"] = context_of(code, context)
    return d


def sort_details(details: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """단계 순(안정 정렬)으로 정렬."""
    return [dict(d) for d in sorted(details, key=lambda d: step_of(d["code"]))]
