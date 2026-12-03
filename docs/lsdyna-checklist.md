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
| 2 | `scripts\windows\dev_update.bat` | `.venv` 갱신, 토큰 준비, (0.8.0) `matobserver db migrate`, `matobserver doctor` | 수 분 |
| 3 | `scripts\windows\g3_collect.bat` | G3 수집: 오류 덱 1회 + 굽힘·압축 최소 케이스 + (1.7) 압축 출력 간격 규칙 비교(grid_min·region) 실행 → `data\g3\g3_report_<UTC>.json`. (1.8) `--elastic-friction`이면 G3-18 격자(탄성 42회), `--joint-result`가 있으면 G3-17 표(§8.2) | 케이스당 상한 30분(기본). G3-18 격자는 탄성 짧은 실행 42회 |
| 4 | `scripts\windows\g3_pytest.bat` | `pytest -m lsdyna -v -rA` 실행 → `data\g3\pytest_lsdyna.txt`(마스킹본). 이전 마스킹본은 먼저 지운다 | 수십 분 이상 |

- 3번은 `python scripts\g3_collect.py`, 4번은 `pytest -m lsdyna -v`와 같다. bat은 clone의 `.venv`를 쓰고, 4번은 출력에 섞이는 경로·이름을 가린 사본까지 만든다. `pytest`를 직접 돌렸다면 출력을 파일로 저장한 뒤 `.venv\Scripts\python.exe scripts\g3_collect.py --mask-file <파일> --out data\g3\<이름>.txt`로 가린다. 저장은 UTF-8로 하거나(PowerShell: `... | Out-File -Encoding utf8 <파일>`) `g3_pytest.bat`을 쓴다. Windows PowerShell 5.1의 `>`·`Out-File` 기본값은 UTF-16이다 — 도구가 BOM(UTF-8·UTF-16·UTF-32)과 BOM 없는 UTF-16을 알아보지만, UTF-8·UTF-16·UTF-32·cp949 어느 것으로도 읽히지 않는 파일과 알려진 인코딩 섞임 꼴은 깨진 글자로 읽지 않고 거부한다(종료 코드 2, §5). 출력은 한 번에 저장하고 `>>`로 덧붙이지 않는다 — PowerShell 5.1의 `>>`는 기존 파일의 인코딩과 무관하게 UTF-16으로 덧붙여, 한쪽이 깨진 글자로 읽히면 이름·경로를 가리지 못한다(깨진 글자를 되돌리면 복원된다). 섞임 감지는 휴리스틱이라 모든 섞임을 잡는다고 보장하지 않는다(그래서 `>>`를 쓰지 않는 것이 먼저다). 알려진 꼴: UTF-8·cp949로 읽은 파일의 널 바이트, UTF-16으로 읽은 파일의 4KB 블록별 널 바이트 자리 어긋남·ASCII 두 글자를 한 글자로 읽은 꼴의 연속·1바이트 인코딩의 줄바꿈(`0D 0A`, 상위 바이트가 0x0A·0x0D인 글자 U+0A00–0AFF·U+0D00–0DFF)이 든 것, 어느 인코딩이든 한 줄에 CJK 한자·사용자 정의 영역(Private Use)·대체 문자·미할당 글자가 비정상 비율로 나오는 것.
- 섞이지 않은 파일도 거부될 수 있는 경우(감지 규칙의 오탐, 종료 코드 2): ① 한자 3자 이상이 그 줄의 비ASCII 글자의 절반 이상인 줄 — 예: clone 위치가 `C:\Users\王小明\…`이거나 `データ\試験結果` 같은 폴더라 pytest 출력의 `rootdir:` 줄에 한자가 나오는 경우. 이 판정은 인코딩과 무관하므로 UTF-8로 다시 저장해도 풀리지 않는다 — clone을 ASCII·한글 경로로 옮겨 다시 실행한다. ② UTF-16 출력에 `─`(U+2500)처럼 하위 바이트가 0인 글자가 ASCII보다 많은 4KB 구간이 있는 경우 — UTF-8로 저장(`Out-File -Encoding utf8`)하거나 `g3_pytest.bat`을 쓴다.
- 3번이 끝나면 화면에 항목별 `[PASS]`/`[FAIL]`/`[INFO]`가 나온다. `FAIL`이 있어도 4번까지 진행한 뒤 함께 게시한다. 단, 3번에서 `LS-DYNA not available (LS-DYNA 없음)`이 나오면 §1 설정을 먼저 고친다.
- 4번의 `test_g3_collect_item[...]` 시험은 같은 커밋에서 3번이 만든 보고서를 판정한다(해석을 다시 돌리지 않는다). (1.8) `test_g3_collect_item_18[G3-17·G3-18]`은 그 보고서에 해당 절이 있을 때만 판정하고 없으면 skip.
- (1.8, 0.8.0) 업데이트 주의 두 가지는 §8.1.

수집 스크립트 옵션(3번 bat에 그대로 붙인다):

| 옵션 | 용도 |
| --- | --- |
| `--skip-dense` | 조밀 간격 압축 케이스(1.6 규칙 grid_min, 가장 오래 걸림)를 뺀다. region 케이스는 남지만 두 규칙 비교(G3-R)는 `info`가 된다 |
| `--only bending` / `compression` / `compression_dense` / `compression_region` / `error` / `elastic_friction` | 일부 케이스만 (쉼표로 여러 개). `compression`은 압축 세 케이스 모두. (1.8) `elastic_friction`은 G3-18 격자만(다른 케이스·오류 덱 없이) |
| `--timeout 600` | 케이스당 시간 상한(초). 기본 = min(`solver.run_timeout_s`, 1800), 오류 덱은 300 |
| `--ncpu 2` | 코어 수(기본 `solver.lsdyna.ncpu`) |
| `--label 태그` | 보고서에 남길 태그. 고정 선택지 `no-license`·`with-license`·`rerun`·`smp`·`mpp`·`dense`·`other` 중 하나 |
| `--mask 단어` | 추가로 가릴 단어(회사명·과제명 등). 여러 번 지정 가능, 환경변수 `MATOBSERVER_G3_MASK`(쉼표 구분)도 됨 |
| `--log-excerpts` | d3hsp·messag의 앞 45줄·끝 60줄도 싣는다. 고정 어휘의 낱말·숫자만 남고 나머지(`cpu-12` 같은 이름+번호 꼴 포함)는 `<redacted>`가 된다(기본은 싣지 않음) |
| `--out 파일` / `--overwrite` | 보고서 파일명. `data\g3` 아래만 받고, 이미 있는 파일은 `--overwrite`가 있어야 덮어쓴다 |
| `--keep-workdir` | 실행 폴더 `data\g3\work`를 지우지 않는다(기본: 전 항목 통과 시 삭제, 실패 시 보존) |
| `--workdir 폴더` | 실행 폴더 변경. 시작할 때 비우므로 이 도구가 만든 폴더나 빈 폴더만 받고, 출력 폴더(`data\g3`) 자체나 그 상위·보고서가 든 폴더는 거부한다 |
| `--elastic-friction` | (1.8, G3-18) 압축 마찰 보정식 대조 격자를 다른 케이스 뒤에 더 돈다(MAT_001 축대칭 원기둥, 짧은 탄성 실행 42회, §8.3) |
| `--joint-result 파일` | (1.8, G3-17) 무잡음 LS-DYNA 가상 시험 잡의 결과 JSON(`GET /v1/calibrations/{job_id}/result` 본문). 구성(압축·굽힘)마다 1.8 기본 실행과 `engine.elastic_direct.joint: on` 실행 — 여러 번 지정. 수·불리언·고정 어휘만 꺼내고 파일 이름·경로·결과의 문자열은 싣지 않는다(§8.2). 실행 폴더 안의 파일은 받지 않는다(비우는 폴더) |
| `--joint-noisy 파일` | (1.8, G3-17 기록) 잡음 0.5% 시드의 `joint: on` 결과 JSON. 여러 번 지정. g 분포(개수·중앙·최대·상한 초과 수)만 싣는다 |

선택 — 라이선스가 없는 상태 관찰(§5 G3-L, §8 G3-16): 라이선스를 쓸 수 없는 상태에서 아래를 한 번 실행한다. 오류 덱 1회만 돌려 설정한 라이선스 오류 문구의 일치 횟수, (1.7) 대기·획득 문구 설정의 패턴별 일치 여부(불리언)와 대기 시간을 남긴다(로그 원문은 보고서에 싣지 않는다).

```
scripts\windows\g3_collect.bat --only error --timeout 300 --label no-license
```

## 3. 수집 스크립트가 모으는 것

보고서 `g3_report_*.json`의 `judgement`(판정)와 `cases`(케이스별 사실)에 들어간다.

| 판정 ID | 내용 | 보고서 위치 | 관련 설정·설계 검토 |
| --- | --- | --- | --- |
| G3-V | LS-DYNA 버전 문자열이 `version_pattern`으로 잡히는가 | `lsdyna.version`, `cases.*.log_probes.version_line` | `solver.lsdyna.version_pattern` |
| G3-T1 | 정상 종료 문구 | `cases.bending.judge`, `log_probes.normal_termination` | `solver.lsdyna.termination_patterns.normal` |
| G3-T2 | 오류 종료 문구(일부러 틀린 덱) | `cases.error_deck.judge`, `log_probes.error_termination` | `termination_patterns.error`, 배치 종료 코드 |
| G3-B | binout에 추출기가 읽는 키가 있는가(rcforc·nodout·glstat) | `cases.*.binout.blocks`(블록 → 변수·모양, `ids`·`side` 값) | `rcforc_side_codes`, 변수명 |
| G3-I | implicit이 explicit 폴백 없이 수렴했는가 | `cases.*.state`·`mode_used`·`fallback_used`·`log_probes` | 레시피 implicit 제어 카드 |
| G3-S | 평가 1회 스텝 수·소요 시간 | `cases.*.steps`(`n_steps`, `min_steps_from_dtmax` = 엔진 결과 `cases[].output_steps`와 같은 식, `seconds_per_step`), `elapsed_s`, `cases.*.output_rule` | 설계 검토 H3, `alignment.output_oversample`·`elastic_min_points` |
| G3-R | (1.7) 압축 출력 간격 규칙 region 대 grid_min: 엔진 격자 위 하중–변위 최대 차 ≤ 최대 하중의 0.5%(G3-15). 곡선에 NaN·inf가 있으면 차는 null(`not measured`, `info`) | `output_rule_check`(`steps_*`·`output_steps_*`·`elapsed_s_*`·`force_max_rel_error`·`initial_stiffness_rel_error`·`bending_same_interval`) | `alignment.output_rule`·`output_elastic_min_steps`·`output_max_steps`(도구의 두 케이스에는 적용하지 않는다 — 아래 케이스 표) |
| G3-L | 라이선스 대기가 없었는가 | `cases.*.started_utc`·`ended_utc`·`first_file_s`(시작 후 첫 로그·binout이 생긴 시각)·`license_waits`·`judge.license_pattern_hits`(설정 문구별 일치 횟수), (1.7) `judge.license_wait_pattern_matched`·`license_acquired_pattern_matched`(패턴별 불리언 — 대기 분류와 같이 로그 파일마다 찾는다)·`judge.license_wait_check`(실행기 대기 분류 조건 대조) | 설계 검토 H5, `license_error_patterns`, (1.7) `license_wait_patterns`·`license_acquired_patterns` |
| G3-D | 잡 1건(기본 평가 횟수)의 디스크 여유 | `cases.*.disk`(종류별 바이트), `disk.work.free_bytes` | `solver.keep_all_files`·`keep_d3plot` |
| G3-17 | (1.8) direct joint 게이트: 무잡음 g₀ = \|E_joint/E_d − 1\| ≤ 0.5%(압축·굽힘 모두)면 `pass`(끔 유지), 하나라도 넘으면 `fail`(= `engine.elastic_direct.joint: on` 권고), 두 구성이 다 없으면 `info`. `--joint-result`를 줬을 때만 판정(LS-DYNA 없는 PC에서도) | `elastic_joint_gate`(`kinds.<종류>.off`·`on`·`g0`·`g0_signed`·`direct_above_fe`·`exceeds`·`noisy`, `files`·`recommend_joint_on`·`complete`) | `engine.elastic_direct.joint`(off), module-boundaries.md §8.1 G3-17 |
| G3-18 | (1.8) 압축 마찰 보정식 대조: 권장 μ 범위 밖 12점(①′)이 모두 측정되면 `pass`(판정 결과 `keep`·`refit`·`femu_redecide`는 문구에), 측정되지 않은 점이 있으면 `fail`. `--elastic-friction`일 때만 | `elastic_friction`(`rows[]`·`extended_*`·`primary_*`·`refit_*`·`verdict`) | `engine.elastic_direct.friction_beta_coeff`(0.7), module-boundaries.md §8.1 G3-18 |
| G3-M | 보고서에 민감 문자열이 남지 않았는가 | `masking.leak_check` | — |

실행하는 케이스:

| 케이스 | 모델 | 목적 |
| --- | --- | --- |
| `error_deck` | 알 수 없는 키워드가 든 덱 | 오류 종료 문구, 배치 기동·라이선스 확인(가장 먼저) |
| `bending` | 3점굽힘 64×10×4 mm, hex8 40×5×4, 탄소성, 처짐 4 mm | 굽힘 평가 1회 비용 |
| `compression` | 축대칭 원기둥 D10·h10 mm, ELFORM 15 12×24, 폴리머형 테이블, μ 0.1, 공칭 변형률 0.3, 균일 출력 간격 | 압축 평가 1회 비용(기준) |
| `compression_dense` | 위와 같고 출력 간격·implicit `DTMAX`만 엔진 1.6 규칙 `grid_min`(탄성 구간이 비교 구간의 3%)으로 축소 → 최소 약 4,000스텝 | 설계 검토 H3의 실제 비용 |
| `compression_region` | (1.7) 위와 같고 출력 간격·implicit `DTMAX`를 엔진 1.7 기본 규칙 `region`으로(같은 3%, n_e 적용값 = max(`output_elastic_min_steps`, 4·`toe_fit_min_points`)) → 최소 약 740스텝. `--skip-dense`여도 돈다. 스텝 수 상한 `alignment.output_max_steps`는 적용하지 않는다(간격은 엔진 `output_dx`만 쓰고, 상한은 실제 잡의 `output_intervals`가 적용 — 상한을 설정한 PC에서는 실제 잡보다 스텝이 많을 수 있다. `compression_dense`도 같다) | G3-15: 1.7 규칙의 실제 비용과 `compression_dense`와의 하중–변위 차 |
| `elastic_friction`(G3-18, `--elastic-friction`) | (1.8) 축대칭 원기둥 D 10 mm·h₀ = h₀/D₀ × 10 mm(ELFORM 15, 반지름 12요소), MAT_001 E 70 GPa, 강체 압판 마찰 μ(레시피 `fric`), 공칭 변형률 0.1%까지 implicit — h₀/D₀ {0.5, 1, 2} × (μ, ν) 14쌍 = 42회(§8.3). 보고서 `cases`에는 넣지 않고 `elastic_friction.rows[]`에 수만 | 보정식 β = 0.7·ν·μ·D₀/h₀ 대 LS-DYNA 겉보기 강화 |

보고서에 싣는 것과 싣지 않는 것(공개 게시 전제). 보고서의 모든 문자열 필드는 스크립트의 필드별 규칙표(`FIELD_RULES`)에서
「닫힌 어휘(스크립트에 적힌 고정 목록) / 닫힌 형식(버전·시각처럼 이름이 들어갈 자리가 없는 정규식 전체 일치)」 중
하나로 정해져 있고, 그 밖은 숫자·불리언뿐이다. 규칙표에 없는 필드나 규칙에 맞지 않는 값이 하나라도 있으면 보고서를 쓰지 않는다.

| 구분 | 내용 |
| --- | --- |
| 싣는다 | 숫자·불리언·열거 값(상태, 판정, 스텝 수, 시간, 바이트, 출력 규칙 `uniform`·`grid_min`·`region`), 고정 어휘로 된 binout 블록·변수 이름(그 밖의 이름은 개수만), `R16.1.0 MPP d` 꼴 버전(점 0–2개. 점 없는 `R740`은 `SMP`/`MPP`가 붙었을 때만, 아니면 `other`), 고정 목록의 파일명, 문구별 일치 횟수, (1.7) 대기·획득 문구 설정의 패턴별 일치 여부(불리언, 설정 순서)와 대기 분류 조건 대조(불리언·출력 단계 수), 출력 규칙 비교 수치(하중–변위 곡선 자체는 싣지 않는다). 수가 아닌 실수(NaN·inf)는 null로 싣는다(JSON 표준 밖 `NaN`·`Infinity`는 쓰지 않는다) |
| 파일명 | LS-DYNA 표준 출력 이름(`d3hsp`, `messag`, `binout`·`binout0000`, `d3plot`·`d3plot01`, `d3dump`, `glstat`, `mes0000` 등)과 이 도구가 만드는 정확한 이름(`main.k`, `mo_*.k`, `mo_run.log` 등)만 그대로 싣는다. 모르는 파일명은 이름을 싣지 않고 `<other>`(+ 아는 확장자 `.k`·`.log` 등)로만 적는다 |
| 로그 버전 줄 | 원문 줄을 싣지 않고 닫힌 형식 캡처만: 버전(`R16.1.0`), 리비전(`R16.1-117-g…`), `smp`/`mpp`, 정밀도(`log_probes.version_line.captures`). 버전은 점이 1–2개인 꼴(`R16.1`, `R16.1.0`)이거나 바로 앞에 `Version :`·`Revision`·`smp`/`mpp`가 있을 때만 받는다 — `Hostname R740 version`의 `R740`, IPv4 꼴 `R10.20.30.40`은 싣지 않는다 |
| 종료 문구 | 일치한 글자·공백 꼴만(`log_probes.*_termination.forms`) |
| 걸러서 싣는다 | 그 밖의 로그 예시 줄(`log_probes.*.examples`)과 `--log-excerpts`의 앞·끝 줄: 고정 어휘의 낱말·숫자(8자리까지)·날짜·시각(`2026-12-02`, `2026.12.02`, `12/02/26`, `10:00:00.12`, ISO `2026-12-02T10:00:00+09:00`, 요일·월 약자 `Wed`·`Dec`·`(수)`, `오전`·`오후` — 한국어 Windows `%DATE%`·`%TIME%` 꼴 포함)·점이 든 버전 토큰만 남기고 나머지 토큰은 `<redacted>`. 낱말과 숫자를 붙인 이름 꼴(`cpu-12`, `node-07`, `host-1`, `linux-x64-01`)은 낱말이 어휘에 있어도 `<redacted>`. 라이선스·호스트 정보 키가 든 줄은 예시에서 빼거나 줄째 `<redacted>`. 이 PC의 사용자·호스트·도메인·`--mask` 단어와 같은 낱말도 `<redacted>` |
| 싣지 않는다 | 경로, 명령줄 인자, 환경변수 값, 정규식 본문, 종료 메시지 원문, 예외 메시지(예외는 고정 목록의 이름만), 라이선스·대기·획득 관련 줄(횟수·불리언만), 모르는 파일명 |
| (1.8) G3-17 결과 파일 | 결과 JSON에서 수(E, 오차, J, 평가 수, se_rel, ρ_E)·불리언(joint 켬 여부)·고정 목록의 열거 값(방법 `direct`·`femu`, E 출처, joint 사유 — 목록 밖 값은 `other`)만 꺼낸다. 모듈러스 종류 키는 `compressive`·`flexural`·`tensile`만. 잡 id·슬롯 이름·시험 키·경고 문구·artifact 경로·MatNexus 주소·결과 파일 이름과 경로는 싣지 않는다(화면에도 내지 않는다). 읽지 못한 파일은 사유별 개수(`files.rejected` — `missing`·`too_large`·`not_text`·`mixed_encoding`·`not_json`·`not_a_result`)만. 텍스트는 `--mask-file`과 같은 규칙으로 읽는다 — UTF-8·UTF-16·UTF-32(BOM·BOM 없는 꼴)·cp949, 인코딩이 섞이거나 어느 것으로도 읽히지 않으면 그 파일을 쓰지 않는다. 결과 파일 경로의 조각도 민감 값에 넣는다 |
| (1.8) G3-18 | 점마다 h₀/D₀·μ·ν·β 식·k_ratio·β_LS·e_β·β 차·`in_range`·상태·시간(수·불리언·열거 값). 하중–변위 곡선은 싣지 않는다 |
| 설정 요약 | `batch_command`는 실행기 종류(`cmd`·`python` 등 아는 이름, 아니면 `other`)·인자 수·치환 키(고정 목록)만. `batch_env`는 고정 목록(`MO_NCPU` 같은 이 도구의 변수, `LSTC_LICENSE`·`LSTC_LICENSE_SERVER`·`LSTC_FILE`·`LSTC_MEMORY`·`OMP_NUM_THREADS` 같은 LS-DYNA·라이선스·OpenMP·MPI 표준 변수)에 있는 이름만 설정 여부와 함께 싣고, 나머지는 이름 없이 개수(`other_count`)만. 문구 정규식(종료·라이선스 오류·버전, (1.7) 대기·획득)은 기본값 여부와 개수만 |

쓰기 전 검사: ① 규칙표 검사(위) ② 마스킹과 별도 방식의 잔류 검사 — IP(v4·v6), 호스트 이름 꼴, 드라이브/UNC/역슬래시 경로,
URL, `@` 토큰, 긴 토큰, 라이선스·호스트 정보 키 뒤의 값, 그리고 이 PC의 민감 값(아래 「민감 값」)과 같은 토큰. 이름과 같은지 볼 때
고정 어휘 낱말과 한 글자 토큰은 세지 않는다(그 자리의 글자는 이 도구가 정한 것이므로) — 사용자명·도메인이 `run`,
`lsdyna`, `SMP`, `an`, `in`, `ok`, 한 글자여도 정상 보고서는 막히지 않는다. 걸리면 보고서를 쓰지 않고(종료 코드 3) 화면에
걸린 필드 경로와 종류(이름과 같으면 사용자명·호스트명 등 어느 종류의 이름인지)만 알린다. 값은 화면에도 출력하지 않는다.

민감 값(보고서 검사와 `--mask-file` 치환에 같이 쓴다. 대소문자는 구분하지 않는다):
- 식별 문자열(길이와 무관, 한글 포함): 사용자명·호스트명·도메인(`USERNAME`, `COMPUTERNAME`, `HOSTNAME`, `USERDOMAIN`,
  `USERDNSDOMAIN`, `LOGONSERVER`, `CLIENTNAME`, 이 PC의 호스트명·FQDN)과 `--mask` 단어. 점 표기 값(`RND.ZETACORP.LOCAL`,
  FQDN)은 통째로, 첫 마디, 그리고 나머지 마디를 모두 넣는다 — 가운데 마디의 회사·부서 이름(`ZETACORP`)과 2자 마디
  (`RND.LG.LOCAL`의 `LG`), 2음절 한글 마디(`rnd.제타.kr`의 `제타`)도. 빼는 것은 마지막 마디(최상위 도메인 `kr`·`한국`),
  알려진 2단계 접미사(`co`, `ac`, `or`, `go`, `ne`, `re` 등), 흔한 최상위 도메인·사내망 접미사(`com`, `net`, `local`, `lan`,
  `corp`, `intra`, `internal` 등)·파일 확장자, 그리고 3자 이상 마디 가운데 로그 고정 어휘·흔한 이름과 같은 것뿐이다(이 도구의
  보고서 낱말과 같은 마디 — `pc7.region.zetacorp.local`의 `region` — 은 넣는다).
- 서버·노드 이름: 이름에 `LIC`·`SERVER`·`HOST`·`NODE`·`SCHEDULER`·`CLUSTER`가 든 환경변수(`LSTC_LICENSE_SERVER`,
  `LM_LICENSE_FILE`, `ANSYSLMD_LICENSE_FILE`, `ANSYSLI_SERVERS`, MS-MPI HPC Pack `CCP_NODES`·`CCP_SCHEDULER`, SLURM
  `SLURM_NODELIST`·`SLURM_JOB_NODELIST`, PBS `PBS_NODEFILE`, LSF `LSB_HOSTS`·`LSB_MCPU_HOSTS`, `MPI_HOSTS` 등)와 설정
  `batch_env`의 같은 이름 변수. 값을 `; , 공백`으로 나눈 항목 가운데 경로 꼴(`\`·`/`가 든 것 — 라이선스 파일·노드 파일 경로.
  파일 내용은 읽지 않고 경로 조각만 아래 「조각」 규칙으로 넣는다. UNC·URL 의 서버 자리 `\\r750\lic`·`https://r750/`는 이름
  조각으로)이 아닌 항목을 `@ : = |` 등으로 다시 나눈 모든 조각을, 버전 꼴이어도 2자여도 넣는다(`@r750`, `27000@r750,r760`,
  `1055@r750:r760`, `r750;r760`, `2 cn01 4 cn02 4`). FQDN (`r750.rnd.zetacorp.local`)은 통째로와 위 식별 문자열과 같은 규칙의
  마디(`r750`, `rnd`, `zetacorp`). SLURM 대괄호 목록 `cn[01-03,07]`은 `cn01`…`cn07`로 펼치고, 펼친 이름이 256개를 넘으면
  (`n[0-300]`, `rack[1-20]-gpu[01-30]`) 펼치지 않고 접두사+숫자 패턴(대괄호 자리에 숫자열이 오는 낱말 — `n0`·`n17`·`n300`·
  `rack3-gpu07`과 목록 꼴 `n[0-300]` 자체. 영숫자 경계, 자리표시 `<redacted>`)으로 넣는다(대괄호 밖에 글자가 없는 숫자뿐인
  패턴은 만들지 않는다). 숫자뿐인 조각(포트·코어 수·`x2`), 1글자, 로그 고정 어휘·흔한 낱말(`network`, `server`)은 뺀다.
  이 도구의 보고서 낱말과 같은 이름(`27004@region`, `27002@toe`, 2자 `27000@dx`)은 빼지 않는다 — 보고서 검사는 고정 어휘
  토큰을 세지 않으므로 이런 이름이 있어도 보고서는 막히지 않고, `--mask-file`과 로그 줄에서는 가린다.
- 배치 명령 인자·배치 환경 값: 설정 `solver.lsdyna.batch_command`·`version_command`의 인자와 `batch_env`의 모든 값(변수
  이름과 무관 — `MACHINES: r760 zbox8`)은 위 서버·노드 이름과 같이 나눈 조각을 버전 꼴이어도 넣는다(`mpiexec -hosts 2 r750 4
  r760 4`의 `r750`·`r760`, `-host=r761`, `lic=31010@licbox9`). 빼는 것: 숫자(`4`, `-8`), 단위 붙은 숫자(`900m`), 점 버전
  (`R16.1.0`, `3.12`), LS-DYNA 주 버전 꼴(`R16` — R0–R19), 옵션 플래그(`-np`, `--machinefile`), `키=값`의 키(`memory=`,
  `jobid=`), 알려진 실행 파일 이름(고정 목록: `mpiexec`, `mpirun`, `cmd`, `python`, `lsdyna_mpp_dp.exe` 같은 LS-DYNA 실행
  파일 이름 등), 자리표시(`{ncpu}`), 이 도구의 낱말(2자 포함 — 한계 ④). 경로 꼴 인자·값은 아래 「조각」 규칙으로(UNC 서버
  자리는 이름 조각으로).
  OpenMP·MPI·MKL 튜닝 변수(이름이 `OMP_`·`GOMP_`·`KMP_`·`I_MPI_`·`MKL_`·`MSMPI_`·`MPICH_`·`OMPI_MCA_`·`MV2_`·`OPENBLAS_`로
  시작하는 것. 이 PC 환경변수도 같다)의 값에서는 고정 목록의 튜닝 키워드(`close`, `spread`, `compact`, `scatter`, `balanced`,
  `core`, `cores`, `socket`, `numa`, `service`, `passive`, `fine`, `shm`, `ofi`, `ssh`, `sequential`, `avx2` 등)와 숫자 꼴
  (`0xff`, `KMP_HW_SUBSET`의 `1s`·`4c`)도 뺀다 — `OMP_PROC_BIND: close`가 `closed`를, `I_MPI_PIN_DOMAIN: core`가
  `tests/unit/core`를 가리지 않게. 목록 밖 낱말(`zbox9`)은 그대로 넣고, 이름의 마디가 `LIC`로 시작하거나 서버·호스트·노드·
  사용자·키·비밀번호·토큰·비밀·인증 낱말(`SERVER`·`HOST`·`NODE`·`SCHEDULER`·`CLUSTER`·`USER`·`KEY`·`PASS`·`TOKEN`·`SECRET`·
  `AUTH`)을 담은 변수(`I_MPI_HYDRA_HOST_FILE`, `OMPI_MCA_orte_default_hostfile`, `MKL_USER`, `I_MPI_AUTH_KEY`)는 튜닝 변수로
  보지 않는다(값을 그대로 넣는다). 배치 명령 인자의 `-genv 이름 값`·`-env 이름 값`(앞 글자 `/`도)과 `이름=값` 꼴 인자
  (`-x KMP_AFFINITY=compact`)도 그 이름이 튜닝 변수면 값에 같은 규칙을 적용한다(`-genv I_MPI_PIN_DOMAIN core`의 `core`).
- 조각(3자 이상): 이름에 서버·라이선스·호스트·노드·토큰·키·비밀번호·사용자·도메인·프록시 등이 든 환경변수 값, 홈 경로·현재
  폴더·저장소 경로, `CLIENTNAME`·`OneDrive*` 값, 설정의 배치 스크립트 경로와 경로 꼴 배치 명령 인자·배치 환경 값을
  `; , 공백 @ = | : \ /`로 나눈 조각과, 점 표기 조각의 3자 이상 마디(위와 같은 일반 마디 제외). 숫자·버전 꼴(`R16.1.0`,
  `v241`, `900m`)은 빼지만 `포트@호스트`·`호스트:포트`의 호스트 자리(`31010@r750`의 `r750`), UNC·URL 의 서버 자리
  (`\\r750\share`, `https://r750/api`), 위 서버·노드 이름·배치 인자 조각은 버전 꼴이어도 넣는다.
- 값 전체: 이름에 `LIC`·`LICENSE`·`SERVER`·`HOST`·`TOKEN`·`KEY`·`SECRET`·`PASS`가 든 환경변수(표준 밖 이름 `LSDYNA_LIC`,
  `SITE_KEY` 포함)는 조각과 별도로 값 전체도 넣는다(3자 미만, 숫자·점뿐인 값(포트·IP), 흔한 낱말(`network`) 제외).

`pytest` 출력(`g3_pytest.bat`, `--mask-file`)은 자유 텍스트라 치환 방식이다. 먼저 정규화한다 — JSON·파이썬 문자열의
`\uXXXX` 이스케이프를 풀고, 전각 변형을 바꾸고(NFKC), ANSI 색 코드와 보이지 않는 문자(제로폭·방향 제어·한글 채움 문자
U+3164·크메르 U+17B4·이체 선택자·제어 문자)를 지운다(낱말 중간에 든 것도). 그 뒤
경로는 통째로 `<path>`(확장자만 남김, 저장소 안에 실제로 있는 파일·폴더만 상대 경로 유지 — 확장자 없는 `acme/dept/run` 꼴
상대 경로도 가림. 모든 마디가 고정 어휘·숫자인 `N/mm/s` 같은 단위 표기는 남김), URL·IP·`호스트:포트`·`@` 토큰·토큰 값은 자리표시로 바꾼다. 호스트 이름은 2글자 국가 도메인·흔한 최상위
도메인으로 끝나거나 점이 2개 이상인 꼴(`srv01.rnd.acme`)이면 최상위 도메인과 무관하게 `<host>`로 바꾼다(파이썬 모듈 경로
`matobserver.solvers.…`, `np.testing.…` 같은 첫 마디 고정 목록과 파일명·버전 문자열은 제외). 민감 값(위) 가운데 식별
문자열은 길이와 무관하게 자리표시로 바꾼다 — 2자 이하 ASCII 는 영숫자 낱말 경계에서(`kc_work`·`kc-work`처럼 밑줄·하이픈에
붙은 것도), 2음절 이하 한글 호스트·도메인 마디는 앞이 한글이 아닐 때(뒤에 조사가 붙은 `제타의`도), 그 밖은 부분 문자열로.
조각과 서버·노드 이름은 5자 이상이면 부분 문자열로, 3–4자 ASCII 는 낱말 단위(ASCII 영숫자·밑줄·하이픈을 낱말 글자로 보고
한글은 경계로 본다 — 조사가 붙은 `r750에`·`cn01의`·`hpca로`도), 3–4음절 한글 조각은 앞이 한글이 아닐 때(뒤에 조사가 붙은
`제타서버의`도), 2자는 식별 문자열과 같은 경계로 바꾼다. 이름이 고정 어휘의 하이픈 낱말(`LS-DYNA`, `MS-MPI`, `Intel-MPI`,
`Open-MPI`, `LS-PrePost` 등)의 일부이면(2자 도메인 마디 `LS`·`MS`, `dyna`) 그 낱말 안은 치환·검사하지 않는다(`LS-DYNA`가
`<domain>-DYNA`가 되지 않는다. 낱말 밖의 `LS`는 가린다). pytest 노드 ID(`tests/…py::Test…::test_…[매개변수]`)의 시험 이름·
매개변수는 대소문자·숫자가 섞인 긴 꼴이어도 긴 토큰으로 보지 않는다(줄째 가리지 않는다). 노드 ID 의 파일 경로·시험 이름
(공백·줄 처음에서 시작하고 뒤가 공백·줄 끝인 것, 매개변수 `[…]` 제외)은 두 규칙의 치환에서 보호한다 — `test_b3_auth.py::
test_token_never_echoed`, `test_s7_license_retry…`가 그대로 남는다. 키 이름 규칙(`auth`·`token`·`secret` 등이 든 이름 뒤의
`:`·`=` 값)은 키가 노드 ID 안에서 시작할 때만 건너뛴다 — 노드 ID 밖의 키는 값이 노드 ID 꼴이어도 가린다(`token: hunter2.py::x`
→ `token: <redacted>`). 라이선스·호스트 정보 줄(`license`·`hostname`·`customer` 등)인지는 노드 ID 를 포함한 줄 전체로 판정하고,
거를 때 노드 ID 의 파일 경로·시험 이름만 남긴다 — 매개변수(대괄호 안)와 노드 ID 밖(실패 메시지)은 고정 어휘로 거른다
(`test_license_server[zbox99] PASSED` → `test_license_server[<redacted>] PASSED`). 치환과 잔류
검사는 이 도구의 자리표시(`<redacted>`, `<line redacted>`, `<domain>`, `<token>`, `<path>.k` 등) 안을 보지 않는다 — 이름이
`ted`·`ken`·`main`·`path`처럼 자리표시의 일부여도 자리표시가 깨지거나 검사에 걸리지 않는다. 라이선스·호스트 정보 줄은 고정
어휘 낱말만 남긴다. 치환 뒤 잔류 검사에 걸린 줄은 줄 전체를 `<line redacted>`로 바꾼다. 입력 파일과 같은 파일로는 쓰지 않는다.

화면 출력: 처리되지 않은 예외(종료 코드 1), 정리 중 무시된 예외(열 수 없는 binout 을 닫는 lasso `Lsda.__del__` 등), 백그라운드
스레드 예외, 경고는 종류 이름(고정 목록에 있는 `PermissionError`·`UserWarning` 같은 이름, 아니면 `other`)과 단계 이름만
낸다. 트레이스백·메시지·파일 경로(site-packages, 사용자 폴더)는 내지 않는다.

한계 — 게시 전에 두 파일(보고서, 마스킹본)을 한 번 직접 읽어 확인할 것:
- 보고서: 로그 예시 줄에 남는 것은 고정 어휘 낱말·숫자·날짜·점이 든 버전뿐이지만, 다른 노드·서버의 이름이 우연히 어휘
  낱말과 같으면(`master`, `solver`) 이 PC의 이름으로 알려지지 않은 한 그대로 남는다. 8자리 이하 숫자(사번 꼴 포함)도 이 PC의
  이름으로 알려지지 않은 한 숫자로 남는다. 숫자가 이 PC의 이름과 우연히 같으면 보고서가 막히는데(종료 코드 3), 시간·바이트
  값은 실행마다 바뀌므로 다시 실행하면 대개 풀린다. 서버·노드 이름이 LS-DYNA 버전과 같은 꼴(`R16`)이면 버전 값과 같아져
  보고서가 막힐 수 있다(이때는 화면의 필드·종류 줄만 올린다). 로그 줄이 걱정되면 `--log-excerpts` 없이 실행한다.
- `pytest` 출력: 스크립트는 위 「민감 값」 규칙으로 모은 이름만 안다. 경로·URL·IP·`호스트:포트`·`@` 토큰·점 표기
  호스트 꼴은 모양으로 따로 가리지만, 아래 이름이 점·슬래시·숫자 없이 문장 속 낱말로 섞여 있으면 남는다.
  ① 환경변수·설정·호스트명·도메인 어디에도 없는 회사명·과제명·서버·노드 이름.
  ② 패턴 밖 환경변수의 값: 이 PC 환경변수 가운데 이름에 위 낱말(사용자·도메인·서버·라이선스·호스트·노드·토큰 등)이 없는
  변수(`SITE_NAME`, `DEPT`, `MACHINES` 등)의 조각. 설정 `batch_env`의 값은 이름과 무관하게 넣으므로 해당하지 않는다.
  ③ 2자 이하 조각이 도메인·서버·노드 이름·배치 인자 밖에 있을 때(경로·그 밖 환경변수 값의 `ab` 같은 조각), 1글자 조각·마디,
  도메인의 마지막 마디나 2단계 접미사 자리에 온 이름(`rnd.zeta`의 `zeta`는 3자 이상이라 들어가지만 `rnd.ab`의 `ab`는 빠진다).
  ④ 로그 고정 어휘·흔한 이름과 같은 조각·마디(`flexlm`, `server`, `ansys`, `intel`, `master`, `network`) — 서버·노드 이름
  변수와 도메인 마디에서도 뺀다(`31010@server`의 `server`). 이 도구의 보고서 낱말(보고서 키·판정 문구: `head`, `region`,
  `curve`)과 같은 조각은 경로·그 밖 환경변수 조각과 배치 인자에서 뺀다 — 3자 이상뿐 아니라 2자 도구 낱말(`dx`)도 배치 인자에서
  빠진다(`-hosts dx`의 `dx`). 서버·노드 이름 변수의 값(`31010@head`, `27000@dx`)과 식별 문자열의 도메인 마디(`pc7.region.…`)는
  도구 낱말이어도 넣는다. 이 도구의 낱말은 스크립트의 문자열 상수에서 모으되 독스트링·f-문자열 서식 지정자(`.4g`)·
  `dict()`·`update()` 밖 호출의 키워드 인자(`kind="stable"`, argparse `help=`)·계산에만 읽는 설정 키는 빼고, 목록은 시험의
  스냅샷(`tests/unit/scripts/g3_own_words.txt`)으로 고정한다. 배치 인자의 알려진 실행 파일 이름·옵션 플래그·`키=값`의 키도
  넣지 않는다. 값 전체 규칙은 그 문자열이 통째로 나올 때만 가린다.
  ⑤ 버전·숫자 꼴로 보아 넣지 않는 조각: 로컬 경로 꼴 값 속 버전 꼴 조각(`D:\LSDYNA\r750\x.k`의 `r750` — 경로 자체는 모양으로
  가려지고, UNC·URL 의 서버 자리 `\\r750\share`는 넣는다), 배치 인자의 LS-DYNA 주 버전 꼴(`R16`)·점 버전·단위 붙은 숫자
  (`900m`). 이런 꼴의 서버 이름은 `--mask`로 지정한다.
  ⑥ 짧은 이름이 다른 낱말에 붙은 꼴: 2자 이하 ASCII 이름과 범위 패턴은 영숫자 낱말 경계에서만(`lg2`, `algo`의 `lg`,
  `n[0-300]` 패턴에서 `xn12`·`n12x`는 남는다), 4음절 이하 한글 마디·조각은 앞이 한글이 아닐 때만(`베제타`의 `제타`는 남는다.
  뒤에 붙은 조사는 상관없다), 3–4자 ASCII 조각·서버 이름은 밑줄·하이픈까지 낱말로 본다(`r750_x`·`xr750`의 `r750`은 남는다.
  한글 조사가 붙은 `r750에`는 가린다). 잔류 검사도 같은 경계로 보므로 이런 줄은 줄째 가려지지도 않는다.
  ⑦ 고정 어휘 하이픈 낱말(`LS-DYNA`, `MS-MPI` 등) 안의 짧은 이름과, pytest 노드 ID 의 시험 이름·매개변수(`[…]`) 속 긴 토큰
  꼴, 노드 ID 의 파일 경로·시험 이름 자체(그 속 키 낱말 `auth`·`token`·`license` 포함)는 남긴다(이 PC 의 민감 값과 같은 이름과
  경로는 노드 ID 안에서도 가린다. 같은 줄의 매개변수·노드 ID 밖은 위 규칙대로 거른다).
  ⑧ 튜닝 변수(`OMP_*`, `KMP_*`, `I_MPI_*`, `MKL_*` 등)의 값과 배치 인자 `-genv`·`-env`·`이름=값`으로 넘긴 튜닝 변수의 값이 고정
  튜닝 키워드와 같은 이름(`service`, `core`)이면 그 자리에서는 넣지 않는다(다른 변수·배치 인자에서는 넣는다).
  그런 단어는 `--mask 단어`(또는 `MATOBSERVER_G3_MASK`)로 지정한다. `--mask` 단어와 3자 이상 사용자명·호스트·도메인은 부분
  문자열로 치환하므로 다른 낱말 일부가 가려질 수 있다.

## 4. 붙여 올 것

GitHub 이슈 댓글에 아래를 붙인다. 게시 전에 두 파일을 직접 읽어 회사명·서버 이름 등이 남지 않았는지 확인한다(§3 한계).

| # | 파일 | 붙이는 방법 |
| --- | --- | --- |
| 1 | `data\g3\g3_report_<UTC>.json` (가장 최근 것) | 파일 첨부 또는 코드 블록 |
| 2 | `data\g3\pytest_lsdyna.txt` | 파일 첨부 또는 코드 블록 |
| 3 | (선택) 라이선스 없는 상태 보고서(`--label no-license`) | 파일 첨부 |
| 4 | 실행한 PC의 코어 수·메모리, SMP/MPP 구분 | 한 줄 |

붙이지 않는 것: `pytest_lsdyna_raw.txt`(마스킹 전), `config\matobserver.yaml`, 배치 스크립트, `dev_update.bat` 화면 출력(경로 포함), `data\g3\work` 폴더, (1.8) G3-17 가상 시험 잡의 결과 JSON·요청 본문·artifact(사내 경로·잡 id가 든다 — 보고서의 `elastic_joint_gate`만 게시).

## 5. 실패 유형별 다음 조치

수집 스크립트:

| 증상 | 뜻 | 다음 조치 |
| --- | --- | --- |
| `LS-DYNA not available (LS-DYNA 없음)` | 배치 스크립트 미설정·파일 없음·실행 불가 | §1 설정 확인 후 3번 재실행. `matobserver doctor`의 D03·D04도 확인 |
| `FAILED ... .venv not found` (코드 32) | 2번을 건너뜀 | `scripts\windows\dev_update.bat` 실행 |
| 종료 코드 1 (`FAILED: unexpected <예외 종류> during stage '<단계>'`) | 처리되지 않은 예외(폴더 권한 오류 등). 트레이스백·예외 메시지는 경로가 들 수 있어 화면에 내지 않고 예외 종류와 단계 이름(`setup`·`mask`·`config`·`collect`·`check`·`write`·`summary`)만 나온다. 쓰다 만 출력 파일은 지운다 | 그 한 줄을 게시. `collect` 단계의 `PermissionError`면 `data\g3\work`(또는 `--workdir`)를 다른 프로그램이 열고 있지 않은지·쓸 수 있는지 확인 후 재실행 |
| 종료 코드 2 | 설정 파일 없음·YAML 오류·인자 오류 | 메시지대로 수정 |
| `--mask-file`이 `FAILED: the input file is not text in UTF-8, UTF-16, UTF-32 or cp949` (코드 2) | 입력 파일을 어느 인코딩으로도 깨짐 없이 읽지 못함(깨진 글자로 읽으면 이름이 남을 수 있어 거부). 마스킹본은 없다(이전 파일도 지워짐) | pytest 출력을 UTF-8로 다시 저장(`Out-File -Encoding utf8`)하거나 `scripts\windows\g3_pytest.bat`으로 다시 실행 |
| `--mask-file`이 `FAILED: the input file mixes text encodings` (코드 2) | 알려진 인코딩 섞임 꼴을 찾음(대개 PowerShell 5.1의 `>>`가 UTF-8·cp949 파일에 UTF-16을 덧붙였거나 그 반대). 깨진 글자로 읽으면 이름이 남아 거부. 마스킹본은 없다(이전 파일도 지워짐). 감지는 휴리스틱이라 섞이지 않은 파일이 걸리기도 한다: 한자가 많은 줄(clone 위치 `C:\Users\王小明\…`, `データ\試験結果`), UTF-16 출력의 `─`가 많은 구간(§2) | pytest 출력 전체를 한 번에 UTF-8로 저장(`>>` 쓰지 않음, `Out-File -Encoding utf8`)하거나 `scripts\windows\g3_pytest.bat`으로 다시 실행. 한자 줄 때문이면 UTF-8 재저장으로는 풀리지 않으니 clone을 ASCII·한글 경로로 옮겨 다시 실행 |
| `--mask-file`(또는 `g3_pytest.bat`)이 `WARNING: could not read the matobserver config (...)` | 설정을 읽지 못해(파일 없음·YAML 오류) 배치 설정 값(`batch_command`·`batch_env`)의 서버·노드 이름이 가리기 대상에서 빠졌다. 마스킹본은 만들어진다 | `--config`·`MATOBSERVER_CONFIG`·YAML을 고친 뒤 다시 실행. 그럴 수 없으면 게시 전에 마스킹본에서 배치 설정의 서버·노드 이름을 찾아 `--mask 단어`로 다시 실행 |
| 종료 코드 3 (쓰기 전 검사에 걸림) | 보고서를 쓰지 않음. 화면에 걸린 필드 경로와 종류만 나온다(`format`·`unlisted_field`·`key`, `known_value (equals this PC's user name)`처럼 이름의 종류, `hostname`·`ip_address` 등). 값은 화면에도 나오지 않는다 | `format`·`unlisted_field`·`key`는 도구 문제 — 화면의 `field ...` 줄을 그대로 게시. `known_value`가 숫자 필드면 우연 일치이므로 재실행. 그 밖은 `--log-excerpts`를 썼다면 빼고 재실행, 그래도 같으면 화면 줄을 게시 |
| `g3_pytest.bat`이 `FAILED: masking did not succeed` (코드 3) | 마스킹본이 없다(이전 파일도 지워짐) | `pytest_lsdyna_raw.txt`는 게시하지 않는다. 통과·실패 테스트 이름만 손으로 적어 게시 |
| 케이스 `state=timeout` | 케이스 상한 초과 | `--timeout`을 늘리거나 `--skip-dense`. 경과 시간·`first_file_s`를 그대로 게시 |
| `error_deck`이 `state=timeout`, 뒤 케이스 `skipped` | 몇 초면 끝날 덱이 300초 안에 끝나지 않음 — 라이선스 대기열이거나 배치 기동이 멈춤 | 보고서 게시(`first_file_s`·`logs` 확인용). 라이선스 상태 확인 후 재실행 |
| 케이스 `state=license_timeout`, 뒤 케이스 `skipped` | 라이선스를 받지 못함 | 라이선스 상태 확인 후 재실행. 보고서는 게시(문구 확인용) |
| G3-V FAIL | 버전 문구가 정규식과 다름, 또는 정규식이 버전 꼴이 아닌 것(`Hostname R740` 같은 이름)을 잡아 `solver_version`이 `other` | 게시(`log_probes.version_line.captures` — 버전·리비전·smp/mpp·정밀도 캡처가 근거) → `version_pattern` 수정안 회신(설정만). 캡처가 비어 있으면 `--log-excerpts --only error`로 한 번 더(d3hsp 앞 줄의 고정 어휘·점이 든 버전 토큰이 남는다) |
| G3-T1 FAIL | 정상 종료 문구 불일치, 또는 정상 문구가 있는데 배치 종료 코드 ≠ 0 | 게시 → `termination_patterns` 또는 배치 스크립트 종료 코드 처리 회신 |
| G3-T2 FAIL (`verdict=unknown`) | 오류 종료 문구 불일치 | 게시 → `termination_patterns.error` 수정안 회신 |
| G3-T2 FAIL (`verdict=license`) | 오류 덱이 라이선스 단계에서 끝남 | 라이선스 확인 후 재실행 |
| G3-B FAIL | binout 변수명·블록 구조가 추정과 다름 | 게시 → 추출기 코드 수정(개발 측). `binout.blocks` 전체가 근거 |
| G3-I FAIL | implicit 발산 또는 explicit 폴백 사용 | 게시(`implicit_judge`·`implicit_log_probes` 포함) → 레시피 implicit 제어 카드 조정(개발 측) |
| G3-S FAIL (`n_steps` 없음) | glstat `cycle`·로그 `Problem cycle`을 찾지 못함 | 게시 → 로그 발췌로 스텝 수 문구 확인(개발 측) |
| G3-R FAIL | (1.7) region 출력이 grid_min보다 성겨 하중–변위 차가 최대 하중의 0.5%를 넘음 | 게시(`output_rule_check` 전체) → `alignment.output_elastic_min_steps`·`output_oversample` 조정 또는 `output_rule: grid_min` 회신(설정만, 개발 측 판단) |
| G3-R `info` | `compression_dense`·`compression_region` 중 하나가 없거나 정상 종료하지 못함(`--skip-dense`·`--only` 포함), 또는 둘 다 정상 종료했지만 곡선이 없거나 NaN·inf가 들어 차를 계산하지 못함(`max force difference not measured`, `force_max_rel_error` null) | 두 케이스를 함께 돌려 다시 게시(`--only compression_dense,compression_region`). `not measured`가 되풀이되면 보고서를 게시하고 실행 폴더(`--keep-workdir`)의 binout을 보관(추출기 확인은 개발 측) |
| G3-S 통과지만 평가 1회가 수 분 이상 | 잡 1건이 하루 단위가 될 수 있음(H3) | 게시 → 임시 완화값(`alignment.output_oversample` 4 → 1–2, `alignment.elastic_min_points` 축소) 회신 후 적용 |
| G3-L FAIL | 라이선스 재시도가 있었거나 첫 로그가 120초 넘게 늦음(대기열 의심) | 게시 → 대기열 설정이면 `license_error_patterns`로는 잡히지 않으므로 §8 G3-16 절차(대기·획득 문구를 사내 설정에만 등록)와 §7 「잡 실행 중 수동 중단」 적용 |
| G3-D FAIL | 평가 폴더 크기 × 기본 평가 횟수 > 여유 공간 | 디스크 확보 또는 `solver.keep_all_files: false`·`keep_d3plot` 확인. binout 크기를 게시 |
| G3-17 FAIL | (1.8) 무잡음 g₀가 0.5%를 넘는 구성이 있음 — 해석식 직접 E와 FE 모델 유효 강성의 차가 테이블을 무너뜨릴 크기 | 게시(`elastic_joint_gate` 전체). 개발 측이 기본값을 `engine.elastic_direct.joint: on`으로 바꾸는 결정 기록 1줄·계약 §6 기본값 갱신(MINOR). 사내 PC는 그 회신 전까지 설정을 바꾸지 않는다(머리말 원칙) |
| G3-17 INFO | 두 구성(압축·굽힘) 가운데 기본 실행·`joint: on` 실행이 다 모이지 않음(`unpaired`·`rejected` 확인), 또는 joint E가 없음(`not measured`) | `files.rejected` 사유대로 결과 파일을 다시 저장(UTF-8, 한 번에)하고, 빠진 실행을 돌려 다시 수집 |
| G3-18 FAIL | (1.8) ①′ 12점 가운데 측정되지 않은 점이 있음(정상 종료하지 못함·라이선스·배치 기동 실패 — `rows[].state`·`skipped`·`exception`) | `--only elastic_friction --elastic-friction`으로 다시 수집. implicit 발산이면 `rows[]`의 h₀/D₀·μ·ν를 게시 |
| G3-18 PASS, 판정 `refit`·`femu_redecide` | 표는 다 모였다 — 판정 결과에 따른 기록이 필요 | §8.3 기록 규칙대로 개발 측이 결정 기록에 올린다(사내 PC 설정은 바꾸지 않는다) |

`pytest -m lsdyna`:

| 테스트 | 확인 내용 | 통과 기준 | 실패 시 |
| --- | --- | --- | --- |
| `test_g3_collect_item[G3-*]` | §3 판정 항목 | `pass` | 위 표 |
| `test_g3_collect_item_18[G3-17·G3-18]` | (1.8) 보고서에 `elastic_joint_gate`·`elastic_friction`이 있을 때만 판정(없으면 skip) | `pass` | 위 표 |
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
| `solver.lsdyna.termination_patterns` | Normal/Error termination(공백 포함 2종) | G3-T1·T2, `log_probes.normal_termination`·`error_termination`의 `forms`(일치한 글자·공백 꼴) |
| `solver.lsdyna.license_error_patterns` | license, lmgrd, FlexNet, Unable to checkout | 라이선스 없는 상태 보고서(§2 선택 항목)의 `judge.license_pattern_hits`·`log_probes.license.count`. 문구 원문은 보고서에 없으므로, 일치 횟수가 0이면 `data\g3\work`의 로그를 직접 열어 문구만 옮겨 적는다(서버 이름 제외) |
| (1.7) `solver.lsdyna.license_wait_patterns`·`license_acquired_patterns` | `[]`(분류 없음 = 1.6) | §8 G3-16 — 로컬 로그로 확인해 **사내 PC 설정에만** 등록, 등록 뒤 보고서의 `judge.license_wait_pattern_matched`·`license_wait_check` |
| (1.7) `alignment.output_elastic_min_steps`·`output_max_steps` | 20 · null | §8 G3-15 — G3-R·G3-S(`compression_region`)와 실제 잡 비교 |
| (1.8) `engine.elastic_direct.joint` | `off` | §8.2 G3-17 — `elastic_joint_gate.recommend_joint_on` |
| (1.8) `engine.elastic_direct.friction_beta_coeff` | 0.7 | §8.3 G3-18 — `elastic_friction.verdict`·`refit_coeff` |
| `solver.lsdyna.version_pattern` | `R\d+…(SMP|MPP)` | G3-V, `log_probes.version_line.captures` |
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
| 3 | 잡 실행 중 수동 중단 | (1.7) 연속 실패 차단(`engine.abort_consecutive_failures`, 기본 5 — 곡선 없는 평가가 연달아 5회면 잡 실패 `CONSECUTIVE_RUNS_FAILED`, [testspec.md §8.8](contracts/testspec.md))이 최후 방어다. 그래도 요청 `budget.run_timeout_s`는 평가 1회 실측 시간의 2–3배로 짧게 주고 `GET /v1/calibrations/{job_id}`의 진행을 지켜본다. 차단 전에 끊으려면 `POST /v1/calibrations/{job_id}/cancel`([api.md §4.6·§4.12](contracts/api.md)) |
| 4 | 기록 | 설정 변경으로 해결한 항목은 [decisions.md](decisions.md)에 1줄. 계약 변경이 필요하면 MINOR 개정 |

## 8. G3-15–G3-18 — 수집 도구 범위와 로컬 확인

계약 [module-boundaries.md §8.1](contracts/module-boundaries.md) (1.7) G3-15·G3-16, (1.8) G3-17·G3-18. ①은 수집 도구가 보고서에 싣는 것(공개 게시 가능), ②는 수집 도구 밖에서 사내 PC에서만 하는 확인이다. ②의 원문(로그 문구·경로·서버 이름)은 공개 저장소·이슈에 올리지 않는다.

| ID | ① 수집 도구(`g3_collect.bat`, 보고서) | ② 로컬 확인(사내 PC) | 결과 반영 |
| --- | --- | --- | --- |
| G3-15 출력 간격·스텝 수 | `compression_dense`(1.6 규칙 `grid_min`)·`compression_region`(1.7 기본 `region`) 두 케이스를 같은 모델(축대칭 원기둥, Ω1 = 창의 3%)로 돌린다. 출력 간격은 엔진 공개 함수(`engine.alignment.output_dx`)로 계산한다(스텝 수 상한 `output_max_steps`는 적용하지 않는다 — 실제 잡은 `output_intervals`에서 적용). 보고서 `output_rule_check`: 두 케이스의 실제 implicit 스텝 수(`steps_*`, glstat `cycle`·`Problem cycle`)와 DTMAX가 강제하는 최소 스텝 수(`output_steps_*` — 엔진 결과 `cases[].output_steps`와 같은 식), 경과 시간(`elapsed_s_*`), 엔진 5단계 격자 위 하중–변위 최대 차 / 최대 하중(`force_max_rel_error`, **G3-R 판정 ≤0.5%**), Ω1 직선 맞춤 기울기 차(`initial_stiffness_rel_error`, 기록 — 곡선에 NaN·inf가 있으면 두 차는 null, G3-R `info`), 굽힘 G2 비율(Ω1 20%)에서 두 규칙이 같은 간격인지(`bending_same_interval`, 계산만 — 굽힘은 실행하지 않는다) | 실제 시험 곡선(정렬이 정한 x_e)으로 같은 요청을 `alignment.output_rule: region`·`grid_min` 두 설정으로 `lsdyna` 잡 실행 → 결과 `metadata.tests[].cases[].output_steps`, 평가 1회 시간(history `wall_time_s`), 식별 결과(E·테이블 노드) 차를 기록. 굽힘은 Ω1 점 수가 하한(30)보다 적은 곡선일 때만 두 규칙이 다르다(testspec.md §5.3 조건) | `alignment.output_elastic_min_steps`(20)·`output_max_steps`(null)·`budget.*` 자리표시값 — 결과를 게시한 뒤 회신으로 조정, decisions.md에 1줄 |
| G3-16 라이선스 대기 | 라이선스 관련 줄 원문은 싣지 않는다. 종료 판정, 첫 로그까지의 지연(`first_file_s`, 120 s 초과면 대기열 의심), 재시도 횟수(`license_waits`), `license_error_patterns` 문구별 일치 횟수(`judge.license_pattern_hits`), 대기·획득 문구 설정의 패턴별 일치 여부(`judge.license_wait_pattern_matched`·`license_acquired_pattern_matched`, 설정 순서의 불리언 — 설정이 비면 빈 목록. 실행기 대기 분류와 같은 함수로 로그 파일마다 찾으므로 파일 경계를 넘는 일치는 세지 않는다), 실행기 대기 분류 조건 대조(`judge.license_wait_check`: `wait_phrase`·`output_steps`(binout 시간 단계 수)·`acquired_phrase`·`license_wait` — 분류는 시간 초과로 끝난 시도에만 적용된다), 설정 요약의 패턴 개수(`config.solver.lsdyna.license_wait_patterns.n`) | 라이선스 없는 상태로 `--only error --label no-license`를 한 번 돌린 뒤 `data\g3\work`(`--keep-workdir`)의 로그(`d3hsp`·`messag`·`mes####`·표준 출력 `mo_run.log`)를 직접 열어 오류로 끝나는지 대기열에서 기다리는지 본다. 대기형이면 대기 문구와 획득 문구(서버 이름·사용자명을 뺀 고정 부분)를 정규식으로 **사내 PC 설정 파일(`config\matobserver.yaml`)에만** `solver.lsdyna.license_wait_patterns`·`license_acquired_patterns`에 등록하고, 같은 명령을 다시 돌려 보고서의 `license_wait_pattern_matched`가 참이고 `license_wait_check.license_wait`가 참인지(라이선스가 있는 상태에서는 거짓인지) 확인한다. `license_wait_check`는 실행기와 같은 판정 함수(`license_wait_evidence` + binout 시간 단계 수)로 S-22 분류 조건을 대조한 값이다 | 보고서(불리언·횟수)만 게시. 문구 원문은 게시하지 않는다 |
| G3-17 direct joint 게이트(1.8) | `--joint-result`로 받은 결과 JSON(무잡음 가상 시험, 구성마다 1.8 기본 실행·`joint: on` 실행)에서 종류별 표 `elastic_joint_gate.kinds.<compressive·flexural>`: 두 실행(`off`·`on`)의 방법·E 출처·joint 사유·직접 E·joint E·카드 E·G3-14 참값 대비 E 오차·테이블(유효 범위) 최대 오차·J·평가 수·se_rel 최대·ρ_E 범위, 판정 값 g₀ = \|E_joint/E_d − 1\|(joint 켬 실행 안의 직접 E와 joint E)·부호(`direct_above_fe` — 직접 E가 FE 유효 강성보다 높은지)·`exceeds`(> 0.5%), 잡음 시드 기록 `noisy`(`--joint-noisy` — 개수·g 중앙·최대·0.5% 초과 수), 권고 `recommend_joint_on`. 실행 구분은 파일 이름이 아니라 결과의 `metadata.elastic.moduli.<k>.joint`(`enabled`·`reason` `config_off`·`config_on`)로 한다 | 가상 시험 곡선과 잡 4개(§8.2)는 사내 PC에서 돌리고 결과 JSON은 로컬에만 둔다. J/J(참값)는 도구가 계산하지 않는다 — 필요하면 참값 카드로 평가 1회를 따로 돌려 로컬 기록 | G3-17 `fail`이면 개발 측이 기본값 `on` 변경을 결정 기록·계약 §6에(사내 설정은 회신 전까지 그대로) |
| G3-18 압축 마찰 보정식(1.8) | `--elastic-friction`: 격자 점마다 β 식 = 0.7·ν·μ·D₀/h₀(계수는 설정 `engine.elastic_direct.friction_beta_coeff`), β_LS = k_app·h₀/(E·A₀) − 1, e_β = (1 + β_LS)/(1 + β 식) − 1, β 차 = β 식 − β_LS. 요약: ①′ 12점의 \|e_β\| 최대(기준 0.75%), ① 27점의 \|β 차\| 최대(기준 0.5%p)·초과 점 수, 재적합 계수 c*와 그 계수로 다시 낸 두 최대, 판정 `verdict`(§8.3) | box 1/8(②)·굽힘 L/h {10, 16, 32}(③)는 수집 도구 밖 — 같은 MAT_001 카드로 로컬 실행해 겉보기 강화를 기록(계약 G3-18 ②③) | §8.3 기록 규칙 |

### 8.1 (1.8) 회사 PC 실행 순서·업데이트 주의

저장소 clone 최상위에서 §2와 같은 순서로 돈다: `git pull` → `scripts\windows\dev_update.bat` → `scripts\windows\g3_collect.bat`(1.8 항목은 아래 옵션) → `scripts\windows\g3_pytest.bat`.

```
scripts\windows\g3_collect.bat --elastic-friction --joint-result data\g3\results\cmp_default.json --joint-result data\g3\results\cmp_joint_on.json --joint-result data\g3\results\bend_default.json --joint-result data\g3\results\bend_joint_on.json
```

- 1.7 항목(§3)과 함께 한 번에 돌려도 되고, 1.8 항목만 따로 돌려도 된다(`--only elastic_friction --elastic-friction` + `--joint-result …`). 결과 JSON 폴더(`data\g3\results` 등 — `data/`는 git 제외)는 실행 폴더(`data\g3\work` — 시작할 때 비운다) 밖에 둔다.
- G3-17은 결과 파일만 읽으므로 이 PC에 LS-DYNA 설정이 없어도 판정된다.

업데이트 주의(0.7.x → 0.8.0, [deploy.md §3.6](contracts/deploy.md)):

| 항목 | 내용 | 할 일 |
| --- | --- | --- |
| `dev_update.bat`가 `db migrate`를 실행 | 4단계에서 토큰 준비 뒤 `matobserver db migrate`(JobStore `user_version` 2 → 3, `artifacts.modulus_kind` 열 추가 — DB 옆에 백업 `.bak-vN`)를 돌리고 `doctor`로 넘어간다. 실패하면 코드 34(`FAILED: matobserver db migrate`) — 마이그레이션은 되돌려지고 DB는 그대로다 | 개발 서버(`matobserver start`)가 돌고 있으면 먼저 멈춘다. DB가 코드보다 새 버전이면(종료 코드 2) `.bak` 파일로 되돌리거나 더 새 브랜치로 바꾼다. 0.7.x로 되돌릴 때는 `user_version` 3 DB를 0.7.x가 열지 않으므로 백업을 쓴다 |
| 설정 YAML 키 중복은 로드 오류 | 0.8.0부터 설정 파일·환경변수 값의 YAML 매핑 키 중복(같은 섹션 두 번, 같은 잎 키 두 번 — `<<` 병합 키 제외)은 설정 로드 오류다. 0.7.x는 뒤 값이 조용히 앞 값을 덮었다 | `dev_update.bat`의 `doctor`·`g3_collect.bat`가 설정을 못 읽으면(종료 코드 34·2) 오류 메시지의 키를 찾아 중복을 지운다. 1.8 키(`engine.elastic_direct.joint` 등)·1.7 재현 키는 파일 끝에 섹션을 새로 덧붙이지 말고 기존 섹션(`engine:`·`testspec:`) 안에 넣는다 |

### 8.2 (1.8) G3-17 — 무잡음 LS-DYNA 가상 시험 두 실행

계약 G3-17(판정): 해석식 직접 E와 실솔버 FE 모델 유효 강성의 차가 굽힘에서 0.5%를 넘으면 테이블이 무너진다(O-53 설계 측정: E +1% → 굽힘 O-5 테이블 최대 8.8%). 그래서 무잡음 가상 시험에서 joint ±2%로 다시 맞춘 E와 직접 E의 차 g₀를 본다. 잡음 시드 하나로 판정하지 않는다 — G2 대리모델에서도 잡음 0.5%만으로 g > 0.5%인 시드가 굽힘 3/13·압축 3–7/13이다.

| # | 단계 | 기록 |
| --- | --- | --- |
| 1 | 참값 카드 = G3-14 재료(E 70 GPa, Swift 500 MPa·0.01·0.2 테이블)로 LS-DYNA를 1회 돌려 두 구성의 하중–변위 곡선을 **잡음 없이** 만든다(§7 2번 가상 시험과 같은 방식): (a) 압축 축대칭 원기둥 h₀/D₀ = 1(D 10 mm), 마찰 μ 0.15, (b) 굽힘 box L/h = 16(span 64 mm·h 4 mm, 크로스헤드·C = 0). 곡선을 만드는 레시피와 식별 잡의 레시피는 같게 한다(메시 크기만 다르게) | 곡선·레시피는 로컬에만 |
| 2 | 구성마다 같은 요청을 두 번 낸다: ① 1.8 기본 설정(`engine.elastic_direct.joint: off`), ② 서버 설정에 `engine.elastic_direct.joint: "on"`(기존 `engine:` → `elastic_direct:` 섹션 안 — §8.1 키 중복 주의)을 넣고 서버를 다시 띄운 뒤. 압축은 `friction: {mode: fixed, value: 0.15}`(μ 고정 — 마찰 보정 β 적용 경로), 굽힘은 기본 | 잡 4개 |
| 3 | 잡마다 `GET /v1/calibrations/{job_id}/result` 본문을 그대로 UTF-8 JSON 파일로 저장한다(PowerShell 5.1은 `Invoke-WebRequest -OutFile` — `>`·`Out-File` 기본값은 UTF-16이라 읽기는 하지만, `>>`로 덧붙인 파일은 인코딩이 섞여 거부된다) | 결과 JSON 4개(로컬) |
| 4 | (기록, 선택) 같은 두 구성에 잡음 0.5%를 더한 곡선(시드 1–5)으로 `joint: on` 잡을 돌려 결과를 저장 | 결과 JSON(로컬) |
| 5 | `g3_collect.bat --joint-result <3의 4개> [--joint-noisy <4의 파일>]` → 보고서 `elastic_joint_gate`와 판정 G3-17 | 보고서만 게시 |
| 6 | 서버 설정에서 `joint: "on"`을 지우고 다시 띄운다(게이트 결과 회신 전까지 기본 `off`) | — |

판정: 두 구성 모두 g₀ ≤ 0.5%면 `pass`(기본 `off` 유지), 하나라도 > 0.5%면 `fail` = `joint: on` 권고 — 개발 측이 설정 기본값을 `on`으로 바꾸는 결정 기록 1줄과 계약 §6 기본값 갱신(MINOR)을 한다. 보고서 표의 나머지(두 실행의 E·테이블 오차·평가 수, g₀ 부호, se_rel·ρ_E, 잡음 시드 g 분포)는 기록이다. 게이트 결과가 나기 전에는 G3 불통과다(계약 G3-17).

### 8.3 (1.8) G3-18 — 압축 마찰 보정식 대조와 기록 규칙

격자(`--elastic-friction`, 수집 도구가 돈다): MAT_001 E 70 GPa 축대칭 원기둥, h₀/D₀ ∈ {0.5, 1, 2} 마다 — ① 검증 범위 μ {0, 0.1, 0.2} × ν {0.30, 0.38, 0.45}(27점, 기록), ①′ 권장 μ 범위 밖 μ {0.3, 0.4} × ν {0.30, 0.49}(금속 대표 μ 0.3·ν 0.30, 고무류 대표 μ 0.4·ν 0.49, 교차 2쌍 — **12점, 판정**), μ 0·ν 0.49 기준(3점, 기록 — ν 0.49의 무마찰 FE 강성). ①′을 먼저 돌린다(라이선스·시간으로 끊겨도 판정 점이 먼저 남게).

| 판정(`verdict`) | 조건 | 기록 규칙 |
| --- | --- | --- |
| `keep` | ①′ 모든 점 \|e_β\| ≤ 0.75%(압축 카드 E 중앙 기준 — 보정식 오차는 시드와 무관한 계통 편향) | 1.8 규칙 유지(direct E + 경고 `ELASTIC_FRICTION_CORRECTED` `in_range = false`). 보정식 검증 범위(`in_range`)의 μ 상한을 넓힐지는 결정 기록에 1줄 |
| `refit` | ①′에 0.75% 초과 점이 있지만, **먼저** 계수를 ①·①′ 전체로 다시 맞춘 c* = Σ β_LS·x / Σ x²(x = ν·μ·D₀/h₀, μ > 0 점)로 ①′ 모든 점 ≤ 0.75%이고 ① 모든 점 \|β 식 − β_LS\| ≤ 0.5%p | `friction_beta_coeff`를 c*로 바꾸는 계수 조정(MINOR)을 결정 기록에 — 재적합 계수는 ① 격자 0.5%p도 함께 만족해야 채택 |
| `femu_redecide` | 재적합 계수로도 ①′ 0.75% 또는 ① 0.5%p를 만족하지 못함 | **「femu 전환 재결정」**으로 [decisions.md](decisions.md)에 올려 사용자 결정을 받는다: 측정 표(h₀/D₀·μ·ν·β 식·β_LS·e_β), 넘은 재료 종류(금속·고무류)와 μ 범위, 선택지(그 범위 압축을 `femu`로 자동 전환 / 경고 유지 / 보정식 교체). 결정 전까지는 1.8 규칙(direct E + 경고) 그대로 |
| `not_measured` | ①′ 점 가운데 측정되지 않은 점이 있음 | 판정 없음(G3-18 `fail`) — 다시 수집 |

- 순서: 계수 재적합이 먼저이고, 그래도 넘으면 femu 전환 재결정이다(계약 G3-18 — 0.75% 기준과 재적합 단계는 메인 해석).
- ①에서 \|β 식 − β_LS\| > 0.5%p인 점(`primary_over_limit` > 0)이 있으면 판정과 별도로 `friction_beta_coeff` 조정 또는 보정식 적용 범위(`in_range`) 조정을 결정 기록에 남긴다(계약 G3-18 ①).
- G3 통과 조건은 ①′ 표와 판정 기록이 있는 것이다 — 판정이 `refit`·`femu_redecide`여도 G3-18은 `pass`이고 G3를 막지 않는다.
- e_β = (1 + β_LS)/(1 + β 식) − 1은 LS-DYNA 겉보기 기울기 E·(1 + β_LS)를 식으로 보정한 직접 E의 상대 오차다. 작은 β에서 e_β ≈ β_LS − β 식이라 ①의 0.5%p와 같은 양을 보며, 0.75%는 범위 밖 점에만 쓰는 판정이다. 무마찰 FE 강성 차(μ 0 점의 k_ratio − 1)는 e_β에 그대로 들어간다(계약 식 그대로 — 기준 3점과 ①의 μ 0 점이 그 크기 확인용).
