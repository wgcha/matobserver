schema_version: 1.8 · 상태: 초안(MINOR 1.8 — 선택 요청 필드 `elastic`(탄성 직접 산정 방법·창·출처), MatNexus 채택 탄성률·선언 물성 조회 §4.5.3, 결과 모듈러스 종류별 카드(E6 `slots[].cards[]`), phase·stage `elastic_direct`, 400 `ELASTIC_METHOD_UNSUPPORTED`·`ELASTIC_WINDOW_INVALID`·`ELASTIC_SOURCE_UNAVAILABLE`, (μ 입력 기본) 압축 μ 기본 = 입력 고정·재료 종류별 권장값·`SlotInput.material_class`·400 `FRICTION_VALUE_REQUIRED`·경고 `FRICTION_RECOMMENDED_USED`, 결합 μ 식별 결과 경고 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE`, 실행 오류 `ELASTIC_DIRECT_FAILED`. 1.7 항목은 그대로) · 2026-12-02 · 2026-12-03 1.7 확정본(main `dc5ba33`, 12-03 개정·구현 해석 포함) 위로 재기준

# API 계약 (REST)

matobserver의 외부 계약. 소비자는 MatNexus(서비스 토큰)와 관리자(관리자 토큰·CLI)다. 근거: `docs/plan.md` 「API 계약 초안」, 「레시피 구조」, 「시험 데이터 입력」, `docs/decisions.md`.

(1.7) 설계 검토·사용자 결정(decisions 2026-12-01·2026-12-02) 반영: 시험 곡선 원천은 원본 — `InlineRun.curve_source` 표기와 점 수 상한(§4.5), MatNexus 곡선 조회 경로의 표기(§4.5.1), **MatNexus `/source` 원본 직접 조회**(`tests[].source_fetch`, §4.5.2), history `stage_phase`·`run_detail`(§4.11), 실행 오류 `CONSECUTIVE_RUNS_FAILED`(§7.3), 400 `CURVE_TOO_MANY_POINTS`·`SOURCE_NOT_AVAILABLE`·`SOURCE_FORMAT_UNSUPPORTED`·`SOURCE_FORMAT_MISMATCH`·`SOURCE_TOO_LARGE`(§7.4). 요청 필드는 선택 필드 추가뿐이라 1.6 요청은 그대로 받는다. 호환 주의 3건은 변경 이력 1.6 → 1.7(2026-12-02) 행.

(1.8) 사용자 결정(decisions 2026-12-02 D1–D5) 반영 — 탄성 직접 산정([testspec.md §8.9](testspec.md)): 선택 요청 필드 `elastic`(§4.6.2: `method`·`window`·`user_window`·`source`), MatNexus 채택 처리 결과의 탄성률과 재료 선언 물성 조회(§4.5.3 — 종류·출처별 기록, 비교·경고 없음, 출처 선택은 같은 종류·조건부), 탄성계수는 모듈러스 종류별(굽힘·압축 각자)이고 결과 카드도 종류별(E6 `slots[].cards[]`, 1.7 `card_blocks` = 주 카드 — 사용자 결정 F1–F3), phase·`progress.stage`·history `stage` 값 `elastic_direct`(§4.9·§4.11·§5), 400 `ELASTIC_METHOD_UNSUPPORTED`·`ELASTIC_WINDOW_INVALID`·`ELASTIC_SOURCE_UNAVAILABLE`(§7.4), 실행 오류 `ELASTIC_DIRECT_FAILED`(§7.3). 1.7 요청은 그대로 받는다. **호환 주의**: 설정 기본 `engine.elastic_method = direct`라 같은 모드 A 요청의 결과 수치(E·테이블·J·평가 수)가 1.7과 다르다 — 1.7 결과는 설정 `engine.elastic_method: femu` 또는 요청 `elastic.method: "femu"`([deploy.md §3.6](deploy.md)). 변경 이력 1.7 → 1.8 행.

(1.4) 2차 압축: `test_type: compression`, 형상 `cylinder`·`frustum`·`auto`, `displacement_channel: strain`, 시험별 `friction`·`run_scalars`·`extensometer`·`region_weights`, μ 식별(`friction.mode=identify`)·공유(`share_with`), 모드 B 탄소성 해제, phase `friction_check`, 400 코드 추가(§7.4). MatNexus 참조 v1.352.0.

관련 계약: 재료·플러그인 이름은 [plugins.md](plugins.md), 응답 정의·정렬은 [testspec.md](testspec.md), 레시피 매니페스트는 [recipe.md](recipe.md), 결과 본문은 [result.md](result.md), 구현 소유는 [module-boundaries.md](module-boundaries.md).

## 1. 공통 규칙

| 항목 | 규칙 |
| --- | --- |
| 기본 경로 | `/v1` (메이저 버전). 호스트·포트는 설정 `api.host`, `api.port` |
| 형식 | 요청·응답 `application/json; charset=utf-8`. 파일 업로드만 `multipart/form-data`, 다운로드는 파일 스트림 |
| 단위 | **API 경계의 모든 수치는 SI**(m, N, Pa, s, kg/m³, 무차원 1). MatNexus 어휘와 같다. 해석 단위계(mm·N·s·tonne, MPa) 변환은 내부에서 한다([module-boundaries.md §3](module-boundaries.md)) |
| 시각 | ISO 8601 UTC(`2026-11-08T03:12:00Z`) |
| 필드 이름 | snake_case. 응답에 모르는 필드가 있으면 클라이언트는 무시해야 한다 |
| 요청 필드 | 엄격: 정의되지 않은 필드는 400 `SCHEMA_INVALID` |
| `schema_version` | 요청 본문(JSON)에 필수, 모든 응답 본문에 포함. 형식 `"MAJOR.MINOR"` (현재 `"1.8"`; `"1.0"`–`"1.7"` 요청도 수용. 요청 버전으로 필드 해석을 바꾸지 않는다 — 1.1–1.6과 같은 방식) |
| 페이지 | 목록은 `limit`(기본 `api.page_default_limit`=50, 최대 `api.page_max_limit`=500), `offset`(0부터). 응답 `{items, total, limit, offset}` (MatNexus `Page` 형과 같은 모양) |
| 경로 비노출 | 어떤 응답에도 서버 파일 경로를 넣지 않는다. 파일은 `file_id`(입력)·`artifact_id`(출력)로만 다룬다 |

### 1.1 식별자 규칙

| 대상 | 형식 | 예 | 비고 |
| --- | --- | --- | --- |
| 잡 | `cal_` + ULID(26자, Crockford base32 대문자) | `cal_01JC8Z6Q4M2V7R3T9X0A1B2C3D` | 생성 시각 정렬 가능 |
| 입력 파일 | `fil_` + ULID | `fil_01JC...` | `POST /v1/files` |
| 산출 파일 | `art_` + ULID | `art_01JC...` | §6 |
| 레시피 검증 | `ver_` + ULID | `ver_01JC...` | 레시피 등록 시 |
| 레시피 참조 | `recipe_id@version` | `flex3p-d790-utm01@3` | `recipe_id`: `^[a-z0-9][a-z0-9-]{2,63}$`, `version`: 양의 정수. [recipe.md §5](recipe.md) |
| MatNexus 시험 | UUID 문자열 | `test_run_ids` 원소 | MatNexus `TestRun.id` 그대로 |

ID는 불투명 문자열이다. 클라이언트는 접두사 외 구조를 해석하지 않는다.

## 2. 인증

plan.md 범위상 사용자 인증은 MatNexus 담당이다. matobserver는 **호출 주체의 권한만** 구분한다(결정 2026-11-08: 주체 구분 없이 권한으로만 구분).

| 토큰 | 헤더 | 허용 범위 | 설정 키 |
| --- | --- | --- | --- |
| 서비스 토큰 | `Authorization: Bearer <token>` | §3의 모든 비관리 엔드포인트 | `auth.service_tokens[]` (`{name, sha256}`; 평문 저장 금지) |
| 관리자 토큰 | 같음 | 서비스 범위 전체 + `/v1/admin/*` | `auth.admin_tokens[]` (같은 형식) |
| 없음 | — | `GET /v1/health` 만 | — |

- 토큰 비교는 SHA-256 해시 상수 시간 비교. 실패 시 401 `AUTH_REQUIRED`(헤더 없음) / 401 `AUTH_INVALID`(불일치), 권한 부족 403 `FORBIDDEN`.
- 잡에는 생성한 토큰의 `name`을 `created_by`로 기록한다(추적용, 접근 제어에는 쓰지 않음).
- matobserver → MatNexus 호출은 MatNexus 서비스 계정 PAT를 쓴다: `matnexus.base_url`, `matnexus.token`(환경변수 참조 `env:MATNEXUS_TOKEN` 형식 허용), `matnexus.timeout_s`. (1.7) 원본 파일 조회 `/source`(§4.5.2)도 같은 주소·토큰을 쓰고, 받기 시간 상한만 `matnexus.source_timeout_s`로 따로 둔다.

## 3. 엔드포인트 목록

| # | 메서드 | 경로 | 권한 | 용도 | 성공 응답 |
| --- | --- | --- | --- | --- | --- |
| E1 | GET | `/v1/health` | 없음 | 생존·버전 | 200 `{status, version, schema_version}` |
| E2 | POST | `/v1/files` | 서비스 | STP 등 입력 파일 업로드 | 201 `FileOut` |
| E3 | POST | `/v1/calibrations` | 서비스 | 잡 생성 | 201 `JobCreated` |
| E4 | GET | `/v1/calibrations` | 서비스 | 잡 목록(필터·페이지) | 200 `Page[JobSummary]` |
| E5 | GET | `/v1/calibrations/{job_id}` | 서비스 | 상태·진행률 | 200 `JobStatus` |
| E6 | GET | `/v1/calibrations/{job_id}/result` | 서비스 | 최종 결과 | 200 `Result` ([result.md](result.md)) |
| E7 | GET | `/v1/calibrations/{job_id}/history` | 서비스 | 반복 이력(페이지) | 200 `Page[HistoryItem]` |
| E8 | POST | `/v1/calibrations/{job_id}/cancel` | 서비스 | 중단 | 202 `JobStatus` |
| E9 | GET | `/v1/artifacts/{artifact_id}` | 서비스 | 파일 다운로드 | 200 스트림 |
| E10 | GET | `/v1/recipes` | 서비스 | 사용 가능(`active`) 레시피 목록 | 200 `Page[RecipeSummary]` |
| E11 | GET | `/v1/recipes/{recipe_id}/versions/{version}` | 서비스 | 레시피 공개 정보(파라미터·슬롯·응답) | 200 `RecipePublic` |
| E12 | GET | `/v1/registry` | 서비스 | 등록 플러그인 목록·버전·capabilities | 200 `Registry` |
| A1 | POST | `/v1/admin/recipes` | 관리자 | 레시피 등록(번들 업로드 → 검증 시작) | 202 `RecipeRegistered` (같은 해시 재등록은 200) |
| A2 | GET | `/v1/admin/recipes` | 관리자 | 전체 상태 레시피 목록 | 200 `Page[RecipeAdminSummary]` |
| A3 | GET | `/v1/admin/recipes/{recipe_id}/versions/{version}` | 관리자 | 상세(매니페스트·검증 보고서) | 200 `RecipeAdminDetail` |
| A4 | POST | `/v1/admin/recipes/{recipe_id}/versions/{version}/retire` | 관리자 | 폐기 | 200 `RecipeAdminSummary` |

E1–E9는 plan.md API 표 그대로, E10–E12와 A1–A4는 레시피·레지스트리 조회를 위해 추가했다(§10 가정 A-1).

## 4. 잡 API

### 4.1 E2 `POST /v1/files`

multipart 필드:

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| `file` | 파일 | 예 | 크기 ≤ `files.max_bytes`(기본 200 MiB). 초과 413 `FILE_TOO_LARGE` |
| `purpose` | string enum | 예 | `geometry_stp` (1차 유일값, 확장 가능 enum) |

업로드 시 검사: 확장자 `.stp`/`.step`, 첫 줄 `ISO-10303-21;`. 실패 400 `FILE_TYPE_UNSUPPORTED`. 형상 읽기 가능 여부(전체 임포트)는 잡 생성 시 검사한다(`STP_UNREADABLE`).

`FileOut`:

```json
{"schema_version": "1.0", "file_id": "fil_01JC...", "purpose": "geometry_stp",
 "filename": "pkg.stp", "bytes": 182733, "sha256": "e3b0...", "created_at": "2026-11-08T03:12:00Z"}
```

### 4.2 E3 `POST /v1/calibrations` — 요청 `CalibrationRequest`

헤더 `Idempotency-Key`(선택, ≤128자): 같은 키+같은 본문 해시는 기존 `job_id`를 200으로 돌려준다. 같은 키+다른 본문은 409 `IDEMPOTENCY_KEY_REUSED`. 키 보존 `api.idempotency_ttl_s`(기본 86400).

최상위 필드:

| 필드 | 타입 | 필수 | 단위 | 설명 |
| --- | --- | --- | --- | --- |
| `schema_version` | string | 예 | — | `"1.0"` |
| `name` | string ≤200 | 아니오 | — | 표시용 이름 |
| `material_ref` | object | 아니오 | — | `{matnexus_material_id: uuid}`. 목록 필터용. 없으면 첫 MatNexus run의 `material_id` |
| `tests` | `TestInput[]` (1..`api.max_tests_per_job`=8) | 예* | — | 시험 목록. 다중 시험 동시 피팅 단위 |
| `test_type`, `recipe`, `geometry`, `test_run_ids`, `inline_runs`, `displacement_channel`, `recipe_params`, (1.7) `source_fetch` | — | * | — | **단일 시험 약식**: `tests`를 생략하고 최상위에 `TestInput` 필드를 두면 `tests=[{test_key:"t1", ...}]`와 같다. `tests`와 동시 사용 시 400 `SCHEMA_INVALID` |
| `materials` | `MaterialsInput` | 예 | — | 재료 슬롯(§4.3) |
| `plasticity_mode` | `"coeff"` \| `"table"` | 아니오 | — | 슬롯 `material_model`이 별칭 `mat024`일 때의 해석 기본값. 생략 시 설정 `engine.default_plasticity_mode` |
| `optimizer` | string \| `{name, options}` | 아니오 | — | 탄소성 단계 최적화기 레지스트리 이름. 기본 `engine.stages.plastic.optimizer`(=`lsq`, 1.1; BO는 `"bo"`로 지정하는 옵션) |
| `elastic_optimizer` | string \| `{name, options}` | 아니오 | — | 탄성 단계 최적화기. 기본 `engine.stages.elastic.optimizer`(=`lsq`) |
| `solver` | string \| `{name, options}` | 아니오 | — | 솔버 어댑터 이름. 기본 `engine.default_solver`(=`lsdyna`) |
| `friction` | `FrictionInput` | 아니오 | — | 지그–시편 마찰(모든 시험 공통 기본). 생략 시 레시피 파라미터 `fric` 기본값. (1.4) 시험별 `tests[].friction`이 우선하고, 둘 다 없으면 TestSpec 기본(1.4–1.7 compression: `identify`). **(1.8, 사용자 결정 2026-12-03 「μ 입력 기본」) compression 기본은 `fixed`**: μ = 요청 `value`, 없으면 재료 종류별 권장값(+ 경고 `FRICTION_RECOMMENDED_USED`), 재료 종류도 정할 수 없으면 400 `FRICTION_VALUE_REQUIRED` — §4.6 「압축 μ 해석」. μ 식별은 `mode = identify`를 줄 때만(선택 기능). 설정 `testspec.compression.friction_default: identify`(1.7 재현)면 1.7 그대로(생략 = 식별, 값 없는 `fixed` = 레시피 `fric`) |
| `budget` | `BudgetInput` | 아니오 | — | 해석 예산 |
| `seed` | int ≥0 | 아니오 | — | 난수 시드. 생략 시 `engine.default_seed`. 재현성 근거 |
| `explicit_check` | `ExplicitCheckInput` | 아니오 | — | 식별 후 explicit 재현 검사(1차 옵션, §4.6.1). 생략 시 설정 `verify.explicit_check.enabled`(기본 false) |
| `elastic` | `ElasticRequest` | 아니오 | — | (1.8) 탄성 E를 정하는 방법·창·출처(§4.6.2). 생략 시 설정 기본(`engine.elastic_method` = `direct`, 창은 시험 종류별 기본, 출처 `computed`) |

`TestInput`:

| 필드 | 타입 | 필수 | 단위 | 설명 |
| --- | --- | --- | --- | --- |
| `test_key` | string `^[a-z0-9_]{1,16}$` | 예(약식은 자동 `t1`) | — | 잡 내 고유 |
| `test_type` | string | 예 | — | TestSpec 레지스트리 키. 1차 `bending`. 2차 `compression`(1.4 활성) (확장 가능 enum) |
| `recipe` | string | 예 | — | `recipe_id@version`. 상태 `active`여야 함 |
| `geometry` | `GeometryInput` | 예 | — | §4.4 |
| `test_run_ids` | uuid[] | † | — | MatNexus TestRun ID. SW가 직접 가져옴 |
| `source_fetch` | `"auto"` \| `"require"` \| `"off"` | 아니오 | — | (1.7) MatNexus 곡선을 원본 파일(`/source`)에서 받을지(§4.5.2). 생략 시 설정 `matnexus.source_fetch`(기본 `auto`). `off` = `/curve`만(1.6 동작), `auto` = `/curve`가 축약이면 원본, 원본을 못 읽거나(내용) 못 받으면(전송) `/curve`로 대체 + 경고 `SOURCE_FETCH_FALLBACK`, `require` = 원본 내용 실패 400·전송 실패 502. 적용값은 해석된 요청(`request_hash`)에 들어간다. `inline_runs`와 함께 주면 400 `SCHEMA_INVALID` |
| `inline_runs` | `InlineRun[]` | † | — | MatNexus 밖 데이터(오프라인·테스트). §4.5 |
| `displacement_channel` | `"auto"` \| `"displacement"` \| `"deflection"` \| (1.4) `"strain"` | 아니오 | — | 기본 `auto`. 규칙은 [testspec.md §6](testspec.md)(굽힘), [testspec.md §13.3](testspec.md)(압축). `strain`은 압축 전용 |
| `recipe_params` | object `{name: number}` | 아니오 | 매니페스트 선언 SI 단위 | 레시피 노출 파라미터 덮어쓰기. 우선순위: 이 값 > 시편 치수(MatNexus 키 매핑) > 레시피 기본값 |
| `user_window` | `{x_min, x_max}` | 아니오 | 기준축 단위(m 또는 s) | 사용자 절단점([testspec.md §5](testspec.md) 4단계) |
| `weight` | number >0 | 아니오 | 1 | 다중 시험 결합 가중 `W_t` (기본 1.0) |
| `friction` | `FrictionInput` | 아니오 | — | (1.4) 이 시험의 마찰. 최상위 `friction`보다 우선(§4.6) |
| `run_scalars` | object `{run_id: {key: number}}` | 아니오 | SI | (1.4) MatNexus run의 스칼라 측정값(MatNexus에 없는 값). 1.4 키: `barrel_diameter`[m](압축 cylinder, [testspec.md §13.6](testspec.md)). run_id는 `test_run_ids` 원소여야 함. inline run은 `InlineRun.scalars`를 쓴다(둘 다 주면 400 `SCALAR_INPUT_INVALID`) |
| `extensometer` | `{gauge_length: number}` | 아니오 | m | (1.4) 압축 `strain` 채널이 시편에 물린 신율계일 때 게이지 길이(없으면 압축계 = 초기 높이 기준). [testspec.md §13.3](testspec.md) |
| `compliance` | `{mode: "recipe"\|"identify", lower?, upper?, initial?}` | 아니오 | m/N | (1.4) 기본 `recipe`(레시피 C). `identify`는 압축·크로스헤드·모든 identify 슬롯 E `fixed_value`일 때만 C를 비재료 변수로 식별([testspec.md §13.5.1](testspec.md)), 아니면 400 `COMPLIANCE_IDENTIFY_UNSUPPORTED` |
| `region_weights` | `{elastic: number≥0, plastic: number≥0}` | 아니오 | 1 | (1.4) 이 시험의 구간 가중 w_k. 주면 미교정 압축 탄성 가중 자동 0([testspec.md §8.5](testspec.md))보다 우선. `objective.region_weights`·응답 `window.region_weights`보다 우선([testspec.md §8](testspec.md)). 둘 다 0이면 400 `SCHEMA_INVALID` |

† `test_run_ids`와 `inline_runs` 중 정확히 하나, 원소 1..`api.max_runs_per_test`(=20).

### 4.3 `MaterialsInput` — 재료 슬롯

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| `mode` | `"A"` \| `"B"` | 예 | A 단일 등가, B 요소별 다중 물성 |
| `slots` | `SlotInput[]` (1..`api.max_slots`=8) | 예 | 각 `slot` 이름은 **모든 시험 레시피의 매니페스트 슬롯에 존재**해야 함 |

`SlotInput`:

| 필드 | 타입 | 필수 | 단위 | 설명 |
| --- | --- | --- | --- | --- |
| `slot` | string `^[a-z][a-z0-9_]{0,15}$` | 예 | — | 매니페스트 `material_slots[].slot` |
| `role` | `"identify"` \| `"fixed"` | 예 | — | 식별 대상 / 고정 카드 |
| `material_model` | string | 예 | — | 레지스트리 이름: `mat001`, `mat024_coeff`, `mat024_table`, 별칭 `mat024`(→ `plasticity_mode`로 해석) |
| `options` | object | 아니오 | — | 모델별 옵션([plugins.md §4.3](plugins.md)). 예: `{hardening_law: "swift"}`, `{table_nodes: 8, max_strain: 0.2}` |
| `reference` | `CardBlocks` | fixed는 예, identify는 아니오 | SI | 기준 카드. [result.md §3](result.md)의 `card_blocks`와 같은 형식(`elastic`, `table`). `elastic.poisson_ratio`·`density`는 **입력값으로 기록**되며 식별하지 않음 |
| `params` | object `{param_name: ParamOverride}` | 아니오 | SI | 모델 `param_space()` 기본 범위 덮어쓰기 |
| `member_position` | int ≥0 | 아니오 | — | MatNexus ADR 0026 `member_position` 대응(모드 B 결과 반입용) |
| `material_class` | `"polymer"` \| `"metal"` \| `"elastomer"` | 아니오 | — | (1.8) 재료 종류(확장 가능 enum). 압축 μ를 요청에 주지 않았을 때 권장값을 고르는 데만 쓴다(§4.6 「압축 μ 해석」, [testspec.md §13.5](testspec.md)). 생략하면 필요할 때 MatNexus 재료군에서 유도(§4.5.1). 슬롯 결과 `material_family`(MaterialModel 재료군, 예 `j2_plasticity`)와 다른 축이다 |

`ParamOverride`: `{lower?: number, upper?: number, initial?: number, fixed_value?: number}`. `fixed_value`가 있으면 그 변수는 θ에서 빠진다. 이름은 슬롯 내부 이름(예: `E`, `sigma_y`, `K`, `n`). θ 전역 이름은 `"{slot}.{param}"`, 비재료(시험별) 변수는 `"_test.{test_key}.{param}"`([plugins.md §3](plugins.md) R1·R9). 1차 굽힘은 비재료 변수가 없다.

1차 제약(위반 시 400):

| 조건 | 코드 |
| --- | --- |
| `mode=A`인데 슬롯이 2개 이상이거나 형상 영역이 둘 이상의 슬롯에 매핑 | `MODE_A_MULTI_SLOT` |
| `mode=B`에서 `identify` 슬롯이 plastic 단계 변수를 가짐(fixed_value로 모두 고정하지 않음) | `MODE_B_PLASTIC_UNSUPPORTED` — **(1.4) 해제**: 이 조건으로는 더 이상 거절하지 않는다(코드는 호환 목록에 남김). 대신 plastic 변수 슬롯 수 > `material.mode_b.max_plastic_slots`(2)이면 `MODE_B_PLASTIC_SLOTS_EXCEEDED`, 시험 구성 부족은 식별성 사전 점검([testspec.md §8.6](testspec.md)) |
| `identify` 슬롯 0개 | `SLOT_NO_IDENTIFY` |
| (1.4) 슬롯 MaterialModel의 재료군이 솔버 `material_families`에 없음 | `MATERIAL_FAMILY_UNSUPPORTED` |

`ν` 미입력 시 400 `POISSON_RATIO_REQUIRED`(identify 슬롯도 `reference.elastic.poisson_ratio` 필수). `density` 미입력 시 설정 `material.default_density_kg_m3`(기본 1000)를 쓰고 경고 `DENSITY_DEFAULTED`.

### 4.4 `GeometryInput`

| 필드 | 타입 | 필수 | 단위 | 적용 kind | 설명 |
| --- | --- | --- | --- | --- | --- |
| `kind` | enum | 예 | — | 전부 | 1차 `box`, `layered_box`, `stp`. 2차 `cylinder`, `frustum`(1.4 활성), (1.4) `auto`(TestSpec이 MatNexus 단면 모양·치수로 확정, compression만 — [testspec.md §13.1](testspec.md)) (확장 가능 enum) |
| `dimensions` | object | 아니오 | m | box, layered_box | MatNexus 시편 치수 키 덮어쓰기. 굽힘: `width`, `thickness`, `total_length`. (1.4) 압축: `width`, `thickness`, `height`(굽힘 키 `total_length` 혼입은 400 `GEOMETRY_DIMENSION_INVALID`). 생략 키는 MatNexus 시편 치수(measured 우선, 없으면 nominal — §4.5.1)에서 |
| `layers` | `[{slot, thickness}]` | layered_box 예 | m | layered_box | 아래→위 적층. 두께 합은 `thickness`와 상대오차 ≤ `geometry.layer_sum_rel_tol`(1e-3) |
| `stack_axis` | `"z"` \| `"y"` | 아니오 | — | layered_box | 적층 방향. `z`=하중축(기본), `y`=폭 방향(측면 하중). 방향이 다른 시험 동시 피팅용 |
| `file_id` | string | stp 예 | — | stp | `POST /v1/files` 결과 |
| `placement` | object | 아니오 | m, deg | stp | `{mode: "auto"\|"explicit", translate: [x,y,z], rotate_deg: [rx,ry,rz]}`. 규약은 [recipe.md §4.3](recipe.md) |
| `body_slots` | `[{body: int\|string, slot}]` | stp 다중 바디 예 | — | stp | 바디 인덱스(0부터) 또는 STEP 바디 이름 → 슬롯 |
| `diameter`, `top_diameter`, `bottom_diameter`, `height` | number | — | m | cylinder, frustum | (1.4 활성) cylinder: `height`, `diameter` — 생략 시 MatNexus 「압축」 치수. frustum: `height`(생략 시 MatNexus), `top_diameter`·`bottom_diameter`는 **필수**(MatNexus에 키 없음 — [matnexus-integration.md](../matnexus-integration.md) R5). cylinder·frustum은 `dimensions` 객체를 쓰지 않는다(쓰면 400 `SCHEMA_INVALID`) |
| `file_id`, `placement` (압축) | — | — | m, deg | stp | (1.4) 압축 STP: 하중축 −z, 배치 규약은 [recipe.md §4.3](recipe.md) STP 행. MatNexus에 STP 참조 키 없음(R5) |

### 4.5 `InlineRun` (MatNexus 어휘 JSON)

```json
{
  "run_key": "spec01",
  "test_type_key": "flexural",
  "channels": {
    "force":        {"unit": "N", "values": [0.0, 1.2, ...]},
    "displacement": {"unit": "m", "values": [0.0, 1.0e-5, ...]},
    "deflection":   {"unit": "m", "values": [...]},
    "time":         {"unit": "s", "values": [...]}
  },
  "specimen_dimensions": {"width": 0.010, "thickness": 0.004, "span": 0.064},
  "conditions": {"temperature": 296.15, "test_speed": 3.3e-5},
  "instrument": "UTM-01",
  "specimen_ref": "S-01"
}
```

- 채널 키·단위는 MatNexus `BUILTIN_TEST_TYPES`의 채널 정의와 같다. 단위는 SI 정본만 허용(`N`, `m`, `s`, `1`). 다르면 400 `CHANNEL_UNIT_INVALID`. 모든 채널 길이 동일, ≥ `alignment.min_raw_points`(20).
- 치수 키는 MatNexus 시편 분류 「굽힘」 칸(`width`, `thickness`, `span`, `load_span`, `total_length`). (1.4) 압축은 「압축」 칸(`height`, `diameter`, `width`, `thickness`), `test_type_key: "compression"`, 채널 `force`·`displacement`·`strain`·`time`.
- (1.7) 선택 필드 `curve_source: "original" | "downsampled"`(생략 = 모름). 장비 원본 표본을 그대로 넣었으면 `original`, 축약·재표본·평활한 곡선이면 `downsampled`. `downsampled`이면 경고 `CURVE_DOWNSAMPLED_INPUT`. 수치 규칙에는 쓰이지 않고(축약 여부는 엔진이 곡선에서 직접 판정, [testspec.md §5.4](testspec.md)) 결과 `runs[].curve_source`에 기록된다. `fetched_hash`에 넣지 않는다.
- (1.7) **원본 곡선 제출 규칙**(사용자 결정 2026-12-01: 시험 곡선 원천은 원본, G4는 matobserver API 직접 제출): 제출자는 장비 원본 표본을 **재표본·축약·평활하지 않고** SI 단위 변환만 해서 `channels`에 넣는다. 채널당 점 수 상한 `api.inline_max_points`(기본 200000) 초과는 400 `CURVE_TOO_MANY_POINTS`(상한을 넘는 원본은 설정을 올린다 — 서버가 대신 줄이지 않는다). **호환 주의**: 1.6은 점 수 상한이 없어 20만 점을 넘는 inline run도 받았다 — 1.7은 같은 요청을 400으로 거절한다. 엔진은 입력 점을 줄이지 않고 정렬 1–6단계 규칙만 적용한다(창 맞춤은 `filter.presample_points` 균일 재표본 위에서, 최종 직선 맞춤과 잡음 추정은 원본 점으로 — [testspec.md §5.5](testspec.md)). 요청 본문 크기 한도는 웹 서버 설정을 따른다(20만 점 3채널 ≈ 12 MB). MatNexus에 이미 올린 시험은 inline으로 다시 보내지 않고 `test_run_ids` + `source_fetch`(§4.5.2)로 원본을 받게 할 수 있다.
- (1.4) 선택 필드 `scalars: {"barrel_diameter": m}`(run 스칼라 측정값, [testspec.md §13.6](testspec.md)), `specimen_meta: {"cross_section": "circle"|"rectangle"|…, "curve_origin": "measured"|…}`(MatNexus 어휘, `kind: auto` 판별·출처 경고용).

#### 4.5.1 (1.4) MatNexus 조회 보강 (Impl-Backend, MatNexus v1.352.0)

| 항목 | MatNexus 원천 | `RunRecord` |
| --- | --- | --- |
| 단면 모양·단면적·규격 | `GET /api/specimens/{id}/dimensions` → `SpecimenSizesOut.cross_section`, `area`, `standard` | `specimen_meta.cross_section`, `area_m2`, `standard` |
| 곡선 출처 | `GET /api/test-runs/{id}` → `curve_origin` | `specimen_meta.curve_origin`(없으면 `measured`) |
| 치수 출처 | **시험 종류별 기본**(decisions 2026-11-30): `testspec.bending.dimension_source` = `specimen`(1.3 동작 — `fields[].measured ?? nominal`, 해시·결과 보존), `testspec.compression.dimension_source` = `run_effective`(`GET /api/test-runs/{id}/instrument-dimensions` → `items[].run_m`·`source` = MatNexus 실효 치수: ① 그 시험 파일이 잰 값 ② 시편 실측 ③ 규격 공칭 ④ 재료 두께). 압축에서 `source = material`(④)인 치수는 **넣지 않는다**(누락 → TestSpec `SPECIMEN_DIMENSION_MISSING`, 요청 `geometry`로 보충 가능) | `specimen_dimensions`, `specimen_meta.dimension_sources`(`{key: source}`) → 결과 `metadata.tests[].dimension_sources` |
| 곡선 | `/curve`(1.3 그대로). v1.352의 `curve` 쿼리(곡선 키)는 쓰지 않는다(첫 곡선 = 압축·굽힘 파일의 단일 표). (1.7) `/curve`는 LTTB 축약이다(MatNexus 응답 `row_count` = 축약 전 원본 행 수): `row_count` ≤ `matnexus.curve_max_points`이면 무손실로 보고 `curve_source = original`, 넘으면 `downsampled`. `row_count`가 없는 응답(구버전 MatNexus 등 — 채널 쌍 응답 어디에도 정수 `row_count`가 없음)은 채널 쌍 응답 점 수의 최대가 `curve_max_points` 이상이면 `downsampled`(상한까지 찬 응답은 축약됐을 수 있으므로 보수적으로 — 1.7 구현 규칙, 1.8에서 계약에 명시). 여러 채널 쌍이면 정수 `row_count`가 있는 첫 쌍의 값을 쓴다. 축약 곡선을 역식별 입력으로 쓰게 되면(`source_fetch = off`, 또는 `auto`에서 원본 대체 실패) 경고 `CURVE_DOWNSAMPLED_INPUT` | `specimen_meta.curve_source`, (1.7) `specimen_meta.curve_fetch = "curve"` |
| (1.7) 원본 해상도 | `/source`(원본 파일) — §4.5.2. `/curve`가 축약일 때만 부른다 | `channels`(원본 행), `specimen_meta.curve_fetch = "source"`, 대체 시 `specimen_meta.source_fallback` |
| (1.8) 재료 종류(압축 μ 권장값용) | `GET /api/test-runs/{id}` → `material_id`, `GET /api/materials/{material_id}` → `family`(재료군 — MatNexus 기준정보 값, 부서마다 표기가 다른 자유 라벨). 1.8 기본(`testspec.compression.friction_default: fixed`)에서 압축 μ를 요청에 주지 않았고 슬롯 `material_class`도 없을 때만 부른다(§4.6 「압축 μ 해석」 — `identify` 설정이면 부르지 않음) | `specimen_meta.material_family_label`(받은 라벨), `specimen_meta.material_class`(아래 별칭으로 유도, 없으면 null) |

- `specimen_meta`는 `fetched_hash`에 넣지 않는다(1.3 bending 결과 해시 불변). 치수 값 자체는 `fetched_hash`(specimen_dimensions 포함)로 `input_hash`에 반영되고, 치수 출처 키(`testspec.*.dimension_source`)는 `testspec.*` 섹션이라 `config_hash`에도 들어간다. `kind: auto`가 `cross_section`으로 정한 형상은 해석된 요청(`request_hash`)에 들어간다.
- 치수 출처는 run마다 결과에 기록한다(result.md §4.1 `dimension_sources`).
- (1.8) 재료군 라벨 → `material_class` 별칭(라벨 정규화 = 대소문자·앞뒤 공백 무시). 기본 표: `metal` ← metal·metals·금속·steel·alloy·합금, `polymer` ← polymer·polymers·plastic·plastics·고분자·플라스틱, `elastomer` ← rubber·elastomer·고무·엘라스토머(MatNexus 재료군 이름 관례와 같은 묶음). 그 밖의 라벨(ceramic·composite·foam 등)·빈 값은 null(권장값 없음). 조회 실패는 다른 ⑤ 조회와 같이 502 `UPSTREAM_UNAVAILABLE`.
- (1.8) 설정 `matnexus.material_class_aliases`(`{라벨: 종류}`, 종류 ∈ `polymer`·`metal`·`elastomer`)는 기본 표와 **라벨 단위로 병합**한다 — 설정 라벨은 기본 표에 더해지고, 정규화한 라벨이 기본 표 라벨과 같으면 설정 값이 우선한다(그 라벨만 바뀌고 나머지 기본 라벨은 그대로). 설정 안의 라벨끼리 정규화 뒤 겹치면(예 `Metal`과 ` metal`) 설정 로드 오류다(module-boundaries.md B-43).

#### 4.5.2 (1.7) MatNexus 원본 곡선 직접 조회 `/source`

사용자 결정(2026-12-02): matobserver가 MatNexus에 올라간 장비 원본 파일을 직접 받아 원본 해상도로 식별한다(inline 원본 제출 §4.5도 유지). MatNexus는 수정하지 않는다. 원본 → `RunRecord` 변환 책임과 재표본 금지는 [testspec.md §5.5](testspec.md).

**MatNexus 공개 API**(v1.352.0, 읽기 전용, `/api` 아래):

| 엔드포인트 | 응답 | matobserver 사용 |
| --- | --- | --- |
| `GET /api/test-runs/{id}` (`TestRunDetailOut`) | 1.4 필드 + `source_filename`, `source_bytes`, `source_sha256`, `source_replaced_at`, `parser_version`(무엇으로 읽었나 — 예 `zwick_tra:1`, `profile:<키>`), `curves[]`(`key`, `row_count`, `channels`) | 크기 사전 검사, 무결성 대조, 기록 |
| `GET /api/test-runs/{id}/curve?x=&y=&max_points=` (`CurvePointsOut`) | `{x, y, row_count, returned, points: [[x, y], …]}`. `max_points` ≤ 5000(기본 1200). 결측 행을 뺀 행 수가 `max_points`를 넘으면 LTTB 축약 — 점은 원본 행 중에서 고르고 순서·첫 점·끝 점을 유지한다. 값은 MatNexus가 정규화한 SI | 1.6 그대로(채널 쌍 `(c, force)`) + `row_count`로 축약 판정 + 원본 열 대응의 기준 |
| `GET /api/test-runs/{id}/source` | 200 `application/octet-stream`, 본문 = 업로드된 장비 원본 파일 바이트 그대로, `Content-Disposition: attachment; filename="<원본 파일명>"`. 원본이 없으면 404(MatNexus 오류 코드 `MNX-TESTS-0014`), run이 없거나 토큰 사용자에게 보이지 않으면 404 | 원본 표 |

- **인증·연결**: `/curve`와 같은 `matnexus.base_url`·`matnexus.token`(서비스 계정 PAT, `Authorization: Bearer`). MatNexus는 `/source`에도 `/curve`와 같은 run 열람 검사를 쓰므로 `/curve`를 받는 토큰이면 `/source`도 받는다(새 권한 불필요). 받기 시간 상한은 `matnexus.source_timeout_s`(120), 나머지 호출은 `matnexus.timeout_s` 그대로.
- **파일 형식**: MatNexus는 원본 형식을 정하지 않는다 — 장비 파일을 그대로 보관하고 내장 파서(Zwick testXpert `.tra`: 요약 줄 → 채널 이름 줄 → 단위 줄 → 수치 줄)나 부서별 「형식 프로파일」(메타 블록·표 이름·헤더·단위 줄 유무가 파일마다 다른 표 형식, JSON 표)로 해석한다. 형식이 여럿이고 열 이름·단위 표기가 장비·부서 설정마다 다르므로 1.7은 아래 지원 범위만 읽고, 나머지는 거절 코드로 돌려준다.
- **크기**: 원본 파일 상한 `matnexus.source_max_bytes`(기본 52428800 = MatNexus 업로드 기본 한도 50 MiB), 표 행 수 상한 `matnexus.source_max_points`(기본 200000 — inline 상한과 같음). 바이트 상한은 받기 전(`source_bytes`)과 **받는 중**(누적 바이트) 둘 다 적용한다 — 메타가 비었거나 실제 파일과 달라도 상한을 넘는 순간 받기를 끊는다.

**지원 범위(1.7)** — 같은 파일에서 MatNexus와 같은 행을 읽어야 `/curve`와 대조된다. 그래서 MatNexus 내장 `.tra` 파서의 읽기 동작(공개 API로 관찰되는 결과 기준: `row_count`·`/curve` 점)에 맞춘다:

| 항목 | 규칙 |
| --- | --- |
| 인코딩 | UTF-8(BOM 허용) 먼저. 실패하면 `parser_version`이 `zwick_tra:`로 시작하는 run은 CP1252, 그 밖은 CP949 → CP1252 순(MatNexus와 같은 순서). 수·단위의 ASCII 부분은 어느 인코딩이든 같다. 모두 실패하면 `SOURCE_FORMAT_UNSUPPORTED`(`cause: encoding`) |
| 줄·구분자 | 모든 칸이 공백인 줄은 버린다(줄 세기에서도 뺀다). 구분자는 쉼표 → 세미콜론 → 탭 순으로, 아래 「표 시작」을 찾는 첫 구분자. 큰따옴표로 감싼 칸 허용. 칸 값은 앞뒤 공백·따옴표를 걷은 문자열 |
| 수 | 부호·지수 표기를 포함한 십진 실수(소수점 `.`). `nan`·`inf` 표기·자릿수 밑줄(`1_000`)·천 단위 쉼표는 수가 아니다. 소수점 쉼표 형식(세미콜론 구분 + `1,5`)은 지원 밖 — 수로 읽히지 않아 표 시작을 못 찾는다(`cause: no_table`). 주: MatNexus 파서는 Python `float` 문법이라 `nan`·`inf`·`1_000`을 수로 읽는다 — 이런 칸이 있는 파일은 표 시작·행 수 판정이 MatNexus와 달라질 수 있고, 그러면 대조 단계에서 `SOURCE_FORMAT_MISMATCH`(`auto`는 대체)가 된다 |
| 표 시작 | 모든 칸(2칸 이상)이 수인 줄이 **연속 두 줄** 나오는 첫 위치. 바로 위 줄 = 단위 줄, 그 위 줄 = 채널 이름 줄. 위에 두 줄이 없거나 둘 중 하나의 칸 수가 표 첫 줄과 다르면 `SOURCE_FORMAT_UNSUPPORTED`(`cause: no_header`). 표 앞의 메타·요약 줄은 읽지 않는다 |
| 표 본문 | 표 시작부터 **파일 끝까지**, 칸 수가 표 첫 줄과 같은 줄이 표의 행이다(칸 수가 다른 줄 — 잘린 마지막 줄·뒤쪽 요약 등 — 은 건너뛴다). 수로 읽히지 않는 칸(빈 칸·문자열)은 **결측**으로 두고 표는 계속된다. 표 행 수 = 이 행 수(결측 칸이 있는 행 포함 — MatNexus `row_count`와 같은 정의) |
| 단위 줄 | 칸마다 한 겹으로 싼 괄호 `(mm)`·`[mm]`를 벗겨 단위 표와 대조한다. 대소문자는 구분하되, 무시하는 범위는 `m`·`cm`·`mm`·`N`·`kN`·`s`·`sec`·`ms`·`min`뿐이다(`MM`·`n`·`KN`·`SEC`·`Sec` 등 허용). `um`·`µm`·`μm`·`%`·`mm/mm`은 표기 그대로만. 빈 칸·`-`·`1`은 무차원 1. 단위 표에 없는 기호의 열은 열 대응 후보에서 뺀다(MatNexus는 그 열을 환산하지 않고 두므로 값이 맞지 않는다). 알아본 단위가 2개 미만이면 `SOURCE_FORMAT_UNSUPPORTED`(`cause: units`) |
| 단위 표(SI 배율) | 길이 `m` 1, `cm` 1e-2, `mm` 1e-3, `um`·`µm`·`μm` 1e-6 / 힘 `N` 1, `kN` 1e3 / 무차원 `1`·`-`·빈 칸·`mm/mm` 1, `%` 0.01 / 시간 `s`·`sec` 1, `ms` 1e-3, `min` 60. MatNexus가 환산하는 단위만 둔다 — MatNexus가 모르는 단위(예: `in`·`lbf`)의 열은 MatNexus가 원값 그대로 두므로 우리가 환산하면 `/curve`와 항상 어긋난다(그래서 표에 넣지 않고, 그런 열은 후보에서 빠진다) |
| 지원 밖 | 스프레드시트(`.xlsx` 등)·이진·JSON → `SOURCE_FORMAT_UNSUPPORTED`(`cause: encoding` 또는 `no_table`). MatNexus 형식 프로파일(`parser_version` = `profile:<키>`)로 읽힌 파일도 같은 규칙으로 읽고, 프로파일의 읽기(첫 표만·비수치 줄에서 끝남·파일 밖 단위)와 행이 다르면 대조 단계에서 `SOURCE_FORMAT_MISMATCH`가 된다. 지원 확대는 MINOR |

**조회 절차**(`test_run_ids`의 run마다, 검증 ⑤):

1. `GET /api/test-runs/{id}`, 채널 쌍 `/curve` 조회(1.6 그대로). `/curve`의 `row_count` ≤ `matnexus.curve_max_points`이면 무손실이므로 여기서 끝낸다(`/source`를 부르지 않음, `curve_fetch = curve`, `curve_source = original`, 1.6과 같은 채널·`fetched_hash`). 이 단계의 실패는 1.6 규칙 그대로다(MatNexus 404 → `RUN_NOT_FOUND`, 연결·시간 초과·5xx·401/403 → 502 `UPSTREAM_UNAVAILABLE`, 모드 무관).
2. `source_fetch = off`이면 여기서 끝낸다(`curve_source = downsampled`, 경고 `CURVE_DOWNSAMPLED_INPUT`).
3. `source_bytes` > `matnexus.source_max_bytes` → `SOURCE_TOO_LARGE`(`cause: bytes`, 받지 않는다). `source_filename`이 없으면 `SOURCE_NOT_AVAILABLE`(`cause: no_source`).
4. `GET /source`를 스트리밍으로 받는다(시간 상한 `matnexus.source_timeout_s`). 404 → `SOURCE_NOT_AVAILABLE`(`cause: http_404`). 누적 바이트 > `source_max_bytes` → 즉시 끊고 `SOURCE_TOO_LARGE`(`cause: bytes`). **전송 실패**(연결 오류·시간 초과·받는 중 끊김·5xx — MatNexus가 메타에는 있는 원본 파일을 저장소에서 찾지 못해 5xx를 내는 경우 포함) → 아래 표. 401/403 → 502 `UPSTREAM_UNAVAILABLE`(모드 무관 — 같은 토큰으로 1을 통과했으므로 설정·권한 이상). 받은 바이트의 sha256 ≠ `source_sha256`이면 `SOURCE_NOT_AVAILABLE`(`cause: sha256_mismatch` — 조회 사이에 원본이 교체됨). `source_sha256`이 null이면 대조를 생략한다(행 수·값 대조가 교체를 잡는다).
5. 표 읽기·단위 환산(위 지원 범위). 범위 밖 `SOURCE_FORMAT_UNSUPPORTED`, 표 행 수 > `matnexus.source_max_points` → `SOURCE_TOO_LARGE`(`cause: rows`).
6. 열 대응·대조([testspec.md §5.5](testspec.md)). **필수 채널** = `force`와, 그 run의 채널 목록(`TestRunDetailOut.curves[0].channels`)에 시험의 변위 채널 규칙(굽힘 testspec.md §6, 압축 §13.3 — 요청 `displacement_channel`·`extensometer`, 설정 `prefer_deflection`·`prefer_strain`)을 적용했을 때 **TestSpec이 실제로 고를 x 채널 하나** — Backend는 TestSpec의 채널 선택 함수(`map_run`이 쓰는 같은 함수)를 호출해 정하고 규칙을 복제하지 않는다. 표 행 수 ≠ `row_count`(`cause: row_count`), 또는 필수 채널 중 하나라도 대응 열이 없거나(`cause: no_match`) 값이 다른 열이 둘 이상 대응되면(`cause: ambiguous`) `SOURCE_FORMAT_MISMATCH`(context `{cause, channel, candidates, rows, row_count}`). 필수가 아닌 채널(다른 x 후보·`time`)은 대응되면 원본 열로 싣고, 안 되면 버려 `conditions["_dropped_channels"]`에 적는다(오류 아님) — MatNexus가 계산해 만든 x 채널(원본 파일에 열이 없는 채널)은 필수가 아니면 이렇게 빠지고, 필수이면(예: `displacement_channel = strain` 명시 요청) 대응 실패로 아래 표를 따른다.
7. 성공: `RunRecord.channels` = 대응된 열(SI, 원본 행 그대로, 결측 행은 그 채널 쌍에서 뺀다 — `/curve`와 같은 처리), `curve_fetch = source`, `curve_source = original`.

**실패 처리**:

| 실패 | `source_fetch = require` | `source_fetch = auto` |
| --- | --- | --- |
| 1단계(run 메타·`/curve`) | 1.6 그대로(400 `RUN_NOT_FOUND` 등, 502) | 같음 |
| 3–6 원본 내용(`SOURCE_NOT_AVAILABLE`·`SOURCE_FORMAT_UNSUPPORTED`·`SOURCE_FORMAT_MISMATCH`·`SOURCE_TOO_LARGE`) | 400 `VALIDATION_FAILED` + 해당 코드(`details[].run_id`·`context`) | 1의 `/curve` 결과로 진행 + 경고 `SOURCE_FETCH_FALLBACK`(`reason` = 코드) + `CURVE_DOWNSAMPLED_INPUT` |
| 4 전송 실패(연결·시간 초과·끊김·5xx) | 502 `UPSTREAM_UNAVAILABLE` | 1의 `/curve` 결과로 진행 + 경고 `SOURCE_FETCH_FALLBACK`(`reason: UPSTREAM_UNAVAILABLE`) + `CURVE_DOWNSAMPLED_INPUT` (사용자 결정 E1, 2026-12-02) |
| 4 `/source` 401/403 | 502 `UPSTREAM_UNAVAILABLE` | 502 `UPSTREAM_UNAVAILABLE` |

**경고 `SOURCE_FETCH_FALLBACK`**(E3 응답 `warnings`와 결과 `warnings` 양쪽, 같은 내용): `run_id`는 경고 원소의 최상위 필드(result.md §4.10 `Warning.run_id` — context에 두지 않는다), `test_key` 포함. `context` = `{reason, cause, ...}` — `reason` ∈ `SOURCE_NOT_AVAILABLE` \| `SOURCE_FORMAT_UNSUPPORTED` \| `SOURCE_FORMAT_MISMATCH` \| `SOURCE_TOO_LARGE` \| `UPSTREAM_UNAVAILABLE`. 원본 내용 실패면 나머지 키는 같은 실패의 400 `details[].context`와 같다(§7.4). 전송 실패면 `cause` ∈ `timeout` \| `connection` \| `http_5xx`이고, `http_status`(정수)는 `http_5xx`일 때만 있다(`timeout`·`connection`의 context는 정확히 `{reason, cause}`). 경고·오류 `message`에는 `matnexus.base_url`·토큰·MatNexus 응답 본문을 싣지 않는다. E3는 동기 검증이므로 원본을 받는 시간(최대 `source_timeout_s`)만큼 응답이 늦어진다.

**기록 필드 가림**: `source_filename`은 결과·경고·오류 context 어디에 적든 **basename만**(마지막 `/`·`\` 뒤, 255자 자름) 적는다 — MatNexus 메타의 업로드 경로 조각이 결과에 남지 않게 한다. sha256은 `traceability.matnexus.source_sha256`에 run별로 남긴다.

**기존 조회와의 관계**: `/curve` 호출과 채널 쌍 규칙·치수 조회(§4.5.1)·`fetched_hash` 식은 그대로다. `/source`는 `/curve`가 축약일 때만 더해지는 호출이며, `/curve` 결과는 원본 열 대응의 기준으로도 쓰인다. 원본으로 받은 run은 채널이 원본 행 그대로라 1.6의 「쌍마다 다른 LTTB 표본 때문에 버린 채널」(`_dropped_channels`)이 생기지 않는다.

#### 4.5.3 (1.8) MatNexus 채택 탄성률·선언 물성 조회

사용자 결정(2026-12-02 D5): MatNexus가 처리 레시피로 낸 탄성률은 run마다 자동으로 생기지 않는다 — 사람이 처리를 돌려 결과를 저장·**채택**해야 생긴다. 채택된 값은 run의 시험 종류에 맞는 **모듈러스 종류**(굽힘 run → `flexural`, 압축 run → `compressive`)로 결과에 기록하고 다른 출처의 값과 나란히 둘 뿐 비교·경고하지 않는다(사용자 결정 F2, [testspec.md §8.9.12](testspec.md)). 요청 `elastic.source = matnexus_adopted`(§4.6.2)일 때만 아래 조건을 만족하면 **같은 종류**의 E 출처로 쓴다. MatNexus는 수정하지 않는다.

**MatNexus 공개 API**(v1.352.0, 읽기 전용, `/api` 아래, 같은 `matnexus.base_url`·`matnexus.token` — 처리 결과·입력 조회도 run 열람 검사만 하므로 새 권한 불필요):

| 엔드포인트 | 쓰는 응답 필드 | 용도 |
| --- | --- | --- |
| `GET /api/test-runs/{id}` (`TestRunDetailOut`, 1.4부터 조회) | `adopted_result_id`(채택한 처리 결과 id, 없으면 null), `curves[0].channels` | 채택 여부. null이면 아래 결과 조회를 하지 않는다 |
| `GET /api/processing/results?test_run_id={id}` (`ProcessingResultOut[]`) | 원소마다 `id`, `is_adopted`, `stale`(원본 파일 교체·시편 치수 변경 뒤의 낡은 결과), `recipe_key`, `recipe_revision`, `steps[]`(그때 돌린 단계 그대로 — 원소 `{plugin, options}`), `scalars[]`(`{key, value, si_unit, dimension, source}`), `warnings[]`, `failures[]`, `created_at` | `is_adopted = true`인 원소(= `adopted_result_id`)의 탄성률 |
| `GET /api/processing/inputs?test_run_id={id}` (`ProcessingScalarOut[]`) | `key`, `value`, `si_unit`, `source`. 재료 선언 물성은 `source = declared`, 키 `declared_poisson_ratio`·`declared_youngs_modulus`(MatNexus가 run의 시험 온도에 가장 가까운 선언 점을 고른 값). MatNexus는 ν를 재료 기본 칸에 두고 선언 물성 줄에서 빼므로 `declared_poisson_ratio`는 **대부분 없다** | ν 출처 둘째 순위·기록(testspec.md §8.9.4 — 1.8에서는 카드 ν가 사실상 유일 출처) |

탄성률 추출(채택 결과 원소에서):

| 시험 | `scalars[].key` | 방법 | 압축 변형 원천 |
| --- | --- | --- | --- |
| 굽힘(`flexural`) | `flexural_modulus`[Pa], 구간 `flexural_modulus_from`·`flexural_modulus_to`[1], 점 수 `flexural_modulus_points`, `flexural_modulus_r2` | `steps[]` 중 `plugin = "flexural.modulus"`의 `options.method`(없으면 MatNexus 기본 `chord`) | — |
| 압축(`compression`) | `compressive_modulus`[Pa], `compressive_modulus_from`·`_to`·`_points`·`_r2` | `plugin = "compression.modulus"`의 `options.method`(없으면 MatNexus 기본 `secant`) | `plugin = "compression.engineering"`의 `options.source`(`strain` \| `displacement` \| `auto`, 없으면 `auto` — `auto`는 run 채널에 `strain`이 있으면 `strain`) |

- 탄성률 키가 없으면(그 단계 실패·부분 결과) 그 run은 값 없음(`status: no_modulus`).
- **조회 시점·실패**: E3 동기 검증 ⑤(§4.7, run 조회와 같은 단계)에서 모드 A 잡의 MatNexus run마다, `matnexus.elastic_reference_fetch = true`(기본)일 때 한다(방법이 `femu`여도 기록용으로 조회). **`elastic.source = matnexus_adopted` 요청은 `elastic_reference_fetch: false`여도 조회한다**(채택 값을 출처로 쓰려면 조회가 필요하다 — 범위는 설정 `true`일 때와 같다). 기록용 조회(`source = computed`)의 실패(연결·시간 초과·4xx·5xx, 401/403 포함)는 잡을 막지 않는다 — 그 run `status: failed`, 경고 없음. `elastic.source = matnexus_adopted`이면: 처리 결과 조회의 전송 실패(연결·시간 초과·5xx)와 **401/403은 502 `UPSTREAM_UNAVAILABLE`**(§7.2 — 요청 문제가 아니라 서버의 MatNexus 자격 문제), 처리 결과가 없거나 채택할 수 없음(`adopted_result_id` null, 처리 결과 조회 404 또는 401/403 밖의 4xx, 채택 원소 없음)은 아래 ② `not_adopted`, 그 밖의 조건 위반은 400 `ELASTIC_SOURCE_UNAVAILABLE`(사유는 아래 표). 처리 입력(선언 물성) 조회 실패는 이때도 `declared_status: failed`만 남긴다(탄성률 값은 그대로). 호출은 run당 최대 2회 더해진다(`adopted_result_id`가 null이면 0회, 처리 입력 조회 1회).
- **전달·기록**: Backend가 `RunRecord.specimen_meta["matnexus_elastic"] = {status, declared_status, result_id, kind, value, method, strain_from, strain_to, points, r2, stale, recipe_key, recipe_revision, warnings_count, strain_source, declared_poisson_ratio, declared_youngs_modulus}`(값 SI, 없는 값 null)를 싣는다. `status`(처리 결과 조회 기준) ∈ `ok` \| `none`(채택 없음) \| `no_modulus` \| `failed` \| `disabled`. 선언 물성(처리 입력 조회)은 따로 `declared_status` ∈ `ok` \| `none`(선언 값 없음 — ν는 대부분 이 값) \| `failed` \| `disabled` — 처리 결과는 받고 입력 조회만 실패하면 `status: ok`·`declared_status: failed`·`declared_*` null(탄성률 값은 그대로 쓴다), 그 반대도 서로 독립. `fetched_hash` 밖이다 — 대조값은 결과 수치를 바꾸지 않는다. 엔진이 결과 `metadata.elastic.moduli.<kind>.matnexus_adopted`(result.md §4.14)로 옮긴다(`kind`는 run 시험 종류의 모듈러스 종류).

**출처 조건**(판정 순서: ⑧을 MatNexus 조회 **전에** 먼저 판정하고 위반이면 조회하지 않고 400 — `femu`·적용 밖·`fixed_value` 충돌이면 ⑤의 MatNexus 조회(시험 데이터 run 조회와 채택 E 조회 모두, 전송 실패 502 포함)를 하지 않는다 — MatNexus가 내려가 있어도 ⑧ 위반은 400. ⑧의 `not_applicable`(testspec.md §8.9.1 (a)–(d))은 Backend가 ⑤ 전(MatNexus 호출 0회)에 **요청과 레지스트리 정보만으로** 판정한다 — 입력: (a) 요청 `materials.mode`, (b) 시험마다 요청 `test_type`·`geometry.kind`(`auto`는 cylinder·box로만 정해지므로 지원으로 본다)·`extensometer` 유무와 TestSpec `elastic_support()`, (c) 선택 솔버 `SolverCapabilities.elastic_kinematics`(레지스트리), (d) 레시피 매니페스트 `analysis_mode`(③에서 읽은 레시피). run 채널·MatNexus 치수는 쓰지 않는다. 그다음 run마다 ①–⑦을 번호 순으로 보고 **첫 위반**을 그 run의 사유로 낸다. `elastic.source = matnexus_adopted` — 모듈러스 종류 k마다, 그 종류의 결합 대상 U_k(testspec.md §8.9.9)의 **모든 run**이 만족해야 한다. 값은 같은 종류 run의 값만 쓴다 — 굽힘 E에 압축 run 값을 쓰거나 그 반대는 없다):

| # | 조건 | 위반 `reason` |
| --- | --- | --- |
| ① | MatNexus run(`inline_runs` 아님) | `inline_run` |
| ② | 채택 결과가 있음 | `not_adopted` |
| ③ | `stale = false` | `stale` |
| ④ | 방법 ∈ {`regression`, `tangent`, `stress_window`} — `secant`(원점 할선, 고무·폼 관례 — G2 폴리머에서 −71%)와 `chord`(두 변형률 점을 잇는 현)는 제외. `chord`를 빼는 근거는 ⑤다: MatNexus는 현 결과의 점 수(`*_modulus_points`)를 항상 2로 기록하므로 현은 ⑤(점 ≥ 5)를 만족할 수 없다(두 점 보간이라 잡음에도 민감 — G2 굽힘 기본 현 6.1/12.3%, 측정). ④에 명시해 사유가 `method`로 일정하게 나오게 한다. MatNexus 굽힘 기본 방법이 `chord`이므로 굽힘 채택 값은 레시피에서 방법을 바꾼 경우에만 출처가 될 수 있다 | `method` |
| ⑤ | 점 수 ≥ 5(MatNexus 기울기 모듈 최소 점과 같음) | `too_few_points` |
| ⑥ | 압축은 변형 원천이 압축계(`strain`) — MatNexus 압축 처리는 크로스헤드 변위에서 장비 컴플라이언스를 빼지 않는다 | `crosshead_strain` |
| ⑦ | 탄성률 값이 양의 유한값 | `no_modulus` |
| ⑧ | 방법이 `direct`(요청 또는 설정 — `femu`면 E를 모든 시험이 공유해 FE로 구하므로 종류별 외부 E와 정의가 맞지 않는다)이고 직접 산정 가능 잡(모드 A, testspec.md §8.9.1 (a)–(d))이며 요청 `params.E.fixed_value`가 없음 | `method_femu` \| `not_applicable` \| `conflicts_fixed_value` |

- 값: 종류 k의 E = U_k의 모든 run E_mx의 산술평균(run 수 가중). 결과 `metadata.elastic.moduli.<k>.used_source = matnexus_adopted`, 종류별 카드(result.md §2 `cards[]`), 표기 「겉보기 E(MatNexus 정의)」 — 압축 공칭 변환·마찰 미보정, 굽힘 전단 미보정(testspec.md §8.9.10).
- 재현성: 해석된 요청(`request_hash`)에 `elastic.adopted = {run_id: {result_id, value}}`를 넣는다 — 채택 결과가 바뀌면 `input_hash`가 바뀐다.

### 4.6 `FrictionInput`, `BudgetInput`

| 객체 | 필드 | 타입 | 단위 | 설명 |
| --- | --- | --- | --- | --- |
| Friction | `mode` | `"fixed"` \| `"identify"` | — | 1차(굽힘) `identify`는 400 `FRICTION_IDENTIFY_UNSUPPORTED`(1.4에서도 굽힘은 그대로 — TestSpec `param_space`가 μ를 내지 않는 시험). 2차 압축에서 기본 `identify`(1.4–1.7). **(1.8) 압축 기본 `fixed`**(사용자 결정 2026-12-03 — 실제 압축 시험은 압판을 윤활하지 않으므로 μ는 사용자가 아는 시험 조건으로 본다). `identify`는 선택 기능(요청 시에만, 설정 `testspec.compression.friction_default: identify`면 1.7처럼 생략 = `identify`이고 값 없는 `fixed`도 1.7 규칙 — 아래 「1.7 재현 설정」). (1.8, 사용자 결정 2026-12-03) 정확도 경고 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE`(결과 `warnings`만, E3 응답에는 없음): direct 모드에서 압축 E를 testspec.md §8.9.9 순위 2로 정한 잡 — μ 식별 압축 + 다른 모듈러스 종류 시험(굽힘 등), 결합에 남은 사용자 입력 μ 압축(`friction.value` — 시험 실패·미교정 제외 뒤, testspec.md §8.9.9) 없음 — 권장값 압축만 있어도 해당 — 이고 솔버 탄성 운동학이 `end_friction = true`(LS-DYNA. 대리모델은 false라 경고 없음)일 때, `plastic` 단계 뒤 μ가 식별 변수로 남은 압축 시험마다(`share_with` 시험 포함, `friction_check`가 μ를 고정한 시험 제외) 1건. `femu`·순위 1(사용자 입력 μ 압축이 함께)·순위 3(압축 단독)에서는 나지 않는다 — 발생 조건 전체와 context는 [result.md §4.10](result.md) |
| | `value` | number ≥0 | 1 | fixed일 때. (1.8) 압축에서 생략하면 재료 종류별 권장값(아래 「압축 μ 해석」 — 1.8 기본 `friction_default: fixed`일 때. `identify` 설정이면 1.7처럼 레시피 파라미터 `fric`) |
| | `lower`, `upper` | number | 1 | identify일 때. (1.4) 생략 시 `testspec.compression.mu_bounds`([0.0, 0.5]) |
| | `initial` | number | 1 | (1.4) identify일 때 초기값·민감도 체크 「고정」 판정 시 고정값. 생략 시 `testspec.compression.mu_initial`(0.1) |
| | `share_with` | string | — | (1.4) `test_key`. 시험별 `tests[].friction`에서만. 그 시험의 μ 변수를 함께 쓴다(`mode`·값 필드와 동시 사용 불가). 규칙 [testspec.md §13.5](testspec.md), 위반 400 `FRICTION_SHARE_INVALID` |
| Budget | `max_evaluations` | int ≥1 | 회 | 해석 총 횟수 상한. 기본 `budget.default_max_evaluations`, 상한 `budget.max_evaluations_limit` 초과 400 `BUDGET_EXCEEDS_LIMIT` |
| | `max_wall_time_s` | number | s | 잡 전체 시간. 기본 `budget.default_max_wall_time_s` |
| | `run_timeout_s` | number | s | 해석 1회 상한. 기본 `solver.run_timeout_s` |

**(1.8) 압축 μ 해석**(사용자 결정 2026-12-03 「μ 입력 기본」, [testspec.md §13.5](testspec.md)) — 검증 ⑤(시험 데이터 조회) 뒤, 압축 시험마다(굽힘은 1.7 그대로). 아래 표는 **1.8 기본**(설정 `testspec.compression.friction_default = fixed`)이다:

| 순서 | 조건 | 결과 μ | 기록 `friction.source` |
| --- | --- | --- | --- |
| 1 | `share_with` 또는 `mode = identify`(시험별 > 최상위) | 1.4 규칙 그대로(식별 — 선택 기능) | `shared` \| `identified`(민감도 체크가 고정하면 `fixed_insensitive`) |
| 2 | `mode = fixed`(또는 생략)이고 `value` 있음 | 그 값 | `fixed_request`(사용자 입력) |
| 3 | `value` 없음, 재료 종류 c를 정할 수 있음 | `testspec.compression.mu_recommended[c]`(기본 polymer 0.05·metal 0.3·elastomer 0.4) + 경고 `FRICTION_RECOMMENDED_USED`(E3 응답 `warnings`와 결과) | `recommended_<c>` |
| 4 | `value` 없음, 재료 종류를 정할 수 없음 | 400 `FRICTION_VALUE_REQUIRED`(§7.4) — 확정(12-03 메인, A-16) | — |

- **1.7 재현 설정**(`testspec.compression.friction_default: identify`, deploy.md §3.6 1.7 재현 키 10번): 생략 = 1번(식별), `mode = fixed` + `value` = 2번, `mode = fixed`에 `value`가 없으면 **1.7 규칙 그대로 레시피 파라미터 `fric`**(recipe.md §3.2 우선순위 — 요청 `recipe_params` > MatNexus 치수 키 > 매니페스트 기본값, 결과 `friction.source = fixed_request`·`material_class`·`class_source` null)이다. 이 설정에서는 3·4번(권장값·경고 `FRICTION_RECOMMENDED_USED`·400 `FRICTION_VALUE_REQUIRED`)과 MatNexus 재료군 조회(§4.5.1)가 없고, 값 없는 `fixed`는 해석하지 않고 요청 그대로 둔다(엔진이 1.7처럼 `fric`을 쓴다).
- 재료 종류 c: 그 압축 시험이 쓰는 슬롯(레시피 매니페스트 슬롯 중 요청에 있는 것) 가운데 **`SlotInput.material_class` 값이 있는 슬롯끼리만** 비교한다 — 값이 있는 슬롯이 하나 이상이고 그 값이 모두 같으면 그 값(`class_source = request`, 값이 없는 슬롯은 무시). 값이 있는 슬롯이 없으면 MatNexus 재료군에서 유도(`class_source = matnexus_family`, §4.5.1) — 그 시험의 모든 MatNexus run이 같은 종류로 유도될 때만. 값이 있는 슬롯끼리 종류가 다르거나 run마다 유도 종류가 다르면(`class_conflict`), 슬롯 값이 없는 `inline_runs` 시험이면(`inline_runs`), 재료군이 비었거나(`no_material_class`) 아래 별칭에 없으면(`unmapped_family` — 세라믹·복합재·폼 등) 정할 수 없다(4번). 모드 B 다층 시편(`layered_box`)에서 층 슬롯마다 다른 종류를 주면 압판에 닿는 층이 시험·적층 방향마다 달라 권장값 하나를 고를 수 없으므로 `class_conflict`(400)이고 μ는 `friction.value`로 넣는다(한 슬롯에만 값을 주면 그 값을 쓴다).
- `inline_runs`의 범위: 한 시험은 `test_run_ids`와 `inline_runs` 중 하나만 쓰므로(§4.2 †) 한 시험 안에서 inline run과 MatNexus run이 섞이지 않는다 — `inline_runs` 사유는 그 시험 단위이고(슬롯 값이 있으면 그 값으로 정해져 사유가 되지 않는다), 같은 잡의 다른 시험은 자기 run으로 따로 정한다.
- 해석된 μ는 해석된 요청(`request_hash`)의 그 시험 `friction`에 `{mode: "fixed", value, source, material_class, class_source}`로 들어간다 — 엔진·TestSpec은 1.7처럼 `fixed`·`identify`·`share_with`만 본다. MatNexus 재료군 조회는 1.8 기본에서 3번의 슬롯 값이 없을 때만 한다(그 밖에는 호출 없음). 호출 수는 **요청 하나에서 서로 다른 재료(run의 `material_id`)마다 1회**다 — 같은 재료의 run·시험은 한 번 받은 `family`를 함께 쓴다.
- `share_with` 대상 시험이 `friction`을 주지 않으면(시험별·최상위 모두 생략) 1.8 기본에서 대상은 μ 고정(2–4번)이므로 그 `share_with`는 400 `FRICTION_SHARE_INVALID`(대상이 fixed — §7.4, testspec.md §13.5)다(대상의 μ도 정할 수 없으면 대상의 `FRICTION_VALUE_REQUIRED`가 먼저 나고 뒤 단계를 건너뛴다 — §4.7). 1.7(생략 = 식별)에서는 통과하던 요청이다 — 대상에 `friction: {mode: "identify"}`를 주거나 재현 키 10번을 둔다(호환 주의 ⑧).
- `femu`(탄성 방식)와 무관하게 같은 규칙이다 — 1.8 기본은 탄성 방식과 독립적으로 μ 입력이다. 1.7 동작(생략 = 식별, 값 없는 `fixed` = 레시피 `fric`, 재료군 조회 없음)은 위 「1.7 재현 설정」.

### 4.6.1 `ExplicitCheckInput` — explicit 재현 검사(1차 옵션)

식별 완료 후 최종 카드를 제품 낙하 모델과 같은 요소 정식화·explicit 해석으로 같은 시험·레시피에 1회 재실행해 F-δ 차이를 결과에 기록한다. 판정은 **경고만**(잡 거절·실패 없음). 절차·지표는 [testspec.md §8.1](testspec.md), 결과는 [result.md §4.12](result.md).

| 필드 | 타입 | 필수 | 단위 | 설명 |
| --- | --- | --- | --- | --- |
| `enabled` | bool | 예 | — | |
| `tests` | string[] | 아니오 | — | 대상 `test_key`. 생략 시 전체 |
| `section` | object | 아니오 | — | 슬롯 공통 덮어쓰기 `{elform: int, hourglass: {ihq: int, qm: number}}`. 슬롯별은 `slots: {slot: {...}}`. 생략 시 설정 `verify.explicit_check.elform`·`verify.explicit_check.hourglass.*` |
| `loading_velocity` | number >0 | 아니오 | m/s | 준정적 압자 속도. 생략 시 `verify.explicit_check.loading_velocity_m_s` |
| `max_ke_ratio` | number | 아니오 | 1 | 운동에너지/내부에너지 비 상한. 생략 시 `verify.explicit_check.max_ke_ratio` |

(1.4) 축대칭 케이스(cylinder·frustum)는 낙하 모델 요소 정식화와 비교할 수 없어 explicit 재현 검사를 하지 않는다: 요청·설정 어느 쪽으로 켜져도 거절 없이 `skipped`(`skip_reason: axisymmetric_model`) + 경고 `EXPLICIT_CHECK_SKIPPED`.

요청에서 `enabled=true`인데 레시피에 explicit 제어 파일이 없거나 레시피 검증에서 질량 스케일링(`WARN_MASS_SCALING`)이 기록됐으면 400 `EXPLICIT_CHECK_UNAVAILABLE`; elform이 시편 topology와 맞지 않으면 400 `EXPLICIT_CHECK_SECTION_INVALID`. 설정 기본값으로 켜진 경우에는 같은 조건에서 검사를 건너뛰고 경고 `EXPLICIT_CHECK_SKIPPED`.

### 4.6.2 (1.8) `ElasticRequest` — 탄성 E를 정하는 방법

탄성 직접 산정([testspec.md §8.9](testspec.md)). 모든 필드 선택이며 생략 = 설정 기본값. 해석된 값은 해석된 요청(`request_hash`)에 들어간다 — `{method, method_requested, window, user_window, source, adopted}`: `method`는 요청 또는 설정 `engine.elastic_method`로 정한 값, `method_requested`는 요청 원래 값(생략이면 null — result.md §4.14), `window`는 요청 값이고 **생략이면 null = 시험 종류별 설정 `testspec.<kind>.elastic_window` 기본값을 쓴다는 뜻**(그 값은 `config_hash`로 재현된다), `source`는 요청 또는 `computed`(module-boundaries.md §4.1).

| 필드 | 타입 | 기본 | 설명 |
| --- | --- | --- | --- |
| `method` | `"direct"` \| `"femu"` | 설정 `engine.elastic_method`(`direct`) | `direct` = 곡선에서 E를 직접 산정하고 plastic 단계부터 FE(testspec.md §8.9). `femu` = 1.7 단계(elastic 단계 FE 식별) 그대로. **명시한** `direct`가 적용 조건(모드 A·지원 형상·채널·솔버 운동학 선언·준정적, testspec.md §8.9.1)을 못 맞추면 400 `ELASTIC_METHOD_UNSUPPORTED`. 설정 기본값으로 온 `direct`는 거절하지 않고 `femu`로 돈다(결과 `metadata.elastic.not_applicable`) |
| `window` | `"max_slope_band"` \| `"prop_limit"` \| `"iso_chord"` \| `"stress_band"` \| `"user"` | 시험 종류별 설정(`testspec.compression.elastic_window` = `max_slope_band`, `testspec.bending.elastic_window` = `prop_limit`) | 창 규칙(testspec.md §8.9.6). 주면 잡의 모든 시험에 쓴다. `femu`면 무시(대조 직접 산정에만 쓰임) |
| `user_window` | `{strain: [lo, hi]}` \| `{stress: [lo, hi]}` \| `{displacement: [lo, hi]}` | — | `window = "user"`일 때 필수, 그 밖에는 금지. 키 하나만. 단위 1 · Pa · m(원점 이동 뒤 x'). 0 ≤ lo < hi |
| `source` | `"computed"` \| `"matnexus_adopted"` | `computed` | E의 출처. `computed` = 직접 산정(또는 `femu` FE). `matnexus_adopted` = 모듈러스 종류마다 같은 종류의 MatNexus 채택 탄성률을 외부 고정 E로 씀(§4.5.3 출처 조건, 위반 400 `ELASTIC_SOURCE_UNAVAILABLE`). 요청 `params.E.fixed_value`가 있으면 그것이 최우선이고 `matnexus_adopted`와 함께 주면 400 `ELASTIC_SOURCE_UNAVAILABLE`(`conflicts_fixed_value`). 방법이 `femu`(요청 또는 설정)이면 `matnexus_adopted`는 400(`method_femu`) |

- joint 켬·끔(testspec.md §8.9.11)은 설정 `engine.elastic_direct.joint`로만 정한다(요청 필드 없음 — G3-17 게이트로 기본값을 정하는 항목).
- 시험별 창 지정(`tests[].elastic`)은 1.8에 없다(같은 창이 굽힘·압축에 모두 적용). 필요하면 MINOR로 추가.

### 4.7 E3 응답과 검증

성공 201 `JobCreated`:

```json
{"schema_version": "1.0", "job_id": "cal_01JC...", "status": "queued",
 "created_at": "2026-11-08T03:12:00Z", "warnings": [{"code": "COMPLIANCE_MISSING", "message": "...", "test_key": "t1"}]}
```

잡 생성 전에 **동기 검증**한다(plan: 입력 검증 실패는 잡 생성 전 400). MatNexus 조회도 이 단계에서 수행하고 받은 데이터를 잡 입력 스냅샷으로 저장한다(재현성). MatNexus에 닿지 못하면 502 `UPSTREAM_UNAVAILABLE`. (1.7) ⑤에서 `/source` 원본 조회(§4.5.2)도 한다. 잡 생성 시점 경고에 `SOURCE_FETCH_FALLBACK`·`CURVE_DOWNSAMPLED_INPUT`(조회 경로)과 `BUDGET_BELOW_RECOMMENDED`(엔진 preflight, [testspec.md §8.2](testspec.md))가 더해진다 — 같은 경고는 결과 `warnings`에도 실린다.

검증 순서: ① 스키마 ② 레지스트리 이름 ③ 레시피 상태·시험 종류 ④ 슬롯 대응 ⑤ 시험 데이터 조회·매핑(TestSpec) ⑥ 곡선 품질 ⑦ 형상(STP 임포트 포함) ⑧ 파라미터 범위 ⑨ 조합 호환(재료–솔버–시험) ⑩ 식별성 사전 점검. 오류는 한꺼번에 모아 `details[]`로 반환한다(⑤ 실패 시 ⑥ 이후는 건너뜀).

(1.8) 압축 μ 해석(§4.6 「압축 μ 해석」 — MatNexus 재료군 조회 포함)과 400 `FRICTION_VALUE_REQUIRED`는 ⑤ 직후(탄성 출처 조건보다 앞), 경고 `FRICTION_RECOMMENDED_USED`는 E3 응답 `warnings`에 실린다. `FRICTION_VALUE_REQUIRED`가 한 건이라도 나면 ⑤ 실패와 같이 그 뒤(탄성 출처 조건 ①–⑦, ⑥–⑩)를 건너뛰고 그때까지 모은 `details[]`로 400을 낸다(⑤가 실패하면 μ 해석도 하지 않는다). (1.8) 탄성 직접 산정 검증 위치: `elastic.window`·`user_window` 모양은 ①(`ELASTIC_WINDOW_INVALID`), MatNexus 채택 탄성률·선언 물성 조회(§4.5.3)는 ⑤, `elastic.source = matnexus_adopted` 출처 조건은 ⑤ 직후, 명시한 `elastic.method = direct`의 적용 조건(모드 A·형상·채널·솔버 운동학 선언·준정적)은 ⑨(`ELASTIC_METHOD_UNSUPPORTED`). 직접 산정 자체(창·회귀·품질)는 잡 실행 중 엔진이 하므로 E3에서 실패하지 않는다(실패 처리는 testspec.md §8.9.8).

### 4.8 E4 `GET /v1/calibrations`

쿼리: `status`(복수 허용, 쉼표), `created_from`, `created_to`(ISO 8601), `material_id`(uuid, `material_ref`), `test_type`, `recipe_id`, `limit`, `offset`. 정렬 `created_at` 내림차순 고정.

`JobSummary`:

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| `job_id` | string | |
| `name` | string \| null | |
| `status` | enum | §5 |
| `phase` | enum \| null | §5 |
| `test_types` | string[] | |
| `recipes` | string[] | `recipe_id@version` |
| `material_id` | uuid \| null | |
| `best_J` | number \| null | |
| `created_at`, `finished_at` | string \| null | |

### 4.9 E5 `GET /v1/calibrations/{job_id}` — `JobStatus`

```json
{
  "schema_version": "1.0",
  "job_id": "cal_01JC...",
  "status": "running",
  "phase": "plastic",
  "iter": 37,
  "best_J": 0.0412,
  "progress": {"stage": "plastic", "stage_iter": 21, "max_evaluations": 120,
               "evaluations_failed": 1, "best_J_stage": 0.0412, "elapsed_s": 5130.2},
  "cancel_requested": false,
  "created_at": "...", "started_at": "...", "finished_at": null,
  "created_by": "matnexus-prod",
  "warnings": [],
  "error": null
}
```

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| `iter` | int | 완료된 해석 평가 수(전 단계 누적, plan의 `iter`) |
| `best_J` | number \| null | 현재 단계까지 최소 목적함수([testspec.md §8](testspec.md)) |
| `progress.stage` | `"preprocess"` \| `"elastic"` \| (1.8) `"elastic_direct"`(탄성 직접 산정, FE 평가 없음) \| (1.4) `"friction_check"` \| `"plastic"` \| `"joint"`(1.2) \| `"diagnostics"` \| `"finalize"` \| `"explicit_check"` | |
| `error` | `{code, message}` \| null | `failed`일 때만. 코드는 §7.3 |

### 4.10 E6 `GET /v1/calibrations/{job_id}/result`

`succeeded`일 때만 200 `Result`([result.md](result.md) 전체 스키마). (1.8) 결과 카드는 슬롯마다 `cards[]`(모듈러스 종류별 — direct 모드 다중 종류 잡이면 여러 개, 그 밖 1개)이고, 1.7 필드 `slots[].card_blocks`는 **주 카드**(요청 첫 시험 종류)다 — 1.7 클라이언트는 그대로 읽는다(result.md §2). 그 외 상태는 409 `JOB_NOT_SUCCEEDED`(`details[0].status`에 현재 상태).

### 4.11 E7 `GET /v1/calibrations/{job_id}/history` — `HistoryItem`

쿼리 `stage`, `limit`, `offset`. 모든 상태에서 조회 가능. 정렬 `eval_index` 오름차순.

| 필드 | 타입 | 단위 | 설명 |
| --- | --- | --- | --- |
| `eval_index` | int | — | 0부터, 잡 내 고유 |
| `stage` | `"elastic"` \| (1.8) `"elastic_direct"`(탄성 전용 direct 잡의 최적점 기록 평가 1건만, 예산 밖 — [testspec.md §8.9.2](testspec.md)) \| (1.4) `"friction_check"`(예산 포함, [testspec.md §8.4](testspec.md)) \| `"plastic"` \| `"joint"`(1.2, 예산 포함) \| `"diagnostics"` \| `"roundtrip"` \| `"explicit_check"` | — | explicit_check 평가는 예산 밖 |
| `theta` | object `{"{slot}.{param}" \| "_test.{test_key}.{param}": number}` | SI | 이 평가의 전체 θ(고정값 제외). 재료·비재료 이름 공간은 [plugins.md §3](plugins.md) R1·R9 |
| `J` | number \| null | 1 | 결합 목적함수. 실패 시 페널티 값 |
| `J_components` | object | 1 | `{test_key: {response_key: {elastic, plastic, shortfall, scalar}}}`. (1.4) 스칼라 응답(`barrel_diameter`)은 `scalar`만 채운다 |
| `status` | `"ok"` \| `"penalized"` | — | penalized=해석 실패·시간 초과·범위 부족 페널티 적용 |
| `run_status` | object | — | `{test_key/case_id: "normal"\|"error"\|"timeout"\|"diverged"\|"license_timeout"}` |
| `mode_used` | object | — | `{test_key/case_id: "implicit"\|"explicit"}` |
| `wall_time_s` | number | s | |
| `is_best` | bool | — | 단계 최적 갱신 여부 |
| `stage_phase` | int \| null | — | (1.7) `plastic` 단계가 2구간일 때 1 \| 2([testspec.md §8.7](testspec.md)), 그 밖에는 null |
| `run_detail` | object | — | (1.7) `{test_key/case_id: {elapsed_s, license_waits, fallback_used, termination_message}}`. `termination_message`는 솔버 종료 문구(≤240자, 절대 경로는 `<path>`로 가림). 시간 초과·실패 원인 진단용([testspec.md §8.8](testspec.md)) |
| `started_at` | string | — | |

### 4.12 E8 `POST /v1/calibrations/{job_id}/cancel`

본문 없음. `queued`면 즉시 `cancelled`. `running`이면 `cancel_requested=true`로 202를 돌려주고, 워커가 `worker.cancel_poll_s`(기본 5) 안에 실행 중 해석을 종료한 뒤 `cancelled`로 바꾼다. 종결 상태면 409 `JOB_ALREADY_FINISHED`.

Backend 취소 처리 규칙(1.1): 엔진은 `CancelToken`을 확인하면 예외 `CalibrationCancelled`([module-boundaries.md §4.1](module-boundaries.md))로 빠져나온다. 워커는 ① `CalibrationCancelled`, ② 취소 요청 뒤 발생한 다른 예외, ③ 엔진이 정상 반환했지만 반환 시점에 `cancel_requested=true`인 경우 모두 상태를 `cancelled`로 바꾸고 `error`는 null로 둔다(실패로 기록하지 않음). 결과 본문은 저장하지 않으므로 E6은 409 `JOB_NOT_SUCCEEDED`. 이미 기록된 history(E7)는 그대로 조회된다. 취소 전까지 등록된 artifact와 작업 폴더는 삭제하지 않고 보존 규칙(`artifacts.retention_days`)만 따른다(결과 목록에 실리지 않으므로 외부 노출 경로 없음). 실행 중 해석의 d3plot 등은 keep 매핑표(plugins.md §4.2)의 비최적 평가 규칙으로 정리한다.

## 5. 잡 상태 머신

```
            ┌───────────── cancel ──────────────┐
            │                                    ▼
 [생성] → queued ──(워커 획득)──→ running ──→ succeeded
                                   │   │
                                   │   └──(cancel 요청 → 해석 종료)──→ cancelled
                                   └──(복구 불가 오류)──→ failed
```

| 상태 | 종결 | 진입 조건 |
| --- | --- | --- |
| `queued` | 아니오 | 검증 통과 후 JobStore 등록 |
| `running` | 아니오 | 워커가 잡을 원자적으로 획득(SQLite 트랜잭션). 워커 1개·잡 1건 동시 실행 |
| `succeeded` | 예 | 결과 확정·결과 artifact 기록 완료 |
| `failed` | 예 | §7.3 실행 오류. 해석 개별 실패는 페널티로 처리하고 잡을 실패시키지 않는다 |
| `cancelled` | 예 | 취소 완료 |

- `phase`(running 하위 표시, 상태 아님): `preprocess` → `elastic`((1.8) direct 모드는 `elastic_direct` — FE 평가 없이 곡선에서 E 산정, [testspec.md §8.9](testspec.md)) → (1.4) `friction_check`(μ 식별 시험이 있을 때) → `plastic`(탄성 전용 잡은 생략) → `joint`(1.2, 공동 재정밀화, testspec.md §8.2) → `diagnostics` → `finalize`(결과 테이블 확정·왕복 검사) → `explicit_check`(옵션, 왕복 검사 이후) → 결과 저장. 상태 enum은 plan 그대로 5개로 고정하고 세부는 `phase`로만 늘린다.
- 워커 재시작 시 `running`으로 남은 잡은 `failed`(`WORKER_LOST`)로 바꾼다. 재개(restore)는 1차 범위 밖이며 최적화기 `state()/restore()` 계약으로 확장 지점만 둔다.

## 6. artifact 규칙

| 규칙 | 내용 |
| --- | --- |
| 저장 | 소유자별 작업 폴더에만: 잡 `paths.work_dir/{job_id}/artifacts/`, 레시피 검증 `paths.work_dir/_recipes/{verification_id}/artifacts/`. JobStore에는 `artifact_id → (owner_kind: "job"\|"recipe_verification", owner_id: job_id\|verification_id, 상대 경로, sha256, bytes, media_type, kind)` |
| 노출 | `GET /v1/artifacts/{artifact_id}`만. 응답 헤더 `Content-Type`, `Content-Disposition: attachment; filename="..."`, `ETag: "sha256:<hex>"`, `Content-Length` |
| 불변 | 한 번 발급된 artifact 내용은 바뀌지 않는다. 재생성은 새 ID |
| 보존 | `artifacts.retention_days`(기본 null=무기한). 만료 후 410 `ARTIFACT_EXPIRED` |
| 안전 | 다운로드 시 해석된 실제 경로가 해당 소유자의 artifact 루트(위 두 경로 중 하나) 안인지 검사. 밖이면 404 |
| 종류 | `kind` enum은 [result.md §6](result.md) |

## 7. 오류

### 7.1 오류 본문

```json
{
  "schema_version": "1.0",
  "error": {
    "code": "VALIDATION_FAILED",
    "message": "요청 검증 실패 3건",
    "details": [
      {"code": "CHANNEL_MISSING", "field": "tests[0].test_run_ids[1]", "message": "force 채널 없음",
       "test_key": "t1", "run_id": "6f1c..."}
    ]
  }
}
```

`details[]` 원소: `code`(필수), `message`(필수, 한국어), `field`(JSON 경로, 선택), `test_key`/`run_id`/`slot`/`param`(해당 시). (1.7) `context`(선택): 코드별 부가 정보 객체 — 키와 뜻은 §7.4의 그 코드 행이 정한다(값은 JSON 수·문자열·불리언·그 배열). 정의된 키는 빠짐없이 넣고, 클라이언트는 모르는 키를 무시한다. `run_id`·`test_key`는 `context`에 다시 넣지 않는다(최상위 필드). 1.6 코드는 `context`가 없다. 시험 B-36·B-40은 정의된 키 집합과 값을 대조한다.

### 7.2 HTTP 상태와 최상위 코드

| HTTP | `error.code` | 상황 |
| --- | --- | --- |
| 400 | `VALIDATION_FAILED` | 요청 검증 실패. 사유는 `details[].code`(§7.4) |
| 401 | `AUTH_REQUIRED` / `AUTH_INVALID` | |
| 403 | `FORBIDDEN` | 서비스 토큰으로 `/v1/admin/*` |
| 404 | `NOT_FOUND` | 잡·artifact·레시피·파일 없음 |
| 409 | `JOB_NOT_SUCCEEDED`, `JOB_ALREADY_FINISHED`, `IDEMPOTENCY_KEY_REUSED`, `RECIPE_VERSION_CONFLICT`, `RECIPE_NOT_RETIRABLE` | 상태 충돌 |
| 410 | `ARTIFACT_EXPIRED` | |
| 413 | `FILE_TOO_LARGE` | |
| 502 | `UPSTREAM_UNAVAILABLE` | MatNexus 조회 실패(네트워크·5xx·인증). (1.7) `/source`(§4.5.2 4단계)는 `source_fetch = require`일 때만 전송 실패(연결·시간 초과 `matnexus.source_timeout_s`·끊김·5xx)가 502다 — `auto`는 `/curve`로 대체하고 경고 `SOURCE_FETCH_FALLBACK`(`reason: UPSTREAM_UNAVAILABLE`, 사용자 결정 E1). `/source` 401/403은 모드와 무관하게 502. (1.8) MatNexus 채택 탄성률 조회(§4.5.3)는 `elastic.source = matnexus_adopted`일 때만 전송 실패·401/403이 502이고(처리 결과가 없거나 채택 불가는 400 `ELASTIC_SOURCE_UNAVAILABLE` `not_adopted`), 기록용 조회(`computed`)는 실패해도 잡을 막지 않는다(run `status: failed`) |
| 500 | `INTERNAL_ERROR` | |

### 7.3 잡 실행 오류(`JobStatus.error.code`)

| 코드 | 의미 |
| --- | --- |
| `MESH_FAILED` | 시편·지그 메시 생성 실패(사전 검증 통과 후) |
| `SOLVER_UNAVAILABLE` | 실행 파일·배치 스크립트 호출 불가 |
| `LICENSE_TIMEOUT` | 라이선스 대기 `solver.license_retry.max_wait_s` 초과 |
| `ALL_INITIAL_RUNS_FAILED` | 초기 설계점 해석이 전부 실패(설정 `engine.abort_if_initial_all_failed`) |
| `BUDGET_EXHAUSTED_NO_VALID` | 예산 소진까지 유효 평가 0건 |
| `WALL_TIME_EXCEEDED_NO_VALID` | 시간 초과까지 유효 평가 0건 (유효 평가가 있으면 그 최적점으로 `succeeded` + 경고) |
| `CONSECUTIVE_RUNS_FAILED` | (1.7) 곡선 없는 평가가 연속 `engine.abort_consecutive_failures`(5)회([testspec.md §8.8](testspec.md)). 라이선스·배치 환경 장애로 예산 전체를 시간 초과로 태우는 것을 막는다. history는 보존. `error.message`의 케이스별 종료 상태·문구는 history `run_detail`과 같은 가림 규칙(절대 경로를 `<path>`로 가리고 문구 240자, §4.11)을 거친다 |
| `ELASTIC_DIRECT_FAILED` | (1.8) 탄성 직접 산정이 잡 단위로 실패했고(결합 대상 시험 없음·E 범위 밖, [testspec.md §8.9.8](testspec.md)) 설정 `engine.elastic_direct.on_failure = error`. 기본 `femu`면 실패하지 않고 1.7 단계로 돈다(경고 `ELASTIC_DIRECT_FALLBACK`) |
| `WORKER_LOST` | 워커 비정상 종료 |
| `INTERNAL_ERROR` | 기타 |

### 7.4 400 검증 사유 코드(`details[].code`)

| 분류 | 코드 | 조건 |
| --- | --- | --- |
| 스키마 | `SCHEMA_INVALID` | 필수 누락·타입·미정의 필드·약식과 `tests` 동시 사용 |
| | `SCHEMA_VERSION_UNSUPPORTED` | MAJOR≠1, 또는 MINOR가 서버보다 큼 |
| 레지스트리 | `TEST_TYPE_UNKNOWN` | TestSpec 미등록 |
| | `OPTIMIZER_UNKNOWN`, `SOLVER_UNKNOWN`, `MATERIAL_MODEL_UNKNOWN` | 레지스트리 미등록·비활성 |
| 시험 종류 | `TEST_TYPE_UNMAPPED` | MatNexus `test_type_key`가 어떤 TestSpec에도 매핑 안 됨 |
| | `RUN_TEST_TYPE_MISMATCH` | run의 `test_type_key`가 요청 `test_type`의 매핑과 다름 |
| | `TEST_VARIANT_UNSUPPORTED` | 굽힘에 `load_span` 값 있음(4점, 1차 미지원) |
| 레시피 | `RECIPE_NOT_FOUND`, `RECIPE_NOT_ACTIVE`, `RECIPE_RETIRED` | |
| | `RECIPE_TEST_TYPE_MISMATCH` | 매니페스트 `test_type` ≠ 요청 |
| | `RECIPE_PARAM_UNKNOWN`, `RECIPE_PARAM_OUT_OF_RANGE` | `recipe_params` 또는 MatNexus 치수가 매니페스트 범위 밖 |
| 슬롯 | `SLOT_UNKNOWN` | 요청 슬롯이 레시피 매니페스트에 없음 |
| | `SLOT_UNASSIGNED` | 형상 영역이 어느 슬롯에도 매핑 안 됨 |
| | `SLOT_NO_IDENTIFY`, `MODE_A_MULTI_SLOT`, `MODE_B_PLASTIC_UNSUPPORTED`(1.4부터 발생 안 함), (1.4) `MODE_B_PLASTIC_SLOTS_EXCEEDED` | §4.3 |
| | `FIXED_SLOT_REFERENCE_MISSING`, `POISSON_RATIO_REQUIRED` | |
| 시험 데이터 | `RUN_NOT_FOUND` | MatNexus 404 |
| | `RUN_UNREADABLE` | MatNexus run 상태가 파싱 실패 |
| | `CHANNEL_MISSING` | 필수 채널 없음(굽힘: force + displacement/deflection 중 하나, (1.4) 압축: force + displacement/strain 중 하나) |
| | `DISPLACEMENT_CHANNEL_UNAVAILABLE` | 지정 채널 없음 |
| | `CHANNEL_UNIT_INVALID`, `INLINE_RUN_INVALID` | |
| | `SPECIMEN_DIMENSION_MISSING` | TestSpec 필수 치수(굽힘: width, thickness, span; (1.4) 압축: height + cylinder diameter / box width, thickness / frustum top·bottom_diameter) 없음 |
| | `SCALAR_INPUT_INVALID` | (1.4) `run_scalars`의 run_id가 시험 run이 아님, 모르는 키, 값 비유한·≤0·배럴링 지름 ≤ 초기 지름, `run_scalars`와 `InlineRun.scalars` 중복 |
| | `SCALAR_RESPONSE_UNSUPPORTED` | (1.4) 스칼라 측정값을 지원하지 않는 형상·시험(배럴링: cylinder 외) |
| | `EXTENSOMETER_INVALID` | (1.4) 게이지 길이 ≤0 또는 ≥ 초기 높이, `extensometer`와 `displacement_channel=displacement` 동시 지정, 압축 외 시험에 `extensometer` |
| 곡선 | `CURVE_TOO_FEW_POINTS` | 정규화 후 점 수 < `alignment.min_raw_points` |
| | `CURVE_TOO_MANY_POINTS` | (1.7) inline run 채널 점 수 > `api.inline_max_points`(200000). `details[].context = {run_key, points, limit}` |
| MatNexus 원본(1.7, §4.5.2) | `SOURCE_NOT_AVAILABLE` | 원본 없음·불일치: `source_filename` 없음(`cause: no_source`), `/source` 404(`http_404`), 받은 바이트의 sha256 ≠ `source_sha256`(`sha256_mismatch`). context `{cause}` |
| | `SOURCE_FORMAT_UNSUPPORTED` | 지원 범위 밖 형식(§4.5.2 지원 범위): 텍스트로 읽을 수 없음(`cause: encoding`), 표 시작 없음 — 이진·스프레드시트·소수점 쉼표 포함(`no_table`), 이름·단위 줄 없음·칸 수 불일치(`no_header`), 알아본 단위 < 2(`units`). context `{cause, source_filename, parser_version}`(`source_filename`은 basename) |
| | `SOURCE_FORMAT_MISMATCH` | 형식 불일치: 표는 읽었지만 `/curve` 대조 실패([testspec.md §5.5](testspec.md)) — 표 행 수 ≠ `row_count`(`cause: row_count`), 필수 채널(§4.5.2 6)에 대응 열 없음(`no_match`), 값이 다른 대응 열 2개 이상(`ambiguous`). context `{cause, channel, candidates, rows, row_count}`: `channel` = 실패한 필수 채널 키(`row_count` 실패면 null), `candidates` = 그 채널에 대응된 열의 번호 목록(표의 0부터 센 열 번호, 허용치 안에서 값이 같은 열 묶음은 첫 열 하나로 — `no_match`·`row_count` 실패면 빈 목록 `[]`), `rows` = 표 행 수, `row_count` = `/curve` 응답 값 |
| | `SOURCE_TOO_LARGE` | 크기 초과: `source_bytes` 또는 받는 중 누적 바이트 > `matnexus.source_max_bytes`(`cause: bytes`), 표 행 수 > `matnexus.source_max_points`(`rows`). context `{cause, bytes\|points, limit}` |
| | | 위 네 코드는 `source_fetch = require`일 때만 400. `auto`면 경고 `SOURCE_FETCH_FALLBACK`(context = `{reason: 코드}` + 같은 context 키)으로 바뀌고 잡은 `/curve` 곡선으로 생성된다. `/source` 전송 실패는 400이 아니다(§7.2: `require` 502, `auto` 대체 + `reason: UPSTREAM_UNAVAILABLE`) |
| | `CURVE_NOT_MONOTONIC` | 단조 하중 구간 길이가 전체 x 범위의 `alignment.min_loading_fraction`(0.3) 미만 |
| | `CURVE_NO_CONTACT` | 접촉 시작 판정 실패 |
| | `CURVE_NO_ELASTIC_REGION` | 토우 맞춤 점 < `alignment.toe_fit_min_points`(5) 또는 탄성 구간 원본 점 < `alignment.elastic_min_raw_points`(5) |
| 형상 | `GEOMETRY_KIND_NOT_ALLOWED` | TestSpec 허용 형상 또는 매니페스트 `specimen.geometry_kinds` 밖 |
| | `GEOMETRY_DIMENSION_MISSING`, `GEOMETRY_DIMENSION_INVALID` | ≤0, 레이어 합 불일치 등. (1.4) 압축 종횡비 하한·원뿔대 규칙·굽힘 키 혼입([testspec.md §13.2](testspec.md)) |
| | `GEOMETRY_KIND_AMBIGUOUS` | (1.4) `kind: auto`인데 단면 모양·치수로 cylinder/box를 정할 수 없음 |
| | `GEOMETRY_SYMMETRY_INCOMPATIBLE` | (1.4) 레시피 대칭(eighth)에 대칭이 아닌 적층(layered_box) |
| | `FILE_NOT_FOUND`, `STP_UNREADABLE`, `STP_BODY_SLOT_MISMATCH`, `STP_CHECK_FAILED` | 임포트 실패·바디 수 불일치·형상 검사(얇은 부위 등) 실패 |
| 파라미터 | `PARAM_UNKNOWN` | 모델 `param_space()`에 없는 이름 |
| | `PARAM_RANGE_INVALID` | lower ≥ upper, initial 범위 밖, 물리 한계 위반(E≤0 등) |
| 조합 | `MATERIAL_SOLVER_INCOMPATIBLE` | MaterialModel `capabilities().solvers`에 솔버 없음 |
| | `SOLVER_ANALYSIS_UNSUPPORTED` | 레시피 해석 모드를 솔버가 지원 안 함 |
| | `SOLVER_MODEL_UNSUPPORTED` | (1.4) 레시피 모델 차원(3d·axisym)을 솔버 `capabilities().model_dimensions`가 지원 안 함 |
| | `MATERIAL_FAMILY_UNSUPPORTED` | (1.4) 슬롯 재료군(plugins.md §4.3.1)을 솔버가 지원 안 함 |
| | `FRICTION_IDENTIFY_UNSUPPORTED` | μ를 내지 않는 시험(굽힘)에 `friction.mode=identify` |
| | `COMPLIANCE_IDENTIFY_UNSUPPORTED` | (1.4) `tests[].compliance.mode=identify`인데 압축이 아님·크로스헤드가 아님·identify 슬롯 E가 고정되지 않음 |
| | `FRICTION_SHARE_INVALID` | (1.4) `share_with` 대상 없음·압축 아님·자기 참조·사슬·대상이 fixed(1.8 기본에서는 `friction`을 생략한 대상도 fixed — §4.6), `share_with`와 `mode`·값 동시 사용, 최상위 `friction`에 `share_with` |
| | `FRICTION_VALUE_REQUIRED` | (1.8, 확정(12-03 메인) A-16) 1.8 기본(`testspec.compression.friction_default: fixed`)에서 압축 시험의 μ가 요청에 없고(`mode = fixed` 또는 생략) 재료 종류도 정할 수 없어 권장값을 고를 수 없음(§4.6 「압축 μ 해석」 4번 — `identify` 설정에서는 나지 않음). 나면 ⑤ 실패처럼 뒤 단계를 건너뛴다(§4.7). `details[].test_key`, context `{reason}` — `reason` ∈ `no_material_class`(슬롯 값·MatNexus 재료군 모두 없음) \| `class_conflict`(값이 있는 슬롯끼리 다름 — 모드 B 다층 포함·run마다 다른 종류) \| `unmapped_family`(재료군 라벨이 별칭에 없음, context `family`) \| `inline_runs`(슬롯 값이 없는 `inline_runs` 시험). 메시지: 「압축 시험 {test_key}의 마찰계수 μ를 정할 수 없습니다 — `tests[].friction.value`(예: 플라스틱 0.05, 금속 0.3, 고무 0.4) 또는 `materials.slots[].material_class`(`polymer` \| `metal` \| `elastomer`)를 입력하세요」 |
| (1.8) 탄성 직접 산정 | `ELASTIC_METHOD_UNSUPPORTED` | 요청이 `elastic.method = "direct"`를 명시했는데 적용 조건([testspec.md §8.9.1](testspec.md) (a)–(d))을 못 맞춤. context `{reason, test_key}` — `reason` ∈ `mode_b` \| `geometry` \| `channel` \| `test_type` \| `dynamic` \| `kinematics_undeclared`(`test_key`는 시험 사유일 때만, 아니면 null) |
| | `ELASTIC_WINDOW_INVALID` | `elastic.window = "user"`인데 `user_window` 없음, `window ≠ "user"`인데 `user_window` 있음, `user_window` 키가 0개·2개 이상, lo ≥ hi·음수·비유한. context `{reason}` — `missing_user_window` \| `unexpected_user_window` \| `axis` \| `range` |
| | `ELASTIC_SOURCE_UNAVAILABLE` | `elastic.source = "matnexus_adopted"`인데 출처 조건(§4.5.3 ①–⑧) 위반. ①–⑦은 run마다 1건(`details[].run_id`), ⑧은 잡 단위 1건(run_id 없음). context `{reason, result_id, method, points, strain_source}`(해당 없는 키는 null) |
| 예산 | `BUDGET_EXCEEDS_LIMIT` | |
| explicit 검사 | `EXPLICIT_CHECK_UNAVAILABLE`, `EXPLICIT_CHECK_SECTION_INVALID` | §4.6.1 |
| 식별성 | `IDENTIFIABILITY_UNDERDETERMINED` | 사전 점검 실패(`identifiability.precheck_mode=reject`일 때). [testspec.md §9](testspec.md) |

새 코드는 MINOR 버전에서 추가될 수 있다. 클라이언트는 모르는 코드를 일반 검증 실패로 처리해야 한다.

## 8. 레시피 API

### 8.1 A1 `POST /v1/admin/recipes`

multipart: `bundle`(zip; 최상위에 `manifest.yaml`이 있는 레시피 폴더 압축, ≤ `recipes.max_bundle_bytes` 기본 50 MiB, 해제 총크기 ≤ `recipes.max_unpacked_bytes`·파일 수 ≤ `recipes.max_files` — [recipe.md §2](recipe.md)), `strict`(bool, 기본 false: 경고도 거절).

처리: 정적 검사(동기, 실패 400 `VALIDATION_FAILED` + `RECIPE_*` 사유) → 저장(불변) → 검증 잡을 큐에 넣음 → 202.

```json
{"schema_version": "1.0", "recipe_ref": "flex3p-d790-utm01@3", "recipe_id": "flex3p-d790-utm01",
 "version": 3, "content_hash": "sha256:9a1f...", "status": "verifying", "verification_id": "ver_01JC..."}
```

- 같은 `recipe_id@version` + 같은 `content_hash`가 `verifying`/`active`/`retired`로 있으면 200 기존 레코드(멱등).
- 같은 `recipe_id@version` + 다른 해시가 `verifying`/`active`/`retired`로 있으면 409 `RECIPE_VERSION_CONFLICT`. `rejected` 기록만 있으면 새 업로드를 받는다(시도 이력 보존).
- 정적 검사 사유 코드: [recipe.md §7.1](recipe.md).

### 8.2 레시피 상태

```
verifying ──(검증 PASS)──→ active ──(retire)──→ retired
    └──(검증 FAIL)──→ rejected
```

검증 잡은 일반 잡과 같은 워커·큐에서 순차 실행한다(잡 1건 동시 실행 규칙 유지). 상세 판정은 [recipe.md §7](recipe.md).

### 8.3 A2, A3, A4, E10, E11

| 엔드포인트 | 쿼리/본문 | 응답 핵심 필드 |
| --- | --- | --- |
| A2 | `status`, `test_type`, `recipe_id`, `limit`, `offset` | `{recipe_ref, recipe_id, version, kind, test_type, status, content_hash, created_at, created_by, retired_at, retire_reason, warnings_count}` |
| A3 | — | A2 필드 + `manifest`(파싱된 YAML 전체, JSON), `files[]`(`{path, bytes, sha256}`), `verification`(`VerificationReport`, [recipe.md §7.3](recipe.md)), `attempts[]`(rejected 이력) |
| A4 | 본문 `{reason: string(필수, ≤500)}` | 갱신된 A2 형. `verifying`이면 409 `RECIPE_NOT_RETIRABLE`, 이미 retired면 200 그대로 |
| E10 | `test_type`, `limit`, `offset` | `active`만: `{recipe_ref, recipe_id, version, kind, test_type, title, standards, compliance_available}` |
| E11 | — | `RecipePublic`: `{recipe_ref, kind, test_type, title, standards, unit_system, parameters[] (name, dimension, unit_si, default, range, matnexus_key), material_slots[] (slot, region), specimen.geometry_kinds, responses[] (response_key, test_channel, axis), compliance: {available, value_m_per_n}, status}` — 덱 본문·파일은 노출 안 함 |

폐기된 레시피는 새 잡에 쓸 수 없고(400 `RECIPE_RETIRED`), 그것을 참조한 기존 잡·결과는 그대로 조회된다. 파일은 삭제하지 않는다.

## 9. 하위 호환·버전 정책

| 변경 | 허용 위치 | 예 |
| --- | --- | --- |
| 응답 필드 추가 | MINOR | `metadata`에 새 키 |
| 선택 요청 필드 추가(기본값이 기존 동작과 같음) | MINOR | 2차 `friction.mode=identify` 활성 |
| 「확장 가능 enum」 값 추가 | MINOR | `test_type: compression`, `geometry.kind: cylinder`, `artifact.kind`, 오류 코드 |
| 고정 enum 값 추가(`status` 등) | MAJOR | — |
| 필드 삭제·이름 변경·단위 변경·의미 변경 | MAJOR(`/v2`) | — |

- 확장 가능 enum으로 지정된 것: `test_type`, `geometry.kind`, `material_model`, `optimizer`, `solver`, `phase`, `progress.stage`, `history.stage`, `artifact.kind`, `run_status` 값, 모든 오류·경고 코드, (1.8) 요청 `SlotInput.material_class`.
- (1.4, decisions 2026-11-30) **새 test_type 규칙**: 응답(결과·상태) enum에 값을 더하더라도 그 값이 **새로 추가한 test_type의 잡에서만** 나오면 MINOR다(기존 test_type 잡의 응답에는 나타나지 않으므로 기존 클라이언트가 받는 값 집합이 변하지 않음). 기존 test_type 잡에서도 나올 수 있는 값 추가는 종전대로 MAJOR. 이 규칙의 대상 enum(1.4 지정): 요청·결과 `displacement_channel`(`strain`), result.md §4.6 `compliance[].reason`(`compressometer`, `extensometer`, `identified`), §4.12 `explicit_check.per_case[].skip_reason`(`axisymmetric_model`), §4.2 `Assumption.code`(`FRICTION_COULOMB`, `FRICTION_IDENTIFIED`, `AXISYMMETRIC_MODEL`, `SYMMETRY_EIGHTH`, `BARREL_AFTER_UNLOAD`), §2 `valid_range.source`(`field_percentile`). 새 enum을 이 목록에 넣는 것은 MINOR 개정으로 한다.
- 서버는 `schema_version` MINOR ≤ 자신의 MINOR인 요청을 받는다. 결과는 생성 당시 `schema_version`으로 저장·반환한다(이전 결과를 재작성하지 않음).
- 2차·n차 추가는 이 표의 MINOR 범위로만 한다(결정 2026-10-24).
- (1.7) 기본값이 1.6과 다른 선택 필드(예: `source_fetch` 기본 `auto`), 새 거절(예: `CURVE_TOO_MANY_POINTS`), 같은 요청의 잡 결과 변경(수치·성공/실패)은 사용자 결정과 변경 이력의 「호환 주의」를 함께 두는 조건으로 MINOR에서 한다.
- (1.8) 같은 규칙으로: 설정 기본 `engine.elastic_method = direct`(사용자 결정 D2)가 모드 A 잡의 결과 수치·평가 수를 바꾸고, direct 모드 결과에는 `termination.per_stage.elastic`·`residuals.J_stage.elastic` 키가 없고 `per_stage.elastic_direct`가 있다(result.md §4.3·§4.8 — 키는 단계가 돈 경우에만 있는 1.4 `friction_check` 규칙과 같음). 결과 `termination.final_stage`·`reason` 등 고정 enum에는 값을 더하지 않는다(탄성 전용 direct 잡의 `final_stage`는 `elastic`). direct 모드에서는 요청 `params.E.initial`이 쓰이지 않고, 모듈러스 종류가 둘 이상인 잡은 history `theta`·`uncertainty.statistics`의 E 키가 `"{slot}.E.{k}"`이며 `termination.e_by_stage[]`가 슬롯당 종류 수만큼 늘어난다(변경 이력 1.7 → 1.8 호환 주의 ⑤–⑦). (μ 입력 기본, 2026-12-03) 압축 시험의 `friction` 생략 의미가 「식별」에서 「입력 고정(값 없으면 재료 종류별 권장값, 그것도 없으면 400)」으로 바뀐다 — 같은 요청의 결과 수치·평가 수·결과 `friction.source`가 달라지고, μ도 재료 종류도 없는 1.7 요청은 400 `FRICTION_VALUE_REQUIRED`(호환 주의 ⑧). 결과 `metadata.tests[].friction.source`(result.md §4.1)에는 기존 시험 종류(압축) 잡에서도 새 값 `recommended_polymer`·`recommended_metal`·`recommended_elastomer`가 나온다 — 고정 enum 값 추가지만 위 1.7 규칙(사용자 결정 + 호환 주의 ⑧)으로 MINOR에서 하며, 이 필드를 값 목록으로 검사하던 클라이언트는 모르는 값을 받아들여야 한다(새 키 `material_class`·`class_source`·`family`는 응답 필드 추가). (결합 μ 식별 정확도, 2026-12-03) μ 식별 압축을 다른 모듈러스 종류 시험과 결합한 direct 잡(솔버 운동학 `end_friction = true` 등 발생 조건 전체는 result.md §4.10)의 결과 `warnings`에 새 코드 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE`가 실린다(확장 가능 enum — 수치·성공 여부 불변, `femu`는 1.7과 같은 탄성 경고 집합).

## 10. 가정·미결

| ID | 내용 | 종류 |
| --- | --- | --- |
| A-1 | E10–E12(레시피 공개 조회, 레지스트리 조회), E1(health)을 plan 표에 추가. MatNexus가 레시피·플러그인 목록을 화면 없이 고를 수 있게 하기 위함 | 가정 |
| A-2 | 다중 시험 동시 피팅을 위해 시험 단위 필드를 `tests[]`로 묶고, plan의 최상위 필드(`test_type`, `geometry`, `test_run_ids`)는 단일 시험 약식으로 유지 | 가정 |
| A-3 | 레시피 참조는 시험마다 `tests[].recipe`(필수). plan의 요청 핵심 필드 목록에 없지만 「일반 잡은 recipe_id@version과 치수만 넘긴다」 결정에 따름 | 가정 |
| A-4 | 인증은 정적 Bearer 토큰 2등급(서비스·관리자), 해시로 설정 파일에 보관. 토큰 발급·회전 API는 없음(설정 변경+재시작) | 가정 |
| A-5 | MatNexus 곡선은 `/curve?x=&y=&max_points=`(≤5000)로 가져온다. `/source` 원본 파싱은 1차 범위 밖(장비 파서가 MatNexus에 있음). (1.7) `/source` 직접 조회를 지원 범위(§4.5.2)로 더한다 — 장비별 파서를 옮기지 않고 「이름 줄 + 단위 줄 + 수치 표」 구조만 읽고 열 대응은 `/curve` 값 대조로 확인 | 가정(1.7 갱신) |
| A-6 | 레시피 등록 검증은 비동기(202). LS-DYNA dry-run이 수 분 이상 걸리기 때문 | 가정 |
| A-7 | `rejected` 레시피 버전 번호는 재사용 허용 | 가정 |
| U-1 | 결과 반입 경로(ADR 0026 구현 vs parameter-set 직접 입력)는 MatNexus 협의 대기. 이 계약은 결과를 조회 API로만 제공 | 미결 |
| U-2 | 잡 삭제·artifact 정리 API 필요 여부 | 미결 |
| A-8 | (1.4) 새 test_type에서만 나오는 응답 enum 값 추가는 MINOR(§9 규칙·대상 목록) — decisions 2026-11-30 | 확정 |
| A-9 | (1.4) 시험별 `friction`이 최상위 `friction`보다 우선. 최상위 `identify`는 μ를 내지 않는 시험에서 1.3처럼 400 | 가정 |
| A-10 | (1.4) 치수 출처는 시험 종류별 기본(굽힘 `specimen`, 압축 `run_effective`, 압축의 재료 스펙 두께 제외), run별 `dimension_sources` 기록 — decisions 2026-11-30 | 확정 |
| A-11 | (1.7) 시험 곡선 원천은 원본(사용자 결정 2026-12-01). 원본 입력 경로는 `inline_runs`(§4.5)와 MatNexus `/source` 직접 조회(§4.5.2, 사용자 결정 2026-12-02). G4 통과 기준은 matobserver API 직접 제출 + 결과 수동 반입(MatNexus 무수정) | 확정 |
| A-12 | (1.7) 연속 실패 차단은 잡 `failed`로 끝낸다(사용자 결정 2026-12-02). 「중지 후 마무리」 엔드포인트와 차단 시 유효 최적점 마무리는 이후 버전(testspec.md T-20) | 확정(실패 종료) / 미결(마무리) |
| A-13 | (1.7) `source_fetch` 기본값 `auto`(설정 `matnexus.source_fetch`): 1.6 요청 중 MatNexus 행 수 > 5000인 run은 원본으로 받아 결과가 달라진다. 1.6 입력을 유지하려면 `off`. `auto`는 원본 내용 실패와 `/source` 전송 실패(E1) 모두 `/curve`로 대체하고 경고를 남겨 잡을 막지 않는다 — `require`만 400/502 | 확정(2026-12-02 사용자 결정: 기본 `auto`, E1 전송 실패 대체) |
| A-14 | (1.8) 탄성 직접 산정이 모드 A 기본(`engine.elastic_method = direct`), `femu` = 1.7 비트 동일, 모드 B·frustum·stp·신율계·고속은 `femu`(사용자 결정 2026-12-02 D1·D2). 요청은 선택 필드 `elastic`만 추가 | 확정 |
| A-15 | (1.8) MatNexus 채택 탄성률은 모듈러스 종류·출처별 기록(비교·경고 없음, 사용자 결정 F2), 출처 선택은 같은 종류·조건부(§4.5.3, D5 — `chord`·`secant` 제외, `femu`와 함께 불가). 재료 선언 ν는 MatNexus 기본 칸에 있어 처리 입력의 `declared_poisson_ratio`가 대부분 없다 — ν는 카드 값. MatNexus가 run마다 E를 자동으로 내지 않으므로 대조값이 없는 run이 흔하다고 본다. 처리 결과·입력 조회는 공개 API만 쓰고 MatNexus는 수정하지 않는다 | 확정 |
| A-16 | (1.8, 메인 가정 2026-12-03 → 확정(12-03 메인)) 압축 μ가 요청에 없고 재료 종류도 정할 수 없으면(슬롯 `material_class` 없음 + MatNexus 재료군이 없거나 별칭 밖·inline run) 권장값을 고르지 않고 400 `FRICTION_VALUE_REQUIRED`로 거절한다(임의의 기본 μ나 식별로 대신하지 않는다). 재료군 라벨 → 종류 별칭은 matobserver 쪽 표(§4.5.1, 설정으로 덮어쓰기) | 확정(12-03 메인) |

## 변경 이력

| 버전 | 날짜 | 변경(추가·기본값 조정만, 기존 필드 의미 불변) |
| --- | --- | --- |
| 1.0 → 1.1 | 2026-11-08 | `optimizer` 기본을 `engine.stages.plastic.optimizer`(=lsq)로, `elastic_optimizer` 기본 키를 `engine.stages.elastic.optimizer`로(§4.2) |
| 1.0 → 1.1 | 2026-11-08 | 취소 처리 규칙과 `CalibrationCancelled` 연계(§4.12) |
| 1.1 → 1.2 | 2026-11-09 | `progress.stage`·history `stage`·`phase`에 `joint` 추가(공동 재정밀화) |
| 1.2 → 1.3 | 2026-11-09 | 내용 변경 없음(버전 번호만 1.3; 배포·운영은 deploy.md) |
| 1.3 → 1.4 | 2026-11-30 | `schema_version` 1.4(1.0–1.3 수용), `test_type: compression` 활성, `displacement_channel: strain`, `TestInput.friction`·`run_scalars`·`extensometer`·`region_weights` |
| 1.3 → 1.4 | 2026-11-30 | `geometry.kind` `cylinder`·`frustum` 활성·`auto`, 예약 필드 `diameter`·`top_diameter`·`bottom_diameter`·`height` 활성, 압축 `dimensions.height` |
| 1.3 → 1.4 | 2026-11-30 | `FrictionInput.initial`·`share_with`, 압축 μ 기본 `identify`, 모드 B 탄소성 해제(`MODE_B_PLASTIC_SLOTS_EXCEEDED`), 축대칭 explicit 검사 skip |
| 1.3 → 1.4 | 2026-11-30 | `InlineRun.scalars`·`specimen_meta`, §4.5.1 MatNexus 조회 보강(시험 종류별 치수 출처), phase·stage `friction_check` |
| 1.3 → 1.4 | 2026-11-30 | 400 코드 `SCALAR_INPUT_INVALID`, `SCALAR_RESPONSE_UNSUPPORTED`, `EXTENSOMETER_INVALID`, `GEOMETRY_KIND_AMBIGUOUS`, `GEOMETRY_SYMMETRY_INCOMPATIBLE`, `SOLVER_MODEL_UNSUPPORTED`, `MATERIAL_FAMILY_UNSUPPORTED`, `FRICTION_SHARE_INVALID`, `MODE_B_PLASTIC_SLOTS_EXCEEDED`; §9 `displacement_channel` 확장 가능 enum, A-8·A-9 |
| 1.3 → 1.4 | 2026-11-30 | **하위 호환 주의(버그 수정)**: 1.3 굽힘 quarter·half 레시피 + `geometry.kind = stp` 잡은 대칭 배율이 잘못 곱해져 있었다. 1.4는 배율을 메시 symmetry에서 읽어(stp → 1) 같은 요청의 결과 수치(F·J·E·테이블)가 바뀐다. 저장된 1.3 결과는 재작성하지 않는다(§9). 새 등록은 `RECIPE_STP_SYMMETRY_INVALID`로 막는다 |
| 1.3 → 1.4 | 2026-11-30 | (검토 반영) 시험 종류별 치수 출처(A-10), §9 「새 test_type 응답 enum 값은 MINOR」 규칙·대상 목록(A-8 확정), `TestInput.compliance`·400 `COMPLIANCE_IDENTIFY_UNSUPPORTED`, `region_weights` 우선순위 |
| 1.4 → 1.5 | 2026-11-30 | 배포 개정(deploy.md §1.9–§1.13: 릴리스 패키지 zip·`update.bat`·`rollback.bat`·`dev_update.bat`). 이 문서는 버전 값만 바뀜 — §1 현재 `schema_version` 값 1.5("1.0"–"1.4" 요청도 수용) |
| 1.5 → 1.6 | 2026-11-30 | §1 현재 `schema_version` 값 1.6("1.0"–"1.5" 요청도 수용). 요청·응답 필드 변경 없음(결과 `window.x_toe_window_m`·경고 `ALIGN_TOE_WINDOW_CAPPED`는 result.md, 새 설정 키 `alignment.max_slope_slope_tol`·`max_slope_band` 기본 0.7은 testspec.md §5.2). **호환 주의(수치 변경)**: 정렬 1단계 순서(testspec.md §5, C가 있는 크로스헤드 곡선)·`max_slope` 창 규칙(§5.2, 압축)·정칙화 s_ref(§8.3, `mat024_table`) 개정으로 1.5와 같은 요청도 결과 수치(E·테이블·J)가 바뀐다. 설정 키가 늘고 기본값이 바뀌어 `config_hash`·`input_hash`도 달라지므로 「같은 input_hash → 같은 결과」 규칙은 유지된다. 저장된 1.5 결과는 그대로 반환(§9) |
| 1.6 → 1.7 | 2026-12-01 | §1 현재 `schema_version` 값 1.7("1.0"–"1.6" 요청도 수용). 선택 요청 필드 `InlineRun.curve_source`, 채널 점 수 상한 `api.inline_max_points`(200000)·400 `CURVE_TOO_MANY_POINTS`, 원본 곡선 제출 규칙(§4.5), `/curve` 경로의 `curve_source` 표기·`/source` 확인 필요(§4.5.1), history `stage_phase`·`run_detail`(§4.11), 실행 오류 `CONSECUTIVE_RUNS_FAILED`(§7.3), A-11·A-12. **호환 주의(수치 변경)**: `max_slope` 직선성 가드(testspec.md §5.2 — 탄성 구간이 짧은 곡선)·잡음 비 R 보정(§5.4 — R > 1.5인 축약 곡선: `off`·대체 경로의 `/curve` LTTB, `downsampled` inline의 σ̂·w·ν_t)·출력 간격 규칙(testspec.md §5.3)·`lsq` 1.1.0(plugins.md §4.1)·선택 목적 Φ(testspec.md §8)·joint 예산 하한(§8.2)·모드 B plastic 2구간(§8.7)으로 1.6과 같은 요청도 결과 수치가 바뀐다(폴리머형 압축·굽힘의 **시험측** 정렬 결과 k₀·x₀는 불변 — 해석측 곡선은 압축 출력 간격 때문에 달라진다). 설정 키가 늘어 `config_hash`·`input_hash`가 달라진다. 저장된 1.6 결과는 재작성하지 않는다(§9) |
| 1.6 → 1.7 | 2026-12-02 | (Verifier 검토·사용자 결정 반영) MatNexus `/source` 원본 직접 조회: 선택 요청 필드 `TestInput.source_fetch`(`auto`\|`require`\|`off`, 약식 포함), §4.5.2(공개 API 형태·인증·지원 형식·크기·조회 절차·대체 규칙), §4.5.1 `/curve` 축약 판정을 응답 `row_count` 기준으로, 400 `SOURCE_NOT_AVAILABLE`·`SOURCE_FORMAT_UNSUPPORTED`·`SOURCE_FORMAT_MISMATCH`·`SOURCE_TOO_LARGE`, 경고 `SOURCE_FETCH_FALLBACK`, §4.7 E3 경고, A-5 갱신·A-11 확정·A-12 확정(실패 종료)·A-13. **호환 주의 3건**: ① 채널당 20만 점을 넘는 inline run은 1.6에서 받았으나 1.7은 400 `CURVE_TOO_MANY_POINTS`. ② `source_fetch` 기본 `auto` — MatNexus 행 수가 `curve_max_points`를 넘는 run은 1.6(LTTB 5000점)과 달리 원본으로 받아 채널 값·`fetched_hash`·`input_hash`·결과 수치가 바뀐다(1.6 입력 유지: 설정 `matnexus.source_fetch: off` 또는 요청 `"off"`). 원본을 받는 run마다 E3 동기 응답이 최대 `matnexus.source_timeout_s`(120 s)만큼 늦어진다. ③ 설정 `engine.stages.joint.max_evaluations`를 적지 않은 설치는 null의 의미가 ceil(0.2·N)에서 max(ceil(0.2·N), 3·(d_j + 1))로 바뀐다(명시값은 1.6 그대로, testspec.md §8.2) |
| 1.6 → 1.7 | 2026-12-02 | (2차 Verifier 검토·사용자 결정 E1 반영) **호환 주의 ④**: 연속 실패 차단(§7.3 `CONSECUTIVE_RUNS_FAILED`, 기본 `engine.abort_consecutive_failures` 5)으로 곡선 없는 평가가 5회 이어진 뒤 회복해 1.6에서 `succeeded`로 끝나던 잡이 1.7에서 `failed`로 끝날 수 있다(1.6 동작: 설정 `engine.abort_consecutive_failures: 0`, deploy.md §3.5 8번). **호환 주의 ⑤**(E1): `source_fetch = auto`에서 `/curve`는 받았는데 `/source` 전송만 실패(연결 오류·시간 초과·5xx)하면 1.7 초안의 502 대신 `/curve`로 대체하고 경고 `SOURCE_FETCH_FALLBACK`(`reason: UPSTREAM_UNAVAILABLE`)을 낸다 — `require`만 502(§4.5.2·§7.2). §4.5.2 표 읽기 규칙을 MatNexus 파서 동작에 맞춤(표 시작 = 연속 두 수치 줄, 칸 수가 같은 줄은 끝까지 표, 수로 읽히지 않는 칸은 결측, 단위 한 겹 괄호·`sec`, 인코딩 UTF-8 → CP949 → CP1252), 받는 중 바이트 상한, 필수 채널 정의(§4.5.2 6), 대조 허용치 = 절대 + 상대 결합, `candidates`·`source_filename`(basename) 정의, §7.1 `details[].context`, A-13 확정 |
| 1.6 → 1.7 | 2026-12-02 | (3차 Verifier 검토 반영) 12-01 행 호환 주의(수치 변경) 목록에 §5.2 직선성 가드·§5.4 R 보정, 호환 주의 ②에 E3 응답 지연(run마다 최대 `source_timeout_s`), §9 1.7 MINOR 조건 한 줄, §7.3 가림 표기 `<path>`로 통일. §4.5.2: 단위 표를 MatNexus 환산 단위로 한정(`in`·`lbf`·`mN`·`m/m` 삭제)·대소문자 무시 범위, `nan`·`inf`·`1_000` 주, `source_sha256` null이면 대조 생략, `row_count` 실패 `candidates = []`, 전송 실패 context의 `http_status`는 `http_5xx`일 때만, 메시지에 base_url·응답 본문 금지 |
| 1.7 → 1.8 | 2026-12-02 | §1 현재 `schema_version` 값 1.8("1.0"–"1.7" 요청도 수용). 탄성 직접 산정(사용자 결정 D1–D5, testspec.md §8.9): 선택 요청 필드 `elastic`(§4.2·§4.6.2 `ElasticRequest`: `method`·`window`·`user_window`·`source`), MatNexus 채택 탄성률·선언 물성 조회(§4.5.3 — `GET /api/processing/results`·`/api/processing/inputs`, 대조값 기본, 출처 조건 ①–⑧), §4.7 검증 위치, `progress.stage`·history `stage`·`phase` 값 `elastic_direct`(확장 가능 enum), 실행 오류 `ELASTIC_DIRECT_FAILED`(§7.3, `on_failure = error`일 때만), 400 `ELASTIC_METHOD_UNSUPPORTED`·`ELASTIC_WINDOW_INVALID`·`ELASTIC_SOURCE_UNAVAILABLE`(§7.4), §9 주, A-14·A-15. **호환 주의 3건**: ① 설정 기본 `engine.elastic_method = direct` — 같은 모드 A 요청의 결과 수치(E·테이블·J)와 평가 수가 1.7과 다르다(1.7 결과: 설정 `engine.elastic_method: femu` 또는 요청 `elastic.method: "femu"`, deploy.md §3.6). ② direct 모드 결과에는 `termination.per_stage.elastic`·`residuals.J_stage.elastic`이 없고 `per_stage.elastic_direct`·`metadata.elastic`이 있다(result.md). ③ 모드 A MatNexus run마다 E3 동기 검증에서 MatNexus 호출이 최대 2회 늘어난다(대조값 조회 — 끄려면 `matnexus.elastic_reference_fetch: false`, 조회 실패는 잡을 막지 않음) |
| 1.7 → 1.8 | 2026-12-02 | (사용자 결정 F1–F3 반영) §4.5.3 MatNexus 채택 탄성률은 모듈러스 종류(굽힘 run → `flexural`, 압축 run → `compressive`)·출처별 기록만(3% 경고 삭제), 출처 조건은 종류마다·같은 종류 값만, §4.6.2 `source` 종류별, §4.10 E6 `slots[].cards[]`(종류별 카드)·`card_blocks` = 주 카드, A-15. **호환 주의 ④**: direct 모드에서 굽힘 + 압축처럼 모듈러스 종류가 둘 이상인 잡은 카드가 종류마다 나오고(`cards[]`, artifact `card_lsdyna`·`card_blocks_json`도 종류마다 — `modulus_kind`), 1.7 필드 `card_blocks`·`identified_params.E`는 요청 첫 시험 종류의 카드다 — 1.7에서 같은 요청의 단일 카드(공유 E)와 E 값이 다르다. 단일 종류 잡은 카드 1개(1.7과 같은 모양) |
| 1.7 → 1.8 | 2026-12-03 | (Verifier 검토 반영) §4.5.3 출처 조건 ④에서 `chord` 제외(MatNexus 현은 점 수 2로 기록 — ⑤에도 걸림, 잡음 민감), ⑧ `method_femu`(`femu` + `matnexus_adopted` = 400), `declared_status`(처리 입력 조회 상태를 처리 결과와 분리), `declared_poisson_ratio` 대부분 없음(A-15), §4.6.2 `source`, §9 주. **호환 주의 ⑤**: direct 모드에서 요청 `params.E.initial`은 무시된다(결과 `identified_params.E.initial` = 직접 산정 E — testspec.md §8.9.10). **⑥** 모듈러스 종류가 둘 이상인 direct 잡은 history `theta`·결과 `uncertainty.statistics`의 E 키가 `"{slot}.E.{k}"`(예: `body.E.flexural`)이다(1.7은 `"{slot}.E"` 하나 — 단일 종류 잡은 그대로). **⑦** `termination.e_by_stage[]`가 슬롯당 모듈러스 종류 수만큼 원소를 가진다(원소에 `kind`) |
| 1.7 → 1.8 | 2026-12-03 | (2차 Verifier 검토 반영) §4.5.3 출처 조건 판정 순서: ⑧을 조회 전에 판정(위반이면 외부 호출 없이 400 — `femu` + `matnexus_adopted`는 502보다 400이 먼저), ①–⑦은 번호 순 첫 위반이 사유, ④ `chord` 제외 근거를 ⑤(점 수 항상 2)로 정정 |
| 1.7 → 1.8 | 2026-12-03 | (재기준) 1.7 확정본(main `dc5ba33` — 12-03 개정: `lsq` degraded 종료 시점 판정, n_e = max(`output_elastic_min_steps`, 4·`toe_fit_min_points`)·기본 20, joint 예약 참고 수치 정정, O-48 판정 결과)과 병합. 1.8 규칙·기본값 불변. §4.5.1 `/curve` 축약 판정: 응답에 `row_count`가 없으면 채널 쌍 응답 점 수의 최대 ≥ `matnexus.curve_max_points`이면 `downsampled`, 여러 쌍이면 정수 `row_count`가 있는 첫 쌍의 값(1.7 독립 Verifier 비차단 권고 ② — 1.7 구현 `matnexus/client.py` 규칙을 계약에 명시) |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 「μ 입력 기본」) 압축 μ 기본 = 입력 고정(§4.2 `friction`, §4.6 `FrictionInput.mode` 압축 기본 `fixed`·`value` 생략 시 권장값, 「압축 μ 해석」 표), 선택 요청 필드 `SlotInput.material_class`(`polymer`\|`metal`\|`elastomer`), §4.5.1 MatNexus 재료군(`/api/materials/{id}` `family`) → 종류 유도·별칭, 400 `FRICTION_VALUE_REQUIRED`(A-16 가정), 경고 `FRICTION_RECOMMENDED_USED`(E3 응답·결과). **호환 주의 ⑧**: 1.4–1.7 압축 `friction` 생략 = 식별이었다 — 1.8은 입력 고정(권장값·400)이라 같은 요청의 결과(수치·평가 수·`friction.source`)가 바뀌거나 400이 된다. 1.8 기본에서는 또 (가) `{mode: "fixed"}`만 주고 `value`가 없는 압축 요청이 1.7의 레시피 `fric` 대신 권장값(경고) 또는 400 `FRICTION_VALUE_REQUIRED`가 되고, (나) `friction`을 생략한 시험을 `share_with` 대상으로 둔 요청은 대상이 μ 고정이 되어 400 `FRICTION_SHARE_INVALID`(1.7은 대상 = 식별이라 통과), (다) μ도 슬롯 `material_class`도 없는 압축 시험이 있으면 그 run들의 서로 다른 재료(`material_id`)마다 재료 조회(`GET /api/materials/{id}`) 1회가 더해지고(§4.5.1·§4.6) 그 조회가 실패하면 502 `UPSTREAM_UNAVAILABLE`이다(1.7은 이 호출이 없어 같은 요청으로 잡이 생성됐다). 1.7 동작(생략 = 식별, 값 없는 `fixed` = 레시피 `fric`, 재료 조회 없음)은 설정 `testspec.compression.friction_default: identify`(deploy.md §3.6 재현 키 10번, §4.6 「1.7 재현 설정」). μ 식별은 요청 `friction.mode = identify`로 그대로 쓸 수 있다(선택 기능) |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 「결합 μ 식별 정확도 경고」) §4.6 `FrictionInput.mode`에 결합 μ 식별의 결과 경고 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE` 안내(E3 응답에는 없음), §9 (1.8) 문단(새 경고 코드 — 확장 가능 enum, 수치·성공 여부 불변; 자기 검증 K2: 결과 `friction.source` 새 값 `recommended_<c>`의 호환 문장, 확장 가능 enum 목록에 `SlotInput.material_class`), 머리말. **A-16 확정**(메인 가정 12-03): §4.6 「압축 μ 해석」 4번·§7.4 `FRICTION_VALUE_REQUIRED`·A-16 표기 「가정」 → 「확정(12-03 메인)」 |
| 1.7 → 1.8 | 2026-12-03 | (독립 Verifier `f0ffe53` 검토 반영, 메인 방향) §4.6 「압축 μ 해석」: 표는 1.8 기본(`friction_default: fixed`) 전용, **「1.7 재현 설정」**(`friction_default: identify`) — 값 없는 `{mode: "fixed"}`는 1.7처럼 레시피 파라미터 `fric`(`fixed_request`), 권장값·경고·400·MatNexus 재료군 조회 없음(1.7 소스 `validation/pipeline.py`·`engine/context.py` `_resolve_params` 규칙 확인), 재료 종류 c는 값이 있는 슬롯끼리만 비교(값 없는 슬롯 무시, 모드 B 다층에서 층마다 다른 종류면 `class_conflict`), `inline_runs` 사유는 시험 단위(한 시험 안에 inline·MatNexus 혼합 없음 — §4.2 †), `friction`을 생략한 `share_with` 대상 = 1.8 기본에서 400 `FRICTION_SHARE_INVALID`. `FrictionInput.mode`·`value`, §4.2 `friction` 행, §4.5.1 재료군 조회 조건(1.8 기본에서만)·`matnexus.material_class_aliases` 라벨 단위 병합(설정 우선, 설정 안 라벨 정규화 중복 = 설정 로드 오류). `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE` 안내에 발생 조건 전체(순위 2·`end_friction = true`·μ가 식별 변수로 남은 시험·체크 고정 제외, result.md §4.10)(§4.6 `mode` 행·§9). §4.7: `FRICTION_VALUE_REQUIRED`가 나면 ⑤ 실패처럼 뒤 단계를 건너뛴다. §7.4 `FRICTION_SHARE_INVALID`·`FRICTION_VALUE_REQUIRED` 문구. **호환 주의 ⑧ 보강**: 값 없는 `fixed`의 권장값·400, `share_with` 대상 생략 → 400 `FRICTION_SHARE_INVALID`, 재료 조회 실패 → 502 |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 12-03 — μ 식별 압축 E 순위 1은 사용자 입력 μ 압축만) §4.6 `FrictionInput.mode`의 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE` 조건을 「같은 요청에 사용자 입력 μ 압축(`friction.value`) 없음 — 권장값 압축만 있어도 해당」, 순위 1 표기 |
| 1.7 → 1.8 | 2026-12-03 | (`52df5fd` 독립 재검증 반영) §4.6: MatNexus 재료군 조회 수 = 요청 하나에서 서로 다른 재료(`material_id`)마다 1회(같은 재료의 run·시험은 공유) — 호환 주의 ⑧(다)의 「run마다」를 이 정의로 정정. `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE` 조건의 「사용자 입력 μ 압축 없음」을 결합에 남은 것 기준(testspec.md §8.9.9)으로 |
| 1.7 → 1.8 | 2026-12-03 | (N-E 독립 검증 「계약 필요」 반영, 메인 방향) §4.5.3: `elastic.source = matnexus_adopted`이면 `matnexus.elastic_reference_fetch: false`여도 조회, 처리 결과 조회 401/403은 502(§7.2 인증 실패 — 서버 자격 문제), `not_adopted`는 처리 결과 없음·채택 불가(`adopted_result_id` null, 404·인증 밖 4xx, 채택 원소 없음)만, 기록용 조회(`computed`)는 401/403 포함 실패해도 잡 진행. 출처 조건 ⑧ `not_applicable`은 ⑤ 전(호출 0회) 요청·레지스트리 정보(`materials.mode`, `test_type`·`geometry.kind`(`auto` = 지원)·`extensometer`·TestSpec `elastic_support`, 솔버 `elastic_kinematics`, 레시피 `analysis_mode`)로 판정 — 현 계약(⑤ 전 판정)은 유지하고 입력을 명시. §7.2 502 행에 채택 탄성률 조회 규칙. §4.6.2 해석된 `elastic` 키(`method_requested`, `window` null = 시험 종류별 설정 기본) |
| 1.7 → 1.8 | 2026-12-03 | (메인 — 통합 Verifier) §4.5.3 ⑧ 위반이면 ⑤의 run 조회도 하지 않음(MatNexus 장애여도 400) 명시 |
