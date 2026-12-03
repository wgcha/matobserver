"""설정 로더 (module-boundaries.md §6).

* 파일: `MATOBSERVER_CONFIG`(기본 `./config/matobserver.yaml`). 기본 경로에 파일이 없으면 기본값만 쓴다.
  `MATOBSERVER_CONFIG`로 명시한 파일이 없으면 오류.
* 환경변수 덮어쓰기: `MATOBSERVER__<SECTION>__<KEY>`(대문자, `__` 구분). 값은 YAML 스칼라/플로 문법으로 해석한다
  (`4` → int, `true` → bool, `[a, b]` → list, `null` → None). 사전 값 키는 `...__REGION_WEIGHTS__PLASTIC=2` 처럼 하위 키를 줄 수 있다.
* 비밀값: `env:VAR` 참조 허용 — `Config.secret(key)`가 환경변수 값으로 풀어 준다(원본 문자열은 `get`으로 그대로 보인다).
* 환경별 값(경로·배치 스크립트·코어 수·임계값)은 코드에 쓰지 않고 이 키 표로만 둔다.

`KEY_SPECS`가 §6 표의 전 키와 기본값의 단일 출처다. `config/matobserver.example.yaml`은 이 표와 같은 값을 담는다
(단위 테스트가 일치를 검사한다). 기본값은 각 계약 문서 표의 괄호 값이며, 계약에 값이 없는 키는 `doc`에 "계약 값 없음"으로 표시했다.

(1.7) 범위 검사(module-boundaries.md B-39): `KeySpec.gt`·`ge`·`lt`·`le`(수치 키), `regex_items`(정규식 목록 키). 범위 밖 값은
파일·환경변수·`with_overrides` 어느 경로든 `ConfigError`(설정 로드 오류). `config_hash`(engine/finalize.py)는 접두 `alignment.`·
`engine.` 등으로 하위집합을 고르므로 1.7 새 `alignment.*`·`engine.*` 키가 자동으로 들어가고 `api.*`·`solver.lsdyna.*`·`matnexus.*`는 밖이다.

(1.8) module-boundaries.md §6 「(1.8)」 키·B-43 범위: `KeySpec.check`(창 쌍·권장 μ 표·별칭 표처럼 값 모양 검사),
`label_keys`(`matnexus.material_class_aliases` — 사전 키 = 재료군 라벨, `normalize_material_label`로 정규화한 뒤 기본 표와
라벨 단위 병합·한 출처 안 정규화 중복은 오류). 선택값에 `on`·`off`가 있는 키는 YAML 1.1 bool(`on`/`off`)을 문자열로 되돌린다.
새 `engine.*`·`testspec.*` 키는 `config_hash` 접두 규칙으로 들어가고 `matnexus.*` 두 키는 밖이다. 엔진·검증은 아직 읽지 않는다.
B-43 공통(12-03 정정): `config_hash` 하위집합 키(`CONFIG_HASH_PREFIXES`·`CONFIG_HASH_KEYS`)의 수는 유한값만(1.7 키 포함),
설정 파일·환경변수 값의 YAML 매핑 키 중복은 로드 오류(`safe_load_yaml(..., unique_keys=True)`), 별칭 빈 라벨도 로드 오류.
"""

from __future__ import annotations

import copy
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Final, Mapping

import yaml

from .errors import ConfigError

ENV_CONFIG_PATH: Final = "MATOBSERVER_CONFIG"
DEFAULT_CONFIG_PATH: Final = "./config/matobserver.yaml"
ENV_PREFIX: Final = "MATOBSERVER__"
SECRET_REF_PREFIX: Final = "env:"
SECRET_FILE_PREFIX: Final = "file:"

class _YamlLoader(yaml.SafeLoader):
    """PyYAML(YAML 1.1)은 `2.1e11`·`1e-3`(소수점 또는 지수 부호 없음)을 문자열로 읽는다.
    설정 수치를 과학 표기로 쓰는 것이 자연스러우므로 YAML 1.2 식으로 실수로 읽는다."""


_YamlLoader.add_implicit_resolver(
    "tag:yaml.org,2002:float",
    re.compile(
        r"""^(?:[-+]?(?:[0-9][0-9_]*)\.[0-9_]*(?:[eE][-+]?[0-9]+)?
        |[-+]?(?:[0-9][0-9_]*)(?:[eE][-+]?[0-9]+)
        |\.[0-9][0-9_]*(?:[eE][-+]?[0-9]+)?
        |[-+]?\.(?:inf|Inf|INF)
        |\.(?:nan|NaN|NAN))$""",
        re.X,
    ),
    list("-+0123456789."),
)


class _UniqueKeyLoader(_YamlLoader):
    """(1.8) 같은 매핑 안의 키 중복을 거절한다. PyYAML 기본은 뒤 값만 남겨 `Foam: polymer`·`Foam: metal`이 조용히 하나가 되므로
    설정 파일·환경변수 값에서는 오류로 만든다(module-boundaries.md B-43 — `matnexus.material_class_aliases` 파일 안 중복 라벨).
    병합 키(`<<`)는 검사하지 않는다(YAML 병합 규칙 그대로)."""

    def construct_mapping(self, node: yaml.Node, deep: bool = False) -> dict[Any, Any]:
        if isinstance(node, yaml.MappingNode):
            seen: set[Any] = set()
            for key_node, _ in node.value:
                if key_node.tag == "tag:yaml.org,2002:merge":
                    continue
                key = self.construct_object(key_node, deep=deep)
                try:
                    dup = key in seen
                except TypeError:  # 해시 불가 키는 기본 생성자가 오류를 낸다
                    continue
                if dup:
                    raise yaml.constructor.ConstructorError(
                        "while constructing a mapping", node.start_mark, f"found duplicate key {key!r}",
                        key_node.start_mark)
                seen.add(key)
        return super().construct_mapping(node, deep=deep)


def safe_load_yaml(text: str, *, unique_keys: bool = False) -> Any:
    """설정·레지스트리 공통 YAML 로더 (safe_load + 과학 표기 실수 인식). (1.8) `unique_keys=True`면 매핑 키 중복을 오류로
    (`yaml.YAMLError`) — 설정 파일·환경변수 값(`load_config`)에 쓴다. 레지스트리·레시피·토큰 도구는 기본값(1.7 동작)."""
    loader = _UniqueKeyLoader if unique_keys else _YamlLoader
    return yaml.load(text, Loader=loader)  # noqa: S506 - SafeLoader 하위 클래스


_NUM: Final = (int, float)
_STR_OR_NONE: Final = (str, type(None))
_NUM_OR_NONE: Final = (int, float, type(None))
_INT_OR_NONE: Final = (int, type(None))


@dataclass(frozen=True)
class KeySpec:
    key: str  # 점으로 구분한 전체 경로 ("solver.lsdyna.ncpu")
    default: Any
    doc: str  # 정의 문서 / 근거 (예시 파일 주석에 쓰인다)
    types: tuple[type, ...] | None = None  # None이면 기본값 타입에서 추론
    choices: tuple[Any, ...] | None = None
    gt: float | None = None  # 수치 하한(배타): 값 > gt 이어야 한다
    # (1.7) 범위 검사(module-boundaries.md B-39). 수치 값에만 적용하고 null 허용 키의 null은 검사하지 않는다.
    ge: float | None = None  # 수치 하한(포함): 값 >= ge
    lt: float | None = None  # 수치 상한(배타): 값 < lt
    le: float | None = None  # 수치 상한(포함): 값 <= le
    regex_items: bool = False  # (1.7) 값이 정규식 문자열 목록(원소가 str이고 re.compile 가능)
    # (1.8) 값 모양 검사(module-boundaries.md B-43): 위반 설명 문자열(→ ConfigError) 또는 None. 타입·선택값 검사 뒤에 부른다
    check: Callable[[Any], str | None] | None = None
    # (1.8) 사전 값의 키가 라벨(`normalize_material_label`로 정규화, 기본값과 라벨 단위 병합, 한 출처 안 정규화 중복은 오류)
    label_keys: bool = False

    def accepted_types(self) -> tuple[type, ...]:
        if self.types is not None:
            return self.types
        d = self.default
        if isinstance(d, bool):
            return (bool,)
        if isinstance(d, int):
            return (int,)
        if isinstance(d, float):
            return _NUM
        if isinstance(d, str):
            return (str,)
        if isinstance(d, list):
            return (list,)
        if isinstance(d, dict):
            return (dict,)
        return (object,)


def _k(key: str, default: Any, doc: str, *, types: tuple[type, ...] | None = None,
       choices: tuple[Any, ...] | None = None, gt: float | None = None, ge: float | None = None,
       lt: float | None = None, le: float | None = None, regex_items: bool = False,
       check: Callable[[Any], str | None] | None = None, label_keys: bool = False) -> KeySpec:
    return KeySpec(key, default, doc, types, choices, gt, ge, lt, le, regex_items, check, label_keys)


_PLACEHOLDER = "미결(U-2): 자리표시값, plan 해석 예산 결정 대기"
_NO_VALUE = "계약 값 없음 — 초기값, 환경/운영에서 조정"


# ---- (1.8) 값 모양 검사 (module-boundaries.md B-43) ----
def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _window_pair(lo_min: float, hi_max: float | None) -> Callable[[Any], str | None]:
    """[a, b] 두 수, lo_min ≤ a < b (≤ hi_max). NaN 은 비교가 거짓이라 거절된다."""
    bound = f"{lo_min:g} <= a < b" + (f" <= {hi_max:g}" if hi_max is not None else "")

    def check(value: Any) -> str | None:
        if not (isinstance(value, list) and len(value) == 2 and all(_is_num(v) for v in value)):
            return f"must be a list of two numbers [a, b] with {bound}, got {value!r}"
        a, b = value
        if not (lo_min <= a < b and (hi_max is None or b <= hi_max)):
            return f"must satisfy {bound}, got {value!r}"
        return None

    return check


#: (1.8) 압축 μ 권장값·재료군 별칭의 재료 종류(api.md §4.3 `SlotInput.material_class`, testspec.md §13.5)
MATERIAL_CLASSES: Final[tuple[str, ...]] = ("polymer", "metal", "elastomer")


def _check_mu_recommended(value: Any) -> str | None:
    """`testspec.compression.mu_recommended`: 키 ⊆ 재료 종류 3개, 값 유한·≥ 0 수."""
    bad_keys = sorted(str(k) for k in value if k not in MATERIAL_CLASSES)
    if bad_keys:
        return f"keys must be among {list(MATERIAL_CLASSES)}, got {bad_keys}"
    for k, v in value.items():
        if not (_is_num(v) and math.isfinite(v) and v >= 0):
            return f"value for {k!r} must be a finite number >= 0, got {v!r}"
    return None


def _check_class_aliases(value: Any) -> str | None:
    """`matnexus.material_class_aliases`: 라벨(문자열) → 재료 종류 3개 중 하나."""
    for label, cls in value.items():
        if not isinstance(label, str):
            return f"label must be a string, got {label!r}"
        if cls not in MATERIAL_CLASSES:
            return f"label {label!r} must map to one of {list(MATERIAL_CLASSES)}, got {cls!r}"
    return None


def normalize_material_label(label: str) -> str:
    """(1.8) 재료군 라벨 정규화 — 앞뒤 공백·대소문자 무시(api.md §4.5.1). 별칭 표 키와 MatNexus `family` 조회에 같이 쓴다."""
    return label.strip().casefold()


#: (1.8) api.md §4.5.1 재료군 라벨 → 재료 종류 기본 표(정규화된 라벨). 설정 `matnexus.material_class_aliases`의 기본값
MATERIAL_CLASS_ALIASES_DEFAULT: Final[dict[str, str]] = {
    **{lbl: "metal" for lbl in ("metal", "metals", "금속", "steel", "alloy", "합금")},
    **{lbl: "polymer" for lbl in ("polymer", "polymers", "plastic", "plastics", "고분자", "플라스틱")},
    **{lbl: "elastomer" for lbl in ("rubber", "elastomer", "고무", "엘라스토머")},
}

#: (1.8) `config_hash` 하위집합(engine/finalize.py `CONFIG_HASH_PREFIXES`·`CONFIG_HASH_KEYS`의 사본 — B-43 시험이 대조).
#: 이 키들의 수는 유한값만 받는다(inf·nan 은 해시 JSON 에 쓸 수 없어 finalize 에서 실패하던 것을 로드 오류로 앞당김, 1.7 키 포함)
CONFIG_HASH_PREFIXES: Final[tuple[str, ...]] = ("alignment.", "objective.", "engine.", "identifiability.", "material.",
                                                "result.", "cases.", "testspec.", "solver.implicit.", "solver.explicit.")
CONFIG_HASH_KEYS: Final[tuple[str, ...]] = ("solver.d3plot_frames",)


def in_config_hash(key: str) -> bool:
    return key.startswith(CONFIG_HASH_PREFIXES) or key in CONFIG_HASH_KEYS


def _has_nonfinite(value: Any) -> bool:
    """값(목록·사전 안 포함)에 inf·nan 실수가 있는가."""
    if isinstance(value, float):
        return not math.isfinite(value)
    if isinstance(value, (list, tuple)):
        return any(_has_nonfinite(v) for v in value)
    if isinstance(value, Mapping):
        return any(_has_nonfinite(v) for v in value.values())
    return False


#: (1.8) 설정 기본 창 규칙(testspec.md §8.9.6). `user`는 요청 전용이라 설정 값이 될 수 없다(B-43)
_ELASTIC_WINDOWS: Final[tuple[str, ...]] = ("max_slope_band", "prop_limit", "iso_chord", "stress_band")

KEY_SPECS: Final[tuple[KeySpec, ...]] = (
    # ---- paths · jobstore (module-boundaries.md §4.5, §6) ----
    _k("paths.data_dir", "./data", f"module-boundaries.md §4.5 ({_NO_VALUE})"),
    _k("paths.work_dir", "./data/work", f"module-boundaries.md §4.5: 작업 폴더 {{work_dir}}/{{job_id}}/ ({_NO_VALUE})"),
    _k("jobstore.sqlite_path", "./data/jobs.sqlite", f"api.md §5 SQLite JobStore ({_NO_VALUE})"),
    # ---- api · auth · files · artifacts (api.md) ----
    _k("api.host", "127.0.0.1", f"api.md ({_NO_VALUE})"),
    _k("api.port", 8000, f"api.md ({_NO_VALUE})"),
    _k("api.page_default_limit", 50, "api.md §1 페이지 기본 limit"),
    _k("api.page_max_limit", 500, "api.md §1 페이지 최대 limit"),
    _k("api.idempotency_ttl_s", 86400, "api.md §4.2 Idempotency-Key 보존(s)", types=_NUM),
    _k("api.max_tests_per_job", 8, "api.md §4.2 tests 1..N"),
    _k("api.max_runs_per_test", 20, "api.md §4.2 시험당 run 1..N"),
    _k("api.max_slots", 8, "api.md §4.3 slots 1..N"),
    _k("api.inline_max_points", 200000,
       "api.md §4.5(1.7): inline run 채널당 점 수 상한, 초과 400 CURVE_TOO_MANY_POINTS (1.6은 상한 없음)"),
    _k("auth.service_tokens", [], "api.md §2: [{name, sha256}] (평문 저장 금지)"),
    _k("auth.admin_tokens", [], "api.md §2: [{name, sha256}] (서비스 범위 + /v1/admin/*)"),
    _k("files.max_bytes", 209715200, "api.md §4.1: 업로드 파일 최대 크기(기본 200 MiB)"),
    _k("artifacts.retention_days", None, "api.md §6: null=무기한", types=_NUM_OR_NONE),
    # ---- matnexus · worker (api.md §2, §4.12, result.md §7.1) ----
    _k("matnexus.base_url", None, "api.md §2 MatNexus 주소 (환경별 필수 입력)", types=_STR_OR_NONE),
    _k("matnexus.token", "env:MATNEXUS_TOKEN", "api.md §2: 서비스 계정 PAT, `env:VAR` 참조 형식 허용", types=_STR_OR_NONE),
    _k("matnexus.timeout_s", 30.0, f"api.md §2 ({_NO_VALUE})", types=_NUM),
    _k("matnexus.curve_max_points", 5000, "result.md §4.11 예시 traceability.matnexus.curve_max_points"),
    _k("matnexus.probe_path", "/api/test-runs?limit=1", "deploy.md §2.2 D09(1.3): doctor 연결·토큰 확인용 GET 경로"),
    _k("matnexus.source_fetch", "auto",
       "api.md §4.2·§4.5.2(1.7): /curve 가 축약인 run 의 원본 /source 조회 (off = 1.6). 요청 tests[].source_fetch 가 우선",
       choices=("auto", "require", "off")),
    _k("matnexus.source_max_bytes", 52428800, "api.md §4.5.2(1.7): 원본 파일 바이트 상한(50 MiB) -> SOURCE_TOO_LARGE",
       gt=0),
    _k("matnexus.source_max_points", 200000, "api.md §4.5.2(1.7): 원본 표 행 수 상한 -> SOURCE_TOO_LARGE", gt=0),
    _k("matnexus.source_timeout_s", 120, "api.md §4.5.2(1.7): /source 받기 시간 상한(s)", types=_NUM, gt=0),
    _k("matnexus.source_match_rel_tol", 1e-6,
       "testspec.md §5.5(1.7): /source 열 대조 허용치 r (절대항 r*S_c 와 결합), 범위 (0, 1e-3]", types=_NUM, gt=0, le=1e-3),
    _k("matnexus.elastic_reference_fetch", True,
       "api.md §4.5.3(1.8): MatNexus 채택 탄성률·선언 물성 조회(기록용, 실패해도 잡 진행). config_hash 밖", types=(bool,)),
    _k("matnexus.material_class_aliases", dict(MATERIAL_CLASS_ALIASES_DEFAULT),
       "api.md §4.5.1(1.8): 재료군 라벨 -> polymer|metal|elastomer. 기본 표와 라벨 단위 병합(설정 우선, 대소문자·앞뒤 공백 무시), "
       "설정 안 라벨 정규화 중복은 로드 오류. config_hash 밖(유도된 종류·mu 는 request_hash)",
       types=(dict,), check=_check_class_aliases, label_keys=True),
    _k("worker.cancel_poll_s", 5, "api.md §4.12: 워커 취소 폴링(s)", types=_NUM),
    _k("worker.heartbeat_s", 10, "deploy.md §2.1(1.3): 워커 하트비트 주기(s)", types=_NUM),
    # ---- runtime · logging · doctor (deploy.md §1.8, §2) ----
    _k("runtime.pid_dir", None, "deploy.md §2.1(1.3): PID 폴더 (null -> <paths.data_dir>/run)", types=_STR_OR_NONE),
    _k("logging.dir", "./logs", "deploy.md §1.8(1.3): server.log·worker.log 폴더 (설치 스크립트는 <InstallRoot>\\logs 로 씀)"),
    _k("logging.max_bytes", 10485760, "deploy.md §1.8(1.3): 로그 회전 크기(10 MiB)"),
    _k("logging.backups", 5, "deploy.md §1.8(1.3): 회전 보관 개수"),
    _k("doctor.min_free_bytes", 10737418240, "deploy.md §2.2 D05(1.3): 최소 여유 공간(10 GiB)", types=_NUM),
    _k("doctor.command_timeout_s", 10, "deploy.md §2.2 D04(1.3): version_command 시간 상한(s)", types=_NUM),
    # ---- registry · recipes · recipe_verify · cli ----
    _k("registry.paths", ["config/plugins.d"], "plugins.md §2: 아래 *.yaml을 이름순으로 모두 읽는다"),
    _k("recipes.store_dir", "./data/recipes", f"recipe.md §2 ({_NO_VALUE})"),
    _k("recipes.max_bundle_bytes", 52428800, "recipe.md §2/api.md §8.1: 번들 zip 최대(50 MiB)"),
    _k("recipes.max_unpacked_bytes", 209715200, "recipe.md §2: 해제 총크기 상한(200 MiB)"),
    _k("recipes.max_files", 500, "recipe.md §2: 파일 수 상한"),
    _k("recipe_verify.min_points", 20, "recipe.md §7.2 VERIFY_RESPONSE"),
    _k("recipe_verify.unit_ratio_tol", 1.5, "recipe.md §7.2 VERIFY_UNITS", types=_NUM),
    _k("recipe_verify.max_initial_penetration_m", 1e-6, "recipe.md §7.2 VERIFY_PENETRATION", types=_NUM),
    _k("recipe_verify.max_initial_force_ratio", 0.01, "recipe.md §7.2 VERIFY_PENETRATION", types=_NUM),
    _k("recipe_verify.mesh_convergence_tol", 0.02, "recipe.md §7.2 VERIFY_MESH_CONVERGENCE", types=_NUM),
    _k("recipe_verify.reference_curve_tol", 0.05, "recipe.md §7.2 VERIFY_REFERENCE_CURVE", types=_NUM),
    _k("cli.server_url", "http://127.0.0.1:8000", f"recipe.md §6 ({_NO_VALUE})"),
    _k("cli.poll_interval_s", 5.0, f"recipe.md §6 --wait 폴링 간격 ({_NO_VALUE})", types=_NUM),
    # ---- solver (plugins.md §4.2, testspec.md) ----
    _k("solver.run_timeout_s", 3600, f"plugins.md §4.2/testspec.md §8: 해석 1회 상한(s). {_PLACEHOLDER}", types=_NUM),
    _k("solver.kill_grace_s", 10.0, f"plugins.md §5.2 S4: 강제 종료 유예(s) ({_NO_VALUE})", types=_NUM),
    _k("solver.poll_interval_s", 1.0, f"plugins.md §4.2: CancelToken 확인 간격(s) ({_NO_VALUE})", types=_NUM),
    _k("solver.keep_d3plot", "best", "plugins.md §4.2 cleanup 매핑표", choices=("best", "all", "none")),
    _k("solver.keep_all_files", False, "plugins.md §4.2: true면 매핑표와 무관하게 모두 보존(디버그)"),
    _k("solver.d3plot_frames", 20, "testspec.md §5 7단계: dt_plot = mo_tend / d3plot_frames"),
    _k("solver.implicit.t_end_s", 1.0, "testspec.md §10.4 mo_tend (implicit)", types=_NUM),
    _k("solver.explicit.loading_velocity_m_s", 0.5, "testspec.md §10.4 mo_tend (explicit)", types=_NUM),
    _k("solver.explicit.max_ke_ratio", 0.05, "recipe.md §7.2 WARN_KE_RATIO / testspec.md §11", types=_NUM),
    _k("solver.license_retry.interval_s", 30.0, f"plugins.md §4.2: 라이선스 재시도 간격(s) ({_NO_VALUE})", types=_NUM),
    _k("solver.license_retry.max_wait_s", 1800.0, f"api.md §7.3 LICENSE_TIMEOUT: 대기 상한(s) ({_NO_VALUE})", types=_NUM),
    # ---- solver.lsdyna (plugins.md §4.2, U-1 환경 미정) ----
    _k("solver.lsdyna.batch_command", ["{script}", "i={main}"],
       "module-boundaries.md §6: 인자 템플릿 리스트(LS-DYNA 직접 인자 문법 i=; -i/-n 은 그런 옵션을 파싱하는 래퍼 전용). "
       "치환 키 {script} {main} {main_name} {workdir} {ncpu} {mode} {precision} {analysis}"),
    _k("solver.lsdyna.batch_env", {"MO_NCPU": "{ncpu}"},
       "module-boundaries.md §6(1.4): 배치 스크립트 자식 프로세스 환경변수 맵. 값에 batch_command 와 같은 치환 키", types=(dict,)),
    _k("solver.lsdyna.executable", None, "deploy.md §2.2 D04(1.3): 파일 버전 정보를 읽을 LS-DYNA 실행 파일 (선택)", types=_STR_OR_NONE),
    _k("solver.lsdyna.version_command", None, "deploy.md §2.2 D04(1.3): 해석 없이 버전을 출력하는 명령 인자 리스트 (선택)", types=(list, type(None))),
    _k("solver.lsdyna.script", None, "U-1 미결: 사내 배치 스크립트 경로 (환경별 필수 입력)", types=_STR_OR_NONE),
    _k("solver.lsdyna.mode", "smp", "module-boundaries.md §6 smp|mpp", choices=("smp", "mpp")),
    _k("solver.lsdyna.ncpu", 4, "module-boundaries.md §6: 기본 4"),
    _k("solver.lsdyna.precision", "double", f"result.md §4.11 예시 solver.precision ({_NO_VALUE}; single|double)",
       choices=("single", "double")),
    _k("solver.lsdyna.termination_patterns",
       {"normal": ["N o r m a l    t e r m i n a t i o n", "Normal termination"],
        "error": ["E r r o r    t e r m i n a t i o n", "Error termination"]},
       f"종료 판정 정규식/문구. 구조 {{normal: [...], error: [...]}}는 해석 ({_NO_VALUE})", types=(dict,)),
    _k("solver.lsdyna.license_error_patterns",
       ["license", "LICENSE", "lmgrd", "FlexNet", "Unable to checkout"],
       f"라이선스 오류 로그 문구 (대소문자 구분) ({_NO_VALUE})"),
    _k("solver.lsdyna.version_pattern",
       r"(?:(?P<mode>(?i:smp|mpp))\s+(?P<prec>[sd])\s+)?(?P<ver>R\d+(?:\.\d+)*[^\s|]*)",
       "d3hsp/messag에서 버전 문자열을 뽑는 정규식. 이름 그룹 ver/mode/prec (\"mpp d R16.1.0\" -> \"R16.1.0 MPP d\") "
       f"({_NO_VALUE})"),
    _k("solver.lsdyna.license_wait_patterns", [],
       "plugins.md §4.2(1.7): 라이선스 대기 문구 정규식 목록. 비면 분류 없음(1.6). 문구는 G3-16 확인 뒤 사내 설정에만",
       regex_items=True),
    _k("solver.lsdyna.license_acquired_patterns", [],
       "plugins.md §4.2(1.7): 라이선스 획득 문구 정규식 목록. 로그에 있으면 대기로 분류하지 않음", regex_items=True),
    # ---- mesh · geometry ----
    _k("mesh.max_elements", 200000, f"plugins.md §4.4 MeshOptions.max_elements ({_NO_VALUE})"),
    _k("mesh.min_scaled_jacobian", 0.2, "plugins.md §5.4 G2", types=_NUM),
    _k("mesh.max_aspect_ratio", 10.0, "plugins.md §5.4 G2", types=_NUM),
    _k("mesh.volume_rel_tol_parametric", 1e-9, "plugins.md §5.4 G1", types=_NUM),
    _k("mesh.volume_rel_tol_stp", 0.01, "plugins.md §5.4 G1", types=_NUM),
    _k("mesh.gmsh_threads", 1, "plugins.md §4.4 결정성: 스레드 1 고정"),
    _k("mesh.jig.rigid_E_pa", 2.1e11, "module-boundaries.md §2 지그 *MAT_RIGID E (Pa)", types=_NUM),
    _k("mesh.jig.rigid_poisson", 0.3, "module-boundaries.md §2 지그 *MAT_RIGID PR", types=_NUM),
    _k("mesh.jig.rigid_density_kg_m3", 7850.0, "module-boundaries.md §2 지그 *MAT_RIGID RO (kg/m^3)", types=_NUM),
    _k("mesh.jig.platen_size_factor", 2.0, "plugins.md §5(1.4): 압축 압반 한 변 = 계수 x 시편 최대 횡치수", types=_NUM),
    _k("geometry.layer_sum_rel_tol", 1e-3, "api.md §4.4 layered_box 두께 합 상대오차", types=_NUM),
    # ---- engine · budget ----
    _k("engine.default_solver", "lsdyna", "api.md §4.2 solver 기본"),
    _k("engine.default_plasticity_mode", "coeff",
       "api.md §4.3 plasticity_mode 기본. U-1(plugins.md) 미결 — 현재 계수 모드 유지", choices=("coeff", "table")),
    _k("engine.default_seed", 20261108, "result.md §4.11 예시 seed (계약 값 없음 — 예시값 사용)"),
    _k("engine.stages.elastic.optimizer", "lsq", "plugins.md §4.1(1.1): 탄성 단계 기본 최적화기"),
    _k("engine.stages.plastic.optimizer", "lsq", "plugins.md §4.1(1.1): 탄소성 단계 기본 최적화기 (1.0 은 bo)"),
    _k("engine.stages.joint.enabled", True, "plugins.md §4.1(1.2): 공동 재정밀화 단계 사용", types=(bool,)),
    _k("engine.stages.joint.optimizer", "lsq", "plugins.md §4.1(1.2): joint 단계 최적화기"),
    _k("engine.stages.joint.max_evaluations", None,
       "plugins.md §4.1(1.2): joint 상한 (null -> (1.7) max(ceil(0.2*N), min_iterations*(d_j+1)), 1.6은 ceil(0.2*N); "
       "명시값은 하한 없이 그대로, testspec.md §8.2)", types=_INT_OR_NONE),
    _k("engine.stages.joint.e_bound_rel", 0.05, "plugins.md §4.1(1.2): joint 단계 E 범위 ±상대폭", types=_NUM),
    _k("engine.stages.joint.min_iterations", 3,
       "testspec.md §8.2(1.7): joint 예약 하한 반복 수 n_it (정수 >= 0, 0 = 1.6). max_evaluations 명시값이 있으면 미적용", ge=0),
    _k("engine.stages.plastic.two_phase.enabled", True, "testspec.md §8.7(1.7): 모드 B plastic 2구간 사용", types=(bool,)),
    _k("engine.stages.plastic.two_phase.min_plastic_slots", 2,
       "testspec.md §8.7(1.7): 2구간 적용 소성 슬롯 수 하한 k_p (정수 >= 2)", ge=2),
    _k("engine.stages.plastic.two_phase.first_fraction", 0.4, "testspec.md §8.7(1.7): 1구간 예산 비율 r, 범위 0.1-0.9",
       types=_NUM, ge=0.1, le=0.9),
    _k("engine.selection_objective", "residual_sq",
       "testspec.md §8(1.7): 단계 최적·정체·joint 채택 기준 (residual_sq = Φ, j_plus_reg = 1.2-1.6 규칙)",
       choices=("residual_sq", "j_plus_reg")),
    _k("engine.abort_consecutive_failures", 5,
       "testspec.md §8.8(1.7): 곡선 없는 평가 연속 n_f 회면 잡 실패 CONSECUTIVE_RUNS_FAILED (정수 >= 0, 0 = 끔)", ge=0),
    _k("engine.elastic_stage.optimizer", None, "1.0 별칭: 값이 있으면 engine.stages.elastic.optimizer 가 기본일 때 그 값을 쓴다", types=_STR_OR_NONE),
    _k("engine.plastic_stage.optimizer", None, "1.0 별칭: 값이 있으면 engine.stages.plastic.optimizer 가 기본일 때 그 값을 쓴다", types=_STR_OR_NONE),
    _k("engine.stagnation.k", 5, f"plugins.md §4.1: 연속 k회 정체 ({_NO_VALUE})"),
    _k("engine.stagnation.rel_tol", 1e-3, f"plugins.md §4.1: 상대 개선 임계 ({_NO_VALUE})", types=_NUM),
    _k("engine.abort_if_initial_all_failed", True, "api.md §7.3 ALL_INITIAL_RUNS_FAILED"),
    _k("engine.stages.friction_check.enabled", True, "testspec.md §13(1.4): 탄성 직후 마찰 민감도 체크", types=(bool,)),
    _k("engine.multi_test.rate_ratio_warn", 10.0, "testspec.md §8.4(1.4): 시험 간 변형률 속도비 경고", types=_NUM),
    _k("engine.multi_test.temperature_tol_k", 5.0, "testspec.md §8.4(1.4): 시험 간 온도 차 허용(K)", types=_NUM),
    _k("engine.multi_test.zero_uncalibrated_compression_elastic", True,
       "testspec.md §8.5(1.4): 미보정 압축 탄성 구간 가중 0", types=(bool,)),
    # ---- (1.8) engine: 탄성 직접 산정 (testspec.md §8.9, module-boundaries.md §6·B-43) ----
    _k("engine.elastic_method", "direct", "testspec.md §8.9.1(1.8): 탄성계수 산정 방법 (femu = 1.7, 1.7 재현 키 9번)",
       choices=("direct", "femu")),
    _k("engine.elastic_direct.joint", "off",
       "testspec.md §8.9.11(1.8): direct 모드 joint 단계 (on = G3-17 결과에 따라). 순위 3(압축 단독 mu 식별)은 설정과 무관하게 켬",
       choices=("off", "on")),
    _k("engine.elastic_direct.joint_e_bound_rel", 0.02, "testspec.md §8.9.11(1.8): direct joint 의 E 범위 ±상대폭, 범위 (0, 0.5]",
       types=_NUM, gt=0.0, le=0.5),
    _k("engine.elastic_direct.on_failure", "femu",
       "testspec.md §8.9.8(1.8): 잡 단위 직접 산정 실패 처리 (femu = 1.7 단계로 전환 + 경고, error = ELASTIC_DIRECT_FAILED)",
       choices=("femu", "error")),
    _k("engine.elastic_direct.min_points", 5, "testspec.md §8.9.8(1.8): 창 최소 점 수 n_W (정수 >= 3)", ge=3),
    _k("engine.elastic_direct.se_rel_warn", 0.0125, "testspec.md §8.9.8(1.8): ELASTIC_DIRECT_IMPRECISE 임계 se_rel (> 0)",
       types=_NUM, gt=0.0),
    _k("engine.elastic_direct.halves_tol", 0.15, "testspec.md §8.9.8(1.8): ELASTIC_WINDOW_NONLINEAR 반쪽 기울기 비 허용 (> 0)",
       types=_NUM, gt=0.0),
    _k("engine.elastic_direct.band_stress_floor", 0.1,
       "testspec.md §8.9.6(1.8): max_slope_band 응력 하한 비 f_b (sigma >= f_b*sigma_end), 범위 [0, 1)", types=_NUM, ge=0.0, lt=1.0),
    _k("engine.elastic_direct.prop_limit_dev", 0.01, "testspec.md §8.9.6(1.8): prop_limit 이탈 비 (> 0)", types=_NUM, gt=0.0),
    _k("engine.elastic_direct.prop_limit_window", [0.1, 0.8],
       "testspec.md §8.9.6(1.8): prop_limit 응력 비 범위 [a, b], 0 <= a < b <= 1", check=_window_pair(0.0, 1.0)),
    _k("engine.elastic_direct.prop_limit_iterations", 2, "testspec.md §8.9.6(1.8): prop_limit 반복 수 (정수 >= 1)", ge=1),
    _k("engine.elastic_direct.iso_strain_window", [0.0005, 0.0025],
       "testspec.md §8.9.6(1.8): iso_chord 변형률 창 [lo, hi], 0 <= lo < hi", check=_window_pair(0.0, None)),
    _k("engine.elastic_direct.stress_band", [0.1, 0.4],
       "testspec.md §8.9.6(1.8): stress_band 응력 비 범위 [a, b], 0 <= a < b <= 1", check=_window_pair(0.0, 1.0)),
    _k("engine.elastic_direct.friction_beta_coeff", 0.7,
       "testspec.md §8.9.4(1.8): 압축 마찰 보정 계수 c_beta (>= 0, G3-18)", types=_NUM, ge=0.0),
    _k("engine.elastic_direct.friction_warn_beta", 0.005,
       "testspec.md §8.9.4(1.8): ELASTIC_FRICTION_CORRECTED 임계 beta (>= 0)", types=_NUM, ge=0.0),
    _k("engine.elastic_direct.friction_update_tol", 0.003,
       "testspec.md §8.9.9(1.8, K1): 순위 2 mu-hat 재보정 E 상대 변화 허용 (>= 0, 넘으면 plastic 2회차)", types=_NUM, ge=0.0),
    _k("budget.default_max_evaluations", 120, f"api.md §4.6. {_PLACEHOLDER}"),
    _k("budget.max_evaluations_limit", 300, f"api.md §4.6 BUDGET_EXCEEDS_LIMIT. {_PLACEHOLDER}"),
    _k("budget.default_max_wall_time_s", 172800, f"api.md §4.6. {_PLACEHOLDER}", types=_NUM),
    # ---- alignment (testspec.md §5, §5.1) ----
    _k("alignment.unload_tol_rel", 0.005, "testspec.md §5 1단계 (d)", types=_NUM),
    _k("alignment.dedup_tol_rel", 1e-9, "testspec.md §5 1단계 (e)", types=_NUM),
    _k("alignment.min_raw_points", 20, "testspec.md §5 1단계 / CURVE_TOO_FEW_POINTS"),
    _k("alignment.min_loading_fraction", 0.3, "testspec.md §5 1단계 / CURVE_NOT_MONOTONIC", types=_NUM),
    _k("alignment.contact_force_ratio", 0.02, "testspec.md §5 3단계", types=_NUM),
    _k("alignment.toe_correction", True, "testspec.md §5 3단계"),
    _k("alignment.toe_fit_lo", 0.10, "testspec.md §5 3단계 (G4 조정 항목 T-7)", types=_NUM),
    _k("alignment.toe_fit_hi", 0.40, "testspec.md §5 3단계 (G4 조정 항목 T-7)", types=_NUM),
    _k("alignment.toe_fit_min_points", 5, "testspec.md §5 3단계 / CURVE_NO_ELASTIC_REGION"),
    _k("alignment.time_shift_bounds_s", None, "testspec.md §5 3단계 (n차 예약, null)", types=_NUM_OR_NONE),
    _k("alignment.failure_cut", True, "testspec.md §5 4단계"),
    _k("alignment.failure_drop_ratio", 0.3, "testspec.md §5 4단계", types=_NUM),
    _k("alignment.grid_points", 200, "testspec.md §5 5단계 N"),
    _k("alignment.elastic_min_points", 30, "testspec.md §5 5단계"),
    _k("alignment.plastic_min_points", 30, "testspec.md §5 5단계"),
    _k("alignment.filter.kind", "none", "testspec.md §5 6단계: 준정적 none (고속 cfc는 n차)",
       choices=("none", "moving_average", "cfc")),
    _k("alignment.filter.presample_points", 2000, "testspec.md §5 6단계"),
    _k("alignment.filter.window", 11, "testspec.md §5 6단계"),
    _k("alignment.filter.cfc_class", 60, "testspec.md §5 6단계 (SAE J211 CFC)"),
    _k("alignment.output_oversample", 4, "testspec.md §5 7단계 k"),
    _k("alignment.elastic_dev_tol", 0.01, "testspec.md §5.1", types=_NUM),
    _k("alignment.elastic_min_raw_points", 5, "testspec.md §5.1 / CURVE_NO_ELASTIC_REGION"),
    _k("alignment.toe_method", "force_window", "testspec.md §5.2(1.4): 토우 맞춤 방법", choices=("force_window", "max_slope")),
    _k("alignment.max_slope_window_frac", 0.02, "testspec.md §5.2(1.4): 허용 범위 0.001-0.05 (G3-8)", types=_NUM),
    _k("alignment.max_slope_band", 0.7, "testspec.md §5.2(1.6: 0.7, 1.4-1.5: 0.9): k >= band * k_max (G3-8)", types=_NUM),
    _k("alignment.max_slope_slope_tol", 0.03, "testspec.md §5.2(1.6): 창 기울기 잡음 허용 tau (> 0, 창 폭 w_n) (G3-8)", types=_NUM,
       gt=0.0),
    # ---- (1.7) alignment: §5.2 직선성 검사, §5.3 출력 간격, §5.4 잡음 백색성 비 ----
    _k("alignment.max_slope_knee_tol", 0.25, "testspec.md §5.2(1.7): 맞춤 구간 꺾임 허용 knee_tol, 범위 0.1-0.5",
       types=_NUM, ge=0.1, le=0.5),
    _k("alignment.max_slope_search_shrink", 0.5, "testspec.md §5.2(1.7): 탐색 영역 축소 비 eta, 범위 0 < eta < 1",
       types=_NUM, gt=0.0, lt=1.0),
    _k("alignment.max_slope_search_max_iter", 8,
       "testspec.md §5.2(1.7): 탐색 영역 축소 최대 횟수 (정수 >= 0, 0 = 직선성 검사 끔 = 1.6)", ge=0),
    _k("alignment.noise_block_points", 8, "testspec.md §5.4(1.7): 블록 평균 점 수 m (정수 >= 2)", ge=2),
    _k("alignment.noise_min_blocks", 32, "testspec.md §5.4(1.7): R 계산 최소 블록 수 (정수 >= 2)", ge=2),
    _k("alignment.noise_ratio_max", 1.5,
       "testspec.md §5.4(1.7): 잡음 백색성 비 R 임계 (>= 1, 넘으면 CURVE_NOISE_NOT_WHITE·σ̂ 보정. 1.6 동작은 1e9)",
       types=_NUM, ge=1.0),
    _k("alignment.output_rule", "region", "testspec.md §5.3(1.7): 해석 출력 간격 규칙 (grid_min = 1.0-1.6)",
       choices=("region", "grid_min")),
    _k("alignment.output_elastic_min_steps", 20,
       "testspec.md §5.3(1.7): 탄성 구간 출력 스텝 n_e, 범위 정수 1-1000 (적용값 = max(설정값, 4*toe_fit_min_points))",
       ge=1, le=1000),
    _k("alignment.output_max_steps", None,
       "testspec.md §5.3(1.7): 출력 스텝 수 상한 (null = 상한 없음, > 0; 넘으면 OUTPUT_INTERVAL_CAPPED) (G3-15)",
       types=_INT_OR_NONE, gt=0),
    # ---- objective · cases · identifiability ----
    _k("objective.region_weights", {"elastic": 1.0, "plastic": 1.0}, "testspec.md §8: 구간 가중 w_k", types=(dict,)),
    _k("objective.shortfall_penalty", 1.0, "testspec.md §5 8단계 / §8 λ_s", types=_NUM),
    _k("objective.failed_run_J", 10.0, "testspec.md §8 해석 실패 J", types=_NUM),
    _k("objective.scalar_floor", 1e-12, "testspec.md §8 스칼라 하한", types=_NUM),
    _k("objective.scalar_baseline_floor_rel", 0.01, "testspec.md §8(1.4): 스칼라 기준값 하한(상대)", types=_NUM),
    _k("objective.similarity", "l2", "testspec.md §11 (n차 예약): l2 | iso18571", choices=("l2", "iso18571")),
    _k("cases.dimension_merge_rel_tol", 0.01, "testspec.md §9.1", types=_NUM),
    _k("identifiability.precheck_mode", "reject", "testspec.md §9.2 / T-5 (reject|warn)", choices=("reject", "warn")),
    _k("identifiability.min_points_per_param", 5, "testspec.md §9.2", types=_NUM),
    _k("identifiability.post_fit", True, "testspec.md §9.3"),
    _k("identifiability.fd_step_rel", 0.02, "testspec.md §9.3 h", types=_NUM),
    _k("identifiability.max_extra_evals", 30, "testspec.md §9.3"),
    _k("identifiability.corr_threshold", 0.95, "testspec.md §9.3", types=_NUM),
    _k("identifiability.min_sensitivity", 1e-3, "testspec.md §9.3", types=_NUM),
    _k("identifiability.max_condition", 1e8, "testspec.md §9.3", types=_NUM),
    _k("identifiability.friction_corr_threshold", 0.9, "testspec.md §9(1.4): μ 상관 임계", types=_NUM),
    _k("identifiability.friction_vif_r2_threshold", 0.95, "testspec.md §9(1.4): μ VIF R^2 임계", types=_NUM),
    # ---- testspec.bending (testspec.md §6, §10) ----
    _k("testspec.bending.prefer_deflection", False, "testspec.md §6 (결정 2026-11-08: 크로스헤드 기본)"),
    _k("testspec.bending.min_span_ratio", 4.0, "testspec.md §10.2 GEOMETRY_DIMENSION_INVALID", types=_NUM),
    _k("testspec.bending.beam_theory_span_ratio", 10.0, "testspec.md §10.2 BEAM_THEORY_APPROXIMATE", types=_NUM),
    _k("testspec.bending.overtravel_ratio", 0.05, "testspec.md §10.4 mo_dend", types=_NUM),
    _k("testspec.bending.min_eps_p0", 0.01, "testspec.md §10.5 eps_p_max0 하한", types=_NUM),
    _k("testspec.bending.rate_from_time_channel", True, "testspec.md §10.6"),
    _k("testspec.bending.dimension_source", "specimen", "api.md §4.5.1(1.4): 치수 출처 (1.3 동작)",
       choices=("specimen", "run_effective")),
    _k("testspec.bending.elastic_window", "prop_limit", "testspec.md §8.9.6(1.8): 굽힘 직접 산정 기본 창 규칙 (user 는 요청 전용)",
       choices=_ELASTIC_WINDOWS),
    # ---- testspec.compression (testspec.md §13, api.md §4.5.1; 1.4) ----
    _k("testspec.compression.prefer_strain", False, "testspec.md §13: 변형률 채널 우선"),
    _k("testspec.compression.min_aspect_ratio", 0.2, "testspec.md §13 h0/D0 하한", types=_NUM),
    _k("testspec.compression.buckling_aspect_ratio", 2.5, "testspec.md §13 좌굴 경고 h0/D0", types=_NUM),
    _k("testspec.compression.frustum_max_half_angle_deg", 30, "testspec.md §13 frustum 반각 상한(도)", types=_NUM),
    _k("testspec.compression.area_check_rel_tol", 0.02, "testspec.md §13 단면적 검사 상대오차", types=_NUM),
    _k("testspec.compression.overtravel_ratio", 0.05, "testspec.md §13 mo_dend", types=_NUM),
    _k("testspec.compression.max_nominal_strain", 0.6, "testspec.md §13 공칭 변형률 상한", types=_NUM),
    _k("testspec.compression.toe_method", "max_slope", "testspec.md §5.2·§13 토우 맞춤", choices=("force_window", "max_slope")),
    _k("testspec.compression.mu_bounds", [0.0, 0.5], "testspec.md §13 μ 범위 [lo, hi]"),
    _k("testspec.compression.mu_initial", 0.1, "testspec.md §13 μ 초기값", types=_NUM),
    _k("testspec.compression.mu_check_values", [0.0, 0.3], "testspec.md §13 μ 민감도 체크 값"),
    _k("testspec.compression.mu_sensitivity_tol_floor", 0.005, "testspec.md §13 μ 민감도 임계 하한", types=_NUM),
    _k("testspec.compression.mu_sensitivity_noise_factor", 3.0, "testspec.md §13 μ 민감도 잡음 배수", types=_NUM),
    _k("testspec.compression.barrel_weight", 0.5, "testspec.md §13 barrel 가중", types=_NUM),
    _k("testspec.compression.min_eps_p0", 0.01, "testspec.md §13 eps_p_max0 하한", types=_NUM),
    _k("testspec.compression.flow_hint_points", 16, "testspec.md §13 흐름 힌트 점 수"),
    _k("testspec.compression.rate_from_time_channel", True, "testspec.md §13 시간 채널로 속도 산출"),
    _k("testspec.compression.dimension_source", "run_effective", "api.md §4.5.1(1.4): 치수 출처",
       choices=("specimen", "run_effective")),
    _k("testspec.compression.valid_range_volume_percentile", 90, "testspec.md §13 유효범위 부피 백분위", types=_NUM),
    _k("testspec.compression.compliance_bounds_m_per_n", [1e-9, 1e-5], "testspec.md §13 C 식별 범위 [lo, hi] (m/N)"),
    _k("testspec.compression.elastic_window", "max_slope_band",
       "testspec.md §8.9.6(1.8): 압축 직접 산정 기본 창 규칙 (user 는 요청 전용)", choices=_ELASTIC_WINDOWS),
    _k("testspec.compression.friction_default", "fixed",
       "testspec.md §13.5(1.8): 압축 friction 생략의 뜻 (fixed = mu 입력 고정·권장값·FRICTION_VALUE_REQUIRED, "
       "identify = 1.4-1.7 동작, 1.7 재현 키 10번)", choices=("fixed", "identify")),
    _k("testspec.compression.mu_recommended", {"polymer": 0.05, "metal": 0.3, "elastomer": 0.4},
       "testspec.md §13.5(1.8): 요청에 mu 가 없을 때 재료 종류별 권장값 (키 polymer|metal|elastomer, 값 유한 >= 0)",
       types=(dict,), check=_check_mu_recommended),
    # ---- material (plugins.md §4.3, api.md §4.3) ----
    _k("material.default_density_kg_m3", 1000.0, "api.md §4.3 DENSITY_DEFAULTED (기본 1000)", types=_NUM),
    _k("material.default_E_range_pa", [1e6, 1e12], "plugins.md §4.3: [lower, upper], log"),
    _k("material.default_sigma_y_range_pa", [1e5, 5e9], "plugins.md §4.3: [lower, upper], log"),
    _k("material.mat024.max_strain", 0.2, "plugins.md §4.3 옵션 max_strain", types=_NUM),
    _k("material.mat024_coeff.default_law", "swift", "plugins.md §4.3 / U-1", choices=("swift", "voce", "swift_voce")),
    _k("material.mat024_table.nodes", 8, "plugins.md §4.3 옵션 table_nodes"),
    _k("material.mat024_table.smoothing_weight", 0.01, "plugins.md §4.3(1.2): 테이블 인접 기울기 정칙화 가중", types=_NUM),
    _k("material.mat024_table.first_node_strain", 0.002, "plugins.md §4.3(1.1): 테이블 첫 노드 소성변형률", types=_NUM),
    _k("material.mode_b.max_plastic_slots", 2, "plugins.md R11(1.4): 모드 B plastic 변수 슬롯 상한"),
    # ---- result · uncertainty (result.md) ----
    _k("result.table_points", 50, "result.md §3.2 / plugins.md §4.3"),
    _k("result.table_spacing", "geometric", "result.md §3.2", choices=("geometric", "linear")),
    _k("result.table_first_step", 1e-4, "result.md §3.2", types=_NUM),
    _k("result.extrapolate_to_strain", None, "result.md §3.2: null이면 행 추가 없음", types=_NUM_OR_NONE),
    _k("result.extrapolation_method", "last_slope", "result.md §3.2", choices=("last_slope", "hardening_law")),
    _k("result.at_bound_tol", 0.01, "result.md §4.2 PARAM_AT_BOUND", types=_NUM),
    _k("uncertainty.per_specimen_refit", False, "result.md §4.4"),
    _k("uncertainty.refit_max_evaluations", 30, f"result.md §4.4: run별 재식별 예산 ({_NO_VALUE})"),
    # ---- verify (result.md §4.9·§4.12, testspec.md §8.1) ----
    _k("verify.roundtrip_enabled", True, "result.md §4.9"),
    _k("verify.roundtrip_tol", 0.01, "result.md §4.9", types=_NUM),
    _k("verify.roundtrip_strain", None, "result.md §4.9: null = εp_valid", types=_NUM_OR_NONE),
    _k("verify.explicit_check.enabled", False, "testspec.md §8.1"),
    _k("verify.explicit_check.elform", 1, "testspec.md §8.1 요소 정식화"),
    _k("verify.explicit_check.hourglass.ihq", 6, "testspec.md §8.1"),
    _k("verify.explicit_check.hourglass.qm", 0.1, "testspec.md §8.1", types=_NUM),
    _k("verify.explicit_check.loading_velocity_m_s", 0.5, "testspec.md §8.1", types=_NUM),
    _k("verify.explicit_check.max_ke_ratio", 0.05, "testspec.md §8.1", types=_NUM),
    _k("verify.explicit_check.max_region_error", 0.05, "testspec.md §8.1", types=_NUM),
    _k("verify.explicit_check.max_peak_rel_diff", 0.05, "testspec.md §8.1", types=_NUM),
    _k("verify.explicit_check.run_timeout_s", None, "testspec.md §8.1: null → solver.run_timeout_s", types=_NUM_OR_NONE),
)

SPECS_BY_KEY: Final[dict[str, KeySpec]] = {s.key: s for s in KEY_SPECS}
assert len(SPECS_BY_KEY) == len(KEY_SPECS), "duplicate config key in KEY_SPECS"

#: 설정 키 전체 집합(점 표기). module-boundaries.md §6 표와 일치해야 한다.
CONFIG_KEYS: Final[frozenset[str]] = frozenset(SPECS_BY_KEY)

# 값이 사전인 키(하위 키는 병합), 접두 경로(섹션) 집합
_DICT_KEYS: Final[frozenset[str]] = frozenset(k for k, s in SPECS_BY_KEY.items() if isinstance(s.default, dict))
_PREFIXES: Final[frozenset[str]] = frozenset(
    ".".join(k.split(".")[:i]) for k in SPECS_BY_KEY for i in range(1, len(k.split(".")))
)
_ENV_NAME_TO_KEY: Final[dict[str, str]] = {k.replace(".", "__").upper(): k for k in SPECS_BY_KEY}


def default_values() -> dict[str, Any]:
    """점 표기 키 → 기본값(깊은 복사)."""
    return {s.key: copy.deepcopy(s.default) for s in KEY_SPECS}


def nest(flat: Mapping[str, Any]) -> dict[str, Any]:
    """점 표기 평면 매핑 → 중첩 사전 (예시 YAML 형태)."""
    root: dict[str, Any] = {}
    for key, value in flat.items():
        parts = key.split(".")
        node = root
        for p in parts[:-1]:
            node = node.setdefault(p, {})
        node[parts[-1]] = copy.deepcopy(value)
    return root


def default_nested() -> dict[str, Any]:
    return nest(default_values())


def _type_name(types: tuple[type, ...]) -> str:
    names = []
    for t in types:
        names.append("null" if t is type(None) else t.__name__)
    return "|".join(names)


def _validate(key: str, value: Any) -> Any:
    spec = SPECS_BY_KEY[key]
    types = spec.accepted_types()
    if object not in types:
        # bool 은 int 의 하위 클래스이므로 수치 키에서 따로 걸러낸다.
        is_bool = isinstance(value, bool)
        wants_bool = bool in types
        if is_bool and not wants_bool:
            raise ConfigError(f"config key {key!r}: expected {_type_name(types)}, got bool ({value!r})")
        if not isinstance(value, types):
            raise ConfigError(f"config key {key!r}: expected {_type_name(types)}, got {type(value).__name__} ({value!r})")
    if spec.choices is not None and value not in spec.choices:
        raise ConfigError(f"config key {key!r}: must be one of {list(spec.choices)}, got {value!r}")
    if in_config_hash(key) and _has_nonfinite(value):
        raise ConfigError(f"config key {key!r}: numbers must be finite (no inf/nan — key is part of config_hash), got {value!r}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        # `not (value op bound)` 꼴이라 NaN 은 어느 경계에서든 거절된다.
        if spec.gt is not None and not value > spec.gt:
            raise ConfigError(f"config key {key!r}: must be > {spec.gt:g}, got {value!r}")
        if spec.ge is not None and not value >= spec.ge:
            raise ConfigError(f"config key {key!r}: must be >= {spec.ge:g}, got {value!r}")
        if spec.lt is not None and not value < spec.lt:
            raise ConfigError(f"config key {key!r}: must be < {spec.lt:g}, got {value!r}")
        if spec.le is not None and not value <= spec.le:
            raise ConfigError(f"config key {key!r}: must be <= {spec.le:g}, got {value!r}")
    if spec.regex_items and isinstance(value, list):
        for i, item in enumerate(value):
            if not isinstance(item, str):
                raise ConfigError(f"config key {key!r}: item {i} must be a regex string, got {type(item).__name__} ({item!r})")
            try:
                re.compile(item)
            except re.error as e:
                raise ConfigError(f"config key {key!r}: item {i} is not a valid regex ({item!r}): {e}") from e
    if spec.check is not None:
        problem = spec.check(value)
        if problem:
            raise ConfigError(f"config key {key!r}: {problem}")
    return value


def _flatten_into(flat: dict[str, Any], node: Any, prefix: str, origin: str, unknown: list[str] | None = None) -> None:
    """중첩 사전을 점 표기 키로 펴며 `flat`에 반영한다. 모르는 키는 오류."""
    if not isinstance(node, Mapping):
        raise ConfigError(f"{origin}: section {prefix!r} must be a mapping, got {type(node).__name__}")
    for name, value in node.items():
        if not isinstance(name, str):
            raise ConfigError(f"{origin}: non-string key {name!r} under {prefix or '<root>'!r}")
        path = f"{prefix}.{name}" if prefix else name
        if path in SPECS_BY_KEY:
            _assign(flat, path, value, origin)
        elif path in _PREFIXES:
            _flatten_into(flat, value, path, origin, unknown)
        elif unknown is not None:
            unknown.append(path)  # doctor D01: 알 수 없는 키는 경고로만 모은다
        else:
            raise ConfigError(f"{origin}: unknown config key {path!r}")


def _coerce(key: str, value: Any) -> Any:
    """YAML 1.1(PyYAML)은 `off`·`no`·`false`를 bool False로 읽는다. 허용값에 `off`가 있는 문자열 키((1.7) `matnexus.source_fetch`,
    deploy.md §3.5 「`matnexus.source_fetch: off`」)는 False를 `off`로 되돌린다(파일·환경변수 모두). (1.8) 같은 이유로 허용값에
    `on`이 있는 키(`engine.elastic_direct.joint`)는 True(`on`·`yes`·`true`)를 `on`으로 되돌린다. 그 밖의 키는 그대로."""
    spec = SPECS_BY_KEY[key]
    if value is False and spec.choices is not None and "off" in spec.choices:
        return "off"
    if value is True and spec.choices is not None and "on" in spec.choices:
        return "on"
    return value


def _normalize_labels(key: str, value: Mapping[Any, Any], origin: str) -> dict[str, Any]:
    """(1.8) 라벨 키 사전(`KeySpec.label_keys`)을 정규화한다. 한 출처(파일·환경변수·덮어쓰기 하나) 안에서 정규화 뒤 같은
    라벨이 둘 이상이면 설정 로드 오류(module-boundaries.md B-43 — 예 `Metal`·` metal`)."""
    out: dict[str, Any] = {}
    seen: dict[str, Any] = {}
    for label, cls in value.items():
        if not isinstance(label, str):
            raise ConfigError(f"{origin}: config key {key!r}: label must be a string, got {label!r}")
        norm = normalize_material_label(label)
        if not norm:
            raise ConfigError(f"{origin}: config key {key!r}: label {label!r} is empty after normalization")
        if norm in out:
            raise ConfigError(f"{origin}: config key {key!r}: labels {seen[norm]!r} and {label!r} are the same after "
                              "normalization (case and surrounding spaces are ignored)")
        out[norm] = copy.deepcopy(cls)
        seen[norm] = label
    return out


def _assign(flat: dict[str, Any], key: str, value: Any, origin: str) -> None:
    value = _coerce(key, value)
    if SPECS_BY_KEY[key].label_keys and isinstance(value, Mapping):
        merged = dict(flat[key])
        merged.update(_normalize_labels(key, value, origin))  # 기본 표 위에 라벨 단위로 얹는다(같은 라벨이면 이 값 우선)
        flat[key] = merged
    elif key in _DICT_KEYS and isinstance(value, Mapping):
        merged = dict(flat[key])
        merged.update(value)  # 사전 값 키는 기본값 위에 얹어 병합
        flat[key] = merged
    else:
        flat[key] = copy.deepcopy(value)


def _env_overrides(env: Mapping[str, str]) -> list[tuple[str, Any, str]]:
    """MATOBSERVER__... 환경변수 → [(key, value, origin)]. 키 이름 대소문자는 표에 맞춘다."""
    out: list[tuple[str, Any, str]] = []
    for name in sorted(env):
        if not name.startswith(ENV_PREFIX):
            continue
        rest = name[len(ENV_PREFIX):]
        if not rest:
            raise ConfigError(f"environment variable {name!r}: missing key path")
        try:
            parsed = safe_load_yaml(env[name], unique_keys=True)
        except yaml.YAMLError as e:
            raise ConfigError(f"environment variable {name!r}: cannot parse value {env[name]!r}: {e}") from e
        origin = f"env {name}"
        if rest in _ENV_NAME_TO_KEY:
            out.append((_ENV_NAME_TO_KEY[rest], parsed, origin))
            continue
        # 사전 값 키의 하위 키: <KEY>__<SUB>
        for env_key, key in _ENV_NAME_TO_KEY.items():
            if key in _DICT_KEYS and rest.startswith(env_key + "__") and len(rest) > len(env_key) + 2:
                sub = rest[len(env_key) + 2:].lower()
                out.append((key, {sub: parsed}, origin))
                break
        else:
            raise ConfigError(f"environment variable {name!r}: unknown config key")
    return out


class _Node:
    """`cfg.solver.lsdyna.ncpu` 식 접근용 읽기 전용 뷰."""

    __slots__ = ("_cfg", "_prefix")

    def __init__(self, cfg: Config, prefix: str) -> None:
        object.__setattr__(self, "_cfg", cfg)
        object.__setattr__(self, "_prefix", prefix)

    def __getattr__(self, name: str) -> Any:
        path = f"{self._prefix}.{name}"
        if path in SPECS_BY_KEY:
            return self._cfg.get(path)
        if path in _PREFIXES:
            return _Node(self._cfg, path)
        raise AttributeError(f"unknown config key {path!r}")

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError("config is read-only")

    def __repr__(self) -> str:
        return f"<ConfigSection {self._prefix}>"


#: 1.0 별칭 키 -> 1.1 정식 키 (module-boundaries.md §6)
ALIASES: Final[dict[str, str]] = {
    "engine.elastic_stage.optimizer": "engine.stages.elastic.optimizer",
    "engine.plastic_stage.optimizer": "engine.stages.plastic.optimizer",
}


def _resolve_aliases(flat: dict[str, Any]) -> None:
    """별칭 키가 설정돼 있고 정식 키가 기본값 그대로면 정식 키에 별칭 값을 옮긴다 (정식 키를 직접 바꾼 경우 정식 키 우선)."""
    for old, new in ALIASES.items():
        if flat.get(old) is not None and flat[new] == SPECS_BY_KEY[new].default:
            flat[new] = flat[old]


class Config:
    """불변 설정 객체. 키는 점 표기(`"solver.lsdyna.ncpu"`) 또는 속성(`cfg.solver.lsdyna.ncpu`)으로 읽는다."""

    __slots__ = ("_values", "source_path")

    def __init__(self, values: Mapping[str, Any] | None = None, *, source_path: Path | None = None) -> None:
        flat = default_values()
        if values:
            for key, value in values.items():
                if key not in SPECS_BY_KEY:
                    raise ConfigError(f"unknown config key {key!r}")
                _assign(flat, key, value, "overrides")
        for key, value in flat.items():
            _validate(key, value)
        _resolve_aliases(flat)
        object.__setattr__(self, "_values", flat)
        object.__setattr__(self, "source_path", source_path)

    # ---- 읽기 ----
    def get(self, key: str) -> Any:
        try:
            return copy.deepcopy(self._values[key])
        except KeyError:
            raise KeyError(f"unknown config key {key!r}") from None

    __getitem__ = get

    def __contains__(self, key: object) -> bool:
        return key in self._values

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)
        if name in SPECS_BY_KEY:
            return self.get(name)
        if name in _PREFIXES:
            return _Node(self, name)
        raise AttributeError(f"unknown config section {name!r}")

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError("config is read-only")

    def keys(self) -> frozenset[str]:
        return frozenset(self._values)

    def to_flat_dict(self) -> dict[str, Any]:
        return copy.deepcopy(self._values)

    def to_dict(self) -> dict[str, Any]:
        """중첩 사전 (예시 YAML 형태)."""
        return nest(self._values)

    def section(self, prefix: str) -> dict[str, Any]:
        """접두 경로 아래 값을 중첩 사전으로 돌려준다 (`cfg.section("solver.lsdyna")`)."""
        if prefix not in _PREFIXES:
            raise KeyError(f"unknown config section {prefix!r}")
        sub = {k[len(prefix) + 1:]: v for k, v in self._values.items() if k.startswith(prefix + ".")}
        return nest(sub)

    def path(self, key: str) -> Path:
        """경로 값 키를 Path 로 (상대 경로는 현재 작업 폴더 기준 그대로)."""
        value = self._values[key]
        if not isinstance(value, str):
            raise ConfigError(f"config key {key!r} is not a path string: {value!r}")
        return Path(value).expanduser()

    def secret(self, key: str, env: Mapping[str, str] | None = None) -> str | None:
        """비밀값 키를 풀어 준다: `env:VAR` → 환경변수 값(없으면 ConfigError), 그 외 문자열은 그대로, None은 None."""
        value = self._values[key]
        if value is None:
            return None
        return resolve_secret(value, env, key=key)

    def with_overrides(self, overrides: Mapping[str, Any]) -> Config:
        """점 표기 덮어쓰기를 적용한 새 Config (시험·워커 보조용)."""
        merged = self.to_flat_dict()
        for key, value in overrides.items():
            if key not in SPECS_BY_KEY:
                raise ConfigError(f"unknown config key {key!r}")
            _assign(merged, key, value, "overrides")
        return Config(merged, source_path=self.source_path)

    def __repr__(self) -> str:
        return f"<Config source={str(self.source_path) if self.source_path else 'defaults'}>"


def resolve_secret(value: Any, env: Mapping[str, str] | None = None, *, key: str = "<value>") -> Any:
    """`env:VAR`(환경변수) · `file:<경로>`(파일 첫 줄, 앞뒤 공백 제거, deploy.md §2.4) 참조를 푼다. 참조가 아니면 그대로."""
    if isinstance(value, str) and value.startswith(SECRET_FILE_PREFIX):
        fpath = value[len(SECRET_FILE_PREFIX):].strip()
        if not fpath:
            raise ConfigError(f"config key {key!r}: empty file reference")
        try:
            text = Path(fpath).expanduser().read_text(encoding="utf-8-sig")
        except OSError as e:
            raise ConfigError(f"config key {key!r}: cannot read secret file {fpath!r}: {e.strerror or e}") from e
        return (text.splitlines() or [""])[0].strip()
    if isinstance(value, str) and value.startswith(SECRET_REF_PREFIX):
        var = value[len(SECRET_REF_PREFIX):]
        if not var:
            raise ConfigError(f"config key {key!r}: empty env reference")
        environ = os.environ if env is None else env
        if var not in environ:
            raise ConfigError(f"config key {key!r}: environment variable {var!r} is not set")
        return environ[var]
    return value


def load_config(path: str | os.PathLike[str] | None = None, env: Mapping[str, str] | None = None,
                unknown: list[str] | None = None) -> Config:
    """설정 로드: 기본값 ← YAML 파일 ← 환경변수.

    `path`가 주어지면 그 파일이 없을 때 오류. 없으면 `MATOBSERVER_CONFIG`(명시, 없으면 오류), 그것도 없으면
    `./config/matobserver.yaml`(없으면 기본값만).
    """
    environ = os.environ if env is None else env
    explicit: str | os.PathLike[str] | None = path if path is not None else environ.get(ENV_CONFIG_PATH)
    flat = default_values()
    source: Path | None = None

    if explicit is not None:
        source = Path(explicit).expanduser()
        if not source.is_file():
            raise ConfigError(f"config file not found: {source}")
    else:
        candidate = Path(DEFAULT_CONFIG_PATH)
        if candidate.is_file():
            source = candidate

    if source is not None:
        try:
            data = safe_load_yaml(source.read_text(encoding="utf-8"), unique_keys=True)
        except yaml.YAMLError as e:
            raise ConfigError(f"{source}: invalid YAML: {e}") from e
        if data is not None:
            _flatten_into(flat, data, "", str(source), unknown)

    for key, value, origin in _env_overrides(environ):
        _assign(flat, key, value, origin)

    for key, value in flat.items():
        _validate(key, value)
    return Config(flat, source_path=source)
