schema_version: 1.8 · 상태: 초안(MINOR 1.8 — 계약 버전 값·패키지 0.8.0, DB 마이그레이션 1단계(`artifacts.modulus_kind`, user_version 3), 1.7 결과 재현 키 `engine.elastic_method: femu`·새 설정 키 안내(§3.6), 배포 절차 변경 없음) · 2026-12-02 · 2026-12-03 1.7 확정본(main `dc5ba33`, 12-03 개정·구현 해석 포함) 위로 재기준

# 배포·운영 계약 (Windows)

근거: 사용자 결정(2026-11-09) — Windows 배포는 PowerShell 설치 스크립트 방식. 사용자 결정(2026-11-30) — 운영 업데이트는 MatNexus 배포 방식처럼 **배치 파일 더블클릭**(`update.bat`)으로, 릴리스 패키지 zip 하나(본체 + 의존성 wheel 번들 + 스크립트)에서 네트워크 없이 설치(1.5). plan.md 「해석 실행 전략」(로컬 PC, API·워커 분리, 워커 1개), decisions.md(SQLite JobStore, 사내 배치 스크립트 래핑). 소유는 전부 Impl-Backend([module-boundaries.md §1](module-boundaries.md)).

사내 PC 조건(1.5 설계 전제): `github.com` 읽기 가능, push 불가, `api.github.com` 비인증 한도 초과(사내 NAT 공용 IP), PyPI 접근 불확실.

## 1. 설치 스크립트 `scripts/windows/install.ps1`

### 1.1 대상과 권한

| 항목 | 규칙 |
| --- | --- |
| OS | Windows 10(21H2+) / Windows 11, x64 |
| PowerShell | 5.1 이상(Windows PowerShell 또는 PowerShell 7). 미만이면 종료 코드 10 |
| 실행 | `powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 [옵션]` (실행 정책은 프로세스 범위만 우회, 시스템 정책 변경 안 함). (1.5) 배치 파일 `install.bat`·`update.bat`·`rollback.bat`이 같은 명령을 감싼다(§1.11·§1.12) |
| 관리자 권한 | **기본 불필요**: 설치 루트가 사용자 영역(`%LOCALAPPDATA%`), 작업 스케줄러 작업은 현재 사용자 「로그온 시」 트리거. 관리자 필요한 경우만: `-AtStartup`(부팅 시 실행·사용자 미로그온 실행), 설치 루트가 `Program Files` 등 보호 경로. 필요한데 권한이 없으면 종료 코드 20 |
| 네트워크 | (1.5) **패키지 zip(§1.9)으로 설치·업데이트하면 의존성 설치에 네트워크를 쓰지 않는다**(`pip install --no-index`). 네트워크는 패키지 zip을 받을 때만 `github.com`(최신 태그는 `releases/latest` 리다이렉트, 자산은 `releases/download/{tag}/` 직접 다운로드)으로 쓴다 — `api.github.com`은 쓰지 않음(1.4). 패키지 zip이 없을 때만 1.4 경로(wheel + PyPI, 또는 `-Wheel` + `-WheelDir` 오프라인) |

### 1.2 매개변수

| 매개변수 | 타입 | 기본 | 설명 |
| --- | --- | --- | --- |
| `-InstallRoot` | string | `%LOCALAPPDATA%\matobserver` | 설치 루트(§1.10) |
| `-DataRoot` | string | `<InstallRoot>\data` | 작업 폴더·레시피 저장소·DB 상위 |
| `-Python` | string | 자동 탐색(`py -0p`, `python`) | 사용할 python.exe 경로 |
| `-Tag` | string | 최신 정식 릴리스 | 설치할 릴리스 태그 `vX.Y.Z` (§3) |
| `-Repo` | string | 스크립트에 기록된 릴리스 저장소(`owner/name`) | GitHub 저장소 |
| `-GitHubTokenFile` | string | — | 토큰 파일(평문을 명령행에 두지 않음). 주어지면 `api.github.com` 조회를 먼저 시도하고 실패 시 직접 다운로드로 대체(비공개 저장소용) |
| `-Package` | string | — | (1.5) 릴리스 패키지 zip(§1.9) 또는 그것을 푼 폴더. 지정 시 다운로드 안 함, `-Tag` 무시, 의존성은 번들에서 `--no-index` |
| `-Wheel` | string | — | 로컬 wheel 경로(지정 시 다운로드 안 함, `-Tag` 무시). 번들 없는 1.4 경로 |
| `-WheelDir` | string | — | 오프라인 의존성 wheel 폴더(`pip --no-index --find-links`, `-Wheel`과 함께) |
| `-LsDynaBatchScript` | string | 대화형 질문 | 사내 배치 스크립트 경로 → `solver.lsdyna.script` |
| `-Ncpu` | int | 대화형 질문(기본 4) | → `solver.lsdyna.ncpu` |
| `-MatNexusUrl` | string | 대화형 질문(빈 값 허용) | → `matnexus.base_url` |
| `-MatNexusTokenFile` | string | 대화형 질문(빈 값 허용) | → `matnexus.token: "file:<경로>"` |
| `-Port` | int | 8040 | → `api.port` (호스트는 `127.0.0.1` 고정 기본) |
| `-NonInteractive` | switch | off | 질문 없이 매개변수·기본값만 사용. 필수값(`-LsDynaBatchScript`) 없으면 종료 코드 14 |
| `-NoSchedule` | switch | off | 작업 스케줄러 등록 생략(수동 `matobserver start`) |
| `-AtStartup` | switch | off | 부팅 시 트리거(관리자 필요) |
| `-Update` | switch | off | §1.4 |
| `-AllowMajor` | switch | off | `-Update`에서 MAJOR 변경 허용 |
| `-Reinstall` | switch | off | (1.5) `-Update`에서 설치된 버전과 같은 버전도 다시 설치(기본은 「이미 최신」으로 아무것도 하지 않고 0) |
| `-Rollback` | switch | off | (1.5) §1.12 — `app_prev`(직전 버전)로 되돌림 |
| `-Uninstall` | switch | off | §1.5 |
| `-PurgeData` | switch | off | `-Uninstall`과 함께만. 데이터 삭제(확인 질문, `-NonInteractive`면 `-Force` 필요) |
| `-Force` | switch | off | 확인 질문 생략, 업데이트·롤백 때 실행 중 잡 강제 정지 |

`-Update`·`-Rollback`·`-Uninstall`은 서로 배타(함께 주면 종료 코드 1).

### 1.3 설치 단계 (신규)

| # | 단계 | 규칙 | 실패 시 종료 코드 |
| --- | --- | --- | --- |
| 1 | 환경 확인 | PowerShell ≥5.1, OS, 권한 요구 판정 | 10 / 20 |
| 2 | Python 확인 | `-Python` 또는 자동 탐색, `sys.version_info ≥ (3, 11)`, 64비트, 지원 상한 이하. (1.5) 패키지 설치면 패키지의 `python_tags`(§1.9)에 있는 버전만 후보. **없거나 낮으면 설치 안내(python.org 링크·필요 버전) 출력 후 중단, 자동 설치 안 함** | 11 |
| 3 | 기존 설치 확인 | `<InstallRoot>\install.json`이 있으면 신규 설치 거부(`-Update` 안내) | 21 |
| 4 | 패키지 확보 | (1.5) 우선순위 `-Package` > `-Wheel` > 스크립트 폴더가 패키지(같은 폴더에 `BUILD_INFO.json`) > `-Tag`/최신 릴리스의 `matobserver_package.zip` > (그 릴리스에 zip 자산이 없을 때만) 1.4 wheel 경로. zip은 외부 `SHA256SUMS`(있으면)로 zip 해시를, 푼 뒤 내부 `SHA256SUMS`로 모든 파일을 검증. 불일치는 중단 | 13 |
| 5 | 배치·venv | 패키지면 `<InstallRoot>\app`에 복사하고 `<InstallRoot>\venv`를 만들어 `pip install --no-index --find-links app\wheels -r app\wheels\requirements-<python_tag>.txt` 후 본체 wheel `--no-index --no-deps`; `venv\deps.sha256`에 의존성 해시 기록(§1.10). 번들이 없으면 1.4 경로: venv + `pip install <wheel>`(인덱스 또는 `-WheelDir`). pip 최신화는 번들 경로에서 하지 않는다 | 12(venv) / 13(pip) |
| 6 | 설정 생성 | `<InstallRoot>\config\matobserver.yaml`: 대화형 질문은 4개뿐(배치 스크립트 경로, ncpu, MatNexus URL, MatNexus 토큰 파일). 나머지는 코드 기본값. 서비스·관리자 토큰을 생성해 `<InstallRoot>\secrets\{service,admin}.token`(현재 사용자만 읽기 ACL)에 쓰고 설정에는 SHA-256만(`auth.*`). 경로 키(`paths.*`, `recipes.store_dir`, `jobstore.sqlite_path`, `logging.dir`, `runtime.pid_dir`)는 절대 경로로 기록 | 14 |
| 7 | 폴더 생성 | `<DataRoot>\work`(`paths.work_dir`), `<DataRoot>\recipes`(`recipes.store_dir`), `<DataRoot>\db\jobstore.sqlite`(`jobstore.sqlite_path`, 상위 폴더만 생성, DB는 첫 실행이 만듦 → 이어서 `matobserver db migrate`), `<InstallRoot>\logs`, `<DataRoot>\run`(PID). 쓰기 시험 | 15 |
| 8 | 작업 등록 | `-NoSchedule`가 아니면 §1.6 두 작업 등록 후 시작 | 16 |
| 9 | 점검 | `matobserver doctor --config <설정>` 실행, 표 출력. FAIL 있으면 설치는 유지하고 종료 코드 17 | 17 |
| 10 | 기록 | `<InstallRoot>\install.json`: `{package_version, contract_schema_version, tag, installed_at, install_root, data_root, python, scheduled: bool, at_startup: bool}` + (1.5) `{layout: "app"\|"venv", python_tag, deps_sha256, previous_version, last_update}`(번들 없이 설치하면 `layout: "venv"`, 해당 없는 값은 null). (1.5) 패키지 설치면 런처(`update.bat`·`update.ps1`·`rollback.bat`·`rollback.ps1`·`install.ps1`)를 `app`에서 설치 루트로 복사 | — |

환경변수 `MATOBSERVER_CONFIG`를 사용자 범위에 설정한다(CLI가 기본으로 찾게).

### 1.4 `-Update`

(1.5) 업데이트는 `update.bat`(§1.11)이 패키지를 확보한 뒤 **새 패키지의 `install.ps1 -Update -Package <폴더>`**를 실행한다(업데이트 로직은 항상 새 버전 것). `install.ps1 -Update`를 직접 실행해도 같다.

| # | 단계 | 실패 시 |
| --- | --- | --- |
| 1 | `install.json` 읽기 | 21 |
| 2 | 패키지 확보(§1.3 4단계와 같은 우선순위·검증) | 13 |
| 3 | 버전 비교(§3.3). 하향이면 중단, MAJOR 상향이면 `-AllowMajor` 없을 때 중단. **같은 버전이면 「이미 최신」을 출력하고 아무것도 바꾸지 않고 0**(`-Reinstall`이면 진행) | 22 / 0 |
| 4 | Python 태그: venv Python의 `cpXY`가 패키지 `python_tags`에 없으면 중단(지원 버전 안내) | 11 |
| 5 | 사전 상태 기록: `status --json`(서버·워커 실행 여부·모드), `doctor --json`의 FAIL 항목 ID | — |
| 6 | 정지: 작업 스케줄러 작업 비활성화 → `matobserver stop`(실행 중 잡이 있으면 경고하고 `-Force` 없으면 중단, 작업 재활성화) | 23 |
| 7 | 백업: `<InstallRoot>\backups\<yyyyMMdd-HHmmss>-<이전버전>\`에 DB(`jobstore.sqlite`·`-wal`·`-shm`), `config\matobserver.yaml`, `config\plugins.d\`, `install.json`. 최근 5개만 유지(오래된 것부터 삭제) | 15 |
| 8 | 교체: 기존 `app_prev` 삭제 → `app` → `app_prev` → 새 패키지 → `app`. 번들 없는 업데이트(`-Wheel`)는 `app`만 `app_prev`로 옮긴다 | 자동 롤백, 24 |
| 9 | venv 동기화(§1.10): 의존성 해시가 같으면 본체 wheel만 `--no-index --no-deps --force-reinstall`, 다르면(또는 `deps.sha256` 없음) `venv` → `venv.bak` 후 새 venv에 번들 설치 | 자동 롤백, 24 |
| 10 | `matobserver db migrate --no-backup`(7에서 백업함, §3.4) | 자동 롤백, 18 |
| 11 | 플러그인 레지스트리 `config\plugins.d`를 새 버전 것으로 교체(이전 것은 `plugins.d.bak`) | — |
| 12 | 재시작: 예약 작업이면 재활성화·시작, 사전 상태가 process 모드 실행이면 `matobserver start --mode process`. 사전에 서버가 실행 중이었으면 `GET /v1/health` 200을 60초 안에 확인 | 자동 롤백, 24 |
| 13 | `doctor`: **사전 상태에 없던 FAIL**이 생기면 실패(사전부터 있던 FAIL — 예: 배치 스크립트 미설정 — 은 업데이트 실패로 보지 않고 17) | 자동 롤백, 24 / 17 |
| 14 | 기록·정리: `install.json`(`package_version`, `previous_version`, `deps_sha256`, `last_update: {from, to, at, backup_dir}`), 런처를 `app`에서 설치 루트로 복사, `venv.bak`·다운로드 폴더 삭제 | — |
| 15 | 결과 요약 표 출력: 이전 → 새 버전, 단계별 결과(OK/SKIP/FAIL), 백업 위치, doctor 요약, 되돌리는 방법(`rollback.bat`) | — |

**자동 롤백**(8–13단계 실패): 정지 → `app`·`app_prev` 원위치 → venv 복원(`venv.bak`이 있으면 되돌리고, 없으면 원래 `app`의 본체 wheel 재설치) → DB·설정·`plugins.d`를 7단계 백업에서 복원 → 사전 상태대로 재시작 → 원래 실패 코드(18 또는 24)로 종료. 롤백 자체가 실패하면 남은 조치를 출력하고 25.

**보존**: 설정 파일, 토큰, 레시피 저장소, DB(마이그레이션만), 작업 폴더·artifact. 설정은 덮어쓰지 않는다. 새 버전에서 추가된 키는 코드 기본값이 적용되며 doctor가 `INFO`로 알린다. **데이터 폴더(`DataRoot`)는 옮기거나 지우지 않는다**(DB 파일 복원은 자동 롤백과 §1.12 6단계에서만).

시험용 고장 주입: 환경변수 `MATOBSERVER_UPDATE_FAIL_AT` = `venv` \| `migrate` \| `health`이면 그 단계를 실패로 처리한다(CI 스모크의 자동 롤백 검증용, 운영에서 쓰지 않음).

### 1.5 `-Uninstall`

작업 스케줄러 작업 해제 → 프로세스 정지 → `venv`·(1.5) `app`·`app_prev`·`install.json`·사용자 환경변수 제거. **데이터(`DataRoot`)·설정·토큰·로그·(1.5) 백업은 기본 보존**하고 경로를 출력한다. `-PurgeData`면 확인 후 `InstallRoot`·`DataRoot` 전체 삭제. 일부 실패 시 남은 항목을 출력하고 코드 19.

### 1.6 작업 스케줄러 등록

| 작업 이름 | 명령 | 트리거 | 설정 |
| --- | --- | --- | --- |
| `matobserver-server` | `<venv>\Scripts\matobserver.exe serve --config <설정>` | 현재 사용자 로그온 시(기본) / 부팅 시(`-AtStartup`, SYSTEM이 아닌 설치 사용자 계정, 관리자) | 재시작: 실패 시 1분 간격 최대 3회, 실행 시간 제한 없음, 배터리 조건 해제, 중복 실행 금지(`IgnoreNew`) |
| `matobserver-worker` | `<venv>\Scripts\matobserver.exe worker --config <설정>` | 같음 | 같음 |

작업 폴더(Task path)는 `\matobserver\`. 콘솔 창 없이 실행(`pythonw` 대신 작업 「숨김」 설정 + 로그 파일 출력). venv 경로는 업데이트·롤백에도 바뀌지 않으므로 작업을 다시 등록하지 않는다(1.5).

### 1.7 종료 코드

`install.ps1`, (1.5) `update.ps1`·`update.bat`, `rollback.ps1`·`rollback.bat` 공통.

| 코드 | 의미 |
| --- | --- |
| 0 | 성공(doctor FAIL 없음; WARN은 성공). (1.5) 업데이트에서 「이미 최신」도 0 |
| 10 | PowerShell·OS 요구 미충족 |
| 11 | Python 없음, 3.11 미만, 지원 상한(기본 3.13, `MATOBSERVER_PYTHON_MAX`) 초과, (1.5) 또는 패키지 번들에 그 Python용 wheel 없음 |
| 12 | venv 생성 실패 |
| 13 | 다운로드·해시 검증·pip 설치 실패. (1.5) `update.bat`이 패키지를 받지도 찾지도 못함(안내 출력) |
| 14 | 설정 생성 실패, 비대화형 필수값 누락 |
| 15 | 폴더 생성·쓰기 권한 실패, (1.5) 업데이트·롤백 전 백업 실패(아무것도 바꾸지 않음) |
| 16 | 작업 스케줄러 등록 실패 |
| 17 | 설치·업데이트 완료, doctor FAIL 있음(업데이트는 사전부터 있던 FAIL만) |
| 18 | 업데이트 중 마이그레이션 실패(자동 롤백 완료) |
| 19 | 제거 일부 실패 |
| 20 | 관리자 권한 필요 |
| 21 | 설치 상태 불일치(신규인데 기존 설치 있음 / 업데이트·롤백인데 설치 없음 / (1.5) 롤백인데 `app_prev` 없음) |
| 22 | 버전 규칙 위반(하향, MAJOR 미허용) |
| 23 | 실행 중 잡 때문에 중단 |
| 24 | (1.5) 업데이트 실패(교체·venv·재시작·새 doctor FAIL), 자동 롤백 완료 |
| 25 | (1.5) 업데이트 또는 롤백 실패, 자동 복구도 실패 — 출력된 남은 조치 필요 |
| 1 | 기타 오류 |

### 1.8 로그

설치 로그: `<InstallRoot>\logs\install-<yyyyMMdd-HHmmss>.log`(`Start-Transcript`, 토큰 값 기록 금지). (1.5) 업데이트·롤백도 같은 폴더의 `update-<…>.log`·`rollback-<…>.log`. 서버·워커 로그: `logging.dir`(기본 `<InstallRoot>\logs`)의 `server.log`, `worker.log`, 크기 회전 `logging.max_bytes`(10 MiB)·`logging.backups`(5).

### 1.9 릴리스 패키지 `matobserver_package.zip` (1.5)

릴리스마다 하나. 폐쇄망·PyPI 불가 PC는 이 파일 하나만 반입하면 설치·업데이트할 수 있다.

| zip 안 경로 | 내용 |
| --- | --- |
| `matobserver-X.Y.Z-py3-none-any.whl` | 본체 |
| `wheels\*.whl` | Windows x64 의존성 wheel. 지원 Python **cp311·cp312·cp313** 각각의 바이너리 wheel과 공통 순수 wheel(같은 파일은 한 번만) |
| `wheels\requirements-cp311.txt` 등 | Python 태그별 의존성 고정 목록: 첫 줄 `# python cp3XX`, 이어서 `name==version`(정규화 이름 오름차순, 본체 제외). **의존성 해시의 원본**(§1.10) |
| `install.ps1`, `update.ps1`, `rollback.ps1` | 스크립트(§1, §1.11, §1.12) |
| `install.bat`, `update.bat`, `rollback.bat` | 더블클릭용 래퍼(파일·출력 문구 ASCII 영어만 — 콘솔 cp949 대응, CRLF, `activate.bat` 미사용. 한글 안내는 PowerShell 스크립트가 출력) |
| `BUILD_INFO.json` | `{package_version, contract_schema_version, tag, python_tags: ["cp311", "cp312", "cp313"], commit, built_at}` |
| `SHA256SUMS` | zip 안 다른 모든 파일의 SHA-256. 형식 `<64 hex>  <상대경로>`(구분자 `/`) |

- 지원 Python 태그 = install.ps1 지원 범위(3.11–3.13). 범위를 바꾸면 둘을 같이 바꾼다.
- 생성: `scripts/windows/build_package.ps1`(릴리스 워크플로의 **Windows 러너**, CI 스모크는 cp312만)에서 각 지원 Python 인터프리터로 `python -m pip download <본체 wheel> --dest wheels --only-binary :all: --platform win_amd64 --python-version 3.X --implementation cp`(환경 마커가 Windows·해당 버전으로 평가되게 그 버전 인터프리터로 실행). 바이너리 wheel이 없는 의존성이 있으면 릴리스 실패. 이어 각 Python으로 빈 venv에 `--no-index` 설치·`import matobserver` 검증.
- 크기: 의존성(lasso-python → h5py·pandas·scikit-learn·plotly, scipy, gmsh 등) 때문에 수백 MB.

### 1.10 설치 폴더 구조 (1.5)

```
<InstallRoot>                 기본 %LOCALAPPDATA%\matobserver
  app\                        현재 버전 — 패키지 zip을 푼 것(본체·wheels·스크립트·BUILD_INFO.json)
  app_prev\                   직전 버전(롤백용, 1개)
  venv\                       가상환경. venv\deps.sha256 = 의존성 해시. 해시가 바뀔 때만 재생성
  config\  secrets\  logs\    배포가 덮어쓰지 않음(plugins.d만 버전에 맞춰 교체, 이전 것은 plugins.d.bak)
  backups\<시각>-<버전>\      업데이트·롤백 직전 백업(DB·설정), 최근 5개
  install.json
  update.bat  update.ps1  rollback.bat  rollback.ps1  install.ps1     런처(설치·업데이트 때 app에서 복사)
<DataRoot>                    기본 <InstallRoot>\data — work·recipes·db·run. 배포가 옮기거나 지우지 않음
```

- **의존성 해시** = venv Python 태그의 `wheels\requirements-<태그>.txt` 파일 바이트의 SHA-256(소문자 hex). 첫 줄에 Python 태그가 있으므로 Python 마이너 버전이 바뀌어도 해시가 바뀐다. 재생성용 기반 Python은 `venv\pyvenv.cfg`의 `home`(없거나 실행 불가면 §1.3 2단계 탐색).
- 1.4 레이아웃(`app` 없음)에서 패키지로 처음 업데이트하면 `app`이 생기고 `app_prev`는 없다(그 업데이트는 `rollback.bat`으로 되돌릴 수 없고, 자동 롤백은 `venv.bak`·백업으로 한다).

### 1.11 `update.bat` / `update.ps1` (1.5)

더블클릭 한 번으로 업데이트한다. 설치 루트(런처)와 패키지 zip 안에 같은 파일이 있다.

`update.bat`: `powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0update.ps1" %*` 실행 → 종료 코드 그대로 반환. 환경변수 `MATOBSERVER_NO_PAUSE=1`이 아니면 끝에 `pause`(결과를 읽을 수 있게).

`update.ps1` 매개변수: `-InstallRoot`(기본: 스크립트 폴더에 `install.json`이 있으면 그 폴더, 아니면 `%LOCALAPPDATA%\matobserver`), `-Package`, `-Tag`, `-Repo`, `-Offline`(다운로드 시도 안 함), `-Force`, `-AllowMajor`, `-Reinstall`.

| # | 단계 | 실패 시 |
| --- | --- | --- |
| 1 | 설치 확인(`install.json`) | 21 |
| 2 | 패키지 확보: `-Package` > 스크립트 폴더가 패키지(같은 폴더에 `BUILD_INFO.json`, zip을 풀어 그 안의 `update.bat`을 실행한 경우) > `github.com` 다운로드(`-Offline` 아니면): 최신 태그를 리다이렉트로 확인해 설치된 버전과 같으면 받지 않고 「이미 최신」 0(`-Reinstall` 제외), 다르면 `releases/download/{tag}/matobserver_package.zip`·`SHA256SUMS`를 `<InstallRoot>\download\`에 받아 zip 해시 검증 > 다운로드 실패 시 **스크립트와 같은 폴더의 `matobserver_package*.zip`**(가장 최근 수정본, 사용 사실 출력) > 모두 없으면 안내(릴리스 페이지 URL, zip을 `update.bat` 옆에 두고 다시 더블클릭) | 13 |
| 3 | zip이면 `<InstallRoot>\download\package\`에 풀고 내부 `SHA256SUMS`로 모든 파일 검증(목록에 없는 파일·없는 파일·해시 불일치 모두 실패) | 13 |
| 4 | **새 패키지의** `install.ps1 -Update -Package <푼 폴더> -InstallRoot <…> -NonInteractive`(+ `-Force`·`-AllowMajor`·`-Reinstall` 전달)를 자식 PowerShell로 실행 — §1.4 1–15단계(서비스 중지 → 백업 → 설치 → `_prev` 보관 → db migrate → 재시작 → doctor → 결과 요약, 실패 시 자동 롤백) | 자식 코드 |
| 5 | `<InstallRoot>\download\` 정리, 종료 코드 의미 한 줄 출력 | — |

### 1.12 `rollback.bat` / `rollback.ps1` / `install.ps1 -Rollback` (1.5)

`rollback.bat` → `rollback.ps1` → 설치 루트의 `install.ps1 -Rollback`(자식 PowerShell). `pause` 규칙은 `update.bat`과 같다.

| # | 단계 | 실패 시 |
| --- | --- | --- |
| 1 | `install.json` 읽기, `app_prev` 존재 확인 | 21 |
| 2 | 정지(§1.4 6단계와 같음) | 23 |
| 3 | 백업(§1.4 7단계와 같음, 롤백 직전 상태) | 15 |
| 4 | `app` ↔ `app_prev` 교환(임시 이름 경유) | 25 |
| 5 | venv 동기화(§1.10, 되돌린 `app` 기준) | 25 |
| 6 | `db migrate --no-backup`: 0이면 계속. 2(DB가 되돌린 코드보다 새 버전)면 `install.json`의 `last_update.backup_dir` DB로 복원 후 다시 migrate — 그 사이 생긴 잡 기록은 3단계 백업에만 남는다고 출력 | 18 |
| 7 | `plugins.d`를 되돌린 버전 것으로 교체 | — |
| 8 | 재시작·doctor·`install.json` 갱신(`package_version` = 되돌린 버전, `previous_version` = 교환된 버전) → 결과 요약 | 17 |

설정 파일은 되돌리지 않는다(MINOR 설정 키는 추가만 — 이전 코드는 새 키를 D01 WARN으로 알린다). 롤백을 다시 실행하면 앞 버전으로 되돌아간다(교환). 4–6단계 실패 시 가능한 범위에서 원위치하고 25.

### 1.13 개발 clone 업데이트 `scripts/windows/dev_update.bat` (1.5)

개발 PC의 저장소 clone(운영 설치가 아님)을 최신으로 맞춘다. 스크립트가 저장소 루트(`%~dp0..\..`)로 이동해 실행한다. 저장소 최상위 `update.bat`은 사용자 로컬 사본 자리로 `.gitignore`에 둔다(저장소에 두지 않음). 사내 PC 실측(2026-11-30): `.venv`가 없어 `activate.bat` 호출이 실패한 사례 → 아래 규칙.

| # | 단계(출력 표기) | 실패 시 코드 |
| --- | --- | --- |
| 1 | `[1/4]` `git pull --ff-only` | 31 |
| 2 | `[2/4]` `.venv\Scripts\python.exe`가 없으면 `py -3.12` → `py -3.13` → `py -3.11` 순으로 `-m venv .venv`. 모두 실패하면 `py -0p` 목록을 출력하고 실패 | 32 |
| 3 | `[3/4]` `".venv\Scripts\python.exe" -m pip install -q --upgrade pip` → `-m pip install -q -e .[dev]`. 실패 시 「PyPI 접근 차단 가능 — `matobserver_package.zip` 오프라인 설치 사용」 안내 | 33 |
| 4 | `[4/4]` `MATOBSERVER_CONFIG=<저장소>\config\matobserver.yaml`(이 창에서만, 파일이 없으면 `config\matobserver.example.yaml` 복사 안내) → `auth.service_tokens`·`admin_tokens`가 비어 있으면 `matobserver token new --if-missing`으로 `%USERPROFILE%\.matobserver\`에 서비스·관리자 토큰을 만들고 해시를 위 설정 파일에 추가(1.5 보완, 사내 실측 D01 FAIL 대응) → (1.8) `".venv\Scripts\matobserver.exe" db migrate --config <위 파일>`(§2.3 — 마이그레이션할 것이 있으면 DB 옆에 백업 `<DB 파일>.bak-v<이전 user_version>`을 남긴다: 0.7.x DB면 `.bak-v2`. 할 것이 없으면 그대로 성공) → `".venv\Scripts\matobserver.exe" doctor --config <위 파일>`: 종료 코드 0·1(WARN)은 성공 | 34(설정 없음·토큰 생성 실패·(1.8) `db migrate` 실패(DB가 코드보다 새 버전이면 종료 2 — 안내에 `.bak` 복원·브랜치 전환)·doctor 2·3) |

- `activate.bat`을 쓰지 않는다 — `.venv\Scripts\python.exe`·`matobserver.exe`를 직접 호출한다.
- 콘솔 코드 페이지(cp949) 문제를 피하려고 **파일은 ASCII, 출력 문구는 영어 ASCII만**(운영용 `.bat`도 같은 원칙, §1.9).
- 끝에 `DONE` 또는 `FAILED`(원인·조치 안내)를 출력하고 `pause`(`MATOBSERVER_NO_PAUSE=1`이면 생략), 종료 코드 0 성공. 실행 중인 개발 서버가 `.venv`의 실행 파일을 잡고 있으면 3단계가 실패할 수 있다(안내에 `matobserver stop` 포함).

## 2. CLI 운영 명령

공통: `--config <경로>`(기본 `MATOBSERVER_CONFIG` → `./config/matobserver.yaml`), `--json`(기계용 출력, 표 대신 JSON 하나). 기존 `serve`, `worker`, `recipe ...`(recipe.md §6)는 그대로.

### 2.1 `matobserver start|stop|status`

| 명령 | 옵션 | 동작 |
| --- | --- | --- |
| `start` | `--service server\|worker\|all`(기본 all), `--mode auto\|scheduler\|process`(기본 auto) | `auto`: 작업 스케줄러 작업(`\matobserver\matobserver-*`)이 있으면 실행 요청, 없으면 분리 프로세스로 실행(stdout/stderr → 로그). 이미 실행 중이면 그대로 두고 0 |
| `stop` | `--service`, `--timeout <s>`(기본 30), `--force` | 스케줄러 작업 종료 또는 PID 프로세스 종료(먼저 정상 종료 요청, 시간 초과 시 강제). 워커가 잡 실행 중이면 경고하고 `--force` 없으면 중단(종료 코드 4). 강제 정지된 잡은 다음 워커 기동 시 `failed`(`WORKER_LOST`, api.md §5) |
| `status` | — | 아래 항목 출력 |

PID 파일: `runtime.pid_dir`(기본 `<paths.data_dir>/run`)의 `server.pid`, `worker.pid` — 내용 `{"pid", "started_at", "version", "mode"}`(JSON). 존재하지만 프로세스가 없으면 stale로 보고하고 다음 `start`에서 지운다.

`status` 출력 항목:

| 항목 | 출처 |
| --- | --- |
| `version`, `contract_schema_version` | 패키지 |
| `config_path` | 해석된 설정 경로 |
| `server.url` | `http://{api.host}:{api.port}` |
| `server.state` | `running` \| `stopped` \| `stale_pid` \| `unknown`, `pid`, `mode`(scheduler\|process) |
| `server.health` | `GET /v1/health` 결과(`ok` \| `unreachable` \| HTTP 코드), 응답의 `version`·`schema_version` |
| `worker.state` | `running` \| `stopped` \| `stale_pid`, `pid`, `last_heartbeat_age_s`(JobStore 하트비트, `worker.heartbeat_s` 주기) |
| `queue.queued`, `queue.running_job_id` | JobStore |
| `recipes.active` | active 레시피 수 |

`status` 종료 코드: 0 서버·워커 모두 정상, 3 일부만 정상, 4 모두 정지, 1 설정 오류.

### 2.2 `matobserver doctor`

항목별 상태 `OK` \| `WARN` \| `FAIL` \| `SKIP` \| `INFO`. 사람용 표(ID, 항목, 상태, 상세) + `--json`:

```json
{"version": "0.8.0", "contract_schema_version": "1.8", "config_path": "C:\\...\\matobserver.yaml",
 "summary": {"ok": 10, "warn": 1, "fail": 0, "skip": 1},
 "checks": [{"id": "D03", "name": "lsdyna_version", "status": "WARN", "detail": "버전 문자열 미확인", "data": {}}]}
```

| ID | 항목 | OK | WARN | FAIL |
| --- | --- | --- | --- | --- |
| D01 | 설정 로드·필수 키 | 로드 성공, 필수 키(`paths.work_dir`, `recipes.store_dir`, `jobstore.sqlite_path`, `solver.lsdyna.script`, `auth.service_tokens`, `auth.admin_tokens`) 존재·타입 일치 | 알 수 없는 키, 1.0 별칭 키 사용, 새 버전 추가 키가 기본값(INFO) | 로드 실패, 필수 키 누락 |
| D02 | Python·패키지 | Python ≥3.11, 패키지 import, 버전 일치(`install.json`) | 버전 불일치 | Python 미달 |
| D03 | 배치 스크립트 | `solver.lsdyna.script` 존재·실행 가능(확장자 .bat/.cmd/.ps1/.exe, 읽기 권한) | — | 없음·실행 불가 |
| D04 | LS-DYNA 버전 | **해석 실행 없이** `solver.lsdyna.executable`(선택)의 파일 버전 정보 또는 `solver.lsdyna.version_command`(선택, 예: 배치 스크립트의 버전 출력 모드, 시간 상한 `doctor.command_timeout_s`)에서 `solver.lsdyna.version_pattern` 추출 | 둘 다 미설정 또는 추출 실패(정보 「첫 해석 d3hsp에서 기록」) | — |
| D05 | 폴더 권한·공간 | `paths.work_dir`, `recipes.store_dir`, `jobstore` 폴더, `logging.dir`, `runtime.pid_dir` 쓰기·삭제 시험 성공, 여유 ≥ `doctor.min_free_bytes`(10 GiB) | 여유 부족 | 쓰기 불가 |
| D06 | DB | 열기·`PRAGMA integrity_check` ok, `user_version` = 코드 기대값 | 마이그레이션 필요(`matobserver db migrate` 안내) | 열기 실패, DB가 코드보다 새 버전 |
| D07 | 레지스트리 | `registry.paths` 로드, 모든 enabled 플러그인 import·인터페이스 검사 | disabled 항목 존재 | 로드 실패 |
| D08 | gmsh | `import gmsh` 성공, 버전 | — | import 실패 |
| D09 | MatNexus | `matnexus.base_url` 설정 시 `GET {base_url}{matnexus.probe_path}` 200(토큰 유효) | 응답 지연 > `matnexus.timeout_s`의 절반 | 연결 실패, 401/403 (미설정이면 SKIP) |
| D10 | 포트 | 서버 미실행이면 `api.host:api.port` 바인드 가능, 실행 중이면 그 포트를 matobserver 서버가 점유(헬스 응답) | — | 다른 프로세스가 점유 |
| D11 | 토큰 파일 | `secrets` 토큰 파일 ACL이 현재 사용자 전용 | 다른 사용자 읽기 가능 | — |

`doctor` 종료 코드: 0 FAIL·WARN 없음, 1 WARN 있음(FAIL 없음), 2 FAIL 있음, 3 설정 자체 로드 불가.

### 2.3 `matobserver db migrate`

JobStore 스키마 버전은 SQLite `PRAGMA user_version`(정수). 마이그레이션은 앞으로만, 트랜잭션 단위, 시작 전 백업 파일 생성(`--no-backup`로 생략 가능). DB가 코드보다 새 버전이면 거부(종료 코드 2). 종료 코드 0 성공(변경 없음 포함), 1 실패(롤백).

### 2.4 비밀값 참조

설정 값에 `env:VAR`(1.0) 외에 `file:<경로>`(1.3)를 허용한다: 파일 첫 줄(앞뒤 공백 제거)을 값으로 쓴다. 파일이 없으면 설정 로드 실패(D01 FAIL).

### 2.5 `matobserver token new` (1.5 보완)

API 토큰을 만든다. `--name <이름>`(기본 service, `--admin`이면 admin), `--admin`(관리자 토큰), `--out <파일>`(기본 `%USERPROFILE%\.matobserver\<이름>.token`), `--force`(기존 파일 덮어쓰기), `--if-missing`(설정에 해당 등급 토큰이 이미 있으면 아무것도 하지 않고 0), `--config <파일>`(지정 시에만 `auth.service_tokens`/`admin_tokens`에 `{name, sha256}` 항목을 줄 단위로 삽입 — 주석·순서·줄끝 보존, 삽입할 수 없으면 원문을 그대로 두고 항목을 출력), `--json`.

- 평문 토큰은 토큰 파일에만 쓴다. 표준 출력·로그에 평문을 내지 않는다. 해시는 `sha256(token.strip())` 소문자 hex(api.md §2와 같음).
- 종료 코드 0 성공(`--if-missing`으로 건너뜀 포함), 1 실패(파일 존재·쓰기 실패·설정 삽입 실패).

## 3. 버전·릴리스

### 3.1 패키지 버전과 계약 버전

| 항목 | 규칙 |
| --- | --- |
| 패키지 버전 | SemVer `X.Y.Z` (`matobserver.__version__`, `pyproject.toml`) |
| 계약 버전 | `matobserver.CONTRACT_SCHEMA_VERSION = "1.8"` (이 문서 묶음의 schema_version; 1.3 → 1.4는 2차 압축 개정, 1.4 → 1.5는 배포 개정, 1.5 → 1.6은 압축 정렬·정칙화 개정, 1.6 → 1.7은 실솔버·실데이터 대비 개정, 1.7 → 1.8은 탄성 직접 산정 개정이며 모두 패키지 MINOR 상승 대상 — 예: 0.4.x → 0.5.0, 0.5.x → 0.6.0, 0.6.x → 0.7.0, 0.7.x → **0.8.0**). `/v1/health`의 `schema_version`, `matobserver --version`, 결과 `schema_version`이 이 값 |
| 관계 | 계약 MINOR 상승 → 패키지 MINOR 이상 상승. 계약 MAJOR 상승 → 패키지 MAJOR 상승. 패키지 PATCH는 계약을 바꾸지 않는다. 0.x 동안에도 이 규칙을 따른다 |
| 표기 | 릴리스 노트 머리에 「contract schema_version X.Y」 명시(릴리스 워크플로가 `CONTRACT_SCHEMA_VERSION`에서 읽음) |

### 3.2 릴리스 태그

- 정식: `vX.Y.Z`. 사전 릴리스: `vX.Y.Z-rc.N`(설치 스크립트 「최신」 선택에서 제외, `-Tag`로만).
- 릴리스 자산: (1.5) **`matobserver_package.zip`**(§1.9), `matobserver-X.Y.Z-py3-none-any.whl`, sdist `matobserver-X.Y.Z.tar.gz`, `install.ps1`, `SHA256SUMS`(앞의 네 파일 해시). 태그는 불변(재태깅 금지).
- `SHA256SUMS` 형식: 줄마다 `<64 hex>  <파일 이름>`(파서 `^([0-9a-fA-F]{64})\s+\*?(.+)$`).

### 3.3 업데이트 호환 규칙

| 변경 | 허용 | 처리 |
| --- | --- | --- |
| PATCH·MINOR 상향 | 예 | 설정·토큰·레시피·DB·작업 폴더 보존, DB 전진 마이그레이션 |
| 같은 버전 | (1.5) `-Reinstall`일 때만 재설치 | 기본은 「이미 최신」 — 아무것도 바꾸지 않고 0 |
| MAJOR 상향 | `-AllowMajor`일 때만 | 같음 + 릴리스 노트의 수동 조치 확인 안내 |
| 하향(다운그레이드) | 아니오 | 중단(코드 22). DB `user_version`이 높으면 이전 코드가 못 연다(D06 FAIL). 직전 버전으로 되돌리기는 `rollback.bat`(§1.12)만 — 백업 DB로 복원 |

- 저장된 결과는 생성 당시 `schema_version` 그대로 반환한다(api.md §9). 레시피는 불변이므로 업데이트 후에도 같은 `content_hash`.
- 설정 키는 MINOR에서 추가만 한다. 이름이 바뀌면 이전 키를 별칭으로 계속 읽는다(예: 1.1 `engine.stages.*`).

### 3.4 DB 백업

`-Update`·`-Rollback`은 §1.4 7단계 백업을 만든 뒤 `db migrate --no-backup`을 부른다. 수동 `matobserver db migrate`는 §2.3대로 자체 백업을 만든다.

### 3.5 (1.7) 업데이트 시 설정과 1.6 결과 재현

**DB 마이그레이션 불필요**: 1.7의 새 이력 필드(`stage_phase`·`run_detail`, api.md §4.11)는 history 행의 JSON 칸(`item_json`, TEXT)에, 새 결과 필드(result.md §4.1·§4.8)는 잡 행의 `result_json`(TEXT)에 들어간다. 열 추가가 없으므로 `user_version`은 1.6과 같고 `db migrate`는 할 일이 없다. 저장된 1.6 이력·결과는 그대로 읽힌다(새 필드는 null·`{}`).

**새 설정 키**(module-boundaries.md §6 「(1.7)」)는 설정 파일에 없으면 기본값으로 채워진다(파일 수정 불필요). 운영자가 볼 키:

| 키 | 기본 | 뜻 |
| --- | --- | --- |
| `matnexus.source_fetch` | `auto` | MatNexus `/curve`가 축약(행 수 > 5000)인 run은 원본 파일 `/source`를 받아 쓴다(api.md §4.5.2). 같은 `matnexus.base_url`·`matnexus.token`을 쓰며 새 권한은 필요 없다. `off` = 1.6 동작 |
| `matnexus.source_max_bytes` · `source_max_points` · `source_timeout_s` · `source_match_rel_tol` | 52428800 · 200000 · 120 · 1e-6 | 원본 파일 크기·행 수 상한, 받기 시간 상한, 열 대조 허용 |
| `api.inline_max_points` | 200000 | inline run 채널당 점 수 상한(초과 400 — 1.6은 상한 없음) |
| `alignment.output_elastic_min_steps` | 20 | 해석 출력 간격 `region` 규칙의 탄성 구간 최소 출력 스텝 n_e(testspec.md §5.3, 적용값 = max(설정값, 4·`alignment.toe_fit_min_points`) — 12-03 메인 결정, 1.7 초안 12). G3-15 실측(스텝 수·평가 시간) 뒤 조정 |
| `solver.lsdyna.license_wait_patterns` · `license_acquired_patterns` | `[]` · `[]` | G3-16에서 사내 LS-DYNA 로그 문구를 확인한 뒤 **사내 PC 설정 파일에만** 채운다(문구 원문을 저장소에 올리지 않음) |

**1.6 결과 재현**: 1.7 기본값은 1.6과 다른 수치·종료 규칙을 켠다. 1.6과 같은 결과가 필요하면 아래 8개를 **모두** 준다(하나라도 빠지면 그 규칙만큼 달라진다). `config_hash`·`input_hash`는 1.6과 다르다(키가 늘었으므로) — 수치와 성공·실패 여부만 같다.

| # | 규칙 | 1.6 값 | 둘 곳 |
| --- | --- | --- | --- |
| 1 | 출력 간격(testspec.md §5.3) | `alignment.output_rule: grid_min` | 설정 파일 |
| 2 | 선택 목적 Φ(§8) | `engine.selection_objective: j_plus_reg` | 설정 파일 |
| 3 | joint 예산 하한(§8.2) | `engine.stages.joint.min_iterations: 0` | 설정 파일 |
| 4 | plastic 2구간(§8.7) | `engine.stages.plastic.two_phase.enabled: false` | 설정 파일 |
| 5 | `max_slope` 직선성 검사(§5.2) | `alignment.max_slope_search_max_iter: 0` | 설정 파일 |
| 6 | 잡음 비 R 보정(§5.4) | `alignment.noise_ratio_max: 1.0e9`(보정이 발동하지 않는 큰 값) | 설정 파일 |
| 7 | `lsq` 차분 물리 하한(plugins.md §4.1) | `fd_step_min_phys_rel: 0` | **레지스트리** `config/plugins.d/optim.yaml`의 `lsq` `defaults`(설정 파일 키가 아님 — 전 단계에 적용). 요청 `optimizer`·`elastic_optimizer`의 `options`로도 줄 수 있으나 그 단계에만 적용되고 joint 단계는 레지스트리 기본값을 쓴다 |
| 8 | 연속 실패 차단(testspec.md §8.8) | `engine.abort_consecutive_failures: 0` | 설정 파일. 1.7 기본(5)에서는 곡선 없는 평가가 5회 이어지면 잡이 `CONSECUTIVE_RUNS_FAILED`로 실패한다 — 그 뒤 회복해 1.6에서 **성공하던 잡이 1.7에서 실패할 수 있다** |

함께 볼 것: MatNexus run의 입력 데이터를 1.6과 같게 하려면 `matnexus.source_fetch: off`(데이터 경로 — 8개 규칙과 별개). `lsq` 1.1.0의 벌점 평가 격리와 고정 열 처리(plugins.md §4.1)는 끌 수 없다 — 벌점 평가가 없는 잡에서만 8개 설정으로 1.0.0과 같은 제안 수열이 된다(벌점 평가가 있는 잡은 1.6과 수치가 다를 수 있다. explicit 폴백 평가는 1.0.0과 같이 다루므로 차이를 만들지 않는다). 레지스트리를 바꿔도 결과 `traceability.plugins.optimizer.lsq`는 `1.1.0`이다.

### 3.6 (1.8) 업데이트 시 설정과 1.7 결과 재현

**DB 마이그레이션 1단계(필요)**: 카드별 artifact의 모듈러스 종류(result.md §6 `ArtifactRef.modulus_kind`)를 JobStore `artifacts` 표의 새 열 `modulus_kind TEXT`(NULL 허용)에 저장한다 — 지금 표에는 `slot`·`test_key` 열뿐이라 파생 규칙(파일 이름 해석 등)으로 두지 않고 열을 더한다. `user_version` 2 → 3, 마이그레이션 = `ALTER TABLE artifacts ADD COLUMN modulus_kind TEXT`(기존 행은 NULL = 단일 카드 — 1.7 이하 결과의 의미 그대로). `-Update`(§1.4)가 백업 뒤 `db migrate --no-backup`으로 자동 적용하고, 수동이면 `matobserver db migrate`(§2.3). 적용 전 DB로 0.8.0을 띄우면 doctor D06이 마이그레이션 필요를 보고한다. 0.7.x로 되돌릴 때는 `user_version` 3 DB를 열 수 없으므로 `rollback.bat`(§1.12, 업데이트 직전 백업 DB 복원)만 쓴다. **개발 clone**: `dev_update.bat`(§1.13)이 `[4/4]`에서 `db migrate`를 실행한다(DB 옆에 백업 `.bak-v2`를 남기고 `user_version` 2 → 3, 실패하면 종료 34) — 수동 실행은 필요 없다. 그 밖의 1.8 새 결과 필드(`cards[]`, `metadata.elastic`, `per_stage.elastic_direct` — result.md §2·§4.8·§4.14)는 잡 행의 `result_json`(TEXT), phase·stage 값 `elastic_direct`는 기존 문자열 칸에 들어가 열 추가가 없다.

**설정 파일 중복 키(호환 주의)**: 0.8.0부터 설정 파일·환경변수 값의 YAML 매핑 키 중복(같은 섹션 두 번, 같은 잎 키 두 번 — `<<` 병합 키 제외)은 설정 로드 오류다(module-boundaries.md B-43 공통). 0.7.x에서는 뒤 값이 조용히 앞 값을 덮었으므로, 업데이트 뒤 서버가 뜨지 않으면 오류 메시지의 키를 찾아 중복을 지운다. 아래 재현 키 등을 넣을 때는 파일 끝에 섹션을 새로 덧붙이지 말고 기존 섹션(`engine:`·`testspec:` 등) 안에 넣는다.

**새 설정 키**(module-boundaries.md §6 「(1.8)」)는 설정 파일에 없으면 기본값으로 채워진다. 운영자가 볼 키:

| 키 | 기본 | 뜻 |
| --- | --- | --- |
| `engine.elastic_method` | `direct` | 모드 A 잡은 탄성계수를 곡선에서 직접 산정하고 plastic 단계부터 FE로 맞춘다(testspec.md §8.9, 사용자 결정 2026-12-02). 모드 B·원뿔대·STP·신율계·고속 잡은 자동으로 `femu`. `femu` = 1.7 동작 |
| `engine.elastic_direct.joint` | `off` | direct 모드에서 E를 FE로 ±2% 다시 맞추는 joint 단계. G3-17(무잡음 LS-DYNA 가상 시험) 결과로 `on`이 될 수 있다. μ 식별 압축이 있고 결합에 남은 사용자 입력 μ 압축이 없으며 다른 종류 시험이 없으면(testspec §8.9.9 순위 3) 그 압축 E는 설정과 무관하게 켠다. 굽힘 등 다른 시험과 함께인 μ 식별 압축(결합에 남은, 사용자가 μ 값을 넣은 압축 없음 — 권장값 μ 압축만 있어도 해당)은 joint 없이 plastic 단계에서 식별한 μ로 마찰 보정한 직접 E를 쓴다(보정 E가 0.3% 넘게 바뀌면 plastic을 한 번 더 돈다 — `engine.elastic_direct.friction_update_tol`, testspec.md §8.9.9 순위 2). 이 결합은 압축 E 정확도에 한계가 있어, 솔버가 탄성 마찰을 모델링하고(운동학 `end_friction = true` — LS-DYNA. 대리모델은 아님) plastic 뒤 μ가 식별 변수로 남은 압축 시험마다(`friction_check`가 μ를 고정한 시험 제외, `femu`에서는 없음) 결과에 경고 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE`가 붙는다(사용자 결정 2026-12-03 — 발생 조건 전체 result.md §4.10). 같은 요청에 사용자가 μ 값을 넣은 압축(`friction.value` — 권장값 압축 제외, 시험 실패·미교정으로 결합에서 빠진 것은 세지 않음)이 있으면 μ 식별 압축도 그 사용자 입력 μ 압축의 직접 E를 쓰고 이 키가 `on`이어도 압축 E는 joint로 바꾸지 않는다(testspec.md §8.9.9 순위 1, 사용자 결정 12-03). 단 `engine.stages.joint.enabled: false`면 어느 경우든 끈다 |
| `engine.elastic_direct.on_failure` | `femu` | 직접 산정이 잡 단위로 실패하면 1.7 단계로 돌린다(경고). `error`면 잡 실패 `ELASTIC_DIRECT_FAILED` |
| `matnexus.elastic_reference_fetch` | `true` | MatNexus 채택 처리 결과의 탄성률과 재료 선언 물성을 받아 모듈러스 종류·출처별로 결과에 기록한다(비교·경고 없음, api.md §4.5.3). 잡 생성 시 MatNexus run마다 호출이 최대 2회 늘고, 실패해도 잡은 진행한다 |
| `testspec.compression.elastic_window` · `testspec.bending.elastic_window` | `max_slope_band` · `prop_limit` | 직접 산정 창 규칙(testspec.md §8.9.6). G4-3 실데이터로 다시 정할 수 있다 |
| `testspec.compression.friction_default` | `fixed` | (사용자 결정 2026-12-03 「μ 입력 기본」) 압축 시험의 `friction` 생략 의미. `fixed` = μ 입력 고정(요청 값 → 재료 종류별 권장값 + 경고 → 둘 다 없으면 400 `FRICTION_VALUE_REQUIRED`), `identify` = 1.4–1.7 동작(생략 = μ 식별, `{mode: "fixed"}`에 값이 없으면 레시피 파라미터 `fric` — 권장값·경고·400·MatNexus 재료군 조회 없음, api.md §4.6 「1.7 재현 설정」). 탄성 방식(`direct`·`femu`)과 무관 |
| `testspec.compression.mu_recommended` | `{polymer: 0.05, metal: 0.3, elastomer: 0.4}` | 요청에 μ가 없을 때 재료 종류(`materials.slots[].material_class` 또는 MatNexus 재료군)별로 쓰는 값. 쓰면 경고 `FRICTION_RECOMMENDED_USED`. 금속 0.3·고무류 0.4는 압축 마찰 보정식 검증 범위(μ ≤ 0.2) 밖이라 LS-DYNA 잡에서 경고 `ELASTIC_FRICTION_CORRECTED`(`in_range = false`)도 붙는다 — direct E를 그대로 쓰고 `femu`로 바꾸지 않는다(G3-18 결과에 따라 재결정, 사용자 결정 2026-12-03). 권장값 압축은 μ 식별 압축 E 순위 1(사용자 입력 μ 압축)에 들지 않고, 같은 요청에 μ 값을 넣은 압축이 결합에 남아 있으면 direct 모드 압축 E 결합에서 빠진다(결과 `combine.excluded`에 `friction_recommended`로 기록, 그 시험의 FE·소성 기여는 그대로 — 메인 해석 12-03) |
| `matnexus.material_class_aliases` | (api.md §4.5.1 별칭 표) | `{라벨: 종류}` — MatNexus 재료군 라벨(부서마다 표기가 다름) → `polymer`·`metal`·`elastomer`. 사내 라벨이 표에 없으면 여기에 더한다 — 없으면 그 재료의 μ 없는 압축 요청은 400. 기본 표와 **라벨 단위로 병합**한다: 적은 라벨만 더해지거나 바뀌고(같은 라벨이면 설정 값이 우선, 라벨 비교는 대소문자·앞뒤 공백 무시) 나머지 기본 라벨은 그대로다. 설정 안에서 그렇게 정규화한 라벨이 겹치면(예 `Metal`·` metal`) 설정 로드 오류로 서버가 뜨지 않는다. 재료군 조회는 `friction_default: fixed`(기본)에서 μ도 슬롯 `material_class`도 없을 때만 일어난다(요청 하나에서 서로 다른 재료(`material_id`)마다 호출 1회 증가 — api.md §4.6) |

**결과 카드**(사용자 결정 F3): direct 모드에서 굽힘 + 압축처럼 모듈러스 종류가 둘 이상인 잡은 결과 카드(`slots[].cards[]`)와 카드 artifact(`card_lsdyna`·`card_blocks_json`)가 종류마다 나온다(같은 소성 테이블, E만 다름). 1.7 필드 `card_blocks`는 요청 첫 시험 종류의 카드다. 단일 시험·단일 종류 잡은 1.7처럼 카드 1개.

**1.7 결과 재현**: 아래 2개 키로 1.7과 수치·성공 여부가 같은 결과가 된다(O-54·O-58 (f) — 10번은 압축 μ 값이 없는 요청에만 영향: `friction` 생략, 값 없는 `{mode: "fixed"}`, `friction`을 생략한 시험을 `share_with` 대상으로 둔 요청). `config_hash`·`input_hash`는 1.7과 다르다(키가 늘었으므로). 결과에는 1.8 키 `metadata.elastic`(`method: femu`, 기록용 `moduli.<k>.direct`·FE 값 `moduli.<k>.fe`), `slots[].cards`(원소 1개), `artifacts[].modulus_kind`(null), `termination.e_by_stage[].kind`(null), `traceability.matnexus.elastic_results`, `metadata.tests[].friction.material_class`·`class_source`(null — μ를 쓰는 시험의 `friction`에 항상 있는 키, result.md §4.1)가 더해질 뿐 1.8 경고 6종(result.md §4.10 (1.8) 표 5종과 `FRICTION_RECOMMENDED_USED`)은 나오지 않는다(수치·성공 여부 비교에서 이 키들은 뺀다 — module-boundaries.md O-54). `friction.family`는 재료군을 유도했을 때만 있어 이 설정에서는 없다. `femu` 설정에서는 요청 `elastic.source: "matnexus_adopted"`가 400 `ELASTIC_SOURCE_UNAVAILABLE`(`method_femu`)이다 — MatNexus 채택 탄성률을 출처로 쓰려면 그 요청에 `elastic.method: "direct"`를 함께 준다. DB는 위 마이그레이션을 거친다(수치와 무관).

| # | 규칙 | 1.7 값 | 둘 곳 |
| --- | --- | --- | --- |
| 9 | 탄성 직접 산정(testspec.md §8.9) | `engine.elastic_method: femu` | 설정 파일. 요청 `elastic.method: "femu"`도 같은 효과(그 잡만). 요청이 `"direct"`를 명시하면 설정보다 우선한다 |
| 10 | 압축 μ 기본(testspec.md §13.5, 사용자 결정 2026-12-03) | `testspec.compression.friction_default: identify` | 설정 파일. `friction`을 생략한 시험은 요청에 `friction: {mode: "identify"}`를 주어도 같은 효과(그 시험만). 이 설정에서는 값 없는 `{mode: "fixed"}`도 1.7처럼 레시피 파라미터 `fric`을 쓴다(권장값·400·MatNexus 재료군 조회 없음 — api.md §4.6 「1.7 재현 설정」). 1.8 기본 `fixed`에서는 μ가 없는 1.7 압축 요청이 권장값(경고)으로 돌거나 400(`FRICTION_VALUE_REQUIRED`, 생략된 시험이 `share_with` 대상이면 `FRICTION_SHARE_INVALID`)이 되고, 재료 조회 실패는 502다 |

**1.6 결과 재현**은 §3.5의 8개 키 + 위 9·10번(모두 10개). 함께 볼 것: MatNexus 입력 데이터를 1.6과 같게 하려면 `matnexus.source_fetch: off`(§3.5), 대조값 조회를 끄려면 `matnexus.elastic_reference_fetch: false`(결과 수치와 무관).

## 4. 완료 기준 테스트 (Impl-Backend)

[module-boundaries.md §5.4](module-boundaries.md) B-15~B-20, B-21(버전 값). (1.5) 추가:

| ID | 테스트 | 합격 |
| --- | --- | --- |
| B-19 (1.5 확장) | Windows CI 스모크(windows-latest, Python 3.12): 빌드 wheel로 만든 패키지 zip(cp312만)으로 `install.ps1 -Package` 신규 설치(`--no-index`, 네트워크 불필요) → `app`·`venv\deps.sha256`·런처 확인 → `update.bat -Package <zip> -Reinstall`(같은 버전, 설정·DB 보존, `app_prev` 생성, 의존성 해시 같아 venv 재사용) → 「이미 최신」 0 → `MATOBSERVER_UPDATE_FAIL_AT=migrate`로 자동 롤백(종료 18, 설정·DB·앱 원위치) → `rollback.bat`(종료 0, `app`↔`app_prev` 교환) | 통과 |
| B-34 | 정적 검사(Linux): `install.ps1` 매개변수가 §1.2와 일치, 사용 종료 코드 ⊆ §1.7, `update.ps1`·`rollback.ps1` 종료 코드 ⊆ §1.7, `.bat`은 ASCII·CRLF·`MATOBSERVER_NO_PAUSE`, 패키지 생성 스크립트의 Python 태그 = install.ps1 지원 범위, `dev_update.bat` 종료 코드 = §1.13, pwsh가 있으면 구문 검사 | 통과 |
| B-35 | 릴리스 워크플로: Windows 러너에서 패키지 zip 생성 → cp311·cp312·cp313 각각 빈 venv에 `--no-index` 설치·import → `SHA256SUMS`에 zip 포함 | 릴리스 잡 통과 |

## 5. 가정·미결

| ID | 내용 | 종류 |
| --- | --- | --- |
| D-1 | 기본 트리거는 사용자 로그온 시(관리자 불필요). 부팅 시 실행은 옵션 | 가정 |
| D-2 | 서비스·관리자 토큰은 설치 시 생성해 파일로 보관, 설정에는 해시만 | 가정 |
| D-3 | 기본 포트 8040, 바인드 `127.0.0.1`(MatNexus가 다른 호스트면 설정 변경 필요) | 가정 |
| D-4 | LS-DYNA 버전은 실행 없이 확인 가능한 경우만 doctor에서 추출, 아니면 첫 해석 d3hsp 기록에 맡김 | 가정 |
| D-5 | (1.5) 패키지 zip(수백 MB)을 사내 PC가 `github.com`에서 받을 수 있다. 막히면 다른 PC에서 받아 `update.bat` 옆에 둔다 | 가정 |
| D-6 | (1.5) 롤백은 직전 1개 버전만. DB 스키마가 바뀐 업데이트의 롤백은 업데이트 직전 백업 DB로 복원(그 사이 잡 기록은 롤백 직전 백업에만 남음) | 가정 |
| U-1 | 릴리스 저장소(`owner/name`)와 공개 여부, 사내 프록시 하에서 GitHub 접근 가능 여부 | 미결 |
| U-2 | 사내 PC 실행 정책·백신이 작업 스케줄러·venv 실행을 막는지(배포 파일럿에서 확인) | 미결 |

## 변경 이력

| 버전 | 날짜 | 변경 |
| --- | --- | --- |
| 1.3 | 2026-11-09 | 신규: Windows PowerShell 설치 스크립트, 운영 CLI(start/stop/status/doctor/db migrate), `file:` 비밀값 참조, 버전·릴리스 규칙 |
| 1.3 → 1.4 | 2026-11-30 | 계약 버전 값 1.4(§3.1, doctor 예시), 배포 절차 변경 없음. 업데이트 시 새 설정 키(module-boundaries.md §6 「(1.4)」)는 기본값으로 채워진다(설정 파일 수정 불필요) |
| 1.4 → 1.5 | 2026-11-30 | 배포 개정(사용자 결정: 배치 파일 더블클릭 업데이트). 릴리스 패키지 `matobserver_package.zip`(본체 + Windows x64 의존성 wheel 번들 cp311–cp313 + 스크립트 + `SHA256SUMS`, §1.9), 번들에서 `--no-index` 설치(§1.3), 폴더 구조 `app`·`app_prev`·의존성 해시 기반 venv 재사용·백업(§1.10), `-Update` 재정의(같은 버전 「이미 최신」, 백업, 자동 롤백, §1.4), 매개변수 `-Package`·`-Reinstall`·`-Rollback`(§1.2), `update.bat`(§1.11)·`rollback.bat`(§1.12)·`dev_update.bat`(§1.13, 사내 실측 반영: `.venv` 자동 생성·`activate.bat` 미사용·ASCII 출력), 종료 코드 24·25(§1.7), 릴리스 자산(§3.2), 완료 기준 B-19 확장·B-34·B-35(§4). 설정 키 변경 없음. 계약 버전 값 1.5. 보완(같은 날): `matobserver token new`(§2.5), `dev_update.bat` 4단계에서 토큰이 없으면 자동 생성(§1.13, 사내 실측 doctor D01 FAIL 대응) |
| 1.5 → 1.6 | 2026-11-30 | 계약 버전 값 1.6, 패키지 0.6.0(§3.1 규칙: 계약 MINOR → 패키지 MINOR), doctor 예시 값. 배포 절차 변경 없음. 업데이트 시 새 설정 키 `alignment.max_slope_slope_tol`은 기본값으로 채워지고, 설정 파일에 `alignment.max_slope_band`를 적어 둔 설치는 그 값이 유지된다(기본값 0.7 변경은 키를 적지 않은 설치에만 적용) |
| 1.6 → 1.7 | 2026-12-01 | 계약 버전 값 1.7, 패키지 0.7.0(§3.1 규칙), doctor·스모크 스크립트의 기대값. 배포 절차 변경 없음. 업데이트 시 새 설정 키(module-boundaries.md §6 「(1.7)」)는 기본값으로 채워진다. **주의**: 1.7 기본값은 1.6과 다른 수치 규칙을 켠다 — 1.6 결과 재현은 §3.5의 값을 **모두** 준다(12-02 2차 검토로 8개)(7개는 설정 파일, `lsq` `fd_step_min_phys_rel`은 레지스트리 `config/plugins.d/optim.yaml` 또는 요청 `options`). `solver.lsdyna.license_wait_patterns`는 G3에서 문구를 확인한 뒤 사내 PC 설정 파일에 채운다 |
| 1.6 → 1.7 | 2026-12-02 | (Verifier 검토 반영) §3.5 신설: DB 마이그레이션 불필요(history `item_json`·결과 `result_json`이 TEXT JSON — 열 추가 없음), 새 설정 키 안내(`matnexus.source_fetch` 기본 `auto` 등 MatNexus 원본 조회 키, `api.inline_max_points`, `solver.lsdyna.license_wait_patterns`·`license_acquired_patterns`), 1.6 결과 재현 7개 키 전부와 둘 곳. 12-01 행의 재현 안내(1.6 값 3개를 설정 파일에 명시)는 7개 중 3개뿐이고 `fd_step_min_phys_rel`을 설정 파일 키처럼 적었으므로 같은 행을 §3.5 참조로 정정 |
| 1.6 → 1.7 | 2026-12-02 | (2차 Verifier 검토 반영) §3.5 1.6 재현 목록에 8번 `engine.abort_consecutive_failures: 0` 추가 — 곡선 없는 평가가 5회 이어진 뒤 회복해 1.6에서 성공하던 잡이 1.7 기본값에서 실패할 수 있으므로 「성공 잡의 수치와 무관」 문구 삭제. 끌 수 없는 `lsq` 규칙에 고정 열 처리 추가 |
| 1.6 → 1.7 | 2026-12-03 | 12-03 메인 결정: n_e 하한 4·toe_fit_min_points, 기본 20 — §3.5 새 설정 키 표에 `alignment.output_elastic_min_steps`(20, 적용값 max(설정값, 4·`toe_fit_min_points`)) 행 추가(testspec.md §5.3). 1.6 재현 8개 키는 불변(`output_rule: grid_min`이면 n_e를 쓰지 않는다) |
| 1.7 → 1.8 | 2026-12-02 | 계약 버전 값 1.8, 패키지 0.8.0(§3.1 규칙), doctor·스모크 스크립트의 기대값. 배포 절차 변경 없음. §3.6 신설: DB 마이그레이션 불필요, 새 설정 키 안내(`engine.elastic_method` 기본 `direct`, `engine.elastic_direct.joint`·`on_failure`, `matnexus.elastic_reference_fetch`, `testspec.*.elastic_window`), 1.7 결과 재현 = `engine.elastic_method: femu`(재현 키 9번), 1.6 재현 = §3.5 8개 + 9번. **주의**: 1.8 기본값은 모드 A 잡의 결과 수치·평가 수를 바꾼다(사용자 결정 2026-12-02) |
| 1.7 → 1.8 | 2026-12-02 | (사용자 결정 F1–F3 반영) §3.6 `matnexus.elastic_reference_fetch` 설명(종류·출처별 기록, 비교·경고 없음), 결과 카드 종류별 안내. `engine.elastic_direct.matnexus_mismatch_rel` 키는 없다 |
| 1.7 → 1.8 | 2026-12-03 | (Verifier 검토 반영) §3.6 「DB 마이그레이션 불필요」 정정 → **1단계 필요**: `artifacts` 표에 `modulus_kind TEXT` 열 추가(기존 행 NULL = 단일 카드), `user_version` 2 → 3, `-Update` 자동 적용·0.7.x 복귀는 `rollback.bat`만. joint 설명에 `engine.stages.joint.enabled: false` 우선·무잡음 게이트, 1.7 재현 문단의 결과 필드를 현재 정의(`moduli.<k>.direct`·`fe`, 경고 4종, `cards` 1개)로 |
| 1.7 → 1.8 | 2026-12-03 | (2차 Verifier 검토 반영) §3.6 개발 clone은 `dev_update.bat`에 migrate 단계가 없어 `matobserver db migrate` 수동 실행, 1.7 재현 문단에 더해지는 키 목록(`artifacts[].modulus_kind`·`e_by_stage[].kind`·`traceability.matnexus.elastic_results`)과 `femu` 설정 + `matnexus_adopted` = 400 안내 |
| 1.7 → 1.8 | 2026-12-03 | (재기준) 1.7 확정본(main `dc5ba33` — 12-03 개정: `lsq` degraded 종료 시점 판정, n_e = max(`output_elastic_min_steps`, 4·`toe_fit_min_points`)·기본 20, joint 예약 참고 수치 정정, O-48 판정 결과)과 병합. 1.8 규칙·기본값 불변. §3.5(1.7, 12-03 `alignment.output_elastic_min_steps` 행)와 §3.6(1.8)은 겹치지 않아 내용 변경 없음 — 1.6 결과 재현 9키(§3.5 8개 + `engine.elastic_method: femu`)에서 n_e는 쓰이지 않는다(`output_rule: grid_min`) |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 K1) §3.6 `engine.elastic_direct.joint` 설명: μ 식별 압축 강제 joint는 압축 단독 잡만, 다른 시험과 함께면 joint 없이 식별 μ로 보정한 직접 E(plastic 재실행 조건 `friction_update_tol`). 배포 절차 변경 없음 |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 「μ 입력 기본」) §3.6 새 키 `testspec.compression.friction_default`(`fixed`)·`mu_recommended`·`matnexus.material_class_aliases`, **1.7 재현 키 10번** `testspec.compression.friction_default: identify`(1.7 재현 2개 키, 1.6 재현 10개 키). 배포 절차 변경 없음 |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 「결합 μ 식별 정확도 경고」) §3.6 `engine.elastic_direct.joint` 설명에 결합 μ 식별 압축의 결과 경고 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE`, 1.7 재현 문단 「1.8 경고 5종」(`femu`에서는 나오지 않음) |
| 1.7 → 1.8 | 2026-12-03 | (독립 Verifier `f0ffe53` 검토 반영, 메인 방향) §3.6: 재현 키 10번(`friction_default: identify`)이면 값 없는 `{mode: "fixed"}`도 1.7처럼 레시피 `fric`(권장값·400·재료군 조회 없음 — `friction_default` 행·10번 행), 10번이 영향을 주는 요청 범위(생략·값 없는 `fixed`·생략된 `share_with` 대상), 1.7 재현 문단에 더해지는 키 `metadata.tests[].friction.material_class`·`class_source`(null)와 「1.8 경고 6종」(탄성 5종 + `FRICTION_RECOMMENDED_USED`), `matnexus.material_class_aliases` 라벨 단위 병합·설정 안 라벨 중복 = 설정 로드 오류, `engine.elastic_direct.joint` 행에 `ELASTIC_FRICTION_IDENTIFIED_APPROXIMATE` 발생 조건(순위 2·`end_friction = true`·μ가 식별 변수로 남은 시험, result.md §4.10)과 μ 고정 압축이 함께면 `on`이어도 압축 E joint 없음(testspec.md §8.9.9 순위 1). 배포 절차 변경 없음 |
| 1.7 → 1.8 | 2026-12-03 | (사용자 결정 12-03 2건) §3.6 `engine.elastic_direct.joint` 행: 순위 1·2 조건을 「사용자가 μ 값을 넣은 압축」 기준으로(권장값 μ 압축만 있으면 순위 2), `mu_recommended` 행: 금속 0.3·고무류 0.4는 보정식 검증 범위 밖 → `ELASTIC_FRICTION_CORRECTED`(`in_range = false`) 경고, direct 유지(G3-18 뒤 재결정), 권장값 압축은 순위 1에 들지 않음. 배포 절차 변경 없음 |
| 1.7 → 1.8 | 2026-12-03 | (메인 해석 12-03) §3.6 `mu_recommended` 행: 같은 요청에 μ 값을 넣은 압축이 있으면 권장값 압축은 direct 모드 압축 E 결합에서 빠짐(`combine.excluded` `friction_recommended`, FE·소성 기여 그대로). 1.7 재현 키 9·10번에는 영향 없음(`femu`·재현 설정 미적용). 배포 절차 변경 없음 |
| 1.7 → 1.8 | 2026-12-03 | (`52df5fd` 독립 재검증 반영) §3.6 `engine.elastic_direct.joint` 행 「사용자 입력 μ 압축의 직접 E」와 결합에서 빠진 사용자 입력 μ 압축은 세지 않음, `mu_recommended` 행 「결합에 남아 있으면」, `material_class_aliases` 행 재료군 조회 수 = 요청 하나에서 서로 다른 `material_id`마다 1회(api.md §4.6). 배포 절차 변경 없음 |
| 1.7 → 1.8 | 2026-12-03 | (메인 — N-0 Verifier 재확인) §3.6 호환 주의: 설정 파일·환경변수 값의 YAML 키 중복(`<<` 제외)은 0.8.0부터 로드 오류, 재현 키는 기존 섹션 안에 넣기 |
| 1.7 → 1.8 | 2026-12-03 | (N-E 독립 검증 「계약 필요」 반영, 메인 방향) `dev_update.bat`에 `db migrate` 단계 구현: §1.13 4단계 = 토큰 → `db migrate`(마이그레이션할 것이 있으면 DB 옆 백업 `.bak-v<이전 user_version>` — 0.7.x DB면 `.bak-v2`) → doctor, 종료 34 사유에 `db migrate` 실패 추가(종료 코드 집합 불변). §3.6 「개발 clone은 `db migrate` 수동 실행」 → `dev_update.bat` `[4/4]`이 실행 |
