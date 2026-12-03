schema_version: 1.8 · 상태: 초안(MINOR 1.8 — `SolverCapabilities.elastic_kinematics`(탄성 운동학 선언, 기본 None = 1.7 플러그인 호환), TestSpec 선택 메서드 `elastic_support`·`elastic_conversion`·속성 `modulus_kind`(탄성 직접 산정), §3 R13 모듈러스 종류별 E, 계약 S20·T19–T21. 1.7 항목은 그대로) · 2026-12-02 · 2026-12-03 1.7 확정본(main `dc5ba33`, 12-03 개정·구현 해석 포함) 위로 재기준

# 플러그인 계약

근거: plan.md 「모듈 분리·교체 구조」, 「재료 슬롯과 멀티스케일 등가화」, 「시험 정의(TestSpec)」, decisions.md(플러그인 5종 분리, 슬롯 구조, 기본 카드 MAT_001/MAT_024, 2026-11-30 2차 압축 착수·비-J2 확장 지점 예약·LS-DYNA 단일 솔버 유지).

식별 엔진은 아래 5개 인터페이스에만 의존한다. 하나를 바꿔도 엔진과 나머지 플러그인은 수정하지 않는다. 구현 이름은 엔진 코드에 쓰지 않고 레지스트리 설정에서만 나온다.

| 플러그인 | 레지스트리 `type` | 1차 구현(이름) | (1.4) 2차 구현 | 확장 후보 |
| --- | --- | --- | --- | --- |
| Optimizer | `optimizer` | `bo`, `lsq`, `random`(시험용) | — | `srsm`, 외부 라이브러리 |
| SolverAdapter | `solver` | `lsdyna`, `surrogate_beam`(기준 구현·대리모델) | `lsdyna` 축대칭 2D·1/8 대칭 확장, `surrogate_compression`(압축 대리모델, §4.2.1) | 타 솔버(CalculiX는 보류 — decisions 2026-11-30) |
| MaterialModel | `material_model` | `mat001`, `mat024_coeff`, `mat024_table` | 같은 3종(모드 B 탄소성 다중 슬롯 허용) | `mat187`, 사용자 경화식, 비-J2 재료군(§4.3.1 예약: 초탄성·크러시블 폼·cohesive) |
| GeometryMesher | `geometry_mesher` | `box`, `layered_box`, `stp`, `jig.bending3p_rollers` | `cylinder`, `frustum`(축대칭 `quad4_axisym`), `box`·`layered_box` 압축 배치(`height` 키), `jig.compression_platens` | 중공·다층 원기둥 |
| TestSpec | `test_spec` | `bending` | `compression`([testspec.md §13](testspec.md)) | `generic`, `shear`, `bending_dynamic`(n차), 점착·접착(3차 후보) |

(1.4) 2차 이전 표의 확장 후보 `axisym`은 별도 메셔가 아니라 `cylinder`·`frustum` 메셔의 토폴로지 `quad4_axisym`으로 흡수한다.

(1.8) 탄성 직접 산정([testspec.md §8.9](testspec.md), 사용자 결정 2026-12-02 D1–D5): 플러그인 종류는 늘지 않는다. SolverAdapter는 순방향 모델의 「탄성 운동학」을 선언하고(§4.2 `elastic_kinematics`), TestSpec은 곡선 → 응력·변형률 변환과 보정 계수를 선택 메서드로 제공한다(§4.5 `elastic_support`·`elastic_conversion`). 창·회귀·품질·결합은 엔진(`engine/elastic_direct.py`)이 맡는다. 두 필드·메서드가 없는 1.7 플러그인은 그대로 로드되고 그 잡은 1.7 단계(`femu`)로 돈다.

## 1. 공통 타입 (`matobserver.core.types`)

모든 Python 객체 수치는 **SI**다. LS-DYNA 파일(.k)만 mm·N·s·tonne이며 변환은 SolverAdapter·GeometryMesher의 파일 writer 안에서만 한다([module-boundaries.md §3](module-boundaries.md)). 아래는 타입 힌트 수준 계약이다(구현은 `dataclass(frozen=True)` 권장).

```python
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, ClassVar, Literal, Mapping, Protocol, Sequence, runtime_checkable
import numpy as np

Theta = Mapping[str, float]          # 전역 이름 "{slot}.{param}" 또는 "_test.{test_key}.{param}" → SI 값
Stage = Literal["elastic", "plastic"]  # 확장: "rate"(n차), "friction"(예약 — 1.4 압축 μ는 "plastic" 태그, testspec.md §13.5), "alignment"(n차 time_shift)

@dataclass(frozen=True)
class Issue:                         # 검증 결과 1건 (api.md §7.4 코드 체계)
    code: str
    message: str
    severity: Literal["error", "warning"]
    field: str | None = None
    context: Mapping[str, Any] = field(default_factory=dict)

@dataclass(frozen=True)
class ParamSpec:
    name: str                        # 슬롯 내부 이름 ^[A-Za-z][A-Za-z0-9_]{0,15}$ (예: "E", "sigma_y")
    unit: str                        # SI 단위 문자열: "Pa", "1", "m/N" ...
    lower: float
    upper: float
    initial: float | None            # None이면 엔진이 TestSpec.initial_guess 또는 범위 중앙(log면 기하평균)
    scale: Literal["linear", "log"]  # 최적화기 정규화 공간
    stage: Stage
    description: str = ""

@dataclass(frozen=True)
class Constraint:
    kind: Literal["monotonic_nondecreasing", "linear_le"]
    params: tuple[str, ...]          # 같은 ParamSpace 안의 이름
    coeffs: tuple[float, ...] = ()   # linear_le: Σ coeffs[i]·θ[params[i]] ≤ bound
    bound: float = 0.0

@dataclass(frozen=True)
class ParamSpace:
    params: tuple[ParamSpec, ...]
    constraints: tuple[Constraint, ...] = ()
    def names(self) -> tuple[str, ...]: ...
    def subset(self, stage: Stage) -> ParamSpace: ...
    def qualify(self, slot: str) -> ParamSpace: ...   # 이름 앞에 "{slot}." 부착

# ---- 솔버 중립 재료 (MatNexus 카드 블록 어휘) ----
@dataclass(frozen=True)
class ElasticBlock:
    youngs_modulus: float            # Pa
    poisson_ratio: float             # 1, 입력값 기록(식별 안 함)
    density: float                   # kg/m^3, 입력값 기록

@dataclass(frozen=True)
class TableRow:
    plastic_strain: float            # 1 (진소성변형률)
    true_stress: float               # Pa

@dataclass(frozen=True)
class RateTableRow:                  # n차 예약
    strain_rate: float               # 1/s
    plastic_strain: float
    true_stress: float

@dataclass(frozen=True)
class RateTableBlock:                # MatNexus `rate_table` 블록과 같은 {values, rows} 모양 (n차 예약)
    values: Mapping[str, Any]        # "model"("cowper_symonds"|"table"...), "cs_d"(1/s), "cs_p"(1), "rate_count"(int) 등
    rows: tuple[RateTableRow, ...]   # 속도별 표. Cowper–Symonds 요약만 있으면 빈 튜플

@dataclass(frozen=True)
class NeutralMaterial:
    elastic: ElasticBlock
    table: tuple[TableRow, ...] | None = None          # None = 탄성 전용
    rate_table: RateTableBlock | None = None           # n차
    extensions: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    # extensions 키 = "<solver>.<keyword>" (예: "lsdyna.mat187"). 솔버 전용 필드만.
    family: str = "j2_plasticity"                      # (1.4) 재료군 식별자(§4.3.1). 1·2차 구현은 이 값만
    blocks: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    # (1.4 예약) 비-J2 재료군의 솔버 중립 블록. 키 = MatNexus 카드 블록 키(§4.3.1). j2_plasticity는 항상 빈 매핑
    def to_card_blocks(self) -> dict[str, Any]: ...    # result.md §3 card_blocks JSON

class CancelToken(Protocol):         # 취소 신호 (Backend 워커가 구현, api.md §4.12)
    def is_set(self) -> bool: ...

# ResponseDef / ExtractorRef / ResponseWindow 는 testspec.md §3 정의를 같은 모듈(core/types.py)에 둔다.
# MeshResult / JigResult / GeometrySpec 은 §4.4, RunRecord / TestData 는 §4.5.
```

`to_card_blocks()` 출력(MatNexus 카드 내보내기·export-profile의 `Need(block, values)` 어휘와 동일 키):

```json
{
  "elastic": {"youngs_modulus": 2.31e9, "poisson_ratio": 0.38, "density": 1200.0},
  "table": [{"plastic_strain": 0.0, "true_stress": 4.1e7}, {"plastic_strain": 0.01, "true_stress": 4.8e7}],
  "rate_table": null
}
```

n차 `rate_table` 형(MatNexus `deck.values("rate_table")`·`deck.rows("rate_table")`와 같은 키): `{"values": {"model": "cowper_symonds", "cs_d": 40.4, "cs_p": 5.0, "rate_count": 0}, "rows": [{"strain_rate": 0.001, "plastic_strain": 0.0, "true_stress": 3.0e8}]}`.

`NeutralMaterial` 불변식(모든 MaterialModel 공통, 계약 테스트 M2):

| 규칙 | 기준 |
| --- | --- |
| E | `youngs_modulus > 0`, 유한 |
| ν | `-1 < poisson_ratio < 0.5` |
| ρ | `density > 0` |
| table 길이 | None 또는 ≥ 2행(MatNexus `MIN_POINTS = 2`) |
| 첫 행 | `plastic_strain == 0.0` (항복점, MAT_024 SIGY) |
| 변형률 | 엄격 증가 |
| 응력 | 비감소(`true_stress[i+1] ≥ true_stress[i]`), > 0 |
| (1.4) family | `family == "j2_plasticity"`이면 `blocks == {}`이고 `to_card_blocks()` 키 집합은 1.3과 같다(계약 M4 불변). 다른 family 불변식은 그 재료군을 여는 MINOR에서 정한다 |

## 2. 레지스트리 (설정 파일)

- 위치: `registry.paths`(기본 `["config/plugins.d"]`) 아래 `*.yaml`을 이름순으로 모두 읽어 합친다. 에이전트별 파일을 나눠 충돌을 막는다: `mesh.yaml`(Impl-Mesh: geometry_mesher), `solver.yaml`(Impl-Solver: lsdyna), `optim.yaml`(Impl-Optim: optimizer, material_model, test_spec, surrogate_beam). [module-boundaries.md §1](module-boundaries.md)과 같음.
- 같은 (`type`, `name`)이 두 번 나오면 기동 실패.
- (1.4) 추가 항목의 파일: `mesh.yaml` ← `cylinder`, `frustum`, `jig.compression_platens`(Impl-Mesh) / `optim.yaml` ← `test_spec: compression`, `solver: surrogate_compression`(Impl-Optim) / `solver.yaml` 변경 없음(`lsdyna` 기능 확장은 `version` MINOR 증가로 표시, Impl-Solver).

```yaml
schema_version: "1.0"
plugins:
  - type: material_model            # optimizer | solver | material_model | geometry_mesher | test_spec
    name: mat024_table              # 요청·결과에 쓰는 이름 ^[a-z0-9_.]{2,40}$
    class: "matobserver.materials.mat024:Mat024Table"   # "모듈:클래스"
    version: "1.0.0"                # SemVer. 결과 traceability.plugins에 기록
    enabled: true
    aliases:                        # 선택
      - name: mat024
        when: {plasticity_mode: table}
    defaults:                       # 생성자 options 기본값(요청 options가 덮음)
      table_nodes: 8
      max_strain: 0.2
      node_spacing: geometric
```

로딩 규칙:

1. `class`를 import하고 해당 Protocol 필수 속성·메서드가 있는지 검사(`runtime_checkable` + 클래스 속성 `name`, `version`이 YAML과 일치). 불일치 시 기동 실패.
2. `enabled: false`는 로드하지만 요청에서 고르면 400 `*_UNKNOWN`.
3. 생성자 시그니처는 타입별로 고정: `Cls(options: Mapping[str, Any])`. 옵션 병합 = `defaults` ← 요청 `options`.
4. **등록 조건**: `tests/contract/`의 해당 타입 계약 테스트가 레지스트리의 `enabled: true` 항목 전부에 대해 매개변수화되어 돈다. CI(및 Verifier)에서 실패한 플러그인은 `enabled: true`로 병합할 수 없다. 대리모델 솔버 `surrogate_beam`이 SolverAdapter 계약 테스트의 기준 구현이다.

## 3. 재료 슬롯과 θ 분할 규칙

잡의 재료 = 슬롯 목록. 슬롯 = (이름, MaterialModel 인스턴스, `role` identify|fixed, 기준 카드, 파라미터 덮어쓰기). 요청 형식은 [api.md §4.3](api.md), 매니페스트 슬롯은 [recipe.md §4.4](recipe.md).

| 규칙 | 내용 |
| --- | --- |
| R1 전역 이름 | 재료 θ 키 = `"{slot}.{param}"`(슬롯 이름에 `.` 금지), 비재료 θ 키 = `"_test.{test_key}.{param}"`(R9) |
| R2 조립 | 엔진이 `identify` 슬롯마다 `model.param_space()`에 요청 `params` 덮어쓰기를 적용하고 `fixed_value`인 변수를 제거한 뒤 `qualify(slot)`해 슬롯 순서(요청 순)대로 이어 붙인다 |
| R3 단계 | 단계 `s`의 최적화 공간 = 조립 공간의 `subset(s)`. 다른 단계 변수는 그 단계의 확정값(앞 단계 최적값 또는 initial)으로 고정 |
| R4 분할 | 평가 시 θ를 접두사 `"{slot}."`로 나눠 각 슬롯 `to_neutral(θ_local)`에 넘긴다. 고정 변수는 엔진이 θ_local에 채워 넣는다(모델은 항상 자기 `param_space()` 전체 이름을 받는다) |
| R5 fixed 슬롯 | `role=fixed`면 `to_neutral`을 부르지 않고 `reference`를 `NeutralMaterial`로 그대로 쓴다. θ에 기여 0 |
| R6 결과 | 결과는 슬롯별 `card_blocks`([result.md §3](result.md)) |
| R7 제약 | 슬롯 내부 제약만 허용(슬롯 간 제약 없음, 1차) |
| R8 순서 | 2단계: `elastic` 단계(모든 identify 슬롯의 E) → `plastic` 단계(E 고정). plastic 변수가 없으면 plastic 단계 생략. (1.2) plastic 뒤 공동 재정밀화 `joint` 단계(E + 소성 변수, E 범위는 E₁ 중심 ±`e_bound_rel`, [testspec.md §8.2](testspec.md))가 기본으로 이어진다. **elastic 단계 해석은 탄성 전용 카드**: 엔진이 identify 슬롯 `to_neutral` 결과에서 `table`을 None으로 바꿔(MAT_001 등가) 솔버에 넘긴다(σy 초기값에 의한 E 편향 방지, [testspec.md §8](testspec.md)). (1.8) **direct 모드**(기본, [testspec.md §8.9](testspec.md)): `elastic` 단계 대신 FE 평가 없는 `elastic_direct` 상이 E의 단계 확정값 E_d를 정한다 — R3의 「앞 단계 최적값」 자리에 E_d가 들어가고 θ 조립(R2)·분할(R4)은 같다. joint는 testspec.md §8.9.11. `femu` 모드·모드 B는 이 행의 1.7 규칙 그대로 |
| R9 비재료 파라미터 | θ에는 재료 외 공급자의 변수도 들어간다. 공급자 = 시험별 `TestSpec.param_space(test_input, manifest)`(레시피 매니페스트 파라미터 중 식별 대상 포함). 이름 공간 `"_test.{test_key}.{param}"`(예: `_test.t1.mu`, `_test.t1.time_shift`). 슬롯 이름은 `^[a-z]`로 시작하므로 `_` 접두사와 충돌하지 않는다. R2 조립 시 슬롯 공간 뒤에 시험 순서대로 붙이고, 단계 태그(`friction`, `alignment` 등 Stage 확장값)를 따른다. 평가 시 엔진이 `"_test.{test_key}."` 접두사로 잘라 `TestSpec.param_targets()`가 가리키는 대상(레시피 파라미터 덮어쓰기 `recipe:fric`, 정렬 보조 변수 `alignment:time_shift`)에 넣는다. **1차 bending은 빈 공간**이지만 이 경로는 계약·엔진에 존재해야 한다. 결과는 `metadata.tests[].identified_params`([result.md §4.1](result.md)). (1.4) 2차 `compression`이 첫 사용처: `mu`(Stage `plastic`, → `recipe:fric`, [testspec.md §13.5](testspec.md)), 옵션 `compliance`(Stage `elastic`, → `sim:compliance`, [testspec.md §13.5.1](testspec.md)) |
| R10 (1.4) 비재료 변수 공유 | 요청 `friction.share_with`(api.md §4.6)로 시험 t가 시험 s의 μ를 쓰면 t의 `param_space()`는 비고, 엔진이 평가 시 t의 `param_targets` 대상(`recipe:fric`)에 θ[`_test.{s}.mu`]를 넣는다. 공유 변수는 θ에 한 번만 나온다(이름은 리더 s의 이름 공간). 결과 `metadata.tests[t].friction.share_with = s` |
| R11 (1.4) 모드 B 탄소성 | plastic 변수를 가진 identify 슬롯을 여러 개 허용(상한 `material.mode_b.max_plastic_slots`). R2–R4 조립·분할 규칙은 그대로이고, 사전 점검은 [testspec.md §8.6·§9.2](testspec.md) |
| R12 (1.4) 마찰 민감도 체크 | `elastic`과 `plastic` 사이에 엔진 phase `friction_check`([testspec.md §8.4](testspec.md)). 최적화 단계가 아니라 고정 2점 평가이며 최적화기 인스턴스를 만들지 않는다. 판정이 「고정」이면 그 μ 변수를 이후 단계 공간에서 빼고 `fixed_value`처럼 θ_local에 채운다 |
| R13 (1.8) 모듈러스 종류별 E | direct 모드([testspec.md §8.9](testspec.md))에서 탄성계수는 시험의 **모듈러스 종류** k(TestSpec `modulus_kind`, §4.5.1 — 굽힘 `flexural`, 압축 `compressive`)마다 따로 정한다(사용자 결정 2026-12-02 F1). 엔진은 평가마다 각 시험 케이스에 넘기는 identify 슬롯 `NeutralMaterial`의 `elastic.youngs_modulus`를 그 시험 종류의 E로 바꾼다(`to_neutral`은 슬롯 하나에 한 번 — MaterialModel은 종류를 모른다). 소성 변수·비재료 변수는 모든 시험이 공유. 잡에 종류가 둘 이상이고 joint가 어떤 종류 E를 식별하면 θ에 `"{slot}.E.{k}"`(R1의 세 부분 이름 — 슬롯·변수 이름에 `.`이 없으므로 모호하지 않다)를 두고 R4 분할 때 그 종류 시험의 지역 `E`로 넣는다. 종류가 하나면 1.7 이름 `"{slot}.E"`. 결과 카드는 종류별(result.md §2 `cards[]`). `femu`·모드 B는 1.7(E 하나 공유) |

## 4. 인터페이스

### 4.1 Optimizer

plan: `ask() → θ 목록`, `tell(θ, J)`, `state()/restore()`.

```python
@dataclass(frozen=True)
class EvalOutcome:
    J: float                       # 페널티 포함 최종 값(유한)
    penalized: bool                # 해석 실패·시간 초과·범위 부족 페널티 여부
    components: Mapping[str, float] = field(default_factory=dict)
    # 1.1 정식화: 잔차 벡터는 키 "residual:{i:07d}"(i=0부터, 7자리 0채움)로 싣는다. 키 사전순 = 벡터 순서.
    # 그 밖의 키는 J 구성요소 등 자유. 잔차를 쓰지 않는 최적화기는 무시한다.

@dataclass(frozen=True)
class StopSignal:
    stop: bool
    reason: Literal["converged", "exhausted", "none"]
    detail: str = ""               # (1.7) 최적화기가 정하는 세부 사유(확장 가능 문자열). 엔진은 해석하지 않고 결과에 기록만 한다

@runtime_checkable
class Optimizer(Protocol):
    name: ClassVar[str]
    version: ClassVar[str]
    max_batch: ClassVar[int]         # 한 번 ask로 낼 수 있는 최대 점 수(1차 실행은 항상 1을 요청)

    def __init__(self, options: Mapping[str, Any]) -> None: ...
    def setup(self, space: ParamSpace, seed: int, initial_points: Sequence[Theta]) -> None: ...
    def ask(self, n: int = 1) -> list[Theta]: ...
    def tell(self, thetas: Sequence[Theta], outcomes: Sequence[EvalOutcome]) -> None: ...
    def suggest_stop(self) -> StopSignal: ...
    def best(self) -> tuple[Theta, float] | None: ...
    def state(self) -> dict[str, Any]: ...           # JSON 직렬화 가능
    def restore(self, state: Mapping[str, Any]) -> None: ...
    # (1.7, 선택) def diagnostics(self) -> Mapping[str, Any]: ...   # JSON 직렬화 가능한 단계 통계. 없으면 엔진은 {}로 본다
```

- `space`의 이름은 전역(`slot.param`), 값은 SI 물리량. 정규화(log 포함)는 최적화기 내부 책임.
- `ask` 결과는 경계 안, 제약 만족. `initial_points`(TestSpec 해석식 초기값)는 첫 `ask`들에서 그대로 먼저 나와야 한다.
- 종료 판정의 주체는 엔진: 예산(`budget.max_evaluations`), 정체, 시간, 취소. 최적화기는 `suggest_stop`으로 수렴만 알린다.
- (1.1) 정체 판정: 단계 최적 J의 상대 개선이 최근 **k·(d+1) 평가**(k = `engine.stagnation.k`, d = 단계 변수 수) 동안 `engine.stagnation.rel_tol` 미만이면 종료. 차분 기반 최적화기의 한 반복이 d+1 평가이므로 「연속 k회」를 반복 단위로 본다.
- (1.1) 단계별 예산: plastic 단계가 있으면 elastic 단계 평가 상한 = max(1, ceil(0.3·N)) (N = `budget.max_evaluations`), 남은 평가는 plastic 단계. 진단·왕복·explicit 검사는 예산 밖. (1.8) direct 모드에는 elastic 단계가 없어 이 상한을 쓰지 않는다 — plastic 상한 = N − friction_check 사용 수 − joint 예약([testspec.md §8.9.2·§8.9.11](testspec.md)). (K1) 다른 종류 시험과 결합된 μ 식별 압축의 plastic 2회차(testspec.md §8.9.9 순위 2)는 같은 최적화기 설정의 새 인스턴스로 1회차와 같은 초기점에서 시작하고, 상한 = 남은 평가 − joint 예약(예약 없음, 남은 평가 < 1회차 사용 수면 생략). 탄성 전용 잡의 기록 평가 1회는 예산 밖.
- (1.4) `friction_check`(R12)는 예산에 포함: 잡 시작 시 2·(체크 대상 시험 수)를 joint 예약과 함께 예약하고, plastic 상한 = N − elastic 사용 수 − friction_check 사용 수 − joint 예약(체크는 plastic 직전에 돌고 끝나면 예약이 사용 수로 바뀐다, [testspec.md §8.2·§8.4](testspec.md)).
- (1.2) joint 단계가 켜져 있으면 예산에 포함: joint 상한 = `engine.stages.joint.max_evaluations`(null → ceil(0.2·N); (1.7) null → max(ceil(0.2·N), n_it·(d_j + 1))·plastic 시작 시 클램프, 명시값은 그대로 — [testspec.md §8.2](testspec.md)), 잡 시작 시 예약하고 plastic 상한 = N − elastic 사용 수 − joint 예약. 최적화기 인스턴스는 단계마다 새로 만든다(`engine.stages.joint.optimizer`=lsq).
- (1.2) 정칙화: plastic·joint 단계에서 `EvalOutcome.J` = J(데이터) + J_reg, 잔차 벡터 뒤에 정칙화 잔차를 같은 `residual:` 키 체계로 이어 붙인다([testspec.md §8.3](testspec.md)). `components["J_data"]`, `components["J_reg"]`에 각각 기록.
- (1.1) 잔차 전달 규약: 엔진은 `tell`의 `EvalOutcome.components`에 잔차 벡터 r을 `"residual:{i:07d}"` 키로 싣는다. r = [testspec.md §9.3](testspec.md)의 √(scale·w_k)·(F_sim − F_exp)/‖F_exp‖_{Ω_k}을 시험·run·응답·구간 순으로 연결한 것(scale = 그 run·응답의 결합 가중, 해석 범위 밖 격자점은 F_sim = 0, w_k = 0 구간은 제외해 단계 안에서 길이 고정). `lsq`는 이 벡터가 있으면 Gauss–Newton/LM, 없으면 J 스칼라 모드. 접두사는 옵션 `residual_prefix`(기본 `"residual:"`)로만 바꿀 수 있다.
- (1.1) 단계별 기본 최적화기: `engine.stages.elastic.optimizer`(=`lsq`), `engine.stages.plastic.optimizer`(=`lsq`). BO는 옵션(요청 `optimizer: "bo"`). 근거: G2에서 Swift 계수 강상관으로 BO 테이블 오차 3–11%, lsq 1% 이내. 1.0 키 `engine.elastic_stage.optimizer`·`engine.plastic_stage.optimizer`는 호환 별칭으로 읽되 새 키가 우선.
- (1.7) **explicit 폴백 평가**: implicit 실패 뒤 explicit 폴백으로 얻은 평가는 1.6과 같이 다른 평가와 구별 없이 최적화기에 전달한다(`EvalOutcome`에 폴백 표시 없음 — 1.7 초안의 `components["fallback_used"]`·`core.types.FALLBACK_COMPONENT_KEY`·`lsq` 옵션 `fallback_key`는 사용자 결정 2026-12-02: 폴백 격리는 시간 변동·간헐 폴백에서 1.0.0 대비 수렴 회귀를 반복해 제거(통합 Verifier 3차)). 폴백 사실은 최적화기와 무관한 기록 필드(history `mode_used`·`run_detail.fallback_used`, 결과 `per_stage.*.evaluations_fallback`, 경고 `FALLBACK_EXPLICIT_USED`)와 엔진 로그에만 남는다.
- (1.7) **선택 목적**: 엔진의 단계 최적 선택·정체 판정·joint 채택은 Φ = ‖r‖²(넘긴 잔차 벡터의 제곱합)로 한다([testspec.md §8](testspec.md) 표, `engine.selection_objective`). `EvalOutcome.J`의 뜻(J + J_reg)과 `best()` 계약은 바뀌지 않는다.
- (1.7) **`StopSignal.detail`·`diagnostics()`**: 엔진은 단계 종료 시 `suggest_stop().detail`과 `diagnostics()`(메서드가 있으면)를 결과 `termination.per_stage.<stage>.reason_detail`·`optimizer_stats`에 그대로 기록한다([testspec.md §8.8](testspec.md), result.md §4.8). 최적화기 정지로 단계가 끝났고(`per_stage.reason = converged`, 또는 예산 소진과 같은 평가에서 겹친 최적화기 정지 — 아래 「겹침」) `diagnostics()`에 `degraded: true`가 있으면 경고 `OPTIMIZER_STOP_DEGRADED`(testspec.md §8.8, result.md §4.10). 메서드가 없는 1.6 플러그인은 그대로 동작한다(`getattr`로 확인).
- (1.7) **`lsq` 1.1.0 — 실제 솔버 응답 대비 강건화**(설계 검토 H4, 레지스트리 `version: "1.1.0"`). 매끄러운 대리모델에서는 1.0.0과 같은 경로이되 차분 간격 하한 때문에 수치는 달라진다(G2 재판정, module-boundaries.md O-47·O-48).

| 항목 | 규칙 | 옵션(기본) |
| --- | --- | --- |
| 차분 간격 물리 하한 | 변수별 단위 좌표 간격 = max(`fd_step_rel`, 물리 상대 간격 `fd_step_min_phys_rel`에 해당하는 단위 간격), 상한 `fd_step_max_unit`. log 변수는 ln 스텝 = ln(1 + 하한), 선형 변수는 하한·\|값\|(값이 0이면 하한 없음 → `fd_step_rel`). 범위가 좁은 변수(joint 단계 E ±5% → `fd_step_rel` 1%만으로는 물리 0.1%)의 차분이 솔버 잡음에 묻히지 않게 한다. 0이면 하한 없음(1.0.0 동작) | `fd_step_min_phys_rel`(0.01), `fd_step_max_unit`(0.25) |
| 오염 평가 | **`penalized = True`인 평가만**(해석 실패·시간 초과·범위 부족). 중심점도 벌점이면 오염이다. explicit 폴백 평가는 1.0.0과 같이 다른 평가와 똑같이 쓴다(사용자 결정 2026-12-02: 폴백 격리는 시간 변동·간헐 폴백에서 1.0.0 대비 수렴 회귀를 반복해 제거(통합 Verifier 3차) — 1.7 초안의 「폴백 여부가 중심점과 다른 평가」 판정·중심 방식 추적·전환 시 전체 재측정은 없다) | — |
| 스텐실 격리(잔차 모드) | 벌점 스텐실 점은 야코비안 열에 쓰지 않는다. 그 변수는 반대 방향으로 1회 재평가하고(반대쪽이 범위 밖이거나 제약 보정으로 중심에 붙으면 생략), 그래도 벌점이면 그 반복에서 **고정**(열 0 → 단계 성분 0). 쓸 수 있는 열이 하나도 없거나 중심점이 벌점이면 그 반복만 스칼라 모드(벌점 포함 J)로 전환 | — |
| 시험점 | 목적값(잔차 모드 ‖r‖², 스칼라 모드 J) 비교로 채택한다(1.0.0과 같음). 벌점 시험점은 **중심이 벌점이 아닐 때만** 거절한다 — 중심이 벌점이면(그 반복은 스칼라 모드) 벌점 시험점도 벌점 포함 J 비교로 채택할 수 있다(벌점 영역 탈출). 중심이 벌점이 아닌데 한 번에 낸 시험점 묶음(1–2점)이 모두 벌점이면 그 묶음마다 `rejected_trials` + 1 | — |
| 고정 열이 있는 반복 | 잔차 모드에서 야코비안에 고정 열이 하나라도 있는 반복은 **수렴(`converged`)을 선언하지 않고 작은 단계(`small_steps`)도 세지 않는다**(고정 변수는 움직여 보지 못했으므로). 그 반복이 수렴으로 끝날 상황(단계 < `xtol`, 기울기 0, 모든 변수가 경계에서 막힘, 시험점 없음, 신뢰 반경 붕괴, 채택했지만 상대 개선 < `ftol`·단계 < `xtol`)이면 **정체** 1회로 센다. 고정된 변수의 차분 간격 배율은 고정될 때마다 반으로 준다(하한 1/16). 시험점을 채택하지 못한 정체(기울기 0·경계·시험점 없음·반경 붕괴)는 같은 중심에서 고정 변수만 줄어든 간격으로 다시 재고 나머지 열은 직전 야코비안을 재사용한다. 채택했지만 작은 단계인 정체는 새 중심에서 전체 스텐실로 간다. 재측정에서 고정이 풀리면 신뢰 반경·감쇠를 초기 수준(`initial_radius`, 감쇠 1e-3)으로 되돌린다. 고정이 풀린 변수의 간격 배율은 반복마다 2배씩 1로 돌아간다. 고정 열 없이 만든 야코비안이 한 번 끼면 연속 정체 수가 0으로 돌아간다. 연속 정체가 `frozen_max_stalls`를 넘으면(기본 8 → 9번째 정체) 단계를 끝낸다: `StopSignal(stop=True, reason="exhausted", detail="frozen")`. 예외: 목적이 0(≤ 1e-28)이 된 시험점은 고정 여부와 무관하게 `converged`(`zero_objective`). 벌점이 없는 응답에서는 고정 열이 생기지 않아 이 규칙이 발동하지 않는다 | `frozen_max_stalls`(8, 0이면 첫 정체에서 종료) |
| `StopSignal.detail` | reason `converged`: `small_steps`(고정 열 없는 반복에서 상대 개선 < `ftol` 또는 단계 < `xtol`이 2회 연속) \| `radius_collapsed`(시험점 거절 뒤 신뢰 반경 < `xtol` 또는 감쇠 > 1e10) \| `zero_gradient` \| `all_at_bounds` \| `no_trial_point`(후보가 모두 중심에서 `xtol` 이내) \| `zero_objective` \| `no_variables`(d = 0). reason `exhausted`: `max_iter`(채택 단계 수 = `max_iter`) \| `frozen`(위 행). `zero_objective` 밖의 `converged` 사유는 고정 열이 없는 반복에서만 나온다. 엔진은 reason과 무관하게 `stop = True`이면 단계를 끝내고 `per_stage.<stage>.reason = converged`로 기록한다(1.6 그대로, testspec.md §8.8) — 구분은 `reason_detail`. 엔진 로그 `stage … end` 줄의 키 `opt_stop`(최적화기 내부 종료 사유 — lsq는 `stop_detail()`, 없는 최적화기는 `suggest_stop().reason`; 통합 브랜치 구현)과 대응: `opt_stop=converged` ↔ 위 reason `converged`의 7개 detail, `max_iter` ↔ `max_iter`, `frozen` ↔ `frozen`, `none`(엔진이 예산·정체·시간으로 단계를 끝냈고 그때 최적화기는 정지 신호를 내지 않음) ↔ `reason_detail` = 그 엔진 `reason`(`budget`·`stagnation`·`wall_time`). **겹침**: 엔진이 예산 소진·정체·시간 초과로 단계를 끝낸 시점에 최적화기도 정지 신호를 내고 있으면(단계 종료 직후 `suggest_stop().stop`이 참 — 예산·시간은 다음 `ask` 전 검사, 정체는 마지막 `tell` 뒤 검사라 그 `tell`로 최적화기가 멈춘 경우 포함) 최적화기 정지가 우선한다 — `opt_stop`·`reason_detail`은 최적화기의 값이고 그 단계는 「최적화기 정지로 끝난 단계」로서 `OPTIMIZER_STOP_DEGRADED` 판정 대상이다(`per_stage.reason`은 1.6 구현대로 엔진 사유 `budget`·`stagnation`·`wall_time`). (1.8 문구 정리 — 1.7 독립 Verifier 비차단 권고: 1.7 구현 `engine/run.py` 단계 종료 판정이 예산뿐 아니라 정체·시간 종료와의 겹침에도 같은 규칙을 쓴다. 규칙·수치 불변) 1.7 구현은 `opt_stop`과 같은 판정에서 `detail`을 정한다(로그는 묶음 값, `detail`은 세부 값) | — |
| `diagnostics()` | `{iterations, retries, frozen_columns, frozen_stalls, scalar_fallbacks, rejected_trials, final_radius, degraded}`. 이름 대응: `iterations` = 채택한 단계 수(`state()["impl"]["iter"]`, `max_iter` 비교 대상), `final_radius` = `state()["impl"]["radius"]`, 나머지 다섯 개 = `state()["impl"]["robust"]`의 같은 이름 카운터 — `retries`(반대 방향 재평가 점 수), `frozen_columns`(반복마다 고정한 변수 수의 합), `frozen_stalls`(정체 횟수 합 — 연속 수가 아님), `scalar_fallbacks`(스칼라 모드로 전환한 반복 수), `rejected_trials`(중심이 벌점이 아닐 때 시험점 묶음이 모두 벌점이라 거절된 횟수, 묶음마다). **`degraded`는 종료 시점 상태로 판정한다**(메인 결정 2026-12-03). **`degraded = true`** 조건(하나라도): (i) `detail = frozen`, (ii) 단계가 끝날 때(최적화기 정지·엔진 예산·정체·시간) 마지막 반복이 스칼라 전환(중심점 벌점 또는 쓸 수 있는 열 없음 — 잔차가 없어 처음부터 스칼라 모드인 것은 전환이 아니다)이었거나 마지막 야코비안에 고정 열이 있었음. 단 `detail = zero_objective`면 `degraded = false`. 누적 카운터(`frozen_columns`·`scalar_fallbacks`·`rejected_trials`)는 그대로 기록하되 판정에 쓰지 않는다 — 벌점 평가가 중간에 있었더라도 완전히 회복해 수렴하면 `false` | — |
| 재현성 | 재평가·전환·고정 재측정은 평가 결과에만 의존하므로 같은 seed·같은 응답이면 같은 ask 수열(O4·O5 유지). 재평가·재측정도 예산 1회씩. `StopSignal.detail`·`diagnostics()`는 기록용이며 ask 수열을 바꾸지 않는다 | — |

- `bo` 기본 옵션 키: `n_initial`(기본 `max(4, 2·d)`), `acquisition`(`ei`), `kernel`(`matern52`), `xi`(0.01). `lsq` 옵션(코드 기본값): `fd_step_rel`(0.01), `max_iter`(50), `ftol`(1e-6), `xtol`(1e-7), `initial_radius`(0.25), `full_quadratic_max_d`(3), `residual_prefix`(`"residual:"`), `damping_floor`(1e-4), (1.1.0) `fd_step_min_phys_rel`(0.01), `fd_step_max_unit`(0.25), `frozen_max_stalls`(8). 레지스트리 `config/plugins.d/optim.yaml`의 `lsq` `defaults`는 코드 기본값과 같은 값만 적는다: 1.1.0 = `fd_step_rel`·`max_iter`·`ftol`·`fd_step_min_phys_rel`·`fd_step_max_unit`·`frozen_max_stalls`(8).

### 4.2 SolverAdapter

plan: `prepare(model, card, workdir)`, `run(ncpu, timeout) → 상태`, `extract() → F-δ`. 상태를 객체에 숨기지 않도록 `PreparedRun` 핸들을 주고받는다.

```python
class RunState(str, Enum):
    NORMAL = "normal"; ERROR = "error"; TIMEOUT = "timeout"
    DIVERGED = "diverged"; LICENSE_TIMEOUT = "license_timeout"; CANCELLED = "cancelled"

@dataclass(frozen=True)
class SlotBinding:                 # recipe.md §4.4 매니페스트 값
    slot: str
    part_ids: tuple[int, ...]
    mid: int
    secid: int
    section: Mapping[str, Any]     # {keyword: "SECTION_SOLID", elform: -2, ...}
    lcid: int | None               # MAT_024 LCSS 곡선 ID

@dataclass(frozen=True)
class OutputRequest:               # 엔진이 정렬 7단계로 계산(TestSpec 소관 아님)
    dt_out_s: float                # binout(RCFORC/NODOUT/GLSTAT) 간격 → mo_dtout
    dt_plot_s: float               # d3plot 간격 → mo_dtplt
    dt_max_s: float                # implicit 최대 시간 증분 ≤ dt_out_s → mo_dtmax
    history_nodes: tuple[int, ...]
    field_percentile: float | None = None   # (1.4) 추출기 field_percentile의 p. 엔진이 압축 시험 케이스에 testspec.compression.valid_range_volume_percentile(90)을 넣고, 그 밖은 None(추출 안 함)

@dataclass(frozen=True)
class SimulationCase:              # 엔진 → 솔버 경계 데이터 (module-boundaries.md §4)
    case_id: str                   # "{test_key}-c{n}"
    test_key: str
    recipe_ref: str                # "recipe_id@version"
    recipe_dir: Path               # 등록 레시피 저장소(읽기 전용)
    manifest: Mapping[str, Any]    # 파싱된 매니페스트
    params_si: Mapping[str, float]                 # 노출 파라미터(이름 → SI)
    engine_params_si: Mapping[str, Mapping[str, float]]  # 모드("implicit"/"explicit") → mo_* 예약 파라미터(SI)
    specimen_mesh: MeshResult
    jig_mesh: JigResult | None     # 파라메트릭 레시피만
    slots: tuple[SlotBinding, ...]
    responses: tuple[ResponseDef, ...]   # testspec.md §3
    analysis_primary: Literal["implicit", "explicit"]
    analysis_fallback: Literal["explicit", "none"]
    output: OutputRequest

@dataclass(frozen=True)
class PreparedRun:
    workdir: Path
    case: SimulationCase
    main_file: Path
    mode: Literal["implicit", "explicit"]

@dataclass(frozen=True)
class RunStatus:
    state: RunState
    mode_used: Literal["implicit", "explicit"]
    fallback_used: bool
    elapsed_s: float
    termination_message: str       # d3hsp/messag에서 읽은 종료 문구
    solver_version: str | None     # 예 "R13.1.1 SMP d"
    license_waits: int
    warnings: tuple[Issue, ...]

@dataclass(frozen=True)
class CurveData:
    x: np.ndarray                  # SI(m 또는 s), 부호·대칭 배율 적용 완료
    y: np.ndarray                  # SI(N 등)
    x_quantity: str                # "displacement" | "deflection" | "time"
    y_quantity: str                # "force"

@dataclass(frozen=True)
class Extracted:
    curves: Mapping[str, CurveData]      # response_key → 곡선
    scalars: Mapping[str, float]         # response_key → 스칼라(SI)
    field_max: Mapping[str, Mapping[str, float]]  # slot → {"eff_plastic_strain": 최대값}
    energy: Mapping[str, float]          # {"ke_ie_ratio_max": ...} (explicit일 때)
    field_percentile: Mapping[str, Mapping[str, float]] = field(default_factory=dict)
    # (1.4) slot → {"p": 백분위(0–100), "value": 체적 가중 p-백분위 유효소성변형률}. OutputRequest.field_percentile가 None이면 빈 매핑

@dataclass(frozen=True)
class ElasticKinematics:                 # (1.8) 순방향 모델의 탄성 구간 운동학 — 직접 산정 보정을 켤지 정한다(testspec.md §8.9.7)
    lateral: Literal["poisson", "incompressible"]   # 탄성 구간 횡변형: 카드 ν 그대로("poisson") / 체적 보존 ν_eff = 0.5("incompressible")
    end_friction: bool                   # 압판(지그) 마찰이 탄성 구간 강성에 들어가는가 → 압축 K_fric
    beam_shear: bool                     # 보 전단 변형·지지 압입이 처짐에 들어가는가 → 굽힘 K_shear

@dataclass(frozen=True)
class SolverCapabilities:
    analysis_modes: frozenset[str]       # {"implicit", "explicit"}
    extractors: frozenset[str]           # testspec.md §4 카탈로그 중 지원 이름
    material_keywords: frozenset[str]    # {"MAT_001", "MAT_024"} — NeutralMaterial을 쓸 수 있는 키워드
    extension_keys: frozenset[str]       # 해석 가능한 NeutralMaterial.extensions 키
    unit_system: str                     # 파일 단위계 "mm-N-s-tonne"
    supports_overrides: bool             # RunOverrides(요소 정식화·hourglass·질량 스케일링 금지) 지원 — explicit 재현 검사 필요조건
    card_format: str | None = None       # (1.1) render_card 출력 형식. lsdyna: "lsdyna_k", surrogate_beam: None(카드 산출물 없음)
    model_dimensions: frozenset[str] = frozenset({"3d"})            # (1.4) "3d" | "axisym". lsdyna·surrogate_compression: {"3d","axisym"}
    material_families: frozenset[str] = frozenset({"j2_plasticity"})  # (1.4) 해석 가능한 NeutralMaterial.family
    elastic_kinematics: ElasticKinematics | None = None   # (1.8) None = 미선언 → 그 솔버의 잡은 direct 불가(femu + 경고, testspec.md §8.9.1).
                                         #       lsdyna: ("poisson", True, True), surrogate_beam·surrogate_compression: ("incompressible", False, False)

@dataclass(frozen=True)
class RunOverrides:                      # explicit 재현 검사용 실행 덮어쓰기 (testspec.md §8.1)
    section_by_slot: Mapping[str, Mapping[str, Any]]   # slot → {elform, hourglass: {ihq, qm}}; mo_mat_<slot>.k의 *SECTION·*HOURGLASS·PART HGID로 씀
    forbid_mass_scaling: bool            # True면 제어 파일에 DT2MS≠0이 있을 때 prepare가 IncompatibleOverride 예외(덱 수정 안 함)
    engine_params_si: Mapping[str, float] | None = None # 덮어쓸 mo_* (예: 검사 속도로 다시 계산한 mo_tend, mo_dtout)

@runtime_checkable
class SolverAdapter(Protocol):
    name: ClassVar[str]
    version: ClassVar[str]
    def __init__(self, options: Mapping[str, Any]) -> None: ...
    def capabilities(self) -> SolverCapabilities: ...
    def prepare(self, case: SimulationCase, materials: Mapping[str, NeutralMaterial],
                workdir: Path, mode: Literal["implicit", "explicit"] | None = None,
                overrides: RunOverrides | None = None) -> PreparedRun: ...
        # overrides가 있으면 mode="explicit" 고정, implicit→explicit fallback 없음
    def run(self, prepared: PreparedRun, ncpu: int, timeout_s: float,
            cancel: CancelToken) -> RunStatus: ...
    def extract(self, prepared: PreparedRun, status: RunStatus) -> Extracted: ...
    def solver_version(self) -> str | None: ...
    def cleanup(self, prepared: PreparedRun, keep: Literal["all", "results", "minimal"]) -> None: ...
    def single_element_uniaxial(self, material: NeutralMaterial, strain_max: float,
                                workdir: Path, timeout_s: float) -> CurveData: ...
        # 1요소 단축 덱 실행 → x=유효소성변형률[1], y=진응력[Pa] (왕복 검사용, module-boundaries.md §4.6)
    def render_card(self, neutral: NeutralMaterial, slot: SlotBinding,
                    options: Mapping[str, Any]) -> str: ...
        # (1.1) 결과 카드 렌더링. 입력은 결과 NeutralMaterial(유효 범위 절단·외삽 행 반영 후, result.md §3.2).
        # 덱 조립과 같은 재료 writer(deck/materials) 재사용. mm·N·s·tonne, 머리 주석에 단위·슬롯·출처.
        # options: {"title": str, "header_comments": list[str]}. card_format=None이면 NotImplementedError.
```

`cleanup` keep 단계와 설정 `solver.keep_d3plot` 매핑:

| keep | 남기는 것 | 지우는 것 |
| --- | --- | --- |
| `all` | 전부 | 없음 |
| `results` | 덱·mo_*.k·binout·d3hsp·messag·d3plot | d3dump·runrsf·재시작·임시 파일 |
| `minimal` | 덱·mo_*.k·binout·d3hsp·messag | `results`에서 지우는 것 + d3plot |

| `solver.keep_d3plot` | 최적점 평가 | 그 외 평가 |
| --- | --- | --- |
| `best` (기본) | `results` | `minimal` |
| `all` | `results` | `results` |
| `none` | `minimal` | `minimal` |

`solver.keep_all_files: true`(기본 false, 디버그용)이면 위 표와 무관하게 모두 `all`.

- `materials`는 슬롯 이름 → `NeutralMaterial`. 키워드 작성(*PART, *SECTION, *MAT, *DEFINE_CURVE)은 어댑터 책임. `NeutralMaterial.extensions`에 지원하지 않는 키가 있으면 `IncompatibleMaterial` 예외.
- `run`: 사내 배치 실행을 `solver.lsdyna.batch_command`(설정, 인자 템플릿 리스트)로 감싸 호출. (1.4) `solver.lsdyna.batch_env`(맵, 기본 `{"MO_NCPU": "{ncpu}"}`): 배치 스크립트 자식 프로세스 환경변수에 더한다(부모 환경 상속 + 덮어쓰기). 값의 `{ncpu}`·`{main}`·`{script}`·`{workdir}`는 `batch_command`와 같은 규칙으로 치환 — 사내 MPP 배치가 코어 수 등을 환경변수로 받는 경우. Windows .bat 예: `batch_command: ["cmd", "/c", "{script}", "i={main}"]`(LS-DYNA 인자 문법 `i=`). 라이선스 오류는 `solver.license_retry.interval_s` 간격으로 `max_wait_s`까지 재시도. 시간 초과는 강제 종료 후 `TIMEOUT`. implicit 비정상 종료이고 `case.analysis_fallback == "explicit"`이면 같은 작업 폴더 하위 `explicit/`에서 자동 재실행하고 `fallback_used=True`.
- (1.7) **라이선스 대기 분류**([testspec.md §8.8](testspec.md)): 실행 시간 초과로 강제 종료한 시도에서 (a) 로그(messag·d3hsp·표준 출력)에 `solver.lsdyna.license_wait_patterns`(정규식 목록) 중 하나가 있고 (b) 결과 출력(binout 시간 단계)이 한 건도 없고 (c) 로그에 `solver.lsdyna.license_acquired_patterns`(라이선스 획득 문구, 정규식 목록) 중 어느 것도 없으면 `TIMEOUT`으로 돌려주지 않는다((c): 대기 문구 뒤에 라이선스를 받고 첫 출력 전에 멈춘 계산을 대기로 오분류하지 않기 위함). 그 시도의 경과 시간을 라이선스 대기 누적에 더하고 `license_waits`를 1 올린 뒤 `solver.license_retry` 규칙으로 재시도하며, 누적이 `max_wait_s`를 넘으면 `LICENSE_TIMEOUT`. 패턴 목록이 비면(기본) 분류하지 않는다(1.6 동작). LS-DYNA가 라이선스를 오류 없이 대기열에서 기다리는 설정인지와 그때의 문구는 G3-16에서 확인한다. `RunStatus.termination_message`에는 분류 근거 문구를 남긴다. 대리모델 솔버는 해당 없음.
- (1.8) **탄성 운동학 선언** `capabilities().elastic_kinematics`([testspec.md §8.9.7](testspec.md)): 직접 산정 E는 「그 솔버의 순방향 모델로 시험 곡선의 탄성 기울기를 재현하는 E」로 정의되므로, 어댑터가 자기 모델이 탄성 구간에서 포아송 횡변형·지그 마찰·보 전단을 담는지 선언한다. 엔진은 선언대로 보정을 켜고 끈다(보정 식은 TestSpec). 연속체 FE(`lsdyna`)는 셋 다 담는다(`poisson`, true, true). 대리모델은 해석식에 맞춰 (`incompressible`, false, false) — 압축 대리모델은 탄성에서도 체적 보존·마찰 항 φ = 0(§4.2.1), 굽힘 대리모델은 Euler 보. 그래서 대리모델 G2는 설정 변경 없이 무보정 해석식 E로 판정되고, LS-DYNA 잡은 보정된 E를 쓴다. 기본값 None(필드를 모르는 1.7 플러그인): 직접 산정을 하지 않는다 — 기본 설정(`direct`) 잡은 1.7 단계로 돌고 경고 `ELASTIC_DIRECT_FALLBACK`(`kinematics_undeclared`), 요청이 `direct`를 명시하면 400 `ELASTIC_METHOD_UNSUPPORTED`. 선언은 버전 MINOR 증가로 표시한다(`lsdyna` 1.x.0 → 다음 MINOR).
- `extract`는 `NORMAL`이 아니어도 부분 곡선을 돌려줄 수 있다(범위 부족 페널티 계산용). 곡선이 없으면 빈 배열.
- `cleanup`: 작업 폴더 **내부에서만** 삭제. 엔진이 위 매핑표대로 keep을 고른다.
- `CancelToken`: `is_set() -> bool` 하나. 어댑터는 `solver.poll_interval_s` 간격으로 확인해 프로세스를 종료하고 `CANCELLED`.
- (1.4) 축대칭 케이스(`case.specimen_mesh.model_dimension == "axisym"`): 슬롯 파일 `mo_mat_<slot>.k`에 `*SECTION_SHELL`(SECID = 매니페스트 `secid`, ELFORM = 매니페스트 `section.elform` ∈ {14, 15}, 두께 칸 T1–T4 = 1.0 mm(축대칭 정식화에서 쓰이지 않는 값 — **G3-5**))과, 매니페스트 `section.hourglass`가 있으면 `*HOURGLASS`·PART HGID를 쓴다(**G3-4**). `capabilities().model_dimensions`에 없는 차원의 케이스는 잡 생성 시 400 `SOLVER_MODEL_UNSUPPORTED`. 그래도 `prepare`에 들어오면(또는 대리모델이 형상을 처리하지 못하면) 새 예외 `IncompatibleCase`(`core.errors`, `IncompatibleMaterial`과 같은 계층)를 던지고, 엔진은 그 평가를 실패 페널티(`objective.failed_run_J`)로 처리한다.
- (1.4) **대칭 배율의 출처는 메시다**: 어댑터는 `case.specimen_mesh.symmetry`가 `none`이면 매니페스트 `symmetry`와 무관하게 force_scale = disp_scale = 1을 쓴다(STP는 대칭 미적용으로 메시되므로 1.3 굽힘 quarter 레시피 + stp 조합의 배율 오적용을 막는다 — 1.3 동작 수정, 레시피 정적 검사 `RECIPE_STP_SYMMETRY_INVALID`와 함께). 그 밖에는 아래 규칙.
- (1.4) 추출기 배율: `rcforc_resultant`의 `scale: symmetry` → `symmetry.force_scale`(축대칭은 매니페스트 값, LS-DYNA 2D 축대칭 반력이 라디안당 값이면 2π — **G3-2**), `nodout_disp`·`nodout_rel_disp`의 `scale: symmetry` → `symmetry.disp_scale`(기본 1). `nodout_radial_max`는 응답 `evaluate_at = final_x`이면 `Extracted.curves[response_key]`(x = 같은 응답 `extractor.x`의 이력, y = 직경, `y_quantity = "diameter"`)로, 아니면 `Extracted.scalars[response_key]`(마지막 시점 값)로 돌려준다. 필요한 노드 세트는 엔진이 `OutputRequest.history_nodes`에 넣는다([testspec.md §4](testspec.md)).
- (1.4) 2D 접촉 반력: 축대칭 레시피의 압판–시편 접촉은 `*CONTACT_2D_AUTOMATIC_SURFACE_TO_SURFACE`(레시피 소유). implicit에서 RCFORC 출력과 접촉 ID 지정이 되는지는 **G3-3**. 안 되면 강체 압판 반력 추출기를 MINOR 개정으로 추가한다.

#### 4.2.1 `surrogate_compression` — 압축 대리모델 (1.4, Impl-Optim)

LS-DYNA 없이 G2-압축([module-boundaries.md §5.3](module-boundaries.md) O-22–O-28·O-37)을 통과시키기 위한 해석적 기준 구현. `capabilities()`: `analysis_modes={"implicit","explicit"}`(모드 무관 같은 결과), `extractors={"rcforc_resultant","nodout_disp","nodout_rel_disp","nodout_radial_max","field_max","field_percentile","time"}`(균일 변형이라 `field_percentile` = `field_max`), `material_keywords={"MAT_001","MAT_024"}`, `unit_system="mm-N-s-tonne"`, `supports_overrides=False`, `card_format=None`, `model_dimensions={"3d","axisym"}`, (1.8) `elastic_kinematics=ElasticKinematics("incompressible", False, False)`(아래 식: 탄성 구간도 체적 보존 단면, φ = 0이라 마찰 항 없음, 굽힘은 `surrogate_beam`의 Euler 보 — `surrogate_beam`도 같은 선언).

형상은 `case.specimen_mesh`(bbox·regions·symmetry)에서 읽는다: cylinder(축대칭) D₀ = 2·x_max, h₀ = y 범위 / box(eighth) W = 2·x_max, T = 2·y_max, h₀ = 2·z_max / layered_box는 층 두께를 regions에서. 지원: `cylinder`, `box`, `layered_box`(stack z = 직렬, stack y = 병렬). `frustum`·`stp`는 `prepare`에서 `IncompatibleCase` 예외(엔진은 그 평가를 실패 페널티로 처리하므로 G2 픽스처에서 쓰지 않는다). μ는 `params_si["fric"]`.

변위 δ ∈ [0, mo_dend·disp_scale]에서(SI, 슬롯 재료 = NeutralMaterial 테이블 선형 보간 + 마지막 기울기 외삽):

```
h = h₀ − δ,  ε = ln(h₀/h)                               (진변형률, 균일)
εp: E·(ε − εp) = σ_f(εp) 의 해 (σ < σ_y면 εp = 0),  σ = E·(ε − εp)
A = A₀·h₀/h,  d_u = sqrt(4A/π)                          (체적 보존 균일 단면, 등가 지름)
μ_eff = μ / (1 + μ/μ_s)                                 (고착 포화, μ_s = options.sticking_mu)
φ = εp / (εp + ε_t)                                     (탄성 구간 마찰 영향 0 → 연속, ε_t = options.friction_ramp_strain)
F = σ·A·(1 + μ_eff·φ·d_u/(3h))                          (Siebel형 평균 압력 보정)
D_max = d_u·(1 + c_b·μ_eff·(d_u/h)·εp)                  (배럴링, cylinder만, c_b = options.barrel_coeff)
```

층상(stack z): 층마다 같은 F에서 h_i 변형을 풀어 δ = Σ δ_i(직렬, 마찰 보정은 전체 h·d_u로). stack y: 같은 δ에서 F = Σ F_i(병렬). 출력: `force_disp` 곡선(x = δ — 대칭 배율 적용 후 전체 변형량, y = F), `barrel_diameter` 이력, `field_max` = 슬롯별 최대 εp. 옵션 기본값(`optim.yaml` defaults): `sticking_mu`(0.5), `friction_ramp_strain`(0.002), `barrel_coeff`(0.25), `n_steps`(400).

- 이 식은 **파이프라인 검증용**이며 물리 보정 모델이 아니다(Siebel·Avitzur 계열의 정성적 거동 — μ·d/h에 비례하는 하중 증가, 고착 포화, μ·변형에 비례하는 배럴링 — 만 재현). LS-DYNA 원기둥과의 경향 대조는 **G3-6**(기록용, 판정 아님).
- 굽힘 케이스(`case.manifest.test_type == "bending"`)는 `surrogate_beam`의 해석 모듈(`solvers/surrogate/beam.py`)을 그대로 호출해 같은 결과를 낸다 — 굽힘+압축 동시 피팅 G2(O-27)를 단일 솔버로 돌리기 위함. 같은 소유자(Impl-Optim) 패키지 안 import라 플러그인 간 import 금지의 예외로 둔다([module-boundaries.md §1](module-boundaries.md)).
- `single_element_uniaxial`은 `surrogate_beam`과 같은 해석적 반환.

### 4.3 MaterialModel

plan: `param_space()`(이름·범위·제약), `to_neutral(θ)`(E, ν, σ-εp 테이블), `capabilities()`.

```python
@dataclass(frozen=True)
class MaterialCapabilities:
    solvers: frozenset[str]              # 지원 솔버 어댑터 이름 {"lsdyna", "surrogate_beam"}
    solver_keyword: Mapping[str, str]    # {"lsdyna": "MAT_024"}
    stages: frozenset[Stage]             # mat001 → {"elastic"}
    produces_table: bool
    rate_dependent: bool                 # 1차 모두 False
    family: str = "j2_plasticity"        # (1.4) §4.3.1. 솔버 capabilities().material_families와 대조
    plastic_phase1_fixed: tuple[str, ...] = ()   # (1.7) plastic 단계 1구간에서 초기값으로 고정할 지역 변수 이름(testspec.md §8.7).
                                         #       빈 튜플이면 2구간을 쓰지 않는다. 옵션(경화식)에 따라 달라질 수 있다

@runtime_checkable
class MaterialModel(Protocol):
    name: ClassVar[str]
    version: ClassVar[str]
    def __init__(self, options: Mapping[str, Any]) -> None: ...
    def bind(self, reference: NeutralMaterial | None) -> None: ...   # ν·ρ·기준 E 수령
    def param_space(self) -> ParamSpace: ...
    def to_neutral(self, theta_local: Mapping[str, float]) -> NeutralMaterial: ...
    def capabilities(self) -> MaterialCapabilities: ...
    def initial_guess(self, hints: Mapping[str, float]) -> Mapping[str, float]: ...
    def describe(self, theta_local: Mapping[str, float]) -> Mapping[str, Any]: ...  # 결과 메타(경화식·외삽)
    def resolved_options(self) -> Mapping[str, Any]: ...   # (1.2) 실제 적용 옵션(자동 결정값 포함, 예: max_strain, smoothing_weight). initial_guess 이후 호출
    def regularization_residuals(self, theta_local: Mapping[str, float]) -> np.ndarray: ...
        # (1.2) 최적화 목적에만 더할 정칙화 잔차(testspec.md §8.3). 정칙화가 없거나 weight=0이면 빈 배열
```

(1.1) 엔진 호출 순서: `__init__(options)` → `bind(reference)` → `initial_guess(hints)` → `param_space()` → `to_neutral(θ)`… `param_space()`의 기본 범위·initial은 `bind`·`initial_guess`에서 받은 값으로 정해지므로 이 순서를 지킨다.

`hints` 키(TestSpec이 채움, SI): `E0`(해석식 E), `sigma_y0`(항복 추정), `eps_p_max0`(최대 소성변형률 추정). 없는 키는 무시. (1.4) 선택 키 `flow_eps_{k:02d}`·`flow_sig_{k:02d}`(k = 0..K−1, 직접 환산 유동곡선 점, [testspec.md §13.10](testspec.md)): 있으면 `mat024_table`은 노드 응력 initial을 이 곡선의 선형 보간(범위 밖은 끝값)으로, `mat024_coeff`는 선택 경화식을 이 점들에 최소제곱으로 맞춘 계수를 initial로 쓴다(맞춤 실패 시 기존 규칙). 둘 다 경계 안으로 자른다. `mu0` 등 재료 외 키는 무시. 힌트가 없으면(STP 형상) 기본 범위는 설정 `material.default_E_range_pa`([1e6, 1e12], log)와 `material.default_sigma_y_range_pa`([1e5, 5e9], log)를 쓰고, initial은 기준 카드(`reference`) 값, 그것도 없으면 log 중앙값.

(1.7) `plastic_phase1_fixed`: 모드 B에서 plastic 변수가 있는 identify 슬롯이 2개 이상이면 엔진이 plastic 단계를 「이 변수들 고정 → 전부 해제」 2구간으로 돈다([testspec.md §8.7](testspec.md)). 엔진은 이름의 뜻을 모른다 — 모델이 「곡선 모양을 정하는 변수 중 먼저 고정해 두면 나머지가 잘 풀리는 것」을 선언한다. 이름은 `param_space()`의 plastic 단계 지역 이름이어야 한다(계약 M13). 1.7 값: `mat024_coeff`(`swift`) `("eps0",)`, `mat024_coeff`(`voce`·`swift_voce`) `()`, `mat024_table` `()`, `mat001` `()`. 모드 A(소성 슬롯 1개)에서는 값과 무관하게 쓰이지 않는다.

1차 구현 파라미터 이름(요청 `params`와 결과 `identified_params`에서 그대로 쓴다):

| 모델 | 단계 | 파라미터(단위) | 기본 범위 | 비고 |
| --- | --- | --- | --- | --- |
| `mat001` | elastic | `E`(Pa) | [E0/10, E0·10], log | table=None. 취성(유리·실리콘·IC PKG 등가) |
| `mat024_coeff` | elastic | `E`(Pa) | 같음 | |
| | plastic | `hardening_law=swift`: `K`(Pa), `eps0`(1), `n`(1) | K [σy0, 20σy0], eps0 [1e-4, 0.05] log, n [0.01, 0.8] | σ = K(ε0+εp)^n. SIGY = K·ε0^n |
| | plastic | `hardening_law=voce`: `sigma_y`(Pa), `Q`(Pa), `b`(1) | σy [0.3σy0, 3σy0], Q [0, 5σy0], b [1, 500] log | σ = σy + Q(1−e^(−bεp)) |
| | plastic | `hardening_law=swift_voce`: 위 둘 + `alpha`(1) | alpha [0,1] | σ = α·Swift + (1−α)·Voce |
| `mat024_table` | elastic | `E`(Pa) | 같음 | |
| | plastic | `sigma_y`(Pa), `dsig_1..dsig_m`(Pa) | σy [0.3σy0, 3σy0], dsig_i [0, 2σy0] | 노드 응력 = σy + Σ_{j≤i} dsig_j → 단조 증가를 변수 정의로 보장. 노드 변형률은 옵션 |

옵션 키:

| 모델 | 옵션 | 기본 | 설명 |
| --- | --- | --- | --- |
| `mat024_coeff` | `hardening_law` | `material.mat024_coeff.default_law`(=`swift`) | `swift`\|`voce`\|`swift_voce` |
| | (1.1 주의) | — | 경화식 개별 계수(K·ε0·n 등)는 강상관으로 **비유일할 수 있다**. 결과 판정·불확도·외삽 판단은 계수가 아니라 샘플링된 테이블(`card_blocks.table`) 기준([result.md §2](result.md)) |
| | `table_points` | `result.table_points`(=50) | to_neutral 테이블 샘플 수 |
| | `max_strain` | `material.mat024.max_strain`(=0.2) | 샘플링 상한(유효 범위와 별개, 결과에서 잘림 [result.md §3.2](result.md)). (1.6 명시) `max_strain_auto`(아래 table 행과 같은 조건)면 `initial_guess`에서 max_strain = max(0.2(설정값), 1.2·(eps_p_max0 + sigma_y0/E0))로 **늘리기만** 한다(굽힘은 0.2 그대로, 압축은 예상 범위의 1.2배) |
| `mat024_table` | `table_nodes` | `material.mat024_table.nodes`(=8) | m+1개 노드(εp=0 포함) |
| | `node_spacing` | `geometric` | `geometric`\|`linear`\|`explicit` |
| | `strain_nodes` | — | `explicit`일 때 εp 리스트(0으로 시작, 엄격 증가) |
| | `first_node_strain` | `material.mat024_table.first_node_strain`(=0.002) | (1.1) `geometric` 배치의 첫 비영(非零) 노드 εp. 이후 노드는 `max_strain`까지 등비 |
| | `smoothing_weight` | `material.mat024_table.smoothing_weight`(=0.01) | (1.2) 인접 기울기 정칙화 가중(testspec.md §8.3). 0이면 끔 |
| | `max_strain_auto` | 엔진이 설정(요청·레지스트리 기본에 `max_strain`이 없을 때 true) | (1.6 정정) true이고 `node_spacing ≠ explicit`이고 힌트에 `eps_p_max0`가 있으면 `initial_guess`에서 max_strain = max(eps_p_max0 + sigma_y0/E0, 2·first_node_strain)(sigma_y0·E0 힌트가 없으면 첫 항은 eps_p_max0)로 정하고 노드를 다시 배치한다. **설정값 0.2는 auto의 상한이 아니다**: 테이블 노드는 예상 소성변형률 범위까지 둔다(압축 εp ≈ 0.5–0.9). 굽힘은 예상 범위가 0.2보다 작아 1.2–1.5와 같은 값(1.2 문서의 min(max_strain, ·)과 결과 같음). **실제 적용 max_strain은 `resolved_options()`에 기록** |
| | `max_strain` | 0.2 | 마지막 노드 εp |

(1.4) 압축은 εp가 굽힘보다 훨씬 크다(공칭 60%면 εp ≈ 0.9). `max_strain_auto`의 eps_p_max0는 TestSpec 힌트(압축은 [testspec.md §13.10](testspec.md))에서 온다. 요청·레지스트리 `max_strain`(0.2)을 명시하면 압축 유효 범위를 잘라 쓰게 되므로, 압축 잡에는 `max_strain`을 주지 않는 것(auto)을 권장한다. (1.6 정정) 1.2 문서의 min(max_strain, ·) 식과 1.4 주(「규칙은 그대로」)는 서로 맞지 않았다. 1.4 구현(위 두 행: table은 예상 범위까지, coeff는 1.2배까지 늘림)이 정본이며, 굽힘 결과는 1.2–1.5와 같다.

#### 4.3.1 재료군 `family` — 비-J2 확장 지점 (1.4 예약, 구현 없음)

decisions 2026-11-30: 재료모델 인터페이스는 비-J2(초탄성·크러시블 폼·cohesive) **확장 지점만** 예약한다. 1.4 구현은 모두 `j2_plasticity`이다.

| family | 대상 | 예약 블록(`NeutralMaterial.blocks` 키 = MatNexus 카드 블록 키) | LS-DYNA 후보 키워드 | 필요한 다른 확장 |
| --- | --- | --- | --- | --- |
| `j2_plasticity` | 금속·플라스틱(J2 등방경화), 탄성 전용(mat001) | 없음(`elastic`·`table`·`rate_table` 필드 사용) | MAT_001, MAT_024 | — (1.4 구현) |
| `hyperelastic` | 고무·실리콘 | `hyperelastic`(MatNexus 블록: 식 이름·시험 모드·계수 — 공칭 응력·변형률 기준) | MAT_077_O(Ogden)·MAT_027(Mooney-Rivlin)·MAT_077_H | 압축 TestSpec 재사용, 비압축성 요소(혼합 정식화), Stage 확장값(예: `hyperelastic`) |
| `crushable_foam` | EPS·경질 폼 | `foam_curve`(MatNexus: 공칭 압축 응력–변형률 표, MAT_057용) — MAT_063은 체적 변형률–항복 응력이 필요해 블록 정의를 MINOR에서 추가 | MAT_063, MAT_057 | 체적 변형률 응답, 고속 TestSpec과 결합 |
| `cohesive` | 점착·접착 계면 | `cohesive_zone`(MatNexus: `fracture_energy` G_c, `peak_traction` T_max, `mode`) | MAT_138, MAT_186 | 3차 TestSpec(lap shear·peel), cohesive 요소(ELFORM 19/20) 메셔, 파괴 응답(현재 범위 밖) |

규칙(1.4):
- MaterialModel은 `capabilities().family`를 선언하고, 엔진은 슬롯 재료군이 선택 솔버 `capabilities().material_families`에 없으면 잡 생성 시 400 `MATERIAL_FAMILY_UNSUPPORTED`. 1.4 레지스트리에는 `j2_plasticity` 외 구현이 없으므로 이 코드는 확장 지점 검증용이다.
- 결과 `SlotResult.material_family`([result.md §2](result.md))에 family를 기록한다. 비-J2 family의 `card_blocks`는 그 family를 여는 MINOR에서 키를 추가한다(j2의 키 집합은 바꾸지 않는다).
- 비-J2 family는 `ElasticBlock`을 그대로 갖되(초기 접선 E, ν, ρ) J2 불변식의 `table` 규칙은 적용하지 않는다(그 MINOR에서 대체 불변식 정의).

### 4.4 GeometryMesher

```python
@dataclass(frozen=True)
class ReferencePointRequest:
    name: str                       # "midspan_bottom" 등, 메시 결과 reference_nodes 키
    locate: Mapping[str, Any]       # {"x": 0.0, "y": 0.0, "z": "min"} (SI, 또는 "min"/"max")
    kind: Literal["node", "node_set"] = "node"   # (1.4) node_set: locate 조건을 만족하는 초기 표면 노드 전부 → MeshResult.node_sets[name]

@dataclass(frozen=True)
class GeometrySpec:
    kind: str                       # "box" | "layered_box" | "stp" | (1.4) "cylinder" | "frustum"
    dimensions: Mapping[str, float] # SI m. 굽힘 box: width, thickness, total_length
                                    # (1.4) 압축 box·layered_box: width, thickness, height / cylinder: height, diameter
                                    #       frustum: height, top_diameter, bottom_diameter (§4.4.1)
    layers: tuple[tuple[str, float], ...] = ()   # (region 이름 "layer:{i}", 두께 m)
    stack_axis: Literal["z", "y"] = "z"
    stp_path: Path | None = None
    placement: Mapping[str, Any] = field(default_factory=dict)   # recipe.md §4.3
    region_part_ids: Mapping[str, int] = field(default_factory=dict)  # "specimen"|"layer:{i}"|"body:{i}" → PID
    reference_points: tuple[ReferencePointRequest, ...] = ()

@dataclass(frozen=True)
class MeshOptions:
    topology: Literal["hex8", "tet4", "tet10", "quad4_axisym"]   # (1.4) quad4_axisym 활성. 확장: "shell4"
    target_size_m: float
    min_elems_through_thickness: int
    max_elements: int               # mesh.max_elements; 초과 시 target_size를 키워 재시도
    size_factor: float = 1.0        # 메시 수렴 검사용 배율
    symmetry: Literal["none", "half", "quarter", "eighth", "axisym"] = "none"   # (1.4) eighth, axisym
    node_id_range: tuple[int, int] = (1, 4_999_999)
    element_id_range: tuple[int, int] = (1, 4_999_999)
    part_set_id: int = 0            # 매니페스트 specimen.part_set_id
    node_set_ids: Mapping[str, int] = field(default_factory=dict)  # "sym_x0","sym_y0", (1.4) "sym_z0","axis" → 매니페스트 값

@dataclass(frozen=True)
class MeshQuality:
    min_scaled_jacobian: float
    max_aspect_ratio: float
    elems_through_thickness: int | None

@dataclass(frozen=True)
class MeshResult:
    mesh_path: Path                 # module-boundaries.md §2 .k 규격
    node_count: int
    element_count: int
    regions: Mapping[str, Mapping[str, float]]   # region → {"part_id", "element_count", "volume_m3"}
    volume_m3: float                # 메시 체적(대칭이면 전체 환산)
    reference_volume_m3: float      # 해석적 또는 CAD 체적
    bbox_m: tuple[tuple[float, float, float], tuple[float, float, float]]
    reference_nodes: Mapping[str, int]
    node_sets: Mapping[str, int]
    top_z_at_load_m: float          # 하중선(x=0)에서 시편 윗면 z → mo_htop
    bottom_z_m: float               # → mo_hbot
    symmetry: str
    quality: MeshQuality
    target_size_used_m: float
    warnings: tuple[Issue, ...]          # (1.1) 품질 임계 미달은 MESH_QUALITY_LOW(경고)로 여기에
    model_dimension: Literal["3d", "axisym"] = "3d"   # (1.4)
    load_axis: Literal["z", "y"] = "z"   # (1.4) 하중축 좌표. axisym = "y"(LS-DYNA 2D 축대칭의 대칭축). top_z_at_load_m·bottom_z_m은 이 축의 좌표

@dataclass(frozen=True)
class JigSpec:
    generator: str                  # "jig.bending3p_rollers" | (1.4) "jig.compression_platens"
    params_si: Mapping[str, float]  # span, indenter_r, support_r, jig_len ...
    part_ids: Mapping[str, int]     # 매니페스트 jig.part_ids (SECTION_SHELL ID = part_id)
    mids: Mapping[str, int]         # 매니페스트 jig.mids (*MAT_RIGID)
    rigid: Mapping[str, float]      # {"E": Pa, "poisson": 1, "density": kg/m^3} — 매니페스트 jig.rigid, 없으면 mesh.jig.* 기본값을 엔진이 채움
    specimen: MeshResult
    symmetry: str
    node_id_range: tuple[int, int] = (5_000_000, 5_999_999)
    element_id_range: tuple[int, int] = (5_000_000, 5_999_999)

@dataclass(frozen=True)
class JigResult:
    mesh_path: Path
    reference_nodes: Mapping[str, int]   # jig.bending3p_rollers 필수: "indenter_ref"(압자 강체 노드), "support_top"(지지 롤러 강체 노드, 처짐계 기준)
                                         # (1.4) jig.compression_platens 필수: "platen_top_ref", eighth 외에는 "platen_bottom_ref"
    part_ids: Mapping[str, int]

@runtime_checkable
class GeometryMesher(Protocol):
    name: ClassVar[str]             # 레지스트리 이름 = kind ("box") 또는 "jig.<generator>"
    version: ClassVar[str]
    role: ClassVar[Literal["specimen", "jig"]]
    def __init__(self, options: Mapping[str, Any]) -> None: ...
    def validate(self, spec: GeometrySpec | JigSpec) -> list[Issue]: ...   # 예외 대신 Issue
    def mesh(self, spec: GeometrySpec | JigSpec, opts: MeshOptions | None, out_dir: Path) -> MeshResult | JigResult: ...
```

- 시편 메시는 θ와 무관하므로 케이스당 1회 생성해 모든 평가에서 재사용한다.
- 결정성: 같은 입력이면 바이트 동일 파일(gmsh 시드·스레드 1 고정).

#### 4.4.1 압축 형상 메셔 (1.4, Impl-Mesh)

| 메셔(role) | 입력 치수 | 토폴로지·대칭 | 배치(좌표) | 메시 규칙 |
| --- | --- | --- | --- | --- |
| `cylinder`(specimen) | `height`, `diameter` | `quad4_axisym`, symmetry `axisym` | x = 반경 r ≥ 0, y = 축(하중축, 압판은 −y로 이동), z = 0. 원점 = 바닥면 중심, y ∈ [0, h₀] | 구조 사각 격자(r × y). 반경 방향 요소 수 ≥ `min_elems_through_thickness`, 높이 방향 ≥ 같은 값. 목표 크기 `target_size_m`, 종횡비 ≤ `mesh.max_aspect_ratio` |
| `frustum`(specimen) | `height`, `top_diameter`, `bottom_diameter` | 같음 | 같음. 큰 지름(밑면)이 y = 0, 작은 지름(윗면)이 y = h₀ | 사다리꼴의 매핑 사각 격자(층마다 반경 방향 같은 분할 수, 옆면 노드가 경사선 위에 정확히) |
| `box`(specimen, 압축 배치) | `height`, `width`, `thickness` | `hex8`, symmetry `eighth`·`quarter`·`none` | x = width 방향, y = thickness 방향, z = height(하중축). eighth: 원점 = 시편 중심(높이 중앙), z ∈ [0, h₀/2]. quarter·none: 원점 = 바닥면 중심, z ∈ [0, h₀] | 굽힘 box와 같은 구조 격자. **치수 키로 배치를 고른다**: {width, thickness, total_length} → 굽힘 배치(1.3 그대로), {width, thickness, height} → 압축 배치. 두 집합이 섞이면 Issue `GEOMETRY_DIMENSION_INVALID` |
| `layered_box`(specimen, 압축 배치) | 위 + layers | `hex8`, `quarter`·`none`(eighth는 회문 적층만) | 같음, 적층 방향 `stack_axis` z(높이)·y | 굽힘과 같은 계면 공유 규칙 |
| `stp`(specimen) | 파일 | `tet10`, `none` | 기존 STP 배치 규약, 하중축 −z | 1.3 그대로 |
| `jig.compression_platens`(jig) | `JigSpec.params_si`: `platen_size`(m, 생략 시 `mesh.jig.platen_size_factor` × 시편 최대 횡치수), 시편 `MeshResult` | 3D: `*ELEMENT_SHELL` 정사각 강체판(B-T 셸, 두께 `shell_thickness_m`), axisym: 2D 강체 띠(`*ELEMENT_SHELL` 사각, `*SECTION_SHELL` ELFORM = 시편 슬롯 ELFORM — LS-DYNA는 한 모델의 2D 요소 종류를 섞지 않는다) | 상판 접촉면 = 시편 윗면(하중축 좌표 `top_z_at_load_m`), 하판 접촉면 = 바닥(`bottom_z_m`), 초기 간격 0. eighth는 하판 없음(z0 대칭면) | 참조 노드 `platen_top_ref`, `platen_bottom_ref`(eighth 제외) = 각 강체 파트 소속 노드. *MAT_RIGID 값 규칙은 굽힘 지그와 같음(`mesh.jig.rigid_*`, 매니페스트 `jig.rigid`) |

- 축대칭 메시의 `volume_m3`·`regions[].volume_m3`·`reference_volume_m3`는 **회전체 전체 3D 체적**(2π∫r dA)이다. 직선 변 사각 요소의 Pappus 적분이라 파라메트릭 형상은 해석 체적과 정확히 같아야 한다(G1 `volume_rel_tol_parametric`).
- 축대칭 노드 세트 `axis`(x = 0 정확히)를 `node_set_ids["axis"]`로 쓴다(레시피 덱 `*BOUNDARY_SPC_SET` DOFX = 1이 참조). eighth 대칭면 세트는 `sym_x0`, `sym_y0`, `sym_z0`.
- `outer_surface`(node_set 참조점): 축대칭은 초기 옆면(경사면 포함) 노드 전부, 3D는 1.4 미사용.
- 축대칭 `elems_through_thickness`는 반경 방향 요소 수(최소 단면 기준)로 보고한다.
- 메시 파일 규격(2D `*ELEMENT_SHELL` 형식·절점 순서)은 [module-boundaries.md §2](module-boundaries.md).

### 4.5 TestSpec

```python
@dataclass(frozen=True)
class RunRecord:                     # MatNexus run 또는 inline run을 Backend가 정규화한 것
    run_id: str                      # MatNexus uuid 또는 "inline:{run_key}"
    test_type_key: str               # MatNexus 키 ("flexural")
    channels: Mapping[str, np.ndarray]   # 채널 키 → SI 값 (force, displacement, deflection, time)
    specimen_dimensions: Mapping[str, float]   # SI, measured 우선
    conditions: Mapping[str, Any]
    instrument: str | None
    specimen_id: str | None
    material_id: str | None
    source_sha256: str | None
    fetched_hash: str                # 정규화 데이터 sha256
    scalars: Mapping[str, float] = field(default_factory=dict)   # 스칼라 측정값(SI) 예약. 2차 "barrel_diameter" 등. 1차 빈 매핑
                                     # (1.4) 채움: 요청 tests[].run_scalars / InlineRun.scalars (api.md §4.2·§4.5)
    specimen_meta: Mapping[str, Any] = field(default_factory=dict)
    # (1.4) MatNexus 시편·곡선 메타(api.md §4.5.1): "cross_section"(str|None), "area_m2"(float|None),
    #       "standard"(str|None), "curve_origin"(str, 기본 "measured"), "dimension_sources"({key: source}).
    #       fetched_hash 계산에는 넣지 않는다(1.3 해시 불변)
    # (1.7) "curve_source"("original"|"downsampled"|None): 곡선 표본의 원천(api.md §4.5·§4.5.1, testspec.md §5.4).
    #       경고·결과 기록 전용이며 수치 규칙에 쓰이지 않는다. fetched_hash에 넣지 않는다
    # (1.7, 2026-12-02) "curve_fetch"("source"|"curve", inline은 키 없음): MatNexus에서 받은 경로(api.md §4.5.2),
    #       "source_fallback"({"reason": SOURCE_* 코드 | "UPSTREAM_UNAVAILABLE", "cause": ..., ...} — api.md §4.5.2 경고 context와
#       같은 객체, 대체가 없으면 키 없음): `auto`에서 원본을 못 읽었거나(내용) 못 받아(전송) /curve로 대체한 사유.
    #       둘 다 경고·결과 기록 전용, fetched_hash 밖. /source로 받은 run의 channels는 원본 행 그대로(SI, testspec.md §5.5)

@dataclass(frozen=True)
class TestData:                      # TestSpec.map_run 결과
    run_id: str
    x_quantity: str                  # 선택된 기준축 채널 ("displacement"|"deflection"|"time"|(1.4)"strain")
    x: np.ndarray                    # SI ((1.4) strain 축도 ε·L_b로 환산한 m)
    y: np.ndarray                    # SI
    displacement_source: Literal["crosshead", "deflectometer", "time", "compressometer", "extensometer"]   # (1.4) 뒤 둘
    compliance_m_per_n: float | None # 전달만. 보정은 엔진 정렬 1단계(c)에서 1회 (testspec.md §7)
    scalars: Mapping[str, float]     # RunRecord.scalars 중 TestSpec이 쓰는 것
    dimensions: Mapping[str, float]
    meta: Mapping[str, Any]
    # (1.4) "sign_flipped": {"force": bool, "x": bool} (압축 부호 정규화, testspec.md §13.3)
    # (1.6 명시) "x_limit_m": float — 비교 구간 상한(압축 공칭 변형률 상한 max_nominal_strain·L_b [m]).
    #   엔진이 정렬 4단계 X_u 상한·배럴링 x_final 상한·μ 민감도 체크에 쓴다(testspec.md §13.8). 없으면 상한 없음
    # 그 밖의 키는 TestSpec 내부용(엔진은 읽지 않는다)

@runtime_checkable
class TestSpec(Protocol):
    name: ClassVar[str]                              # "bending"
    version: ClassVar[str]
    matnexus_test_type_keys: ClassVar[tuple[str, ...]]   # ("flexural",)
    load_mode: ClassVar[str]                             # (1.1) result.md §4.7 equivalence.load_mode (bending: "three_point_bending")
    def __init__(self, options: Mapping[str, Any]) -> None: ...
        # (1.6 명시) options["test_input"]: 엔진이 시험마다 주입하는 요청 해석값(아래 표). 시험마다 인스턴스가 따로 있다
    def allowed_geometries(self) -> tuple[str, ...]: ...
    def required_channels(self) -> tuple[tuple[str, ...], ...]: ...   # AND of OR-groups
    def required_dimensions(self) -> tuple[str, ...]: ...
    def validate(self, test_input: Mapping[str, Any], runs: Sequence[RunRecord],
                 manifest: Mapping[str, Any]) -> list[Issue]: ...
    def map_run(self, run: RunRecord, displacement_channel: str,
                compliance_m_per_n: float | None) -> TestData: ...   # C는 TestData에 싣기만, x 보정 금지
    def param_space(self, test_input: Mapping[str, Any], manifest: Mapping[str, Any]) -> ParamSpace: ...
        # 비재료 식별 변수(§3 R9). 1차 bending: 빈 ParamSpace
    def param_targets(self) -> Mapping[str, str]: ...   # param → "recipe:<name>" | "alignment:<name>" | (1.4) "sim:compliance"(해석측 x += C·F, testspec.md §7)
    def responses(self, manifest: Mapping[str, Any], x_quantity: str) -> tuple[ResponseDef, ...]: ...
    def analysis_mode(self, test_input: Mapping[str, Any], data: Sequence[TestData]) -> Literal["quasi_static", "dynamic"]: ...
    def reference_points(self, manifest: Mapping[str, Any]) -> tuple[ReferencePointRequest, ...]: ...
    def initial_hints(self, data: Sequence[TestData], geometry: GeometrySpec,
                      params_si: Mapping[str, float]) -> Mapping[str, float]: ...
    def reference_strain_rate(self, data: TestData, geometry: GeometrySpec,
                              params_si: Mapping[str, float]) -> RateInfo: ...
        # 공칭 기준 변형률속도 ε̇_ref (testspec.md §10.6). 계산식은 TestSpec 소관
    def engine_params(self, window: Mapping[str, float], mode: Literal["implicit", "explicit"],
                      mesh: MeshResult) -> Mapping[str, float]: ...
        # mo_dend, mo_tend, mo_htop, mo_hbot (SI)만. mo_dtout/mo_dtplt/mo_dtmax는 엔진이 계산 (testspec.md §5 7단계)
        # window 키: 1.3 "X_u"(별칭 "x_max"). (1.4) 엔진이 선택 키를 더 넣는다: "X_final_max"(배럴링 응답 활성 시 max_r x_final,r),
        #   "disp_scale"(매니페스트 symmetry.disp_scale, 기본 1), "length_basis_ratio"(신율계 h₀/L_g, 그 밖 1). 모르는 키는 무시
    def geometry_dimensions(self, kind: str, run: RunRecord, geometry_input: Mapping[str, Any],
                            params_si: Mapping[str, float]) -> Mapping[str, float]: ...
        # (1.4) GeometrySpec.dimensions 결정(요청 > run 치수). 엔진은 이 메서드로 형상 치수·케이스 묶음 키를 얻는다.
        # bending도 구현한다(1.3 엔진 내부 규칙 그대로: width, thickness, total_length = span + 2·overhang 보충)
    def resolve_geometry_kind(self, geometry_input: Mapping[str, Any], runs: Sequence[RunRecord]) -> str: ...
        # (1.4) 요청 kind가 "auto"일 때 확정(compression: testspec.md §13.1). auto를 지원하지 않는 TestSpec은
        # 요청 kind를 그대로 반환하고, "auto"면 Issue GEOMETRY_KIND_AMBIGUOUS를 validate에서 낸다
```

(1.6 명시) **생성 옵션 `test_input`**: 엔진은 `tests[]` 원소마다 TestSpec 인스턴스를 만들고 레지스트리·설정 옵션에 `options["test_input"]`(매핑)을 더해 넘긴다. 1.4 구현부터 이렇게 동작했고 1.6에서 계약에 적는다. TestSpec은 인자로 `test_input`을 받지 않는 메서드(`map_run`·`responses`·`initial_hints`·`engine_params` 등)에서 이 값을 쓴다. 인자 `test_input`을 받는 메서드는 인자 값이 이 값보다 우선한다. 모르는 키는 무시한다.

| 키 | 값 | 비고 |
| --- | --- | --- |
| `test_key`, `test_type` | 시험 키, 시험 종류 | 항상 |
| `recipe` | `recipe_ref` | 항상 |
| `geometry` | 요청 `geometry`(`kind`가 `auto`일 수 있음 — 확정은 `resolve_geometry_kind`) | 항상 |
| `recipe_params` | 요청 `recipe_params`(SI) | 항상 |
| `displacement_channel` | 요청 값(`auto` 등) | 항상 |
| `friction` | 해석된 마찰 설정(시험별 > 최상위 > TestSpec 기본, testspec.md §13.5) | 값이 있을 때만 |
| `extensometer` | 요청 `tests[].extensometer`(신율계 게이지 길이) | 값이 있을 때만 |
| `compliance` | 요청 `tests[].compliance`(C 식별 옵션) | 값이 있을 때만 |
| `region_weights` | 요청 `tests[].region_weights` | 값이 있을 때만 |
| `kind_requested` | 요청 kind(`auto` 포함) | 값이 있을 때만 |
| `job_tests` | 같은 잡 시험 목록 요약(`share_with` 검사용) | 값이 있을 때만 |
| `all_identify_E_fixed` | 잡의 모든 identify 슬롯 E가 `fixed_value`인지(C 식별 조건, testspec.md §13.5.1) | 값이 있을 때만 |

(1.4) `reference_points(manifest, test_input=None)`: 신율계 게이지 점처럼 요청 값에 따라 위치가 정해지는 참조점을 위해 선택 인자 `test_input`(요청 TestInput 해석값)을 받는다. bending은 무시한다. `validate`는 kind별 필수 치수·형상 규칙·마찰·스칼라 입력 검사를 Issue로 낸다(compression: [testspec.md §13.12](testspec.md)).

```python
@dataclass(frozen=True)
class RateInfo:
    value_1_s: float | None              # 계산 불가면 None (경고 REFERENCE_RATE_UNKNOWN)
    formula: str                         # 예 "6*h*V/L^2", (1.4) compression "V/h"
    inputs: Mapping[str, float]          # {"h": m, "V": m/s, "L": m}
    velocity_source: Literal["condition.test_speed", "time_channel", "none"]
```

정렬·재샘플링·목적함수는 엔진 공통 기능이며 TestSpec은 응답 정의와 데이터 매핑만 제공한다([testspec.md](testspec.md)). (1.8) 탄성 직접 산정에서도 창·회귀·품질·결합은 엔진이 하고, TestSpec은 시험 종류별 변환과 보정 계수만 낸다(아래 §4.5.1).

#### 4.5.1 (1.8) 탄성 직접 산정 메서드 (선택)

[testspec.md §8.9](testspec.md). 두 메서드는 **선택**이다 — Protocol 필수 메서드가 아니며 엔진은 `getattr`로 확인한다(없으면 그 시험은 직접 산정 미지원 → 잡은 `femu`, testspec.md §8.9.1). 1.7 TestSpec은 그대로 로드된다.

```python
@dataclass(frozen=True)
class ElasticInput:                       # 엔진 → TestSpec (run 1개, 시험측 정렬 뒤)
    x: np.ndarray                         # x' = x − x₀ [m]: 1단계(C 보정 포함)·3단계 원점 이동 뒤, 하중 구간·피크 이전·x' > 0 원본 점
    y: np.ndarray                         # 하중 [N] (x와 같은 길이)
    dims: Mapping[str, float]             # geometry_dimensions() 결과 + 하중 경로 레시피 파라미터(굽힘 span) [SI]
    x_quantity: str                       # TestData.x_quantity
    displacement_source: str              # TestData.displacement_source
    nu: float                             # 엔진이 정한 ν(testspec.md §8.9.4 출처 순서)
    mu: float | None                      # 마찰 보정용 μ(압축, testspec.md §8.9.4 규칙). 마찰 없는 시험은 None
    kinematics: ElasticKinematics         # 선택 솔버 선언(§4.2)
    friction_beta_coeff: float = 0.7      # 압축 마찰 보정 계수 c_β = 설정 engine.elastic_direct.friction_beta_coeff(엔진이 채움)

@dataclass(frozen=True)
class ElasticConversion:                  # TestSpec → 엔진
    quantity: Literal["youngs_modulus", "shear_modulus"]   # 기울기가 뜻하는 상수. 1.8 구현은 youngs_modulus만.
                                          #   shear_modulus(n차 전단)면 엔진이 J2 등방 슬롯 E = 2(1 + ν)·G로 바꾼다
    strain: np.ndarray                    # ε (ElasticInput.x와 같은 길이·순서. 변환 불가 점은 NaN — 엔진이 뺀다)
    stress: np.ndarray                    # σ [Pa] (같음)
    kind: str                             # 변환 이름(결과 conversion.kind): "true_log_poisson" | "flexural_engineering"
    factor: float                         # K = K_geom·K_fric·K_shear, E = K·E_app (운동학 선언으로 끈 보정은 1)
    corrections: Mapping[str, float | None]   # 기록용 {"nu_k", "friction_beta", "mu_used", "shear_factor"} (해당 없으면 None)
    default_window: str                   # 설정 testspec.<name>.elastic_window
    in_range: bool = True                 # 보정식 검증 범위 안인지(testspec.md §8.9.4·§8.9.5)

# TestSpec 선택 클래스 속성
modulus_kind: ClassVar[str]               # 이 시험이 정하는 탄성계수 종류(확장 가능 enum): "flexural" | "compressive" | (예약) "tensile".
                                          #   없으면 엔진은 test_type 이름을 종류로 쓴다. 같은 종류끼리만 E를 결합(testspec.md §8.9.9)

# TestSpec 선택 메서드
def elastic_support(self, test_input: Mapping[str, Any], geometry_kind: str,
                    displacement_source: str) -> str | None: ...
    # None = 지원. 문자열 = 미지원 사유 — "geometry" | "channel" | "test_type"(testspec.md §8.9.1 not_applicable.reason)
def elastic_conversion(self, data: ElasticInput) -> ElasticConversion: ...
    # 순수 함수(I/O 없음, 결정적). 창을 고르거나 회귀하지 않는다
```

| TestSpec | `elastic_support` | `elastic_conversion` |
| --- | --- | --- |
| `bending`(`modulus_kind = "flexural"`) | `box` + 채널 `crosshead`·`deflectometer` → None, `layered_box`·`stp` → `geometry` | ε_f = 6hs/L², σ_f = 3FL/(2bh²), K = K_shear(운동학 `beam_shear`일 때 1 + 2.4(1 + ν)(h/L)², 아니면 1). `in_range` = L/h ≥ `testspec.bending.beam_theory_span_ratio` |
| `compression`(`modulus_kind = "compressive"`) | `cylinder`·`box` + `crosshead`·`compressometer` → None, `frustum`·`layered_box`·`stp` → `geometry`, `extensometer` → `channel` | λ = h₀/(h₀ − x'), ε = ln λ, σ = F/(A₀λ^(2ν_k))(ν_k = 운동학 `lateral`), K = K_fric(운동학 `end_friction`이고 μ > 0일 때 1/(1 + c_β·ν·μ·D₀/h₀), box D₀ = √(4WT/π)). `in_range` = h₀/D₀ ∈ [0.5, 2]·μ ≤ 0.2·ν ∈ [0.30, 0.45] |

- 엔진은 `analysis_mode()`가 `dynamic`인 시험을 메서드 호출 전에 거른다(testspec.md §8.9.1 (d)). 고속 TestSpec이 이 메서드를 구현하더라도 1.8에서는 쓰이지 않는다.
- ν·μ·c_β는 엔진이 정해 `ElasticInput`으로 넘긴다(출처 규칙은 엔진 소관 — TestSpec은 받은 값으로 식만 계산). 기본 창 이름은 TestSpec이 자기 설정(`testspec.<name>.elastic_window`)에서 읽는다.

## 5. 계약 테스트 (`tests/contract/`)

모든 항목은 레지스트리의 `enabled: true` 구현마다 매개변수화한다. 픽스처는 `tests/fixtures/`(MatNexus 1요소 덱 `dp600-1elem-lsdyna.k` 사본, flexural run JSON 사본 포함).

### 5.1 Optimizer

| ID | 항목 | 판정 |
| --- | --- | --- |
| O1 | `ask` 결과가 경계·제약 만족 | 1000점 중 위반 0 |
| O2 | `initial_points`가 첫 ask에서 순서대로 나옴 | 동일 |
| O3 | `tell`에 `penalized=True`·큰 J 섞어도 예외 없음 | 통과 |
| O4 | 같은 seed → 같은 ask 수열 | 처음 20점 비트 동일 |
| O5 | `state()`가 JSON 직렬화 가능, `restore` 후 다음 ask 동일 | 비트 동일 |
| O6 | 2D 이차 함수(최소점 경계 내부)에서 수렴 | `bo`: 40평가 내 J < 1e-3 / `lsq`: 20평가 내 |
| O7 | log 스케일 변수 경계 [1e6, 1e12]에서 정규화 동작 | 수렴(O6 기준) |
| O8 | `max_batch` 초과 n 요청 시 `ValueError` | 발생 |
| O9 | (1.1) `components`의 `residual:` 키가 있으면 사용, 없으면 스칼라 모드로 동작(`lsq`), 다른 최적화기는 무시해도 예외 없음 | 통과 |
| O10 | (1.7) `penalized` 평가가 섞여도 예외 없음(전 최적화기). `suggest_stop().detail`은 문자열, `diagnostics()`가 있으면 JSON 직렬화 가능 | 통과 |
| O11 | (1.7, `lsq`) 차분 간격: 범위 [E₁·0.95, E₁·1.05] log 변수의 첫 스텐실 물리 상대 간격 ≥ `fd_step_min_phys_rel`(0.01)·(1 − 1e-9), 범위가 넓은 변수는 `fd_step_rel` 그대로, `fd_step_min_phys_rel = 0`이면 1.0.0과 같은 ask 수열(비트 동일) | 통과 |
| O12 | (1.7, `lsq`) 벌점 격리: 인공 잔차 함수(2–4변수)에 간헐 실패(스텐실 점의 30%를 `penalized` + 0 잔차)를 주입 — 벌점 점이 야코비안 열에 쓰이지 않고(`diagnostics()`의 `retries`·`frozen_columns`·`frozen_stalls`·`scalar_fallbacks`·`rejected_trials`가 주입과 일치, `rejected_trials`는 시험점 묶음마다), 주입 없는 경우의 최적점에 도달(목적 ≤ 1e-6 × 초기값, 예산 4배 이내). 주입이 없으면 ask 수열은 결정적이다(같은 seed·같은 응답 → 같은 수열). **벌점 중심**: 중심이 벌점이면 벌점 시험점도 J 비교로 채택될 수 있고 그때 `rejected_trials`는 늘지 않는다. **폴백 평가 무관**: 엔진이 explicit 폴백으로 얻은 평가를 섞은 응답(공간 구간 폴백·시간 구간 폴백·간헐 폴백, 폴백 응답의 계통 편차 포함, 벌점 없음)에서 `fd_step_min_phys_rel = 0`이면 ask 수열이 같은 응답의 1.0.0과 비트 동일(폴백을 구별하지 않음). (12-03) 주입 실행·벌점 중심 실행은 회복해 수렴하므로 `degraded = false`(누적 카운터는 판정에 쓰지 않는다), 쓸 열이 없어 스칼라로 전환한 반복에서 끝나면 `degraded = true` | 통과 |
| O13 | (1.7, `lsq`) 종료 표기: 잡음(상대 1e-3) 섞인 목적에서 반경 붕괴로 끝나면 `detail = radius_collapsed`, 매끄러운 이차 함수는 `small_steps` 또는 `zero_objective`, `max_iter` 도달은 reason `exhausted`·detail `max_iter`. **고정 열**(§4.1 「고정 열이 있는 반복」): 한 변수의 양방향 스텐실이 늘 벌점인 인공 잔차 함수(2–3변수)에서 (a) 고정 열이 있는 반복은 `converged`를 내지 않고, (b) 시험점을 채택하지 못한 정체 뒤 다음 평가들이 같은 중심에서 그 변수만 움직인 점(간격 배율 1/2, 1/4, …, 하한 1/16)이며, (c) 연속 정체 `frozen_max_stalls` + 1회째에 reason `exhausted`·detail `frozen`, `diagnostics()`의 `frozen_stalls` ≥ `frozen_max_stalls` + 1·`degraded = true`, (d) `frozen_max_stalls = 0`이면 첫 정체에서 종료, (e) 벌점이 일시적이면(처음 k번만) 고정이 풀린 뒤 신뢰 반경이 `initial_radius` 이상으로 돌아가 주입 없는 경우의 최적점에 도달하고 `degraded = false`. 고정·폴백·벌점이 없는 응답에서는 ask 수열이 고정 열 규칙 도입 전(통합 브랜치 `7f544a8` 이전 1.1.0)과 비트 동일. 목적 0(≤ 1e-28) 도달은 고정 중에도 `zero_objective`이고 `degraded = false`. 그 밖의 `degraded`는 §4.1 표 정의(종료 시점 상태 — 끝까지 고정 열이 남거나 마지막 반복이 스칼라 전환이면 `true`)대로 | 일치 |

### 5.2 SolverAdapter

| ID | 항목 | 판정 |
| --- | --- | --- |
| S1 | `capabilities()` 필드 채움, `unit_system=="mm-N-s-tonne"` | 통과 |
| S2 | `prepare`가 `workdir` 밖에 쓰지 않음, 레시피 저장소 수정 없음 | 파일시스템 감시로 0건 |
| S3 | `prepare` 결정성: 같은 입력 → 같은 파일 바이트 | 해시 동일 |
| S4 | 정상 덱 → `NORMAL`, 오류 덱 → `ERROR`, 시간 초과 → `TIMEOUT` (timeout_s + `solver.kill_grace_s` 이내) | 통과 |
| S5 | `extract` 곡선 SI, 하중 구간 x 단조, 힘 양수(압입 방향), 대칭 배율 적용 | 기준 곡선 대비 상대오차 ≤1e-6(`surrogate_beam`), LS-DYNA는 기준 binout 픽스처로 |
| S6 | 재료 왕복: `NeutralMaterial` → 키워드 → 파서로 다시 읽기 | E·ν·ρ·테이블 상대오차 ≤ 1e-6, 단위 변환(Pa→MPa, kg/m³→tonne/mm³) 확인 |
| S7 | 라이선스 오류 모사 → 재시도 후 `LICENSE_TIMEOUT` | 통과 |
| S8 | 미지원 `extensions` → `IncompatibleMaterial` | 통과 |
| S9 | `CancelToken` 설정 → `poll_interval_s`+grace 내 `CANCELLED` | 통과 |
| S10 | `cleanup`이 작업 폴더 밖 삭제 없음, keep 단계별 남는 파일이 매핑표와 일치 | 0건, 일치 |
| S11 | `single_element_uniaxial`: MAT_024 테이블 입력 → 출력 응력이 입력 테이블 재현 | 최대 상대오차 ≤ `verify.roundtrip_tol` |
| S12 | `supports_overrides=True`면 `RunOverrides` 반영(*SECTION elform·*HOURGLASS·HGID가 덱에 기록), 질량 스케일링 제어 파일 + `forbid_mass_scaling` → `IncompatibleOverride`, explicit 고정·fallback 없음 | 통과 |
| S13 | (1.1) `render_card`: 결과 NeutralMaterial → 카드 → `.k` 리더 재파싱 시 E·ν·ρ·테이블 상대오차 ≤1e-6, 테이블 마지막 행 = 입력 마지막 행(절단·외삽 반영값). `card_format=None`이면 `NotImplementedError` | 통과 |
| S14 | (1.4) `model_dimensions`에 `axisym`이 있으면: 축대칭 케이스 `prepare`가 `*SECTION_SHELL`(ELFORM = 매니페스트 값, 14·15만), 슬롯 `*PART`, `section.hourglass` 반영. 3D 전용 어댑터에 축대칭 케이스 → `IncompatibleCase` | 통과 |
| S15 | (1.4) 대칭 배율: `nodout_disp`·`nodout_rel_disp`의 `scale: symmetry` = `symmetry.disp_scale`, `rcforc_resultant`는 `force_scale`(축대칭 매니페스트 값 포함) | 기준 곡선 대비 ≤1e-9(배율만 다른 두 매니페스트로 비교) |
| S16 | (1.4) `nodout_radial_max`: `evaluate_at = final_x` 응답은 `curves[response_key]`(x 단조, y > 0), 아니면 `scalars`. 직경 = 2·max r(현재 좌표) | `surrogate_compression`: 해석식과 ≤1e-9 / `lsdyna`: 기준 binout 픽스처 |
| S17 | (1.4) `material_families`: `j2_plasticity` 외 family의 NeutralMaterial → `IncompatibleMaterial` | 통과 |
| S18 | (1.4) 대칭 배율 출처: `specimen_mesh.symmetry = none`(stp)이면 매니페스트 quarter여도 배율 1, `field_percentile`(체적 가중 p90)이 기준 d3plot 픽스처 값과 일치(축대칭 요소 체적 2π·r_c·면적) | 통과 / ≤1e-9 |
| S19 | (1.7, `lsdyna`) 라이선스 대기 분류: 가짜 배치 스크립트가 대기 문구만 쓰고 시간 초과까지 머무는 픽스처 — `license_wait_patterns`에 그 문구가 있으면 재시도 후 누적 초과 시 `LICENSE_TIMEOUT`·`license_waits ≥ 1`(`TIMEOUT` 아님), 패턴이 비었거나 binout 출력이 1건이라도 있거나 대기 문구 뒤에 `license_acquired_patterns` 문구가 있으면 `TIMEOUT`(1.6 동작) | 통과 |
| S20 | (1.8) `elastic_kinematics`: 저장소 구현은 모두 선언 — `lsdyna` = (`poisson`, true, true), `surrogate_beam`·`surrogate_compression` = (`incompressible`, false, false). `surrogate_compression`의 탄성 구간 하중이 μ와 무관(μ 0·0.1·0.3 무잡음 곡선이 탄성 구간에서 비트 동일 — `end_friction = false` 선언의 근거). 선언 없는 가짜 어댑터(필드 없음 = None)도 기존 계약 테스트를 통과. 직접 산정 정확도는 엔진 완료 기준 O-50(module-boundaries.md) | 통과 |

### 5.3 MaterialModel

| ID | 항목 | 판정 |
| --- | --- | --- |
| M1 | `param_space()` 이름 고유, lower<upper, initial 경계 내, stage 태그 ⊆ `capabilities().stages` | 통과 |
| M2 | 경계·초기값·랜덤 500점에서 `to_neutral` 결과가 §1 불변식 만족 | 위반 0 |
| M3 | 결정성 | 동일 |
| M4 | `to_card_blocks()` 키 집합 = {`elastic`, `table`, `rate_table`}, `elastic` 키 = {`youngs_modulus`,`poisson_ratio`,`density`}, 행 키 = {`plastic_strain`,`true_stress`} | 정확히 일치 |
| M5 | ν·ρ는 `bind(reference)` 값 그대로 | 동일 |
| M6 | `produces_table=False`면 table None | 통과 |
| M7 | `mat024_coeff`: Swift/Voce 해석식 값과 테이블 점 일치 | 상대오차 ≤1e-9 |
| M8 | `mat024_table`: 임의 θ에서 단조성(변수 정의로 보장) | 위반 0 |
| M9 | (1.1) 호출 순서 `bind → initial_guess → param_space`에서 initial이 경계 안, 순서를 지키면 결정적 | 통과 |
| M10 | (1.2) `resolved_options()`가 `max_strain`(auto 적용값)·`smoothing_weight`를 포함, `regularization_residuals`: 선형 테이블 → 0 벡터, weight=0 → 빈 배열, 길이 m−1. (1.6) 잔차 = √w·(s_{i+1} − s_i)/s_ref, **s_ref = σ_y/ε₁**(ε₁ = 첫 비영 노드 εp, testspec.md §8.3. 1.2–1.5의 σ_y/max_strain 대체): 임의 θ에서 이 식과 상대오차 ≤1e-12. `max_strain_auto` 적용값 = §4.3 표 식(table: max(eps_p_max0 + sigma_y0/E0, 2·first_node_strain), coeff: max(0.2, 1.2·(eps_p_max0 + sigma_y0/E0))) | 통과 |
| M11 | (1.4) `capabilities().family == "j2_plasticity"`, `to_neutral` 결과 `family == "j2_plasticity"`·`blocks == {}`, `to_card_blocks()` 키 집합 M4와 같음 | 통과 |
| M12 | (1.4) `flow_eps_*`·`flow_sig_*` 힌트: 있으면 initial이 그 곡선 기반(table: 노드 보간값과 ≤1e-9, coeff: 맞춤 곡선의 힌트 점 RMS 상대오차 ≤ 맞춤 전), 없으면 1.3과 같은 initial(비트 동일), 경계 안 | 통과 |
| M13 | (1.7) `capabilities().plastic_phase1_fixed`의 이름이 모두 `param_space()`의 plastic 단계 지역 이름이고 plastic 변수 전부는 아님(1구간에 풀 변수가 남음). `mat024_coeff` swift = `("eps0",)`, 그 밖 1.7 구현 `()` | 통과 |

### 5.4 GeometryMesher

| ID | 항목 | 판정 |
| --- | --- | --- |
| G1 | 체적 오차 | box/layered_box ≤ `mesh.volume_rel_tol_parametric`(1e-9), stp ≤ `mesh.volume_rel_tol_stp`(0.01) |
| G2 | 품질 | min scaled Jacobian ≥ `mesh.min_scaled_jacobian`(0.2), aspect ≤ `mesh.max_aspect_ratio`(10), 두께 방향 요소 ≥ `min_elems_through_thickness` |
| G3 | `region_part_ids`대로 요소 PID 부여, 모든 요소가 어떤 region에 속함 | 통과 |
| G4 | `reference_nodes` 위치가 요청 locate와 ≤ 0.5·target_size | 통과 |
| G5 | .k가 [module-boundaries.md §2](module-boundaries.md) 규격(허용 키워드만, 고정 폭, mm) | 리더로 재파싱 성공 |
| G6 | ID가 지정 범위 안 | 통과 |
| G7 | 대칭면 노드 세트: 세트 노드 전부 평면 위(\|좌표\| ≤ 1e-9 m) | 통과 |
| G8 | 결정성 | 바이트 동일 |
| G9 | 잘못된 spec → `validate`가 Issue 반환(예외 없음) | 통과 |
| G10 | `max_elements` 초과 입력 → 조대화 후 상한 이하 + 경고 `MESH_COARSENED` | 통과 |
| G11 | `layered_box`: 레이어별 체적 합 = 전체, 계면 노드 공유(연속 메시) | 통과 |
| G12 | (1.1) 품질 임계(`mesh.min_scaled_jacobian`·`mesh.max_aspect_ratio`) 미달이지만 유효한(뒤집힘 없는) 메시 → 실패가 아니라 `MeshResult.warnings`에 `MESH_QUALITY_LOW`. scaled Jacobian ≤ 0(뒤집힘)은 `mesh` 실패(엔진 `MESH_FAILED`) | 통과 |
| G13 | (1.4) 축대칭(`cylinder`, `frustum`): 모든 노드 x ≥ 0·z = 0(정확히), 요소 절점 반시계(면적 > 0), `axis` 세트 노드 x = 0, `model_dimension="axisym"`, `load_axis="y"`, 체적 = 회전체 해석 체적(G1 parametric 허용오차), 반경·높이 방향 요소 수 ≥ `min_elems_through_thickness` | 통과 |
| G14 | (1.4) `frustum`: 옆면 노드가 경사선 위(거리 ≤1e-12 m), 밑면 y=0 지름 = `bottom_diameter`, 윗면 지름 = `top_diameter` | 통과 |
| G15 | (1.4) `box` 압축 배치: {width, thickness, height} 입력에서 eighth(z ∈ [0, h₀/2], `sym_z0` 세트 z = 0)·quarter·none 체적과 배치, 굽힘 키 혼입 → Issue `GEOMETRY_DIMENSION_INVALID`. 굽힘 배치 결과는 1.3과 바이트 동일 | 통과 |
| G16 | (1.4) `jig.compression_platens`: 상·하판 접촉면 좌표 = 시편 윗면·바닥(초기 간격 0, ≤1e-9 m), eighth는 하판 없음·`platen_bottom_ref` 없음, 판 크기 ≥ `platen_size_factor`·최대 횡치수, 축대칭 지그 ELFORM = 지정 값, `*MAT_RIGID` 값 규칙 | 통과 |
| G17 | (1.4) `node_set` 참조점 `outer_surface`: 축대칭 초기 옆면 노드 전부(빠짐·잉여 0) | 통과 |

### 5.5 TestSpec

| ID | 항목 | 판정 |
| --- | --- | --- |
| T1 | flexural run 픽스처 → `map_run` 결과 SI, 채널 선택 규칙([testspec.md §6](testspec.md)) | 통과 |
| T2 | 채널·치수 누락 → 해당 코드(`CHANNEL_MISSING` 등) Issue | 통과 |
| T3 | `responses()`의 extractor 이름 ⊆ 선택 솔버 `capabilities().extractors` | 통과 |
| T4 | `allowed_geometries()` 원소가 모두 레지스트리에 있음 | 통과 |
| T5 | 합성 선형 곡선(보 이론)에서 `initial_hints["E0"]` 복원 | 상대오차 ≤ 1e-3 |
| T6 | `map_run`이 컴플라이언스를 적용하지 않음(x = 원 채널, `compliance_m_per_n` 전달) — 이중 적용 방지 | x 비트 동일 |
| T8 | `param_space()`가 ParamSpace를 돌려주고(bending은 빈 공간) `param_targets()` 키와 일치 | 통과 |
| T9 | `reference_strain_rate`: bending 합성 입력(h, V, L)에서 6hV/L² 일치, test_speed 없고 time 채널 있으면 시간 채널 추정, 둘 다 없으면 `value_1_s=None` | 상대오차 ≤1e-12 / 규칙 일치 |
| T10 | (1.1) 클래스 속성 `load_mode`가 result.md §4.7 enum 값 | 통과 |
| T7 | 결정성 | 동일 |
| T11 | (1.4) compression run 픽스처(원기둥·육면체, 부호 음수 기록 포함) → `map_run` SI·부호 정규화(`meta.sign_flipped`)·채널 선택(testspec.md §13.3: auto 크로스헤드, prefer_strain, strain 압축계·신율계 L_b) | 규칙 일치 |
| T12 | (1.4) `geometry_dimensions`·`resolve_geometry_kind`: 요청 > run 치수, cross_section circle/rectangle·치수 판별, 모호 → `GEOMETRY_KIND_AMBIGUOUS`, bending은 1.3 엔진 규칙과 같은 값 | 일치 |
| T13 | (1.4) compression `param_space`/`param_targets`: identify → `mu`(stage plastic, 경계·initial 규칙), fixed·share_with → 빈 공간 | 일치 |
| T14 | (1.4) compression `initial_hints`: 합성 균일 압축 곡선(무마찰)에서 E0 ≤1e-3, sigma_y0 ≤1e-2, `flow_*` 힌트가 입력 유동곡선과 ≤1e-2(유효 구간), frustum E0 식 | 상대오차 |
| T15 | (1.4) compression `reference_strain_rate` = V/h₀(test_speed, time 채널 추정, None) | ≤1e-12 / 규칙 일치 |
| T16 | (1.4) compression `validate`: testspec.md §13.12 코드 각각 최소 1건 | 코드 일치 |
| T18 | (1.4) 치수 출처: compression은 `source = material` 치수를 누락으로 처리(`SPECIMEN_DIMENSION_MISSING`), 요청 값이면 통과. `compliance` 변수(identify 조건·경계·`sim:compliance` 대상), 위반 `COMPLIANCE_IDENTIFY_UNSUPPORTED`, 배럴 상한 초과 run 제외·`BARREL_RESPONSE_DISABLED` | 일치 |
| T17 | (1.4) compression `responses`: 배럴링 응답은 cylinder + 값 있는 run이 있을 때만, `evaluate_at = final_x`, `scalar_baseline = D₀`, `toe_method` 설정값, extractor 이름 ⊆ 솔버 capabilities | 일치 |
| T19 | (1.8) `bending.elastic_conversion`: 합성 직선 F = k·s에서 ε_f·σ_f 식과 ≤1e-12, `beam_shear` true/false에서 `factor` = 1 + 2.4(1 + ν)(h/L)² / 1(≤1e-12), `kind = flexural_engineering`, `in_range`(L/h 경계), `elastic_support`: box 크로스헤드·처짐계 None, layered_box·stp `geometry` | 일치 |
| T20 | (1.8) `compression.elastic_conversion`: cylinder·box 합성 입력에서 λ·ε = ln λ·σ = F/(A₀λ^(2ν_k)) 식과 ≤1e-12(ν_k = 카드 ν / 0.5 — `lateral`), `end_friction` true·μ > 0이면 `factor` = 1/(1 + c_β·ν·μ·D₀/h₀)(box D₀ = √(4WT/π)), false 또는 μ = 0이면 1, `corrections` 키 집합, `in_range` 경계 4종, x' ≥ h₀ 점은 NaN. `elastic_support`: cylinder·box 크로스헤드·압축계 None, frustum·layered_box·stp `geometry`, 신율계 `channel` | 일치 |
| T21 | (1.8) `modulus_kind`: `bending` = `flexural`, `compression` = `compressive`. 선택 메서드·속성 없는 TestSpec(1.7 가짜 구현)이 레지스트리 로드·기존 T1–T18을 통과하고 엔진이 미지원(`test_type`)으로 본다(종류는 test_type 이름). `elastic_conversion` 결정성(같은 입력 → 비트 동일), 입력 배열을 바꾸지 않음 | 통과 |

## 6. 가정·미결

| ID | 내용 | 종류 |
| --- | --- | --- |
| P-1 | 플러그인 Python 객체는 SI, .k 파일만 mm·N·s·tonne. 변환 책임은 파일 writer(SolverAdapter·GeometryMesher) | 가정 |
| P-2 | plan의 `prepare/run/extract`를 `PreparedRun` 핸들 방식으로 구체화(무상태 어댑터). implicit→explicit 자동 전환은 어댑터 내부 | 가정 |
| P-3 | 레지스트리 이름은 `mat024_coeff`/`mat024_table` 두 개, `mat024`는 `plasticity_mode`로 고르는 별칭 | 가정 |
| P-4 | `mat024_table`은 증분 변수(dsig)로 단조 제약을 변수 정의에 넣음(최적화기 제약 처리 의존 제거) | 가정 |
| P-5 | 탄성 단계 기본 최적화기는 `lsq`(1D·다슬롯 공통). plan의 「FE 1D 탐색」을 포함 | 가정 |
| P-6 | 지그 강체 메시 생성기를 GeometryMesher(`role=jig`)로 둠 | 가정 |
| P-7 | 플러그인 등록 조건(계약 테스트 통과)은 CI·Verifier 단계에서 강제, 런타임은 인터페이스 형태만 검사 | 가정 |
| P-8 | 비재료 식별 변수는 TestSpec이 공급하고 이름 공간 `_test.{test_key}.`로 θ에 합류(1차 빈 공간) | 가정 |
| P-9 | 탄성 단계는 identify 슬롯을 탄성 전용 카드로 해석 | 가정 |
| P-10 | explicit 재현 검사는 `prepare(..., overrides=RunOverrides)` 한 경로로 처리(새 모드 없음). 질량 스케일링이 있는 레시피는 덱을 고치지 않고 검사 불가로 처리 | 가정 |
| U-1 | 탄소성 기본 모드(coeff/table)와 기본 경화식 — 사용자 결정 대기. 현재 기본값(`engine.default_plasticity_mode`, `material.mat024_coeff.default_law`=`swift`) 유지 | 미결 |
| P-11 | (1.4) 압축 μ의 Stage 태그는 `plastic`(별도 최적화 단계 없음), 시작 시 민감도 체크는 최적화기 없는 phase `friction_check` | 가정 |
| P-12 | (1.4) 축대칭은 별도 메셔가 아니라 `cylinder`·`frustum`의 토폴로지 `quad4_axisym`. 기본 ELFORM 15 — G3-1 | 가정 |
| P-13 | (1.4) `surrogate_compression`은 Siebel형 평균 압력 보정 + 배럴링 근사의 검증용 대리모델이며 물리 보정 모델이 아니다 — G3-6 | 가정 |
| P-14 | (1.4) 비-J2 재료군은 `family`·`blocks` 필드와 `capabilities().family`·`material_families`만 예약. 블록 키는 MatNexus 카드 블록 키(`hyperelastic`, `foam_curve`, `cohesive_zone`)를 따른다 | 가정 |
| P-15 | (1.7) `plastic_phase1_fixed`는 Swift ε₀만 측정으로 정했다(O-28). Voce·Swift–Voce·테이블 모델의 선언은 모드 B G2 픽스처를 만든 뒤 정한다 | 가정 |
| P-16 | (1.7) `lsq` 차분 물리 하한 1%는 implicit 수렴 허용오차·접촉 잡음보다 크다는 가정. 실제 솔버 잡음 크기는 G3-14(LS-DYNA 가상 시험 역식별)에서 확인하고 옵션으로 조정 | 가정 |
| P-17 | (1.8) 탄성 운동학은 솔버 단위 선언 하나다(모델 차원·시험 종류별로 다르지 않다고 본다). 연속체 FE는 포아송·마찰·전단을 모두 담으므로 `lsdyna`는 (`poisson`, true, true). 셸·보 요소 레시피처럼 전단 변형을 담지 않는 모델이 생기면 시험(레시피) 단위 선언으로 넓힌다(MINOR) | 가정 |
| P-18 | (1.8) 직접 산정 보정 식(압축 β, 굽힘 Timoshenko)은 TestSpec 소관, 창·회귀·품질·결합은 엔진 소관. 새 시험 종류는 두 선택 메서드만 구현하면 direct 모드에 들어온다(전단은 `quantity = shear_modulus`, testspec.md §11) | 가정 |

## 변경 이력

| 버전 | 날짜 | 변경(추가·기본값 조정만, 기존 필드 의미 불변) |
| --- | --- | --- |
| 1.0 → 1.1 | 2026-11-08 | `EvalOutcome.components` 잔차 키 `residual:{i:07d}` 정식화, 잔차 전달 규약(§4.1) |
| 1.0 → 1.1 | 2026-11-08 | 정체 판정 k·(d+1), elastic 예산 상한 ceil(0.3·N), 단계별 기본 최적화기 lsq·BO 옵션(§4.1) |
| 1.0 → 1.1 | 2026-11-08 | `SolverCapabilities.card_format`, `SolverAdapter.render_card`(§4.2), 계약 S13 |
| 1.0 → 1.1 | 2026-11-08 | MaterialModel 호출 순서 bind→initial_guess→param_space(§4.3), M9 |
| 1.0 → 1.1 | 2026-11-08 | `mat024_table.first_node_strain`(0.002), 계수 비유일 주의(§4.3) |
| 1.0 → 1.1 | 2026-11-08 | `MESH_QUALITY_LOW` 경고(§4.4), G12 |
| 1.0 → 1.1 | 2026-11-08 | TestSpec `load_mode` 클래스 속성(§4.5), T10, 계약 O9 |
| 1.1 → 1.2 | 2026-11-09 | R8·§4.1에 joint 단계(예산 포함·예약, 최적화기 lsq) |
| 1.1 → 1.2 | 2026-11-09 | 정칙화 목적 규약(`EvalOutcome.J` = J + J_reg, `J_data`·`J_reg` 구성요소) |
| 1.1 → 1.2 | 2026-11-09 | MaterialModel `resolved_options()`·`regularization_residuals()`, 옵션 `smoothing_weight`·`max_strain_auto` 문서화, 계약 M10 |
| 1.2 → 1.3 | 2026-11-09 | 내용 변경 없음(버전 번호만 1.3) |
| 1.3 → 1.4 | 2026-11-30 | 플러그인 표 2차 구현 열, `NeutralMaterial.family`·`blocks`(예약, 기본값 = 1.3 의미), `MaterialCapabilities.family`, §4.3.1 비-J2 재료군 예약 |
| 1.3 → 1.4 | 2026-11-30 | R9 μ 첫 사용, R10 비재료 변수 공유, R11 모드 B 탄소성, R12 `friction_check`, §4.1 friction_check 예산 예약 |
| 1.3 → 1.4 | 2026-11-30 | `SolverCapabilities.model_dimensions`·`material_families`, 축대칭 섹션·대칭 배율·`nodout_radial_max` 반환 규칙, §4.2.1 `surrogate_compression` |
| 1.3 → 1.4 | 2026-11-30 | `ReferencePointRequest.kind`, 압축 치수 키, `MeshOptions` `quad4_axisym`·`eighth`·`axisym`·`sym_z0`·`axis`, `MeshResult.model_dimension`·`load_axis`, §4.4.1 압축 메셔 |
| 1.3 → 1.4 | 2026-11-30 | `RunRecord.specimen_meta`, `TestData` strain 축·압축계·신율계, TestSpec `geometry_dimensions`·`resolve_geometry_kind`·`reference_points(test_input)`·`engine_params` 선택 키, flow 힌트 |
| 1.3 → 1.4 | 2026-11-30 | 계약 테스트 S14–S17, M11–M12, G13–G17, T11–T17, 가정 P-11–P-14 |
| 1.3 → 1.4 | 2026-11-30 | (재검토 반영) `Extracted.field_percentile`·`OutputRequest.field_percentile`, `solver.lsdyna.batch_env`, Windows `batch_command` 예 정정, O-범위 갱신 |
| 1.3 → 1.4 | 2026-11-30 | (검토 반영) 대칭 배율 출처 = 메시 symmetry(stp → 1), `param_targets` `sim:compliance`, R9 compliance, `field_percentile`, O-27 오기 수정, 계약 S18·T18 |
| 1.4 → 1.5 | 2026-11-30 | 배포 개정(deploy.md §1.9–§1.13: 릴리스 패키지 zip·`update.bat`·`rollback.bat`·`dev_update.bat`). 이 문서는 버전 값만 바뀜 |
| 1.5 → 1.6 | 2026-11-30 | §4.3 `max_strain_auto` 식을 구현과 일치(table: max(eps_p_max0 + sigma_y0/E0, 2·first_node_strain), 설정 0.2는 상한 아님 / coeff: 1.2배까지 늘림 / 굽힘 값 불변), 1.2 문서 min 식과 1.4 주의 모순 해소 |
| 1.5 → 1.6 | 2026-11-30 | §4.5 TestSpec 생성 옵션 `test_input`(엔진 주입 키 표), `TestData.meta`의 `x_limit_m`·`sign_flipped` 명시(1.4 구현 동작을 계약에 올림), 계약 M10에 s_ref = σ_y/ε₁(testspec.md §8.3)·auto 식 |
| 1.6 → 1.7 | 2026-12-01 | §4.1 `StopSignal.detail`(기본 ""), 선택 메서드 `Optimizer.diagnostics()`, `EvalOutcome.components["fallback_used"]`, 선택 목적 Φ 주, **`lsq` 1.1.0**(차분 간격 물리 하한 `fd_step_min_phys_rel` 0.01·`fd_step_max_unit` 0.25, 벌점·폴백 스텐실 격리·반대 방향 재평가·열 고정·스칼라 전환, `fallback_key`, 종료 세부 사유·`degraded`), 계약 O10–O13 |
| 1.6 → 1.7 | 2026-12-01 | §4.2 라이선스 대기 분류(`solver.lsdyna.license_wait_patterns`, 계약 S19), §4.3 `MaterialCapabilities.plastic_phase1_fixed`(기본 `()`, 계약 M13), §4.5 `RunRecord.specimen_meta.curve_source`, P-15·P-16. 기존 필드 의미 불변, 새 필드는 기본값이 1.6 동작 |
| 1.6 → 1.7 | 2026-12-01 | (조정 반영) §4.1 `components["fallback_used"]`는 0/1·최적화기 전달 전용(결과·이력 스키마에 싣지 않음) 명시. `lsq` 오염 판정을 「폴백이면 오염」에서 **「폴백 여부가 중심점과 다르면 오염」**으로 확정(implicit이 항상 실패하는 덱에서 매 반복 스칼라 모드로 도는 문제 해소), 시험점 예외(폴백 중심 → implicit 시험점 채택 가능), `diagnostics().fallback_center_iterations`, 계약 O12 전부 폴백·혼합 항목. 폴백이 없는 응답에서는 ask 수열이 바뀌지 않는다 — `lsq` 1.1.0이 릴리스 태그 전이므로 1.1.0 정의에 포함한다(태그 뒤라면 1.2.0) |
| 1.6 → 1.7 | 2026-12-02 | (Verifier 검토 반영) §4.2 라이선스 대기 분류 조건 (c) `solver.lsdyna.license_acquired_patterns`(획득 문구가 있으면 대기 아님, 계약 S19 확장), §4.5 `RunRecord.specimen_meta`의 `curve_fetch`·`source_fallback`(MatNexus `/source` 직접 조회, api.md §4.5.2 — 기록 전용) |
| 1.6 → 1.7 | 2026-12-02 | (2차 Verifier 검토 반영, 통합 브랜치 `integ/review-fixes` `lsq` 1.1.0과 일치) §4.1 `lsq` 표: **고정 열이 있는 반복** 행 신설 — 수렴 선언·`small_steps` 집계 금지, 정체 집계, 같은 중심에서 고정 변수만 간격 1/2(하한 1/16)로 재측정·나머지 열 재사용, 고정이 풀리면 반경·감쇠 초기화, 옵션 `frozen_max_stalls`(8) 초과 시 detail `frozen`(reason `exhausted`), 목적 0 예외. `StopSignal.detail`에 `frozen`·사유별 reason 명시, `diagnostics()`에 `frozen_stalls`와 `state()["impl"]` 이름 대응, `degraded` 조건 (i)–(iii) 재정의. **시험점 채택을 1.0.0과 같게**(방식 무관, 벌점만 거절 — 「implicit 중심은 폴백 시험점 거절」 삭제, 메인 결정 12-02: 폴백 영역 안 최적점 회귀), 오염 격리는 야코비안 전용·열 재사용은 같은 방식만, `fallback_used` = 평가 단위 OR, 반대 방향 재평가 생략 조건(제약 보정), `detail` ↔ 엔진 로그 `stop_reason` 대응. `lsq` 옵션 전체 목록·레지스트리 기본값(`frozen_max_stalls` 8 포함). 계약 O12 `frozen_stalls`·방식 무관 채택·폴백 영역 최적점, O13 고정 열 항목 (a)–(e) |
| 1.6 → 1.7 | 2026-12-02 | (3차 Verifier 검토·메인 결정 반영, 통합 브랜치 `4ae9c73` 이후 `lsq`와 대조) §4.1 `OPTIMIZER_STOP_DEGRADED` 조건에 「단계가 `converged`로 끝났고」, 「시험점」: 벌점 시험점 거절은 중심이 벌점이 아닐 때만(벌점 중심은 J 비교 — 벌점 영역 탈출)·`rejected_trials`는 그때 묶음마다, 「스텐실 격리」: 중심 방식 전환 시 간격 배율 전부 1·전체 열 재측정(`center_switches`), `diagnostics()`에 `center_switches`·`fallback_center_iterations` 정의(`iterations`와 +1 이내), 로그 키 `opt_stop`(엔진 종료는 `none`), 계약 O12 정리 |
| 1.6 → 1.7 | 2026-12-02 | (사용자 결정 — 통합 Verifier 3차) **`lsq` 1.1.0에서 explicit 폴백 격리 제거**: 오염 = 벌점 평가만, 폴백 평가는 1.0.0처럼 다른 평가와 똑같이 쓴다. 삭제: `EvalOutcome.components["fallback_used"]` 규약, `core.types.FALLBACK_COMPONENT_KEY`, `lsq` 옵션 `fallback_key`, 중심 방식 추적·전환 시 전체 재측정, `diagnostics()`의 `center_switches`·`fallback_center_iterations`, 계약 O12의 폴백 항목(전부 폴백·혼합·폴백 영역 최적점 → 「폴백 평가가 섞여도 1.0.0과 같은 ask 수열」). 유지: 차분 간격 물리 하한, 벌점 스텐실 격리·고정 열 보호·`frozen`, 시험점 채택(벌점 거절은 중심이 벌점이 아닐 때만). 엔진 로그 `opt_stop` 겹침 규칙(최적화기 정지 우선)과 `reason_detail`·`OPTIMIZER_STOP_DEGRADED` 대응 |
| 1.6 → 1.7 | 2026-12-03 | 12-03 메인 결정: degraded는 종료 시점 상태로 판정 — §4.1 `diagnostics()` 행 `degraded` 조건을 (i) `frozen`, (ii) 끝날 때 마지막 반복이 스칼라 전환이거나 마지막 야코비안에 고정 열(단 `zero_objective`는 `false`)로 바꾸고, 누적 카운터 조건(12-02 (ii) 「반경 붕괴·시험점 없음 + 벌점 카운터」)을 삭제(벌점 평가 뒤 회복해 수렴한 단계의 경고 과잉 해소). 계약 O12·O13 문구 |
| 1.7 → 1.8 | 2026-12-02 | 탄성 직접 산정(사용자 결정 2026-12-02 D1–D5, testspec.md §8.9): §4.2 `ElasticKinematics`·`SolverCapabilities.elastic_kinematics`(기본 None — 1.7 플러그인은 그대로 로드되고 direct 불가 → femu), 선언(`lsdyna` (`poisson`, true, true), 대리모델 (`incompressible`, false, false)), §4.2.1 선언, §3 R8·§4.1 예산 주(direct 모드 elastic 상한 없음), §4.5.1 TestSpec 선택 메서드 `elastic_support`·`elastic_conversion`과 `ElasticInput`·`ElasticConversion`(전단 `shear_modulus` 예약), 계약 S20·T19–T21, P-17·P-18. 기존 필드 의미 불변 |
| 1.7 → 1.8 | 2026-12-02 | (사용자 결정 F1·F3 반영) §3 R13 모듈러스 종류별 E(엔진이 시험 케이스마다 자기 종류 E로 `NeutralMaterial.elastic`을 바꿈, θ 이름 `"{slot}.E.{k}"`, 소성·비재료 공유, 카드 종류별), §4.5.1 TestSpec 선택 속성 `modulus_kind`(`flexural`·`compressive`, 예약 `tensile`), 계약 T21 갱신 |
| 1.7 → 1.8 | 2026-12-03 | (재기준) 1.7 확정본(main `dc5ba33` — 12-03 개정: `lsq` degraded 종료 시점 판정, n_e = max(`output_elastic_min_steps`, 4·`toe_fit_min_points`)·기본 20, joint 예약 참고 수치 정정, O-48 판정 결과)과 병합. 1.8 규칙·기본값 불변. §4.1 `StopSignal.detail` 행 「겹침」: 최적화기 정지가 예산 소진뿐 아니라 정체·시간 종료와 겹쳐도(단계 종료 직후 `suggest_stop().stop` 참) 최적화기 정지 우선 — `opt_stop`·`reason_detail`은 최적화기 값, `OPTIMIZER_STOP_DEGRADED` 판정 대상, `per_stage.reason`은 엔진 사유(1.7 독립 Verifier 비차단 권고 ①, 1.7 구현 `engine/run.py` 판정과 같음), `none`의 뜻 정정. 표 안 파이프 문자(\|) 이스케이프 정정(§4.1 차분 간격 행·G7 행 — 표 깨짐, 내용 불변) |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 K1) §4.1 단계별 예산: 결합된 μ 식별 압축의 plastic 2회차(새 최적화기 인스턴스·같은 초기점·남은 평가 상한·생략 조건, testspec.md §8.9.9 순위 2). 인터페이스 변경 없음 |
