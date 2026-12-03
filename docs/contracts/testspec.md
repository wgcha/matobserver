schema_version: 1.8 · 상태: 초안(MINOR 1.8 — §8.9 탄성 직접 산정 `elastic_direct`: 모드 A 기본 `engine.elastic_method = direct`, 압축 진응력·로그변형률 + 마찰 보정, 굽힘 비례한도 창 + Timoshenko 보정, 솔버 탄성 운동학 선언, 모듈러스 종류별 E(굽힘 = flexural, 압축 = compressive — 각 시험 종류에서만 구하고 FE도 자기 종류 E로)·종류별 카드, joint 기본 끔·μ 식별 압축은 압축 단독이면 joint, 다른 종류 시험과 결합이면 joint 없이 plastic 단계 μ̂로 마찰 보정한 직접 E, MatNexus 채택 E는 종류·출처별 기록. 압축 μ는 입력 고정이 기본(재료 종류별 권장값·경고, μ 식별은 선택 기능 — §13.5, 다른 종류 시험과 결합하면 정확도 경고 — §8.9.9). `femu` = 1.7 비트 동일. 1.7 항목은 그대로) · 2026-12-02 · 2026-12-03 1.7 확정본(main `dc5ba33`, 12-03 개정·구현 해석 포함) 위로 재기준

# TestSpec·응답 정의·정렬 규칙 계약

근거: plan.md 「시험 정의(TestSpec)와 데이터 정렬 규칙」, 「정렬·재샘플링 규칙(표준, 1차부터 적용)」, 「변위 채널과 컴플라이언스 보정」, 「방법론」(목적함수), 「고속 시험(n차)」, 「해석 실행 전략」(축대칭·대칭 축소, μ 민감도 체크), decisions.md(8단계 규칙, 크로스헤드 기본·C 레시피 등록, 다중 시험 동시 피팅, 식별성 진단, 2026-10-24 압축 μ 기본 식별, 2026-11-30 2차 압축 착수·MatNexus 치수 기준).

(1.6) 압축 Verifier 판정(decisions 2026-11-30: 기본 설정에서 G2-압축 미달)에 따른 개정: 1단계 제하 판정·컴플라이언스 보정 순서(§5·§7), `max_slope` 잡음 연동 창 폭·대역 0.7·탄성 단계 해석측 탐색 범위(§5.2), 정칙화 기준 기울기 s_ref = σ_y/ε₁(§8.3), 모드 B 적층 비대칭 지침(§8.6), TestSpec 생성 옵션 `test_input`(§1)·`TestData.meta.x_limit_m`(§13.8) 명시. 굽힘도 1단계 순서(C가 있을 때)·s_ref 때문에 결과 수치가 바뀐다([module-boundaries.md §5.3](module-boundaries.md) O-33).

(1.7) 설계 검토(decisions 2026-12-01, H1–H5)와 사용자 결정(G4 압축 대상은 폴리머만·금속형은 가드와 경고부터, 시험 곡선 원천은 원본, 모드 B plastic 2구간, joint 예산 하한)에 따른 개정: `max_slope` 맞춤 구간 직선성 검사와 탐색 영역 축소(§5.2), 해석 출력 간격 구간별 규칙(§5 7단계·§5.3), 잡음 추정의 백색성 비 R과 축약 곡선 보정(§5.4), joint 예산 하한 3·(d+1)(§8.2), 모드 B plastic 2구간(§8.7), 연속 실패 차단·라이선스 대기 분류·종료 사유 상세(§8.8). 1.6 요청은 그대로 받는다. 폴리머형 G2 픽스처에서는 §5.2·§5.4 새 규칙이 발동하지 않아 **시험측** 정렬 결과(k₀·x₀·w·x_fit_hi)가 1.6과 비트 동일하다(측정, [module-boundaries.md §5.3](module-boundaries.md) O-41·O-42). 해석측 곡선은 압축에서 출력 간격(§5.3)이 바뀌어 달라진다. 수치를 바꾸는 1.7 규칙은 `max_slope` 직선성 가드(§5.2 — 맞춤 구간에 꺾임이 있는 곡선: 탄성 구간이 짧은 재료·대변형·금속형. 탐색 영역을 줄이면 k₀·x₀·E가 바뀐다), 잡음 비 R 보정(§5.4 — R > `noise_ratio_max`(1.5)인 축약 곡선: `source_fetch = off`·대체 경로의 `/curve` LTTB, `curve_source = downsampled` inline 등. σ̂를 R로 나눠 창 폭 w·μ 체크 잡음 허용 ν_t가 바뀐다), 출력 간격(§5.3, 압축 — 굽힘은 §5.3 조건에서 같은 간격), `lsq` 1.1.0([plugins.md §4.1](plugins.md)), 선택 목적 Φ(§8), joint 예산 하한(§8.2 — 하한이 20% 예약보다 클 때, 굽힘 O-5 `mat024_table` N = 120 예약 24 → 30. 개정 시 측정은 예약 33 설정 동치로 2.18/4.42% → 2.17/4.42%), plastic 2구간(§8.7, 모드 B k_p ≥ 2만), 그리고 입력 데이터 쪽의 MatNexus 원본 조회(§5.5, `/curve`가 축약인 run만)다. G2 전 항목을 1.7 기본 설정으로 재판정한다(O-48).

(1.7, 2026-12-02) Verifier 검토와 사용자 결정 반영: 선택 목적 Φ 기본 켬(§8), 연속 실패 차단 시 잡 실패(§8.8), joint 예약 클램프·명시값 우선(§8.2), 2구간 예산 조건(§8.7), `max_slope_search_max_iter = 0` 의미 단일화(§5.2), 출력 간격의 빈 Ω1 처리·n_e 하한 연동(§5.3), MatNexus `/source` 원본 직접 조회의 변환 책임(§5.5).

(1.8) 사용자 지시·결정(decisions 2026-12-02 D1–D5): 「탄성 구간은 곡선에서 직접 찾고 비선형 구간만 역공학」. 모드 A 기본은 탄성계수를 FE 없이 곡선에서 직접 산정하고(§8.9 `elastic_direct`) plastic 단계부터 FE로 맞춘다. 압축은 진응력·로그변형률 변환과 압판 마찰 보정, 굽힘은 비례한도 창과 Timoshenko 전단 보정이며, 보정 적용 여부는 솔버의 「탄성 운동학」 선언([plugins.md §4.2](plugins.md) `SolverCapabilities.elastic_kinematics`)이 정한다. 탄성계수는 **모듈러스 종류별**로 그 종류의 시험에서만 구한다(사용자 결정 F1 — 굽힘 = flexural E, 압축 = compressive E). 여러 시험 결합 식별에서도 각 시험의 FE는 자기 종류 E로 돌고 소성 파라미터만 공동으로 맞추며, 결과 카드는 종류별로 따로 나온다(F3 — 같은 소성 테이블·계수에 E만 다름). direct 모드의 joint는 기본 끔(G3-17 게이트)이다. 압축 E를 μ 식별 압축이 정하면 — 같은 요청에 결합에 남은 사용자 입력 μ 압축(요청 `friction.value` — 권장값 압축 제외, 12-03, §8.9.9)이 있으면 그 직접 E(G2), 없고 굽힘 등 다른 종류 시험과 결합이면 joint 없이 plastic 단계에서 식별된 μ̂로 마찰 보정한 직접 E(K1, 2026-12-03), 압축 단독이면 그 압축 E를 joint로 정밀화한다(D4). `engine.elastic_method = femu`는 1.7과 비트 동일(모드 B·frustum·stp는 항상 femu). **압축 μ는 입력 고정이 기본이다**(사용자 결정 2026-12-03 「μ 입력 기본」 — 실제 시험은 압판을 윤활하지 않으므로 μ는 사용자가 정하는 시험 조건): 요청 값 → 재료 종류별 권장값(플라스틱 0.05·금속 0.3·고무류 0.4, 경고) → 둘 다 없으면 400. μ 식별은 요청 `friction.mode = identify`일 때만 쓰는 선택 기능이고, 위 압축 E 규칙(G2·K1·D4)은 그 선택 경로에만 걸린다. 선택 경로를 다른 종류 시험과 결합하면 압축 E 정확도에 한계가 있어(탄성 마찰 모델 측정) 기준은 그대로 두고 결과에 경고를 붙인다(사용자 결정 2026-12-03, §8.9.9 「정확도 경고」). 탄성 방식(`direct`·`femu`)과 무관한 규칙이다(§13.5). 1.7 항목(§5.2 직선성 가드·§5.3·§5.4·§8.2 하한·§8.7·§8.8 — 1.7 확정본 기준: §5.3 n_e 20·§8.8 `degraded` 종료 시점 판정 포함)은 그대로이며 direct 모드에서도 쓰인다 — 특히 3단계 맞춤 구간이 압축 E 창이 되므로 §5.2 직선성 가드가 E에 직접 걸린다. 수치 변경: 모드 A 잡의 E·테이블·J·평가 수(§8.9.13 측정). 1.7 요청은 그대로 받는다(새 요청 필드 `elastic`은 선택, [api.md §4.6.2](api.md)).

(1.4) 2차 압축 TestSpec `compression`은 §13, μ 민감도 체크는 §8.4, 다중 시험 동시 피팅 규칙은 §8.5, 모드 B 탄소성은 §8.6, 압축 대리모델 G2 기준은 [module-boundaries.md §5.3](module-boundaries.md) O-22–O-28·O-37·O-38. 공학적으로 불확실한 기본값은 「G3 확인 항목」(G3-n, [module-boundaries.md §8.1](module-boundaries.md))으로 표시한다.

인터페이스 시그니처는 [plugins.md §4.5](plugins.md). 여기서는 데이터 모양과 수치 규칙을 정한다. 수치는 모두 SI.

## 1. TestSpec 구성

| 구성 (plan 표) | 계약 위치 | 1차 `bending` 값 |
| --- | --- | --- |
| 데이터 매핑 | `matnexus_test_type_keys`, `map_run`, `required_channels`, `required_dimensions` | §10.1 |
| 지그·경계조건 | 레시피가 담당([recipe.md](recipe.md)). TestSpec은 `engine_params`(mo_*)로 하중 경로 값만 공급 | 변위 제어, §10.4 |
| 허용 형상 | `allowed_geometries()` | `box`, `layered_box`, `stp` |
| 응답 정의 | `responses()` → `ResponseDef[]` (§3). 레시피 매니페스트 `responses`의 ID 정보를 받아 완성 | §10.3 |
| 해석 모드 | `analysis_mode()` | `quasi_static` (implicit 우선, 레시피 fallback explicit) |
| 검증 규칙 | `validate()` | §10.2 |

새 시험은 TestSpec 추가로만 대응하고 엔진은 수정하지 않는다. MatNexus `test_type_key`가 어떤 TestSpec의 `matnexus_test_type_keys`에도 없으면 잡 생성 400 `TEST_TYPE_UNMAPPED`.

(1.6 명시) **생성 옵션 `test_input`**: 엔진은 시험(`tests[]` 원소)마다 TestSpec 인스턴스를 따로 만들고, 생성 옵션 `options["test_input"]`에 그 시험의 요청 해석값을 넣는다(키는 [plugins.md §4.5](plugins.md)). TestSpec은 메서드 인자로 `test_input`을 받지 않는 `map_run`·`responses`·`initial_hints` 등에서도 이 값(신율계 게이지 길이·형상 요청값·마찰)을 쓴다. 메서드 인자 `test_input`이 있으면 그것이 우선한다. 1.4–1.5 구현이 이미 이렇게 동작한다(이 개정은 계약에 적는 것뿐).

(1.4) 2차 `compression` 값: 데이터 매핑 §13.1, 허용 형상 `cylinder`·`frustum`·`box`·`layered_box`·`stp` §13.2, 응답 §13.7, 해석 모드 `quasi_static`, 검증 §13.12, 지그 = 파라미터형 레시피 `jig.compression_platens`([recipe.md §4.5.1](recipe.md)).

## 2. 엔진 처리 흐름(시험 1건 기준)

```
RunRecord(SI) ─map_run→ TestData ─§5 1~6단계(시험측, 1회)→ 정렬된 시험 곡선 + 격자 + 구간(Ω1/Ω2)
                                                     │
θ → 해석 → Extracted ─§5 1·3·6단계(해석측, 매 평가)→ 격자 위 해석 곡선 → §8 J
```

시험측 전처리(정렬·구간·격자)는 잡 시작 시 1회 계산해 고정한다(평가마다 바뀌지 않음 → 재현성). 해석측은 같은 규칙을 매 평가에 적용한다.

## 3. 응답 정의 스키마 `ResponseDef`

YAML/JSON 형(레시피 매니페스트 `responses[]`와 TestSpec 결과가 공유):

```yaml
response_key: force_disp          # ^[a-z][a-z0-9_]{0,31}$, 시험 내 고유
kind: curve                       # curve | scalar
test_channel: force               # curve: 세로축 시험 채널 키(MatNexus 채널). scalar: 시험 스칼라 키
axis: displacement                # curve: 기준축 채널 키 displacement | deflection | time. scalar: null
extractor:                        # curve: {x, y}  /  scalar: {value}
  y: {name: rcforc_resultant, contact_id: 1, component: z, sign: -1, scale: symmetry}
  x: {name: nodout_disp, node: {ref: indenter_ref}, component: z, sign: -1}
weight: 1.0                       # 시험 내 응답 가중 w_i (>0)
window:
  x_min: null                     # 기준축 SI(m 또는 s). null=제한 없음
  x_max: null
  split: auto                     # auto(탄성/소성 분할) | none(전 구간 Ω1)
  region_weights: null            # null → objective.region_weights 사용. {elastic: w1, plastic: w2}
  toe_method: null                # (1.4) null → alignment.toe_method. force_window | max_slope (§5.2)
evaluate_at: null                 # (1.4) scalar 전용. null = 해석 스칼라 1개 / final_x = run별 최종 변위에서 읽음(§8)
scalar_baseline: null             # (1.4) scalar 전용. 기준값 s₀(SI). 있으면 J 분모가 |s_exp − s₀| 기준(§8)
```

(1.4) `axis` 값에 `strain`을 추가한다: 기준축이 MatNexus `strain` 채널(압축계·신율계)이라는 뜻이며, TestSpec `map_run`이 x = ε·L_b(기준 길이, [m])로 환산해 넘기므로 정렬·격자·J의 x 단위는 다른 변위 축과 같은 m다(§13.3). `evaluate_at: final_x`인 스칼라 응답은 `extractor`에 `value`와 함께 `x`를 둔다(값 이력과 기준축 이력의 짝, §4 `nodout_radial_max`).

Python 형:

```python
@dataclass(frozen=True)
class ExtractorRef:
    name: str                          # §4 카탈로그
    args: Mapping[str, Any]            # 나머지 키

@dataclass(frozen=True)
class ResponseWindow:
    x_min: float | None
    x_max: float | None
    split: Literal["auto", "none"]
    region_weights: Mapping[str, float] | None
    toe_method: Literal["force_window", "max_slope"] | None = None   # (1.4) §5.2

@dataclass(frozen=True)
class ResponseDef:
    response_key: str
    kind: Literal["curve", "scalar"]
    test_channel: str
    axis: Literal["displacement", "deflection", "time", "strain"] | None   # (1.4) "strain" 추가
    extractor: Mapping[str, ExtractorRef]   # curve: {"x","y"} / scalar: {"value"} 또는 (1.4) {"value","x"}
    weight: float
    window: ResponseWindow
    evaluate_at: Literal["final_x"] | None = None    # (1.4) scalar 전용
    scalar_baseline: float | None = None             # (1.4) scalar 전용, SI
```

## 4. 추출기 카탈로그

SolverAdapter `capabilities().extractors`가 지원 이름을 선언한다. 출력은 SI이며 부호(`sign`)·대칭 배율(`scale: symmetry` → 매니페스트 `symmetry.force_scale`)을 어댑터가 적용한다. 곡선의 x·y가 서로 다른 binout 블록에서 오면 어댑터가 공통 시간축으로 선형 보간해 짝짓는다.

| 이름 | 인자 | 출력 | 단계 |
| --- | --- | --- | --- |
| `rcforc_resultant` | `contact_id`(int), `side`(`master`\|`slave`, 기본 `master`), `component`(`x`\|`y`\|`z`\|`magnitude`), `sign`(±1), `scale`(`symmetry`\|number\|생략) | 시간별 힘 [N] | 1차 |
| `nodout_disp` | `node`(`{id: int}` 또는 `{ref: str}`), `component`, `sign`, (1.4) `scale`(`symmetry`\|number\|생략) | 시간별 변위 [m] | 1차 |
| `nodout_rel_disp` | `node`, `ref_nodes`(목록, 평균), `component`, `sign`, (1.4) `scale` | 상대 변위 [m] (처짐계·압축계·신율계 대응) | 1차 |
| `time` | — | 시간 [s] | 1차(n차 기준축) |
| `field_max` | `quantity`(`eff_plastic_strain`), `per`(`slot`) | 슬롯별 최대값 → 결과 유효 범위 | 1차 |
| `glstat_ratio` | `numerator`(`kinetic`), `denominator`(`internal`) | 최대 비율 → explicit 준정적 검사 | 1차 |
| `field_percentile` | `quantity`(`eff_plastic_strain`), `per`(`slot`), `percentile`(0–100), `weight`(`volume`) | 슬롯별 체적 가중 백분위값(마지막 출력 시점) → 압축 유효 범위(§13.13). 축대칭은 요소 체적 = 2π·r_c·면적 | (1.4) 2차 |
| `nodout_radial_max` | `node_set`(`{ref: str}`), `axis`(`y`: 축대칭 대칭축 / `z`: 3D 하중축), `sign`(생략) | **시간별** 최대 직경 [m] = 2·max_i r_i(t), r = 현재 좌표의 대칭축 거리(축대칭: x + u_x). 응답이 `evaluate_at: final_x`이면 어댑터는 같은 응답의 `extractor.x`와 짝지어 `Extracted.curves[response_key]`(x=기준축, y=직경, `y_quantity="diameter"`)로 돌려주고, 엔진이 run별 최종 변위에서 보간한다(§8) | (1.4) 2차 활성 |
| `rbdout_vel` | `part_id` | 충격체 속도 [m/s] | n차 예약 |

(1.4) 변위 추출기의 `scale: symmetry`는 매니페스트 `symmetry.disp_scale`(기본 1, `eighth` = 2: 높이 중앙면 대칭 모델에서 압축판 변위 × 2 = 시편 전체 변형량)을 곱한다. 힘 추출기의 `scale: symmetry`는 종전대로 `symmetry.force_scale`. 두 배율은 모두 어댑터가 부호와 함께 적용한다([recipe.md §4.2](recipe.md)).

`node.ref`는 정의된 참조점 이름만 쓸 수 있다: 시편 = TestSpec `reference_points()`가 요청한 이름(bending: `midspan_bottom`; (1.4) compression: `top_center`, `gauge_top`, `gauge_bottom`, 노드 세트 `outer_surface` — §13.7), 지그 = 생성기 필수 참조 노드(`jig.bending3p_rollers`: `indenter_ref`, `support_top`; (1.4) `jig.compression_platens`: `platen_top_ref`, `platen_bottom_ref`(eighth 대칭에서는 없음)). 고정 레시피는 참조 이름 대신 `node.id`(레시피 소유 노드)를 쓴다.

## 5. 정렬·재샘플링 8단계 (수치 규칙)

기호: 시험 점 (xᵢ, yᵢ), 해석 점 (xⱼ, yⱼ). `F_peak` = 하중 구간 내 y 최대값. 설정 키는 모두 `alignment.*`이며 응답 `window`가 일부를 덮을 수 있다.

| 단계 | 대상 | 규칙 | 설정 키(기본값) |
| --- | --- | --- | --- |
| 1 정규화 | 시험·해석 | (a) SI 확인(MatNexus 정본 단위, 해석은 어댑터가 SI). (b) NaN·inf 점 제거. (c) **시험측만** 컴플라이언스 보정(§7) δ = δ_ch − C·F, 이어서 x 기준 **안정 정렬**(같은 x는 원 순서 유지). (d) 단조 하중 구간: 앞에서부터 누적 최대 x를 갱신하는 점만 남기고, xₖ < max(x₀..xₖ₋₁) − `unload_tol_rel`·(x범위)인 첫 k에서 자른다(제하 구간 제외). (1.6) (d)는 **컴플라이언스 보정 전 원 x**(크로스헤드 채널 값)에 적용한다. (e) 중복 x: \|Δx\| ≤ `dedup_tol_rel`·(x범위)인 연속 점은 y 평균 한 점으로 → x 엄격 증가. **적용 순서(1.6): (a) → (b) → (d) → (c)·안정 정렬 → (e)**(1.5까지는 (c) → (d)) | `unload_tol_rel`(0.005), `dedup_tol_rel`(1e-9), `min_raw_points`(20), `min_loading_fraction`(0.3) |
| 2 기준축 | 응답별 | `ResponseDef.axis`. 준정적은 `displacement`/`deflection`, 고속은 `time` | — |
| 3 원점 정렬 (토우 맞춤 구간은 G4 조정 항목) | 시험·해석 같은 규칙 | 접촉 시작 i_c = yᵢ ≥ `contact_force_ratio`·F_peak인 첫 i. 준정적이고 `toe_correction=true`면: y ∈ [`toe_fit_lo`, `toe_fit_hi`]·F_peak 이고 피크 이전인 점으로 y = k₀x + b 최소제곱 → x₀ = −b/k₀. 아니면 x₀ = x_{i_c}. x ← x − x₀, x<0 점 제거, (0, 0) 앞에 추가. 맞춤 점 < `toe_fit_min_points`이면 `CURVE_NO_ELASTIC_REGION`. 고속(n차): t₀ = t_{i_c}, 선택적으로 보조 변수 `time_shift` ∈ ±`time_shift_bounds_s` | `contact_force_ratio`(0.02), `toe_correction`(true), `toe_fit_lo`(0.10), `toe_fit_hi`(0.40), `toe_fit_min_points`(5), `time_shift_bounds_s`(n차, null) |
| 4 비교 구간 | 시험 기준 | 파손 절단: 피크 인덱스 p 이후 y_q < (1 − `failure_drop_ratio`)·F_peak인 첫 q → x_fail = x_{q−1}(없으면 x_max). 목표 구간 X = [X_l, X_u], X_l = max(0, user_window.x_min, window.x_min), X_u = min(x_exp_max, x_fail, user_window.x_max, window.x_max). 해석 범위는 매 평가에서 교집합: 유효 상한 U = min(X_u, x_sim_max) | `failure_cut`(true), `failure_drop_ratio`(0.3) |
| 5 공통 격자 | 시험 기준(1회) | 구간 분할(§5.1)로 경계 x_e. N1 = max(`elastic_min_points`, round(N·(x_e−X_l)/(X_u−X_l))), N2 = max(N − N1, `plastic_min_points`) (Ω2가 비면 0). Ω1 격자 = linspace(X_l, x_e, N1), Ω2 격자 = linspace(x_e, X_u, N2+1)[1:]. 원본 샘플 밀도와 무관 | `grid_points` N(200), `elastic_min_points`(30), `plastic_min_points`(30) |
| 6 보간·필터 | 시험·해석 같은 것 | 필터를 먼저 같은 방식으로 적용한 뒤 격자에 선형 보간(`numpy.interp` 동치, 외삽 금지 → 해석 범위 밖 격자점은 비교 제외). 필터: `none`; `moving_average`(원 데이터를 `filter.presample_points` 균일 점으로 선형 재표본 후 창 `filter.window` 점 이동평균); `cfc`(시간축, SAE J211 CFC `filter.cfc_class`) | `filter.kind`(준정적 `none`, 고속 `cfc`), `filter.presample_points`(2000), `filter.window`(11), `filter.cfc_class`(60) |
| 7 해석 출력 간격 | 덱 생성(**엔진 소관**) | 엔진이 TestSpec `engine_params()`의 mo_dend·mo_tend를 받은 뒤 계산한다. (1.0–1.6, `alignment.output_rule = grid_min`) Δx_min = 케이스의 모든 run·응답 격자 간격 최소값. 변위 기준축: v = mo_dend/mo_tend, `dt_out` = Δx_min/(v·k). 시간 기준축: `dt_out` = Δt_min/k. **(1.7) 기본 규칙은 `region`(§5.3)**: 출력 변위 간격 Δx_out = min(Δx_Ω2/k, (x_e − X_l)/n_e), `dt_out` = Δx_out/v, 스텝 수 상한 `output_max_steps`. `dt_plot` = mo_tend/`solver.d3plot_frames`. implicit 최대 시간 증분 `dt_max` = `dt_out`(≤ dt_out 보장, 출력 시점을 건너뛰지 않게). 예약 파라미터 `mo_dtout`, `mo_dtplt`, `mo_dtmax`로 기록([recipe.md §3.2](recipe.md)) | `output_oversample` k(4), `solver.d3plot_frames`(20), (1.7) `output_rule`(`region`), `output_elastic_min_steps` n_e(20 — 12-03 메인 결정, 1.7 초안 12), `output_max_steps`(null) |
| 8 범위 부족 | 해석 | 미도달 비율 s = max(0, (X_u − x_sim_max)/(X_u − X_l)). J에 `objective.shortfall_penalty`·s 가산(§8). s>0이면 그 평가는 `penalized` | `objective.shortfall_penalty`(1.0) |

(1.6) 1단계 순서 변경 근거: 보정 후 x에 (d) 누적 최대 필터를 걸면, 점 간격 Δx가 C·(하중 잡음)과 같은 자릿수인 촘촘한 데이터에서 하중 잡음이 양(+)인 점은 보정 x가 작아져 누적 최대를 갱신하지 못하고 빠진다. 남는 점의 하중이 계통적으로 낮아지는 편향이다: C = 2e-8 m/N에서 하중 −0.17 ~ −1.04%, C = 2e-7 m/N에서는 보정 x의 후퇴가 제하 판정 허용을 넘어 (d)가 곡선 앞부분에서 잘라 곡선이 사라졌다. 원 x에서 제하를 판정하고 보정 후에는 정렬만 하면 편향 ≤0.03%. 제하 판정은 시험기가 실제로 움직인 크로스헤드 x로 하는 것이 맞다는 점도 같은 결론이다. C가 없으면(보정 생략) 순서 변경은 결과를 바꾸지 않는다(안정 정렬은 이미 단조인 x를 바꾸지 않음).

### 5.1 탄성/소성 구간 분할 (5단계 보조 규칙)

- `window.split = none` 또는 잡에 plastic 단계 변수가 하나도 없으면(예: 전 슬롯 `mat001`): Ω1 = X 전체, Ω2 = ∅.
- `auto`: 3단계 k₀(토우 보정 없으면 같은 맞춤 구간으로 계산)를 써서 x_e = { x > x(`toe_fit_hi`·F_peak) 이고 y(x) < (1 − `elastic_dev_tol`)·k₀·x 인 최소 x }. 없으면 x_e = X_u(전 구간 탄성). x_e는 [X_l, X_u]로 자른다.
- 설정 키: `alignment.elastic_dev_tol`(**0.01**, 1.1; 1.0은 0.05 — G2에서 초기 소성 혼입으로 E −1.3% 편향, 0.015는 테이블 오차 3.2–3.5%로 G2 기준 3% 미달), `alignment.elastic_min_raw_points`(5).
- (1.4) `toe_method = max_slope`(§5.2)이면 위 식의 하한 「x > x(`toe_fit_hi`·F_peak)」 대신 (1.6) 「x > x_fit_hi + w」(x_fit_hi = §5.2 ④ 맞춤 구간 끝, w = §5.2 시험측 창 폭)를 쓴다. 나머지는 같다. 1.4–1.5는 「x > x_fit_hi」(창 전체 합집합 끝). (1.6) +w 근거: §5.2 ④가 x_fit_hi를 마지막 대역 창의 중심으로 당겼으므로(1.5 끝보다 w/2 앞), 하한을 그대로 두면 x_e 탐색이 대역 창 안(잡음이 k₀ 직선 아래로 1% 내려가는 점)에서 시작될 수 있다. 하한을 마지막 대역 창 끝 너머(x_fit_hi + w)로 둔다.

### 5.2 토우 맞춤 방법 `toe_method` (1.4, 3단계 보조 규칙)

3단계의 토우 맞춤 구간을 정하는 방법. 응답 `window.toe_method`가 있으면 그것, 없으면 `alignment.toe_method`(기본 `force_window` = 1.3까지의 규칙 그대로). 시험·해석에 같은 방법을 적용한다.

| 방법 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| `force_window` | 3단계 표의 규칙(y ∈ [`toe_fit_lo`, `toe_fit_hi`]·F_peak, 피크 이전) | — |
| `max_slope` | 압축처럼 F_peak가 항복 하중의 수 배가 되어 F_peak 비율 창이 소성 구간에 걸리는 시험용(ASTM D695·ISO 604의 「가장 가파른 처음 직선 구간」, MatNexus `compression.toe_compensation`·`tangent` 방법과 같은 취지). ① 하중이 처음 0.5·F_peak에 닿는 점 x_half까지의 하중 구간을 `filter.presample_points` 균일 x로 선형 재표본(탐색 영역 = [x_s, x_half], x_s = 1단계 후 곡선 첫 점 x, 탐색 폭 L_s = x_half − x_s — 압축은 x 범위 대부분이 소성이라 전체 범위 기준 창은 탄성 구간보다 넓어진다) ② 폭 w(1.6, 아래 「창 폭」)의 이동 창마다 최소제곱 기울기 k(창), 창 평균 하중이 `contact_force_ratio`·F_peak 미만인 창은 제외 ③ k_max = max k, 대역 창 = argmax 창을 포함하고 k ≥ `max_slope_band`·k_max인 연속 창들 ④ (1.6) 맞춤 구간 [x_fit_lo, x_fit_hi] = 대역 창들의 **창 중심**의 합집합(창 중심 = 창의 첫·끝 재표본 점의 중점): x_fit_hi = 마지막 대역 창의 중심(= 창 합집합 끝 − w/2), x_fit_lo = 첫 대역 창의 중심, 단 첫 대역 창이 첫 유효 창(창 평균 하중 ≥ `contact_force_ratio`·F_peak인 첫 창)이면 그 창의 시작점. 그 구간의 **원본 점**으로 y = k₀x + b 최소제곱 → x₀ = −b/k₀. (1.4–1.5는 대역 창 전체의 합집합) 맞춤 원본 점 < `toe_fit_min_points`이면 `CURVE_NO_ELASTIC_REGION` | `alignment.toe_method`(`force_window`), `alignment.max_slope_window_frac`(0.02, 허용 범위 0.001–0.05), `alignment.max_slope_band`(**0.7**, 1.6; 1.4–1.5는 0.9), (1.6) `alignment.max_slope_slope_tol` τ(0.03, > 0) — **G3 확인 항목 G3-8** |

(1.6) **창 폭 w** (② — 1.4–1.5의 w = `max_slope_window_frac`·x_half를 대체):

```
w     = min( max(frac·L_s, w_n), 0.25·L_s )                     [m]
w_n   = ( σ̂·√(12·Δx̄) / (τ·k_sec) )^(2/3)
k_sec = 0.5·F_peak / L_s                                          (x_half까지의 할선 기울기)
frac  = alignment.max_slope_window_frac,  τ = alignment.max_slope_slope_tol
```

- σ̂: §8.4 「잡음 기준」과 같은 MAD 추정 σ̂ = 1.4826·median(\|Δy − median(Δy)\|)/√2. 대상 점은 탐색 영역 [x_s, x_half] 안의 1단계 후 **원본 점**(재표본 점이 아님)이고 Δy는 그 이웃 차분. Δx̄ = 같은 점들의 평균 점 간격(x 범위 / (점 수 − 1)).
- w_n의 뜻: 간격 Δx̄로 균일한 점들 위 폭 w 창의 최소제곱 기울기 표준오차 σ̂·√(12·Δx̄/w³)가 τ·k_sec가 되는 폭이다. 창 기울기의 잡음 오차를 원본 점 수·밀도와 무관하게 할선 기울기의 τ 이하로 맞춘다. 1.5의 고정 비율 창은 잡음·점 수(MatNexus `curve_max_points` 5000점 대 원시 20000점)에 따라 k_max가 잡음 첨두로 끌려가는 선택 편향(x₀·k₀)이 있었다. 무잡음 곡선(σ̂ = 0)이면 w = frac·L_s다.
- 상한: w_n > 0.25·L_s이면 w = 0.25·L_s로 자르고 경고 `ALIGN_TOE_WINDOW_CAPPED`(`test_key`·`run_id`)를 낸다. 탐색 영역의 1/4 폭 창으로도 기울기 정밀도 τ를 맞출 수 없을 만큼 잡음이 크다는 뜻이며, k₀(E 초기값)와 원점 x₀의 신뢰도가 낮다. 맞춤은 그대로 진행한다.
- 재표본 점 위 창 점 수 m = max(2, round(w/Δx_r) + 1), Δx_r = L_s/(`filter.presample_points` − 1). m이 재표본 점 수보다 크면 탐색 영역 전체를 한 창으로 본다.
- **해석측은 시험측과 같은 절대 창 폭 w를 쓴다**: 그 응답·run의 시험측 w[m]를 그대로 쓰고, 해석 곡선의 σ̂·Δx̄·L_s로 다시 계산하지 않는다. 해석 곡선은 잡음이 없고 출력 점 간격이 달라서, 따로 계산하면 시험과 다른 폭의 창으로 다른 직선 구간을 고르게 된다. 탐색 영역 ①·k_max·대역 ③·맞춤 ④는 해석 곡선 자신의 값으로 한다. 해석측에는 상한 경고를 내지 않는다.
- (1.6) **④ 창 중심 합집합 근거**: 탄성→소성 꺾임에 걸친 창은 기울기가 탄성과 소성 사이의 중간값이라 대역 0.7 안에 들어오는 일이 많고, 창 전체 합집합의 끝은 항복점을 약 0.4·w 넘는다. 그 구간 원본 점으로 맞추면 k₀가 낮아진다(G2-압축 0.5% 잡음 5000점 −4%, 2000점 −8%). 창 중심까지만 쓰면 꺾임 너머 점이 빠진다. 토우 쪽은 첫 유효 창부터 대역이면 그 창 앞쪽 절반이 이미 직선 위라 시작점까지 쓴다.
- **탄성 단계 비교 구간**(1.6): `toe_method = max_slope`이면 `elastic` 단계(§8 표)는 Ω1 격자 중 x ≤ x_fit_hi − x₀(맞춤 구간 끝을 원점 이동 후 좌표로, = 결과 `window.x_toe_fit_hi`)인 점만 비교한다(나머지 Ω1 격자점은 그 단계의 오차·잔차에서 뺌). 그 점 수 < `elastic_min_raw_points`이면 Ω1 전체를 비교한다. `friction_check`·`plastic`·`joint` 단계와 최종 평가는 Ω1 전체. 근거: §5.1 x_e는 x_fit_hi + w 너머라 Ω1 끝(x_fit_hi − x₀ < x ≤ x_e)은 k₀를 맞춘 직선 구간 밖이고 초기 소성이 섞일 수 있다. 소성이 없는 탄성 전용 카드와 그 구간을 비교하면 E가 편향되므로, 탄성 전용 비교는 k₀를 맞춘 구간 안에서만 한다.
- **탄성 단계 해석측 탐색 범위**(1.6 확정. 1.4–1.5 구현의 계약 해석을 계약에 올림): `elastic` 단계(탄성 전용 카드, §8 표)에서는 해석측 토우 탐색 ①–④를 시험 Ω1 안의 점, 곧 해석 원 x ≤ x_e + max(x₀,exp, 0)인 점(x_e = 시험측 Ω1 상한, x₀,exp = 시험측 3단계 원점 이동량. 시험 원점 이동 전 좌표로 환산한 Ω1 상한)으로 한정한다. 그런 점이 3개 미만이면 한정하지 않는다. 구한 원점 이동량은 해석 곡선 전체에 같게 적용한다. 근거: 탄성 전용 카드로 소성 구간까지 민 곡선은 기하 강화로 기울기가 계속 커져 「가장 가파른 처음 직선 구간」이 탄성 구간 밖에서 잡힌다. `friction_check`·`plastic`·`joint` 단계는 한정하지 않는다.
- **레시피 검사도 같은 규칙**: dry-run 검사([recipe.md §7.2](recipe.md))의 `max_slope` 기울기(verify `max_slope_fit` — `VERIFY_UNITS`·`VERIFY_PENETRATION`·`VERIFY_MESH_CONVERGENCE`의 초기 기울기)도 ①–④와 위 창 폭 규칙을 쓴다. 시험측 곡선이 없으므로 σ̂·Δx̄·k_sec는 그 곡선 자신에서 계산한다(해석 곡선은 보통 σ̂ ≈ 0 → w = frac·L_s). 상한에 걸리면 경고 코드 없이 check `detail`에 적는다. `VERIFY_REFERENCE_CURVE`는 엔진 `align_pair`를 쓰므로 기대 곡선을 시험측으로 두고 위 시험측·해석측 규칙을 그대로 쓴다.

(1.7) **맞춤 구간 직선성 검사와 탐색 영역 축소** (시험측, ①–④ 뒤. 설계 검토 H1):

1.6의 창 폭은 탐색 영역 [x_s, x_half]의 할선 기울기 k_sec를 기준으로 한다. 금속형(σ_y/E ≈ 0.3%)·대변형처럼 탄성 구간이 탐색 영역의 3% 이하이면 k_sec ≪ k₀라 w_n이 항복 변위의 수 배가 되고, 창이 꺾임을 넘어 k₀가 경고 없이 −19 ~ −77% 틀린다(아래 측정 표). 맞춤 구간이 직선인지 검사하고, 아니면 탐색 영역을 줄여 다시 맞춘다.

```
탐색 영역 일반화:  [x_s, x_end], 끝 하중 F_end.   처음: x_end = x_half, F_end = 0.5·F_peak   (1.6과 같음)
                   L_s = x_end − x_s,  k_sec = F_end / L_s,  σ̂·Δx̄ = 영역 안 원본 점 기준,  w 상한 0.25·L_s
직선성 지표:       ρ = k_b / k_a
                   k_a, k_b = 맞춤 구간 [x_fit_lo, x_fit_hi]의 원본 점을 중점 x_m = (x_fit_lo + x_fit_hi)/2 에서 나눈
                   앞쪽(x ≤ x_m)·뒤쪽(x > x_m) 각각의 최소제곱 기울기
판정:              ρ < 1 − knee_tol  →  맞춤 구간에 꺾임(항복)이 들어 있음 → 축소
축소:              x_end ← min( x_fit_hi + w/2 ,  x_s + η·L_s )            (x_fit_hi + w/2 = 대역 창 합집합의 끝)
                   새 끝 점 = x ≤ x_end 인 마지막 원본 점,  F_end = 그 점까지 원본 하중의 최대값
                   ①–④와 창 폭(σ̂·Δx̄·k_sec·상한)을 새 영역으로 다시 계산 → ρ 다시 판정
```

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 검사 생략 | 앞쪽·뒤쪽 원본 점이 각각 3개 미만이거나 k_a ≤ 0이면 ρ 없음 → 축소하지 않는다(1.6 결과 그대로) | — |
| 꺾임 허용 | knee_tol. 직선 구간의 ρ는 잡음 0.5%에서 0.99–1.07, 잡음 2%에서 0.92–1.07, 꺾임을 포함하면 0.03–0.44(측정). 0.10으로 낮추면 과축소로 k₀ +26%가 나오는 시드가 생기고 0.15·0.35는 0.25와 결과가 같다 | `alignment.max_slope_knee_tol`(0.25, 범위 0.1–0.5) |
| 축소 비 | η. 한 번에 적어도 절반으로 줄인다 | `alignment.max_slope_search_shrink`(0.5, 범위 0 < η < 1) |
| 반복 | 최대 `max_iter`회. 측정에서는 1–3회. **0이면 직선성 검사 자체를 하지 않는다**(ρ 계산·축소·`ALIGN_TOE_SEARCH_REDUCED`·`ALIGN_TOE_FIT_NONLINEAR` 모두 없음 = 1.6 동작, 비트 동일) | `alignment.max_slope_search_max_iter`(8, 정수 ≥ 0) |
| 축소 중단(미해소) | `max_iter ≥ 1`일 때만: 새 영역의 원본 점 수 < `alignment.min_raw_points`, 새 영역에서 맞춤 실패(기울기 비정상·유효 창 없음), 또는 `max_iter`회 축소한 뒤에도 ρ < 1 − knee_tol → **마지막으로 성공한 맞춤**을 쓰고 경고 `ALIGN_TOE_FIT_NONLINEAR`(`test_key`·`run_id`, context `{rho}`). k₀·x₀·Ω1 경계를 신뢰할 수 없다는 뜻이며 잡은 진행한다 | — |
| 축소 경고 | 축소가 1회 이상 일어난 run마다 경고 `ALIGN_TOE_SEARCH_REDUCED`(`test_key`·`run_id`, context `{reductions, search_ratio}`, search_ratio = 최종 L_s / 처음 L_s). **탄성 구간이 짧은 재료(금속형)·대변형 곡선이라는 표시이며, 이 조합의 E는 판정 기준 밖이다**(사용자 결정 2026-12-01: G4 압축 대상은 폴리머만) | — |
| F_peak 기준 문턱 | `contact_force_ratio`·F_peak, §5.1 등은 곡선 전체 F_peak 그대로 | — |
| 상한 경고 | `ALIGN_TOE_WINDOW_CAPPED`는 최종 영역 기준으로 1회 | — |
| 해석측 | 직선성 검사·축소를 하지 않는다(시험측 w 사용 규칙 그대로). 시험측이 축소된 run이면 해석측 탐색을 해석 원 x ≤ x_srch + max(x₀,exp, 0)인 점으로 한정한다(x_srch = 시험측 최종 x_end − x₀,exp, 원점 이동 후 좌표). 그런 점이 3개 미만이거나 한정 끝이 해석 자신의 x_half보다 뒤면 한정하지 않는다. 한정된 영역의 F_end = 그 점들의 최대 하중. `elastic` 단계 한정(x_e 기준)과 함께면 더 좁은 쪽 | — |
| 레시피 검사 | dry-run `max_slope_fit`(recipe.md §7.2)도 같은 검사·축소를 그 곡선 자신에 적용한다(무잡음 금속형 공칭 0.6 곡선은 축소 없이 k₀ −18%, 축소 1회로 +0.45%). 미해소면 check `detail`에 적는다 | — |
| 기록 | 결과 `window.x_toe_search_hi`(x_srch, 축소 없으면 x_half − x₀; run 평균), `window.toe_search_reductions`(run 최대, result.md §4.1) | — |

측정(`tests/fixtures/optim/cmp_g2_lttb.py`, 원기둥 h₀/D₀ = 1, μ = 0.1, 정렬 시드 1–5, k₀는 같은 규칙의 무잡음 곡선 대비 편차 중앙값(최대 절대값), 1.7 열은 §5.4 보정 포함):

| 재료·공칭 변형률·잡음 | 곡선 | 1.6 k₀ | 1.7 k₀ | 처음 ρ | 축소 횟수 | 1.7 w / 항복 변위 |
| --- | --- | --- | --- | --- | --- | --- |
| 폴리머 σ_y/E 1.8%·0.4·0.5% | 균일 5000 / 원시 2만 | +0.2%(0.7) / −0.0%(0.3) | 같음(비트 동일) | 1.01–1.04 | 0 | 0.54 / 0.33 |
| 폴리머·0.4·0.5% | LTTB 2만 → 5천 | −0.0%(0.8) | +0.0%(0.8) | 1.00–1.03 | 0 | 0.52(1.6: 0.96) |
| 폴리머·0.6·0.5% | LTTB 2만 → 5천 | **−22.0%**(22.9) | +0.6%(1.2) | 1.00–1.01 | 0(§5.4 보정으로 해소. 보정 없이 축소만 쓰면 1회, +0.7%) | 1.39 |
| 폴리머·0.4·2% | 균일 5000 | +0.5%(3.0) | 같음 | 0.94–1.04 | 0 | 1.14(상한) |
| 금속형 σ_y/E 0.28%·0.4·0.5% | 원시 2만 | **−19.0%**(21.7) | +0.4%(1.1) | 0.36–0.44 | 1 | 0.58 |
| 금속형·0.4·0.5% | 균일 5000 | **−51.9%**(53.4) | −0.9%(2.0) | 0.06–0.08 | 1 | 1.03(상한) |
| 금속형·0.4·0.5% | LTTB 2만 → 5천 | **−77.1%**(77.2) | +0.5%(1.1) | 0.06–0.09 | 1 | 0.97(상한) |
| 금속형·0.4·0.1% | LTTB 2만 → 5천 | **−19.6%**(20.0) | +0.2%(0.3) | 1.00–1.02 | 0(§5.4 보정으로 해소) | 1.38 |
| 금속형·0.6·0.5% | 원시 2만 / 균일 5000 | −71.8% / −84.7% | −0.4%(0.5) / −1.5%(4.6) | 0.07–0.12 | 1 / 2 | 1.52 / 0.65 |
| 금속형·0.4·2% | 균일 5000 | −83.1% | −2.1%(12.8) | 0.09–0.13 | 2 | 0.62(상한) |
| 금속형·0.1·0.5% | 전 경로 | +0.1 ~ +0.3%(0.6) | 같음(균일·원시 비트 동일) | 0.99–1.02 | 0 | 0.13–0.23 |

G2-압축 폴리머 픽스처 구성(h₀/D₀ 0.5–2.0, μ 0.05–0.3, 공칭 0.02·0.4, 5000·2000점, 시드 1–13 = 208 곡선)과 O-26 (i)에서는 ρ = 0.99–1.07로 축소가 한 번도 일어나지 않고 맞춤 결과가 1.6과 비트 동일하다. O-26 (ii)(금속형 공칭 0.4, 잡음 0.5%)는 13시드 모두 축소 1회(k₀ −53% → −1.0%, 최대 2.5%)라 판정값을 다시 확인한다(O-41). 전체 식별(O-23 구성 `mat024_table`, 13시드, 금속형 공칭 0.4): 원시 2만 점 |E| 중앙/최대 0.46/1.43%·테이블 1.57/2.32%·J/J(참값) ≤1.054, 균일 5000점 0.82/2.28%·1.44/2.56%·≤1.049, LTTB 0.56/2.26%·1.42/2.97%·≤1.030(1.6은 E −16 ~ −78%, J/J(참값) 1.7–6.2). 금속형은 테이블·J 기준은 충족하지만 E는 5000점 경로에서 O-22 수준(중앙 0.5%·최대 1.5%)에 못 미친다 — 경고 `ALIGN_TOE_SEARCH_REDUCED`가 붙은 결과의 E는 기준 밖으로 둔다.

`max_slope`의 x_fit_hi(④의 창 중심 기준 끝, 원점 이동 후 좌표. §5.1의 +w를 더하지 않은 값)는 결과 `metadata.tests[].window.x_toe_fit_hi`로, (1.6) 시험측 창 폭 w는 `window.x_toe_window_m`로 기록한다(둘 다 run이 여럿이면 run 평균, result.md §4.1).

### 5.3 해석 출력 간격 규칙 `region` (1.7, 7단계)

1.6까지의 Δx_min(Ω1·Ω2 격자 간격의 전체 최소값)은 직선인 탄성 구간의 조밀한 격자 간격을 전 구간 implicit 최대 증분(`mo_dtmax` = `mo_dtout`)으로 강제했다. Ω1이 비교 구간의 1–7%인 압축에서 평가 1회에 1,700–11,000 스텝이 된다(설계 검토 H3). 탄성 구간은 직선이라 격자점마다 출력이 필요하지 않다.

```
run·응답마다:  Δx_out = min( Δx_Ω2 / k ,  (x_e − X_l) / n_e )          Ω1·Ω2가 모두 있을 때(x_e − X_l > 0, N2 > 0)
               Δx_out = Δx_Ω2 / k                                      Ω1이 빈 구간(x_e ≤ X_l)일 때 — 0 간격 방지
               Δx_out = Δx_Ω1 / k                                      Ω2 = ∅ 일 때 (1.6과 같음)
               n_e = max( output_elastic_min_steps ,  4·toe_fit_min_points )   (적용값, 12-03 메인 결정)
케이스:        Δx_out,case = min over run·응답,   dt_out = Δx_out,case / v   (v = mo_dend/mo_tend; 시간 기준축은 Δt 그대로)
스텝 상한:     n_step = mo_tend / dt_out > output_max_steps  →  dt_out = mo_tend / output_max_steps, 경고 OUTPUT_INTERVAL_CAPPED
dt_max = dt_out,  dt_plot = mo_tend / solver.d3plot_frames (불변)
```

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| Δx_Ω2 | Ω2 격자 간격(= (X_u − x_e)/N2, 5단계) | `alignment.output_oversample` k(4) |
| 탄성 구간 스텝 수 n_e | Ω1에 출력 점이 최소 n_e개. 해석측 `max_slope`·`force_window` 맞춤이 원본 점 `toe_fit_min_points`(5)개 이상을 요구하고, `elastic` 단계 해석측 `max_slope` 탐색은 Ω1 안(x ≤ x_e, §5.2 「탄성 단계 해석측 탐색 범위」)으로 한정돼 탐색 영역이 x_half ≈ x_e/2까지, 맞춤 구간(④ 창 중심)은 그보다 더 좁다. 그래서 **적용값** n_e = max(설정값, 4·`toe_fit_min_points`)로 하한을 `toe_fit_min_points`에 연동한다(12-03 메인 결정. 1.7 초안의 2·`toe_fit_min_points` + 2 = 12는 금속형(Ω1 ≈ 1%)에서 해석측 맞춤 원본 점이 4개로 모자라 해석측 k₀가 없고 원점이 어긋나 탄성 단계 E가 편향됐다 — 측정: 금속형 공칭 0.4 시드 1–3 균일 5000점·LTTB \|E\| −17 ~ −18%·J/J(참값) 3.3–4.9, 원시 2만 점 13시드 중 시드 12 J/J(참값) 4.24. n_e 20이면 \|E\| ≤2.2%·J/J(참값) ≤1.06). 설정값이 작으면 올려 쓰고 오류를 내지 않는다 — 1.6 설정 파일에 `toe_fit_min_points`를 올려 둔 설치도 업데이트 후 그대로 로드된다. 설정값 자체의 범위 밖(정수 1–1000 밖)은 설정 로드 오류. 결과 `cases[].output_steps`는 적용값으로 계산한 스텝 수 | `alignment.output_elastic_min_steps`(**20**, 12-03 메인 결정 — 1.7 초안 12, 범위 1–1000) |
| 스텝 수 상한 | null이면 상한 없음. 상한에 걸리면 Ω2 출력이 격자보다 성겨져 6단계 선형 보간 오차가 늘 수 있으므로 경고 `OUTPUT_INTERVAL_CAPPED`(`test_key`, context `{steps_requested, steps_applied}`)를 낸다. G3 스텝 수·평가 시간 실측 뒤 기본값을 정한다 | `alignment.output_max_steps`(null) — **G3 확인 항목 G3-15** |
| 규칙 선택 | `region`(1.7 기본) \| `grid_min`(1.0–1.6 규칙, 7단계 표). `alignment.*`라 `config_hash`에 들어간다 | `alignment.output_rule`(`region`) |
| 적용 범위 | 엔진 케이스 구성, explicit 재현 검사의 mo_dtout 재계산(§8.1), dry-run 검사(recipe.md §7.2 — 시험 곡선이 없으므로 x_e 대신 X_u·`grid_points` 근사를 그대로 쓰고 `output_max_steps`만 적용) | — |
| 기록 | 결과 `metadata.tests[].cases[].output_steps`(= mo_tend/dt_out 반올림, result.md §4.1) | — |

측정(대리모델, O-23 구성 `mat024_table` 13시드, 스텝 수는 계산값): 폴리머 픽스처(Ω1 = 비교 구간의 6.8%) 1,711 → 729스텝(Ω2 간격이 지배, n_e 8–30에서 같은 값), 테이블 노드 오차 중앙/최대 1.65/3.39% → 1.33/3.39%, |E| 0.29/0.97% → 0.31/0.95%, J/J(참값) 최대 1.034 → 1.032. 금속형(Ω1 ≈ 1%, §5.2 축소 적용) 약 10,900 → n_e = 12에서 약 1,100, n_e = 30에서 약 2,800스텝(5시드, 테이블 최대 1.9–2.0%로 차이 없음). (12-03 재측정, 원시 2만 점 시드 1–5 엔진 전처리 `cases[].output_steps` 중앙값(범위): `grid_min` 11,391(11,019–11,531) → n_e 12 1,178(1,140–1,193) · **n_e 20(기본) 1,964(1,900–1,988)** · n_e 30 2,946(2,850–2,982). n_e 20 테이블 최대 2.1%. 12-03 F 정정: 처음 적은 11,257·1,165·1,941·2,911은 중앙값이 아니라 시드 3의 값.) 굽힘(Ω1 20–30%)은 Δx_Ω2/k가 지배해 1.6과 같은 간격이다. **조건**: 1.6 규칙(Δx_min = min(Δx_Ω1, Δx_Ω2)/k)과 같아지는 것은 케이스의 모든 run·응답에서 Ω1 점 수가 하한으로 올라가지 않을 때, 곧 round(N·f) ≥ `elastic_min_points`(f = (x_e − X_l)/(X_u − X_l) < 0.5, 기본 N = 200·하한 30이면 f ≥ 0.15)일 때뿐이다 — 그러면 Δx_Ω1 > Δx_Ω2라 두 규칙 모두 Δx_Ω2/k다. N·f < 30인 곡선(굽힘이라도 탄성 구간이 짧은 경우)은 1.6이 Ω1 간격을 쓰고 1.7은 Ω2 간격을 써서 출력 간격이 바뀐다. G2 굽힘 픽스처는 f = 0.2–0.3이라 같은 간격(O-43). 실제 솔버의 스텝당 시간·수렴 거동은 G3에서 확인한다.

### 5.4 잡음 추정 σ̂와 백색성 비 R (1.7)

§5.2 창 폭 w_n과 §8.4 잡음 기준 ν_t가 쓰는 이웃 차분 MAD 추정은 백색 잡음·균일 표본을 전제한다. LTTB 축약 곡선(MatNexus `/curve`)은 버킷마다 잡음 극값을 골라 이웃 차분이 커지고 σ̂가 2.4배(2만 → 5천 점)–3.8배(10만 → 5천 점) 과대 추정된다(설계 검토 H2). 사용자 결정(2026-12-01): 시험 곡선 원천은 원본(§13.1, api.md §4.5). 축약 곡선이 들어오면 검출·경고하고 σ̂를 보정한다.

```
σ̂_d(Y) = 1.4826·median(|ΔY − median(ΔY)|)/√2                         (1.6까지의 σ̂. ΔY = 이웃 차분)
σ̂_b(Y) = √m · 1.4826·median(|ΔȲ − median(ΔȲ)|)/√2                    (Ȳ = 앞에서부터 연속 m점씩 묶은 블록 평균, 남는 끝 점은 버림)
R      = σ̂_d(Y_all) / σ̂_b(Y_all)                                       (Y_all = 1단계 후 하중 구간 전체 원본 점의 하중)
```

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 계산 단위 | run·곡선 응답마다 1회(시험측, 잡 시작 시). 블록 수 ⌊n/m⌋ < `noise_min_blocks`이거나 σ̂_d = 0 또는 σ̂_b = 0이면 R 없음(보정·경고 없음) | `alignment.noise_block_points` m(8, 정수 ≥ 2), `alignment.noise_min_blocks`(32, 정수 ≥ 2) |
| 판정 | R > `noise_ratio_max` → 비백색(축약 의심). 경고 `CURVE_NOISE_NOT_WHITE`(`test_key`·`run_id`, context `{noise_ratio}`). 1.6 동작(보정 끔)은 충분히 큰 값(예: 1e9)으로 준다 | `alignment.noise_ratio_max`(1.5, ≥ 1) |
| 보정 | 비백색이면 §5.2의 σ̂와 §8.4의 σ̂_r을 **σ̂_d(해당 구간) / R**로 바꾼다(구간별 σ̂_d는 종전 정의 그대로 — 탐색 영역 또는 Ω2). R ≤ `noise_ratio_max`이면 1.6과 같은 값(비트 동일) | — |
| 낮은 R | R < 1(평활·저역 통과된 곡선, 무잡음 곡선)은 판정하지 않는다. 무잡음 합성 곡선은 R ≈ 0.04로 나온다(σ̂_d가 곡선 곡률만 반영) | — |
| 기록 | 결과 `metadata.tests[].window.noise_ratio`(run 평균, R 없는 run 제외, 전부 없으면 null), `runs[].curve_source`(result.md §4.1) | — |
| 레시피 검사 | dry-run 검사(recipe.md §7.2)의 `max_slope` 기울기는 해석 곡선이므로 R 판정을 하지 않는다 | — |

측정(`tests/fixtures/optim/cmp_g2_lttb.py`와 G2-압축 픽스처 구성, 잡음 0.5%, 시드 1–13, R은 곡선 전체): 균일 5000점 0.85–1.08, 균일 2000점 0.76–1.18, 원시 20000점 0.93–1.01, O-26 (i)(공칭 0.01) 0.71–0.85 — 백색 잡음 곡선은 모두 1.5 미만이라 보정이 발동하지 않는다. LTTB 2만 → 5천 점 1.90–2.91(잡음 0.1%·공칭 0.1 포함), 1만 → 5천 점 1.57–1.87, 10만 → 5천 점 4.34–5.13, 2만 → 2천 점 3.12–3.77. 7500 → 5천 점은 1.22–1.47로 판정에 걸리지 않고 σ̂가 1.37배 과대인 채로 남는다(경계, 창 폭 영향 1.23배). 보정 후 탐색 영역 σ̂/σ(가한 값) 중앙값(범위): 2만 → 5천 점 0.97(0.83–1.30), 1만 → 5천 점 0.99, 10만 → 5천 점 0.81(0.75–0.89). 보정 전은 2.4·1.7·3.8. 블록 추정을 탐색 영역 안에서 직접 쓰지 않는 이유: 탐색 영역은 꺾임을 포함해 블록 평균 차분이 곡률을 잡음으로 읽는다(균일 5000점에서 σ̂_b/σ = 1.16–2.15). 곡선 전체에서 비 R만 구해 구간 σ̂_d를 나눈다.

**입력 원천 표기**(api.md §4.5, [plugins.md §4.5](plugins.md) `RunRecord.specimen_meta.curve_source`): `original`(장비 원본 표본) \| `downsampled`(축약·재표본) \| null(모름). `downsampled`이면 R과 무관하게 경고 `CURVE_DOWNSAMPLED_INPUT`(원본 제출 권고)을 낸다. 표기는 경고와 기록에만 쓰고 수치 규칙은 R로만 정한다(표기가 틀려도 결과가 같다).

### 5.5 입력 곡선 원천과 변환 책임 (1.7)

사용자 결정(2026-12-01·2026-12-02): 시험 곡선 원천은 장비 원본 표본이다. 원본은 두 경로로 들어온다 — inline 제출(api.md §4.5)과 MatNexus `/source` 직접 조회(api.md §4.5.2). MatNexus `/curve`(LTTB, ≤ `matnexus.curve_max_points` 5000점)는 원본 행 수가 상한 이하일 때만 무손실이다. 곡선이 엔진에 닿기 전의 변환은 Backend 책임이고, 엔진·TestSpec 규칙(§5, §13)은 원천과 무관하게 같다.

| 단계 | 담당 | 규칙 |
| --- | --- | --- |
| 원천 선택 | Backend(`matnexus/`) | 요청 `tests[].source_fetch`(api.md §4.5.2, 생략 = 설정 `matnexus.source_fetch`): `off` = `/curve`만(1.6 동작), `auto`(기본) = `/curve`가 축약이면 `/source`, 원본 내용 문제(`SOURCE_*`)나 `/source` 전송 실패(연결·시간 초과·5xx — 사용자 결정 E1)면 `/curve`로 대체하고 경고 `SOURCE_FETCH_FALLBACK`(context `reason`으로 구분), `require` = 원본 내용 문제 400·전송 실패 502. `/curve` 자체(1단계)의 실패는 모드와 무관하게 1.6 규칙. inline run에는 해당 없음 |
| 원본 파일 → 표 | Backend | 1.7 지원 범위만 읽는다(api.md §4.5.2 「지원 범위」 — MatNexus 파서 동작에 맞춘 규칙: 연속 두 수치 줄에서 표 시작, 그 위 두 줄 = 이름·단위, 칸 수가 같은 줄은 파일 끝까지 표, 수로 읽히지 않는 칸은 결측). 그 밖은 `SOURCE_FORMAT_UNSUPPORTED` |
| 단위 | Backend | 열마다 단위 줄의 기호(한 겹 괄호 벗김, `sec` 등 별칭)로 SI 환산(api.md §4.5.2 단위 표). 표에 없는 단위의 열은 열 대응 후보에서 뺀다 |
| 열 대응 | Backend | **열 이름으로 정하지 않는다**(장비·부서 설정마다 다르고 MatNexus 형식 프로파일 소관). 같은 run의 `/curve` 응답과 값으로 대조한다. **허용치**: 채널 c의 SI 값 u(원본 열)와 v(`/curve`)가 같다 ⇔ \|u − v\| ≤ r·(\|v\| + S_c), r = `matnexus.source_match_rel_tol`(1e-6), S_c = 그 채널 `/curve` 값의 최대 절댓값(절대항 r·S_c가 0 근처 값 — 첫 점의 변위·하중 0 등 — 을 받친다; 같은 파일 같은 문자열을 두 쪽이 따로 환산한 부동소수 차만 허용하는 크기). **쌍 대응**: 열 쌍 (a, b)가 채널 쌍 (c, `force`)에 대응한다 ⇔ `/curve(c, force)` 점 전부가 순서를 지키며 (a, b) 행(어느 한 칸이라도 결측인 행은 뺌)의 부분열로 나타나고, 첫 점·끝 점이 그 첫 유효 행·끝 유효 행이다(LTTB는 원본 행을 고르기만 하고 첫·끝 점을 유지한다). **같은 열**: 두 열이 표의 모든 행에서 허용치 안으로 같고 결측 위치가 같으면 한 열로 보고 열 번호가 작은 열을 쓴다(예: 같은 변위를 `mm`·`m`로 함께 적은 열 — 환산 뒤 값이 같다). 서로 같지 않은 열 둘 이상이 대응하면 모호하다. **필수 채널**(api.md §4.5.2 6) = `force`와 TestSpec 변위 채널 규칙(§6 굽힘·§13.3 압축)이 그 run의 채널 목록에서 **실제로 고를** x 채널 하나: 필수 x 채널의 대응 쌍이 `force` 열 b를 정하고, 다른 채널은 b를 고정한 채 a만 찾는다. 표 행 수 ≠ `/curve`의 `row_count`, 필수 채널의 대응 없음·모호 → `SOURCE_FORMAT_MISMATCH`(`auto`는 `/curve`로 대체 + 경고, `require`는 400). 필수가 아닌 채널(다른 x 후보·`time`)은 대응되면 원본 열로 싣고, 대응이 없거나 모호하면 버리고 `conditions["_dropped_channels"]`에 적는다(오류 아님) — MatNexus가 계산해 만든 x 채널(예: 압축 `strain`이 원본에 열로 없음)은 필수가 아니면 이렇게 빠지므로 원본 경로를 막지 않는다 |
| 점 수 상한 | Backend | inline: 채널당 `api.inline_max_points`(200000) 초과 400 `CURVE_TOO_MANY_POINTS`. `/source`: 파일 바이트 > `matnexus.source_max_bytes`(받기 전 메타 판정과 받는 중 누적 판정 둘 다 — 넘는 순간 끊는다) 또는 표 행 수 > `matnexus.source_max_points`(200000)이면 `SOURCE_TOO_LARGE`. 어느 경로도 서버가 점을 줄여 받지 않는다 |
| 재표본 | 엔진만 | Backend·TestSpec은 점을 줄이거나 재표본·평활하지 않는다. `RunRecord.channels`는 원본 행 그대로(SI). TestSpec `map_run`은 1.6 그대로(채널 선택·부호 정규화·x = ε·L_b, §13.3). 재표본은 엔진 정렬 안에서만 한다: §5.2 ①의 `filter.presample_points` 균일 재표본(창 탐색 전용 — 최종 직선 맞춤과 σ̂는 원본 점), §5 5·6단계 격자 보간 |
| 표기 | Backend → 엔진 | `specimen_meta.curve_source`: `/source` 경로 = `original`, `/curve` 경로는 응답 `row_count` > `matnexus.curve_max_points`이면 `downsampled`, 아니면 `original`(`row_count`가 없는 응답은 점 수 ≥ `curve_max_points`이면 `downsampled` — api.md §4.5.1). `specimen_meta.curve_fetch` = `source` \| `curve`(inline은 키 없음). 대체가 일어나면 `specimen_meta.source_fallback = {reason, cause, ...}`(api.md §4.5.2 경고 context와 같은 객체 — `reason`은 `SOURCE_*` 코드 또는 `UPSTREAM_UNAVAILABLE`, 엔진이 결과 경고 `SOURCE_FETCH_FALLBACK`의 context로 옮기고 `run_id`는 경고 최상위 필드). 셋 다 `fetched_hash` 밖 |
| 해시 | Backend | `fetched_hash` 식은 1.6 그대로(채널·치수). `/source`로 받은 run은 채널 값이 1.6(`/curve` 축약)과 달라 해시가 바뀌고 `input_hash`도 바뀐다 — 「같은 input_hash → 같은 결과」 규칙은 유지 |

## 6. 변위 채널 선택 (굽힘)

| `displacement_channel` | 규칙 |
| --- | --- |
| `auto` (기본) | **크로스헤드(`displacement`) 기본**(결정 2026-11-08). `testspec.bending.prefer_deflection`(기본 false)을 켜고 `deflection` 채널이 있을 때만 처짐계. `displacement`가 없고 `deflection`만 있으면 처짐계(경고 없이) |
| `displacement` | 크로스헤드 사용, 컴플라이언스 보정 적용 |
| `deflection` | 처짐계 사용, 보정 생략. 채널 없으면 400 `DISPLACEMENT_CHANNEL_UNAVAILABLE` |

(1.4) 압축의 변위 채널 규칙(크로스헤드 기본 + 컴플라이언스 보정, `strain` 옵션)은 §13.3. 아래 표와 문단은 굽힘 전용이다.

처짐계를 쓰면 응답의 `axis = deflection`이고 해석측 x 추출기는 매니페스트 `responses[].alt_axes.deflection`(보통 `nodout_rel_disp`: 시편 중앙 하면 노드 − 지지점 기준)을 쓴다. 매니페스트에 `alt_axes.deflection`이 없으면 400 `DISPLACEMENT_CHANNEL_UNAVAILABLE`.

## 7. 컴플라이언스 보정

```
δ_spec(i) = δ_crosshead(i) − C · F(i)        [m] = [m] − [m/N]·[N]
```

| 항목 | 규칙 |
| --- | --- |
| C 출처 | 레시피 매니페스트 `compliance.value_m_per_n`(장비+지그 교정값). **식별 변수가 아니다**(E와 비식별) |
| 적용 주체 | **엔진 정렬 1단계 (c)에서만** 적용(원점 정렬 전, (1.6) (d) 제하 판정·누적 최대 필터 **다음** — 보정 후에는 x 안정 정렬만, §5 1단계). `TestSpec.map_run`은 C를 `TestData.compliance_m_per_n`에 실어 전달만 하고 x를 바꾸지 않는다. 이중 적용 금지(계약 테스트 T6이 map_run 결과의 x가 원 채널과 같음을 검사). 해석측에는 적용하지 않음(지그 강체) |
| C 없음 | 보정 없이 실행, 경고 `COMPLIANCE_MISSING`("E 신뢰도 낮음"), 결과 `metadata.compliance.applied=false` |
| 처짐계 | 보정 생략, `compliance.applied=false`, `reason="deflectometer"` |
| (1.4) C 식별(압축 옵션) | 시험측 보정 생략(`applied=false`, `reason="identified"`). 대신 엔진이 매 평가 **해석측** x에 C·F_sim을 더해(x_sim ← x_sim + C·F_sim, 1단계 (c) 위치 — (1.6) 해석측도 (d) 다음, 더한 뒤 안정 정렬) 원 크로스헤드 곡선과 비교한다 — 시험측 전처리를 잡 시작 시 1회로 고정하는 규칙(§2)을 지키기 위함. §13.5.1 |
| (1.4) 압축계·신율계(`strain` 채널) | 보정 생략, `compliance.applied=false`, `reason="compressometer"`(기준 길이 = 초기 높이) 또는 `"extensometer"`(기준 길이 = 요청 게이지 길이). §13.3 |
| 장비 불일치 | 매니페스트 `compliance.instruments`가 있고 run의 `instrument`가 목록에 없으면 경고 `COMPLIANCE_INSTRUMENT_MISMATCH`(보정은 적용) |
| 보정 후 검사 | (1.6) 보정 δ(정렬 전)에 δₖ < max(δ₀..δₖ₋₁) − `unload_tol_rel`·(보정 후 하중 구간 δ의 범위 max δ − min δ — 1단계 (d)를 통과한 점들의 보정값 기준. 원 곡선 전체 x범위가 아님)인 점이 있으면(C 과대 의심) 경고 `COMPLIANCE_NONMONOTONIC`. 점은 자르지 않고 1단계 안정 정렬로 처리한다(제하 판정은 이미 원 x에서 끝남). 1.5까지는 경고 후 1단계 (d)로 잘랐다 |

## 8. 목적함수와 다중 시험 결합

run r, 응답 i(곡선), 구간 k ∈ {1: 탄성 Ω1, 2: 소성 Ω2}, 격자점 g. G_k = Ω_k 격자점 전체, G_k^sim = 그중 해석 범위 안(6단계).

```
e_{r,i,k} = sqrt( Σ_{g∈G_k^sim} (F_sim(g) − F_exp(g))² ) / sqrt( Σ_{g∈G_k} F_exp(g)² )      (Ω_k=∅이면 0)

J_{r,i} = Σ_k w_k · e_{r,i,k}  +  λ_s · s_{r}                                              (plan 식 + 8단계)
          w_k = window.region_weights 또는 objective.region_weights {elastic: 1.0, plastic: 1.0}
          λ_s = objective.shortfall_penalty

스칼라 응답:  J_{r,i} = |s_sim − s_exp| / max(|s_exp|, objective.scalar_floor)
  (1.4) scalar_baseline s₀가 있으면:
              J_{r,i} = |s_sim − s_exp| / max(|s_exp − s₀|, objective.scalar_baseline_floor_rel·|s₀|, objective.scalar_floor)
  (1.4) evaluate_at = final_x 이면 s_sim = 해석 이력 s(x)를 run r의 x_final,r에서 선형 보간한 값.
        x_final,r = 시험 곡선의 1단계 결과(단조 하중 구간 → 컴플라이언스 보정·정렬 → 중복 처리, (1.6) 순서 §5)의 마지막 점 x
                    (3단계 원점 이동 후, 4단계 절단 전).
        해석이 x_final,r에 못 미치면 J_{r,i} = objective.failed_run_J(그 평가 penalized).
  (1.4) 스칼라 응답은 s_exp가 있는 run만 평균에 넣는다(mean_r는 그 run들에 대해서만). 하나도 없으면 그 응답은 시험에서 빠진다(Σ_i w_i에서도 제외).

시험 t:       J_t = Σ_i w_i · mean_r(J_{r,i}) / Σ_i w_i
잡 전체:      J   = Σ_t W_t · J_t / Σ_t W_t          (W_t = tests[].weight)
```

(1.4) 잔차 벡터(plugins.md §4.1 잔차 전달 규약·§9.3 진단)에서 스칼라 응답은 run마다 원소 1개: √(scale·w_i)·(s_sim − s_exp)/(위 J 식의 분모). 곡선 잔차 뒤, 같은 시험·run 순서로 붙인다. 요청 `tests[].region_weights`(api.md §4.2)가 있으면 그 시험의 w_k는 그것이 `window.region_weights`보다 우선한다.

| 규칙 | 내용 | 설정 키(기본) |
| --- | --- | --- |
| 탄성 단계 | w_plastic = 0 으로 계산(Ω1만). **해석은 탄성 전용 카드로 한다**: identify 슬롯의 `NeutralMaterial`에서 `table`을 제거해(MAT_001 등가) 넘긴다 — σy 초기값이 탄성 구간 곡선을 왜곡해 E가 편향되는 것을 막기 위함. fixed 슬롯은 기준 카드 그대로. (1.6) `toe_method = max_slope`이면 Ω1 중 x ≤ x_fit_hi − x₀인 격자점만 비교(§5.2 「탄성 단계 비교 구간」, 점 수 < `elastic_min_raw_points`면 Ω1 전체). (1.8) `femu` 모드와 direct 적용 밖 잡(모드 B·frustum·stp 등, §8.9.1)만 이 단계를 돈다 | — |
| (1.8) 탄성 직접 산정 | direct 모드(기본, §8.9.1)에서는 elastic 단계 대신 FE 평가 없는 `elastic_direct` 상(phase)이 E를 곡선에서 정한다(§8.9). J 식은 쓰지 않는다 | `engine.elastic_method`(`direct`) |
| 소성 단계 | 위 식 그대로(E 고정 — (1.8) direct 모드는 각 시험 FE에 자기 모듈러스 종류의 E_d,k, §8.9.10) | — |
| 공동 재정밀화 단계(1.2) | 위 식 그대로, E와 소성 식별 변수를 함께(§8.2) | `engine.stages.joint.*` |
| 정칙화(1.2) | **J는 데이터 잔차만이다(정의 불변)**. 테이블 정칙화 항 J_reg(§8.3)는 최적화기에 넘기는 목적값(`EvalOutcome.J` = J + J_reg, 잔차 벡터에 정칙화 잔차 추가)에만 더한다. history·결과의 `J`, `best_J`, `residuals`는 J_reg를 포함하지 않으며 J_reg는 `J_components.regularization`에 따로 기록 | `material.mat024_table.smoothing_weight` |
| 해석 실패 | 곡선을 못 얻으면 J_{r,i} = `objective.failed_run_J`. 부분 곡선이 있으면 위 식 + 범위 부족 페널티 | `objective.failed_run_J`(10.0) |
| 시간 초과 | 실패와 같음(부분 곡선 사용) | 요청 `budget.run_timeout_s`, 기본 `solver.run_timeout_s` |
| 케이스 공유 | 같은 케이스(§9.1)의 run들은 하나의 해석 곡선과 각자 비교 | — |
| 스칼라 하한 | 0 나눗셈 방지 | `objective.scalar_floor`(1e-12) |
| (1.4) 스칼라 기준값 하한 | `scalar_baseline` 분모 하한(변화량이 거의 0인 run에서 J 폭주 방지) | `objective.scalar_baseline_floor_rel`(0.01) |
| (1.4) 마찰 민감도 체크 | `elastic`과 `plastic` 사이 `friction_check` 단계(§8.4). μ 변수가 있는 시험만 | `engine.stages.friction_check.enabled`(true) |
| (1.7) 단계 최적·정체·채택의 기준값 | 한 잡 안에서 「단계 최적 선택」(1.2–1.6: J + J_reg), 「정체 판정」(같음), 「joint 채택」(J)이 `lsq`가 실제로 줄이는 값과 달랐다(설계 검토 M1). 1.7: 셋 모두 **선택 목적 Φ = ‖r‖² = Σ r_g²**(최적화기에 넘기는 잔차 벡터 전체, 정칙화 잔차 포함 — plugins.md §4.1 잔차 전달 규약. `elastic` 단계는 정칙화 없음)로 통일한다. 유효 평가 우선 규칙은 그대로(유효 평가가 무효 평가보다 항상 앞). **J의 정의와 보고 값(history·결과 `J`·`best_J`·`residuals`)은 바뀌지 않는다.** `EvalOutcome.J`(= J + J_reg)도 그대로 넘긴다(스칼라 모드 최적화기용). 결과 `termination.per_stage.*.best_objective_sq` = 단계 최적점의 Φ. **기본 켬(사용자 결정 2026-12-02)** — G2 재판정(module-boundaries.md O-48)에서 굽힘 O-5가 기준을 넘으면 이 키부터 1.6 규칙으로 되돌려 원인을 가른다 | `engine.selection_objective`(`residual_sq`; `j_plus_reg` = 1.2–1.6 규칙) |
| (1.7) 연속 실패 차단 | 곡선 없는 평가가 연속 n_f회면 잡 실패 `CONSECUTIVE_RUNS_FAILED`(§8.8, 사용자 결정 2026-12-02: 실패로 종료) | `engine.abort_consecutive_failures`(5, 정수 ≥ 0, 0 = 끔) |

### 8.1 explicit 재현 검사 (1차 옵션, 경고 전용)

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 실행 조건 | 요청 `explicit_check.enabled` 또는 `verify.explicit_check.enabled`(false). 대상 시험 `explicit_check.tests`(생략 시 전체) | `verify.explicit_check.enabled` |
| 위치 | `phase=finalize`의 왕복 검사(result.md §4.9) **이후**, 결과 저장 전. 식별 θ는 바꾸지 않음(검사만) | — |
| 카드 | 최종 슬롯 카드(`card_blocks`, 탄소성 테이블 포함) 그대로 | — |
| 요소 정식화 | `RunOverrides.section_by_slot`: elform·hourglass를 낙하 모델과 같게(예: 저감적분 hex ELFORM 1 + IHQ 6). 시편 메시는 케이스의 기존 메시 재사용(topology와 elform이 맞지 않으면 사전 400) | `verify.explicit_check.elform`(1), `verify.explicit_check.hourglass.ihq`(6), `verify.explicit_check.hourglass.qm`(0.1) |
| 해석 | explicit 고정, fallback 없음, **질량 스케일링 금지**(`forbid_mass_scaling=True`). 하중 경로: mo_dend 같음, mo_tend = mo_dend / v_chk, mo_dtout = 정렬 7단계를 같은 격자로 다시 계산 | `verify.explicit_check.loading_velocity_m_s`(0.5), `verify.explicit_check.run_timeout_s`(null → `solver.run_timeout_s`) |
| 준정적 확인 | `glstat_ratio`(KE/IE) 최대 > 상한이면 경고 `EXPLICIT_CHECK_KE_HIGH`(지표는 그대로 기록) | `verify.explicit_check.max_ke_ratio`(0.05) |
| 지표 | 같은 격자·정렬 규칙(§5)으로 두 비교를 낸다: `vs_implicit`(기준 = implicit 최적점 해석 곡선), `vs_experiment`(기준 = 시험 곡선). 각각 구간별 e_k(§8 식, 기준 곡선을 F_exp 자리에) + 피크 하중 상대차. (1.1) 케이스에 run이 여럿이면 `vs_experiment` 지표는 run별로 계산해 **산술평균**(`vs_implicit`은 케이스당 1개) ΔF_peak = (F_peak,exp − F_peak,ref)/F_peak,ref(비교 구간 내 최대값) | — |
| 판정 | `vs_implicit`의 max(e_elastic, e_plastic) > `max_region_error` 또는 \|ΔF_peak\| > `max_peak_rel_diff`이면 경고 `EXPLICIT_CHECK_DEVIATION`. **거절·실패 없음** | `verify.explicit_check.max_region_error`(0.05), `verify.explicit_check.max_peak_rel_diff`(0.05) |
| 실패 | 비정상 종료·시간 초과 → 경고 `EXPLICIT_CHECK_FAILED`(부분 곡선이 있으면 지표 + shortfall 기록). 실행 불가(어댑터 `supports_overrides=False`, 질량 스케일링 등) → `EXPLICIT_CHECK_SKIPPED` | — |
| 예산 | `budget.max_evaluations` 밖. history `stage=explicit_check` | — |

### 8.2 공동 재정밀화 단계 `joint` (1.2)

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 실행 조건 | plastic 단계가 있고 `engine.stages.joint.enabled`(true). 탄성 전용 잡은 생략. (1.8) direct 모드(§8.9)는 §8.9.11 규칙(기본 끔, 압축 단독 잡에서 μ 식별 압축이 E를 정하면 켬 — 다른 종류 시험과 결합이면 joint 없음(§8.9.9 순위 2), E 범위 ±`engine.elastic_direct.joint_e_bound_rel`)이 이 행과 「범위」 행을 대신한다. `engine.stages.joint.enabled = false`는 direct 모드에서도 joint를 끈다 | `engine.stages.joint.enabled` |
| 위치 | `plastic` 직후, `diagnostics` 전 | — |
| 변수 | identify 슬롯의 E + plastic 단계 식별 변수 전부(비재료 변수 포함). 카드는 탄소성 전체(탄성 전용 카드 아님) | — |
| 범위 | E: [E₁·(1 − r), E₁·(1 + r)], E₁ = elastic 단계 추정치, r = `e_bound_rel`(원 범위와 교집합). 소성 변수: 원 범위 그대로 | `engine.stages.joint.e_bound_rel`(0.05) |
| 초기점 | plastic 단계 최적 θ(E = E₁) | — |
| 최적화기 | 별도 인스턴스, 정칙화 포함 목적(§8.3) | `engine.stages.joint.optimizer`(lsq) |
| 예산 | **`budget.max_evaluations`에 포함**. 상한 = min(joint 예약, 남은 평가). 잡 시작 시 joint 몫을 예약하므로 plastic 상한 = N − elastic 사용 수 − friction_check 사용 수 − joint 예약(friction_check 예약 2·(대상 시험 수)는 체크 전까지만 잡혀 있고, 체크가 plastic 직전에 끝나면 사용 수로 바뀌어 0이 된다 — §8.4). 1.6 예약 R_base = `max_evaluations` 명시값, null이면 ceil(0.2·N). 1.7 예약 R_j는 아래 행 | `engine.stages.joint.max_evaluations`(null → 아래 하한 적용) |
| (1.7) 예약 하한 | `max_evaluations`가 **null**이면 R_j = max(ceil(0.2·N), n_it·(d_j + 1)). d_j = 잡 시작 시 joint 변수 수(identify 슬롯 E 수 + plastic 단계 식별 변수 수, 비재료 변수 포함 — μ 민감도 체크로 μ가 고정돼도 예약은 줄이지 않는다), n_it = `min_iterations`. 차분 기반 최적화기의 한 반복이 d_j + 1 평가이므로 joint가 적어도 n_it 반복을 돌 수 있게 한다(1.6: 모드 B 2슬롯 테이블 d_j ≈ 19, N = 200이면 2반복뿐 — 설계 검토 M2). **명시값이 있으면 R_j = 명시값이고 하한을 적용하지 않는다**(사용자가 정한 상한이 우선 — 키 의미는 1.6 그대로). 명시값 < n_it·(d_j + 1)이면 아래 경고 context에 `joint_reserved`를 싣는다. 호환 주의: 이 키를 적지 않은 설치는 null의 의미가 「ceil(0.2·N)」에서 「max(ceil(0.2·N), n_it·(d_j + 1))」로 바뀐다 | `engine.stages.joint.min_iterations` n_it(3, 정수 ≥ 0, 0이면 하한 없음 = 1.6) |
| (1.7) 예약 클램프 | plastic 단계 시작 시(elastic·friction_check 사용 수가 정해진 뒤) cap_p = 남은 평가 − R_j를 계산한다(남은 평가 = N − elastic 사용 수 − friction_check 사용 수. 체크가 끝난 뒤라 friction_check 예약은 0 — 따로 빼지 않는다, 1.6 구현과 같음). cap_p < P_min이고 R_j > R_base이면 R_j ← max(R_base, R_j − (P_min − cap_p))로 joint 예약을 줄여 plastic 몫을 먼저 채운다. P_min = d_p + 1(단일 구간 한 반복) 또는 (d₁ + 1) + (d_p + 1)(§8.7 2구간 조건 (a)–(d)를 만족할 때, d₁ = 1구간 변수 수). 그래도 cap_p < P_min이면 1.6 규칙(cap_p = max(1, 남은 평가 − R_j)) 그대로이고 2구간은 쓰지 않는다(§8.7 조건 (e)). 줄어든 R_j가 결과 `per_stage.joint.reserved_evaluations`다. 하한은 joint 몫을 늘릴 뿐 plastic 몫을 0 이하로 만들지 않는다. G2 구성에서는 일어나지 않는다(계산: 굽힘 O-5 `mat024_table` N = 120에서 R_j = max(24, 3·(9 + 1)) = 30이고 elastic이 상한 36을 다 써도 cap_p = 120 − 36 − 30 = 54 ≥ P_min) | — |
| (1.7) 예산 부족 경고 | N < N_rec = n_it·[(d_e + 1) + (d_p + 1) + (d_j + 1)] + 2·(μ 체크 대상 시험 수)이거나(조건 ①), `engine.stages.joint.max_evaluations` 명시값 < n_it·(d_j + 1)이면(조건 ②) 경고 `BUDGET_BELOW_RECOMMENDED`(context `{max_evaluations, recommended, d_elastic, d_plastic, d_joint}` + 조건 ②일 때 `joint_reserved` = 그 명시값 — ①만이면 키 없음. 두 조건이 함께면 경고 1건). d_e·d_p = elastic·plastic 단계 식별 변수 수(없는 단계는 항을 뺀다). 잡 생성 응답(api.md §4.7 `warnings`)과 결과 양쪽에 낸다. 잡은 진행한다(거절 없음). 클램프로 R_j가 하한 아래로 줄면 결과 `reserved_evaluations` < n_it·(d_j + 1)로 드러난다(경고는 위 조건으로만 낸다) | — |
| 종료 | 다른 단계와 같은 정체·예산·시간 규칙 | — |
| 채택 | joint 최적 J ≤ plastic 최적 J이면 joint 결과를 최종으로, 아니면 plastic 결과 유지(`accepted=false`). (1.7) 비교 값은 선택 목적 Φ(§8 표): Φ_joint ≤ Φ_plastic. 두 단계의 잔차 벡터는 같은 길이·같은 구성(Ω1·Ω2 전체 + 정칙화)이라 직접 비교된다 | — |
| 이후 | 식별성 사후 진단(§9.3)·결과·불확도는 **최종 채택 단계(joint 또는 plastic) 결과 기준**. 단계별 E 변화는 result.md §4.8 `e_by_stage` | — |

### 8.3 테이블 정칙화 (1.2)

`mat024_table` 슬롯마다, 노드 기울기 s_i = (σ_{i+1} − σ_i)/(εp_{i+1} − εp_i), i = 0..m−1, 기준 기울기 s_ref = σ_y / ε₁ (1.6; ε₁ = 테이블 첫 비영(非零) 노드 소성변형률 = 적용 노드 배치의 εp_1 — `geometric`이면 `first_node_strain`, `linear`이면 max_strain/m, `explicit`이면 `strain_nodes[1]`. σ_y = 그 θ의 `sigma_y`):

```
r_reg,i = √w · (s_{i+1} − s_i) / s_ref,   i = 0..m−2        (kind = adjacent_slope)
J_reg   = Σ_slots Σ_i r_reg,i²
```

- w = `material.mat024_table.smoothing_weight`(기본 0.01, 0이면 끔). 슬롯 `options.smoothing_weight`로 덮을 수 있다.
- (1.6) s_ref는 1.2–1.5의 σ_y / max_strain(적용값)을 대체한다. 근거: 옛 기준은 노드 범위 전체 평균 기울기 수준이라 첫 구간이 가파른 경화 곡선(Swift형)의 곡률 자체를 벌했다. 압축(auto max_strain ≈ 0.5)에서 무잡음 테이블 오차 27%였고, σ_y/ε₁에서는 0.86%. 굽힘도 수치가 바뀐다: G2 노이즈 0.5% 13시드 `mat024_table` 테이블 노드 오차 중앙/최대 2.53/3.72% → 2.18/4.42%(O-5 기준 ≤3%/≤5% 안). 그래서 굽힘 회귀 기준 O-33(1.3 대비 수치 동일)은 1.6에서 「수치 변경, 재판정」으로 바뀐다([module-boundaries.md §5.3](module-boundaries.md)). w 기본값은 그대로.
- 계산 주체: MaterialModel `regularization_residuals(θ_local)`([plugins.md §4.3](plugins.md)). 엔진은 plastic·joint 단계 목적에만 더하고 elastic 단계에는 더하지 않는다.
- 적용값은 해석된 옵션(`material_model.options.smoothing_weight`)에 기록되어 `input_hash`(설정·요청 경유)에 반영되고, 결과 `regularization`([result.md §2](result.md))에 남는다.

### 8.4 마찰 μ 민감도 체크 `friction_check` (1.4)

근거: plan 「압축 잡은 시작 시 μ 민감도 체크(μ = 0, 0.3 각 1회)를 자동 수행하고, 소성 구간 하중 차이가 작으면 μ를 고정」, decisions 2026-10-24(μ 기본 식별). (1.8) μ 식별이 선택 기능이 되어(사용자 결정 2026-12-03, §13.5) 체크는 요청이 `friction.mode = identify`를 준 압축 시험에만 돈다 — 기본(μ 입력 고정) 잡에는 `friction_check` 단계가 없다.

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 대상 | 자기 μ 변수(`_test.{key}.mu`, §13.5)가 θ에 있는 시험 t마다. `friction.mode=fixed`이거나 `share_with`로 다른 시험 μ를 쓰는 시험은 대상 아님(공유 묶음은 리더 시험 하나로 체크하되 묶음 전 시험 케이스를 함께 해석) | `engine.stages.friction_check.enabled`(true). false면 체크 없이 식별 유지 |
| 위치 | `elastic` 직후, `plastic` 전. phase·history `stage = friction_check` | — |
| 재료 | identify 슬롯: E = elastic 단계 추정 E₁((1.8) direct 모드는 E₁ = 그 압축 시험 종류의 E_d,compressive, §8.9 — μ 식별 압축의 마찰 보정은 μ 초기값 기준이며 체크가 μ를 고정하면 고정값이 곧 그 초기값이라 E_d를 다시 계산하지 않는다), 소성 변수 = plastic 단계 초기점(§13.10 직접 환산 힌트 → MaterialModel `initial_guess`). 탄소성 카드 전체(탄성 전용 카드 아님) | — |
| 해석 | μ ∈ `testspec.compression.mu_check_values` = {μ_lo, μ_hi} 각 1회. μ_hi가 μ 변수 상한을 넘으면 상한으로 자른다. 그 시험(공유 묶음이면 묶음)의 케이스만 해석한다. 1회 = history 평가 1건 | `testspec.compression.mu_check_values`([0.0, 0.3]) |
| 예산 | **`budget.max_evaluations`에 포함**, 잡 시작 시 2·(대상 시험 수)를 joint와 함께 예약(plastic 상한 = N − elastic 사용 수 − friction_check 사용 수 − joint 예약 — 체크가 plastic 직전에 끝나면 예약이 사용 수로 바뀐다, §8.2). 예약 후 plastic 몫 < 2이면 체크 생략 | — |
| 지표 | d_t = mean_r [ ‖F_sim(μ_hi) − F_sim(μ_lo)‖₂,Ω2,r / ‖F_exp‖₂,Ω2,r ] (Ω2 = 시험측 소성 구간 격자, 해석 범위 밖 격자점 제외, 범위가 서로 다르면 공통 부분). 배럴링 스칼라 응답(§13.6)이 있으면 d_b = mean_r \|D(μ_hi) − D(μ_lo)\| / max(\|D_exp − D₀\|, `objective.scalar_baseline_floor_rel`·D₀)도 계산 | — |
| 잡음 기준 | 시험 곡선 잡음 수준 ν_t = mean_r(σ̂_r / RMS(y_r)), σ̂_r = 1.4826·median(\|Δy − median(Δy)\|)/√2(Ω2 범위 안 1단계 정규화 후 **원본 점**의 이웃 차분 Δy, 백색 잡음이면 Δy 분산 = 2σ²), RMS는 같은 점들. (1.7) 그 run의 백색성 비 R > `alignment.noise_ratio_max`이면 σ̂_r ← σ̂_r/R(§5.4 — 축약 곡선에서 ν_t가 2.4–3.8배 커져 μ가 잘못 고정되는 것을 막는다). 판정 임계 τ_t = max(`mu_sensitivity_tol_floor`, `mu_sensitivity_noise_factor`·ν_t) — μ가 곡선을 잡음 수준보다 적게 바꾸면 J 개선이 잡음에 묻힌다는 뜻 | `testspec.compression.mu_sensitivity_tol_floor`(0.005), `testspec.compression.mu_sensitivity_noise_factor`(3.0) — **G3 확인 항목 G3-7** |
| 판정 | max(d_t, d_b) ≤ τ_t → μ 고정(값 = 요청 `friction.initial`, 없으면 `testspec.compression.mu_initial`), 경고 `FRICTION_CHECK_FIXED`. 초과 → 식별 유지(plastic·joint 단계 변수) | — |
| 검증 픽스처(O-26) | E = 70 GPa(고정), Swift K = 500 MPa·ε₀ = 0.01·n = 0.2(σ_y ≈ 199 MPa, σ_y/E ≈ 2.84e-3, 소성 initial = 참값), 원기둥 D₀ = 10 mm, μ_true = 0.1, 정렬 `max_slope`. (i) h₀/D₀ = 3.0·공칭 변형률 상한 0.01: d_t ≈ 0.0128 — 잡음 0%면 τ = 0.005 → `identify`, 잡음 0.5%(시드 1)면 ν ≈ 0.0056·τ ≈ 0.017 → `fixed_insensitive`. (ii) h₀/D₀ = 0.5·상한 0.4: d_t ≈ 0.19 → 잡음 0%·0.5% 모두 `identify`. 수치는 [plugins.md §4.2.1](plugins.md) 대리모델식으로 계산한 기준값(Ω2 경계 차이로 ±15% 허용) | — |
| 생략 | Ω2 = ∅(탄성 전용·`split: none`), 체크 해석 중 하나라도 곡선 없음(실패), 예산 부족 → 체크 생략. Ω2 = ∅이면 μ 고정(값 규칙 같음 — 탄성 구간에서 μ와 E는 비식별), 그 밖에는 식별 유지. 경고 `FRICTION_CHECK_SKIPPED`(`context.reason`: `no_plastic_region` \| `run_failed` \| `budget`) | — |
| 기록 | 결과 `metadata.tests[].friction.check`(result.md §4.1): `{mu_values, d_force, d_barrel, noise_level, tol, decision: "identify"\|"fixed_insensitive"\|"skipped", reason}` | — |
| 재현성 | 판정 입력이 모두 결정적이므로 같은 input_hash → 같은 판정 | — |

### 8.5 다중 시험 동시 피팅 규칙 (1.4 확정)

같은 재료의 굽힘 + 압축(또는 같은 시험 종류의 다른 구성)을 한 잡에서 피팅할 때의 규칙. 1차 결합식(§8 J = Σ W_t J_t / Σ W_t)을 그대로 쓰고 아래를 확정한다.

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 슬롯 공유 | 같은 `slot` 이름 = 같은 재료 θ(`"{slot}.{param}"`). 요청 슬롯은 모든 시험 레시피 매니페스트에 있어야 한다(api.md §4.3 기존 규칙). 다른 재료는 다른 슬롯 이름 | — |
| 결합 가중 | W_t = `tests[].weight`(기본 1.0). 각 J_t는 이미 시험 곡선 노름으로 정규화돼 있어 시험 종류 간 단위가 같다 | — |
| 미교정 압축의 탄성 가중(decisions 2026-11-30) | 압축 시험 t가 크로스헤드·C 없음(`compliance.applied=false`, `reason=missing`)이고, 같은 잡에 **E를 정하는 다른 시험** u가 있으면(굽힘 C 교정 또는 처짐계, 압축 `strain` 채널, `region_weights.elastic > 0` — C 식별 시험은 E가 모두 고정된 잡에서만 가능하므로 해당 없음) t의 w_elastic을 자동으로 0으로 둔다. 요청 `tests[t].region_weights`가 있으면 그것이 우선(자동 조정 없음). 경고 `COMPRESSION_ELASTIC_WEIGHT_ZEROED`(context: 기준 시험 u 목록), 결과 `metadata.tests[].region_weights_applied = {elastic, plastic, source: "request"\|"default"\|"auto_uncalibrated_compression"}`. 설정 키는 engine 섹션이라 `config_hash`에 들어간다. (1.8) **direct 모드(§8.9)에서는 적용하지 않는다** — E가 모듈러스 종류별이라 압축 Ω1은 압축 E의 근거다(§8.9.2) | `engine.multi_test.zero_uncalibrated_compression_elastic`(true) |
| 압축 단독(E 기준 시험 없음) | 가중 유지. `COMPLIANCE_MISSING`에 더해 경고 `COMPRESSION_E_UNRELIABLE`(짧은 시편의 크로스헤드 변위는 장비 변형이 시편 변형과 같은 자릿수일 수 있어 E가 크게 과소 추정될 수 있음 — C 교정, 압축계, 또는 아래 C 식별 옵션 권고), `metadata.uncertainty.notes`에 같은 코드 | — |
| C 식별 옵션(기본 off) | 요청 `tests[].compliance.mode = identify`: 압축 시험의 C를 비재료 변수 `_test.{key}.compliance`[m/N]로 식별(§13.5.1). **모든 identify 슬롯의 E가 `fixed_value`로 고정된 잡에서만**(C와 E는 한 시험에서 비식별, decisions 2026-11-08) | `testspec.compression.compliance_bounds_m_per_n`([1e-9, 1e-5]) |
| 잔차 결합(lsq) | 1.1 잔차 규약(plugins.md §4.1)의 scale(그 run·응답의 결합 가중: W_t, w_i, run 평균을 반영)을 시험 종류와 무관하게 그대로 쓴다. 스칼라 잔차도 같은 scale(§8 끝 문단) | — |
| 단계 | elastic(모든 시험) → friction_check(μ 시험만, §8.4) → plastic(모든 시험, μ 포함) → joint(모든 시험, E + 소성 + μ). 평가 1회 = 모든 시험의 모든 케이스 해석 1회(friction_check만 예외). (1.8) direct 모드: elastic 대신 `elastic_direct`(FE 0회) — E는 **모듈러스 종류별**(굽힘·압축 각자, §8.9.9)이고 각 시험 FE는 자기 종류 E로 돈다. 소성·μ는 공동. joint는 종류별(§8.9.11) | — |
| 비재료 변수 | μ는 시험별(`_test.{key}.mu`). 같은 압판·윤활 조건의 압축 시험끼리는 `friction.share_with`로 하나의 μ를 공유할 수 있다(종횡비가 다른 두 시험의 μ 공유는 μ–경화 분리에 유리) | — |
| 유효 범위 | 슬롯별 εp_valid = 기여 시험별 최대값 중 최대(result.md §3.2 기존 규칙). 결과 `valid_range.test_keys`에 기여 시험 | — |
| 식별성 | 사전 점검 n_cfg는 시험 종류가 다르면 다른 구성으로 센다(§9.2). 사후 진단은 결합 잔차 기준 | — |
| 변형률속도 | 시험별 ε̇_ref 중앙값의 최대/최소 비 > `engine.multi_test.rate_ratio_warn`이면 경고 `REFERENCE_RATE_SPREAD`(속도 무관 가정 위배 가능 — 피팅은 진행) | `engine.multi_test.rate_ratio_warn`(10.0) |
| 시험 온도 | run 조건 `temperature`의 시험 간 중앙값 차 > `engine.multi_test.temperature_tol_k`이면 경고 `TEST_CONDITION_MISMATCH` | `engine.multi_test.temperature_tol_k`(5.0) |
| 하중 모드 | 결과 `equivalence.load_mode`는 시험별 목록(result.md §4.7 기존 규칙) | — |
| 솔버 | 잡의 `solver` 하나가 모든 시험 케이스를 실행한다. 레시피 모델 차원(3d·axisym)을 솔버가 지원하지 않으면 400 `SOLVER_MODEL_UNSUPPORTED`. 대리모델 G2 결합 검증은 `surrogate_compression`(굽힘 케이스는 `surrogate_beam` 해석 모듈 재사용, plugins.md §4.2.1) | — |

### 8.6 모드 B 탄소성 (1.4, 2차에서 해제)

1.3까지 400 `MODE_B_PLASTIC_UNSUPPORTED`로 막던 「모드 B identify 슬롯의 plastic 변수」를 허용한다(api.md §4.3). 규칙:

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 슬롯 수 | plastic 변수가 있는 identify 슬롯 수 k_p ≤ `material.mode_b.max_plastic_slots`. 초과 400 `MODE_B_PLASTIC_SLOTS_EXCEEDED` | `material.mode_b.max_plastic_slots`(2) |
| 사전 점검 | 탄성 규칙(n_E > n_cfg)에 더해 k_p > n_cfg이면 같은 처리(`identifiability.precheck_mode`: reject → 400 `IDENTIFIABILITY_UNDERDETERMINED`, warn → 경고). 소성 데이터 점검(§9.2 둘째 줄)은 슬롯 합계 변수로 | — |
| 단계 | R3·R8 그대로: plastic 단계 = 모든 identify 슬롯의 plastic 변수 + 비재료 변수 동시. joint는 슬롯마다 E 범위 ±`e_bound_rel`. (1.7) k_p ≥ 2이면 plastic 단계를 2구간으로 나눈다(§8.7). 3단계 구조와 joint ±5%는 그대로 | `engine.stages.plastic.two_phase.*`(§8.7) |
| 정칙화 | `mat024_table` 슬롯마다 독립(§8.3) | — |
| 결과 | 슬롯별 `valid_range`(추출기 `field_max per slot`), 슬롯별 테이블. 불확도 `E_scaled`는 모드 B에서 null(result.md §4.4 기존) | — |
| 권장 구성 | 굽힘(stack z) + 굽힘(stack y) + 압축처럼 하중 경로가 다른 시험 2개 이상. 단일 시험 2슬롯 탄소성은 사전 점검에서 거절 | — |
| (1.6) 시험 간 적층 비대칭 | 2슬롯 layered_box를 두 시험으로 피팅할 때, 두 시험이 **같은 적층**(예: 굽힘·압축 모두 2 + 2 mm)이면 두 슬롯 E가 거의 같은 조합으로만 응답에 들어가 정규화 민감도 행렬의 조건수가 약 17이고 E가 ±18%까지 틀릴 수 있다. 시험마다 층 두께 비를 **비대칭**으로 바꾸면(예: 굽힘 1 + 3 mm, 압축 3 + 1 mm) 조건수 약 2.5. 시편 설계 지침이며 사전 점검(§9.2)은 n_cfg만 센다(적층이 같아도 시험 종류가 다르면 다른 구성) — 같은 적층이면 사후 진단 `ILL_CONDITIONED`·`HIGH_CORRELATION`을 함께 확인할 것 | — |

### 8.7 plastic 단계 2구간 (1.7, 모드 B 소성 슬롯 k_p ≥ 2)

근거: O-28(모드 B 2슬롯 탄소성, 굽힘 + 직렬 압축) 회귀 조사(decisions 2026-12-01 사용자 결정). 원인은 plastic 단계 `lsq`가 장벽 있는 국소 최소(두 슬롯 ε₀가 상한)에 빠지는 것이고, 경로가 탄성 단계 E의 0.1%대 변화에 따라 통과·실패를 오간다. 형상 변수(Swift ε₀)를 고정하고 K·n을 먼저 맞춘 뒤 전체를 풀면 같은 예산으로 참값 분지에 도달한다. 엔진은 변수 이름을 알지 못하므로 **MaterialModel이 「1구간 고정 변수」를 선언한다**([plugins.md §4.3](plugins.md) `MaterialCapabilities.plastic_phase1_fixed`).

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 적용 조건 | (a) plastic 변수가 있는 identify 슬롯 수 k_p ≥ `min_plastic_slots`, (b) `enabled`, (c) 1구간 고정 집합 F ≠ ∅, (d) plastic 단계 식별 변수 − F ≠ ∅, (e) (1.7 검토 반영) plastic 상한 cap_p(§8.2 클램프 뒤) ≥ (d₁ + 1) + (d_p + 1)(d₁ = 1구간 변수 수, d_p = plastic 단계 식별 변수 수 — 두 구간 모두 차분 한 반복 이상). 하나라도 아니면 1.6의 단일 구간(**모드 A(k_p = 1)는 1.6과 비트 동일**). (e) 미달은 경고 없이 단일 구간으로 돌고 결과에 `phases` 키가 없다 | `engine.stages.plastic.two_phase.enabled`(true), `engine.stages.plastic.two_phase.min_plastic_slots`(2, 정수 ≥ 2) |
| 고정 집합 F | 슬롯마다 `capabilities().plastic_phase1_fixed`의 지역 이름을 `"{slot}.{param}"`으로 바꿔 모은 것 중 plastic 단계 식별 변수인 것(요청 `fixed_value`로 이미 빠진 변수는 해당 없음). 비재료 변수(`_test.*`)는 F에 들지 않는다 | — |
| 1구간 | 변수 = plastic 단계 식별 변수 − F. F는 단계 초기값(`initial_guess` 결과·요청 `initial`)으로 고정. 상한 cap₁ = min( max(d₁ + 1, ⌊r·cap_p⌋), cap_p − (d_p + 1) ), cap_p = plastic 단계 상한(§8.2 예약·클램프 뒤). 조건 (e)로 cap₁ ≥ d₁ + 1이고 2구간 몫이 d_p + 1 이상 남는다. cap_p가 큰 G2 구성(O-28 N = 300·120)에서는 ⌊r·cap_p⌋와 같다(측정값 불변). 최적화기 새 인스턴스, 정체 창 k·(d₁ + 1) | `engine.stages.plastic.two_phase.first_fraction` r(0.4, 범위 0.1–0.9) |
| 2구간 | 변수 = plastic 단계 식별 변수 전부. 초기점 = 1구간 최적 θ(F는 초기값). 상한 cap₂ = cap_p − (1구간 사용 수) ≥ d_p + 1(1구간이 정체·수렴으로 일찍 끝나면 남은 몫이 모두 2구간으로 간다). cap₂ ≤ 0은 위 식으로 생기지 않는다 — 구현이 방어적으로 만나면 2구간을 건너뛰고 1구간 결과를 단계 결과로 쓰며 단계 종료 사유 `budget`. 최적화기 새 인스턴스. 1구간에 유효 평가가 없으면 초기점 = 단계 초기점 | — |
| 단계 결과 | plastic 단계 최적 = 두 구간 평가 전체에서 §8 선택 기준으로 고른 점. 평가 수·실패 수는 합. 단계 종료 사유 = 2구간의 사유. `ALL_INITIAL_RUNS_FAILED` 검사는 1구간 처음 평가에만 | — |
| 이력·결과 | history `stage = plastic`(enum 불변) + `stage_phase` 1 \| 2(api.md §4.11). 결과 `termination.per_stage.plastic.phases = [{index, fixed_params, evaluations, reason, reason_detail, best_eval_index}]`(단일 구간이면 키 없음) | — |
| 이후 | joint(E ±`e_bound_rel` + 소성 변수 전부, §8.2)·사후 진단은 그대로 | — |

1.7 선언값(plugins.md §4.3): `mat024_coeff` `hardening_law = swift` → `("eps0",)`. `voce`·`swift_voce`, `mat024_table`, `mat001` → `()`(측정 없음 — 선언이 비면 조건 (c)로 단일 구간).

측정(O-28 픽스처, 잡음 0%, N = 300, 슬롯 a·b 테이블 오차): 1.6 8.96/24.2%(J 0.0133, 기준 ≤5% 미달) → 2구간 0.03/0.28%(J 1.4e-4), E 오차 0.00/0.00%. `max_slope` 창 폭 0.019·0.021·0.025·0.03 변형에서 0.04/0.30·0.03/0.05·0.03/0.34·0.05/0.45%, N = 120에서 0.07/0.76%. plastic 단계 E 편향 스캔(±0.2–0.9%) 6건의 b 슬롯 테이블 최대 0.82%(1.6은 20.6%, 6건 중 3건 > 5%). `lsq` 1.1.0(plugins.md §4.1)과 선택 목적 Φ(§8)를 함께 켜도 0.03/0.23%이고, 2구간 없이 그 둘만으로는 8.99/24.3%로 그대로다. 모드 A에 적용하면 굽힘 O-5 `mat024_coeff` 13시드 최대가 4.60% → 5.30%로 기준을 넘으므로 k_p ≥ 2에서만 쓴다. 판정 기준 O-28은 완화하지 않는다(E ≤2%, 테이블 ≤5%, strict xfail 해제 — [module-boundaries.md §5.3](module-boundaries.md) O-45).

### 8.8 연속 실패 차단·라이선스 대기·종료 사유 상세 (1.7)

설계 검토 H5: 1.6은 「초기 전부 실패」(첫 단계 처음 3회)만 검사한다. 잡 중간에 라이선스 서버 장애·배치 환경 오류가 나면 평가마다 `run_timeout_s`를 소진하며 벌점 J로 예산 끝까지 간다. 또 최적화기가 멈추면 사유와 무관하게 `converged`로 기록됐다.

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 연속 실패 차단 | 「곡선 없는 평가」(어느 케이스에서도 곡선을 얻지 못한 평가. 부분 곡선이 하나라도 있으면 해당 없음)가 **연속 n_f회**면 엔진이 `EngineFailure(CONSECUTIVE_RUNS_FAILED)`로 끝낸다(잡 `failed`, api.md §7.3). 카운터는 예산에 드는 단계(`elastic`·`friction_check`·`plastic`·`joint`)를 통산하고, 곡선을 얻은 평가에서 0으로 돌아간다. `diagnostics`·`roundtrip`·`explicit_check` 평가는 세지 않는다. 오류 `message`에 마지막 실패 평가의 케이스별 종료 상태를 적는다(history `run_detail`과 같은 가림 — 절대 경로·작업 폴더 경로를 가리고 문구 240자). history·작업 폴더는 보존. `ALL_INITIAL_RUNS_FAILED`(1.0)는 그대로 둔다 | `engine.abort_consecutive_failures` n_f(5, 0이면 끔) |
| 차단 후 결과 | **사용자 결정(2026-12-02): 1.7은 잡 실패로 끝낸다**(그때까지의 유효 최적점으로 마무리하지 않는다 — 결과 본문 없음, E6은 409 `JOB_NOT_SUCCEEDED`). 「중지·차단 후 현재 최적점으로 마무리」는 설계 검토 M7(중지 후 마무리)과 함께 이후 버전에서 결과 `termination.reason` enum 확장과 같이 정한다(§12 T-20) | — |
| 라이선스 대기 분류 | 솔버 어댑터 소관([plugins.md §4.2](plugins.md)): 실행 시간 초과로 끝난 시도에서 (a) 로그에 `license_wait_patterns` 문구가 있고 (b) 결과 출력이 한 건도 없고 (c) 로그에 `license_acquired_patterns` 문구(라이선스 획득)가 **없으면** 「라이선스 대기」로 분류한다. (c)는 라이선스를 받은 뒤 계산이 첫 출력 전에 멈춘 경우(대기 문구가 앞에 남아 있는 로그)를 대기로 오분류하지 않기 위함이다. 그 시도는 `TIMEOUT`(θ가 나쁜 평가)으로 최적화기에 들어가지 않고, 경과 시간을 라이선스 대기 누적에 더해 `solver.license_retry` 규칙으로 재시도한다. 누적이 `max_wait_s`를 넘으면 `LICENSE_TIMEOUT`(잡 실패, 1.0 규칙) | `solver.lsdyna.license_wait_patterns`([] — 비면 분류 없음 = 1.6), `solver.lsdyna.license_acquired_patterns`([]) — **G3 확인 항목 G3-16** |
| 평가별 종료 정보 | history `run_detail`(api.md §4.11): 케이스별 `{elapsed_s, license_waits, fallback_used, termination_message}`(문구는 240자·절대 경로 가림) | — |
| 폴백 평가 | implicit 실패 뒤 explicit 폴백으로 얻은 평가는 1.6과 같이 다른 평가와 구별 없이 최적화기에 전달한다(폴백 표시 없음 — 1.7 초안의 `components["fallback_used"]`와 `lsq` 폴백 격리는 사용자 결정 2026-12-02: 폴백 격리는 시간 변동·간헐 폴백에서 1.0.0 대비 수렴 회귀를 반복해 제거(통합 Verifier 3차)). `lsq` 1.1.0은 벌점(`penalized`) 평가만 야코비안에서 격리하고, 시험점 채택은 목적값 비교(벌점 시험점은 중심이 벌점이 아닐 때만 거절, plugins.md §4.1). 폴백 사실은 history `mode_used`·`run_detail.fallback_used`, 결과 `per_stage.*.evaluations_fallback`, 경고 `FALLBACK_EXPLICIT_USED`, 엔진 로그에만 남는다 | — |
| 단계 종료 사유 | `termination.per_stage.<stage>.reason` 값은 1.6 그대로(`budget` \| `stagnation` \| `converged` \| `wall_time`). 최적화기가 `StopSignal.stop = True`를 내면 그 `reason`(`converged`·`exhausted`)과 무관하게 `converged`로 기록한다(1.6 그대로). 엔진 로그 `stage … end` 줄은 엔진 사유(`reason=`)와 최적화기 내부 종료 사유(`opt_stop=`: lsq `converged`·`max_iter`·`frozen`, 엔진이 먼저 끝낸 단계는 `none`; `stop_detail()`이 없는 최적화기는 `suggest_stop().reason`)를 함께 남기고, `reason_detail`·`OPTIMIZER_STOP_DEGRADED`는 그 둘과 대응한다(plugins.md §4.1 `StopSignal.detail` 행). (1.7) 추가 필드 `reason_detail`: 최적화기가 정지했으면(`converged`, 또는 엔진이 예산 소진·정체·시간 초과로 끝낸 시점에 최적화기도 정지 신호를 낸 겹침 — 최적화기 정지 우선, `reason`은 엔진 사유 그대로. plugins.md §4.1 「겹침」, 1.8 문구 정리: 1.7 구현 판정과 같음) 최적화기 `StopSignal.detail`(lsq 1.1.0: `small_steps` \| `radius_collapsed` \| `zero_gradient` \| `all_at_bounds` \| `no_trial_point` \| `zero_objective` \| `no_variables` \| `max_iter` \| `frozen`, plugins.md §4.1), 그 밖에는 `reason`과 같은 문자열. `optimizer_stats` = `Optimizer.diagnostics()`(없으면 `{}`), `evaluations_failed`·`evaluations_penalized`·`evaluations_fallback` | — |
| 수렴 품질 경고 | 최적화기 정지로 단계가 끝났고(`converged`, 또는 예산 소진·정체·시간 초과와 겹친 최적화기 정지) `optimizer_stats.degraded = true`(lsq 1.1.0 정의는 plugins.md §4.1 — 종료 시점 상태로 판정: `frozen` 종료, 끝날 때 고정 열 남음 또는 마지막 반복이 스칼라 전환, `zero_objective`는 제외. 중간의 벌점 평가 카운터는 판정에 쓰지 않는다)이면 경고 `OPTIMIZER_STOP_DEGRADED`(context `{stage, reason_detail, frozen_columns, frozen_stalls, scalar_fallbacks, rejected_trials}`). 진짜 정류점과 「오염된 평가 때문에 일부 변수를 움직이지 못한 채 끝난 경우」를 구분한다. `lsq` 1.1.0은 고정 열이 남은 반복에서 수렴을 선언하지 않으므로 그런 단계는 `frozen`(또는 예산·정체)로 끝난다 | — |

### 8.9 탄성 직접 산정 `elastic_direct` (1.8)

근거: 사용자 지시·결정(decisions 2026-12-02): 탄성 구간은 곡선에서 시컨트·회귀 같은 직접 방법으로 찾고 비선형 구간만 역식별한다(D1 계약 1.8 분리, D2 모드 A 기본 `direct`, D3 joint 기본 끔 + G3 게이트, D4 μ 식별 압축은 FE로 E 정밀화, D5 MatNexus 채택 E는 대조값; F1 탄성계수는 모듈러스 종류별로 그 시험 종류에서만, F2 MatNexus·사용자 지정 등 출처가 다른 값은 종류·출처별로 나란히 기록하고 비교·경고하지 않음, F3 종류별 카드). 엔진은 순서만 정한다 — 변환·보정 식은 TestSpec([plugins.md §4.5](plugins.md) `elastic_conversion`), 보정을 켤지는 솔버의 탄성 운동학 선언([plugins.md §4.2](plugins.md) `SolverCapabilities.elastic_kinematics`), 창·회귀·품질·결합은 엔진 순수 모듈(`engine/elastic_direct.py`)이 맡는다. 설정 키는 모두 `engine.elastic_direct.*`(아래 표의 괄호 값이 기본)라 `config_hash`에 들어간다.

#### 8.9.1 방법 선택과 적용 범위

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 방법 | 요청 `elastic.method`([api.md §4.6.2](api.md)) > 설정. `direct` = 이 절. `femu` = 1.7 단계 구조·수치 그대로(비트 동일 — [deploy.md §3.6](deploy.md)) | `engine.elastic_method`(`direct`) |
| 적용 조건(전부) | (a) `materials.mode = A`. (b) 모든 시험의 TestSpec이 `elastic_support()`에서 지원(1.8 구현: 굽힘 `box`(크로스헤드·처짐계), 압축 `cylinder`·`box`(크로스헤드·압축계 — `strain` 채널이면 `extensometer` 없음)). frustum(단면이 높이에 따라 변함)·`layered_box`(모드 B)·`stp`·신율계(게이지 보정 미측정)는 지원 밖. (c) 선택 솔버가 `elastic_kinematics`를 선언. (d) 모든 시험 `analysis_mode = quasi_static` | — |
| 조건 미충족 | 방법이 **설정 기본값**으로 `direct`인 잡: (a)·(b)·(d)는 경고 없이 `femu`로 돌고 결과 `metadata.elastic.method = femu`·`not_applicable = {reason, test_key}`(`mode_b` \| `geometry` \| `channel` \| `test_type` \| `dynamic`)을 기록한다(사용자 결정 D2). (c)는 경고 `ELASTIC_DIRECT_FALLBACK`(context `{scope: "job", reason: "kinematics_undeclared"}`) 후 `femu`(`not_applicable.reason = kinematics_undeclared`) — 선언 필드가 없는 1.7 이전 제3자 솔버 플러그인. 요청이 `elastic.method = direct`를 **명시**했는데 (a)–(d) 중 하나라도 어기면 400 `ELASTIC_METHOD_UNSUPPORTED`([api.md §7.4](api.md)) | — |
| E가 외부 값 | identify 슬롯 E가 요청 `params.E.fixed_value`이거나(C 식별 옵션 §13.5.1 잡 포함) `elastic.source = matnexus_adopted`이면 직접 산정은 기록용으로만 계산한다(§8.9.10 — 종류·출처별로 나란히, 비교·경고 없음). `elastic.method = direct` 명시와 함께여도 거절하지 않는다 | — |
| 모듈러스 종류 k | TestSpec 클래스 속성 `modulus_kind`([plugins.md §4.5.1](plugins.md)): `bending` → `flexural`, `compression` → `compressive`(확장 가능 enum, 예약 `tensile`). 같은 종류의 시험끼리만 E를 결합하고, 종류가 다른 E는 서로 결합·비교하지 않는다(사용자 결정 F1·F2) | — |
| `femu` 모드의 직접 산정 | 적용 조건 (a)–(d)를 맞추면 기록용으로만 계산해 결과 `metadata.elastic.moduli.<k>.direct`에 싣는다(`used_source = fe`). 초기값 힌트·단계·경고(1.8 탄성 경고 5종 — result.md §4.10 (1.8) 표 — 포함)에는 쓰지 않는다 — 1.7과 비트 동일. `femu`는 1.7처럼 E 하나를 모든 시험이 공유하고 카드도 하나다(F1·F3의 종류별 E·카드는 direct 모드 규칙) | — |

#### 8.9.2 단계 구성 (direct 모드)

| 잡 | 단계 | plastic 단계 이후 E(종류 k마다) |
| --- | --- | --- |
| 모드 A 탄소성 — 종류 k의 E_d,k가 직접 산정으로 닫힘(굽힘, μ 고정(`friction.mode = fixed` — **1.8 기본 μ 입력·권장값**, §13.5)·공유 압축, 같은 종류에 결합에 남은 사용자 입력 μ 압축이 있는 μ 식별 압축 — §8.9.9 순위 1) | `elastic_direct`(FE 0회, 종류마다 E_d,k) → [`friction_check`] → `plastic`(각 시험 FE는 자기 종류 E_d,k 고정, 소성 변수·μ만 공동 식별) → [`joint` — §8.9.11 (ii), 기본 끔. **§8.9.9 순위 1의 압축 E는 (ii)가 `on`이어도 joint 변수가 아니다**(사용자 결정 12-03 「사용자 입력 μ 압축의 직접 E 사용(joint 없음)」) — 그 잡에서 joint는 다른 종류 E가 (ii)로 켜졌을 때만 돈다] | E_d,k (joint가 그 종류 E를 풀면 joint 최적. 순위 1 압축은 항상 사용자 입력 μ 압축의 E_d,compressive. 1.8 기본(재현 설정 10번 제외)에서 결합에 남은 사용자 입력 μ 압축이 있으면 압축 E_d,compressive는 그 압축들만으로 결합 — 권장값 압축 제외, §8.9.9 ③) |
| 모드 A 탄소성 — 압축 종류에 μ 식별 압축이 있고 결합에 남은 사용자 입력 μ 압축이 없으며(권장값·레시피 `fric` 압축은 함께 있을 수 있음 — §8.9.9) 잡에 다른 모듈러스 종류의 시험(굽힘 등)이 있음(§8.9.9 순위 2, 사용자 결정 K1) | `elastic_direct`(압축 마찰 보정 β는 μ 초기값 μ₀) → `friction_check` → `plastic` 1회차(압축 FE는 E_d,compressive(μ₀), 다른 종류는 자기 E_d,k 고정) → **μ̂ 재보정**(§8.9.9 순위 2 (c) — FE 0회) → 상대 변화가 `friction_update_tol`을 넘을 때만 `plastic` 2회차 1번(압축 FE는 E_d,compressive(μ̂) 고정, 초기점·변수는 1회차와 같음) → [`joint` — §8.9.11 (ii), 기본 끔. D4 강제 joint 없음]. 체크가 모든 μ를 고정(`fixed_insensitive`)하면 첫 행과 같다 | 압축: **마지막 plastic 회차의 FE가 쓴 E_d,compressive**(1회차로 끝나면 μ₀ 보정값, 2회차면 μ̂ 보정값 — joint가 돌면 joint 최적). 그 밖: E_d,k |
| 모드 A 탄소성 — 압축 단독(잡의 모듈러스 종류가 압축 하나)이고 μ 식별 압축이 있으며 결합에 남은 사용자 입력 μ 압축이 없음(권장값·레시피 `fric` 압축은 함께 있을 수 있음, §8.9.9 순위 3) | `elastic_direct`(압축 마찰 보정 β는 μ 초기값) → `friction_check` → `plastic`(압축 FE는 E_d,compressive) → `joint` 켬(§8.9.11 (i), 사용자 결정 D4 — 정밀화하는 것은 **압축 E**). 체크가 μ를 고정(`fixed_insensitive`)하면 첫 행과 같다 | 압축: joint 최적(E_d,compressive는 시작점) |
| 모드 A 탄성 전용(identify 슬롯에 plastic 변수 없음, `mat001`) | `elastic_direct`만 + 최적점 기록 평가 1회(예산 밖, history `stage = elastic_direct`, 결과·artifact·왕복 검사용) | E_d,k |
| E 외부 값(§8.9.1) | 1.7의 `fixed_value` 잡과 같은 단계(엔진 규칙 불변) | 외부 값 |
| `femu`·적용 밖 | 1.7 그대로 | 1.7 |

- **종류별 E 적용**(F1): 엔진은 평가마다 각 시험 케이스의 identify 슬롯 `NeutralMaterial.elastic.youngs_modulus`를 그 시험 종류의 E로 넣는다(MaterialModel `to_neutral`은 그대로, 엔진이 결과의 E만 바꾼다 — [plugins.md §3](plugins.md) R13). 잡에 종류가 둘 이상이면 θ의 E 변수 이름은 `"{slot}.E.{k}"`(joint에서 식별할 때만 θ에 들어감), 하나면 1.7 이름 `"{slot}.E"` 그대로. 소성 변수(테이블·계수)·비재료 변수는 모든 시험이 공유한다.
- §8.5 「미교정 압축의 탄성 가중 자동 0」은 direct 모드에서 쓰지 않는다 — 압축 E는 압축 시험에서만 정해지고 그 시험 Ω1 기울기가 곧 압축 E의 근거다(압축 E를 joint로 정밀화할 때 Ω1이 필요하다. 측정(2시드 확인): O-27형에서 이 규칙을 켠 채 압축 E를 joint로 풀면 압축 E가 +2.27–2.33%로 범위 끝에 붙는다). 요청 `region_weights`는 그대로 우선한다.
- phase·`progress.stage`·history `stage` 값 `elastic_direct`(확장 가능 enum, [api.md §5](api.md)). `elastic_direct`에는 history 평가가 없다(탄성 전용 잡의 기록 평가 1회만).
- 예산: 1.7 elastic 단계 상한 ceil(0.3·N)([plugins.md §4.1](plugins.md))은 쓰지 않는다. plastic 상한 = N − friction_check 사용 수 − joint 예약(§8.9.11). 권장 예산 N_rec(§8.2)은 d_e 항을 빼고, joint 예약이 없으면 d_j 항도 뺀다. (K1) 순위 2의 `plastic` 2회차는 미리 예약하지 않는다(N_rec 불변): 2회차 상한 = N − 그때까지 사용 수 − joint 예약이고, 이 값이 1회차 plastic 사용 수보다 작으면 2회차를 생략하고 1회차 결과·E_d,compressive(μ₀)로 끝낸다(결과 `friction_update.status = skipped_budget`, §8.9.9).
- (K1) `plastic` 2회차의 이력·결과: history는 두 회차 모두 `stage = plastic`(`stage_phase` null — 2구간 표시와 섞지 않는다). 결과 `per_stage.plastic`의 평가 수 계열(`evaluations`·`evaluations_failed`·`evaluations_penalized`·`evaluations_fallback`)은 두 회차의 합(예산 회계 — §8.7 2구간의 「평가 수·실패 수는 합」, 최상위 `termination.evaluations_failed`와 같은 셈), 그 밖의 필드(`reason`·`reason_detail`·`best_eval_index`·`best_objective_sq`·`optimizer_stats` 등)는 2회차 값이다. 회차별 평가 수·최적 평가 번호·종료 사유·압축 E·μ̂는 `metadata.elastic.moduli.compressive.direct.friction_update.passes[]`([result.md §4.14](result.md)).
- `ALL_INITIAL_RUNS_FAILED` 검사는 첫 FE 단계(`friction_check` 또는 `plastic`)의 처음 평가에 한다.
- 사후 진단(§9.3): elastic 단계 항목이 없다(E는 FE로 식별하지 않았다). plastic 단계 진단은 1.7 규칙 그대로(joint 채택이면 E 포함).

#### 8.9.3 산정 절차

```
run r마다(시험측, 잡 시작 시 1회 — 시험측 전처리 고정 규칙 §2와 같음):
  ① §5 1단계(정규화·원 x 제하 판정·C 보정·안정 정렬) → 3단계 원점 x₀(toe_method 그대로, §5.2 직선성 가드·§5.4 σ̂ 보정 포함)
     → 원본 점 (x'_i, F_i), x' = x − x₀ > 0, 하중 구간·피크 이전 (재표본 점이 아님, §5.5)
  ② TestSpec.elastic_conversion: (x', F) → (ε_i, σ_i), 보정 계수 K, 기본 창 규칙        (§8.9.4·§8.9.5)
  ③ 창 W(§8.9.6) 안 원본 점으로  σ = E_app·ε + c  최소제곱 → E_app, SE_app, n_W, 반쪽 기울기 비 ρ_E   (§8.9.8)
  ④ E_r = K·E_app,  SE_r = K·SE_app       K = K_geom·K_fric·K_shear (운동학 선언이 끈 보정은 1, §8.9.7)
시험 t:  E_t = mean_r E_r,  se_t (§8.9.9)
종류 k:  E_d,k = Σ_{t∈U_k} E_t/se_t² / Σ_{t∈U_k} 1/se_t²     (모드 A identify 슬롯 1개, U_k = 종류 k의 결합 대상 시험 §8.9.9)
```

- 순서는 컴플라이언스 보정 → 원점 → 변환 → 창이다. 회귀에 절편 c를 두므로 기울기는 x₀ 오차에 1차로 무관하고, x₀는 창 위치와 압축 변환(2차)에만 들어간다. C를 빼지 않으면 굽힘 G2에서 −0.44%(C·k = 1.8e-7 m/N × 24.4 kN/m, 계산).
- 시험측만 계산한다(해석측 곡선에는 쓰지 않는다). 같은 input_hash → 같은 E_d,k. 아래에서 종류가 하나인 잡의 E_d,k를 그냥 E_d로 쓴다.

#### 8.9.4 압축 (`cylinder`·`box`, 기준 길이 L_b = h₀)

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 변환 | λ = h₀/(h₀ − x'), **ε = ln λ, σ = F/(A₀·λ^(2ν_k))**(탄성 구간 단면 A = A₀·λ^(2ν_k) — 포아송 수축). A₀ = πD₀²/4(cylinder), W·T(box). ν_k = 운동학 `lateral`이 `poisson`이면 ν, `incompressible`이면 0.5(§8.9.7). LS-DYNA MAT_024(하이포탄성·코시 응력)의 무마찰 균일 압축에서 σ = E·ln λ 그대로. `kind = "true_log_poisson"`. 공칭 정의(ISO 604 σ = F/A₀, ε = x'/h₀)는 쓰지 않는다 — 창 끝이 변형률 0.25%를 넘으면 기하 강화가 들어가 G2 대역 창에서 +2.6–2.8%(1.7 E0 힌트의 편향, 측정) | — |
| ν | 출처 순서: 슬롯 기준 카드 `reference.elastic.poisson_ratio` → MatNexus 선언 ν(`declared_poisson_ratio`, [api.md §4.5.3](api.md), run의 시험 온도에 가장 가까운 점) → 없으면 run 실패(`reason: no_poisson_ratio`, §8.9.8). 1.8 API는 identify 슬롯에도 카드 ν를 요구하므로(api.md §4.3 `POISSON_RATIO_REQUIRED`) **카드 ν가 사실상 유일한 출처**이고 둘째 출처는 결과 `conversion.nu_declared`로 기록만 된다. 게다가 MatNexus는 ν를 재료 기본 칸에 두고 선언 물성 줄에서 빼므로 `declared_poisson_ratio`는 대부분 없다(api.md §4.5.3·A-15) | — |
| 마찰 보정 K_fric | 운동학 `end_friction = true`일 때만. **K_fric = 1/(1 + β), β = c_β·ν·μ·D₀/h₀**(box는 등가 지름 D₀ = √(4WT/π) [추정]). μ: `friction.mode = fixed` → `value`(요청 값 또는 재료 종류별 권장값 — §13.5, 1.8 기본), `share_with` → 리더 시험 μ의 같은 규칙, `identify` → 초기값(`friction.initial`, 없으면 `testspec.compression.mu_initial`) — 식별이 남으면 §8.9.9 순위 2(다른 종류 시험과 결합: plastic 뒤 μ̂로 다시 계산) 또는 순위 3(압축 단독: §8.9.11 (i) joint). μ가 0이면 β = 0. 근거: 독립 축대칭 FE(설계 측정, 선형 탄성, 강체 압판, Coulomb)에서 μ ≤ 0.1이면 축 노드 외 전부 미끄럼이라 강화가 μ에 선형이고, ν 0.30–0.45·h/D 0.5–2·μ ≤ 0.2에서 β 식은 FE 겉보기 강화 대비 상대오차 ≤9%(예: ν 0.38·h/D 1·μ 0.1 FE +2.65%, 식 +2.66%; 고착이면 +9.5%). **검증 범위 밖**(μ > 0.2 — 권장 μ 금속 0.3·고무류 0.4 포함, ν > 0.45 고무류, h₀/D₀ 0.5–2 밖)도 β를 그대로 적용한 direct E를 쓰고 경고(아래 `in_range = false`)만 붙인다 — `femu`로 자동 전환하지 않는다(사용자 결정 2026-12-03). 범위 밖 오차는 G3-18 μ 0.3·0.4 격자(module-boundaries.md §8.1)로 재고, 크면 그때 `femu` 전환을 재결정한다 | `friction_beta_coeff` c_β(0.7) — G3-18 |
| 마찰 보정 경고 | β > `friction_warn_beta`이면 경고 `ELASTIC_FRICTION_CORRECTED`(시험별, context `{beta, mu, mu_source, nu, aspect_ratio, in_range}`). `in_range = false` ⇔ h₀/D₀ < 0.5, h₀/D₀ > 2, μ > 0.2, ν ∉ [0.30, 0.45] 중 하나(보정은 그대로 적용하고 direct E를 쓴다 — 검증 범위 밖이라는 표시. 처리는 경고 + G3-18 결과에 따라 재결정, 사용자 결정 2026-12-03) | `friction_warn_beta`(0.005) |
| 기본 창 | `max_slope_band`(§8.9.6) | `testspec.compression.elastic_window`(`max_slope_band`) |
| 미교정·크로스헤드 | 장비 변형이 x'에 남아 E도 겉보기다(1.7과 같은 한계). 결합 규칙 §8.9.9 ①과 기존 경고 `COMPRESSION_E_UNRELIABLE`(§8.5) 그대로 | — |

#### 8.9.5 3점굽힘 (`box`)

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 변환 | **ε_f = 6·h·s/L², σ_f = 3·F·L/(2·b·h²)**(s = x' — C 보정·원점 이동 뒤 처짐, 처짐계면 처짐계 값. b = `width`, h = `thickness`, L = `span`). ISO 178·ASTM D790·MatNexus 굽힘 공학 변환과 같은 식. `kind = "flexural_engineering"` | — |
| 전단·압입 보정 K_shear | 운동학 `beam_shear = true`일 때만. **K_shear = 1 + 2.4·(1 + ν)·(h/L)²**(Timoshenko, κ = 5/6). 근거: 독립 2D 평면응력 FE(롤러 압력 패치 접촉, 설계 측정)에서 L/h 16 크로스헤드 −1.15%·처짐계 −0.90%, 식 −1.28% → 보정 뒤 잔차 크로스헤드 +0.13%p·처짐계 +0.38%p. L/h 10: FE −3.3%, 식 −3.2%. L/h < `testspec.bending.beam_theory_span_ratio`(10)이면 기존 경고 `BEAM_THEORY_APPROXIMATE`(§10.2)가 함께 붙는다 | — G3-18 |
| 대변형 | 보정하지 않는다 — 창 끝(σ ≈ 0.8σ_pl, δ/L ≈ 3.7%)에서 D790 큰 처짐 보정 항 ≈ −0.1%(계산) | — |
| 기본 창 | `prop_limit`(§8.9.6) | `testspec.bending.elastic_window`(`prop_limit`) |

#### 8.9.6 창 규칙

창은 원본 점 (ε_i, σ_i) 집합이다. 기본은 TestSpec 설정값(`testspec.<name>.elastic_window`), 요청 `elastic.window`가 있으면 그 잡의 모든 시험에 그 규칙을 쓴다.

| 규칙 | 정의 | 설정 키(기본) |
| --- | --- | --- |
| `max_slope_band` | **3단계 토우 맞춤 구간**의 원본 점. `toe_method = max_slope`: 0 < x' ≤ x_fit_hi − x₀(§5.2 ④ 맞춤 구간 끝, 직선성 가드·축소 뒤 최종 값)인 점 중 σ ≥ f_b·σ_end(σ_end = 그 점들의 σ 최대값). `force_window`: 3단계 맞춤 점 그대로(y ∈ [`toe_fit_lo`, `toe_fit_hi`]·F_peak, 피크 이전). 대역 창 폭은 §5.2 잡음 연동 w를 그대로 따른다 — ASTM D695 「가장 가파른 처음 직선 구간」, MatNexus 접선법(가장 가파른 창 + 잡음 안에서 구별되지 않는 창 결합)과 같은 취지이며 고정 폭 창은 쓰지 않는다(MatNexus 고정 폭 0.001은 G2 잡음에서 대역이 항복 너머까지 묶여 −43%, 측정) | `engine.elastic_direct.band_stress_floor` f_b(0.1) |
| `prop_limit` | **비례한도 창**. ① 시작 직선: `max_slope_band`의 점으로 σ = E⁽⁰⁾ε + c⁽⁰⁾ 회귀, ε_s = 그 점들의 ε 최대값, i_s = ε ≥ ε_s인 첫 점. ② 잡음 σ̂_σ = §5.4 σ̂_d를 처음부터 ε ≤ 2ε_s인 원본 점(최소 10점)의 σ에 적용(R > `alignment.noise_ratio_max`인 run은 /R, §5.4). ③ 평활 창 점 수 m = min(max(5, ⌈(3σ̂_σ/(d·σ_ref))²⌉), max(5, ⌊(n − i_s)/4⌋)), σ_ref = Eε_{i_s} + c — **반복마다 현재 직선 (E, c)**(첫 반복은 ①의 (E⁽⁰⁾, c⁽⁰⁾), 그 뒤는 ⑤에서 갱신한 값)로 계산하고, 평균 잔차의 표준오차가 d·σ_ref/3 이하가 되게 한다. σ̂_σ = 0이면 m = 5가 우선하고, 그 밖에 σ_ref ≤ 0이면 m은 상한 max(5, ⌊(n − i_s)/4⌋)이다(설계 스크립트 `ed.py`와 같음). (2026-12-03 메인 정정 — N-A Verifier: 이전 문구 「σ_ref = E⁽⁰⁾ε_{i_s} + c⁽⁰⁾」는 계약 측정 근거인 설계 스크립트 `docs/evidence/1.8/elastic_direct/ed.py` `w_plb`(`prop_limit_back`)와 달랐다 — 이 절·§8.9.13·module-boundaries.md O-50의 측정 수치는 모두 이 정의로 잰 값이라 정정으로 바뀌지 않는다.) ④ **후행** 평균 잔차 r̄_i = mean(r_{i−m+1}, …, r_i), r = σ − (Eε + c). σ_pl = r̄_i < −d·(Eε_i + c)인 첫 i ≥ i_s의 σ_i(ε_pl = ε_i), 없으면 마지막 점. ⑤ 창 = {σ ∈ [a, b]·σ_pl, ε ≤ ε_pl}로 회귀해 (E, c)를 갱신하고 ε_s = 창의 ε 최대값으로 ②–⑤를 반복 — 모두 `prop_limit_iterations`회 | `prop_limit_dev` d(0.01 — §5.1 `elastic_dev_tol`과 같은 1%), `prop_limit_window` [a, b]([0.1, 0.8]), `prop_limit_iterations`(2) |
| `iso_chord` | ε ∈ [ε_a, ε_b]인 점 회귀(ISO 604·178의 현 구간 0.05–0.25%를 두 점 현 대신 구간 회귀로 — MatNexus `regression`과 같음). **선택 사항**: G2 잡음 0.5%에서 압축 8.7/24.4%·굽힘 4.7/10.5%(창 폭 0.2%의 정보 한계, 측정) — 저잡음 원시 데이터(신율계·처짐계)용 | `iso_strain_window` [ε_a, ε_b]([0.0005, 0.0025]) |
| `stress_band` | σ ∈ [a, b]·σ_max(하중 구간 피크 이전 최대 σ) 회귀. 각 경계는 「5점 연속 도달」(경계를 넘은 상태가 연속 5점 이어지는 첫 점 — MatNexus 응력 띠와 같은 규칙). 선택 사항(압축은 띠가 소성에 걸려 쓰지 않는다 — G2 −59 ~ −62%) | `stress_band` [a, b]([0.1, 0.4]) |
| `user` | 요청 `elastic.user_window`의 한 축 `strain`(1) \| `stress`(Pa) \| `displacement`(m, x' 기준)의 [lo, hi] 안 점 회귀 | — |

창 규칙 비교(설계 측정, 탄성 구간만, FE 평가 없음, 잡음 0.5%, 13시드 \|E\| 중앙/최대 %; 압축은 ν_k = 0.5 대리모델 정합): 압축 O-23 h₀/D₀ 1.0 — `max_slope_band` 균일 5000점 0.22/0.84·2000점 0.53/1.39·원시 2만 점 0.20/0.56·LTTB 2만 → 5천 점 0.39/1.00, `prop_limit` 0.47/1.62·0.36/1.80·0.50/1.18·1.03/1.79(LTTB에서 −1.0% 편향 — 잡음 추정이 틀어져 비례한도가 늦게 잡힘), 공칭 k₀ 환산(1.7 E0 힌트) 2.8/3.4. 굽힘 O-5(300점) — `prop_limit` **0.14/0.50**, `max_slope_band` 0.28/0.95(→ O-5 테이블 최대 5.49%로 불합격). 굽힘은 E 0.5%가 판정을 가르므로(§8.9.13) 비례한도, 압축은 LTTB·희소 탄성 구간에서 안정한 대역을 기본으로 둔다. 완만한 꺾임(Swift ε₀ 0.001) 대조에서는 압축 대역 −0.97/2.05%(ν 카드)·비례한도 −0.4/0.98%로 순서가 바뀐다 — 실재료 기본 창은 G4-3에서 다시 정한다.

#### 8.9.7 솔버 탄성 운동학과 보정

직접 산정 E는 「그 솔버의 순방향 모델로 시험 곡선의 탄성 기울기를 재현하는 E」로 정의한다. 보정을 그 모델에 맞춰 켜고 끈다([plugins.md §4.2](plugins.md)).

| 선언 필드 | 값 | 효과 |
| --- | --- | --- |
| `lateral` | `poisson` / `incompressible` | 압축 변환 ν_k = 카드 ν / 0.5 |
| `end_friction` | true / false | 압축 K_fric 적용 / K_fric = 1 |
| `beam_shear` | true / false | 굽힘 K_shear 적용 / K_shear = 1 |

1.8 선언: `lsdyna` = (`poisson`, true, true). `surrogate_beam`·`surrogate_compression` = (`incompressible`, false, false) — 압축 대리모델은 탄성에서도 체적 보존·마찰 항 φ = 0, 굽힘은 Euler 보. 그래서 G2는 설정을 바꾸지 않고 판정한다(대리모델에 카드 ν 0.38 변환을 쓰면 +0.3–0.55% 계통 편향 — O-24 μ 0.3 5000점 E 최대 1.64%로 O-23 E 기준 초과, 측정).

#### 8.9.8 품질 지표와 실패 처리

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 회귀 | 창 원본 점 n_W개로 σ = E_app·ε + c 최소제곱. SE_app = √(s²/Σ(ε − ε̄)²), s² = 잔차 제곱합/(n_W − 2). se_rel = SE_app/E_app | — |
| 반쪽 기울기 비 ρ_E | 창 점을 ε 중점 (ε_min + ε_max)/2에서 나눈 뒤쪽·앞쪽 반쪽의 회귀 기울기 비(뒤/앞). 한쪽이라도 점 < 3이거나 앞쪽 기울기 ≤ 0이면 없음 — §5.2 ρ와 같은 계산(MatNexus 「반쪽 기울기 비」 품질 지표와 같은 개념) | — |
| 정밀도 경고 | se_rel > `se_rel_warn` → `ELASTIC_DIRECT_IMPRECISE`(run별, context `{se_rel, points, window_rule}`). 임계 근거: G2 폴리머 2000점 최대 1.02%, 금속형 5000점 1.67–2.28%(범위 밖 재료, 측정) | `se_rel_warn`(0.0125) |
| 직선성 경고 | \|ρ_E − 1\| > max(`halves_tol`, 3·se_rel) → `ELASTIC_WINDOW_NONLINEAR`(run별, context `{halves_ratio, se_rel, window_rule}`) — MatNexus 곡률 경고와 같은 임계식. 창을 자동으로 줄이지 않는다(잡음 0.5%에서 완만한 꺾임 −1% 편향은 2차항 t-검정으로도 검출되지 않는다: t₀ −0.5 ~ −1.8, 측정) | `halves_tol`(0.15) |
| run 실패 | n_W < `min_points`(MatNexus 기울기 모듈 최소 점 수와 같음), E_app ≤ 0 또는 비유한, 창이 빔(맞춤 점 없음 등), 변환 불가(ν 없음, x' ≥ h₀) → 그 run을 뺀다. 경고 `ELASTIC_DIRECT_FALLBACK`(context `{scope: "run", reason}`, `reason` ∈ `too_few_points` \| `nonpositive_slope` \| `empty_window` \| `no_poisson_ratio` \| `conversion_failed`) | `min_points`(5) |
| 시험 실패 | 남은 run 0 → 그 시험을 결합에서 뺀다(`scope: "test"`, `reason: all_runs_failed`) | — |
| 잡 실패 | 어느 종류 k의 결합 대상(§8.9.9)이 비거나(`reason: no_test`, context `kind`), 요청 `params.E`에 lower·upper가 있고 어느 E_d,k가 그 밖(`reason: out_of_bounds`) | — |
| 잡 실패 처리 | `on_failure = femu`(기본): 그 잡 전체를 1.7 단계(`femu`)로 돌리고 경고 `ELASTIC_DIRECT_FALLBACK`(context `{scope: "job", reason, ...}`), 결과 `metadata.elastic.method = femu`·`fallback`. `on_failure = error`: `EngineFailure(ELASTIC_DIRECT_FAILED)`(잡 `failed`, [api.md §7.3](api.md)). run·시험 실패는 두 설정 모두 진행 | `on_failure`(`femu`) |

실패 처리 순서와 근거: 실패는 **run 제외가 먼저**다 — 전제가 깨진 run(점 < 5·E ≤ 0·빈 창·변환 불가)만 빼고 그 시험의 남은 run으로 계속한다. 시험의 run이 모두 빠지면 그 시험을 결합에서 빼고, 같은 종류의 다른 시험으로 계속한다. `femu` 전환(또는 `error`)은 마지막 단계로, 어떤 종류 k에 결합할 시험이 하나도 남지 않았거나 E_d,k가 요청 범위 밖일 때만 잡 단위로 일어난다. 품질 지표(SE·ρ_E) 미달은 경고만 낸다 — 직접 산정과 FE(femu)는 같은 탄성 구간 정보를 쓰므로 잡음 한계는 같고(측정: 대역 창 E ≈ FEMU E 산포), 미달을 FE로 넘겨도 나아지지 않는다. 점 부족·E ≤ 0·창 없음은 그 run에서 직접 산정의 전제가 깨진 것이라 run을 빼고, 한 종류 전체가 비어야 FE 탄성 단계(그런 곡선에서도 경고와 함께 값을 냄)로 넘긴다 — `femu` 자동 전환이 잡을 살린다. 전환은 결과에 항상 드러난다. 운영에서 전환을 원하지 않으면 `error`.

#### 8.9.9 run·시험 결합 (모듈러스 종류별)

| 항목 | 규칙 |
| --- | --- |
| run 평균 | E_t = mean_r E_r(남은 run, §12 T-4와 같은 산술평균). se_t² = max(Σ_r SE_r²/n², s_t²/n)(n = 남은 run 수, s_t = run E의 표본표준편차 — n ≥ 2일 때만 둘째 항). 곡선 안 잡음과 시편 간 산포 중 큰 쪽 |
| 결합 범위 | **같은 모듈러스 종류 k의 시험끼리만**(사용자 결정 F1). 종류가 다른 시험의 E는 서로 결합·대체하지 않는다 — 굽힘 E로 압축 E를 닫거나 그 반대로 하지 않는다 |
| 결합 대상 U_k | 종류 k의 시험에서 아래를 뺀다. 단 빼면 U_k가 비는 경우에는 그 규칙을 적용하지 않는다(§8.9.8 시험 실패 → ① → ② → ③ 순서로 판단). ① **미교정 압축**: 크로스헤드·C 없음(`compliance.applied = false`, `reason = missing`) — 같은 종류에 교정된 압축(C 있음·압축계)이 있을 때만 빠진다. ② **μ 식별 압축**: 잡 시작 시 μ가 식별 변수인 압축 시험(`friction.mode = identify`와 그 μ를 쓰는 `share_with` 시험) — **결합에 남은 사용자 입력 μ 압축**(아래 정의 — 시험 실패·① 뒤에도 U_k에 남은 것)이 있을 때만 빠지고, 그때 μ 식별 압축의 FE도 ①–③ 뒤 결합한 E_d,compressive(1.8 기본에서는 사용자 입력 μ 압축들의 직접 E)를 쓴다(**joint 없음** — D4의 강제 joint도 없고, §8.9.11 (ii) 설정 `engine.elastic_direct.joint`가 `on`(G3-17 결과 포함)이어도 이 압축 E는 joint로 풀지 않는다. 사용자 결정 G2·12-03 「joint 없음」 — 결정 원문의 「μ 고정 압축」은 12-03 결정으로 사용자 입력 μ 압축). ③ **권장값 압축**(메인 해석 2026-12-03 — 12-03 사용자 결정 「권장 μ 오차 전달 방지」 근거): μ가 재료 종류별 권장값인 압축(`friction.source = recommended_<c>`, §13.5 3번) — 같은 종류에 **결합에 남은 사용자 입력 μ 압축**(②와 같은 한정 — 시험 실패·① 뒤 U_k에 남은 것)이 하나라도 있으면 빠진다. 그 시험의 FE와 소성 테이블 기여는 그대로이고 FE는 결합된 E_d,compressive(사용자 입력 μ 압축들의 직접 E)로 돈다(②와 같은 처리). μ 식별 압축 유무와 무관하다(있으면 순위 1이 이 E를 쓴다). 결합에 남은 사용자 입력 μ 압축이 없으면(요청에 있었어도 시험 실패·①로 모두 빠졌으면 포함) 빼지 않는다(권장값 압축끼리 결합, μ 식별 압축은 ②도 적용되지 않아 순위 2·3). ③은 direct 모드 1.8 기본에서만 — `femu`(기록용 직접 산정은 ③ 없이 결합)와 1.7 재현 설정(`friction_default = identify` — 권장값 압축이 없고, 값 없는 `fixed`의 레시피 `fric` 압축은 ③ 대상이 아님)에는 적용하지 않는다. 뺀 시험의 E_t는 결과 `metadata.elastic.moduli.<k>.direct.combine.excluded[]`(`reason`: `uncalibrated_compression` \| `friction_identified` \| `friction_recommended`(③) \| `all_runs_failed` — 마지막은 §8.9.8 시험 실패)에 기록 |
| 가중 | 역분산 1/se_t² |
| 미교정 압축만 남음 | ①을 적용하지 못해 U_compressive가 미교정 압축뿐이면 E_d,compressive는 겉보기(장비 변형 포함)다 — 경고 `COMPRESSION_E_UNRELIABLE`(§8.5)를 다른 종류 시험 유무와 무관하게 낸다 |
| 결합에 남은 사용자 입력 μ 압축 없음 | ②를 적용하지 못하면(결합에 남은 사용자 입력 μ 압축 없음 — U_compressive = μ 식별 압축 + 있으면 권장값·레시피 `fric` 압축) μ 식별 압축의 E_t는 μ 초기값 μ₀ 기준으로 시작하고(권장값·레시피 `fric` 압축의 E_t는 자기 μ로 고정, 함께 역분산 결합), 압축 E는 아래 순위 2(잡에 다른 모듈러스 종류 시험이 있음 — plastic 뒤 μ̂ 재보정, joint 없음) 또는 순위 3(압축 단독 — §8.9.11 (i) joint)으로 정한다. 다른 종류의 E는 영향을 받지 않는다 |

**μ 식별 압축의 압축 E — 순위**(사용자 결정 G2·K1, 2026-12-03. **μ 식별은 선택 기능**(요청 `friction.mode = identify`, §13.5 — 사용자 결정 2026-12-03 「μ 입력 기본」)이라 이 순위는 그 선택 경로에만 걸린다. 기본 경로(μ 입력 고정)는 §8.9.2 첫 행 — 입력 μ로 마찰 보정한 직접 E, joint 없음. 위에서부터 처음 맞는 하나. 굽힘 E로 압축 E를 닫지 않는다 — 사용자 결정 F1, 1.8 초안의 「μ 식별 압축은 결합에서 빼고 굽힘 E로 닫음」 기본안은 삭제):

- **사용자 입력 μ 압축**(사용자 결정 2026-12-03 — 순위 1의 조건): μ가 식별 변수가 아니고 μ 값이 요청 `friction.value`(시험별 > 최상위, `mode = fixed`)에서 온 압축 시험 — 1.8 기본에서 결과 `friction.source = fixed_request`. **권장값 압축**(`recommended_<c>`, §13.5 3번)은 해당하지 않는다(권장 μ가 0.1 틀리면 압축 E 약 2.7% 오차가 μ 식별 압축으로 전달되므로). **1.7 재현 설정**(`friction_default = identify`)의 값 없는 `fixed`(레시피 파라미터 `fric`)도 μ가 요청에 없으므로 해당하지 않는다 — 결과 `friction.source`는 1.7대로 `fixed_request`로 남기고(1.7 동작 불변) 순위 판정에서만 요청 `value` 유무로 가른다. 1.7에는 이 순위가 없다(direct 전용 — 재현 키 9번 `femu`에서는 순위를 보지 않음). 권장값·레시피 `fric` 압축만 있으면 순위 2·3으로 가고, 그 압축은 μ 고정 시험으로 결합 U_compressive에 남는다. 사용자 입력 μ 압축이 있으면 권장값 압축은 위 ③으로 압축 E 결합에서 빠진다(메인 해석, 12-03 결정 근거 — 레시피 `fric` 압축은 ③ 대상이 아니다). **「사용자 입력 μ 압축이 있음/없음」의 뜻**(메인 해석 12-03): 순위·②·③·§8.9.2·§8.9.10·§8.9.11과 result.md §4.10·§4.14의 이 조건은 모두 **결합에 남은** 사용자 입력 μ 압축 — §8.9.8 시험 실패(`all_runs_failed`)와 ①(`uncalibrated_compression`)로 빠지지 않은 시험 — 으로 판단한다. 요청에 있어도 모두 빠졌으면 「없음」이다.

| 순위 | 조건 | 압축 E | joint |
| --- | --- | --- | --- |
| 1 | 결합에 남은 사용자 입력 μ 압축이 있음(위 ②) | 위 ①–③ 뒤 U_compressive의 직접 E_d,compressive — **사용자 입력 μ 압축들의 직접 E**(권장값 압축은 ③으로 빠짐, 1.7 재현 설정의 레시피 `fric` 압축은 남음). μ 식별 압축은 결합에서 빠지고 그 FE도 이 E(G2) | **없음**: D4 강제 joint 없고, §8.9.11 (ii)가 `on`(G3-17 결과 포함)이어도 압축 E는 joint 변수가 아니다(사용자 결정 12-03 「joint 없음」 — 다른 종류 E는 (ii) 그대로). 결과 `moduli.compressive.used_source = direct`·`joint = {enabled: false, reason: mu_input_compression}`·`direct.friction_update = null`(result.md §4.14) |
| 2 | 결합에 남은 사용자 입력 μ 압축이 없고(권장값·레시피 `fric` 압축만 있거나, 사용자 입력 μ 압축이 시험 실패·①로 모두 빠져도 여기) 잡에 다른 모듈러스 종류의 시험(굽힘 등)이 있음 | **plastic 단계에서 식별된 μ̂로 마찰 보정한 직접 E**(K1) — 아래 절차 (a)–(f) | D4 강제 joint 없음, §8.9.11 (i) 후보 아님(joint 예약 없음). (ii) 설정 그대로. 결과 `used_source = direct`(joint가 압축 E를 바꾸면 `direct_joint`)·`friction_update` ≠ null |
| 3 | 압축 단독(잡의 모듈러스 종류가 압축 하나), 결합에 남은 사용자 입력 μ 압축 없음 | μ₀ 기준 직접 E는 시작점, FE(joint)로 정밀화(D4) | §8.9.11 (i) 켬. 결과 `used_source = direct_joint`(joint 채택 시)·`joint.reason = friction_identified`·`friction_update = null` |

순위 2 절차(K1):

- (a) `elastic_direct`: μ 식별 압축 시험 t마다 §8.9.4 β를 μ 초기값 μ₀_t로 계산해 E_t(μ₀), 위 run 평균·역분산 결합으로 E_d,compressive(μ₀)(권장값·레시피 `fric` 압축이 있으면 그 E_t는 자기 μ로 고정한 채 함께 결합, (c)에서도 바뀌지 않는다).
- (b) `plastic` 1회차: 압축 시험 FE는 E_d,compressive(μ₀) 고정, 다른 종류 시험은 자기 E_d,k 고정, 소성 변수·μ 공동 식별(§8.9.2).
- (c) μ̂ 재보정(FE 0회): 1회차 최적 θ의 μ — 시험 t의 μ̂_t(`share_with` 시험은 리더의 μ̂, `friction_check`가 고정한 시험은 그 고정값 = μ₀_t) — 로 §8.9.4 β·K를 다시 계산하고 같은 run 평균·결합으로 E_d,compressive(μ̂). 창·E_app·SE_app·ν는 (a) 그대로(μ만 바뀐다). δ = E_d,compressive(μ̂)/E_d,compressive(μ₀) − 1.
- (d) |δ| ≤ `engine.elastic_direct.friction_update_tol`(0.003)이면 끝 — 압축 E = E_d,compressive(μ₀)(1회차 FE가 쓴 값, μ̂ 보정값과 차 ≤ tol). |δ| > tol이면 `plastic` 2회차를 **한 번만** 돈다: 압축 FE = E_d,compressive(μ̂) 고정, 초기점·변수·범위 = 1회차와 같음, 최적화기 = 같은 설정의 새 인스턴스(1회차 최적에서 이어 시작하지 않는다 — 측정 절차 그대로), `friction_check`는 다시 하지 않는다. 2회차 결과가 plastic 단계 결과이고(1회차는 기록만), 2회차 뒤에는 다시 재보정하지 않는다 — 압축 E = E_d,compressive(μ̂)(1회차 μ̂ 기준, 2회차 μ̂는 결과 μ로만 남는다). 예산이 모자라면 2회차를 생략한다(§8.9.2 예산 — `skipped_budget`, 압축 E = E_d,compressive(μ₀)).
- (e) **카드 E = 마지막 plastic 회차의 FE가 쓴 압축 E**. plastic 뒤 카드 E만 μ̂ 보정값으로 바꾸고 소성을 다시 맞추지 않는 방식은 쓰지 않는다 — 소성 테이블·계수·μ̂·잔차·결과 곡선·왕복 검사(result.md §4.9)는 모두 그 FE의 E로 맞춘 값이라 카드 E만 바꾸면 카드가 결과 곡선을 재현하지 않는다(아래 측정 `fc0u`).
- (f) 운동학 `end_friction = false`(대리모델)이면 β = 0이라 δ = 0 → 1회차로 끝(`friction_update.status = no_friction_correction`). G2 판정(module-boundaries.md O-49 O-27)은 이 경로다.
- 기록: `metadata.elastic.moduli.compressive.used_source = direct`, `direct.value` = 압축 카드 E, `direct.per_test[].corrections`의 `friction_beta`·`mu_used`·`mu_source`(`initial` \| `identified_plastic`)는 카드 E를 만든 값, `direct.friction_update`에 μ₀·μ̂·두 E·δ·tol·상태·회차(result.md §4.14). 경고 `ELASTIC_FRICTION_CORRECTED`(§8.9.4)도 카드 E를 만든 β·μ로 낸다.
- **정확도 경고**(사용자 결정 2026-12-03 — μ 식별(선택 기능)을 다른 시험과 결합할 때의 정확도 한계는 G2 기준을 유지하고 결과에 경고·수치를 남긴다): direct 모드에서 압축 E를 이 순위 2로 정했고(`direct.friction_update` ≠ null) 운동학 `end_friction = true`이면(`friction_update.status` ∈ `within_tol` \| `rerun` \| `skipped_budget`) `plastic` 단계 뒤 μ가 식별 변수로 남은 압축 시험마다(`share_with` 시험 포함, `friction_check`가 고정한 시험 제외) 경고 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE`([result.md §4.10](result.md)) 1건 — 최상위 `test_key`, context `{mu_identified, mu_initial, mu_in_range, path, update_status}`: `mu_identified` = 그 시험의 결과 μ(마지막 plastic 회차 최적, joint가 돌면 joint 최적 — `share_with` 시험은 리더 값), `mu_initial` = μ₀_t, `mu_in_range` = `mu_identified` ≤ 0.2(§8.9.4 β 검증 범위의 μ 상한 — `false`면 아래 μ 0.3 행의 한계), `path` = `moduli.compressive.used_source`(`direct` = 위 (a)–(e)의 μ 보정 직접 E, 사용자 결정 K1 \| `direct_joint` = §8.9.11 (ii) `on`으로 joint가 압축 E를 바꿈, D4형), `update_status` = `friction_update.status`. 판정(module-boundaries.md O-49)과 결과 수치는 바꾸지 않는다. 조건 근거(아래 표·「선택 경로의 알려진 한계」, 원자료 `docs/evidence/1.8/k1/`): ① 탄성 마찰 모델에서 결합 μ 식별 압축 E는 K1·D4 어느 쪽도 μ 전 구간에서 압축 카드 기준을 만족하지 못한다 — μ 0.3 K1 중앙 1.10–1.21%, μ 0.15 D4 (i) 범위 최대 1.58–1.71%, `skipped_budget`(카드 E = μ₀ 보정값, `fc0`) μ 0.15 1.39/2.27%. μ 0.15의 K1 2회차(0.25–0.27/1.13%)만 기준 안이지만 측정 μ가 둘(0.15·0.3)뿐이라 μ 값으로 경고를 켜고 끄지 않고 `mu_in_range`로 구별한다. ② `end_friction = false`(대리모델)는 β = 0이라 압축 E가 μ에 걸리지 않는다 — G2 O-27 0.21/0.84%(기준 안), 경고 없음. ③ 순위 1은 압축 E가 사용자 입력 μ 압축의 직접 E라 μ̂와 무관하고, 순위 3(압축 단독, §8.9.11 (i) 범위 joint)은 탄성 마찰 모델에서 (i) 범위로 잰 값이 없어([미측정] — LS-DYNA 경로는 module-boundaries.md G3-14가 μ 0.15 가상 시험으로 판정) 대상이 아니다. `femu`는 경고 집합이 1.7과 같다(result.md §4.10 (1.8) 머리말).

근거(순서 확인과 측정):

- **설계 측정의 순서**: O-27 판정 수치(압축 카드 E 0.21/0.84%·테이블 1.35/1.97%·J/J(참값) ≤1.034·70평가 — `docs/evidence/1.8/f1/f1.py` 변형 `f1_off`·`f1/f1_o27.jsonl`, 1.7 최종 위 재측정 0.21/0.84·1.36/1.99·1.035·72 — `rebase17/f1_o27.jsonl`)는 압축 E = 직접 E(ν_k 0.5)를 `params.E.fixed_value`로 plastic 전체에 고정하고 plastic 1회로 끝낸 값이다(끝난 뒤 E 갱신·2회차·joint 없음). 대리모델은 탄성 마찰이 없어(`end_friction = false`) μ 보정이 항등이므로 이것이 위 (f) 경로와 같다.
- **μ에 걸린 탄성 구간에서의 순서 비교** [측정 — `docs/evidence/1.8/k1/k1_fric.py`(f1.py + `elastic_direct/b1.py` 「fric/」 패치: 시험 곡선과 식별 해석 모두 탄성 하중 × (1 + (1 − φ)·β_FE(μ, h/D)), β_FE = 독립 축대칭 FE 보간), main `dc5ba33` 코드, O-27 구성, 13시드, μ₀ 0.1, 중앙/최대 %, 원자료 `k1/results.jsonl`·`results.jsonl.seeds`]:

| 구성 · 변형 | 압축 카드 E | 테이블 | J/J(참값) 최대 | \|Δμ\| | 평가 |
| --- | --- | --- | --- | --- | --- |
| table μ_true 0.15(O-27 픽스처) · `fc0` μ₀ 보정 E로 plastic 1회, 끝 | 1.39/2.27 | 1.38/2.13 | 1.093 | 0.0059/0.0170 | 78 |
| table μ 0.15 · `fc0u` 같은 plastic 뒤 카드 E만 E(μ̂)로 바꿈(재실행 없음) | 0.25/1.13 | 1.38/2.13(`fc0` 그대로) | `fc0`의 J는 E(μ₀)로 맞춘 값 — 카드와 불일치 | 0.0059/0.0170 | 78 |
| table μ 0.15 · `fc2` = 순위 2 절차(δ 1.13/1.31% > tol → 13/13시드 2회차) | **0.25/1.13** | 1.26/2.10 | 1.033 | 0.0025/0.0130 | 137 |
| table μ 0.15 · (참고) 참 μ로 보정한 E 고정 | 0.20/0.96 | 1.20/2.09 | 1.038 | 0.0024/0.0110 | 72 |
| coeff μ 0.15 · `fc0` / `fc2` | 1.39/2.27 / 0.27/1.13 | 0.52/3.07 / 0.52/2.65 | 1.334 / 1.202 | 0.0059/0.0168 / 0.0028/0.0125 | 43 / 84 |
| table μ 0.3(β 검증 범위 μ ≤ 0.2 밖) · `fc0` / `fc2` / 참 μ | 5.36/6.25 / 1.10/2.21 / 0.28/1.02 | 1.82/2.87 / 1.12/2.22 / 1.00/2.20 | 1.500 / 1.153 / 1.058 | 0.0411/0.0519 / 0.0108/0.0219 / 0.0067/0.0120 | 74 / 151 / 70 |
| coeff μ 0.3 · `fc0` / `fc2` | 5.36/6.25 / 1.21/2.23 | 1.63/2.94 / 0.47/1.38 | 1.554 / 1.144 | 0.0430/0.0528 / 0.0094/0.0217 | 40 / 93 |
| (공정 비교, D4 경로) table μ 0.15 · joint ±2%(E(μ₀) 중심) / §8.9.11 (i) 범위 | 0.58/1.25 / 0.58/1.58 | 2.11 / 2.11 | 1.022 / 1.022 | 0.0033/0.0110 / 0.0033/0.0114 | 118 / 118 |
| (D4) coeff μ 0.15 · ±2% / (i) 범위 | 0.55/1.25 / 0.60/1.71 | 1.84 / 1.70 | 1.048 / 1.021 | 0.0034/0.0111 / 0.0035/0.0105 | 80 / 80 |
| (D4) table μ 0.3 · ±2% / (i) 범위 | 3.25/4.13 / 0.27/1.88 | 1.80 / 2.19 | 1.304 / 1.050 | 0.0265/0.0379 / 0.0059/0.0198 | 114 / 114 |
| (D4) coeff μ 0.3 · ±2% / (i) 범위 | 3.25/4.13 / 0.30/1.85 | 2.47 / 1.13 | 1.303 / 1.034 | 0.0264/0.0379 / 0.0056/0.0199 | 80 / 80 |

- μ₀ 보정만으로 끝내면(`fc0`) 압축 E에 μ₀와 μ의 β 차가 남고(μ 0.15에서 +1.39%), 소성·μ도 그 E에 맞춰진다(J비 최대 1.09–1.55) — plastic 뒤 μ̂ 갱신이 필요하다.
- 카드 E만 바꾸면(`fc0u`) E 수치는 2회차와 같지만 소성 결과·μ̂·J는 E(μ₀)로 맞춘 그대로다. 2회차(`fc2`)에서 테이블·μ·J가 바뀌므로(table J비 1.093 → 1.033, \|Δμ\| 최대 0.017 → 0.013, coeff 테이블 최대 3.07 → 2.65%) 갱신만 하면 카드와 소성 결과가 어긋난다 → (e).
- 순위 2 절차의 압축 E는 μ 0.15에서 압축 카드 기준(O-49: 중앙 ≤0.75%·최대 ≤1.5%) 안이고 참 μ 보정 값에 가깝다. 대가는 plastic 2회 — 평가 78 → 137(table)·43 → 84(coeff). 탄성 마찰이 없는 G2 대리모델에서는 δ = 0이라 2회차가 없고 `f1_off`의 70평가 그대로다. coeff J비 최대 1.202는 판정 기준(≤1.2, G2 대리모델)과 다른 모델의 기록값이다.
- μ 0.3(β 검증 범위 밖): 1회차 μ̂ 편향(\|Δμ\| 0.041)이 E(μ̂)에 남아 1.10/2.21% — 재보정 1회 규칙의 한계(2회차 μ̂는 0.011로 나아지지만 E는 다시 고치지 않는다). 범위 밖은 `ELASTIC_FRICTION_CORRECTED` `in_range = false`(경고 + G3-18 결과에 따라 재결정 — §8.9.4) 그대로다.
- **선택 경로의 알려진 한계**(D4 행 원자료 `k1/results_d4.jsonl`, 2026-12-03 공정 비교): 탄성 마찰이 있는 모델에서 결합 μ 식별 압축의 압축 카드 E는 K1·D4 어느 쪽도 전 구간에서 압축 카드 기준(중앙 ≤0.75%·최대 ≤1.5%)을 만족하지 못한다 — μ 0.15는 K1 안(0.25/1.13%)·D4(i) 최대 초과(1.58/1.71%), μ 0.3은 K1 중앙 초과(1.10%)·D4(i) 최대 초과(1.85–1.88%). J비·평가 수는 D4(i)가 낫거나 같다. 기준은 G2 대리모델(탄성 마찰 없음)에서만 판정하며(module-boundaries.md O-49 「선택 기능」) 이 표는 기록이다 — 사용자 결정 2026-12-03 「μ 입력 기본」의 근거. 이 한계는 기준을 바꾸지 않고(완화 없음) 결과 경고 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE`(위 「정확도 경고」)로 알리며 수치는 기록으로 남긴다(사용자 결정 2026-12-03).
- 측정은 2회차에서 `friction_check`(2평가)도 다시 돌렸다(설계 스크립트 `direct_fc2`와 같은 「처음부터」 실행). 계약은 체크를 다시 하지 않는다(1회차 판정 그대로 — 평가 수만 2 적다).
- 압축 단독(O-24형)은 μ₀ 보정만이면 μ 0.15·0.3에서 J비 1.29·2.16(`direct_fc`), 같은 재보정·2회차 절차로도 μ 0.15 E 0.52/1.53%·J비 1.076, μ 0.3 1.53/2.54%·1.307(`elastic_direct/b1_t0.jsonl` `fric/O-24` 변형 `direct_fc2` — 잡을 처음부터 다시, 평가 합 156–171)로 결합(μ 0.15 0.25/1.13%)보다 나쁘다 — 굽힘이 소성 테이블을 잡지 않으면 μ̂가 압축 곡선 하나에서 소성과 함께 정해지기 때문이다. 그래서 압축 단독은 순위 3(D4 joint)이다(사용자 결정 K1).

#### 8.9.10 E 고정 방식·출처와 종류별 카드

종류 k마다 E의 출처(사용자 결정 F2: 출처가 다르면 출처대로 기록):

| 경우 | plastic 단계 이후 종류 k의 E | 직접 산정 | 결과 `metadata.elastic.moduli.<k>.used_source` |
| --- | --- | --- | --- |
| 기본(`elastic.source = computed`), E가 θ에 있음 | E_d,k를 종류 k E의 **단계 확정값**으로 둔다 — plastic 단계는 종류 k 시험의 E를 E_d,k로 고정(§3 R3: 1.7의 「elastic 단계 최적값」 자리). (메인 해석 12-03) 1.8 기본(재현 설정 10번 `friction_default: identify` 제외 — 그 설정에는 권장값 압축이 없다)에서 결합에 남은 사용자 입력 μ 압축이 있으면 E_d,compressive는 그 압축들의 직접 E만으로 결합한다(§8.9.9 ③ — 권장값 압축의 E_t는 `combine.excluded`에 `friction_recommended`로 기록만, 그 시험 FE·소성 기여는 이 E로) — 압축 카드 E도 이 값이다. joint가 돌면 그 종류 E는 joint 변수(§8.9.11). (K1) §8.9.9 순위 2의 압축 E는 plastic 1회차 뒤 μ̂ 재보정으로 바뀔 수 있고(그때 plastic 2회차), 단계 확정값은 마지막 plastic 회차가 쓴 값이다 | 본값 | `direct`(joint가 바꿨으면 `direct_joint`) |
| 요청 `params.E.fixed_value` | 1.7 그대로(최우선 외부 E, θ에서 빠짐) — 한 값을 **모든 종류**에 쓴다(사용자 지정). 종류별 사용자 지정 값은 1.8에 없다 | 종류마다 기록(비교·경고 없음) | `user` |
| `elastic.source = matnexus_adopted` | 종류 k 시험 run들의 MatNexus 채택 탄성률 — **같은 종류 값만**(굽힘 run의 `flexural_modulus` → flexural, 압축 run의 `compressive_modulus` → compressive, [api.md §4.5.3](api.md) 조건 ①–⑧)을 `fixed_value`처럼 쓴다(θ에서 빠짐). 표기는 「겉보기 E(MatNexus 정의)」 — 압축 공칭 변환·마찰 미보정, 굽힘 전단 미보정 | 종류마다 기록 | `matnexus_adopted` |
| `femu` | 1.7(E 하나를 모든 시험이 공유, FE 식별). `elastic.source = matnexus_adopted`와 함께면 400 `ELASTIC_SOURCE_UNAVAILABLE`(`method_femu` — 공유 FE E와 종류별 외부 E는 정의가 맞지 않음, api.md §4.5.3 ⑧) | 종류마다 기록 | `fe` |

- 결과 `metadata.elastic.moduli`(result.md §4.14)는 종류 k마다 출처별 값(`direct`, `matnexus_adopted`, `user`, `fe`)을 **나란히** 싣는다. 종류가 다른 값끼리, 출처가 다른 값끼리 비교·경고하지 않는다(F2 — 같은 종류·같은 정의라도 경고 대신 값만 기록).
- **종류별 카드**(사용자 결정 F3, result.md §2 `cards[]`): 결과 카드를 종류 k마다 따로 낸다 — 소성 테이블·계수는 같고 `elastic.youngs_modulus`만 그 종류의 최종 E. 종류가 하나(단일 시험 포함)이거나 E가 모든 종류에 같은 경우(`femu`, 모드 B, `params.E.fixed_value`)에는 카드 1개(1.7과 같음). 1.7 필드 `card_blocks`는 **주 카드** = 요청의 첫 시험 종류의 카드.
- 초기값 힌트: E가 θ에 있으면 엔진이 TestSpec `initial_hints()` 결과의 `E0`를 주 카드 종류의 E_d,k로 바꿔 MaterialModel `initial_guess`에 넘긴다(TestSpec 식 §10.5·§13.10은 그대로, `sigma_y0`·`eps_p_max0`·`flow_*`는 바꾸지 않는다). 요청 `params.E.initial`은 direct 모드에서 쓰이지 않는다.
- 결과 `identified_params.E`(1.7 필드): 주 카드 종류의 E(`stage = elastic`, `value` = 최종 E, `initial` = E_d,k). 종류별 값은 `cards[]`·`metadata.elastic.moduli`. `termination.e_by_stage[]`는 종류별 원소(`kind`).

#### 8.9.11 joint (direct 모드)

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 실행 | 종류마다 정한다. (i) **압축 단독 잡**(잡의 모듈러스 종류가 압축 하나)에서 μ 식별 압축이 있고 결합에 남은 사용자 입력 μ 압축이 없으며(§8.9.9 순위 3 — 권장값·레시피 `fric` 압축은 함께 있을 수 있음) `friction_check` 뒤에도 그 μ가 식별 변수로 남으면 압축 E에 대해 **켬**(사용자 결정 D4). 다른 종류 시험과 결합된 μ 식별 압축(순위 2)은 (i)이 아니다 — joint 없이 plastic 뒤 μ̂ 재보정(사용자 결정 K1, 2026-12-03). (ii) 그 밖의 종류(와 (i)이 아닌 압축 — 순위 2, μ 식별 압축이 없는 압축 포함)는 설정 — 기본 **끔**(사용자 결정 D3). **§8.9.9 순위 1의 압축**(결합에 남은 사용자 입력 μ 압축과 μ 식별 압축이 함께)은 (ii)가 `on`이어도 압축 E를 joint에서 풀지 않는다(사용자 결정 12-03 「joint 없음」, 결과 `reason = mu_input_compression`) — 켠 종류가 하나도 없으면 joint 단계가 없다. G3-17 게이트에서 **무잡음** LS-DYNA 가상 시험의 \|E_joint/E_d − 1\|이 0.5%를 넘으면 기본을 `on`으로 바꾼다(잡음 시드는 기록만 — G2에서도 잡음만으로 0.5%를 넘는 시드가 굽힘 3/13·압축 3–7/13)([module-boundaries.md §8.1](module-boundaries.md)). `engine.stages.joint.enabled = false`면 (i)·(ii) 모두 끔. 탄성 전용 잡은 생략. joint 단계 변수 = 켠 종류의 E(`"{slot}.E.{k}"`, 종류가 하나면 `"{slot}.E"`) + 소성·비재료 변수 전부. 켜지 않은 종류의 E는 joint에서도 E_d,k 고정 | `engine.elastic_direct.joint`(`off` \| `on`) |
| E 범위 | 종류 k마다. (ii): [E_d,k·(1 − r), E_d,k·(1 + r)](순위 2 압축은 E_d,k = 마지막 plastic 회차가 쓴 압축 E, §8.9.9). (i): [E_d(μ_hi)·(1 − r), E_d(μ_lo)·(1 + r)] — E_d(μ)는 U_compressive의 μ 식별 시험 μ를 그 μ 변수의 상한 μ_hi(하한 μ_lo)로 두고(권장값·레시피 `fric` 압축은 자기 μ 그대로) §8.9.4 β로 다시 계산한 E_d(마찰 보정 범위 전체를 덮는다. 범위 자체는 [미측정] — O-55에서 O-24 μ 0.3으로 확인). 운동학 `end_friction = false`면 (i)도 E_d·[1 − r, 1 + r]. 원 범위와 교집합 | `joint_e_bound_rel` r(0.02) |
| 예산 | 잡 시작 시 joint가 돌 수 있으면((i) 후보 = 순위 3 압축이 있거나, (ii) `on`이고 joint로 풀 종류가 있음 — 순위 1 압축만 있는 잡은 없음) 1.7 §8.2 규칙(하한·명시값 우선·클램프)으로 예약한다. `friction_check` 뒤 (i)·(ii) 모두 아니면 예약을 plastic 몫으로 돌린다. 순위 2(K1)는 (i) 후보가 아니므로 (ii) `off`(기본)면 **joint 예약이 없다**(N_rec에서 d_j 항 제외, §8.9.2). 순위 2의 plastic 2회차는 예약 없이 남은 평가로 돈다(§8.9.2) | — |
| 그 밖 | 1.7 §8.2 그대로(초기점 = plastic 최적 θ, 최적화기, 정체·종료, 선택 목적 Φ 채택, `e_by_stage`). joint 채택(Φ_joint ≤ Φ_plastic)은 잡 전체로 한 번 판정한다 | — |
| 근거(측정) | G2(해석식 대리모델)에서 끔이 테이블·E 모두 낫다 — 굽힘 O-5 table 테이블 최대 3.15%(joint ±2% 4.53%), 평가 57(81). joint는 편향을 회복한다(E +1.3% 출발 → 2.12/4.73%). 실솔버에서는 FE 모델 강성(요소·접촉 페널티·implicit 허용오차)과 해석식 E의 차가 G2에서 보이지 않고, 굽힘은 E 1%가 테이블 5–9%로 증폭된다(E +1% 고정 → 7.05–8.82%·J/J(참값) 1.38) — 그래서 G3 게이트 | — |

#### 8.9.12 MatNexus 채택 E 기록 (사용자 결정 D5·F2)

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 대상 | MatNexus run 중 채택한 처리 결과가 있는 run(조회·필드는 [api.md §4.5.3](api.md)). 값의 종류는 run의 시험 종류로 정해진다 — 굽힘 run `flexural_modulus` → flexural, 압축 run `compressive_modulus` → compressive(인장 run이 들어오는 시험 종류가 생기면 `tensile`). inline run은 없음 | `matnexus.elastic_reference_fetch`(true) |
| 기록 | `metadata.elastic.moduli.<k>.matnexus_adopted`에 run별 값·방법·구간·점 수·R²·`stale`·출처 조건 충족 여부(`eligible`)와 run 평균을 싣는다. 같은 종류의 직접 산정·사용자 지정 값과 **나란히** 둔다 | — |
| 비교·경고 | **하지 않는다**(사용자 결정 F2 — 1.8 초안의 `ELASTIC_MATNEXUS_MISMATCH` 3% 경고 삭제). 종류가 다른 값(예: MatNexus 굽힘 탄성률 대 matobserver 압축 E)은 같은 칸에 섞지 않는다. MatNexus 값은 정의가 다를 수 있다(압축 공칭 변환·컴플라이언스·마찰 미보정, 굽힘 전단 미보정, 기본 압축 방법 할선 10% — G2 폴리머 −71%, 측정) — 판단은 기록된 방법·구간으로 사람이 한다 | — |
| 조회 실패·없음 | 값 없음(`status` = `failed` \| `none` \| `no_modulus` \| `not_matnexus` \| `disabled`). 잡은 진행하고 경고는 없다 | — |
| `femu` 모드·E 외부 값 | 같은 방식으로 기록 | — |

#### 8.9.13 측정 근거 (설계 측정 2026-12-02, 대리모델 G2, 잡음 0.5%, 13시드)

코드: 통합 브랜치 `integ/review-fixes`(1.7 일부 포함 — `lsq` 1.1.0뿐이고 출력 간격·선택 목적·joint 예산은 1.6 규칙, 1.7 구현 전) + 몽키패치(E 고정 = `params.E.fixed_value` + joint 끔, E0 힌트 = E_d, `cmp_g2_lttb` 경로만 1.7 H1·H2 후보 규칙). **1.7 최종 구현과 다른 규칙과 그 영향은 아래 「1.7 최종 규칙 위 재측정」 — 이 절의 수치는 구현 후 재판정한다**(2026-12-03 재기준). 원자료·스크립트: `docs/evidence/1.8/elastic_direct/`(요약 `b1_summary.txt`), 무잡음 행은 `docs/evidence/1.8/f1/n0.py`(출력 `n0.txt`). 압축 E는 ν_k = 0.5(대리모델 운동학 선언). 표기 중앙/최대 %, 평가 = 예산에 드는 FE 평가 수 중앙값.

| 구성 | femu(1.7 방식): E · 테이블 · J/J(참값) 최대 · 평가 | direct(joint 끔) | direct + joint ±2% |
| --- | --- | --- | --- |
| 굽힘 O-5 `mat024_table` | 0.27/0.91 · 2.17/4.56 · 1.000 · 88 | **0.14/0.50 · 2.00/3.15 · 1.088 · 57** | 0.27/0.91 · 2.09/4.53 · 81 |
| 굽힘 O-5 `mat024_coeff` | 0.27/0.90 · 1.68/4.64 · 1.000 · 86 | 0.14/0.50 · 1.11/3.39 · 1.089 · 43 | 0.27/0.91 · 1.57/3.65 · 67 |
| 굽힘 O-4 `mat001` | 0.19/0.32 · 8 | 0.07/0.26 · 0 | — |
| O-22 `mat001` 5000 | 0.07/0.11 · 8 | 0.03/0.14 · 0 | — |
| O-23 h₀/D₀ 1.0 table 5000 / 2000 | 0.31/0.97 · 1.65/3.39 · 1.034 · 106 / 0.57/1.64 · 1.58/3.79 · 1.046 · 108 | 0.22/0.84 · 1.76/3.50 · 1.048 · 64 / 0.53/1.39 · 1.72/4.13 · 1.065 · 71 | 0.31/0.97 · 1.85/3.42 · 104 |
| O-23 h₀/D₀ 1.5 table 5000 / 2000 | 0.38/1.40 · 1.71/3.70 · 111 / 0.45/1.61 · 1.21/3.66 · 108 | 0.18/0.88 · 1.89/3.74 · 72 / 0.52/1.06 · 1.06/4.01 · 70 | 0.39/1.40 · 1.77/3.70 · 105 |
| O-24 μ 0.05 / 0.15 / 0.3 table 5000(μ 식별 — 1.8 기본은 오른쪽 열) | 0.49/1.06 · 1.43/2.33 / 0.68/1.15 · 1.85/3.82 / 0.23/0.59 · 1.52/2.69 | 0.17/0.89 · 1.59/2.37 / 0.21/0.84 · 1.42/3.79 / 0.23/1.16 · 1.68/2.66 | 0.49/1.10 · 1.45/2.32 · 103 / 0.71/1.25 · 1.85/3.81 · 108 / 0.23/0.59 · 1.65/2.67 · 106 |
| 무잡음(O-22·O-23·O-24 μ 0.3 5000·2000, 굽힘 O-4·O-5) | — | \|E\| ≤ 0.017%(최대 0.0168%, 1.8 계약 작성 시 측정 — 1.7 최종 코드 `dc5ba33` 재실행 같음, 출력 `docs/evidence/1.8/f1/n0.txt`) | — |

- **O-27형(굽힘 + μ 식별 압축, 1.8 규칙 = 종류별 E — F1)** [측정, 1.8 계약 개정 시: 몽키패치로 굽힘 케이스 E = 굽힘 직접 E 고정, 압축 E = 압축 직접 E(ν_k 0.5) 시작 → joint ±2%(D4), §8.5 자동 0 끔, 13시드]: `mat024_table` 굽힘 E 0.14/0.50% · 압축 E 최종 0.72/1.13%(직접 0.21/0.84%) · 테이블 1.35/1.93% · J/J(참값) ≤1.019 · \|Δμ\| 0.0035/0.0122 · 평가 110, `mat024_coeff` 0.14/0.50 · 0.66/1.13 · 0.65/1.85% · ≤1.007 · 80. joint 없이 압축 E = 직접 E 고정이면 table 압축 E 0.21/0.84%·테이블 1.35/1.97%·J/J(참값) ≤1.034·70평가, coeff 0.21/0.84%·0.62/1.88%·≤1.013·43평가(변형 `f1_off`) — **사용자 결정 K1(2026-12-03)로 이것이 O-27형의 1.8 기본이다**(§8.9.9 순위 2: 대리모델은 탄성 마찰이 없어 μ̂ 재보정이 항등 → plastic 1회. joint 수치는 D4를 O-27형에 적용했을 때의 기록). §8.5 자동 0을 켠 채 같은 구조로 풀면 압축 E가 +2.27%(범위 끝)로 붙는다(2시드) — direct 모드에서 그 규칙을 끄는 근거. 1.7 방식(E 공유 FE) O-27: table E 0.29/0.91%·테이블 1.35/3.30%·98평가, coeff 0.27/0.88%·0.60/1.03%·60평가 — 종류별 E에서 압축 E를 joint(D4)로 풀면 평가가 table +12%(98 → 110)·coeff +33%(60 → 80)로 늘고, K1(joint 없음)이면 table −29%(98 → 70)·coeff −28%(60 → 43)로 준다. 원자료: `docs/evidence/1.8/f1/f1_o27.jsonl`(13시드), 자동 0 켬은 `docs/evidence/1.8/f1/f1_zero_2seed.jsonl`(2시드).
- 평가 수: joint 끔 기준 굽힘 −35%(table)·−50%(coeff), 압축 μ 고정 −33 ~ −40%, 탄성 전용 −100%. elastic 단계 자체는 6–10평가뿐이고 절감의 대부분은 joint 제거(24–40평가).
- μ 오차(O-24·O-27)는 모든 구성에서 같다(중앙 ≤0.006·최대 ≤0.020).
- **E 편향 민감도**(E를 참값 × (1 + b)로 고정, joint 끔): 굽힘 O-5 table b = ±1% → 테이블 5.33–5.77/7.05–8.82%·J/J(참값) 1.38, +1.3% → 7.03/10.47%·1.52, ±2% → 8.87–11.33/9.48–14.46%·1.86–1.94. 압축 O-23 table 5000 ±0.5% → J비 1.07–1.10, ±1% → 1.14–1.19, ±2% → 1.34–1.40. 직접 E의 허용 편향은 굽힘 ≈ ±0.5%, 압축 ≈ ±1%. joint ±2%는 +2%·−2%·+1.3% 출발을 회복한다(압축 1.31/3.39·1.66/3.53%, 굽힘 2.12/4.73%).
- **탄성 마찰을 넣은 대리모델**(시험·식별 모두 F_탄성 × (1 + β_FE)): O-23 h₀/D₀ 1.0 μ 0.1 고정에서 무보정 E +3.09/4.06%·J비 1.547 → β 보정 0.42/1.36%·1.024·평가 73(femu 0.54/1.55%·117). μ 식별 μ 0.3: β(μ 초기값) 보정만으로 +5.84/6.73%·J비 2.157 → §8.9.9 ②·§8.9.11 (i)의 근거.
- 금속형(σ_y/E 0.28%)은 원시 2만 점에서만 개선(E 0.46/1.43 → 0.31/1.01%), 균일 5000점은 E −1.85%·J비 1.222로 나쁘다 — 1.7 결정(금속형은 G4 범위 밖, 원본 곡선) 그대로(T-18).
- 역범죄 주의: 대리모델은 시험 곡선과 같은 해석식이라 무보정 E가 정확히 맞는다. 위 수치는 「직접 산정 + plastic만」 구조의 잡음·결합 거동이며 실제 솔버와의 모델 형식 차는 G3-17·G3-18이 본다.

**1.7 최종 규칙 위 재측정 — 구현 후 재판정**(2026-12-03, 계약 1.8을 1.7 확정본 위로 옮기며 측정. 코드 = main `dc5ba33`(1.7 구현 0.7.0, 12-03 개정 포함) + 같은 몽키패치(elastic 단계 건너뜀·E 고정 또는 E 시작값·E0 힌트), 압축 직접 E는 ν_k = 0.5(1.8 대리모델 선언), `cmp_g2_lttb` 경로는 후보 규칙 패치 없이 최종 §5.2·§5.4 규칙. 원자료·스크립트 `docs/evidence/1.8/rebase17/`(`r17.py`·`f1r.py`·`results.jsonl`). 13시드, 중앙/최대 %). 설계 측정 코드와 1.7 최종 구현의 규칙 차이와 영향 경로:

| 1.7 최종 규칙 | 설계 측정 코드 | 영향 받는 1.8 수치 | 재측정에서 본 영향 | 표기 |
| --- | --- | --- | --- | --- |
| 출력 간격 `region`, n_e = max(20, 4·`toe_fit_min_points`)(§5.3, 12-03 개정) | `grid_min`(1.6) | 압축 FE 단계(plastic·joint)의 테이블·J·평가 수와 D4 joint가 정하는 압축 E(O-24 — O-27은 K1로 joint 없음, 아래 표 기록 행). 금속형(Ω1 ≈ 1%)은 n_e가 스텝 수를 정한다(≈11,000 → ≈2,000). 직접 E(시험측만, O-50)·굽힘 G2(§5.3 조건에서 같은 간격)는 무관 | O-27 table 압축 카드 E(D4 joint 적용 시) 0.72 → **0.77%**(같은 코드에서 `output_rule: grid_min`이면 0.72/1.13% — 원인 → K1로 1.8 기본은 joint 없음), 금속형 원시 테이블 최대 2.25 → 2.63% | **구현 후 재판정**(O-49) |
| 선택 목적 Φ = ‖r‖²(§8) | 1.6 J + J_reg | 단계 최적·joint 채택 | O-27 table: Φ만 1.6으로 되돌리면 0.74/1.16%(`region` 유지) — `region`과 겹쳐 +0.03%p | 구현 후 재판정 |
| joint 예산 하한 max(ceil(0.2·N), 3·(d_j + 1))(§8.2) | ceil(0.2·N) | joint가 도는 구성의 예약·plastic 몫(O-24 μ 식별 N = 160: 32 → 33. O-27은 K1로 joint 예약 없음 — D4 적용 시 N = 200: 40 그대로), femu 대조 평가 수 | O-27: `min_iterations: 0`으로 되돌려도 같은 값(N = 200에서 미발동) | 기록 |
| §5.2 직선성 가드·§5.4 R 보정(최종 구현) | `cmp_g2_lttb` 경로만 후보 규칙, 균일 G2 픽스처는 미발동 | 압축 직접 E 창(`max_slope_band` = 3단계 맞춤 구간) — LTTB·금속형 | 폴리머 LTTB 직접 E 0.39/1.00%(O-50 설계 값과 같음), 금속형 원시 0.26/1.03% | 변화 없음 — 구현 후 재판정 |
| `lsq` `degraded` 종료 시점 판정(plugins.md §4.1, 12-03 개정)·연속 실패 차단 n_f = 5·plastic 2구간(모드 B) | 누적 카운터 조건·없음·없음 | 경고 `OPTIMIZER_STOP_DEGRADED`만(수치 무관), G2 direct 구성에 곡선 없는 평가 없음, 2구간은 `femu`(O-28)만 | — | 해당 없음 |
| femu 열(위 표 「1.7 방식」) | 1.7 구현 전 규칙 | O-49 원인 분리 ③의 `femu` 대조값 | 1.7 최종 `femu` = O-48 판정값(O-24 μ 0.15 E table 0.68/1.16%·coeff 0.73/1.14% — O-48과 같음. 설계 열의 coeff 0.63%는 1.7 구현 전 값) | 대조값은 O-48·O-54 |

| 구성(1.8 기본 동작) | 설계 측정(위 표·O-49) | 1.7 최종 위 재측정 | 기준(O-49) |
| --- | --- | --- | --- |
| O-27 `mat024_table`, 압축 E joint(D4 적용 — **K1로 1.8 기본 아님**, 기록): 굽힘 E · 압축 E · 테이블 · J/J(참값) 최대 · \|Δμ\| · 평가 | 0.14/0.50 · 0.72/1.13 · 1.35/1.93 · 1.019 · 0.0035/0.0122 · 110 | 0.14/0.50 · **0.77/1.16** · 1.51/1.99 · 1.019 · 0.0035/0.0122 · 112 | 압축 카드 E 중앙 ≤0.75% 초과였음 → **K1로 해소**(판정 대상 아님) |
| O-27 `mat024_table`, 압축 joint 끔 = **1.8 기본(K1, §8.9.9 순위 2 — 대리모델은 plastic 1회)** | 0.14/0.50 · 0.21/0.84 · 1.35/1.97 · 1.034 · 0.0035/0.0119 · 70 | 0.14/0.50 · **0.21/0.84** · 1.36/1.99 · 1.035 · 0.0036/0.0121 · 72 | **기준 안**(압축 카드 E 여유 0.54%p) — O-49 판정 |
| O-27 `mat024_coeff`, 압축 E joint(기록) / joint 끔(**1.8 기본, K1**) | 0.66/1.13 · 0.65/1.85 · 1.007 · 80 / 0.21/0.84 · 0.62/1.88 · 43 | 0.71/1.17 · 0.80/2.01 · 1.019 · 78 / **0.21/0.84** · 0.77/2.01 · 1.016 · 43 | joint 끔 기준 안(O-49 판정), joint 0.71%는 기록 |
| O-27 table 원인 분리(같은 코드, 압축 E joint — 기록) | — | `grid_min` 0.72/1.13 · Φ → `j_plus_reg` 0.74/1.16 · `joint_e_bound_rel` 0.05 0.77/1.16 · `min_iterations: 0` 0.77/1.16 | — |
| O-24 μ 0.15 `mat024_table`, joint(D4) — E · 테이블 · J/J(참값) 최대 · \|Δμ\| · 평가 | 0.71/1.25(ν 카드 시작값) · 1.85/3.81 · 0.970 · 0.0035/0.0120 · 108 | 0.73/1.17(ν_k 0.5 시작값) · 1.89/3.82 · 0.968 · 0.0035/0.0120 · 124 | E 중앙 ≤0.75% — 안(여유 0.02%p) |
| O-24 μ 0.15 `mat024_coeff`, joint(D4) | (미측정) | 0.73/1.19 · 0.99/2.19 · 1.001 · 0.0038/0.0117 · 75 | 안(여유 0.02%p) |
| O-24 μ 0.05 / μ 0.3 `mat024_table`, joint | 0.49/1.10 · 1.45/2.32 / 0.23/0.59 · 1.65/2.67 | 0.51/1.28 · 1.43/2.32 / 0.24/0.60 · 1.60/2.71(O-55 (c)) | 안 |
| O-23 `mat024_table` h₀/D₀ 1.0 5000 / 2000(joint 끔): 테이블 · J/J(참값) 최대 | 1.76/3.50 · 1.048 / 1.72/4.13 · 1.065 | 1.65/3.63 · 1.046 / 1.74/3.91 · 1.058(E 0.22/0.84 · 0.53/1.39 — 직접 E라 불변) | 안 |
| O-23 `mat024_table` h₀/D₀ 1.5 5000 / 2000 | 1.89/3.74 / 1.06/4.01 | 1.74/3.69 · 1.011 / 1.05/4.01 · 1.048 | 안 |
| O-41 (f) 금속형 공칭 0.4 원시 2만 점 `mat024_table`(n_e 영향이 큰 구성): 테이블 · J/J(참값) 최대 · E | 1.46/2.25 · 1.054 · 0.31/1.01(카드 ν) | 1.69/2.63 · 1.063 · 0.26/1.03 | 테이블 3/5%, J 1.2 — 안 |
| 금속형 균일 5000점(T-18 범위 밖, 기준 없음) | E −1.85/2.35 · J 1.222 | E −1.94/2.45 · J 1.253 | 기록 |
| O-42 (d) 폴리머 공칭 0.4 LTTB 2만 → 5천 점 `mat024_table` | 2.38/4.50 · 1.029 · E 0.16/0.97(카드 ν) | 2.48/4.48 · 1.037 · E 0.39/1.00 | 테이블 3/5%, J 1.2 — 안(여유 0.52%p) |
| (대조) 1.7 최종 `femu`: 금속형 원시 / 폴리머 LTTB | 0.46/1.43 · 1.57/2.32 · 1.054 / 0.42/1.38 · 2.57/4.15 · 1.027 | 0.41/1.48 · 1.71/2.64 · 1.060 / 0.42/1.32 · 2.45/4.15 · 1.025 | — |

- 굽힘(O-4·O-5)·탄성 전용(O-22)은 다시 재지 않았다 — 굽힘 G2는 §5.3 조건에서 출력 간격이 같고, direct는 joint 끔이라 예산 하한이 걸리지 않으며, 직접 E는 시험측만 쓴다. Φ 영향(O-48: ≤0.002%p)만 남아 구현 후 재판정으로 확인한다.
- **O-27 「보류」 해소(사용자 결정 K1, 2026-12-03)**: D4 joint를 O-27형에 적용하면 1.7 최종 규칙에서 `mat024_table` 압축 카드 E가 0.77/1.16%로 기준(중앙 ≤0.75%)을 넘었다(원인 = 출력 간격 `region` — Φ와 겹쳐 +0.05%p, 원인 분리 ② `joint_e_bound_rel` 0.05로도 0.77%, 원자료 `rebase17/f1_o27.jsonl`·`f1r_o27_split.jsonl` 변형 `f1`). K1로 다른 종류 시험과 결합된 μ 식별 압축은 joint 없이 plastic 단계 μ̂로 마찰 보정한 직접 E를 쓰므로(§8.9.9 순위 2) O-27의 1.8 기본은 위 표 「압축 joint 끔」 행이다 — 1.7 최종 위 재측정 `mat024_table` 압축 카드 E **0.21/0.84%**·테이블 1.36/1.99%·J/J(참값) ≤1.035·\|Δμ\| 0.0036/0.0121·72평가, `mat024_coeff` 0.21/0.84%·0.77/2.01%·≤1.016·43평가(원자료 `rebase17/f1_o27.jsonl` 변형 `f1_off`) — **기준 안(보류 아님)**. 대리모델에는 탄성 마찰이 없어 D4 joint가 압축 E를 μ와 함께 움직이며 직접 E보다 나빠지는 구조(위 O-27 주)가 원인이고, 탄성 마찰을 넣은 대리모델에서의 순위 2 절차 기록은 §8.9.9 표(`docs/evidence/1.8/k1/`).
- 평가 수 비교(O-49 「평가 수(기록)」)는 설계 측정 femu 열(1.7 구현 전 규칙) 기준이다 — 1.7 최종 `femu`와의 비교는 구현 뒤 O-49·O-54에서 다시 기록한다(예: O-24 μ 0.15 table direct + joint 124평가 대 1.7 최종 `femu` 118평가).

**1.8 구현 값 — N-C 보고값, 독립 재측정 확인(2026-12-04)**(2026-12-03, 구현 = 브랜치 `impl-1.8-nc`(N-A·N-0·N-B·N-C·N-D·N-E 병합본) 기본 설정 `direct`·joint 끔 — 몽키패치 없음, 원자료 `docs/evidence/1.8/o49/`(`o49_direct.jsonl`, 요약 `o49_summary.txt`), 13시드, 중앙/최대 %). 위 「1.7 최종 위 재측정」과 같은 값이면 「같음」. 독립 재측정(2026-12-04, 같은 픽스처·13시드, 원자료 `docs/evidence/1.8/o49/g2_verify.jsonl`)이 같은 값을 확인했다 — O-24 μ 0.15 coeff 0.728/1.194%·table 0.729/1.174%, O-27 압축 카드 0.211/0.843%·굽힘 0.141/0.504%, O-23 h₀/D₀ 1.0 0.218/0.837%·h₀/D₀ 1.5 0.182/0.880%. **기준은 바뀌지 않는다** — 판정은 O-49(독립 Verifier)가 한다:

| 구성 | E · 테이블 · J/J(참값) 최대 · \|Δμ\| · 평가 |
| --- | --- |
| 굽힘 O-5 `mat024_table` / `mat024_coeff` | 0.14/0.50 · 2.00/3.15 · 1.088 · 57 / 0.14/0.50 · 1.22/3.39 · 1.089 · 43 |
| 굽힘 O-4 `mat001` | 0.08/0.26 · 평가 0(기록 평가 1회 — 예산 밖) |
| O-22 `mat001` 5000 / 2000 | 0.03/0.14 / 0.11/0.34 |
| O-23 h₀/D₀ 1.0 table 5000 / 2000 | 0.22/0.84 · 1.65/3.63 · 1.046 · 64 / 0.53/1.39 · 1.74/3.91 · 1.058 · 69(재측정과 같음) |
| O-23 h₀/D₀ 1.0 coeff 5000 / 2000 | 0.22/0.84 · 0.57/1.10 · 1.045 · 31 / 0.53/1.39 · 0.69/1.41 · 1.025 · 31 |
| O-23 h₀/D₀ 1.5 table 5000 / 2000 | 0.18/0.88 · 1.74/3.69 · 1.011 · 74 / 0.52/1.06 · 1.05/4.01 · 1.048 · 69(재측정과 같음) |
| O-23 h₀/D₀ 1.5 coeff 5000 / 2000 | 0.18/0.88 · 1.07/1.77 · 1.070 · 33 / 0.52/1.06 · 0.50/1.97 · 1.018 · 34 |
| O-24 μ 0.05 table / coeff 5000(joint (i)) | 0.51/1.28 · 1.43/2.32 · 0.998 · 0.0023/0.0080 · 103 / 0.52/1.31 · 0.78/1.83 · 0.987 · 0.0026/0.0078 · 70 |
| O-24 μ 0.15 table / coeff 5000 | 0.73/1.17 · 1.89/3.82 · 0.968 · 0.0035/0.0120 · 124 / 0.73/1.19 · 0.99/2.19 · 1.001 · 0.0038/0.0117 · 75(재측정과 같음 — 가장 작은 여유 0.02%p) |
| O-24 μ 0.3 table / coeff 5000 | 0.24/0.60 · 1.60/2.71 · 1.012 · 0.0057/0.0191 · 106 / 0.26/0.62 · 0.54/1.53 · 0.992 · 0.0060/0.0193 · 75 |
| O-24 2000점 μ 0.05 / 0.15 / 0.3(table · coeff) — E | 0.34/1.15 · 0.29/1.13 / 0.69/1.02 · 0.71/1.04 / 0.47/1.68 · 0.48/1.54 |
| O-27 K1(μ 식별 결합, joint 없음) table / coeff 5000 — 굽힘 E · 압축 카드 E · 테이블 · J비 · \|Δμ\| · 평가 | 0.14/0.50 · **0.21/0.84** · 1.36/1.99 · 1.010 · 0.0036/0.0121 · 72 / 0.14/0.50 · **0.21/0.84** · 0.77/2.01 · 1.027 · 0.0044/0.0120 · 43(대조값 `f1_off`와 같음) |
| O-27 K1 2000점 table / coeff — 압축 카드 E · 테이블 | 0.54/1.21 · 1.09/2.07 / 0.54/1.21 · 0.63/1.32 |
| O-27f(μ 0.15 입력 기본 경로) table / coeff | 0.14/0.50 · 0.21/0.84 · 1.36/2.00 · 1.019 · 67 / 0.14/0.50 · 0.21/0.84 · 0.78/2.05 · 1.044 · 33 |
| O-41 (f) 금속형 원시 2만 점 table | E 0.26/1.03 · 1.69/2.63 · 1.063(재측정과 같음) |
| O-42 (d) 폴리머 LTTB table | E 0.39/1.00 · 2.48/4.48 · 1.037(재측정과 같음) |

**기본 경로(μ 입력 고정, 사용자 결정 2026-12-03) 근거** — 압축 E = 입력 μ로 마찰 보정한 직접 E(대리모델은 `end_friction = false`라 보정 없음), joint·`friction_check`·μ 변수 없음:

- 압축 단독 μ 고정: O-23이 이 경로다(위 「1.7 최종 위 재측정」 O-23 행 — h₀/D₀ 1.0 5000점 E 0.22/0.84%·테이블 1.65/3.63%·J비 1.046, 2000점 0.53/1.39%·1.74/3.91%·1.058, h₀/D₀ 1.5 5000점 테이블 1.74/3.69%). 탄성 마찰 대리모델(`elastic_direct/b1.py` 「fric/」, μ 0.1 고정)에서 β 보정 직접 E 0.42/1.36%·J비 1.024·73평가(h₀/D₀ 1.0), 0.41/1.29%·1.051·67평가(1.5)(`b1_summary.txt` 변형 `direct_fc` — μ가 참값이라 보정이 맞음).
- 굽힘 + μ 고정 압축(O-27 픽스처에서 μ = 참값 0.15 고정 — O-27f) [측정, `docs/evidence/1.8/k1/k1_fric.py` 변형 `fx0.15`, main `dc5ba33`, 13시드, 원자료 `k1/results_fx.jsonl`]: G2 `mat024_table` 압축 카드 E 0.21/0.84%·굽힘 0.14/0.50%·테이블 1.36/2.00%·J비 ≤1.043·67평가, `mat024_coeff` 0.21/0.84%·0.78/2.05%·≤1.043·33평가 — O-27 카드별 기준 안. 탄성 마찰 대리모델 table 0.20/0.96%·1.19/2.09%·1.047·63평가, coeff 0.20/0.96%·0.52/2.35%·1.122·33평가.
- **μ 입력 오차**(같은 측정, 참 μ 0.15에 다른 μ를 입력 — 권장값이 실제와 다른 경우의 크기): G2 table 입력 0.1 → 테이블 2.31/2.49%, 0.2 → 1.56/2.10%(압축 E는 보정이 없어 그대로). 탄성 마찰 대리모델 table 입력 0.1 → 압축 E +1.39/2.27%·테이블 2.36/2.67%, 0.2 → −1.17/1.78%·1.45/2.16%, **0.05(플라스틱 권장값을 μ 0.15 재료에) → +2.72/3.61%·테이블 4.06/4.36%(중앙 기준 3% 초과)**. 압축 E 편향 ≈ c_β·ν·Δμ·D₀/h₀(Δμ 0.05 → 1.33%). 판정 항목이 아니라 기록이다(기준은 μ = 참값 입력) — 권장값의 한계는 경고 `FRICTION_RECOMMENDED_USED`와 T-28.

## 9. 케이스·식별성

### 9.1 시뮬레이션 케이스

시험 t의 run들은 해석 입력(노출 파라미터 + 형상 치수)의 상대 차이가 모두 ≤ `cases.dimension_merge_rel_tol`(0.01)이면 평균 치수 케이스 하나로 묶고, 아니면 차이가 허용 이내인 무리별로 케이스를 나눈다(그리디, run 순서). 케이스 ID `"{test_key}-c{n}"`(n=1부터). 평가 1회 = 모든 케이스 해석 1회씩(순차).

### 9.2 사전 점검(잡 생성 시)

| 항목 | 규칙 | 결과 |
| --- | --- | --- |
| 탄성 변수 대 시험 구성 수 | n_E = identify 슬롯 E 변수 수, n_cfg = 서로 다른 시험 구성 수(레시피·노출 파라미터·형상·`stack_axis` 해시가 다른 `tests[]` 원소 수). n_E > n_cfg | `identifiability.precheck_mode`=`reject`(기본) → 400 `IDENTIFIABILITY_UNDERDETERMINED`; `warn` → 경고 |
| 소성 변수 대 데이터 | n_p > (Σ 모든 run의 Ω2 격자점) / `identifiability.min_points_per_param`(5) | 경고 `IDENTIFIABILITY_LOW_DATA` |
| (1.4) 소성 슬롯 대 시험 구성 수 | 모드 B: k_p(plastic 변수가 있는 identify 슬롯 수) > n_cfg (§8.6). n_cfg 계산 시 `test_type`이 다르면 다른 구성 | 첫 줄과 같은 처리(`precheck_mode`) |
| (1.4) μ 변수 | n_p에 μ(비재료 plastic 단계 변수)를 포함한다 | — |

### 9.3 사후 진단(`phase=diagnostics`)

| 항목 | 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 실행 | `identifiability.post_fit`(true)일 때, 각 단계 최종 θ*(1.2: plastic 단계 진단은 joint가 채택되면 **joint 최종 θ*** 기준, 변수는 E 포함 joint 변수 전부)에서 식별 변수마다 전진 차분 1회(상대 스텝 h; log 변수는 곱셈 스텝). 평가는 history `stage=diagnostics`, `budget.max_evaluations`에 넣지 않음 | `post_fit`(true), `fd_step_rel` h(0.02), `max_extra_evals`(30; 초과 시 생략 + 경고 `DIAGNOSTICS_SKIPPED`) |
| 잔차 벡터 | 모든 run·응답·구간 격자점의 √w_k·(F_sim−F_exp)/‖F_exp‖_{Ω_k} 연결 | — |
| 민감도 | 상대 야코비안 S_{gj} = ∂r_g/∂ln θ_j. 정규화 민감도 ‖S_j‖₂ | — |
| 상관 | cov = σ²(SᵀS)⁻¹, σ² = ‖r‖²/(n_res − n_p). 상관행렬 = cov_{ij}/√(cov_ii cov_jj). 상대 표준편차 = √cov_jj. **이 상대 표준편차는 하한 추정이다**: 격자점 잔차를 독립으로 가정하지만 같은 곡선의 이웃 격자점은 강하게 상관돼 실제 자유도가 n_res보다 훨씬 작다. 결과에 `relative_stdev_is_lower_bound: true`로 표기. 상관행렬·민감도·조건수(σ²와 무관)는 그대로 유효 | — |
| (1.1) 계수 비유일 | 계수 모드(`mat024_coeff`)에서 경화식 계수 간 \|corr\|가 높아도 그 자체는 실패가 아니다. 결과 판정·불확도는 테이블 기준(result.md §2) | — |
| 플래그 | \|corr\| > `corr_threshold` → `HIGH_CORRELATION`(민감도 낮은 쪽 고정 권고). ‖S_j‖ < `min_sensitivity` → `INSENSITIVE_PARAM`(고정 권고). cond(SᵀS) > `max_condition` → `ILL_CONDITIONED` | `corr_threshold`(0.95), `min_sensitivity`(1e-3), `max_condition`(1e8) |
| (1.4) μ–경화 상관 | μ 변수와 같은 단계의 재료 소성 변수 중 하나라도 \|corr\| > `identifiability.friction_corr_threshold`이면 `FRICTION_HARDENING_CORRELATION`(`HIGH_CORRELATION`과 별도로 기록). (1.4 보강) 쌍별 상관 외에 **다중 상관**도 본다: 사후 진단 변수의 상관행렬 R에서 VIF_μ = (R⁻¹)_μμ, R²_μ = 1 − 1/VIF_μ(μ를 나머지 변수 전부로 설명하는 정도). R²_μ > `identifiability.friction_vif_r2_threshold`이면 쌍별 상관이 낮아도 같은 플래그. 결과 `identifiability.post_fit[].friction = {param, max_abs_corr, vif, r2}`. 권고(`recommendations[].action`): `add_barrel_diameter`(배럴링 지름 입력), `add_aspect_ratio`(종횡비가 다른 압축 시험 추가 + `share_with`), `fix_friction`(윤활·문헌 μ로 고정). 사후 진단에서만 판정(사전 점검 없음) | `identifiability.friction_corr_threshold`(0.9), `identifiability.friction_vif_r2_threshold`(0.95) |

결과 형식은 [result.md §4.5](result.md).

## 10. 3점굽힘 TestSpec `bending` (1차 구현 대상)

### 10.1 데이터 매핑

| MatNexus | 내부 | 규칙 |
| --- | --- | --- |
| `test_type_key = flexural` | `test_type = bending` | `matnexus_test_type_keys = ("flexural",)` |
| 채널 `force` [N] | y | 필수 |
| 채널 `displacement` [m] (크로스헤드) | x 후보 | §6 |
| 채널 `deflection` [m] (처짐계) | x 후보 | §6 |
| 채널 `time` [s] | 기록용 | 1차 미사용 |
| 시편 치수 `width`, `thickness` | 형상 `dimensions` | 필수(`SPECIMEN_DIMENSION_MISSING`). `measured` 우선, 없으면 `nominal` |
| 시편 치수 `span` | 레시피 파라미터 `span` (매니페스트 `matnexus_key: span`) | 필수(시편 또는 `recipe_params`) |
| 시편 치수 `load_span` | — | 값이 있으면 4점 → 400 `TEST_VARIANT_UNSUPPORTED`(확장 지점) |
| 시편 치수 `total_length` | 형상 `dimensions.total_length` | 없으면 span + 2·`overhang`(레시피 파라미터) |
| 조건 `temperature`, `test_speed` | 결과 메타 기록 | 식별에 미사용(속도 무관 가정) |
| `instrument` | 컴플라이언스 장비 대조 | §7 |

`required_channels() = (("force",), ("displacement", "deflection"))`, `required_dimensions() = ("width", "thickness", "span")`.

### 10.2 검증 규칙

| 검사 | 코드 |
| --- | --- |
| 채널·치수 누락 | `CHANNEL_MISSING`, `SPECIMEN_DIMENSION_MISSING` |
| 4점(`load_span`) | `TEST_VARIANT_UNSUPPORTED` |
| 형상 kind ∉ {box, layered_box, stp} | `GEOMETRY_KIND_NOT_ALLOWED` |
| span ≤ 0 또는 span ≥ total_length | `GEOMETRY_DIMENSION_INVALID` |
| span/thickness < `testspec.bending.min_span_ratio`(4) | `GEOMETRY_DIMENSION_INVALID` |
| span/thickness < `testspec.bending.beam_theory_span_ratio`(10) | 경고 `BEAM_THEORY_APPROXIMATE`(초기값 정확도 저하) |
| 곡선 검사 | 5단계 규칙 실패 코드(`CURVE_*`) |

### 10.3 응답 정의(1차)

| response_key | kind | test_channel | axis | extractor.y | extractor.x | weight | window |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `force_disp` | curve | `force` | `displacement` 또는 `deflection`(§6) | `rcforc_resultant`(매니페스트 `contact_id`, `component: z`, `sign: -1`, `scale: symmetry`) | 크로스헤드: `nodout_disp`(`node.ref: indenter_ref` 또는 매니페스트 ID, `sign: -1`) / 처짐계: 매니페스트 `alt_axes.deflection` | 1.0 | `split: auto` |

`reference_points()`: `midspan_bottom` = {x: 0, y: 0(대칭이면 대칭면), z: "min"} — 처짐계 대응 노드. 처짐계 기준점 `support_top`(지지 롤러 강체 노드)은 지그 생성기가 제공.

`param_space()`(비재료 파라미터, [plugins.md §3 R9](plugins.md)): 1차 bending은 빈 공간. 2차 `compression`은 `mu`(→ 레시피 `fric`, 1.4 §13.5), n차 고속은 `time_shift`(→ 정렬 3단계)를 낸다.

### 10.4 엔진 파라미터 `engine_params()` (예약 `mo_*`, SI → 덱 단위 변환은 어댑터)

| 이름 | 값 | 단위(SI) |
| --- | --- | --- |
| `mo_dend` | X_u · (1 + `testspec.bending.overtravel_ratio`(0.05)) | m |
| `mo_tend` | implicit: `solver.implicit.t_end_s`(1.0) / explicit: mo_dend / `solver.explicit.loading_velocity_m_s`(0.5) | s |
| `mo_htop` | `MeshResult.top_z_at_load_m` | m |
| `mo_hbot` | `MeshResult.bottom_z_m` | m |

`engine_params()`는 위 네 값만 돌려준다. `mo_dtout`, `mo_dtplt`, `mo_dtmax`는 엔진이 5단계 7로 계산해 덧붙인다(TestSpec 소관 아님).

### 10.5 초기값 `initial_hints()` (파라메트릭 형상만, STP는 빈 매핑 → 범위 기본값·FE 1D 탐색)

| 키 | 식 | 비고 |
| --- | --- | --- |
| `E0` | k₀·L³ / (4·b·h³) | 보 이론(48EI, I=bh³/12). k₀ = 3단계 기울기(보정 후). layered_box는 전 단면 등가 E로 슬롯 공통 초기값. (1.8) direct 모드에서는 엔진이 이 값을 E_d로 바꿔 넘긴다(§8.9.10 — 이 식은 그대로) |
| `sigma_y0` | 3·F(x_e)·L / (2·b·h²) | 외층 응력 |
| `eps_p_max0` | max(6·h·X_u/L² − sigma_y0/E0, `testspec.bending.min_eps_p0`(0.01)) | 테이블 노드 상한 참고 |

### 10.6 기준 변형률속도 `reference_strain_rate()`

결과의 「속도 무관」 가정을 구체화하기 위한 공칭 기준 변형률속도 ε̇_ref. 계산식은 TestSpec 소관이며 엔진은 run별 값을 모아 결과 `metadata.rate`([result.md §4.13](result.md))에 기록한다.

| 항목 | bending 규칙 |
| --- | --- |
| 식 | ε̇_ref = 6·h·V / L² (외층 공칭 변형률 ε = 6hδ/L²의 시간 미분) [1/s] |
| h, L | 시편 두께 `thickness`, 지지 스팬 `span` (SI) |
| V | MatNexus 조건 `test_speed`[m/s] 우선(`velocity_source="condition.test_speed"`). 없고 `time` 채널이 있고 `testspec.bending.rate_from_time_channel`(true)이면 하중 구간에서 dδ/dt의 중앙값(`time_channel`). 둘 다 없으면 None + 경고 `REFERENCE_RATE_UNKNOWN` |
| layered_box / stp | h = 하중 방향 바운딩 박스 높이(`top_z_at_load_m − bottom_z_m`) |

## 11. 확장 지점 (계약만, 구현 안 함)

| 단계 | TestSpec | 추가될 것 | 기존 계약에 미치는 영향 |
| --- | --- | --- | --- |
| 2차 | `compression` (MatNexus `compression`) | **(1.4) §13에서 구현 계약으로 승격.** 치수 키 `height`, `diameter`, `width`, `thickness`(MatNexus 「압축」 칸); SW 정의 키 `top_diameter`, `bottom_diameter`(원뿔대); 형상 `cylinder`, `frustum`(축대칭 2D — `axisym`은 메셔 이름이 아니라 토폴로지 `quad4_axisym`으로 흡수); 스칼라 응답 `barrel_diameter`(추출기 `nodout_radial_max`); 마찰 민감도 체크는 Stage 확장값 `friction`이 아니라 별도 phase `friction_check`(§8.4)로, μ 변수의 Stage 태그는 `plastic`; 변형 채널 `strain`(압축계·신율계) | enum 값·선택 필드 추가뿐(MINOR) |
| 2차 | `bending` 4점 | `load_span` 허용, 레시피 jig 생성기 `jig.bending4p_rollers` | `TEST_VARIANT_UNSUPPORTED` 해제 |
| n차 | `*_dynamic`(고속) | `axis=time`, 필터 `cfc`, `time_shift` 보조 변수, `analysis_mode=dynamic`(공칭 변형률속도 > `testspec.dynamic.rate_threshold_1_s`이면 explicit), 질량 스케일링 금지(`glstat_ratio` ≤ `solver.explicit.max_ke_ratio`), 경계조건 초기속도·질량(`mo_v0`, `mo_mass` 예약), 유사도 옵션 `objective.similarity: l2 | iso18571`, 재료 단계 `rate`(Cowper–Symonds `C`,`p` 또는 속도별 테이블) → `rate_table` 블록 | 모두 추가 |
| n차 | `generic` | 사용자 지그 덱(레시피 고정형)과 응답 정의만으로 실행. 매핑은 레시피 매니페스트 `test_type` + `responses` | 없음 |
| (1.8) 이후 | 탄성 직접 산정 확장(§8.9) | 새 TestSpec은 `elastic_support`·`elastic_conversion`([plugins.md §4.5](plugins.md))을 구현하면 direct 모드에 들어온다(엔진 무수정). **전단**(`shear`, 예: V-노치·비틀림): `ElasticConversion.quantity = shear_modulus`(τ–γ 기울기 G) → 엔진이 J2 등방 슬롯의 E = 2·(1 + ν)·G로 바꿔 결합한다(ν는 §8.9.4 출처). **고속**(`*_dynamic`): 1.8은 적용 밖(§8.9.1 (d)). 관성·링잉으로 시간축 탄성 구간 기울기가 재료 E가 아니므로, 확장은 같은 재료 준정적 시험의 E_d를 쓰거나(다중 시험 결합 §8.9.9) 속도 의존 탄성(n차 `rate`)을 연 뒤 정한다. **4점 굽힘**: 변환 ε_f·σ_f를 하중 스팬으로 바꾸는 것만 다르다 | 선택 메서드·enum 값 추가(MINOR) |

n차 고속 TestSpec은 같은 `reference_strain_rate()`로 시험별 ε̇를 내고, 속도 계수 식별 결과를 `metadata.rate`의 같은 필드(`rate_dependence_identified=true`, `rate_model`, `rate_coefficients`, `identified_rate_range_1_s`)에 채운다. 1차 필드 구조는 바꾸지 않는다.

## 12. 가정·미결

| ID | 내용 | 종류 |
| --- | --- | --- |
| T-1 | 정렬 기본값(접촉 2%, 토우 맞춤 10–40%, 탄성 이탈 1%(1.1, 이전 5%), 파손 30% 급락, N=200, 탄성 최소 30점, k=4)은 plan에 없어 새로 정함. G2 결과로 탄성 이탈만 조정, 나머지는 실시험 적용(G4) 후 조정 | 가정 |
| T-2 | (결정 반영) `auto` 변위 채널은 크로스헤드 기본, 처짐계는 `testspec.bending.prefer_deflection=true`로 켜는 옵션 | 확정 |
| T-7 | 토우 맞춤 구간(`toe_fit_lo/hi` = 10–40%)과 탄성 이탈 허용(`elastic_dev_tol` = 0.01)은 실시험 적용 G4에서 조정할 항목 | 가정(G4 조정) |
| T-3 | 비교 구간 상한은 시험 기준으로 고정하고 해석 범위 부족은 8단계 페널티로만 반영(구간이 θ마다 바뀌지 않게) | 가정 |
| T-4 | 다중 run 결합은 run별 J의 산술평균(평균 곡선을 만들지 않음) — run별 잔차·시편별 통계를 남기기 위함 | 가정 |
| T-5 | 식별성 사전 점검 실패 시 거절/경고 — 사용자 결정 대기. 현재 기본값 `reject` 유지(설정 `identifiability.precheck_mode`) | 미결 |
| T-6 | 사후 진단 차분 평가는 예산(`max_evaluations`) 밖 별도 상한 | 가정 |
| T-8 | explicit 재현 검사 기본값(ELFORM 1, IHQ 6, QM 0.1, 0.5 m/s, KE/IE 0.05, 구간 오차·피크 5%)은 초기값. 낙하 모델 설정과 맞춰 조정 | 가정 |
| T-9 | 기준 변형률속도 bending 식 6hV/L², V는 test_speed 우선 | 가정 |
| U-1 | 성공 기준 오차 임계값 미정 — 결과의 `metadata.residuals`로 판정 가능하도록만 계약 | 미결 |
| T-10 | (1.4) 압축 μ는 Coulomb 상수 마찰(정·동마찰 같음, 압판–시편 접촉 한 쌍당 1개)로 본다. 레시피 접촉 카드는 FS = FD = `&fric`, DC = 0 — **G3 확인 항목 G3-13** | 가정 |
| T-11 | (1.4) μ 민감도 체크 판정 임계 = max(하한 0.5%, 3 × 곡선 잡음 수준)(`mu_sensitivity_tol_floor`·`mu_sensitivity_noise_factor`, §8.4)와 체크 값 {0, 0.3}은 plan 값·초기값. MatNexus `/curve` LTTB 축약이 잡음 추정에 주는 영향도 함께 확인. LS-DYNA 원기둥(h/D 0.5–2)에서 판정과 식별 결과(테이블 오차)를 대조해 조정 — G3-7 | 가정 |
| T-12 | (1.4) 압축 토우 맞춤은 `max_slope`(가장 가파른 처음 직선 구간). 창 2%·대역 0.9는 초기값 — G3-8, 실시험 G4에서 재조정. (1.6) 창 = max(2%, 잡음 연동 w_n)·상한 25%, τ = 0.03, 대역 0.7로 조정(G2-압축 Verifier 판정 반영). 실시험 G4에서 재조정 | 가정 |
| T-13 | (1.4) 비교 구간 상한을 공칭 압축 변형률 `max_nominal_strain`(0.6)으로 자른다 — 마찰이 큰 대변형에서 모서리 접힘·implicit 수렴 실패를 피하기 위함 — G3-9 | 가정 |
| T-14 | (1.4) 배럴링 지름은 시험 후(제하 후) 측정값을 최종 변위 시점 해석값과 비교한다(반경 방향 탄성 회복 ν·σ/E·D는 무시) | 가정 |
| T-15 | (1.4) 압축 ε̇_ref = V/h₀(공칭). 진변형률속도는 V/h로 시험 중 증가하나 기록은 공칭 하나로 한다 | 가정 |
| T-16 | (1.4) 다중 시험 결합 가중 W_t 기본 1.0(자동 조정 없음), 배럴링 응답 가중 0.5 — G3-10 | 가정 |
| T-17 | (1.7) `max_slope` 직선성 검사 꺾임 허용 0.25·축소 비 0.5·반복 8은 대리모델 곡선(폴리머형·금속형, 잡음 0–2%, 균일·LTTB·원시)에서 고른 값. 실시험 곡선의 긴 토우(오목 구간)는 ρ > 1이라 축소를 일으키지 않는다고 본다 — G3-8에서 확인 | 가정 |
| T-18 | (1.7) 금속형(σ_y/E ≲ 0.5%)·대변형 압축은 G4 범위 밖(사용자 결정 2026-12-01). 1.7은 `ALIGN_TOE_SEARCH_REDUCED`·`ALIGN_TOE_FIT_NONLINEAR` 경고로 표시하고, 테이블·J는 G2 기준을 충족하지만 E는 기준 밖 | 확정(범위) |
| T-19 | (1.7) 백색성 비 R 임계 1.5·블록 8점은 LTTB 축약(1.33–20배)에서 고른 값. 1.5배 이하 축약(R 1.2–1.5)은 걸리지 않고 σ̂ 1.4배 과대가 남는다. 장비가 미리 평활한 곡선(R < 1)은 다루지 않는다 — G4 실데이터에서 R 분포 확인 | 가정 |
| T-20 | (1.7) 연속 실패 차단은 잡 실패로 끝낸다(사용자 결정 2026-12-02). 「중지 후 마무리」(설계 검토 M7)·차단 시 유효 최적점 마무리·평가 캐시와 재개(M3)는 결과 `termination.reason`·잡 상태 의미가 바뀌므로 이후 버전에서 함께 정한다 | 확정(1.7 실패 종료) / 미결(마무리, 이후 버전) |
| T-21 | (1.7) 출력 간격 `region` 규칙의 n_e = 20(12-03 메인 결정, 1.7 초안 12)·스텝 상한 없음은 대리모델 기준. LS-DYNA implicit의 자동 증분이 DTMAX보다 작게 잡히면 스텝 수는 더 많다 — G3-15에서 스텝 수·평가 시간 실측 뒤 조정 | 가정 |
| T-22 | (1.7) MatNexus `/source` 원본 파일 형식은 MatNexus가 정하지 않는다(장비 파일 그대로, 해석은 MatNexus 내장 파서·부서별 형식 프로파일). 1.7은 「채널 이름 줄 + 단위 줄 + 수치 줄」 구분자 텍스트 표만 읽고 열 대응을 `/curve` 값 대조로 확인한다(§5.5). 단위 줄이 없는 형식·스프레드시트·이진 형식은 `SOURCE_FORMAT_UNSUPPORTED`(`auto`면 `/curve` 대체). 실제 사내 MatNexus 파일에서 지원 비율은 G4에서 확인(module-boundaries.md §8.2 G4-1) | 가정(지원 범위) |
| T-23 | (1.8) 직접 산정 기본 창(압축 `max_slope_band`, 굽힘 `prop_limit`)은 G2(날카로운 항복) 기준이다. 완만한 꺾임에서는 압축 대역 창이 −1 ~ −1.6%로 편향되고 비례한도 창은 −0.4%이며, 잡음 0.5%에서는 통계적으로 검출되지 않는다(§8.9.6·§8.9.8). 실재료 기본 창은 G4-3 실데이터로 다시 정한다 | 가정(G4 조정) |
| T-24 | (1.8) 보정식은 근사다: 압축 마찰 β = 0.7·ν·μ·D₀/h₀(독립 축대칭 FE 대비 상대오차 ≤9%, ν 0.30–0.45·h/D 0.5–2·μ ≤ 0.2 미끄럼), 굽힘 Timoshenko(2D FE 대비 잔차 크로스헤드 +0.13%p·처짐계 +0.38%p, L/h 16). 3D(b/h 2.5)·실제 접촉 페널티·요소 정식화 차와 각기둥 등가 지름은 미측정 — G3-18 | 가정 |
| T-25 | (1.8) direct 모드 joint 기본 끔(사용자 결정 D3)은 해석식 대리모델 G2 근거다. 실솔버에서 직접 E와 FE 모델 유효 강성의 차(무잡음 가상 시험)가 0.5%를 넘으면 기본을 켬으로 바꾼다 — G3-17 판정 | 가정(G3 게이트) |
| T-26 | (1.8) MatNexus 채택 E는 종류·출처별 기록이 기본이고(비교·경고 없음, 사용자 결정 F2) 출처 선택(`elastic.source = matnexus_adopted`)은 같은 종류·조건부다(D5, api.md §4.5.3). MatNexus는 run마다 E를 자동 계산하지 않으며(처리 레시피 실행·채택이 있어야 생김) 정의가 다르다(압축 공칭·무보정, 굽힘 전단 무보정) | 확정 |
| T-27 | (1.8) 탄성계수는 모듈러스 종류별(굽힘 flexural·압축 compressive)로 그 종류의 시험에서만 구하고, 소성 테이블·계수는 시험 종류와 무관하게 하나라고 본다(사용자 결정 F1·F3). 종류 간 E 차(이방성·겉보기 효과·보정식 오차)는 카드별 E로 남기며 소성 쪽은 J2 등방 가정 그대로 | 확정 |
| T-28 | (1.8) 압축 μ는 사용자가 아는 시험 조건이다(압판 무윤활, 사용자 결정 2026-12-03). 권장값(플라스틱 0.05·금속 0.3·고무류 0.4)은 대표값일 뿐이라 실제 μ와 다르면 편향이 생기고(§8.9.13 「μ 입력 오차」), 그 경우 사용자가 값을 넣거나 선택 기능 μ 식별을 쓴다. μ도 재료 종류도 없을 때 거절(400)하는 것은 메인 가정을 확정한 것이다(12-03 메인, api.md A-16) | 확정(기본·권장값) / 확정(12-03 메인, 400) |
| T-29 | (1.8) μ 식별(선택 기능) 압축을 다른 모듈러스 종류 시험과 결합하면 압축 E가 식별 μ에 걸리고, 탄성 마찰 모델 측정에서 K1(μ 보정 직접 E)·D4(joint) 어느 쪽도 μ 전 구간에서 압축 카드 기준을 만족하지 못한다(§8.9.9 「선택 경로의 알려진 한계」). 기준은 유지하고(완화 없음) 결과에 경고 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE`를 붙이며 수치는 기록한다(사용자 결정 2026-12-03). 실솔버(`lsdyna`, `end_friction = true`)에서는 결합 μ 식별 잡마다 붙는다 | 확정 |

## 13. 압축 TestSpec `compression` (2차, 1.4)

`name = "compression"`, `matnexus_test_type_keys = ("compression",)`, `load_mode = "uniaxial_compression"`, `analysis_mode() = "quasi_static"`(implicit 우선, 레시피 fallback explicit). 소유 Impl-Optim(`testspecs/compression.py`).

### 13.1 데이터 매핑 (MatNexus v1.352.0 기준)

| MatNexus | 내부 | 규칙 |
| --- | --- | --- |
| `test_type_key = compression`(CMP) | `test_type = compression` | |
| 채널 `force` [N] (필수) | y | 부호 정규화 §13.3 |
| 채널 `displacement` [m] (크로스헤드, 선택) | x 후보 | §13.3 |
| 채널 `strain` [1] (압축계·신율계, 선택) | x 후보, x = ε·L_b | §13.3 |
| 채널 `time` [s] (선택) | ε̇_ref 추정 | §13.11 |
| 시편 분류 「압축」 치수 `height` | 형상 `height`(초기 높이 h₀, 하중 방향) | 모든 kind 필수(stp 제외) |
| `diameter` | `cylinder.diameter` | cylinder 필수 |
| `width`, `thickness`(하중면 가로·세로) | `box`·`layered_box`의 `width`, `thickness` | box·layered_box 필수 |
| — (**MatNexus 키 없음**) | `frustum.top_diameter`, `frustum.bottom_diameter` | 요청 `geometry.top_diameter`·`bottom_diameter`로만 받는다(api.md §4.4). MatNexus 협의 R5([matnexus-integration.md](../matnexus-integration.md)) |
| — (**MatNexus 키 없음**) | STP 형상 | 요청 `geometry.file_id`(api.md §4.1·§4.4). R5 |
| `SpecimenSizesOut.cross_section`(rectangle·circle·tube·ring·manual) | 요청 `geometry.kind = auto` 판별 | circle → cylinder, rectangle → box. 그 밖·없음은 치수로 판별(diameter만 → cylinder, width+thickness만 → box), 둘 다·둘 다 없음 → 400 `GEOMETRY_KIND_AMBIGUOUS` |
| `SpecimenSizesOut.area` | 면적 대조(run 수준) | run별로 **그 run의 실효 치수**(아래 치수 출처)로 계산한 단면적(cylinder πD²/4, box W·T)과 MatNexus `area`의 상대차 > `testspec.compression.area_check_rel_tol`(0.02) → 경고 `DIMENSION_AREA_MISMATCH`(`run_id` 포함, 값은 형상 치수 사용) |
| `TestRunDetailOut.curve_origin`(measured·digitized·deck_restored·synthetic) | `RunRecord.specimen_meta.curve_origin` | `measured`가 아니면 경고 `RUN_CURVE_NOT_MEASURED`(모든 TestSpec 공통, 엔진이 기록. MatNexus와 같이 막지 않음) |
| 조건 `temperature`, `test_speed`, `testing_group` | 결과 메타 기록, `test_speed` → ε̇_ref | |
| `instrument` | 컴플라이언스 장비 대조 | §7 |
| 요청 `tests[].run_scalars` / InlineRun `scalars`의 `barrel_diameter` [m] | `RunRecord.scalars["barrel_diameter"]` | MatNexus에 없음(SW 정의). §13.6 |

`required_channels() = (("force",), ("displacement", "strain"))`, `required_dimensions() = ("height",)`(kind별 추가 필수 치수는 `validate`가 검사, 누락 `SPECIMEN_DIMENSION_MISSING`).

**치수 출처(decisions 2026-11-30)**: 압축은 `testspec.compression.dimension_source`(`run_effective`) — MatNexus 실효 치수(① 그 시험 파일 값 ② 시편 실측 ③ 규격 공칭), **④ 재료 스펙 두께(`source = material`)는 치수 누락으로 처리**(400 `SPECIMEN_DIMENSION_MISSING`, 요청 `geometry`로 주면 통과). 출처는 결과 `metadata.tests[].dimension_sources`에 run별로 기록(result.md §4.1). 굽힘은 `testspec.bending.dimension_source`(`specimen`, 1.3 동작·해시 보존). Backend 조회 규칙은 [api.md §4.5.1](api.md).

치수 결정 `geometry_dimensions(kind, run, geometry_input, params_si)`(plugins.md §4.5, 1.4): 요청 `geometry` 값 > `RunRecord.specimen_dimensions`(Backend가 시험 종류별 치수 출처로 정규화). 반환 키: cylinder `{height, diameter}`, frustum `{height, top_diameter, bottom_diameter}`, box·layered_box `{height, width, thickness}`, stp `{}`. 케이스 묶음(§9.1)은 이 반환값 + 노출 파라미터로 비교한다.

### 13.2 허용 형상과 모델 축소

`allowed_geometries() = ("cylinder", "frustum", "box", "layered_box", "stp")`. 요청 `kind = auto`는 §13.1로 이 중 하나로 확정된 뒤 검증한다.

| kind | 치수 | 모델 | 시편 요소 | 대칭(매니페스트 `symmetry.type`) | 근거 |
| --- | --- | --- | --- | --- | --- |
| `cylinder` | height, diameter | 축대칭 2D, 전 높이 | `quad4_axisym`(`*ELEMENT_SHELL`, `*SECTION_SHELL` ELFORM 15 기본·14 허용) | `axisym` | plan 「축대칭 2D 모델: 원기둥·원뿔대」. 3D 대비 요소 수 1–2자릿수 감소 |
| `frustum` | height, top_diameter < bottom_diameter | 같음 | 같음 | `axisym` | 같음. 높이 중앙면 대칭이 없어 전 높이 |
| `box` | height, width, thickness | 3D, 1/8 | `hex8` | `eighth`(x0·y0·z0, z0 = 높이 중앙면) — `quarter`·`none` 레시피도 허용 | 사용자 결정 1/8 대칭. 상·하 압판 마찰이 같으면 높이 중앙면이 대칭면(하판 고정·상판 이동은 강체 이동만 다름) — G3-11 |
| `layered_box` | height, width, thickness + layers | 3D | `hex8` | `quarter` 또는 `none`. `eighth`는 대칭면에 수직인 적층이 대칭(층 목록이 회문: 슬롯·두께)일 때만, 아니면 400 `GEOMETRY_SYMMETRY_INCOMPATIBLE` | 모드 B 등가(IC PKG 적층) |
| `stp` | 파일 | 3D | `tet10`(`specimen.element.stp_topology`) | `none`(기존 `SYMMETRY_IGNORED_STP` 규칙. 1.4부터 stp를 허용하는 레시피는 `none`이어야 함 — 정적 검사 `RECIPE_STP_SYMMETRY_INVALID`, [recipe.md §4.3](recipe.md)) | plan STP 사면체 |

**축대칭 요소 정식화 선택(G3 확인 항목 G3-1)**: LS-DYNA 2D 고체 중 축대칭은 `*SECTION_SHELL` ELFORM 14(면적 가중)와 15(체적 가중)이며 둘 다 y축이 대칭축, x가 반경이다. 기본은 **ELFORM 15**로 한다. 근거: ① 체적 가중은 표준 Galerkin 축대칭 정식화로 일반 FE 코드와 같아 implicit 강성행렬이 대칭이고 압판 반력의 전역 평형이 정확하다(본 SW의 응답이 반력이다). ② 축(r=0)에 닿는 요소를 포함하는 원기둥 전 단면 메시에서 쓰는 것을 전제로 한다. ③ 1점 적분이라 소성 비압축 유동에서 체적 잠김이 없다(대신 hourglass 제어 필요 — G3-4). 14는 explicit 대변형에서 축 근처 안정성이 이유로 쓰이는 선택지로 허용만 한다. 확정 기준: 탄성 원기둥(h/D = 1)의 ELFORM 14·15 축대칭과 3D hex8(1/8) 기준 해의 초기 기울기 차 ≤1%, μ = 0.1·공칭 변형률 0.3에서 하중 차 ≤2%, implicit 정상 종료. 미달이면 기본값을 바꾸는 MINOR 개정.

**형상 검증 수치**:

| 검사 | 규칙 | 설정 키(기본) | 코드 |
| --- | --- | --- | --- |
| 종횡비 하한 | h/D(cylinder), h/D_bottom(frustum), h/min(W, T)(box·layered_box) < 하한 | `testspec.compression.min_aspect_ratio`(0.2) | `GEOMETRY_DIMENSION_INVALID` |
| 좌굴 위험 | 같은 종횡비 > 상한 — implicit 정적 해는 좌굴 분기를 놓칠 수 있음 | `testspec.compression.buckling_aspect_ratio`(2.5) | 경고 `COMPRESSION_BUCKLING_RISK` |
| 원뿔대 | top_diameter < bottom_diameter(같으면 cylinder를 쓸 것), 반각 atan((D_b − D_t)/(2h)) ≤ 상한 — G3-12 | `testspec.compression.frustum_max_half_angle_deg`(30) | `GEOMETRY_DIMENSION_INVALID` |
| 치수 키 | box에 `total_length`(굽힘 키), cylinder·frustum에 `dimensions` 객체 | — | `GEOMETRY_DIMENSION_INVALID` / `SCHEMA_INVALID` |
| 레시피 모델 차원 | 축대칭 레시피(`specimen.element.topology = quad4_axisym`)에 box·layered_box·stp, 3D 레시피에 cylinder·frustum | — | `GEOMETRY_KIND_NOT_ALLOWED`(매니페스트 `specimen.geometry_kinds` 밖과 같은 처리) |

### 13.3 변위 채널 선택과 부호 정규화

| `displacement_channel` | 규칙 |
| --- | --- |
| `auto` (기본) | **크로스헤드(`displacement`) 기본 + 컴플라이언스 보정**(굽힘과 같은 원칙, decisions 2026-11-08). `testspec.compression.prefer_strain`(기본 false)을 켜고 `strain` 채널이 있을 때만 `strain`. `displacement`가 없고 `strain`만 있으면 `strain`(경고 없음) |
| `displacement` | 크로스헤드, §7 보정 적용 |
| `strain` | (1.4) `strain` 채널. 보정 생략. x = ε·L_b. L_b = 요청 `tests[].extensometer.gauge_length`가 있으면 그 값(`displacement_source = "extensometer"`, 시편에 물린 신율계), 없으면 h₀(`"compressometer"`, 압판 간 변위 ÷ 초기 높이 — MatNexus `compression.engineering`의 「크로스헤드 변위 ÷ 초기 높이」와 같은 정의). 채널 없으면 400 `DISPLACEMENT_CHANNEL_UNAVAILABLE` |
| `deflection` | 압축 채널에 없음 → 400 `DISPLACEMENT_CHANNEL_UNAVAILABLE` |

해석측 x 추출기: 크로스헤드 → 매니페스트 `responses[].extractor.x`(상판 `platen_top_ref`), 압축계 → `alt_axes.strain_platen`(없으면 `extractor.x` — 압판이 강체라 같은 양), 신율계 → `alt_axes.strain_gauge`(없으면 400 `DISPLACEMENT_CHANNEL_UNAVAILABLE`). 응답 `axis`: 크로스헤드 `displacement`, 그 밖 `strain`.

게이지 길이 검사: 0 < L_g < h₀ 아니면 400 `EXTENSOMETER_INVALID`. `extensometer`를 주면 `auto`는 `strain` 채널을 고른다(채널이 없으면 `DISPLACEMENT_CHANNEL_UNAVAILABLE`). `extensometer`와 `displacement_channel = displacement`를 함께 주면 400 `EXTENSOMETER_INVALID`(의도 불일치).

**부호 정규화(map_run)**: MatNexus `/curve`는 원 채널을 주므로 압축이 음수로 기록돼 있을 수 있다(MatNexus `compression.engineering`도 부호를 자동으로 뒤집는다). ① 힘: |min F| > |max F|이면 F ← −F(MatNexus `_flip_needed`와 같은 판정). ② x 채널: ①의 F ≥ 0.5·max F인 점들에서 median(x − x₀) < 0이면 x ← −x. 결과 `TestData.meta.sign_flipped = {"force": bool, "x": bool}`. 컴플라이언스는 여전히 적용하지 않는다(계약 T6: x = s·채널 또는 s·ε·L_b, 비트 동일).

### 13.4 레시피·지그

- 파라미터형 레시피, 지그 생성기 `jig.compression_platens`([recipe.md §4.5.1](recipe.md)): 강체 압판 2장(`eighth`는 상판 1장 — 하판 대신 z0 대칭면). 축대칭은 2D 강체 띠.
- 노출 파라미터 `fric`(dimensionless) **필수**(정적 검사 `RECIPE_FRICTION_PARAM_MISSING`). 압판–시편 접촉 카드가 `&fric`을 참조한다(T-10).
- 매니페스트 `symmetry.disp_scale`(eighth = 2), 축대칭 `symmetry.force_scale`(G3-2) — [recipe.md §4.2](recipe.md).

### 13.5 마찰 μ — 비재료 파라미터 `_test.{key}.mu`

| 요청 `friction`(시험별 `tests[].friction` > 최상위 `friction` > TestSpec 기본) | `param_space()` | `param_targets()` |
| --- | --- | --- |
| (1.8) 생략(압축 기본) 또는 `mode = fixed` — **μ 입력 고정**(사용자 결정 2026-12-03). 값은 아래 「μ 해석」 순서로 정해 해석된 요청에 `{mode: fixed, value, source, material_class, class_source}`로 들어온다(1.7 재현 설정 `friction_default = identify`에서 값 없는 `fixed`는 해석하지 않고 1.7처럼 `fric` = 레시피 파라미터 값) | 빈 공간. `fric` ← value(없으면 레시피 파라미터 `fric` — 1.7 재현 설정만) | `{}` |
| `mode = identify` — **선택 기능**(요청 시에만. 1.4–1.7은 생략도 이 행 — 설정 `testspec.compression.friction_default = identify`면 1.8에서도 생략 = 이 행. direct 모드에서 다른 모듈러스 종류 시험과 결합하고 사용자 입력 μ 압축이 없으면(권장값 압축만 있어도 — §8.9.9 순위 2) 결과에 정확도 경고 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE` — §8.9.9 「정확도 경고」) | `ParamSpec(name="mu", unit="1", lower, upper, initial, scale="linear", stage="plastic")`. lower·upper = 요청값, 없으면 `testspec.compression.mu_bounds`([0.0, 0.5]). initial = 요청 `initial`, 없으면 `testspec.compression.mu_initial`(0.1) | `{"mu": "recipe:fric"}` |
| `share_with: <test_key>` | 빈 공간. 평가 시 엔진이 `fric` ← θ[`_test.{share_with}.mu`] | `{}` (엔진이 별칭 처리) |

**(1.8) μ 해석**(사용자 결정 2026-12-03 「μ 입력 기본」 — 압축 시험마다, 시험별 `tests[].friction` > 최상위 `friction`, [api.md §4.6](api.md) 「압축 μ 해석」). 아래 표는 1.8 기본 `testspec.compression.friction_default = fixed`다:

| 순서 | 조건 | μ | 결과 `metadata.tests[].friction.source` |
| --- | --- | --- | --- |
| 1 | `share_with` 또는 `mode = identify` | 1.4 규칙(식별 — 선택 기능, §8.4 체크 포함) | `shared` \| `identified` \| `fixed_insensitive` |
| 2 | `mode = fixed`(또는 생략) + `value` | 그 값 | `fixed_request`(사용자 입력) |
| 3 | `value` 없음 + 재료 종류 c(값이 있는 슬롯끼리 같은 `material_class` → 없으면 MatNexus 재료군 유도, api.md §4.6) | `testspec.compression.mu_recommended[c]` + 경고 `FRICTION_RECOMMENDED_USED`(context `{mu, material_class, class_source, family}`) | `recommended_polymer` \| `recommended_metal` \| `recommended_elastomer` |
| 4 | `value` 없음 + 종류를 정할 수 없음 | 400 `FRICTION_VALUE_REQUIRED`(api.md §7.4 — 확정(12-03 메인) A-16) | — |

- 권장값(사용자 결정): 플라스틱(`polymer`) 0.05, 금속(`metal`) 0.3, 고무류(`elastomer`) 0.4 — 윤활하지 않은 압판(강) 대 시편의 대표값. 설정 `testspec.compression.mu_recommended`(`config_hash`에 들어감)로 바꿀 수 있다. 권장값은 시험 조건의 추정이라 실제 μ와 다르면 테이블·압축 E에 편향이 생긴다(§8.9.13 「μ 입력 오차」 기록). 그래서 권장값 압축은 μ 식별 압축 E 순위 1의 조건(사용자 입력 μ 압축)이 아니고(§8.9.9, 사용자 결정 2026-12-03), 같은 요청에 결합에 남은 사용자 입력 μ 압축이 있으면 direct 모드 압축 E 결합에서 빠진다(§8.9.9 ③, 메인 해석 12-03 — 그 시험의 FE·소성 기여는 그대로). 금속 0.3·고무류 0.4는 압축 마찰 보정식 검증 범위(μ ≤ 0.2, §8.9.4) 밖이다 — 운동학 `end_friction = true`(LS-DYNA)에서 β를 그대로 적용한 direct E를 쓰고 경고 `ELASTIC_FRICTION_CORRECTED`(`in_range = false`)만 붙인다(`femu` 자동 전환 없음, G3-18 μ 0.3·0.4 격자 결과에 따라 재결정 — 사용자 결정 2026-12-03).
- 해석은 Backend 검증(api.md §4.7 ⑤ 직후)이 하고, 엔진·TestSpec은 해석된 `fixed`만 받는다. 엔진을 직접 부르는 경로(CalibrationSpec 시험에 해석되지 않은 압축 friction)는 같은 해석 함수를 슬롯 `material_class`만으로 적용하고(MatNexus 조회 없음), 정할 수 없으면 `EngineFailure(INTERNAL_ERROR)`(검증을 거친 잡에서는 일어나지 않음).
- 탄성 방식과 무관하다 — `femu`(1.7 단계)여도 μ는 위 순서로 정한다.
- **1.7 재현 설정** `testspec.compression.friction_default: identify`(deploy.md §3.6 재현 키 10번): 생략 = `identify` 행(1번), `fixed` + `value` = 2번, `fixed`에 `value`가 없으면 1.7 규칙 그대로 `fric` = 레시피 파라미터 값(recipe.md §3.2 우선순위 — 요청 `recipe_params` > MatNexus 치수 키 > 매니페스트 기본값, 결과 `source = fixed_request`). 3·4번(권장값·경고·400)과 재료군 조회는 없다 — 엔진 직접 호출 경로도 같다(`INTERNAL_ERROR` 없음).
- 기본 경로(μ 고정)에는 `friction_check` 단계·μ 변수·§9.3 μ–경화 상관 진단이 없다. direct 모드의 압축 E는 입력 μ로 마찰 보정한 직접 E이고 joint는 §8.9.11 (ii) 설정(기본 끔)만 따른다(§8.9.2 첫 행).

- Stage 태그를 `plastic`으로 두므로 μ는 elastic 단계에서 initial로 고정되고 plastic·joint 단계에서 식별된다(R3·§8.2 「비재료 변수 포함」 그대로). Stage 확장값 `friction`은 예약으로만 남긴다.
- `share_with` 규칙: 대상은 같은 잡의 `compression` 시험이고 자신은 `share_with`가 없어야 한다(사슬 금지), 대상의 μ가 `identify`여야 하며 자기 자신을 가리키면 안 된다. 위반 400 `FRICTION_SHARE_INVALID`. (1.8) 1.8 기본(`friction_default = fixed`)에서 `friction`을 생략한 대상은 μ 고정이므로 위반이다(1.7·재현 키 10번에서는 생략 = 식별이라 통과 — api.md 호환 주의 ⑧).
- 시작 시 민감도 체크와 고정 규칙은 §8.4. 사후 μ–경화 상관 진단은 §9.3 `FRICTION_HARDENING_CORRELATION`.
- 결과: `metadata.tests[].identified_params.mu`(R9), `metadata.tests[].friction`(result.md §4.1).

#### 13.5.1 컴플라이언스 C 식별 옵션 (기본 off)

| 항목 | 규칙 |
| --- | --- |
| 요청 | `tests[].compliance = {mode: "identify", lower?, upper?, initial?}`(api.md §4.2). 기본 `mode = recipe`(레시피 C, §7 그대로) |
| 조건 | `test_type = compression`, 선택 채널이 크로스헤드, 잡의 모든 identify 슬롯 E가 `fixed_value`. 위반 400 `COMPLIANCE_IDENTIFY_UNSUPPORTED` |
| 변수 | `ParamSpec(name="compliance", unit="m/N", lower, upper, initial, scale="log", stage="elastic")`. 경계 기본 `testspec.compression.compliance_bounds_m_per_n`, initial = 레시피 C가 있으면 그 값, 없으면 경계 기하평균 |
| 대상 | `param_targets() = {"compliance": "sim:compliance"}` — 엔진이 해석측 x에 C·F_sim을 더한다(§7 표) |
| 결과 | `metadata.tests[].identified_params.compliance`, `compliance[].applied=false`·`reason="identified"`·`value_m_per_n` = 식별값 |

### 13.6 배럴링 최대 지름 스칼라 응답 (선택, MatNexus 외 입력)

| 항목 | 규칙 |
| --- | --- |
| 입력 | run별 `barrel_diameter` [m] = 시험 후 시편 최대 지름. MatNexus run은 `tests[].run_scalars: {run_id: {barrel_diameter}}`, inline run은 `InlineRun.scalars`(api.md §4.2·§4.5). 값 ≤ D₀ 또는 비유한 → 400 `SCALAR_INPUT_INVALID` |
| 활성 조건 | kind = `cylinder`이고 하나 이상의 run에 값이 있을 때. 다른 kind에 값이 있으면 400 `SCALAR_RESPONSE_UNSUPPORTED`(box의 「지름」 정의가 없음, frustum은 1.4 범위 밖) |
| 응답 | `response_key = barrel_diameter`, `kind = scalar`, `test_channel = barrel_diameter`, `extractor = {value: nodout_radial_max(node_set: {ref: outer_surface}, axis: y), x: 힘 응답의 x와 같은 추출기}`, `evaluate_at = final_x`, `scalar_baseline = D₀`, `weight = testspec.compression.barrel_weight` |
| J | §8 스칼라 식(기준값 s₀ = D₀): \|D_sim − D_exp\| / max(\|D_exp − D₀\|, `objective.scalar_baseline_floor_rel`·D₀) — 지름 자체가 아니라 **팽창량**에 대한 상대오차 |
| 가중 | `testspec.compression.barrel_weight`(0.5) — G3-10 |
| 목적 | μ와 경화 계수의 상관을 줄인다(plan 방법론). 마찰 민감도 체크 지표에도 쓴다(§8.4) |
| 상한 초과 | run의 x_final,r > `max_nominal_strain`·L_b(§13.8 공칭 변형률 상한)이면 그 run의 배럴링 값을 쓰지 않는다(상한 밖 해석이 필요해짐). 남은 run이 없으면 배럴링 응답을 끈다. 어느 경우든 경고 `BARREL_RESPONSE_DISABLED`(context: `run_ids`, `reason = "x_final_beyond_strain_limit"`). X_d(§13.9)는 남은 run으로만 계산 |

### 13.7 응답 정의와 참조점

| response_key | kind | test_channel | axis | extractor.y / value | extractor.x | weight | window |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `force_disp` | curve | `force` | `displacement` 또는 `strain`(§13.3) | `rcforc_resultant`(매니페스트 `contact_id` = 상판–시편 접촉, `component: z`(3D) / `y`(축대칭), `sign: -1`, `scale: symmetry`) | 크로스헤드: `nodout_disp`(`node.ref: platen_top_ref`, 같은 성분, `sign: -1`, `scale: symmetry`) / 압축계: `alt_axes.strain_platen` / 신율계: `alt_axes.strain_gauge` | 1.0 | `split: auto`, `toe_method: testspec.compression.toe_method` |
| `barrel_diameter` | scalar | `barrel_diameter` | — | `nodout_radial_max` | `force_disp`의 x | `barrel_weight` | — |

`reference_points(manifest, test_input=None)`(1.4 선택 인자):

| 이름 | 종류 | 축대칭(x = r, y = 축) | 3D eighth(z0 = 중앙면) | 3D quarter·none |
| --- | --- | --- | --- | --- |
| `top_center` | 노드 | {x: 0, y: "max"} | {x: 0, y: 0, z: "max"} | 같음 |
| `outer_surface` | 노드 세트(`kind: node_set`) | {x: "max"} (초기 옆면 노드 전부) | 1.4 미사용 | 미사용 |
| `gauge_top` | 노드(신율계 요청 시) | {x: "max", y: h₀/2 + L_g/2} | {x: W/2, y: 0, z: L_g/2} | {x: W/2, y: 0, z: h₀/2 + L_g/2} |
| `gauge_bottom` | 노드(신율계, eighth 제외) | {x: "max", y: h₀/2 − L_g/2} | — (중앙면 고정, `nodout_disp` + `scale: symmetry`) | {x: W/2, y: 0, z: h₀/2 − L_g/2} |

`alt_axes` 기준 예(매니페스트가 정의): 압축계 — 축대칭·quarter·none `nodout_rel_disp`(`platen_top_ref` − `platen_bottom_ref`), eighth `nodout_disp`(`platen_top_ref`, `scale: symmetry`). 신율계 — `nodout_rel_disp`(`gauge_top` − `gauge_bottom`), eighth `nodout_disp`(`gauge_top`, `scale: symmetry`).

### 13.8 압축 특유 정렬 규칙 (기존 8단계 재사용)

| 단계 | 압축 규칙 | 설정 키(기본) |
| --- | --- | --- |
| 1 정규화 | 부호 정규화(§13.3)는 map_run에서 이미 끝남. 다회 하중(사이클) 곡선은 1(d) 규칙으로 **첫 단조 하중 구간**만 쓴다(MatNexus `compression.engineering` 기본은 마지막 사이클 — J2 처녀 재료 식별에는 첫 하중이 맞으므로 다르게 둔다) | — |
| 3 초기 접촉 정렬 | 압판 안착·평행도 때문에 토우가 길고, F_peak가 항복 하중의 수 배라 `force_window`가 소성 구간에 걸린다 → 응답 `window.toe_method = testspec.compression.toe_method`(기본 `max_slope`, §5.2). 해석측도 같은 방법 | `testspec.compression.toe_method`(`max_slope`) |
| 4 하중 끝 판정 | ① 파손 절단(`failure_cut`, 취성 재료의 하중 급락) 그대로. ② (1.4) 공칭 변형률 상한: X_u ← min(X_u, `max_nominal_strain`·L_b)(L_b: 크로스헤드·압축계 = h₀, 신율계 = L_g). 잘렸으면 경고 `COMPRESSION_STRAIN_LIMITED`. (1.6 명시) 상한값은 `map_run`이 `TestData.meta["x_limit_m"]` = `max_nominal_strain`·L_b [m]로 run마다 실어 보내고, 엔진은 이 값으로 4단계 X_u를 자르고 배럴링 x_final 상한(§13.6)과 μ 민감도 체크(§8.4)의 시험측 전처리에도 같은 값을 쓴다. 키가 없으면(굽힘) 상한 없음. `meta`의 다른 키(`sign_flipped`·`length_basis_m`·`length_basis_ratio` 등)는 TestSpec 내부용. ③ 연성 재료는 피크가 곡선 끝이므로 파손 절단이 동작하지 않는 것이 정상 | `testspec.compression.max_nominal_strain`(0.6) — G3-9 |
| 5 격자 | 그대로. 탄성 구간 점 수 보장(`elastic_min_points`)이 압축의 짧은 탄성 구간에서 특히 필요 | — |
| 7 출력 간격 | 그대로(엔진 소관) | — |

### 13.9 엔진 파라미터 `engine_params()`

| 이름 | 값 | 단위(SI) |
| --- | --- | --- |
| `mo_dend` | X_d · (1 + `testspec.compression.overtravel_ratio`(0.05)) · g / `symmetry.disp_scale`. X_d = max(X_u, 배럴링 응답이 활성이면 max_r x_final,r). g = 1(크로스헤드·압축계), h₀/L_g(신율계: 균일 변형 가정의 압판 변위 환산, 부족분은 8단계 페널티) | m |
| `mo_tend` | bending과 같은 규칙(`solver.implicit.t_end_s` / explicit은 mo_dend / `solver.explicit.loading_velocity_m_s`) | s |
| `mo_htop` | `MeshResult.top_z_at_load_m`(상판 접촉면의 하중축 좌표. 축대칭은 y 좌표, eighth는 h₀/2) | m |
| `mo_hbot` | `MeshResult.bottom_z_m`(하판 접촉면 또는 eighth의 중앙면 = 0) | m |

### 13.10 초기값 `initial_hints()` (파라메트릭 형상만, STP는 빈 매핑)

k₀ = 3단계 기울기(보정 후), F_e = F(x_e), A₀ = 초기 단면적(cylinder πD²/4, box W·T, layered_box W·T), L_b는 §13.3.

| 키 | 식 | 비고 |
| --- | --- | --- |
| `E0` | k₀·L_b/A₀ (크로스헤드·압축계는 L_b = h₀). frustum: 4·h₀·k₀/(π·D_t·D_b)(원뿔대 직렬 강성 해석해) | 균일 압축·무마찰. 공칭 기울기라 G2 대역 창 기준 +2.6–2.8% 편향(§8.9.4). (1.8) direct 모드에서는 엔진이 E_d로 바꿔 넘긴다(§8.9.10 — 이 식은 그대로, femu는 1.7 그대로) |
| `sigma_y0` | F_e/A₀(frustum은 작은 단면 π·D_t²/4 — 소성이 먼저 시작) | |
| `eps_p_max0` | max(ln(h₀/(h₀ − X_u)) − sigma_y0/E0, `testspec.compression.min_eps_p0`(0.01)) (신율계는 ln(1 + X_u/L_g)) | frustum은 작은 단면 기준으로 (D_b/D_t)² 배 |
| (1.4) `flow_eps_{k:02d}`, `flow_sig_{k:02d}` (k = 0..K−1) | **직접 환산 유동곡선**(plan 「원기둥 압축은 직접 환산값을 BO 초기점으로」): Ω2의 K = `testspec.compression.flow_hint_points`(16) 균일 점에서 체적 보존 σ = F·(h₀ − x)/(A₀·h₀), εp = ln(h₀/(h₀ − x)) − σ/E0. εp<0 점 제외, εp 엄격 증가·σ 비감소로 정리(누적 최대) | cylinder·box만(frustum·layered_box·stp는 생략). 마찰을 무시하므로 응력을 과대평가하는 초기값이다. 힌트 키를 모르는 MaterialModel은 무시(plugins.md §4.3 기존 규칙) |
| (1.4) `mu0` | §13.5 initial | 비재료 변수 초기값 기록용 |

### 13.11 기준 변형률속도 `reference_strain_rate()`

| 항목 | compression 규칙 |
| --- | --- |
| 식 | ε̇_ref = V / h₀ [1/s] (`formula = "V/h"`, 공칭) — T-15 |
| h₀ | `height`(stp는 하중축 바운딩 박스 높이 `top_z_at_load_m − bottom_z_m`, eighth는 그 2배) |
| V | `test_speed` 우선(`condition.test_speed`), 없고 `time` 채널이 있고 `testspec.compression.rate_from_time_channel`(true)이면 하중 구간 dδ/dt 중앙값(`time_channel`, 크로스헤드 x 기준; strain 축이면 d(ε·h₀)/dt), 둘 다 없으면 None + 경고 `REFERENCE_RATE_UNKNOWN` |

### 13.12 검증 규칙

| 검사 | 코드 |
| --- | --- |
| 채널·치수 누락(force, displacement\|strain, kind별 치수) | `CHANNEL_MISSING`, `SPECIMEN_DIMENSION_MISSING` |
| `deflection` 지정, 지정 채널 없음, 신율계 alt_axes 없음 | `DISPLACEMENT_CHANNEL_UNAVAILABLE` |
| 형상 kind ∉ allowed, 레시피 모델 차원 불일치 | `GEOMETRY_KIND_NOT_ALLOWED` |
| `kind = auto` 판별 불가 | `GEOMETRY_KIND_AMBIGUOUS` |
| 치수 ≤ 0, 종횡비 하한, 원뿔대 규칙, 굽힘 키 혼입 | `GEOMETRY_DIMENSION_INVALID` |
| 적층·대칭 비호환 | `GEOMETRY_SYMMETRY_INCOMPATIBLE` |
| 게이지 길이 | `EXTENSOMETER_INVALID` |
| μ 공유 | `FRICTION_SHARE_INVALID` |
| (1.8) μ 없음 + 재료 종류 미정(권장값 선택 불가, `friction_default = fixed`일 때) | `FRICTION_VALUE_REQUIRED`(확정(12-03 메인) — api.md A-16) |
| (1.8) 권장 μ 사용 | 경고 `FRICTION_RECOMMENDED_USED` |
| C 식별 조건 | `COMPLIANCE_IDENTIFY_UNSUPPORTED` |
| 치수 출처 `material`(재료 스펙) | `SPECIMEN_DIMENSION_MISSING` |
| 스칼라 입력 | `SCALAR_INPUT_INVALID`, `SCALAR_RESPONSE_UNSUPPORTED` |
| 종횡비 상한 | 경고 `COMPRESSION_BUCKLING_RISK` |
| 면적 대조 | 경고 `DIMENSION_AREA_MISMATCH` |
| 곡선 검사 | 5단계 규칙 실패 코드(`CURVE_*`) |

### 13.13 유효 범위 (압축)

압축 시편은 압판 모서리·마찰 고착부에 국부 대변형이 생겨 슬롯 최대 εp가 재료 대부분이 겪은 변형보다 크다. 압축 시험이 기여하는 슬롯 유효 범위 = **min(field_max, 체적 가중 p-백분위 εp)**(p = `testspec.compression.valid_range_volume_percentile`(90), 최적점 해석 마지막 출력 시점, 추출기 `field_percentile`). 결과 `valid_range.source = "field_percentile"`(min이 백분위 쪽일 때). 다중 시험이면 시험별 기여값 중 최대(result.md §3.2 규칙 그대로).

## 변경 이력

| 버전 | 날짜 | 변경(추가·기본값 조정만, 기존 필드 의미 불변) |
| --- | --- | --- |
| 1.0 → 1.1 | 2026-11-08 | `alignment.elastic_dev_tol` 0.05 → 0.01(§5.1), T-1·T-7 갱신 |
| 1.0 → 1.1 | 2026-11-08 | explicit 검사 `vs_experiment` run 산술평균(§8.1) |
| 1.0 → 1.1 | 2026-11-08 | 계수 비유일 시 테이블 기준 판정(§9.3) |
| 1.1 → 1.2 | 2026-11-09 | §8 정칙화는 최적화 목적에만(J 정의 불변), §8.2 공동 재정밀화 단계, §8.3 인접 기울기 정칙화 |
| 1.1 → 1.2 | 2026-11-09 | §9.3 사후 진단은 최종 채택 단계(joint) 기준 |
| 1.2 → 1.3 | 2026-11-09 | T-1의 탄성 이탈 표기를 현재 기본값 1%(`elastic_dev_tol`=0.01)와 일치시킴(값 변경 없음) |
| 1.3 → 1.4 | 2026-11-30 | §3 `axis: strain`, `ResponseWindow.toe_method`, `ResponseDef.evaluate_at`·`scalar_baseline`(선택 필드, 기본값은 1.3 동작) |
| 1.3 → 1.4 | 2026-11-30 | §4 `nodout_disp`·`nodout_rel_disp`의 `scale: symmetry`(→ `symmetry.disp_scale`), `nodout_radial_max` 활성(시간 이력 + 최종 변위 보간), 압축 참조점 이름 |
| 1.3 → 1.4 | 2026-11-30 | §5.2 `toe_method`(`force_window` 기본 = 1.3 규칙, `max_slope` 추가), §7 압축계·신율계 보정 생략 사유 |
| 1.3 → 1.4 | 2026-11-30 | §8 스칼라 기준값·최종 변위 평가·스칼라 잔차, §8.4 μ 민감도 체크, §8.5 다중 시험 동시 피팅 확정, §8.6 모드 B 탄소성 해제 |
| 1.3 → 1.4 | 2026-11-30 | (재검토 반영) §8.5 E 기준 시험에서 C 식별 제외, stp 행 `RECIPE_STP_SYMMETRY_INVALID` 참조, 머리말 O-범위 |
| 1.3 → 1.4 | 2026-11-30 | (검토 반영) §5.2 `max_slope` 창을 0.5·F_peak 도달점 기준으로, §8.4 잡음 연동 임계·O-26 픽스처, §8.5 미교정 압축 탄성 가중 자동 0·단독 경고·C 식별 옵션(§13.5.1), §9.3 VIF, §13.1 시험 종류별 치수 출처·run 수준 면적 대조, §13.6 배럴 상한 초과 처리, §13.13 유효 범위, 추출기 `field_percentile` |
| 1.3 → 1.4 | 2026-11-30 | §9.2 소성 슬롯 사전 점검, §9.3 `FRICTION_HARDENING_CORRELATION`, §11 compression 행 승격, §12 T-10–T-16, §13 압축 TestSpec 신설 |
| 1.4 → 1.5 | 2026-11-30 | 배포 개정(deploy.md §1.9–§1.13: 릴리스 패키지 zip·`update.bat`·`rollback.bat`·`dev_update.bat`). 이 문서는 버전 값만 바뀜 |
| 1.5 → 1.6 | 2026-11-30 | 압축 Verifier 판정 반영(decisions 2026-11-30). §5 1단계 순서 (d) 원 x 제하 판정 → (c) 보정·안정 정렬 → (e), §7 적용 주체·`COMPLIANCE_NONMONOTONIC` 후 자르지 않고 정렬, §8 x_final 정의 문구 |
| 1.5 → 1.6 | 2026-11-30 | §5.2 `max_slope` 창 폭 w = min(max(frac·L_s, w_n), 0.25·L_s)(잡음·점 간격 연동), 새 키 `alignment.max_slope_slope_tol`(0.03), `max_slope_band` 기본 0.9 → 0.7, 상한 경고 `ALIGN_TOE_WINDOW_CAPPED`, 해석측 같은 절대 w, 탄성 단계 해석측 탐색 = 시험 Ω1 안, verify 같은 규칙, 결과 `window.x_toe_window_m`, 탐색 영역 시작점 x_s·폭 L_s 표기(1.5의 「x_half」는 구현과 같은 x_half − x_s로 명확화) |
| 1.5 → 1.6 | 2026-11-30 | §8.3 s_ref = σ_y/ε₁(σ_y/max_strain 대체, 굽힘 수치 변경), §8.6 시험 간 적층 비대칭 지침, §1 생성 옵션 `test_input` 명시, §13.8 `TestData.meta.x_limit_m` 명시, T-12 갱신. 새 키·기본값 변경은 `alignment.*`라 `config_hash`에 반영(1.5와 같은 요청도 `config_hash`·`input_hash`가 달라짐) |
| 1.5 → 1.6 | 2026-12-01 | §5.2 ④ 맞춤 구간 = 대역 창 **중심**의 합집합(첫 유효 창에서 시작하면 그 창 시작점) — 1.4–1.5의 창 전체 합집합 대체, §5.1 `max_slope` x_e 탐색 하한 x_fit_hi → x_fit_hi + w, `elastic` 단계 비교 = Ω1 중 x ≤ x_fit_hi − x₀(점 수 < `elastic_min_raw_points`면 Ω1 전체; §5.2·§8 표). `window.x_toe_fit_hi`·verify `max_slope_fit`은 새 x_fit_hi. §7 보정 후 검사의 범위 기준(보정 후 하중 구간 δ 범위) 명시, §13.8 표 열 정리 |
| 1.6 → 1.7 | 2026-12-01 | 설계 검토 H1: §5.2 `max_slope` 맞춤 구간 직선성 지표 ρ·탐색 영역 축소(새 키 `alignment.max_slope_knee_tol` 0.25·`max_slope_search_shrink` 0.5·`max_slope_search_max_iter` 8), 경고 `ALIGN_TOE_SEARCH_REDUCED`·`ALIGN_TOE_FIT_NONLINEAR`, 해석측 탐색 한정, 결과 `window.x_toe_search_hi`·`toe_search_reductions`. 폴리머형 G2 픽스처에서는 발동하지 않아 **시험측** 맞춤이 1.6과 비트 동일(해석측 곡선은 §5.3 출력 간격 때문에 압축에서 달라진다) |
| 1.6 → 1.7 | 2026-12-01 | 설계 검토 H2: §5.4 잡음 추정 백색성 비 R(블록 평균 차분)·R > 1.5이면 σ̂/R 보정(§5.2 w_n, §8.4 ν_t), 경고 `CURVE_NOISE_NOT_WHITE`·`CURVE_DOWNSAMPLED_INPUT`, 입력 원천 표기 `curve_source`, 새 키 `alignment.noise_block_points` 8·`noise_min_blocks` 32·`noise_ratio_max` 1.5 |
| 1.6 → 1.7 | 2026-12-01 | 설계 검토 H3: §5 7단계·§5.3 출력 간격 규칙 `region`(Δx_out = min(Δx_Ω2/k, (x_e − X_l)/n_e), 스텝 수 상한), 새 키 `alignment.output_rule`(`region`)·`output_elastic_min_steps` 12·`output_max_steps` null, 경고 `OUTPUT_INTERVAL_CAPPED`. **수치 변경**: 해석 출력 점이 달라져 압축 결과가 바뀐다. 굽힘은 Ω1 점 수가 하한에 걸리지 않을 때(round(N·f) ≥ `elastic_min_points`)만 같은 간격 — G2 굽힘 픽스처는 해당(f = 0.2–0.3) |
| 1.6 → 1.7 | 2026-12-01 | §8 선택 목적 Φ = ‖r‖²로 단계 최적·정체·joint 채택 통일(설계 검토 M1, `engine.selection_objective`), §8.2 joint 예산 하한 n_it·(d_j + 1)(`engine.stages.joint.min_iterations` 3)·경고 `BUDGET_BELOW_RECOMMENDED`, §8.7 모드 B plastic 2구간(`engine.stages.plastic.two_phase.*`, O-28), §8.8 연속 실패 차단(`engine.abort_consecutive_failures` 5, 오류 `CONSECUTIVE_RUNS_FAILED`)·라이선스 대기 분류·`reason_detail`·경고 `OPTIMIZER_STOP_DEGRADED`, T-17–T-21. 새 키는 `alignment.*`·`engine.*`라 `config_hash`에 반영(1.6과 같은 요청도 `config_hash`·`input_hash`가 달라짐). **수치 변경**: 선택 목적 Φ(측정 ≤0.002%p), joint 예산 하한(하한이 20% 예약보다 클 때 — 굽힘 O-5 `mat024_table` N = 120 예약 24 → 30(12-03 정정 — 처음 적은 33은 d_j를 1 크게 센 값, 측정 2.18/4.42% → 2.17/4.42%는 예약 33 설정 동치), plastic 몫도 그만큼 준다), plastic 2구간(모드 B k_p ≥ 2만, O-28) |
| 1.6 → 1.7 | 2026-12-02 | Verifier 검토·사용자 결정(decisions 2026-12-02) 반영: §8 선택 목적 Φ 기본 켬 확정·초과 시 원인 분리 절차 참조, §8.8 연속 실패 차단 시 잡 실패 확정(T-20), 라이선스 대기 분류 조건 (c) `solver.lsdyna.license_acquired_patterns`(획득 문구가 있으면 대기 아님), 폴백 격리 문구(벌점 평가 포함), §8.2 joint 예약: 명시 `max_evaluations`는 하한 없이 그대로(null 의미만 바뀜 — 호환 주의)·plastic 시작 시 예약 클램프(P_min), §8.7 2구간 조건 (e)·cap₁ 식(2구간 몫 ≥ d_p + 1 보장), §5.2 `max_slope_search_max_iter = 0`은 검사 끔(경고 없음)으로 단일화·축소 비 범위 (0, 1), §5.3 빈 Ω1(x_e ≤ X_l)에서 Ω2 간격·n_e 적용값 = max(설정값, 2·`toe_fit_min_points` + 2)(설정 범위 1–1000), 굽힘 「같은 간격」 조건 명시, §5.5 입력 곡선 원천과 변환 책임(MatNexus `/source` 직접 조회 — 열 대응은 `/curve` 값 대조, 재표본 없음, 점 수 상한), T-22. 머리말의 수치 불변 서술을 「시험측 정렬」로 한정 |
| 1.6 → 1.7 | 2026-12-02 | (2차 Verifier 검토 반영) §8.8 「단계 종료 사유」: 최적화기 정지는 `StopSignal.reason`과 무관하게 `converged`로 기록(1.6 그대로), `reason_detail`에 `frozen`. 「수렴 품질 경고」 조건·context를 `lsq` 1.1.0 고정 열 규칙(plugins.md §4.1)에 맞춤, 엔진 로그 `stop_reason` 대응, 「폴백 표시」 행: 격리는 야코비안에만·시험점 채택은 방식 무관(메인 결정 12-02) |
| 1.6 → 1.7 | 2026-12-02 | (2차 Verifier 검토·사용자 결정 E1 반영) §5.5: 원천 선택에 `/source` 전송 실패 대체(E1, `require`만 502), 원본 표 읽기를 MatNexus 파서 동작에 맞춤, 열 대응의 허용치(절대 + 상대 결합 r·(\|v\| + S_c)), 쌍 대응·「같은 열」(허용치 기준, `mm`·`m` 중복 표기)·**필수 채널**(force + TestSpec이 실제로 고를 x 채널) 정의, 필수가 아닌 채널·MatNexus 계산 채널은 버림(오류 아님), 받는 중 바이트 상한, `source_fallback` 객체 |
| 1.6 → 1.7 | 2026-12-02 | (3차 Verifier 검토·메인 결정 반영) 머리말 「수치를 바꾸는 1.7 규칙」에 §5.2 직선성 가드·§5.4 R 보정 추가(deploy.md §3.5 5·6번과 일치), §8.4 예산 행 「friction_check 사용 수」, §8.8 「폴백 표시」(벌점 시험점 거절은 중심이 벌점이 아닐 때만, 중심 방식 전환 시 전체 재측정)·「단계 종료 사유」(로그 키 `opt_stop`, 엔진 종료는 `none`) |
| 1.6 → 1.7 | 2026-12-02 | (사용자 결정) §8.8 「폴백 표시」 → 「폴백 평가」: `lsq` 폴백 격리·`components["fallback_used"]` 제거(폴백 평가는 1.6처럼 구별 없이 전달, 기록은 history·결과·경고·엔진 로그). 「단계 종료 사유」·「수렴 품질 경고」: 최적화기 정지와 예산 소진이 같은 평가에서 겹치면 최적화기 정지 우선(로그 `opt_stop`과 일치) |
| 1.6 → 1.7 | 2026-12-03 | 12-03 메인 결정: degraded는 종료 시점 상태로 판정 — §8.8 「수렴 품질 경고」의 `degraded` 요약을 plugins.md §4.1 새 정의(`frozen` 종료, 끝날 때 고정 열·마지막 반복 스칼라 전환, `zero_objective` 제외, 누적 카운터 미사용)로 갱신. 벌점 평가 뒤 회복해 수렴한 단계는 경고 없음 |
| 1.6 → 1.7 | 2026-12-03 | 12-03 메인 결정: n_e 하한 4·toe_fit_min_points, 기본 20 — §5.3 n_e 적용값 = max(`output_elastic_min_steps`, 4·`toe_fit_min_points`)(1.7 초안 2·`toe_fit_min_points` + 2), `alignment.output_elastic_min_steps` 기본 12 → 20. 근거: `elastic` 단계 해석측 `max_slope` 탐색이 x ≤ x_e로 한정돼(x_half ≈ x_e/2) n_e 12에서는 금속형(Ω1 ≈ 1%) 해석측 맞춤 원본 점이 4개 < 5 → 탄성 단계 E 편향(금속형 공칭 0.4 \|E\| −17 ~ −18%·J/J(참값) 3.3–4.9, 원시 2만 점 시드 12 J/J(참값) 4.24 → n_e 20에서 ≤2.2%·≤1.06). 폴리머 G2 픽스처는 Ω2 간격이 지배해 불변(1,711 → 729스텝 그대로), 금속형 원시 2만 점 스텝 수 중앙값 약 1,178 → 1,964(시드 1–5. 12-03 F 정정 — 처음 적은 1,165 → 1,941은 시드 3의 값) |
| 1.6 → 1.7 | 2026-12-03 | (F 묶음 정정) §8.2 클램프 계산 예: 굽힘 O-5 `mat024_table` N = 120의 joint 예약은 규칙 max(ceil(0.2·N), 3·(d_j + 1)) = max(24, 30) = 30(d_j = 9: E 1 + 테이블 노드 8) → cap_p ≥ 54(이전 33·51은 d_j를 1 크게 센 값), 머리말·변경 이력의 「24 → 33」 측정 주(측정은 예약 33 설정 동치). §5.3 금속형 스텝 수 중앙값 정정(11,391 → 1,178·1,964·2,946 — 이전 값은 시드 3). 규칙·기본값 불변 |
| 1.7 → 1.8 | 2026-12-02 | 사용자 결정 D1–D5(탄성 직접 산정): **§8.9 신설** — 방법 선택(`engine.elastic_method` 기본 `direct`, `femu` = 1.7 비트 동일)·적용 범위(모드 A, 굽힘 box·압축 cylinder/box 크로스헤드·압축계, 운동학 선언, 준정적), 단계 구성(`elastic_direct` 상 FE 0회 → [friction_check] → plastic → joint), 산정 절차(C 보정 → 원점 → 변환 → 창 회귀 → 보정), 압축 진응력·로그변형률(ν_k) + 마찰 보정 β = 0.7·ν·μ·D₀/h₀, 굽힘 공학 변환 + Timoshenko, 창 규칙 5종(`max_slope_band`·`prop_limit`·`iso_chord`·`stress_band`·`user`), 운동학 선언에 따른 보정, 품질 지표(se_rel·반쪽 기울기 비)·실패 처리(`on_failure` `femu`·`error`), run·시험 결합(역분산, 미교정·μ 식별 압축 제외), E 고정 방식·출처(`fixed_value` 최우선, `matnexus_adopted` 조건부), direct joint(기본 끔·μ 식별 압축이면 켬, E 범위 ±2%·마찰 범위), MatNexus 채택 E 대조(3%), 측정 근거. §8 표 `elastic_direct` 행, §8.2·§8.4·§8.5 direct 모드 주, §10.5·§13.10 E0 힌트 주, §11 확장(전단 G → E, 고속 적용 밖), §12 T-23–T-26. 새 설정 키 `engine.elastic_method`·`engine.elastic_direct.*`·`testspec.{bending,compression}.elastic_window`는 `config_hash`에 들어간다. **수치 변경**: 기본 설정에서 모드 A 잡의 E·테이블·J·평가 수가 바뀐다(§8.9.13). 1.7 동작은 `engine.elastic_method: femu`(deploy.md §3.6) |
| 1.7 → 1.8 | 2026-12-02 | (사용자 결정 F1–F3 반영) **모듈러스 종류별 E**(F1): §8.9.1 종류 k(`modulus_kind`), §8.9.2 각 시험 FE는 자기 종류 E·소성·μ만 공동·θ 이름 `"{slot}.E.{k}"`·§8.5 자동 0을 direct에서 끔, §8.9.3 E_d,k, §8.9.9 결합은 같은 종류끼리(미교정·μ 식별 압축 제외는 같은 종류 안에서만, 굽힘 E로 압축 E를 닫는 초안 기본안 삭제), §8.9.11 joint 종류별(μ 식별 압축은 압축 E만), §8.4·§8.5·§8 표 문구. **출처별 기록**(F2): §8.9.10 출처 `direct`·`matnexus_adopted`·`user`·`fe`, §8.9.12 비교·경고 없음(`ELASTIC_MATNEXUS_MISMATCH`·`engine.elastic_direct.matnexus_mismatch_rel` 삭제), MatNexus 값은 같은 종류에만. **종류별 카드**(F3): §8.9.10. §8.9.13 O-27형을 종류별 E로 다시 측정(압축 E 최종 0.72/1.13%, 테이블 1.35/1.93%), T-26 갱신·T-27 |
| 1.7 → 1.8 | 2026-12-03 | (Verifier 검토·사용자 결정 G1·G2 반영) §8.9.9 ② 확정 — 같은 요청에 μ 고정 압축이 있으면 μ 식별 압축은 그 직접 E를 쓰고 joint 없음(G2), μ 고정 압축이 없을 때만 D4 joint. §8.9.4 ν: 카드 ν가 사실상 유일 출처, MatNexus `declared_poisson_ratio`는 대부분 없음. §8.9.8 실패 처리 순서(run 제외 → 시험 제외 → 잡 전환). §8.9.10 `femu` + `matnexus_adopted` = 400. §8.9.11·T-25 G3-17 무잡음 판정(잡음 시드 기록만). §8.9.13 O-27 평가 수(coeff 60 → 80)·원자료 위치, 자동 0 측정 2시드 표기 |
| 1.7 → 1.8 | 2026-12-03 | (2차 Verifier 검토 반영) §8.9.9 제외 기록 경로 `moduli.<k>.direct.combine.excluded[]`·사유 `all_runs_failed` 추가(result.md §4.14와 일치), G2 문구 「D4 강제 joint 없음, (ii) 설정은 그대로」, §8.9.13 원자료 경로 `docs/evidence/1.8/` |
| 1.7 → 1.8 | 2026-12-03 | (재기준) 1.7 확정본(main `dc5ba33` — 12-03 개정: `lsq` degraded 종료 시점 판정, n_e = max(`output_elastic_min_steps`, 4·`toe_fit_min_points`)·기본 20, joint 예약 참고 수치 정정, O-48 판정 결과)과 병합. 1.8 규칙·기본값 불변. §8.8 「단계 종료 사유」·「수렴 품질 경고」의 겹침을 정체·시간 종료까지 명시(1.7 독립 Verifier 비차단 권고 ① — 1.7 구현 판정과 같음, plugins.md §4.1), §5.5 `curve_source`: `row_count` 없는 `/curve` 응답은 점 수 ≥ `curve_max_points`면 `downsampled`(권고 ② — 1.7 구현 규칙, api.md §4.5.1). §8.9.13: 설계 측정 코드가 1.7 구현 전 규칙(`grid_min`·1.6 선택 목적·joint 하한 없음)임을 명시하고 「1.7 최종 규칙 위 재측정」 신설(규칙 차이·영향 표, 재측정 표 — O-27 `mat024_table` 압축 카드 E 0.72 → 0.77%로 기준 초과 예상·원인 출력 간격 `region`, O-24 μ 0.15 0.73%, 원자료 `docs/evidence/1.8/rebase17/`). 수치는 구현 후 재판정. 표 안 파이프 문자(\|) 이스케이프 정정(§5.3 n_e 행·§8.4 d_b 행·변경 이력 12-03 행 — 표 깨짐, 내용 불변) |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 K1 — μ 식별 압축이 다른 종류 시험과 결합되면 joint 없이 plastic 단계 μ̂로 마찰 보정한 직접 E) §8.9.9 「μ 식별 압축의 압축 E — 순위」(1 μ 고정 압축이 있으면 그 직접 E(G2), 2 다른 종류와 결합이면 K1, 3 압축 단독이면 D4 joint)와 순위 2 절차 (a)–(f): μ₀ 보정 E로 plastic 1회차 → 1회차 최적 μ̂로 E 재보정(FE 0회) → \|δ\| > `engine.elastic_direct.friction_update_tol`(0.003, 새 키)이면 plastic 2회차 1번(초기점 1회차와 같음, 체크 다시 없음, 재보정 1회뿐) → 카드 E = 마지막 회차 FE가 쓴 E(갱신만 하고 소성을 다시 맞추지 않는 방식 금지), 대리모델(`end_friction = false`)은 δ = 0이라 1회차로 끝. 순서 근거: 설계 측정 `f1_off`(압축 E 고정·plastic 1회·끝난 뒤 갱신 없음 = 대리모델 경로) 확인, 탄성 마찰 대리모델 O-27형 순서 비교 새 측정(`docs/evidence/1.8/k1/` — μ₀만 1.39/2.27%·J비 1.09, 갱신만 하면 카드·소성 불일치, 2회차 0.25/1.13%·1.033·137평가). §8.9.2 단계 표(순위 2 행 추가·D4 행을 압축 단독으로)·예산(2회차는 예약 없이 남은 평가 ≥ 1회차 사용 수일 때만, 아니면 `skipped_budget`)·이력(두 회차 `stage = plastic`, `per_stage.plastic.evaluations` 합), §8.9.4 μ 출처, §8.9.10 단계 확정값, §8.9.11 (i) = 압축 단독만·순위 2는 joint 예약 없음·(ii) 범위 중심, §8.2 실행 조건 문구, 머리말. §8.9.13 O-27 「보류」 해소 — 1.8 기본 = joint 끔 행(재측정 압축 카드 E 0.21/0.84%·테이블 1.36/1.99%·J비 1.035·72평가, `rebase17/f1_o27.jsonl` `f1_off`), D4 joint 행(0.77%)은 기록, 평가 수 table 98 → 70·coeff 60 → 43 |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 「μ 입력 기본」) **§13.5 μ 해석**: 압축 `friction` 생략·`mode = fixed`가 기본(μ 입력 고정) — 요청 값 → 재료 종류별 권장값(`testspec.compression.mu_recommended` polymer 0.05·metal 0.3·elastomer 0.4, 경고 `FRICTION_RECOMMENDED_USED`) → 400 `FRICTION_VALUE_REQUIRED`(가정), 결과 `friction.source` `recommended_<c>`, `mode = identify`는 선택 기능(설정 `testspec.compression.friction_default: identify` = 1.7 생략 의미), 탄성 방식과 무관, 해석 위치(Backend 검증·엔진 직접 호출 규칙). §8.4 체크는 식별 시험만, §8.9.2·§8.9.4 기본 경로 문구, §8.9.9 순위는 선택 경로에만·D4 공정 비교 행·「선택 경로의 알려진 한계」, §8.9.13 「기본 경로 근거」(O-23, O-27f 새 측정 G2 압축 카드 E 0.21/0.84%·테이블 1.36/2.00%·67평가, μ 입력 오차 기록 — 0.05 입력에 μ 0.15 재료면 테이블 4.06%), §13.12 코드, T-28, 머리말·(1.8) 문단 |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 「결합 μ 식별 정확도 경고」) §8.9.9 순위 2 「정확도 경고」(조건: 순위 2 + 운동학 `end_friction = true`, μ가 식별 변수로 남은 압축 시험마다 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE`, context `{mu_identified, mu_initial, mu_in_range, path, update_status}`, 순위 1·3·`femu`·대리모델 제외와 그 근거 — 원자료 `docs/evidence/1.8/k1/`), 「선택 경로의 알려진 한계」에 결정 연결, §8.9.1 경고 5종, §13.5 identify 행 안내, T-29, 머리말·(1.8) 문단. `FRICTION_VALUE_REQUIRED` 메인 가정 확정(§13.5 4번·§13.12·T-28). §8.9.13 표의 plugins 절 참조를 파일 이름(plugins.md)으로 표기 |
| 1.7 → 1.8 | 2026-12-03 | (독립 Verifier `f0ffe53` 검토 반영, 메인 방향) §13.5: 「μ 해석」 표는 1.8 기본(`friction_default = fixed`) 전용, **1.7 재현 설정**(`friction_default: identify`)에서 값 없는 `fixed`는 1.7 규칙 그대로 레시피 파라미터 `fric`(권장값·경고·400·재료군 조회·엔진 직접 호출 `INTERNAL_ERROR` 없음 — 1.7 소스 `validation/pipeline.py`·`engine/context.py` 확인), 재료 종류는 값이 있는 슬롯끼리만 비교(api.md §4.6), 1.8 기본에서 `friction`을 생략한 `share_with` 대상 = 위반, §13.12 `FRICTION_VALUE_REQUIRED` 조건. **§8.9.9 순위 1·② 문구·§8.9.2 첫 행·§8.9.11 (ii)·예산**: 같은 요청에 μ 고정 압축이 있으면 μ 식별 압축은 그 직접 E를 쓰고 **joint 없음** — (ii) `on`(G3-17 결과 포함)이어도 압축 E는 joint 변수가 아님(결정 12-03 원문 「joint 없음」에 맞춤, 이전 문구 「(ii) 설정은 그대로」 정정), 결과 `joint.reason = mu_fixed_compression`, 순위 1 압축만 있는 잡은 joint 예약 없음. §8.9.1 「1.8 탄성 경고 5종」 표기, §8.9.13 무잡음 행 출력 `docs/evidence/1.8/f1/n0.txt`(1.7 최종 코드 재실행, 최대 0.0168%) |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 12-03 2건 — Verifier 지적 4·7) **검증 범위 밖 μ**: §8.9.4 μ > 0.2(권장 금속 0.3·고무류 0.4 포함)·ν > 0.45·h₀/D₀ 0.5–2 밖도 β를 그대로 적용한 direct E + 경고 `ELASTIC_FRICTION_CORRECTED`(`in_range = false`)만, `femu` 자동 전환 없음, 「femu 권고」 → 「경고 + G3-18 결과에 따라 재결정」(§8.9.4·§8.9.9 μ 0.3 주), §13.5 권장값 주. **순위 1 = 사용자 입력 μ 압축**: §8.9.9에 정의(요청 `friction.value`로 μ를 준 압축 — 권장값 압축 제외, 1.7 재현 설정의 값 없는 `fixed`(레시피 `fric`)도 제외하되 결과 `friction.source`는 1.7대로 `fixed_request`), ②·「사용자 입력 μ 압축 없음」 행·순위 표(순위별 `used_source`·`joint.reason`·`friction_update`)·K1 (a)(권장값·레시피 `fric` 압축은 자기 μ로 고정한 E_t로 함께 결합), §8.9.2 순위 1–3 행, §8.9.11 (i)·(ii)·(i) 범위(μ 식별 시험만 경계), §13.5 identify 행, 머리말. joint 사유 이름 `mu_fixed_compression` → `mu_input_compression` |
| 1.7 → 1.8 | 2026-12-03 | (메인 해석 — 12-03 사용자 결정 근거 「권장 μ 오차 전달 방지」) §8.9.9 결합 제외 **③ 권장값 압축**: 같은 종류에 사용자 입력 μ 압축이 하나라도 있으면 E_d,compressive는 사용자 입력 μ 압축들의 직접 E만으로 결합, 권장값 압축의 E_t는 `combine.excluded`(`friction_recommended`), 그 시험 FE·소성 기여는 결합 E로 그대로, μ 식별 압축 유무와 무관(있으면 순위 1이 이 E), 사용자 입력 μ 압축이 없으면 기존 규칙. direct 모드 1.8 기본만(`femu`·1.7 재현 설정 미적용, 레시피 `fric` 압축은 대상 아님). 순위 1 압축 E 문구, 「사용자 입력 μ 압축」 정의, §8.9.2 첫 행 E 열, §8.9.10 기본 행(압축 카드 E = 이 값), §13.5 권장값 주 |
| 1.7 → 1.8 | 2026-12-03 | (`52df5fd` 독립 재검증 「수정 후 확정」 반영) **N1** §8.9.9: ②·③·순위 1–3과 「사용자 입력 μ 압축 있음/없음」은 모두 **결합에 남은** 사용자 입력 μ 압축(§8.9.8 시험 실패·① 미교정으로 빠지지 않은 것)으로 판단 — 판단 순서 시험 실패 → ① → ② → ③, 남은 것이 없으면 ③·② 미적용(권장값 압축 결합, μ 식별은 순위 2·3), §8.9.2·§8.9.11 같은 한정. **N2** 「μ 고정 압축의 직접 E」 → 「사용자 입력 μ 압축의 직접 E」(§8.9.2 첫 행·②·정확도 경고 ③, 결정 원문 인용은 주석으로), §8.9.2·§8.9.10 「그 압축들만으로 결합」에 1.8 기본(재현 설정 10번 제외) 한정 |
| 1.7 → 1.8 | 2026-12-03 | (메인 정정 — N-A Verifier 지적, decisions 12-03 마지막 줄) §8.9.6 `prop_limit` ③: σ_ref = Eε_{i_s} + c를 반복마다 현재 직선 (E, c)로(첫 반복 (E⁽⁰⁾, c⁽⁰⁾)) — 계약 측정 근거 `docs/evidence/1.8/elastic_direct/ed.py` `w_plb`와 같게 문구 정정(측정 수치 불변), σ_ref ≤ 0이면 m = 상한 max(5, ⌊(n − i_s)/4⌋) |
| 1.7 → 1.8 | 2026-12-03 | (메인 정정 — N-A 재검증 N1) §8.9.6 `prop_limit` ③: σ̂_σ = 0이면 m = 5가 σ_ref ≤ 0 상한보다 우선(`ed.py`·구현과 같음) |
| 1.7 → 1.8 | 2026-12-03 | (N-F 구현 후 참고 수치) §8.9.13 「1.8 구현 값 — N-C 보고값(독립 재측정 대기)」 표 추가(원자료 `docs/evidence/1.8/o49/`). 기준 불변 |
| 1.7 → 1.8 | 2026-12-04 | (N-C 독립 검증 반영 — 계약 문구 정정) §8.9.2 K1 2회차: `per_stage.plastic`의 평가 수 계열(`evaluations`·`evaluations_failed`·`evaluations_penalized`·`evaluations_fallback`)은 두 회차의 합, 그 밖의 필드만 2회차 값(§8.7 2구간 규칙·최상위 `evaluations_failed`와 같은 셈). §8.9.13 「1.8 구현 값」 표기 「독립 재측정 대기」 → 「독립 재측정 확인(2026-12-04)」(재측정 원자료 `docs/evidence/1.8/o49/g2_verify.jsonl`) |
