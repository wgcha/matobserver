schema_version: 1.8 · 상태: 초안(MINOR 1.8 — 탄성 직접 산정(모듈러스 종류별 E·종류별 카드): 완료 기준 O-49–O-58·S-23·B-41–B-45(O-58·B-45 = 압축 μ 입력 기본), 설정 키, G3-17(joint 게이트 판정)·G3-18·G4-3, §11 1.8 신규 항목 소유표. 1.7 항목은 그대로) · 2026-12-02 · 2026-12-03 1.7 확정본(main `dc5ba33`, 12-03 개정·구현 해석 포함) 위로 재기준

# 모듈 경계·구현 소유 계약

근거: plan.md 「작업 분해·위임 계획」(2·3·4·5 병렬, 2와 3의 경계는 메시 .k 규격), 「해석 실행 전략」, 「시스템 구성」, decisions.md 전체. 구현 에이전트 4개(Impl-Mesh, Impl-Solver, Impl-Optim, Impl-Backend)는 이 문서와 나머지 5개 계약만 보고 병렬 구현한다.

(1.4) 2차 압축: 파일 소유 추가(§1), 2D 축대칭 `.k` 규격 활성(§2), 경계 데이터 추가(§4), 완료 기준 M-10–M-15·S-13–S-21·O-22–O-38·B-21–B-33(§5), 설정 키(§6), G3 확인 항목(§8.1), 1.4 신규 항목 소유표(§9).

(1.6) 압축 Verifier 판정(decisions 2026-11-30) 반영: 완료 기준 O-39(정렬 1단계 순서·`max_slope` 창)·O-40(정칙화 s_ref·굽힘 재판정), O-33을 「수치 변경, 재판정」으로, G2-압축 기본 설정 판정(§5.3 주), S-15 공용 접촉 ID 리더, 설정 키(§6), B-10, G3-8 갱신.

(1.7) 설계 검토(decisions 2026-12-01)와 사용자 결정 반영: 완료 기준 O-41(`max_slope` 직선성 가드)·O-42(잡음 비 R)·O-43(출력 간격)·O-44(연속 실패 차단·종료 사유)·O-45(모드 B plastic 2구간, O-28 xfail 해제)·O-46(joint 예산 하한)·O-47(`lsq` 1.1.0)·O-48(G2 전 항목 1.7 재판정, O-23 구성 E 기준 제안), S-22(라이선스 대기 분류), B-36–B-40, 설정 키(§6), 가정 V-17(§8), G3-8 갱신·G3-15·G3-16(§8.1)·G4-1(§8.2), 1.7 신규 항목 소유표(§10). 파일 소유(§1)·경계 데이터(§4)는 바뀌지 않는다(새 타입 필드는 plugins.md). (2026-12-02) Verifier 검토·사용자 결정 반영: O-23·O-24 E 기준 확정(O-48), 선택 목적 Φ 기본 켬과 초과 시 원인 분리 절차(O-48), O-25 (a) 해석 변경 명시, O-41 (d) 정정, O-45·O-46 예산 규칙, MatNexus `/source` 직접 조회(B-40·G4-1).

(1.8) 사용자 결정(decisions 2026-12-02 D1–D5, 탄성 직접 산정 — testspec.md §8.9) 반영: 파일 소유 추가(§1 `engine/elastic_direct.py`, `matnexus/elastic_reference.py`), 경계 데이터 `CalibrationSpec.elastic`(§4.1)·순수 함수(§4.6), 완료 기준 O-49(direct 모드 G2 재판정)·O-50(직접 E 정확도)·O-51–O-52(변환·창·품질)·O-53(편향 민감도 기록)·O-54(femu 비트 재현)·O-55(단계·joint·예산·종류별 E)·O-56(결과)·O-57(종류별 카드 — 사용자 결정 F3), S-23, B-21(1.8)·B-41–B-44, 설정 키(§6), 결정 추적(§7), 가정 V-18(§8), G3-17(direct joint 게이트 — 판정)·G3-18(보정식 실솔버 대조)·G4-3(실데이터 기본 창), §11 1.8 신규 항목 소유표.

## 1. 패키지 레이아웃과 파일 소유

```
matobserver/
├── pyproject.toml                         # Impl-Backend (의존성은 각자 PR로 추가 요청)
├── scripts/windows/                       # Impl-Backend (1.3): install.ps1 (deploy.md §1), tests/ (Pester 스모크); (1.5) update·rollback .ps1/.bat, install.bat, build_package.ps1, dev_update.bat (deploy.md §1.9–§1.13)
├── config/
│   ├── matobserver.example.yaml           # Impl-Backend (전 설정 키 기본값, §6)
│   └── plugins.d/
│       ├── mesh.yaml                      # Impl-Mesh
│       ├── solver.yaml                    # Impl-Solver
│       ├── optim.yaml                     # Impl-Optim (optimizer, material_model, test_spec, surrogate solver)
│       └── (backend 없음)
├── src/matobserver/
│   ├── core/                              # Impl-Backend 소유 — plugins.md §1·§4, testspec.md §3 타입을 그대로 옮김
│   │   ├── types.py                       #   공통 dataclass·Protocol (계약 문서가 원본, 임의 변경 금지)
│   │   ├── units.py                       #   SI ↔ mm·N·s·tonne 변환표
│   │   ├── registry.py                    #   plugins.d 로더·검사
│   │   ├── config.py                      #   설정 로더(§6)
│   │   ├── errors.py                      #   오류·경고 코드 상수(api.md §7, result.md §4.10)
│   │   └── ids.py, hashing.py             #   ULID, 정규화 JSON sha256
│   ├── api/                               # Impl-Backend: FastAPI 앱, 라우트, pydantic 스키마(api.md)
│   ├── jobs/                              # Impl-Backend: JobStore(SQLite), 큐, 워커 루프, 상태 머신, 취소
│   ├── artifacts/                         # Impl-Backend: artifact 등록·다운로드
│   ├── recipes/                           # Impl-Backend: 매니페스트 파싱·정적 검사(recipe.md §7.1)·저장소·해시·상태
│   ├── matnexus/                          # Impl-Backend: MatNexus 클라이언트, RunRecord 정규화, (1.7) source.py, (1.8) elastic_reference.py(채택 처리 결과·선언 물성 조회, api.md §4.5.3)
│   ├── validation/                        # Impl-Backend: 잡 생성 검증 파이프라인(api.md §4.7 순서), 플러그인 validate 호출
│   ├── cli.py                             # Impl-Backend: `matobserver serve|worker|recipe|start|stop|status|doctor|db migrate` (1.3, deploy.md §2)
│   ├── engine/                            # Impl-Optim: 식별 엔진(단계·θ 조립·목적함수·정렬·케이스·식별성·불확도·결과 조립)
│   │   ├── run.py                         #   run_calibration() 진입점(§4.1)
│   │   ├── roundtrip.py                   #   1요소 왕복 검사(result.md §4.9, §4.6)
│   │   ├── explicit_check.py              #   explicit 재현 검사(testspec.md §8.1, result.md §4.12)
│   │   ├── friction_check.py              #   (1.4) μ 민감도 체크 phase(testspec.md §8.4)
│   │   ├── elastic_direct.py              #   (1.8) 탄성 직접 산정 순수 모듈: 창 규칙·회귀·품질 지표·결합·joint E 범위(testspec.md §8.9). I/O·레지스트리 의존 없음
│   │   ├── alignment.py                   #   testspec.md §5
│   │   ├── objective.py                   #   testspec.md §8
│   │   ├── identifiability.py             #   testspec.md §9
│   │   └── result.py                      #   result.md 조립
│   ├── optimizers/                        # Impl-Optim: bo, lsq, random
│   ├── materials/                         # Impl-Optim: mat001, mat024_coeff, mat024_table
│   ├── testspecs/                         # Impl-Optim: bending, (1.4) compression
│   ├── solvers/
│   │   ├── surrogate/                     # Impl-Optim: surrogate_beam (계약 테스트 기준 구현, G2용), (1.4) surrogate_compression(compression.py — beam.py 재사용 허용)
│   │   └── lsdyna/                        # Impl-Solver: 어댑터, 배치 실행, 종료 판정, binout 추출
│   ├── deck/                              # Impl-Solver: 덱 조립(mo_*.k 생성), 재료 키워드 writer, .k 리더
│   ├── verify/                            # Impl-Solver: 레시피 dry-run 검사(recipe.md §7.2)
│   └── mesh/                              # Impl-Mesh: box, layered_box, stp(gmsh), jig.bending3p_rollers, 품질·대칭·.k writer
│                                          #   (1.4) axisym.py(cylinder·frustum, quad4_axisym), box 압축 배치·eighth, jig.compression_platens(3D·2D)
└── tests/
    ├── contract/                          # 타입별 파일 소유 = 그 플러그인 소유자. 공통 픽스처 conftest는 Impl-Backend
    │   ├── test_optimizer_contract.py     # Impl-Optim
    │   ├── test_material_contract.py      # Impl-Optim
    │   ├── test_testspec_contract.py      # Impl-Optim
    │   ├── test_solver_contract.py        # Impl-Solver (surrogate_beam 파라미터화 케이스는 Impl-Optim 구현으로 통과해야 함)
    │   └── test_mesher_contract.py        # Impl-Mesh
    ├── unit/<package>/                    # 패키지 소유자
    ├── api/                               # Impl-Backend
    ├── integration/                       # Verifier (G3)
    └── fixtures/                          # 소유자별 하위 폴더: fixtures/{mesh,solver,optim,backend}/
                                           #   MatNexus 자산 사본(dp600-1elem-lsdyna.k, flexural run JSON)은 fixtures/shared/ (Impl-Backend)
                                           #   (1.4) compression run JSON(원기둥·육면체, 부호 음수 기록 1건 포함), v1.352 SpecimenSizesOut·
                                           #   instrument-dimensions·curve_origin 응답 사본도 fixtures/shared/ (Impl-Backend)
```

| 규칙 | 내용 |
| --- | --- |
| 소유 | 표의 소유자만 해당 디렉터리를 쓴다. 다른 소유 디렉터리 변경이 필요하면 소유자에게 요청 |
| `core/` | Impl-Backend가 **첫 커밋**으로 계약 문서의 타입을 그대로 옮긴다. 다른 에이전트는 그 전까지 같은 정의를 `tests/` 안 임시 스텁으로 쓰고 병합 시 제거. 타입 변경은 계약 개정(schema_version MINOR)으로만 |
| 의존 방향 | `api`/`jobs` → `engine` → (`core`의 Protocol) ← 플러그인들. 엔진은 플러그인 구현 모듈을 import하지 않고 `core.registry`로만 얻는다. 플러그인끼리 서로 import 금지(예외: `deck`의 .k 리더를 `verify`가 사용 — 같은 소유자; (1.4) `solvers/surrogate/compression.py`가 같은 패키지 `beam.py`의 해석 함수를 사용 — 같은 소유자 Impl-Optim). `verify` → `engine.alignment`·`engine.objective`(순수 함수만, §4.6·B-7) 허용, `engine` → `verify` 금지 |
| 외부 라이브러리 | 메시: gmsh(파이썬 API). 최적화: 자유(scikit-learn GP, BoTorch 등)이되 결정성(O4) 보장. binout 읽기: 자유(예: lasso-python). 버전 고정은 pyproject |

## 2. 메시 파일(.k include) 규격 — Impl-Mesh ↔ Impl-Solver 경계

GeometryMesher가 쓰고 덱 조립기가 `mo_specimen.k`(시편)·`mo_jig.k`(지그)로 그대로 복사한다.

| 항목 | 시편 `mo_specimen.k` | 지그 `mo_jig.k` |
| --- | --- | --- |
| 단위 | mm, (힘·질량은 미기재) | 같음 |
| 인코딩 | ASCII, LF, 첫 줄 `*KEYWORD`, 끝 `*END` | 같음 |
| 머리 주석 | `$ matobserver mesh` + `$ generator=<name> version=<v> topology=<t> target_size_mm=<h> units=mm-N-s-tonne` + `$ input_sha256=<입력 spec 정규화 해시>` | 같음 |
| 허용 키워드 | `*NODE`, `*ELEMENT_SOLID`(hex8·tet4·tet10 공통, 아래 형식), `*SET_NODE_LIST`(+`_TITLE`), `*SET_PART_LIST`. **(1.4 활성)** 2D 축대칭 `quad4_axisym`용 `*ELEMENT_SHELL`(아래 §2.1, 대응 `*SECTION_SHELL`은 여전히 슬롯 파일 소관). 한 파일에 `*ELEMENT_SOLID`와 `*ELEMENT_SHELL` 혼용 금지 | `*NODE`, `*ELEMENT_SHELL`, `*PART`, `*SECTION_SHELL`, `*MAT_RIGID`, `*SET_NODE_LIST` |
| 금지 | `*PART`, `*SECTION_*`, `*MAT_*`, `*INCLUDE`, `*PARAMETER`, 경계조건·접촉, `*ELEMENT_SOLID_TET4TOTET10`(변환 옵션 금지 — 10절점은 메셔가 직접 씀) | `*INCLUDE`, `*PARAMETER`, 경계조건·접촉(접촉은 레시피 덱) |
| 형식 | 고정 폭 표준 형식. `*NODE`: NID i8, X·Y·Z e16.9, TC·RC i8 (한 줄 80칸) | `*ELEMENT_SHELL`: EID·PID·N1..N4 i8 한 줄 |
| `*ELEMENT_SOLID` 줄 배치 | 키워드는 옵션 없는 `*ELEMENT_SOLID` 하나, **요소당 2줄 형식**: 1줄 = EID i8, PID i8 (16칸) / 2줄 = 절점 i8 × 최대 10칸. hex8: N1..N8 (8칸). tet4: N1 N2 N3 N4 N4 N4 N4 N4 (8칸, 축퇴, ELFORM 10/13). tet10: N1..N10 (10칸, 80칸 꽉 참; N1–N4 꼭짓점, N5=1-2, N6=2-3, N7=3-1, N8=1-4, N9=2-4, N10=3-4 중간절점; ELFORM 16/17). 한 파일 안에서 형식 혼용 금지 | — |
| 지그 강체 재료 | — | `*MAT_RIGID` RO = `mesh.jig.rigid_density_kg_m3`(7850) → tonne/mm³, E = `mesh.jig.rigid_E_pa`(2.1e11) → MPa, PR = `mesh.jig.rigid_poisson`(0.3); 매니페스트 `jig.rigid`가 있으면 그 값. 주석: E는 페널티 접촉 강성 계산에 쓰이므로 실제 지그 재질값을 쓴다(recipe.md §4.5) |
| 요소 PID | `GeometrySpec.region_part_ids`의 값 | 매니페스트 `jig.part_ids` |
| ID 범위 | 노드·요소 1–4,999,999(매니페스트 `specimen.id_ranges`) | 5,000,000–5,999,999(`jig.id_ranges`) |
| 세트 | 대칭면 `*SET_NODE_LIST` id = 매니페스트 `specimen.node_sets.sym_x0/sym_y0`((1.4) `sym_z0`, 축대칭 `axis`); 참조점 세트는 `MeshResult.node_sets`에 보고(ID는 4,900,001부터, (1.4) node_set 참조점 `outer_surface` 포함); 시편 전체 `*SET_PART_LIST` id = `specimen.part_set_id` | `indenter_ref` 등 참조 노드는 강체 파트 소속 노드((1.4) `platen_top_ref`, `platen_bottom_ref`) |
| 좌표 | [recipe.md §4.3](recipe.md) 배치 규약 | 같음, 롤러 축은 y |
| 대칭 | quarter: x≥0, y≥0. 대칭면 노드 좌표 정확히 0. (1.4) eighth: x≥0, y≥0, z≥0(z0 = 높이 중앙면). axisym: x≥0, z = 0 | 대칭 영역만 생성. (1.4) eighth는 상판만 |
| 결정성 | 같은 입력 → 바이트 동일 | 같음 |

### 2.1 (1.4) 2D 축대칭 메시 규격 (`topology = quad4_axisym`)

| 항목 | 시편 `mo_specimen.k` | 지그 `mo_jig.k`(축대칭) |
| --- | --- | --- |
| 요소 키워드 | `*ELEMENT_SHELL` 하나(옵션 없음), **요소당 1줄**: EID i8, PID i8, N1–N4 i8(48칸). 사각형만(삼각형 축퇴 N3 = N4는 1.4에서 쓰지 않음) | 같음(`*PART`·`*SECTION_SHELL`·`*MAT_RIGID` 포함) |
| 좌표계 | x = 반경 r ≥ 0, y = 축(LS-DYNA 2D 축대칭의 대칭축), **z = 0 정확히**. 축 위 노드는 x = 0 정확히 | 같음 |
| 절점 순서 | x–y 평면에서 **반시계**(부호 있는 면적 > 0). 시계 방향 요소는 writer 오류 | 같음 |
| 섹션 | 시편 슬롯 `*SECTION_SHELL`은 `mo_mat_<slot>.k`(어댑터): ELFORM 15 기본·14 허용(G3-1), 두께 칸 1.0 mm(G3-5) | 지그 `*SECTION_SHELL` ELFORM = 시편 ELFORM(JigSpec 값), 두께 칸 1.0 mm |
| 노드 세트 | `axis`(x = 0 노드 전부) id = `specimen.node_sets.axis` — 레시피 덱 `*BOUNDARY_SPC_SET` DOFX = 1. 참조 세트 `outer_surface` | 참조 노드 = 강체 파트 노드 |
| 체적 | `MeshResult.volume_m3` = 2π∫r dA(회전체 전체) | — |
| 머리 주석 | 1.3 머리 주석 + `topology=quad4_axisym` + `$ axisym_axis=y` | 같음 |
| 금지 | 1.3 금지 목록 그대로 + `*ELEMENT_SOLID` | 1.3 그대로 |

주: 2D 형식은 LS-DYNA R12+ 매뉴얼 Vol I `*ELEMENT_SHELL`(EID·PID·N1–N4 한 줄)과 `*SECTION_SHELL` ELFORM 14/15(y축 대칭) 기준이다. Impl-Mesh는 `tests/fixtures/mesh/specimen_axisym_quad.k`, `jig_axisym.k`(원기둥 h/D = 1)를 두고, Impl-Solver는 S-16에서 실제 실행(정상 종료·음 면적 없음)으로 확인한다. 다르면 MINOR 개정.

주: 위 tet10 2줄 형식·절점 순서는 LS-DYNA R12+ 매뉴얼 Vol I `*ELEMENT_SOLID` 기준으로 고정한다. Impl-Mesh는 `tests/fixtures/mesh/`에 hex8·tet4·tet10 샘플을 두고, Impl-Solver는 S-6에서 tet10 샘플 덱을 실제 실행(정상 종료·음 체적 없음)으로 확인한다. 실행 결과 형식이 다르면 계약 개정(MINOR)으로 고친다.

## 3. 단위계

| 영역 | 단위 | 근거 |
| --- | --- | --- |
| API·MatNexus·Python 객체(엔진·플러그인 인터페이스·결과) | **SI 고정**(m, N, Pa, s, kg/m³) | MatNexus 정본 SI, 결과 `value_si` 일치 |
| LS-DYNA 파일(.k: 메시·덱·재료 카드·mo_params) | **mm·N·s·tonne 고정**(응력 MPa, 밀도 tonne/mm³) | plan 「해석 단위계(mm·N·MPa·s) 변환은 이 SW가 한다」, 매니페스트 `unit_system` |
| 변환 위치 | 파일 writer·reader 안에서만: Impl-Mesh(.k 좌표), Impl-Solver(덱·재료·추출 결과 SI 환산) | 경계에서 단위 혼동 방지 |
| 변환표 | `core/units.py`: length 1e3, stress 1e-6, density 1e-12, velocity 1e3, force 1, time 1, compliance(m/N→mm/N) 1e3 | |

설정으로 바꾸지 않는다(1.0). 다른 단위계 레시피는 MAJOR 변경.

## 4. 모듈 간 경계 데이터

### 4.1 Backend → Engine (Impl-Backend ↔ Impl-Optim)

```python
@dataclass(frozen=True)
class CalibrationSpec:                 # 검증·정규화 완료된 요청 (api.md §4.2 + 해석된 기본값)
    job_id: str
    schema_version: str
    tests: tuple[ResolvedTest, ...]    # test_key, test_type, recipe(ResolvedRecipe), geometry(GeometrySpec 원형 dict),
                                       # runs(RunRecord...), displacement_channel, recipe_params_si, user_window, weight
                                       # (1.4) + friction(해석값: 시험별 > 최상위 > TestSpec 기본, share_with 포함),
                                       #       extensometer, region_weights, geometry.kind 확정값(auto 해석 후)·kind_requested
                                       #       run_scalars는 Backend가 RunRecord.scalars에 넣는다(ResolvedTest에 따로 두지 않음)
    materials: ResolvedMaterials       # mode, slots(SlotInput + 병합 옵션 + reference NeutralMaterial)
    optimizer: tuple[str, Mapping]     # 탄소성 단계
    elastic_optimizer: tuple[str, Mapping]
    solver: tuple[str, Mapping]
    friction: Mapping[str, Any]
    budget: Mapping[str, float]
    seed: int
    request_hash: str
    plasticity_mode: str | None = None          # (1.1) 요청 plasticity_mode(해석값). None이면 아래 우선순위
    explicit_check: Mapping[str, Any] | None = None  # (1.1) 요청 explicit_check(해석값, api.md §4.6.1)
    elastic: Mapping[str, Any] | None = None  # (1.8) 해석된 요청 elastic(api.md §4.6.2): {method, window, user_window, source, adopted}. None = 설정 기본

@dataclass(frozen=True)
class ResolvedRecipe:
    recipe_ref: str
    content_hash: str
    store_dir: Path                    # 읽기 전용. recipes.store_dir/<recipe_id>/<version>/<verification_id>/ 중 active 시도 폴더(recipe.md §2)
    manifest: Mapping[str, Any]

class EngineServices(Protocol):
    registry: Registry                 # core.registry
    config: Config
    owner_kind: Literal["job", "recipe_verification"]
    owner_id: str                                          # job_id 또는 verification_id
    def workdir(self, *parts: str) -> Path: ...           # job: paths.work_dir/{job_id}/... / recipe_verification: paths.work_dir/_recipes/{verification_id}/... 생성·반환
    def add_artifact(self, path: Path, kind: str, *, slot: str | None = None,
                     test_key: str | None = None,
                     modulus_kind: str | None = None) -> str: ...   # artifact_id. (1.8) modulus_kind: 종류별 카드 artifact(result.md §6), 그 밖 None
    def record_eval(self, item: Mapping[str, Any]) -> None: ...  # api.md HistoryItem 형
    def progress(self, stage: str, **fields: Any) -> None: ...   # JobStatus.progress 갱신
    cancel: CancelToken
    job_options: Mapping[str, Any]     # (1.1) Backend 통로: {"plasticity_mode", "explicit_check"} (1.0 구현 호환)

def run_calibration(spec: CalibrationSpec, services: EngineServices) -> Mapping[str, Any]: ...
    # 반환: result.md §1 본문(artifacts 포함). 예외 EngineFailure(code)는 api.md §7.3 코드
```

잡 생성 시 검증(api.md §4.7 ⑤⑥⑩)에 필요한 엔진 기능은 순수 함수로 노출: `engine.preflight(spec_draft, services) -> list[Issue]`(곡선 정렬 1–5단계 시험측, 식별성 사전 점검). Backend의 `validation/`이 호출한다.

(1.4) Backend 검증 순서 보강: ⑤ 시험 데이터 매핑 직후 `TestSpec.resolve_geometry_kind()`로 `kind: auto`를 확정하고(⑦ 형상 검사는 확정 kind로), ⑨ 조합 호환에 레시피 모델 차원 ↔ 솔버 `model_dimensions`(`SOLVER_MODEL_UNSUPPORTED`), 슬롯 재료군 ↔ 솔버 `material_families`(`MATERIAL_FAMILY_UNSUPPORTED`), 마찰 해석(시험별 > 최상위, `FRICTION_SHARE_INVALID`·`FRICTION_IDENTIFY_UNSUPPORTED`)을 넣는다. 모드 B 탄소성 규칙(`MODE_B_PLASTIC_SLOTS_EXCEEDED`, 소성 슬롯 사전 점검)은 ④·⑩.

(1.1) 엔진의 잡 옵션 읽기 우선순위: **`CalibrationSpec` 필드 → `services.job_options[key]` → 설정**(`engine.default_plasticity_mode`, `verify.explicit_check.*`). 값이 None이면 다음 단계로 넘어간다. 현재 Backend는 `job_options`로 넘기고 엔진은 세 곳을 모두 읽는다. Backend는 1.1부터 spec 필드도 채운다(둘이 다르면 spec 우선).

(1.1) 취소: 엔진은 `CancelToken.is_set()`을 평가 사이·해석 폴링 중에 확인하고 `CalibrationCancelled`(`matobserver.engine`에서 export, `core.errors.MatObserverError` 하위)를 던진다. `EngineFailure`가 아니므로 실행 오류 코드(api.md §7.3)가 없다. Backend 처리 규칙은 [api.md §4.12](api.md)(상태 `cancelled`, 결과 미저장, history·등록 artifact 보존).

### 4.2 Backend → 레시피 검증 (Impl-Backend ↔ Impl-Solver)

```python
def verify_recipe(recipe: ResolvedRecipe, services: EngineServices, strict: bool) -> Mapping[str, Any]: ...
    # 반환: recipe.md §7.3 VerificationReport. 정적 검사(§7.1)는 Backend recipes/가 먼저 수행.
    # 메시는 registry의 GeometryMesher로 직접 생성(Impl-Solver가 호출만), TestSpec은 registry로 얻는다.
```

### 4.3 Engine → Mesh (Impl-Optim ↔ Impl-Mesh)

`GeometryMesher.mesh(GeometrySpec, MeshOptions, out_dir) → MeshResult`, 지그 `→ JigResult` ([plugins.md §4.4](plugins.md)). 엔진은 매니페스트에서 `MeshOptions`를 만든다: topology(형상이 stp면 `specimen.element.stp_topology`), target_size, min_elems, `mesh.max_elements`, symmetry(stp면 none), ID 범위, 세트 ID. 케이스당 1회.

(1.4) 압축: `GeometrySpec.dimensions` = `TestSpec.geometry_dimensions()` 반환값, topology `quad4_axisym`(축대칭 레시피)·`hex8`(3D), symmetry = 매니페스트 `symmetry.type`(`eighth`·`axisym` 포함), `node_set_ids`에 `sym_z0`·`axis`, 참조점 = `TestSpec.reference_points(manifest, test_input)`(node_set 종류 포함). 지그 `JigSpec(generator="jig.compression_platens", params_si={"platen_size": ...}, ...)` — 축대칭이면 엔진이 `params_si["section_elform"]`에 시편 슬롯 ELFORM을 넣는다.

### 4.4 Engine → Solver (Impl-Optim ↔ Impl-Solver)

`SolverAdapter.prepare(SimulationCase, {slot: NeutralMaterial}, workdir) → run → extract` ([plugins.md §4.2](plugins.md)). 엔진 책임: `SimulationCase` 구성(파라미터 값 결정, mo_* SI 값, OutputRequest, SlotBinding). 어댑터 책임: 예약 include 파일 생성(recipe.md §3.1), 단위 변환, 실행, 종료 판정, SI 추출.

### 4.5 작업 폴더 레이아웃

```
{paths.work_dir}/{job_id}/
├── inputs/            request.json, runs/{run_id}.json(정규화 RunRecord), stp/{file_id}.stp  — Backend
├── cases/{case_id}/   mesh/specimen.k, mesh/jig.k, mesh/result.json                        — Engine(호출)·Mesh(쓰기)
├── evals/{eval_index:05d}/{case_id}/   덱·mo_*.k·binout·d3hsp·messag(·d3plot)              — Solver
│                      (1.4) friction_check 평가도 같은 규칙(eval_index 연속, 그 시험 케이스만)
├── best/{case_id}/    최적점 실행 폴더 사본                                                  — Engine
├── roundtrip/{slot}/  1요소 왕복                                                           — Solver
├── explicit_check/{case_id}/   explicit 재현 검사 실행 폴더                                  — Solver
└── artifacts/         다운로드 대상 파일                                                    — Backend 등록
```

산출물 위치는 **`{paths.work_dir}/{job_id}/artifacts/` 하나**다(별도 `paths.artifact_dir` 없음). 레시피 검증 산출물은 `{paths.work_dir}/_recipes/{verification_id}/artifacts/`.

삭제는 이 폴더 내부에서만(`cleanup`, `solver.keep_d3plot: best|all|none`). 레시피 저장소·입력 파일은 읽기 전용.

### 4.6 검증 함수 계약 (왕복 검사·기대 곡선 비교)

| 함수 | 시그니처 | 소유 | 호출자 | 의존 방향 |
| --- | --- | --- | --- | --- |
| 1요소 단축 실행 | `SolverAdapter.single_element_uniaxial(material: NeutralMaterial, strain_max: float, workdir: Path, timeout_s: float) -> CurveData` | Impl-Solver(`lsdyna`), Impl-Optim(`surrogate_beam`: 해석적 반환) | 엔진 | 엔진 → Protocol |
| 왕복 검사 | `engine.roundtrip.check(slot: str, material: NeutralMaterial, adapter: SolverAdapter, workdir: Path, strain_max: float, tol: float) -> Mapping[str, Any]` (반환 = result.md §4.9 `per_slot` 원소) | Impl-Optim(`engine/roundtrip.py`) | `engine.run` finalize 단계 | 엔진 → Protocol. `verify/`를 import하지 않음 |
| explicit 재현 검사 | `engine.explicit_check.run(case: SimulationCase, materials: Mapping[str, NeutralMaterial], implicit_best: Extracted, exp: Sequence[TestData], adapter: SolverAdapter, overrides: RunOverrides, workdir: Path, cfg: Config) -> Mapping[str, Any]` (반환 = result.md §4.12 `per_case` 원소). 내부에서 `adapter.prepare(..., mode="explicit", overrides=...)` → `run` → `extract`, 지표는 `align_pair`·`curve_error` | Impl-Optim(`engine/explicit_check.py`), 어댑터 쪽 `RunOverrides` 처리는 Impl-Solver | `engine.run` finalize 단계, 왕복 검사 이후 | 엔진 → Protocol |
| 곡선 정렬 | `engine.alignment.align_pair(exp: CurveData, sim: CurveData, response: ResponseDef, cfg: Config, *, compliance_m_per_n: float \| None = None) -> AlignedPair` (`AlignedPair`: 격자 x, f_exp, f_sim, region 라벨, shortfall) | Impl-Optim | 엔진, `verify/` | `verify` → `engine`(순수 함수만). 역방향 금지 |
| 곡선 오차 | `engine.objective.curve_error(pair: AlignedPair, region_weights: Mapping[str, float], cfg: Config) -> float` | Impl-Optim | 엔진, `verify/` | 같음 |
| (1.4) 스칼라 오차 | `engine.objective.scalar_error(s_sim: float, s_exp: float, cfg: Config, *, baseline: float \| None = None) -> float` (testspec.md §8 스칼라 식) | Impl-Optim | 엔진 | 순수 함수 |
| (1.4) μ 민감도 체크 | `engine.friction_check.run(test_key: str, cases: Sequence[SimulationCase], materials: Mapping[str, NeutralMaterial], exp: Sequence[TestData], adapter: SolverAdapter, cfg: Config, services: EngineServices) -> Mapping[str, Any]` (반환 = result.md §4.1 `friction.check`) | Impl-Optim | `engine.run` (elastic 직후) | 엔진 → Protocol |
| 레시피 기대 곡선 검사 | `verify.recipe_checks.check_reference_curve(curve: CurveData, reference_csv: Path, response: ResponseDef, cfg: Config) -> Mapping[str, Any]` (반환 = recipe.md §7.3 `checks[]` 원소, code `VERIFY_REFERENCE_CURVE`) | Impl-Solver | `verify_recipe` | `verify` → `engine.alignment`/`engine.objective` |
| (1.8) 탄성 직접 산정 | `engine.elastic_direct.window_points(rule, eps, sig, fit, cfg) -> np.ndarray[bool]`, `fit_line(eps, sig) -> LineFit`(E_app, c, SE, n, ρ_E), `prop_limit(...)`, `combine(per_test, cfg) -> Combined`, `joint_bounds(...)` (testspec.md §8.9.3·§8.9.6·§8.9.8·§8.9.9·§8.9.11) | Impl-Optim(`engine/elastic_direct.py`) | `engine.run`(`elastic_direct` 상, femu 대조) | 순수 함수 — TestSpec 변환(plugins.md §4.5.1)은 엔진이 불러 결과 배열만 넘긴다 |

`engine.alignment`·`engine.objective`는 I/O·레지스트리 의존이 없는 순수 모듈로 유지한다(Impl-Solver가 import해도 순환이 생기지 않게). (1.8) `engine.elastic_direct`도 같다.

## 5. 에이전트별 완료 기준 테스트

### 5.1 Impl-Mesh

| # | 테스트 | 기준 |
| --- | --- | --- |
| M-1 | 계약 테스트 G1–G12 (`box`, `layered_box`, `stp`, `jig.bending3p_rollers`) | 전부 통과 |
| M-2 | box quarter/half/none 체적·노드 세트 | G1·G7 |
| M-3 | layered_box 2·3층, `stack_axis` z·y | G11, 레이어 PID |
| M-4 | STP 픽스처 3종(단일 바디 육면체, 필렛 있는 블록, 2바디) tet10/tet4 | 체적 오차 ≤1%, 품질, 바디→PID |
| M-5 | 잘못된 STP(손상 파일, 얇은 부위) | `validate`가 `STP_UNREADABLE`/`STP_CHECK_FAILED` Issue |
| M-6 | `max_elements` 초과 조대화 | G10 |
| M-7 | 지그 롤러: span·R 변화 시 위치·초기 간격 0, `indenter_ref`·`support_top` 존재, *MAT_RIGID E·ν·ρ가 `mesh.jig.*`(또는 매니페스트 `jig.rigid`) 값 | 해석적 위치와 ≤1e-9 m |
| M-8 | §2 규격 준수 — Impl-Solver `.k` 리더로 재파싱(리더 미완성 시 자체 고정 폭 파서 + 샘플 공유) | 성공 |
| M-9 | (1.1) 계약 G12: 품질 임계 미달 → `MESH_QUALITY_LOW` 경고, 뒤집힘 → 실패 | 통과 |
| M-10 | (1.4) 계약 G13–G17(`cylinder`, `frustum`, `box` 압축 배치, `jig.compression_platens`, `outer_surface`) | 전부 통과 |
| M-11 | (1.4) §2.1 규격 준수: 축대칭 시편·지그 샘플(`tests/fixtures/mesh/specimen_axisym_quad.k`, `jig_axisym.k`)을 Impl-Solver `.k` 리더로 재파싱, 반시계·z = 0·`axis` 세트 | 성공 |
| M-12 | (1.4) 원기둥 h/D ∈ {0.5, 1, 2}, 원뿔대 반각 {5°, 30°}: 체적(회전체 해석값) ≤ `mesh.volume_rel_tol_parametric`, 반경·높이 요소 수 ≥ `min_elems_through_thickness`, 종횡비 ≤ `mesh.max_aspect_ratio` | 통과 |
| M-13 | (1.4) box 압축 eighth·quarter·none, layered_box 압축(stack z·y): 체적·`sym_z0` 세트·층 PID·계면 공유 | 통과 |
| M-14 | (1.4) 압판 위치: 시편 윗면·바닥과 간격 0(≤1e-9 m), eighth 하판 없음, 축대칭 지그 ELFORM = JigSpec 값, *MAT_RIGID 값 | 통과 |
| M-15 | (1.4) 1.3 회귀: 굽힘 box·layered_box·stp·`jig.bending3p_rollers` 출력이 1.3과 바이트 동일 | 통과 |

### 5.2 Impl-Solver

| # | 테스트 | 기준 |
| --- | --- | --- |
| S-1 | 계약 테스트 S1–S13 (`lsdyna`: 실행 없는 단위는 가짜 배치 스크립트로, 실행 필요 항목은 `@pytest.mark.lsdyna`) | 전부 통과 |
| S-2 | 덱 조립: 픽스처 레시피(parametric·fixed 각 1)에서 예약 include 6종 생성, *PARAMETER 값 환산 | 기대 텍스트와 일치 |
| S-3 | 재료 writer 왕복: MatNexus `dp600-1elem-lsdyna.k` 사본의 *MAT_024 값 재현 | 상대오차 ≤1e-6 |
| S-4 | 종료 판정: Normal/Error termination, 라이선스 오류 로그 픽스처 | 상태 정확 |
| S-5 | binout 추출: 기준 binout 픽스처에서 RCFORC·NODOUT 곡선, 부호·대칭 배율·SI | 기준 CSV와 ≤1e-9 |
| S-6 | 3점굽힘 샘플 덱 실제 실행(LS-DYNA 있는 환경), implicit 정상 종료, F-δ 추출 | 보 이론 초기 기울기와 ≤5% |
| S-7 | implicit 실패 모사 → explicit fallback | `fallback_used=True` |
| S-8 | 레시피 dry-run 검사 각 코드(recipe.md §7.2) PASS/FAIL 픽스처 | 판정 일치 |
| S-9 | `single_element_uniaxial`(계약 S11) 및 `check_reference_curve`(§4.6) | 입력 테이블 ≤1% 재현, 기대 곡선 판정 일치 |
| S-10 | implicit 제어 `&mo_dtmax` 반영, keep 매핑표대로 정리 | 생성 덱·남은 파일 일치 |
| S-11 | 계약 S12(`RunOverrides`): ELFORM 1 + IHQ 6 덱 생성, 질량 스케일링 제어 → `IncompatibleOverride`, 샘플 굽힘 덱 explicit 실행 KE/IE 기록 | 통과 |
| S-12 | (1.1) 계약 S13 `render_card`(lsdyna): 절단·외삽 반영 NeutralMaterial → 카드 재파싱 일치, MatNexus dp600 1요소 덱 *MAT_024와 필드 배치 일치 | 통과 |
| S-13 | (1.4) 계약 S14–S17(`lsdyna`): 축대칭 섹션·hourglass, 대칭 배율(`disp_scale`·축대칭 `force_scale`), `nodout_radial_max`(기준 binout 픽스처), 비-J2 family 거절 | 통과 |
| S-14 | (1.4) 덱 조립: 압축 픽스처 레시피(축대칭 cylinder, 3D eighth box) — `mo_mat_<slot>.k`의 `*SECTION_SHELL` ELFORM 15·두께 1.0, `mo_params.k`의 `fric`·`mo_*`, `mo_output.k`에 `outer_surface` 노드 이력 | 기대 텍스트와 일치 |
| S-15 | (1.4) `.k` 리더: 2D `*ELEMENT_SHELL` 시편·지그, `*CONTACT_2D_AUTOMATIC_SURFACE_TO_SURFACE`(ID 표기 두 방식) 인식 — `verify/`·`recipes/` 정적 검사가 같은 리더 사용. (1.6 명시) 접촉 ID는 공용 리더 `deck.kfile.contact_ids`(접미 없음·`_ID`·`_TITLE`, 2D·3D) 하나로 읽는다: dry-run(`verify/`)과 정적 검사 `recipes/static_check`(`RECIPE_RESPONSE_ID_MISSING`)가 모두 이 함수를 쓰고, `recipes/kdeck.py` 등에 접촉 ID 판독을 따로 두지 않는다(38f3eca) | 통과 |
| S-16 | (1.4, `@pytest.mark.lsdyna`) 축대칭 원기둥 샘플 덱(h/D = 1) implicit 정상 종료, F-δ 초기 기울기가 E·A₀/h₀와 ≤3%(무마찰 μ = 0), 같은 재료 3D eighth box와 ELFORM 14·15 비교 기록(G3-1·G3-2·G3-3·G3-4·G3-5 근거 데이터) | 정상 종료·기울기 기준. 비교값은 기록 |
| S-17 | (1.4, `@pytest.mark.lsdyna`) 3D eighth box 샘플 덱: 초기 기울기 E·W·T/h₀와 ≤3%, μ = 0.1 소성 하중이 같은 시편 quarter 전 높이 모델과 ≤1%(G3-11 근거) | 통과·기록 |
| S-18 | (1.4) `verify_recipe` 압축: `VERIFY_UNITS` 압축식(cylinder·box·frustum), 축대칭 `force_scale` 1 vs 2π 오선언 픽스처가 FAIL | 판정 일치 |
| S-19 | (1.4) 축대칭 케이스에 `RunOverrides`(explicit 검사)가 들어오면 `IncompatibleOverride`(엔진은 사전에 skip하므로 방어 경로) | 통과 |
| S-21 | (1.4) 계약 S18: 대칭 배율 출처 = 메시 symmetry(1.3 굽힘 quarter 레시피 + stp 픽스처에서 배율 1), `field_percentile` 추출(3D·축대칭 d3plot 픽스처) | 통과 |
| S-20 | (1.4) 대칭·2D 압축 샘플의 μ 체크 해석(μ = 0, 0.3)이 같은 덱에서 `fric`만 다름(덱 텍스트 diff = `mo_params.k`의 fric 한 줄) | 통과 |
| S-22 | (1.7) 계약 S19(`lsdyna`): 라이선스 대기 분류 — 가짜 배치 스크립트 픽스처로 「대기 문구 + 출력 0건 + 시간 초과」→ 재시도·누적 초과 `LICENSE_TIMEOUT`, 패턴 없음 또는 출력 있음 → `TIMEOUT`, (2026-12-02) 대기 문구 뒤에 `license_acquired_patterns` 문구(획득)가 있는 로그 + 출력 0건 + 시간 초과 → `TIMEOUT`(대기 아님). `RunStatus.termination_message`에 분류 근거. `solver.lsdyna.license_wait_patterns` 기본 `[]`에서 1.6과 같은 판정 | 통과 |
| S-23 | (1.8) 계약 S20(`lsdyna`): `capabilities().elastic_kinematics = ElasticKinematics("poisson", True, True)`, 레지스트리 `solver.yaml` `version` MINOR 증가. 덱·실행 경로 변경 없음 | 통과 |

### 5.3 Impl-Optim

| # | 테스트 | 기준 |
| --- | --- | --- |
| O-1 | 계약 테스트 O1–O9, M1–M9, T1–T10, `surrogate_beam`의 S1–S5·S9·S11(`single_element_uniaxial`, 해석적) | 통과 |
| O-2 | 정렬 8단계 단위 테스트: 각 단계 수치 규칙(토우·파손 절단·격자 점 수·출력 간격·범위 부족) | testspec.md §5 값과 일치 |
| O-3 | 컴플라이언스 보정식(엔진 정렬 1단계 c에서만 1회 적용, map_run 경로와 합쳐도 1회) | 합성 곡선 δ_xhead = δ_spec + C·F 에서 복원한 δ의 최대 절대오차 ≤ 1e-12 × (δ_spec 범위). 이중 적용 시 오차가 C·F 크기로 나타나 실패 |
| O-4 | **G2 가상 역식별(모드 A 탄성)**: `surrogate_beam`으로 만든 곡선에서 E 복원. 노이즈 모델·시드는 아래 주 | 노이즈 0%: 상대오차 ≤1%(개별). 노이즈 0.5%(1.2 분포 기준): 시드 13개 전부 실행, E 상대오차 **중앙값 ≤0.5%, 최대 ≤1.5%** |
| O-5 | **G2 가상 역식별(탄소성)**: 알려진 Swift 계수로 만든 곡선에서 `mat024_coeff` 계수 복원 / `mat024_table`로 테이블 복원 | 노이즈 0%: F-δ J ≤ 0.01. 노이즈 있을 때: J ≤ 1.2 × J(참값 파라미터로 계산한 J, 노이즈 바닥값). 공통: 테이블 응력 최대 상대오차 ≤3%(유효 범위 내), `mat024_coeff`·`mat024_table` 둘 다(1.1 보완: 노이즈 시 J 0.01은 구조적으로 도달 불가 — Verifier G2) 1.2 분포 기준(노이즈 0.5%): 시드 13개 전부, 테이블 노드 응력 상대오차(유효 범위 내 노드별 최대) **중앙값 ≤3%, 최대 ≤5%**, J/J(참값) ≤1.2 **전 시드**. 노이즈 0%는 위 개별 기준 유지 |
| O-6 | 모드 B 탄성: 2슬롯 층상, 서로 다른 `stack_axis` 시험 2개 동시 피팅 | 두 E 각각 ≤2% |
| O-7 | 식별성: 단일 시험 + 2슬롯 → 사전 점검 `IDENTIFIABILITY_UNDERDETERMINED`; 상관 높은 테이블 노드 → `HIGH_CORRELATION` | 판정 일치 |
| O-8 | 재현성: 같은 `CalibrationSpec`·seed 2회 | 결과 JSON(시각 제외) 동일, `input_hash` 동일 |
| O-9 | 실패 평가 페널티: 무작위 30% 실패 주입 | 루프 유지, `penalized` 기록 |
| O-10 | 결과 조립: result.md 스키마 검증(JSON Schema 생성 후) | 통과 |
| O-11 | 탄성 단계에서 솔버로 넘어가는 identify 슬롯 카드의 `table`이 None | 통과 |
| O-12 | 비재료 파라미터 경로(R9): 가짜 TestSpec이 `_test.t1.mu`를 내면 θ에 합류하고 레시피 `fric`로 전달 | 통과 |
| O-13 | `engine.roundtrip.check`, `align_pair`/`curve_error` 공개 함수(§4.6) | 시그니처·반환 형식 일치 |
| O-14 | explicit 재현 검사(가짜 어댑터): 단계 순서(왕복 이후), 지표 계산, 임계값 초과 시 경고만·잡 성공, 실패·건너뜀 코드 | 일치 |
| O-15 | 기준 변형률속도 집계(T9 값 → result.md §4.13), `RATE_DEPENDENCE_NOT_IDENTIFIED` 항상 기록 | 일치 |
| O-16 | (1.1) 탄소성 기본 `lsq`(설정 `engine.stages.plastic.optimizer`), 1.0 별칭 키 호환 | 통과 |
| O-17 | (1.1) 결과 조립 시 `card_lsdyna`를 `render_card`로 생성(최적점 카드 복사 금지), `card_format=None`이면 생략 | 통과 |
| O-18 | (1.1) elastic 예산 상한 ceil(0.3·N), 정체 k·(d+1), MaterialModel 호출 순서, `load_mode` 수집, explicit 검사 run 평균 | 일치 |
| O-19 | (1.1) 옵션 우선순위 spec → job_options → config, `CalibrationCancelled` 발생 | 일치 |
| O-20 | (1.2) joint 단계: 예산 포함·예약, E 범위 ±`e_bound_rel`, 채택 규칙, 사후 진단이 최종 채택 단계 기준, `e_by_stage` 기록 | 일치 |
| O-21 | (1.2) 정칙화: J(데이터)·J_reg 분리 기록, 최적화 목적에만 J_reg, 해석된 옵션(`max_strain` auto·`smoothing_weight`)이 결과·`input_hash`에 반영 | 일치 |
| O-22 | (1.4) **G2-압축 탄성(모드 A)**: `surrogate_compression` 원기둥(h₀/D₀ = 1.5, μ 고정 0.1)으로 만든 곡선에서 E 복원 | 노이즈 0%: 상대오차 ≤1%(개별). 노이즈 0.5%(아래 주, 시드 1–13 전부): **중앙값 ≤0.5%, 최대 ≤1.5%** |
| O-23 | (1.4) **G2-압축 탄소성(μ 고정, 기준선)**: O-5와 같은 Swift 참값, 원기둥 h₀/D₀ ∈ {1.0, 1.5}, 공칭 변형률 0.4까지, `friction.mode=fixed`(참값 0.1). `mat024_coeff`·`mat024_table` 둘 다 | O-5와 같은 기준: 노이즈 0% J ≤0.01·테이블 최대 ≤3%(유효 범위 내). 노이즈 0.5%: 테이블 노드 오차 **중앙값 ≤3%, 최대 ≤5%**, J/J(참값) ≤1.2 **전 시드**. **(1.7, 사용자 결정 2026-12-02) E**: 노이즈 0.5% 13시드 \|E\| **5000점: 중앙값 ≤0.75%, 최대 ≤1.5%** / **2000점 변형: 중앙값 ≤0.75%, 최대 ≤2.0%**(사용자 결정 2026-12-02, 근거 O-48: 2000점은 탄성 비교 구간(Ω1) 원시 점이 5000점의 40%라 E 산포가 약 1.6배(점 수 제곱근), 측정 최대 1.79%(출력 간격 `region` 포함) 대비 여유 약 10%, 초과는 시드 8 단일이며 1.6 규칙에서도 동일) |
| O-24 | (1.4) **G2-압축 μ 식별 + 배럴링**: μ_true ∈ {0.05, 0.15, 0.3}, 원기둥 h₀/D₀ = 1.0, run마다 `barrel_diameter`(대리모델 참값 + 아래 주 스칼라 잡음) | 테이블: O-23 기준. μ: 노이즈 0% \|μ − μ_true\| ≤0.01, 노이즈 0.5% 중앙값 ≤0.02·최대 ≤0.04. `friction.check.decision = identify`. (1.7) E: O-23 E 기준(μ_true별 13시드 — 5000점 중앙값 ≤0.75%·최대 ≤1.5%, 2000점 변형 중앙값 ≤0.75%·최대 ≤2.0%, 근거 O-48) |
| O-25 | (1.4) **G2-압축 μ 식별, 배럴링 없음(μ–경화 상관 진단)**: O-24에서 배럴링만 뺌 | 시드마다 (a) 테이블 O-23 노이즈 기준 + \|Δμ\| ≤0.04 를 만족하거나, (b) 결과에 `FRICTION_HARDENING_CORRELATION`과 권고 `add_barrel_diameter`가 있어야 한다. 테이블 최대 오차 > 5%인데 (b)가 없는 시드가 하나라도 있으면 실패(「조용히 틀린 결과」 금지). **(1.7 문구 확정, 사용자 결정 2026-12-02 — 1.6 대비 해석 변경)** 1.6 문구는 (a)를 「시드마다 O-23 노이즈 기준 전부(중앙값 ≤3% 포함)」로 읽을 수 있어 한 시드에 정의되지 않는 중앙값 조건이 섞여 있었다. 1.7은 (a)의 「O-23 노이즈 기준」을 두 층으로 읽는다. **시드별 판정**(각 시드가 (a)에 드는지): 그 시드의 테이블 노드 오차(유효 범위 내 노드별 최대) ≤5%, J/J(참값) ≤1.2, \|Δμ\| ≤0.04 — 중앙값은 한 시드로 정의되지 않으므로 시드별 조건에 넣지 않는다. **분포 판정**: (a)에 든 시드 집합의 테이블 노드 오차 중앙값 ≤3%. 집합이 5개 미만이면 분포 판정을 하지 않고 수치만 기록한다(집합이 비면 해당 없음 — 전 시드가 (b)로 통과). 참고(통합 브랜치 측정): n = 2000에서 (a) 집합 중앙값 1.56%, n = 5000은 (a) 집합 없음. 시드별 \|corr(μ, ·)\|·VIF_μ·R²_μ 기록 |
| O-26 | (1.4) μ 민감도 체크 판정 — 픽스처·기대값은 [testspec.md §8.4](testspec.md) 「검증 픽스처」(E 70 GPa 고정, Swift 500 MPa·0.01·0.2 참값 initial, D₀ 10 mm, μ_true 0.1): (i) h₀/D₀ = 3.0·상한 0.01 → d_t ≈ 0.0128, 잡음 0% `identify`(τ = 0.005) / 잡음 0.5% 시드 1 `fixed_insensitive`(ν ≈ 0.0056, τ ≈ 0.017); (ii) h₀/D₀ = 0.5·상한 0.4 → d_t ≈ 0.19, 두 잡음 모두 `identify`. 엔진 d_t를 엔진이 보고한 Ω2 격자 위 대리모델 직접 계산과 대조, ν_t 식, 예산 2평가 포함·history `stage=friction_check`·예약 규칙, 생략 사유 3종 | d_t 상대오차 ≤1e-9(같은 격자), 기준값 대비 ±15%, 판정·예산·생략 코드 일치 |
| O-27 | (1.4) **G2 다중 시험(굽힘 + 압축, 같은 재료 슬롯)**: `surrogate_compression` 단일 솔버, 굽힘 box + 압축 원기둥(배럴링 있음, μ identify) | 노이즈 0%: E ≤1%, 테이블(합집합 유효 범위) ≤3%. 노이즈 0.5%: E 중앙값 ≤0.5%·최대 ≤1.5%, 테이블 중앙값 ≤3%·최대 ≤5%, μ는 O-24 기준, J/J(참값) ≤1.2 전 시드. (1.8) direct 모드(기본)는 E가 카드별이라 **O-49의 카드별 기준**을 쓴다(굽힘 카드 = 이 행 E 기준, 압축 카드 = O-23·O-24 E 기준 — 사용자 결정 G1). 이 행의 단일 E 기준은 `femu`(O-54)에 적용. (1.8, μ 입력 기본) 이 행은 μ 식별 선택 기능 판정이고, 같은 픽스처의 μ 입력 고정 구성 O-27f가 기본 경로 판정이다(O-49) |
| O-28 | (1.4) 모드 B 탄소성: 2슬롯 layered_box — 굽힘(stack z) + 압축(stack z, 직렬) 동시 피팅. 단일 시험 2소성 슬롯 → `IDENTIFIABILITY_UNDERDETERMINED`, 3소성 슬롯 → `MODE_B_PLASTIC_SLOTS_EXCEEDED`. (1.6) R4 뒤 테이블 a 9.0%·b 24%로 strict xfail(별도 과제, decisions 2026-12-01). **(1.7) plastic 2구간(testspec.md §8.7)으로 xfail 해제 — 기준 완화 없음, O-45** | 노이즈 0%: 슬롯별 E ≤2%, 테이블 ≤5%(슬롯 유효 범위). 판정 코드 일치 |
| O-29 | (1.4) 정렬 `toe_method = max_slope`(testspec.md §5.2): F_peak = 5·F_y 합성 압축 곡선(토우 포함)에서 k₀ 상대오차 ≤1e-3(`force_window`는 같은 곡선에서 실패함을 함께 기록), 맞춤 점 부족 → `CURVE_NO_ELASTIC_REGION`, 기본값 `force_window`일 때 1.3 결과와 비트 동일((1.6) C 없는 곡선 기준 — C가 있으면 1단계 순서 변경으로 달라짐, O-39) | 통과 |
| O-30 | (1.4) 스칼라 응답: `scalar_baseline` 분모·하한, `evaluate_at = final_x` 보간·미도달 페널티, 값 없는 run 제외, 잔차 원소 순서 | testspec.md §8 값과 일치 |
| O-31 | (1.4) μ 공유(`share_with`, R10): θ에 변수 1개, 두 시험 `fric` 같은 값, 결과 `friction.share_with`; 압축 공칭 변형률 상한 절단(`COMPRESSION_STRAIN_LIMITED`) | 일치 |
| O-32 | (1.4) 계약 T11–T18(`compression`), `surrogate_compression`의 S1–S5·S9·S11·S15·S16 | 통과 |
| O-33 | (1.4) 1.3 회귀: G2 굽힘 기준 잡(O-4·O-5 픽스처 13시드) 결과가 1.3 구현과 수치 동일(시각·`schema_version`·버전 문자열·`config_hash`·`input_hash` 제외). **(1.6 재설정) 수치 변경, 재판정**: 1.6의 s_ref(testspec.md §8.3)·정렬 1단계 순서(§5, C가 있는 곡선)로 굽힘 수치가 바뀌므로 「1.3 대비 수치 동일」 기준을 폐지하고 O-40의 O-4·O-5 재판정으로 대신한다 | 일치(1.4–1.5) / 1.6: O-40 |
| O-34 | (1.4) 다중 시험 경고: `REFERENCE_RATE_SPREAD`, `TEST_CONDITION_MISMATCH`, 시험별 `region_weights` 우선순위 | 일치 |
| O-35 | (1.4) 축대칭 케이스 explicit 검사 `skipped`(`axisymmetric_model`), 잡 성공 | 통과 |
| O-37 | (1.4) 미교정 압축 탄성 가중(testspec.md §8.5): 굽힘(C 교정) + 압축(C 없음) → 압축 w_elastic 자동 0·`COMPRESSION_ELASTIC_WEIGHT_ZEROED`·`region_weights_applied.source`, 요청 `region_weights`가 있으면 자동 조정 없음, 설정 false면 조정 없음(`config_hash` 다름), 압축 단독 → 가중 유지 + `COMPRESSION_E_UNRELIABLE`. C 식별 옵션: E `fixed_value` 잡에서 `surrogate_compression` 곡선(참 C = 2e-7 m/N 가산)의 C 복원 상대오차 ≤2%(잡음 0%), 조건 위반 → `COMPLIANCE_IDENTIFY_UNSUPPORTED` | 일치 |
| O-38 | (1.4) 압축 유효 범위 min(field_max, p90)(testspec.md §13.13, 가짜 어댑터 값으로 두 경우), 배럴 x_final 상한 초과 run 제외·전부 초과 시 응답 끔·`BARREL_RESPONSE_DISABLED`, μ 진단 VIF(쌍별 상관 < 0.9이지만 R² > 0.95인 합성 야코비안에서 플래그) | 일치 |
| O-36 | (1.4) 결과 조립: result.md 1.4 필드(`material_family`, `friction`, `window.x_toe_fit_hi`·`x_final`·`cut_by`, `per_scalar`, `per_stage.friction_check`, 압축 등가화 구성) JSON Schema 검증 | 통과 |
| O-39 | (1.6) 정렬 개정(testspec.md §5·§5.2·§7): (a) 1단계 순서 — 촘촘한 합성 크로스헤드 곡선(δ_ch = δ_spec + C·F, 하중 잡음 0.5%)에서 C ∈ {2e-8, 2e-7} m/N 모두 곡선이 남고 보정 곡선 하중 편향 ≤0.03%(1.5 순서의 편향은 기록), C 없음이면 1.5와 비트 동일, `COMPLIANCE_NONMONOTONIC` 후 점을 자르지 않음. (b) `max_slope` 창 — σ̂ = 0이면 w = frac·L_s, 잡음 곡선에서 w = w_n 식(≤1e-12), w_n > 0.25·L_s → w 상한·`ALIGN_TOE_WINDOW_CAPPED`, 해석측이 시험측 w를 그대로 씀, `elastic` 단계 해석측 탐색이 시험 Ω1 안으로 한정, verify `max_slope_fit`이 엔진과 같은 (k₀, x_fit_hi), 결과 `window.x_toe_window_m`, 기본 `max_slope_band` 0.7·`max_slope_slope_tol` 0.03. 같은 곡선을 5000점·20000점으로 표본화한 k₀ 차이를 기록. (c) `max_slope` 맞춤 구간(§5.2 ④, R4) — 맞춤 구간이 대역 창 **중심**의 합집합(첫 유효 창에서 시작하면 그 창 시작점)으로 창별 독립 계산과 일치(≤1e-9·L_s), §5.1 x_e > x_fit_hi + w, `window.x_toe_fit_hi`·verify x_fit_hi = 새 x_fit_hi(+w 없음), `elastic` 단계 비교 라벨 = Ω1 중 x ≤ x_fit_hi − x₀(해석 실패 평가도 같은 라벨, 점 < `elastic_min_raw_points`면 Ω1 전체, `plastic`·`joint`·`force_window`는 Ω1 전체) | 일치 |
| O-40 | (1.6) 정칙화 s_ref = σ_y/ε₁(testspec.md §8.3): 계약 M10(1.6). 굽힘 G2 재판정 — O-4·O-5(13시드, 기준 불변)를 1.6 구현으로 다시 판정(참고: 개정 시 측정 `mat024_table` 테이블 노드 오차 중앙/최대 2.18/4.42%). G2-압축 O-22–O-28도 1.6 **기본 설정**으로 재판정(아래 주) | 통과 |
| O-41 | (1.7) **`max_slope` 직선성 가드**(testspec.md §5.2 「맞춤 구간 직선성 검사와 탐색 영역 축소」). 픽스처 `tests/fixtures/optim/cmp_g2_lttb.py`(재료 polymer·metal × 공칭 0.1·0.4 × 곡선 uniform·lttb·raw, 잡음 0.5%, 정렬 시드 1–5·식별 시드 1–13). (a) **폴리머 불변**: G2-압축 폴리머 픽스처 곡선(O-22–O-27 구성, 5000·2000점, 시드 1–13)과 polymer uniform·raw에서 축소 0회, (k₀, x₀, w, x_fit_hi)가 1.6 구현과 비트 동일. (b) **금속형 검출**: metal·공칭 0.4 세 경로 전 시드에서 `ALIGN_TOE_SEARCH_REDUCED`(조용히 틀린 k₀ 없음 — 창 폭이 항복 변위를 넘는데 경고·이슈가 없는 시드 0). (c) **금속형 정상화 수치**: 무잡음 같은 규칙 k₀ 대비 편차 — raw 중앙값 ≤0.5%·최대 ≤1.5%, lttb(§5.4 보정 포함) 같은 기준(2026-12-02 재측정, 정렬 시드 1–5: lttb 중앙 +0.45%·최대 1.07%, raw +0.37%/1.09% — lttb 중앙값의 기준 대비 여유가 0.05%p뿐이다. 시드가 고정돼 결정적이지만, 구현이 이 값을 넘기면 기준을 완화하지 않고 §5.4 보정 σ̂/R의 적용 구간·R 임계부터 대조한다. 참고 13시드: lttb +0.39%/1.35%, raw +0.29%/1.09%), uniform 5000점은 최대 ≤3%(기록: 개정 시 측정 −0.9%/2.0%), 원점 \|x₀\| ≤ 0.05·x_y 전 경로. (d) 미해소 분기: `max_slope_search_max_iter = 1`로 두 번 축소가 필요한 곡선(예: metal 공칭 0.6 uniform — 개정 시 측정 축소 2회. 기본 설정에서 축소 2회인 시드를 픽스처에 고정)과 점 부족 합성 곡선에서 `ALIGN_TOE_FIT_NONLINEAR`와 마지막 성공 맞춤 유지. `max_slope_search_max_iter = 0`은 검사 자체를 끄므로(testspec.md §5.2) 같은 곡선에서 경고 없이 1.6과 비트 동일한 맞춤. (e) 해석측 한정: 시험측 축소 run에서 해석 탐색이 x ≤ x_srch + max(x₀,exp, 0)로 한정되고 결과 `window.x_toe_search_hi`·`toe_search_reductions` 기록. (f) 전체 식별(O-23 구성 `mat024_table`, metal 공칭 0.4 raw, 13시드): 테이블 노드 오차 중앙값 ≤3%·최대 ≤5%, J/J(참값) ≤1.2 전 시드(개정 시 측정 1.57/2.32%, ≤1.054). E는 기록만(0.46/1.43%) — 금속형 E는 판정 기준 밖(testspec.md T-18). (g) O-26 (ii)(금속형 공칭 0.4, 잡음 0.5%)의 d_t·판정이 기존 기준(±15%, `identify`) 안. (h) verify `max_slope_fit`이 엔진과 같은 (k₀, x_fit_hi, 축소 횟수). `test_g2_compression_metal_lttb.py`의 strict xfail은 위 기준에 맞춰 해제하거나(통과 항목) 사유를 「범위 밖, 경고 있음」으로 바꾼다(metal uniform 5000점 — k₀는 (c), E는 O-23 E 기준 준용(O-48): 0.82/2.28%로 미달) | 일치·통과 |
| O-42 | (1.7) **잡음 백색성 비 R**(testspec.md §5.4): (a) σ̂_b·R 식(합성 백색 잡음에서 R = 1 ± 0.25, 블록 수 < `noise_min_blocks`·σ̂ = 0이면 R 없음). (b) 균일·원시 곡선(G2 픽스처 전 구성, 시드 1–13)에서 R < 1.5 → σ̂·w·ν_t가 1.6과 비트 동일, 경고 없음. (c) LTTB 2만 → 5천 점 전 시드 R > 1.5 → `CURVE_NOISE_NOT_WHITE`, 보정 후 탐색 영역 σ̂/σ(가한 값) 중앙값 ∈ [0.8, 1.25](개정 시 측정 0.97), §8.4 ν_t도 같은 보정. (d) polymer·공칭 0.4 lttb: k₀ 편차 중앙값 ≤0.5%·최대 ≤1.5%, 전체 식별 13시드 테이블 중앙값 ≤3%·최대 ≤5%·J/J(참값) ≤1.2(개정 시 측정 \|E\| 0.42/1.37%, 테이블 2.57/4.15%). (e) `curve_source`: 요청 표기·MatNexus `/curve` 경로 표기(응답 `row_count` > `matnexus.curve_max_points` → `downsampled`)가 `RunRecord.specimen_meta` → 결과 `runs[].curve_source`로 가고 `downsampled`이면 `CURVE_DOWNSAMPLED_INPUT`, 표기를 바꿔도 수치 결과는 같다. (f) 결과 `window.noise_ratio` | 일치·통과 |
| O-43 | (1.7) **출력 간격 규칙 `region`**(testspec.md §5 7단계·§5.3): Δx_out = min(Δx_Ω2/k, (x_e − X_l)/n_e) 식(≤1e-12), Ω2 = ∅이면 1.6과 같은 값, (2026-12-02) Ω1이 빈 구간(x_e ≤ X_l) 합성 케이스에서 Δx_out = Δx_Ω2/k > 0(0 간격·무한 스텝 없음), n_e 적용값 = max(설정값, 4·`toe_fit_min_points`)(12-03 메인 결정 — 1.7 초안 2·`toe_fit_min_points` + 2. 기본 설정값 20, `toe_fit_min_points` 6·설정값 20 → 24, 설정값 1 → 20, 설정값 0·1001 → 로드 오류), 굽힘 G2 픽스처(round(N·f) ≥ 30)는 1.6과 같은 `mo_dtout`(비트 동일)이고 round(N·f) < 30 합성 굽힘 곡선은 1.6과 다른 값(조건 확인), 압축 폴리머 픽스처 스텝 수 1,711 → 729(계산값 ±1), `output_rule = grid_min`이면 1.6과 비트 동일, `output_max_steps` 적용·`OUTPUT_INTERVAL_CAPPED`, `output_elastic_min_steps` 범위 밖 → 설정 로드 오류, explicit 검사 재계산·dry-run 적용 범위, 결과 `cases[].output_steps` | 일치 |
| O-44 | (1.7) **연속 실패 차단·종료 사유**(testspec.md §8.8): 가짜 어댑터로 (a) 곡선 없는 평가 연속 n_f회 → `EngineFailure(CONSECUTIVE_RUNS_FAILED)`, 부분 곡선 평가·성공 평가가 끼면 카운터 0, 단계 경계를 넘어 통산, diagnostics·roundtrip·explicit 평가 제외, n_f = 0이면 끔. 기존 O-9(무작위 30% 실패 주입, 고정 seed 4·40평가)는 **기본값 n_f = 5 그대로** 통과해야 한다(n_f = 0으로 돌리지 않는다 — 개정 시 측정: 곡선 없는 평가 7회, 최장 연속 1회). 초기 설계점 뒤에 곡선 없는 평가 5회 연속 후 회복하는 가짜 어댑터 잡은 1.7 기본값에서 `CONSECUTIVE_RUNS_FAILED`, `abort_consecutive_failures = 0`이면 1.6처럼 성공(deploy.md §3.5 8번). (b) 폴백 평가는 history `run_detail.fallback_used`·결과 `evaluations_fallback`에 기록되고 최적화기에는 표시 없이 전달된다(`EvalOutcome.components`에 폴백 키 없음). (c) `per_stage.*.reason_detail`·`optimizer_stats`·`evaluations_failed/penalized/fallback`·`best_objective_sq` 기록, 정체·예산 종료의 `reason_detail` = `reason`. (d) `OPTIMIZER_STOP_DEGRADED` 조건. (1.8 문구 정리, 1.7 구현 동작 그대로) 최적화기 정지가 예산 소진뿐 아니라 정체·시간 종료와 겹친 단계도 `reason_detail` = `StopSignal.detail`·경고 판정 대상이고 `reason`은 엔진 사유(plugins.md §4.1 「겹침」 — 정체 겹침·시간 겹침 사례를 (d) 시험에 더한다). (e) history `run_detail`·`stage_phase`(경로 가림·240자). (f) 선택 목적 Φ: 단계 최적·정체·joint 채택이 ‖r‖² 기준, `engine.selection_objective = j_plus_reg`면 1.6과 비트 동일 | 일치 |
| O-45 | (1.7) **모드 B plastic 2구간**(testspec.md §8.7): (a) **O-28 판정**(기준 불변: 슬롯별 E ≤2%, 테이블 ≤5%) — strict xfail을 걷어내고 통과(개정 시 측정 E 0.00/0.00%, 테이블 0.03/0.28%, J 1.4e-4; `lsq` 1.1.0에서 0.03/0.26%, 선택 목적 Φ까지 켜면 0.03/0.23%. 2구간 없이 `lsq` 1.1.0·Φ만으로는 8.99/24.3%로 그대로 미달). `max_slope` 창 폭 변형 `alignment.max_slope_window_frac` ∈ {0.019, 0.021, 0.025, 0.03}에서도 기준 충족(1.6은 값에 따라 통과·실패 교대). (b) 적용 조건 다섯 가지((e) cap_p ≥ (d₁ + 1) + (d_p + 1) — 미달 예산에서 단일 구간·`phases` 키 없음), F 구성(선언·`fixed_value` 제외·비재료 변수 제외), cap₁ = min(max(d₁ + 1, ⌊0.4·cap_p⌋), cap_p − (d_p + 1))와 cap₂ ≥ d_p + 1(1구간 조기 종료 시 남은 몫 전부), 2구간 초기점, 1구간 무효 시 처리, history `stage_phase`, 결과 `phases`. (c) **모드 A 비트 동일**: k_p = 1 잡(O-5·O-23 대표 케이스)은 `two_phase.enabled` true/false 결과가 같다. (d) `two_phase.enabled = false`면 모드 B도 1.6 단일 구간 | 통과·일치 |
| O-46 | (1.7) **joint 예산 하한**(testspec.md §8.2): `max_evaluations` null이면 joint 예약 = max(ceil(0.2·N), n_it·(d_j + 1)), d_j 정의(μ 고정 뒤에도 예약 유지), `min_iterations = 0`이면 1.6과 비트 동일, (2026-12-02) 명시 `max_evaluations`는 하한 없이 그대로(명시값 10·d_j = 10 → 예약 10, `BUDGET_BELOW_RECOMMENDED` context `joint_reserved`), **클램프**: 모드 B 2슬롯 테이블(d_j ≈ 19)·N = 60 가짜 엔진 대역에서 plastic 시작 시 cap_p ≥ P_min이 되도록 예약이 줄고(R_base 아래로는 안 줆) plastic 상한 ≥ 1·2구간 조건 (e) 판정 일치, 결과 `per_stage.joint.reserved_evaluations`·`budget_recommended`, N < N_rec → `BUDGET_BELOW_RECOMMENDED`(잡 생성 응답·결과 양쪽, 잡 진행). G2 구성의 예약(규칙대로, `tests/unit/engine/test_o48_17_defaults.py`): 굽힘 O-5 `mat024_table` N = 120 24 → 30(d_j = 9: E 1 + 테이블 노드 8), O-23 N = 160 32 → 32(하한 30이 20% 예약 이하 — 미발동), O-24 32 → 33(d_j = 10, μ 포함), `mat024_coeff`는 세 구성 모두 미발동(d_j = 4·4·5). 참고(개정 시 측정, 설정으로 동치 재현 — d_j를 1 크게 센 예약 33·33·36으로 측정, 2026-12-03 정정): 굽힘 O-5 `mat024_table` 테이블 2.18/4.42% → 2.17/4.42%, O-23·O-24 수치 불변. 1.7 기본 설정 전체의 판정은 O-48 | 일치 |
| O-47 | (1.7) **`lsq` 1.1.0**(plugins.md §4.1): 계약 O10–O13(O13 고정 열 (a)–(e) 포함), 레지스트리 `version: "1.1.0"`·`defaults`(`fd_step_min_phys_rel: 0.01`·`fd_step_max_unit: 0.25`·`frozen_max_stalls: 8` — 코드 기본값과 같은 값, `fallback_key` 없음), 엔진이 `StopSignal.detail`·`diagnostics()`를 기록(메서드 없는 최적화기 `bo`·`random`은 `{}`), `fd_step_min_phys_rel = 0` + 벌점 평가 없음이면 1.0.0과 같은 ask 수열. `degraded`는 종료 시점 상태로 판정(12-03 메인 결정, plugins.md §4.1: 벌점 평가 뒤 회복해 수렴한 단계는 `false`, 끝까지 고정 열이 남거나 마지막 반복이 스칼라 전환이면 `true`, `zero_objective`는 `false`). **폴백 격리 없음**(사용자 결정 2026-12-02): 폴백 가짜 어댑터(전 평가 폴백·공간/시간 구간 폴백)로 돌린 잡에서 결과가 폴백 표시 없는 같은 응답의 잡과 수치 동일, `optimizer_stats`에 폴백 키 없음, `OPTIMIZER_STOP_DEGRADED` 없음 | 통과 |
| O-48 | (1.7) **G2 재판정(1.7 기본 설정)**: O-4·O-5(굽힘 13시드), O-22–O-28(압축), O-37·O-38을 1.7 구현·기본 설정으로 다시 판정(기준 불변, O-28은 O-45, O-23·O-24에 E 기준 추가). 수치를 바꾸는 1.7 규칙 = 출력 간격 `region`(압축 — 굽힘 G2 픽스처는 같은 간격), `lsq` 1.1.0 차분 하한(joint 단계 E), 선택 목적 Φ, joint 예산 하한(하한 > 20% 예약인 구성 — 굽힘 O-5 `mat024_table` N = 120에서 24 → 30, O-24 `mat024_table` 32 → 33. 2026-12-03 정정: 이전 「24 → 33」은 d_j를 1 크게 센 값), plastic 2구간(모드 B k_p ≥ 2, O-28만). 참고(개정 시 측정, 13시드 테이블 노드 오차 중앙/최대): `lsq` 1.1.0 — 굽힘 O-5 table 2.18/4.42% → 2.17/4.56%, coeff 1.68/4.60% → 1.68/4.64%, O-23 table 1.65/3.39% 불변; 그 위에 선택 목적 Φ — 세 구성 모두 변화 ≤0.002%p, joint 채택 뒤집힘 0건; joint 하한만(설정 동치 재현 — 예약 33·33·36으로 측정, 규칙 값은 30·32·33) — 굽힘 O-5 table 2.18/4.42% → 2.17/4.42%, O-23·O-24 불변; 출력 간격(`lsq` 1.0.0에서 따로 측정) — O-23 `mat024_table` 1.65/3.39% → 1.33/3.39%, `mat024_coeff` 0.61/0.99% → 0.60/1.05%, J/J(참값) ≤1.034. 모든 규칙을 함께 켠 조합은 구현 뒤 이 항목에서 처음 판정한다. 출발점(통합 브랜치 `lsq` 1.1.0, 1.6 정렬·출력 규칙)의 테이블 노드 오차 최대값: O-23 3.79%, O-24 3.82%, O-27 3.43%, 굽힘 O-5 4.64% — 굽힘 O-5의 기준 5% 대비 여유가 0.36%p로 가장 작으므로 13시드 전부 확인한다. **초과 시 원인 분리 절차(사용자 결정 2026-12-02: Φ 기본 켬, 넘으면 1.6 규칙으로 되돌려 원인 분리)**: 굽힘 O-5(또는 다른 G2 항목)가 기준을 넘으면 기준을 완화하지 않고, 같은 13시드를 1.7 규칙을 하나씩 1.6으로 되돌리며 다시 판정한다 — ① `engine.selection_objective = j_plus_reg` ② (①로 해소되지 않으면 ①을 유지한 채) 레지스트리 `lsq` `fd_step_min_phys_rel = 0` ③ `engine.stages.joint.min_iterations = 0` ④ (압축 항목이면) `alignment.output_rule = grid_min`. 처음으로 기준 안에 드는 단계의 규칙을 원인으로 기록하고(결정 기록·Verifier 보고), 기본값 변경 여부는 그 결과로 사용자에게 묻는다. 네 단계를 모두 되돌려도 넘으면 1.7 규칙이 아닌 구현 회귀로 본다(O-33·O-40 대조). **예외 — 신설 E 기준**: O-23·O-24의 E 기준은 1.6에 없던 기준이라 1.6 규칙으로 되돌려도 넘을 수 있다(아래 E2 측정: 2000점 6구성). 이 기준의 초과는 ①–④를 모두 되돌린 값이 개정 시 측정한 1.6 규칙 대조값(아래 「E 기준 전 구성 측정」의 2000점 1.58–1.74%, 원자료 `docs/evidence/1.7/e2/`) 이내면 구현 회귀가 아니라 측정된 기존 한계로 기록하고, 판정은 점 수별 기준(5000점 최대 ≤1.5%, 2000점 변형 최대 ≤2.0%, 사용자 결정 2026-12-02)을 따른다. 절차 실행은 F 묶음(Verifier). **O-23 구성 E 기준(사용자 결정 2026-12-02 확정)**: 잡음 0.5% 13시드 \|E\| 중앙값 ≤0.75%·최대 ≤1.5%(5000점), 2000점 변형은 중앙값 ≤0.75%·최대 ≤2.0%, O-23·O-24에 적용(5000점에서는 O-22보다 중앙값만 완화 — 공칭 0.4 탄소성에서는 Ω1이 비교 구간의 7%뿐). 근거 측정(폴리머 공칭 0.4, h₀/D₀ = 1): 균일 5000점 0.29/0.97%, 원시 2만 점 0.54/1.21%, LTTB 2만 → 5천 점 1.6 0.64/2.46% → 1.7(§5.4) 0.42/1.37%, μ 식별(O-24) 0.70/1.15%. `test_g2_compression_metal_lttb.py`의 금속형 준용 E 기준도 이것으로 바꾼다(금속형 uniform 5000점은 0.82/2.28%로 미달 — 「범위 밖, 경고 있음」 xfail 사유 유지). **E 기준 전 구성 측정(사용자 결정 E2, 2026-12-02)** — 통합 브랜치 `integ/review-fixes`(`lsq` 1.1.0) + 선택 목적 Φ + joint 하한(설정 동치: table 33·36 — 규칙 값은 O-23 32·O-24 33, 2026-12-03 정정), 출력 간격은 1.6(`grid_min`), 13시드, \|E\| 중앙/최대 %: 5000점 — O-23 h₀/D₀ 1.0 coeff 0.36/1.01·table 0.31/0.97, h₀/D₀ 1.5 coeff 0.37/1.40·table 0.38/1.40, O-24 μ 0.05 coeff 0.46/1.27·table 0.49/1.30, μ 0.15 coeff 0.63/1.15·table 0.66/1.15, μ 0.3 coeff 0.23/0.61·table 0.23/0.58 → **10구성 모두 기준 안**. 2000점 — O-24 μ 0.05(0.26/1.17·0.38/1.17)·μ 0.15(0.66/1.21·0.70/1.14)는 기준 안, **6구성이 최대 기준 초과**: O-23 h₀/D₀ 1.0 coeff 0.56/1.59·table 0.57/1.64, h₀/D₀ 1.5 coeff 0.44/1.58·table 0.45/1.62, O-24 μ 0.3 coeff 0.51/1.74·table 0.44/1.74(중앙값은 전부 ≤0.70%). 여섯 모두 최대가 시드 8 한 개(둘째로 큰 값 ≤1.18%)이고, 「1.6 규칙」(Φ·joint 하한 끔) 대조가 ±0.03%p 이내(1.58/1.59/1.71/1.61/1.64/1.74%)라 1.7 규칙 탓이 아니다. 출력 간격 `region`까지 켜면 1.61–1.79%(−0.04–+0.06%p — O-24 μ 0.3 coeff는 1.74 → 1.70%). 원인 추정: 2000점은 Ω1(비교 구간의 ≈7%) 원시 점이 5000점의 40%라 E 산포가 커지고(√2.5 ≈ 1.6배, 5000점 최대 0.97–1.40%와 비율이 맞음), 점 수가 달라 시드 8의 잡음 실현이 5000점과 다르다(같은 시드 5000점 E 0.4–0.8%). **사용자 결정(2026-12-02): 2000점 변형은 중앙값 ≤0.75%(그대로)·최대 ≤2.0%** — 근거: 2000점은 탄성 비교 구간(Ω1) 원시 점이 5000점의 40%라 E 산포가 약 1.6배(점 수 제곱근), 측정 최대 1.79%(출력 간격 `region` 포함) 대비 여유 약 10%, 초과는 시드 8 단일이며 1.6 규칙에서도 동일. 이 기준으로 20구성 모두 통과. **판정 결과(2026-12-03, F 묶음 — 1.7 구현 브랜치 `impl/contract-1.7`, 1.7 기본 설정, 13시드, 전체 pytest `slow` 포함)**: **전 항목 기준 안** — 원인 분리 절차(①–④)도, 신설 E 기준 예외 문구도 발동하지 않았다(기준 완화 없음). 굽힘: O-4 \|E\| 0.19/0.32%, O-5 테이블 노드 오차 중앙/최대 `mat024_coeff` 1.68/4.64%·`mat024_table` 2.17/4.56%(1.6 규칙 대조 4.60·4.42%), J/J(참값) ≤1.000. 압축: O-22 0.07/0.17%; O-23·O-24 \|E\| 5000점 중앙 최대 0.73%(O-24 coeff μ 0.15)·최대 최대 1.46%(O-23 table h₀/D₀ 1.5), 2000점 중앙 최대 0.70%·최대 최대 1.79%(O-24 table μ 0.3), 테이블 중앙 ≤1.85%·최대 ≤3.86%, J/J(참값) ≤1.044, \|Δμ\| 중앙 ≤0.0060·최대 ≤0.0200; O-25 (a) 집합 5000점 1개·2000점 4개(5개 미만 — 중앙값 1.63·1.70%는 기록만), 조용히 틀린 시드 0, J/J(참값) ≤1.044; O-27 \|E\| 0.28/0.91%·테이블 ≤3.45%·\|Δμ\| ≤0.0124; O-28 테이블 a 0.03%·b 0.19%(창 폭 변형 최대 2.67%); O-26·O-37·O-38은 개별 시험 통과. **리스크 — 여유가 작은 항목**(고정 시드라 결정적이지만 구현 세부 변경으로 넘을 수 있다. 넘으면 위 절차, 신설 E 기준은 예외 문구): O-24 `mat024_coeff` μ 0.15 5000점 \|E\| 중앙 0.73%/0.75%(여유 0.02%p), O-23 `mat024_table` h₀/D₀ 1.5 5000점 \|E\| 최대 1.46%/1.5%(0.04%p — 같은 구성 coeff 1.44%), O-24 μ 0.15 \|E\| 중앙 2000점 0.69–0.70%·table 5000점 0.68%, 굽힘 O-5 coeff 테이블 최대 4.64%/5%(0.36%p), O-24 table μ 0.3 2000점 \|E\| 최대 1.79%/2.0%(0.21%p). 1.6 규칙 대조(deploy.md §3.5의 8개, 같은 13시드)에서 O-23 table h₀/D₀ 1.5 5000점 최대는 1.41%, O-24 coeff μ 0.15 5000점 중앙은 0.63%다 — 1.7 규칙에서 기준에 가까워졌고, E2 측정(Φ·joint 하한·`lsq` 1.1.0, 출력 간격 `grid_min`)이 1.6 규칙 대조와 같은 값(1.40%·0.63%)이었으므로 차이는 주로 출력 간격 `region`에서 오는 것으로 추정한다(따로 분리 측정하지 않음) | 통과 |
| O-49 | (1.8) **direct 모드 G2 재판정**(1.8 기본 설정: `engine.elastic_method = direct`, `engine.elastic_direct.joint = off`, 대리모델 운동학 (`incompressible`, false, false) — testspec.md §8.9): O-4·O-5(굽힘 13시드, `mat024_coeff`·`mat024_table`), O-22–O-27(압축 — O-24·O-25는 압축 단독 μ 식별이라 testspec.md §8.9.11 (i) joint 켬, O-27은 굽힘과 결합된 μ 식별 압축이라 joint 없이 testspec.md §8.9.9 순위 2 — 사용자 결정 K1), O-37·O-38, 그리고 1.7 전체 식별 항목 O-41 (f)(금속형 원시 2만 점)·O-42 (d)(폴리머 LTTB) — 1.8 기본 설정에서는 이 둘도 direct로 돈다(2026-12-03 재기준에서 추가). **기준 불변**(O-4·O-22 E, O-5·O-23 테이블·J/J(참값), O-23·O-24 E 점 수별 — O-48 확정값, O-24 μ, O-25 (a)(b), O-27). **판정 구성(사용자 결정 2026-12-03 「μ 입력 기본」)**: 압축 μ는 입력 고정이 기본이고 μ 식별은 선택 기능이므로 압축 항목을 둘로 나눈다 — **기본 경로(μ 입력 고정) 판정**: O-22·O-23(μ 고정 0.1)·O-37·O-38과 **O-27f**(O-27 픽스처에서 압축 `friction = {mode: fixed, value: 0.15}`(참값) — 압축 E = 입력 μ 보정 직접 E(대리모델은 보정 없음), joint·`friction_check` 없음; 기준 = O-27 카드별 기준: 압축 카드 E 중앙 ≤0.75%·최대 ≤1.5%, 굽힘 카드 E 0.5/1.5%, 테이블 3/5%, J/J(참값) ≤1.2 전 시드. 측정(testspec.md §8.9.13 「기본 경로 근거」, `docs/evidence/1.8/k1/results_fx.jsonl` 변형 `fx0.15` G2): `mat024_table` 0.21/0.84%·0.14/0.50%·1.36/2.00%·≤1.043·67평가, `mat024_coeff` 0.21/0.84%·0.78/2.05%·≤1.043·33평가 — 기준 안, 구현 후 재판정). **선택 기능(μ 식별) 판정**: O-24·O-25·O-26·O-27 — 요청 `friction.mode = identify`로 돌리고(픽스처가 이미 명시) 기준은 그대로(완화 없음). 탄성 마찰 대리모델에서 본 선택 경로의 한계(결합 μ 식별 압축 E: K1 μ 0.3 중앙 1.10%, D4 (i) 범위 μ 0.15·0.3 최대 1.58–1.88% — testspec.md §8.9.9 「선택 경로의 알려진 한계」)는 G2 판정 대상이 아닌 기록이다 — 사용자 결정 2026-12-03: 기준은 유지(완화 없음)하고 결과에 정확도 경고 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE`(testspec.md §8.9.9 「정확도 경고」)를 붙인다. G2 O-27은 대리모델 `end_friction = false`라 경고가 없다(판정은 O-55 (e″) (ⅵ)). **구현 후 기록**(판정 아님): 탄성 마찰 대리모델(`docs/evidence/1.8/k1/k1_fric.py` 「fric/」 패치 + 운동학 `end_friction = true` 선언)에서 O-27 μ 0.15·0.3 `mat024_table`·`mat024_coeff` 13시드의 압축 카드 E·테이블·J/J(참값)·\|Δμ\|·평가와 경고 부착 시드 수·context(`path`·`update_status`·`mu_in_range`)를 기록한다(설계 측정 K1 2회차 μ 0.15 0.25–0.27/1.13%, μ 0.3 1.10–1.21/2.21–2.23% — `k1/results.jsonl` `fc2`). μ 입력 오차(권장값 ≠ 참 μ)의 영향도 기록만(testspec.md §8.9.13 — 입력 0.05에 참 μ 0.15면 테이블 4.06%). **O-27(사용자 결정 F1 — 모듈러스 종류별 E, G1 — 2026-12-03)**: E 기준은 **카드별**로 그 종류 시험의 기준을 쓴다 — 굽힘 카드 E는 O-27 E 기준(중앙 ≤0.5%·최대 ≤1.5%), **압축 카드 E는 압축 기준 = 단독 압축 O-24와 같은 O-23·O-24 E 기준**(중앙 ≤0.75%, 최대 5000점 ≤1.5%·2000점 ≤2.0%), 테이블(공유)·J/J(참값)·μ는 O-27 그대로. 근거(G1): 1.7 O-27 E 기준(중앙 ≤0.5%)은 굽힘과 E 하나를 공유해 굽힘 탄성 구간이 E를 정하던 때의 단일 E 기준이다. 1.8 direct의 압축 카드 E는 압축 시험만으로 정해지므로(F1) 정보량이 단독 압축(O-24)과 같고, 그 기준을 쓴다 — **기준 완화가 아니라 기준 대상의 변경**이다(굽힘 카드는 1.7 O-27 기준 그대로). **O-27 판정 구성(사용자 결정 K1, 2026-12-03)**: 압축 시험이 μ 식별뿐이고 굽힘과 결합이므로 joint 없이 압축 E = plastic 단계 μ̂로 마찰 보정한 직접 E(testspec.md §8.9.9 순위 2 — 대리모델은 `end_friction = false`라 `friction_update.status = no_friction_correction`, plastic 1회), 굽힘 E는 직접 E 고정, `per_stage.joint` 없음. 판정 항목·기준: **압축 카드 E 중앙 ≤0.75%·최대 ≤1.5%**(5000점 — G1), 굽힘 카드 E 중앙 ≤0.5%·최대 ≤1.5%, 테이블 중앙 ≤3%·최대 ≤5%, J/J(참값) ≤1.2 전 시드, μ O-24 기준(중앙 ≤0.02·최대 ≤0.04), 평가 수 기록. 참고(1.7 최종 위 재측정, `docs/evidence/1.8/rebase17/f1_o27.jsonl` 변형 `f1_off` = K1 경로): `mat024_table` 압축 카드 E 0.21/0.84%·굽힘 0.14/0.50%·테이블 1.36/1.99%·J비 ≤1.035·\|Δμ\| 0.0036/0.0121·72평가, `mat024_coeff` 0.21/0.84%·0.77/2.01%·≤1.016·43평가(설계 측정 0.21/0.84·1.35/1.97·1.034·70, coeff 0.62/1.88·1.013·43 — `f1/f1_o27.jsonl`). D4 joint를 적용하던 이전 1.8 기본에서는 압축 카드 E가 0.77/1.16%로 기준을 넘어 「보류」였다 — K1로 해소(testspec.md §8.9.13). O-37의 「미교정 압축 탄성 가중 자동 0」 항목은 `femu`로 판정한다(direct는 자동 0 없음 — testspec.md §8.9.2, O-55). O-26은 E 고정 픽스처라 대조 직접 산정만 기록. O-28은 모드 B라 `femu`(O-45 그대로). 참고(설계 측정 2026-12-02, testspec.md §8.9.13 — 통합 브랜치(1.7 구현 전 규칙: 출력 간격 `grid_min`·1.6 선택 목적·joint 하한 없음) + 몽키패치. **1.7 최종 구현 위 재측정**(2026-12-03, main `dc5ba33` + 같은 몽키패치 — testspec.md §8.9.13 「1.7 최종 규칙 위 재측정」, 원자료 `docs/evidence/1.8/rebase17/`)이 다른 항목은 아래 「가장 작은 여유」와 그 절 표. 판정은 모두 **구현 후 재판정**): 굽힘 O-5 table 2.00/3.15%·J비 1.088·E 0.14/0.50%(1.7 방식 2.17/4.56% — 굽힘 여유 0.36%p → 1.85%p), coeff 1.11/3.39%·1.089, O-4 E 0.07/0.26%, O-27(1.8 계약 개정 시 종류별 E로 측정 — 몽키패치; 아래는 D4 joint 적용 값으로 K1 뒤에는 기록) table 굽힘 E 0.14/0.50%·압축 E 0.72/1.13%·테이블 1.35/1.93%·J비 ≤1.019·\|Δμ\| 0.0035/0.0122·평가 110, coeff 0.14/0.50·0.66/1.13·0.65/1.85%·≤1.007·80, O-22 E 0.03/0.14%, O-23 h₀/D₀ 1.0 table 5000 1.76/3.50%·E 0.22/0.84%·J비 1.048, 2000 1.72/4.13%·0.53/1.39%·1.065, h₀/D₀ 1.5 5000 1.89/3.74%·0.18/0.88%, 2000 1.06/4.01%·0.52/1.06%, O-24(joint ±2%, **ν 카드 0.38 시작값으로 측정** — 1.8 선언 ν_k 0.5의 시작값은 E_d 0.21/0.84%로 더 가깝다) μ 0.05 E 0.49/1.10%·테이블 1.45/2.32%, μ 0.15 **0.71**/1.25%·1.85/3.81%, μ 0.3 0.23/0.59%·1.65/2.67%. **가장 작은 여유**: O-24 μ 0.15 E 중앙값(설계 0.71%(ν 카드 시작값) → 재측정 0.73%(ν_k 0.5 시작값, `mat024_table` 0.73/1.17%·`mat024_coeff` 0.73/1.19%) — 1.7 최종 `femu`(O-48)는 table 0.68%·coeff 0.73%). 그다음 O-42 (d) 테이블 최대(재측정 4.48%/5%). (O-27 압축 카드 E는 K1 경로에서 0.21%로 여유 0.54%p — 이전 D4 joint 경로의 초과 예상 0.77%는 K1로 해소.) 넘으면 기준을 완화하지 않고 ① ν_k 선언·시작값 E_d 확인(O-27은 testspec.md §8.5 자동 0이 꺼졌는지 — 켠 채 압축 E를 joint로 풀면 범위 끝 +2.3%로 붙는다, 측정. K1 경로는 `friction_update.status`가 대리모델에서 `no_friction_correction`인지) → ② `joint_e_bound_rel` 0.05(joint가 도는 구성만 — 측정상 같은 값: O-27에 D4 joint를 적용했을 때 1.7 최종 위 재측정에서도 0.77%로 같았다) → ③ 같은 13시드 대조값과 비교한다 — 일반 항목은 `femu`(O-54) 값: `femu`도 넘으면 기존 한계로 기록(O-48 예외 문구와 같은 취지), `femu`만 통과하면 direct 구현 회귀로 본다. **O-27 압축 카드의 대조값**은 `femu`가 아니라(femu는 굽힘과 공유한 E라 비교 대상이 다름) 같은 13시드의 몽키패치 측정값 — 압축 E = 직접 E 고정·joint 끔(K1 경로와 같은 절차) 0.21/0.84%(`mat024_table`·`mat024_coeff` 같음, 원자료 `docs/evidence/1.8/f1/f1_o27.jsonl`·`rebase17/f1_o27.jsonl` 변형 `f1_off`)이다. 구현 값이 이 대조값과 다르게 기준을 넘으면 direct 구현 회귀로 본다(K1로 1.8 기본에서 O-27 joint가 빠져 이전의 「joint 켬만 초과 = 보류」 규칙은 쓰이지 않는다). 평가 수(기록, 설계 측정 femu 열 = 1.7 구현 전 규칙 대비 — 1.7 최종 `femu` 대비는 구현 뒤 다시 기록): 굽힘 −35%(table)·−50%(coeff), 압축 μ 고정 −33 ~ −40%, O-27 **감소**(K1, joint 없음) — table 98 → 70(−29%)·coeff 60 → 43(−28%)(1.7 최종 위 재측정 72·43; D4 joint를 적용하면 110·80으로 증가했었다), O-24 μ 0.15 table은 1.7 최종 위 재측정에서 direct + joint 124 대 `femu` 118로 **증가**, 탄성 전용 0 | 통과 |
| O-50 | (1.8) **직접 E 정확도**(정렬·직접 산정만, FE 평가 없음 — `engine/elastic_direct.py` + TestSpec 변환, 대리모델 운동학 선언). 픽스처: 압축 G2 폴리머 구성(O-22, O-23 h₀/D₀ 1.0·1.5, O-24 μ 0.05·0.15·0.3) × 균일 5000·2000점 × 시드 1–13, `cmp_g2_lttb` 폴리머 공칭 0.4 원시 2만 점·LTTB 2만 → 5천 점(시드 1–13, 1.7 §5.2·§5.4 규칙), 굽힘 O-4·O-5 픽스처(300점, 시드 1–13). 기본 창(압축 `max_slope_band`, 굽힘 `prop_limit`). 종류별 E_d,k(굽힘 픽스처는 flexural, 압축은 compressive). **기준** \|E_d,k/E_true − 1\|: 잡음 0% 개별 ≤0.1%(1.8 계약 작성 시 측정 ≤0.017% — 최대 0.0168%, 1.7 최종 코드 `dc5ba33` 재실행 같음, `docs/evidence/1.8/f1/n0.txt`). 잡음 0.5%: 압축 균일 5000점 중앙 ≤0.5%·최대 ≤1.5%(측정 O-23·O-24 구성 0.17–0.23/0.84–1.16%), 2000점 중앙 ≤0.75%·최대 ≤2.0%(같은 구성 0.33–0.54/1.05–1.39% — 중앙 하한은 O-24 μ 0.3, 최대 하한은 O-24 μ 0.05. O-22(공칭 변형률 0.02 곡선)는 범위 밖의 작은 값 0.06/0.10%·0.11/0.34% — 재계산 `docs/evidence/1.8/f1/o50_summary.txt`), 원시 2만 점 중앙 ≤0.5%·최대 ≤1.5%(0.20/0.56%), LTTB 중앙 ≤0.75%·최대 ≤1.5%(0.39/1.00%), 굽힘 O-4·O-5 중앙 ≤0.3%·최대 ≤0.75%(0.07/0.26%·0.14/0.50% — 굽힘은 E 0.5%가 테이블 기준을 가르므로 압축보다 좁다, O-53). 기록만: 같은 곡선의 ν 카드(0.38) 변환 값(LS-DYNA 선언 가정의 대리모델 계통 편향 +0.3–0.55%), 다른 창 규칙 4종, 금속형(T-18 범위 밖), 완만한 꺾임 픽스처(Swift ε₀ 0.001 — 대역 −0.97/2.05%, 비례한도 −0.4/0.98%, G4-3) | 통과 |
| O-51 | (1.8) **변환·보정·운동학 적용**: 계약 T19–T21. 엔진이 운동학 선언대로 보정을 켜고 끈다 — 같은 곡선을 가짜 솔버 선언 (`poisson`, true, true)·(`incompressible`, false, false)·(`poisson`, false, true)로 돌려 `factor`·ν_k가 testspec.md §8.9.4·§8.9.5 식과 ≤1e-12. μ 출처(`fixed` 값·`share_with` 리더·`identify` 초기값·μ = 0이면 β = 0), ν 출처 순서(카드 → MatNexus 선언 → 없으면 run 실패 `no_poisson_ratio` — 카드 ν 없는 내부 경로를 가짜 spec으로), `ELASTIC_FRICTION_CORRECTED`(β > 0.005, `in_range` 경계 4종 — μ 0.3·0.4(권장 금속·고무류)·ν 0.49에서도 β를 그대로 적용한 direct E·`method = direct`·`fallback = null`, `femu` 자동 전환 없음: 사용자 결정 12-03), E0 힌트가 E_d로 바뀌고 `sigma_y0`·`eps_p_max0`·`flow_*`는 불변, C 보정이 원점 전에 적용(무잡음 합성 선형 굽힘 곡선 δ_ch = s + C·F, C = 1.8e-7 m/N: 보정하면 E 상대오차 ≤1e-9, 레시피 C를 지운 잡은 1/(1 + C·k) − 1(≈ −0.44%)과 ≤1e-9 — 순서·이중 적용 검사) | 일치 |
| O-52 | (1.8) **창 규칙·품질·실패 처리·결합**(`engine/elastic_direct.py` 순수 함수): (a) `max_slope_band` 점 집합이 3단계 맞춤 구간(1.7 구현 필드: `max_slope`는 `AlignedTest.x_toe_fit_hi` = x_fit_hi − x₀ — 원점 이동 후 좌표, §5.2 직선성 가드·축소 뒤 최종 값, `MaxSlopeFit.x_fit_hi`와 같은 맞춤; `force_window`는 `AlignedTest`에 맞춤 점 집합이 없으므로 같은 규칙(y ∈ [`toe_fit_lo`, `toe_fit_hi`]·`F_peak`, 피크 이전)으로 다시 고르는 접근자 — 정렬 규칙 불변)과 정확히 같고 σ ≥ f_b·σ_end, (b) `prop_limit` ①–⑤(m 식·후행 평균·첫 이탈·[a, b] 창·반복 2회)를 독립 구현과 ≤1e-12, σ̂_σ의 R 보정(R > 1.5 run), (c) `iso_chord`·`stress_band`(「5점 연속 도달」)·`user`(세 축) 창, (d) se_rel·ρ_E 식(≤1e-12), 경고 임계 `ELASTIC_DIRECT_IMPRECISE`·`ELASTIC_WINDOW_NONLINEAR`(경계 값 양쪽), 창 자동 축소 없음, (e) 실패: n_W < 5·E_app ≤ 0·빈 창·변환 실패 → run 제외(`scope: run`), 전 run 실패 → 시험 제외, 결합 대상 0·`params.E` 범위 밖 → `on_failure = femu`면 잡이 1.7 단계로 돌고(history에 `elastic` 단계, 결과 `metadata.elastic.method = femu`·`fallback`) `error`면 `EngineFailure(ELASTIC_DIRECT_FAILED)`, (f) 결합: 같은 모듈러스 종류끼리만(굽힘·압축 섞인 잡에서 서로의 E가 결합되지 않음), run 평균·se_t² = max(ΣSE²/n², s²/n)·역분산 가중, 제외 ①(미교정 압축 — 같은 종류에 교정 압축이 있을 때)·②(μ 식별 압축 — 같은 종류에 결합에 남은 사용자 입력 μ 압축(요청 `friction.value`, 시험 실패·①로 빠지지 않은 것)이 있을 때. 권장값 압축만으로는 빠지지 않음)·③(권장값 압축 — 같은 한정의 사용자 입력 μ 압축이 있을 때, `friction_recommended`, `femu`·1.7 재현 설정 미적용)와 「비면 적용 안 함」, 미교정 압축만 남으면 `COMPRESSION_E_UNRELIABLE`, 결과 `moduli.<k>.direct.combine.excluded` | 일치 |
| O-53 | (1.8) **편향 민감도 기록**(판정 아님 — G3-17 해석과 회귀 감시용): E를 참값 × (1 + b)로 고정(`params.E.fixed_value`, joint 끔), b ∈ {−2, −1, −0.5, 0, +0.5, +1, +1.3, +2}%, 굽힘 O-5 `mat024_table`·압축 O-23 h₀/D₀ 1.0 `mat024_table` 5000점, 13시드 — 테이블 노드 오차 중앙/최대·J/J(참값) 최대·평가 수를 Verifier 보고서에 표로 싣는다. joint ±2%(`engine.elastic_direct.joint: on`)의 회복(+2%·−2%·+1.3% 출발)도 같은 표. 설계 측정(testspec.md §8.9.13: 굽힘 ±1% → 7.05–8.82%·1.38, +1.3% → 10.47%·1.52, 압축 ±2% → J비 1.34–1.40, 회복 2.12/4.73%)과 0.5%p 넘게 다르면 보고서에 원인을 적는다. 허용 편향 해석: 굽힘 ≈ ±0.5%, 압축 ≈ ±1% | 기록 |
| O-54 | (1.8) **femu 비트 재현**: `engine.elastic_method: femu`(설정)와 요청 `elastic.method: "femu"`(설정 `direct`) 각각으로 1.7 구현(태그 `v0.7.0`)과 같은 G2 잡을 돌려 결과 JSON이 같다 — 제외 필드: 시각, `schema_version`·버전 문자열, `config_hash`·`request_hash`·`input_hash`, 새 키 `metadata.elastic`·`traceability.matnexus.elastic_results`·`slots[].cards`(femu는 원소 1개 = `card_blocks`)·`e_by_stage[].kind`(null)·`artifacts[].modulus_kind`(null)·`metadata.tests[].friction.material_class`·`class_source`(null — μ를 쓰는 시험의 `friction`에 항상 있는 1.8 키, result.md §4.1. `family`는 유도했을 때만이라 이 비교에는 없다). result.md의 1.8 새 필드 가운데 나머지(`per_stage.elastic_direct`·direct 모드 키 규칙·종류별 θ 이름·`cards[]` 2개 이상·탄성 경고)는 direct 모드에서만, `friction.source` `recommended_<c>`·`FRICTION_RECOMMENDED_USED`는 1.8 μ 기본에서만 나와 이 비교(`femu` + 재현 키 10번)에 없다. artifact 목록의 개수·종류는 같다(카드 1개). history θ 수열·J·`termination`·경고 목록 비트 동일. 대상: O-4, O-5 `mat024_table`·`mat024_coeff`, O-22, O-23 h₀/D₀ 1.0 `mat024_table` 5000점, O-24 μ 0.15, O-27, O-28 — 각 시드 1–13. 그리고 deploy.md §3.5 1.6 재현 8개 키 + `femu`이면 O-48의 1.6 대조와 같은 값. (μ 입력 기본) 대상 픽스처는 압축 `friction`을 명시하므로 `femu`만으로 비교한다. 압축 μ 값이 없는 1.7 요청(`friction` 생략, 값 없는 `{mode: "fixed"}`, 생략된 시험을 `share_with` 대상으로 둠)을 재현할 때는 `testspec.compression.friction_default: identify`(재현 키 10번)를 함께 둔다 — 없으면 1.8 기본(μ 입력·권장값·400·재료 조회)이 걸린다(O-58 (f)). `femu` 결과의 `metadata.elastic.moduli.<k>.direct`(기록용)·`fe`가 채워지고(적용 조건 충족 잡) 1.8 경고 6종(result.md §4.10 (1.8) 표 5종과 `FRICTION_RECOMMENDED_USED`)이 없다 | 비트 동일 |
| O-55 | (1.8) **direct 단계 구성·joint·예산**(가짜 어댑터·대리모델): (a) phase·`progress.stage` `elastic_direct`, history에 `elastic` 단계 없음, 예산: plastic 상한 = N − friction_check 사용 − joint 예약(elastic 상한 ceil(0.3·N) 미적용), N_rec에서 d_e 항 제외(joint 예약 없으면 d_j도), `ALL_INITIAL_RUNS_FAILED`는 첫 FE 단계. (b) joint 기본 끔(`per_stage.joint` 키 없음), `joint: on` → E 범위 E_d·[0.98, 1.02], `engine.stages.joint.enabled = false`가 우선. (c) **μ 식별 압축만 E를 정하는 압축 단독 잡**(testspec.md §8.9.9 순위 3 — O-24 μ 0.3 `mat024_table` 5000점, 13시드): joint 켬, E 범위 testspec.md §8.9.11 (i)(대리모델 `end_friction = false` → ±2%), O-24 기준(E 5000점 중앙 ≤0.75%·최대 ≤1.5%, 테이블, μ) — 설계의 [미측정] 「마찰 범위를 덮는 E 경계」 확인 항목. 가짜 선언 `end_friction = true`에서 경계 식(μ_lo·μ_hi로 다시 계산한 E_d)을 ≤1e-12로 확인. (d) friction_check가 μ를 고정하면 joint 예약이 plastic 몫으로 돌아가고 joint 없음. (e) **종류별 E**(F1): O-27에서 굽힘 케이스 해석에 넘어가는 `NeutralMaterial.elastic.youngs_modulus` = 굽힘 E_d,flexural(전 평가 고정), 압축 케이스 = E_d,compressive(전 평가 고정 — 사용자 결정 K1: 굽힘과 결합된 μ 식별 압축은 joint 없음), 기본 설정에서 θ에 E 변수가 없음(`"body.E"`·`"body.E.flexural"`·`"body.E.compressive"` 모두 없음 — `engine.elastic_direct.joint: on`이면 joint 단계에서 `"body.E.flexural"`·`"body.E.compressive"`가 들어감), 소성 변수·μ는 두 시험 공유, testspec.md §8.5 자동 0 미적용(`region_weights_applied.source = default`), 가짜 어댑터로 케이스별 E 기록 대조(≤1e-12). 단일 종류 잡은 θ 이름 `"body.E"`(1.7과 같음). (e′) **사용자 입력 μ 압축 + μ 식별 압축이 함께인 잡**(사용자 결정 G2, 순위 1 조건은 12-03 결정으로 사용자 입력 μ만): O-23 h₀/D₀ 1.0 μ 고정 0.1 + O-24 μ 0.15 식별 두 압축 시험 픽스처에서 E_d,compressive = μ 고정 시험의 직접 E(μ 식별 시험은 `combine.excluded`에 `friction_identified`), μ 식별 시험 FE도 그 E로 돌고 **joint 없음**(testspec.md §8.9.9 순위 1, 사용자 결정 12-03 「joint 없음」) — 기본 `off`와 `engine.elastic_direct.joint: on` 모두 `moduli.compressive.joint = {enabled: false, reason: mu_input_compression}`·압축 카드 E = μ 고정 시험의 직접 E(비트 동일)·θ에 압축 E 변수 없음, 이 픽스처(압축 단독)는 `on`에서도 joint 예약·`per_stage.joint` 없음, μ는 식별. (e″) **μ 식별 압축 + 다른 종류 시험(사용자 입력 μ 압축 없음)**(사용자 결정 K1, testspec.md §8.9.9 순위 2): ① O-27(대리모델, `end_friction = false`) — joint 예약·`per_stage.joint` 없음, `budget_recommended`에 d_j 항 없음, `moduli.compressive.used_source = direct`·`joint.reason = config_off`, `friction_update.status = no_friction_correction`·`rel_change` 0·`passes[]` 1개, plastic 1회(history `plastic` 평가 = `per_stage.plastic.evaluations`). ② 가짜 운동학 선언 `end_friction = true`(가짜 어댑터 — 탄성 하중이 μ에 걸리지 않아도 됨, 판정은 절차·기록): (ⅰ) E_d,compressive(μ₀)·(μ̂)이 testspec.md §8.9.4 β 식·§8.9.9 결합과 ≤1e-12(μ̂ = 1회차 최적 θ의 μ, `share_with` 시험은 리더 μ̂), (ⅱ) \|δ\| ≤ `friction_update_tol`이면 plastic 1회·카드 E = E_d,compressive(μ₀)·`within_tol`·`mu_source = initial`, (ⅲ) \|δ\| > tol이면 plastic 2회차 1번 — 2회차 평가의 압축 케이스 E = E_d,compressive(μ̂)(1회차는 (μ₀), 굽힘 케이스는 두 회차 모두 E_d,flexural), 2회차 첫 평가 θ = 1회차 첫 평가 θ(같은 초기점), `friction_check` 평가는 1회차 전에만, 카드 E = `value_final` = E_d,compressive(μ̂)·`rerun`·`mu_source = identified_plastic`, `per_stage.plastic.evaluations` = 두 회차 합·그 밖 필드는 2회차 값·`phases` 키 없음, 2회차 뒤 재보정 없음(3회차 없음), (ⅳ) 남은 평가 < 1회차 plastic 사용 수이면 2회차 없이 `skipped_budget`·카드 E = E_d,compressive(μ₀), (ⅴ) 순위: 같은 요청에 사용자 입력 μ 압축이 더해지면 (e′)(재보정 없음, `friction_update` null), 굽힘을 빼면(압축 단독) 위 (c)의 D4 joint(`friction_identified`, `friction_update` null), **권장값 압축 + μ 식별 압축**(사용자 결정 12-03: O-23 h₀/D₀ 1.0 슬롯 `material_class: polymer`·μ 생략 → `recommended_polymer` 0.05 + O-24 μ 0.15 식별)은 순위 1이 아니다 — 굽힘이 있으면 순위 2(`friction_update` ≠ null, 권장값 시험은 `combine.excluded`에 없고 자기 μ로 고정한 E_t로 결합, `joint.reason` ≠ `mu_input_compression`), 굽힘이 없으면 순위 3(`joint.reason = friction_identified`·joint 채택 시 `used_source = direct_joint`, (i) 범위는 μ 식별 시험의 μ만 경계로), 같은 구성을 1.7 재현 설정(`friction_default: identify`)의 값 없는 `{mode: "fixed"}`(레시피 `fric`)로 바꿔도 같은 순위(결과 `friction.source`는 1.7대로 `fixed_request`), **사용자 입력 μ 압축 + 권장값 압축**(메인 해석 12-03, testspec.md §8.9.9 ③ — O-23 h₀/D₀ 1.0 μ 0.1 입력 + O-23 h₀/D₀ 1.5 `recommended_polymer`): (가) μ 식별 압축 없음 → `moduli.compressive.direct.value` = 사용자 입력 시험 E_t만의 결합(비트 동일)·권장값 시험은 `combine.excluded`에 `friction_recommended`(그 E_t 기록)·권장값 시험 케이스 해석 E = 그 값(가짜 어댑터 기록)·두 시험 모두 plastic 공동 식별에 들어감·카드 1개 E = 그 값, (나) O-24 μ 0.15 식별 압축을 더함 → 순위 1, 같은 E를 세 시험 FE가 씀(`excluded`에 `friction_recommended`·`friction_identified`)·`joint.reason = mu_input_compression`, (다) `femu`·1.7 재현 설정(권장값 없음)에서는 ③ 없음(`femu` 기록용 `combine.excluded`에 `friction_recommended` 없음), (라) **사용자 입력 μ 압축이 결합에서 빠진 경우**(testspec.md §8.9.9 한정 — 사용자 입력 시험이 크로스헤드·C 없음이고 권장값 시험이 압축계라 ①로 `uncalibrated_compression`, 또는 사용자 입력 시험의 run이 모두 실패해 `all_runs_failed`): ③·② 미적용 — 권장값 시험은 결합에 남고(`friction_recommended` 없음) μ 식별 압축은 굽힘이 있으면 순위 2(`friction_update` ≠ null)·없으면 순위 3(`joint.reason = friction_identified`), `mu_input_compression` 없음, (ⅵ) **정확도 경고**(사용자 결정 2026-12-03, testspec.md §8.9.9 「정확도 경고」): (ⅱ)·(ⅲ)·(ⅳ) 잡마다 μ 식별 압축 시험당 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE` 1건(최상위 `test_key`), context 키 집합 `{mu_identified, mu_initial, mu_in_range, path, update_status}`과 값(`update_status` = 그 잡의 `friction_update.status`, `path = direct`, `mu_identified` = 결과 μ — `share_with` 시험은 리더 값, `mu_initial` = μ₀), `mu_in_range` 경계(조립 함수 단위 시험 0.2 → true, 0.2 + 1e-9 → false), `engine.elastic_direct.joint: on`으로 joint가 압축 E를 바꾸면 `path = direct_joint`. 경고 없음: ①(O-27, `no_friction_correction`), (ⅴ)의 순위 1·순위 3 잡, `friction_check`가 모든 μ를 고정한 잡(식별 변수로 남은 압축 시험 없음), 같은 픽스처의 `femu`·μ 고정(O-27f). 경고 유무로 결과 수치가 달라지지 않는다(경고 조립만 다름). (f) `params.E.fixed_value`: 단계가 1.7 `fixed_value` 잡과 같고 모든 종류 `used_source = user`·카드 1개. `elastic.source = matnexus_adopted`: 종류마다 같은 종류 MatNexus 값(굽힘 run 값이 압축에 쓰이지 않음)·종류별 카드, 직접 산정은 `moduli.<k>.direct`에 기록만. (g) 탄성 전용(O-4·O-22 `mat001`): 예산 평가 0, 기록 평가 1회(history `stage = elastic_direct`, `per_stage.elastic_direct.record_eval_index`), `final_stage = elastic`, 왕복 검사·artifact 정상. (h) `identified_params.E.initial = E_d`, `e_by_stage[].elastic = E_d`, 사후 진단에 elastic 항목 없음 | 일치·통과 |
| O-56 | (1.8) **결과 조립**: result.md §4.14 `metadata.elastic` JSON Schema(direct 단일 종류·direct 다중 종류·femu·모드 B·전환·외부 E(user·matnexus_adopted) 여섯 모양), `moduli.<k>`의 출처별 칸(`direct`·`matnexus_adopted`·`user`·`fe`)·`used_source`·`value_final`, **종류·출처가 다른 값 사이에 차이·비율 필드와 경고가 없음**(사용자 결정 F2 — `ELASTIC_MATNEXUS_MISMATCH` 코드가 어떤 결과에도 없음), 탄성 경고 5종(result.md §4.10 (1.8) 표 — `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE` 포함, 발생 판정은 O-55 (e″) (ⅵ). `FRICTION_RECOMMENDED_USED`는 O-58 (a))의 context 키 집합과 발생 조건(`femu` 모드는 `ELASTIC_DIRECT_FALLBACK`의 `kinematics_undeclared`·잡 전환 외 없음), MatNexus 기록(`RunRecord.specimen_meta.matnexus_elastic` 픽스처 → `moduli.<k>.matnexus_adopted`, k = run 시험 종류), `per_stage.elastic_direct`·`J_stage`에 `elastic` 없음(direct), `e_by_stage[]` 종류별 | 통과 |
| O-57 | (1.8) **종류별 카드**(사용자 결정 F3, result.md §2 `cards[]`): (a) 개수 — direct 굽힘 + 압축 잡(O-27) 2개(요청 순서, 첫 시험 종류가 `primary`), 단일 시험·단일 종류 다중 시험(O-23 두 형상)·`femu`·모드 B(O-28)·`params.E.fixed_value` 잡 1개(`kinds`에 잡의 종류 전부). (b) **카드별 E = 그 종류의 E**: joint가 그 종류 E를 풀지 않았으면 `cards[k].card_blocks.elastic.youngs_modulus` = E_d,k(직접 산정 결합값, 비트 동일), 풀었으면 = joint 최종 `"{slot}.E.{k}"`이고 testspec.md §8.9.11 범위 안, `moduli.<k>.value_final`과 같음. (c) 카드 사이 `table`·`hardening`·`poisson_ratio`·`density` 비트 동일, `rate_table` 같음. (d) 1.7 필드: `card_blocks`·`derived`·`hardening`·`identified_params.E`가 주 카드 값, 단일 카드 잡은 1.8 이전 형식과 키 집합 같음. (e) artifact: 카드마다 `card_lsdyna`·`card_blocks_json`(`modulus_kind`, 파일 이름 `{slot}_{kind}_…`), 주 카드 먼저, 카드 1개면 `modulus_kind = null`·1.7 파일 이름. `render_card` 재파싱 시 카드별 E·공통 테이블 ≤1e-6(계약 S13 방식). (f) 왕복 검사는 주 카드 1회. (g) MatNexus 반입용 `card_blocks_json` 키 집합이 1.7과 같음(M4) | 통과·일치 |
| O-58 | (1.8) **압축 μ 입력 기본**(사용자 결정 2026-12-03, testspec.md §13.5): 해석 함수(순수 — Backend 검증과 엔진 직접 호출이 함께 씀) 단위 시험: (a) 순서 1–4(1.8 기본 `friction_default: fixed`) — `identify`·`share_with`는 1.4 규칙, `fixed`+값 → `fixed_request`, 값 없음 + 종류 c → `testspec.compression.mu_recommended[c]`(polymer 0.05·metal 0.3·elastomer 0.4)·`recommended_<c>`·경고 `FRICTION_RECOMMENDED_USED` context `{mu, material_class, class_source, family}`, 종류 미정 → `FRICTION_VALUE_REQUIRED`(reason 4종), 시험별 > 최상위 우선, (b) 슬롯 종류: 시험이 쓰는 슬롯 중 **값이 있는 슬롯끼리만** 비교해 모두 같을 때만(값 없는 슬롯 무시 — 모드 B 두 층 슬롯 중 하나만 `metal`이면 metal, 둘이 `metal`·`polymer`면 `class_conflict`, api.md §4.6), (c) 기본 경로 잡: θ에 `_test.{key}.mu` 없음, `friction_check` 단계·`per_stage.friction_check`·`FRICTION_HARDENING_CORRELATION` 없음, `metadata.tests[].friction = {mode: fixed, value, source, material_class, class_source, family}`, direct 압축 `corrections.mu_used` = 그 μ·`mu_source` = `fixed_request` \| `recommended`, (d) `femu`에서도 같은 해석(탄성 방식과 독립), (e) 엔진 직접 호출: 해석되지 않은 압축 friction + 슬롯 `material_class` → 권장값, 없으면 `EngineFailure(INTERNAL_ERROR)`, (f) `testspec.compression.friction_default: identify`(1.7 재현 설정, api.md §4.6) → 생략 = 식별(1.7과 같은 θ·단계 — O-54 대표 시드로 비트 동일), 값 없는 `{mode: "fixed"}` = 1.7 규칙 그대로 레시피 파라미터 `fric`(`recipe_params` 덮어쓰기 포함, 결과 `friction = {mode: fixed, value: fric 값, source: fixed_request, material_class: null, class_source: null}`, 권장값·`FRICTION_RECOMMENDED_USED`·`FRICTION_VALUE_REQUIRED`·재료군 조회 없음 — 엔진 직접 호출도 `INTERNAL_ERROR` 없이 같음, 1.7(`dc5ba33`)과 θ·결과 수치 비트 동일), `friction`을 생략한 시험을 `share_with` 대상으로 둔 요청은 1.7처럼 통과(1.8 기본에서는 `FRICTION_SHARE_INVALID`), (g) **O-27f G2 판정**(O-49 기본 경로 — 기준·측정값은 O-49) | 일치·통과 |

주(G2-압축, 1.6): 판정은 **기본 설정**으로 한다 — 잡 설정으로 `alignment.max_slope_*`·`smoothing_weight`를 바꾸거나 원시 점 수를 늘리지 않고, 곡선은 MatNexus `/curve` 상한(`matnexus.curve_max_points` 5000점)과 같은 점 수로 준다. 1.4–1.5 구현은 비기본 설정(창 0.05·평활 0·원시 20000점)에서만 통과했다(decisions 2026-11-30). 1.6 판정은 testspec.md §5.1·§5.2의 R4 규칙(④ 창 중심 합집합, x_e 하한 x_fit_hi + w, `elastic` 단계 비교 x ≤ x_fit_hi − x₀) 기준이다 — 창 전체 합집합(1.4–1.5 ④)은 꺾임에 걸친 중간 기울기 창 때문에 맞춤 끝이 항복을 ~0.4w 넘어 k₀ −4%(5000점)/−8%(2000점), J/J(참값) 1.3–2.5로 미달했다.

주(G2-압축, 1.4): 곡선 잡음은 아래 1.2 노이즈 모델 그대로. 배럴링 스칼라 잡음 = 가산 정규 N(0, σ_D²), σ_D = 0.005·\|D_true − D₀\|(run마다 독립). 곡선 잡음은 `default_rng(seed)`, 배럴링 잡음은 독립 흐름 `default_rng([seed, 1])`에서 뽑는다 — 같은 rng에서 곡선 잡음 다음에 뽑으면 곡선 점 수에 따라 배럴링 표준정규 값이 바뀌어(5000점 시드 5 z = 3.27) 점 수 민감도 판정을 오염시킨다(사용자 결정 2026-12-01). 압축 픽스처(형상·Swift 참값·μ 참값)는 `tests/fixtures/optim/compression/`에 고정하고 시드 목록은 1.2와 같다. 판정은 Verifier가 독립 실행한다(G2-압축).

주(G2 노이즈, 1.2): 노이즈 모델 = 가산 정규 잡음 F_noisy(x) = F_true(x) + N(0, σ²), σ = 0.005·max\|F_true\| (곡선마다 독립, 원 샘플점마다). 시드 고정 목록 `[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]`(numpy `default_rng(seed)`), 시드는 잡음 생성에만 쓰고 최적화 seed는 잡 기본값. 시드 추가는 허용, 판정은 이 13개 포함 전부.

주(G2, 1.7): 판정은 1.7 **기본 설정**으로 한다(`alignment.output_rule = region`, `engine.selection_objective = residual_sq`, `engine.stages.joint.min_iterations = 3`, `engine.stages.plastic.two_phase.enabled = true`, `lsq` 1.1.0 기본 옵션). 잡음 모델·시드·픽스처는 1.2–1.6 주 그대로(G2 픽스처는 inline 곡선이라 `source_fetch`와 무관). 1.6 규칙 7개(`alignment.output_rule = grid_min`, `engine.selection_objective = j_plus_reg`, `engine.stages.joint.min_iterations = 0`, `engine.stages.plastic.two_phase.enabled = false`, `alignment.max_slope_search_max_iter = 0`, `alignment.noise_ratio_max` = 큰 값(1e9), 레지스트리 `lsq` `fd_step_min_phys_rel = 0` — deploy.md §3.5 1–7번. 8번 `abort_consecutive_failures`는 실패 평가가 없는 G2와 무관)를 모두 주면 1.6 결과와 수치가 같아야 한다(회귀 확인용, `config_hash`는 다름. 대리모델 G2에는 벌점 평가가 없어 `lsq` 1.1.0 격리·고정 열 규칙이 발동하지 않는다). 금속형·LTTB 확장 픽스처(`cmp_g2_lttb`)는 O-41·O-42 전용이며 G2-압축 통과 판정(O-22–O-28)에 넣지 않는다 — 사용자 결정: G4 압축 대상은 폴리머만, 곡선 원천은 원본.

주(G2, 1.8): 1.8 판정(O-49)은 1.8 **기본 설정**(`engine.elastic_method = direct`, `engine.elastic_direct.*` 기본값)과 1.7 기본 설정 나머지로 한다. 대리모델은 운동학 (`incompressible`, false, false)을 선언하므로 압축 직접 산정은 ν_k = 0.5·무보정, 굽힘은 무보정 해석식 E다 — 판정에 설정을 바꾸지 않는다. 1.7 기본 설정 판정(O-48)은 `engine.elastic_method: femu`로 그대로 재현되고(O-54), 1.8 구현 뒤 O-48 수치를 다시 확인할 때도 `femu`로 돈다. 잡음 모델·시드·픽스처는 1.2–1.7 주 그대로.

### 5.4 Impl-Backend

| # | 테스트 | 기준 |
| --- | --- | --- |
| B-1 | API 계약 테스트: E1–E12, A1–A4 요청·응답 스키마(api.md) | 전부 통과 |
| B-2 | 400 사유 코드: api.md §7.4 각 코드별 최소 1개 요청 | 코드 일치 |
| B-3 | 인증: 토큰 없음/불일치/서비스 토큰으로 admin | 401/401/403 |
| B-4 | 잡 상태 머신: queued→running→succeeded/failed/cancelled, 취소 2경로, 워커 재시작 시 `WORKER_LOST` | 전이 일치 |
| B-5 | 워커 1개·잡 1건 동시 실행(2잡 제출 시 순차) | 통과 |
| B-6 | MatNexus 클라이언트: 기록된 응답(픽스처)으로 run·치수·curve 매핑, 5xx/타임아웃 → 502 | 통과 |
| B-7 | 레시피: 정적 검사 코드(recipe.md §7.1), 해시 규칙, 멱등·409, 폐기 후 400 `RECIPE_RETIRED` | 통과 |
| B-8 | CLI `recipe add/list/retire` 종료 코드(recipe.md §6) | 일치 |
| B-9 | artifact: 경로 비노출, 루트 밖 접근 차단, ETag, 410 | 통과 |
| B-10 | 레지스트리 로더: 중복·클래스 불일치 → 기동 실패 | 통과 |
| B-11 | 엔진 대역(가짜 `run_calibration`)으로 E3→E5→E6 종단 흐름 | 통과 |
| B-12 | (1.1) `CalibrationSpec.plasticity_mode`·`explicit_check` 채움(job_options와 동일값), 취소 3경로(api.md §4.12) → `cancelled`·error null·결과 미저장 | 통과 |
| B-13 | (1.1) 설정 기본값 갱신: `alignment.elastic_dev_tol`=0.01, `material.mat024_table.first_node_strain`=0.002, `engine.stages.{elastic,plastic}.optimizer`=lsq(1.0 키 별칭) | 통과 |
| B-15 | (1.3) `doctor` D01–D11 항목별 단위 테스트: 각 항목 OK/WARN/FAIL/SKIP 픽스처, 종료 코드 0/1/2/3, `--json` 스키마(deploy.md §2.2) | 통과 |
| B-16 | (1.3) `start/stop/status`: process 모드 PID 파일 생성·삭제·stale 처리, 이미 실행 중 start 멱등, 잡 실행 중 stop 거부(코드 4)·`--force`, status 항목·종료 코드(0/3/4/1). scheduler 모드는 `schtasks` 호출 대역(mock) | 통과 |
| B-17 | (1.3) `db migrate`: `user_version` 전진, 백업 생성, 실패 롤백, 새 DB 거부 | 통과 |
| B-18 | (1.3) `file:` 비밀값 참조 로드·누락 시 D01 FAIL | 통과 |
| B-19 | (1.3) install.ps1 Windows CI(windows-latest, Python 3.11): 비대화형 설치(`-NonInteractive -NoSchedule -Wheel <빌드 wheel> -LsDynaBatchScript <더미 .bat>`) → `doctor` 종료 코드 ≤1 → `-Update`(같은 wheel 재설치, 설정·DB 보존 확인) → `-Uninstall`(데이터 보존 확인) 스모크. 종료 코드 11(Python 미달 모사)·14(필수값 누락) 검사. (1.5) 패키지 zip `--no-index` 설치 → `update.bat` → 자동 롤백 → `rollback.bat` 확장(deploy.md §4) | 통과 |
| B-20 | (1.3) 버전 일관성: `__version__`·`pyproject` 일치, `CONTRACT_SCHEMA_VERSION == "1.3"`, `/v1/health`·`--version` 노출 | 통과 |
| B-21 | (1.4) 버전 일관성: `CONTRACT_SCHEMA_VERSION == "1.4"`(B-20의 값 갱신), 요청 `schema_version` "1.0"–"1.4" 수용·"1.5" 거절. (1.5) 값 `"1.5"`, "1.0"–"1.5" 수용·"1.6" 거절. (1.6) 값 `"1.6"`, "1.0"–"1.6" 수용·"1.7" 거절, 패키지 0.6.0(deploy.md §3.1). (1.7) 값 `"1.7"`, "1.0"–"1.7" 수용·"1.8" 거절, 패키지 0.7.0, 스모크 스크립트 기대값. (1.8) 값 `"1.8"`, "1.0"–"1.8" 수용·"1.9" 거절, 패키지 0.8.0 | 통과 |
| B-22 | (1.4) API 스키마: `test_type: compression`, `geometry.kind` cylinder·frustum·auto와 활성 필드(`diameter`·`top_diameter`·`bottom_diameter`·`height`, cylinder·frustum의 `dimensions` 금지), `displacement_channel: strain`, `TestInput.friction`·`run_scalars`·`extensometer`·`region_weights`, `FrictionInput.initial`·`share_with`, `InlineRun.scalars`·`specimen_meta` | 요청·응답 스키마 일치 |
| B-23 | (1.4) 400 코드: api.md §7.4의 1.4 신규 10종 각각 최소 1요청(TestSpec·엔진 preflight가 내는 코드는 가짜 플러그인 대역으로) + `MODE_B_PLASTIC_UNSUPPORTED`가 더 이상 나오지 않음 | 코드 일치 |
| B-24 | (1.4) 마찰 해석 우선순위(시험별 > 최상위 > TestSpec 기본), 최상위 `identify` + 굽힘 → `FRICTION_IDENTIFY_UNSUPPORTED`(1.3 동작 유지) | 통과 |
| B-25 | (1.4) MatNexus 클라이언트(v1.352 응답 픽스처): `specimen_meta`(cross_section·area·standard·curve_origin·dimension_sources), 시험 종류별 치수 출처(B-32), compression run 매핑(`strain` 채널) | 통과 |
| B-32 | (1.4) 치수 출처(api.md §4.5.1): 굽힘 잡은 `specimen` 그대로(1.3 픽스처에서 `fetched_hash` 불변), 압축 잡은 `run_effective`(instrument-dimensions `run_m`), `source = material` 치수 제외, `specimen_meta.dimension_sources` 채움 | 통과 |
| B-33 | (1.4) 정적 검사 `RECIPE_STP_SYMMETRY_INVALID`(굽힘·압축 레시피, stp + quarter → 거절, stp + none → 통과), 기존 active 레시피는 재검사 없음. `TestInput.compliance` 스키마·`COMPLIANCE_IDENTIFY_UNSUPPORTED`(압축 외·strain 채널·E 미고정) | 통과 |
| B-26 | (1.4) `run_scalars`·`InlineRun.scalars` → `RunRecord.scalars`, 중복·모르는 run → `SCALAR_INPUT_INVALID` | 통과 |
| B-27 | (1.4) 레시피 정적 검사: `RECIPE_FRICTION_PARAM_MISSING`, `RECIPE_MODEL_DIMENSION_INVALID`, `RECIPE_SYMMETRY_INVALID`(eighth·axisym), `RECIPE_SECTION_INVALID`(SECTION_SHELL 14·15), `RECIPE_RESPONSE_ID_MISSING`(2D 접촉) 픽스처 | 판정 일치 |
| B-28 | (1.4) 상태·이력 enum: `phase`·`progress.stage`·history `stage`에 `friction_check`, `J_components.scalar` | 통과 |
| B-29 | (1.4) 설정 예시 파일에 §6 1.4 키 전부와 기본값, 환경변수 덮어쓰기 | 통과 |
| B-30 | (1.4) 레지스트리: `mesh.yaml`·`optim.yaml`의 1.4 항목 로드, 비-J2 family 대역 플러그인 + `j2`만 지원 솔버 → `MATERIAL_FAMILY_UNSUPPORTED` | 통과 |
| B-31 | (1.4) 검증 순서: `kind: auto` 확정이 ⑤ 직후·⑦ 이전, `SOLVER_MODEL_UNSUPPORTED`는 ⑨ | 통과 |
| B-36 | (1.7) API 스키마: `InlineRun.curve_source`(`original`·`downsampled`·생략, 그 밖 값 400 `SCHEMA_INVALID`), 채널 점 수 > `api.inline_max_points` → 400 `CURVE_TOO_MANY_POINTS`(context `run_key`·`points`·`limit`), 상한 이하 20만 점 inline run이 잘리지 않고 `RunRecord.channels`에 그대로(길이·값 동일), `curve_source`가 `specimen_meta`에 들어가고 `fetched_hash`는 불변(1.6 픽스처 해시 유지) | 통과 |
| B-37 | (1.7) MatNexus 클라이언트: `/curve` 응답 `row_count` ≤ `matnexus.curve_max_points` → `curve_source = original`, 넘으면 `downsampled`(기록된 응답 픽스처 2건, `source_fetch = off`). (1.8 문구 정리 — 1.7 구현 규칙) `row_count` 없는 응답: 점 수 4999 → `original`, 5000 → `downsampled`(api.md §4.5.1). 1.6 픽스처의 채널·치수·`fetched_hash` 불변 | 통과 |
| B-38 | (1.7) 상태·이력: 엔진 대역이 `CONSECUTIVE_RUNS_FAILED`를 던지면 잡 `failed`·`error.code` 일치·history 보존, HistoryItem `stage_phase`·`run_detail` 저장·조회(없는 값은 null·`{}`), `engine.preflight`가 낸 `BUDGET_BELOW_RECOMMENDED`가 E3 응답 `warnings`에 실림 | 통과 |
| B-39 | (1.7) 설정: 예시 파일에 §6 「(1.7)」 키 전부와 기본값·환경변수 덮어쓰기, 범위 밖 값 → 설정 로드 오류: `alignment.output_elastic_min_steps` ∉ 정수 [1, 1000], `max_slope_knee_tol` ∉ [0.1, 0.5], `max_slope_search_shrink` ∉ (0, 1), `max_slope_search_max_iter` < 0, `noise_ratio_max` < 1, `noise_block_points`·`noise_min_blocks` < 2, `output_max_steps` ≤ 0(null 허용), `engine.stages.plastic.two_phase.first_fraction` ∉ [0.1, 0.9], `two_phase.min_plastic_slots` < 2, `engine.stages.joint.min_iterations` < 0, `engine.abort_consecutive_failures` < 0(정수, 0 = 끔), `output_rule`·`selection_objective`·`matnexus.source_fetch` 미정의 값, `matnexus.source_max_bytes`·`source_max_points`·`source_timeout_s` ≤ 0, `source_match_rel_tol` ∉ (0, 1e-3]. 새 `alignment.*`·`engine.*` 키가 `config_hash` 하위집합에 포함(값을 바꾸면 해시가 바뀜), `api.inline_max_points`·`solver.lsdyna.license_wait_patterns`·`license_acquired_patterns`·`matnexus.*`는 `config_hash` 밖(`matnexus.source_fetch` 적용값은 해석된 요청 → `request_hash`) | 통과 |
| B-40 | (1.7) **MatNexus `/source` 직접 조회**(api.md §4.5.2, testspec.md §5.5) — MatNexus 대역 서버(httpx 전송 대역 또는 로컬 HTTP 서버, 기록된 `TestRunDetailOut`·`CurvePointsOut`·원본 파일 픽스처 `tests/fixtures/matnexus/source/`): (a) Zwick `.tra` 꼴 20000행(변위 mm·힘 N·시간 s) + 같은 원본에서 LTTB 5000점으로 만든 `/curve` 응답 → `auto`에서 채널 길이 20000·값 = 원본 × 단위 배율(≤1e-12 상대), `curve_fetch = source`·`curve_source = original`, `/source` 요청 1회에 `Authorization` 헤더 포함; (b) `row_count` ≤ 5000 → `/source` 요청 0회, 1.6 픽스처와 같은 채널·`fetched_hash`; (c) 원본 404·`source_filename` 없음 → `require` 400 `SOURCE_NOT_AVAILABLE`(`cause` `http_404`·`no_source`), `auto` 잡 생성 + E3 `warnings`에 `SOURCE_FETCH_FALLBACK`(최상위 `run_id`, context `{reason, cause}` 일치)·`CURVE_DOWNSAMPLED_INPUT`; (d) sha256 불일치 → `SOURCE_NOT_AVAILABLE`(`sha256_mismatch`); (e) xlsx 바이트·단위 줄 없는 CSV·소수점 쉼표 → `SOURCE_FORMAT_UNSUPPORTED`(`cause` 일치, `source_filename`이 경로 조각 없는 basename); **MatNexus 파서 동작 일치**: 요약 줄 사이에 수치 한 줄만 있는 파일은 그 줄을 표로 보지 않음(연속 두 줄), 표 중간에 빈 칸·문자열 칸(`Unknown`)이 있는 행은 결측으로 남고 표가 이어짐(행 수 = `row_count`), 칸 수가 다른 잘린 마지막 줄은 건너뜀, 단위 `(mm)`·`[N]`·`sec`, CP1252로 저장한 `µm` 단위 파일(`parser_version` `zwick_tra:1`) 통과; (f) 단위 줄을 `m`로 바꾼 mm 파일·행 하나 뺀 파일·`/curve` 점이 놓인 행에서만 같고 나머지 행이 다른 두 열(모호) → `SOURCE_FORMAT_MISMATCH`(context `{cause, channel, candidates, rows, row_count}` 일치 — `candidates`는 열 번호 목록), 허용치 안에서 같은 두 열(같은 변위를 `mm`·`m`로 함께 적어 환산 값이 부동소수 차만 있는 열)은 하나로 보아 통과, 첫 점 변위 0·하중 0 행이 절대항으로 대응됨; **필수 채널**: 압축 run에 MatNexus가 계산한 `strain` 채널(원본에 열 없음)이 있어도 `displacement_channel` 생략(→ `displacement`)이면 통과하고 `strain`은 `_dropped_channels`, `displacement_channel = strain` 명시면 `auto` 대체 + 경고(`reason: SOURCE_FORMAT_MISMATCH`, `channel: strain`)·`require` 400; (g) `source_bytes` > 상한 → `SOURCE_TOO_LARGE`이고 `/source` 요청 0회, 메타보다 큰 본문을 보내는 대역 서버 → 받는 중 상한에서 끊고 `SOURCE_TOO_LARGE`, 행 수 > `source_max_points` → `SOURCE_TOO_LARGE`; (h) **전송 실패(사용자 결정 E1)**: `/source` 5xx(원본 파일이 저장소에 없어 내는 5xx 포함)·시간 초과·받는 중 연결 끊김 → `auto`는 잡 생성 + `SOURCE_FETCH_FALLBACK`(context 키 집합: `timeout`·`connection`이면 정확히 `{reason: UPSTREAM_UNAVAILABLE, cause}`, `http_5xx`면 `{reason, cause, http_status}`)·`CURVE_DOWNSAMPLED_INPUT`, `require`는 502 `UPSTREAM_UNAVAILABLE`(메시지에 `matnexus.base_url`·MatNexus 응답 본문 없음); `source_sha256`이 null인 run은 sha256 대조를 생략하고 통과; `/source` 401/403 → 모드 무관 502; `/curve`·run 메타 실패 → 모드 무관 1.6 규칙; (i) `inline_runs` + `source_fetch` → 400 `SCHEMA_INVALID`; (j) 설정 `matnexus.source_fetch = off`·요청 생략 → 1.6과 같은 요청 수·데이터, 요청값이 설정보다 우선; (k) 결과 `runs[].curve_fetch`와 경고가 엔진 대역 종단 흐름(B-11)으로 결과까지 전달(`tests/api/test_b40k_result_flow.py` — 결과 기록과 결합된 항목이라 워커 훅은 실제 엔진 `run_calibration`·`surrogate_beam`: 원본 성공 `source`/`original`, `auto` 대체(404·5xx·시간 초과) 시 결과 `SOURCE_FETCH_FALLBACK`이 E3 응답 경고와 code·test_key·run_id·context 일치·`CURVE_DOWNSAMPLED_INPUT`, `off`·inline) | 통과 |
| B-41 | (1.8) API 스키마·검증(api.md §4.2·§4.6.2·§4.7·§7.4): `elastic` 필드(`method`·`window`·`user_window`·`source`, 정의 밖 값 400 `SCHEMA_INVALID`), `ELASTIC_WINDOW_INVALID` 사유 4종(context `reason`), **명시** `elastic.method = direct` + 적용 밖(모드 B, frustum, stp, 신율계, 운동학 미선언 가짜 솔버, `dynamic` 가짜 TestSpec) → ⑨에서 400 `ELASTIC_METHOD_UNSUPPORTED`(context `{reason, test_key}`), 같은 잡을 요청 생략(설정 `direct`)으로 내면 201, `params.E.fixed_value` + `direct` 명시는 201, 해석된 요청(`request_hash`)에 `elastic` 기본값이 채워짐, `phase`·`progress.stage`·history `stage` 값 `elastic_direct` 저장·조회, 엔진 대역이 `ELASTIC_DIRECT_FAILED`를 던지면 잡 `failed`·`error.code` 일치 | 통과 |
| B-42 | (1.8) **MatNexus 채택 탄성률·선언 물성 조회**(api.md §4.5.3) — 기록된 `TestRunDetailOut`·`ProcessingResultOut[]`·`ProcessingScalarOut[]` 픽스처(`tests/fixtures/matnexus/processing/`, 공개 API 응답 모양만)와 대역 서버: (a) 굽힘 채택 결과(`flexural.modulus` `chord`) → `specimen_meta.matnexus_elastic` 필드 전부(값 SI·`kind`·`method`·구간·점·R²·`stale`·`recipe_key`·`warnings_count`), (b) `adopted_result_id` null → 처리 결과 조회 0회·`status: none`, (c) 압축 `compression.engineering` `source` `auto` + run 채널에 `strain` → `strain_source: strain`, `displacement` → 출처 조건 ⑥ 위반, (d) `options.method` 없음 → MatNexus 기본(`chord`·`secant`)으로 읽고 둘 다 ④ 위반 — 굽힘 기본 현 결과(`flexural_modulus_points` = 2)는 `eligible: false`·`ineligible_reason: method`(⑤보다 ④가 먼저), `regression`·`tangent`·`stress_window`이고 점 ≥ 5면 `eligible`, (e) `stale = true` → ③, (f) 탄성률 키 없음 → `no_modulus`, (g) 처리 결과 조회 5xx·시간 초과 → `status: failed`·잡 생성·경고 없음, `source = matnexus_adopted`면 502 `UPSTREAM_UNAVAILABLE`, (h) `matnexus_adopted` 조건 충족 → 해석된 요청에 `elastic.adopted = {run_id: {result_id, value}}`(채택 결과를 바꾸면 `request_hash`가 바뀜), 위반 → 400 `ELASTIC_SOURCE_UNAVAILABLE`(①–⑦ run별 `run_id`·⑧ 잡 단위, context 키 집합), inline run → `inline_run`, `fixed_value`와 함께 → `conflicts_fixed_value`, (i) 처리 입력의 `declared_poisson_ratio`·`declared_youngs_modulus` 수집, (j) `matnexus.elastic_reference_fetch: false` → 추가 호출 0회·`status: disabled`, (k) 조회 유무와 무관하게 `fetched_hash` 불변, 모드 B 잡은 조회하지 않음, (l) 값의 종류 = run 시험 종류(굽힘 run → `flexural_modulus`만, 압축 run → `compressive_modulus`만 읽음 — 다른 종류 키가 있어도 무시), `matnexus_adopted` 출처 조건을 종류마다 판정, (m) `femu`(설정 또는 요청) + `source = matnexus_adopted` → 400 `ELASTIC_SOURCE_UNAVAILABLE`(`method_femu`, 잡 단위)이고 MatNexus 처리 결과·입력 조회 0회(⑧을 조회 전에 판정 — 대역 서버가 5xx를 내도 502가 아니라 400), (n) 처리 결과 조회 성공·처리 입력 조회 실패 → `status: ok`·`declared_status: failed`·`declared_*` null·탄성률 값 유지(반대 경우도 독립) | 통과 |
| B-43 | (1.8) 설정: 예시 파일에 §6 「(1.8)」 키 전부·기본값, 범위 밖 → 설정 로드 오류: `engine.elastic_method` ∉ {`direct`, `femu`}, `engine.elastic_direct.joint` ∉ {`off`, `on`}, `on_failure` ∉ {`femu`, `error`}, `joint_e_bound_rel` ∉ (0, 0.5], `min_points` < 3(정수), `se_rel_warn`·`halves_tol`·`prop_limit_dev` ≤ 0, `band_stress_floor` ∉ [0, 1), `prop_limit_window`·`stress_band` 아닌 0 ≤ a < b ≤ 1, `iso_strain_window` 아닌 0 ≤ lo < hi, `prop_limit_iterations` < 1, `friction_beta_coeff`·`friction_warn_beta`·`friction_update_tol` < 0, `testspec.{bending,compression}.elastic_window` ∉ {`max_slope_band`, `prop_limit`, `iso_chord`, `stress_band`}(`user`는 요청 전용). (μ 입력 기본) `testspec.compression.friction_default` ∉ {`fixed`, `identify`}, `mu_recommended` 값 < 0·비유한 또는 키가 `polymer`·`metal`·`elastomer` 밖, `matnexus.material_class_aliases` 값이 세 종류 밖 또는 **설정 안 라벨이 정규화(대소문자·앞뒤 공백 무시) 뒤 겹침**(예 `Metal`·` metal` → 로드 오류). `material_class_aliases`는 기본 표(api.md §4.5.1)와 라벨 단위 병합 — 설정 `{plastic: elastomer, PC: polymer}`이면 `plastic`만 elastomer로 바뀌고 `pc`가 더해지며 나머지 기본 라벨(`plastics`·`metal` 등)은 그대로(설정 값이 기본 표보다 우선). `engine.*`·`testspec.*` 새 키는 `config_hash`에 들어가고(값을 바꾸면 해시가 바뀜) `matnexus.elastic_reference_fetch`는 밖. **기본값 사본 일치**(1.7 독립 Verifier 비차단 권고): 설정 없는 호출·시험 대역용으로 코드에 둔 기본값 사본 — `engine/alignment.py` `DEFAULTS`(키마다), `matnexus/source.py` `SourceOptions`(`matnexus.source_*` 4개), `engine/evaluate.py` 연속 실패 n_f 대체값(5 = `engine.abort_consecutive_failures`), 1.8에서 새로 두는 `engine/elastic_direct.py` 기본값 — 이 `core/config.py` 기본값과 같다(시험 하나가 사본 전부를 대조) | 통과 |
| B-44 | (1.8) 결과 다중 카드 저장·제공(사용자 결정 F3): 엔진 대역이 `slots[].cards[]` 2개를 낸 결과를 E6이 그대로 돌려주고(`card_blocks` = 주 카드), artifact `card_lsdyna`·`card_blocks_json` 카드별 등록·`ArtifactRef.modulus_kind`·다운로드, 카드 1개 결과는 1.7 클라이언트 스키마로 검증해 통과(새 키 무시). **DB 마이그레이션**(deploy.md §3.6): `user_version` 2 → 3(`artifacts.modulus_kind` 열 추가), 1.7 DB 픽스처에서 기존 artifact 행 `modulus_kind` NULL·다운로드 정상, 백업 생성·실패 롤백(B-17 방식), 마이그레이션 전 DB에 doctor D06 「마이그레이션 필요」, `SCHEMA_VERSION` 3 | 통과 |
| B-45 | (1.8) **압축 μ 입력 기본 — API**(api.md §4.2·§4.3·§4.5.1·§4.6·§7.4, A-16): (a) `SlotInput.material_class` 스키마(`polymer`\|`metal`\|`elastomer`, 그 밖 400 `SCHEMA_INVALID`), (b) 압축 μ 없음 + 슬롯 값 있음 → MatNexus 재료 조회 0회·권장값·E3 응답 `warnings`에 `FRICTION_RECOMMENDED_USED`, (c) 슬롯 값 없음 → `GET /api/materials/{material_id}`(run의 `material_id`) `family` 라벨을 별칭으로 유도(대소문자·공백 무시, 예 `Metal` → metal, `플라스틱` → polymer, `Rubber` → elastomer), 설정 `matnexus.material_class_aliases` 라벨 단위 병합(설정 라벨 우선, 나머지 기본 라벨 유지), μ가 있거나 슬롯 값이 있으면 호출 없음(대역 서버 호출 수), 요청 하나에서 서로 다른 `material_id`마다 1회(같은 재료의 run·시험은 한 번만 — api.md §4.6), (d) 400 `FRICTION_VALUE_REQUIRED` — `no_material_class`(재료군 빈 값)·`class_conflict`·`unmapped_family`(예 `Ceramic`, context `family`)·`inline_runs`(슬롯 값 없는 inline 시험 — 같은 잡의 MatNexus 시험은 따로 해석), `details[].test_key`, 메시지에 μ·재료 종류 입력 안내, ⑤ 실패처럼 ⑥ 이후·탄성 출처 조건 사유가 함께 나오지 않음(api.md §4.7), (d′) 1.8 기본에서 `friction`을 생략한 시험을 `share_with` 대상으로 둔 요청 → 400 `FRICTION_SHARE_INVALID`, (e) 재료 조회 실패 → 502 `UPSTREAM_UNAVAILABLE`, (f) 해석된 요청(`request_hash`)에 `friction = {mode: fixed, value, source, material_class, class_source}` — 같은 요청·같은 재료군이면 같은 해시, 재료군 라벨이 바뀌어 종류가 바뀌면 해시가 바뀜, (g) 굽힘 시험·`mode = identify`·`share_with` 요청은 1.7과 같은 검증 결과, (h) 설정 `testspec.compression.friction_default: identify`면 생략 = 식별, 값 없는 `{mode: "fixed"}` = 해석된 요청에 1.7처럼 그대로(권장값·경고·400·재료 조회 0회 — 대역 서버 호출 수), 생략된 `share_with` 대상도 통과 | 통과 |

## 6. 설정 파일

- 파일: `MATOBSERVER_CONFIG`(기본 `./config/matobserver.yaml`). 환경변수 덮어쓰기 `MATOBSERVER__<SECTION>__<KEY>`(대문자, `__` 구분). 비밀값은 `env:VAR` 참조 허용, (1.3) `file:<경로>` 참조 허용(deploy.md §2.4).
- 환경별 값(경로·배치 스크립트·코어 수·임계값)은 코드에 쓰지 않고 아래 키로만 둔다. 기본값은 각 계약 문서 표의 괄호 값.

| 섹션 | 주요 키 | 정의 문서 |
| --- | --- | --- |
| `paths` | `data_dir`, `work_dir` | 이 문서 §4.5 |
| `runtime` | (1.3) `pid_dir`(기본 `<paths.data_dir>/run`) | deploy.md §2.1 |
| `logging` | (1.3) `dir`, `max_bytes`(10 MiB), `backups`(5) | deploy.md §1.8 |
| `doctor` | (1.3) `min_free_bytes`(10 GiB), `command_timeout_s`(10) | deploy.md §2.2 |
| `jobstore` | `sqlite_path` | |
| `api` | `host`, `port`, `page_default_limit`, `page_max_limit`, `idempotency_ttl_s`, `max_tests_per_job`, `max_runs_per_test`, `max_slots`, (1.7) `inline_max_points`(200000) | api.md |
| `auth` | `service_tokens[]`, `admin_tokens[]` | api.md §2 |
| `files` | `max_bytes` | api.md §4.1 |
| `artifacts` | `retention_days` | api.md §6 |
| `matnexus` | `base_url`, `token`, `timeout_s`, `curve_max_points`, (1.3) `probe_path`(`/api/test-runs?limit=1`), (1.7) `source_fetch`(`auto` \| `require` \| `off`; `off` = 1.6), `source_max_bytes`(52428800), `source_max_points`(200000), `source_timeout_s`(120), `source_match_rel_tol`(1e-6 — 열 대조 허용치 r, 절대항 r·(그 채널 `/curve` 값의 최대 절댓값)과 결합, testspec.md §5.5), (1.8) `elastic_reference_fetch`(true — MatNexus 채택 탄성률·선언 물성 조회, api.md §4.5.3. `config_hash` 밖), (1.8 μ 입력 기본) `material_class_aliases`(`{라벨: 종류}` — 재료군 라벨 → `polymer`·`metal`·`elastomer`, 기본 표 api.md §4.5.1과 라벨 단위 병합·설정 우선, 설정 안 라벨 정규화 중복은 로드 오류 — B-43. `config_hash` 밖 — 유도된 종류·μ는 `request_hash`에 들어감) | api.md §2·§4.5.1·§4.5.2·§4.5.3, result.md §7.1, testspec.md §5.5 |
| `worker` | `cancel_poll_s`, (1.3) `heartbeat_s`(10) | api.md §4.12 |
| `registry` | `paths` | plugins.md §2 |
| `recipes` | `store_dir`, `max_bundle_bytes`, `max_unpacked_bytes`, `max_files` | recipe.md §2 |
| `recipe_verify` | `min_points`, `unit_ratio_tol`, `max_initial_penetration_m`, `max_initial_force_ratio`, `mesh_convergence_tol`, `reference_curve_tol` | recipe.md §7.2 |
| `cli` | `server_url`, `poll_interval_s` | recipe.md §6 |
| `solver` | `run_timeout_s`, `kill_grace_s`, `poll_interval_s`, `keep_d3plot`(best\|all\|none), `keep_all_files`, `d3plot_frames`, `implicit.t_end_s`, `explicit.loading_velocity_m_s`, `explicit.max_ke_ratio`, `license_retry.{interval_s,max_wait_s}` | plugins.md §4.2, testspec.md |
| `solver.lsdyna` | (1.3) `executable`(선택, 버전 정보 읽기용), `version_command`(선택, 실행 없이 버전 출력), `batch_command`(인자 템플릿 리스트, Windows .bat 예 `["cmd", "/c", "{script}", "i={main}"]` — LS-DYNA 인자 문법 `i=`), (1.4) `batch_env`(맵, 값 치환 `{ncpu}` 등, 기본 `{"MO_NCPU": "{ncpu}"}` — 배치 스크립트 자식 프로세스 환경변수, 사내 MPP 배치 대응), `script`, `mode`(smp\|mpp), `ncpu`(기본 4), `precision`, `termination_patterns`, `license_error_patterns`, `version_pattern`, (1.7) `license_wait_patterns`(`[]` — 정규식 목록, 비면 분류 없음, G3-16), `license_acquired_patterns`(`[]` — 라이선스 획득 문구, 있으면 대기로 분류하지 않음) | plugins.md §4.2 |
| `mesh` | `max_elements`, `min_scaled_jacobian`, `max_aspect_ratio`, `volume_rel_tol_parametric`, `volume_rel_tol_stp`, `gmsh_threads`(1), `jig.rigid_E_pa`(2.1e11), `jig.rigid_poisson`(0.3), `jig.rigid_density_kg_m3`(7850), (1.4) `jig.platen_size_factor`(2.0) | plugins.md §5.4·§4.4.1, 이 문서 §2 |
| `geometry` | `layer_sum_rel_tol` | api.md §4.4 |
| `engine` | `default_solver`, `default_plasticity_mode`, `default_seed`, `stages.elastic.optimizer`(lsq), `stages.plastic.optimizer`(lsq, 1.1), `stages.joint.enabled`(true, 1.2), `stages.joint.optimizer`(lsq), `stages.joint.max_evaluations`(null → (1.7) max(ceil(0.2·N), `min_iterations`·(d_j + 1)) — 1.6은 ceil(0.2·N), 명시값은 하한 없이 그대로, testspec.md §8.2), `stages.joint.e_bound_rel`(0.05), (1.0 별칭) `elastic_stage.optimizer`·`plastic_stage.optimizer`, `stagnation.{k,rel_tol}`, `abort_if_initial_all_failed`, (1.4) `stages.friction_check.enabled`(true), `multi_test.rate_ratio_warn`(10.0), `multi_test.temperature_tol_k`(5.0), `multi_test.zero_uncalibrated_compression_elastic`(true), (1.7) `selection_objective`(`residual_sq`; `j_plus_reg` = 1.6), `stages.joint.min_iterations`(3, 정수 ≥ 0; 0 = 1.6. `stages.joint.max_evaluations` 명시값이 있으면 하한 미적용), `stages.plastic.two_phase.enabled`(true), `stages.plastic.two_phase.min_plastic_slots`(2, 정수 ≥ 2), `stages.plastic.two_phase.first_fraction`(0.4, 범위 0.1–0.9), `abort_consecutive_failures`(5, 정수 ≥ 0; 0 = 끔), (1.8) `elastic_method`(`direct`; `femu` = 1.7), `elastic_direct.joint`(`off`; `on` — G3-17), `elastic_direct.joint_e_bound_rel`(0.02, (0, 0.5]), `elastic_direct.on_failure`(`femu`; `error`), `elastic_direct.min_points`(5, 정수 ≥ 3), `elastic_direct.se_rel_warn`(0.0125), `elastic_direct.halves_tol`(0.15), `elastic_direct.band_stress_floor`(0.1, [0, 1)), `elastic_direct.prop_limit_dev`(0.01), `elastic_direct.prop_limit_window`([0.1, 0.8]), `elastic_direct.prop_limit_iterations`(2, 정수 ≥ 1), `elastic_direct.iso_strain_window`([0.0005, 0.0025]), `elastic_direct.stress_band`([0.1, 0.4]), `elastic_direct.friction_beta_coeff`(0.7 — G3-18), `elastic_direct.friction_warn_beta`(0.005), `elastic_direct.friction_update_tol`(0.003, ≥ 0 — K1, testspec.md §8.9.9 순위 2) | plugins.md §4.1, testspec.md §8·§8.2·§8.4·§8.5·§8.7·§8.8·§8.9 |
| `budget` | `default_max_evaluations`, `max_evaluations_limit`, `default_max_wall_time_s` | api.md §4.6 |
| `alignment` | testspec.md §5 표의 키 전부, (1.4) §5.2 `toe_method`(`force_window`), `max_slope_window_frac`(0.02, 범위 0.001–0.05), `max_slope_band`(1.4–1.5: 0.9, **1.6: 0.7**), (1.6) `max_slope_slope_tol`(0.03), (1.7) `max_slope_knee_tol`(0.25, 범위 0.1–0.5), `max_slope_search_shrink`(0.5, 범위 (0, 1)), `max_slope_search_max_iter`(8, 정수 ≥ 0; 0 = 검사 끔 = 1.6), `noise_block_points`(8, ≥ 2), `noise_min_blocks`(32, ≥ 2), `noise_ratio_max`(1.5, ≥ 1), `output_rule`(`region`; `grid_min` = 1.6), `output_elastic_min_steps`(**20**, 12-03 메인 결정 — 1.7 초안 12, 범위 1–1000; 적용값 = max(설정값, 4·`toe_fit_min_points`)), `output_max_steps`(null 또는 > 0) | testspec.md §5·§5.2·§5.3·§5.4 |
| `objective` | `region_weights`, `shortfall_penalty`, `failed_run_J`, `scalar_floor`, (n차 예약) `similarity`, (1.4) `scalar_baseline_floor_rel`(0.01) | testspec.md §8 |
| `cases` | `dimension_merge_rel_tol` | testspec.md §9.1 |
| `identifiability` | `precheck_mode`, `min_points_per_param`, `post_fit`, `fd_step_rel`, `max_extra_evals`, `corr_threshold`, `min_sensitivity`, `max_condition`, (1.4) `friction_corr_threshold`(0.9), `friction_vif_r2_threshold`(0.95) | testspec.md §9 |
| `testspec.bending` | `prefer_deflection`(기본 false — 크로스헤드 기본, 결정 2026-11-08), `min_span_ratio`, `beam_theory_span_ratio`, `overtravel_ratio`, `min_eps_p0`, `rate_from_time_channel`(true), (1.4) `dimension_source`(`specimen`), (1.8) `elastic_window`(`prop_limit`) | testspec.md §10·§8.9, api.md §4.5.1 |
| `testspec.compression` | (1.4) `prefer_strain`(false), `min_aspect_ratio`(0.2), `buckling_aspect_ratio`(2.5), `frustum_max_half_angle_deg`(30), `area_check_rel_tol`(0.02), `overtravel_ratio`(0.05), `max_nominal_strain`(0.6), `toe_method`(`max_slope`), `mu_bounds`([0.0, 0.5]), `mu_initial`(0.1), `mu_check_values`([0.0, 0.3]), `mu_sensitivity_tol_floor`(0.005), `mu_sensitivity_noise_factor`(3.0), `barrel_weight`(0.5), `min_eps_p0`(0.01), `flow_hint_points`(16), `rate_from_time_channel`(true), `dimension_source`(`run_effective`), `valid_range_volume_percentile`(90), `compliance_bounds_m_per_n`([1e-9, 1e-5]), (1.8) `elastic_window`(`max_slope_band`), (1.8 μ 입력 기본) `friction_default`(`fixed`; `identify` = 1.4–1.7 동작 — 생략 = 식별, 값 없는 `fixed` = 레시피 `fric`, api.md §4.6 「1.7 재현 설정」), `mu_recommended`({polymer: 0.05, metal: 0.3, elastomer: 0.4}) | testspec.md §13·§8.9, api.md §4.5.1 |
| `material` | `default_density_kg_m3`, `default_E_range_pa`, `default_sigma_y_range_pa`, `mat024.max_strain`, `mat024_coeff.default_law`, `mat024_table.nodes`, `mat024_table.first_node_strain`(0.002, 1.1), `mat024_table.smoothing_weight`(0.01, 1.2), (1.4) `mode_b.max_plastic_slots`(2) | plugins.md §4.3, api.md §4.3, testspec.md §8.6 |
| `result` | `table_points`, `table_spacing`, `table_first_step`, `extrapolate_to_strain`, `extrapolation_method`, `at_bound_tol` | result.md §2–3 |
| `uncertainty` | `per_specimen_refit`, `refit_max_evaluations` | result.md §4.4 |
| `verify` | `roundtrip_enabled`, `roundtrip_tol`, `roundtrip_strain`; `explicit_check.enabled`(false), `explicit_check.elform`(1), `explicit_check.hourglass.ihq`(6), `explicit_check.hourglass.qm`(0.1), `explicit_check.loading_velocity_m_s`(0.5), `explicit_check.max_ke_ratio`(0.05), `explicit_check.max_region_error`(0.05), `explicit_check.max_peak_rel_diff`(0.05), `explicit_check.run_timeout_s`(null) | result.md §4.9·§4.12, testspec.md §8.1 |

(1.7) 최적화기 옵션은 설정 파일이 아니라 레지스트리 `config/plugins.d/optim.yaml`의 `defaults`에 둔다: `lsq` `fd_step_min_phys_rel`(0.01; 0 = 1.0.0 동작), `fd_step_max_unit`(0.25), `frozen_max_stalls`(8) — plugins.md §4.1. 레지스트리 기본 옵션은 해석된 요청(`request_hash`)에 들어가 `input_hash`에 반영된다.

`budget.default_max_evaluations`, `budget.max_evaluations_limit`, `default_max_wall_time_s`, `solver.run_timeout_s`는 plan 미결(해석 예산)이라 예시 파일에 자리표시값(`120`, `300`, `172800`, `3600`)과 주석 「미결」을 둔다.

## 7. 결정 추적표

decisions.md·plan.md 확정 사항이 어느 계약에 반영됐는지.

| 결정(날짜) | 반영 위치 |
| --- | --- |
| 패키지명 `matobserver` (10-24) | 이 문서 §1 |
| 1차 굽힘·2차 압축·n차, 계약 추가만·`schema_version` (10-24) | api.md §9, testspec.md §11, 각 파일 첫 줄 |
| 플러그인 5종 분리, 엔진 무수정 (10-24) | plugins.md 전체, 이 문서 §1 의존 방향 |
| 솔버 중립 1차 산출물(E, ν 입력 기록, σ–εp 테이블 + 유효 범위·시험 종류·가정·잔차), LS-DYNA 카드 2차 (10-24) | result.md §2–5 |
| 기본 카드 MAT_001(E)·MAT_024(탄소성), 그 외 옵션 (10-24) | plugins.md §4.3, result.md §2 `derived` |
| MatNexus 어휘(SI) 채택, 별도 중립 포맷 없음 (10-24) | api.md §4.5, testspec.md §10.1, result.md §7.1 |
| MatNexus 무수정, 결과 반입은 협의 (10-24) | result.md §7.3·§8, api.md §10 U-1 |
| SQLite JobStore, API·워커 분리, 워커 1개 (10-24) | api.md §5, 이 문서 §1 `jobs/`, §5.4 B-5 |
| 대용량 파일만 작업 폴더, `artifact_id`로만 제공 (10-24) | api.md §6, result.md §6, 이 문서 §4.5 |
| API `POST /v1/files`, `GET /v1/calibrations`, `GET /v1/artifacts/{id}` (10-24) | api.md §3 E2·E4·E9 |
| STP 오픈소스 메셔, 키워드 writer 자체 작성 (10-24) | plugins.md §4.4, 이 문서 §1 `mesh/`·§2 |
| 사내 배치 스크립트 래핑 (10-24) | plugins.md §4.2 `run`, 이 문서 §6 `solver.lsdyna` |
| 정렬·재샘플링 8단계 1차부터 (10-24) | testspec.md §5 |
| 고속: 시간 기준축 + explicit, n차 (10-24) | testspec.md §5(2·3·6단계), §11 |
| 압축 μ 기본 식별 변수(2차) (10-24) — **(1.8) μ 입력 기본(12-03)으로 대체, 식별은 선택 기능** | api.md §4.6 Friction, testspec.md §11 |
| 레시피 `recipe_id@version` 불변, 파라미터형도 레시피 (11-08) | recipe.md §1·§5 |
| 레시피 등록·폐기 관리자 전용, 폴더+CLI+관리자 토큰 API (11-08) | recipe.md §6, api.md §2·§8 |
| 크로스헤드 기본, C 레시피 등록(식별 변수 아님), 처짐계 옵션 (11-08) | testspec.md §6–7, recipe.md §4.8, result.md §4.6 |
| 재료 슬롯 목록(모드 A·B) (11-08) | plugins.md §3, api.md §4.3, recipe.md §4.4 |
| 1차 모드 A 전체 + 모드 B 탄성, 식별성 진단, 다중 시험 동시 피팅 (11-08) | api.md §4.3 1차 제약, testspec.md §8–9, result.md §4.5, 이 문서 §5.3 O-6·O-7 |
| (plan) 입력 검증 실패 400 | api.md §4.7·§7.4 |
| (plan) 잡 상태 5개 | api.md §5 |
| (plan) 2단계 식별 E → 탄소성, BO 기본, 계수/테이블 모드 | plugins.md §3 R8·§4.3 |
| (plan) 종료 조건(예산 N, 연속 k회 정체) | plugins.md §4.1 |
| (plan) 실패 해석 페널티 J | testspec.md §8 |
| (plan) implicit 우선·수렴 실패 시 explicit 자동 전환, 1회 시간 상한 | plugins.md §4.2, recipe.md §4.2 |
| (plan) 1/4 대칭, STP 요소 수 상한 | recipe.md §4.2 `symmetry`, plugins.md §4.4 `max_elements` |
| (plan) d3plot 최적점만 보존, 작업 폴더 내부 삭제 | plugins.md §4.2 `cleanup`, 이 문서 §4.5 |
| (plan) Verifier 1요소 왕복, 외삽 표시 | result.md §3.2·§4.9 |
| (plan) 등가 물성 메타(구성·하중 모드) | result.md §4.7 |
| (plan) 대리모델 솔버 = 계약 테스트 기준 구현, 4는 대리모델로 먼저 검증 | plugins.md §2, 이 문서 §5.3 O-4·O-5 |
| (plan) MatNexus 폴링(콜백 없음) | api.md §4.9 (E5 폴링) |
| (사용자 승인 2026-11-08) explicit 재현 검사 1차 옵션, 경고 전용 | api.md §4.6.1, plugins.md §4.2 RunOverrides·S12, testspec.md §8.1, result.md §4.12, 이 문서 §4.6·§6 |
| (사용자 승인 2026-11-08) 기준 변형률속도·속도 의존 미식별 표기, n차 확장 | plugins.md §4.5 RateInfo·T9, testspec.md §10.6·§11, result.md §4.13 |
| (사용자 결정 2026-11-09) Windows 배포는 PowerShell 설치 스크립트 | deploy.md 전체, 이 문서 §1·§5.4 B-15–B-20·§6 |
| (plan) 레시피 등록 검증 항목(dry-run, 관통, 메시 수렴, 질량 스케일링·감쇠·하드코딩 재료 경고) | recipe.md §7.2 |
| (1.4) 압축 μ 기본 식별 변수(10-24) — 값 있으면 고정, 시작 시 μ = 0·0.3 민감도 체크(plan) — **(1.8) μ 입력 기본(12-03)으로 대체: 체크는 식별(선택 기능) 시험만** | testspec.md §8.4·§13.5, plugins.md R9·R12, api.md §4.6, result.md §4.1 |
| (1.4) 2차 압축 착수: MatNexus 치수·하중 곡선 기준, 원기둥·육면체 우선, 원뿔대·STP 요청 입력 경로(11-30) | testspec.md §13.1–§13.2, api.md §4.4·§4.5.1, matnexus-integration.md R5 |
| (1.4) 재료모델 인터페이스 비-J2(초탄성·크러시블 폼·cohesive) 확장 지점만 예약(11-30) | plugins.md §1·§4.3.1, result.md §2 `material_family` |
| (1.4) 솔버 LS-DYNA 기본 유지(11-30) | plugins.md 플러그인 표, §4.2(축대칭·2D 접촉은 LS-DYNA 기능으로) |
| (1.4, plan) 축대칭 2D(원기둥·원뿔대), 1/8·1/4 대칭(육면체) | recipe.md §4.2–§4.4, plugins.md §4.4.1, 이 문서 §2.1 |
| (1.4, plan) 배럴링 스칼라 응답, 모드 B 탄소성 2차 해제 | testspec.md §13.6·§8.6, api.md §4.3 |
| (1.4) 계약 1.4 쟁점 3건: 시험 종류별 치수 출처, 새 test_type 응답 enum 값 MINOR, 미교정 압축 탄성 가중 자동 0·C 식별 옵션(11-30) | api.md §4.5.1·§9·§10 A-8·A-10, testspec.md §8.5·§13.1·§13.5.1, result.md §4.1 |
| (1.4) 압축 육면체 1/8 대칭(11-30) | testspec.md §13.2, recipe.md §4.2 |
| (1.7) G4 압축 대상은 폴리머만, 금속형은 가드·경고부터(12-01) | testspec.md §5.2 「맞춤 구간 직선성 검사와 탐색 영역 축소」·T-18, result.md §4.10, 이 문서 §5.3 O-41 |
| (1.7) 시험 곡선 원천은 MatNexus `/source` 원본, `/curve`는 LTTB(12-01) | api.md §4.5·§4.5.1·§4.5.2·A-11(inline + `/source` 직접 조회, 12-02), testspec.md §5.4·§5.5, 이 문서 O-42·B-36·B-37 |
| (1.7) G4 통과 = matobserver API 직접 제출 + 결과 수동 반입(12-01) | api.md §4.5 원본 곡선 제출 규칙·A-11, result.md §7.3(변경 없음) |
| (1.7) O-28: 모드 B plastic 2구간, MaterialModel이 1구간 고정 변수 선언, 모드 A 비트 동일, 기준 완화 없음(12-01) | testspec.md §8.7, plugins.md §4.3 `plastic_phase1_fixed`, 이 문서 O-45 |
| (1.7) joint 예산 하한 3·(d+1), 예산 부족 경고(12-01) | testspec.md §8.2, result.md §4.8·§4.10, 이 문서 O-46 |
| (1.7) 설계 검토 H3·H4·H5·M1(12-01) | testspec.md §5.3·§8·§8.8, plugins.md §4.1(`lsq` 1.1.0)·§4.2, api.md §7.3, 이 문서 O-43·O-44·O-47·S-22 |
| (1.7) O-23 구성 E 기준 신설 중앙 ≤0.75%·최대 ≤1.5%(12-02) | 이 문서 O-23·O-24·O-48 |
| (1.7) 선택 목적 Φ 기본 켬, 굽힘 O-5 초과 시 1.6 규칙으로 되돌려 원인 분리(12-02) | testspec.md §8 표, 이 문서 O-48(분리 절차) |
| (1.7) 연속 실패 차단 시 잡 실패, 유효 최적점 마무리는 이후 버전(12-02) | testspec.md §8.8·T-20, api.md §7.3·A-12 |
| (1.7) matobserver의 MatNexus `/source` 직접 조회(inline 원본 제출 유지)(12-02) | api.md §4.5.2·§7.4·A-11·A-13, testspec.md §5.5·T-22, result.md §4.1·§4.10, deploy.md §3.5, 이 문서 B-40·G4-1 |
| (1.7) O-25 (a) 집합 5개 미만이면 중앙값 판정 생략·기록만, 시드별 판정 유지 — 1.6 대비 해석 변경(12-02) | 이 문서 O-25 |
| (1.7) `matnexus.source_fetch` 기본 `auto`(12-02) | api.md §4.2·§4.5.2·A-13(확정), deploy.md §3.5, 이 문서 §6·G4-1 |
| (1.7) joint `max_evaluations` 명시값 우선(하한 미적용) + 명시값 < 하한이면 `BUDGET_BELOW_RECOMMENDED`(12-02) | testspec.md §8.2, result.md §4.8·§4.10, 이 문서 O-46·§6 |
| (1.7) E1: `auto`에서 `/source` 전송만 실패(5xx·시간 초과·원본 파일 없음으로 인한 5xx)하면 `/curve` 대체 + `SOURCE_FETCH_FALLBACK`(`reason: UPSTREAM_UNAVAILABLE`), `require`만 502(12-02) | api.md §4.5.2·§7.2·A-13, testspec.md §5.5, result.md §4.10, 이 문서 B-40 (h) |
| (1.7) E2: O-23·O-24 E 기준을 나머지 구성(O-23 h₀/D₀ 1.5, O-24 μ 0.05·0.3, coeff·table, 13시드, 5000·2000점)에서 측정한 뒤 확정 — 넘는 구성은 기준을 바꾸지 않고 사용자 결정(12-02) | 이 문서 O-48 「E 기준 전 구성 측정」 |
| (1.7) O-23·O-24 E 기준 점 수별: 5000점 중앙 ≤0.75%·최대 ≤1.5%, 2000점 변형 중앙 ≤0.75%·최대 ≤2.0%(12-02) | 이 문서 O-23·O-24·O-48 |
| (1.7) 메인 결정 M: `lsq` 1.1.0 시험점 채택을 1.0.0처럼 목적값 비교로 복원, 벌점 시험점 거절은 중심이 벌점이 아닐 때만(12-02) — **중심 방식 추적·전환 시 전체 재측정 부분은 아래 폴백 격리 제거로 대체** | plugins.md §4.1·O12, testspec.md §8.8 |
| (1.7) `lsq` 1.1.0 explicit 폴백 격리 제거 — 오염 = 벌점 평가만, 폴백 평가는 1.0.0처럼 사용; `components.fallback_used`·`FALLBACK_COMPONENT_KEY`·`fallback_key`·`center_switches`·`fallback_center_iterations` 삭제, 폴백 기록은 history·결과·경고·엔진 로그만, 로그 `opt_stop`은 최적화기 정지가 예산 소진보다 우선(12-02, 통합 Verifier 3차: 시간 변동·간헐 폴백에서 수렴 회귀 반복) | plugins.md §4.1·O10·O12, testspec.md §8.8, result.md §4.8·§4.10, 이 문서 O-44·O-47·V-17 |
| (1.7) 12-03 메인 결정: `lsq` `degraded`(`OPTIMIZER_STOP_DEGRADED`)는 종료 시점 상태로 판정 — `frozen` 종료, 끝날 때 고정 열 또는 마지막 반복 스칼라 전환, `zero_objective` 제외, 누적 카운터는 기록만 | plugins.md §4.1 `diagnostics()`·O12·O13, testspec.md §8.8, result.md §4.8·§4.10, 이 문서 O-47 |
| (1.7) 12-03 메인 결정: 출력 간격 `region`의 n_e = max(`output_elastic_min_steps`, 4·`toe_fit_min_points`), 기본 20(초안 12 — 금속형 `elastic` 단계 해석측 맞춤 점 부족) | testspec.md §5 7단계·§5.3·T-21, 이 문서 O-43·§6·G3-15, deploy.md §3.5 |
| (1.7) 12-03 구현 기록: O-48 판정 결과(1.7 기본 설정 G2 전 항목 기준 안), joint 예약 참고 수치 정정(굽힘 O-5 table 24 → 30, O-23 32 → 32, O-24 32 → 33) | 이 문서 O-46·O-48·V-17, testspec.md §8.2 |
| (1.8) D1 탄성 직접 산정은 계약 1.8(MINOR, 패키지 0.8.0)로 분리, 1.7 위에 얹음(1.7 항목 유지)(12-02) | 모든 계약 머리말·변경 이력, deploy.md §3.1·§3.6 |
| (1.8) D2 모드 A 기본 `engine.elastic_method = direct`, `femu` = 1.7 비트 동일(재현 키), 모드 B·frustum·stp는 femu(12-02) | testspec.md §8.9.1·§8.9.2, api.md §4.6.2·A-14, deploy.md §3.6, 이 문서 O-49·O-54·§6 |
| (1.8) D3 direct의 joint 기본 끔 + G3 게이트(LS-DYNA 가상 시험에서 joint ±2% E와 직접 E 차 > 0.5%면 기본 켬)(12-02) | testspec.md §8.9.11·T-25, 이 문서 G3-17·O-55 (b)·§6 `elastic_direct.joint` |
| (1.8) D4 압축 μ 식별로 E가 정해지면 직접 E는 시작점, joint로 E 정밀화(E 범위가 마찰 보정 범위를 덮음)(12-02) | testspec.md §8.9.2·§8.9.9·§8.9.11 (i), 이 문서 O-55 (c) |
| (1.8) D5 MatNexus 채택 E는 대조값, 출처 선택은 조건부(채택·비낡음·방법·점 수·압축계)(12-02) — 3% 경고는 F2로 삭제 | testspec.md §8.9.12·T-26, api.md §4.5.3·§4.6.2·A-15, result.md §4.14, 이 문서 B-42·O-56 |
| (1.8) F1 탄성계수는 시험 종류(모듈러스 종류)별로 그 시험에서만: 굽힘 = flexural, 압축 = compressive(μ 식별 압축은 압축 안에서 FE 정밀화, 굽힘 E로 닫지 않음). 다중 시험은 각 FE를 자기 종류 E로, 소성만 공동(12-02) | testspec.md §8.9.1·§8.9.2·§8.9.9·§8.9.11·T-27, plugins.md §3 R13·§4.5.1 `modulus_kind`, 이 문서 O-49(O-27 카드별 기준)·O-52 (f)·O-55 (e) |
| (1.8) F2 출처가 다르면 출처대로 저장(인장·굽힘·압축 모듈러스 종류별, 직접 산정·MatNexus 채택·사용자 지정 출처별), 종류가 다른 값은 비교·경고하지 않음, `ELASTIC_MATNEXUS_MISMATCH` 삭제, MatNexus 출처 조건은 같은 종류만(12-02) | testspec.md §8.9.10·§8.9.12, api.md §4.5.3, result.md §4.10·§4.14 `moduli`, 이 문서 O-56·B-42 (l)·§6 |
| (1.8) G1 O-27형 압축 카드 E 기준 = 압축 기준(단독 압축 O-24와 같은 중앙 ≤0.75%·점 수별 최대). 1.7 O-27 E 기준(0.5%)은 굽힘과 E 공유 시절 기준이라 압축 카드에 적용하지 않음 — 완화가 아니라 기준 대상 변경, 여유 0.03%p 리스크 유지(12-03) | 이 문서 O-49, 계획서 §7 |
| (1.8) G2 같은 요청에 사용자 입력 μ 압축(결정 원문 「μ 고정 압축」 — 12-03 결정으로 요청 `friction.value` 압축만, 메인 해석으로 결합에 남은 것만 — 아래 행)과 μ 식별 압축이 함께면 μ 식별 압축의 E는 사용자 입력 μ 압축의 직접 E(**joint 없음** — D4 강제 joint도, (ii) 설정 `engine.elastic_direct.joint: on`(G3-17 결과 포함)도 이 압축 E를 풀지 않음. 결정 원문 「(joint 없음)」 — 12-03 독립 Verifier 반영으로 이전 문구 「(ii)는 그대로」 정정), 사용자 입력 μ 압축이 없을 때만 그 시험 안에서 FE 정밀화(D4)(12-03) | testspec.md §8.9.9 ②·순위 1·§8.9.2·§8.9.11, result.md §4.14 `joint.reason = mu_input_compression`(12-03 이름 변경 — 이전 `mu_fixed_compression`), 이 문서 O-55 (e′) |
| (1.8) K1 μ 식별 압축이 다른 종류 시험(굽힘 등)과 결합되면(결합에 남은 사용자 입력 μ 압축 없음) joint 없이 plastic 단계에서 식별된 μ̂로 마찰 보정한 직접 E(O-27형 압축 카드 E 0.21/0.84%, 평가 110 → 70; D4 joint는 1.7 최종 규칙 위에서 0.77%로 기준 초과). 압축 단독 μ 식별은 D4 joint 유지. 우선순위: 결합에 남은 사용자 입력 μ 압축이 있으면 그 직접 E(G2) → 다른 종류와 결합이면 K1 → 압축 단독이면 D4. 순서: μ₀ 보정 E로 plastic → 1회차 μ̂로 재보정 → 차 > 0.3%면 plastic 2회차 1번(같은 초기점), 카드 E = 마지막 회차 FE가 쓴 E(12-03) | testspec.md §8.9.2·§8.9.9 순위·§8.9.11·§8.9.13(O-27 보류 해소), result.md §4.8·§4.14 `friction_update`, 이 문서 O-49·O-55 (e)(e″)·§6 `elastic_direct.friction_update_tol`·B-43, deploy.md §3.6 |
| (1.8) 압축 마찰계수 μ는 사용자 입력이 기본(압판 무윤활 — 시험 조건). 요청에 μ가 없으면 재료 종류별 권장값(플라스틱 0.05·금속 0.3·고무류 0.4) + 경고, 결과에 μ 출처(`fixed_request` \| `recommended_<c>` \| `identified`) 기록. μ 식별은 선택 기능(요청 시), 압축 E 순위(G2·K1·D4)는 그 선택 경로에만. 근거: 탄성 마찰 대리모델에서 결합 μ 식별 압축 E가 K1·D4 어느 쪽도 전 구간 기준 미달(12-03, 사용자 결정). 재료 종류도 정할 수 없으면 400 `FRICTION_VALUE_REQUIRED`(메인 가정 — 12-03 확정, 아래 행) | api.md §4.2·§4.3·§4.5.1·§4.6·§7.4·A-16·§9, testspec.md §13.5·§13.12·§8.4·§8.9.2·§8.9.4·§8.9.9·§8.9.13·T-28, result.md §4.1·§4.10·§4.14, 이 문서 O-49·O-27·O-54·**O-58**·**B-45**·§6·B-43·V-18·G3-14·§11, deploy.md §3.6(재현 키 10번) |
| (1.8) μ 식별(선택 기능)을 다른 시험과 결합할 때의 정확도 한계(탄성 마찰 모델: μ 0.15 joint 방식 압축 E 최대 1.58–1.71%, μ 0.3 μ 보정 방식 E 중앙 1.10%)는 G2 기준 유지 + 결과 정확도 경고 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE`(조건: testspec.md §8.9.9 순위 2·운동학 `end_friction = true`, μ가 식별 변수로 남은 압축 시험마다, context `{mu_identified, mu_initial, mu_in_range, path, update_status}`) + 수치 기록. μ도 재료 종류도 정할 수 없으면 400 `FRICTION_VALUE_REQUIRED` — 메인 가정을 확정(12-03, 사용자 결정·메인 가정) | testspec.md §8.9.9 「정확도 경고」·「선택 경로의 알려진 한계」·§8.9.1·§13.5·§13.12·T-28·T-29, result.md §4.10·§4.14, api.md §4.6·§7.4·§9·A-16, 이 문서 O-49·O-55 (e″) (ⅵ)·O-56·§11 |
| (1.8) 압축 마찰 보정식 검증 범위(μ ≤ 0.2) 밖(권장 μ 금속 0.3·고무류 0.4 포함)은 β를 그대로 적용한 direct E + 경고(`ELASTIC_FRICTION_CORRECTED` `in_range = false`)만, `femu` 자동 전환 없음. G3-18 격자에 μ 0.3·0.4(ν 금속·고무류 대표, ν ≤ 0.49)를 더해 오차를 재고, 크면 그때 `femu` 전환을 재결정(12-03, 사용자 결정 — 여기까지). 「크다」의 판정 기준 \|e_β\| > 0.75%(압축 카드 E 중앙 기준)와 재결정 전에 `friction_beta_coeff` 재적합을 먼저 해 보는 단계는 **메인 해석**(12-03)이다. 재적합한 계수는 ①(μ ≤ 0.2 격자)의 \|식 − LS-DYNA\| ≤ 0.5%p 기준도 함께 만족해야 채택하며, ①′의 0.75%는 범위 밖 점에만 쓰는 판정으로 ①의 기준을 완화하지 않는다 | testspec.md §8.9.4·§8.9.9·§13.5, result.md §4.10, deploy.md §3.6 `mu_recommended`, 이 문서 G3-18 ①′·O-51 |
| (1.8) **메인 해석(12-03 결정 근거 「권장 μ 오차 전달 방지」)**: 결합에 남은 사용자 입력 μ 압축(§8.9.8 시험 실패·① 미교정으로 빠지지 않은 것 — ②·③·순위 1에 같은 한정)이 하나라도 있으면 압축 E(E_d,compressive)는 사용자 입력 μ 압축들의 직접 E만으로 결합 — 권장값 압축의 E_t는 `combine.excluded`(`friction_recommended`)에 기록만, 그 시험 FE·소성 테이블 기여는 결합 E로 그대로, μ 식별 압축이 있으면 순위 1이 이 E를 씀. 결합에 남은 사용자 입력 μ 압축이 없으면(요청에 있었어도 모두 빠졌으면 포함) 기존 규칙(권장값 압축끼리 결합, μ 식별은 순위 2·3). direct 모드 1.8 기본만(`femu`·1.7 재현 설정 미적용) | testspec.md §8.9.2·§8.9.9 ③·순위 1·§8.9.10·§13.5, result.md §4.14 `combine.excluded`, deploy.md §3.6, 이 문서 O-52 (f)·O-55 (e″)(ⅴ) |
| (1.8) μ 식별 압축 E 순위 1(결정 원문 「μ 고정 압축의 직접 E」 → 사용자 입력 μ 압축의 직접 E)은 같은 요청에 **사용자 입력 μ 압축**(요청 `friction.value`)이 있을 때만 — 권장값 압축(`recommended_<c>`)은 제외(권장 μ 0.1 오차 → 압축 E 약 2.7%가 전달), 권장값 압축만 있으면 순위 2·3. 1.7 재현 설정의 값 없는 `fixed`(레시피 `fric`)도 μ가 요청에 없어 순위 1 조건이 아니다(결과 `friction.source`는 1.7대로 `fixed_request` — 1.7 동작 불변, 1.7에는 순위 없음)(12-03, 사용자 결정) | testspec.md §8.9.2·§8.9.9(정의·순위 표·②)·§8.9.11·§13.5, result.md §4.10·§4.14 `used_source`·`joint.reason = mu_input_compression`·`friction_update`, api.md §4.6, deploy.md §3.6, 이 문서 O-52 (f)·O-55 (e′)(e″)(ⅴ) |
| (1.8) Verifier 검토(12-03): `artifacts.modulus_kind` 열·DB 마이그레이션, MatNexus `chord` 출처 제외, `femu` + `matnexus_adopted` = 400, G3-17 무잡음 판정 | deploy.md §3.6, api.md §4.5.3, testspec.md §8.9.10·§8.9.11, 이 문서 B-42·B-44·G3-17 |
| (1.8) F3 결과 카드는 시험 종류별(같은 소성 테이블·계수, E만 다름), 단일 시험이면 1개, 1.7 단일 카드 필드 = 주 카드(요청 첫 시험 종류)(12-02, 사용자 결정) | result.md §2 `cards[]`·§3·§5·§6·§7, api.md §4.10·호환 주의 ④, 이 문서 O-57·B-44 |
| (1.8) 방법(설계 elastic-direct-plan, 12-02): 압축 C 보정 → x₀ → 진응력·로그변형률(ν: 카드 → MatNexus 선언) → `max_slope_band` 회귀 → 마찰 보정 β = 0.7·ν·μ·D₀/h₀; 굽힘 공학 변환 → 비례한도 [0.1, 0.8] 창(1% 이탈, 잡음 연동 후행 평활) → Timoshenko; 보정 적용은 솔버 탄성 운동학 선언; 품질 지표 rse·반쪽 기울기 비·최소 5점·5점 연속 도달은 MatNexus 접선법 개념 차용; ISO 고정 창은 선택지 | testspec.md §8.9.3–§8.9.8, plugins.md §4.2·§4.5.1, 이 문서 O-50–O-52 |
| (1.8 재기준, 12-03) 1.7 독립 Verifier 비차단 권고 — ① 최적화기 정지와 정체·시간 종료의 겹침도 `reason_detail`·`OPTIMIZER_STOP_DEGRADED`에 적용(구현 동작 명시), ② `row_count` 없는 `/curve` 응답은 점 수 ≥ 5000이면 축약, ③ 코드 기본값 사본 = `core/config.py`. 1.8 측정의 1.7 최종 구현 위 재측정(구현 후 재판정) | plugins.md §4.1, result.md §4.8·§4.10, testspec.md §5.5·§8.8·§8.9.13, api.md §4.5.1, 이 문서 O-44 (d)·B-37·B-43·O-49 |

## 8. 가정·미결

| ID | 내용 | 종류 |
| --- | --- | --- |
| B-1 | `core/`는 Impl-Backend 소유, 첫 커밋으로 계약 타입을 옮김. 그 전 다른 에이전트는 테스트 스텁 사용 | 가정 |
| B-2 | `surrogate_beam`(대리모델 솔버)은 Impl-Optim 소유(G2를 LS-DYNA 없이 통과하기 위함). SolverAdapter 계약 테스트 파일은 Impl-Solver 소유 | 가정 |
| B-3 | TestSpec·MaterialModel은 Impl-Optim 소유(엔진과 수치 규칙을 공유) | 가정 |
| B-4 | 레시피 dry-run 검사 로직은 Impl-Solver(`verify/`), 정적 검사·저장·상태·CLI는 Impl-Backend | 가정 |
| B-5 | 단위계: Python 객체 SI 고정, .k 파일 mm·N·s·tonne 고정(설정 불가) | 가정 |
| U-1 | LS-DYNA 버전·라이선스 형태·OS 미정 → `solver.lsdyna.*` 키로만 둠 | 미결 |
| B-6 | 산출물 위치는 `work_dir/{job_id}/artifacts/` 단일, `paths.artifact_dir` 폐지 | 가정 |
| B-7 | `verify/`는 `engine.alignment`·`engine.objective` 순수 함수만 import(역방향 금지) | 가정 |
| U-2 | 해석 예산·성공 기준 임계값 — 사용자 결정 대기. §6 현재 자리표시값 유지 | 미결 |
| U-3 | 식별성 사전 점검 실패 시 거절/경고, 탄소성 기본 모드·경화식 — 사용자 결정 대기, 현재 기본값 유지(testspec.md T-5, plugins.md U-1) | 미결 |
| B-8 | (1.4) `testspec.compression.*`·`engine.stages.friction_check.enabled`·`engine.multi_test.*`·`objective.scalar_baseline_floor_rel` 등 새 키가 `config_hash` 하위집합(result.md §4.11 기존 섹션)에 들어가므로 1.3 잡과 같은 요청도 1.4에서는 `config_hash`·`input_hash`가 달라진다. 「같은 input_hash → 같은 결과」 규칙은 유지(O-33은 해시 제외 수치 비교) (재검토 반영) **수치 변경 1건**: 1.3에서 굽힘 quarter(또는 half) 레시피 + `stp` 형상으로 돈 잡은 반력에 매니페스트 배율(4·2)이 잘못 곱해졌다. 1.4는 배율을 메시 symmetry(stp = none → 1)에서 읽으므로 같은 요청을 다시 돌리면 F·J·E가 달라진다(버그 수정, api.md 변경 이력) | 가정 |
| B-9 | (1.4) 치수 출처 시험 종류별 기본(굽힘 `specimen`, 압축 `run_effective`) — decisions 2026-11-30, api.md §10 A-10 | 확정 |
| B-10 | (1.6) 새 키 `alignment.max_slope_slope_tol`과 `alignment.max_slope_band` 기본값 변경(0.9 → 0.7)은 `config_hash` 하위집합(`alignment.*`)에 들어가므로 1.5 잡과 같은 요청도 1.6에서는 `config_hash`·`input_hash`가 달라진다. **수치 변경**: 정렬 1단계 순서(C가 있는 곡선, 굽힘 포함)·`max_slope` 창(압축)·s_ref(`mat024_table`, 굽힘 포함)는 설정 키가 아닌 규칙 변경이라 같은 설정 값이어도 결과가 바뀐다. 「같은 input_hash → 같은 결과」는 위 해시 변화로 유지된다(O-33 재설정, O-40) | 가정 |
| V-17 | (1.7) 새 키(`alignment.*` 9개, `engine.*` 6개)가 `config_hash` 하위집합에 들어가므로 1.6 잡과 같은 요청도 1.7에서는 `config_hash`·`input_hash`가 달라진다. **수치 변경**: `max_slope` 직선성 가드(testspec.md §5.2 — 맞춤 구간에 꺾임이 있는 곡선: 탄성 구간이 짧은 재료·대변형·금속형. 탐색 영역을 줄이면 k₀·x₀·E가 바뀐다), 잡음 비 R 보정(testspec.md §5.4 — R > `noise_ratio_max`(1.5)인 축약 곡선: `source_fetch = off`·대체 경로의 `/curve` LTTB, `curve_source = downsampled` inline 등. σ̂를 R로 나눠 창 폭 w·μ 체크 잡음 허용 ν_t가 바뀐다), 출력 간격 `region`(압축 — 굽힘은 round(N·f) ≥ `elastic_min_points`일 때만 같은 간격), `lsq` 1.1.0 차분 하한(레지스트리 기본 옵션 → `request_hash`)·벌점 평가 격리·고정 열 처리(벌점 평가가 있는 잡 — 폴백 평가는 1.0.0과 같이 다룸), 선택 목적 Φ, joint 예산 하한(n_it·(d_j + 1) > ceil(0.2·N)인 구성 — 굽힘 O-5 `mat024_table` N = 120 예약 24 → 30, O-24 `mat024_table` 32 → 33; 개정 시 측정(예약 33 설정 동치) 2.18/4.42% → 2.17/4.42%; plastic 몫도 줄어든다), plastic 2구간(모드 B k_p ≥ 2), 입력 데이터의 MatNexus 원본 조회(`/curve` 행 수 > 5000인 run, `fetched_hash` 변경). **수치 불변(측정)**: 폴리머형 G2 픽스처의 **시험측** 정렬 결과(k₀·x₀·w·x_fit_hi — §5.2·§5.4 새 규칙 미발동. 해석측 곡선은 압축 출력 간격으로 달라진다), 모드 A(k_p = 1)의 plastic 단계 구조, joint 하한이 20% 예약 이하이거나 조금 큰 G2 구성(O-23 N = 160 예약 32 → 32 — 하한 30이 20% 예약 이하라 미발동, O-24 32 → 33 — 개정 시 설정 동치 측정(33·36)에서 수치 불변. 2026-12-03 정정: 이전 「32 → 33·32 → 36」은 d_j를 1 크게 센 값). 「같은 input_hash → 같은 결과」는 해시 변화로 유지(O-48). (ID 주: 1.6까지 이 표의 B-n은 §5.4 완료 기준 B-n과 번호 공간이 겹친다 — 1.7 초안의 「B-11」이 §5.4 B-11(엔진 대역 종단 흐름)과 겹쳐 V-17로 바꿨다. 기존 B-1–B-10은 참조 보존을 위해 그대로 둔다) | 가정 |
| V-18 | (1.8) 새 키(`engine.elastic_method`, `engine.elastic_direct.*` 15개, `testspec.{bending,compression}.elastic_window`, (μ 입력 기본) `testspec.compression.friction_default`·`mu_recommended`)가 `config_hash` 하위집합에 들어가므로 1.7 잡과 같은 요청도 1.8에서는 `config_hash`·`input_hash`가 달라진다. **수치 변경**: 기본 `direct`에서 모드 A 잡의 E(곡선 직접 산정 — FE 탄성 단계 없음, 모듈러스 종류별)·테이블·J·평가 수, 다중 종류 잡의 카드 수(종류별 카드)·주 카드 E, 초기값 힌트 E0(= E_d), joint 기본 끔(μ 식별 압축이 E를 정하면 켬). **수치 불변**: `femu`(1.7 비트 동일, O-54), 모드 B·frustum·stp·신율계·고속 잡(자동 femu), E 외부 값(`fixed_value`) 잡의 단계(대조 기록만 늘어남). 「같은 input_hash → 같은 결과」는 해시 변화로 유지된다. 대리모델 G2의 좋은 수치(O-49)는 역범죄(시험 곡선과 같은 해석식)라 실솔버 모델 형식 차를 보여 주지 않는다 — G3-17·G3-18 | 가정 |

### 8.1 (1.4) G3 확인 항목

공학적으로 불확실한 선택은 기본값과 근거를 두고 G3(Verifier + LS-DYNA 환경, [lsdyna-checklist.md](../lsdyna-checklist.md))에서 확인한다. 확인 결과가 기본값과 다르면 설정 기본값 조정 또는 MINOR 개정으로 반영하고 decisions.md에 1줄 남긴다(메인 세션).

| ID | 항목 | 기본값 | 근거 | 확인 방법 | 담당 |
| --- | --- | --- | --- | --- | --- |
| G3-1 | 축대칭 요소 정식화 | `*SECTION_SHELL` ELFORM 15(체적 가중), 14 허용 | 표준 Galerkin 축대칭 → 대칭 implicit 강성·반력 전역 평형, 1점 적분으로 소성 체적 잠김 회피(testspec.md §13.2) | S-16: 탄성 원기둥 h/D = 1에서 14·15·3D hex8(1/8) 기울기 차 ≤1%, μ = 0.1·공칭 0.3 하중 차 ≤2%, implicit 정상 종료 | Impl-Solver, Verifier |
| G3-2 | 축대칭 반력 배율 | 매니페스트 `force_scale` = 2π(라디안당 출력 가정) | LS-DYNA 2D 축대칭 출력 단위 미확인 | S-16·S-18: dry-run `VERIFY_UNITS`와 해석해 E·A₀/h₀ 비 | Impl-Solver |
| G3-3 | 2D 접촉 반력 출력 | `*CONTACT_2D_AUTOMATIC_SURFACE_TO_SURFACE` + RCFORC | 2D 접촉의 implicit RCFORC 출력·ID 지정 방식 미확인 | S-16에서 binout rcforc 블록 존재·ID. 안 되면 강체 압판 반력 추출기 MINOR 추가 | Impl-Solver |
| G3-4 | 축대칭 hourglass | 매니페스트 미지정(LS-DYNA 기본) | 1점 적분 2D 요소 | S-16: GLSTAT hourglass 에너지 ≤ 내부 에너지의 5% | Impl-Solver |
| G3-5 | 2D `*SECTION_SHELL` 두께 칸 | 1.0 mm | 축대칭 정식화에서 쓰이지 않는 값 | S-16: 두께 칸 1.0과 10.0의 결과 동일 | Impl-Solver |
| G3-6 | 압축 대리모델 마찰·배럴링식 | Siebel형 1 + μ_eff·φ·d/(3h), 배럴 c_b = 0.25, μ_s = 0.5 | 검증용 대리모델(plugins.md §4.2.1) | LS-DYNA 원기둥(μ = 0, 0.1, 0.3)과 F(공칭 0.3)·D_max 경향 비교 — 기록만(판정 아님) | Impl-Optim, Verifier |
| G3-7 | μ 민감도 체크 임계·체크 값 | τ = max(0.005, 3·ν_t)(곡선 잡음 연동), {0, 0.3} | plan 값. 잡음 수준보다 작은 μ 효과는 J 개선이 잡음에 묻힘(testspec.md §8.4) | O-26 대리모델 픽스처로 규칙 검증 후, LS-DYNA 원기둥 h/D 0.5–2·실시험 곡선에서 ν_t 추정(MatNexus LTTB 축약 영향 포함)과 판정 → μ 고정 시 테이블 오차 대조, 계수 3·하한 0.005 조정 | Impl-Optim, Verifier |
| G3-8 | 압축 토우 맞춤 | `max_slope`, 창 = 0.02·x_half(0.5·F_peak 도달점), 대역 0.9. (1.6) 창 w = min(max(0.02·L_s, w_n), 0.25·L_s)(잡음·점 간격 연동, τ = 0.03), 대역 0.7 | ASTM D695·ISO 604 「가장 가파른 직선 구간」. (1.6) G2-압축 Verifier 판정: 고정 비율 창의 잡음 선택 편향 | 실험 곡선 3종(금속·플라스틱·취성)에서 k₀ 안정성(창 0.1–5% 범위 민감도), (1.6) τ 0.01–0.1 민감도·`ALIGN_TOE_WINDOW_CAPPED` 발생 빈도, (1.7) 직선성 지표 ρ 분포(긴 토우가 있는 실곡선에서 ρ < 0.75 오검출 여부)·`ALIGN_TOE_SEARCH_REDUCED` 발생 빈도·잡음 비 R 분포(원본 대 `/curve`) | Impl-Optim |
| G3-9 | 공칭 변형률 상한 | 0.6 | 마찰 대변형에서 모서리 접힘·implicit 수렴 실패 회피 | 축대칭 μ = 0.3에서 0.6까지 implicit 정상 종료·요소 뒤집힘 없음 | Impl-Solver |
| G3-10 | 결합·배럴링 가중 | W_t = 1.0, `barrel_weight` 0.5 | 정규화 J의 같은 척도 가정 | G2-압축 O-24·O-27 민감도(0.25·0.5·1.0) 기록 | Impl-Optim |
| G3-11 | 1/8 대칭(높이 중앙면) | eighth | 상·하 압판 마찰 동일 시 대칭 | S-17: quarter 전 높이 모델과 소성 하중 ≤1% | Impl-Solver |
| G3-12 | 원뿔대 반각 상한 | 30° | 압판 모서리 접촉·미끄럼 영역 확대 | 반각 30°에서 implicit 정상 종료 | Impl-Solver |
| G3-14 | LS-DYNA 가상 시험 역식별(판정) | — | 대리모델 G2가 LS-DYNA 경로를 대신하지 못함 | 축대칭 원기둥 h₀/D₀ = 1(Swift 500 MPa·0.01·0.2, E 70 GPa, μ = 0.15)을 `lsdyna`로 돌려 F-δ·배럴링을 가상 시험으로 만들고(잡음 0.5%, 시드 1) 같은 레시피·`lsdyna`로 역식별: E ≤1%, 테이블(유효 범위) 최대 ≤3%, \|Δμ\| ≤0.02, J/J(참값) ≤1.2. **판정 항목**(실패 시 G3 불통과). (1.8) 판정은 1.8 기본 설정(direct — 이 구성은 μ 식별이라 testspec.md §8.9.11 (i) joint 켬)으로 하고 `femu` 값도 함께 기록. (μ 입력 기본, 2026-12-03) μ 식별은 선택 기능이므로 이 판정은 요청 `friction.mode = identify`로 하고, 같은 가상 시험에 참 μ 0.15를 입력한 기본 경로 결과(E·테이블·J비·평가 수)를 기록으로 함께 싣는다 | Verifier, Impl-Optim |
| G3-13 | 마찰 모델 | Coulomb 상수(FS = FD = `&fric`, DC = 0) | 윤활 없는 준정적 시험 | 레시피 픽스처 덱 검토(Verifier) | Verifier |
| G3-15 | (1.7) implicit 스텝 수·평가 시간 | `alignment.output_rule = region`, n_e = 20(12-03 메인 결정, 1.7 초안 12), `output_max_steps` null | 1.6 규칙은 압축 평가 1회에 1,700–11,000 스텝을 강제(설계 검토 H3). 대리모델은 비용이 0이라 실측 없음 | ① G3 수집 도구(1.7 범위, [lsdyna-checklist.md §8](../lsdyna-checklist.md)): 굽힘·압축 최소 케이스와 압축 출력 간격 규칙 비교 케이스 — `compression_dense`(`grid_min`)·`compression_region`(`region`), 같은 축대칭 원기둥 모델, Ω1 = 창의 3%, 출력 간격은 엔진 공개 함수 `engine.alignment.output_dx`로 계산 — 의 implicit 스텝 수(glstat `cycle`·`Problem cycle`)·DTMAX 최소 스텝 수(= `cases[].output_steps`와 같은 식)·평가 1회 소요 시간, 두 규칙의 F-δ 차(엔진 5단계 격자 위 최대 \|ΔF\| / 최대 하중 ≤0.5% — 판정 G3-R)·Ω1 직선 맞춤 기울기 차(기록)를 보고서 `output_rule_check`에 싣는다. 굽힘은 실행하지 않고 G2 픽스처 Ω1 비율(0.2)에서 두 규칙이 같은 간격인지 계산만 한다(`bending_same_interval`). ② 수집 도구 밖(사내 PC, 실제 시험 곡선 — 정렬이 정한 x_e): 같은 요청을 `alignment.output_rule` `region`·`grid_min` 두 설정으로 `lsdyna` 잡 실행해 결과 `cases[].output_steps`, 평가 1회 시간, 식별 결과(E·테이블 노드) 차를 기록(굽힘은 round(N·f) < 30인 곡선에서만 두 규칙이 다르다 — testspec.md §5.3). 결과로 n_e·`output_max_steps`·`budget.*` 자리표시값(U-2)을 정한다 | Impl-Solver, Verifier |
| G3-16 | (1.7) 라이선스 대기 동작 | `solver.lsdyna.license_wait_patterns` = `[]`(분류 없음) | 사내 LS-DYNA가 라이선스 부족 시 오류로 끝나는지 대기열에서 기다리는지 미확인(설계 검토 H5) | 라이선스 없는 상태로 샘플 덱 1회 실행. ① G3 수집 도구는 라이선스 관련 줄 원문을 싣지 않는다 — 종료 판정·첫 로그까지의 지연(대기열 의심 표시)·재시도 횟수·`license_error_patterns` 문구별 일치 횟수, (1.7) `license_wait_patterns`·`license_acquired_patterns`의 패턴별 일치 여부(불리언, 설정 순서)와 실행기 대기 분류 조건 대조(`judge.license_wait_check` — 대기 문구·binout 시간 단계 수·획득 문구·분류 결과, 실행기와 같은 판정 함수), 설정의 패턴 개수만 보고서에 남긴다. ② 대기 문구와 획득 문구는 사내 PC에서 로컬 로그(messag·d3hsp·`mes####`·표준 출력)를 직접 열어 확인하고, 대기형이면 `license_wait_patterns`·`license_acquired_patterns`를 **사내 PC 설정 파일에만** 등록한다(문구 원문은 공개 저장소·이슈에 올리지 않음). 등록한 뒤 라이선스 없는 상태로 수집 도구를 다시 돌려 ①의 불리언(`license_wait_pattern_matched` 참, `license_wait_check.license_wait` 참)으로 S-22 분류를 대조한다([lsdyna-checklist.md §8](../lsdyna-checklist.md)) | Impl-Solver, Verifier |
| G3-17 | (1.8) **direct 모드 joint 게이트(판정 항목, 사용자 결정 D3)** | `engine.elastic_direct.joint = off` | 해석식 대리모델 G2에서는 끔이 최선(O-49)이지만, 실솔버 FE 모델 강성(요소 정식화·hourglass·접촉 페널티·implicit 허용오차)과 해석식 직접 E의 차가 굽힘에서 0.5%를 넘으면 테이블이 무너진다(O-53: E +1% → O-5 테이블 최대 8.8%) | LS-DYNA 가상 시험(G3-14와 같은 방식 — `lsdyna`로 곡선을 만들고 같은 레시피·`lsdyna`로 역식별). **판정은 무잡음 곡선**으로 한다 — 해석식이 정확한 G2 대리모델에서도 잡음 0.5% 13시드의 g가 잡음만으로 0.5%를 넘는 시드가 굽힘 O-5 3/13(최대 0.78%)·압축 O-23·O-24 3–7/13(최대 1.0–1.7%)이라(원자료 `docs/evidence/1.8/elastic_direct/b1_*.jsonl` 변형 `direct_j2`) 단일 잡음 시드 판정은 잡음만으로 뒤집힌다. 무잡음에서 g는 FE 모델 형식 차(요소·접촉 페널티·implicit 허용오차)만 남는다. 두 구성: (a) 압축 축대칭 원기둥 h₀/D₀ = 1(G3-14 재료), **μ 고정** `friction.mode = fixed`, value 0.15(마찰 보정 β 적용 경로), (b) 굽힘 box L/h = 16(같은 재료, 크로스헤드·C = 0). 각 구성을 1.8 기본(joint 끔)과 `engine.elastic_direct.joint: on`(±2%)으로 돌려 무잡음 **g₀ = \|E_joint/E_d − 1\|**를 낸다. **판정**: 두 구성 모두 g₀ ≤ 0.5%면 기본 `off` 유지, 하나라도 > 0.5%면 기본을 `on`으로 바꾼다(설정 기본값 변경 — 결정 기록 1줄, 계약 §6 기본값 갱신). 함께 기록(판정 아님): 잡음 0.5% 시드 1–5의 g 분포(중앙·최대), 두 설정의 E·테이블(유효 범위) 최대 오차·J/J(참값)·평가 수, g₀의 부호(직접 E가 FE 유효 강성보다 높은지), 직접 산정 `se_rel`·ρ_E. 게이트 결과가 나기 전에는 G3 불통과 | Verifier, Impl-Optim |
| G3-18 | (1.8) 직접 산정 보정식의 실솔버 대조(기록 + 검증 범위 밖 μ 판정 — 사용자 결정 12-03) | 압축 β = 0.7·ν·μ·D₀/h₀(`friction_beta_coeff` 0.7), 굽힘 Timoshenko 1 + 2.4(1 + ν)(h/L)² | 독립 2D FE(축대칭·평면응력, 설계 측정)로만 검증 — 3D(b/h 2.5)·LS-DYNA 접촉 페널티·요소 정식화·각기둥 등가 지름은 미측정(testspec.md T-24) | LS-DYNA 탄성 전용 카드(MAT_001)로 ① 축대칭 원기둥 h₀/D₀ ∈ {0.5, 1, 2} × μ ∈ {0, 0.1, 0.2} × ν ∈ {0.3, 0.38, 0.45}의 겉보기 강화 β_LS = k_app·h₀/(E·A₀) − 1, ①′ (12-03 추가 — 권장 μ 금속 0.3·고무류 0.4가 보정식 검증 범위 μ ≤ 0.2 밖) h₀/D₀ ∈ {0.5, 1, 2} × (μ 0.3·ν 0.30 금속 대표, μ 0.4·ν 0.49 고무류 대표 — ν ≤ 0.49, MAT_001 ν < 0.5) × 교차(μ 0.3·ν 0.49, μ 0.4·ν 0.30) 12점의 같은 β_LS, ② box 압축 1/8(W = T) h₀/W 1의 같은 값(등가 지름 확인), ③ 굽힘 box L/h ∈ {10, 16, 32} 크로스헤드·처짐계의 겉보기 E/E − 1을 식과 비교해 표로 기록. \|식 − LS-DYNA\| > 0.5%p인 구성이 있으면 `friction_beta_coeff` 조정 또는 보정식 적용 범위(`in_range`) 조정을 결정 기록에 남긴다(MINOR). **①′ 판정**(검증 범위 밖 μ — 1.8은 direct E + 경고 `ELASTIC_FRICTION_CORRECTED` `in_range = false`, `femu` 자동 전환 없음): 점마다 마찰 보정 직접 E의 상대 오차 e_β = E_d/E − 1 = (1 + β_LS)/(1 + β_식) − 1을 낸다(LS-DYNA 겉보기 기울기 E·(1 + β_LS)를 식으로 보정한 값의 오차). 모든 점 \|e_β\| ≤ 0.75%(압축 카드 E 중앙 기준 — 보정식 오차는 시드와 무관한 계통 편향이라 중앙 기준과 견준다)면 1.8 규칙 유지(`in_range` μ 상한을 넓힐지는 결정 기록에 남김). 어느 점이든 \|e_β\| > 0.75%면 먼저 `friction_beta_coeff`를 ①·①′ 전체로 다시 맞춰 ①′ 모든 점 ≤ 0.75%가 되는지 보고(되면 계수 조정 MINOR — 단 재적합 계수는 ① 격자의 \|식 − LS-DYNA\| ≤ 0.5%p도 함께 만족해야 채택한다. 작은 β에서 e_β ≈ β_LS − β_식이라 두 기준은 같은 양을 보고, ①′의 0.75%는 범위 밖 점에만 쓰는 판정이다. 0.75% 기준과 재적합 단계는 메인 해석 — §7), 안 되면 **「femu 전환 재결정」**으로 기록한다 — 측정 표(h₀/D₀·μ·ν·β_식·β_LS·e_β), 넘은 재료 종류(금속·고무류)·μ 범위, 선택지(그 범위 압축을 `femu`로 자동 전환 / 경고 유지 / 보정식 교체)를 결정 기록(`docs/decisions.md`)에 올려 사용자 결정을 받는다. 결정 전까지는 1.8 규칙(direct E + 경고) 그대로다. G3 통과 조건은 ①′ 표와 판정 기록이 있는 것(판정 결과가 재결정이어도 G3는 막지 않는다). G3-11(1/8 대칭)·G3-13(마찰 모델) 확인 때 탄성 마찰 강화도 같이 본다 | Impl-Solver, Verifier |

### 8.2 (1.7) G4 확인 항목

실데이터·실서비스 연동(G4, 사내 PC)에서 확인한다. 결과가 기본값과 다르면 설정 기본값 조정 또는 MINOR 개정으로 반영하고 decisions.md에 1줄 남긴다.

| ID | 항목 | 1.7 기본값 | 근거 | 확인 방법 | 담당 |
| --- | --- | --- | --- | --- | --- |
| G4-1 | MatNexus `/source` 원본 형식 지원 범위·열 대조 | `matnexus.source_fetch = auto`, 지원 형식 = 이름 줄 + 단위 줄 + 수치 표(api.md §4.5.2) | MatNexus는 원본 형식을 정하지 않음(장비 파일 그대로, 내장 파서·부서별 형식 프로파일). 대역 서버 시험(B-40)은 합성 `.tra` 꼴만 다룬다 | 사내 MatNexus의 압축·굽힘 run(행 수 > 5000, 장비·부서별 최소 1건)을 `source_fetch = require`로 E3 제출 — 성공/거절 코드·`parser_version`별 지원 비율, 대조 상대차 최대, 원본 대 `/curve` 잡음 비 R(G3-8) 기록. 거절이 많은 형식은 지원 확대(MINOR) 후보로 decisions에 기록 | Impl-Backend, Verifier |
| G4-2 | 원본 제출 경로 종단(사용자 결정: G4 = API 직접 제출 + 수동 반입) | inline(§4.5)·`/source`(§4.5.2) 둘 다 | 원본 해상도 입력이 기본 경로 | 같은 run을 inline 원본과 `/source`로 각각 제출해 결과 수치가 같은지, 결과 `runs[].curve_source`·`curve_fetch` 표기 확인. **「같음」 판정**: 먼저 두 잡의 입력 채널(잡 입력 스냅샷)과 치수를 비교한다 — ① 채널이 비트 동일(제출자가 같은 원본 문자열을 같은 배율로 환산)하고 치수가 같으면 결과 E·μ·테이블 노드·J가 **비트 동일**해야 한다(엔진 결정성, 다르면 경로 버그). ② 채널 최대 상대차가 0 < d ≤ 1e-9(환산 산술 차)이면 E·μ·테이블 노드 상대차 ≤ 1e-3, J 상대차 ≤ 1e-2. ③ d > 1e-9이거나 행 수가 다르면 수치 비교 전에 제출 변환 차(재표본·반올림·결측 처리)로 기록하고 원본 제출 절차(F 묶음 문서)를 고친다 | Verifier |
| G4-3 | (1.8) 실데이터 직접 산정 기본 창 | 압축 `max_slope_band`, 굽힘 `prop_limit` | G2는 날카로운 항복이라 대역 창이 맞지만 완만한 꺾임(폴리머 점탄성·금속 비례한도)에서는 대역 −1 ~ −1.6%, 비례한도 −0.4%(testspec.md T-23) | 사내 폴리머 압축·굽힘 run(원본 곡선, 재료별 3건 이상)을 `direct`로 제출해 기본 창과 다른 창(`prop_limit`·`max_slope_band`·`iso_chord`)의 E 차, `se_rel`·ρ_E 분포, `ELASTIC_WINDOW_NONLINEAR` 빈도, MatNexus 채택 탄성률과 같은 종류 직접 산정 값의 나란한 기록(분포만 — 판정·경고 아님), `femu` 대비 차를 기록. 창 간 차가 0.5%(굽힘)·1%(압축)를 넘는 재료가 많으면 기본 창을 다시 정한다(설정 기본값 — 결정 기록) | Verifier, Impl-Optim |

## 9. (1.4) 신규 항목 소유표

모든 1.4 신규 항목의 구현 소유자. 「발생」은 그 코드·값을 만드는 곳, 「통로」는 전달·검사만 하는 곳.

| 항목 | 종류 | 정의 | 소유(발생) | 통로 |
| --- | --- | --- | --- | --- |
| `compression` TestSpec | 플러그인 | testspec.md §13 | Impl-Optim | Impl-Backend(레지스트리 로드·validate 호출) |
| `surrogate_compression` | 플러그인 | plugins.md §4.2.1 | Impl-Optim | — |
| `cylinder`, `frustum`, `box`·`layered_box` 압축 배치, `jig.compression_platens` | 플러그인 | plugins.md §4.4.1 | Impl-Mesh | — |
| `lsdyna` 축대칭·대칭 배율·`nodout_radial_max`·2D 리더 | 플러그인 기능 | plugins.md §4.2 | Impl-Solver | — |
| `engine/friction_check.py`, 스칼라 J·잔차, `toe_method`, 다중 시험 경고, 모드 B 사전 점검 | 엔진 | testspec.md §5.2·§8·§8.4–§8.6·§9 | Impl-Optim | — |
| `NeutralMaterial.family`·`blocks`, `MaterialCapabilities.family`, `SolverCapabilities.model_dimensions`·`material_families`, `RunRecord.specimen_meta`, `ResponseDef`·`ResponseWindow` 새 필드, `MeshResult`·`MeshOptions`·`ReferencePointRequest` 새 필드, `Extracted.field_percentile`·`OutputRequest.field_percentile`, `IncompatibleCase` | 공통 타입 | plugins.md §1·§4, testspec.md §3 | Impl-Backend(`core/` 첫 커밋 규칙) | 전원 |
| API 요청·응답 새 필드, `friction_check` enum, `displacement_channel: strain` | API | api.md | Impl-Backend | — |
| MatNexus `specimen_meta` | 연동 | api.md §4.5.1 | Impl-Backend | — |
| 결과 1.4 필드 | 결과 | result.md | Impl-Optim(조립) | Impl-Backend(저장·스키마) |
| `SCALAR_INPUT_INVALID` | 400 | api.md §7.4 | Impl-Backend(run 소속·중복·키) / Impl-Optim(값 규칙, compression.validate) | — |
| `SCALAR_RESPONSE_UNSUPPORTED` | 400 | 같음 | Impl-Optim(compression.validate) | Impl-Backend |
| `EXTENSOMETER_INVALID` | 400 | 같음 | Impl-Optim(compression.validate) / Impl-Backend(압축 외 시험) | — |
| `GEOMETRY_KIND_AMBIGUOUS` | 400 | 같음 | Impl-Optim(`resolve_geometry_kind`) | Impl-Backend |
| `GEOMETRY_SYMMETRY_INCOMPATIBLE` | 400 | 같음 | Impl-Optim(compression.validate) | Impl-Backend |
| `SOLVER_MODEL_UNSUPPORTED` | 400 | 같음 | Impl-Backend(⑨ 조합 검사) | — |
| `MATERIAL_FAMILY_UNSUPPORTED` | 400 | 같음 | Impl-Backend(⑨ 조합 검사) | — |
| `FRICTION_SHARE_INVALID` | 400 | 같음 | Impl-Backend(마찰 해석) | — |
| `MODE_B_PLASTIC_SLOTS_EXCEEDED` | 400 | 같음 | Impl-Backend(④ 슬롯 검사) | — |
| `RECIPE_FRICTION_PARAM_MISSING`, `RECIPE_MODEL_DIMENSION_INVALID` | 레시피 정적 | recipe.md §7.1 | Impl-Backend(`recipes/static_check`) | Impl-Solver(.k 리더 제공) |
| `FRICTION_CHECK_FIXED`, `FRICTION_CHECK_SKIPPED`, `FRICTION_HARDENING_CORRELATION`, `REFERENCE_RATE_SPREAD`, `TEST_CONDITION_MISMATCH` | 경고 | result.md §4.10 | Impl-Optim(엔진) | — |
| `COMPRESSION_STRAIN_LIMITED`, `COMPRESSION_BUCKLING_RISK`, `DIMENSION_AREA_MISMATCH` | 경고 | 같음 | Impl-Optim(compression TestSpec·엔진 정렬) | — |
| `COMPLIANCE_IDENTIFY_UNSUPPORTED` | 400 | api.md §7.4 | Impl-Optim(compression.validate·param_space 조건) | Impl-Backend |
| `RECIPE_STP_SYMMETRY_INVALID` | 레시피 정적 | recipe.md §7.1 | Impl-Backend(`recipes/static_check`) | — |
| `solver.lsdyna.batch_env` | 설정·플러그인 기능 | 이 문서 §6, plugins.md §4.2 | Impl-Solver | Impl-Backend(예시 설정 파일) |
| 대칭 배율 출처 = 메시 symmetry, `field_percentile` | 플러그인 기능 | plugins.md §4.2, testspec.md §4 | Impl-Solver(`lsdyna`) / Impl-Optim(`surrogate_compression`) | — |
| `COMPRESSION_ELASTIC_WEIGHT_ZEROED`, `COMPRESSION_E_UNRELIABLE`, `BARREL_RESPONSE_DISABLED`, μ VIF 진단, 압축 유효 범위, `sim:compliance` 처리 | 경고·엔진 | result.md §4.10, testspec.md §8.5·§9.3·§13.6·§13.13 | Impl-Optim(엔진) | — |
| 시험 종류별 치수 출처·`dimension_sources` 수집 | 연동 | api.md §4.5.1 | Impl-Backend | Impl-Optim(결과 기록) |
| `RUN_CURVE_NOT_MEASURED` | 경고 | 같음 | Impl-Optim(엔진, `specimen_meta.curve_origin` 판정) | Impl-Backend(값 수집) |
| 설정 키(§6 「(1.4)」 표시 전부) | 설정 | §6 | 정의 문서의 소유자(testspec·engine·alignment·objective·identifiability·material → Impl-Optim, mesh → Impl-Mesh, matnexus → Impl-Backend) | Impl-Backend(`config/matobserver.example.yaml`, B-29) |
| G3 확인 항목 G3-1–G3-14 | 검증 | §8.1 | 표의 담당 | Verifier(판정 기록) |

## 10. (1.7) 신규 항목 소유표

| 항목 | 종류 | 정의 | 소유(발생) | 통로 |
| --- | --- | --- | --- | --- |
| `max_slope` 직선성 검사·탐색 영역 축소, 해석측 한정, `AlignedTest`의 탐색 끝·축소 횟수 | 엔진(`engine/alignment.py`) | testspec.md §5.2 | Impl-Optim | Impl-Solver(`verify/`가 엔진 `max_slope_fit` 호출 — 코드 변경 없음, check `detail`만) |
| 잡음 백색성 비 R·σ̂ 보정(§5.2 w_n, §8.4 ν_t) | 엔진(`engine/alignment.py`, `engine/friction_check.py`) | testspec.md §5.4 | Impl-Optim | — |
| 출력 간격 `region`·스텝 상한 | 엔진(`engine/alignment.py` `output_intervals`, `engine/context.py`) / dry-run(`verify/dryrun.py`) | testspec.md §5.3 | Impl-Optim / Impl-Solver(dry-run 상한 적용) | — |
| 선택 목적 Φ, joint 예산 하한, plastic 2구간, 연속 실패 차단, `reason_detail`·`optimizer_stats` 기록 | 엔진(`engine/run.py`, `engine/evaluate.py`, `engine/finalize.py`) | testspec.md §8·§8.2·§8.7·§8.8 | Impl-Optim | — |
| `lsq` 1.1.0, `StopSignal.detail` 채움, `diagnostics()` | 플러그인(`optimizers/lsq.py`, `config/plugins.d/optim.yaml`) | plugins.md §4.1 | Impl-Optim | — |
| `MaterialCapabilities.plastic_phase1_fixed` 값 | 플러그인(`materials/`) | plugins.md §4.3 | Impl-Optim | — |
| `StopSignal.detail`, `MaterialCapabilities.plastic_phase1_fixed` 필드, 오류·경고 코드 상수 | 공통 타입(`core/types.py`, `core/errors.py`) | plugins.md §4.1·§4.3, api.md §7.3·§7.4, result.md §4.10 | Impl-Backend(`core/` 규칙) | 전원 |
| 라이선스 대기 분류 | 플러그인 기능(`solvers/lsdyna/`) | plugins.md §4.2, testspec.md §8.8 | Impl-Solver | Impl-Backend(예시 설정 `solver.lsdyna.license_wait_patterns`) |
| `InlineRun.curve_source`, `api.inline_max_points`, `CURVE_TOO_MANY_POINTS`, history `stage_phase`·`run_detail`, `CONSECUTIVE_RUNS_FAILED` 저장 | API·잡(`api/`, `jobs/`, `validation/`) | api.md §4.5·§4.11·§7.3·§7.4 | Impl-Backend | — |
| MatNexus `/curve` 경로의 `curve_source` 표기(`row_count` 기준) | 연동(`matnexus/`) | api.md §4.5.1 | Impl-Backend | Impl-Optim(경고·결과 기록) |
| (2026-12-02) MatNexus `/source` 직접 조회: `TestInput.source_fetch`, 원본 표 읽기·단위 환산·`/curve` 값 대조 열 대응, 크기 상한, `SOURCE_*` 400 코드, 대체 경고 `SOURCE_FETCH_FALLBACK`(E3), `specimen_meta.curve_fetch`·`source_fallback` | API·연동(`api/schemas.py`, `validation/`, `matnexus/client.py`, 새 `matnexus/source.py`) | api.md §4.5.2·§7.4, testspec.md §5.5 | Impl-Backend | Impl-Optim(엔진이 `SOURCE_FETCH_FALLBACK`·`runs[].curve_fetch`를 결과에 기록) |
| `CURVE_DOWNSAMPLED_INPUT`, `CURVE_NOISE_NOT_WHITE`, `ALIGN_TOE_SEARCH_REDUCED`, `ALIGN_TOE_FIT_NONLINEAR`, `OUTPUT_INTERVAL_CAPPED`, `BUDGET_BELOW_RECOMMENDED`, `OPTIMIZER_STOP_DEGRADED`, (12-02) `SOURCE_FETCH_FALLBACK` | 경고 | result.md §4.10 | Impl-Optim(엔진) | Impl-Backend(E3 응답 `warnings`에 실음: `BUDGET_BELOW_RECOMMENDED`(엔진 preflight), `SOURCE_FETCH_FALLBACK`·`CURVE_DOWNSAMPLED_INPUT`(조회 경로 — Backend가 만들고 `specimen_meta`로 엔진에 넘겨 결과에도 같은 경고)) |
| 결과 1.7 필드(`window.*`, `runs[].curve_source`·`curve_fetch`, `cases[].output_steps`, `termination.*`) | 결과 | result.md §4.1·§4.8 | Impl-Optim(조립) | Impl-Backend(저장·스키마) |
| 설정 키(§6 「(1.7)」) | 설정 | §6 | 정의 문서의 소유자(alignment·engine → Impl-Optim, solver.lsdyna → Impl-Solver, api·matnexus → Impl-Backend) | Impl-Backend(`core/config.py` 기본값·범위 검사, `config/matobserver.example.yaml`, B-39) |
| 버전 값 1.7·패키지 0.7.0·스모크 기대값 | 배포 | deploy.md §3.1 | Impl-Backend | — |
| G3-15·G3-16, G4-1·G4-2 | 검증 | §8.1·§8.2 | 표의 담당 | Verifier |

## 11. (1.8) 신규 항목 소유표

| 항목 | 종류 | 정의 | 소유(발생) | 통로 |
| --- | --- | --- | --- | --- |
| 창 규칙 5종·회귀·SE·ρ_E·품질 경고 판정·run/시험 결합·제외 규칙·joint E 범위 | 엔진 순수 모듈(새 `engine/elastic_direct.py`) | testspec.md §8.9.3·§8.9.6·§8.9.8·§8.9.9·§8.9.11 | Impl-Optim | — |
| `elastic_direct` 상(방법 해석·적용 조건·E_d 확정·E0 힌트 교체·단계 구성·예산·joint 강제·(K1) μ̂ 재보정·plastic 2회차·femu 전환·탄성 전용 기록 평가·femu 기록) | 엔진(`engine/run.py`, `engine/context.py`, `engine/evaluate.py`, `engine/finalize.py`) | testspec.md §8.9.1·§8.9.2·§8.9.10–§8.9.12 | Impl-Optim | — |
| (μ 입력 기본) 압축 μ 해석 순수 함수(순서 1–4·권장값·종류 결정·`FrictionResolution`), TestSpec 압축 friction 기본 | TestSpec(`testspecs/compression.py`) | testspec.md §13.5 | Impl-Optim | Impl-Backend(검증에서 호출) |
| (μ 입력 기본) `SlotInput.material_class`·MatNexus 재료군 조회·별칭·`FRICTION_VALUE_REQUIRED`·E3 경고·해석된 요청 기록 | API·검증·MatNexus(`api/schemas.py`, `validation/`, `matnexus/client.py`) | api.md §4.3·§4.5.1·§4.6·§7.4 | Impl-Backend | Impl-Optim(해석 함수) |
| (μ 입력 기본) 엔진 직접 호출 해석·기본 경로 단계(체크 없음)·결과 `friction.source`·경고 조립 | 엔진(`engine/context.py`, `engine/finalize.py`) | testspec.md §13.5, result.md §4.1·§4.10 | Impl-Optim | — |
| 모듈러스 종류별 E 적용(케이스마다 `NeutralMaterial.elastic` 교체, θ `"{slot}.E.{k}"`), 종류별 카드 `cards[]`·주 카드·카드별 `render_card` | 엔진·결과(`engine/evaluate.py`, `engine/finalize.py`) | plugins.md §3 R13, result.md §2·§5 | Impl-Optim | Impl-Backend(artifact 등록) |
| `metadata.elastic`(`moduli` 종류·출처별)·`per_stage.elastic_direct`·`e_by_stage`·탄성 경고 5종(result.md §4.10 (1.8) 표) 조립 | 결과(`engine/finalize.py`, `engine/result_schema.py`) | result.md §4.8·§4.10·§4.14 | Impl-Optim | Impl-Backend(저장·스키마) |
| `ArtifactRef.modulus_kind`·카드별 artifact 등록·다운로드, `EngineServices.add_artifact(modulus_kind=)`, DB 마이그레이션 `user_version` 3(`artifacts.modulus_kind`) | API·artifact·잡(`artifacts/`, `api/schemas.py`, `jobs/services.py`, `jobs/db.py`) | result.md §6 | Impl-Backend | Impl-Optim(`add_artifact` 호출 인자) |
| `elastic_support`·`elastic_conversion`(굽힘·압축 변환·보정 식)·`modulus_kind`, 설정 `testspec.*.elastic_window` 읽기 | 플러그인(`testspecs/bending.py`, `testspecs/compression.py`) | plugins.md §4.5.1, testspec.md §8.9.4·§8.9.5 | Impl-Optim | — |
| 대리모델 운동학 선언 (`incompressible`, false, false) | 플러그인(`solvers/surrogate/beam.py`·`compression.py`) | plugins.md §4.2·§4.2.1 | Impl-Optim | — |
| `lsdyna` 운동학 선언 (`poisson`, true, true)·버전 MINOR | 플러그인(`solvers/lsdyna/adapter.py`, `config/plugins.d/solver.yaml`) | plugins.md §4.2 | Impl-Solver | — |
| `ElasticKinematics`·`SolverCapabilities.elastic_kinematics`·`ElasticInput`·`ElasticConversion`, 경고 6종(탄성 5종 + `FRICTION_RECOMMENDED_USED`)·400 4종(`ELASTIC_METHOD_UNSUPPORTED`·`ELASTIC_WINDOW_INVALID`·`ELASTIC_SOURCE_UNAVAILABLE`·`FRICTION_VALUE_REQUIRED`)·실행 오류 상수(`ELASTIC_DIRECT_FAILED`) | 공통 타입(`core/types.py`, `core/errors.py`) | plugins.md §4.2·§4.5.1, api.md §7.3·§7.4, result.md §4.10 | Impl-Backend(`core/` 규칙) | 전원 |
| 요청 `elastic`(스키마·`ELASTIC_WINDOW_INVALID`·명시 direct 적용 조건 `ELASTIC_METHOD_UNSUPPORTED`)·enum `elastic_direct`·`ELASTIC_DIRECT_FAILED` 저장 | API·검증(`api/schemas.py`, `validation/`, `jobs/`) | api.md §4.2·§4.6.2·§4.7·§7.3·§7.4 | Impl-Backend | Impl-Optim(적용 조건 판정 함수 — `engine.preflight`가 낸 Issue를 ⑨에서 씀) |
| MatNexus 채택 탄성률·선언 물성 조회·출처 조건·`ELASTIC_SOURCE_UNAVAILABLE`·`specimen_meta.matnexus_elastic`·`elastic.adopted` 해석 | 연동(새 `matnexus/elastic_reference.py`, `matnexus/client.py`, `validation/`) | api.md §4.5.3 | Impl-Backend | Impl-Optim(대조·결과 기록) |
| 설정 키(§6 「(1.8)」) | 설정 | §6 | 정의 문서의 소유자(engine·testspec → Impl-Optim, matnexus → Impl-Backend) | Impl-Backend(`core/config.py` 기본값·범위 검사, `config/matobserver.example.yaml`, B-43) |
| 버전 값 1.8·패키지 0.8.0·스모크 기대값, 1.7 재현 키 안내 | 배포 | deploy.md §3.1·§3.6 | Impl-Backend | — |
| G3-17(판정)·G3-18·G4-3, O-49·O-53·O-54 판정·기록 | 검증 | §5.3·§8.1·§8.2 | Verifier | 표의 담당 |

## 변경 이력

| 버전 | 날짜 | 변경(추가·기본값 조정만, 기존 필드 의미 불변) |
| --- | --- | --- |
| 1.0 → 1.1 | 2026-11-08 | `CalibrationSpec.plasticity_mode`·`explicit_check`, `EngineServices.job_options`, 옵션 읽기 우선순위, `CalibrationCancelled`(§4.1) |
| 1.0 → 1.1 | 2026-11-08 | 설정 키 `engine.stages.*.optimizer`, `material.mat024_table.first_node_strain`(§6) |
| 1.0 → 1.1 | 2026-11-08 | 완료 테스트 M-9, S-12, O-16–O-19, B-12–B-13, 계약 테스트 범위 갱신(§5) |
| 1.1 → 1.2 | 2026-11-09 | G2 노이즈 분포 기준(O-4·O-5), 노이즈 모델·시드 목록 1–13 |
| 1.1 → 1.2 | 2026-11-09 | 설정 `engine.stages.joint.*`, `material.mat024_table.smoothing_weight`(§6), 완료 테스트 O-20·O-21 |
| 1.2 → 1.3 | 2026-11-09 | deploy.md 추가: `scripts/windows/`, CLI 운영 명령 소유(§1), 설정 `runtime`·`logging`·`doctor`·`matnexus.probe_path`·`worker.heartbeat_s`·`solver.lsdyna.executable/version_command`, `file:` 참조(§6), 완료 테스트 B-15–B-20 |
| 1.3 → 1.4 | 2026-11-30 | 파일 소유 추가(`engine/friction_check.py`, `testspecs/compression.py`, `solvers/surrogate/compression.py`, 축대칭·압판 메셔, 픽스처), surrogate 같은 패키지 import 예외(§1) |
| 1.3 → 1.4 | 2026-11-30 | §2 2D `*ELEMENT_SHELL` 활성·§2.1 축대칭 규격, eighth 대칭·`sym_z0`·`axis` 세트, §4.1 ResolvedTest·검증 순서 보강, §4.3 압축 MeshOptions, §4.6 `scalar_error`·`friction_check.run` |
| 1.3 → 1.4 | 2026-11-30 | 완료 기준 M-10–M-15, S-13–S-20, O-22–O-36(G2-압축 기준), B-21–B-31, G2-압축 잡음 주 |
| 1.3 → 1.4 | 2026-11-30 | 설정 키(§6), 결정 추적(§7), B-8, §8.1 G3 확인 항목, §9 신규 항목 소유표 |
| 1.3 → 1.4 | 2026-11-30 | (재검토 반영) 머리말 완료 기준 범위, B-23 10종, B-8 대칭 배율 수정 영향, `solver.lsdyna.batch_env`·Windows `batch_command` 예, §9 공통 타입·batch_env 행 |
| 1.3 → 1.4 | 2026-11-30 | (검토 반영) O-26 픽스처·기대값, O-25 VIF 기록, O-37·O-38, S-21, B-32·B-33, B-25 갱신, 설정 키 변경(초안의 matnexus 치수 출처 키 삭제 → `testspec.{bending,compression}.dimension_source`, 초안의 μ 민감도 단일 임계 → `mu_sensitivity_tol_floor`·`mu_sensitivity_noise_factor`, 추가 `valid_range_volume_percentile`·`compliance_bounds_m_per_n`·`zero_uncalibrated_compression_elastic`·`friction_vif_r2_threshold`), U-4 → B-9, G3-7·G3-8 갱신, G3-14 추가, §9 소유 행 |
| 1.4 → 1.5 | 2026-11-30 | 배포 개정(deploy.md §1.9–§1.13: 릴리스 패키지 zip·`update.bat`·`rollback.bat`·`dev_update.bat`). 이 문서는 버전 값만 바뀜 — `scripts/windows/` 파일 목록(§1), B-19 확장·B-21 값 1.5("1.0"–"1.5" 수용·"1.6" 거절), 새 완료 기준 B-34·B-35는 deploy.md §4 |
| 1.5 → 1.6 | 2026-11-30 | 압축 Verifier 판정 반영(decisions 2026-11-30): 완료 기준 O-39·O-40, O-33 「1.3 대비 수치 동일」 → 「수치 변경, 재판정」(O-40), O-29 C 없는 곡선 기준 명시, G2-압축 기본 설정 판정 주, S-15 공용 접촉 ID 리더 `deck.kfile.contact_ids`(정적 검사 포함, 38f3eca), 설정 키 `alignment.max_slope_slope_tol`(0.03)·`max_slope_band` 기본 0.7(§6), B-10, B-21 값 1.6, G3-8 갱신 |
| 1.5 → 1.6 | 2026-12-01 | O-39 (c) `max_slope` R4(testspec.md §5.1·§5.2 ④·`elastic` 단계 비교 구간) 추가, G2-압축 1.6 판정 주에 R4 기준 명시 |
| 1.5 → 1.6 | 2026-12-01 | G2-압축 잡음 주(1.4): 배럴링 잡음 rng를 곡선 잡음과 독립 흐름 `default_rng([seed, 1])`로 분리(O-24 Δμ 점 수 결합 제거, 기준 ≤4% 불변, 사용자 결정) |
| 1.6 → 1.7 | 2026-12-01 | 설계 검토·사용자 결정(decisions 2026-12-01) 반영: 완료 기준 O-41–O-48(O-28 xfail 해제는 O-45, O-23 구성 E 기준은 제안·기록), S-22, B-36–B-39, B-21 값 1.7·패키지 0.7.0, G2 1.7 판정 주, 설정 키(§6: `alignment.*` 9개·`engine.*` 6개·`api.inline_max_points`·`solver.lsdyna.license_wait_patterns`, 레지스트리 `lsq` 기본 옵션), 결정 추적(§7), B-11, G3-8 갱신·G3-15·G3-16(§8.1), §10 1.7 신규 항목 소유표 |
| 1.6 → 1.7 | 2026-12-01 | (조정 반영) O-25 (a) 문구 확정 — 시드별 판정(테이블 최대 ≤5%·J/J(참값) ≤1.2·\|Δμ\| ≤0.04)과 (a) 집합의 분포 판정(중앙값 ≤3%, 집합 5개 이상일 때만) 분리. O-47에 `lsq` 오염 판정 「폴백 여부가 중심점과 다름」·전 평가 폴백 덱 항목, O-48 참고에 통합 브랜치 G2 최대값(O-23 3.79%, O-24 3.82%, O-27 3.43%, 굽힘 O-5 4.64%) |
| 1.6 → 1.7 | 2026-12-02 | Verifier 검토·사용자 결정(decisions 2026-12-02) 반영: O-23·O-24 E 기준 확정(중앙 ≤0.75%·최대 ≤1.5%), O-48 수치 변경 규칙 목록에 joint 하한·2구간 추가·Φ 기본 켬과 초과 시 원인 분리 절차(①–④), O-25 (a) **1.6 대비 해석 변경** 명시(시드별 판정 + (a) 집합 5개 이상일 때만 중앙값 판정), O-41 (d) 정정(`max_iter = 0`은 검사 끔, 미해소 분기는 `max_iter = 1`), O-43 빈 Ω1·n_e 적용값·굽힘 같은 간격 조건, O-45 (b) 조건 (e)·cap 식, O-46 명시값 우선·클램프, S-22 획득 문구, B-37 `row_count` 기준, B-39 범위 검사 확대, **B-40**(MatNexus `/source` 대역 서버 시험), G2 1.7 주의 1.6 규칙 7개 명시, §6 `matnexus.source_*`·`solver.lsdyna.license_acquired_patterns`·범위, §7 결정 추적 5줄, §8 가정 B-11 → **V-17**(§5.4 B-11과 번호 중복 해소)·수치 변경/불변 서술 정정, G3-15·G3-16 문구를 수집 도구 실제 범위에 맞춤, §8.2 G4-1·G4-2, §10 소유표 |
| 1.6 → 1.7 | 2026-12-02 | (2차 Verifier 검토·사용자 결정 E1·E2 반영) O-44 (a) O-9 기본값 n_f = 5 통과 명시, O-47 레지스트리 기본값(`frozen_max_stalls` 등), O-48 신설 E 기준 예외 문구·**E 기준 전 구성 측정**(5000점 10구성 통과, 2000점 6구성 최대 초과 — 기준 불변, 결정 대기 — 아래 행에서 확정)·O-23·O-24 주, O-41 (c) lttb 중앙값 경계 재측정(+0.45%/1.07%), B-40 (c)(e)(f)(g)(h) 갱신(E1 전송 실패 대체, MatNexus 파서 동작 일치, 필수 채널·허용치·`candidates`·basename), G4-2 「같음」 허용치, §6 joint null 의미·`source_match_rel_tol` 허용치 식, §7 결정 추적(`source_fetch` auto·joint 명시값 우선·E1·E2) |
| 1.6 → 1.7 | 2026-12-02 | (사용자 결정) O-23·O-24 E 기준 점 수별 확정 — 5000점 중앙 ≤0.75%·최대 ≤1.5%(그대로), 2000점 변형 중앙 ≤0.75%·최대 ≤2.0%(근거: 2000점은 탄성 비교 구간(Ω1) 원시 점이 5000점의 40%라 E 산포가 약 1.6배(점 수 제곱근), 측정 최대 1.79%(출력 간격 `region` 포함) 대비 여유 약 10%, 초과는 시드 8 단일이며 1.6 규칙에서도 동일). O-23·O-24·O-48·§7 결정 추적 |
| 1.6 → 1.7 | 2026-12-02 | (3차 Verifier 검토·메인 결정 반영) V-17 수치 변경 목록에 §5.2 직선성 가드·§5.4 R 보정, O-48 수치 문구 정정(1.6 규칙 대조 ±0.03%p, `region` −0.04–+0.06%p, 대조값 참조, 5000점 한정 문구), O-41 끝 금속형 E 기준 = O-23 준용으로 통일, B-40 (h) context 키 집합·`source_sha256` null, §7 메인 결정 M, §10 경고 통로(E3의 `SOURCE_FETCH_FALLBACK`·`CURVE_DOWNSAMPLED_INPUT`) |
| 1.6 → 1.7 | 2026-12-02 | (사용자 결정) `lsq` 폴백 격리 제거 반영: O-44 (b), O-47(폴백 격리 없음·`fallback_key` 삭제), §6 최적화기 옵션, V-17, G2 1.7 주, §7(결정 행·M 행 대체 표기), §10 엔진 행 |
| 1.6 → 1.7 | 2026-12-03 | 12-03 메인 결정: degraded는 종료 시점 상태로 판정 — O-47에 `degraded` 판정 기준(회복해 수렴하면 `false`, 끝까지 고정 열·마지막 반복 스칼라 전환이면 `true`, `zero_objective`는 `false`) 명시 |
| 1.6 → 1.7 | 2026-12-03 | 12-03 메인 결정: n_e 하한 4·toe_fit_min_points, 기본 20 — O-43 n_e 적용값 = max(설정값, 4·`toe_fit_min_points`)·예시값, §6 `alignment.output_elastic_min_steps` 기본 12 → 20, G3-15 n_e = 20. 근거(묶음 C 측정): n_e 12에서 `elastic` 단계 해석측 `max_slope` 맞춤 원본 점이 금속형(Ω1 ≈ 1%) 4개 < 5 → O-41 (f) 시드 12 J/J(참값) 4.24, 금속형 균일·LTTB 시드 1–3 \|E\| −17 ~ −18% → n_e 20에서 1.06·≤2.2%. 폴리머 G2(O-43 스텝 수 1,711 → 729)는 불변 |
| 1.6 → 1.7 | 2026-12-03 | (F 묶음) O-48 판정 결과 기록(1.7 기본 설정 전 항목 기준 안, 원인 분리 미발동, 여유가 작은 항목 리스크), joint 예약 참고 수치 정정(O-46·O-48·V-17: 굽힘 O-5 table 24 → 30, O-23 32 → 32, O-24 32 → 33 — 이전 33·33·36은 d_j를 1 크게 센 값, 규칙 불변), B-40 (k) 시험 위치, §8.1 G3-15·G3-16 문구를 수집 도구 1.7 범위(출력 간격 규칙 비교 G3-R, 대기·획득 패턴 불리언·분류 조건 대조)에 맞춤 |
| 1.7 → 1.8 | 2026-12-02 | 탄성 직접 산정(사용자 결정 2026-12-02 D1–D5, testspec.md §8.9): 머리말, §1 `engine/elastic_direct.py`·`matnexus/elastic_reference.py`, §4.1 `CalibrationSpec.elastic`, §4.6 순수 함수 행, 완료 기준 S-23·**O-49**(direct 모드 G2 재판정, 기준 불변·가장 작은 여유 O-24 μ 0.15 E 중앙 0.71/0.75%와 원인 분리)·**O-50**(직접 E 정확도: 잡음 0% ≤0.1%, 압축 5000 0.5/1.5·2000 0.75/2.0·원시 0.5/1.5·LTTB 0.75/1.5, 굽힘 0.3/0.75%)·O-51·O-52·**O-53**(편향 민감도 기록)·**O-54**(femu 비트 재현)·O-55·O-56·B-21(1.8)·B-41–B-43, G2 1.8 주, §6 설정 키(`engine.elastic_method`·`engine.elastic_direct.*`·`testspec.*.elastic_window`·`matnexus.elastic_reference_fetch`), §7 결정 추적 6줄, §8 V-18, §8.1 **G3-17**(direct joint 게이트 — 판정 항목)·G3-18·G3-14 주, §8.2 G4-3, §11 1.8 신규 항목 소유표 |
| 1.7 → 1.8 | 2026-12-02 | (사용자 결정 F1–F3 반영) O-49 O-27 카드별 E 기준(굽힘 카드 = O-27, 압축 카드 = O-23·O-24 E)·종류별 E 측정값(압축 카드 E 0.72/1.13% — 가장 작은 여유)·O-37 자동 0은 femu로, O-50 종류별, O-52 (f) 같은 종류 결합, O-54 새 키 제외 목록, O-55 (e) 종류별 E·(f) 출처, O-56 `moduli`·차이·경고 없음, **O-57** 종류별 카드(개수·카드별 E = 그 종류 E·공통 테이블·주 카드·artifact), B-42 (l), **B-44** 다중 카드 저장·제공, §6·B-43 `matnexus_mismatch_rel` 삭제, V-18, §7 D5 갱신·F1–F3, G4-3, §11 소유 행 |
| 1.7 → 1.8 | 2026-12-03 | (Verifier 검토·사용자 결정 G1·G2 반영) O-49: O-27 압축 카드 E 기준 = 압축 기준(G1 — 기준 대상 변경 근거), ③ O-27 압축 카드 대조값 = direct·joint 끔 0.21/0.84%(원자료), 평가 수 정정(coeff 60 → 80, +33%). O-55 (e′) μ 고정 + μ 식별 압축(G2). B-42 (d) `chord` 제외·(m) `femu` + `matnexus_adopted`·(n) `declared_status`, B-44 DB 마이그레이션(`user_version` 3). §4.1 `add_artifact(modulus_kind=)`. G3-17 무잡음 판정(잡음 시드 기록만, 근거: G2 잡음만으로 g > 0.5% 굽힘 3/13·압축 3–7/13). §11 「MatNexus 대조 d_r·d_t」 삭제·DB 소유 행. §7 G1·G2·Verifier 행 |
| 1.7 → 1.8 | 2026-12-03 | (2차 Verifier 검토 반영) O-49 ③ 「joint 켬만 초과」 = 보류(기록·보고, direct 구조 판정은 joint 끔 값), O-27 행에 1.8 카드별 기준 안내, O-55 (e′)·§7 G2 「D4 강제 joint 없음, (ii) 설정은 그대로」, B-42 (l)(m)(n) 순서, 원자료 경로 `docs/evidence/1.7/`·`docs/evidence/1.8/`(O-48 「계획서 §3.6 표」·O-49·G3-17 참조 치환) |
| 1.7 → 1.8 | 2026-12-03 | (재기준) 1.7 확정본(main `dc5ba33` — 12-03 개정: `lsq` degraded 종료 시점 판정, n_e = max(`output_elastic_min_steps`, 4·`toe_fit_min_points`)·기본 20, joint 예약 참고 수치 정정, O-48 판정 결과)과 병합. 1.8 규칙·기본값 불변. O-44 (d) 정체·시간 종료와 겹친 최적화기 정지(권고 ①), B-37 `row_count` 없는 응답(4999 → `original`, 5000 → `downsampled`, 권고 ②), B-43 기본값 사본 일치(`alignment.DEFAULTS`·`SourceOptions`·n_f 대체값·1.8 `elastic_direct` 기본값 = `core/config.py`, 권고 ③), O-52 (a) 1.7 구현 필드(`AlignedTest.x_toe_fit_hi`, `force_window` 접근자). **O-49**: O-41 (f)·O-42 (d)를 대상에 추가(1.8 기본에서 direct로 돎), 참고 수치를 「설계 측정(1.7 구현 전 규칙)」과 「1.7 최종 구현 위 재측정」(testspec.md §8.9.13, `docs/evidence/1.8/rebase17/`)으로 나눔 — O-27 `mat024_table` 압축 카드 E 0.77%(기준 0.75% 초과 예상, 원인 출력 간격 `region`, joint 끔 0.21% → 구현 뒤 같으면 「보류」), O-24 μ 0.15 0.73%(table·coeff), O-42 (d) 테이블 최대 4.48%, 원인 분리 ② 재측정 값, 평가 수 기록 기준 명시. 구현 후 재판정. 표 안 파이프 문자(\|) 이스케이프 정정(변경 이력 12-03 n_e 행 — 표 깨짐, 내용 불변) |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 K1) O-49: O-27 판정 구성 = joint 없는 μ̂ 보정 직접 E(testspec.md §8.9.9 순위 2), 판정 항목·기준(압축 카드 E 중앙 ≤0.75%·최대 ≤1.5%, 굽힘 카드 E 0.5/1.5%, 테이블 3/5%, J비 ≤1.2, μ O-24), 참고 수치 = `f1_off`(재측정 0.21/0.84%·1.36/1.99%·1.035·72평가), 「O-27 보류」 규칙·초과 예상 삭제(해소), 대조값 문구, 가장 작은 여유 = O-24 μ 0.15, 평가 수 O-27 감소(98 → 70·60 → 43). O-55 (e) O-27 θ에 E 변수 없음(기본), **(e″)** 순위 2 절차(대리모델 `no_friction_correction`·가짜 `end_friction = true`로 재보정 식·tol 분기·2회차 초기점·평가 합·`skipped_budget`·순위). §6·B-43 `engine.elastic_direct.friction_update_tol`(0.003), V-18 키 15개, §7 K1 행, §11 소유표 |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 「μ 입력 기본」) O-49 판정 구성: 기본 경로(μ 입력 고정) = O-22·O-23·O-37·O-38·**O-27f**(O-27 픽스처 μ 참값 고정 — 새 측정 G2 압축 카드 E 0.21/0.84%·테이블 1.36/2.00%·67평가) / 선택 기능(μ 식별) = O-24·O-25·O-26·O-27(기준 불변, 탄성 마찰 모델 한계는 기록), μ 입력 오차는 기록. O-27 행 주, O-54 재현 키 10번, **O-58**(μ 해석 함수·기본 경로 단계·`femu` 동일·엔진 직접 호출·1.7 재현), **B-45**(`material_class`·MatNexus 재료군 유도·400 `FRICTION_VALUE_REQUIRED`·502·해시), §6 `testspec.compression.friction_default`·`mu_recommended`·`matnexus.material_class_aliases`, B-43 범위, V-18, G3-14 주, §7 행, §11 소유 3행 |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 「결합 μ 식별 정확도 경고」) O-55 (e″) (ⅵ) 경고 판정(발생 잡·키 집합·`mu_in_range` 경계·`path`·경고 없는 구성), O-56 경고 5종, O-49 선택 기능: 기준 유지·경고·구현 후 기록(탄성 마찰 대리모델 O-27 μ 0.15·0.3, `end_friction = true`), §7 결정 행, §11·O-54 경고 5종. `FRICTION_VALUE_REQUIRED` 메인 가정 확정(§7 μ 입력 행). 자기 검증 K1: O-49·O-55·O-57·§7의 testspec 절 참조에 파일 이름 명시(내용 불변) |
| 1.7 → 1.8 | 2026-12-03 | (독립 Verifier `f0ffe53` 검토 반영, 메인 방향) **O-58 (f)**: 1.7 재현 설정(`friction_default: identify`)에서 값 없는 `{mode: "fixed"}` = 1.7 규칙 그대로 레시피 `fric`(권장값·경고·400·재료군 조회·엔진 `INTERNAL_ERROR` 없음, 1.7과 비트 동일)·생략된 `share_with` 대상 통과, (a) 1.8 기본 표기, (b) 값이 있는 슬롯끼리만 비교(모드 B 층 슬롯 예). **O-54**: 제외 필드에 `metadata.tests[].friction.material_class`·`class_source`(null)와 result.md 1.8 새 필드 대조 결과(나머지는 direct·1.8 μ 기본에서만 — 비교에 없음), 재현 키 10번 대상 요청 범위, 「1.8 경고 6종」. **O-50**: 2000점 측정 범위 0.52–0.54/1.06–1.39 → **0.33–0.54/1.05–1.39%**(O-23·O-24 구성, O-22 별도 0.11/0.34 — 원자료 `elastic_direct/a1_cmp.jsonl` 재계산 `docs/evidence/1.8/f1/o50_summary.txt`), 무잡음 ≤0.017% 출력 `docs/evidence/1.8/f1/n0.txt`(1.7 최종 코드 재실행, 최대 0.0168%). **O-55 (e′)·§7 G2**: μ 고정 + μ 식별 압축 잡은 `joint: on`이어도 압축 joint 없음(`reason = mu_fixed_compression`, 결정 원문 「joint 없음」). **B-43**: `material_class_aliases` 라벨 단위 병합·설정 안 라벨 정규화 중복 = 로드 오류, §6 형식 `{라벨: 종류}`. **B-45**: (c) 병합, (d) `inline_runs` 시험 단위·⑥ 이후 건너뜀, (d′) 생략된 `share_with` 대상 400, (h) 1.7 재현 설정. **§11**: core 행 「경고 5종·400 3종」 → 경고 6종·400 4종(코드 이름 명시), 결과 조립 행·O-56은 「탄성 경고 5종」으로 범위 명시 |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 12-03 2건 — Verifier 지적 4·7) **G3-18 ①′**: 권장 μ가 보정식 검증 범위(μ ≤ 0.2) 밖이라 h₀/D₀ {0.5, 1, 2} × μ 0.3·0.4 × ν 0.30(금속)·0.49(고무류, ν ≤ 0.49) 12점 추가, 판정 e_β = (1 + β_LS)/(1 + β_식) − 1, 모든 점 ≤ 0.75%면 유지·넘으면 계수 재적합 → 안 되면 「femu 전환 재결정」 기록 규칙(측정 표·재료 종류·선택지를 결정 기록에 올려 사용자 결정, 그 전까지 direct + 경고), G3는 막지 않음. O-51: μ 0.3·0.4·ν 0.49에서 direct 유지·`femu` 전환 없음. **순위 1 = 사용자 입력 μ 압축**: O-52 (f) ②, O-55 (e′)(`reason = mu_input_compression` — 이름 변경), (e″) 제목, (ⅴ) **권장값 압축 + μ 식별 압축 → 굽힘 있으면 순위 2·없으면 순위 3**(1.7 재현 설정 레시피 `fric` 압축도 같은 순위, `friction.source`는 `fixed_request`). §7 결정 2행 추가·G2·K1 행 문구 |
| 1.7 → 1.8 | 2026-12-03 | (메인 해석 — 12-03 결정 근거 「권장 μ 오차 전달 방지」) 결합 제외 ③ 권장값 압축(같은 종류에 사용자 입력 μ 압축이 있으면 압축 E는 사용자 입력 μ 압축들만으로 결합, `friction_recommended` 기록, FE·소성 기여 그대로, `femu`·1.7 재현 설정 미적용): O-52 (f) ③, O-55 (ⅴ) 판정 1줄 — 사용자 입력 μ + 권장값 압축 (가) μ 식별 없음·(나) μ 식별 있음(순위 1이 같은 E)·(다) `femu`·재현 설정 없음, §7 「메인 해석」 행 |
| 1.7 → 1.8 | 2026-12-03 | (`52df5fd` 독립 재검증 반영) **N1** O-52 (f) ②·③ 한정(결합에 남은 사용자 입력 μ 압축), O-55 (ⅴ) **(라)** 사용자 입력 μ 압축이 ①(`uncalibrated_compression`)·`all_runs_failed`로 빠지면 ③·② 미적용·권장값 결합·μ 식별 순위 2·3. **N2** §7 G2·K1·순위 1 행 「사용자 입력 μ 압축의 직접 E」(결정 원문은 인용 표기), B-45 (c) 재료 조회 = 요청 하나에서 서로 다른 `material_id`마다 1회(api.md §4.6). **N3** §7 검증 범위 밖 μ 행: 사용자 결정은 「경고만 + G3-18 측정, 크면 femu 전환 재결정」까지, 0.75% 기준·계수 재적합 먼저는 **메인 해석**, 재적합 계수는 ①의 0.5%p 기준도 만족해야 채택(①′ 0.75%는 범위 밖 점 전용 — G3-18 행에도 1문장). §7 메인 해석 행에 같은 한정 |
