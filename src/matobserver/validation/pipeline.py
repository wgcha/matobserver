"""잡 생성 검증 파이프라인 (api.md §4.7).

순서: ① 스키마 ② 레지스트리 이름 ③ 레시피 상태·시험 종류 ④ 슬롯 대응 ⑤ 시험 데이터 조회·매핑(TestSpec) ⑥ 곡선 품질 ⑦ 형상(STP 포함)
⑧ 파라미터 범위 ⑨ 조합 호환(재료–솔버–시험) ⑩ 식별성 사전 점검. 오류는 한꺼번에 모아 `details[]` 로 돌려준다(단계 순 정렬).

* ⑤ 에 오류가 하나라도 있으면 ⑥ 이후는 건너뛴다 (api.md §4.7). ②–④ 의 오류는 해당 시험의 ⑤ 만 건너뛴다.
* ⑥ 중 점 수(`CURVE_TOO_FEW_POINTS`)는 여기서, 곡선 정렬 1–5단계(`CURVE_*`)와 ⑩ 식별성은 엔진 `preflight` 에 맡긴다.
  `preflight` 는 ①–⑨ 가 모두 통과한 뒤에만 호출한다 (불완전한 입력으로 엔진을 부르지 않는다).
* MatNexus 에 닿지 못하면(`UpstreamUnavailable`) 검증을 중단하고 502 로 보고한다.
* 플러그인이 낸 `Issue` 는 error -> `details[]`, warning -> `warnings[]` 로 옮긴다 (코드·field·context 유지).
  (1.7) 1.7 코드(400 `CURVE_TOO_MANY_POINTS`·`SOURCE_*`, 경고 `WARNING_CODES_1_7` — 예: 엔진 preflight 의 `BUDGET_BELOW_RECOMMENDED`)는
  `context`(라우팅 키 test_key·run_id·slot·param 을 뺀 나머지)를 함께 싣는다. 1.6 이하 코드는 context 가 없다(api.md §7.1, result.md §4.10).
* (1.7) ⑤ MatNexus run 은 `tests[].source_fetch`(생략 = 설정 `matnexus.source_fetch`)로 `/curve` 가 축약이면 원본 `/source` 를 받는다
  (api.md §4.5.2). 필수 x 채널은 TestSpec 의 변위 채널 선택 함수(`testspecs.<종류>.select_displacement_channel`)로 정한다.
  `require` 의 원본 내용 실패는 400 `SOURCE_*`(context 포함), 전송 실패는 502. `auto` 대체는 E3 경고 `SOURCE_FETCH_FALLBACK`
  (최상위 run_id, context = `specimen_meta.source_fallback`) + `CURVE_DOWNSAMPLED_INPUT`. 적용 모드는 해석된 요청(`request_hash`)에 넣는다.
* (1.7) inline run 은 채널당 점 수 > `api.inline_max_points` 이면 400 `CURVE_TOO_MANY_POINTS`(context `{run_key, points, limit}`),
  `curve_source = downsampled` 면 경고 `CURVE_DOWNSAMPLED_INPUT`.
* (1.8) 탄성 직접 산정 요청 `elastic`(api.md §4.6.2·§4.7): ① `window`·`user_window` 모양(`ELASTIC_WINDOW_INVALID`, context `{reason}`),
  ⑤ 모드 A MatNexus run 의 채택 탄성률·선언 물성 조회(api.md §4.5.3 — `specimen_meta.matnexus_elastic`, 실패 무해),
  `source = matnexus_adopted` 출처 조건: ⑧(`method_femu`·`not_applicable`(testspec.md §8.9.1 (a)–(d) — 요청·레지스트리 정보만)·
  `conflicts_fixed_value`)은 ⑤ 전(MatNexus 호출 0회) 잡 단위, ①–⑦은 ⑤ 직후 run 마다 첫 위반(`ELASTIC_SOURCE_UNAVAILABLE`), 충족이면
  해석된 요청에 `elastic.adopted = {run_id: {result_id, value}}`. 처리 결과 조회의 전송 실패·401/403 은 502. 명시 `method = direct` 의
  적용 조건(⑨ `ELASTIC_METHOD_UNSUPPORTED`)은 엔진 `preflight` 의 Issue 로 받는다. 해석된 `elastic`
  (`{method, method_requested, window, user_window, source, adopted}`)은 해석된 요청(`request_hash`)과 `CalibrationSpec.elastic` 에.
* (1.8) 압축 μ 해석(api.md §4.6 「압축 μ 해석」, testspec.md §13.5): ⑤ 직후 압축 시험마다 `_resolve_test_friction` 한 곳에서 TestSpec 의
  순수 함수(`EngineHooks.resolve_friction` = `testspecs.compression.resolve_compression_friction`, Impl-Optim)를 부른다. Backend 는
  입력(요청 friction, 설정, 슬롯 `material_class`, 필요할 때만 MatNexus 재료군 라벨 — 재료당 1회 조회)과 결과 반영(해석된 friction ->
  해석된 요청·스냅샷, 400 `FRICTION_VALUE_REQUIRED`(⑤ 실패처럼 뒤 단계 건너뜀), E3 경고 `FRICTION_RECOMMENDED_USED`)만 맡는다.
"""

from __future__ import annotations

import dataclasses
import json
import math
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from pydantic import ValidationError

from ..api.schemas import (
    SCHEMA_MAJOR,
    SCHEMA_MINOR,
    SCHEMA_VERSION,
    SHORTHAND_FIELDS,
    CalibrationRequest,
)
from ..core import errors as E
from ..core.config import Config, normalize_material_label
from ..core.errors import MatObserverError, UnknownPluginError
from ..core.hashing import sha256_json
from ..core.registry import Registry
from ..engine import elastic_direct as ED
from ..core.types import (
    CalibrationSpec,
    Issue,
    NeutralMaterial,
    ResolvedRecipe,
    RunRecord,
    neutral_material_violations,
)
from ..jobs.files import FileService
from ..matnexus import elastic_reference as ER
from ..matnexus.client import MatNexusClient, RunNotFound, RunUnreadable, UpstreamUnavailable
from ..matnexus.normalize import SCALAR_KEYS, InlineRunError, normalize_inline_run
from ..matnexus.source import CURVE_DOWNSAMPLED, SourceContentError
from ..testspecs import bending as _bending_spec
from ..testspecs import compression as _compression_spec
from ..recipes.cards import CardBlocksError, neutral_from_card_blocks
from ..recipes.repository import ACTIVE, RETIRED, RecipeRepository
from ..recipes.static_check import ELFORMS
from .errors import CONTEXT_CODES, ValidationFailed, context_of, make_detail, sort_details
from .hooks import EngineHooks
from .spec import build_spec, geometry_spec_from_dict, run_to_json

#: (1.4) 형상 kind 별 직접 치수 필드 (api.md §4.4). cylinder·frustum 은 `dimensions` 객체를 쓰지 않는다.
_DIRECT_DIMS = ("height", "diameter", "top_diameter", "bottom_diameter")
_KIND_DIRECT: dict[str, frozenset[str]] = {
    "cylinder": frozenset({"height", "diameter"}),
    "frustum": frozenset({"height", "top_diameter", "bottom_diameter"}),
}
#: (1.4) 압축 box·layered_box `dimensions` 에 허용하는 키 (굽힘 키 혼입 -> GEOMETRY_DIMENSION_INVALID)
_COMPRESSION_BOX_KEYS = frozenset({"width", "thickness", "height"})
#: (1.8) μ 를 쓰는 시험 종류 — friction 생략의 뜻은 설정 `testspec.compression.friction_default`(기본 `fixed` = μ 입력, 1.7 재현
#: `identify`), N-B `testspecs.compression.friction_mode` 와 같은 규칙(testspec.md §13.5). 1.4–1.7 의 「압축 기본 identify」 표는 없앴다.
_MU_TEST_TYPES = frozenset({"compression"})
#: (1.8) 시험 종류 -> 모듈러스 종류 (TestSpec 클래스 속성 `modulus_kind` 가 없을 때, plugins.md §4.5.1)
_MODULUS_KIND = {"bending": "flexural", "compression": "compressive"}

#: 같은 코드는 field 가 달라도 한 건만 남기는 코드 (Backend 와 TestSpec.validate 가 같은 사유를 각자 낼 수 있다)
_LOOSE_DEDUPE_CODES = frozenset({E.EXTENSOMETER_INVALID, E.SCALAR_INPUT_INVALID, E.SCALAR_RESPONSE_UNSUPPORTED,
                                 E.FRICTION_SHARE_INVALID, E.COMPLIANCE_IDENTIFY_UNSUPPORTED, E.GEOMETRY_KIND_AMBIGUOUS})

_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


@dataclass
class ValidationContext:
    config: Config
    registry: Registry
    recipes: RecipeRepository
    files: FileService
    matnexus: MatNexusClient | None = None
    hooks: EngineHooks = field(default_factory=EngineHooks)


@dataclass
class ValidatedRequest:
    job_id: str
    request: dict[str, Any]  # 정규화(기본값 채움) 요청 본문 — request.json 으로 저장
    request_hash: str
    snapshot: dict[str, Any]  # 잡 입력 스냅샷 (JobStore.spec_json)
    spec: CalibrationSpec
    runs: dict[str, RunRecord]  # run_id -> RunRecord (inputs/runs/*.json 으로 저장)
    stp_files: dict[str, Path]  # file_id -> 원본 경로 (inputs/stp/ 로 복사)
    warnings: list[dict[str, Any]]
    material_id: str | None
    tests: list[dict[str, str]]  # [{test_key, test_type, recipe_ref}]


class PreflightServices:
    """검증 단계에서 엔진 `preflight` 에 주는 EngineServices. artifact·이력은 만들 수 없다."""

    owner_kind = "job"

    class _NoCancel:
        def is_set(self) -> bool:
            return False

    def __init__(self, registry: Registry, config: Config, owner_id: str, tmp_root: Path) -> None:
        self.registry, self.config, self.owner_id = registry, config, owner_id
        self.cancel = self._NoCancel()
        self._tmp_root = tmp_root
        self._dir: Path | None = None

    def workdir(self, *parts: str) -> Path:
        if self._dir is None:
            self._tmp_root.mkdir(parents=True, exist_ok=True)
            self._dir = Path(tempfile.mkdtemp(prefix="preflight-", dir=self._tmp_root))
        p = self._dir.joinpath(*parts)
        p.mkdir(parents=True, exist_ok=True)
        return p

    def add_artifact(self, path: Path, kind: str, *, slot: str | None = None, test_key: str | None = None,
                     modulus_kind: str | None = None) -> str:
        raise RuntimeError("preflight 중에는 artifact 를 만들 수 없습니다.")

    def record_eval(self, item: Mapping[str, Any]) -> None:
        return None

    def progress(self, stage: str, **fields: Any) -> None:
        return None

    def cleanup(self) -> None:
        if self._dir is not None:
            shutil.rmtree(self._dir, ignore_errors=True)


def _reject_constant(name: str) -> Any:
    raise ValueError(f"JSON 에 허용되지 않는 값: {name}")


def parse_json_body(raw: bytes) -> Any:
    """요청 본문 JSON 파싱. NaN/Infinity 거부. 실패는 ValidationFailed(SCHEMA_INVALID)."""
    try:
        return json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
    except (ValueError, UnicodeDecodeError) as e:
        raise ValidationFailed([make_detail(E.SCHEMA_INVALID, f"요청 본문이 올바른 JSON 이 아닙니다: {e}")]) from e


def _loc(loc: Sequence[Any]) -> str:
    out = ""
    for p in loc:
        out += f"[{p}]" if isinstance(p, int) else (f".{p}" if out else str(p))
    return out


#: (1.7) context 를 싣는 경고 코드 (result.md §4.10 — 1.6 이하 코드는 context 없음). (1.8) 새 경고 6종도 context 가 있다
_WARNING_CONTEXT_CODES = E.WARNING_CODES_1_7 | E.WARNING_CODES_1_8


def _extra_context(code: str, ctx: Mapping[str, Any]) -> dict[str, Any]:
    return context_of(code, ctx)


def _issue_detail(issue: Issue, default_test_key: str | None = None) -> dict[str, Any]:
    ctx = dict(issue.context or {})
    return make_detail(issue.code, issue.message, field=issue.field,
                       test_key=ctx.get("test_key", default_test_key), run_id=ctx.get("run_id"),
                       slot=ctx.get("slot"), param=ctx.get("param"),
                       context=_extra_context(issue.code, ctx) if issue.code in CONTEXT_CODES else None)


def _issue_warning(issue: Issue, default_test_key: str | None = None) -> dict[str, Any]:
    ctx = dict(issue.context or {})
    w: dict[str, Any] = {"code": issue.code, "message": issue.message}
    tk = ctx.get("test_key", default_test_key)
    if tk is not None:
        w["test_key"] = tk
    for k in ("slot", "run_id", "param"):
        if ctx.get(k) is not None:
            w[k] = ctx[k]
    if issue.code in _WARNING_CONTEXT_CODES:
        w["context"] = _extra_context(issue.code, ctx)
    return w


def _plugin_ref(ref: Any, default_name: str) -> tuple[str, dict[str, Any]]:
    if ref is None:
        return default_name, {}
    if isinstance(ref, str):
        return ref, {}
    return ref["name"], dict(ref.get("options") or {})


class _Validator:
    def __init__(self, ctx: ValidationContext, job_id: str) -> None:
        self.ctx, self.cfg, self.reg = ctx, ctx.config, ctx.registry
        self.job_id = job_id
        self.details: list[dict[str, Any]] = []
        self.warnings: list[dict[str, Any]] = []
        self.step_failed: set[int] = set()
        self.req: dict[str, Any] = {}
        # 해석된 중간 결과
        self.specs: dict[str, Any] = {}  # test_key -> TestSpec 인스턴스
        self.recipe_rows: dict[str, dict[str, Any]] = {}  # test_key -> 레시피 행
        self.tests_runs: dict[str, list[RunRecord]] = {}
        self.models: dict[str, Any] = {}  # slot -> MaterialModel 인스턴스
        self.model_names: dict[str, str] = {}
        self.model_options: dict[str, dict[str, Any]] = {}
        self.references: dict[str, NeutralMaterial | None] = {}
        self.ref_blocks: dict[str, dict[str, Any] | None] = {}
        self.names: dict[str, tuple[str, dict[str, Any]]] = {}
        self.geometry: dict[str, dict[str, Any]] = {}  # test_key -> 스냅샷 geometry dict
        self.run_cache: dict[str, RunRecord] = {}
        #: (1.7) MatNexus run 은 조회 설정(원본 모드·필수 x 채널 규칙 입력)까지 같아야 재사용한다
        self.mn_cache: dict[tuple[Any, ...], RunRecord] = {}
        self.source_modes: dict[str, str] = {}  # test_key -> 적용 source_fetch (MatNexus run 시험만)
        self.explicit: dict[str, Any] = {"enabled": False}
        # (1.8) 탄성 직접 산정 요청 해석·MatNexus 대조값 조회 (api.md §4.5.3·§4.6.2)
        self.elastic_method: str = "femu"
        self.elastic_source: str = "computed"
        self.elastic_lookup: str | None = None  # fetch_run_record(elastic_reference=) — None·disabled·record·require
        self.source_blocked = False  # 출처 조건 ⑧ 위반(조회 전 400)
        self.elastic_adopted: dict[str, dict[str, Any]] | None = None
        # (1.8) 압축 μ 해석: test_key -> (해석된 friction, 출처 "test"|"top"|"default")
        self.resolved_friction: dict[str, tuple[dict[str, Any], str]] = {}
        self.family_cache: dict[str, str | None] = {}  # material_id -> MatNexus 재료군 라벨 (요청 하나에서 재료당 1회)

    # ---------------------------------------------------------------- 도우미
    def err(self, code: str, message: str, field: str | None = None, **ctx: Any) -> None:
        self.details.append(make_detail(code, message, field=field, **ctx))

    def warn(self, code: str, message: str, **ctx: Any) -> None:
        w = {"code": code, "message": message}
        w.update({k: v for k, v in ctx.items() if v is not None})
        self.warnings.append(w)

    def has_error_in(self, steps: Iterable[int]) -> bool:
        from .errors import step_of

        s = set(steps)
        return any(step_of(d["code"]) in s for d in self.details)

    def add_issues(self, issues: Iterable[Issue], test_key: str | None = None) -> None:
        for i in issues:
            if i.severity == "error":
                self.details.append(_issue_detail(i, test_key))
            else:
                self.warnings.append(_issue_warning(i, test_key))

    # ================================================================ ① 스키마
    def step1(self, body: Any) -> bool:
        if not isinstance(body, dict):
            self.err(E.SCHEMA_INVALID, "요청 본문은 JSON 객체여야 합니다.")
            return False
        sv = body.get("schema_version")
        if not isinstance(sv, str) or not re.match(r"^\d+\.\d+$", sv):
            self.err(E.SCHEMA_INVALID, "schema_version 은 \"MAJOR.MINOR\" 문자열이어야 합니다.", "schema_version")
            return False
        major, minor = (int(p) for p in sv.split("."))
        if major != SCHEMA_MAJOR or minor > SCHEMA_MINOR:
            self.err(E.SCHEMA_VERSION_UNSUPPORTED, f"지원하지 않는 schema_version {sv!r} (서버 {SCHEMA_VERSION})", "schema_version")
            return False
        shorthand = [k for k in SHORTHAND_FIELDS if k in body]
        data = dict(body)
        prefix_strip = False
        if "tests" in data:
            if shorthand:
                self.err(E.SCHEMA_INVALID, f"tests 와 단일 시험 약식 필드를 함께 쓸 수 없습니다: {shorthand}", "tests")
                return False
        elif shorthand:
            t = {k: data.pop(k) for k in shorthand}
            t["test_key"] = "t1"
            data["tests"] = [t]
            prefix_strip = True
        else:
            data.setdefault("tests", [])
        try:
            model = CalibrationRequest.model_validate(data)
        except ValidationError as e:
            for er in e.errors():
                f = _loc(er["loc"])
                if prefix_strip and f.startswith("tests[0]"):
                    f = f[len("tests[0]"):].lstrip(".")
                if er["type"] == "extra_forbidden":
                    msg = "정의되지 않은 필드입니다."
                else:
                    msg = er["msg"]
                self.err(E.SCHEMA_INVALID, msg, f or None)
            return False
        self.req = model.model_dump(mode="json", exclude_none=True)
        self.shorthand = prefix_strip
        self._step1_elastic()
        # 개수 제약
        a = self.cfg
        if not 1 <= len(model.tests) <= a.get("api.max_tests_per_job"):
            self.err(E.SCHEMA_INVALID, f"tests 는 1..{a.get('api.max_tests_per_job')}개여야 합니다.", "tests")
        if not 1 <= len(model.materials.slots) <= a.get("api.max_slots"):
            self.err(E.SCHEMA_INVALID, f"materials.slots 는 1..{a.get('api.max_slots')}개여야 합니다.", "materials.slots")
        seen_keys: set[str] = set()
        for i, t in enumerate(model.tests):
            base = "" if (prefix_strip and i == 0) else f"tests[{i}]."
            key = t.test_key or f"t{i + 1}"
            self.req["tests"][i]["test_key"] = key
            if key in seen_keys:
                self.err(E.SCHEMA_INVALID, f"test_key 중복: {key!r}", f"{base}test_key")
            seen_keys.add(key)
            has_ids, has_inline = t.test_run_ids is not None, t.inline_runs is not None
            if has_ids == has_inline:
                self.err(E.SCHEMA_INVALID, "test_run_ids 와 inline_runs 중 정확히 하나만 있어야 합니다.", f"{base}test_run_ids")
            else:
                n = len(t.test_run_ids if has_ids else t.inline_runs)  # type: ignore[arg-type]
                if not 1 <= n <= a.get("api.max_runs_per_test"):
                    self.err(E.SCHEMA_INVALID, f"run 은 1..{a.get('api.max_runs_per_test')}개여야 합니다.",
                             f"{base}{'test_run_ids' if has_ids else 'inline_runs'}", test_key=key)
            for j, rid in enumerate(t.test_run_ids or []):
                if not _UUID_RE.match(rid):
                    self.err(E.SCHEMA_INVALID, f"MatNexus TestRun ID(UUID) 형식이 아닙니다: {rid!r}", f"{base}test_run_ids[{j}]")
            if has_inline and t.source_fetch is not None:
                self.err(E.SCHEMA_INVALID, "source_fetch 는 MatNexus run(test_run_ids)에만 쓸 수 있습니다 (inline_runs 와 함께 쓸 수 없음).",
                         f"{base}source_fetch", test_key=key)
            keys = [r.run_key for r in (t.inline_runs or [])]
            if len(set(keys)) != len(keys):
                self.err(E.SCHEMA_INVALID, "inline_runs 의 run_key 가 중복됩니다.", f"{base}inline_runs", test_key=key)
            g = t.geometry
            if g.kind == "layered_box" and not g.layers:
                self.err(E.SCHEMA_INVALID, "layered_box 는 layers 가 필요합니다.", f"{base}geometry.layers", test_key=key)
            if g.kind == "stp" and not g.file_id:
                self.err(E.SCHEMA_INVALID, "stp 는 file_id 가 필요합니다.", f"{base}geometry.file_id", test_key=key)
            self._step1_test_v14(self.req["tests"][i], base, key)
        names = [s.slot for s in model.materials.slots]
        if len(set(names)) != len(names):
            self.err(E.SCHEMA_INVALID, "materials.slots 의 slot 이름이 중복됩니다.", "materials.slots")
        if model.friction is not None and model.friction.share_with is not None:
            self.err(E.FRICTION_SHARE_INVALID, "최상위 friction 에는 share_with 를 쓸 수 없습니다 (시험별 tests[].friction 에서만).",
                     "friction.share_with")
        if model.explicit_check is not None and model.explicit_check.tests is not None:
            for k in model.explicit_check.tests:
                if k not in seen_keys:
                    self.err(E.SCHEMA_INVALID, f"explicit_check.tests 의 {k!r} 는 tests 에 없습니다.", "explicit_check.tests")
        return not self.has_error_in([1])

    def _step1_elastic(self) -> None:
        """(1.8) `elastic.window`·`user_window` 모양 (api.md §4.6.2·§7.4 `ELASTIC_WINDOW_INVALID`, context `{reason}`)."""
        el = self.req.get("elastic") or {}
        win, uw = el.get("window"), el.get("user_window")
        reason: str | None = None
        msg = ""
        if win == "user" and uw is None:
            reason, msg = "missing_user_window", "elastic.window = user 이면 elastic.user_window 가 필요합니다."
        elif win != "user" and uw is not None:
            reason, msg = "unexpected_user_window", "elastic.user_window 는 elastic.window = user 일 때만 쓸 수 있습니다."
        elif uw is not None:
            keys = list(uw)
            if len(keys) != 1:
                reason, msg = "axis", f"elastic.user_window 는 strain·stress·displacement 중 키 하나여야 합니다 (지금 {len(keys)}개)."
            else:
                lo, hi = (uw[keys[0]] + [None, None])[:2]
                finite = all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (lo, hi))
                if not (finite and 0 <= lo < hi):
                    reason, msg = "range", f"elastic.user_window.{keys[0]} 는 0 <= lo < hi 인 유한한 두 수여야 합니다."
        if reason is not None:
            self.err(E.ELASTIC_WINDOW_INVALID, msg, "elastic.user_window" if reason != "missing_user_window" else "elastic.window",
                     context={"reason": reason})

    def _step1_test_v14(self, t: Mapping[str, Any], base: str, key: str) -> None:
        """(1.4) 시험 단위 요청 필드의 구조 검사: 기하 필드 조합, run_scalars, extensometer, compliance."""
        g = t["geometry"]
        kind = g["kind"]
        if kind != "auto":
            self._check_geometry_fields(t, base, key, kind)
        # run_scalars: run_id 는 test_run_ids 원소, 키는 알려진 스칼라, 값은 0 보다 큰 유한값
        rs = t.get("run_scalars") or {}
        ids = set(t.get("test_run_ids") or [])
        inline = {f"inline:{r['run_key']}": r for r in (t.get("inline_runs") or [])}
        for rid, vals in rs.items():
            f = f"{base}run_scalars.{rid}"
            if rid not in ids:
                if rid in inline or f"inline:{rid}" in inline:
                    r = inline.get(rid) or inline[f"inline:{rid}"]
                    msg = (f"inline run {rid!r} 의 스칼라는 InlineRun.scalars 로 주세요 (run_scalars 와 중복 지정 불가)."
                           if r.get("scalars") else f"run_scalars 는 MatNexus 시험 run 용입니다. inline run {rid!r} 는 InlineRun.scalars 를 쓰세요.")
                else:
                    msg = f"run_scalars 의 run_id {rid!r} 가 이 시험의 test_run_ids 에 없습니다."
                self.err(E.SCALAR_INPUT_INVALID, msg, f, test_key=key, run_id=rid)
                continue
            for k, v in vals.items():
                if k not in SCALAR_KEYS:
                    self.err(E.SCALAR_INPUT_INVALID, f"알 수 없는 스칼라 키 {k!r} (허용: {sorted(SCALAR_KEYS)})", f"{f}.{k}", test_key=key, run_id=rid)
                elif not (math.isfinite(v) and v > 0):
                    self.err(E.SCALAR_INPUT_INVALID, f"스칼라 {k} 는 0 보다 큰 유한한 수여야 합니다: {v!r}", f"{f}.{k}", test_key=key, run_id=rid)
        # extensometer
        ext = t.get("extensometer")
        if ext is not None:
            f = f"{base}extensometer"
            if t["test_type"] != "compression":
                self.err(E.EXTENSOMETER_INVALID, "extensometer 는 압축 시험에서만 쓸 수 있습니다.", f, test_key=key)
            if t.get("displacement_channel") == "displacement":
                self.err(E.EXTENSOMETER_INVALID, "extensometer 와 displacement_channel=displacement 는 함께 쓸 수 없습니다 (의도 불일치).",
                         f, test_key=key)
            if not ext["gauge_length"] > 0:
                self.err(E.EXTENSOMETER_INVALID, f"게이지 길이는 0 보다 커야 합니다: {ext['gauge_length']:g}", f"{f}.gauge_length", test_key=key)
        # compliance 경계
        comp = t.get("compliance")
        if comp is not None and comp["mode"] == "identify":
            f = f"{base}compliance"
            lo, hi, init = comp.get("lower"), comp.get("upper"), comp.get("initial")
            for label, v in (("lower", lo), ("upper", hi), ("initial", init)):
                if v is not None and not v > 0:
                    self.err(E.SCHEMA_INVALID, f"compliance.{label} 는 0 보다 커야 합니다(m/N): {v:g}", f"{f}.{label}", test_key=key)
            if lo is not None and hi is not None and not lo < hi:
                self.err(E.SCHEMA_INVALID, f"compliance.lower({lo:g}) 는 upper({hi:g}) 보다 작아야 합니다.", f, test_key=key)
            if init is not None and ((lo is not None and init < lo) or (hi is not None and init > hi)):
                self.err(E.SCHEMA_INVALID, "compliance.initial 이 [lower, upper] 밖입니다.", f"{f}.initial", test_key=key)

    def _check_geometry_fields(self, t: Mapping[str, Any], base: str, key: str, kind: str) -> None:
        """(1.4) kind 와 맞지 않는 기하 필드 조합 -> SCHEMA_INVALID (api.md §4.4)."""
        g = t["geometry"]
        gf = f"{base}geometry"
        allowed = _KIND_DIRECT.get(kind, frozenset())
        if kind in _KIND_DIRECT and g.get("dimensions") is not None:
            self.err(E.SCHEMA_INVALID, f"{kind} 는 dimensions 객체를 쓰지 않습니다 (height·diameter 등 직접 필드).", f"{gf}.dimensions", test_key=key)
        for d in _DIRECT_DIMS:
            if d in g and d not in allowed:
                self.err(E.SCHEMA_INVALID, f"형상 {kind} 에서 쓰지 않는 필드입니다: {d}", f"{gf}.{d}", test_key=key)

    def field_prefix(self, i: int) -> str:
        return "" if (getattr(self, "shorthand", False) and i == 0) else f"tests[{i}]."

    # ================================================================ ② 레지스트리 이름
    def step2(self) -> None:
        cfg, reg = self.cfg, self.reg
        self.plasticity_mode = self.req.get("plasticity_mode") or cfg.get("engine.default_plasticity_mode")
        self.names["optimizer"] = _plugin_ref(self.req.get("optimizer"), cfg.get("engine.stages.plastic.optimizer"))
        self.names["elastic_optimizer"] = _plugin_ref(self.req.get("elastic_optimizer"), cfg.get("engine.stages.elastic.optimizer"))
        self.names["solver"] = _plugin_ref(self.req.get("solver"), cfg.get("engine.default_solver"))
        for fld, key, ptype, code in (("optimizer", "optimizer", "optimizer", E.OPTIMIZER_UNKNOWN),
                                      ("elastic_optimizer", "elastic_optimizer", "optimizer", E.OPTIMIZER_UNKNOWN),
                                      ("solver", "solver", "solver", E.SOLVER_UNKNOWN)):
            name, _ = self.names[key]
            try:
                reg.enabled_entry(ptype, name)
            except UnknownPluginError:
                self.err(code, f"등록되지 않았거나 비활성인 {ptype}: {name!r}", fld)
        for i, t in enumerate(self.req["tests"]):
            tk = t["test_key"]
            try:
                reg.enabled_entry("test_spec", t["test_type"])
            except UnknownPluginError:
                self.err(E.TEST_TYPE_UNKNOWN, f"등록되지 않았거나 비활성인 TestSpec: {t['test_type']!r}",
                         self.field_prefix(i) + "test_type", test_key=tk)
                continue
            try:
                self.specs[tk] = reg.create("test_spec", t["test_type"], {})
            except Exception as e:  # noqa: BLE001 - 플러그인 초기화 실패는 요청 오류로 보고
                self.err(E.TEST_TYPE_UNKNOWN, f"TestSpec {t['test_type']!r} 를 초기화할 수 없습니다: {e}",
                         self.field_prefix(i) + "test_type", test_key=tk)
        ctx = {"plasticity_mode": self.plasticity_mode}
        for i, s in enumerate(self.req["materials"]["slots"]):
            f = f"materials.slots[{i}].material_model"
            try:
                entry = reg.enabled_entry("material_model", s["material_model"], ctx)
            except UnknownPluginError:
                self.err(E.MATERIAL_MODEL_UNKNOWN, f"등록되지 않았거나 비활성인 재료 모델: {s['material_model']!r}", f, slot=s["slot"])
                continue
            self.model_names[s["slot"]] = entry.name
            self.model_options[s["slot"]] = reg.merged_options("material_model", entry.name, s.get("options"))

    # ================================================================ ③ 레시피
    def step3(self) -> None:
        repo = self.ctx.recipes
        for i, t in enumerate(self.req["tests"]):
            tk, f = t["test_key"], self.field_prefix(i) + "recipe"
            rid, _, ver = t["recipe"].partition("@")
            row = repo.get_best(rid, int(ver))
            if row is None:
                self.err(E.RECIPE_NOT_FOUND, f"등록되지 않은 레시피: {t['recipe']}", f, test_key=tk)
                continue
            if row["status"] == RETIRED:
                self.err(E.RECIPE_RETIRED, f"폐기된 레시피입니다: {t['recipe']}", f, test_key=tk)
                continue
            if row["status"] != ACTIVE:
                self.err(E.RECIPE_NOT_ACTIVE, f"사용 가능한(active) 레시피가 아닙니다 ({row['status']}): {t['recipe']}", f, test_key=tk)
                continue
            self.recipe_rows[tk] = row
            man = row["manifest"]
            if man["test_type"] != t["test_type"]:
                self.err(E.RECIPE_TEST_TYPE_MISMATCH,
                         f"레시피 test_type {man['test_type']!r} 가 요청 {t['test_type']!r} 와 다릅니다.", f, test_key=tk)
            params = {p["name"]: p for p in man["parameters"]}
            for name, val in (t.get("recipe_params") or {}).items():
                pf = self.field_prefix(i) + f"recipe_params.{name}"
                if name not in params:
                    self.err(E.RECIPE_PARAM_UNKNOWN, f"레시피에 없는 파라미터: {name!r}", pf, test_key=tk, param=name)
                    continue
                lo, hi = params[name]["range"]
                if not lo <= val <= hi:
                    self.err(E.RECIPE_PARAM_OUT_OF_RANGE, f"{name}={val} 가 레시피 범위 [{lo}, {hi}] 밖입니다.", pf, test_key=tk, param=name)

    # ================================================================ ④ 슬롯
    def step4(self) -> None:
        cfg = self.cfg
        mat = self.req["materials"]
        slots = mat["slots"]
        names = {s["slot"] for s in slots}
        if not any(s["role"] == "identify" for s in slots):
            self.err(E.SLOT_NO_IDENTIFY, "식별할(identify) 슬롯이 하나도 없습니다.", "materials.slots")
        if mat["mode"] == "A" and len(slots) >= 2:
            self.err(E.MODE_A_MULTI_SLOT, "모드 A 는 슬롯 1개(단일 등가)만 허용합니다.", "materials.slots")
        for i, t in enumerate(self.req["tests"]):
            tk = t["test_key"]
            man = self.recipe_rows.get(tk, {}).get("manifest")
            used: set[str] = {la["slot"] for la in (t["geometry"].get("layers") or [])} | \
                {b["slot"] for b in (t["geometry"].get("body_slots") or [])}
            if mat["mode"] == "A" and len(used) >= 2:
                self.err(E.MODE_A_MULTI_SLOT, "모드 A 에서 형상 영역이 둘 이상의 슬롯에 매핑됩니다.",
                         self.field_prefix(i) + "geometry", test_key=tk)
            for u in sorted(used - names):
                self.err(E.SLOT_UNKNOWN, f"형상이 가리키는 슬롯 {u!r} 이 materials.slots 에 없습니다.",
                         self.field_prefix(i) + "geometry", test_key=tk, slot=u)
            if man is None:
                continue
            man_slots = {s["slot"] for s in man["material_slots"]}
            for j, s in enumerate(slots):
                if s["slot"] not in man_slots:
                    self.err(E.SLOT_UNKNOWN, f"슬롯 {s['slot']!r} 가 레시피 {t['recipe']} 의 material_slots 에 없습니다.",
                             f"materials.slots[{j}].slot", test_key=tk, slot=s["slot"])
            for m in sorted(man_slots - names):
                self.err(E.SLOT_UNASSIGNED, f"레시피 슬롯 {m!r} 에 대응하는 materials.slots 항목이 없습니다.",
                         "materials.slots", test_key=tk, slot=m)
        density_default = float(cfg.get("material.default_density_kg_m3"))
        lo, hi = cfg.get("material.default_E_range_pa")
        for j, s in enumerate(slots):
            f = f"materials.slots[{j}]"
            ref = s.get("reference")
            el = (ref or {}).get("elastic") or {}
            if s["role"] == "fixed" and (ref is None):
                self.err(E.FIXED_SLOT_REFERENCE_MISSING, "fixed 슬롯은 reference(기준 카드)가 필요합니다.", f"{f}.reference", slot=s["slot"])
                continue
            if el.get("poisson_ratio") is None:
                self.err(E.POISSON_RATIO_REQUIRED, "reference.elastic.poisson_ratio 는 식별하지 않는 입력값이라 필수입니다.",
                         f"{f}.reference.elastic.poisson_ratio", slot=s["slot"])
                continue
            if s["role"] == "fixed" and el.get("youngs_modulus") is None:
                self.err(E.FIXED_SLOT_REFERENCE_MISSING, "fixed 슬롯의 reference.elastic.youngs_modulus 가 필요합니다.",
                         f"{f}.reference.elastic.youngs_modulus", slot=s["slot"])
                continue
            density = el.get("density")
            if density is None:
                density = density_default
                self.warn(E.DENSITY_DEFAULTED, f"슬롯 {s['slot']!r} 의 density 가 없어 기본값 {density_default:g} kg/m^3 를 썼습니다.",
                          slot=s["slot"])
            young = el.get("youngs_modulus")
            if young is None:  # identify: 식별 대상이라 값이 의미 없다 -> 기본 범위의 로그 중앙을 자리표시값으로 쓴다
                young = math.sqrt(float(lo) * float(hi))
            blocks = {"elastic": {"youngs_modulus": float(young), "poisson_ratio": float(el["poisson_ratio"]),
                                  "density": float(density)},
                      "table": (ref or {}).get("table") if s["role"] == "fixed" else None,
                      "rate_table": (ref or {}).get("rate_table") if s["role"] == "fixed" else None}
            try:
                nm = neutral_from_card_blocks(blocks)
            except CardBlocksError as e:
                self.err(E.SCHEMA_INVALID, f"reference 형식 오류: {e}", f"{f}.reference", slot=s["slot"])
                continue
            for v in neutral_material_violations(nm):
                self.err(E.SCHEMA_INVALID, f"reference 가 재료 불변식을 위반합니다: {v}", f"{f}.reference", slot=s["slot"])
            self.references[s["slot"]] = nm
            self.ref_blocks[s["slot"]] = nm.to_card_blocks()
        # 재료 모델 인스턴스 (param_space·capabilities 용)
        for j, s in enumerate(slots):
            name = self.model_names.get(s["slot"])
            if name is None or s["slot"] not in self.references:
                continue
            try:
                model = self.reg.create("material_model", name, self.model_options[s["slot"]])
                model.bind(self.references[s["slot"]])
            except Exception as e:  # noqa: BLE001
                self.err(E.SCHEMA_INVALID, f"재료 모델 {name!r} 옵션/초기화 오류: {e}", f"materials.slots[{j}].options", slot=s["slot"])
                continue
            self.models[s["slot"]] = model
        # 모드 B (1.4): plastic 변수를 가진 identify 슬롯 수 상한 (MODE_B_PLASTIC_UNSUPPORTED 는 더 이상 내지 않는다)
        if mat["mode"] == "B":
            plastic_slots: list[str] = []
            for j, s in enumerate(slots):
                model = self.models.get(s["slot"])
                if s["role"] != "identify" or model is None:
                    continue
                fixed = {k for k, p in (s.get("params") or {}).items() if p.get("fixed_value") is not None}
                if any(p.stage == "plastic" and p.name not in fixed for p in model.param_space().params):
                    plastic_slots.append(s["slot"])
            limit = int(cfg.get("material.mode_b.max_plastic_slots"))
            if len(plastic_slots) > limit:
                self.err(E.MODE_B_PLASTIC_SLOTS_EXCEEDED,
                         f"모드 B 에서 소성 변수를 식별하는 슬롯이 {len(plastic_slots)}개입니다 (상한 {limit}): {plastic_slots}",
                         "materials.slots")

    # ================================================================ ⑤ 시험 데이터
    def _test_spec_keys(self, matnexus_key: str) -> list[str]:
        out = []
        for e in self.reg.entries("test_spec", enabled_only=True):
            try:
                cls = self.reg.plugin_class("test_spec", e.name)
            except Exception:  # noqa: BLE001
                continue
            if matnexus_key in tuple(getattr(cls, "matnexus_test_type_keys", ())):
                out.append(e.name)
        return out

    def source_mode(self, t: Mapping[str, Any]) -> str:
        """(1.7) 적용 `source_fetch`: 요청 값 > 설정 `matnexus.source_fetch` (api.md §4.2)."""
        return str(t.get("source_fetch") or self.cfg.get("matnexus.source_fetch"))

    def _x_selector(self, t: Mapping[str, Any]) -> tuple[Any, tuple[Any, ...]]:
        """(1.7) 필수 x 채널을 정하는 함수(채널 목록 -> 채널)와 그 입력 서명. 규칙은 TestSpec 의 공개 함수(복제 금지, api.md §4.5.2 6).

        굽힘 = testspec.md §6(`displacement_channel`, 설정 `prefer_deflection`), 압축 = §13.3(+ `prefer_strain`, `extensometer`).
        선택 함수가 없는 시험 종류는 None(필수 채널 = force 만)."""
        tt = t["test_type"]
        dc = t.get("displacement_channel", "auto")
        if tt == "bending":
            pd = bool(self.cfg.get("testspec.bending.prefer_deflection"))
            return (lambda chans: _bending_spec.select_displacement_channel(chans, dc, prefer_deflection=pd)), (tt, dc, pd)
        if tt == "compression":
            ps = bool(self.cfg.get("testspec.compression.prefer_strain"))
            ext = t.get("extensometer") is not None
            return ((lambda chans: _compression_spec.select_displacement_channel(chans, dc, prefer_strain=ps, extensometer=ext)),
                    (tt, dc, ps, ext))
        return None, (tt,)

    def _load_runs(self, i: int, t: Mapping[str, Any]) -> list[RunRecord] | None:
        tk = t["test_key"]
        pre = self.field_prefix(i)
        runs: list[RunRecord] = []
        ok = True
        if t.get("test_run_ids") is not None:
            client = self.ctx.matnexus
            mode = self.source_mode(t)
            self.source_modes[tk] = mode
            select_x, sig = self._x_selector(t)
            for j, rid in enumerate(t["test_run_ids"]):
                f = f"{pre}test_run_ids[{j}]"
                key = ((rid, mode) if mode == "off" else (rid, mode, sig)) + (self.elastic_lookup,)
                if key in self.mn_cache:
                    runs.append(self.mn_cache[key])
                    continue
                if client is None:
                    raise UpstreamUnavailable("MatNexus 클라이언트가 설정되지 않았습니다.")
                try:
                    rec = client.fetch_run_record(rid, source_fetch=mode, select_x=select_x,
                                                  **({"elastic_reference": self.elastic_lookup} if self.elastic_lookup else {}))
                except RunNotFound:
                    self.err(E.RUN_NOT_FOUND, f"MatNexus 에서 시험 run 을 찾을 수 없습니다: {rid}", f, test_key=tk, run_id=rid)
                    ok = False
                    continue
                except RunUnreadable as e:
                    self.err(E.RUN_UNREADABLE, f"MatNexus run 을 읽을 수 없습니다: {e}", f, test_key=tk, run_id=rid)
                    ok = False
                    continue
                except SourceContentError as e:  # (1.7) source_fetch = require 의 원본 내용 실패
                    self.err(e.code or E.SOURCE_NOT_AVAILABLE, f"MatNexus 원본 곡선을 쓸 수 없습니다: {e.message}", f,
                             test_key=tk, run_id=rid, context=e.context)
                    ok = False
                    continue
                self.mn_cache[key] = rec
                runs.append(rec)
        else:
            limit = int(self.cfg.get("api.inline_max_points"))
            for j, ir in enumerate(t["inline_runs"]):
                f = f"{pre}inline_runs[{j}]"
                points = max((len(ch.get("values") or []) for ch in (ir.get("channels") or {}).values()), default=0)
                if points > limit:  # (1.7) 서버가 대신 줄이지 않는다 (api.md §4.5)
                    self.err(E.CURVE_TOO_MANY_POINTS,
                             f"inline run {ir['run_key']!r} 의 채널 점 수 {points} 가 상한 api.inline_max_points={limit} 를 넘습니다 "
                             "(원본을 줄이지 말고 설정 상한을 올리세요).",
                             f + ".channels", test_key=tk, run_id=f"inline:{ir['run_key']}",
                             context={"run_key": ir["run_key"], "points": points, "limit": limit})
                    ok = False
                    continue
                try:
                    rec = normalize_inline_run(ir)
                except InlineRunError as e:
                    self.err(e.code, e.message, f + (f".{e.field}" if e.field else ""), test_key=tk, run_id=f"inline:{ir['run_key']}")
                    ok = False
                    continue
                prev = self.run_cache.get(rec.run_id)
                if prev is not None and prev.fetched_hash != rec.fetched_hash:
                    self.err(E.SCHEMA_INVALID, f"inline run_key {ir['run_key']!r} 가 다른 시험에서 다른 데이터로 쓰였습니다 (잡 안에서 고유해야 함).",
                             f, test_key=tk)
                    ok = False
                    continue
                self.run_cache[rec.run_id] = rec
                runs.append(rec)
        return runs if ok else None

    def step5(self) -> None:
        for i, t in enumerate(self.req["tests"]):
            tk = t["test_key"]
            spec = self.specs.get(tk)
            row = self.recipe_rows.get(tk)
            if spec is None or row is None:
                continue
            man = row["manifest"]
            pre = self.field_prefix(i)
            runs = self._load_runs(i, t)
            if runs is None:
                continue
            self._curve_source_warnings(tk, runs)
            rs = t.get("run_scalars") or {}
            if rs:  # (1.4) MatNexus run 스칼라 측정값을 RunRecord.scalars 로 (이 시험 안에서만)
                runs = [_with_scalars(r, rs.get(r.run_id)) for r in runs]
            self.tests_runs[tk] = runs
            my_keys = tuple(getattr(self.reg.plugin_class("test_spec", spec.name), "matnexus_test_type_keys", ()))
            for r in runs:
                if r.test_type_key in my_keys:
                    continue
                if not self._test_spec_keys(r.test_type_key):
                    self.err(E.TEST_TYPE_UNMAPPED, f"MatNexus 시험 종류 {r.test_type_key!r} 에 대응하는 TestSpec 이 없습니다.",
                             pre + "test_run_ids", test_key=tk, run_id=r.run_id)
                else:
                    self.err(E.RUN_TEST_TYPE_MISMATCH,
                             f"run 의 시험 종류 {r.test_type_key!r} 가 요청 test_type {t['test_type']!r} 와 맞지 않습니다.",
                             pre + "test_run_ids", test_key=tk, run_id=r.run_id)
            dim_to_param = {p["matnexus_key"]: p for p in man["parameters"] if p.get("matnexus_key")}
            overrides = t.get("recipe_params") or {}
            geo_dims = {**(t["geometry"].get("dimensions") or {}),
                        **{d: t["geometry"][d] for d in _DIRECT_DIMS if d in t["geometry"]}}
            req_channels = spec.required_channels()
            req_dims = spec.required_dimensions()
            dc = t.get("displacement_channel", "auto")
            for r in runs:
                for group in req_channels:
                    if not any(c in r.channels for c in group):
                        self.err(E.CHANNEL_MISSING, f"필수 채널 없음: {' 또는 '.join(group)}", pre + "test_run_ids",
                                 test_key=tk, run_id=r.run_id)
                if dc in ("displacement", "deflection", "strain") and dc not in r.channels:
                    self.err(E.DISPLACEMENT_CHANNEL_UNAVAILABLE, f"지정한 변위 채널 {dc!r} 이 run 에 없습니다.",
                             pre + "displacement_channel", test_key=tk, run_id=r.run_id)
                eff = {**r.specimen_dimensions, **geo_dims}
                ext = t.get("extensometer")
                if ext is not None and eff.get("height") is not None and ext["gauge_length"] > 0 and ext["gauge_length"] >= eff["height"]:
                    self.err(E.EXTENSOMETER_INVALID, f"게이지 길이 {ext['gauge_length']:g} 가 초기 높이 {eff['height']:g} 이상입니다.",
                             pre + "extensometer.gauge_length", test_key=tk)
                bd, d0 = r.scalars.get("barrel_diameter"), eff.get("diameter")
                if bd is not None and d0 is not None and bd <= d0:
                    self.err(E.SCALAR_INPUT_INVALID, f"barrel_diameter {bd:g} 가 초기 지름 {d0:g} 이하입니다.",
                             pre + "run_scalars", test_key=tk, run_id=r.run_id)
                for dim in req_dims:
                    p = dim_to_param.get(dim)
                    has = dim in eff or (p is not None and p["name"] in overrides)
                    if not has:
                        self.err(E.SPECIMEN_DIMENSION_MISSING, f"필수 시편 치수 {dim!r} 가 없습니다 (MatNexus 시편 치수·geometry.dimensions·recipe_params).",
                                 pre + "test_run_ids", test_key=tk, run_id=r.run_id)
                # MatNexus 치수가 레시피 파라미터 범위 밖
                for dim, p in dim_to_param.items():
                    if p["name"] in overrides or dim not in r.specimen_dimensions or dim in geo_dims:
                        continue
                    lo, hi = p["range"]
                    if not lo <= r.specimen_dimensions[dim] <= hi:
                        self.err(E.RECIPE_PARAM_OUT_OF_RANGE,
                                 f"시편 치수 {dim}={r.specimen_dimensions[dim]:g} 가 레시피 파라미터 {p['name']} 범위 [{lo}, {hi}] 밖입니다.",
                                 pre + "test_run_ids", test_key=tk, run_id=r.run_id, param=p["name"])
            # 컴플라이언스 경고 (api.md §4.7 예시 COMPLIANCE_MISSING)
            comp = man.get("compliance") or {}
            has_disp = any("displacement" in r.channels for r in runs)
            if dc != "deflection" and has_disp:
                if comp.get("value_m_per_n") is None:
                    self.warn(E.COMPLIANCE_MISSING, f"레시피 {t['recipe']} 에 컴플라이언스 C 가 없어 보정 없이 실행합니다 (E 신뢰도 낮음).", test_key=tk)
                elif comp.get("instruments"):
                    bad = sorted({r.instrument or "" for r in runs if r.instrument not in comp["instruments"]})
                    if bad:
                        self.warn(E.COMPLIANCE_INSTRUMENT_MISMATCH,
                                  f"run 의 장비 {bad} 가 컴플라이언스 유효 장비 {comp['instruments']} 에 없습니다.", test_key=tk)
            if row["warnings_count"]:
                self.warn(E.RECIPE_WARNINGS, f"레시피 {t['recipe']} 는 등록 시 경고 {row['warnings_count']}건이 있습니다.", test_key=tk)
            # 플러그인 검증 (TestSpec.validate)
            if not self._resolve_kind(i, t, spec, runs):
                continue
            test_input = {k: v for k, v in t.items()}
            fr, fr_src = self._friction_for(t)
            if fr_src != "default":  # 시험별 > 최상위. 둘 다 없으면 TestSpec 기본이 적용되므로 넣지 않는다
                test_input["friction"] = fr
            try:
                self.add_issues(spec.validate(test_input, runs, man), tk)
            except Exception as e:  # noqa: BLE001
                self.err(E.SCHEMA_INVALID, f"TestSpec 검증 중 오류: {e}", pre.rstrip(".") or None, test_key=tk)
        # 같은 run 을 쓰는 시험들이 서로 다른 스칼라를 주면 잡 입력(run 단위 저장)이 모호하다
        by_id: dict[str, tuple[str, RunRecord]] = {}
        for tk, rs_ in self.tests_runs.items():
            for r in rs_:
                prev = by_id.get(r.run_id)
                if prev is not None and prev[1].fetched_hash != r.fetched_hash:
                    if dict(prev[1].scalars) != dict(r.scalars):
                        self.err(E.SCALAR_INPUT_INVALID, f"run {r.run_id} 가 시험 {prev[0]!r}·{tk!r} 에서 서로 다른 스칼라와 함께 쓰였습니다.",
                                 None, test_key=tk, run_id=r.run_id)
                    else:  # (1.7) 원본 조회 설정(source_fetch·변위 채널)이 달라 같은 run 의 곡선이 시험마다 다르게 조회됨
                        self.err(E.SCHEMA_INVALID,
                                 f"run {r.run_id} 가 시험 {prev[0]!r}·{tk!r} 에서 서로 다른 곡선으로 조회되었습니다 "
                                 "(source_fetch·displacement_channel 을 맞추세요).", None, test_key=tk, run_id=r.run_id)
                by_id.setdefault(r.run_id, (tk, r))
        self._dedupe_details()

    def _curve_source_warnings(self, tk: str, runs: Sequence[RunRecord]) -> None:
        """(1.7) 곡선 원천 경고 (api.md §4.5·§4.5.2, result.md §4.10): 원본 대체 `SOURCE_FETCH_FALLBACK`, 축약 입력 `CURVE_DOWNSAMPLED_INPUT`."""
        for r in runs:
            meta = r.specimen_meta or {}
            fb = meta.get("source_fallback")
            if fb:
                self.warn(E.SOURCE_FETCH_FALLBACK,
                          f"MatNexus 원본 곡선을 쓰지 못해 /curve 축약 곡선으로 대체했습니다 (사유 {fb.get('reason')}, {fb.get('cause')}).",
                          test_key=tk, run_id=r.run_id, context=dict(fb))
            if meta.get("curve_source") == CURVE_DOWNSAMPLED:
                self.warn(E.CURVE_DOWNSAMPLED_INPUT,
                          "입력 곡선이 축약·재표본된 곡선입니다 (curve_source=downsampled). 장비 원본 곡선 제출을 권장합니다.",
                          test_key=tk, run_id=r.run_id)

    def _dedupe_details(self) -> None:
        seen: set[tuple[Any, ...]] = set()
        out = []
        for d in self.details:
            k = (d["code"], None if d["code"] in _LOOSE_DEDUPE_CODES else d.get("field"), d.get("test_key"), d.get("run_id"),
                 d.get("slot"), d.get("param"))
            if k in seen:
                continue
            seen.add(k)
            out.append(d)
        self.details = out

    # ---------------------------------------------------------------- (1.4) 마찰 해석
    def _friction_for(self, t: Mapping[str, Any]) -> tuple[dict[str, Any], str]:
        """(해석된 friction, 출처 "test"|"top"|"default"). 우선순위: 시험별 > 최상위 > TestSpec 기본 (api.md §4.2·A-9).
        (1.8) ⑤ 직후 압축 μ 해석이 끝난 시험은 그 결과(출처는 해석 입력의 출처)."""
        if t["test_key"] in self.resolved_friction:
            fr, src = self.resolved_friction[t["test_key"]]
            return dict(fr), src
        if t.get("friction") is not None:
            return dict(t["friction"]), "test"
        top = self.req.get("friction")
        if top is not None:
            return {k: v for k, v in top.items() if k != "share_with"}, "top"
        # (1.8) 압축 friction 생략의 뜻 = 설정 friction_default (testspec.md §13.5). μ 를 쓰지 않는 시험은 fixed(1.3 그대로)
        mode = str(self.cfg.get("testspec.compression.friction_default")) if t["test_type"] in _MU_TEST_TYPES else "fixed"
        return {"mode": mode}, "default"

    def _emits_mu(self, spec: Any, t: Mapping[str, Any], manifest: Mapping[str, Any]) -> bool:
        """TestSpec 이 마찰 변수 μ 를 식별 변수로 내는가 (굽힘은 아님). param_space 로 확인하고 실패하면 이름 규칙."""
        probe = {**t, "friction": {"mode": "identify"}}
        try:
            return any(p.name == "mu" for p in spec.param_space(probe, manifest).params)
        except Exception:  # noqa: BLE001
            return t["test_type"] in _MU_TEST_TYPES

    # ================================================================ (1.8) 탄성 요청 해석·출처 조건 ⑧ (⑤ 조회 전)
    def elastic_setup(self) -> None:
        """방법·출처 해석(요청 > 설정)과 출처 조건 ⑧(⑤ 전, MatNexus 호출 0회, 잡 단위 — api.md §4.5.3), ⑤ 대조값 조회 모드.

        ⑧ 판정 순서: `method_femu`(요청 또는 설정 `femu`) → `not_applicable`(testspec.md §8.9.1 (a)–(d) — `_not_applicable`,
        요청·레지스트리 정보만) → `conflicts_fixed_value`(identify 슬롯 `params.E.fixed_value`). 위반이면 대조값을 조회하지 않는다."""
        el = self.req.get("elastic") or {}
        self.elastic_method = str(el.get("method") or self.cfg.get("engine.elastic_method"))
        self.elastic_source = str(el.get("source") or "computed")
        mode_a = self.req["materials"]["mode"] == "A"
        if self.elastic_source == "matnexus_adopted":
            reason, why = None, ""
            if self.elastic_method == "femu":
                reason, why = "method_femu", "탄성 방식이 femu 입니다 (MatNexus 채택 탄성률은 direct 에서만 출처로 쓸 수 있음)"
            else:
                na = self._not_applicable()
                if na is not None:
                    reason, why = "not_applicable", f"직접 산정 적용 밖 잡입니다 ({na})"
                elif any(s["role"] == "identify" and ((s.get("params") or {}).get("E") or {}).get("fixed_value") is not None
                         for s in self.req["materials"]["slots"]):
                    reason, why = "conflicts_fixed_value", "params.E.fixed_value 와 함께 쓸 수 없습니다"
            if reason is not None:
                self.err(E.ELASTIC_SOURCE_UNAVAILABLE, f"elastic.source = matnexus_adopted 를 쓸 수 없습니다: {why}.", "elastic.source",
                         context=ER.source_context(None, reason))
                self.source_blocked = True
        if not mode_a or self.source_blocked:
            self.elastic_lookup = None  # 모드 B 는 조회하지 않는다(B-42 (k))
        elif self.elastic_source == "matnexus_adopted":
            self.elastic_lookup = "require"
        elif bool(self.cfg.get("matnexus.elastic_reference_fetch")):
            self.elastic_lookup = "record"
        else:
            self.elastic_lookup = "disabled"

    def _not_applicable(self) -> str | None:
        """직접 산정 적용 밖 사유(testspec.md §8.9.1 (a)–(d))를 ⑤ 전에 **요청과 레지스트리 정보만으로** 판정한다(api.md §4.5.3 ⑧ —
        run 채널·MatNexus 치수는 쓰지 않는다). 지원이면 None, 아니면 사유 `mode_b` | `test_type` | `geometry` | `channel` |
        `kinematics_undeclared` | `dynamic`(result.md §4.14 `not_applicable.reason` 이름).

        (a) 요청 `materials.mode`. (b) 시험마다 TestSpec `elastic_support(test_input, geometry_kind, displacement_source)`(메서드가 없는
        1.7 TestSpec 은 `test_type`): `geometry_kind` = 요청 `geometry.kind`(`auto` 는 ⑤-b 에서 cylinder·box 로만 정해지므로 그 둘 중
        하나라도 지원이면 지원), `displacement_source` = 요청 `extensometer` 가 있으면 `extensometer`, 없으면 `crosshead`(신율계가
        없으면 run 채널이 무엇이든 크로스헤드·처짐계·압축계라 지원 판정이 같다). (c) 선택 솔버 `SolverCapabilities.elastic_kinematics`.
        (d) 레시피 매니페스트 `analysis_mode`(있으면) 또는 TestSpec `analysis_mode()` — `dynamic` 이면 적용 밖.
        ②–④ 에서 실패한 시험·솔버(이미 다른 400)는 건너뛴다."""
        if self.req["materials"]["mode"] != "A":
            return "mode_b"
        for t in self.req["tests"]:
            tk = t["test_key"]
            spec = self.specs.get(tk)
            if spec is None:
                continue
            fn = getattr(spec, "elastic_support", None)
            if not callable(fn):
                return "test_type"
            kind = t["geometry"]["kind"]
            source = "extensometer" if t.get("extensometer") is not None else "crosshead"
            reasons = [fn(t, k, source) for k in (("cylinder", "box") if kind == "auto" else (kind,))]
            if all(r is not None for r in reasons):
                return str(reasons[0])
        name, opts = self.names.get("solver", (None, {}))
        try:
            caps = self.reg.create("solver", name, opts).capabilities() if name else None
        except Exception:  # noqa: BLE001 - 솔버 이름·초기화 오류는 ②·⑨ 가 보고한다
            caps = None
        if caps is not None and getattr(caps, "elastic_kinematics", None) is None:
            return "kinematics_undeclared"
        for t in self.req["tests"]:
            tk = t["test_key"]
            man = (self.recipe_rows.get(tk) or {}).get("manifest") or {}
            mode = man.get("analysis_mode")
            spec = self.specs.get(tk)
            if mode is None and spec is not None and callable(getattr(spec, "analysis_mode", None)):
                try:
                    mode = spec.analysis_mode(t, [])
                except Exception:  # noqa: BLE001 - 데이터가 필요한 TestSpec 은 엔진 preflight 가 판정한다
                    mode = None
            if mode == "dynamic":
                return "dynamic"
        return None

    def elastic_resolved(self) -> dict[str, Any]:
        """해석된 요청 `elastic`(api.md §4.6.2, module-boundaries.md §4.1) = `CalibrationSpec.elastic`:
        `{method, method_requested, window, user_window, source, adopted}` — `method` = 요청 > 설정, `method_requested` = 요청 원래 값
        (생략 null — 명시 direct 의 적용 조건 400 과 설정 기본 direct 의 femu 전환을 엔진이 가른다, result.md §4.14), `window` = 요청 값
        (생략 null = 시험 종류별 설정 `testspec.<kind>.elastic_window` 기본 — config_hash 로 재현), `source` = 요청 또는 `computed`,
        `adopted` = `{run_id: {result_id, value}}`(`matnexus_adopted` 충족) 또는 null."""
        el = self.req.get("elastic") or {}
        return {"method": self.elastic_method, "method_requested": el.get("method"), "window": el.get("window"),
                "user_window": el.get("user_window"), "source": self.elastic_source, "adopted": self.elastic_adopted}

    def _modulus_kind(self, t: Mapping[str, Any]) -> str | None:
        try:
            cls = self.reg.plugin_class("test_spec", t["test_type"])
        except Exception:  # noqa: BLE001
            cls = None
        return getattr(cls, "modulus_kind", None) or _MODULUS_KIND.get(t["test_type"])

    def _combine_targets(self) -> dict[str, list[str]]:
        """출처 조건의 결합 대상 U_k(testspec.md §8.9.9) — 제외 규칙 ①–③ 은 엔진과 같은 함수 `engine.elastic_direct.select_targets`
        (미교정 압축 = 크로스헤드·C 없음, μ 분류 = 해석된 friction). 시험 실패(§8.9.8)는 잡 실행 중에야 알므로 모든 시험을 남은 것으로
        본다(보수적 — 더 많은 run 이 조건을 만족해야 함). ③ 은 1.8 기본 μ 설정(`friction_default: fixed`)에서만(엔진 direct 와 같음)."""
        groups: dict[str, list[ED.TestInput]] = {}
        for t in self.req["tests"]:
            kind = self._modulus_kind(t)
            tk = t["test_key"]
            if kind is None or tk not in self.recipe_rows or tk not in self.tests_runs:
                continue
            uncal, mu = False, None
            if t["test_type"] == "compression":
                man = self.recipe_rows[tk]["manifest"]
                comp = man.get("compliance") or {}
                crosshead = self._resolved_channel(t, self.tests_runs.get(tk, [])) == "displacement"
                uncal = crosshead and comp.get("value_m_per_n") is None and (t.get("compliance") or {}).get("mode") != "identify"
                fr, _ = self._friction_for(t)
                if fr.get("share_with") is not None or fr.get("mode") == "identify":
                    mu = "identified"
                elif str(fr.get("source", "")).startswith("recommended_"):
                    mu = "recommended"
                elif fr.get("value") is not None:
                    mu = "input"
                else:
                    mu = "recipe"
            groups.setdefault(kind, []).append(ED.TestInput(tk, kind, (), uncalibrated=uncal, mu_class=mu))
        exclude_recommended = str(self.cfg.get("testspec.compression.friction_default")) == "fixed"
        return {kind: [t.test_key for t in ED.select_targets(U, exclude_recommended=exclude_recommended)[0]]
                for kind, U in groups.items()}

    def step5_elastic_source(self) -> None:
        """(1.8) ⑤ 직후 `elastic.source = matnexus_adopted` 출처 조건 ①–⑦(api.md §4.5.3): 종류 k 마다 U_k 의 모든 run, run 마다 번호 순
        첫 위반을 사유로 400 `ELASTIC_SOURCE_UNAVAILABLE`(details[].run_id). 모두 충족이면 `elastic.adopted = {run_id: {result_id, value}}`."""
        if self.elastic_source != "matnexus_adopted" or self.source_blocked:
            return
        by_key = {t["test_key"]: (i, t) for i, t in enumerate(self.req["tests"])}
        adopted: dict[str, dict[str, Any]] = {}
        bad = False
        for kind, keys in self._combine_targets().items():
            for tk in keys:
                i, t = by_key[tk]
                inline = t.get("inline_runs") is not None
                for j, r in enumerate(self.tests_runs.get(tk, [])):
                    rec = None if inline else (r.specimen_meta or {}).get("matnexus_elastic")
                    ok, why = ER.eligibility(rec, inline=inline)
                    if not ok:
                        reason = why or "not_adopted"
                        f = self.field_prefix(i) + (f"inline_runs[{j}]" if inline else f"test_run_ids[{j}]")
                        self.err(E.ELASTIC_SOURCE_UNAVAILABLE,
                                 f"run 의 MatNexus 채택 탄성률을 {kind} E 출처로 쓸 수 없습니다 (사유 {reason}).", f,
                                 test_key=tk, run_id=r.run_id, context=ER.source_context(rec, reason))
                        bad = True
                    elif rec is not None:
                        adopted[r.run_id] = {"result_id": rec["result_id"], "value": rec["value"]}
        if not bad:
            self.elastic_adopted = adopted

    # ================================================================ (1.8) ⑤ 직후 압축 μ 해석
    def step5_friction(self) -> None:
        """압축 시험마다 μ 해석(api.md §4.6 「압축 μ 해석」). 굽힘 등 μ 를 쓰지 않는 시험은 1.7 그대로."""
        for i, t in enumerate(self.req["tests"]):
            tk = t["test_key"]
            if t["test_type"] != "compression" or tk not in self.tests_runs or tk not in self.recipe_rows:
                continue
            self._resolve_test_friction(i, t)

    def _resolve_test_friction(self, i: int, t: Mapping[str, Any]) -> None:
        """N-B 순수 함수 호출 경계 — 이 시험의 μ 해석은 이 메서드 한 곳에서만 부른다(validation/hooks.py `ResolveFriction` 규약 =
        `testspecs.compression.resolve_compression_friction`). 슬롯 값이 없어 MatNexus 재료군이 필요하면(`needs_family`) 그 시험
        run 의 재료군 라벨을 받아(재료당 1회) 한 번 더 부른다. 결과 Issue(400 `FRICTION_VALUE_REQUIRED`·경고
        `FRICTION_RECOMMENDED_USED`)는 다른 플러그인 Issue 처럼 옮기고, `resolved` 면 해석된 friction 을 해석된 요청·스냅샷에 쓴다.
        함수가 없으면: 1.7 재현 설정(`friction_default: identify`)은 해석하지 않는다(1.7 그대로 — 생략 = 식별, 값 없는 fixed = 레시피
        fric), 1.8 기본은 서버 구성 오류(500) — 운영 경로에 해석 규칙의 사본을 두지 않는다."""
        tk = t["test_key"]
        fd = str(self.cfg.get("testspec.compression.friction_default"))
        fn = self.ctx.hooks.resolve_friction
        if fn is None:
            if fd == "identify":
                return
            raise MatObserverError("압축 μ 해석 함수(testspecs.compression.resolve_compression_friction)가 없습니다.",
                                   code=E.INTERNAL_ERROR)
        aliases = dict(self.cfg.get("matnexus.material_class_aliases") or {})
        kw: dict[str, Any] = {
            "friction_default": fd, "mu_recommended": dict(self.cfg.get("testspec.compression.mu_recommended")),
            "slot_classes": self._slot_classes(tk), "inline_runs": t.get("inline_runs") is not None, "aliases": aliases,
            "test_key": tk, "field_path": self.field_prefix(i) + "friction",
        }
        res = fn(t.get("friction"), self.req.get("friction"), **kw)
        if res.status == "needs_family":
            res = fn(t.get("friction"), self.req.get("friction"), run_families=self._run_families(tk, aliases), **kw)
            if res.status == "needs_family":  # 규약 위반(재료군을 주었는데도 필요하다고 함)
                raise MatObserverError("압축 μ 해석 함수가 재료군을 받고도 needs_family 를 돌려주었습니다.", code=E.INTERNAL_ERROR)
        self.add_issues(res.issues, tk)
        if res.status == "resolved":
            src = "test" if t.get("friction") is not None else ("top" if self.req.get("friction") is not None else "default")
            self.resolved_friction[tk] = (dict(res.friction), src)

    def _slot_classes(self, tk: str) -> list[str | None]:
        """시험이 쓰는 슬롯(레시피 매니페스트 슬롯 중 요청에 있는 것)의 `material_class`(값 없는 슬롯 None), 요청 슬롯 순."""
        man_slots = {s["slot"] for s in self.recipe_rows[tk]["manifest"]["material_slots"]}
        return [s.get("material_class") for s in self.req["materials"]["slots"] if s["slot"] in man_slots]

    def _family_of(self, material_id: str) -> str | None:
        """MatNexus 재료군 라벨(요청 하나에서 서로 다른 재료마다 1회 조회, api.md §4.6). 실패는 502."""
        if material_id not in self.family_cache:
            client = self.ctx.matnexus
            if client is None:
                raise UpstreamUnavailable("MatNexus 클라이언트가 설정되지 않았습니다.")
            self.family_cache[material_id] = client.material_family(material_id)
        return self.family_cache[material_id]

    def _run_families(self, tk: str, aliases: Mapping[str, str]) -> list[str | None]:
        """그 시험 MatNexus run 마다 재료군 라벨(run 의 `material_id` 가 없으면 None), run 순. run 의 `specimen_meta` 에
        `material_family_label`(받은 라벨)·`material_class`(별칭 표 — 설정 `matnexus.material_class_aliases`, 기본 표와 라벨 단위 병합된
        값 — 로 유도, 없으면 null)를 기록한다(api.md §4.5.1)."""
        labels: list[str | None] = []
        out: list[RunRecord] = []
        for r in self.tests_runs.get(tk, []):
            label = self._family_of(r.material_id) if r.material_id else None
            norm = normalize_material_label(label) if isinstance(label, str) else ""
            out.append(dataclasses.replace(r, specimen_meta={**dict(r.specimen_meta or {}), "material_family_label": label,
                                                             "material_class": aliases.get(norm) if norm else None}))
            labels.append(label)
        self.tests_runs[tk] = out
        return labels

    # ================================================================ ⑤-b (1.4) kind 확정
    def _resolve_kind(self, i: int, t: dict[str, Any], spec: Any, runs: Sequence[RunRecord]) -> bool:
        """`geometry.kind = auto` 를 TestSpec 이 확정한다(testspec.md §13.1). 확정 kind 로 요청을 갱신한다. 실패 시 False."""
        g = t["geometry"]
        if g["kind"] != "auto":
            return True
        tk, pre = t["test_key"], self.field_prefix(i)
        fn = getattr(spec, "resolve_geometry_kind", None)
        resolved: Any = None
        if fn is None:
            self.err(E.GEOMETRY_KIND_AMBIGUOUS, f"TestSpec {t['test_type']!r} 는 geometry.kind=auto 를 지원하지 않습니다.",
                     pre + "geometry.kind", test_key=tk)
            return False
        try:
            resolved = fn(dict(g), runs)
        except Exception as e:  # noqa: BLE001
            code = getattr(e, "code", None)
            self.err(code if code in E.VALIDATION_CODES else E.GEOMETRY_KIND_AMBIGUOUS, f"형상 kind 를 확정할 수 없습니다: {e}",
                     pre + "geometry.kind", test_key=tk)
            return False
        if not isinstance(resolved, str) or resolved in ("", "auto"):
            self.err(E.GEOMETRY_KIND_AMBIGUOUS, "MatNexus 단면 모양·치수로 형상 kind 를 정할 수 없습니다.", pre + "geometry.kind", test_key=tk)
            return False
        g["kind_requested"] = "auto"
        g["kind"] = resolved
        self._check_geometry_fields(t, pre, tk, resolved)
        return True

    def step5b(self) -> None:
        """확정된 kind 에 대한 스칼라 응답 규칙: 압축 cylinder 만 (testspec.md §13.6)."""
        for i, t in enumerate(self.req["tests"]):
            tk = t["test_key"]
            kind = t["geometry"]["kind"]
            if t["test_type"] == "compression" and kind == "cylinder":
                continue
            for r in self.tests_runs.get(tk, []):
                if r.scalars:
                    self.err(E.SCALAR_RESPONSE_UNSUPPORTED,
                             f"스칼라 측정값 {sorted(r.scalars)} 는 압축 cylinder 에서만 응답으로 쓸 수 있습니다 (현재 {t['test_type']}·{kind}).",
                             self.field_prefix(i) + "run_scalars", test_key=tk, run_id=r.run_id)
        self._dedupe_details()

    # ================================================================ ⑥ 곡선 품질 (점 수)
    def step6(self) -> None:
        min_pts = int(self.cfg.get("alignment.min_raw_points"))
        for i, t in enumerate(self.req["tests"]):
            tk = t["test_key"]
            for r in self.tests_runs.get(tk, []):
                n = len(r.channels.get("force", ()))
                if n < min_pts:
                    self.err(E.CURVE_TOO_FEW_POINTS, f"곡선 점 수 {n} 가 최소 {min_pts} 보다 적습니다.", self.field_prefix(i) + "test_run_ids",
                             test_key=tk, run_id=r.run_id)

    # ================================================================ ⑦ 형상
    def step7(self) -> None:
        cfg = self.cfg
        tol = float(cfg.get("geometry.layer_sum_rel_tol"))
        for i, t in enumerate(self.req["tests"]):
            tk = t["test_key"]
            spec = self.specs[tk]
            man = self.recipe_rows[tk]["manifest"]
            g = t["geometry"]
            f = self.field_prefix(i) + "geometry"
            kind = g["kind"]
            allowed = tuple(spec.allowed_geometries())
            if kind not in allowed or kind not in man["specimen"]["geometry_kinds"]:
                self.err(E.GEOMETRY_KIND_NOT_ALLOWED,
                         f"형상 종류 {kind!r} 는 허용되지 않습니다 (TestSpec {list(allowed)}, 레시피 {man['specimen']['geometry_kinds']}).",
                         f + ".kind", test_key=tk)
                continue
            for k, v in (g.get("dimensions") or {}).items():
                if not v > 0:
                    self.err(E.GEOMETRY_DIMENSION_INVALID, f"치수 {k}={v} 는 0 보다 커야 합니다.", f"{f}.dimensions.{k}", test_key=tk)
            for d in _DIRECT_DIMS:
                if d in g and not g[d] > 0:
                    self.err(E.GEOMETRY_DIMENSION_INVALID, f"치수 {d}={g[d]} 는 0 보다 커야 합니다.", f"{f}.{d}", test_key=tk)
            if kind == "frustum":
                for d in ("top_diameter", "bottom_diameter"):
                    if d not in g:
                        self.err(E.GEOMETRY_DIMENSION_MISSING, f"frustum 은 {d} 가 필수입니다 (MatNexus 에 해당 치수 키가 없음).",
                                 f"{f}.{d}", test_key=tk)
            if t["test_type"] == "compression" and kind in ("box", "layered_box"):
                for k in sorted(set(g.get("dimensions") or {}) - _COMPRESSION_BOX_KEYS):
                    self.err(E.GEOMETRY_DIMENSION_INVALID, f"압축 {kind} 의 치수 키 {k!r} 는 쓸 수 없습니다 (허용 {sorted(_COMPRESSION_BOX_KEYS)}).",
                             f"{f}.dimensions.{k}", test_key=tk)
            slot_names = {s["slot"] for s in man["material_slots"]}
            layers = g.get("layers") or []
            if kind == "layered_box" and (man.get("symmetry") or {}).get("type") == "eighth":
                seq = [(la["slot"], la["thickness"]) for la in layers]
                if not _is_palindrome(seq, tol):
                    self.err(E.GEOMETRY_SYMMETRY_INCOMPATIBLE,
                             "레시피 대칭이 eighth 인데 layers 가 대칭(슬롯·두께 회문)이 아닙니다.", f"{f}.layers", test_key=tk)
            if kind == "layered_box":
                for k, la in enumerate(layers):
                    if not la["thickness"] > 0:
                        self.err(E.GEOMETRY_DIMENSION_INVALID, f"layers[{k}].thickness 는 0 보다 커야 합니다.", f"{f}.layers[{k}].thickness", test_key=tk)
                    if la["slot"] not in slot_names:
                        self.err(E.SLOT_UNKNOWN, f"layers[{k}].slot {la['slot']!r} 가 레시피에 없습니다.", f"{f}.layers[{k}].slot",
                                 test_key=tk, slot=la["slot"])
                # 적층 합이 맞춰야 하는 치수: 굽힘 thickness, (1.4) 압축은 하중축 z 적층이면 height, y 적층이면 thickness (메셔와 같은 규칙)
                sum_key = "height" if t["test_type"] == "compression" and (g.get("stack_axis") or "z") == "z" else "thickness"
                total_t = (g.get("dimensions") or {}).get(sum_key)
                if total_t is None:
                    vals = [r.specimen_dimensions.get(sum_key) for r in self.tests_runs.get(tk, [])]
                    total_t = next((v for v in vals if v is not None), None)
                s_sum = sum(la["thickness"] for la in layers)
                if total_t is not None and abs(s_sum - total_t) > tol * max(abs(total_t), 1e-30):
                    self.err(E.GEOMETRY_DIMENSION_INVALID,
                             f"layers 두께 합 {s_sum:g} 가 {sum_key} {total_t:g} 와 상대오차 {tol:g} 를 넘게 다릅니다.", f"{f}.layers", test_key=tk)
            if kind == "stp":
                rec = self.ctx.files.get(g["file_id"]) if g.get("file_id") else None
                if rec is None:
                    self.err(E.FILE_NOT_FOUND, f"입력 파일을 찾을 수 없습니다: {g.get('file_id')}", f + ".file_id", test_key=tk)
                    continue
                for k, b in enumerate(g.get("body_slots") or []):
                    if b["slot"] not in slot_names:
                        self.err(E.SLOT_UNKNOWN, f"body_slots[{k}].slot {b['slot']!r} 가 레시피에 없습니다.", f"{f}.body_slots[{k}].slot",
                                 test_key=tk, slot=b["slot"])
            if kind == "stp" and not self.ctx.files.get(g.get("file_id", "")):
                continue
            # 메셔 검증 (치수 필수 키, STP 임포트·바디 수 등)
            mesher_name = kind
            if mesher_name not in self.reg.names("geometry_mesher"):
                self.err(E.GEOMETRY_KIND_NOT_ALLOWED, f"형상 {kind!r} 를 만드는 메셔가 등록되어 있지 않습니다.", f + ".kind", test_key=tk)
                continue
            try:
                mesher = self.reg.create("geometry_mesher", mesher_name, {})
                gdict = self._snapshot_geometry(i, t)
                if kind == "stp":  # 서버 경로는 스냅샷이 아니라 메셔 검증에만 쓴다
                    gdict["stp_path"] = str(self.ctx.files.path(self.ctx.files.get(g["file_id"])))  # type: ignore[arg-type]
                gspec = geometry_spec_from_dict(gdict)
                self.add_issues(mesher.validate(gspec), tk)
            except Exception as e:  # noqa: BLE001
                self.err(E.GEOMETRY_DIMENSION_INVALID, f"형상 검증 중 오류: {e}", f, test_key=tk)
        self._dedupe_details()

    # ================================================================ ⑧ 파라미터·예산
    def step8(self) -> None:
        cfg = self.cfg
        for j, s in enumerate(self.req["materials"]["slots"]):
            model = self.models.get(s["slot"])
            if model is None:
                continue
            space = {p.name: p for p in model.param_space().params}
            for name, ov in (s.get("params") or {}).items():
                f = f"materials.slots[{j}].params.{name}"
                spec = space.get(name)
                if spec is None:
                    self.err(E.PARAM_UNKNOWN, f"재료 모델 {self.model_names[s['slot']]!r} 에 없는 변수: {name!r} (허용: {sorted(space)})",
                             f, slot=s["slot"], param=name)
                    continue
                lo, hi = ov.get("lower", spec.lower), ov.get("upper", spec.upper)
                init = ov.get("initial", spec.initial)
                fixed = ov.get("fixed_value")
                positive = spec.scale == "log" or spec.lower > 0
                bad: list[str] = []
                if lo >= hi:
                    bad.append(f"lower({lo:g}) >= upper({hi:g})")
                if init is not None and not (lo <= init <= hi):
                    bad.append(f"initial {init:g} 가 [{lo:g}, {hi:g}] 밖")
                if positive:
                    for label, v in (("lower", ov.get("lower")), ("upper", ov.get("upper")), ("initial", ov.get("initial")),
                                     ("fixed_value", fixed)):
                        if v is not None and not v > 0:
                            bad.append(f"{label}={v:g} 는 0 보다 커야 하는 물리 변수 ({name})")
                if fixed is not None and not (lo <= fixed <= hi) and ("lower" not in ov and "upper" not in ov):
                    pass  # 고정값은 범위 밖일 수 있다(범위는 θ 에서 빠지므로 무관)
                for b in bad:
                    self.err(E.PARAM_RANGE_INVALID, f"변수 {name}: {b}", f, slot=s["slot"], param=name)
        budget = self.req.get("budget") or {}
        limit = int(cfg.get("budget.max_evaluations_limit"))
        if budget.get("max_evaluations", 0) > limit:
            self.err(E.BUDGET_EXCEEDS_LIMIT, f"max_evaluations {budget['max_evaluations']} 가 상한 {limit} 를 넘습니다.", "budget.max_evaluations")

    # ================================================================ ⑨ 조합
    def step9(self) -> None:
        solver_name, solver_opts = self.names["solver"]
        adapter = None
        try:
            adapter = self.reg.create("solver", solver_name, solver_opts)
            caps = adapter.capabilities()
        except UnknownPluginError:
            adapter = caps = None
        except Exception as e:  # noqa: BLE001
            self.err(E.SOLVER_UNKNOWN, f"솔버 어댑터 {solver_name!r} 를 초기화할 수 없습니다: {e}", "solver")
            adapter = caps = None
        for j, s in enumerate(self.req["materials"]["slots"]):
            model = self.models.get(s["slot"])
            if model is None:
                continue
            if solver_name not in model.capabilities().solvers:
                self.err(E.MATERIAL_SOLVER_INCOMPATIBLE,
                         f"재료 모델 {self.model_names[s['slot']]!r} 는 솔버 {solver_name!r} 를 지원하지 않습니다.",
                         f"materials.slots[{j}].material_model", slot=s["slot"])
        if caps is not None:
            for i, t in enumerate(self.req["tests"]):
                tk = t["test_key"]
                an = self.recipe_rows[tk]["manifest"]["solver"]["analysis"]
                need = {an["primary"]} | ({an["fallback"]} if an["fallback"] != "none" else set())
                miss = sorted(need - set(caps.analysis_modes))
                if miss:
                    self.err(E.SOLVER_ANALYSIS_UNSUPPORTED, f"솔버 {solver_name!r} 가 레시피의 해석 모드 {miss} 를 지원하지 않습니다.",
                             self.field_prefix(i) + "recipe", test_key=tk)
                min_v = self.recipe_rows[tk]["manifest"]["solver"].get("min_version")
                if min_v and adapter is not None:
                    try:
                        have = adapter.solver_version()
                    except Exception:  # noqa: BLE001
                        have = None
                    if have and _version_lt(have, min_v):
                        self.err(E.SOLVER_ANALYSIS_UNSUPPORTED, f"솔버 버전 {have!r} 이 레시피 최소 버전 {min_v!r} 보다 낮습니다.",
                                 self.field_prefix(i) + "recipe", test_key=tk)
        self._step9_friction()
        self._step9_compliance()
        self._step9_family_and_model(caps, solver_name)
        self.step9_explicit(caps)

    # ---------------------------------------------------------------- (1.4) 마찰·컴플라이언스·재료군·모델 차원
    def _step9_friction(self) -> None:
        tests = self.req["tests"]
        by_key = {t["test_key"]: t for t in tests}
        top = self.req.get("friction")
        top_reported = False
        for i, t in enumerate(tests):
            tk = t["test_key"]
            pre = self.field_prefix(i)
            spec = self.specs[tk]
            man = self.recipe_rows[tk]["manifest"]
            fr, src = self._friction_for(t)
            ffield = pre + "friction" if src == "test" else "friction"
            if src == "test" and fr.get("share_with") is not None:
                self._check_share(i, t, fr, by_key)
                continue
            mode = fr.get("mode")
            if mode == "identify":
                if not self._emits_mu(spec, t, man):
                    if src == "top":
                        if not top_reported:
                            self.err(E.FRICTION_IDENTIFY_UNSUPPORTED,
                                     f"friction.mode=identify 를 지원하지 않는 시험 종류가 있습니다 ({t['test_type']} 는 μ 를 식별하지 않음).",
                                     "friction.mode")
                            top_reported = True
                    else:
                        self.err(E.FRICTION_IDENTIFY_UNSUPPORTED, f"{t['test_type']} 시험은 friction.mode=identify 를 지원하지 않습니다.",
                                 ffield + ".mode", test_key=tk)
                    continue
                lo, hi, init = fr.get("lower"), fr.get("upper"), fr.get("initial")
                if lo is not None and hi is not None and not lo < hi:
                    self.err(E.PARAM_RANGE_INVALID, f"friction lower({lo:g}) 는 upper({hi:g}) 보다 작아야 합니다.", ffield, test_key=tk, param="mu")
                if init is not None and ((lo is not None and init < lo) or (hi is not None and init > hi)):
                    self.err(E.PARAM_RANGE_INVALID, f"friction initial({init:g}) 가 [lower, upper] 밖입니다.", ffield + ".initial", test_key=tk, param="mu")
            elif mode == "fixed" and fr.get("value") is not None:
                if "fric" not in {p["name"] for p in man["parameters"]}:
                    self.err(E.RECIPE_PARAM_UNKNOWN, "friction.value 를 받을 레시피 파라미터 fric 이 없습니다.", ffield + ".value",
                             test_key=tk, param="fric")

    def _check_share(self, i: int, t: Mapping[str, Any], fr: Mapping[str, Any], by_key: Mapping[str, Mapping[str, Any]]) -> None:
        """`friction.share_with` 규칙 (testspec.md §13.5): 위반은 FRICTION_SHARE_INVALID."""
        tk = t["test_key"]
        f = self.field_prefix(i) + "friction"
        target = fr["share_with"]

        def bad(msg: str) -> None:
            self.err(E.FRICTION_SHARE_INVALID, msg, f + ".share_with", test_key=tk)

        extra = sorted(k for k in ("mode", "value", "lower", "upper", "initial") if fr.get(k) is not None)
        if extra:
            bad(f"share_with 와 {extra} 는 함께 쓸 수 없습니다.")
        if t["test_type"] != "compression":
            bad("share_with 는 압축 시험에서만 쓸 수 있습니다.")
        if target == tk:
            bad("자기 자신을 가리킬 수 없습니다.")
            return
        tgt = by_key.get(target)
        if tgt is None:
            bad(f"share_with 대상 시험 {target!r} 이 tests 에 없습니다.")
            return
        if tgt["test_type"] != "compression":
            bad(f"대상 시험 {target!r} 이 압축이 아닙니다.")
            return
        tfr, _ = self._friction_for(tgt)
        if tfr.get("share_with") is not None:
            bad(f"대상 시험 {target!r} 도 share_with 를 쓰고 있습니다 (사슬 금지).")
        elif tfr.get("mode") != "identify":
            bad(f"대상 시험 {target!r} 의 μ 가 identify 가 아닙니다 (fixed 대상은 공유할 변수가 없음).")

    def _resolved_channel(self, t: Mapping[str, Any], runs: Sequence[RunRecord]) -> str:
        """`displacement_channel=auto` 의 압축 선택 (testspec.md §13.3): extensometer -> strain, prefer_strain 설정, displacement 없고 strain 만 있으면 strain."""
        dc = t.get("displacement_channel", "auto")
        if dc != "auto":
            return dc
        has_strain = all("strain" in r.channels for r in runs)
        has_disp = all("displacement" in r.channels for r in runs)
        if t.get("extensometer") is not None:
            return "strain"
        if has_strain and (self.cfg.get("testspec.compression.prefer_strain") or not has_disp):
            return "strain"
        return "displacement"

    def _step9_compliance(self) -> None:
        """`tests[].compliance.mode=identify` 조건 (testspec.md §13.5.1): 압축·크로스헤드 채널·모든 identify 슬롯 E 고정."""
        slots = self.req["materials"]["slots"]
        e_free = [s["slot"] for s in slots
                  if s["role"] == "identify" and (s.get("params") or {}).get("E", {}).get("fixed_value") is None]
        for i, t in enumerate(self.req["tests"]):
            comp = t.get("compliance")
            if comp is None or comp["mode"] != "identify":
                continue
            tk = t["test_key"]
            f = self.field_prefix(i) + "compliance"
            why: list[str] = []
            if t["test_type"] != "compression":
                why.append("압축 시험이 아닙니다")
            elif self._resolved_channel(t, self.tests_runs.get(tk, [])) != "displacement":
                why.append("선택된 변위 채널이 크로스헤드(displacement)가 아닙니다")
            if e_free:
                why.append(f"identify 슬롯 {e_free} 의 E 가 fixed_value 로 고정되지 않았습니다")
            if why:
                self.err(E.COMPLIANCE_IDENTIFY_UNSUPPORTED, "컴플라이언스 C 식별을 쓸 수 없습니다: " + "; ".join(why) + ".", f + ".mode", test_key=tk)

    def _is_axisym(self, tk: str, man: Mapping[str, Any]) -> bool:
        t = next(x for x in self.req["tests"] if x["test_key"] == tk)
        return (t["geometry"]["kind"] in ("cylinder", "frustum") or man["specimen"]["element"]["topology"] == "quad4_axisym"
                or (man.get("symmetry") or {}).get("type") == "axisym")

    def _step9_family_and_model(self, caps: Any, solver_name: str) -> None:
        if caps is None:
            return
        families = frozenset(getattr(caps, "material_families", frozenset({"j2_plasticity"})))
        for j, s in enumerate(self.req["materials"]["slots"]):
            model = self.models.get(s["slot"])
            if model is None:
                continue
            fam = getattr(model.capabilities(), "family", "j2_plasticity")
            if fam not in families:
                self.err(E.MATERIAL_FAMILY_UNSUPPORTED, f"재료 모델 {self.model_names[s['slot']]!r} 의 재료군 {fam!r} 을 솔버 {solver_name!r} 가 지원하지 않습니다.",
                         f"materials.slots[{j}].material_model", slot=s["slot"])
        dims = frozenset(getattr(caps, "model_dimensions", frozenset({"3d"})))
        for i, t in enumerate(self.req["tests"]):
            tk = t["test_key"]
            man = self.recipe_rows[tk]["manifest"]
            axisym = man["specimen"]["element"]["topology"] == "quad4_axisym" or (man.get("symmetry") or {}).get("type") == "axisym"
            need = "axisym" if axisym else "3d"
            if need not in dims:
                self.err(E.SOLVER_MODEL_UNSUPPORTED, f"솔버 {solver_name!r} 가 레시피 {t['recipe']} 의 모델 차원 {need!r} 을 지원하지 않습니다 (지원 {sorted(dims)}).",
                         self.field_prefix(i) + "recipe", test_key=tk)

    def step9_explicit(self, caps: Any) -> None:
        cfg = self.cfg
        ec = self.req.get("explicit_check")
        by_request = ec is not None and ec["enabled"]
        enabled = ec["enabled"] if ec is not None else bool(cfg.get("verify.explicit_check.enabled"))
        resolved: dict[str, Any] = {"enabled": False}
        if not enabled:
            self.explicit = resolved
            return
        targets = (ec or {}).get("tests") or [t["test_key"] for t in self.req["tests"]]
        section = (ec or {}).get("section") or {}
        active: list[str] = []
        for tk in targets:
            row = self.recipe_rows[tk]
            man = row["manifest"]
            if self._is_axisym(tk, man):
                # (1.4) 축대칭 케이스는 낙하 모델 요소 정식화와 비교할 수 없다: 거절하지 않고 엔진이 skipped(axisymmetric_model)로 기록한다
                self.warn(E.EXPLICIT_CHECK_SKIPPED, f"테스트 {tk}: 축대칭 모델은 explicit 재현 검사를 하지 않습니다 (axisymmetric_model).", test_key=tk)
                active.append(tk)
                continue
            reason = None
            if not man["deck"]["controls"].get("explicit"):
                reason = "레시피에 explicit 제어 파일이 없습니다."
            elif _has_mass_scaling(row):
                reason = "레시피 검증에서 질량 스케일링(WARN_MASS_SCALING)이 기록되었습니다."
            elif caps is not None and not caps.supports_overrides:
                reason = "솔버 어댑터가 실행 덮어쓰기(RunOverrides)를 지원하지 않습니다."
            if reason:
                if by_request:
                    self.err(E.EXPLICIT_CHECK_UNAVAILABLE, f"테스트 {tk}: {reason}", "explicit_check", test_key=tk)
                else:
                    self.warn(E.EXPLICIT_CHECK_SKIPPED, f"설정 기본값 explicit 재현 검사를 건너뜁니다: {reason}", test_key=tk)
                continue
            topo = man["specimen"]["element"]["topology"]
            bad = None
            for slot_name in {s["slot"] for s in man["material_slots"]}:
                ov = {**{k: v for k, v in section.items() if k != "slots"}, **((section.get("slots") or {}).get(slot_name) or {})}
                elform = ov.get("elform", cfg.get("verify.explicit_check.elform"))
                if topo in ELFORMS and elform not in ELFORMS[topo]:
                    bad = f"elform {elform} 는 요소 {topo} 와 맞지 않습니다 (허용 {sorted(ELFORMS[topo])})."
            if bad:
                if by_request and section:
                    self.err(E.EXPLICIT_CHECK_SECTION_INVALID, f"테스트 {tk}: {bad}", "explicit_check.section", test_key=tk)
                elif by_request:
                    self.warn(E.EXPLICIT_CHECK_SKIPPED, f"설정 기본 섹션이 시편 topology 와 맞지 않아 건너뜁니다: {bad}", test_key=tk)
                else:
                    self.warn(E.EXPLICIT_CHECK_SKIPPED, f"설정 기본값 explicit 재현 검사를 건너뜁니다: {bad}", test_key=tk)
                continue
            active.append(tk)
        for sname in (section.get("slots") or {}):
            if sname not in {s["slot"] for s in self.req["materials"]["slots"]}:
                self.err(E.SLOT_UNKNOWN, f"explicit_check.section.slots 의 슬롯 {sname!r} 가 materials.slots 에 없습니다.",
                         "explicit_check.section.slots", slot=sname)
        resolved = {
            "enabled": bool(active), "requested": bool(by_request), "tests": active,
            "section": section,
            "loading_velocity_m_s": (ec or {}).get("loading_velocity", cfg.get("verify.explicit_check.loading_velocity_m_s")),
            "max_ke_ratio": (ec or {}).get("max_ke_ratio", cfg.get("verify.explicit_check.max_ke_ratio")),
        }
        self.explicit = resolved

    # ================================================================ 스냅샷
    def _snapshot_geometry(self, i: int, t: Mapping[str, Any]) -> dict[str, Any]:
        tk = t["test_key"]
        g = t["geometry"]
        man = self.recipe_rows[tk]["manifest"]
        slot_part = {s["slot"]: s["part_id"] for s in man["material_slots"]}
        regions_of = {s["slot"]: s["regions"] for s in man["material_slots"]}
        kind = g["kind"]
        first = (self.tests_runs.get(tk) or [None])[0]
        dims = dict(first.specimen_dimensions) if first is not None else {}
        dims.update(g.get("dimensions") or {})
        direct = {d: g[d] for d in _DIRECT_DIMS if d in g}
        dims.update(direct)
        layers = [[f"layer:{k}", la["thickness"]] for k, la in enumerate(g.get("layers") or [])]
        region_slot: dict[str, str] = {}
        if kind == "layered_box":
            for k, la in enumerate(g.get("layers") or []):
                region_slot[f"layer:{k}"] = la["slot"]
        elif kind == "stp" and g.get("body_slots"):
            for b in g["body_slots"]:
                region_slot[f"body:{b['body']}"] = b["slot"]
        else:
            for sname, regs in regions_of.items():
                if "specimen" in regs or "*" in regs:
                    region_slot["specimen"] = sname
                    break
        refs = []
        spec = self.specs.get(tk)
        if spec is not None:
            for r in spec.reference_points(man):
                refs.append({"name": r.name, "locate": dict(r.locate)})
        return {
            "kind": kind, "kind_requested": g.get("kind_requested", kind), "dimensions": dims,
            "dimension_overrides": {**(g.get("dimensions") or {}), **direct},
            "layers": layers, "stack_axis": g.get("stack_axis") or "z", "file_id": g.get("file_id"),
            "placement": g.get("placement") or {}, "body_slots": g.get("body_slots") or [],
            "region_slots": region_slot,
            "region_part_ids": {r: slot_part[s] for r, s in region_slot.items() if s in slot_part},
            "reference_points": refs,
        }

    def build_snapshot(self) -> dict[str, Any]:
        cfg = self.cfg
        budget_in = self.req.get("budget") or {}
        budget = {
            "max_evaluations": int(budget_in.get("max_evaluations", cfg.get("budget.default_max_evaluations"))),
            "max_wall_time_s": float(budget_in.get("max_wall_time_s", cfg.get("budget.default_max_wall_time_s"))),
            "run_timeout_s": float(budget_in.get("run_timeout_s", cfg.get("solver.run_timeout_s"))),
        }
        seed = self.req.get("seed")
        seed = int(cfg.get("engine.default_seed")) if seed is None else int(seed)
        friction = dict(self.req.get("friction") or {"mode": "fixed"})
        tests = []
        for i, t in enumerate(self.req["tests"]):
            tk = t["test_key"]
            row = self.recipe_rows[tk]
            tests.append({
                "test_key": tk, "test_type": t["test_type"], "recipe_ref": t["recipe"], "recipe_content_hash": row["content_hash"],
                "geometry": self._snapshot_geometry(i, t),
                "run_ids": [r.run_id for r in self.tests_runs[tk]],
                "displacement_channel": t.get("displacement_channel", "auto"),
                "recipe_params_si": dict(t.get("recipe_params") or {}),
                "user_window": dict(t.get("user_window") or {}),
                "weight": float(t.get("weight", 1.0)),
                "friction": self._friction_for(t)[0] if "share_with" not in (t.get("friction") or {}) else dict(t["friction"]),
                "extensometer": t.get("extensometer"), "region_weights": t.get("region_weights"), "compliance": t.get("compliance"),
            })
        slots = []
        for s in self.req["materials"]["slots"]:
            slots.append({
                "slot": s["slot"], "role": s["role"], "material_model": self.model_names[s["slot"]],
                "options": self.model_options[s["slot"]], "params": s.get("params") or {},
                "member_position": s.get("member_position"), "reference": self.ref_blocks.get(s["slot"]),
            })
        return {
            "schema_version": SCHEMA_VERSION, "tests": tests, "materials": {"mode": self.req["materials"]["mode"], "slots": slots},
            "plasticity_mode": self.plasticity_mode,
            "optimizer": {"name": self.names["optimizer"][0], "options": self.names["optimizer"][1]},
            "elastic_optimizer": {"name": self.names["elastic_optimizer"][0], "options": self.names["elastic_optimizer"][1]},
            "solver": {"name": self.names["solver"][0], "options": self.names["solver"][1]},
            "friction": friction, "budget": budget, "seed": seed, "explicit_check": self.explicit,
            "elastic": self.elastic_resolved(),  # (1.8) api.md §4.6.2 해석값 = CalibrationSpec.elastic
            "request_hash": "",  # 호출자가 채운다
        }


def _is_palindrome(seq: Sequence[tuple[str, float]], tol: float) -> bool:
    n = len(seq)
    for k in range(n // 2):
        (sa, ta), (sb, tb) = seq[k], seq[n - 1 - k]
        if sa != sb or abs(ta - tb) > tol * max(abs(ta), abs(tb), 1e-30):
            return False
    return True


def _with_scalars(r: RunRecord, vals: Mapping[str, float] | None) -> RunRecord:
    if not vals:
        return r
    scalars = {**r.scalars, **{str(k): float(v) for k, v in vals.items()}}
    h = sha256_json({"test_type_key": r.test_type_key, "channels": r.channels, "specimen_dimensions": dict(r.specimen_dimensions),
                     "scalars": scalars})
    return dataclasses.replace(r, scalars=scalars, fetched_hash=h)


def _version_lt(have: str, need: str) -> bool:
    def nums(s: str) -> tuple[int, ...]:
        m = re.search(r"R?(\d+(?:\.\d+)*)", s)
        return tuple(int(p) for p in m.group(1).split(".")) if m else ()

    a, b = nums(have), nums(need)
    return bool(a and b and a < b)


def _has_mass_scaling(row: Mapping[str, Any]) -> bool:
    v = row.get("verification") or {}
    return any(c.get("code") == "WARN_MASS_SCALING" and c.get("result") == "warn" for c in v.get("checks", []))


def validate_request(body: Any, ctx: ValidationContext, job_id: str) -> ValidatedRequest:
    """요청 본문(JSON 파싱 후)을 검증하고 정규화한다. 실패는 ValidationFailed, MatNexus 불통은 UpstreamUnavailable."""
    v = _Validator(ctx, job_id)
    if not v.step1(body):
        raise ValidationFailed(sort_details(v.details))
    v.step2()
    v.step3()
    v.step4()
    v.elastic_setup()  # (1.8) 출처 조건 ⑧ 은 ⑤ 조회 전
    if v.source_blocked:  # ⑧ 위반: ⑤ 의 MatNexus 조회(시험 데이터 run·채택 E)를 하지 않고 400 — MatNexus 장애여도 400 (api.md §4.5.3)
        raise ValidationFailed(sort_details(v.details))
    v.step5()
    if not v.has_error_in([5]):
        v.step5b()
    if not v.has_error_in([5]):
        v.step5_friction()  # (1.8) ⑤ 직후 압축 μ 해석 — FRICTION_VALUE_REQUIRED 면 아래 단계를 건너뛴다
    if not v.has_error_in([5]):
        v.step5_elastic_source()  # (1.8) ⑤ 직후 탄성 출처 조건 ①–⑦
    if not v.has_error_in([5]):
        if not v.has_error_in([1, 2, 3, 4]):
            v.step6()
            v.step7()
            v.step8()
            v.step9()
    if v.details:
        raise ValidationFailed(sort_details(v.details))
    snapshot = v.build_snapshot()
    request = dict(v.req)
    request["tests"] = [dict(t, source_fetch=v.source_modes[t["test_key"]]) if t["test_key"] in v.source_modes else t
                        for t in request["tests"]]  # (1.7) 적용 source_fetch 는 해석된 요청에 (api.md §4.2)
    request["tests"] = [dict(t, friction=v.resolved_friction[t["test_key"]][0]) if t["test_key"] in v.resolved_friction else t
                        for t in request["tests"]]  # (1.8) 해석된 압축 μ 는 해석된 요청의 그 시험 friction 에 (api.md §4.6)
    request.update({
        "plasticity_mode": v.plasticity_mode, "optimizer": snapshot["optimizer"], "elastic_optimizer": snapshot["elastic_optimizer"],
        "solver": snapshot["solver"], "budget": snapshot["budget"], "seed": snapshot["seed"], "friction": snapshot["friction"],
        "elastic": snapshot["elastic"],  # (1.8) api.md §4.6.2 — 기본값을 채운 해석값(adopted 포함)
    })
    request_hash = sha256_json(request)
    snapshot["request_hash"] = request_hash
    runs = {r.run_id: r for rs in v.tests_runs.values() for r in rs}
    stp: dict[str, Path] = {}
    for t in v.req["tests"]:
        fid = t["geometry"].get("file_id")
        if fid:
            stp[fid] = ctx.files.path(ctx.files.get(fid))  # type: ignore[arg-type]
    spec = build_spec(snapshot, job_id=job_id, runs=runs, recipe_resolver=_resolver(ctx), stp_paths=stp)
    # ⑥ 곡선 정렬 1–5단계·⑩ 식별성: 엔진 preflight (①–⑨ 통과 후)
    if ctx.hooks.preflight is not None:
        svc = PreflightServices(ctx.registry, ctx.config, job_id, ctx.config.path("paths.data_dir") / "tmp")
        try:
            issues = list(ctx.hooks.preflight(spec, svc))
        finally:
            svc.cleanup()
        v.add_issues(issues)
        if v.details:
            raise ValidationFailed(sort_details(v.details))
    tests_info = [{"test_key": t["test_key"], "test_type": t["test_type"], "recipe_ref": t["recipe_ref"]} for t in snapshot["tests"]]
    material_id = (v.req.get("material_ref") or {}).get("matnexus_material_id")
    if material_id is None:
        material_id = next((r.material_id for r in runs.values() if r.material_id), None)
    return ValidatedRequest(job_id=job_id, request=request, request_hash=request_hash, snapshot=snapshot, spec=spec, runs=runs,
                            stp_files=stp, warnings=v.warnings, material_id=material_id, tests=tests_info)


def _resolver(ctx: ValidationContext):
    def resolve(recipe_ref: str) -> ResolvedRecipe:
        rid, _, ver = recipe_ref.partition("@")
        row = ctx.recipes.get_best(rid, int(ver))
        if row is None:
            raise MatObserverError(f"recipe {recipe_ref} not found", code=E.RECIPE_NOT_FOUND)
        return ctx.recipes.resolved(row)

    return resolve


def run_json_files(runs: Mapping[str, RunRecord]) -> dict[str, dict[str, Any]]:
    """inputs/runs/{run_id}.json 내용 (run_id 의 `:` 는 파일 이름에서 `_` 로)."""
    return {rid.replace(":", "_").replace("/", "_") + ".json": run_to_json(r) for rid, r in runs.items()}
