# matobserver ↔ MatNexus 연동: 현재 상태·G4 절차·요청·협의 사항

작성 2026-11-09 · 갱신 2026-12-03 — matobserver 패키지 0.8.0·계약 schema 1.8(탄성 직접 산정·종류별 카드·압축 μ 입력 기본, MatNexus 처리 결과·입력·재료 조회 포함 — 1.7 `/source` 원본 직접 조회 그대로), MatNexus 참조 v1.352.0, 사용자 결정(2026-12-01·12-02·12-03) 반영

형식·필드·수치 규칙의 정본은 [계약 문서](contracts/)다. 이 문서는 연동에 필요한 결정과 미결 사항만 적고, 나머지는 계약을 가리킨다.

## 1. 요약

matobserver는 MatNexus의 직접 환산(F-δ → σ-ε)을 보완하는 재료 역공학(FEMU) 엔진이다. 응력장이 불균일해 직접 환산할 수 없는 시험(1차 3점굽힘, 2차 압축)에 LS-DYNA 해석을 맞춰 탄성계수와 진응력–진소성변형률 테이블을 식별한다. LS-DYNA가 설치된 Windows PC에서 독립 서비스(REST API)로 동작한다.

(1.8) 탄성계수는 기본으로 FE 없이 곡선에서 직접 산정하고(`direct`) 소성만 FE로 맞춘다. E는 모듈러스 종류(굽힘 `flexural`·압축 `compressive`)별로 구하고 종류마다 카드를 낸다(같은 소성 테이블, E만 다름). 압축 마찰계수 μ는 기본이 입력값이다(요청 값 → 재료 종류별 권장값). MatNexus와는 읽기 전용 조회 3가지가 늘었다 — 채택 탄성률(기록·선택 출처), 선언 물성(ν 출처), 재료군(μ 권장값용 재료 종류) — §2.3.

확정된 결정([decisions.md](decisions.md) 2026-10-24, 2026-12-01, 2026-12-02):

| 결정 | 내용 |
| --- | --- |
| MatNexus 무수정 | matobserver는 MatNexus를 수정하지 않는다. MatNexus API는 읽기만 한다 |
| G4 통과 기준 | 사용자가 matobserver API에 직접 제출하고, 결과를 MatNexus에 수동으로 반입한다. 반입 API·MatNexus 측 호출은 이후 과제 |
| 시험 곡선 원천 | 장비 원본 해상도. (1.7) matobserver가 MatNexus `/source`를 직접 받거나(`source_fetch` 기본 `auto`), 사용자가 원본을 `inline_runs`로 제출한다. `/curve` LTTB 축약은 원본을 못 받을 때만 경고와 함께 쓴다(§2.1, §3.1) |
| (1.8) MatNexus 채택 탄성률 | 같은 모듈러스 종류의 직접 산정 값과 **나란히 기록만** 하고 비교·경고하지 않는다(F2). 요청 `elastic.source = matnexus_adopted`일 때만 조건 ①–⑧을 만족하면 그 종류의 E 출처로 쓴다(D5, §2.3) |
| (1.8) 압축 μ 기본 | 입력 고정 — 요청 값, 없으면 재료 종류별 권장값(플라스틱 0.05·금속 0.3·고무류 0.4 — 윤활하지 않은 시험 기준), 재료 종류는 슬롯 `material_class` 또는 MatNexus 재료군(`family`) 별칭에서. 둘 다 없으면 400. μ 식별은 선택 기능(§2.3) |
| G4 압축 대상 | 폴리머형 재료만(§2.2). 금속형은 1.7 가드·경고까지(범위 밖) |

| 구분 | 항목 수 | 상태 |
| --- | --- | --- |
| 요청(MatNexus 측 제공·확인) | 6 | G4에 필요한 것은 R2(원본 파일 형식 — G4-1에서 실측)·R4. R1·R3은 자동 연동 단계에서 필요 |
| 협의(양측 결정) | 7 | D1·D3은 단기안 확정. 나머지는 반입 API 설계 때 |

## 2. 현재 연동 상태

| 방향 | 내용 | 사용 API |
| --- | --- | --- |
| matobserver → MatNexus | 시험 레코드·조건·치수 조회(요청에 `test_run_ids`를 준 경우) | `GET /api/test-runs`, `GET /api/test-runs/{id}`, 치수 조회([api.md §4.5.1](contracts/api.md)) |
| matobserver → MatNexus | 곡선 조회(`test_run_ids` 경로) | `GET /api/test-runs/{id}/curve` — LTTB 축약, 최대 5000점. 응답 `row_count`(원본 행 수)로 축약 여부 판정 |
| matobserver → MatNexus | (1.7) 원본 파일 조회(`test_run_ids` 경로, `/curve`가 축약인 run만) | `GET /api/test-runs/{id}/source` — 장비 원본 파일 그대로. 같은 토큰([api.md §4.5.2](contracts/api.md)) |
| 인증 | 개인 토큰(PAT) | MatNexus 토큰 발급 API |
| MatNexus → matobserver | 없음 | — |
| matobserver → MatNexus | (1.8) 채택 처리 결과 조회(모드 A의 MatNexus run마다, 기본 켬 — 기록용, 실패해도 잡 진행) | `GET /api/processing/results?test_run_id={id}` — `adopted_result_id`가 있는 run만 |
| matobserver → MatNexus | (1.8) 처리 입력(선언 물성) 조회 | `GET /api/processing/inputs?test_run_id={id}` — `source = declared`의 `declared_poisson_ratio`·`declared_youngs_modulus` |
| matobserver → MatNexus | (1.8) 재료군 조회(압축 μ도 슬롯 `material_class`도 없는 요청만, 재료당 1회) | `GET /api/test-runs/{id}` → `material_id`, `GET /api/materials/{material_id}` → `family` |
| 결과 반입 | 없음(수동) | — |

matobserver는 시험 종류(`flexural`, `compression`)·채널·치수 키·조건·카드 블록에 MatNexus 어휘(SI)를 그대로 쓴다. 대응표는 [result.md §7](contracts/result.md), 압축 데이터 매핑은 [testspec.md §13.1](contracts/testspec.md).

### 2.1 곡선 원천: 원본 해상도 (1.7)

- `/curve`의 LTTB 축약은 버킷마다 잡음 극값을 고른다. matobserver의 잡음 추정이 2.4–3.8배 커지고, 그에 따라 초기 기울기 맞춤 창과 마찰 민감도 판정 임계가 함께 어긋난다(설계 검토 2026-12-01). 1.7은 잡음 비 R로 축약을 감지해 σ̂를 보정하지만(testspec.md §5.4) 원본 해상도가 기본 경로다.
- 원본을 넣는 길은 둘이다(§3.1): **A. MatNexus `/source` 직접 조회** — 요청에 `test_run_ids`를 주면 matobserver가 `/curve`의 `row_count`가 5000을 넘는 run만 원본 파일을 받아 표를 읽고 `/curve` 값과 대조한다([api.md §4.5.2](contracts/api.md)). **B. inline 원본 제출** — 사용자가 `/source` 원본을 받아 SI로 바꿔 `inline_runs`에 싣는다([api.md §4.5](contracts/api.md)).
- 원본 행 수가 `matnexus.curve_max_points`(5000) 이하인 run은 `/curve`가 축약되지 않으므로 `/source`를 부르지 않는다(1.6과 같은 데이터).
- A의 지원 형식(1.7): 이름 줄 + 단위 줄 + 수치 표(Zwick testXpert `.tra` 꼴, 구분자 쉼표·세미콜론·탭, UTF-8/CP949/CP1252, 소수점 `.`), 단위는 MatNexus가 환산하는 것만(`m`·`cm`·`mm`·`µm`, `N`·`kN`, `s`·`ms`·`min`, `%`·`mm/mm`). 스프레드시트·이진·JSON·소수점 쉼표·파일 밖 단위(형식 프로파일 설정)는 `SOURCE_FORMAT_UNSUPPORTED` — `auto`면 `/curve`로 대체하고 경고. 장비·부서별 실제 형식 분포는 G4-1(§3.2)에서 확인한다(R2).

### 2.2 지원 범위 (압축)

| 재료 | 상태 |
| --- | --- |
| 폴리머형(σy/E ≈ 1.8% 급) | G2-압축 통과(대리모델, 기본 설정). G4 대상 |
| 금속형(σy/E ≈ 0.3% 급) | 지원 범위 밖(1.7에서도). 1.6은 대변형 압축에서 초기 기울기(k₀)가 경고 없이 −19 ~ −77% 틀렸다. 1.7 `max_slope` 직선성 가드가 탐색 영역을 줄이고 경고 `ALIGN_TOE_SEARCH_REDUCED`를 붙여 테이블·J는 기준 안으로 들어오지만(원시 2만 점 테이블 최대 2.6%), E는 5000점 경로에서 기준(중앙 0.75%·최대 1.5%) 밖이라 이 경고가 붙은 결과의 E는 쓰지 않는다([testspec.md §5.2](contracts/testspec.md), T-18) |

형상은 원기둥·육면체(MatNexus 「압축」 치수), 원뿔대·STP는 요청 입력 경로다([api.md §4.4](contracts/api.md), [testspec.md §13.2](contracts/testspec.md)). 굽힘·압축 모두 실제 LS-DYNA 확인(G3)은 아직이다([lsdyna-checklist.md](lsdyna-checklist.md)). G4는 G3 뒤다.

### 2.3 (1.8) 처리 결과·입력 조회 사용 — 탄성률 채택·기록, 재료군 → `material_class`

공개 API만 쓰고 MatNexus는 수정하지 않는다. 처리 결과·입력·재료 조회는 run 열람 권한만 있으면 되므로 새 권한이 필요 없다(같은 `matnexus.base_url`·`matnexus.token`). 정본: [api.md §4.5.1·§4.5.3](contracts/api.md), [testspec.md §8.9.10·§8.9.12·§13.5](contracts/testspec.md), [result.md §4.1·§4.14](contracts/result.md).

| 쓰임 | 조회와 쓰는 필드 | matobserver 동작 | 결과에 남는 곳 |
| --- | --- | --- | --- |
| 채택 탄성률 기록(기본) | `GET /api/test-runs/{id}`의 `adopted_result_id` → 있으면 `GET /api/processing/results?test_run_id={id}`에서 `is_adopted = true` 원소의 `scalars[]`(굽힘 `flexural_modulus`·`_from`·`_to`·`_points`·`_r2`, 압축 `compressive_modulus`·…), `steps[]`(`flexural.modulus`·`compression.modulus`의 `options.method`, `compression.engineering`의 `options.source`), `stale` | run의 시험 종류에 맞는 모듈러스 종류(굽힘 run → `flexural`, 압축 run → `compressive`)로 **기록만** 한다. 직접 산정 값과 비교하거나 경고하지 않는다(F2). 조회 실패(연결·시간 초과·4xx·5xx)는 잡을 막지 않고 그 run `status: failed`. 끄기: 설정 `matnexus.elastic_reference_fetch: false`. E3 동기 검증에서 run당 호출이 최대 2회 늘어난다 | `metadata.elastic.moduli.<k>.matnexus_adopted`(`value` = 값이 있는 run 평균, `runs[]` — 결과 id·값·방법·구간·점 수·R²·`stale`·압축 변형 원천·`eligible`·`ineligible_reason`) |
| 채택 탄성률을 E 출처로(선택) | 위와 같음 | 요청 `elastic.source = "matnexus_adopted"`일 때만. 종류 k마다 그 종류 결합 대상의 **모든 run**이 조건 ①–⑧(MatNexus run, 채택 결과 있음, `stale = false`, 방법이 `regression`·`tangent`·`stress_window`(MatNexus 기본 `chord`·`secant`는 제외), 점 ≥ 5, 압축은 압축계 변형(`strain`), 양의 유한값, `direct` 적용 잡이고 `params.E.fixed_value` 없음)을 만족하면 그 종류 E = run 값 평균을 외부 고정 E로 쓴다. 위반은 400 `ELASTIC_SOURCE_UNAVAILABLE`(`reason`), 처리 결과 조회의 전송 실패·401/403은 502 | `moduli.<k>.used_source = matnexus_adopted`, 그 종류 카드(`slots[].cards[]`, 표기 「겉보기 E(MatNexus 정의)」), 해석된 요청의 `elastic.adopted`(채택 결과가 바뀌면 `input_hash`가 바뀐다) |
| 선언 물성(ν) | `GET /api/processing/inputs?test_run_id={id}`의 `source = declared` 원소 `declared_poisson_ratio`·`declared_youngs_modulus`(MatNexus가 시험 온도에 가장 가까운 선언 점을 고른 값) | ν 출처 둘째 순위·기록(카드 ν가 먼저 — MatNexus는 ν를 재료 기본 칸에 두므로 `declared_poisson_ratio`는 대부분 없다). 조회 실패는 `declared_status: failed`만 | `moduli.<k>.direct.per_test[].conversion.nu_declared` |
| 재료군 → `material_class`(압축 μ 권장값) | `GET /api/test-runs/{id}` → `material_id`, `GET /api/materials/{material_id}` → `family`(부서마다 표기가 다른 자유 라벨) | 1.8 기본(`testspec.compression.friction_default: fixed`)에서 압축 μ를 요청에 주지 않았고 슬롯 `material_class`도 없을 때만 부른다(재료당 1회). 라벨 별칭(대소문자·앞뒤 공백 무시): `metal` ← metal·steel·alloy·금속·합금, `polymer` ← polymer·plastic·고분자·플라스틱, `elastomer` ← rubber·elastomer·고무 등. 사내 라벨은 설정 `matnexus.material_class_aliases`(`{라벨: 종류}`)로 더한다. 종류가 정해지면 권장 μ(플라스틱 0.05·금속 0.3·고무류 0.4 — 윤활하지 않은 시험 기준) + 경고 `FRICTION_RECOMMENDED_USED`, 못 정하면 400 `FRICTION_VALUE_REQUIRED`(요청에 `friction.value` 또는 슬롯 `material_class`를 주라는 안내) | `metadata.tests[].friction.source`(`recommended_<종류>`)·`material_class`·`class_source`·`family`, `specimen_meta.material_family_label` |

- 권장 μ가 실제와 0.05 다르면 압축 E가 약 1.3% 치우친다(보정식 c_β·ν·Δμ·D₀/h₀) — 측정한 μ가 있으면 요청 `friction.value`로 준다. 금속 0.3·고무류 0.4는 보정식 검증 범위(μ ≤ 0.2) 밖이라 경고 `ELASTIC_FRICTION_CORRECTED`(`in_range = false`)가 붙고, 실솔버 대조는 G3-18([lsdyna-checklist.md §8.3](lsdyna-checklist.md))이 본다.
- 1.7 결과를 다시 만들 때는 설정 재현 키(`engine.elastic_method: femu`, `testspec.compression.friction_default: identify` — [deploy.md §3.6](contracts/deploy.md))를 쓴다. 이때 재료군 조회는 하지 않는다.

## 3. G4 절차 (단기안 확정: 직접 제출 + 수동 반입)

MatNexus를 수정하지 않고, matobserver를 다른 호스트에 노출하지 않는다(기본 바인드 127.0.0.1, LS-DYNA PC에서 직접 호출). 사용자가 matobserver API에 직접 제출하고, 결과를 MatNexus에 수동으로 반입한다(D1 ③·D3 ②).

| # | 단계 | 근거 |
| --- | --- | --- |
| 1 | MatNexus에서 대상 run을 고른다. 시편 치수·시험 속도·온도가 run에 있는지 본다(R4) | §2 |
| 2 | 시험 곡선을 원본 해상도로 넣는다 — A(`test_run_ids` + `source_fetch`) 또는 B(inline 원본). 고르는 기준과 규칙은 §3.1 | [api.md §4.5·§4.5.2](contracts/api.md) |
| 3 | `POST /v1/calibrations`로 제출한다(서비스 토큰). 압축은 폴리머형 재료만. 응답 `warnings`에 `SOURCE_FETCH_FALLBACK`·`CURVE_DOWNSAMPLED_INPUT`가 있으면 원본을 쓰지 못한 것이다 — G4 판정용 잡이면 취소(`POST …/cancel`)하고 원인을 고친 뒤 다시 낸다 | [api.md §4.2·§4.7](contracts/api.md) |
| 4 | `GET /v1/calibrations/{job_id}`로 진행을 본다(폴링, 콜백 없음). 곡선 없는 평가가 연달아 5회면 잡이 `CONSECUTIVE_RUNS_FAILED`로 끝난다(1.7) | [api.md §4.9, §5·§7.3](contracts/api.md) |
| 5 | `GET /v1/calibrations/{job_id}/result`와 artifact(LS-DYNA 카드 `.k`, 곡선 비교)를 받는다. 결과 `metadata.tests[].runs[].curve_source`·`curve_fetch`로 원본 사용을 확인한다(A 성공: `original`·`source`, B: `original`·null) | [result.md §4.1](contracts/result.md), [api.md §6](contracts/api.md) |
| 6 | MatNexus에 수동으로 등록한다: E, 테이블, 카드. 함께 기록할 것 — `job_id`, `input_hash`, 계약 버전, 유효 범위(εp_valid), 기준 변형률속도, 경고 목록(특히 `ALIGN_TOE_SEARCH_REDUCED`·`CURVE_DOWNSAMPLED_INPUT`·`SOURCE_FETCH_FALLBACK`), 곡선 원천(`curve_fetch`·`curve_source`, `traceability.matnexus.source_sha256`). (1.8) 카드는 모듈러스 종류별(`slots[].cards[]` — 굽힘 카드·압축 카드, 같은 테이블)이고 E는 그 종류 시험의 E다. 종류별 E의 출처(`metadata.elastic.moduli.<k>.used_source`)와 압축 μ 출처(`metadata.tests[].friction.source` — 권장값이면 `recommended_<종류>`)도 기록한다 | [result.md §2, §4](contracts/result.md) |

통과 기준: 실시험 곡선으로 1–5단계가 끝까지 돌고(잡 `succeeded`), 6단계로 결과가 MatNexus에 들어간 것, 그리고 G4-1·G4-2·(1.8) G4-3(§3.2–§3.4)을 기록한 것. 수치 기준(F-δ 오차 임계값)은 [plan.md](plan.md)의 성공 기준 항목이며 아직 미결이다.

### 3.1 원본 곡선 제출 절차

| 길 | 언제 | 요청 | 결과 표기 |
| --- | --- | --- | --- |
| A. `/source` 직접 조회(기본) | MatNexus에 원본 파일이 올라가 있고 형식이 §2.1 지원 범위인 run | `test_run_ids` + `source_fetch`(생략 = 설정 `matnexus.source_fetch`, 기본 `auto`) | 원본 사용: `curve_fetch = source`·`curve_source = original`. `/curve`가 축약이 아니면(행 수 ≤ 5000) `curve`·`original` |
| B. inline 원본 제출 | 원본이 MatNexus에 없거나 지원 밖 형식, 또는 G4-2 대조 | `inline_runs`(+ `curve_source: "original"`). `source_fetch`와 같이 주면 400 | `curve_fetch` null·`curve_source = original` |

`source_fetch` 세 값(시험마다, [api.md §4.2·§4.5.2](contracts/api.md)):

| 값 | `/curve`가 축약인 run | 원본을 못 읽음(내용: 원본 없음·sha256 불일치·형식 밖·대조 불일치·크기 초과) | 원본을 못 받음(전송: 연결·시간 초과 120 s·끊김·5xx) | 쓰는 때 |
| --- | --- | --- | --- | --- |
| `auto`(기본) | 원본을 받는다 | `/curve`로 대체 + 경고 `SOURCE_FETCH_FALLBACK`(`reason` = 코드, `cause`)·`CURVE_DOWNSAMPLED_INPUT`, 잡 진행 | 같은 대체(`reason: UPSTREAM_UNAVAILABLE`) | 운영 기본 — 잡을 막지 않되 경고로 드러낸다 |
| `require` | 원본을 받는다 | 400 `VALIDATION_FAILED` + `SOURCE_NOT_AVAILABLE`·`SOURCE_FORMAT_UNSUPPORTED`·`SOURCE_FORMAT_MISMATCH`·`SOURCE_TOO_LARGE`(`details[].run_id`·`context`) | 502 `UPSTREAM_UNAVAILABLE` | G4 판정·G4-1 형식 확인 — 원본이 아니면 잡을 만들지 않는다 |
| `off` | `/curve`(LTTB 5000점)만 + 경고 `CURVE_DOWNSAMPLED_INPUT` | — | — | 1.6 입력 재현, 원본 대 `/curve` 비교 |

`/source` 401/403은 모드와 무관하게 502(토큰·권한 문제). `/curve`·run 메타 실패는 1.6 규칙 그대로다.

B(inline 원본) 만들기([api.md §4.5](contracts/api.md) 「원본 곡선 제출 규칙」):

1. MatNexus에서 `GET /api/test-runs/{id}/source`로 원본 파일을 받는다(같은 토큰). 받은 바이트의 sha256이 run 메타 `source_sha256`과 같은지 본다.
2. 표의 채널 열(하중, 변위 — 압축은 TestSpec 변위 채널 규칙이 고르는 것, 필요하면 시간)을 고른다. **재표본·축약·평활·결측 보간을 하지 않는다.** 결측 칸이 있는 행은 그 행을 뺀다(`/source` 경로·`/curve`와 같은 처리).
3. SI로만 바꾼다 — 원문 수치 문자열을 배정밀도로 읽고 단위 배율을 **곱한다**(`mm` × 1e-3, `kN` × 1e3, `ms` × 1e-3, `min` × 60). A 경로와 같은 산술이라 G4-2에서 채널이 비트 동일해진다(1000으로 나누면 마지막 자리가 다를 수 있다).
4. `channels`에 `{"unit": "N"|"m"|"s", "values": [...]}`로 넣고(채널 길이 동일, 채널당 ≤ `api.inline_max_points` 200000 — 넘으면 400 `CURVE_TOO_MANY_POINTS`, 서버가 줄이지 않는다), `curve_source: "original"`, 치수(`specimen_dimensions`)·조건(`test_speed`·`temperature`)을 MatNexus run과 같은 값으로 적는다. MatNexus run ID는 `specimen_ref`나 잡 `name`에 남긴다.
5. 축약·재표본한 곡선밖에 없으면 `curve_source: "downsampled"`로 표시한다(경고 `CURVE_DOWNSAMPLED_INPUT`).

### 3.2 G4-1 — `/source` 원본 형식 지원 범위·열 대조 ([module-boundaries.md §8.2](contracts/module-boundaries.md))

| # | 단계 | 기록 |
| --- | --- | --- |
| 1 | 사내 MatNexus에서 압축·굽힘 run 중 `/curve` `row_count` > 5000인 것을 장비·부서(`parser_version` — `zwick_tra:1`, `profile:<키>`)별로 최소 1건 고른다 | run 수, `parser_version` 분포 |
| 2 | run마다 `test_run_ids` + `source_fetch: "require"`로 E3 제출한다. 형식 확인만이면 잡이 만들어진 직후 `POST /v1/calibrations/{job_id}/cancel`로 끊는다(E3 검증은 생성 시점에 끝난다) | 성공(201) / 거절 코드·`context.cause`(400) / 502, E3 응답 시간 |
| 3 | 거절 run은 `details[].context`를 본다 — `SOURCE_FORMAT_UNSUPPORTED`(`encoding`·`no_table`·`no_header`·`units`), `SOURCE_FORMAT_MISMATCH`(`cause`·`channel`·`candidates`·`rows`·`row_count`), `SOURCE_TOO_LARGE`, `SOURCE_NOT_AVAILABLE` | `parser_version`별 지원 비율, 거절 사유 분포 |
| 4 | 성공 run의 대조 상대차는 허용치(`matnexus.source_match_rel_tol`, 1e-6 결합 허용치) 안임이 보장된다. 실제 최대값이 필요하면 잡 작업 폴더의 입력 스냅샷(`inputs/runs/<run_id>.json`, 원본 행)과 같은 run의 `/curve`(`max_points=5000`) 점을 x 값이 같은 행끼리 비교해 계산한다 | 대조 상대차 최대 |
| 5 | 성공 run 하나 이상을 끝까지 돌려(§3 4–5단계) 결과 `metadata.tests[].window.noise_ratio`(R)를 같은 run의 `source_fetch: "off"` 잡과 비교한다(G3-8) | R(원본) 대 R(`/curve`) |
| 6 | 같은 run들을 `auto`로 냈을 때 대체 빈도(`SOURCE_FETCH_FALLBACK` `reason`) | 대체 비율 |

반영: 거절이 많은 형식은 지원 확대(MINOR) 후보로 [decisions.md](decisions.md)에 1줄. 실데이터 대조 상대차가 허용치에 가까우면 `matnexus.source_match_rel_tol`만 조정한다. 게시물에는 run ID·파일명·경로·부서 이름을 적지 않는다(익명 번호와 `parser_version`만).

### 3.3 G4-2 — 원본 제출 경로 종단 (inline 대 `/source`)

| # | 단계 |
| --- | --- |
| 1 | G4-1에서 `require`로 통과한 run 하나(행 수 > 5000)를 고른다 |
| 2 | A: `test_run_ids` + `source_fetch: "require"`로 잡을 낸다. 같은 `recipe`·`materials`·`budget`·`seed`(명시)를 쓴다 |
| 3 | B: 같은 run의 원본을 §3.1 B 절차로 `inline_runs`에 싣고, 치수·조건은 A 잡의 입력 스냅샷(`inputs/runs/<run_id>.json`의 `specimen_dimensions`·`conditions`)과 같은 값으로, 나머지 필드·`seed`는 A와 같게 낸다 |
| 4 | 결과 표기 확인: A `runs[].curve_fetch = source`·`curve_source = original`, B `curve_fetch` null·`curve_source = original` |
| 5 | 두 잡의 입력 채널(입력 스냅샷)과 치수를 먼저 비교한다 — ① 채널이 비트 동일하고 치수가 같으면 결과 E·μ·테이블 노드·J가 **비트 동일**해야 한다(엔진 결정성, 다르면 경로 버그). ② 채널 최대 상대차가 0 < d ≤ 1e-9(환산 산술 차)이면 E·μ·테이블 노드 상대차 ≤ 1e-3, J 상대차 ≤ 1e-2. ③ d > 1e-9이거나 행 수가 다르면 수치 비교 전에 제출 변환 차(재표본·반올림·결측 처리)로 기록하고 §3.1 B 절차를 고친다 |

### 3.4 (1.8) G4-3 — 실데이터 직접 산정 기본 창 ([module-boundaries.md §8.2](contracts/module-boundaries.md))

기본 창은 압축 `max_slope_band`, 굽힘 `prop_limit`이다(설정 `testspec.<종류>.elastic_window`). G2는 날카로운 항복이라 대역 창이 맞지만, 완만한 꺾임(폴리머 점탄성·금속 비례한도)에서는 대역 창 −1 ~ −1.6%, 비례한도 −0.4%만큼 E가 낮게 나온다([testspec.md T-23](contracts/testspec.md)). 실데이터로 기본 창이 맞는지 본다.

| # | 단계 | 기록 |
| --- | --- | --- |
| 1 | 사내 폴리머 재료마다 압축·굽힘 run을 3건 이상 고른다(원본 곡선 — §3.1 A 또는 B, `curve_source = original`). 압축은 압축계 채널이 있는 run과 크로스헤드만 있는 run을 구분해 둔다 | 재료 수·run 수(익명 번호) |
| 2 | run마다 `elastic: {method: "direct"}`(창 생략 = 기본 창)로 잡을 낸다. 같은 run을 `elastic.window`만 바꿔 `prop_limit`·`max_slope_band`·`iso_chord`로 한 번씩 더 낸다(`seed`·나머지 필드 같게). 창 비교만이면 `budget.max_evaluations`를 줄여도 된다 — 직접 산정은 FE 전에 끝난다 | 잡 id(로컬) |
| 3 | 결과 `metadata.elastic.moduli.<k>.direct`에서 창별 E, `per_test[].se_rel`, `runs[].halves_ratio`(ρ_E)를 모은다. 경고 `ELASTIC_WINDOW_NONLINEAR`·`ELASTIC_DIRECT_IMPRECISE`의 빈도를 센다 | 창 간 E 차(기본 창 대비 %), se_rel·ρ_E 분포, 경고 빈도 |
| 4 | 같은 결과의 `moduli.<k>.matnexus_adopted`(채택 탄성률이 있는 run만)를 직접 산정 값과 나란히 적는다 — 판정·경고 아님, 분포만 | 채택 값과 직접 산정 값의 나란한 표 |
| 5 | 같은 run을 `elastic: {method: "femu"}`로 한 번 더 내 E 차를 적는다 | `femu` 대비 차 |
| 6 | 창 간 E 차가 0.5%(굽힘)·1%(압축)를 넘는 재료가 많으면 기본 창을 다시 정한다 — 설정 기본값 변경을 [decisions.md](decisions.md)에 1줄 | 결정 기록 |

게시물에는 재료 이름·run ID·부서 이름을 적지 않는다(익명 번호와 MatNexus 처리 방법 이름만). 직접 산정 값과 MatNexus 채택 값의 차는 정의 차(겉보기 E·창·변형 원천)를 포함하므로 어느 쪽이 맞다고 판정하지 않는다(F2).

## 4. MatNexus에 공유할 내용

| 항목 | 요약 | 정본 |
| --- | --- | --- |
| API | 비동기 잡: 파일 업로드, 잡 생성·목록·상태·결과·이력·취소, artifact 다운로드. 상태 `queued → running → succeeded / failed / cancelled`, 폴링 방식 | [api.md §3–§6](contracts/api.md) |
| 스키마 버전 | 응답 `1.8`, 요청 `1.0`–`1.8` 수용. 추가만 하는 MINOR 개정으로 하위 호환 유지(1.7 호환 주의: `source_fetch` 기본 `auto`로 행 수 > 5000 run의 입력이 원본으로 바뀜, inline 채널당 20만 점 상한. 1.8 호환 주의: 탄성 `direct` 기본이라 같은 모드 A 요청의 E·테이블·J·평가 수가 1.7과 다름, 압축 μ 생략이 식별이 아니라 입력(권장값 또는 400), 종류별 카드 `cards[]`·`metadata.elastic` 추가, MatNexus 호출이 run당 최대 2회 늘어남 — api.md 변경 이력) | [api.md §1, §9](contracts/api.md) |
| 결과 | 슬롯별 E·ν·진응력–진소성변형률 테이블(MatNexus 카드 블록 어휘), 유효 범위, 기준 변형률속도, 불확도(하한), 식별성 진단, 잔차, 추적성, 경고. (1.8) 모듈러스 종류별 카드(`cards[]`)와 종류·출처별 E 기록(`metadata.elastic` — 직접 산정·MatNexus 채택·사용자 지정·FE를 나란히) | [result.md](contracts/result.md) |
| 압축 고유 항목 | 마찰 μ 식별 결과, 치수 출처(`dimension_sources`), 축대칭·1/8 대칭 가정 | [result.md §4](contracts/result.md), [testspec.md §13](contracts/testspec.md) |
| ADR 0026(제안) 대응 | `InverseRun`·`EstimatedProperty` 필드 대응표 | [result.md §7.3](contracts/result.md) |
| 파일 | 서버 경로는 노출하지 않고 `artifact_id`로만 제공 | [api.md §6](contracts/api.md) |

## 5. 요청 사항 (MatNexus 측)

| # | 요청 | 이유 | 필요 시점 |
| --- | --- | --- | --- |
| R1 | **서비스 계정 토큰** 발급(읽기: test-runs, curve, source, specimen) | 개인 토큰으로 자동 서비스를 돌리지 않기 위해 | 자동 연동 단계(G4 단기안은 사용자가 직접 원본을 받으므로 불필요) |
| R2 | **`/source` 원본 파일 형식 확인**(장비별 차이, 채널·단위 표기, 형식 프로파일 비율) | 1.7은 이름 줄 + 단위 줄 + 수치 표만 직접 읽는다(§2.1). 단위가 파일 밖(형식 프로파일 설정)에 있는 형식이 많으면 형식 프로파일 조회 API 재사용을 다음 MINOR 후보로 | G4-1(§3.2)에서 실측 |
| R3 | **장비·지그 식별 정보**를 시험 조건에 기록(장비 ID, 지그 ID 또는 레시피 참조) | 크로스헤드 변위 보정용 컴플라이언스 C를 장비+지그 조합별로 연결하기 위해 | 자동 연동 단계(G4 단기안은 요청에서 레시피를 직접 지정) |
| R4 | **test_speed 필수 기록** | 기준 변형률속도 ε̇_ref 계산. 없으면 시간 채널로 추정 | G4 전 |
| R5 | **압축 시편 치수 키 추가**: 원뿔대(윗면·밑면 지름), STP 형상 참조 | 압축 형상 지원. v1.352.0에 키 없음 — 지금은 요청 `geometry`로 받는다([api.md §4.4](contracts/api.md)). 키가 생기면 매핑만 추가(MINOR) | 원뿔대·STP 시편을 쓸 때 |
| R6 | **배럴링 최대 지름 기록 자리**: 압축 시험 후 측정값 | μ와 경화의 상관 감소([testspec.md §13.6](contracts/testspec.md)). 지금은 요청 `run_scalars`·`InlineRun.scalars`로 받는다 | 선택 |

## 6. 협의 사항

| # | 주제 | 선택지 | 상태 |
| --- | --- | --- | --- |
| D1 | **결과 반입 경로** | ① ADR 0026 `inverse` 모듈 구현 ② `parameter-sets`에 직접 값 입력 API 추가 ③ 반입 없이 artifact만 보관·수동 등록 | **단기 ③ 확정**(G4, §3). 중기 제안은 ① — 구조가 맞고 불확도·유효 범위·잔차를 잃지 않음 |
| D2 | **반입 결과 상태** | 바로 채택 / draft 등록 후 사람이 채택 | 제안: draft. 수동 반입에서도 같은 원칙 |
| D3 | **호출 방향** | ① MatNexus가 잡 생성·폴링 ② 사용자가 matobserver에 직접 제출 후 반입만 | **단기 ② 확정**. 중기 ① |
| D4 | **네트워크·인증** | matobserver 호스트의 주소·포트·방화벽·TLS, MatNexus → matobserver 호출 시 토큰 | D3 ①을 시작할 때 정함. 단기안은 로컬 호출이라 해당 없음 |
| D5 | **반복 시편 묶음 단위** | Specimen 단위 / 묶음(ADR 0020) 재사용 | 제안: 묶음 재사용 — 다중 시편 동시 피팅과 불확도에 필요 |
| D6 | **표시 방식** | 직접 환산 결과와 나란히 「역공학 기반」으로 표시 | 제안: 나란히 표시 |
| D7 | **변경 공지** | 어휘·API 변경 시 상호 공지 방식 | 제안: MatNexus 어휘 변경 시 사전 공지, matobserver는 `schema_version` 정책 공유 |

## 7. 확인 질문 (MatNexus 담당자)

1. `/source`가 돌려주는 원본 파일 형식은 장비별로 다른가? 단위를 파일 밖(형식 프로파일)에서 주는 형식이 있는가? MatNexus의 형식 프로파일 정의를 공개 API로 읽기 전용 조회할 수 있는가? (R2, G4-1)
2. ADR 0026의 진행 계획(일정, 담당)이 있는가? 없다면 D1 ②의 최소 API 추가가 가능한가?
3. 시험 조건에 장비·지그 ID를 넣을 필드가 있는가? 없다면 `conditions` 확장으로 가능한가?
4. 서비스 계정에 권한 범위(읽기 전용, 특정 부서)를 줄 수 있는가?
5. `testing_group`이나 묶음(ADR 0020)으로 「같은 재료, 같은 조건의 시편 n개」를 조회하는 표준 방법은?

## 8. 참조

- matobserver: [plan.md](plan.md), [decisions.md](decisions.md), [contracts/](contracts/)(api, result, testspec, recipe, plugins, module-boundaries, deploy), [lsdyna-checklist.md](lsdyna-checklist.md)
- MatNexus: OpenAPI 명세, 시험 종류·어휘 정의, LS-DYNA 카드 내보내기, ADR 0006·0007·0008·0020·0023·0026·0038, MCP 서버 계획 문서

## 9. MatNexus v1.352.0 조사 기록 (2026-11-30, 2차 압축)

계약 1.4를 쓸 때의 조사 기록이다. 계약에 반영된 내용은 [api.md §4.5.1](contracts/api.md)과 [testspec.md §13](contracts/testspec.md)이 정본이고, 곡선 원천은 §2.1의 결정이 우선한다. 「변경 확인」은 2026-11-09 조사 이후 바뀐 것으로 확인된 항목.

| 항목 | v1.302 조사 기록 | v1.352.0 확인 | 판정 | matobserver 반영 |
| --- | --- | --- | --- | --- |
| `compression`(CMP) 채널 | force, displacement, deflection, strain, time(굽힘과 합친 목록) | force(필수), displacement(크로스헤드), strain(압축계), time — deflection 없음 | 같음(기록 명확화) | `required_channels`, `displacement_channel: strain` |
| `compression` 조건 | temperature, test_speed | temperature, test_speed, testing_group | 같음(testing_group 기록 누락) | 기록용 |
| 압축 치수 키 | height, diameter, width, thickness | 같음(width·thickness = 하중면 가로·세로). 원뿔대·STP 키 없음 | 변경 없음 | R5 유지, 요청 입력 경로 |
| 시편 단면 모양·단면적 | 기록 없음 | `cross_section`(rectangle·circle·tube·ring·manual), `area`, `standard` | 기록 없음(도입 시점 미확인) | `kind: auto` 판별, 면적 대조 경고 |
| 시험별 실측 치수 | 시편 `measured ?? nominal` | 실효 치수 우선순위 ① 그 시험 파일 값 ② 시편 ③ 규격 공칭 ④ 재료 두께. 2026-11-15: 파일에 치수가 없으면 run 치수를 비움 | 일부 변경 확인 | 시험 종류별 치수 출처: 굽힘 `specimen`, 압축 `run_effective`(재료 스펙 두께 출처 제외, run별 `dimension_sources` 기록) |
| `compression.engineering` | 처리 단계 존재만 기록 | 열 `compressive_strain`·`compressive_stress`(양수), 변형 출처 auto(strain 있으면 strain, 없으면 변위 ÷ h₀), 부호 자동 뒤집기, 접촉점 = 최대 하중 0.5% 문턱 직전 무하중점, 사이클 선택(기본 마지막) | 기록 없음 | matobserver는 원 채널을 쓰고 같은 원칙으로 부호 정규화, 첫 하중 구간 사용 |
| `compression.toe_compensation`·`modulus` | 기록 없음 | 토우 보정·탄성률 처리 단계 개정(2026-11-14·15) | 변경 확인 | 참고(압축 토우 `max_slope`의 근거) |
| 곡선 출처 `curve_origin` | 없음 | measured·digitized·deck_restored·synthetic(2026-11-17, 경고만) | 변경 확인 | 경고 `RUN_CURVE_NOT_MEASURED` |
| `/api/test-runs/{id}/curve` | `x`, `y`, `max_points` ≤5000 | 같음 + `curve`(곡선 키, 없으면 첫 곡선), 기본 `max_points` 1200 | 추가(도입 시점 미확인) | `test_run_ids` 경로만 사용(`max_points` 5000 명시). G4는 `/source`(§2.1) |
| 시험 상세 응답 | `channels`, `conditions`, `instrument`, `specimen_id`, `material_id`, `source_sha256` 사용 | 위 + `curves[]`, `curve_origin`, `summary`, `warnings` 등 | 추가 | `curve_origin`만 사용 |
| 카드 블록(비-J2) | 기록 없음 | `hyperelastic`, `foam_curve`, `cohesive_zone` | 기록 없음 | 비-J2 예약 블록 키([plugins.md §4.3.1](contracts/plugins.md)) |
