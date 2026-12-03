# 계약 판정 근거 원자료

계약 1.7·1.8 문서가 인용하는 측정의 원자료와 측정 스크립트 사본이다. 모두 대리모델(`surrogate_beam`·`surrogate_compression`)·독립 선형 FE의 합성 수치이며 실데이터는 없다. 스크립트는 작성 당시 코드(통합 브랜치 `integ/review-fixes`, `1.8/rebase17/`·`1.8/k1/`만 main `dc5ba33`)를 몽키패치해 돌린 기록용 사본으로, 그대로 다시 돌리려면 그 시점 코드가 필요하다.

- 경로: 스크립트의 절대 경로는 환경 변수로 바꿨다 — `MO_REPO`(저장소 루트, 기본 `.`), `MO_SCRATCH`(원래 작업 폴더 — 하위 `plan17/`·`o28/`·`elastic_direct/`·`elastic_direct18/`가 이 폴더의 `1.7/…`·`1.8/…` 파일에 해당).
- 빠진 것: MatNexus 기울기 모듈을 파일에서 직접 적재해 같은 곡선에 적용한 스크립트(1.8 `a4.py`)는 MatNexus 내부 경로를 담고 있어 싣지 않았다 — 결과 `1.8/elastic_direct/a4.jsonl`만 있다. 실행 로그·중간 파일·바이너리도 뺐다.

| 폴더 | 내용 | 인용하는 계약 |
| --- | --- | --- |
| `1.7/e2/` | O-23·O-24 E 기준 전 구성 측정(5000·2000점, coeff·table, 13시드) | module-boundaries.md O-48 「E 기준 전 구성 측정」 |
| `1.7/h1_h2/` | `max_slope` 직선성 가드·잡음 비 R 후보 규칙(`rule.py`)과 전체 식별(폴리머·금속형), O-41 (c) 재측정(`o41c.py`) | testspec.md §5.2·§5.4, module-boundaries.md O-41·O-42 |
| `1.7/h3/` | 출력 간격 `region` 수치 영향 | testspec.md §5.3, module-boundaries.md O-43 |
| `1.7/m1_joint/` | 선택 목적 Φ, joint 예산 하한, G2 대조 | testspec.md §8·§8.2, module-boundaries.md O-46·O-48 |
| `1.7/o9/` | O-9 곡선 없는 평가 최장 연속 | module-boundaries.md O-44 (a) |
| `1.7/o28/` | O-28 회귀 조사 보고·후보 결과, 1.7 2구간 확인 | testspec.md §8.7, module-boundaries.md O-45 |
| `1.8/elastic_direct/` | 탄성 직접 산정 설계 측정: 창 규칙 비교(`a*`), 전체 식별·편향·탄성 마찰(`b1*`, 요약 `b1_summary.txt`), 독립 FE(`fe_*`) | testspec.md §8.9.4–§8.9.13, module-boundaries.md O-49·O-50·O-53·G3-17 |
| `1.8/f1/` | 무잡음 직접 E(`n0.py`), O-27형 모듈러스 종류별 E(`f1.py`, `f1_o27.jsonl` 13시드, `f1_zero_2seed.jsonl` §8.5 자동 0 켬 2시드) | testspec.md §8.9.2·§8.9.13, module-boundaries.md O-49·O-50 |
| `1.8/rebase17/` | (2026-12-03) 1.8 측정의 1.7 최종 구현(main `dc5ba33`, 0.7.0 — 출력 간격 `region`·n_e 20, Φ, joint 예산 하한, §5.2·§5.4 최종 규칙) 위 재측정: O-24·O-27(압축 E joint)·O-23·금속형·LTTB 전체 식별(`r17.py` = `b1.py` 사본 + 변형 `direct_nu05_j2`, `results.jsonl`), O-27(`../f1/f1.py` 그대로 → `f1_o27.jsonl`), O-27 원인 분리(`f1r.py` 설정 덮어쓰기 → `f1r_o27_split.jsonl`) | testspec.md §8.9.13 「1.7 최종 규칙 위 재측정」, module-boundaries.md O-49 |
| `1.8/k1/` | (2026-12-03, 사용자 결정 K1) O-27형(굽힘 + μ 식별 압축)의 압축 E 마찰 보정 순서 비교 — 탄성 마찰 대리모델(`../elastic_direct/b1.py` 「fric/」 패치) 위에서 μ₀ 보정만(`fc0`)·갱신만(`fc0u`)·μ̂ 재보정 + plastic 2회차(`fc2`)·참 μ(`fcT`), μ_true 0.15·0.3, table·coeff, 13시드(`k1_fric.py`·`runq.sh`·`jobs.txt`, 요약 `results.jsonl`, 시드별 `results.jsonl.seeds`). 같은 스크립트로 D4 경로 공정 비교(`d4`·`d4w`, `jobs_d4.txt` → `results_d4.jsonl`)와 사용자 결정 「μ 입력 기본」의 기본 경로(`fx<μ_in>` — μ 입력 고정, `MO_NOFRIC=1`이면 G2 대리모델, μ 입력 오차 포함, `jobs_fx.txt`·`runq_fx.sh` → `results_fx.jsonl`) | testspec.md §8.9.9 「μ 식별 압축의 압축 E — 순위」·「선택 경로의 알려진 한계」, §8.9.13 「기본 경로 근거」, module-boundaries.md O-49(O-27f) |
| `1.8/o49/` | (2026-12-03, N-F 보관) O-49 사전 판정 측정 원자료 — 1.8 구현(N-C, 기본 설정 direct·joint 끔) 위 13시드: 굽힘 O-4·O-5, 압축 O-22·O-23·O-24·O-27(μ 식별)·O-27f(μ 입력 기본), O-41 (f) 금속형 원시·O-42 (d) 폴리머 LTTB(`o49_direct.jsonl`, 측정 `o49_measure.py`, 요약 `o49_summ.py` → `o49_summary.txt`). **N-C 보고값 — 독립 재측정 확인(2026-12-04)**: Verifier 재측정 O-24 μ 0.15·O-27 K1·O-23 h₀/D₀ 1.0·1.5(`g2_verify.jsonl`, 측정 `g2_verify_measure.py`, 요약 `g2_verify_summ.py` → `g2_verify_summary.txt`)이 같은 값(판정은 Verifier) | module-boundaries.md O-49 「1.8 구현 값」, testspec.md §8.9.13 |
| `1.8/o53/` | (2026-12-03, N-F) O-53 편향 민감도 기록 — 1.8 구현 위: E 고정 b ∈ {−2…+2}%(1.8 기본 설정 `bias`·joint 단계 끔 `biasnj` — 설계 측정과 같은 구성), joint ±2% 회복(`biasj2`, 직접 산정 결합값 치환 몽키패치), 굽힘 O-5·압축 O-23 1.0 `mat024_table` 13시드(`o53.py`, `o53.jsonl`, 요약 `o53_summ.py` → `o53_summary.txt` — 설계 측정 대조와 0.5%p 초과 항목의 원인: 1.7 선택 목적 Φ) | module-boundaries.md O-53 |
