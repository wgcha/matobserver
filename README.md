# matobserver

MatNexus용 재료 역공학(FEMU) 엔진. 시험 하중–변위 곡선에 LS-DYNA 해석을 맞춰 탄성계수와 진응력–진소성변형률 테이블을 식별하고, 솔버 중립 결과와 LS-DYNA 카드를 낸다. 프런트 없이 REST API로만 동작한다.

## 현재 상태

패키지 0.8.0 · 계약 schema 1.8 (2026-12-03)

| 단계 | 내용 | 상태 |
| --- | --- | --- |
| 1차 3점굽힘 | 구현, G2(대리모델 가상 역식별) | 통과 |
| 2차 압축 | 구현(원기둥·육면체, 마찰 μ 식별), G2-압축(기본 설정) | 통과 |
| 계약 1.7 | 실솔버·실데이터 대비: 출력 간격 `region`, `max_slope` 직선성 가드, 잡음 비 R 보정, `lsq` 1.1.0, 선택 목적 Φ, joint 예산 하한, 모드 B plastic 2구간, 연속 실패 차단, 라이선스 대기 분류, MatNexus `/source` 원본 직접 조회. G2 전 항목을 1.7 기본 설정으로 재판정 | 통과(O-48, 원인 분리 미발동) |
| 계약 1.8 | 탄성 직접 산정(`direct` 기본)·모듈러스 종류별 E·카드, 압축 μ 입력 기본(재료 종류별 권장값), MatNexus 채택 탄성률 기록, DB 마이그레이션 1단계(아래 「1.8 변경 요약」) | 구현 완료. G2 재판정(O-49)·femu 비트 재현(O-54)은 독립 판정 진행 중 |
| G3 | 실제 LS-DYNA 실행 확인(사내 Windows PC). (1.8) G3-17 direct joint 게이트·G3-18 압축 마찰 보정식 대조 추가 | 다음 단계 — [docs/lsdyna-checklist.md](docs/lsdyna-checklist.md) |
| G4 | 실시험 곡선 식별, MatNexus 연동(직접 제출 + 수동 반입, G4-1·G4-2·(1.8) G4-3 기본 창) | G3 이후 — [docs/matnexus-integration.md](docs/matnexus-integration.md) |

지원 범위와 알려진 한계:

- 지금까지의 검증은 대리모델(해석식)과 가우시안 잡음 기준이다. 실제 솔버에서의 동작은 G3에서 확인한다.
- **압축은 폴리머형 재료(σy/E ≈ 1.8%)만 검증됐다.** 금속형(σy/E ≈ 0.3%)은 지원 범위 밖이다. 1.7은 초기 기울기 맞춤 구간의 꺾임을 감지해 탐색 영역을 줄이고 경고 `ALIGN_TOE_SEARCH_REDUCED`를 붙인다 — 테이블·J는 기준 안으로 들어오지만 E는 기준 밖이라, 이 경고가 붙은 결과의 E는 쓰지 않는다.
- 1.7 기본값은 1.6과 다른 수치 규칙을 켠다(같은 요청도 결과가 조금 다르다). 1.6 결과 재현 설정은 [deploy.md](docs/contracts/deploy.md) §3.5.
- 1.8 기본값은 탄성 E를 곡선에서 직접 산정하고 압축 μ를 입력으로 받는다 — 같은 모드 A 요청도 1.7과 결과·평가 수가 다르고, μ를 주지 않은 압축 요청은 권장값을 쓰거나 400이 된다. 1.7 결과 재현은 아래 「1.7 재현 키」.
- 시험 곡선은 원본 해상도를 쓴다. MatNexus run을 주면 `/curve`가 축약(행 수 > 5000)일 때 matobserver가 `/source` 원본 파일을 직접 받는다(`source_fetch` 기본 `auto` — 못 받으면 `/curve`로 대체하고 경고). inline 제출은 재표본 없이 원본을 넣는다. 절차는 [docs/matnexus-integration.md](docs/matnexus-integration.md) §3.1.
- 모드 B(다중 슬롯) 테이블 식별은 1.7 plastic 2구간으로 기준을 통과한다(O-28). 남은 xfail 3건은 금속형 균일 5000점·LTTB 경로(범위 밖, 경고 있음)다.
- 결정의 근거와 날짜는 [docs/decisions.md](docs/decisions.md)에 있다.

## 1.8 변경 요약

정본은 계약 문서다([testspec.md §8.9·§13.5](docs/contracts/testspec.md), [api.md §4.6·§4.6.2](docs/contracts/api.md), [result.md §2·§4.14](docs/contracts/result.md), [deploy.md §3.6](docs/contracts/deploy.md)).

| 항목 | 내용 |
| --- | --- |
| 탄성 `direct` 기본 | 모드 A는 탄성계수를 FE 없이 시험 곡선에서 직접 산정하고(압축: 진응력·로그변형률 + 압판 마찰 보정, 굽힘: 비례한도 창 + Timoshenko 전단 보정) plastic 단계부터 FE로 맞춘다. 탄성 전용 FE 평가가 없어 평가 수가 줄고 G2 굽힘 테이블 최대 오차의 여유가 늘었다. 모드 B·원뿔대·STP·신율계·고속 시험, 운동학을 선언하지 않은 솔버는 자동으로 `femu`(1.7 elastic 단계)로 돈다 — 요청에서 `elastic.method: "direct"`를 **명시**했는데 적용 밖이면 400 `ELASTIC_METHOD_UNSUPPORTED`. joint(±2% 재맞춤)는 기본 끔(`engine.elastic_direct.joint`), 켤지는 G3-17이 정한다 |
| 종류별 카드 | E는 모듈러스 종류별(굽힘 `flexural`·압축 `compressive`)로 구하고 각 시험 FE는 자기 종류 E로 돈다(소성은 공동). 결과 `slots[].cards[]`에 종류마다 카드(같은 소성 테이블, E만 다름)와 artifact(`modulus_kind`), 단일 종류 잡은 카드 1개. 1.7 필드 `card_blocks`는 주 카드(요청 첫 시험의 종류). 종류·출처(직접 산정·MatNexus 채택·사용자 지정·FE)별 E는 `metadata.elastic`에 나란히 기록하고 서로 비교·경고하지 않는다 |
| 압축 μ 입력 기본 | 압축 `friction`을 생략하면 식별이 아니라 입력 고정이다: 요청 `friction.value` → 재료 종류별 권장값(플라스틱 0.05·금속 0.3·고무류 0.4 — 윤활하지 않은 시험 기준, 경고 `FRICTION_RECOMMENDED_USED`) → 둘 다 없으면 400 `FRICTION_VALUE_REQUIRED`. 측정한 μ가 있으면 주는 것이 가장 정확하다(권장값이 0.05 틀리면 압축 E 약 1.3% 편향). μ 식별은 선택 기능(`friction.mode: "identify"`) |
| `material_class` | 재료 종류: 요청 슬롯 `material_class`(`polymer`·`metal`·`elastomer`, 확장 가능 enum)가 먼저, 없으면 MatNexus 재료군(`family`) 라벨을 별칭 표로 유도(사내 라벨은 설정 `matnexus.material_class_aliases`). 결과 `metadata.tests[].friction.source`(`fixed_request`·`recommended_<종류>`·`identified`)·`material_class`·`class_source` |
| DB 3 | JobStore `user_version` 2 → 3(`artifacts.modulus_kind` 열). 설치본 `update.bat`은 백업 뒤 자동 적용, 개발 clone은 `scripts\windows\dev_update.bat`이 `matobserver db migrate`를 실행한다(수동이면 `matobserver db migrate`). 0.7.x로 되돌릴 때는 백업 DB를 쓴다 |
| 1.7 재현 키 | 1.7 결과를 다시 만들려면 설정에 `engine.elastic_method: femu`(9번)와 `testspec.compression.friction_default: identify`(10번)를 둔다(1.6 재현은 1.6 키 8개 + 이 2개). 요청 하나만이면 `elastic.method: "femu"`. 0.8.0부터 설정 YAML의 키 중복은 로드 오류다 — 재현 키는 기존 `engine:`·`testspec:` 섹션 안에 넣는다 |
| G3·G4 추가 | G3-17(무잡음 LS-DYNA 가상 시험에서 joint ±2% E와 직접 E 차 ≤ 0.5%면 joint 끔 유지), G3-18(압축 마찰 보정식 대 LS-DYNA, 권장 μ 범위 밖 12점 \|e_β\| ≤ 0.75% — 넘으면 계수 재적합 먼저, 그래도 넘으면 femu 전환 재결정) — 수집 도구 `g3_collect.bat --joint-result … --elastic-friction`. G4-3(실데이터 기본 창) |

## 문서

| 문서 | 내용 |
| --- | --- |
| [docs/plan.md](docs/plan.md) | 계획서 |
| [docs/decisions.md](docs/decisions.md) | 결정 기록 |
| [docs/contracts/](docs/contracts/) | 계약 7종: [api](docs/contracts/api.md), [result](docs/contracts/result.md), [testspec](docs/contracts/testspec.md), [recipe](docs/contracts/recipe.md), [plugins](docs/contracts/plugins.md), [module-boundaries](docs/contracts/module-boundaries.md), [deploy](docs/contracts/deploy.md) |
| [docs/lsdyna-checklist.md](docs/lsdyna-checklist.md) | G3 실행 순서, 붙여 올 것, 실패 유형별 조치 |
| [docs/matnexus-integration.md](docs/matnexus-integration.md) | MatNexus 연동 상태, G4 절차, 요청·협의 사항 |

API 요청·응답 형식, 결과 본문, 설정 키, 설치 절차는 계약 문서가 정본이다. 이 README는 그 내용을 반복하지 않는다.

## 설치 (Windows, LS-DYNA PC)

릴리스의 `matobserver_package.zip`을 풀고 `install.bat`을 실행한다(관리자 권한 불필요, 의존성 포함 — PyPI 접근 불필요). 업데이트는 설치 폴더의 `update.bat`, 되돌리기는 `rollback.bat`. 절차·옵션·종료 코드는 [deploy.md](docs/contracts/deploy.md) §1.

## 개발

```
pip install -e .[dev]                 # gmsh는 시스템 라이브러리 libGLU 필요(Linux)
pytest -m "not lsdyna"                # LS-DYNA 없이 실행 가능한 전체 테스트
matobserver serve                     # REST API
matobserver worker                    # 잡 실행 워커(1개)
matobserver doctor                    # 환경 점검
matobserver recipe add <레시피 폴더>   # 관리자: 지그 레시피 등록
```

- 설정은 `config/matobserver.example.yaml`을 `config/matobserver.yaml`로 복사해 쓴다(git 제외). 다른 경로는 `MATOBSERVER_CONFIG` 환경 변수로 지정한다.
- Windows 개발 clone은 `scripts\windows\dev_update.bat`이 pull·venv·설치·점검을 한 번에 한다([deploy.md](docs/contracts/deploy.md) §1.13).
- 실제 LS-DYNA가 필요한 시험은 `pytest -m lsdyna`로 따로 돌린다. 사내 PC에서의 순서와 수집 도구(`scripts\windows\g3_collect.bat`)는 [docs/lsdyna-checklist.md](docs/lsdyna-checklist.md).
- 저장소는 공개다. 사내 경로·호스트·토큰·배치 스크립트는 커밋하지 않는다(`/site/`와 `config/matobserver.yaml`은 git 제외).
