# matobserver

MatNexus용 재료 역공학(FEMU) 엔진. 시험 하중–변위 곡선에 LS-DYNA 해석을 맞춰 탄성계수와 진응력–진소성변형률 테이블을 식별하고, 솔버 중립 결과와 LS-DYNA 카드를 낸다. 프런트 없이 REST API로만 동작한다.

## 현재 상태

패키지 0.6.0 · 계약 schema 1.6 (2026-12-01)

| 단계 | 내용 | 상태 |
| --- | --- | --- |
| 1차 3점굽힘 | 구현, G2(대리모델 가상 역식별) | 통과 |
| 2차 압축 | 구현(원기둥·육면체, 마찰 μ 식별), G2-압축(기본 설정) | 통과 |
| G3 | 실제 LS-DYNA 실행 확인(사내 Windows PC) | 다음 단계 — [docs/lsdyna-checklist.md](docs/lsdyna-checklist.md) |
| G4 | 실시험 곡선 식별, MatNexus 연동 | G3 이후 — [docs/matnexus-integration.md](docs/matnexus-integration.md) |

지원 범위와 알려진 한계:

- 지금까지의 검증은 대리모델(해석식)과 가우시안 잡음 기준이다. 실제 솔버에서의 동작은 G3에서 확인한다.
- **압축은 폴리머형 재료(σy/E ≈ 1.8%)만 검증됐다.** 금속형(σy/E ≈ 0.3%)은 대변형 압축에서 초기 기울기 맞춤이 경고 없이 틀릴 수 있어 지원 범위 밖이다(계약 1.7에서 가드·경고 후 확장).
- 시험 곡선은 원본 해상도를 쓴다. MatNexus `/curve`는 LTTB 축약이라 잡음 추정이 과대해지므로 G4에서는 `/source` 원본을 쓴다.
- 모드 B(다중 슬롯) 테이블 식별 1건은 알려진 미해결 과제다(strict xfail).
- 결정의 근거와 날짜는 [docs/decisions.md](docs/decisions.md)에 있다.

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
