# matobserver ↔ MatNexus 연동: 현재 상태·G4 절차·요청·협의 사항

작성 2026-11-09 · 갱신 2026-12-01 — matobserver 패키지 0.6.0·계약 schema 1.6(2차 압축 포함), MatNexus 참조 v1.352.0, 사용자 결정(2026-12-01) 반영

형식·필드·수치 규칙의 정본은 [계약 문서](contracts/)다. 이 문서는 연동에 필요한 결정과 미결 사항만 적고, 나머지는 계약을 가리킨다.

## 1. 요약

matobserver는 MatNexus의 직접 환산(F-δ → σ-ε)을 보완하는 재료 역공학(FEMU) 엔진이다. 응력장이 불균일해 직접 환산할 수 없는 시험(1차 3점굽힘, 2차 압축)에 LS-DYNA 해석을 맞춰 탄성계수와 진응력–진소성변형률 테이블을 식별한다. LS-DYNA가 설치된 Windows PC에서 독립 서비스(REST API)로 동작한다.

확정된 결정([decisions.md](decisions.md) 2026-10-24, 2026-12-01):

| 결정 | 내용 |
| --- | --- |
| MatNexus 무수정 | matobserver는 MatNexus를 수정하지 않는다. MatNexus API는 읽기만 한다 |
| G4 통과 기준 | 사용자가 matobserver API에 직접 제출하고, 결과를 MatNexus에 수동으로 반입한다. 반입 API·MatNexus 측 호출은 이후 과제 |
| 시험 곡선 원천 | MatNexus `/source` 원본. `/curve`는 LTTB 축약이라 쓰지 않는다(§2.1) |
| G4 압축 대상 | 폴리머형 재료만(§2.2) |

| 구분 | 항목 수 | 상태 |
| --- | --- | --- |
| 요청(MatNexus 측 제공·확인) | 6 | G4에 필요한 것은 R2(원본 파일 형식 확인)·R4. R1·R3은 자동 연동 단계에서 필요 |
| 협의(양측 결정) | 7 | D1·D3은 단기안 확정. 나머지는 반입 API 설계 때 |

## 2. 현재 연동 상태

| 방향 | 내용 | 사용 API |
| --- | --- | --- |
| matobserver → MatNexus | 시험 레코드·조건·치수 조회(요청에 `test_run_ids`를 준 경우) | `GET /api/test-runs`, `GET /api/test-runs/{id}`, 치수 조회([api.md §4.5.1](contracts/api.md)) |
| matobserver → MatNexus | 곡선 조회(`test_run_ids` 경로) | `GET /api/test-runs/{id}/curve` — LTTB 축약, 최대 5000점 |
| 인증 | 개인 토큰(PAT) | MatNexus 토큰 발급 API |
| MatNexus → matobserver | 없음 | — |
| 결과 반입 | 없음(수동) | — |

matobserver는 시험 종류(`flexural`, `compression`)·채널·치수 키·조건·카드 블록에 MatNexus 어휘(SI)를 그대로 쓴다. 대응표는 [result.md §7](contracts/result.md), 압축 데이터 매핑은 [testspec.md §13.1](contracts/testspec.md).

### 2.1 곡선 원천: `/source` 원본

- `/curve`의 LTTB 축약은 버킷마다 잡음 극값을 고른다. matobserver의 잡음 추정이 2.4–3.8배 커지고, 그에 따라 초기 기울기 맞춤 창과 마찰 민감도 판정 임계가 함께 어긋난다(설계 검토 2026-12-01).
- 그래서 G4에서는 `test_run_ids` 경로를 쓰지 않는다. `GET /api/test-runs/{id}/source`로 받은 원본 파일의 채널을 SI로 바꿔 요청의 `inline_runs`에 싣는다(형식 [api.md §4.5](contracts/api.md)).
- 원본 행 수가 `matnexus.curve_max_points`(5000) 이하인 run은 `/curve`도 축약되지 않으므로 `test_run_ids` 경로를 써도 된다.
- 미구현: matobserver가 `/source`를 직접 읽는 경로와 원본 → `inline_runs` 변환 도구는 아직 없다. 원본 파일 형식이 장비별로 다른지에 달려 있다(R2).

### 2.2 지원 범위 (압축)

| 재료 | 상태 |
| --- | --- |
| 폴리머형(σy/E ≈ 1.8% 급) | G2-압축 통과(대리모델, 기본 설정). G4 대상 |
| 금속형(σy/E ≈ 0.3% 급) | 지원 범위 밖. 대변형 압축에서 초기 기울기(k₀)가 경고 없이 크게 틀릴 수 있다(하중 잡음 0.5%에서 약 −50%, 설계 검토 실측). 계약 1.7에서 가드·경고를 넣은 뒤 확장 |

형상은 원기둥·육면체(MatNexus 「압축」 치수), 원뿔대·STP는 요청 입력 경로다([api.md §4.4](contracts/api.md), [testspec.md §13.2](contracts/testspec.md)). 굽힘·압축 모두 실제 LS-DYNA 확인(G3)은 아직이다([lsdyna-checklist.md](lsdyna-checklist.md)).

## 3. G4 절차 (단기안, 확정)

MatNexus를 수정하지 않고, matobserver를 다른 호스트에 노출하지 않는다(기본 바인드 127.0.0.1, LS-DYNA PC에서 직접 호출).

| # | 단계 | 근거 |
| --- | --- | --- |
| 1 | MatNexus에서 대상 run을 고르고 `/source` 원본 파일을 받는다. 시편 치수·시험 속도·온도를 함께 적는다 | §2.1 |
| 2 | 원본 채널을 SI(N, m, s)로 바꿔 `inline_runs`를 만든다. MatNexus run ID는 `specimen_ref`나 잡 `name`에 적어 추적할 수 있게 한다 | [api.md §4.5](contracts/api.md) |
| 3 | `POST /v1/calibrations`로 제출한다(서비스 토큰). 압축은 폴리머형 재료만 | [api.md §4.2](contracts/api.md) |
| 4 | `GET /v1/calibrations/{job_id}`로 진행을 본다(폴링, 콜백 없음) | [api.md §4.9, §5](contracts/api.md) |
| 5 | `GET /v1/calibrations/{job_id}/result`와 artifact(LS-DYNA 카드 `.k`, 곡선 비교)를 받는다 | [result.md](contracts/result.md), [api.md §6](contracts/api.md) |
| 6 | MatNexus에 수동으로 등록한다: E, 테이블, 카드. 함께 기록할 것 — `job_id`, `input_hash`, 계약 버전, 유효 범위(εp_valid), 기준 변형률속도, 경고 목록 | [result.md §2, §4](contracts/result.md) |

통과 기준: 실시험 곡선으로 1–5단계가 끝까지 돌고(잡 `succeeded`), 6단계로 결과가 MatNexus에 들어간 것. 수치 기준(F-δ 오차 임계값)은 [plan.md](plan.md)의 성공 기준 항목이며 아직 미결이다.

## 4. MatNexus에 공유할 내용

| 항목 | 요약 | 정본 |
| --- | --- | --- |
| API | 비동기 잡: 파일 업로드, 잡 생성·목록·상태·결과·이력·취소, artifact 다운로드. 상태 `queued → running → succeeded / failed / cancelled`, 폴링 방식 | [api.md §3–§6](contracts/api.md) |
| 스키마 버전 | 응답 `1.6`, 요청 `1.0`–`1.6` 수용. 추가만 하는 MINOR 개정으로 하위 호환 유지 | [api.md §1, §9](contracts/api.md) |
| 결과 | 슬롯별 E·ν·진응력–진소성변형률 테이블(MatNexus 카드 블록 어휘), 유효 범위, 기준 변형률속도, 불확도(하한), 식별성 진단, 잔차, 추적성, 경고 | [result.md](contracts/result.md) |
| 압축 고유 항목 | 마찰 μ 식별 결과, 치수 출처(`dimension_sources`), 축대칭·1/8 대칭 가정 | [result.md §4](contracts/result.md), [testspec.md §13](contracts/testspec.md) |
| ADR 0026(제안) 대응 | `InverseRun`·`EstimatedProperty` 필드 대응표 | [result.md §7.3](contracts/result.md) |
| 파일 | 서버 경로는 노출하지 않고 `artifact_id`로만 제공 | [api.md §6](contracts/api.md) |

## 5. 요청 사항 (MatNexus 측)

| # | 요청 | 이유 | 필요 시점 |
| --- | --- | --- | --- |
| R1 | **서비스 계정 토큰** 발급(읽기: test-runs, curve, source, specimen) | 개인 토큰으로 자동 서비스를 돌리지 않기 위해 | 자동 연동 단계(G4 단기안은 사용자가 직접 원본을 받으므로 불필요) |
| R2 | **`/source` 원본 파일 형식 확인**(장비별 차이, 채널·단위 표기) | 곡선 원천을 `/source`로 확정(§2.1). 형식이 정해져야 원본 → `inline_runs` 변환을 도구로 만들 수 있다 | G4 전 |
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

1. `/source`가 돌려주는 원본 파일 형식은 장비별로 다른가? 파서 프로파일을 matobserver가 재사용할 수 있는가? (R2)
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
