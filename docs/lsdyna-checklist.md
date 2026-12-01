# LS-DYNA 실행 확인 목록 (G3)

G3는 LS-DYNA가 설치된 사내 Windows PC에서 실제 솔버로 확인하는 단계다. 개발 환경에는 LS-DYNA가 없으므로, 사내 PC에서 **한 번에** 필요한 사실을 모아 오는 것이 목표다. 실제 실행이 필요한 시험은 `@pytest.mark.lsdyna`로 분리되어 기본 테스트에서 제외된다.

- 이 문서와 결과 게시물은 공개 저장소에 올라간다. 사내 경로·호스트명·사용자명·라이선스 서버·토큰·배치 스크립트 본문은 적지 않는다. 사내 값은 저장소의 `/site/`(git 제외) 또는 저장소 밖에 둔다.
- 설정값 변경(문구 정규식, 출력 간격 등)은 결과를 게시한 뒤 회신을 받아 적용한다. 먼저 바꾸면 원인 구분이 어려워진다.

## 1. 설정 (처음 한 번)

1. `config\matobserver.example.yaml`을 `config\matobserver.yaml`로 복사한다(git 제외 파일).
2. 사내 배치 스크립트를 지정한다. 아래 경로는 예시다.

```yaml
solver:
  lsdyna:
    script: "C:/tools/lsdyna/run_mpp.bat"       # 사내 SMP/MPP 배치 스크립트(필수, 공백 없는 경로 권장)
    batch_command: ["cmd", "/c", "{script}", "i={main}"]   # bat이 %*를 LS-DYNA에 그대로 넘기는 경우(LS-DYNA 인자 문법)
    batch_env: {MO_NCPU: "{ncpu}"}              # 배치 스크립트에 코어 수 전달
    mode: mpp                                   # smp | mpp
    ncpu: 4
    precision: double                           # single | double
```

MPP bat이 `-np`를 고정값으로 쓰면 아래처럼 바꿔 `ncpu` 설정을 따르게 한다.

```bat
if not defined MO_NCPU set MO_NCPU=2
"%MPIEXEC%" -localonly -np %MO_NCPU% "%LSDYNA%" %* memory=230m
```

MPP 결과는 분할 수에 따라 미세하게 달라지므로 한 잡 안에서는 `ncpu`를 고정한다.

## 2. 실행 순서

저장소 clone 최상위에서 명령 프롬프트(cmd)로 순서대로 실행한다.

| # | 명령 | 하는 일 | 걸리는 시간 |
| --- | --- | --- | --- |
| 1 | `git pull` | 최신 코드 | — |
| 2 | `scripts\windows\dev_update.bat` | `.venv` 갱신, 토큰 준비, `matobserver doctor` | 수 분 |
| 3 | `scripts\windows\g3_collect.bat` | G3 수집: 오류 덱 1회 + 굽힘·압축 최소 케이스 실행 → `data\g3\g3_report_<UTC>.json` | 케이스당 상한 30분(기본) |
| 4 | `scripts\windows\g3_pytest.bat` | `pytest -m lsdyna -v -rA` 실행 → `data\g3\pytest_lsdyna.txt`(마스킹본) | 수십 분 이상 |

- 3번은 `python scripts\g3_collect.py`, 4번은 `pytest -m lsdyna -v`와 같다. bat은 clone의 `.venv`를 쓰고, 4번은 출력에 섞이는 로컬 경로를 가린 사본까지 만든다. `pytest`를 직접 돌렸다면 출력을 파일로 저장한 뒤 `.venv\Scripts\python.exe scripts\g3_collect.py --mask-file <파일>`로 가린다.
- 3번이 끝나면 화면에 항목별 `[PASS]`/`[FAIL]`/`[INFO]`가 나온다. `FAIL`이 있어도 4번까지 진행한 뒤 함께 게시한다. 단, 3번에서 `LS-DYNA not available (LS-DYNA 없음)`이 나오면 §1 설정을 먼저 고친다.
- 4번의 `test_g3_collect_item[...]` 시험은 같은 커밋에서 3번이 만든 보고서를 판정한다(해석을 다시 돌리지 않는다).

수집 스크립트 옵션(3번 bat에 그대로 붙인다):

| 옵션 | 용도 |
| --- | --- |
| `--skip-dense` | 조밀 간격 압축 케이스(가장 오래 걸림)를 뺀다 |
| `--only bending` / `compression` / `compression_dense` / `error` | 일부 케이스만 (쉼표로 여러 개) |
| `--timeout 600` | 케이스당 시간 상한(초). 기본 = min(`solver.run_timeout_s`, 1800), 오류 덱은 300 |
| `--ncpu 2` | 코어 수(기본 `solver.lsdyna.ncpu`) |
| `--label 문구` | 보고서에 남길 메모(예: `no-license`) |
| `--mask 단어` | 추가로 가릴 단어(회사명·과제명 등). 여러 번 지정 가능, 환경변수 `MATOBSERVER_G3_MASK`(쉼표 구분)도 됨 |
| `--no-log-excerpts` | d3hsp·messag 발췌(앞 45줄·끝 60줄)를 넣지 않는다 |
| `--keep-workdir` | 실행 폴더 `data\g3\work`를 지우지 않는다(기본: 전 항목 통과 시 삭제, 실패 시 보존) |
| `--workdir 폴더` | 실행 폴더 변경. 시작할 때 비우므로, 이 도구가 만든 폴더나 빈 폴더만 받는다 |

선택 — 라이선스가 없는 상태 관찰(§5 G3-L): 라이선스를 쓸 수 없는 상태에서 아래를 한 번 실행한다. 오류 덱 1회만 돌려 로그 문구와 대기 시간을 남긴다.

```
scripts\windows\g3_collect.bat --only error --timeout 300 --label no-license
```

## 3. 수집 스크립트가 모으는 것

보고서 `g3_report_*.json`의 `judgement`(판정)와 `cases`(케이스별 사실)에 들어간다.

| 판정 ID | 내용 | 보고서 위치 | 관련 설정·설계 검토 |
| --- | --- | --- | --- |
| G3-V | LS-DYNA 버전 문자열이 `version_pattern`으로 잡히는가 | `lsdyna.version`, `cases.*.logs.d3hsp.head` | `solver.lsdyna.version_pattern` |
| G3-T1 | 정상 종료 문구 | `cases.bending.judge`, `logs.*.tail` | `solver.lsdyna.termination_patterns.normal` |
| G3-T2 | 오류 종료 문구(일부러 틀린 덱) | `cases.error_deck` | `termination_patterns.error`, 배치 종료 코드 |
| G3-B | binout에 추출기가 읽는 키가 있는가(rcforc·nodout·glstat) | `cases.*.binout.blocks`(블록 → 변수·모양, `ids`·`side` 값) | `rcforc_side_codes`, 변수명 |
| G3-I | implicit이 explicit 폴백 없이 수렴했는가 | `cases.*.state`·`mode_used`·`fallback_used`·`log_probes` | 레시피 implicit 제어 카드 |
| G3-S | 평가 1회 스텝 수·소요 시간 | `cases.*.steps`(`n_steps`, `min_steps_from_dtmax`, `seconds_per_step`), `elapsed_s` | 설계 검토 H3, `alignment.output_oversample`·`elastic_min_points` |
| G3-L | 라이선스 대기가 없었는가 | `cases.*.started_utc`·`ended_utc`·`first_file_s`(시작 후 첫 로그·binout이 생긴 시각)·`license_waits` | 설계 검토 H5, `license_error_patterns` |
| G3-D | 잡 1건(기본 평가 횟수)의 디스크 여유 | `cases.*.disk`(종류별 바이트), `disk.work.free_bytes` | `solver.keep_all_files`·`keep_d3plot` |
| G3-M | 보고서에 민감 문자열이 남지 않았는가 | `masking.leak_check` | — |

실행하는 케이스:

| 케이스 | 모델 | 목적 |
| --- | --- | --- |
| `error_deck` | 알 수 없는 키워드가 든 덱 | 오류 종료 문구, 배치 기동·라이선스 확인(가장 먼저) |
| `bending` | 3점굽힘 64×10×4 mm, hex8 40×5×4, 탄소성, 처짐 4 mm | 굽힘 평가 1회 비용 |
| `compression` | 축대칭 원기둥 D10·h10 mm, ELFORM 15 12×24, 폴리머형 테이블, μ 0.1, 공칭 변형률 0.3, 균일 출력 간격 | 압축 평가 1회 비용(기준) |
| `compression_dense` | 위와 같고 출력 간격·implicit `DTMAX`만 엔진 규칙(탄성 구간이 비교 구간의 3%)으로 축소 → 최소 약 4,000스텝 | 설계 검토 H3의 실제 비용 |

마스킹: 저장소·홈·임시 폴더는 `<repo>`·`<home>`·`<temp>`로, 그 밖의 절대 경로는 `<path>`로, 호스트명·사용자명·도메인은 `<host>`·`<user>`·`<domain>`으로 바꾼다. `포트@서버`, IP, 메일, URL, 긴 토큰·해시, d3hsp 머리말의 `Licensed to`·`Hostname` 값도 가린다. 가린 뒤 다시 검사해 남은 것이 있으면 보고서를 쓰지 않는다(종료 코드 3). 회사명처럼 스크립트가 알 수 없는 단어는 `--mask`로 지정한다.

## 4. 붙여 올 것

GitHub 이슈 댓글에 아래를 붙인다. 게시 전에 한 번 훑어본다.

| # | 파일 | 붙이는 방법 |
| --- | --- | --- |
| 1 | `data\g3\g3_report_<UTC>.json` (가장 최근 것) | 파일 첨부 또는 코드 블록 |
| 2 | `data\g3\pytest_lsdyna.txt` | 파일 첨부 또는 코드 블록 |
| 3 | (선택) 라이선스 없는 상태 보고서(`--label no-license`) | 파일 첨부 |
| 4 | 실행한 PC의 코어 수·메모리, SMP/MPP 구분 | 한 줄 |

붙이지 않는 것: `pytest_lsdyna_raw.txt`(마스킹 전), `config\matobserver.yaml`, 배치 스크립트, `dev_update.bat` 화면 출력(경로 포함), `data\g3\work` 폴더.

## 5. 실패 유형별 다음 조치

수집 스크립트:

| 증상 | 뜻 | 다음 조치 |
| --- | --- | --- |
| `LS-DYNA not available (LS-DYNA 없음)` | 배치 스크립트 미설정·파일 없음·실행 불가 | §1 설정 확인 후 3번 재실행. `matobserver doctor`의 D03·D04도 확인 |
| `FAILED ... .venv not found` (코드 32) | 2번을 건너뜀 | `scripts\windows\dev_update.bat` 실행 |
| 종료 코드 2 | 설정 파일 없음·YAML 오류·인자 오류 | 메시지대로 수정 |
| 종료 코드 3 (마스킹 후 민감 문자열 남음) | 보고서를 쓰지 않음 | `--mask 단어` 추가 또는 `--no-log-excerpts`로 재실행 |
| 케이스 `state=timeout` | 케이스 상한 초과 | `--timeout`을 늘리거나 `--skip-dense`. 경과 시간·`first_file_s`를 그대로 게시 |
| `error_deck`이 `state=timeout`, 뒤 케이스 `skipped` | 몇 초면 끝날 덱이 300초 안에 끝나지 않음 — 라이선스 대기열이거나 배치 기동이 멈춤 | 보고서 게시(`first_file_s`·`logs` 확인용). 라이선스 상태 확인 후 재실행 |
| 케이스 `state=license_timeout`, 뒤 케이스 `skipped` | 라이선스를 받지 못함 | 라이선스 상태 확인 후 재실행. 보고서는 게시(문구 확인용) |
| G3-V FAIL | 버전 문구가 정규식과 다름 | 게시 → `version_pattern` 수정안 회신(설정만) |
| G3-T1 FAIL | 정상 종료 문구 불일치, 또는 정상 문구가 있는데 배치 종료 코드 ≠ 0 | 게시 → `termination_patterns` 또는 배치 스크립트 종료 코드 처리 회신 |
| G3-T2 FAIL (`verdict=unknown`) | 오류 종료 문구 불일치 | 게시 → `termination_patterns.error` 수정안 회신 |
| G3-T2 FAIL (`verdict=license`) | 오류 덱이 라이선스 단계에서 끝남 | 라이선스 확인 후 재실행 |
| G3-B FAIL | binout 변수명·블록 구조가 추정과 다름 | 게시 → 추출기 코드 수정(개발 측). `binout.blocks` 전체가 근거 |
| G3-I FAIL | implicit 발산 또는 explicit 폴백 사용 | 게시(`implicit_logs`·`log_probes` 포함) → 레시피 implicit 제어 카드 조정(개발 측) |
| G3-S FAIL (`n_steps` 없음) | glstat `cycle`·로그 `Problem cycle`을 찾지 못함 | 게시 → 로그 발췌로 스텝 수 문구 확인(개발 측) |
| G3-S 통과지만 평가 1회가 수 분 이상 | 잡 1건이 하루 단위가 될 수 있음(H3) | 게시 → 임시 완화값(`alignment.output_oversample` 4 → 1–2, `alignment.elastic_min_points` 축소) 회신 후 적용 |
| G3-L FAIL | 라이선스 재시도가 있었거나 첫 로그가 120초 넘게 늦음(대기열 의심) | 게시 → 대기열 설정이면 `license_error_patterns`로는 잡히지 않으므로 아래 「잡 실행 중 수동 중단」 절차 적용 |
| G3-D FAIL | 평가 폴더 크기 × 기본 평가 횟수 > 여유 공간 | 디스크 확보 또는 `solver.keep_all_files: false`·`keep_d3plot` 확인. binout 크기를 게시 |

`pytest -m lsdyna`:

| 테스트 | 확인 내용 | 통과 기준 | 실패 시 |
| --- | --- | --- | --- |
| `test_g3_collect_item[G3-*]` | §3 판정 항목 | `pass` | 위 표 |
| `test_s6_bending_sample_deck_implicit_matches_beam_theory` | 3점굽힘 implicit 정상 종료, F-δ 추출 | 초기 기울기가 보 이론과 ≤5% | 기울기 비를 게시 → 단위·반력 부호(`rcforc_side_codes`)·대칭 배율 확인(개발 측) |
| `test_s11_explicit_check_run_records_ke_ie` | explicit 재현 검사 덱(ELFORM 1, IHQ 6), KE/IE 기록 | 정상 종료, 에너지 기록 | glstat 에너지 변수명(G3-B) 확인 |
| `test_tet_specimen_runs_without_negative_volume[tet4]` | 사면체 시편 실행 | 음의 체적 없음 | d3hsp 문구 게시 |
| `test_tet10_mesh_fixture_runs` | tet10 `*ELEMENT_SOLID` 2줄 형식·절점 순서 | 정상 읽기·종료 | 키워드 형식 오류 문구 게시 → writer 수정(개발 측) |
| `test_s9_single_element_real_run` | 1요소 단축 왕복 | 입력 테이블 재현 | elout 변수명(`sig_xx`)·`long_format` 확인 |
| `test_s16_axisym_cylinder_implicit_slope_and_g3_data` | 축대칭 원기둥 implicit, 2D 접촉 반력, ELFORM 14·15·hex8 비교 | 무마찰 초기 기울기 vs E·A₀/h₀ ≤3% | 출력의 `[G3] s16_axisym` JSON 게시 → 축대칭 반력 배율(2π)·두께 칸 가정 확인(개발 측) |
| `test_s17_eighth_box_slope_and_quarter_comparison` | 1/8 육면체 기울기, 1/4 모델과 비교 | 기울기 ≤3%, 하중 차 ≤1% | `[G3] s17_eighth` JSON 게시 |
| `test_g3_9_axisym_mu03_to_nominal_06_implicit` | 축대칭 μ 0.3, 공칭 0.6까지 implicit | 정상 종료 | 발산 문구 게시 → 제어 카드·폴백 정책 결정 |

`skipped`만 나오면 설정을 읽지 못한 것이다(`solver.lsdyna.script not configured`). clone 최상위에서 실행했는지, `config\matobserver.yaml`이 있는지 확인한다.

## 6. 추정값으로 둔 설정 (실제 출력과 대조 후 수정)

| 설정 키 | 현재 값 | 확인 근거(보고서) |
| --- | --- | --- |
| `solver.yaml` → `rcforc_side_codes` | `{slave: 0, master: 1}` | `cases.*.binout.blocks.rcforc.side`·`ids`, S-6·S-16 기울기 |
| binout 변수명 | elout/solid `sig_xx`, nodout `x_displacement` | `cases.*.binout.blocks` |
| `solver.lsdyna.termination_patterns` | Normal/Error termination(공백 포함 2종) | G3-T1·T2, `logs.*.tail` |
| `solver.lsdyna.license_error_patterns` | license, lmgrd, FlexNet, Unable to checkout | 라이선스 없는 상태 보고서(§2 선택 항목) |
| `solver.lsdyna.version_pattern` | `R\d+…(SMP|MPP)` | G3-V, `logs.d3hsp.head` |
| 초기 관통·수렴 실패 문구 | 정규식 기본값 | `log_probes.penetration`·`convergence` 예시 줄 |
| `solver.yaml` → `long_format` | `auto` | S-9 |
| `*PARAMETER` 자유 형식 `R name,value` | `%.10e` | S-6(값이 반영되지 않으면 기울기가 어긋남) |
| d3plot 유효소성변형률 읽기 | field_max | S-16·S-17 |
| MPP `memory=`(랭크당) | 배치 스크립트 값 | `log_probes.memory` 예시 줄 |

## 7. G3 이후 절차

| 순서 | 항목 | 내용 |
| --- | --- | --- |
| 1 | 결과 반영 | 설정만 고치면 되는 항목은 `config\matobserver.yaml` 수정 후 3·4번 재실행. 코드 수정이 필요하면 개발 측 수정 → `git pull`부터 다시 |
| 2 | 가상 시험 역식별 | 참값 카드로 LS-DYNA를 1회 돌려 만든 곡선(메시 크기를 달리하고 잡음을 더함)을 시험 곡선으로 넣어 식별한다. 참값을 아는 상태에서 솔버 루프·정렬·추출 전체를 확인하는 단계(설계 검토 M9). 절차·도구는 G3 수집 결과를 본 뒤 정한다 |
| 3 | 잡 실행 중 수동 중단 | 연속 실패 차단기가 들어가기 전(계약 1.7 예정)에는 요청 `budget.run_timeout_s`를 평가 1회 실측 시간의 2–3배로 짧게 주고, `GET /v1/calibrations/{job_id}`의 진행을 지켜본다. 평가가 연달아 시간 초과로 끝나면 `POST /v1/calibrations/{job_id}/cancel`로 끊는다([api.md §4.6·§4.12](contracts/api.md)) |
| 4 | 기록 | 설정 변경으로 해결한 항목은 [decisions.md](decisions.md)에 1줄. 계약 변경이 필요하면 MINOR 개정 |
