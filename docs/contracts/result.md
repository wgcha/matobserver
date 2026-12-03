schema_version: 1.8 · 상태: 초안(MINOR 1.8 — 슬롯 `cards[]`(모듈러스 종류별 카드, `card_blocks` = 주 카드), `metadata.elastic`(모듈러스 종류·출처별 값·창·보정·품질), `termination.per_stage.elastic_direct`, 경고 5종(결합 μ 식별 정확도 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE` 포함), (μ 입력 기본) 압축 `friction.source` 권장값·경고 `FRICTION_RECOMMENDED_USED`. 1.7 항목은 그대로) · 2026-12-02 · 2026-12-03 1.7 확정본(main `dc5ba33`, 12-03 개정·구현 해석 포함) 위로 재기준

# 결과 스키마 계약

근거: plan.md 「개요·목표」(솔버 중립 산출물·메타데이터), 「재료 슬롯과 멀티스케일 등가화」, 「방법론」(Verifier 왕복·외삽 표시), 「시험 데이터 입력: MatNexus 어휘 채택」(카드 블록 어휘·ADR 0026), decisions.md(1차 산출물 솔버 중립, LS-DYNA 카드 2차 산출물, artifact_id).

(1.4) 2차 압축 추가분: 슬롯 `material_family`, 시험별 `friction`·`window.x_toe_fit_hi`·압축 형상, 스칼라 잔차, `termination.per_stage.friction_check`, 등가화 구성의 압축 필드, 경고·가정 코드, MatNexus v1.352 매핑(§7.1). 기존 필드 의미는 바꾸지 않는다.

(1.6) 추가분: 시험별 `window.x_toe_window_m`(§4.1), 경고 `ALIGN_TOE_WINDOW_CAPPED`(§4.10). 기존 필드 의미는 바꾸지 않는다.

(1.8) 추가분(탄성 직접 산정, [testspec.md §8.9](testspec.md)): 슬롯 `cards[]` — 모듈러스 종류별 카드(사용자 결정 F3, §2), `metadata.elastic`(모듈러스 종류·출처별, §4.14), `termination.per_stage.elastic_direct`·direct 모드 단계 키 규칙·`e_by_stage[].kind`(§4.8), 경고 `ELASTIC_DIRECT_IMPRECISE`·`ELASTIC_WINDOW_NONLINEAR`·`ELASTIC_DIRECT_FALLBACK`·`ELASTIC_FRICTION_CORRECTED`·`ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE`(§4.10), artifact `modulus_kind`(§6), `traceability.matnexus.elastic_results`(§4.11). (μ 입력 기본, 2026-12-03) `metadata.tests[].friction`의 `source` 새 값 `recommended_<c>`·새 키 `material_class`·`class_source`(μ를 쓰는 시험에 항상 — 해당 없으면 null)·`family`(유도했을 때만)(§4.1), 경고 `FRICTION_RECOMMENDED_USED`(§4.10). 기존 필드 의미는 바꾸지 않는다. direct 모드 결과에는 `per_stage.elastic`·`J_stage.elastic` 키가 없다(단계가 돌지 않았으므로 — 1.4 `friction_check` 키와 같은 규칙, api.md §9 (1.8) 호환 주의).

`GET /v1/calibrations/{job_id}/result`(api.md E6)의 본문이다. 결과는 `succeeded` 시점에 JobStore에 확정 저장되고 이후 바뀌지 않는다. 수치는 모두 SI.

## 1. 최상위

```json
{
  "schema_version": "1.0",
  "job_id": "cal_01JC...",
  "status": "succeeded",
  "created_at": "...", "finished_at": "...",
  "units": {"length": "m", "force": "N", "stress": "Pa", "strain": "1", "density": "kg/m^3", "time": "s", "compliance": "m/N"},
  "slots": [ /* §2 SlotResult */ ],
  "metadata": { /* §4 */ },
  "artifacts": [ /* §6 ArtifactRef */ ]
}
```

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| `schema_version` | string | 예 | 결과 생성 당시 버전(재작성 안 함) |
| `job_id` | string | 예 | |
| `status` | `"succeeded"` | 예 | 결과는 성공 잡만 |
| `units` | object | 예 | 고정값(SI). 소비자 확인용 |
| `slots` | `SlotResult[]` | 예 | 요청 슬롯 순서 그대로, fixed 슬롯 포함 |
| `metadata` | object | 예 | §4 |
| `artifacts` | `ArtifactRef[]` | 예 | §6 |

## 2. `SlotResult`

```json
{
  "slot": "body",
  "role": "identify",
  "member_position": null,
  "material_model": {"name": "mat024_table", "version": "1.0.0", "options": {"table_nodes": 8, "max_strain": 0.083, "max_strain_auto": true, "first_node_strain": 0.002, "smoothing_weight": 0.01}},
  "regularization": {"kind": "adjacent_slope", "weight": 0.01, "J_reg": 0.0007},
  "card_blocks": {
    "elastic": {"youngs_modulus": 2.31e9, "poisson_ratio": 0.38, "density": 1200.0},
    "table": [{"plastic_strain": 0.0, "true_stress": 4.10e7}, {"plastic_strain": 0.005, "true_stress": 4.52e7}],
    "rate_table": null
  },
  "identified_params": {
    "E":       {"value": 2.31e9, "unit": "Pa", "stage": "elastic", "lower": 2.0e8, "upper": 2.0e10, "initial": 2.05e9, "at_bound": false},
    "sigma_y": {"value": 4.10e7, "unit": "Pa", "stage": "plastic", "lower": 1.2e7, "upper": 1.2e8, "initial": 3.9e7, "at_bound": false}
  },
  "fixed_params": {"poisson_ratio": {"value": 0.38, "source": "request.reference"}, "density": {"value": 1200.0, "source": "request.reference"}},
  "valid_range": {"max_plastic_strain": 0.083, "source": "field_max", "test_keys": ["t1"]},
  "extrapolation": {"method": "last_slope", "beyond_plastic_strain": 0.083, "rows_extrapolated_from_index": 9},
  "hardening": {"law": null, "coefficients": null},
  "derived": {"lsdyna_keyword": "MAT_024"},
  "material_family": "j2_plasticity"
}
```

| 필드 | 타입 | 단위 | 설명 |
| --- | --- | --- | --- |
| `slot` | string | — | 매니페스트·요청 슬롯 이름 |
| `role` | `identify` \| `fixed` | — | |
| `member_position` | int \| null | — | 요청값(ADR 0026 대응) |
| `material_model` | `{name, version, options}` | — | 레지스트리 이름·버전·**해석된 옵션**(1.2: `resolved_options()` — 자동 결정 max_strain·smoothing_weight 등 실제 적용값). `input_hash` 계산에 포함 |
| `regularization` | `{kind, weight, J_reg}` \| null | — | (1.2) 정칙화 종류(`adjacent_slope`)·적용 가중·최종 θ의 J_reg. 정칙화 없는 모델이면 null. `residuals.J`에는 포함되지 않음 |
| `card_blocks` | object | SI | **솔버 중립 1차 산출물**. MatNexus 카드 블록 어휘(§3) |
| `identified_params` | `{param: ParamResult}` | SI | identify 슬롯의 식별 변수. fixed 슬롯은 `{}` |
| `fixed_params` | `{name: {value, source}}` | SI | 식별하지 않은 입력값(ν, ρ, `fixed_value`로 고정한 변수). `source`: `request.reference` \| `request.params` \| `config.default` |
| `valid_range` | object \| null | 1 | 유효 범위 = 최적점 해석에서 이 슬롯 요소가 도달한 최대 유효소성변형률(추출기 `field_max`). 탄성 전용이면 null. (1.4) 압축 시험 기여분은 min(field_max, 체적 가중 p90 εp)([testspec.md §13.13](testspec.md)), 그쪽이 정하면 `source = "field_percentile"` |
| `extrapolation` | object \| null | — | §3.2 |
| `hardening` | `{law, coefficients}` | SI | 계수 모드면 `law`(`swift`\|`voce`\|`swift_voce`)와 계수, 테이블 모드면 null. (1.1) 계수는 강상관으로 비유일할 수 있어 참고값이며, **판정·불확도·MatNexus 반입은 `card_blocks.table` 기준** |
| `derived.lsdyna_keyword` | string | — | 2차 산출물 카드 키워드(`MAT_001`\|`MAT_024`) |
| `material_family` | string | — | (1.4) MaterialModel 재료군([plugins.md §4.3.1](plugins.md)). 1.4는 항상 `j2_plasticity`. 비-J2 family가 열리면 `card_blocks`에 그 family의 MatNexus 블록 키가 추가된다(j2 키 집합 불변) |
| `cards` | `CardResult[]` | SI | (1.8) **모듈러스 종류별 카드**(아래). 모든 슬롯에 있다 — fixed 슬롯과 카드가 하나인 잡은 원소 1개(= `card_blocks`) |

(1.8) **`CardResult` — 모듈러스 종류별 카드**(사용자 결정 2026-12-02 F3, [testspec.md §8.9.10](testspec.md)):

```json
{"kind": "flexural", "kinds": ["flexural"], "test_keys": ["t1"], "primary": true, "e_source": "direct",
 "card_blocks": {"elastic": {"youngs_modulus": 2.31e9, "poisson_ratio": 0.38, "density": 1200.0}, "table": [...], "rate_table": null}}
```

| 필드 | 규칙 |
| --- | --- |
| 개수·순서 | direct 모드에서 잡의 모듈러스 종류가 둘 이상이면 종류마다 1개(요청 `tests[]`에서 그 종류가 처음 나오는 순서). 종류가 하나(단일 시험 포함)이거나 모든 종류가 같은 E를 쓰는 잡(`femu`, 모드 B, `params.E.fixed_value`)은 **1개**(1.7과 같은 카드) |
| `kind` / `kinds` | 이 카드의 모듈러스 종류(`flexural` \| `compressive` \| 예약 `tensile`) / 이 카드를 쓰는 종류 전부(카드 1개로 모든 종류를 덮으면 여러 개) |
| `test_keys` | 이 카드 E를 정한 시험(그 종류의 시험) |
| `primary` | 주 카드 = 요청의 **첫 시험** 종류의 카드. 정확히 1개 true |
| `e_source` | `metadata.elastic.moduli.<kind>.used_source`와 같음 |
| `card_blocks` | §3 형식. **소성 테이블(`table`)·계수(`hardening`)·ν·ρ는 모든 카드가 같고**(비트 동일) `elastic.youngs_modulus`만 그 종류의 최종 E |
| 1.7 호환 | 1.7 필드 `card_blocks`·`derived`·`hardening`·`identified_params.E`는 **주 카드** 값이다. 1.7 소비자는 단일 카드로 읽으면 된다 — 단일 시험 잡은 1.7과 같은 값, 다중 종류 잡은 첫 시험 종류의 카드 |
| 산출물 | 카드마다 artifact `card_lsdyna`·`card_blocks_json`(§6 `modulus_kind`), 주 카드 artifact가 목록에서 먼저. 왕복 검사(§4.9)는 소성 테이블이 같으므로 주 카드로 1회 |

`ParamResult`: `{value, unit, stage, lower, upper, initial, at_bound}`. `at_bound` = 값이 경계에서 정규화 거리 `result.at_bound_tol`(0.01) 이내 → 경고 `PARAM_AT_BOUND`.

## 3. `card_blocks` — MatNexus 카드 블록 어휘

`NeutralMaterial.to_card_blocks()`([plugins.md §1](plugins.md)) 출력과 동일. (1.8) 종류별 카드(§2 `cards[]`)도 원소마다 같은 형식이다 — 엔진이 결과 NeutralMaterial의 `elastic.youngs_modulus`만 종류별 E로 바꿔 `to_card_blocks()`를 부른다(키 집합 불변, MatNexus 카드 블록 어휘 그대로).

| 블록 | 키 | 단위 | 1차 | MatNexus 대응 |
| --- | --- | --- | --- | --- |
| `elastic` | `youngs_modulus` | Pa | 예 | `Need("elastic", values=("youngs_modulus", ...))` (MatNexus 카드 내보내기 *MAT_001/*MAT_024) |
| | `poisson_ratio` | 1 | 예(입력 기록) | 같음 |
| | `density` | kg/m³ | 예(입력 기록, 없으면 기본값+경고) | 같음(dyna 렌더러는 RO 필수) |
| `table` | 행 `{plastic_strain, true_stress}` | 1, Pa | 탄소성 슬롯 | `deck.pairs("table", "plastic_strain", "true_stress")` |
| `rate_table` | `{values: {model, cs_d, cs_p, rate_count, ...}, rows: [{strain_rate, plastic_strain, true_stress}]}` | 1/s, 1, Pa | null(n차) | MatNexus `rate_table` 블록: `deck.values("rate_table")`(model·cs_d·cs_p·rate_count) + `deck.rows("rate_table")`(`rate_curves()`) |

MatNexus `elastic` 블록은 온도별 행을 가질 수 있으나 이 SW는 온도 무관이므로 단일 값 객체로 낸다(MatNexus의 1행과 같은 뜻).

### 3.1 테이블 생성 규칙

| 모드 | 규칙 |
| --- | --- |
| `mat024_table` | 노드 그대로(εp=0 포함 m+1행) |
| `mat024_coeff` | 경화식을 εp ∈ [0, εp_valid]에서 `result.table_points`(50)점 샘플(첫 점 0, 간격 `result.table_spacing`=`geometric`, 첫 간격 `result.table_first_step`=1e-4) |
| 공통 | NeutralMaterial 불변식 만족(첫 행 εp=0, 변형률 엄격 증가, 응력 비감소, ≥2행) |
| 탄성 전용(`mat001`) | `table: null` |

### 3.2 유효 범위와 외삽

| 항목 | 규칙 |
| --- | --- |
| 유효 범위 | εp_valid = `valid_range.max_plastic_strain`. 여러 시험이면 시험별 최대값 중 최대(`test_keys`에 기여 시험) |
| 범위 밖 행 | `result.extrapolate_to_strain`(기본 null)이 εp_valid보다 크면 그 변형률까지 행을 추가하고 `extrapolation.rows_extrapolated_from_index`에 첫 외삽 행 인덱스를 적는다. null이면 행 추가 없음 |
| 외삽 방식 | `extrapolation.method`: `last_slope`(마지막 기울기 유지, 행 추가 없을 때는 솔버 기본 동작과 같음) \| `hardening_law`(계수 모드에서 경화식 연장). 설정 `result.extrapolation_method`(기본 `last_slope`, 계수 모드면 `hardening_law` 허용) |
| 테이블 모드 노드가 εp_valid 밖 | 그 노드는 외삽으로 표시(식별 근거 약함), 경고 `TABLE_NODES_BEYOND_VALID_RANGE` |

## 4. `metadata`

| 키 | 타입 | 설명 |
| --- | --- | --- |
| `test_types` | string[] | 식별에 쓴 TestSpec 키(`["bending"]`) |
| `matnexus_test_type_keys` | string[] | `["flexural"]` |
| `tests` | `TestSummary[]` | §4.1 |
| `assumptions` | `Assumption[]` | §4.2 |
| `residuals` | object | §4.3 |
| `uncertainty` | object | §4.4 |
| `identifiability` | object | §4.5 |
| `compliance` | `ComplianceInfo[]` | §4.6 (시험별) |
| `equivalence` | object | §4.7 |
| `termination` | object | §4.8 |
| `roundtrip` | object | §4.9 |
| `warnings` | `Warning[]` | §4.10 |
| `traceability` | object | §4.11 (`input_hash`는 슬롯 해석된 옵션을 포함, 1.2) |
| `explicit_check` | object | §4.12 (옵션 검사, 꺼져 있으면 `{"enabled": false}`) |
| `rate` | object | §4.13 기준 변형률속도·속도 의존 여부 |
| `elastic` | object | (1.8) §4.14 탄성 E의 방법, 모듈러스 종류·출처별 값(직접 산정·MatNexus 채택·사용자 지정·FE), 창·보정·품질 |

### 4.1 `TestSummary`

```json
{"test_key": "t1", "test_type": "bending", "recipe_ref": "flex3p-d790-utm01@3",
 "recipe_params": {"span": 0.064, "r_ind": 0.005, "r_sup": 0.005, "fric": 0.1},
 "geometry": {"kind": "box", "dimensions": {"width": 0.0101, "thickness": 0.0040, "total_length": 0.080}},
 "displacement_channel": "displacement",
 "runs": [{"run_id": "6f1c...", "specimen_id": "a2b...", "case_id": "t1-c1", "source_sha256": "...", "conditions": {"temperature": 296.15, "test_speed": 3.3e-5}}],
 "cases": [{"case_id": "t1-c1", "run_ids": ["6f1c..."], "element_count": 12800, "symmetry": "quarter"}],
 "window": {"axis": "displacement", "x_min": 0.0, "x_max": 0.0061, "x_elastic_end": 0.0012},
 "identified_params": {},
 "weight": 1.0}
```

`identified_params`: 비재료 식별 변수([plugins.md §3 R9](plugins.md), 키는 `_test.{test_key}.` 뒤 이름, 값은 §2 `ParamResult`). 1차 bending은 항상 `{}`. 2차 압축의 `mu` 등이 여기에 온다.

(1.4) 압축 시험 예(추가 필드만):

```json
{"test_key": "t2", "test_type": "compression", "recipe_ref": "cmp-platens-axisym@1",
 "recipe_params": {"fric": 0.12},
 "geometry": {"kind": "cylinder", "kind_requested": "auto", "dimensions": {"height": 0.012, "diameter": 0.008}},
 "displacement_channel": "displacement",
 "window": {"axis": "displacement", "x_min": 0.0, "x_max": 0.0048, "x_elastic_end": 0.00011, "x_toe_fit_hi": 0.00009, "x_toe_window_m": 0.000012,
            "x_final": {"6f1c...": 0.0048}, "cut_by": "data_end"},
 "identified_params": {"mu": {"value": 0.12, "unit": "1", "stage": "plastic", "lower": 0.0, "upper": 0.5, "initial": 0.1, "at_bound": false}},
 "friction": {"mode": "identify", "value": 0.12, "source": "identified", "share_with": null,
              "check": {"mu_values": [0.0, 0.3], "d_force": 0.043, "d_barrel": 0.31, "noise_level": 0.0042, "tol": 0.0126, "decision": "identify", "reason": null}},
 "scalars": {"barrel_diameter": {"runs_with_value": 3, "runs_total": 3}},
 "sign_flipped": {"6f1c...": {"force": true, "x": true}},
 "dimension_sources": {"6f1c...": {"height": "run", "diameter": "measured"}},
 "region_weights_applied": {"elastic": 0.0, "plastic": 1.0, "source": "auto_uncalibrated_compression"},
 "weight": 1.0}
```

| 필드(1.4) | 규칙 |
| --- | --- |
| `geometry.kind_requested` | 요청 kind(`auto`였으면 `auto`). `kind`는 확정값 |
| `geometry.dimensions` | `TestSpec.geometry_dimensions()` 결과(케이스 평균 전 run 공통 키, 1.3 굽힘은 기존 키 그대로) |
| `displacement_channel` | `displacement` \| `deflection` \| `strain`(1.4) |
| `window.x_toe_fit_hi` | `toe_method = max_slope`일 때 맞춤 구간 끝(아니면 null). run이 여럿이면 run 평균 |
| `window.x_toe_window_m` | (1.6) `toe_method = max_slope`일 때 시험측 창 폭 w [m]([testspec.md §5.2](testspec.md) 「창 폭」, 아니면 null). run이 여럿이면 run 평균 |
| `window.x_toe_search_hi` | (1.7) `toe_method = max_slope`일 때 시험측 최종 탐색 영역 끝 x_srch [m](원점 이동 후 좌표, [testspec.md §5.2](testspec.md) 「맞춤 구간 직선성 검사와 탐색 영역 축소」). 축소가 없으면 x_half − x₀. 아니면 null. run 평균 |
| `window.toe_search_reductions` | (1.7) 탐색 영역 축소 횟수(run 최대, 0 = 1.6과 같은 맞춤). `max_slope`가 아니면 null |
| `window.noise_ratio` | (1.7) 잡음 백색성 비 R([testspec.md §5.4](testspec.md), run 평균, 계산 못 한 run 제외·전부 없으면 null). > `alignment.noise_ratio_max`(1.5)이면 축약 곡선으로 보고 σ̂를 보정했다는 뜻 |
| `runs[].curve_source` | (1.7) `original` \| `downsampled` \| null(요청·MatNexus 조회 경로가 표기한 값, api.md §4.5·§4.5.1) |
| `runs[].curve_fetch` | (1.7) MatNexus run을 받은 경로 `source`(원본 파일, api.md §4.5.2) \| `curve`(`/curve`). inline run은 null |
| `cases[].output_steps` | (1.7) 그 케이스의 해석 출력 스텝 수 = mo_tend/dt_out 반올림([testspec.md §5.3](testspec.md)). implicit 최대 증분이 이 간격이므로 implicit 스텝 수의 하한 |
| `window.x_final` | 배럴링 응답이 활성일 때 run별 x_final(아니면 null) |
| `window.cut_by` | X_u를 정한 규칙: `data_end` \| `failure` \| `user_window` \| `max_nominal_strain` |
| `identified_params.compliance` | (C 식별 옵션) 식별한 C [m/N]([testspec.md §13.5.1](testspec.md)) |
| `friction` | μ를 쓰는 시험만(굽힘은 null). `mode`: `identify` \| `fixed` \| `shared`. `source`: `identified` \| `fixed_request`(사용자 입력 μ — 1.7 재현 설정 `friction_default: identify`에서 값 없는 `fixed`는 1.7처럼 레시피 `fric` 값, api.md §4.6) \| `fixed_insensitive`(민감도 체크로 고정) \| `fixed_elastic_only` \| `shared` \| (1.8) `recommended_polymer` \| `recommended_metal` \| `recommended_elastomer`(요청에 μ가 없어 재료 종류별 권장값을 씀 — [testspec.md §13.5](testspec.md), 경고 `FRICTION_RECOMMENDED_USED`). (1.8) `material_class`(권장값을 고른 재료 종류, 그 밖에는 null)·`class_source`(`request` \| `matnexus_family`, 그 밖에는 null)·`family`(MatNexus 재료군 라벨, 유도했을 때만). 1.8 압축 기본은 `mode = fixed`(μ 입력, 사용자 결정 2026-12-03) — `identified`는 요청이 `mode = identify`를 준 선택 기능 잡에서만 나온다. `check`: [testspec.md §8.4](testspec.md) 기록(`noise_level` ν_t, `tol` τ_t 포함, 체크 안 했으면 null) |
| `scalars` | 스칼라 응답별 입력 run 수 |
| `sign_flipped` | run별 부호 정규화 여부([testspec.md §13.3](testspec.md)) |
| `dimension_sources` | run별 치수 키 → 출처(MatNexus `source` 값: `run`·`measured`·`nominal` 등, 요청 값은 `request`). 압축은 `material` 출처를 쓰지 않는다([testspec.md §13.1](testspec.md)). 굽힘(`specimen` 출처)은 `measured`·`nominal` |
| `region_weights_applied` | 이 시험에 실제 적용한 구간 가중과 출처(`request` \| `default` \| `auto_uncalibrated_compression`, [testspec.md §8.5](testspec.md)) |

### 4.2 `Assumption`

`{code, text}`. 항상 포함: `J2_ISOTROPIC_HARDENING`(J2 등방경화), `RATE_INDEPENDENT`(속도 무관 — 근거 값은 `metadata.rate.reference_strain_rate_1_s`, §4.13), `TEMPERATURE_INDEPENDENT`, `POISSON_RATIO_INPUT`(ν 입력값), `NO_DAMAGE`(파단·손상 미포함). 조건부: `ISOTROPIC_EQUIVALENT`(모드 A, 등가 등방성), `RIGID_JIG`(지그 강체), `COMPLIANCE_FROM_RECIPE`, `ELASTIC_ONLY`(취성 재료 E만), `FRICTION_FIXED`. (1.4) `FRICTION_COULOMB`(압축: 압판 마찰을 Coulomb 상수 μ로 모델링), `FRICTION_IDENTIFIED`(μ를 식별함), `AXISYMMETRIC_MODEL`(축대칭 2D 해석 — 시편·하중이 축대칭이라는 가정), `SYMMETRY_EIGHTH`(1/8 대칭 — 상·하 압판 마찰 동일 가정), `BARREL_AFTER_UNLOAD`(배럴링 지름은 제하 후 측정값을 최종 변위 해석값과 비교, 탄성 회복 무시).

### 4.3 `residuals`

```json
{
  "J": 0.0412,
  "J_stage": {"elastic": 0.0081, "plastic": 0.0412},
  "per_test": [{"test_key": "t1", "J_t": 0.0412,
                "per_response": [{"response_key": "force_disp", "J": 0.0412, "elastic": 0.0081, "plastic": 0.0331, "shortfall": 0.0}]}],
  "per_scalar": [],
  "per_run": [{"run_id": "6f1c...", "test_key": "t1", "J": 0.0398, "rmse_N": 3.21, "max_abs_err_N": 9.8,
               "nrmse": 0.021, "shortfall": 0.0}]
}
```

`J`·구간 오차 정의는 [testspec.md §8](testspec.md). (1.8) direct 모드(testspec.md §8.9)는 elastic 단계가 없어 `J_stage`에 `elastic` 키가 없다(최종 `J`·`per_test[].per_response[].elastic`(Ω1 구간 오차)은 그대로 있다). `nrmse` = RMSE / max|F_exp| (전 구간). 잔차 곡선 자체는 artifact `curve_compare`.

(1.4) 스칼라 응답이 있으면 `per_test[].per_response[]` 원소에 `{"response_key": "barrel_diameter", "J": ..., "scalar": ...}`(곡선 키 `elastic`·`plastic`·`shortfall`은 null)가 오고, run별 값은 `per_scalar[]`: `{"run_id", "test_key", "response_key", "s_exp", "s_sim", "s_baseline", "J"}`(SI). 스칼라 응답이 없으면 `per_scalar: []`.

### 4.4 `uncertainty` — 시편별 피팅 통계

```json
{
  "method": "per_specimen_scaling",
  "per_run": [{"run_id": "6f1c...", "specimen_id": "a2b...", "J": 0.0398, "E_scaled": 2.28e9, "sigma_y_scaled": null}],
  "statistics": {"body.E": {"mean": 2.30e9, "stdev": 4.1e7, "cv": 0.018, "n": 5}},
  "notes": []
}
```

| 항목 | 규칙 |
| --- | --- |
| (1.1) 기준 | 탄소성 불확도·비교는 테이블 응력(εp 노드별) 기준. 계수 모드의 계수별 통계는 내지 않는다 |
| `method` | `per_specimen_scaling`(기본) \| `per_specimen_refit`(설정 `uncertainty.per_specimen_refit=true`, run별 재식별 — 예산 `uncertainty.refit_max_evaluations` 별도) \| `none`(run 1개) |
| `E_scaled` | 모드 A: E* · k₀,exp,r / k₀,sim* (run r 시험 기울기 / 최적 해석 기울기, 정렬 3단계 기울기 정의). (1.8) direct 다중 종류 잡은 E* = run r 시험 종류의 최종 E, `statistics` 키는 `"{slot}.E.{k}"`. 모드 B: null + `notes`에 `MODE_B_SCALING_NA` |
| `statistics` | run이 2개 이상일 때 `E_scaled` 표본 평균·표준편차(n−1)·변동계수. 키는 전역 θ 이름 |
| ADR 0026 대응 | `EstimatedProperty.uncertainty = {kind: "stdev", value: stdev, n, method}` (§7) |

### 4.5 `identifiability`

```json
{
  "precheck": {"n_params": {"elastic": 1, "plastic": 9}, "n_configs": 1, "n_points_plastic": 170, "verdict": "ok", "codes": []},
  "post_fit": [
    {"stage": "plastic", "params": ["body.sigma_y", "body.dsig_1"],
     "normalized_sensitivity": {"body.sigma_y": 1.84, "body.dsig_1": 0.42},
     "correlation": [[1.0, -0.71], [-0.71, 1.0]],
     "relative_stdev": {"body.sigma_y": 0.006, "body.dsig_1": 0.08},
     "relative_stdev_is_lower_bound": true,
     "condition_number": 3.2e3,
     "evaluations": 9}
  ],
  "flags": [{"code": "HIGH_CORRELATION", "stage": "plastic", "params": ["body.dsig_7", "body.dsig_8"], "value": 0.97}],
  "recommendations": [{"action": "fix_param", "param": "body.dsig_8", "reason": "HIGH_CORRELATION"}]
}
```

(1.4) μ 변수가 있는 단계의 `post_fit[]` 원소에 `friction: {param, max_abs_corr, vif, r2}`([testspec.md §9.3](testspec.md))가 붙는다(없으면 키 없음).

`relative_stdev`는 격자점 잔차 독립 가정에 따른 **하한 추정**이다(항상 `relative_stdev_is_lower_bound: true`, [testspec.md §9.3](testspec.md)). `verdict`: `ok` | `warn` | `underdetermined`(이 값이면 잡은 생성되지 않으므로 결과에는 `warn` 모드에서만 나타남). 규칙은 [testspec.md §9](testspec.md). `post_fit` 생략 시 `[]`와 경고 `DIAGNOSTICS_SKIPPED`.

### 4.6 `ComplianceInfo` (시험별)

```json
{"test_key": "t1", "displacement_channel": "displacement", "applied": true,
 "value_m_per_n": 1.8e-7, "source": "recipe", "recipe_ref": "flex3p-d790-utm01@3",
 "method": "rigid_block", "calibrated_at": "2026-10-01", "reason": null, "warnings": []}
```

`applied=false`일 때 `reason`: `missing`(C 없음 → 경고 `COMPLIANCE_MISSING` "E 신뢰도 낮음") | `deflectometer` | (1.4) `compressometer` | `extensometer` | `identified`(C 식별 옵션, `value_m_per_n` = 식별값). `warnings`: `COMPLIANCE_INSTRUMENT_MISMATCH`, `COMPLIANCE_NONMONOTONIC`.

### 4.7 `equivalence` — 등가화 구성·하중 모드

```json
{
  "mode": "A",
  "load_mode": "three_point_bending",
  "configurations": [
    {"test_key": "t1", "geometry_kind": "box", "stack_axis": null,
     "regions": [{"region": "specimen", "slot": "body", "part_id": 1, "volume_m3": 3.23e-6}],
     "span_m": 0.064, "orientation": "load_along_thickness"}
  ],
  "note": "등가 물성은 하중 모드·형상에 의존한다"
}
```

(1.4) 압축 구성 원소: `{"test_key", "geometry_kind": "cylinder"|"frustum"|"box"|"layered_box"|"stp", "stack_axis", "regions": [...], "model": "axisym"|"3d", "symmetry": "axisym"|"eighth"|"quarter"|"none", "height_m", "aspect_ratio", "orientation": "load_along_height"}`. `span_m`은 null. `aspect_ratio`는 [testspec.md §13.2](testspec.md) 종횡비 정의.

`load_mode` 값은 TestSpec 클래스 속성 `load_mode`(1.1, plugins.md §4.5)에서 온다. 시험마다 다르면 목록. enum(확장 가능): `three_point_bending`(1차), `four_point_bending`, `uniaxial_compression`(2차), `dynamic_bending`(n차).

### 4.8 `termination`

`{reason, evaluations, evaluations_failed, wall_time_s, per_stage: {elastic: {reason, evaluations, best_eval_index}, plastic: {...}, joint: {..., accepted: bool}}, final_stage, e_by_stage}`. (1.4) `per_stage.friction_check: {evaluations, tests: [test_key...]}`(체크가 없으면 키 없음). (1.2) `final_stage`: `elastic`\|`plastic`\|`joint`. `e_by_stage`: `[{slot, elastic: E₁, plastic: E(=E₁), joint: E₃\|null, rel_change_joint: (E₃−E₁)/E₁}]` (Pa, 1). `reason`: `budget` | `stagnation` | `converged` | `wall_time` (wall_time이면 경고 `WALL_TIME_REACHED`).

(1.8) direct 모드([testspec.md §8.9](testspec.md)): `per_stage.elastic` 키가 없고 `per_stage.elastic_direct = {evaluations, record_eval_index, method: "direct", tests: [test_key...]}`(`evaluations`는 예산에 드는 평가 수로 항상 0, `record_eval_index`는 탄성 전용 잡의 기록 평가 history 번호 — 그 밖에는 null). `e_by_stage[]`는 모듈러스 종류마다 원소 1개(새 필드 `kind`, 1.7·`femu`는 null)이고 `elastic` = E_d,k(직접 산정 값), `plastic` = E_d,k, `joint`·`rel_change_joint`는 그 종류 E가 joint에서 풀렸을 때만 값. `final_stage`는 enum을 늘리지 않는다 — 탄성 전용 direct 잡은 `elastic`(「elastic 단계 또는 탄성 직접 산정」). joint 예약이 없으면 `per_stage.joint` 키도 없고(1.7과 같이 joint를 돌지 않은 잡), `budget_recommended`는 d_e 항 없이 계산한다(testspec.md §8.9.2). (K1) μ 식별 압축이 다른 종류 시험과 결합된 잡에서 plastic 2회차를 돌면(testspec.md §8.9.9 순위 2) `per_stage.plastic`의 평가 수 계열(`evaluations`·`evaluations_failed`·`evaluations_penalized`·`evaluations_fallback`)은 두 회차의 합이고(plastic 2구간의 합 규칙·최상위 `evaluations_failed`와 같은 셈) 그 밖의 `per_stage.plastic` 필드는 2회차 값이다(회차별 기록은 §4.14 `friction_update.passes[]`, `phases` 키는 쓰지 않는다). `femu` 모드는 1.7 그대로.

(1.7) 단계 항목 추가 필드([testspec.md §8.8](testspec.md)) — `reason` 값 집합은 그대로다:

| 필드 | 정의 |
| --- | --- |
| `per_stage.<stage>.reason_detail` | 최적화기가 정지 신호를 냈으면(`reason = converged` — `StopSignal.reason`이 `converged`든 `exhausted`든 1.6처럼 `converged`로 기록 — 또는 엔진이 예산 소진·정체·시간 초과로 끝낸 시점에 최적화기도 정지 신호를 낸 겹침: 최적화기 정지 우선, `reason`은 엔진 사유 `budget`·`stagnation`·`wall_time` 그대로 — plugins.md §4.1 「겹침」) 최적화기 `StopSignal.detail`(lsq 1.1.0 — reason `converged`: `small_steps` \| `radius_collapsed` \| `zero_gradient` \| `all_at_bounds` \| `no_trial_point` \| `zero_objective` \| `no_variables`, reason `exhausted`: `max_iter` \| `frozen`(고정 열 정체가 `frozen_max_stalls` 초과), plugins.md §4.1. 확장 가능 문자열), 그 밖에는 `reason`과 같은 값 |
| `per_stage.<stage>.optimizer_stats` | `Optimizer.diagnostics()` 그대로(없으면 `{}`). lsq 1.1.0: `{iterations, retries, frozen_columns, frozen_stalls, scalar_fallbacks, rejected_trials, final_radius, degraded}` — 정의·`state()["impl"]` 이름 대응·`degraded` 조건(종료 시점 상태로 판정)은 plugins.md §4.1(`iterations` = 채택 단계 수, `frozen_stalls` = 고정 열 정체 횟수 합). plastic 2구간이면 2구간 최적화기의 값(1구간은 `phases[]`의 `reason_detail`만 남는다) |
| `per_stage.<stage>.evaluations_failed`, `evaluations_penalized`, `evaluations_fallback` | 그 단계의 곡선 없는 평가 수, 벌점 평가 수, explicit 폴백을 쓴 평가 수 |
| `per_stage.<stage>.best_objective_sq` | 단계 최적점의 선택 목적 Φ = ‖r‖²([testspec.md §8](testspec.md)). `J`와 다른 값이다(J는 노름의 합, 보고용) |
| `per_stage.plastic.phases` | plastic 2구간([testspec.md §8.7](testspec.md))일 때만: `[{index: 1\|2, fixed_params: ["a.eps0", ...], evaluations, reason, reason_detail, best_eval_index}]`. 단일 구간이면 키 없음 |
| `per_stage.joint.reserved_evaluations` | joint 예약 평가 수(하한 n_it·(d_j + 1)과 plastic 시작 시 클램프를 적용한 값, [testspec.md §8.2](testspec.md). `max_evaluations` 명시값이면 그 값) |
| `budget_recommended` | 권장 최소 예산 N_rec(testspec.md §8.2). `evaluations` 상한보다 크면 경고 `BUDGET_BELOW_RECOMMENDED` |

### 4.9 `roundtrip` — 솔버 중립 테이블 왕복 검사

Verifier 기능을 결과 확정 단계에서 자동 실행: 슬롯별 `card_blocks`로 1요소 단축 덱을 만들어 돌리고 응력–소성변형률이 입력 테이블을 재현하는지 본다.

```json
{"enabled": true, "per_slot": [{"slot": "body", "passed": true, "max_rel_err": 0.0021, "tolerance": 0.01, "artifact_id": "art_..."}]}
```

설정: `verify.roundtrip_enabled`(true), `verify.roundtrip_tol`(0.01), `verify.roundtrip_strain`(εp_valid). 실패해도 잡은 `succeeded`, 경고 `ROUNDTRIP_FAILED`.

### 4.10 `Warning`

`{code, message, test_key?, slot?, run_id?, param?, context?}`. (1.7) `context`: 코드별 부가 정보 객체 — 키와 뜻은 아래 표의 그 코드 행이 정한다(값은 JSON 수·문자열·불리언·null·그 배열). 정의된 키는 빠짐없이 넣고, 소비자는 모르는 키를 무시한다. `test_key`·`run_id`·`slot`·`param`은 최상위 필드이며 `context`에 다시 넣지 않는다. 1.6 이하 코드는 `context`가 없다(시험 B-36·B-38·B-40·O-44가 정의된 키 집합을 대조한다). 잡 생성 응답 `warnings` 원소(api.md §4.7)도 같은 형식이다. 1차 경고 코드: `COMPLIANCE_MISSING`, `COMPLIANCE_INSTRUMENT_MISMATCH`, `COMPLIANCE_NONMONOTONIC`, `DENSITY_DEFAULTED`, `PARAM_AT_BOUND`, `IDENTIFIABILITY_LOW_DATA`, `HIGH_CORRELATION`, `INSENSITIVE_PARAM`, `ILL_CONDITIONED`, `DIAGNOSTICS_SKIPPED`, `TABLE_NODES_BEYOND_VALID_RANGE`, `ROUNDTRIP_FAILED`, `WALL_TIME_REACHED`, `FALLBACK_EXPLICIT_USED`, `KE_RATIO_HIGH`, `BEAM_THEORY_APPROXIMATE`, `MESH_COARSENED`, `SYMMETRY_IGNORED_STP`, `PARAM_OVERRIDES_SPECIMEN`, `RECIPE_WARNINGS`(레시피 검증 경고 승계), `MESH_QUALITY_LOW`(1.1: 메시 품질 임계 미달, 경고 — plugins.md G12), `EXPLICIT_CHECK_DEVIATION`, `EXPLICIT_CHECK_KE_HIGH`, `EXPLICIT_CHECK_FAILED`, `EXPLICIT_CHECK_SKIPPED`(§4.12), `RATE_DEPENDENCE_NOT_IDENTIFIED`, `REFERENCE_RATE_UNKNOWN`(§4.13). 새 코드는 MINOR에서 추가.

(1.4) 추가 경고 코드:

| 코드 | 조건 | 정의 |
| --- | --- | --- |
| `FRICTION_CHECK_FIXED` | μ 민감도가 임계 이하라 μ를 고정 | [testspec.md §8.4](testspec.md) |
| `FRICTION_CHECK_SKIPPED` | 민감도 체크 생략(`no_plastic_region`·`run_failed`·`budget`) | 같음 |
| `FRICTION_RECOMMENDED_USED` | (1.8) 압축 μ가 요청에 없어 재료 종류별 권장값을 씀(사용자 결정 2026-12-03 「μ 입력 기본」). `test_key`, context `{mu, material_class, class_source, family}`(`family`는 MatNexus 재료군 라벨, 요청 값이면 null). 권장값이 실제 μ와 다르면 테이블·압축 E가 편향된다 — 아는 μ를 넣으라는 안내. E3 응답 `warnings`에도 실린다 | [testspec.md §13.5](testspec.md), [api.md §4.6](api.md) |
| `FRICTION_HARDENING_CORRELATION` | μ와 소성 변수 \|corr\| > `identifiability.friction_corr_threshold` | testspec.md §9.3 |
| `COMPRESSION_STRAIN_LIMITED` | 비교 구간을 공칭 변형률 상한으로 자름 | testspec.md §13.8 |
| `COMPRESSION_BUCKLING_RISK` | 종횡비 > `buckling_aspect_ratio` | testspec.md §13.2 |
| `DIMENSION_AREA_MISMATCH` | 형상 단면적과 MatNexus `area` 차 > `area_check_rel_tol` | testspec.md §13.1 |
| `RUN_CURVE_NOT_MEASURED` | MatNexus `curve_origin` ≠ `measured`(디지타이즈·덱 복원·합성) | testspec.md §13.1, api.md §4.5.1 |
| `REFERENCE_RATE_SPREAD` | 시험 간 ε̇_ref 비 > `engine.multi_test.rate_ratio_warn` | testspec.md §8.5 |
| `TEST_CONDITION_MISMATCH` | 시험 간 온도 차 > `engine.multi_test.temperature_tol_k` | testspec.md §8.5 |
| `COMPRESSION_ELASTIC_WEIGHT_ZEROED` | 다중 피팅에서 미교정 압축 시험의 탄성 가중을 자동 0 | testspec.md §8.5 |
| `COMPRESSION_E_UNRELIABLE` | 압축 단독(E 기준 시험 없음)·크로스헤드·C 없음 — E 과소 추정 위험 | testspec.md §8.5 |
| `BARREL_RESPONSE_DISABLED` | 배럴링 x_final이 공칭 변형률 상한을 넘어 run 값 제외·응답 끔 | testspec.md §13.6 |

(1.6) 추가 경고 코드:

| 코드 | 조건 | 정의 |
| --- | --- | --- |
| `ALIGN_TOE_WINDOW_CAPPED` | `max_slope` 잡음 연동 창 폭 w_n이 상한 0.25·L_s를 넘어 w를 상한으로 자름(k₀·원점 신뢰도 낮음). `test_key`·`run_id` 포함 | [testspec.md §5.2](testspec.md) |

(1.7) 추가 경고 코드:

| 코드 | 조건 | 정의 |
| --- | --- | --- |
| `ALIGN_TOE_SEARCH_REDUCED` | `max_slope` 맞춤 구간에 꺾임이 있어 탐색 영역을 줄여 다시 맞춤(탄성 구간이 짧은 재료·대변형 — 이 결과의 E는 판정 기준 밖). `test_key`·`run_id`, context `{reductions, search_ratio}` | [testspec.md §5.2](testspec.md) |
| `ALIGN_TOE_FIT_NONLINEAR` | 축소를 끝까지 해도 맞춤 구간이 직선이 아님(k₀·x₀·탄성 구간 경계 신뢰 불가). `test_key`·`run_id`, context `{rho}` | 같음 |
| `CURVE_NOISE_NOT_WHITE` | 잡음 백색성 비 R > `alignment.noise_ratio_max`(축약·재표본 곡선 의심, σ̂를 R로 보정). `test_key`·`run_id`, context `{noise_ratio}` | testspec.md §5.4 |
| `CURVE_DOWNSAMPLED_INPUT` | 입력이 `curve_source = downsampled`(MatNexus `/curve` 응답 `row_count` > `matnexus.curve_max_points`인데 원본을 받지 않음·못 받음, 또는 요청 표기). 원본 제출 권고 | testspec.md §5.4, api.md §4.5·§4.5.1 |
| `SOURCE_FETCH_FALLBACK` | (2026-12-02) `source_fetch = auto`에서 MatNexus 원본을 읽지 못했거나(내용) 받지 못해(전송, 사용자 결정 E1) `/curve` 축약 곡선으로 대체함. 최상위 `test_key`·`run_id`(context에 두지 않음), context `{reason, cause, ...}`: `reason` ∈ `SOURCE_NOT_AVAILABLE` \| `SOURCE_FORMAT_UNSUPPORTED` \| `SOURCE_FORMAT_MISMATCH` \| `SOURCE_TOO_LARGE` \| `UPSTREAM_UNAVAILABLE`(전송 실패: `cause` ∈ `timeout` \| `connection` \| `http_5xx`, `http_status`는 `http_5xx`일 때만). 원본 내용 실패면 나머지 키는 같은 코드의 400 `details[].context`와 같다(api.md §7.4). 잡 생성 응답 `warnings`에도 같은 경고 | api.md §4.5.2, testspec.md §5.5 |
| `OUTPUT_INTERVAL_CAPPED` | 해석 출력 스텝 수가 `alignment.output_max_steps`에 걸려 간격을 늘림. `test_key`, context `{steps_requested, steps_applied}` | testspec.md §5.3 |
| `BUDGET_BELOW_RECOMMENDED` | ① `max_evaluations` < 권장 최소 N_rec(단계별 n_it = 3반복), 또는 ② (2026-12-02) `engine.stages.joint.max_evaluations` 명시값 < n_it·(d_j + 1)(명시값이 하한보다 우선해 joint가 n_it 반복을 못 돎). 두 조건이 함께면 경고 1건. context `{max_evaluations, recommended, d_elastic, d_plastic, d_joint}` + ②일 때 `joint_reserved`(그 명시값, ①만이면 키 없음) | testspec.md §8.2 |
| `OPTIMIZER_STOP_DEGRADED` | 최적화기 정지로 단계가 끝났고(`reason = converged`, 또는 예산 소진·정체·시간 초과와 겹친 최적화기 정지 — plugins.md §4.1 「겹침」) `optimizer_stats.degraded = true`: 벌점 평가 때문에 고정 열 정체로 끝났거나(`reason_detail = frozen`), 끝날 때 마지막 야코비안에 고정 열이 남아 있었거나 마지막 반복이 스칼라 전환(벌점 중심·쓸 열 없음)이었음(plugins.md §4.1 (i)·(ii), 종료 시점 상태로 판정 — `zero_objective`는 제외, 벌점 평가가 중간에 있었어도 회복해 수렴하면 경고 없음). context `{stage, reason_detail, frozen_columns, frozen_stalls, scalar_fallbacks, rejected_trials}` | testspec.md §8.8 |

(1.8) 추가 경고 코드 5종(탄성 직접 산정, [testspec.md §8.9](testspec.md)). direct 모드에서만 낸다 — `femu` 모드·E 외부 값의 직접 산정은 기록만 하고 경고하지 않는다(femu 결과에는 이 5종이 없다. 1.8의 다른 새 경고 `FRICTION_RECOMMENDED_USED`(위 (1.4) 표)는 탄성 방식과 무관하게 μ 해석에서 나고, 1.7 재현 키 9·10번(deploy.md §3.6)이면 둘 다 없어 경고 집합이 1.7과 같다). 모듈러스 종류·출처가 다른 값의 차이(MatNexus 채택 값 포함)는 경고하지 않는다(사용자 결정 F2 — 초안의 `ELASTIC_MATNEXUS_MISMATCH` 삭제). 단 `ELASTIC_DIRECT_FALLBACK`의 `kinematics_undeclared`·잡 실패 전환은 direct가 기본·요청 방법이었다는 표시라 낸다:

| 코드 | 조건 | 정의 |
| --- | --- | --- |
| `ELASTIC_DIRECT_IMPRECISE` | run의 직접 산정 기울기 상대 표준오차 se_rel > `engine.elastic_direct.se_rel_warn`(0.0125). 최상위 `test_key`·`run_id`, context `{se_rel, points, window_rule}` | testspec.md §8.9.8 |
| `ELASTIC_WINDOW_NONLINEAR` | 창의 반쪽 기울기 비 \|ρ_E − 1\| > max(`halves_tol`(0.15), 3·se_rel) — 창에 꺾임·토우가 섞였을 수 있음(창은 줄이지 않음). `test_key`·`run_id`, context `{halves_ratio, se_rel, window_rule}` | 같음 |
| `ELASTIC_DIRECT_FALLBACK` | 직접 산정 일부·전체를 쓰지 못함. context `{scope, reason, ...}`: `scope = run`(`reason` ∈ `too_few_points` \| `nonpositive_slope` \| `empty_window` \| `no_poisson_ratio` \| `conversion_failed`, `run_id` 최상위) — 그 run 제외 / `test`(`all_runs_failed`) — 그 시험을 결합에서 제외 / `job`(`no_test` \| `out_of_bounds` \| `kinematics_undeclared`) — 잡 전체를 `femu`(1.7 단계)로 돌림(`on_failure = femu`) | testspec.md §8.9.1·§8.9.8 |
| `ELASTIC_FRICTION_CORRECTED` | 압축 직접 산정에 압판 마찰 보정 β > `engine.elastic_direct.friction_warn_beta`(0.005)를 적용함(E가 겉보기보다 β만큼 낮아짐). `test_key`, context `{beta, mu, mu_source, nu, aspect_ratio, in_range}`(`mu_source` = §4.14 `corrections.mu_source` — (K1) testspec.md §8.9.9 순위 2는 카드 E를 만든 μ: 2회차를 돌면 `identified_plastic`) — `in_range = false`면 보정식 검증 범위(h₀/D₀ 0.5–2, μ ≤ 0.2, ν 0.30–0.45) 밖이라는 표시다(권장 μ 금속 0.3·고무류 0.4 포함). 보정 β를 그대로 적용한 direct E를 쓰고 `femu`로 자동 전환하지 않는다 — 처리는 경고 + G3-18(μ 0.3·0.4 격자) 결과에 따라 재결정(사용자 결정 2026-12-03) | testspec.md §8.9.4 |
| `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE` | (사용자 결정 2026-12-03 — μ 식별(선택 기능)을 다른 시험과 결합할 때의 정확도 한계는 G2 기준을 유지하고 결과에 경고·수치를 남긴다) 압축 E를 testspec.md §8.9.9 순위 2로 정했고(μ 식별 압축 + 다른 모듈러스 종류 시험, 결합에 남은 사용자 입력 μ 압축 없음(testspec.md §8.9.9 — 시험 실패·미교정 제외 뒤) — 권장값 압축만 있어도 순위 2, `moduli.compressive.direct.friction_update` ≠ null) 운동학 `end_friction = true`(`friction_update.status` ≠ `no_friction_correction`)인 잡에서, `plastic` 단계 뒤 μ가 식별 변수로 남은 압축 시험마다(`share_with` 시험 포함, `friction_check`가 고정한 시험 제외). 최상위 `test_key`, context `{mu_identified, mu_initial, mu_in_range, path, update_status}` — `mu_identified` 그 시험의 결과 μ(`share_with` 시험은 리더 값), `mu_initial` μ₀, `mu_in_range` = `mu_identified` ≤ 0.2(β 검증 범위의 μ 상한), `path` = `moduli.compressive.used_source`(`direct` — μ 보정 직접 E, 사용자 결정 K1 \| `direct_joint` — `engine.elastic_direct.joint: on`으로 joint가 압축 E를 바꿈, D4형), `update_status` = `friction_update.status`(`within_tol` \| `rerun` \| `skipped_budget`). 탄성 마찰 모델 측정에서 이 경로의 압축 카드 E는 μ 전 구간에서 압축 기준(중앙 ≤0.75%·최대 ≤1.5%)을 만족하지 못한다(μ 0.3 μ 보정 중앙 1.10–1.21%, μ 0.15 joint 방식 최대 1.58–1.71%, `skipped_budget` μ 0.15 1.39/2.27%). 결과 수치·판정은 그대로이고 경고만 붙는다 — μ를 알면 입력(μ 고정)을 권한다 | testspec.md §8.9.9 「정확도 경고」 |

### 4.11 `traceability`

```json
{
  "input_hash": "sha256:4be1...",
  "request_hash": "sha256:...",
  "run_data_hashes": {"6f1c...": "sha256:..."},
  "recipes": [{"recipe_ref": "flex3p-d790-utm01@3", "content_hash": "sha256:9a1f..."}],
  "solver": {"name": "lsdyna", "adapter_version": "1.0.0", "solver_version": "R13.1.1", "precision": "double", "parallel": "smp", "ncpu": 4},
  "plugins": {"optimizer": {"bo": "1.0.0", "lsq": "1.1.0"}, "material_model": {"mat024_table": "1.0.0"},
              "geometry_mesher": {"box": "1.0.0", "jig.bending3p_rollers": "1.0.0"}, "test_spec": {"bending": "1.0.0"}},
  "matobserver_version": "0.1.0",
  "config_hash": "sha256:...",
  "seed": 20261108,
  "matnexus": {"source_sha256": {"6f1c...": "..."}, "curve_max_points": 5000, "elastic_results": {"6f1c...": "…"}}
}
```

| 키 | 정의 |
| --- | --- |
| `request_hash` | 정규화 요청 JSON(키 정렬, 공백 없음, 기본값 채운 후) sha256 |
| `run_data_hashes` | `RunRecord.fetched_hash`(정규화 채널·치수 sha256) |
| `input_hash` | sha256(`request_hash` + 정렬된 `run_data_hashes` + 정렬된 recipe `content_hash` + STP 파일 sha256 + `config_hash`). **같은 input_hash + 같은 솔버 버전 → 같은 결과**가 성공 기준(재현)의 판정 키 |
| `config_hash` | 식별 결과에 영향을 주는 설정 하위집합(`alignment.*`, `objective.*`, `engine.*`, `identifiability.*`, `material.*`, `result.*`, `cases.*`, `testspec.*`, `solver.implicit.*`, `solver.explicit.*`, `solver.d3plot_frames`) 정규화 JSON sha256. 경로·토큰·코어 수 제외 |
| `solver.solver_version` | 최적점 해석 d3hsp에서 읽은 문자열 |
| `matnexus.elastic_results` | (1.8) run별 MatNexus 채택 처리 결과 id(api.md §4.5.3, 채택 없음·조회 안 함은 키 없음). `elastic.source = matnexus_adopted`이면 같은 id와 값이 해석된 요청(`request_hash`)에 들어간다 |

### 4.12 `explicit_check` — explicit 재현 검사 (1차 옵션)

왕복 검사(§4.9) 이후 최종 카드를 낙하 모델과 같은 요소 정식화·explicit(질량 스케일링 금지, 준정적 속도)로 1회 재실행한 결과. 규칙은 [testspec.md §8.1](testspec.md). 임계값 초과는 경고만.

```json
{
  "enabled": true,
  "settings": {"elform": 1, "hourglass": {"ihq": 6, "qm": 0.1}, "loading_velocity_m_s": 0.5,
               "max_ke_ratio": 0.05, "max_region_error": 0.05, "max_peak_rel_diff": 0.05, "mass_scaling": false},
  "per_case": [
    {"test_key": "t1", "case_id": "t1-c1", "status": "ok",
     "run_state": "normal", "ke_ie_ratio_max": 0.012,
     "vs_implicit":   {"elastic": 0.018, "plastic": 0.026, "peak_force_rel_diff": -0.011, "shortfall": 0.0},
     "vs_experiment": {"elastic": 0.021, "plastic": 0.041, "peak_force_rel_diff": -0.017, "shortfall": 0.0},
     "within_tolerance": true,
     "artifact_ids": {"explicit_check": "art_...", "explicit_check_curves": "art_..."}}
  ],
  "warnings": []
}
```

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| `per_case[].status` | `ok` \| `deviation` \| `failed` \| `skipped` | `deviation` = 임계값 초과(경고 `EXPLICIT_CHECK_DEVIATION`) |
| `vs_implicit`, `vs_experiment` | object | 구간별 정규화 오차 e_k(1), 피크 하중 상대차(1), 범위 부족 비율(1). (1.1) `vs_experiment`는 케이스 내 run별 지표의 산술평균 |
| `ke_ie_ratio_max` | number | GLSTAT 운동/내부 에너지 비 최대 |
| `skip_reason` | string \| null | `skipped`일 때: `no_explicit_controls` \| `mass_scaling` \| `adapter_unsupported` \| (1.4) `axisymmetric_model` |

### 4.13 `rate` — 기준 변형률속도와 속도 의존

```json
{
  "reference_strain_rate_1_s": {"per_run": [{"run_id": "6f1c...", "value": 1.9e-3, "velocity_source": "condition.test_speed",
                                           "formula": "6*h*V/L^2", "inputs": {"h": 0.004, "V": 3.3e-5, "L": 0.064}}],
                                "per_test": [{"test_key": "t1", "median": 1.9e-3, "min": 1.8e-3, "max": 2.0e-3}],
                                "overall_range": [1.8e-3, 2.0e-3]},
  "rate_dependence_identified": false,
  "rate_model": null,
  "rate_coefficients": null,
  "identified_rate_range_1_s": null,
  "advisory": {"code": "RATE_DEPENDENCE_NOT_IDENTIFIED",
               "message": "속도 의존을 식별하지 않았다. 기준 변형률속도보다 크게 빠른 동적(낙하·충격) 해석에 쓰면 응력을 과소평가할 수 있다"}
}
```

| 필드 | 규칙 |
| --- | --- |
| `reference_strain_rate_1_s` | TestSpec `reference_strain_rate()`(bending: 6hV/L², [testspec.md §10.6](testspec.md); (1.4) compression: V/h₀, [testspec.md §13.11](testspec.md)) run별 값과 시험별 요약. 계산 불가 run은 `value: null` + 경고 `REFERENCE_RATE_UNKNOWN` |
| `rate_dependence_identified` | 1차·2차 항상 false → 경고 `RATE_DEPENDENCE_NOT_IDENTIFIED`를 `warnings`와 `advisory`에 함께 기록(동적 해석 적용 시 주의) |
| `rate_model`, `rate_coefficients`, `identified_rate_range_1_s` | 1차 null. **n차 확장 지점**: 고속 TestSpec이 같은 필드를 채운다(`rate_model: "cowper_symonds"`, `rate_coefficients: {cs_d, cs_p}` — `card_blocks.rate_table.values`와 같은 키, 또는 `"table"` + `rate_table.rows`) |
| ADR 0026 | `EstimatedProperty.valid_range.rate = overall_range` |

### 4.14 (1.8) `elastic` — 탄성 E의 방법·종류·출처·창·보정·품질

탄성 직접 산정([testspec.md §8.9](testspec.md)) 기록. 모드 A 잡에는 항상 있다(`femu`여도). 모드 B 잡은 `{"method": "femu", "not_applicable": {"reason": "mode_b", "test_key": null}, "moduli": {}}`. **모듈러스는 종류별(`tensile` \| `flexural` \| `compressive`)·출처별로 저장하고, 종류나 출처가 다른 값끼리 비교·경고하지 않는다**(사용자 결정 2026-12-02 F1·F2).

```json
{
  "method": "direct", "method_requested": null, "not_applicable": null, "fallback": null,
  "slot": "body", "primary_kind": "flexural",
  "moduli": {
    "flexural": {
      "test_keys": ["t1"], "used_source": "direct", "value_final": 2.31e9,
      "direct": {"value": 2.31e9, "window_rule": "prop_limit", "combine": {"rule": "inverse_variance", "used": ["t1"], "excluded": []},
                 "per_test": [{"test_key": "t1", "E": 2.31e9, "E_app": 2.28e9, "se_rel": 0.004,
                               "conversion": {"kind": "flexural_engineering", "nu": 0.38, "nu_source": "card", "nu_k": null, "nu_declared": 0.37},
                               "corrections": {"factor": 1.0129, "friction_beta": null, "mu_used": null, "mu_source": null, "shear_factor": 1.0129,
                                               "kinematics": {"lateral": "poisson", "end_friction": true, "beam_shear": true}, "in_range": true},
                               "runs": [{"run_id": "6f1c...", "E": 2.31e9, "E_app": 2.28e9, "se_rel": 0.004, "points": 133, "halves_ratio": 1.01,
                                         "window": {"eps_lo": 0.0009, "eps_hi": 0.0071, "sig_lo": 2.1e6, "sig_hi": 1.6e7, "x_lo": 2.0e-5, "x_hi": 1.5e-4},
                                         "sigma_pl": 2.0e7, "status": "ok", "fail_reason": null}]}]},
      "joint": {"enabled": false, "reason": "config_off", "bound": null, "E_final": null, "rel_change": null},
      "matnexus_adopted": {"value": 2.24e9, "runs": [{"run_id": "6f1c...", "status": "ok", "result_id": "…", "value": 2.24e9, "method": "regression",
                                                     "strain_from": 0.0005, "strain_to": 0.0025, "points": 31, "r2": 0.998, "stale": false,
                                                     "strain_source": null, "eligible": true, "ineligible_reason": null}]},
      "user": null, "fe": null
    },
    "compressive": {"test_keys": ["t2"], "used_source": "direct", "value_final": 2.36e9,
                    "direct": {"value": 2.36e9, "window_rule": "max_slope_band", "...": "…",
                               "friction_update": {"rule": "identified_mu", "status": "rerun", "tol": 0.003,
                                                   "mu_initial": {"t2": 0.1}, "mu_identified": {"t2": 0.148},
                                                   "E_initial": 2.39e9, "E_identified": 2.36e9, "rel_change": -0.0126,
                                                   "passes": [{"index": 1, "E": 2.39e9, "evaluations": 76, "best_eval_index": 70, "reason": "converged", "mu": {"t2": 0.148}},
                                                              {"index": 2, "E": 2.36e9, "evaluations": 61, "best_eval_index": 133, "reason": "converged", "mu": {"t2": 0.151}}]}},
                    "joint": {"enabled": false, "reason": "config_off", "bound": null, "E_final": null, "rel_change": null},
                    "matnexus_adopted": null, "user": null, "fe": null}
  }
}
```

| 필드 | 규칙 |
| --- | --- |
| `method` | 실제로 쓴 방법 `direct` \| `femu` |
| `method_requested` | 요청 `elastic.method`(생략이면 null — 설정 기본값) |
| `not_applicable` | direct 적용 밖이라 `femu`로 돈 경우 `{reason, test_key}`(testspec.md §8.9.1: `mode_b` \| `geometry` \| `channel` \| `test_type` \| `dynamic` \| `kinematics_undeclared`), 아니면 null |
| `fallback` | 직접 산정 잡 실패로 `femu`로 돈 경우 `{reason, kind, ...}`(testspec.md §8.9.8, 경고 `ELASTIC_DIRECT_FALLBACK` `scope: job`과 같은 context), 아니면 null |
| `primary_kind` | 주 카드의 종류 = 요청의 첫 시험의 모듈러스 종류(§2 `cards[]`) |
| `moduli.<k>` | 잡에 있는 모듈러스 종류 k(TestSpec `modulus_kind` — 굽힘 `flexural`, 압축 `compressive`, 예약 `tensile`)마다 하나. `test_keys` = 그 종류의 시험 |
| `moduli.<k>.used_source` | 카드에 쓴 값의 출처(압축 μ 식별 순위와의 대응: 순위 1 → `direct`, 순위 2 → `direct`(joint (ii) `on`이 압축 E를 바꾸면 `direct_joint`), 순위 3 → `direct_joint`(joint 채택 시) — testspec.md §8.9.9. 순위 1은 **결합에 남은 사용자 입력 μ 압축**(요청 `friction.value` — 시험 실패·미교정으로 빠지지 않은 것, testspec.md §8.9.9)이 있을 때만이고 권장값 압축(`recommended_<c>`)·1.7 재현 설정의 레시피 `fric` 압축만 있으면 순위 2·3): `direct`(직접 산정) \| `direct_joint`(직접 산정 시작 + joint 정밀화) \| `matnexus_adopted`(api.md §4.5.3 — 「겉보기 E(MatNexus 정의)」) \| `user`(요청 `params.E.fixed_value` — 모든 종류에 같은 값) \| `fe`(`femu` FE 식별 — 모든 종류 공유) |
| `moduli.<k>.value_final` | 그 종류 카드의 E(`cards[]` 중 그 종류 카드의 `elastic.youngs_modulus`와 같음) |
| `moduli.<k>.direct` | matobserver 직접 산정(어느 방법·출처든 적용 조건을 맞추면 계산 — `femu`·외부 값 잡에서는 기록용). `value` = E_d,k, `window_rule`, `combine`(역분산, 쓴 시험·뺀 시험 `[{test_key, reason, E}]` — `uncalibrated_compression` \| `friction_identified` \| (메인 해석 12-03) `friction_recommended`(권장값 압축 — 결합에 남은 사용자 입력 μ 압축이 있어 압축 E 결합에서 뺌, direct 모드 1.8 기본만(재현 설정 10번 제외), 그 시험 FE·소성 기여는 결합 E로 그대로, testspec.md §8.9.9 ③) \| `all_runs_failed`), `per_test[]`(`E`·`E_app`·`se_rel`·`conversion`(`kind`, ν와 출처 `card` \| `matnexus_declared`, ν_k, MatNexus 선언 ν)·`corrections`(K, β·μ·μ 출처 `fixed_request` \| (1.8) `recommended`(재료 종류별 권장값) \| `shared` \| `initial` \| `identified_plastic`((K1) 카드 E를 plastic 1회차 μ̂로 보정 — testspec.md §8.9.9 순위 2), 전단 계수, 솔버 운동학 선언, 검증 범위 안 여부 — 끈 보정은 null)·`runs[]`(`E`·`E_app`·`se_rel`·`points`·`halves_ratio`·`window`·`sigma_pl`·`status`·`fail_reason`)). 계산하지 않았으면 null |
| `moduli.compressive.direct.friction_update` | (K1) testspec.md §8.9.9 순위 2(μ 식별 압축이 다른 종류 시험과 결합, 결합에 남은 사용자 입력 μ 압축 없음 — 권장값·레시피 `fric` 압축은 있어도 됨)일 때만 — 그 밖에는 null. `rule` = `identified_mu`, `status`: `no_friction_correction`(운동학 `end_friction = false` → δ = 0, plastic 1회) \| `within_tol`(\|δ\| ≤ `tol`, 카드 E = μ₀ 보정값) \| `rerun`(plastic 2회차, 카드 E = μ̂ 보정값) \| `skipped_budget`(2회차 예산 부족, 카드 E = μ₀ 보정값). `mu_initial`·`mu_identified`(시험별 μ₀·1회차 μ̂), `E_initial`·`E_identified`(E_d,compressive(μ₀)·(μ̂), Pa), `rel_change` δ, `tol`, `passes[]`(회차별 `{index, E, evaluations, best_eval_index, reason, mu}` — `mu`는 그 회차 최적 μ). 카드 E(`value_final` = `direct.value`)는 마지막 회차의 `E`이고 `used_source`는 `direct`다 — testspec.md §8.9.11 (ii) `on`으로 joint가 압축 E를 바꾸면 `value_final` = joint 최종·`used_source = direct_joint`(testspec.md §8.9.2). `status` ≠ `no_friction_correction`이면 μ 식별 압축 시험마다 경고 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE`(§4.10, 사용자 결정 2026-12-03) |
| `moduli.<k>.joint` | 그 종류 E의 joint(direct 모드만 — `femu`에서는 null): `enabled`, `reason`(`config_off` \| `config_on` \| `friction_identified`(압축 단독 잡의 μ 식별 압축 — testspec.md §8.9.11 (i), 순위 3) \| `mu_input_compression`(압축: 결합에 남은 사용자 입력 μ 압축(요청 `friction.value`, 권장값 압축 제외 — testspec.md §8.9.9)과 μ 식별 압축이 함께 — 순위 1. 압축 E = 사용자 입력 μ 압축의 직접 E이고 joint로 풀지 않는다 — 사용자 결정 12-03 「joint 없음」, `enabled = false`) \| `disabled_by_stage_setting`(`engine.stages.joint.enabled = false`) \| `elastic_only` \| `external_E`), `bound`([lo, hi] Pa), `E_final`, `rel_change`(E_final/E_d,k − 1). **사유 우선순위**(위에서 처음 맞는 것): `external_E`(E 외부 값) → `elastic_only`(탄성 전용 잡) → `mu_input_compression`(압축 순위 1 — `engine.elastic_direct.joint`((ii))와 `engine.stages.joint.enabled` 두 설정과 무관) → `disabled_by_stage_setting`(`engine.stages.joint.enabled = false`) → `friction_identified`(순위 3, testspec.md §8.9.11 (i)) → `config_on` \| `config_off`((ii) `engine.elastic_direct.joint` 값) |
| `moduli.<k>.matnexus_adopted` | 그 종류 시험 run의 MatNexus 채택 탄성률(같은 종류 값만 — 굽힘 run `flexural_modulus`, 압축 run `compressive_modulus`). `value` = 값이 있는 run의 평균, `runs[]`: `status`(`ok` \| `none` \| `no_modulus` \| `failed` \| `disabled` \| `not_matnexus`), 채택 결과 id·값·방법·구간·점 수·R²·`stale`·압축 변형 원천, `eligible`(출처 조건 ①–⑦ 충족)·`ineligible_reason`. 조회하지 않았거나 MatNexus run이 없으면 null. **다른 값과의 차이를 계산하거나 경고하지 않는다** |
| `moduli.<k>.user` | `params.E.fixed_value`가 있으면 `{value}`, 아니면 null |
| `moduli.<k>.fe` | `femu`에서 FE로 식별한 공유 E `{value}`(`femu`가 아니면 null) |
| 단위 | Pa, 1, m. ν·β·계수는 1 |

## 5. 2차 산출물

LS-DYNA 카드(.k)는 `card_blocks`에서 파생한 2차 산출물이다(artifact `card_lsdyna`, 슬롯별). (1.1) 최적점 실행 폴더의 카드를 복사하지 않고, 엔진이 결과 조립 시 **결과 NeutralMaterial**(테이블은 §3.2 유효 범위 절단·외삽 행 반영 후)을 `SolverAdapter.render_card(neutral, slot, options)`(plugins.md §4.2)로 다시 렌더링한다. 어댑터 `card_format`이 None이면 `card_lsdyna`를 내지 않는다. (1.8) 종류별 카드(§2 `cards[]`)가 여럿이면 카드마다 렌더링한다(같은 소성 곡선, E만 다름 — 머리 주석에 모듈러스 종류·E 출처). 키워드는 SolverAdapter의 재료 writer가 쓰며 *MAT_001(탄성 전용) 또는 *MAT_024 + *DEFINE_CURVE(LCSS)이고 단위계는 mm·N·s·tonne(덱 머리 주석에 명시). 타 솔버 카드는 MatNexus 렌더러가 `card_blocks`로 만든다.

## 6. artifact 목록 `ArtifactRef`

```json
{"artifact_id": "art_01JC...", "kind": "card_lsdyna", "media_type": "text/plain", "filename": "body_mat024.k",
 "bytes": 2210, "sha256": "...", "slot": "body", "test_key": null, "modulus_kind": null, "created_at": "..."}
```

| `kind` (확장 가능 enum) | 형식 | 범위 | 내용 |
| --- | --- | --- | --- |
| `result_json` | application/json | 잡 | 이 결과 본문 사본 |
| `card_lsdyna` | text/plain (.k) | 슬롯 | 2차 산출물 카드 — (1.1) 결과 NeutralMaterial에서 `render_card`로 재렌더링(§5) |
| `card_blocks_json` | application/json | 슬롯 | `card_blocks` 단독(MatNexus 반입용). (1.8) 종류별 카드가 여럿이면 카드마다 1개 |
| `curve_compare` | text/csv | 케이스·run | 열: `x_m, f_exp_N, f_sim_N, residual_N, region`(격자 위) |
| `curve_raw` | text/csv | 케이스 | 최적점 해석 원곡선 `x_m, f_N` |
| `history` | text/csv | 잡 | `eval_index, stage, J, status, <θ 열...>` |
| `convergence_plot_data` | application/json | 잡 | 단계별 best_J 이력 |
| `deck_best` | application/zip | 케이스 | 최적점 실행 폴더(덱·include·binout·d3hsp·messag, d3plot은 `solver.keep_d3plot`에 따라) |
| `mesh` | text/plain (.k) | 케이스 | `mo_specimen.k` |
| `roundtrip` | application/zip | 슬롯 | 1요소 왕복 덱·결과 |
| `explicit_check` | application/zip | 케이스 | explicit 재현 검사 실행 폴더(덱·binout·d3hsp·glstat, d3plot 제외) |
| `explicit_check_curves` | text/csv | 케이스 | 열: `x_m, f_exp_N, f_implicit_N, f_explicit_N, region` (같은 격자) |
| `identifiability_json` | application/json | 잡 | 진단 전체(S, 상관행렬 원값) |
| `verification_bundle` | application/zip | 레시피 | 레시피 dry-run 결과(레시피 API 전용) |

(1.8) `ArtifactRef.modulus_kind`: 종류별 카드가 여럿인 잡의 `card_lsdyna`·`card_blocks_json`에 그 카드의 종류(`flexural` \| `compressive` …), 파일 이름 `{slot}_{kind}_mat024.k` 꼴. 카드가 하나면 null이고 파일 이름은 1.7 그대로. 그 밖의 artifact는 항상 null. JobStore `artifacts` 표의 새 열 `modulus_kind`(NULL 허용)에 저장한다 — DB 스키마 1단계 전진(deploy.md §3.6, 기존 행 NULL = 단일 카드).

## 7. MatNexus 어휘 매핑표

### 7.1 입력 채널·치수 키

| matobserver 사용처 | MatNexus 원천 | 키 | 단위 | 비고 |
| --- | --- | --- | --- | --- |
| `tests[].test_type=bending` | `TestType.key` | `flexural` (abbr FLX) | — | `compression`(CMP) ↔ 2차 `compression` |
| y 채널 | flexural 채널 | `force` | N | 필수 |
| x 채널(크로스헤드) | flexural 채널 | `displacement` | m | 컴플라이언스 보정 |
| x 채널(처짐계) | flexural 채널 | `deflection` | m | 보정 생략 |
| 기록 | flexural 채널 | `time` | s | n차 기준축 |
| 형상 폭 | 시편 분류 「굽힘」 | `width` | m | `GET /api/specimens/{id}/dimensions` → `fields[].measured` ?? `nominal` |
| 형상 두께 | 같음 | `thickness` | m | |
| 레시피 `span` | 같음 | `span` | m | 매니페스트 `matnexus_key` |
| 4점 판별 | 같음 | `load_span` | m | 값 있으면 1차 거절 |
| 형상 길이 | 같음 | `total_length` | m | |
| 압축(2차) | 시편 분류 「압축」 | `height`, `diameter`, `width`, `thickness` | m | 원뿔대 `top_diameter`·`bottom_diameter`는 SW 정의 |
| (1.4) `tests[].test_type=compression` | `TestType.key` | `compression` (abbr CMP) | — | 채널 `force`(필수), `displacement`, `strain`, `time`(선택). 조건 `temperature`, `test_speed`, `testing_group` |
| (1.4) x 채널(압축계·신율계) | compression 채널 | `strain` | 1 | x = ε·L_b([testspec.md §13.3](testspec.md)), 보정 생략 |
| (1.4) 형상 kind auto·면적 대조 | `GET /api/specimens/{id}/dimensions` | `cross_section`, `area` | —, m² | circle → cylinder, rectangle → box |
| (1.4) 실효 치수(압축 기본) | `GET /api/test-runs/{id}/instrument-dimensions` | `items[].run_m`, `source` | m | `testspec.compression.dimension_source = run_effective`(굽힘은 `specimen` 유지), `source = material` 제외 |
| (1.4) 곡선 출처 | `TestRun` | `curve_origin` | — | `measured` 아니면 경고 |
| (1.4) 배럴링 지름 | — (MatNexus 없음) | 요청 `run_scalars.barrel_diameter` | m | SW 정의 |
| 조건 기록 | flexural 조건 | `temperature`, `test_speed` | K, m/s | |
| 컴플라이언스 장비 대조 | `TestRun` | `instrument` | — | |
| 목록 재료 필터 | `TestRun` | `material_id` | — | |
| 추적성 | `TestRun` | `source_sha256` | — | |
| 곡선 | `GET /api/test-runs/{id}/curve?x=&y=&max_points=` | `CurvePointsOut.points` [[x,y]] | SI | max_points ≤ 5000 |

### 7.2 출력 카드 블록

| matobserver | MatNexus 블록·키 | 렌더러 |
| --- | --- | --- |
| `card_blocks.elastic.youngs_modulus` | `elastic.youngs_modulus` | dyna_elastic(*MAT_001), dyna(*MAT_024) |
| (1.8) `cards[]`(종류별 카드) | 카드마다 같은 블록 어휘 한 벌. 종류(`kind`)는 블록 밖 메타 — MatNexus 카드 반입 시 카드 이름·출처 메모에 싣는다(반입 형식은 협의, §8) | 같음 |
| `card_blocks.elastic.poisson_ratio` | `elastic.poisson_ratio` | 같음 |
| `card_blocks.elastic.density` | `elastic.density` | 같음(RO) |
| `card_blocks.table[].plastic_strain` / `true_stress` | `table` 행 `plastic_strain` / `true_stress` | dyna(*MAT_024 + *DEFINE_CURVE), abaqus_def(*PLASTIC) |
| `card_blocks.rate_table.values` (n차) | `rate_table` 값 `model`, `cs_d`, `cs_p`, `rate_count` | dyna(C·P 요약), dyna_rate |
| `card_blocks.rate_table.rows[]` (n차) | `rate_table` 행 `strain_rate`, `plastic_strain`, `true_stress` | dyna_rate |

### 7.3 ADR 0026(제안) `InverseRun`·`EstimatedProperty` 대응

| ADR 0026 필드 | matobserver 출처 | 비고 |
| --- | --- | --- |
| `InverseRun.id` | `job_id` | MatNexus가 자체 ID 발급 시 외부 참조로 보관 |
| `InverseRun.assembly_id` | — | MatNexus 측 구성체. 요청에 없음(협의) |
| `InverseRun.recipe_version_id` | `metadata.tests[].recipe_ref` + `traceability.recipes[].content_hash` | MatNexus `SimulationRecipeVersion`과 matobserver 레시피는 별개 개념 — 매핑 방식 협의 |
| `InverseRun.input_run_ids` | `metadata.tests[].runs[].run_id` (MatNexus uuid만) | inline run은 제외 |
| `InverseRun.free_params` `{member_position, property, bounds}` | 슬롯 `identified_params[*]`: `member_position`=슬롯 `member_position`, `property`=param 이름(E→`youngs_modulus`), `bounds`=[lower, upper] | |
| `InverseRun.fixed` `{member_position, property, value, source}` | fixed 슬롯 `card_blocks`, 각 슬롯 `fixed_params`, `compliance`, 레시피 `fric` | `source` 그대로 |
| (1.4) `InverseRun.free_params`(시험 조건 변수) | `metadata.tests[].identified_params.mu` → `{member_position: null, property: "friction_coefficient", bounds}` | μ는 재료 물성이 아니라 시험 조건 — `EstimatedProperty`로 반입하지 않는다(협의) |
| `InverseRun.status` | `succeeded`→`done`, `failed`/`cancelled`→`failed`, `queued`/`running` 동일 | |
| `InverseRun.fit` | `metadata.residuals` | |
| `InverseRun.residual_curves` | artifact `curve_compare` | |
| `EstimatedProperty.target_kind` | 모드 A → `assembly`, 모드 B → `member` | |
| `EstimatedProperty.member_position` | 슬롯 `member_position` | |
| (1.8) 종류별 E | `cards[]`·`metadata.elastic.moduli` → 종류마다 `EstimatedProperty`(property `youngs_modulus`, 근거 시험 종류 = `kind` — MatNexus 물성 키 `mechanical.flexural_modulus`·`mechanical.compressive_modulus`와의 대응은 협의) | 소성 테이블은 카드 사이에 같으므로 1건 |
| `EstimatedProperty.property_key` / `value_si` / `dimension` | `youngs_modulus` / `card_blocks.elastic.youngs_modulus` / `stress` | 테이블은 ADR에 자리 없음 → 카드 블록 `table`로 별도 반입(협의) |
| `EstimatedProperty.uncertainty` | `{kind: "stdev", value, n, method}` ← `metadata.uncertainty.statistics` | |
| `EstimatedProperty.valid_range` | `{temperature: [T_min, T_max] (runs 조건), rate: metadata.rate.reference_strain_rate_1_s.overall_range, plastic_strain: [0, εp_valid]}` | `plastic_strain`은 ADR 예시에 없는 확장 키 |

## 8. 가정·미결

| ID | 내용 | 종류 |
| --- | --- | --- |
| S-1 | 결과 수치 단위는 SI(Pa)로 MatNexus `value_si`와 같게 함. LS-DYNA 카드(.k)만 mm·N·s·tonne | 가정 |
| S-2 | 불확도는 1차에서 시편별 기울기 배율 통계(E)와 run별 잔차로 한정, 탄소성 변수 불확도는 사후 진단의 `relative_stdev`(하한 추정)로 대체 | 가정 |
| S-5 | artifact 실제 파일은 `work_dir/{job_id}/artifacts/` 단일 위치(module-boundaries.md §4.5) | 가정 |
| S-3 | 왕복 검사는 결과 확정 단계에서 자동 실행(실패해도 잡 성공, 경고) | 가정 |
| S-4 | 테이블은 기본적으로 유효 범위까지만 내고 외삽 행은 설정으로만 추가 | 가정 |
| U-1 | ADR 0026은 제안 상태이고 테이블형 물성을 담을 자리가 없음 → 결과 반입 형식은 MatNexus 협의(decisions: MatNexus 무수정) | 미결 |
| U-2 | ADR `classification`(기밀 여부)은 matobserver가 판단할 수 없어 출력하지 않음 | 미결 |
| S-6 | (1.4) μ 식별값은 시험 조건 변수로 `metadata.tests[]`에만 두고 슬롯 결과(`card_blocks`)에는 넣지 않는다 | 가정 |

## 변경 이력

| 버전 | 날짜 | 변경(추가·기본값 조정만, 기존 필드 의미 불변) |
| --- | --- | --- |
| 1.0 → 1.1 | 2026-11-08 | `hardening` 계수 참고값·테이블 기준 판정(§2), 불확도 테이블 기준(§4.4) |
| 1.0 → 1.1 | 2026-11-08 | `load_mode` 출처 = TestSpec 속성(§4.7) |
| 1.0 → 1.1 | 2026-11-08 | `vs_experiment` run 평균(§4.12) |
| 1.0 → 1.1 | 2026-11-08 | 경고 `MESH_QUALITY_LOW`(§4.10) |
| 1.0 → 1.1 | 2026-11-08 | `card_lsdyna`를 결과 NeutralMaterial에서 `render_card`로 재렌더링(§5·§6) |
| 1.1 → 1.2 | 2026-11-09 | `material_model.options` = 해석된 옵션(자동 max_strain·smoothing_weight), `input_hash` 반영(§2·§4.11) |
| 1.1 → 1.2 | 2026-11-09 | 슬롯 `regularization` 필드(§2) |
| 1.1 → 1.2 | 2026-11-09 | `termination.final_stage`·`per_stage.joint`·`e_by_stage`(§4.8) |
| 1.2 → 1.3 | 2026-11-09 | 내용 변경 없음(버전 번호만 1.3) |
| 1.3 → 1.4 | 2026-11-30 | 슬롯 `material_family`(§2), TestSummary 압축 필드(`friction`, `window.x_toe_fit_hi`·`x_final`·`cut_by`, `geometry.kind_requested`, `scalars`, `sign_flipped`)(§4.1) |
| 1.3 → 1.4 | 2026-11-30 | 가정 코드 5종(§4.2), `residuals.per_scalar`(§4.3), 보정 사유 `compressometer`·`extensometer`(§4.6), 압축 등가화 구성(§4.7), `per_stage.friction_check`(§4.8) |
| 1.3 → 1.4 | 2026-11-30 | (재검토 반영) §4.1 예시 수치를 §13.6·§8.4 규칙과 일치(x_final ≤ 상한, `noise_level`, tol = max(0.005, 3ν)) |
| 1.3 → 1.4 | 2026-11-30 | (검토 반영) `valid_range.source = field_percentile`(§2), `dimension_sources`·`region_weights_applied`·`identified_params.compliance`(§4.1), `post_fit[].friction` VIF(§4.5), 보정 사유 `identified`(§4.6), 경고 3종(§4.10), 치수 출처 매핑(§7.1) |
| 1.3 → 1.4 | 2026-11-30 | 경고 코드 9종(§4.10), `skip_reason: axisymmetric_model`(§4.12), compression ε̇_ref(§4.13), MatNexus v1.352 매핑(§7.1), μ의 ADR 대응(§7.3), S-6 |
| 1.4 → 1.5 | 2026-11-30 | 배포 개정(deploy.md §1.9–§1.13: 릴리스 패키지 zip·`update.bat`·`rollback.bat`·`dev_update.bat`). 이 문서는 버전 값만 바뀜 |
| 1.5 → 1.6 | 2026-11-30 | TestSummary `window.x_toe_window_m`(§4.1, `max_slope` 창 폭), `window.x_toe_fit_hi`의 run 평균 명시, 경고 `ALIGN_TOE_WINDOW_CAPPED`(§4.10). 필드 의미 불변. 정렬 1단계 순서·`max_slope` 창·s_ref 개정(testspec.md 1.6)으로 같은 요청의 결과 수치가 바뀔 수 있다(굽힘은 C가 있을 때와 `mat024_table` 정칙화) — 「같은 input_hash → 같은 결과」는 1.6의 `config_hash`가 1.5와 달라 유지된다 |
| 1.6 → 1.7 | 2026-12-01 | TestSummary `window.x_toe_search_hi`·`toe_search_reductions`·`noise_ratio`, `runs[].curve_source`, `cases[].output_steps`(§4.1), `termination.per_stage.*`의 `reason_detail`·`optimizer_stats`·`evaluations_failed/penalized/fallback`·`best_objective_sq`, `per_stage.plastic.phases`, `per_stage.joint.reserved_evaluations`, `budget_recommended`(§4.8 — `reason` 값 집합 불변), 경고 `ALIGN_TOE_SEARCH_REDUCED`·`ALIGN_TOE_FIT_NONLINEAR`·`CURVE_NOISE_NOT_WHITE`·`CURVE_DOWNSAMPLED_INPUT`·`OUTPUT_INTERVAL_CAPPED`·`BUDGET_BELOW_RECOMMENDED`·`OPTIMIZER_STOP_DEGRADED`(§4.10), `traceability.plugins.optimizer.lsq` 값 `1.1.0`. 필드 의미 불변. `max_slope` 직선성 가드(testspec.md §5.2 — 탄성 구간이 짧은 곡선)·잡음 비 R 보정(§5.4 — R > 1.5인 축약 곡선의 σ̂·w·ν_t)·출력 간격·`lsq` 1.1.0·선택 목적 Φ·joint 예산 하한·plastic 2구간(testspec.md·plugins.md 1.7)으로 같은 요청의 결과 수치가 1.6과 달라진다 |
| 1.6 → 1.7 | 2026-12-01 | (조정 반영) §4.11 예시 `plugins.optimizer.lsq` 값 `1.1.0` |
| 1.6 → 1.7 | 2026-12-02 | (Verifier 검토·사용자 결정 반영) `runs[].curve_fetch`(§4.1), `optimizer_stats`에 `fallback_center_iterations`·`reserved_evaluations` 정의에 클램프(§4.8), 경고 `SOURCE_FETCH_FALLBACK`·`CURVE_DOWNSAMPLED_INPUT` 조건 `row_count` 기준(§4.10). 수치 변경 요인 정정: 출력 간격(압축)·`lsq` 1.1.0·선택 목적 Φ에 더해 joint 예산 하한(하한 > 20% 예약인 구성)·plastic 2구간(모드 B)·MatNexus 원본 조회(`/curve` 축약 run의 입력 데이터)도 결과를 바꾼다. 폴리머형 압축의 「1.6과 같음」은 시험측 정렬(k₀·x₀·w)에 한정 |
| 1.6 → 1.7 | 2026-12-02 | (2차 Verifier 검토 반영) §4.8 `reason_detail`에 `frozen`·사유별 reason과 「최적화기 정지 = `converged` 기록」 명시, `optimizer_stats`에 `frozen_stalls`·plugins.md §4.1 이름 대응, §4.10 `OPTIMIZER_STOP_DEGRADED` 조건·context(`frozen_stalls`)를 `lsq` 1.1.0 고정 열 규칙(통합 브랜치)에 맞춤 |
| 1.6 → 1.7 | 2026-12-02 | (2차 Verifier 검토·사용자 결정 E1 반영) §4.10 `Warning.context` 정의(코드별 키, 최상위 필드와 중복 금지), `SOURCE_FETCH_FALLBACK`의 `run_id`는 최상위 필드로 하나로·`reason`에 `UPSTREAM_UNAVAILABLE`(전송 실패 대체)·`cause`, `BUDGET_BELOW_RECOMMENDED`에 조건 ②(joint 명시값 < 하한)와 `joint_reserved` |
| 1.6 → 1.7 | 2026-12-02 | (3차 Verifier 검토 반영) 12-01 행의 수치 변경 규칙 목록에 §5.2 직선성 가드·§5.4 R 보정(·joint 하한·2구간), `optimizer_stats`에 `center_switches`, `SOURCE_FETCH_FALLBACK`의 `http_status`는 `http_5xx`일 때만 |
| 1.6 → 1.7 | 2026-12-02 | (사용자 결정: `lsq` 폴백 격리 제거) `optimizer_stats`에서 `fallback_center_iterations`·`center_switches` 삭제, `OPTIMIZER_STOP_DEGRADED`는 벌점 평가 기준, `reason_detail`·경고의 「최적화기 정지」에 예산 소진과 겹친 경우 포함(최적화기 정지 우선). 폴백 횟수 기록 `per_stage.*.evaluations_fallback`는 최적화기와 무관해 유지 |
| 1.6 → 1.7 | 2026-12-03 | 12-03 메인 결정: degraded는 종료 시점 상태로 판정 — §4.8 `optimizer_stats.degraded`·§4.10 `OPTIMIZER_STOP_DEGRADED` 조건을 plugins.md §4.1 새 정의로 갱신(「스칼라 전환·시험점 거절 뒤 반경 붕괴·시험점 없음」 누적 조건 삭제, 마지막 반복 스칼라 전환 추가, `zero_objective` 제외) |
| 1.7 → 1.8 | 2026-12-02 | 탄성 직접 산정(사용자 결정 D1–D5, testspec.md §8.9): §4 `metadata.elastic`·§4.14 신설(방법·요청·적용 밖·전환, 출처 `computed`·`request_fixed`·`matnexus_adopted`·`femu`, 시험·run별 E·창·변환·보정·품질, 결합·제외, joint, MatNexus 대조 `matnexus_reference`, femu 대조 `direct_reference`), §4.3 `J_stage.elastic` 없음(direct), §4.8 `per_stage.elastic_direct`·`e_by_stage`·`final_stage`(enum 불변), §4.10 경고 5종(`ELASTIC_DIRECT_IMPRECISE`·`ELASTIC_WINDOW_NONLINEAR`·`ELASTIC_DIRECT_FALLBACK`·`ELASTIC_MATNEXUS_MISMATCH`·`ELASTIC_FRICTION_CORRECTED`, femu 모드는 기록만), §4.11 `traceability.matnexus.elastic_results`. 호환 주의: api.md 변경 이력 1.7 → 1.8 ② |
| 1.7 → 1.8 | 2026-12-02 | (사용자 결정 F1–F3 반영) §2 `cards[]`·`CardResult`(모듈러스 종류별 카드: 같은 소성 테이블·계수, E만 다름, 개수·순서·`primary`, 1.7 필드 `card_blocks`·`identified_params.E` = 주 카드 = 요청 첫 시험 종류), §3·§5 카드별 렌더링, §4.4 `E_scaled` 종류별, §4.8 `e_by_stage[].kind`, §4.10 `ELASTIC_MATNEXUS_MISMATCH` 삭제(경고 4종), **§4.14 재작성** — `moduli.<k>`(종류 `tensile`·`flexural`·`compressive`)마다 출처별 `direct`·`matnexus_adopted`·`user`·`fe`와 `used_source`·`value_final`·`joint`, 비교·차이 계산 없음(초안의 `per_test`·`combine`·`joint`·`matnexus_reference`·`direct_reference` 최상위 구조 대체), §6 `ArtifactRef.modulus_kind`, §7.2·§7.3 종류별 카드 대응 |
| 1.7 → 1.8 | 2026-12-03 | (Verifier 검토 반영) §4.14 예시 MatNexus 방법 `regression`(출처 조건에서 `chord` 제외, api.md §4.5.3), §6 `modulus_kind` 저장 = `artifacts` 표 새 열(DB 마이그레이션, deploy.md §3.6) |
| 1.7 → 1.8 | 2026-12-03 | (2차 Verifier 검토 반영) §6 `ArtifactRef.modulus_kind` 문단을 artifact 표 아래로 옮김(표 깨짐 수정, 내용 불변) |
| 1.7 → 1.8 | 2026-12-03 | (재기준) 1.7 확정본(main `dc5ba33` — 12-03 개정: `lsq` degraded 종료 시점 판정, n_e = max(`output_elastic_min_steps`, 4·`toe_fit_min_points`)·기본 20, joint 예약 참고 수치 정정, O-48 판정 결과)과 병합. 1.8 규칙·기본값 불변. §4.8 `reason_detail`·§4.10 `OPTIMIZER_STOP_DEGRADED`의 「겹친 최적화기 정지」를 예산 소진·정체·시간 초과로 명시(1.7 독립 Verifier 비차단 권고 ①, plugins.md §4.1 「겹침」 — 1.7 구현 동작, 결과 모양 불변) |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 K1) §4.14 `moduli.compressive.direct.friction_update`(μ 식별 압축이 다른 종류 시험과 결합될 때 μ₀·μ̂·두 E·δ·tol·`status`·회차별 `passes[]`), `corrections.mu_source`에 `identified_plastic`, 예시의 굽힘 + 압축 잡을 K1 모양(압축 `used_source = direct`, joint `config_off`)으로, `joint.reason = friction_identified`는 압축 단독(testspec.md §8.9.11 (i))만. §4.8 plastic 2회차의 `per_stage.plastic`(평가 수 합, 그 밖은 2회차 값), §4.10 `ELASTIC_FRICTION_CORRECTED` `mu_source` |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 「μ 입력 기본」) §4.1 `friction.source`에 `recommended_polymer`·`recommended_metal`·`recommended_elastomer`, 새 필드 `material_class`·`class_source`·`family`, `fixed_request` = 사용자 입력 μ(값 이름 불변), 1.8 압축 기본 `mode = fixed`. §4.10 경고 `FRICTION_RECOMMENDED_USED`. §4.14 `corrections.mu_source`에 `recommended`. 호환 주의: api.md 변경 이력 ⑧(같은 요청의 `friction.mode`·`source`가 `identify`·`identified`에서 `fixed`·`recommended_<c>`로 바뀔 수 있음) |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 「결합 μ 식별 정확도 경고」) §4.10 (1.8) 경고 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE`(1.8 탄성 경고 5종 — 조건: μ 식별 압축이 다른 종류 시험과 결합(testspec.md §8.9.9 순위 2)·운동학 `end_friction = true`, context `{mu_identified, mu_initial, mu_in_range, path, update_status}`), §4.14 `friction_update` 행에 경고 연결·testspec.md §8.9.11 (ii) `on`으로 joint가 압축 E를 바꿀 때 `value_final`·`used_source = direct_joint` 명시(testspec.md §8.9.2와 일치), 머리말. 기준·수치 불변 |
| 1.7 → 1.8 | 2026-12-03 | (독립 Verifier `f0ffe53` 검토 반영, 메인 방향) §4.14 `moduli.<k>.joint.reason`에 `mu_fixed_compression`(testspec.md §8.9.9 순위 1 — μ 고정 압축과 μ 식별 압축이 함께면 압축 E는 μ 고정 압축의 직접 E이고 `engine.elastic_direct.joint: on`이어도 joint 없음, 결정 12-03 원문 「joint 없음」). §4.10 (1.8) 머리말: `femu`에 없는 것은 탄성 경고 5종이고 `FRICTION_RECOMMENDED_USED`는 탄성 방식과 무관(1.7 재현 키 9·10번이면 둘 다 없음). 머리말 (1.8) 추가분에 μ 입력 기본 필드(`friction.source` 새 값·`material_class`·`class_source`·`family`, `FRICTION_RECOMMENDED_USED`), §4.1 `fixed_request`에 1.7 재현 설정의 값 없는 `fixed`(레시피 `fric`) |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 12-03 2건 — Verifier 지적 4·7) §4.10 `ELASTIC_FRICTION_CORRECTED`: `in_range = false`는 검증 범위 밖 표시(권장 μ 금속 0.3·고무류 0.4 포함) — direct E 그대로·`femu` 자동 전환 없음, 「`femu` 권고」 → 「경고 + G3-18 결과에 따라 재결정」. §4.10 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE`·§4.14 `friction_update` 조건을 「사용자 입력 μ 압축 없음」(권장값 압축만 있어도 순위 2)으로, §4.14 `used_source`에 순위 대응(1 → `direct`, 2 → `direct`/`direct_joint`, 3 → `direct_joint`)과 순위 1 = 사용자 입력 μ 압축(권장값·1.7 재현 설정 레시피 `fric` 압축 제외), `joint.reason` `mu_fixed_compression` → **`mu_input_compression`** |
| 1.7 → 1.8 | 2026-12-03 | (메인 해석 — 12-03 결정 근거) §4.14 `moduli.<k>.direct.combine.excluded[].reason`에 `friction_recommended`(같은 요청에 사용자 입력 μ 압축이 있어 권장값 압축을 압축 E 결합에서 뺌 — direct 모드만, 그 시험 FE·소성 기여는 결합 E로, testspec.md §8.9.9 ③) |
| 1.7 → 1.8 | 2026-12-03 | (`52df5fd` 독립 재검증 반영) §4.14 `joint.reason` **사유 우선순위**(`external_E` → `elastic_only` → `mu_input_compression`(순위 1 — `engine.elastic_direct.joint`·`engine.stages.joint.enabled` 두 설정과 무관) → `disabled_by_stage_setting`(`engine.stages.joint.enabled = false`) → `friction_identified` → `config_on`\|`config_off`), `mu_input_compression` 설명 「사용자 입력 μ 압축의 직접 E」, §4.10·§4.14 순위 조건을 「결합에 남은 사용자 입력 μ 압축」(시험 실패·미교정 제외 뒤)으로, `friction_recommended`에 1.8 기본 한정 |
| 1.7 → 1.8 | 2026-12-04 | (N-C 독립 검증 반영 — 계약 문구 정정) §4.8 K1 2회차: `per_stage.plastic`의 평가 수 계열(`evaluations`·`evaluations_failed`·`evaluations_penalized`·`evaluations_fallback`)은 두 회차의 합, 그 밖의 필드만 2회차 값. §4.14 `moduli.<k>.joint`는 `femu`에서 null |
