"""(1.8) MatNexus 채택 탄성률·선언 물성 (api.md §4.5.3) — 공개 API 응답에서 값을 뽑고 출처 조건 ①–⑦을 판정한다. I/O 없음.

MatNexus 가 처리 레시피로 낸 탄성률은 사람이 처리 결과를 저장·**채택**해야 생긴다. 채택된 값은 run 시험 종류의 모듈러스 종류
(굽힘 run → `flexural`, 압축 run → `compressive`)로 기록만 하고(비교·경고 없음, 사용자 결정 F2), 요청 `elastic.source =
matnexus_adopted` 일 때만 출처 조건을 만족하면 같은 종류의 외부 E 로 쓴다.

쓰는 응답 필드(공개 API 만): run 상세 `adopted_result_id`·`curves[0].channels`, 처리 결과 원소 `id`·`is_adopted`·`stale`·`recipe_key`·
`recipe_revision`·`steps[].plugin/options`·`scalars[].key/value`·`warnings[]`, 처리 입력 `key`·`value`·`source`.

`RunRecord.specimen_meta["matnexus_elastic"]`(fetched_hash 밖) = api.md §4.5.3 「전달·기록」 키 전부 + 출처 조건 판정
`eligible`·`ineligible_reason`(result.md §4.14 `moduli.<k>.matnexus_adopted.runs[]` 의 같은 이름 칸 — 엔진이 그대로 옮긴다).
"""

from __future__ import annotations

import math
from typing import Any, Final, Mapping, Sequence

#: MatNexus `test_type_key` -> 모듈러스 종류
KIND_BY_TEST_TYPE_KEY: Final[dict[str, str]] = {"flexural": "flexural", "compression": "compressive"}


class _KindSpec:
    def __init__(self, prefix: str, plugin: str, default_method: str) -> None:
        self.prefix, self.plugin, self.default_method = prefix, plugin, default_method


_SPECS: Final[dict[str, _KindSpec]] = {
    "flexural": _KindSpec("flexural_modulus", "flexural.modulus", "chord"),
    "compressive": _KindSpec("compressive_modulus", "compression.modulus", "secant"),
}
#: 압축 변형 원천 단계·옵션 (없으면 MatNexus 기본 `auto` — run 채널에 strain 이 있으면 strain)
_STRAIN_STEP: Final = "compression.engineering"

#: 출처 조건 ④ — 기울기 방법만(현 `chord`·할선 `secant` 제외)
ELIGIBLE_METHODS: Final = frozenset({"regression", "tangent", "stress_window"})
#: 출처 조건 ⑤ — MatNexus 기울기 모듈 최소 점 수
MIN_POINTS: Final = 5

# status (처리 결과 조회 기준) / declared_status (처리 입력 조회 기준)
OK: Final = "ok"
NONE: Final = "none"
NO_MODULUS: Final = "no_modulus"
FAILED: Final = "failed"
DISABLED: Final = "disabled"

#: api.md §4.5.3 「전달·기록」의 키 (값 SI, 없는 값 null)
RECORD_KEYS: Final[tuple[str, ...]] = (
    "status", "declared_status", "result_id", "kind", "value", "method", "strain_from", "strain_to", "points", "r2", "stale",
    "recipe_key", "recipe_revision", "warnings_count", "strain_source", "declared_poisson_ratio", "declared_youngs_modulus",
)
#: 출처 조건 위반 사유 (api.md §4.5.3 ①–⑦, 번호 순)
REASONS: Final[tuple[str, ...]] = ("inline_run", "not_adopted", "stale", "method", "too_few_points", "crosshead_strain",
                                   "no_modulus")


def kind_of(test_type_key: str | None) -> str | None:
    return KIND_BY_TEST_TYPE_KEY.get(str(test_type_key or ""))


def _num(v: Any) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    return f if math.isfinite(f) else None


def _int(v: Any) -> int | None:
    f = _num(v)
    return None if f is None else int(round(f))


def empty_record(kind: str | None, status: str, declared_status: str) -> dict[str, Any]:
    rec: dict[str, Any] = {k: None for k in RECORD_KEYS}
    rec.update(status=status, declared_status=declared_status, kind=kind)
    return judged(rec)


def _step_options(steps: Any, plugin: str) -> Mapping[str, Any] | None:
    for st in steps or []:
        if isinstance(st, Mapping) and st.get("plugin") == plugin:
            opts = st.get("options")
            return opts if isinstance(opts, Mapping) else {}
    return None


def _scalars(items: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for it in items or []:
        if isinstance(it, Mapping) and isinstance(it.get("key"), str):
            out.setdefault(it["key"], it.get("value"))
    return out


def adopted_element(adopted_result_id: Any, results: Sequence[Any]) -> Mapping[str, Any] | None:
    """`adopted_result_id` 와 id 가 같은 원소, 없으면 `is_adopted = true` 원소(run 당 하나)."""
    items = [r for r in results if isinstance(r, Mapping)]
    if adopted_result_id is not None:
        for r in items:
            if str(r.get("id")) == str(adopted_result_id):
                return r
    for r in items:
        if r.get("is_adopted") is True:
            return r
    return None


def from_result(kind: str | None, element: Mapping[str, Any] | None, channel_keys: Sequence[str]) -> dict[str, Any]:
    """채택 결과 원소 하나 -> 처리 결과 쪽 칸(`status` 와 값). 원소가 없으면 `none`, 탄성률 키가 없으면 `no_modulus`.

    값은 run 시험 종류의 키만 읽는다(굽힘 run -> `flexural_modulus*`, 압축 run -> `compressive_modulus*` — 다른 종류 키는 무시)."""
    rec: dict[str, Any] = {k: None for k in RECORD_KEYS if k not in ("declared_status", "declared_poisson_ratio",
                                                                      "declared_youngs_modulus")}
    rec["kind"] = kind
    if element is None or kind not in _SPECS:
        rec["status"] = NONE
        return rec
    spec = _SPECS[kind]
    sc = _scalars(element.get("scalars"))
    opts = _step_options(element.get("steps"), spec.plugin)
    method = (opts or {}).get("method") or spec.default_method
    rec.update(
        result_id=None if element.get("id") is None else str(element["id"]),
        method=str(method),
        stale=bool(element.get("stale", False)),
        recipe_key=element.get("recipe_key"),
        recipe_revision=element.get("recipe_revision"),
        warnings_count=len(element.get("warnings") or []),
        strain_from=_num(sc.get(f"{spec.prefix}_from")),
        strain_to=_num(sc.get(f"{spec.prefix}_to")),
        points=_int(sc.get(f"{spec.prefix}_points")),
        r2=_num(sc.get(f"{spec.prefix}_r2")),
    )
    if kind == "compressive":
        so = _step_options(element.get("steps"), _STRAIN_STEP)
        src = str((so or {}).get("source") or "auto")
        if src == "auto":
            src = "strain" if "strain" in channel_keys else "displacement"
        rec["strain_source"] = src
    if spec.prefix in sc and sc[spec.prefix] is not None:
        v = sc[spec.prefix]
        rec["value"] = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        rec["status"] = OK if rec["value"] is not None else NO_MODULUS
    else:
        rec["status"] = NO_MODULUS
    return rec


def declared_of(inputs: Sequence[Any]) -> tuple[str, float | None, float | None]:
    """처리 입력(`ProcessingScalarOut[]`)에서 `source = declared` 인 선언 ν·E. (declared_status, ν, E)."""
    nu = E = None
    for it in inputs or []:
        if not isinstance(it, Mapping) or it.get("source") != "declared":
            continue
        if it.get("key") == "declared_poisson_ratio" and nu is None:
            nu = _num(it.get("value"))
        elif it.get("key") == "declared_youngs_modulus" and E is None:
            E = _num(it.get("value"))
    return (OK if (nu is not None or E is not None) else NONE), nu, E


def eligibility(rec: Mapping[str, Any] | None, *, inline: bool = False) -> tuple[bool, str | None]:
    """출처 조건 ①–⑦(api.md §4.5.3)을 번호 순으로 보고 첫 위반 사유. (적합, 사유).

    ② 채택 결과가 없거나(`none`) 조회에 실패하면(`failed`) `not_adopted`. 탄성률 키가 없는 채택 결과(`no_modulus`)는 ③④ 뒤
    ⑦ `no_modulus` (점 수·변형 원천은 탄성률이 있을 때만 본다). 조회하지 않은 run(`disabled`)은 사유 없이 부적합."""
    if inline:
        return False, "inline_run"
    if rec is None:
        return False, None
    status = rec.get("status")
    if status == DISABLED:
        return False, None
    if status not in (OK, NO_MODULUS):
        return False, "not_adopted"
    if rec.get("stale"):
        return False, "stale"
    if rec.get("method") not in ELIGIBLE_METHODS:
        return False, "method"
    if status == NO_MODULUS:
        return False, "no_modulus"
    pts = rec.get("points")
    if pts is None or pts < MIN_POINTS:
        return False, "too_few_points"
    if rec.get("kind") == "compressive" and rec.get("strain_source") != "strain":
        return False, "crosshead_strain"
    v = _num(rec.get("value"))
    if v is None or v <= 0:
        return False, "no_modulus"
    return True, None


def judged(rec: dict[str, Any]) -> dict[str, Any]:
    """`eligible`·`ineligible_reason` 을 채운다(MatNexus run — inline run 은 matnexus_elastic 이 없다)."""
    ok, why = eligibility(rec)
    rec["eligible"], rec["ineligible_reason"] = ok, why
    return rec


def source_context(rec: Mapping[str, Any] | None, reason: str) -> dict[str, Any]:
    """400 `ELASTIC_SOURCE_UNAVAILABLE` context `{reason, result_id, method, points, strain_source}`(해당 없는 키는 null)."""
    r = rec or {}
    return {"reason": reason, "result_id": r.get("result_id"), "method": r.get("method"), "points": r.get("points"),
            "strain_source": r.get("strain_source")}
