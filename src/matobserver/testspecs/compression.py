"""압축 TestSpec `compression` (testspec.md §13, plugins.md §4.5, 2차 1.4).

TestSpec은 응답 정의와 데이터 매핑만 맡는다. 정렬·재샘플링·목적함수는 엔진 공통 기능이다(엔진 모듈 import 없음).

옵션(레지스트리 defaults ← 엔진 주입): 설정 `testspec.compression.*` 같은 이름 키, `toe_fit_lo`·`toe_fit_hi`·`elastic_dev_tol`,
`t_end_s`·`loading_velocity_m_s`, 그리고 (계약 해석) 엔진이 시험마다 주입하는 `test_input`(요청 TestInput 해석값:
geometry·friction·extensometer·compliance·displacement_channel·job_tests·all_identify_E_fixed). `map_run`·`responses` 시그니처에
요청 값이 없으므로(신율계 게이지 길이, 요청 형상 치수, 배럴링 활성 조건) 시험별 인스턴스가 이 값을 쓴다.

상태: 엔진 호출 순서(validate → map_run(run별) → responses → param_space → param_targets)에서 `map_run`이 본 run 스칼라를
기억해 `responses`의 배럴링 활성 조건에 쓰고, `param_targets`는 직전 `param_space`가 낸 변수만 가리킨다(T8 일치). 입력이 같으면
결과가 같다(결정적).

(1.7) 변위 채널 선택 규칙(testspec.md §13.3)은 모듈 함수 `select_displacement_channel`로 공개한다 — `map_run`과 Backend의
MatNexus `/source` 필수 채널 판정(api.md §4.5.2 6단계)이 같은 함수를 부른다(규칙 복제 금지). 규칙은 1.6 그대로.

(1.8) 탄성 직접 산정(plugins.md §4.5.1, testspec.md §8.9.4): 클래스 속성 `modulus_kind = "compressive"`, 선택 메서드
`elastic_support`(cylinder·box + 크로스헤드·압축계만)·`elastic_conversion`(진응력·로그변형률 σ = F/(A₀λ^(2ν_k)), ε = ln λ,
마찰 보정 K_fric = 1/(1 + c_β·ν·μ·D₀/h₀) — 운동학 선언 `end_friction`일 때만). 창·회귀·결합은 엔진 몫이다.

(1.8) 압축 μ 입력 기본(testspec.md §13.5, api.md §4.6 「압축 μ 해석」): 모듈 함수 `resolve_compression_friction`(순서 1–4)·
`resolve_material_class`(슬롯 값 → MatNexus 재료군 별칭)는 I/O 없는 순수 함수다 — Backend 검증(⑤ 직후)과 엔진 직접 호출이
같은 함수를 부른다(MatNexus 재료군 조회는 호출자가 하고 결과 라벨만 넘긴다). TestSpec 기본(시험별 > 최상위 > TestSpec 기본)은
옵션 `friction_default`(설정 `testspec.compression.friction_default`, 기본 `fixed`) — `identify`면 1.4–1.7처럼 생략 = 식별.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, ClassVar, Iterable, Literal, Mapping, Sequence

import numpy as np

from matobserver.core import errors as E
from matobserver.core.config import (
    MATERIAL_CLASS_ALIASES_DEFAULT,
    MATERIAL_CLASSES,
    SPECS_BY_KEY,
    normalize_material_label,
)
from matobserver.core.types import (
    ElasticConversion,
    ElasticInput,
    ExtractorRef,
    GeometrySpec,
    Issue,
    MeshResult,
    ParamSpace,
    ParamSpec,
    RateInfo,
    ReferencePointRequest,
    ResponseDef,
    ResponseWindow,
    RunRecord,
    TestData,
)

ALLOWED = ("cylinder", "frustum", "box", "layered_box", "stp")
AXISYM_KINDS = ("cylinder", "frustum")
DIM_KEYS = {"cylinder": ("height", "diameter"), "frustum": ("height", "top_diameter", "bottom_diameter"),
            "box": ("height", "width", "thickness"), "layered_box": ("height", "width", "thickness"), "stp": ()}
TOP_LEVEL_DIMS = ("height", "diameter", "top_diameter", "bottom_diameter")
SCALAR_KEYS = ("barrel_diameter",)
BENDING_ONLY_KEYS = ("total_length", "span", "load_span")
#: (1.7) 변위 채널 후보(testspec.md §13.3) — `select_displacement_channel`이 고를 수 있는 x 채널
X_CHANNELS: tuple[str, ...] = ("displacement", "strain")


def select_displacement_channel(channels: Iterable[str], displacement_channel: str | None = "auto", *,
                                prefer_strain: bool = False, extensometer: bool = False,
                                run_id: str | None = None) -> str:
    """(1.7 공개) 압축 변위 채널 선택 규칙(testspec.md §13.3) — 순수 함수, 규칙은 1.6 `map_run` 그대로.

    `channels`: 그 run에서 쓸 수 있는(값이 있는) 채널 이름들. `map_run`은 `RunRecord.channels` 중 길이 > 0인 키를,
    Backend의 `/source` 필수 채널 판정(api.md §4.5.2 6단계)은 MatNexus run 메타의 채널 목록을 넘긴다 — 둘 다 이 함수를
    호출하고 규칙을 복제하지 않는다. `prefer_strain` = 설정 `testspec.compression.prefer_strain`, `extensometer` = 요청
    `tests[].extensometer`가 있는지(있으면 auto는 `strain`).

    반환: 고른 x 채널 이름(`X_CHANNELS` 중 하나). 고를 수 없으면 `ValueError`(메시지 앞머리가 사유 코드 —
    `CHANNEL_MISSING:`(auto인데 후보 없음)·`DISPLACEMENT_CHANNEL_UNAVAILABLE:`(지정 채널 없음·`deflection` 등 압축에 없는 채널)).
    """
    avail = set(channels)
    rid = f"run {run_id}" if run_id is not None else "run"
    has_d = "displacement" in avail
    has_s = "strain" in avail
    sel = displacement_channel or "auto"
    if sel == "auto":
        if extensometer or (prefer_strain and has_s):
            sel = "strain"
        elif has_d:
            sel = "displacement"
        elif has_s:
            sel = "strain"
        else:
            raise ValueError(f"{E.CHANNEL_MISSING}: {rid} has neither displacement nor strain")
    if sel not in X_CHANNELS:
        raise ValueError(f"{E.DISPLACEMENT_CHANNEL_UNAVAILABLE}: compression has no channel {displacement_channel!r}")
    if sel == "displacement" and not has_d or sel == "strain" and not has_s:
        raise ValueError(f"{E.DISPLACEMENT_CHANNEL_UNAVAILABLE}: channel {sel!r} missing in {rid}")
    return sel


def _err(code: str, msg: str, field: str | None = None, **ctx: Any) -> Issue:
    return Issue(code=code, message=msg, severity="error", field=field, context=ctx)


def _warn(code: str, msg: str, field: str | None = None, **ctx: Any) -> Issue:
    return Issue(code=code, message=msg, severity="warning", field=field, context=ctx)


def _fnum(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _extractor(spec: Mapping[str, Any]) -> ExtractorRef:
    spec = dict(spec)
    name = spec.pop("name")
    return ExtractorRef(name=str(name), args=spec)


def _meta(run: RunRecord) -> Mapping[str, Any]:
    return getattr(run, "specimen_meta", None) or {}


def request_dims(geometry_input: Mapping[str, Any] | None) -> dict[str, float]:
    """요청 형상의 치수(box: `dimensions`, cylinder·frustum: 최상위 키) — SI."""
    g = dict(geometry_input or {})
    out: dict[str, float] = {}
    for k, v in dict(g.get("dimensions") or {}).items():
        f = _fnum(v)
        if f is not None:
            out[str(k)] = f
    for k in TOP_LEVEL_DIMS:
        f = _fnum(g.get(k))
        if f is not None:
            out[k] = f
    return out


def area0(kind: str, dims: Mapping[str, float]) -> float | None:
    """초기 하중 단면적 A₀ (frustum은 작은 단면 — 소성이 먼저 시작, §13.10)."""
    if kind == "cylinder" and _fnum(dims.get("diameter")):
        return math.pi * float(dims["diameter"]) ** 2 / 4.0
    if kind == "frustum" and _fnum(dims.get("top_diameter")):
        return math.pi * float(dims["top_diameter"]) ** 2 / 4.0
    if kind in ("box", "layered_box") and _fnum(dims.get("width")) and _fnum(dims.get("thickness")):
        return float(dims["width"]) * float(dims["thickness"])
    return None


def aspect_ratio(kind: str, dims: Mapping[str, float]) -> float | None:
    h = _fnum(dims.get("height"))
    if h is None:
        return None
    if kind == "cylinder" and _fnum(dims.get("diameter")):
        return h / float(dims["diameter"])
    if kind == "frustum" and _fnum(dims.get("bottom_diameter")):
        return h / float(dims["bottom_diameter"])
    if kind in ("box", "layered_box") and _fnum(dims.get("width")) and _fnum(dims.get("thickness")):
        return h / min(float(dims["width"]), float(dims["thickness"]))
    return None


# ======================================================================================
# (1.8) 압축 μ 입력 기본 — μ 해석 순수 함수 (testspec.md §13.5, api.md §4.6 「압축 μ 해석」·§4.5.1·§7.4)
# ======================================================================================
#: 설정 `testspec.compression.friction_default` 선택값(1.8 기본 `fixed`, 1.7 재현 키 10번 `identify`) — 설정 표가 단일 출처
FRICTION_DEFAULTS: tuple[str, ...] = tuple(SPECS_BY_KEY["testspec.compression.friction_default"].choices or ())
#: 권장 μ 기본 표(사용자 결정 2026-12-03 — polymer 0.05·metal 0.3·elastomer 0.4) — 설정 `testspec.compression.mu_recommended` 기본값
MU_RECOMMENDED_DEFAULT: Mapping[str, float] = dict(SPECS_BY_KEY["testspec.compression.mu_recommended"].default)
#: 400 `FRICTION_VALUE_REQUIRED` context `reason`(api.md §7.4)
FRICTION_VALUE_REASONS: tuple[str, ...] = ("no_material_class", "class_conflict", "unmapped_family", "inline_runs")
_CLASS_LABEL_KO = {"polymer": "플라스틱", "metal": "금속", "elastomer": "고무"}


@dataclass(frozen=True)
class MaterialClassResolution:
    """`resolve_material_class` 결과. `material_class`가 있으면 정해진 것, `reason`이 있으면 정할 수 없음(400 사유),
    `needs_family`면 슬롯 값이 없고 MatNexus 재료군 라벨을 아직 받지 않음(Backend는 조회 뒤 다시 부르고, 엔진 직접 호출은
    정할 수 없음으로 본다). 셋 중 정확히 하나."""

    material_class: str | None = None
    class_source: Literal["request", "matnexus_family"] | None = None
    family: str | None = None  # MatNexus 재료군 라벨(받은 그대로) — 유도했을 때만, 또는 `unmapped_family` 사유의 라벨
    reason: str | None = None  # FRICTION_VALUE_REASONS 중 하나
    needs_family: bool = False


@dataclass(frozen=True)
class FrictionResolution:
    """`resolve_compression_friction` 결과(압축 시험 1개).

    `status`:
      * `passthrough` — 해석하지 않는다(순서 1: `identify`·`share_with`, 또는 1.7 재현 설정의 생략·값 없는 `fixed`).
        `friction`은 입력의 유효 friction(시험별 > 최상위, 생략이면 None) 그대로 — TestSpec 기본·레시피 `fric` 규칙이 이어 받는다.
      * `resolved` — 순서 2(요청 값)·3(재료 종류별 권장값). `friction` = `{mode: "fixed", value, source, material_class,
        class_source}`(해석된 요청·`request_hash`에 들어가는 모양, api.md §4.6). 3번이면 `issues`에 경고 `FRICTION_RECOMMENDED_USED`.
      * `needs_family` — 슬롯 `material_class`가 없어 MatNexus 재료군 라벨이 필요한데 `run_families`가 없음(issues 없음).
      * `error` — 순서 4. `issues`에 400 `FRICTION_VALUE_REQUIRED`(context `{reason}`, `unmapped_family`면 `family` 추가).
    엔진 직접 호출(MatNexus 조회 없음)은 `needs_family`·`error`를 `EngineFailure(INTERNAL_ERROR)`로 처리한다(testspec.md §13.5).
    """

    status: Literal["passthrough", "resolved", "needs_family", "error"]
    friction: dict[str, Any] | None
    source: str | None = None  # resolved: "fixed_request" | "recommended_<c>"
    material_class: str | None = None
    class_source: str | None = None
    family: str | None = None
    reason: str | None = None
    issues: tuple[Issue, ...] = field(default_factory=tuple)


def effective_friction(test_friction: Mapping[str, Any] | None,
                       top_friction: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    """시험별 `tests[].friction` > 최상위 `friction`(api.md §4.2). 최상위의 `share_with`는 쓰지 않는다(시험별 전용, §4.6).
    둘 다 없으면 None(TestSpec 기본)."""
    if test_friction is not None:
        return dict(test_friction)
    if top_friction is not None:
        return {k: v for k, v in dict(top_friction).items() if k != "share_with"}
    return None


def friction_mode(friction: Mapping[str, Any] | None, friction_default: str = "fixed") -> str:
    """유효 friction의 방식: `shared`(share_with) | `fixed` | `identify`. `mode`가 없으면 TestSpec 기본 `friction_default`."""
    fr = dict(friction or {})
    if fr.get("share_with") is not None:
        return "shared"
    return str(fr.get("mode") or friction_default)  # mode 가 없거나 null 이면 TestSpec 기본


def _alias_table(aliases: Mapping[str, str] | None) -> dict[str, str]:
    table = MATERIAL_CLASS_ALIASES_DEFAULT if aliases is None else aliases
    return {normalize_material_label(str(k)): str(v) for k, v in table.items()}


def resolve_material_class(slot_classes: Iterable[str | None], *, run_families: Sequence[str | None] | None = None,
                           inline_runs: bool = False,
                           aliases: Mapping[str, str] | None = None) -> MaterialClassResolution:
    """(1.8) 압축 시험의 재료 종류 c(api.md §4.6 「재료 종류 c」, testspec.md §13.5 3번) — 순수 함수.

    1. 슬롯 값: 그 시험이 쓰는 슬롯의 `SlotInput.material_class` 중 **값이 있는 것끼리만** 비교 — 하나 이상이고 모두 같으면 그 값
       (`class_source = request`, 값 없는 슬롯은 무시), 서로 다르면 `class_conflict`(모드 B 다층에서 층마다 다른 종류 포함).
    2. 슬롯 값이 없고 `inline_runs`(그 시험이 inline run) → `inline_runs`.
    3. MatNexus 재료군: `run_families` = 그 시험 MatNexus run마다 `GET /api/materials/{material_id}`의 `family` 라벨(같은 재료는
       호출자가 한 번 받아 나눠 씀). None이면 아직 받지 않음 → `needs_family`. 라벨을 `normalize_material_label`로 정규화해
       `aliases`(설정 `matnexus.material_class_aliases` — 기본 표와 라벨 단위 병합된 값, None이면 기본 표)에서 찾는다.
       모든 run이 같은 종류면 그 값(`class_source = matnexus_family`, `family` = 첫 run 라벨). run 순서대로 처음 만난 빈 라벨 →
       `no_material_class`, 그다음 별칭 밖 라벨 → `unmapped_family`(`family` = 그 라벨), 모두 유도됐지만 종류가 다르면
       `class_conflict`. run이 하나도 없으면 `no_material_class`.
    """
    given = [str(c) for c in slot_classes if c is not None]
    if given:
        kinds = set(given)
        if len(kinds) == 1:
            return MaterialClassResolution(material_class=given[0], class_source="request")
        return MaterialClassResolution(reason="class_conflict")
    if inline_runs:
        return MaterialClassResolution(reason="inline_runs")
    if run_families is None:
        return MaterialClassResolution(needs_family=True)
    labels = list(run_families)
    if not labels:
        return MaterialClassResolution(reason="no_material_class")
    table = _alias_table(aliases)
    for lbl in labels:
        if lbl is None or not str(lbl).strip():
            return MaterialClassResolution(reason="no_material_class")
    derived: list[str] = []
    for lbl in labels:
        c = table.get(normalize_material_label(str(lbl)))
        if c is None:
            return MaterialClassResolution(reason="unmapped_family", family=str(lbl))
        derived.append(c)
    if len(set(derived)) > 1:
        return MaterialClassResolution(reason="class_conflict")
    return MaterialClassResolution(material_class=derived[0], class_source="matnexus_family", family=str(labels[0]))


def _recommended_table(mu_recommended: Mapping[str, float] | None) -> dict[str, float]:
    out = dict(MU_RECOMMENDED_DEFAULT)
    out.update({str(k): float(v) for k, v in dict(mu_recommended or {}).items()})
    return out


def friction_value_required_message(test_key: str | None, mu_recommended: Mapping[str, float] | None = None) -> str:
    """api.md §7.4 `FRICTION_VALUE_REQUIRED` 안내 메시지(예시 μ는 설정 권장값 — 기본이면 계약 문구 그대로)."""
    rec = _recommended_table(mu_recommended)
    ex = ", ".join(f"{_CLASS_LABEL_KO[c]} {rec[c]:g}" for c in MATERIAL_CLASSES if c in rec)
    tk = test_key if test_key is not None else "?"
    return (f"압축 시험 {tk}의 마찰계수 μ를 정할 수 없습니다 — `tests[].friction.value`(예: {ex}) 또는 "
            "`materials.slots[].material_class`(`polymer` | `metal` | `elastomer`)를 입력하세요")


def resolve_compression_friction(test_friction: Mapping[str, Any] | None, top_friction: Mapping[str, Any] | None = None,
                                 *, friction_default: str = "fixed", mu_recommended: Mapping[str, float] | None = None,
                                 slot_classes: Iterable[str | None] = (),
                                 run_families: Sequence[str | None] | None = None, inline_runs: bool = False,
                                 aliases: Mapping[str, str] | None = None, test_key: str | None = None,
                                 field_path: str | None = None) -> FrictionResolution:
    """(1.8) 압축 시험 하나의 μ 해석(testspec.md §13.5 순서 1–4) — I/O 없는 순수 함수(입력이 같으면 결과가 같다).

    인자: `test_friction`·`top_friction` = 요청 `tests[].friction`·최상위 `friction`(시험별 > 최상위). `friction_default` = 설정
    `testspec.compression.friction_default`, `mu_recommended` = 설정 `testspec.compression.mu_recommended`(빠진 종류는 기본 표),
    `slot_classes`·`run_families`·`inline_runs`·`aliases` = `resolve_material_class` 입력(엔진 직접 호출은 `run_families=None`),
    `test_key`·`field_path` = Issue context·field.

    1.8 기본(`fixed`): 1 `share_with`·`identify` → passthrough, 2 `fixed`(또는 `mode` 생략) + `value` → `fixed_request`,
    3 값 없음 + 종류 c → `mu_recommended[c]`·`recommended_<c>`·경고 `FRICTION_RECOMMENDED_USED`(context `{mu, material_class,
    class_source, family}`), 4 종류 미정 → 400 `FRICTION_VALUE_REQUIRED`(context `{reason}`(+ `family`)) 또는 `needs_family`.
    1.7 재현 설정(`identify`): 생략 = 식별(passthrough, friction None), 값 있는 `fixed` = 2번, 값 없는 `fixed` = 해석하지 않음
    (passthrough — 엔진이 1.7처럼 레시피 파라미터 `fric`), 3·4번·재료군 조회 없음.
    """
    if friction_default not in FRICTION_DEFAULTS:
        raise ValueError(f"friction_default must be one of {FRICTION_DEFAULTS}, got {friction_default!r}")
    eff = effective_friction(test_friction, top_friction)
    mode = friction_mode(eff, friction_default)
    if mode in ("shared", "identify"):  # 1번(1.4 규칙 — 선택 기능)
        return FrictionResolution(status="passthrough", friction=eff)
    if mode != "fixed":
        raise ValueError(f"friction.mode must be fixed|identify, got {mode!r}")
    value = (eff or {}).get("value")
    if value is not None:  # 2번(사용자 입력 μ)
        v = float(value)
        if not (math.isfinite(v) and v >= 0):
            raise ValueError(f"friction.value must be a finite number >= 0, got {value!r}")
        return FrictionResolution(status="resolved", source="fixed_request",
                                  friction={"mode": "fixed", "value": v, "source": "fixed_request",
                                            "material_class": None, "class_source": None})
    if friction_default == "identify":  # 1.7 재현 설정: 값 없는 fixed는 1.7 규칙(레시피 fric) 그대로
        return FrictionResolution(status="passthrough", friction=eff)
    mc = resolve_material_class(slot_classes, run_families=run_families, inline_runs=inline_runs, aliases=aliases)
    if mc.needs_family:
        return FrictionResolution(status="needs_family", friction=eff)
    ctx_tk = {"test_key": test_key} if test_key is not None else {}
    if mc.material_class is None:  # 4번
        ctx: dict[str, Any] = {**ctx_tk, "reason": mc.reason}
        if mc.reason == "unmapped_family":
            ctx["family"] = mc.family
        iss = Issue(code=E.FRICTION_VALUE_REQUIRED, message=friction_value_required_message(test_key, mu_recommended),
                    severity="error", field=field_path, context=ctx)
        return FrictionResolution(status="error", friction=eff, reason=mc.reason, family=mc.family, issues=(iss,))
    rec = _recommended_table(mu_recommended)
    c = mc.material_class
    if c not in rec:
        raise ValueError(f"no recommended mu for material_class {c!r} (testspec.compression.mu_recommended)")
    mu = float(rec[c])
    src = f"recommended_{c}"
    warn = Issue(code=E.FRICTION_RECOMMENDED_USED,
                 message=(f"압축 시험 {test_key if test_key is not None else '?'}의 μ가 요청에 없어 재료 종류 {c}의 권장값 "
                          f"{mu:g}을 씁니다 — 실제 μ와 다르면 테이블·압축 E가 편향되니 아는 μ는 `tests[].friction.value`로 "
                          "입력하세요"),
                 severity="warning", field=field_path,
                 context={**ctx_tk, "mu": mu, "material_class": c, "class_source": mc.class_source,
                          "family": mc.family})
    return FrictionResolution(status="resolved", source=src, material_class=c, class_source=mc.class_source,
                              family=mc.family, issues=(warn,),
                              friction={"mode": "fixed", "value": mu, "source": src, "material_class": c,
                                        "class_source": mc.class_source})


# ======================================================================================
# (1.8) 탄성 직접 산정 — 압축 변환·마찰 보정 (testspec.md §8.9.4, plugins.md §4.5.1)
# ======================================================================================
#: 마찰 보정식 검증 범위(testspec.md §8.9.4 `in_range`): h₀/D₀ ∈ [0.5, 2], μ ≤ 0.2, ν ∈ [0.30, 0.45] (양 끝 포함)
FRICTION_CORRECTION_ASPECT: tuple[float, float] = (0.5, 2.0)
FRICTION_CORRECTION_MU_MAX: float = 0.2
FRICTION_CORRECTION_NU: tuple[float, float] = (0.30, 0.45)
#: 직접 산정 지원 형상·변위 원천(testspec.md §8.9.1 (b))
ELASTIC_GEOMETRIES: tuple[str, ...] = ("cylinder", "box")
ELASTIC_SOURCES: tuple[str, ...] = ("crosshead", "compressometer")


def equivalent_diameter(kind: str, dims: Mapping[str, float]) -> float:
    """마찰 보정의 D₀: cylinder = `diameter`, box = 등가 지름 √(4WT/π)(testspec.md §8.9.4 [추정])."""
    if kind == "cylinder":
        return float(dims["diameter"])
    if kind == "box":
        return math.sqrt(4.0 * float(dims["width"]) * float(dims["thickness"]) / math.pi)
    raise ValueError(f"equivalent_diameter: unsupported geometry kind {kind!r}")


def friction_beta(nu: float, mu: float, D0: float, h0: float, c_beta: float = 0.7) -> float:
    """β = c_β·ν·μ·D₀/h₀ (K_fric = 1/(1 + β), testspec.md §8.9.4). μ = 0이면 0."""
    return float(c_beta) * float(nu) * float(mu) * float(D0) / float(h0)


def friction_correction_in_range(aspect_ratio_hd: float, mu: float | None, nu: float) -> bool:
    """보정식 검증 범위 안인가(testspec.md §8.9.4 — h₀/D₀ ∈ [0.5, 2]·μ ≤ 0.2·ν ∈ [0.30, 0.45], 양 끝 포함). μ None은 마찰 없음."""
    lo, hi = FRICTION_CORRECTION_ASPECT
    nlo, nhi = FRICTION_CORRECTION_NU
    ok_mu = mu is None or float(mu) <= FRICTION_CORRECTION_MU_MAX
    return bool(lo <= aspect_ratio_hd <= hi and ok_mu and nlo <= float(nu) <= nhi)


class CompressionTestSpec:
    name: ClassVar[str] = "compression"
    version: ClassVar[str] = "1.1.0"  # (1.8) MINOR: modulus_kind·elastic_support·elastic_conversion, friction 기본 = friction_default
    matnexus_test_type_keys: ClassVar[tuple[str, ...]] = ("compression",)
    load_mode: ClassVar[str] = "uniaxial_compression"
    modulus_kind: ClassVar[str] = "compressive"  # (1.8) plugins.md §4.5.1 — 같은 종류끼리만 E 결합(testspec.md §8.9.9)

    def __init__(self, options: Mapping[str, Any] | None = None) -> None:
        o = dict(options or {})
        self.options = o
        self.prefer_strain = bool(o.get("prefer_strain", False))
        self.min_aspect = float(o.get("min_aspect_ratio", 0.2))
        self.buckling_aspect = float(o.get("buckling_aspect_ratio", 2.5))
        self.frustum_max_deg = float(o.get("frustum_max_half_angle_deg", 30.0))
        self.area_tol = float(o.get("area_check_rel_tol", 0.02))
        self.overtravel = float(o.get("overtravel_ratio", 0.05))
        self.max_nominal_strain = float(o.get("max_nominal_strain", 0.6))
        self.toe_method = str(o.get("toe_method") or "max_slope")
        mb = o.get("mu_bounds") or [0.0, 0.5]
        self.mu_bounds = (float(mb[0]), float(mb[1]))
        self.mu_initial = float(o.get("mu_initial", 0.1))
        self.barrel_weight = float(o.get("barrel_weight", 0.5))
        self.min_eps_p0 = float(o.get("min_eps_p0", 0.01))
        self.flow_points = int(o.get("flow_hint_points", 16))
        self.rate_from_time = bool(o.get("rate_from_time_channel", True))
        cb = o.get("compliance_bounds_m_per_n") or [1e-9, 1e-5]
        self.c_bounds = (float(cb[0]), float(cb[1]))
        self.t_end_s = float(o.get("t_end_s", 1.0))
        self.v_explicit = float(o.get("loading_velocity_m_s", 0.5))
        # (1.8) testspec.md §13.5: friction 생략의 뜻(TestSpec 기본) — fixed(μ 입력 고정, 1.8 기본) | identify(1.7 재현 키 10번)
        self.friction_default = str(o.get("friction_default") or "fixed")
        if self.friction_default not in FRICTION_DEFAULTS:
            raise ValueError(f"friction_default must be one of {FRICTION_DEFAULTS}, got {self.friction_default!r}")
        self.mu_recommended = _recommended_table(o.get("mu_recommended"))
        self.elastic_window = str(o.get("elastic_window") or "max_slope_band")  # (1.8) testspec.md §8.9.6 기본 창
        self.test_input: dict[str, Any] = dict(o.get("test_input") or {})
        self._scalar_runs: dict[str, dict[str, float]] = {}
        self._diam0: dict[str, float] = {}
        self._targets: dict[str, str] = {"mu": "recipe:fric"}

    # ------------------------------------------------------------------ 선언
    def allowed_geometries(self) -> tuple[str, ...]:
        return ALLOWED

    def required_channels(self) -> tuple[tuple[str, ...], ...]:
        return (("force",), ("displacement", "strain"))

    def required_dimensions(self) -> tuple[str, ...]:
        return ("height",)

    def analysis_mode(self, test_input: Mapping[str, Any], data: Sequence[TestData]) -> Literal["quasi_static", "dynamic"]:
        return "quasi_static"

    # ------------------------------------------------------------------ 형상
    def _ti(self, test_input: Mapping[str, Any] | None = None) -> dict[str, Any]:
        out = dict(self.test_input)
        if test_input:
            out.update(dict(test_input))
        return out

    def resolve_geometry_kind(self, geometry_input: Mapping[str, Any], runs: Sequence[RunRecord]) -> str:
        """§13.1: 요청 kind가 auto면 MatNexus cross_section(circle → cylinder, rectangle → box), 아니면 치수로 판별.
        판별 불가면 "auto"를 그대로 돌려준다(validate가 GEOMETRY_KIND_AMBIGUOUS)."""
        kind = str((geometry_input or {}).get("kind") or "auto")
        if kind != "auto":
            return kind
        cs = {str(_meta(r).get("cross_section")) for r in runs if _meta(r).get("cross_section")}
        if len(cs) > 1:
            return "auto"
        if cs:
            c = next(iter(cs))
            if c == "circle":
                return "cylinder"
            if c == "rectangle":
                return "box"
        dims = request_dims(geometry_input)
        has_d = "diameter" in dims or any(_fnum(r.specimen_dimensions.get("diameter")) is not None for r in runs)
        has_wt = (("width" in dims or any(_fnum(r.specimen_dimensions.get("width")) is not None for r in runs))
                  and ("thickness" in dims or any(_fnum(r.specimen_dimensions.get("thickness")) is not None for r in runs)))
        if has_d and not has_wt:
            return "cylinder"
        if has_wt and not has_d:
            return "box"
        return "auto"

    def geometry_dimensions(self, kind: str, run: RunRecord, geometry_input: Mapping[str, Any],
                            params_si: Mapping[str, float]) -> Mapping[str, float]:
        """§13.1: 요청 geometry > RunRecord.specimen_dimensions. 출처 `material`(재료 스펙) 치수는 누락으로 본다."""
        req = request_dims(geometry_input)
        src = dict(_meta(run).get("dimension_sources") or {})
        out: dict[str, float] = {}
        for k in DIM_KEYS.get(kind, ()):
            if k in req:
                out[k] = req[k]
                continue
            if src.get(k) == "material":
                continue
            v = _fnum(run.specimen_dimensions.get(k))
            if v is not None:
                out[k] = v
        return out

    def dimension_sources(self, kind: str, run: RunRecord, geometry_input: Mapping[str, Any]) -> dict[str, str]:
        req = request_dims(geometry_input)
        src = dict(_meta(run).get("dimension_sources") or {})
        out = {}
        for k in DIM_KEYS.get(kind, ()):
            if k in req:
                out[k] = "request"
            elif k in src and src[k] != "material" and _fnum(run.specimen_dimensions.get(k)) is not None:
                out[k] = str(src[k])
            elif _fnum(run.specimen_dimensions.get(k)) is not None and src.get(k) != "material":
                out[k] = "specimen"
        return out

    def _kind(self, test_input: Mapping[str, Any], runs: Sequence[RunRecord] = ()) -> str:
        g = dict(test_input.get("geometry") or {})
        kind = str(g.get("kind") or "auto")
        if kind == "auto":
            kind = self.resolve_geometry_kind(g, runs)
        return kind

    @staticmethod
    def _axisym(manifest: Mapping[str, Any]) -> bool:
        sp = manifest.get("specimen") or {}
        topo = (sp.get("element") or {}).get("topology")
        sym = (manifest.get("symmetry") or {}).get("type")
        return topo == "quad4_axisym" or sym == "axisym"

    # ------------------------------------------------------------------ 검증 (§13.12)
    def validate(self, test_input: Mapping[str, Any], runs: Sequence[RunRecord], manifest: Mapping[str, Any]) -> list[Issue]:
        ti = self._ti(test_input)
        issues: list[Issue] = []
        geom = dict(ti.get("geometry") or {})
        kind = self._kind(ti, runs)
        if kind == "auto":
            issues.append(_err(E.GEOMETRY_KIND_AMBIGUOUS, "형상 kind auto를 MatNexus 단면 모양·치수로 판별할 수 없음",
                               "geometry.kind"))
        else:
            allowed = list(ALLOWED)
            spec_kinds = (manifest.get("specimen") or {}).get("geometry_kinds")
            if spec_kinds:
                allowed = [k for k in allowed if k in spec_kinds]
            if manifest:
                dim_ok = AXISYM_KINDS if self._axisym(manifest) else ("box", "layered_box", "stp")
                allowed = [k for k in allowed if k in dim_ok]
            if kind not in allowed:
                issues.append(_err(E.GEOMETRY_KIND_NOT_ALLOWED, f"형상 {kind!r}는 이 압축 레시피에서 허용되지 않음({allowed})",
                                   "geometry.kind"))
        gd = dict(geom.get("dimensions") or {})
        if kind in AXISYM_KINDS and geom.get("dimensions"):
            issues.append(_err(E.SCHEMA_INVALID, "cylinder·frustum은 dimensions 객체를 쓰지 않는다(최상위 height·diameter)",
                               "geometry.dimensions"))
        if kind in ("box", "layered_box") and any(k in gd for k in BENDING_ONLY_KEYS):
            issues.append(_err(E.GEOMETRY_DIMENSION_INVALID, "압축 box에 굽힘 치수 키(total_length 등)가 섞임",
                               "geometry.dimensions"))
        # 채널
        sel_req = str(ti.get("displacement_channel") or "auto")
        ext = ti.get("extensometer") or None
        if sel_req == "deflection":
            issues.append(_err(E.DISPLACEMENT_CHANNEL_UNAVAILABLE, "압축 시험에는 deflection 채널이 없음",
                               "displacement_channel"))
        if ext is not None and sel_req == "displacement":
            issues.append(_err(E.EXTENSOMETER_INVALID, "extensometer와 displacement_channel=displacement를 함께 지정",
                               "extensometer"))
        for i, run in enumerate(runs):
            f = f"runs[{i}]"
            ch = run.channels
            if not ("force" in ch and len(np.asarray(ch["force"])) > 0):
                issues.append(_err(E.CHANNEL_MISSING, "필수 채널 없음: force", f, run_id=run.run_id))
            has_d = "displacement" in ch and len(np.asarray(ch["displacement"])) > 0
            has_s = "strain" in ch and len(np.asarray(ch["strain"])) > 0
            if not (has_d or has_s):
                issues.append(_err(E.CHANNEL_MISSING, "필수 채널 없음: displacement 또는 strain", f, run_id=run.run_id))
            elif sel_req == "displacement" and not has_d or sel_req == "strain" and not has_s \
                    or (ext is not None and sel_req == "auto" and not has_s):
                issues.append(_err(E.DISPLACEMENT_CHANNEL_UNAVAILABLE, f"선택 채널이 run {run.run_id}에 없음",
                                   "displacement_channel", run_id=run.run_id))
            if kind == "auto":
                continue
            dims = self.geometry_dimensions(kind, run, geom, ti.get("recipe_params") or {})
            for k in DIM_KEYS.get(kind, ()):
                if k not in dims:
                    issues.append(_err(E.SPECIMEN_DIMENSION_MISSING, f"시편 치수 없음: {k}", f, run_id=run.run_id))
            bad = [k for k, v in dims.items() if not v > 0]
            if bad:
                issues.append(_err(E.GEOMETRY_DIMENSION_INVALID, f"치수 ≤ 0: {bad}", f, run_id=run.run_id))
                continue
            ar = aspect_ratio(kind, dims)
            if ar is not None:
                if ar < self.min_aspect:
                    issues.append(_err(E.GEOMETRY_DIMENSION_INVALID, f"종횡비 {ar:.3g} < {self.min_aspect}", f,
                                       run_id=run.run_id))
                elif ar > self.buckling_aspect:
                    issues.append(_warn(E.COMPRESSION_BUCKLING_RISK, f"종횡비 {ar:.3g} > {self.buckling_aspect}: 좌굴 위험",
                                        f, run_id=run.run_id))
            if kind == "frustum" and all(k in dims for k in DIM_KEYS["frustum"]):
                dt, db, h = dims["top_diameter"], dims["bottom_diameter"], dims["height"]
                if not dt < db:
                    issues.append(_err(E.GEOMETRY_DIMENSION_INVALID, "frustum은 top_diameter < bottom_diameter", f,
                                       run_id=run.run_id))
                elif math.degrees(math.atan((db - dt) / (2.0 * h))) > self.frustum_max_deg:
                    issues.append(_err(E.GEOMETRY_DIMENSION_INVALID,
                                       f"원뿔대 반각 > {self.frustum_max_deg}°", f, run_id=run.run_id))
            if ext is not None:
                lg = _fnum((ext or {}).get("gauge_length"))
                h0 = dims.get("height")
                if lg is None or lg <= 0 or (h0 is not None and lg >= h0):
                    issues.append(_err(E.EXTENSOMETER_INVALID, "게이지 길이는 0 < L_g < h₀", "extensometer",
                                       run_id=run.run_id))
            a_meta = _fnum(_meta(run).get("area_m2"))
            a_geo = area0(kind, dims) if kind in ("cylinder", "box", "layered_box") else None
            if a_meta and a_geo and abs(a_geo - a_meta) / a_meta > self.area_tol:
                issues.append(_warn(E.DIMENSION_AREA_MISMATCH,
                                    f"형상 단면적 {a_geo:.4g} m² ≠ MatNexus area {a_meta:.4g} m²", f, run_id=run.run_id))
            # 스칼라 입력
            for sk, sv in dict(run.scalars or {}).items():
                if sk not in SCALAR_KEYS:
                    issues.append(_err(E.SCALAR_INPUT_INVALID, f"모르는 스칼라 키 {sk!r}", f, run_id=run.run_id))
                    continue
                v = _fnum(sv)
                d0 = dims.get("diameter")
                if kind != "cylinder":
                    issues.append(_err(E.SCALAR_RESPONSE_UNSUPPORTED, f"배럴링 지름은 cylinder만(형상 {kind})", f,
                                       run_id=run.run_id))
                elif v is None or v <= 0 or (d0 is not None and v <= d0):
                    issues.append(_err(E.SCALAR_INPUT_INVALID, f"barrel_diameter {sv!r} ≤ 초기 지름 또는 비유한", f,
                                       run_id=run.run_id))
        # 적층·대칭 (§13.2)
        sym = (manifest.get("symmetry") or {}).get("type")
        if kind == "layered_box" and sym == "eighth":
            # 요청 모양 {slot, thickness}(Backend 검증)과 계약 모양 ["layer:{i}", 두께] + region_slots(엔진 preflight —
            # module-boundaries.md §4.1 GeometrySpec 원형 dict) 둘 다
            rs = dict(geom.get("region_slots") or {})
            lay = [(str(l.get("slot")), float(l.get("thickness", 0.0))) if isinstance(l, Mapping)
                   else (str(rs.get(str(l[0]), l[0])), float(l[1])) for l in geom.get("layers") or []]
            pal = all(a[0] == b[0] and math.isclose(a[1], b[1], rel_tol=1e-9) for a, b in zip(lay, lay[::-1]))
            if not pal:
                issues.append(_err(E.GEOMETRY_SYMMETRY_INCOMPATIBLE, "eighth 대칭에는 회문 적층(슬롯·두께)만 허용",
                                   "geometry.layers"))
        # 마찰 공유 (§13.5)
        fr = dict(ti.get("friction") or {})
        if fr.get("share_with") is not None:
            tgt = str(fr["share_with"])
            jt = dict(ti.get("job_tests") or {})
            bad = None
            if tgt == ti.get("test_key"):
                bad = "자기 자신을 가리킴"
            elif any(k in fr for k in ("mode", "value", "lower", "upper", "initial")):
                bad = "share_with와 mode·값 필드 동시 사용"
            elif jt:
                t = jt.get(tgt)
                if t is None:
                    bad = f"대상 시험 {tgt!r} 없음"
                elif t.get("test_type") != self.name:
                    bad = f"대상 {tgt!r}가 압축 시험이 아님"
                else:
                    tf = dict(t.get("friction") or {})
                    if tf.get("share_with") is not None:
                        bad = "사슬 공유 금지"
                    elif friction_mode(tf, self.friction_default) == "fixed":
                        bad = "대상 μ가 fixed"
            if bad:
                issues.append(_err(E.FRICTION_SHARE_INVALID, f"friction.share_with: {bad}", "friction.share_with"))
        # C 식별 (§13.5.1)
        cm = dict(ti.get("compliance") or {})
        if cm.get("mode") == "identify":
            bad = None
            if ext is not None or sel_req == "strain" or (sel_req == "auto" and self.prefer_strain and runs
                                                         and all("strain" in r.channels for r in runs)):
                bad = "크로스헤드 채널이 아님"
            elif ti.get("all_identify_E_fixed") is False:
                bad = "identify 슬롯 E가 fixed_value로 고정되지 않음"
            if bad:
                issues.append(_err(E.COMPLIANCE_IDENTIFY_UNSUPPORTED, f"compliance.mode=identify: {bad}",
                                   "compliance.mode"))
        return issues

    # ------------------------------------------------------------------ 매핑 (§13.3)
    def _select(self, run: RunRecord, displacement_channel: str) -> tuple[str, str]:
        ch = run.channels
        avail = [c for c in X_CHANNELS if c in ch and len(np.asarray(ch[c])) > 0]  # 1.6 판정 그대로(값 길이 > 0)
        ext = self.test_input.get("extensometer")
        sel = select_displacement_channel(avail, displacement_channel, prefer_strain=self.prefer_strain,
                                          extensometer=ext is not None, run_id=run.run_id)
        if sel == "displacement":
            return sel, "crosshead"
        return sel, ("extensometer" if ext is not None else "compressometer")

    def _run_dims(self, run: RunRecord) -> dict[str, float]:
        kind = self._kind(self.test_input, [run])
        geom = dict(self.test_input.get("geometry") or {})
        return dict(self.geometry_dimensions(kind, run, geom, {})) if kind != "auto" else {}

    def map_run(self, run: RunRecord, displacement_channel: str, compliance_m_per_n: float | None) -> TestData:
        sel, source = self._select(run, displacement_channel)
        ch = run.channels
        F = np.asarray(ch["force"], dtype=float)
        flip_f = bool(F.size and abs(float(np.nanmin(F))) > abs(float(np.nanmax(F))))
        if flip_f:
            F = -F
        raw = np.asarray(ch[sel], dtype=float)
        flip_x = False
        if F.size and raw.size == F.size:
            fmax = float(np.nanmax(F))
            m = F >= 0.5 * fmax
            if np.any(m) and float(np.median(raw[m] - raw[0])) < 0:
                flip_x = True
        s = -1.0 if flip_x else 1.0
        dims = self._run_dims(run)
        h0 = dims.get("height")
        meta: dict[str, Any] = {"conditions": dict(run.conditions), "instrument": run.instrument,
                                "specimen_id": run.specimen_id, "channel": sel,
                                "sign_flipped": {"force": flip_f, "x": flip_x}}
        if sel == "displacement":
            x = s * raw  # 원 채널 그대로 (부호만, 컴플라이언스 보정 금지 — T6)
            L_b = h0
        else:
            ext = self.test_input.get("extensometer") or {}
            L_b = _fnum(ext.get("gauge_length")) if source == "extensometer" else h0
            if L_b is None:
                raise ValueError(f"{E.SPECIMEN_DIMENSION_MISSING}: strain channel needs length basis (height/gauge_length)")
            x = (s * raw) * L_b
            meta["compliance_skipped"] = source
        if L_b:
            meta["length_basis_m"] = float(L_b)
            meta["x_limit_m"] = float(self.max_nominal_strain * L_b)
            meta["length_basis_ratio"] = float(h0 / L_b) if (h0 and source == "extensometer") else 1.0
        if "time" in ch and len(np.asarray(ch["time"])) == len(x):
            meta["time"] = np.asarray(ch["time"], dtype=float)
        sm = _meta(run)
        if sm:
            meta["specimen_meta"] = dict(sm)
        scal = {k: float(v) for k, v in dict(run.scalars or {}).items() if k in SCALAR_KEYS and _fnum(v) is not None}
        self._scalar_runs[run.run_id] = scal
        if dims.get("diameter"):
            self._diam0[run.run_id] = float(dims["diameter"])
        out_dims = {k: float(v) for k, v in run.specimen_dimensions.items() if _fnum(v) is not None}
        out_dims.update(dims)
        return TestData(run_id=run.run_id, x_quantity=sel, x=x, y=F, displacement_source=source,  # type: ignore[arg-type]
                        compliance_m_per_n=(compliance_m_per_n if source == "crosshead" else None), scalars=scal,
                        dimensions=out_dims, meta=meta)

    # ------------------------------------------------------------------ 비재료 변수 (§13.5)
    def param_space(self, test_input: Mapping[str, Any], manifest: Mapping[str, Any]) -> ParamSpace:
        ti = self._ti(test_input)
        params: list[ParamSpec] = []
        targets: dict[str, str] = {}
        fr = dict(ti.get("friction") or {})
        mode = friction_mode(fr, self.friction_default)
        if mode == "identify":
            lo = _fnum(fr.get("lower"))
            hi = _fnum(fr.get("upper"))
            lo = self.mu_bounds[0] if lo is None else lo
            hi = self.mu_bounds[1] if hi is None else hi
            init = _fnum(fr.get("initial"))
            init = self.mu_initial if init is None else init
            params.append(ParamSpec("mu", "1", lo, hi, min(max(init, lo), hi), "linear", "plastic",
                                    "platen-specimen Coulomb friction coefficient"))
            targets["mu"] = "recipe:fric"
        cm = dict(ti.get("compliance") or {})
        if cm.get("mode") == "identify":
            lo = _fnum(cm.get("lower")) or self.c_bounds[0]
            hi = _fnum(cm.get("upper")) or self.c_bounds[1]
            comp = (manifest.get("compliance") or {}) if manifest else {}
            rc = _fnum(comp.get("value_m_per_n")) if isinstance(comp, Mapping) else None
            init = _fnum(cm.get("initial")) or (rc if rc else math.sqrt(lo * hi))
            params.append(ParamSpec("compliance", "m/N", lo, hi, min(max(init, lo), hi), "log", "elastic",
                                    "machine + jig compliance (identified)"))
            targets["compliance"] = "sim:compliance"
        self._targets = targets
        return ParamSpace(params=tuple(params))

    def param_targets(self) -> Mapping[str, str]:
        return dict(self._targets)

    # ------------------------------------------------------------------ 응답 (§13.7)
    def _barrel_active(self) -> bool:
        kind = self._kind(self.test_input)
        if kind not in ("cylinder", "auto"):
            return False
        return any("barrel_diameter" in s for s in self._scalar_runs.values())

    def responses(self, manifest: Mapping[str, Any], x_quantity: str) -> tuple[ResponseDef, ...]:
        axisym = self._axisym(manifest) if manifest else self._kind(self.test_input) in AXISYM_KINDS
        comp = "y" if axisym else "z"
        ext_used = self.test_input.get("extensometer") is not None
        curves: list[ResponseDef] = []
        scalars_m: list[Mapping[str, Any]] = []
        for r in manifest.get("responses") or []:
            if r.get("kind", "curve") == "scalar":
                scalars_m.append(r)
                continue
            ext = dict(r.get("extractor") or {})
            axis = "displacement"
            if x_quantity == "strain":
                alts = dict(r.get("alt_axes") or {})
                if ext_used:
                    alt = alts.get("strain_gauge")
                    if alt is None:
                        raise ValueError(f"{E.DISPLACEMENT_CHANNEL_UNAVAILABLE}: response {r.get('response_key')!r} "
                                         "has no alt_axes.strain_gauge")
                    ext = {**ext, **alt}
                elif alts.get("strain_platen") is not None:
                    ext = {**ext, **alts["strain_platen"]}
                axis = "strain"
            w = dict(r.get("window") or {})
            curves.append(ResponseDef(
                response_key=str(r.get("response_key", "force_disp")), kind="curve",
                test_channel=str(r.get("test_channel", "force")), axis=axis,
                extractor={k: _extractor(v) for k, v in ext.items()}, weight=float(r.get("weight", 1.0)),
                window=ResponseWindow(x_min=_fnum(w.get("x_min")), x_max=_fnum(w.get("x_max")),
                                         split=w.get("split", "auto"), region_weights=w.get("region_weights"),
                                         toe_method=w.get("toe_method") or self.toe_method)))
        if not curves:
            sym = (manifest.get("symmetry") or {}).get("type")
            xs = {"name": "nodout_disp", "node": {"ref": "platen_top_ref"}, "component": comp, "sign": -1,
                  "scale": "symmetry"}
            if x_quantity == "strain" and ext_used:
                xs = {"name": "nodout_rel_disp", "node": {"ref": "gauge_top"}, "ref_nodes": [{"ref": "gauge_bottom"}],
                      "component": comp, "sign": -1}
                if sym == "eighth":
                    xs = {"name": "nodout_disp", "node": {"ref": "gauge_top"}, "component": comp, "sign": -1,
                          "scale": "symmetry"}
            elif x_quantity == "strain" and sym not in ("eighth",):
                xs = {"name": "nodout_rel_disp", "node": {"ref": "platen_top_ref"},
                      "ref_nodes": [{"ref": "platen_bottom_ref"}], "component": comp, "sign": -1}
            curves.append(ResponseDef(
                response_key="force_disp", kind="curve", test_channel="force",
                axis="strain" if x_quantity == "strain" else "displacement",
                extractor={"y": _extractor({"name": "rcforc_resultant", "contact_id": 1, "component": comp, "sign": -1,
                                            "scale": "symmetry"}), "x": _extractor(xs)},
                weight=1.0, window=ResponseWindow(x_min=None, x_max=None, split="auto", region_weights=None,
                                                     toe_method=self.toe_method)))
        out: list[ResponseDef] = list(curves)
        if self._barrel_active():
            fx = curves[0].extractor["x"]
            sm = next((s for s in scalars_m if s.get("response_key", "barrel_diameter") == "barrel_diameter"), None)
            val = dict((sm or {}).get("extractor", {}).get("value") or
                       {"name": "nodout_radial_max", "node_set": {"ref": "outer_surface"}, "axis": "y"})
            d0s = [v for v in self._diam0.values()]
            d0 = float(np.mean(d0s)) if d0s else _fnum(request_dims(self.test_input.get("geometry")).get("diameter"))
            out.append(ResponseDef(
                response_key="barrel_diameter", kind="scalar", test_channel="barrel_diameter", axis=None,
                extractor={"value": _extractor(val), "x": fx}, weight=self.barrel_weight,
                window=ResponseWindow(x_min=None, x_max=None, split="none", region_weights=None, toe_method=None),
                evaluate_at="final_x", scalar_baseline=d0))
        return tuple(out)

    # ------------------------------------------------------------------ 참조점 (§13.7)
    def reference_points(self, manifest: Mapping[str, Any],
                         test_input: Mapping[str, Any] | None = None) -> tuple[ReferencePointRequest, ...]:
        ti = self._ti(test_input)
        sym = (manifest.get("symmetry") or {}).get("type") if manifest else None
        axisym = self._axisym(manifest) if manifest else self._kind(ti) in AXISYM_KINDS
        out = []
        if axisym:
            out.append(ReferencePointRequest("top_center", {"x": 0.0, "y": "max"}))
            out.append(ReferencePointRequest("outer_surface", {"x": "max"}, kind="node_set"))
        else:
            out.append(ReferencePointRequest("top_center", {"x": 0.0, "y": 0.0, "z": "max"}))
        ext = ti.get("extensometer")
        lg = _fnum((ext or {}).get("gauge_length"))
        if lg:
            h0 = request_dims(ti.get("geometry")).get("height")
            if axisym:
                if h0:
                    out.append(ReferencePointRequest("gauge_top", {"x": "max", "y": h0 / 2 + lg / 2}))
                    out.append(ReferencePointRequest("gauge_bottom", {"x": "max", "y": h0 / 2 - lg / 2}))
            else:
                w = request_dims(ti.get("geometry")).get("width")
                xw = w / 2 if w else "max"
                if sym == "eighth":
                    out.append(ReferencePointRequest("gauge_top", {"x": xw, "y": 0.0, "z": lg / 2}))
                elif h0:
                    out.append(ReferencePointRequest("gauge_top", {"x": xw, "y": 0.0, "z": h0 / 2 + lg / 2}))
                    out.append(ReferencePointRequest("gauge_bottom", {"x": xw, "y": 0.0, "z": h0 / 2 - lg / 2}))
        return tuple(out)

    # ------------------------------------------------------------------ 초기값 (§13.10)
    def _props(self, d: TestData) -> tuple[float, float, float, float] | None:
        """(k0, x_e, X_u, F(x_e)) — 엔진 정렬 결과(meta) 우선, 없으면 원 곡선 탄성 구간 최소제곱."""
        meta = d.meta or {}
        x = np.asarray(d.x, dtype=float)
        y = np.asarray(d.y, dtype=float)
        if all(k in meta for k in ("k0", "x_elastic_end", "X_u")):
            k0, xe, xu = float(meta["k0"]), float(meta["x_elastic_end"]), float(meta["X_u"])
            return k0, xe, xu, float(np.interp(xe, x, y))
        if d.compliance_m_per_n:
            x = x - float(d.compliance_m_per_n) * y
        if len(x) < 3 or float(np.max(y)) <= 0:
            return None
        p = int(np.argmax(y))
        lo, hi = float(self.options.get("toe_fit_lo", 0.1)), float(self.options.get("toe_fit_hi", 0.4))
        fy = float(np.max(y))
        m = (y >= lo * fy) & (y <= hi * fy) & (np.arange(len(y)) <= p)
        if int(np.sum(m)) < 2:
            return None
        k0, b = np.polyfit(x[m], y[m], 1)
        if not k0 > 0:
            return None
        xs = x + b / k0
        dev = float(self.options.get("elastic_dev_tol", 0.01))
        cand = np.nonzero((xs > xs[np.argmax(y >= hi * fy)]) & (y < (1 - dev) * k0 * xs))[0]
        xe = float(xs[cand[0]]) if cand.size else float(xs[p])
        return float(k0), xe, float(xs[-1]), float(np.interp(xe, xs, y))

    def initial_hints(self, data: Sequence[TestData], geometry: GeometrySpec,
                      params_si: Mapping[str, float]) -> Mapping[str, float]:
        kind = geometry.kind
        if kind in ("stp", "auto"):
            return {}
        dims = dict(geometry.dimensions)
        if not dims and data:
            dims = {k: float(np.mean([d.dimensions.get(k, np.nan) for d in data])) for k in DIM_KEYS.get(kind, ())}
        h0 = _fnum(dims.get("height"))
        A0 = area0(kind, dims)
        if not h0 or not A0:
            return {}
        rows = [(d, p) for d, p in ((d, self._props(d)) for d in data) if p is not None]
        if not rows:
            return {}
        E0s, sys_, eps, flows = [], [], [], []
        for d, (k0, xe, xu, fxe) in rows:
            L_b = _fnum((d.meta or {}).get("length_basis_m")) or h0
            if kind == "frustum":
                dt_, db_ = float(dims["top_diameter"]), float(dims["bottom_diameter"])
                E0 = 4.0 * h0 * k0 / (math.pi * dt_ * db_)
            else:
                E0 = k0 * L_b / A0
            sy0 = fxe / A0
            ext = d.displacement_source == "extensometer"
            if ext:
                ep_tot = math.log(1.0 + xu / L_b)
            else:
                ep_tot = math.log(L_b / max(L_b - xu, 1e-12 * L_b))
            ep = ep_tot - sy0 / E0
            if kind == "frustum":
                ep *= (float(dims["bottom_diameter"]) / float(dims["top_diameter"])) ** 2
            E0s.append(E0)
            sys_.append(sy0)
            eps.append(max(ep, self.min_eps_p0))
            if kind in ("cylinder", "box") and xu > xe and self.flow_points >= 2:
                xg = np.linspace(xe, xu, self.flow_points)
                F = np.interp(xg, np.asarray(d.x, dtype=float), np.asarray(d.y, dtype=float))
                sig = F * (L_b - xg) / (A0 * L_b)
                epl = np.log(L_b / (L_b - xg)) - sig / E0
                flows.append((epl, sig))
        out: dict[str, float] = {"E0": float(np.mean(E0s)), "sigma_y0": float(np.mean(sys_)),
                                 "eps_p_max0": float(np.max(eps))}
        if flows:
            epl = np.mean([f[0] for f in flows], axis=0)
            sig = np.mean([f[1] for f in flows], axis=0)
            keep = epl >= 0
            epl, sig = epl[keep], sig[keep]
            pts: list[tuple[float, float]] = []
            smax = -math.inf
            for e, s in zip(epl, sig):
                smax = max(smax, float(s))
                if pts and e <= pts[-1][0]:
                    continue
                pts.append((float(e), smax))
            for k, (e, s) in enumerate(pts):
                out[f"flow_eps_{k:02d}"] = e
                out[f"flow_sig_{k:02d}"] = s
        fr = dict(self.test_input.get("friction") or {})
        if friction_mode(fr, self.friction_default) == "identify":
            init = _fnum(fr.get("initial"))
            out["mu0"] = self.mu_initial if init is None else init
        return out

    # ------------------------------------------------------------------ 기준 변형률속도 (§13.11)
    def reference_strain_rate(self, data: TestData, geometry: GeometrySpec, params_si: Mapping[str, float]) -> RateInfo:
        formula = "V/h"
        dims = dict(geometry.dimensions)
        h = _fnum(dims.get("height"))
        if h is None and _fnum(dims.get("load_height")) is not None:
            h = float(dims["load_height"]) * (2.0 if str(geometry.placement.get("symmetry", "")) == "eighth" else 1.0)
        if h is None:
            h = _fnum(data.dimensions.get("height"))
        cond = (data.meta or {}).get("conditions") or {}
        V = _fnum(cond.get("test_speed"))
        source = "condition.test_speed"
        if V is None or V <= 0:
            V = None
            t = (data.meta or {}).get("time")
            if self.rate_from_time and t is not None and len(t) == len(data.x) and len(t) >= 3:
                t = np.asarray(t, dtype=float)
                x = np.asarray(data.x, dtype=float)
                y = np.asarray(data.y, dtype=float)
                p = int(np.argmax(y))
                seg = slice(0, max(p, 2) + 1)
                dt = np.diff(t[seg])
                dx = np.diff(x[seg])
                ok = dt > 0
                if np.any(ok):
                    V = float(np.median(dx[ok] / dt[ok]))
                    source = "time_channel"
                    if not V > 0:
                        V = None
        inputs = {k: v for k, v in (("h", h), ("V", V)) if v is not None}
        if V is None or h is None or h <= 0:
            return RateInfo(value_1_s=None, formula=formula, inputs=inputs, velocity_source="none")
        return RateInfo(value_1_s=V / h, formula=formula, inputs=inputs, velocity_source=source)  # type: ignore[arg-type]

    # ------------------------------------------------------------------ 엔진 파라미터 (§13.9)
    def engine_params(self, window: Mapping[str, float], mode: Literal["implicit", "explicit"],
                      mesh: MeshResult) -> Mapping[str, float]:
        xu = _fnum(window.get("X_u", window.get("x_max")))
        if xu is None or xu <= 0:
            raise ValueError("engine_params: window needs X_u (or x_max) > 0")
        xd = max(xu, _fnum(window.get("X_final_max")) or 0.0)
        ds = _fnum(window.get("disp_scale")) or 1.0
        g = _fnum(window.get("length_basis_ratio")) or 1.0
        dend = xd * (1.0 + self.overtravel) * g / ds
        tend = self.t_end_s if mode == "implicit" else dend / self.v_explicit
        return {"mo_dend": dend, "mo_tend": tend, "mo_htop": float(mesh.top_z_at_load_m),
                "mo_hbot": float(mesh.bottom_z_m)}

    # ------------------------------------------------------------------ (1.8) 탄성 직접 산정 (§8.9.4, plugins.md §4.5.1)
    def elastic_support(self, test_input: Mapping[str, Any], geometry_kind: str,
                        displacement_source: str) -> str | None:
        """None = 지원(cylinder·box + 크로스헤드·압축계). 미지원 사유(testspec.md §8.9.1 `not_applicable.reason`):
        `geometry`(frustum·layered_box·stp·미확정 auto), `channel`(신율계 — 게이지 보정 미측정). 형상을 먼저 본다."""
        if geometry_kind not in ELASTIC_GEOMETRIES:
            return "geometry"
        if displacement_source not in ELASTIC_SOURCES:
            return "channel"
        return None

    def _elastic_kind(self, dims: Mapping[str, Any]) -> str:
        """변환 형상: 시험 입력의 확정 kind(cylinder·box)가 우선, 없으면 치수 키로(diameter → cylinder, width·thickness → box)."""
        kind = self._kind(self.test_input) if self.test_input else "auto"
        if kind in ELASTIC_GEOMETRIES:
            return kind
        has_d = _fnum(dims.get("diameter")) is not None
        has_wt = _fnum(dims.get("width")) is not None and _fnum(dims.get("thickness")) is not None
        if has_d and not has_wt:
            return "cylinder"
        if has_wt and not has_d:
            return "box"
        raise ValueError(f"elastic_conversion: cannot tell cylinder/box from dims {sorted(dims)} (geometry kind {kind!r})")

    def elastic_conversion(self, data: ElasticInput) -> ElasticConversion:
        """testspec.md §8.9.4 — 순수 함수(I/O 없음, 결정적, 입력 배열을 바꾸지 않음). 창을 고르거나 회귀하지 않는다.

        λ = h₀/(h₀ − x'), ε = ln λ(= −log1p(−x'/h₀)), σ = F/(A₀·λ^(2ν_k)) — ν_k = ν(운동학 `lateral = poisson`) / 0.5
        (`incompressible`). A₀ = πD₀²/4(cylinder)·W·T(box). x' ≥ h₀(또는 비유한) 점은 ε·σ = NaN(엔진이 뺀다).
        K = K_fric = 1/(1 + β), β = c_β·ν·μ·D₀/h₀(box D₀ = √(4WT/π)) — 운동학 `end_friction`이고 μ가 있을 때만(μ = 0이면 β = 0),
        아니면 K = 1·β·μ 기록 None. `in_range` = h₀/D₀ ∈ [0.5, 2]·μ ≤ 0.2·ν ∈ [0.30, 0.45](μ None은 마찰 없음).
        치수·ν가 없거나 잘못되면 `ValueError`(엔진 run 실패 `conversion_failed`)."""
        dims = dict(data.dims)
        kind = self._elastic_kind(dims)
        h0 = _fnum(dims.get("height"))
        A0 = area0(kind, dims)
        if h0 is None or h0 <= 0 or A0 is None or not A0 > 0:
            raise ValueError(f"elastic_conversion: compression {kind} needs height and cross-section dims > 0, got {dims}")
        D0 = equivalent_diameter(kind, dims)
        nu = _fnum(data.nu)
        if nu is None:
            raise ValueError(f"elastic_conversion: nu must be finite, got {data.nu!r}")
        kin = data.kinematics
        if kin.lateral == "poisson":
            nu_k = nu
        elif kin.lateral == "incompressible":
            nu_k = 0.5
        else:
            raise ValueError(f"elastic_conversion: unknown kinematics.lateral {kin.lateral!r}")
        x = np.array(data.x, dtype=float)  # 복사 — 입력 배열은 건드리지 않는다
        F = np.array(data.y, dtype=float)
        if x.shape != F.shape:
            raise ValueError(f"elastic_conversion: x and y lengths differ ({x.shape} vs {F.shape})")
        r = np.where(np.isfinite(x) & (x < h0), x / h0, np.nan)  # x' ≥ h₀·비유한 → NaN
        eps = -np.log1p(-r)  # ln λ
        sig = F * np.exp(-2.0 * nu_k * eps) / A0  # F/(A₀·λ^(2ν_k))
        mu = None if data.mu is None else float(data.mu)
        beta: float | None = None
        mu_used: float | None = None
        K = 1.0
        if kin.end_friction and mu is not None:
            beta = friction_beta(nu, mu, D0, h0, data.friction_beta_coeff)
            K = 1.0 / (1.0 + beta)
            mu_used = mu
        return ElasticConversion(
            quantity="youngs_modulus", strain=eps, stress=sig, kind="true_log_poisson", factor=float(K),
            corrections={"nu_k": float(nu_k), "friction_beta": beta, "mu_used": mu_used, "shear_factor": None},
            default_window=self.elastic_window, in_range=friction_correction_in_range(h0 / D0, mu, nu))
