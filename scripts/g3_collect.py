"""G3 수집 도구 — 사내 LS-DYNA PC에서 한 번 실행해 G3 판단에 필요한 사실을 JSON 한 파일로 모은다.

사용 (개발 clone 최상위에서):

    scripts\\windows\\g3_collect.bat                  (Windows, 권장)
    python scripts/g3_collect.py [--config 설정.yaml]  (직접)
    python scripts/g3_collect.py --mask-file 파일      (pytest 출력 등 임의 텍스트를 같은 규칙으로 마스킹)

모으는 것 (docs/lsdyna-checklist.md §3):
  LS-DYNA 버전, 정상/오류 종료 문구, binout 블록·변수 목록, 평가 1회 스텝 수·소요 시간(굽힘·압축 최소 케이스),
  implicit 수렴 실패·explicit 폴백 여부, 라이선스 대기 관찰용 타임스탬프, 디스크 사용량, 로그 발췌.
  (1.7) 압축 출력 간격 규칙 grid_min 대 region 비교(스텝 수·시간·하중–변위 차, G3-15 ②), 라이선스 대기·획득 문구
  설정의 패턴별 일치 여부(불리언)와 실행기 대기 분류 조건 대조(G3-16 ①).
  (1.8) G3-17 direct joint 게이트 표: 무잡음 LS-DYNA 가상 시험 잡 결과 JSON(1.8 기본 = joint 끔, `joint: on`) 두 실행을
  읽어 종류별 g₀ = |E_joint/E_d − 1|·두 실행의 E·테이블 오차·평가 수(`--joint-result`, 잡은 이 도구 밖에서 돌린다 —
  결과 파일에서는 수·불리언·고정 어휘만 꺼낸다). G3-18 압축 마찰 보정식 대조 격자(`--elastic-friction`): MAT_001 축대칭
  원기둥 h₀/D₀ {0.5, 1, 2} × (μ, ν) — 검증 범위 9쌍·권장 μ 범위 밖 4쌍(12점)·μ 0 기준 — 의 겉보기 강화 β_LS와 식 β의 차.

결과 파일은 공개 게시(GitHub 이슈 댓글)를 전제로 한다. 보고서의 모든 문자열은 필드별 규칙표(`FIELD_RULES`)의
「닫힌 어휘(이 파일의 고정 목록) / 닫힌 형식(버전·시각 같은 정규식 전체 일치)」 중 하나여야 하고, 숫자·불리언 외에는
싣지 않는다. 로그 예시 줄은 고정 어휘의 낱말·숫자만 남긴다(낱말+숫자를 붙인 이름 꼴은 `<redacted>`). 환경변수 값,
명령줄, 경로, 모르는 파일명·환경변수 이름, 라이선스 관련 줄은 싣지 않는다. 쓰기 전에 규칙표 검사와 독립 잔류 검사
(`find_leaks`)를 하고, 걸리면 보고서를 쓰지 않는다(종료 코드 3, 걸린 필드와 종류만 화면에 알린다).
남는 한계는 docs/lsdyna-checklist.md §3 참고.

LS-DYNA가 없거나 배치 스크립트가 설정되지 않은 PC에서는 "LS-DYNA 없음"을 보고하고 종료 코드 0으로 끝난다.
종료 코드: 0 = 보고서 작성(LS-DYNA 없음 포함), 1 = 처리되지 않은 예외(화면에는 예외 종류(고정 목록 `EXC_NAMES`, 아니면
`other`)와 단계 이름만, 쓰다 만 출력 파일은 지운다), 2 = 인자·설정 오류, 3 = 쓰기 전 검사에 걸려 아무것도 쓰지 않음.
실행 중 정리 단계에서 무시된 예외·스레드 예외·경고도 종류 이름만 낸다(트레이스백·경로 없이).
출력은 이 clone 의 data/g3/ 아래에만 쓴다(기존 파일은 --overwrite 가 있어야 덮어쓴다).

시험용 덱·메시는 tests/fixtures/solver/(개발 clone에만 있음)를 쓴다. `src/`는 읽기만 한다.
"""

from __future__ import annotations

import argparse
import ast
import dataclasses
import datetime as _dt
import fnmatch
import functools
import gc
import getpass
import importlib.util
import ipaddress
import json
import math
import numbers
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import unicodedata
import warnings
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

REPORT_SCHEMA = "matobserver-g3-report/1"
REPO = Path(__file__).resolve().parents[1]
DEFAULT_OUT_DIR = REPO / "data" / "g3"  # 저장소 루트 기준(/data/ 는 .gitignore 대상). 출력은 이 폴더 아래로만
LOG_HEAD_LINES = 45
LOG_TAIL_LINES = 60
ERROR_DECK_TIMEOUT_S = 300.0  # 오류 덱 케이스의 기본 시간 상한(--timeout 을 주면 그 값)
STARTUP_DELAY_WARN_S = 120.0  # 첫 로그가 이보다 늦게 생기면 라이선스 대기열 의심(G3-L)
#: 공칭 Ω1(탄성 구간) 비율 — 엔진 출력 간격 규칙을 흉내 내는 「조밀」 압축 케이스용 (설계 검토 H3: 압축 1–5%)
DENSE_ELASTIC_FRACTION = 0.03
#: (1.7, G3-15) 굽힘 G2 픽스처의 Ω1 비율 하한(0.2–0.3) — 두 출력 규칙이 같은 간격인지 계산만 한다(실행하지 않음)
BENDING_ELASTIC_FRACTION = 0.2
#: (1.7, G3-15) 케이스의 출력 간격 규칙: uniform(이 도구의 균일 간격 X_u/(grid_points − 1)), grid_min(1.0–1.6), region(1.7 기본)
OUTPUT_RULES = frozenset({"uniform", "grid_min", "region"})
#: (1.7, G3-15·G3-R) region 대 grid_min 하중–변위 차 상한: 엔진 격자 위 |ΔF|의 최대 / 격자 위 최대 하중
FORCE_RULE_LIMIT = 0.005
#: (1.8, G3-17) direct joint 게이트 상한 g₀ = |E_joint/E_d − 1|(무잡음) — 한 구성이라도 넘으면 `joint: on` 권고
JOINT_GATE_LIMIT = 0.005
#: (1.8, G3-17) 가상 시험 참값 = G3-14 재료(E 70 GPa, Swift 500 MPa·0.01·0.2). E·테이블 오차 열(기록)에만 쓴다 — g₀ 판정과 무관
G3_14_E = 70.0e9
G3_14_SWIFT = (500.0e6, 0.01, 0.2)
#: (1.8, G3-17) 결과 JSON 한 파일의 크기 상한(바이트)
RESULT_MAX_BYTES = 64 * 1024 * 1024
#: (1.8, G3-18) 압축 마찰 보정식 대조: 검증 범위 격자(기록, |β 식 − β_LS| ≤ 0.5%p), 권장 μ 범위 밖 4쌍(판정, |e_β| ≤ 0.75%),
#: μ 0 기준(기록). h₀/D₀ 마다 돈다. 재료 MAT_001 E 70 GPa, 공칭 변형률 0.1%까지(겉보기 초기 기울기)
EF_ASPECTS = (0.5, 1.0, 2.0)
EF_PRIMARY = tuple((mu, nu) for mu in (0.0, 0.1, 0.2) for nu in (0.30, 0.38, 0.45))
EF_EXTENDED = ((0.3, 0.30), (0.4, 0.49), (0.3, 0.49), (0.4, 0.30))
EF_BASELINE = ((0.0, 0.49),)
EF_E = 70.0e9
EF_RHO = 2700.0
EF_STRAIN = 0.001
EF_E_BETA_LIMIT = 0.0075
EF_DIFF_LIMIT = 0.005
EF_BETA_COEFF_DEFAULT = 0.7


# ======================================================================================
# 마스킹 — 원칙
#   1. 보고서(JSON)는 허용 목록으로만 만든다: 모든 문자열 필드가 닫힌 어휘·닫힌 형식(`FIELD_RULES`)이고, 로그에서 온 줄은
#      `sanitize_line`(고정 어휘)을 거친다. 보고서 문자열에는 Masker 를 걸지 않는다(치환으로 고치지 않고, 처음부터 싣지 않는다).
#      로그에서 온 줄에 한해 이 PC의 이름과 같은 토큰을 `<redacted>`로 바꾼다(`redact_known_in_logs`).
#   2. `Masker`(경로·주소·식별 문자열·토큰 치환)는 pytest 출력 같은 자유 텍스트(`--mask-file`)에 쓴다.
#   3. 마지막에 `find_leaks`(Masker 와 다른 방식: 환경에서 모은 민감 값 검사 + 토큰 분류)로 잔류를 검사한다.
# ======================================================================================
FILE_EXTS = frozenset("k key dyn py pyc json yaml yml log txt csv bat ps1 exe toml md cfg ini out".split())
#: 2글자 국가 도메인은 전부 호스트로 본다. 그 밖의 흔한 최상위 도메인·사내망 접미사
GTLDS = frozenset("""com net org edu gov mil int biz info dev app cloud local localdomain corp lan internal intra home
    site online tech xyz example invalid test group company global world systems solutions""".split())
#: 경로 구성 요소·환경변수 조각 중 민감 값으로 보지 않는 흔한 이름(보고서 어휘와 겹쳐 오탐을 만든다)
_COMMON_PARTS = frozenset("""users user home root documents desktop downloads appdata local locallow roaming temp tmp
    program programs files programdata windows system32 bin sbin usr opt var etc mnt srv lib share tools tool apps app
    lsdyna ls-dyna dyna ansys lstc mpi work data config scripts script src tests test docs run runs jobs job default
    matobserver python venv .venv git repo repos project projects dev code site public x86 x64 win64 winx64 true false
    none null network http https file ftp set empty yes no on off auto path cmd exe bat""".split()) | {
    "program files", "program files (x86)", "ansys inc"}
_ENV_SENSITIVE_NAME = re.compile(
    r"(?i)lic|lstc|ansys|lm_|flex|server|host|node|scheduler|cluster|token|secret|pass|key|pwd|credential|auth|proxy|"
    r"domain|user|logon|computer|home|client|onedrive|session")
_IDENTITY_ENV = (("user", "USERNAME"), ("user", "USER"), ("user", "LOGNAME"), ("host", "COMPUTERNAME"),
                 ("host", "HOSTNAME"), ("domain", "USERDOMAIN"), ("domain", "USERDNSDOMAIN"), ("host", "LOGONSERVER"),
                 ("domain", "USERDOMAIN_ROAMINGPROFILE"), ("host", "CLIENTNAME"))

#: 로그 발췌에 남겨도 되는 낱말(소문자). 여기에 없는 낱말·숫자 아닌 토큰은 `<redacted>`
VOCAB = frozenset("""
    a an and are as at be been by can cannot check could did do does done due for from has have if in into is it its may
    more must no not of on only or out over per see so than that the then there this to too up use used using was were
    when which while will with within without
    normal error errors warning warnings termination terminated terminate fatal message messages info information note
    problem cycle cycles time times timestep step steps size dt dtmin dtmax elapsed cpu total clock wall sec seconds second
    minutes hours start started starting end ended ending finish finished complete completed completion begin
    implicit explicit static dynamic analysis solution solver solve nonlinear linear iteration iterations equilibrium
    converge converged convergence converging diverge diverged divergence failed failure fail fails failing retry
    retrying reform reformation reformations stiffness matrix automatic auto reduce reduced reducing increase increased
    limit limits maximum minimum max min number count norm residual displacement energy force forces ratio tolerance
    memory allocated required words expanding expanded insufficient increase contact contacts penetration penetrations
    penetrating initial initially node nodes element elements part parts solid shell beam surface segment master slave
    negative volume area jacobian mass scaling added hourglass kinetic internal external work sliding interface
    license licensed licenses licensing lmgrd flexnet flexlm checkout unable queue queued waiting wait server
    input output file files keyword keywords card deck reading read write writing written open opened closed missing
    found unknown invalid illegal undefined unrecognized detected ignored skipped line lines
    version revision date precision double single smp mpp s d platform windows linux x64 amd64 processor processors
    procs cpus cores threads thread rank ranks mpi ms-mpi msmpi intel distributed shared parallel
    ls-dyna lsdyna dyna ansys lstc d3hsp messag d3plot binout glstat rcforc nodout matsum elout d3dump
    state mode mode_used fallback fallback_used timeout license_timeout cancelled true false none null yes
    mon tue wed thu fri sat sun jan feb mar apr jun jul aug sep oct nov dec am pm utc kst gmt
    월 화 수 목 금 토 일 월요일 화요일 수요일 목요일 금요일 토요일 일요일 오전 오후
    passed failed skipped deselected xfailed xpassed pytest test tests assert assertionerror
    value values expected got actual less greater equal zero first last next previous current new old all any each
    status code exit exited returned return batch command script process killed
    hostname host name user username login company organization organisation serial issued customer id connect
    connection could ms compression bending traceback most recent call module key
    """.split())
#: 닫힌 형식 정규식은 모두 ASCII 숫자만(`re.ASCII`) — 전각·다른 문자 체계의 숫자는 숫자로 보지 않는다
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eEdD][-+]?\d+)?%?", re.ASCII)
#: 날짜·시각(숫자와 구분자뿐인 닫힌 형식): 2026-12-02 · 2026.12.02 · 12/02/26 · 10:00:00(.12 / ,123) · ISO 결합
#: 2026-12-02T10:00:00(.123)(Z / +09:00). 요일·월·오전/오후 낱말은 `VOCAB`에 있다(한국어 Windows `%DATE%`)
_DT_DATE = r"\d{1,4}(?P<ds>[-/.])\d{1,2}(?P=ds)\d{1,4}"
_DT_TIME = r"\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d{1,9})?)?"
_DT_ZONE = r"(?:Z|[+-]\d{2}(?::?\d{2})?)?"
_DATE_TIME = re.compile(rf"{_DT_DATE}(?:[T_]{_DT_TIME}{_DT_ZONE})?|{_DT_TIME}{_DT_ZONE}", re.ASCII)
#: 문장 속 날짜·시각(앞뒤가 영숫자에 붙지 않은 것) — `closed_text`가 토큰으로 나누기 전에 지운다
_DATE_TIME_IN_TEXT = re.compile(rf"(?<![0-9A-Za-z.:/-])(?:{_DATE_TIME.pattern})(?![0-9A-Za-z]|[-/.:]\d)", re.ASCII)
#: LS-DYNA 버전 꼴은 점 0–2개(R16, R16.1, R16.1.0). 점 3개(`R10.20.30.40`, IPv4 꼴)는 버전으로 보지 않는다
_VERSION_TOKEN = re.compile(r"R\d+(?:\.\d+){0,2}", re.ASCII)
#: 로그 줄에서 남기는 버전 토큰: 점이 1–2개 있는 꼴만(`R2`·`R740` 같은 점 없는 토큰은 이름일 수 있다)
_LOG_VERSION_TOKEN = re.compile(r"R\d+(?:\.\d+){1,2}", re.ASCII)
_REVISION = re.compile(r"R\d+(?:\.\d+){0,2}-\d+-g[0-9a-f]{6,12}", re.ASCII)
_DOTNUM = re.compile(r"\d+(?:\.\d+){0,2}", re.ASCII)
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", re.ASCII)
#: 이 도구가 쓰는 자리표시(고정 목록). `<module>`·`<kimcs>`처럼 꺾쇠에 든 다른 낱말은 자리표시로 보지 않는다
PLACEHOLDER_NAMES = ("redacted", "other", "path", "host", "port", "user", "domain", "ip", "url", "token", "hex", "masked")
_PH = r"<(?:%s)>(?:\.(?:%s))?" % ("|".join(PLACEHOLDER_NAMES), "|".join(sorted(FILE_EXTS)))
_PLACEHOLDER = re.compile(_PH)
_PLACEHOLDER_TOKEN = re.compile(r"[\"'(\[]*(?:%s:?)+[\"')\],;:.|]*" % _PH)
#: 잔류 검사에 걸린 줄을 통째로 바꾸는 자리표시
LINE_REDACTED = "<line redacted>"
#: 이 도구가 만든 자리표시 구간(확장자 포함 `<path>.k`, `<line redacted>`). 민감 값 치환·검사는 이 구간 밖에서만 한다 —
#: 이름이 자리표시의 일부(`ted`·`ken`·`main` ⊂ `<redacted>`·`<token>`·`<domain>`)여도 자리표시를 깨거나 걸리지 않게
_PH_SPAN = re.compile(r"(<(?:line redacted|%s)>(?:\.(?:%s)(?![A-Za-z0-9]))?)"
                      % ("|".join(PLACEHOLDER_NAMES), "|".join(sorted(FILE_EXTS))))
_EDGE = "\"'()[]{}<>,;:=|*.!?#"
_MAX_INT_DIGITS = 8  # 이보다 긴 정수(일련번호 꼴)는 로그 예시에 남기지 않는다


def _closed_log_token(tok: str) -> bool:
    """로그 줄의 공백 단위 토큰 하나가 닫힌 어휘·닫힌 형식인가. 낱말과 숫자가 붙은 토큰(이름+번호 꼴: `cpu-12`,
    `node-07`, `KEY+234`)이나 `-`·`_`·`=`로 이은 토큰은 어휘 목록에 그 모양 그대로 있을 때만 통과한다."""
    if _PLACEHOLDER_TOKEN.fullmatch(tok):
        return True
    core = tok.strip(_EDGE)
    if not core:
        return True
    if re.search(r"[0-9]{%d,}" % (_MAX_INT_DIGITS + 1), core):
        return False  # 긴 숫자열(일련번호·사번 꼴)
    if len(core) == 1:
        return (core.isascii() and core.isalnum()) or core in VOCAB  # 한 글자: ASCII 영숫자, 요일 약자(수)
    return (core.lower() in VOCAB or bool(_NUM.fullmatch(core)) or bool(_DATE_TIME.fullmatch(core))
            or bool(_LOG_VERSION_TOKEN.fullmatch(core)))


def _drop_log_dates(s: str) -> str:
    """`sanitize_line`이 날짜·시각으로 남기는 토큰을 그 규칙 그대로 지운다: 공백 단위 토큰의 `_EDGE` 문자를 벗긴 알맹이가
    `_DATE_TIME` 전체 일치(` :2026-12-02`, `.2026-12-02`, `(2026-12-02),`). `closed_text`가 로그 줄을 막지 않게."""
    return "".join(" " if not t.isspace() and (core := t.strip(_EDGE)) and _DATE_TIME.fullmatch(core) else t
                   for t in re.split(r"(\s+)", s) if t)


def sanitize_line(line: str) -> str:
    """자유 텍스트 한 줄을 닫힌 어휘로 거른다: 어휘 목록의 낱말·숫자·날짜·버전 토큰만 남기고 나머지는 `<redacted>`.
    전각·제로폭 변형은 먼저 정규화한다."""
    line = normalize_text(line)
    out = [tok if tok.isspace() or _closed_log_token(tok) else "<redacted>" for tok in re.split(r"(\s+)", line) if tok]
    return re.sub(r"<redacted>(?:\s+<redacted>)+", "<redacted>", "".join(out))


# ======================================================================================
# 보고서 스키마: 모든 문자열 필드는 「닫힌 어휘 / 닫힌 형식 / (숫자·불리언)」 중 하나다.
#   - 닫힌 어휘: 이 파일에 적힌 열거 집합(아래 상수)의 원소.
#   - 닫힌 형식: 아래 정규식에 전체 일치하는 값(버전, 시각, 커밋 해시 등 — 임의의 이름이 들어갈 자리가 없는 꼴).
#   - closed_text: 토큰마다 「이 파일의 문자열 상수에 나오는 토큰 / 숫자 / 버전 꼴 / 닫힌 이름 문법」인 문장
#     (이 도구가 만든 설명·판정 문구와, `sanitize_line`을 거친 로그 예시 줄).
# `FIELD_RULES`가 필드별 규칙표이고 `validate_report`가 쓰기 직전에 강제한다. 표에 없는 문자열 필드가 생기거나
# 규칙에 맞지 않는 값이 있으면 보고서를 쓰지 않는다(종료 코드 3). 사전 키는 모두 closed_text 여야 한다.
# ======================================================================================
STATES = frozenset({"normal", "error", "diverged", "timeout", "license_timeout", "cancelled", "other"})
MODES = frozenset({"implicit", "explicit", "other"})
VERDICTS = frozenset({"normal", "error", "diverged", "license", "unknown", "other"})
STATUSES = frozenset({"pass", "fail", "info"})
LABELS = ("no-license", "with-license", "rerun", "smp", "mpp", "dense", "other")
SYSTEMS = frozenset({"Windows", "Linux", "Darwin"})
MACHINES = frozenset({"AMD64", "x86_64", "arm64", "ARM64", "aarch64", "i686", "x86", "other"})
LICENSE_ENV_VALUES = frozenset({"network", "local", "ansys", "set", "empty"})
ENV_STATES = frozenset({"set", "empty", "placeholder"})
PLACEHOLDER_KEYS = frozenset({"script", "main", "main_name", "workdir", "ncpu", "mode", "precision", "analysis"})
KNOWN_LAUNCHERS = frozenset("cmd cmd.exe call python python.exe python3 py py.exe powershell powershell.exe pwsh pwsh.exe "
                            "bash sh mpiexec mpiexec.exe mpirun".split())
#: batch_env 에서 이름을 싣는 변수(고정 목록: 이 도구의 MO_·MATOBSERVER_ 변수, LS-DYNA·라이선스·OpenMP·MPI 표준 변수).
#: 그 밖의 이름은 싣지 않고 개수만(`other_count`) — 접두사로 열어 두지 않는다(`MO_ACME_SITE` 같은 이름이 새지 않게)
KNOWN_ENV_NAMES = frozenset("""MO_NCPU MO_MODE MATOBSERVER_CONFIG MATOBSERVER_RUN_MODE
    LSTC_LICENSE LSTC_LICENSE_SERVER LSTC_LICENSE_SERVER_PORT LSTC_LICENSE_SERVER_HOST LSTC_FILE LSTC_MEMORY
    LSTC_INTERNAL_CLIENT LSTC_ROOT LSTC_PROGRAM LSTC_DB_FORMAT ANSYSLMD_LICENSE_FILE ANSYSLI_SERVERS ANSYS_LICENSE_FILE
    LM_LICENSE_FILE OMP_NUM_THREADS OMP_DYNAMIC OMP_STACKSIZE OMP_PROC_BIND OMP_PLACES KMP_AFFINITY KMP_STACKSIZE
    KMP_BLOCKTIME MKL_NUM_THREADS MKL_DYNAMIC I_MPI_PIN I_MPI_PIN_DOMAIN I_MPI_FABRICS I_MPI_DEBUG I_MPI_ROOT
    I_MPI_HYDRA_BOOTSTRAP MSMPI_BIN MPI_ROOT TMP TEMP TMPDIR""".split())
EXC_NAMES = frozenset("""SolverUnavailable SolverRunFailed BinoutUnavailable FileNotFoundError PermissionError OSError
    KeyError ValueError TypeError IndexError RuntimeError TimeoutError AttributeError ImportError ModuleNotFoundError
    UnicodeDecodeError ZeroDivisionError AssertionError NotImplementedError IncompatibleOverride IncompatibleMaterial
    MatObserverError ConfigError EOFError MemoryError LsdaError KeyboardInterrupt WorkdirNotOwned UsageError
    FileExistsError IsADirectoryError NotADirectoryError BrokenPipeError ConnectionError InterruptedError
    BlockingIOError ChildProcessError RecursionError OverflowError LookupError NameError UnboundLocalError
    UnicodeEncodeError UnicodeError SystemError StopIteration BufferError ArithmeticError PatternError
    JSONDecodeError CalledProcessError TimeoutExpired SubprocessError YAMLError ScannerError ParserError
    ConstructorError other""".split())
#: 경고 종류(화면에 이름만 낸다). 그 밖은 `other`
WARNING_NAMES = frozenset("""Warning UserWarning DeprecationWarning PendingDeprecationWarning RuntimeWarning FutureWarning
    SyntaxWarning ImportWarning UnicodeWarning BytesWarning ResourceWarning EncodingWarning other""".split())
DTYPES = frozenset("float64 float32 int64 int32 int16 int8 uint64 uint32 uint16 uint8 bool object other".split())
VALUE_TYPES = frozenset("str bytes list tuple int float ndarray dict other".split())
BINOUT_ERRORS = frozenset({"no binout files", "cannot open binout", "cannot list binout"})
STEP_SOURCES = frozenset({"binout glstat/cycle", "log 'Problem cycle'"})
REASONS = frozenset({
    "solver.lsdyna.script is not configured", "solver.lsdyna.script points to a file that does not exist",
    "first item of solver.lsdyna.batch_command is not an executable on this PC", "test fixtures unavailable",
    "batch command could not be started", "not available"})
STOP_REASONS = frozenset({
    "batch command could not be started", "license not available in the previous case",
    "the error deck did not finish in time (license queue or batch start problem?)"})
JUDGE_IDS = frozenset({"G3-0", "G3-V", "G3-T1", "G3-T2", "G3-B", "G3-I", "G3-S", "G3-R", "G3-L", "G3-D", "G3-M",
                       "G3-17", "G3-18"})
#: (1.8) 결과 JSON(result.md §4.14 `metadata.elastic`)에서 꺼내는 열거 값 — 이 목록 밖 값은 `other`
MODULUS_KINDS = ("compressive", "flexural", "tensile")
E_SOURCES = frozenset({"direct", "direct_joint", "matnexus_adopted", "user", "fe", "other"})
JOINT_REASONS = frozenset({"config_off", "config_on", "friction_identified", "mu_input_compression",
                           "disabled_by_stage_setting", "elastic_only", "external_E", "other"})
ELASTIC_METHODS = frozenset({"direct", "femu", "other"})
#: (1.8, G3-17) 결과 파일을 쓰지 않은 사유(개수만 싣는다 — 경로·파일 이름은 싣지 않는다)
RESULT_REJECTS = frozenset({"missing", "too_large", "not_text", "mixed_encoding", "not_json", "not_a_result"})
#: (1.8, G3-18) 격자 구분과 판정
EF_GRIDS = frozenset({"primary", "extended", "baseline"})
EF_VERDICTS = frozenset({"keep", "refit", "femu_redecide", "not_measured"})
#: binout 블록·변수 이름, 응답 키의 닫힌 문법: 밑줄로 이은 아래 낱말들
NAME_WORDS = frozenset("""
    x y z rx ry rz xx yy zz xy yz zx force moment displacement velocity acceleration coordinate rotation energy kinetic
    internal external hourglass total sliding interface damping eroded spring damper joint drilling work time step cycle
    cycles ids id side legend legends title titles version revision date sig eps stress strain yield plastic effective
    state mat mats nodes node element elements solid shell beam tshell thickshell sph discrete metadata mass added ratio
    global local part parts master slave tied area pressure temperature heat flux rb rigid body nsv max min sum
    resultant axial shear torsion bending lower upper mid ipt nip mtype number of ms ke ie he te dt cpu wall component
    components nodal failed failure contact reaction rcforc glstat nodout matsum elout sleout spcforc secforc bndout
    deforc rbdout nodfor abstat swforc jntforc ncforc rwforc gceout sbtout trhist types systems rel abs angular linear
    momentum percent increase friction frictional normal tangential peak eff barrel diameter disp history var
    """.split())
#: 파일명 고정 목록 ① 이 도구가 만드는 정확한 이름(덱 조립기 mo_*.k, G3 시험 레시피 tests/fixtures/solver/recipes 의
#: 파일, 오류 덱 main.k, 실행 로그, 실행 폴더 표식) ② LS-DYNA 표준 출력 이름. 그 밖은 `<other>` + 확장자
_SAFE_FILE_EXACT = frozenset("""main.k contact.k jig.k controls_implicit.k controls_explicit.k mo_run.log mo_params.k
    mo_output.k mo_specimen.k mo_jig.k mo_controls.k mo_mat_body.k .matobserver_g3_work
    d3hsp messag glstat rcforc nodout matsum elout sleout spcforc secforc bndout deforc rbdout nodfor abstat swforc
    jntforc ncforc rwforc gceout sbtout trhist dcfail dbsensor runrsf adptmp d3thdt d3drlf d3part d3eigv
    d3mode d3iff d3crack d3prop intfor dynain eigout status.out bg_switch kill_by_pid load_profile.csv cont_profile.csv
    lspost.cfm lspost.db""".split())
_SAFE_FILE_NUMBERED = re.compile(r"(?:mes\d{4}|scr\d{4}|(?:binout|d3plot|d3dump|d3full|runrsf|d3thdt|d3drlf|d3part|"
                                 r"intfor|d3eigv|d3mode)\d{0,4})")
_OTHER_FILE = re.compile(r"<other>(?:\.(?:%s))?" % "|".join(sorted(FILE_EXTS)))
_VERSION_FULL = re.compile(r"R\d+(?:\.\d+){0,2}(?: (?:SMP|MPP))?(?: [sd])?", re.ASCII)
_OS_RX = re.compile(r"(?:Windows|Linux|Darwin|other)(?: \d+(?:\.\d+){0,2})?", re.ASCII)
_HEX12 = re.compile(r"[0-9a-f]{12}")
_V_SPLIT = re.compile(r"[\s\"'()\[\]{},;:=|*<>/!?#]+")


def closed_name(name: Any) -> bool:
    """binout 블록·변수 이름, 응답 키: 밑줄로 이은 `NAME_WORDS` 낱말만으로 된 이름인가."""
    name = str(name)
    return 0 < len(name) <= 48 and all(w in NAME_WORDS for w in name.lower().split("_"))


def enum(value: Any, allowed: Iterable[str]) -> str:
    """닫힌 집합의 원소면 그대로, 아니면 `other`."""
    return str(value) if str(value) in allowed else "other"


def exc_name(e: BaseException) -> str:
    return enum(type(e).__name__, EXC_NAMES)


def safe_filename(rel: str) -> str:
    """작업 폴더 안 상대 파일명: LS-DYNA 표준 이름과 이 도구가 만드는 정확한 이름만 그대로, 나머지는 `<other>`(+확장자)."""
    parts = rel.split("/")
    name = parts[-1]
    if parts[:-1] in ([], ["explicit"]) and (name in _SAFE_FILE_EXACT or _SAFE_FILE_NUMBERED.fullmatch(name)):
        return rel
    return "<other>" + _ext_of(name)


def is_safe_filename(name: str) -> bool:
    return bool(_OTHER_FILE.fullmatch(name)) or safe_filename(name) == name


def version_form(s: str) -> bool:
    """`R16.1.0 MPP d` 꼴인가. 점 없는 `R740`은 SMP/MPP 가 붙었을 때만(설정 `version_pattern`이 `Hostname R740` 같은
    호스트 이름을 잡은 경우를 버전으로 싣지 않게)."""
    return bool(_VERSION_FULL.fullmatch(s)) and ("." in s.split(" ")[0] or " SMP" in s or " MPP" in s)


def safe_version(v: Any) -> str | None:
    """버전 문자열: `version_form` 꼴만 그대로 싣고 나머지는 `other`."""
    if not v:
        return None
    return str(v) if version_form(str(v)) else "other"


def pkg_version(v: Any) -> str | None:
    """패키지·파이썬 버전: 숫자 1–3마디만 그대로."""
    if not v:
        return None
    return str(v) if _DOTNUM.fullmatch(str(v)) else "other"


#: 문자열 상수이지만 이 도구의 어휘가 아닌 목록(`_source_strings`에서 뺀다): 튜닝 변수 값에서만 빼는 키워드 — 어휘가 되면
#: 같은 이름의 서버·클러스터(`compact`)가 다른 변수에서도 민감 값에서 빠진다. 출력 간격 계산에 읽기만 하는 설정 키
#: (`_RULE_KEYS` — 보고서에 싣지 않는다), (1.8) G3-18 이 읽는 마찰 보정 계수 키(`_FRICTION_KEYS`)
_NOT_VOCAB = frozenset({"TUNING_KEYWORDS", "_RULE_KEYS", "_FRICTION_KEYS"})


def _dict_call(node: ast.Call) -> bool:
    """`dict(key=...)`·`x.update(key=...)` — 키워드 이름이 보고서 키가 되는 호출. (이름은 `__name__`으로 비교한다 — 문자열
    상수로 쓰면 그 자체가 어휘가 된다)"""
    f = node.func
    return (isinstance(f, ast.Name) and f.id == dict.__name__) or (
        isinstance(f, ast.Attribute) and f.attr == dict.update.__name__)


@functools.lru_cache(maxsize=1)
def _source_strings() -> tuple[str, ...]:
    """이 파일의 문자열 상수와 `dict(key=...)`·`.update(key=...)`로 쓴 키 이름(보고서 키·문구). 빼는 것: 독스트링(설명용
    예시 이름이 든다), `_NOT_VOCAB` 목록, f-문자열의 서식 지정자(`{x:.4g}`의 `.4g`), 그 밖의 호출의 키워드 인자 이름과
    문자열 값(`np.argsort(..., kind="stable")`, `encoding="utf-8"`, argparse `help=` — 호출 옵션·화면 안내이지 보고서
    낱말이 아니다)."""
    try:
        tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return ()
    skip = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and body \
                and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            skip.add(id(body[0].value))
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in _NOT_VOCAB for t in node.targets):
            skip.update(id(n) for n in ast.walk(node.value))
        if isinstance(node, ast.FormattedValue) and node.format_spec is not None:
            skip.update(id(n) for n in ast.walk(node.format_spec))
        if isinstance(node, ast.Call) and not _dict_call(node):
            for kw in node.keywords:
                skip.add(id(kw))
                if isinstance(kw.value, (ast.Constant, ast.JoinedStr)):
                    skip.update(id(n) for n in ast.walk(kw.value))
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            out.append(node.value)
        elif isinstance(node, ast.keyword) and node.arg and id(node) not in skip:  # dict(key=...) / .update(key=...)
            out.append(node.arg)
    return tuple(out)


@functools.lru_cache(maxsize=1)
def _closed_tokens() -> frozenset[str]:
    """이 파일의 문자열 상수에 나오는 토큰(보고서 키·문구의 닫힌 어휘) + matobserver 오류 코드."""
    out = {t.strip(".-+%").casefold() for v in _source_strings() for t in _V_SPLIT.split(v)}
    out |= {c.casefold() for c in error_codes()}
    out.discard("")
    return frozenset(out)


@functools.lru_cache(maxsize=1)
def error_codes() -> frozenset[str]:
    """matobserver 오류·경고 코드(공개 저장소의 상수 값)."""
    try:
        from matobserver.core import errors

        return frozenset(v for k, v in vars(errors).items() if k.isupper() and isinstance(v, str)
                         and re.fullmatch(r"[A-Z][A-Z0-9_]{2,60}", v))
    except Exception:  # noqa: BLE001
        return frozenset()


def closed_text(s: str) -> bool:
    """문장의 모든 토큰이 닫힌 어휘·닫힌 형식인가(규칙표 머리말 참고). 날짜·시각(`_DATE_TIME`: 2026-12-02,
    2026-12-02T10:00:00+09:00, 10:00:00.12)은 `sanitize_line`과 같이 닫힌 형식으로 받는다."""
    closed = _closed_tokens()
    s = _drop_log_dates(s)
    for tok in _V_SPLIT.split(_PLACEHOLDER.sub(" ", _DATE_TIME_IN_TEXT.sub(" ", _ISO.sub(" ", s)))):
        t = tok.strip(".-+%")
        if not t or (len(t) == 1 and t.isascii()) or t.casefold() in closed:
            continue
        if re.search(r"\d{%d,}" % (_MAX_INT_DIGITS + 4), t):
            return False  # 숫자 토큰도 지나치게 긴 것(일련번호 꼴)은 받지 않는다(바이트 수는 12자리까지)
        if _NUM.fullmatch(t) or _VERSION_TOKEN.fullmatch(t) or _REVISION.fullmatch(t) or _DOTNUM.fullmatch(t) or closed_name(t):
            continue
        return False
    return True


def _loose_tokens(s: str) -> set[str]:
    """닫힌 어휘가 아닌 토큰(숫자·버전·이름 문법 꼴) — 엄격 잔류 검사가 민감 값과 비교하는 대상. 한 글자 토큰은 뺀다."""
    closed = _closed_tokens()
    return {t for t in (tok.strip(".-+%").casefold() for tok in _V_SPLIT.split(normalize_text(s)))
            if len(t) > 1 and t not in closed}


def _term_form(s: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z ]{1,80}", s)) and s.replace(" ", "").lower() in ("normaltermination", "errortermination")


def _in(allowed: Iterable[str]) -> Callable[[str], bool]:
    allowed = frozenset(allowed)
    return lambda s: s in allowed


def _rx(rx: re.Pattern[str]) -> Callable[[str], bool]:
    return lambda s: bool(rx.fullmatch(s))


#: 필드별 규칙표. 경로는 `/`로 이은 키, `*` = 임의의 키 하나(글롭), `#` = 목록 원소.
FIELD_RULES: tuple[tuple[str, Callable[[str], bool]], ...] = (
    ("schema", _in({REPORT_SCHEMA})),
    ("generated_utc", _rx(_ISO)), ("ended_utc", _rx(_ISO)),
    ("label", _in(LABELS)),
    ("environment/os", _rx(_OS_RX)), ("environment/machine", _in(MACHINES)),
    ("environment/python", lambda s: s == "other" or bool(_DOTNUM.fullmatch(s))),
    ("environment/*_version", lambda s: s == "other" or bool(_DOTNUM.fullmatch(s))),
    ("environment/git_commit", _rx(_HEX12)),
    ("environment/license_env/*", _in(LICENSE_ENV_VALUES)),
    ("config/script/extension", _in({"." + e for e in FILE_EXTS})),
    ("config/batch_command/launcher", _in(KNOWN_LAUNCHERS | {"{script}", "other"})),
    ("config/batch_command/placeholders/#", _in(PLACEHOLDER_KEYS)),
    ("config/batch_env/known/*", _in(ENV_STATES)),
    ("config/solver.lsdyna.mode", _in({"smp", "mpp", "other"})),
    ("config/solver.lsdyna.precision", _in({"single", "double", "other"})),
    ("config/solver.keep_d3plot", _in({"all", "best", "none", "other"})),
    ("config/solver.keep_all_files", _in({"other"})),
    ("lsdyna/reason", _in(REASONS)), ("lsdyna/version", lambda s: s == "other" or version_form(s)),
    ("cases/*/describe", closed_text), ("cases/*/state", _in(STATES)), ("cases/*/mode_used", _in(MODES)),
    ("cases/*/output_rule", _in(OUTPUT_RULES)),
    ("cases/*/solver_version", lambda s: s == "other" or version_form(s)),
    ("cases/*/warning_codes/#", lambda s: s == "other" or s in error_codes()),
    ("cases/*/exception", _in(EXC_NAMES)), ("cases/*/skipped", _in(STOP_REASONS)),
    ("cases/*/started_utc", _rx(_ISO)), ("cases/*/ended_utc", _rx(_ISO)),
    ("cases/*/*judge/verdict", _in(VERDICTS)),
    ("cases/*/*judge/version", lambda s: s == "other" or version_form(s)),
    ("cases/*/*log_probes/*/examples/#", closed_text),
    ("cases/*/*log_probes/*/forms/#", _term_form),
    ("cases/*/*log_probes/version_line/captures/#/version", _rx(_VERSION_TOKEN)),
    ("cases/*/*log_probes/version_line/captures/#/revision", _rx(_REVISION)),
    ("cases/*/*log_probes/version_line/captures/#/mode", _in({"smp", "mpp"})),
    ("cases/*/*log_probes/version_line/captures/#/precision", _in({"s", "d", "single", "double"})),
    ("cases/*/*logs/*/head/#", closed_text), ("cases/*/*logs/*/tail/#", closed_text),
    ("cases/*/binout/files/#/name", is_safe_filename), ("cases/*/binout/error", _in(BINOUT_ERRORS)),
    ("cases/*/binout/blocks/*/error", _in(EXC_NAMES)), ("cases/*/binout/blocks/*/*/error", _in(EXC_NAMES)),
    ("cases/*/binout/blocks/*/*/dtype", _in(DTYPES)), ("cases/*/binout/blocks/*/*/type", _in(VALUE_TYPES)),
    ("cases/*/binout/required_missing/*/#", closed_name),
    ("cases/*/steps/source", _in(STEP_SOURCES)),
    ("cases/*/extract/curves/#", lambda s: s == "other" or closed_name(s)),
    ("cases/*/extract/scalars/#", lambda s: s == "other" or closed_name(s)),
    ("cases/*/extract/error", _in(EXC_NAMES)),
    ("cases/*/disk/largest_files/#/name", is_safe_filename),
    ("disk/work/error", _in(EXC_NAMES)),
    ("judgement/#/id", _in(JUDGE_IDS)), ("judgement/#/title", closed_text), ("judgement/#/status", _in(STATUSES)),
    ("judgement/#/detail", closed_text),
    ("masking/leak_check/#", closed_text),
    # (1.8, G3-17) 결과 JSON 에서 꺼낸 열거 값(수·불리언 외 문자열은 이것뿐)
    ("elastic_joint_gate/kinds/*/*/method", _in(ELASTIC_METHODS)),
    ("elastic_joint_gate/kinds/*/*/used_source", _in(E_SOURCES)),
    ("elastic_joint_gate/kinds/*/*/joint_reason", _in(JOINT_REASONS)),
    # (1.8, G3-18)
    ("elastic_friction/verdict", _in(EF_VERDICTS)), ("elastic_friction/rows/#/skipped", _in(STOP_REASONS)),
    ("elastic_friction/rows/#/grid", _in(EF_GRIDS)), ("elastic_friction/rows/#/state", _in(STATES)),
    ("elastic_friction/rows/#/mode_used", _in(MODES)), ("elastic_friction/rows/#/exception", _in(EXC_NAMES)),
)


CASE_NAMES = frozenset({"error_deck", "bending", "compression", "compression_dense", "compression_region"})
LICENSE_ENV_NAMES = ("LSTC_LICENSE", "LSTC_LICENSE_SERVER", "LSTC_FILE", "ANSYSLMD_LICENSE_FILE", "ANSYSLI_SERVERS",
                     "LM_LICENSE_FILE", "LSTC_LICENSE_SERVER_PORT")
DISK_KINDS = frozenset({"binout", "d3plot", "d3dump_restart", "log", "deck", "other"})
WATCH_KEYS = frozenset({"run_log", "solver_log", "binout", "d3plot"})


def _block_key(k: str) -> bool:
    return all(closed_name(p) for p in k.split("/"))


#: 키가 데이터에서 오는 사전(경로 꼴 → 허용 키). 그 밖의 사전 키는 이 도구가 코드에 적은 것이고 `closed_text`로 본다
KEY_RULES: tuple[tuple[str, Callable[[str], bool]], ...] = (
    ("cases", _in(CASE_NAMES)),
    ("config/batch_env/known", _in(KNOWN_ENV_NAMES)),
    ("environment/license_env", _in(LICENSE_ENV_NAMES)),
    ("cases/*/first_file_s", _in(WATCH_KEYS)),
    ("cases/*/disk/by_kind_bytes", _in(DISK_KINDS)), ("disk/work_total/by_kind_bytes", _in(DISK_KINDS)),
    ("cases/*/*logs", is_safe_filename),
    ("cases/*/binout/blocks", _block_key),
    ("cases/*/binout/blocks/*", lambda k: k in ("_state_dirs_listed", "_other_names", "error") or closed_name(k)),
    ("cases/*/binout/required_missing", closed_name),
    ("cases/*/extract/energy", closed_name),
    # (1.8) 결과 JSON 의 모듈러스 종류(고정 목록만 — 그 밖의 키는 싣지 않는다), 거부 사유별 개수
    ("elastic_joint_gate/kinds", _in(MODULUS_KINDS)),
    ("elastic_joint_gate/files/rejected", _in(RESULT_REJECTS)),
)


def _match(path: Sequence[str], pattern: str) -> bool:
    segs = pattern.split("/")
    return len(segs) == len(path) and all(fnmatch.fnmatchcase(p, s) for p, s in zip(path, segs))


def _rule_for(path: tuple[str, ...]) -> Callable[[str], bool] | None:
    return next((rule for pattern, rule in FIELD_RULES if _match(path, pattern)), None)


def _key_ok(path: tuple[str, ...], key: str) -> bool:
    rule = next((r for pattern, r in KEY_RULES if _match(path, pattern)), None)
    return closed_text(key) and (rule is None or rule(key))


def validate_report(report: Any) -> list[tuple[str, str]]:
    """규칙표 위반 목록 (경로, 종류). 종류: `key`(닫힌 어휘가 아니거나 그 사전의 키 목록 `KEY_RULES`에 없는 키),
    `unlisted_field`(표에 없는 문자열 필드), `format`(규칙에 맞지 않는 값). 경로는 닫힌 키만 보여 주고(아니면 `?`),
    문제 된 키·값 자체는 싣지 않는다."""
    out: list[tuple[str, str]] = []

    def walk(o: Any, path: tuple[str, ...], shown: tuple[str, ...]) -> None:
        if isinstance(o, Mapping):
            for k, v in o.items():
                k = str(k)
                ok = _key_ok(path, k)
                if not ok:
                    out.append(("/".join(shown) or "(top)", "key"))
                walk(v, path + (k,), shown + ((k if ok else "?"),))
        elif isinstance(o, (list, tuple)):
            for v in o:
                walk(v, path + ("#",), shown + ("#",))
        elif isinstance(o, str):
            rule = _rule_for(path)
            if rule is None:
                out.append(("/".join(shown), "unlisted_field"))
            elif not rule(o):
                out.append(("/".join(shown), "format"))

    walk(report, (), ())
    return out


@functools.lru_cache(maxsize=1)
def _own_words() -> frozenset[str]:
    """이 스크립트의 문자열 상수(독스트링 제외)에 나오는 낱말(보고서 키·문구). 환경에서 얻은 「조각」이 이와 같으면
    민감 값으로 보지 않는다."""
    return frozenset(w.lower() for v in _source_strings() for w in re.split(r"[^0-9A-Za-z\uac00-\ud7a3]+", v) if w)


# ---- 민감 값 수집 ------------------------------------------------------------------------
DERIVED = "redacted"  # 라벨: 환경변수·경로에서 나눈 조각. 그 밖의 라벨(user, host, domain, masked)은 식별 문자열
#: 버전·숫자 꼴 조각(3.12.7, R16.1.0, v241, 900m)은 식별 정보가 아니고 보고서의 버전 값과 겹친다 → 조각에서 뺀다
#: (단 `포트@호스트`·`호스트:포트`의 호스트 자리와 서버·노드 이름 변수의 값(`_host_tokens`)은 이 필터를 건너뛴다 — `r750`)
_VERSIONISH = re.compile(r"[vVrR]?\d+(?:[._-]\d+)*[A-Za-z]?")
#: 점 표기 값(FQDN·도메인·파일명)에서 민감 조각으로 보지 않는 일반 마디: 흔한 최상위 도메인·사내망 접미사(`GTLDS`:
#: local, lan, corp, internal …), 파일 확장자, 그 밖의 일반 마디
GENERIC_LABELS = GTLDS | FILE_EXTS | frozenset({"www", "lic", "dat", "dll", "domain"})
#: 도메인 값의 2자 마디 가운데 빼는 것: 알려진 2단계 접미사(co.kr, ac.jp, or.kr, go.kr, ne.jp, re.kr …)
SECOND_LEVEL_LABELS = frozenset("ac co or go ne re pe ed gr ad nm mil gen ltd plc sch nhs nic gob".split())
#: `포트@호스트`(FlexLM `27000@srv`), `호스트:포트`의 호스트 자리
_PORT_AT_HOST = re.compile(r"(?<![\w.-])\d{1,5}@([A-Za-z0-9][\w.-]*)", re.ASCII)
_HOST_COLON_PORT = re.compile(r"(?<![\w.-])([A-Za-z0-9][\w.-]*):\d{1,5}(?![\w.:])", re.ASCII)
#: 이름에 이 낱말이 든 환경변수는 값 전체도 민감 값으로 넣는다(표준 밖 이름 `LSDYNA_LIC`, `SITE_KEY` 포함)
_ENV_WHOLE_VALUE_NAME = re.compile(r"(?i)lic|server|host|token|key|secret|pass")
#: 이름에 이 낱말이 든 환경변수(라이선스 서버, HPC·MPI 노드·호스트 목록: `LM_LICENSE_FILE`, `CCP_NODES`,
#: `CCP_SCHEDULER`, `SLURM_NODELIST`, `LSB_MCPU_HOSTS` …)의 값은 서버·노드 이름 목록으로 본다(`_host_tokens`)
_ENV_HOST_NAME = re.compile(r"(?i)lic|server|host|node|scheduler|cluster")
#: 서버·노드 목록의 항목(`; , 공백`으로 나눈 것 — 대괄호 호스트 목록 `cn[01-03,07]` 안의 쉼표는 나누지 않는다)과 항목 안 구분자
_HOST_ENTRY = re.compile(r"(?:\[[^\[\]]*\]|[^;,\s])+")
_HOST_PART_SEP = re.compile(r"[@:=|\"'()<>]+")
_HOSTLIST_RANGE = re.compile(r"\[([0-9][0-9,\-]*)\]")
_HOSTLIST_LIMIT = 256  # 대괄호 호스트 목록을 펼치는 최대 이름 수. 넘으면 펼치지 않고 접두사+숫자 패턴(라벨 `RANGE`)으로
#: 라벨: 펼치기에 너무 큰 대괄호 호스트 목록(`n[0-300]`). 값은 목록 그대로이고, 치환·검사는 각 대괄호 자리를 숫자열로 본
#: 패턴(`n` + 숫자 → `n0`·`n17`·`n300`, 목록 꼴 `n[0-300]` 자체도)으로 한다(`_value_core`). 자리표시는 `<redacted>`
RANGE = "range"
#: UNC 경로(`\\서버\공유`, `\\?\UNC\서버\…`, `//서버/공유`)와 URL(`https://서버/…`)의 서버 자리 — 호스트 자리로 본다
_UNC_OR_URL_HOST = re.compile(r"(?:(?<![^\s;,=\"'(])[\\/]{2}(?:\?[\\/]+UNC[\\/]+)?|(?<![\w+.-])[A-Za-z][\w+.-]*://(?:[^\s/\\@\"']*@)?)"
                              r"([^\s\\/;,:@\"'?#()]+)")
#: 배치 명령 인자·배치 환경 값에서 민감 값으로 보지 않는 실행 파일 이름(고정 목록: 실행기·MPI 실행기·LS-DYNA 실행 파일)
KNOWN_EXECUTABLES = KNOWN_LAUNCHERS | frozenset("""mpirun.exe smpd smpd.exe srun lsdyna lsdyna.exe ls-dyna ls-dyna.exe
    lsdyna_sp lsdyna_dp lsdyna_sp.exe lsdyna_dp.exe lsdyna_mpp lsdyna_smp lsdyna_mpp.exe lsdyna_smp.exe lsdyna_mpp_sp
    lsdyna_mpp_dp lsdyna_mpp_sp.exe lsdyna_mpp_dp.exe lsdyna_smp_sp lsdyna_smp_dp lsdyna_smp_sp.exe lsdyna_smp_dp.exe
    l2a l2a.exe""".split())
#: 배치 인자 토큰 가운데 숫자로 보는 꼴: 숫자·구분자뿐(`4`, `-4`, `x2`), 단위 붙은 숫자(`900m`, `2000mb`), 점 버전(`R16.1.0`,
#: `3.12`), LS-DYNA 주 버전(`R16` — R0–R19). 그 밖의 버전 꼴 이름(`r750`, `r75`, `v241`, `zbox8`)은 넣는다
_ARG_NUMBER = re.compile(r"[xX]?[\d.\-]+|\d+(?:\.\d+)?[kKmMgGtT]?[bBwW]?|[vVrR]?\d+(?:[._]\d+)+|[rR]1?\d")
#: OpenMP·MPI·MKL 튜닝 변수(접두사). 값은 고정 키워드·숫자라 이름이 아니다 — 이름의 마디(`_`로 나눈 것)가 LIC 로 시작하거나
#: 서버·호스트·노드·사용자·키·비밀번호·토큰·비밀·인증 낱말을 담은 변수(`I_MPI_HYDRA_HOST_FILE`,
#: `OMPI_MCA_orte_default_hostfile`, `MKL_USER`, `I_MPI_AUTH_KEY`)는 튜닝 변수로 보지 않는다
#: (`_ENV_HOST_NAME`의 부분 문자열 `lic`이 걸리는 `OMP_WAIT_POLICY`는 튜닝 변수)
_TUNING_ENV = re.compile(r"(?i)(?:OMP|GOMP|KMP|I_MPI|MKL|MSMPI|MPICH|OMPI_MCA|MV2|OPENBLAS)_")
_TUNING_HOST_PART = re.compile(
    r"(?i)(?:^|_)(?:lic|[a-z0-9]*(?:server|host|node|scheduler|cluster|user|key|pass|token|secret|auth))")
#: 배치 명령 인자에서 환경변수를 넘기는 옵션(`-genv 이름 값`: Intel MPI·MPICH·MS-MPI, `-env 이름 값`: MS-MPI·MPICH, 앞 글자 `/`도).
#: Open MPI `-x 이름=값`은 `이름=값` 꼴 인자로 본다(`_arg_env_pairs`)
_ENV_FLAGS = frozenset({"-genv", "-env", "/genv", "/env"})
#: 튜닝 변수 값의 영어 키워드(고정 목록, 소문자). 이것과 숫자 꼴(`_TUNING_NUMBER`)은 민감 조각으로 넣지 않는다 — `close`가
#: `closed`를, `core`가 `tests/unit/core`를 가리지 않게. 목록 밖 낱말은 그대로 넣는다(이름일 수 있다)
TUNING_KEYWORDS = frozenset("""
    true false yes no on off enable enabled disable disabled none default auto all
    primary master close spread threads cores sockets numa_domains ll_caches active passive
    static dynamic guided monotonic nonmonotonic mandatory verbose noverbose warnings nowarnings respect norespect
    granularity fine thread core tile die module socket node numa duplicates noduplicates compact scatter balanced
    explicit logical physical proclist reset noreset infinite serial turnaround throughput hyper
    cache cache1 cache2 cache3 omp platform range bunch shift map grain allcores allsocks
    shm ofi tcp dapl tmi ofa mlx verbs psm2 psm3 efa ssh rsh pdsh pbsdsh slurm lsf sge pbs fork service jmi
    intel gnu tbb pgi sequential lp64 ilp64 compatible strict sse2 ssse3 sse4_1 sse4_2 avx avx2 avx512 avx512_e1
    hydra
    """.split())
#: 튜닝 변수 값의 숫자 꼴: 16진 마스크(`0xff`), 숫자+단위 한 글자(`KMP_HW_SUBSET: 1s,4c,2t`)
_TUNING_NUMBER = re.compile(r"0[xX][0-9A-Fa-f]+|\d+[A-Za-z]?")


def _plain_word(s: str) -> bool:
    """흔한 경로·환경 이름과 로그 어휘(`VOCAB`)뿐 — 이 도구의 낱말(`_own_words`·`_closed_tokens`) 예외는 없다. 서버·노드
    이름 변수의 값(`_host_tokens`: 조각과 FQDN 마디)과 식별 문자열(사용자·호스트·도메인)의 도메인 마디에 쓴다: 보고서
    낱말(`region`, `toe`, 2자 `dx`)과 같은 서버·마디 이름도 가린다(보고서 검사는 닫힌 어휘 토큰을 세지 않으므로 막히지 않는다)."""
    low = s.lower()
    return low in _COMMON_PARTS or low in VOCAB


def _common_word(s: str) -> bool:
    """흔한 경로·환경 이름, 로그 어휘, 이 도구의 낱말 — 민감 조각으로 보지 않는다(보고서 어휘와 겹쳐 오탐을 만든다).
    경로·그 밖 환경변수 조각, 배치 명령 인자·배치 환경 값에 쓴다(2자 도구 낱말도 빠진다)."""
    low = s.lower()
    return _plain_word(s) or low in _own_words() or low in _closed_tokens()


def _tuning_var(name: str) -> bool:
    """OpenMP·MPI·MKL 튜닝 변수인가(`OMP_PROC_BIND`, `KMP_AFFINITY`, `I_MPI_PIN_DOMAIN` …, 서버·노드 마디가 든 이름 제외)."""
    return bool(_TUNING_ENV.match(name)) and not _TUNING_HOST_PART.search(name)


def _drop_tuning_words(name: str, tokens: Iterable[str]) -> list[str]:
    """튜닝 변수(`_tuning_var`)면 값 조각 가운데 고정 키워드(`TUNING_KEYWORDS`)·숫자 꼴(`_TUNING_NUMBER`)을 뺀다."""
    if not _tuning_var(name):
        return list(tokens)
    return [t for t in tokens if t.lower() not in TUNING_KEYWORDS and not _TUNING_NUMBER.fullmatch(t)]


def _arg_env_pairs(args: Sequence[str]) -> list[tuple[str, str]]:
    """배치 명령 인자 → (변수 이름, 인자). `-genv 이름 값`·`-env 이름 값`(`_ENV_FLAGS`)의 값과 `이름=값` 꼴 인자(`-x 이름=값`,
    `-genv 이름=값` 포함)는 그 변수 이름과 짝짓는다 — 튜닝 변수면 `_drop_tuning_words`가 키워드·숫자 꼴을 뺀다
    (`-genv I_MPI_PIN_DOMAIN core`의 `core`). 나머지 인자는 이름 없이(""). 한 인자에 공백으로 이어 쓴 꼴도 같다."""
    out: list[tuple[str, str]] = []
    want: str | None = None  # None: 보통 인자, "": 옵션 뒤 이름 자리, 그 밖: 그 변수의 값 자리
    for a in args:
        words = a.split()
        for w in words if len(words) > 1 and any(x.lower() in _ENV_FLAGS for x in words) else [a]:
            name, eq, _val = w.partition("=")
            if want:
                out.append((want, w))
                want = None
                continue
            if want == "" and not eq:
                out.append(("", w))
                want = name
                continue
            want = "" if w.lower() in _ENV_FLAGS else None
            out.append((name if eq else "", w))
    return out


def _dotted_labels(value: str, short: bool = False) -> list[str]:
    """점 표기 값의 3자 이상 마디(대소문자 그대로): 일반 최상위 도메인·사내망 접미사·확장자(`GENERIC_LABELS`)와 숫자뿐인
    마디는 뺀다. `RND.ZETACORP.LOCAL` → RND, ZETACORP.
    `short`(도메인 값: 사용자·호스트 도메인, 이 PC의 FQDN, 서버·노드 이름 변수의 FQDN): 2자 마디(2음절 한글 포함)도 넣는다 —
    마지막 마디(최상위 도메인 `kr`·`한국`)와 알려진 2단계 접미사(`SECOND_LEVEL_LABELS`: co, ac, or …)만 뺀다.
    `RND.LG.LOCAL` → RND, LG."""
    labs = value.split(".")
    out = []
    for i, lab in enumerate(labs):
        low = lab.lower()
        if not lab or low in GENERIC_LABELS or lab.replace("-", "").isdigit():
            continue
        if len(lab) >= 3 or (short and len(lab) == 2 and i < len(labs) - 1 and low not in SECOND_LEVEL_LABELS):
            out.append(lab)
    return out


def _hostlist_count(tok: str) -> int:
    """대괄호 호스트 목록을 펼쳤을 때의 이름 수(대괄호마다 범위 길이의 곱)."""
    total = 1
    for m in _HOSTLIST_RANGE.finditer(tok):
        n = 0
        for part in m.group(1).split(","):
            lo, _sep, hi = part.partition("-")
            if lo.isdigit():
                n += max(0, (int(hi) if hi.isdigit() else int(lo)) - int(lo) + 1)
        total *= max(n, 1)
    return total


def _expand_hostlist(tok: str) -> list[str]:
    """SLURM·PBS 대괄호 호스트 목록 `cn[01-03,07]` → cn, cn01, cn02, cn03, cn07(자릿수 유지, 대괄호가 여럿이면 차례로).
    펼친 이름이 `_HOSTLIST_LIMIT`개를 넘으면 펼치지 않고 첫 대괄호 앞 접두사와 목록 그대로(`n[0-300]` → n, n[0-300]:
    호출자가 라벨 `RANGE`의 패턴으로 넣는다). 대괄호 목록이 없으면 그대로."""
    m = _HOSTLIST_RANGE.search(tok)
    if not m:
        return [tok]
    head, tail = tok[:m.start()], tok[m.end():]
    out = [head] if head else []
    if _hostlist_count(tok) > _HOSTLIST_LIMIT:
        return out + [tok]
    for part in m.group(1).split(","):
        lo, _sep, hi = part.partition("-")
        if not lo.isdigit():
            continue
        for n in range(int(lo), (int(hi) if hi.isdigit() else int(lo)) + 1):
            out += _expand_hostlist(f"{head}{str(n).zfill(len(lo))}{tail}")
    return out


def _range_literals(v: str) -> list[str]:
    """범위 값(`RANGE`)의 대괄호 밖 글자 조각(`rack[1-20]-n[0-300]` → rack, -n, '')."""
    return _HOSTLIST_RANGE.split(v)[::2]


def _is_range_value(tok: str) -> bool:
    """펼치지 않은 범위 토큰이고, 대괄호 밖에 글자가 있다(숫자뿐인 패턴은 모든 숫자를 가리므로 만들지 않는다)."""
    return bool(_HOSTLIST_RANGE.search(tok)) and any(c.isalpha() for c in "".join(_range_literals(tok)))


def _unc_hosts(value: str) -> list[str]:
    """UNC 경로·URL 의 서버 자리(`\\\\r750\\share` → r750). 숫자·점뿐인 IP 는 뺀다(IP 규칙이 가린다)."""
    hosts = [m.group(1).strip(".") for m in _UNC_OR_URL_HOST.finditer(value or "")]
    return [h for h in hosts if h and not re.fullmatch(r"[\d.]+", h)]


def _name_tokens(value: str, args: bool = False) -> list[str]:
    """값 → 이름 조각(버전 꼴 필터 없이). `; , 공백`으로 나눈 항목 가운데 경로 꼴(`\\`·`/` 포함: 서버 자리(UNC·URL)만
    넣고 나머지는 `_pieces`가 경로 조각으로 넣는다)이 아닌 것을 `@ : = |` 등으로 다시 나눈 모든 조각. 숫자뿐인 조각(포트·
    개수·`x2`)·흔한 낱말·1글자·자리표시(`{ncpu}`)는 뺀다. FQDN 은 통째로와 마디(`short`). 펼치기에 너무 큰 대괄호 목록은
    목록 그대로(라벨 `RANGE`로 넣는다).
    `args`(배치 명령 인자·배치 환경 값): `키=값`의 키, 옵션 플래그(`-x`, `--x`), 숫자 꼴(`_ARG_NUMBER`: 단위 붙은 숫자 `900m`,
    점 버전, LS-DYNA 주 버전 `R16`), 알려진 실행 파일 이름(`KNOWN_EXECUTABLES`)과 이 도구의 낱말(`_common_word`, 2자 포함)도
    뺀다. 서버·노드 이름 변수의 값(`args` 아님 — `_host_tokens`)은 조각·FQDN 마디 모두 이 도구의 낱말 예외 없이(`_plain_word`)
    넣는다."""
    out: list[str] = []

    def add(tok: str, server: bool = False) -> None:
        common = _common_word if args else _plain_word
        tok = tok.strip(".[]-_")
        if len(tok) < 2 or not any(c.isalnum() for c in tok) or re.fullmatch(r"[xX]?[\d.\-]+", tok) or "{" in tok \
                or "}" in tok or common(tok):
            return
        if args and not server and (_ARG_NUMBER.fullmatch(tok) or tok.lower() in KNOWN_EXECUTABLES):
            return
        out.append(tok)
        if "." in tok:
            out.extend(lab for lab in _dotted_labels(tok, short=True) if len(lab) <= 2 or not common(lab))

    for entry in _HOST_ENTRY.findall(value or ""):
        if "\\" in entry or "/" in entry:
            for h in _unc_hosts(entry):
                add(h, server=True)
            continue
        if args:
            key, eq, val = entry.partition("=")
            if eq and re.fullmatch(r"-{0,2}[A-Za-z_][\w.-]*", key):
                entry = val
        for part in _HOST_PART_SEP.split(entry):
            if args and (part.startswith("-") or part.lower() in KNOWN_EXECUTABLES):
                continue
            for tok in _expand_hostlist(part):
                if _is_range_value(tok):
                    out.append(tok.strip(".-_"))
                else:
                    add(tok)
    return out


def _host_tokens(value: str) -> list[str]:
    """서버·노드 이름 변수(`_ENV_HOST_NAME`)의 값 → 이름 조각(`_name_tokens`): `@r750`, `27000@r750,r760`, `1055@r750:r760`,
    `r750;r760`, `2 cn01 4 cn02 4`, `\\\\r750\\lic`의 서버 자리. 파일 경로(`PBS_NODEFILE`)는 내용을 읽지 않는다."""
    return _name_tokens(value)


def _arg_tokens(value: str) -> list[str]:
    """배치 명령 인자·배치 환경 값(이름 무관) → 이름 조각(`_name_tokens(args=True)`): `-hosts 2 r750 4`의 r750,
    `MACHINES: r760 zbox8`, `-host=r750`, `lic=31010@licbox9`."""
    return _name_tokens(value, args=True)


def _host_positions(value: str) -> list[str]:
    """`포트@호스트`·`호스트:포트`·UNC·URL 의 서버 자리(숫자·점뿐인 IP 는 뺀다 — IP 규칙이 가린다)."""
    hosts = [m.group(1) for rx in (_PORT_AT_HOST, _HOST_COLON_PORT) for m in rx.finditer(value or "")]
    return [h.strip(".") for h in hosts if not re.fullmatch(r"[\d.]+", h.strip("."))] + _unc_hosts(value)


def _pieces(value: str) -> list[str]:
    """환경변수·설정 값을 조각(서버 이름, 경로 구성 요소 등)으로 나눈다. 점 표기 조각은 통째로와 3자 이상 마디 모두
    (`_dotted_labels`). 흔한 이름·이 도구의 낱말·짧은 조각은 빼고, 숫자·버전 꼴은 호스트 자리(`_host_positions`: 포트 앞뒤,
    UNC·URL 의 서버 마디)가 아니면 뺀다."""
    out = []
    hosts = {h.lower() for h in _host_positions(value)}
    hosts |= {lab.lower() for h in list(hosts) for lab in _dotted_labels(h)}
    for piece in re.split(r"[;,\s@=|:\\/\"']+", value or ""):
        piece = piece.strip(".")
        for cand in ([piece, *_dotted_labels(piece)] if "." in piece else [piece]):
            if len(cand) < 3 or _common_word(cand) or (_VERSIONISH.fullmatch(cand) and cand.lower() not in hosts):
                continue
            if "{" in cand or "}" in cand or cand.startswith("<") or re.fullmatch(r"[\d.]+", cand):
                continue
            out.append(cand)
    return out


def _token_label(tok: str) -> str:
    """이름 조각의 라벨: 펼치지 않은 대괄호 목록이면 `RANGE`, 아니면 `DERIVED`."""
    return RANGE if _is_range_value(tok) else DERIVED


def _value_core(label: str, v: str) -> str:
    """민감 값의 정규식 본문(경계 없이). `RANGE`는 대괄호 자리를 숫자열(또는 목록 꼴 그대로)로 본 패턴."""
    if label == RANGE:
        return r"(?:\d+|\[[0-9,\-]*\])".join(re.escape(p) for p in _range_literals(v))
    return re.escape(v)


def _whole_value(value: str) -> str | None:
    """이름이 `_ENV_WHOLE_VALUE_NAME`에 걸린 환경변수의 값 전체(따옴표·공백 제거). 3자 미만, 숫자·점뿐(포트·IP),
    자리표시, 흔한 낱말(`network`, `ansys`)이면 None."""
    v = (value or "").strip("\"' ")
    if len(v) < 3 or re.fullmatch(r"[\d.]+", v) or re.fullmatch(r"\{[^{}]*\}", v) or _common_word(v):
        return None
    return v


def collect_sensitive(env: Mapping[str, str] | None = None, cfg: Any = None, extra_terms: Iterable[str] = (),
                      extra_values: Iterable[str] = (), probe_machine: bool = True) -> list[tuple[str, str]]:
    """(라벨, 값) 목록. 사용자·호스트·도메인·`--mask` 단어는 길이와 무관하게(점 표기 호스트·도메인은 첫 마디와, 최상위
    도메인·2단계·일반 접미사를 뺀 마디 — 2자 마디 포함 — 도 같은 라벨로), 그 밖(홈 경로 구성 요소, 서버·토큰 환경변수 값,
    배치 스크립트 경로·배치 환경 값)은 3자 이상 조각(라벨 `redacted`)으로 넣는다. 서버·노드 이름 변수(`_ENV_HOST_NAME`:
    LIC·SERVER·HOST·NODE·SCHEDULER·CLUSTER)의 값과 배치 명령 인자·배치 환경 값(이름 무관 — 숫자·옵션 플래그·알려진 실행 파일
    이름 제외)은 버전 꼴이어도, 2자여도 이름 조각으로 넣는다(`_host_tokens`, `_arg_tokens`). UNC·URL 의 서버 자리도 버전 꼴
    필터 없이. 펼치기에 너무 큰 대괄호 목록은 라벨 `RANGE`(접두사+숫자 패턴). 이름에 LIC·SERVER·HOST·TOKEN·KEY·SECRET·
    PASS가 든 환경변수는 값 전체도 넣는다. 서버·노드 이름 변수의 값(조각·FQDN 마디)과 식별 문자열의 도메인 마디는 이 도구의
    낱말과 같아도 넣고(로그 어휘·흔한 이름만 뺀다, `_plain_word`), 그 밖의 조각·배치 인자는 이 도구의 낱말(2자 포함)도
    뺀다(`_common_word`)."""
    e = os.environ if env is None else env
    found: list[tuple[str, str]] = []

    def identity(label: str, v: str) -> None:
        found.append((label, v))
        if "." in v:  # FQDN·DNS 도메인: 첫 마디(호스트·NetBIOS 이름)와 가운데 마디(회사·부서 이름, 2자 `LG`·`제타` 포함)
            first = v.split(".")[0]
            if first:
                found.append((label, first))
            # 도메인 마디는 이 도구의 낱말(`region`)이어도 넣는다 — 로그 어휘·흔한 이름만 뺀다
            found.extend((label, lab) for lab in _dotted_labels(v, short=True) if len(lab) <= 2 or not _plain_word(lab))

    if probe_machine:
        for label, getter in (("host", socket.gethostname), ("host", platform.node), ("host", socket.getfqdn),
                              ("user", getpass.getuser)):
            try:
                v = getter()
            except Exception:  # noqa: BLE001 - 환경에 따라 조회가 실패할 수 있다
                continue
            if v and not v.lower().startswith("localhost"):
                identity(label, v)
        try:
            found += [(DERIVED, p) for p in _pieces(str(Path.home()))]
        except (OSError, RuntimeError):
            pass
    for label, key in _IDENTITY_ENV:
        v = (e.get(key) or "").strip("\\ ")
        if v:
            identity(label, v)
    for key, v in e.items():
        if not v:
            continue
        if _ENV_SENSITIVE_NAME.search(key):  # 튜닝 변수(`I_MPI_PIN_DOMAIN: core`)의 키워드·숫자 꼴은 빼고
            found += [(DERIVED, p) for p in _drop_tuning_words(key, _pieces(v))]
        if _ENV_HOST_NAME.search(key):  # `OMP_WAIT_POLICY`(부분 문자열 lic)는 튜닝 변수 — 키워드는 빼고
            found += [(_token_label(p), p) for p in _drop_tuning_words(key, _host_tokens(v))]
        if _ENV_WHOLE_VALUE_NAME.search(key):
            whole = _whole_value(v)
            if whole and _drop_tuning_words(key, [whole]):
                found.append((DERIVED, whole))
    if cfg is not None:
        vals: list[str] = []
        args: list[str] = []
        for key in ("solver.lsdyna.script", "solver.lsdyna.executable", "matnexus.base_url", "matnexus.token"):
            try:
                v = cfg.get(key)
            except Exception:  # noqa: BLE001
                v = None
            if isinstance(v, str):
                vals.append(v)
        for key in ("solver.lsdyna.batch_command", "solver.lsdyna.version_command"):
            try:
                v = cfg.get(key)
            except Exception:  # noqa: BLE001
                v = None
            args += [str(a) for a in (v or [])]
        named = _arg_env_pairs(args)  # `-genv I_MPI_PIN_DOMAIN core`의 값은 그 변수 이름과 짝지어(튜닝 규칙)
        try:
            for k, a in dict(cfg.get("solver.lsdyna.batch_env") or {}).items():
                named.append((str(k), str(a)))
                if _ENV_HOST_NAME.search(str(k)):  # 배치 환경의 라이선스 서버·노드 변수도 환경변수와 같이
                    found += [(_token_label(p), p) for p in _drop_tuning_words(str(k), _host_tokens(str(a)))]
        except Exception:  # noqa: BLE001
            pass
        # 배치 명령 인자·배치 환경 값(이름 무관): 이름 조각은 버전 꼴이어도(`_arg_tokens`), 경로 꼴이면 경로 조각도(`_pieces`).
        # OpenMP·MPI 튜닝 변수(`OMP_PROC_BIND: close`)의 키워드·숫자 꼴은 뺀다(`_drop_tuning_words`)
        for k, a in named:
            found += [(_token_label(p), p) for p in _drop_tuning_words(k, _arg_tokens(a))]
            if "\\" in a or "/" in a:
                vals.append(a)
        for v in vals:
            found += [(DERIVED, p) for p in _pieces(v)]
    found += [(DERIVED, p) for v in extra_values for p in _pieces(str(v))]
    found += [("masked", t.strip()) for t in extra_terms if t and t.strip()]
    seen: dict[str, tuple[str, str]] = {}
    for label, v in found:
        v = v.strip()
        if v and (v.casefold() not in seen or (seen[v.casefold()][0] == DERIVED and label != DERIVED)):
            seen[v.casefold()] = (label, v)
    return sorted(seen.values(), key=lambda t: (-len(t[1]), t[1]))


# ---- Masker ------------------------------------------------------------------------------
_SEG = r"[^\s\"'<>|*?:\\/\r\n]"
_QSEG = r"[^\"'<>|*?\r\n]"
_URL = re.compile(r"(?i)\b[a-z][a-z0-9+.-]{1,15}://[^\s\"'<>]*")
#: Windows 절대 경로의 시작: \\?\ 접두, 드라이브, UNC (역슬래시가 겹쳐 이스케이프된 것 포함)
_WIN_START = re.compile(r"(?<![A-Za-z0-9\\/])(?:[\\/]{2,}\?[\\/]+(?:UNC[\\/]+)?(?:[A-Za-z]:[\\/]+)?|[A-Za-z]:[\\/]+|[\\/]{2,}(?=[^\s\\/?]))")
_WIN_BODY = re.compile(rf"(?:{_SEG}+(?: {_SEG}+)*[\\/]+)*{_SEG}*")
_LINE_SUFFIX = re.compile(r":\d+\b")
_DOT_REL = re.compile(r"(?<![\w\\/.~:>-])(?:~|\.{1,2})(?:[\\/]+[\w.~+-]+)+[\\/]*")
_BS_REL = re.compile(r"(?<![\w\\/.~:>-])[\w.~-]+(?:\\+[\w.~-]+)+")
_POSIX_ABS = re.compile(r"(?<![\w.:/<>\\-])/(?:[\w.+@~-]+/)*[\w.+@~-]+")
_POSIX_ROOTS = frozenset("home usr opt var tmp etc mnt srv root Users data proc dev bin lib lib64 sbin run media Volumes".split())
_SLASH_REL = re.compile(r"(?<![\w/\\.<>~-])[\w.~-]+(?:/[\w.~-]+)+")
#: 앞쪽 고정 정규식(줄 길이에 선형): 토큰은 구분 문자 뒤에서만 시작한다(`(?<![^…])`), IP 후보는 `:`·`.` 구분 마디를
#: 겹치지 않게 나눈다(구분자가 한 가지로만 나뉘어 되돌아가기가 제곱으로 늘지 않는다)
_AT_TOKEN = re.compile(r"(?<![^\s\"'<>()\[\]{},;])[^\s\"'<>()\[\]{},;]*@[^\s\"'<>()\[\]{},;]*")
_IP_CAND = re.compile(r"(?<![\w.:])\[?(?:[0-9A-Fa-f]*[:.])+[0-9A-Fa-f]*\]?(?:%\w+)?(?![\w:])")
_HOST_PORT = re.compile(r"(?<![\w.<>/\\-])([A-Za-z][\w.-]*):(\d{2,5})(?![\w.:])")
_DOTTED = re.compile(r"(?<![\w.@/\\<-])[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?![\w-])")
_HEX = re.compile(r"(?<![A-Za-z0-9])[A-Fa-f0-9]{24,}(?![A-Za-z0-9])")
_PREFIXED_TOKEN = re.compile(r"\b(?:(?:ghp|gho|ghu|ghs|github_pat|sk|pat|mnx|glpat)[_-][A-Za-z0-9_-]{16,}"
                             r"|[a-z]{2,10}_[A-Za-z0-9]{20,})\b")
#: 점이 2개 이상인 점 표기 토큰의 첫 마디가 이것이면 코드(모듈·속성 경로, 설정 키)로 보고 호스트로 가리지 않는다.
#: pytest 출력에 나오는 패키지·표준 라이브러리·설정 최상위 키·시험 코드의 흔한 변수 이름(호스트 이름으로 흔하지 않은 것만)
CODE_HEADS = frozenset("""matobserver numpy np scipy pytest lasso gmsh pluggy yaml httpx fastapi pydantic uvicorn
    starlette anyio h5py pandas matplotlib psutil packaging setuptools tomllib ruamel
    importlib pathlib os sys json re subprocess collections typing dataclasses functools itertools threading
    concurrent multiprocessing asyncio unittest contextlib shutil tempfile inspect traceback ast builtins warnings
    abc enum math statistics urllib encodings codecs struct zipfile tarfile datetime argparse ipaddress unicodedata
    tests self cls solver alignment budget engine verify testspec matnexus api paths jobstore auth files artifacts
    worker runtime logging doctor registry recipes cli mesh geometry objective cases identifiability material result
    uncertainty spec prep prepared case settings ref info tok rep res cfg ss st ex rec raw report adapter mod obj
    exc excinfo monkeypatch capsys tmp_path request""".split())
#: 보이지 않는 문자: 제로폭·방향 제어·서식 문자, 한글 채움 문자(U+115F·U+1160·U+3164·U+FFA0), 크메르 모음(U+17B4·U+17B5),
#: 몽골 자형 선택자, 이체 선택자, 태그 문자, 점자 빈칸, C0·C1 제어 문자(탭·줄바꿈 제외)
_ZERO_WIDTH = re.compile("[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e"
                         "\u2060-\u206f\u2800\u3164\ufe00-\ufe0f\ufeff\uffa0\U000e0000-\U000e007f"
                         "\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
#: ANSI 이스케이프(CSI `ESC[31m`, OSC `ESC]…BEL`, 2글자 `ESC x`) — 낱말 중간에 든 색 코드도 지운다
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x9b[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b[@-_]")
#: JSON·파이썬 문자열의 `\uXXXX`(서로게이트 쌍 포함) 이스케이프 — 풀어서 검사한다. 앞의 역슬래시가 짝수 개일 때만
#: (`C:\\Users\\ubeef`의 `\\u`는 이스케이프된 역슬래시 + u)
_U_ESCAPE = re.compile(r"(?<!\\)((?:\\\\)*)\\u(?:(d[89ab][0-9a-f]{2})\\u(d[c-f][0-9a-f]{2})|([0-9a-f]{4}))",
                       re.IGNORECASE)
_LONG_TOKEN = re.compile(r"[A-Za-z0-9+=]{24,}")
#: 키 이름은 낱말 글자 묶음의 처음에서만 시작하고(`(?<![\w.-])`), 키 낱말은 미리보기(`(?=…)`)로 확인한다 — 긴 낱말
#: 묶음에서도 줄 길이에 선형
_SECRET_KV = re.compile(
    r"(?i)(?<![\w.-])(?=[\w.-]*?(?:token|secret|passw(?:or)?d|pwd|api[_-]?key|credential|auth))([\w.-]*)"
    r"([\"']?\s*[:=]\s*[\"']?)([^\s\"',;<][^\s\"',;]*)")
#: `_SECRET_KV`의 키 낱말(사전 검사용 — 대소문자 무시 정규식과 같게 `_prefold` 한 줄에서 찾는다)
_SECRET_KV_WORDS = ("token", "secret", "passw", "pwd", "api", "credential", "auth")
_BEARER = re.compile(r"(?i)\b(bearer|basic)(\s+)([^\s\"',;<][^\s\"',;]*)")
_SENSITIVE_KEY = re.compile(
    r"(?i)\b(licensed to|issued by|issued to|serial number|serial no|customer(?: id| name)?|host ?name|node ?name|"
    r"user ?name|login(?: name)?|company|organi[sz]ation|license server|license file|servers?)\b(\s*[:=])?")
_LICENSE_LINE = re.compile(r"(?i)licen[sc]|lmgrd|flexnet|flexlm|lstc_|ansyslmd|checkout")


def _unescape_u(m: re.Match[str]) -> str:
    if m.group(4):
        cp = int(m.group(4), 16)
        if 0xD800 <= cp <= 0xDFFF:
            return m.group(1)  # 짝 없는 서로게이트
    else:
        cp = 0x10000 + ((int(m.group(2), 16) - 0xD800) << 10) + (int(m.group(3), 16) - 0xDC00)
    return m.group(1) + (" " if cp in (0x0A, 0x0D) else chr(cp))  # 줄 구조는 바꾸지 않는다


def normalize_text(s: str) -> str:
    """마스킹과 검사 전 정규화: `\\uXXXX` 이스케이프를 풀고(겹친 것도 몇 번), 전각·호환 문자 변형(NFKC)을 바꾸고, ANSI
    이스케이프와 보이지 않는 문자(제로폭·방향 제어·한글 채움 문자·제어 문자)를 없앤다. 전각 kc, 사이에 제로폭 공백·색
    코드가 든 kc, `\\u006bc` → kc."""
    for _ in range(3):
        if "\\u" not in s and "\\U" not in s:
            break
        un = _U_ESCAPE.sub(_unescape_u, s)
        if un == s:
            break
        s = un
    s = unicodedata.normalize("NFKC", s)
    if "\x1b" in s or "\x9b" in s:
        s = _ANSI.sub("", s)
    return _ZERO_WIDTH.sub("", s)


def _ext_of(path: str) -> str:
    m = re.search(r"\.([A-Za-z0-9]{1,5})[\\/\"']*$", path)
    return f".{m.group(1).lower()}" if m and m.group(1).lower() in FILE_EXTS else ""


def _is_ip(tok: str) -> bool:
    t = tok.split("%")[0].strip("[]")
    for cand in {t, t.rstrip(".:"), re.sub(r"\]?:\d{1,5}$", "", tok.split("%")[0]).strip("[]")}:
        try:
            ipaddress.ip_address(cand)
            return True
        except ValueError:
            continue
    return False


def _many_label_host(labels: Sequence[str]) -> bool:
    """점이 2개 이상인 호스트 꼴(`srv01.rnd.acme`, `lic.cae.acme-internal`): 최상위 도메인 목록과 무관하게 호스트로 본다.
    첫 마디가 코드 머리말(`CODE_HEADS`: 모듈·속성 경로)이거나 한 글자이거나 숫자로 시작하면(버전 `10.2.0.dev3`), 또는
    마지막 마디가 숫자로 시작하면(버전) 호스트가 아니다."""
    return (len(labels) >= 3 and all(labels) and len(labels[0]) > 1 and labels[0][0].isalpha()
            and labels[0].lower() not in CODE_HEADS and labels[-1][0].isalpha()
            and labels[-1].lower() not in FILE_EXTS)


_HAS_LETTER = re.compile(r"[A-Za-z]")
_HAS_DIGIT = re.compile(r"\d")
#: pytest 노드 ID(`tests/a.py::TestX::test_y[param]`)의 `::이름`·`[매개변수]` 부분 — 시험 이름이라 긴 토큰으로 보지 않는다
_PYTEST_NAMES = r"(?:::[A-Za-z_]\w*)+"
_PYTEST_PARAMS = r"(?:\[[^\s\[\]]*\])?"
_PYTEST_NODE = re.compile(r"(?<=\.py)" + _PYTEST_NAMES + _PYTEST_PARAMS)
_PYTEST_NODE_SPLIT = re.compile(r"(%s)" % _PYTEST_NODE.pattern)
#: 노드 ID 의 파일 경로와 시험 이름(`tests/api/test_b3_auth.py::test_token_x` — `_PYTEST_NODE` 앞에 `/` 경로(가려진 뒤의
#: `<path>` 포함)가 붙은 꼴, 공백·줄 처음에서 시작). 매개변수 `[…]`는 넣지 않는다. 뒤가 공백·줄 끝이고 `:`·`=`가 이어지지 않을
#: 때만. 이 구간은 키 이름 규칙(`_SECRET_KV` — 파일명의 auth·token)과 라이선스·호스트 정보 줄 규칙(파일명·시험 이름의
#: license·hostname·customer)을 적용하지 않는다(Masker 와 잔류 검사 모두)
_PYTEST_NODE_ID = re.compile(r"(?<!\S)(?:<path>|[\w./-]*\w)\.py%s(?=%s(?:\s|$))(?!%s\s*[:=])"
                             % (_PYTEST_NAMES, _PYTEST_PARAMS, _PYTEST_PARAMS))
_PYTEST_NODE_ID_SPLIT = re.compile(r"(%s)" % _PYTEST_NODE_ID.pattern)


def _is_mixed_token(s: str) -> bool:
    return bool(_HAS_LETTER.search(s) and _HAS_DIGIT.search(s))


def _outside_pytest_ids(fn: Callable[[str], str], s: str) -> str:
    """pytest 노드 ID 의 시험 이름·매개변수 부분(`_PYTEST_NODE`) 밖에만 `fn`을 적용한다(긴 토큰 꼴 시험 이름을 남긴다)."""
    if ".py::" not in s:
        return fn(s)
    return "".join(p if i % 2 else fn(p) for i, p in enumerate(_PYTEST_NODE_SPLIT.split(s)))


def _blank_node_ids(s: str) -> str:
    """노드 ID 의 파일 경로·시험 이름(`_PYTEST_NODE_ID`)을 같은 길이의 공백으로 — 키 뒤 값의 검사용(위치는 그대로)."""
    return _PYTEST_NODE_ID.sub(lambda m: " " * len(m.group(0)), s) if ".py::" in s else s


def _node_id_spans(s: str) -> list[tuple[int, int]]:
    """노드 ID 의 파일 경로·시험 이름(`_PYTEST_NODE_ID`) 구간들."""
    return [m.span() for m in _PYTEST_NODE_ID.finditer(s)] if ".py::" in s else []


def _span_end(pos: int, spans: Sequence[tuple[int, int]]) -> int | None:
    """`pos`가 든 구간의 끝(없으면 None)."""
    return next((e for b, e in spans if b <= pos < e), None)


_NODE_PARAMS = re.compile(r"\[([^\s\[\]]*)\]")


def _sanitize_keep_node_ids(s: str) -> str:
    """라이선스·호스트 정보 줄 거르기(`sanitize_line`): pytest 노드 ID 의 파일 경로·시험 이름만 그대로 두고 매개변수(`[…]` —
    대괄호는 남기고 안을 거른다)와 노드 ID 밖은 고정 어휘로 거른다."""
    if ".py::" not in s:
        return sanitize_line(s)
    out = []
    for i, p in enumerate(_PYTEST_NODE_ID_SPLIT.split(s)):
        if i % 2:
            out.append(p)
            continue
        m = _NODE_PARAMS.match(p) if i else None  # 노드 ID 바로 뒤의 매개변수
        if m:
            out.append(f"[{sanitize_line(m.group(1))}]" if m.group(1) else "[]")
            p = p[m.end():]
        out.append(sanitize_line(p) if p else p)
    return "".join(out)


def _line_rule_hit(s: str) -> bool:
    """라이선스·호스트 정보 줄인가 — 줄 전체(노드 ID 의 파일 경로·시험 이름 포함)에서 본다(`test_license_server[zbox99]`의
    매개변수도 거른다). 잔류 검사의 키 낱말(`_KEY_PHRASES`)도 같이 본다."""
    if _LICENSE_LINE.search(s) or _SENSITIVE_KEY.search(s):
        return True
    low = s.casefold()
    return any(ph in low for ph in _KEY_PHRASES)


_CLOSERS = {")": "(", "]": "[", "}": "{"}


def _split_closers(value: str) -> tuple[str, str]:
    """값 끝의 닫는 괄호 가운데 값 안에서 짝이 없는 것(`hunter2]`의 `]`)을 떼어 (값, 괄호)로. `abc[1]`은 그대로."""
    end = len(value)
    while end and value[end - 1] in _CLOSERS:
        c = value[end - 1]
        if value.count(c, 0, end) <= value.count(_CLOSERS[c], 0, end):
            break
        end -= 1
    return value[:end], value[end:]


def _mask_secret_kv(s: str) -> str:
    """키 이름 규칙(`_SECRET_KV`: `token=…`, `password: …`). 키가 노드 ID 의 파일 경로·시험 이름 안에서 시작하면
    (`test_b3_auth.py::test_x` — 파일명의 auth 뒤 `::`) 건너뛰고 그 노드 ID 뒤에서 다시 찾는다. 키가 노드 ID 밖이면 값이
    노드 ID 꼴이어도(`token: hunter2.py::x`) 가린다."""
    spans = _node_id_spans(s)
    out, pos, start = [], 0, 0
    while (m := _SECRET_KV.search(s, start)) is not None:
        end = _span_end(m.start(1), spans)
        if end is not None:
            start = max(end, m.start() + 1)
            continue
        _value, closers = _split_closers(m.group(3))
        out.append(f"{s[pos:m.start()]}{m.group(1)}{m.group(2)}<redacted>")
        pos = start = m.end() - len(closers)  # 값 밖의 닫는 괄호(`[token=x]`의 `]`)는 남긴다
    return "".join(out) + s[pos:]


#: 이 도구의 고정 어휘 가운데 하이픈 낱말. 짧은 이름(2자 도메인 마디 `LS`·`MS`, 3–4자 `dyna`·`mpi`)이 이 낱말의 일부일 때는
#: 이 낱말 안을 치환·검사하지 않는다(`LS-DYNA`가 `<domain>-DYNA`가 되지 않게). 이름이 이 낱말보다 길면 보호하지 않는다
PROTECTED_WORDS = frozenset(w for w in VOCAB if "-" in w) | frozenset(
    "ls-dyna ms-mpi intel-mpi open-mpi platform-mpi ls-prepost ls-opt ls-run".split())
_PROTECTED_CORE = "|".join(re.escape(w) for w in sorted(PROTECTED_WORDS, key=lambda w: (-len(w), w)))
_PH_OR_PROTECTED_SPAN = re.compile(r"(%s|(?<![0-9A-Za-z])(?i:%s)(?![0-9A-Za-z]))"
                                   % (_PH_SPAN.pattern[1:-1], _PROTECTED_CORE))


def _protects(v: str) -> bool:
    """이름이 고정 어휘 하이픈 낱말의 일부인가(그 낱말 안은 치환·검사하지 않는다)."""
    low = v.casefold()
    return any(low in w for w in PROTECTED_WORDS)


def _sub_outside_placeholders(rx: re.Pattern[str], rep: str, s: str, protect: bool = False) -> str:
    """자리표시 구간(`_PH_SPAN`) 밖에서만 `rx`를 `rep`로 바꾼다. `protect`: 고정 어휘 하이픈 낱말(`PROTECTED_WORDS`) 안도
    건드리지 않는다."""
    if protect:
        return "".join(p if i % 2 else rx.sub(lambda _m: rep, p) for i, p in enumerate(_PH_OR_PROTECTED_SPAN.split(s)))
    if "<" not in s:
        return rx.sub(lambda _m: rep, s)
    return "".join(p if i % 2 else rx.sub(lambda _m: rep, p) for i, p in enumerate(_PH_SPAN.split(s)))


def _outside_placeholders(s: str, protect: bool = False) -> str:
    """검사용: 자리표시 구간(`protect`면 고정 어휘 하이픈 낱말도)을 공백으로 바꾼 문자열."""
    return (_PH_OR_PROTECTED_SPAN if protect else _PH_SPAN).sub(" ", s)


#: 대소문자 무시 정규식에서 ASCII 글자와 같게 보는 비ASCII 글자(İ ı → i, ſ → s, K(켈빈) → k). 사전 검사용 접기
_FOLD = str.maketrans({0x130: "i", 0x131: "i", 0x17F: "s", 0x212A: "k"})


def _prefold(s: str) -> str:
    """치환 정규식(대소문자 무시)을 돌리기 전 사전 검사용 접기: 이 결과에 값의 접기가 부분 문자열로 없으면 정규식도 맞지 않는다
    (값이 ASCII·대소문자 없는 글자로만 된 경우 — `_prefold_key`)."""
    return s.translate(_FOLD).lower()


def _prefold_key(label: str, v: str) -> str | None:
    """사전 검사 열쇠: 값(범위 값은 대괄호 밖 가장 긴 조각)이 ASCII 와 대소문자 없는 글자(한글 등)로만 되어 있으면 그 접기,
    아니면 None(사전 검사 없이 정규식을 돌린다)."""
    key = max(_range_literals(v), key=len) if label == RANGE else v
    if not key or not all(c.isascii() or (c.lower() == c == c.upper() and c.casefold() == c) for c in key):
        return None
    return _prefold(key)


#: 짧은(2자 이하) 한글 호스트·도메인 마디·서버 이름과 3–4자 한글 조각은 앞이 한글이 아닐 때만 이름으로 본다(뒤에 조사가
#: 붙은 `제타의`·`제타서버의`는 가린다). 사용자명·`--mask` 단어는 한글이면 길이와 무관하게 부분 문자열
_SHORT_NON_ASCII_LABELS = ("host", "domain", DERIVED)
_HANGUL_BEFORE = r"(?<![가-힣])"
#: 3–4자 ASCII 조각의 낱말 경계: ASCII 영숫자·밑줄·하이픈만 낱말 글자로 본다 — 한글은 경계(조사가 붙은 `r750에`·`cn01의`도
#: 가린다). Masker 와 잔류 검사가 같은 경계를 쓴다
_ASCII_WORD_BEFORE = r"(?<![0-9A-Za-z_-])"
_ASCII_WORD_AFTER = r"(?![0-9A-Za-z_-])"


def _match_mode(label: str, v: str) -> str:
    """민감 값을 찾는 방식: `range`(범위 패턴, 영숫자 경계), `alnum`(2자 이하 ASCII — 영숫자 경계), `hangul`(2자 이하 한글
    호스트·도메인 마디·서버 이름, 3–4자 한글 조각 — 앞이 한글이 아닐 때), `word`(3–4자 ASCII 조각 — ASCII 영숫자·밑줄·하이픈
    경계, 한글은 경계), `sub`(그 밖 — 부분 문자열)."""
    if label == RANGE:
        return "range"
    if len(v) <= 2 and v.isascii():
        return "alnum"
    if len(v) <= 2 and label in _SHORT_NON_ASCII_LABELS:
        return "hangul"
    if label == DERIVED and len(v) < 5:
        return "word" if v.isascii() else "hangul"
    return "sub"


_MODE_EDGES = {"range": (r"(?<![0-9A-Za-z])", r"(?![0-9A-Za-z])"), "alnum": (r"(?<![0-9A-Za-z])", r"(?![0-9A-Za-z])"),
               "hangul": (_HANGUL_BEFORE, ""), "word": (_ASCII_WORD_BEFORE, _ASCII_WORD_AFTER), "sub": ("", "")}


class Masker:
    """자유 텍스트에서 경로·주소·식별 문자열·토큰을 가린다.

    `sensitive`: `collect_sensitive()`가 모은 (라벨, 값). 식별 문자열(사용자·호스트·도메인·`--mask`)은 길이와 무관하게
    전부 치환한다(대소문자 무시, 한글 포함). 조각(`redacted`)은 5자 이상이면 부분 문자열로, 3–4자 ASCII 는 낱말 단위(밑줄·
    하이픈은 낱말 글자, 한글은 경계 — `r750에`의 `r750`도)로, 3–4자 한글 조각은 앞이 한글이 아닐 때만(뒤 조사 허용) 치환한다.
    2자 이하 값은 라벨과 무관하게 ASCII 면 영숫자 낱말 경계에서만, 한글 호스트·도메인 마디·서버 이름은
    앞이 한글이 아닐 때만. 이 도구의 자리표시(`<redacted>` 등) 안은 치환하지 않는다. `repo`: 이 폴더 아래의 실제 파일을
    가리키는 경로만 상대 경로로 남긴다.
    """

    def __init__(self, sensitive: Iterable[tuple[str, str]] = (), repo: Path | None = REPO) -> None:
        self.sensitive = [(label, v) for label, v in sensitive if v and v.strip()]
        self.repo = repo.resolve() if repo else None
        #: (정규식, 자리표시, 사전 검사 열쇠, 하이픈 어휘 보호) — 긴 값부터
        self._values: list[tuple[re.Pattern[str], str, str | None, bool]] = []
        norm = {(label, normalize_text(v).strip()) for label, v in self.sensitive}  # 텍스트와 같은 정규화
        for label, v in sorted((t for t in norm if t[1]), key=lambda t: (-len(t[1]), t[1], t[0])):
            if label == RANGE and not _is_range_value(v):
                continue
            before, after = _MODE_EDGES[_match_mode(label, v)]
            rx = re.compile(before + _value_core(label, v) + after, re.IGNORECASE)
            rep = "<redacted>" if label == RANGE else f"<{label}>"
            self._values.append((rx, rep, _prefold_key(label, v), _protects(v)))

    # ---- 경로 ----
    def _repo_rel(self, raw: str) -> str | None:
        """저장소 안의 실제 파일이면 POSIX 상대 경로, 아니면 None."""
        if self.repo is None:
            return None
        norm = re.sub(r"[\\/]+", "/", raw).rstrip("/")
        root = self.repo.as_posix().rstrip("/")
        if norm.lower().startswith(root.lower() + "/"):
            norm = norm[len(root) + 1:]
        elif re.match(r"(?:[A-Za-z]:|/|~|\.\.)", norm):
            return None
        norm = norm[2:] if norm.startswith("./") else norm
        if not norm or ".." in norm.split("/") or not re.fullmatch(r"[\w./-]+", norm):
            return None
        try:
            return norm if (self.repo / norm).is_file() else None
        except OSError:
            return None

    def _repo_has(self, rel: str) -> bool:
        """저장소 안에 실제로 있는 상대 경로(폴더 포함)인가."""
        if self.repo is None or not re.fullmatch(r"[\w./-]+", rel) or ".." in rel.split("/") or rel.startswith("/"):
            return False
        try:
            return (self.repo / rel).exists()
        except OSError:
            return False

    def _path_token(self, raw: str) -> str:
        rel = self._repo_rel(raw)
        return rel if rel is not None else "<path>" + _ext_of(raw)

    def _mask_paths(self, line: str) -> str:
        out, pos = [], 0
        while True:
            m = _WIN_START.search(line, pos)
            if not m:
                break
            start = m.start()
            quote = line[start - 1] if start > 0 and line[start - 1] in "\"'" else ""
            close = line.find(quote, m.end()) if quote else -1
            if close != -1:
                end, keep_from = close, close
            else:
                end = _WIN_BODY.match(line, m.end()).end()
                keep_from = end if _LINE_SUFFIX.match(line, end) else len(line)  # 공백 든 경로 끝을 알 수 없다 → 줄 끝까지
            out.append(line[pos:start] + self._path_token(line[start:end]))
            pos = keep_from
        line = "".join(out) + line[pos:]
        line = _DOT_REL.sub(lambda m: self._path_token(m.group(0)), line)
        line = _BS_REL.sub(lambda m: self._path_token(m.group(0)), line)

        def posix(m: re.Match[str]) -> str:
            parts = m.group(0).strip("/").split("/")
            return self._path_token(m.group(0)) if len(parts) >= 2 or parts[0] in _POSIX_ROOTS else m.group(0)

        def slash_rel(m: re.Match[str]) -> str:
            tok = m.group(0)
            if self._repo_rel(tok) is not None or self._repo_has(tok):
                return tok
            if re.search(r"\.[A-Za-z]\w{0,4}$", tok):
                return "<path>" + _ext_of(tok)
            # 확장자 없는 상대 경로: 모든 마디가 닫힌 어휘·숫자(단위, 날짜, binout 블록 이름)일 때만 남긴다
            return tok if all(closed_text(c) for c in tok.split("/")) else "<path>"

        line = _POSIX_ABS.sub(posix, line)
        return _SLASH_REL.sub(slash_rel, line)

    # ---- 한 줄 ----
    @staticmethod
    def _dotted(m: re.Match[str]) -> str:
        tok = m.group(0)
        labels = tok.split(".")
        last = labels[-1].lower()
        if last in FILE_EXTS:
            return tok
        if last.isalpha() and (len(last) == 2 or last in GTLDS):
            return "<host>"
        return "<host>" if _many_label_host(labels) else tok

    @staticmethod
    def _host_port(m: re.Match[str]) -> str:
        host = m.group(1)
        if "." in host and host.rsplit(".", 1)[1].lower() in FILE_EXTS:
            return m.group(0)  # file.py:123
        return "<host>:<port>"

    def _line(self, s: str) -> str:
        # 각 정규식은 꼭 필요한 글자(`://`, `@`, `:`, `.` …)가 있을 때만 돌린다(결과는 같고 줄마다 드는 시간이 준다)
        if "://" in s:
            s = _URL.sub("<url>", s)
        low = _prefold(s)
        if "bearer" in low or "basic" in low:
            s = _BEARER.sub(lambda m: f"{m.group(1)}{m.group(2)}<redacted>", s)
        if ("=" in s or ":" in s) and any(w in low for w in _SECRET_KV_WORDS):
            s = _mask_secret_kv(s)  # 키가 노드 ID(파일명 `test_b3_auth.py`) 안에서 시작하면 건너뛴다
        if "/" in s or "\\" in s:
            s = self._mask_paths(s)
        if "@" in s:
            s = _AT_TOKEN.sub("<redacted>", s)
        if ":" in s or "." in s:
            s = _IP_CAND.sub(lambda m: "<ip>" if _is_ip(m.group(0)) else m.group(0), s)
            if ":" in s:
                s = _HOST_PORT.sub(self._host_port, s)
            if "." in s:
                s = _DOTTED.sub(self._dotted, s)
        folded = _prefold(s)  # 사전 검사: 값이 부분 문자열로도 없으면 정규식을 돌리지 않는다(치환 뒤 문자열의 자리표시 밖은
        for rx, rep, key, protect in self._values:  # 이 문자열의 부분이므로 처음 한 번만 접어도 된다)
            if (key is None or key in folded) and rx.search(s):
                s = _sub_outside_placeholders(rx, rep, s, protect)
        s = _outside_pytest_ids(lambda p: _PREFIXED_TOKEN.sub("<token>", p), s)
        s = _HEX.sub("<hex>", s)
        return _outside_pytest_ids(
            lambda p: _LONG_TOKEN.sub(lambda m: "<token>" if _is_mixed_token(m.group(0)) else m.group(0), p), s)

    def text(self, s: str) -> str:
        """여러 줄 텍스트. 라이선스·호스트 정보 줄(과 값이 다음 줄로 넘어간 경우 그 줄)은 어휘 허용 목록으로 거른다. 줄 판정은
        줄 전체로 하고(`_line_rule_hit`), 거를 때 pytest 노드 ID 의 파일 경로·시험 이름만 그대로 둔다(`_sanitize_keep_node_ids`)."""
        if not s:
            return s
        s = normalize_text(s)
        out = []
        carry = 0
        for line in s.split("\n"):
            masked = self._line(line)
            key = _SENSITIVE_KEY.search(_blank_node_ids(line))  # 값을 자를 키 자리는 노드 ID 밖에서 찾는다
            if key:  # 키까지만 남기고(어휘 허용 목록) 값은 가린다. 값이 다음 줄로 넘어갈 수 있으니 다음 줄도 거른다
                tail = line[key.end():]
                box = " |" if tail.rstrip().endswith("|") else ""
                masked = _sanitize_keep_node_ids(self._line(line[:key.end()])) + (
                    f" <redacted>{box}" if tail.strip(" |:=") else tail)
                carry = 1
            elif carry or _line_rule_hit(line):
                masked = _sanitize_keep_node_ids(masked)
                carry = 0
            out.append(masked)
        return "\n".join(out)

    def obj(self, o: Any) -> Any:
        """JSON 형 객체의 모든 문자열(키 포함)을 마스킹."""
        if isinstance(o, str):
            return self.text(o)
        if isinstance(o, Mapping):
            return {self.text(str(k)): self.obj(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [self.obj(v) for v in o]
        return o


def strings_of(o: Any) -> list[str]:
    """JSON 형 객체의 모든 문자열(키 포함)."""
    if isinstance(o, str):
        return [o]
    if isinstance(o, Mapping):
        return [s for k, v in o.items() for s in [str(k), *strings_of(v)]]
    if isinstance(o, (list, tuple)):
        return [s for v in o for s in strings_of(v)]
    return []


def default_masker(extra_terms: Iterable[str] = (), env: Mapping[str, str] | None = None, cfg: Any = None,
                   extra_values: Iterable[str] = ()) -> Masker:
    """이 PC의 사용자·호스트·도메인·홈 경로·서버/토큰 환경변수 값을 아는 Masker."""
    return Masker(collect_sensitive(env, cfg, extra_terms, extra_values, probe_machine=env is None))


# ---- 잔류 검사 (Masker 의 정규식을 쓰지 않는다) --------------------------------------------
_TOKEN_SPLIT = re.compile(r"[\s\"'()\[\]{},;<>|=]+")
_SECRET_WORDS = ("token", "secret", "passw", "pwd", "apikey", "api_key", "api-key", "credential", "auth")
_KEY_PHRASES = ("licensed to", "issued to", "issued by", "serial number", "serial no", "hostname", "host name",
                "node name", "username", "user name", "login name", "license server", "license file", "customer")
#: 엄격 모드(보고서)에서 점 표기 그대로 허용하는 문자열 — 이 도구가 쓰는 설정 키
SAFE_DOTTED = frozenset({"solver.lsdyna.script", "solver.lsdyna.mode", "solver.lsdyna.ncpu", "solver.lsdyna.precision",
                         "solver.lsdyna.executable"})


def _repo_path_exists(rel: str) -> bool:
    if ".." in rel.split("/") or any(ch in rel for ch in "\\:*?\"<>|"):
        return False
    try:
        return (REPO / rel).exists()
    except OSError:
        return False


def known_value_labels(s: str, sensitive: Sequence[tuple[str, str]]) -> list[str]:
    """보고서(엄격) 문자열에서 민감 값과 같은 토큰의 라벨(user·host·domain·masked·redacted). 값은 돌려주지 않는다.
    닫힌 어휘 낱말과 한 글자 토큰은 이 도구의 낱말이지 이 PC의 이름이 아니므로 보지 않는다 — 사용자명·도메인이
    `run`·`lsdyna`·`SMP`·`an`·`in`·`ok`·한 글자여도 정상 보고서를 막지 않는다. 닫힌 어휘가 아닌 토큰(숫자·버전·이름
    문법 꼴)만 민감 값과 통째로 같은지 본다(부분 일치는 `validate_report`의 형식 검사가 막는다)."""
    idx = _sens_index(tuple(sensitive))
    loose = _loose_tokens(s)
    labels = {lab for t in loose for lab in idx.exact.get(t, ())}
    labels |= {e.label for e in idx.ranges if any(e.rx.fullmatch(t) for t in loose)}
    return sorted(labels)


@dataclasses.dataclass(frozen=True)
class _SensEntry:
    """잔류 검사용으로 미리 만든 민감 값 하나(정규화·casefold). Masker 의 정규식(원문·대소문자 무시)과 따로 만든다:
    토큰 비교가 되는 값은 줄을 한 번 나눈 토큰 집합에서 찾고, 나머지는 casefold 텍스트용 경계 정규식으로."""
    label: str
    value: str
    mode: str
    protect: bool
    key: str  # 사전 검사용 부분 문자열(이것이 없으면 맞을 수 없다)
    split: str | None  # 토큰 비교 방식(`alnum`·`word`)이면 그 이름
    rx: re.Pattern[str] | None


@dataclasses.dataclass(frozen=True)
class _SensIndex:
    entries: tuple[_SensEntry, ...]
    exact: Mapping[str, frozenset[str]]  # 엄격 모드: 값 → 라벨
    ranges: tuple[_SensEntry, ...]  # 엄격 모드: 범위 패턴(통째 일치)


_SPLIT_RX = {"alnum": re.compile(r"[^0-9a-z]+"), "word": re.compile(r"[^0-9a-z_-]+")}
_SPLIT_TOKEN = {"alnum": re.compile(r"[0-9a-z]+"), "word": re.compile(r"[0-9a-z_-]+")}


@functools.lru_cache(maxsize=16)
def _sens_index(sensitive: tuple[tuple[str, str], ...]) -> _SensIndex:
    """민감 값 목록 → 잔류 검사 색인(값의 정규화·경계 정규식을 줄마다 다시 만들지 않게)."""
    entries: list[_SensEntry] = []
    exact: dict[str, set[str]] = {}
    for label, v in sensitive:
        vl = normalize_text(v).casefold().strip()
        if not vl or (label == RANGE and not _is_range_value(vl)):
            continue
        mode = _match_mode(label, vl)
        split = mode if mode in _SPLIT_TOKEN and _SPLIT_TOKEN[mode].fullmatch(vl) else None
        rx = None
        if mode != "sub" and split is None:
            before, after = _MODE_EDGES[mode]
            rx = re.compile(before.replace("A-Za-z", "a-z") + _value_core(label, vl) + after.replace("A-Za-z", "a-z"))
        key = max(_range_literals(vl), key=len) if label == RANGE else vl
        entries.append(_SensEntry(label, vl, mode, _protects(vl), key, split, rx))
        if label == RANGE:
            continue
        exact.setdefault(vl, set()).add(label)
    ranges = tuple(dataclasses.replace(e, rx=re.compile(_value_core(RANGE, e.value))) for e in entries if e.mode == "range")
    return _SensIndex(tuple(entries), {k: frozenset(v) for k, v in exact.items()}, ranges)


def _known_value_in_line(s: str, idx: _SensIndex) -> bool:
    """자유 텍스트 한 줄(정규화됨)에 민감 값이 남았는가 — Masker 와 같은 경계, 자리표시(`<redacted>` ⊃ `ted`) 안은 보지 않는다.
    값마다 부분 문자열 사전 검사 → 토큰 집합(줄마다 한 번 나눈다) 또는 경계 정규식."""
    bares: dict[bool, str] = {False: _outside_placeholders(s).casefold()}
    splits: dict[tuple[bool, str], set[str]] = {}
    for e in idx.entries:
        if e.key not in bares[False]:
            continue
        if e.protect not in bares:
            bares[e.protect] = _outside_placeholders(s, protect=True).casefold()
        text = bares[e.protect]
        if e.mode == "sub":
            hit = e.value in text
        elif e.split is not None:
            toks = splits.get((e.protect, e.split))
            if toks is None:
                toks = splits[(e.protect, e.split)] = set(_SPLIT_RX[e.split].split(text))
            hit = e.value in toks
        else:
            hit = bool(e.rx.search(text))
        if hit:
            return True
    return False


#: 드라이브 경로(`C:\`, `C:/` — 앞이 영숫자가 아닐 때)와 낱말 사이 역슬래시(`a\b`, `x.\d`)
_DRIVE_RX = re.compile(r"(?<![^\W_])[A-Za-z]:[\\/]")
_BACKSLASH_RX = re.compile(r"(?:[^\W_]|[._~])\\(?=[^\W_])")


_PART_SPLIT = re.compile(r"[:/,.@#]")


def _has_long_token(s: str) -> bool:
    """긴 토큰 꼴(공백 단위 토큰을 `: / , . @ #`로 나눈 ASCII 마디): 24자 이상 영숫자(`+=` 포함)이고 글자·숫자 혼합, 30자 이상
    밑줄·하이픈 든 대소문자·숫자 혼합, 접두_긴영숫자(`mnx_` + 20자 이상)."""
    for tok in _TOKEN_SPLIT.split(s):
        for part in _PART_SPLIT.split(tok.strip(".:!?#*")):
            if len(part) < 20 or not part.isascii() or not _is_mixed_token(part):
                continue
            if len(part) >= 24 and all(c.isalnum() or c in "+=" for c in part):
                return True
            if len(part) >= 30 and all(c.isalnum() or c in "+=_-" for c in part) \
                    and any(c.isupper() for c in part) and any(c.islower() for c in part):
                return True  # 밑줄·하이픈이 든 토큰(대소문자·숫자 혼합). 소문자뿐인 시험 이름은 제외
            head, sep, rest = part.partition("_")  # 접두_긴영숫자 꼴(소문자뿐이어도): 밑줄 뒤 한 마디가 20자 이상
            if sep and 2 <= len(head) <= 10 and head.isalpha() and head.islower() and len(rest) >= 20 and rest.isalnum():
                return True
    return False


def _leaks_in(s: str, sensitive: Sequence[tuple[str, str]], strict: bool) -> list[str]:
    kinds: list[str] = []
    s = normalize_text(s)
    # 키 낱말은 줄 전체에서 찾고(Masker 와 같게), 키 뒤의 값은 pytest 노드 ID(파일 경로·시험 이름) 밖에서만 본다. 비밀 키
    # 낱말이 노드 ID 안에 있으면(`test_b3_auth.py::…`) 건너뛴다 — 노드 ID 밖의 키는 값이 노드 ID 꼴이어도 본다
    keyed = s if strict else _blank_node_ids(s)
    low = s.casefold()
    spans = [] if strict else _node_id_spans(low)
    if strict:
        if known_value_labels(s, sensitive):
            kinds.append("known_value")
    elif sensitive and _known_value_in_line(s, _sens_index(tuple(sensitive))):
        kinds.append("known_value")
    if _DRIVE_RX.search(s):
        kinds.append("drive_path")
    if "\\\\" in s:
        kinds.append("unc_or_escaped_path")
    elif "\\" in s and (strict or _BACKSLASH_RX.search(s)):
        kinds.append("backslash_path")
    if "://" in s:
        kinds.append("url")
    if _has_long_token(_PYTEST_NODE.sub(" ", s) if ".py::" in s else s):  # pytest 노드 ID 의 시험 이름·매개변수는 빼고
        kinds.append("long_token")
    for tok in _TOKEN_SPLIT.split(s):
        core = tok.strip(".:!?#*")
        if not core:
            continue
        if "@" in core:
            kinds.append("at_token")
        if (":" in core or core.count(".") == 3) and _is_ip(core):
            kinds.append("ip_address")
        if core.startswith(("/", "~/", "../", "~\\", "..\\")) and (core.count("/") >= 2 or core[0] != "/"):
            kinds.append("posix_or_relative_path")
        host, sep, port = core.rpartition(":")
        if sep and port.isdigit() and 2 <= len(port) <= 5 and host[:1].isalpha() and host.isascii() \
                and all(c.isalnum() or c in "._-" for c in host) and host.rsplit(".", 1)[-1].lower() not in FILE_EXTS:
            kinds.append("host_port")
        if "." in core and core not in SAFE_DOTTED and all(c.isascii() and (c.isalnum() or c in ".-") for c in core):
            labels = core.split(".")
            last = labels[-1].lower()
            if all(labels) and last not in FILE_EXTS and (
                    (last.isalpha() and len(last) >= 2 and (strict or len(last) == 2 or last in GTLDS))
                    or _many_label_host(labels)):
                kinds.append("hostname")
        if not strict and "/" in core and not core.startswith(("/", "~", ".")) and "://" not in core:
            rel = re.sub(r":\d+$", "", core.split("::")[0]).rstrip(".,:;")
            comps = [c for c in rel.split("/") if c]
            if len(comps) >= 2 and not all(closed_text(c) for c in comps) and not _repo_path_exists(rel):
                kinds.append("relative_path")
    for phrase in _KEY_PHRASES:  # 라이선스·호스트 정보 줄: 키 뒤의 값은 어휘 허용 목록에 맞아야 한다
        j = low.find(phrase)
        if j != -1:
            tail = keyed[j + len(phrase):]
            if sanitize_line(tail) != tail:
                kinds.append("sensitive_key_value")
                break
    for w in _SECRET_WORDS:
        j = low.find(w)
        while j != -1:
            if spans and (end := _span_end(j, spans)) is not None:
                j = low.find(w, end)
                continue
            rest = low[j + len(w): j + len(w) + 40]
            k = min((rest.find(c) for c in ":=" if c in rest), default=-1)
            if 0 <= k <= 12 and not any(c.isspace() for c in rest[:k].strip("\"' ")):
                val = rest[k + 1:].lstrip(" \"'")
                if val and not val.startswith("<"):
                    kinds.append("secret_value")
            j = low.find(w, j + 1)
    return kinds


def find_leaks(strings: Iterable[str], sensitive: Sequence[tuple[str, str]], strict: bool = False) -> list[tuple[int, str]]:
    """남은 민감 흔적 (문자열 번호, 종류) 목록. 값 자체는 돌려주지 않는다.
    `strict`: 보고서용 — 역슬래시·점 표기 이름을 더 엄격히 본다. 아니면 `strings`를 이어진 줄로 보고, 라이선스·호스트
    정보 키 다음 줄도 어휘 허용 목록에 맞는지 본다."""
    out = []
    carry = False
    for i, s in enumerate(strings):
        kinds = _leaks_in(s, sensitive, strict)
        plain = s.replace(LINE_REDACTED, "<redacted>")  # 통째로 가린 줄은 자리표시 하나로 본다
        if carry and not strict and sanitize_line(plain) != plain:
            kinds.append("sensitive_key_value")  # 키 다음 줄로 넘어간 값
        low = (s if strict else _blank_node_ids(s)).casefold()
        carry = any(ph in low for ph in _KEY_PHRASES)
        for kind in dict.fromkeys(kinds):
            out.append((i, kind))
    return out


def mask_text_checked(text: str, masker: Masker) -> tuple[str, int, list[str]]:
    """자유 텍스트 마스킹 + 잔류 검사. 검사에 걸린 줄은 줄 전체를 가린다.
    반환 (텍스트, 통째로 가린 줄 수, 그래도 남은 종류 — 비어 있어야 한다)."""
    lines = masker.text(text).split("\n")
    bad = sorted({i for i, _ in find_leaks(lines, masker.sensitive)})
    if not bad:  # 걸린 줄이 없으면 다시 검사해도 같다
        return "\n".join(lines), 0, []
    for i in bad:
        lines[i] = LINE_REDACTED
    return "\n".join(lines), len(bad), sorted({k for _, k in find_leaks(lines, masker.sensitive)})


# ======================================================================================
# 작은 도구
# ======================================================================================
def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _num(v: Any) -> int | float | None:
    """보고서·판정 문구에 넣는 수: 정수는 그대로, 유한한 실수는 float, 그 밖(NaN·inf·불리언·수가 아닌 값·None)은 None.
    NaN·inf 는 JSON 표준 밖이고 판정 문구에서는 닫힌 어휘 밖 토큰(`nan`, `inf`)이 된다 — 「측정 안 됨」으로 본다."""
    if isinstance(v, bool) or not isinstance(v, numbers.Real):
        return None
    if isinstance(v, numbers.Integral):
        return int(v)
    f = float(v)
    return f if math.isfinite(f) else None


def finite_json(o: Any) -> Any:
    """JSON 형 객체의 NaN·inf 실수를 None 으로(정수·불리언·문자열은 그대로, 넘파이 수도 파이썬 수로). 보고서는 이것을 거쳐
    `allow_nan=False`로 쓴다 — 쓰기가 NaN 때문에 실패(종료 코드 1)하지 않고 그 값만 null 이 된다."""
    if isinstance(o, Mapping):
        return {k: finite_json(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [finite_json(v) for v in o]
    if isinstance(o, bool) or not isinstance(o, numbers.Real):
        return o
    return _num(o)


#: BOM → 인코딩(UTF-32 BOM 이 UTF-16 LE BOM 으로 시작하므로 먼저 본다)
_BOMS = ((b"\xff\xfe\x00\x00", "utf-32-le"), (b"\x00\x00\xfe\xff", "utf-32-be"), (b"\xef\xbb\xbf", "utf-8"),
         (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"))


def _nul_share(b: bytes) -> float:
    return b.count(0) / len(b) if b else 0.0


def _bomless_wide(raw: bytes) -> str | None:
    """BOM 없는 UTF-32·UTF-16 판정(널 바이트 비율): ASCII 글자는 UTF-16 LE 에서 홀수 자리, BE 에서 짝수 자리가 0 이다
    (Windows PowerShell 5.1 의 `>`·`Out-File`). 널 바이트가 한쪽 자리에 몰려 있지 않으면 None(UTF-8·cp949 로 읽는다)."""
    if b"\x00" not in raw or len(raw) < 2:
        return None
    if len(raw) % 4 == 0:
        lanes = [_nul_share(raw[i::4]) for i in range(4)]
        if lanes[3] == 1.0 and lanes[2] >= 0.9 and lanes[0] < 0.5:  # 셋째·넷째 바이트가 0(BMP 글자)
            return "utf-32-le"
        if lanes[0] == 1.0 and lanes[1] >= 0.9 and lanes[3] < 0.5:
            return "utf-32-be"
    even, odd = _nul_share(raw[0::2]), _nul_share(raw[1::2])
    if odd >= 0.1 and odd >= 4 * even:
        return "utf-16-le"
    if even >= 0.1 and even >= 4 * odd:
        return "utf-16-be"
    return None


class MixedEncodingError(UnicodeError):
    """한 파일에 인코딩이 섞였다(Windows PowerShell 5.1 의 `>>`는 기존 파일의 인코딩과 무관하게 UTF-16 LE 로 덧붙인다).
    한쪽을 다른 인코딩으로 읽으면 깨진 글자(주로 한자)가 되어 이름을 가리지 못하고, 깨진 글자를 원래 인코딩으로 되돌리면
    이름·경로가 복원된다."""


#: 엄격 모드의 널 바이트 자리 검사 단위(바이트, 짝수 — UTF-16 코드 단위 경계)
_ENC_BLOCK = 4096
#: UTF-16 코드 단위의 두 바이트가 모두 이 값(널·탭·줄바꿈·인쇄 가능 ASCII)이면 「1바이트 글자 둘을 한 글자로 읽은 꼴」이다
_PAIR_BYTES = frozenset([0, 9, 10, 13, *range(0x20, 0x7F)])
#: U+0100 이상 글자의 연속(UTF-16 으로 읽은 비-UTF-16 구간은 널 바이트가 없어 통째로 한 연속이 된다)
_WIDE_RUN = re.compile(r"[^\x00-\xff]+")
#: 깨진 글자로 흔히 나오는 글자: CJK 통합 한자(확장 A·호환 포함)·사용자 정의 영역(Private Use)·대체 문자 U+FFFD·
#: 보조 평면 한자(U+20000 이상)
_GARBLE_RANGES = ((0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xE000, 0xF8FF), (0xF900, 0xFAFF), (0xFFFD, 0xFFFD),
                  (0x20000, 0x10FFFF))
_GARBLE_CHARS = re.compile("[%s]" % "".join(f"{chr(a)}-{chr(b)}" for a, b in _GARBLE_RANGES))
#: UTF-16 으로 읽은 글자 가운데 상위 바이트가 0x0A·0x0D 인 것(U+0A00–0AFF, U+0D00–0DFF): 1바이트 인코딩 구간의 줄바꿈(CR·LF)이
#: 코드 단위에 들어간 꼴. 짧은 한글 위주 cp949 줄(`r770에서 돌린 결과`)은 바이트 쌍 꼴·깨진 글자 비율로는 드러나지 않는다
_WIDE_CRLF_CHARS = re.compile("[%s-%s%s-%s]" % (chr(0x0A00), chr(0x0AFF), chr(0x0D00), chr(0x0DFF)))


def _byte_pair_run(run: str) -> bool:
    """U+0100 이상 글자의 연속 하나가 1바이트 글자(ASCII)를 둘씩 묶어 읽은 꼴인가: 두 바이트가 모두 `_PAIR_BYTES`인 글자가
    2개 이상이고 절반 이상. 일반 문장 부호·화살표·수학 기호·상자 그리기·도형(U+2000–2BFF)과 한글 호환 자모(U+3130–318F)는
    정상 출력에 흔하므로 세지 않는다. 한글 음절(U+AC00–D7A3)은 바이트 쌍 꼴이 될 수 없다."""
    pairs = counted = 0
    for c in run:
        u = ord(c)
        if 0x2000 <= u < 0x2C00 or 0x3130 <= u < 0x3190:
            continue
        counted += 1
        if u <= 0xFFFF and (u >> 8) in _PAIR_BYTES and (u & 0xFF) in _PAIR_BYTES:
            pairs += 1
    return pairs >= 2 and 2 * pairs >= counted


def _garbled_line(line: str) -> bool:
    """한 줄에 깨진 글자(`_GARBLE_CHARS`와 이름 없는 코드 포인트 — 미할당)가 비정상 비율로 나오는가: 3개 이상이고 공백 아닌
    비ASCII 글자의 절반 이상, 그 가운데 대체 문자가 아닌 것이 2개 이상(대체 문자만 든 줄은 정보가 이미 지워졌으므로
    거부하지 않는다)."""
    hits = _GARBLE_CHARS.findall(line)
    if len(hits) < 2:
        return False
    wide = [c for c in line if not c.isascii() and not c.isspace()]
    unassigned = sum(1 for c in wide if not unicodedata.name(c, "") and not _GARBLE_CHARS.match(c))
    bad = len(hits) + unassigned
    return bad >= 3 and 2 * bad >= len(wide) and bad - hits.count(chr(0xFFFD)) >= 2


def _mixed_encoding(body: bytes, codec: str, text: str) -> bool:
    """엄격 모드(`--mask-file`)에서 읽은 파일에 다른 인코딩 구간이 섞인 흔적:
    - UTF-8·cp949 로 읽었는데 널 바이트가 있다(UTF-16 구간이 덧붙었다).
    - UTF-16 으로 읽었는데 블록(`_ENC_BLOCK` 바이트)마다 널 바이트 자리가 어긋난다: 상위 바이트 자리에 널이 하나도 없는 64바이트
      이상 블록(ASCII 가 없다 — 비-UTF-16 구간), 하위 바이트 자리의 널이 상위 자리보다 많은 블록(정렬이 어긋난 UTF-16).
    - UTF-16 으로 읽었는데 1바이트 글자를 둘씩 묶어 읽은 꼴의 연속이 있다(`_byte_pair_run` — 작은 비-UTF-16 구간).
    - UTF-16 으로 읽었는데 본문에 붙은 CR·LF 바이트(`0D 0A` — UTF-16 의 줄바꿈은 `0D 00 0A 00`)가 있거나, 상위 바이트가
      0x0A·0x0D 인 글자(`_WIDE_CRLF_CHARS`)가 있다(짧은 한글 위주 cp949·UTF-8 줄, 다른 바이트 순서의 UTF-16 줄).
    - 어느 인코딩이든 디코딩 결과의 한 줄에 깨진 글자가 비정상 비율로 나온다(`_garbled_line`)."""
    if codec in ("utf-8", "cp949"):
        if b"\x00" in body:
            return True
    elif codec.startswith("utf-16"):
        hi = 1 if codec == "utf-16-le" else 0
        for i in range(0, len(body), _ENC_BLOCK):
            block = body[i:i + _ENC_BLOCK]
            hi_nul, lo_nul = block[hi::2].count(0), block[1 - hi::2].count(0)
            if (hi_nul == 0 and len(block) >= 64) or (lo_nul > hi_nul and lo_nul >= 4):
                return True
        if b"\r\n" in body or _WIDE_CRLF_CHARS.search(text):
            return True
        if any(_byte_pair_run(run) for run in _WIDE_RUN.findall(text)):
            return True
    return any(_garbled_line(ln) for ln in text.split("\n") if not ln.isascii())


def read_text(p: Path, strict: bool = False) -> str:
    """텍스트 파일 읽기(줄바꿈은 `\\n`으로): BOM(UTF-8, UTF-16 LE/BE, UTF-32 LE/BE)과 BOM 없는 UTF-16·UTF-32(널 바이트
    비율)를 알아보고, 아니면 UTF-8, cp949 순서로 엄격하게 읽는다. 어느 것도 맞지 않으면 `strict`(`--mask-file` 입력)는
    `UnicodeError`(대체 문자로 읽으면 한글이 깨지면서 붙은 ASCII 이름이 남고 잔류 검사도 못 잡는다), 아니면(LS-DYNA 로그)
    UTF-8 대체 문자로 읽는다. `strict`는 읽은 뒤 인코딩이 섞인 흔적(`_mixed_encoding`)이 있으면 `MixedEncodingError`
    (깨진 글자로 읽지 않고 거부한다)."""
    raw = p.read_bytes()
    enc = next(((e, len(bom)) for bom, e in _BOMS if raw.startswith(bom)), None)
    wide = None if enc else _bomless_wide(raw)
    candidates = [enc] if enc else [(wide, 0)] if wide else [("utf-8", 0), ("cp949", 0)]
    for codec, skip in candidates:
        try:
            text = raw[skip:].decode(codec)
        except UnicodeDecodeError:
            continue
        if strict and _mixed_encoding(raw[skip:], codec, text):
            raise MixedEncodingError("mixed text encodings")
        return text.replace("\r\n", "\n").replace("\r", "\n")
    if strict:
        raise UnicodeError("not UTF-8, UTF-16, UTF-32 or cp949 text")
    return raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def head_tail(text: str, head: int = LOG_HEAD_LINES, tail: int = LOG_TAIL_LINES) -> dict[str, Any]:
    lines = text.split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    n = len(lines)
    if n <= head + tail:
        return {"n_lines": n, "head": lines, "tail": []}
    return {"n_lines": n, "head": lines[:head], "tail": lines[-tail:]}


def dir_usage(root: Path) -> dict[str, Any]:
    """폴더 사용량(바이트)과 종류별 합계·큰 파일(이름만)."""
    kinds: dict[str, int] = {}
    files: list[tuple[int, str]] = []
    total = 0
    if root.is_dir():
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            try:
                size = p.stat().st_size
            except OSError:
                continue
            total += size
            name = p.name.lower()
            kind = ("binout" if name.startswith("binout") else "d3plot" if name.startswith("d3plot") else
                    "d3dump_restart" if name.startswith(("d3dump", "runrsf", "d3full")) else
                    "log" if name in ("d3hsp", "messag", "mo_run.log") or re.fullmatch(r"mes\d{4,}", name) else
                    "deck" if name.endswith((".k", ".key", ".dyn")) else "other")
            kinds[kind] = kinds.get(kind, 0) + size
            files.append((size, p.relative_to(root).as_posix()))
    files.sort(reverse=True)
    return {"total_bytes": total, "by_kind_bytes": dict(sorted(kinds.items())),
            "largest_files": [{"name": safe_filename(n), "bytes": s} for s, n in files[:8]], "n_files": len(files)}


def disk_free(path: Path) -> dict[str, Any]:
    try:
        probe = path
        while not probe.exists() and probe.parent != probe:
            probe = probe.parent
        u = shutil.disk_usage(probe)
        return {"free_bytes": int(u.free), "total_bytes": int(u.total)}
    except OSError as e:
        return {"error": exc_name(e)}


class Watcher:
    """작업 폴더에 로그·결과 파일이 처음 생기는 시각을 기록한다(라이선스 대기 관찰용)."""

    WATCH = {"run_log": ("mo_run.log",), "solver_log": ("d3hsp", "messag", "mes0000"), "binout": ("binout", "binout0000"),
             "d3plot": ("d3plot",)}

    def __init__(self, root: Path, interval_s: float = 0.2) -> None:
        self.root, self.interval = root, interval_s
        self.t0 = time.monotonic()
        self.first: dict[str, float] = {}
        self._stop = threading.Event()
        self._th = threading.Thread(target=self._loop, daemon=True)

    def _scan(self) -> None:
        now = round(time.monotonic() - self.t0, 2)
        for key, names in self.WATCH.items():
            if key in self.first:
                continue
            for sub in ("", "explicit"):
                for n in names:
                    p = self.root / sub / n
                    try:
                        if p.is_file() and (key == "run_log" or p.stat().st_size > 0):
                            self.first[key] = now
                    except OSError:
                        pass

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            self._scan()

    def __enter__(self) -> "Watcher":
        self.t0 = time.monotonic()
        self._th.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self._stop.set()
        self._th.join(timeout=5)
        self._scan()


# ======================================================================================
# binout·로그 조사
# ======================================================================================
REQUIRED_BINOUT = {  # 추출기(solvers/lsdyna/extract.py)가 읽는 키
    "rcforc": ("time", "ids", "side", "x_force", "y_force", "z_force"),
    "nodout": ("time", "ids", "x_displacement", "y_displacement", "z_displacement"),
    "glstat": ("time", "kinetic_energy", "internal_energy"),
}
EXTRA_GLSTAT = ("cycle", "time_step", "hourglass_energy", "total_energy", "sliding_interface_energy", "external_work")
_STATE_DIR = re.compile(r"d\d{6}")


def binout_inventory(rundir: Path) -> dict[str, Any]:
    """binout 블록 → 변수(모양·dtype), 작은 정수 메타(ids·side)는 값까지. 이름은 닫힌 문법(`closed_name`)에 맞는
    것만 싣고 나머지는 개수만(`other_blocks`, `_other_names`)."""
    from matobserver.solvers.lsdyna.binout import binout_files

    files = binout_files(rundir)
    out: dict[str, Any] = {"files": [{"name": safe_filename(p.name), "bytes": p.stat().st_size} for p in files]}
    if not files:
        out["error"] = "no binout files"
        return out
    try:
        from lasso.dyna import Binout

        b = Binout(str(files[0]) if len(files) == 1 else str(rundir / "binout*"))
    except Exception:  # noqa: BLE001
        out["error"] = "cannot open binout"
        return out
    blocks: dict[str, Any] = {}

    def describe(n: str, v: Any) -> dict[str, Any]:
        shape = getattr(v, "shape", None)
        if shape is None:
            return {"type": enum(type(v).__name__, VALUE_TYPES)}
        info: dict[str, Any] = {"shape": [int(x) for x in shape], "dtype": enum(getattr(v, "dtype", ""), DTYPES)}
        try:
            flat = v.reshape(-1)
            if n == "cycle" and flat.size:
                info["first"], info["last"] = int(flat[0]), int(flat[-1])
            elif n == "side" or "ids" in n:
                info["values"] = [int(x) for x in flat[:16]]
        except Exception:  # noqa: BLE001
            pass
        return info

    def walk(path: tuple[str, ...], depth: int) -> None:
        key = "/".join(path)
        try:
            items = b.read(*path)
        except Exception as e:  # noqa: BLE001
            blocks[key] = {"error": exc_name(e)}
            return
        if not isinstance(items, (list, tuple)):
            return
        names = [str(i) for i in items]
        entry: dict[str, Any] = {}
        states = sum(1 for n in names if _STATE_DIR.fullmatch(n))
        if states:
            entry["_state_dirs_listed"] = states  # 리더가 dNNNNNN 을 변수처럼 나열하는 경우(구조 이상)
        other = 0
        for n in names:
            if _STATE_DIR.fullmatch(n):
                continue
            if not closed_name(n):
                other += 1
                continue
            try:
                v = b.read(*path, n)
            except Exception as e:  # noqa: BLE001
                entry[n] = {"error": exc_name(e)}
                continue
            if isinstance(v, (list, tuple)) and depth < 3 and all(isinstance(x, str) for x in v):
                walk(path + (n,), depth + 1)
                continue
            entry[n] = describe(n, v)
        if other:
            entry["_other_names"] = other
        blocks[key] = entry

    try:
        top = [str(x) for x in b.read()]
    except Exception:  # noqa: BLE001
        out["error"] = "cannot list binout"
        return out
    other_blocks = 0
    for blk in top:
        if closed_name(blk):
            walk((blk,), 1)
        else:
            other_blocks += 1
    # 목록에 안 나와도 직접 읽히는 변수(리더·파일 구조 차이)를 확인한다
    for blk, names in {**REQUIRED_BINOUT, "glstat": REQUIRED_BINOUT["glstat"] + EXTRA_GLSTAT}.items():
        entry = blocks.get(blk)
        if not isinstance(entry, dict) or "error" in entry:
            continue
        for n in names:
            if n in entry:
                continue
            try:
                v = b.read(blk, n)
            except Exception:  # noqa: BLE001
                continue
            if getattr(v, "shape", None) is None or not len(v):
                continue
            entry[n] = {**describe(n, v), "listed": False}
    out["blocks"] = blocks
    if other_blocks:
        out["other_blocks"] = other_blocks
    missing = {blk: [v for v in need if v not in blocks.get(blk, {})] for blk, need in REQUIRED_BINOUT.items()}
    out["required_missing"] = {k: v for k, v in missing.items() if v or k not in blocks}
    return out


PROBES = {  # 로그에서 세고 예시 줄을 남길 문구(판정이 아니라 관찰용)
    "version_line": r"(?i)\b(?:version|revision)\b",
    "normal_termination": r"(?i)n\s*o\s*r\s*m\s*a\s*l\s+t\s*e\s*r\s*m\s*i\s*n\s*a\s*t\s*i\s*o\s*n",
    "error_termination": r"(?i)e\s*r\s*r\s*o\s*r\s+t\s*e\s*r\s*m\s*i\s*n\s*a\s*t\s*i\s*o\s*n",
    "problem_cycle": r"(?i)problem\s+cycle",
    "problem_time": r"(?i)problem\s+time",
    "elapsed_or_cpu": r"(?i)elapsed\s+time|total\s+cpu\s+time",
    "implicit_step": r"(?i)implicit\s+(?:step|time\s*step|iteration)|equilibrium\s+iteration",
    "convergence": r"(?i)converg",
    "reformation_or_retry": r"(?i)reform|retry|step\s+size\s+(?:reduc|decreas)|automatic\s+time\s*step",
    "license": r"(?i)licen[sc]e|lmgrd|flexnet|checkout",
    "queue_or_wait": r"(?i)queue|waiting|wait\s+for",
    "memory": r"(?i)memory",
    "negative_volume_area": r"(?i)negative\s+(?:volume|area)",
    "penetration": r"(?i)penetrat",
    "warning": r"(?i)\*\*\*\s*warning",
    "error": r"(?i)\*\*\*\s*error",
}


#: 예시 줄을 싣지 않는 프로브(라이선스·대기 관련 줄에는 서버 이름이 섞인다) — 횟수만
PROBES_COUNT_ONLY = frozenset({"license", "queue_or_wait"})


#: 버전 후보: 대문자 R + 숫자 마디(점 0–2개 — LS-DYNA 버전 꼴 R16 / R16.1 / R16.1.0). 앞뒤가 영숫자·`-`·`_`·`.`에
#: 붙어 있으면(`R740-01`, `xR16`, 점 3개인 IPv4 꼴 `R10.20.30.40`) 이름의 일부로 보고 버린다
_VER_CAPTURE = re.compile(r"(?i:(?<![A-Za-z0-9._-])(smp|mpp)\s+([sd])\s+)?(?<![A-Za-z0-9._-])(R\d+(?:\.\d+){0,2})"
                          r"(?![A-Za-z0-9_-]|\.\d)", re.ASCII)
#: 점 없는 후보(`R16`)는 바로 앞에 이 문맥이 있을 때만 받는다(`Hostname R740 version`의 R740 은 버린다)
_VER_CONTEXT_STRICT = re.compile(r"(?i)(?:version|revision|smp|mpp)\s*[:=]?\s*$")
#: 후보가 여럿일 때 고르는 순서에 쓰는 문맥
_VER_CONTEXT = re.compile(r"(?i)(?:version|revision|ls-dyna|lsdyna|dyna)\s*[:=]?\s*$")
_REV_CAPTURE = re.compile(r"(?<![A-Za-z0-9._-])R\d+(?:\.\d+){0,2}-\d+-g[0-9a-f]{6,12}(?![A-Za-z0-9_-])", re.ASCII)
_PREC_CAPTURE = re.compile(r"(?i)\b(double|single)\s+precision\b")
_MODE_CAPTURE = re.compile(r"(?i)(?<![A-Za-z0-9_-])(smp|mpp)(?![A-Za-z0-9_-])")
_FORM_PROBES = frozenset({"normal_termination", "error_termination"})


def version_captures(line: str) -> dict[str, str]:
    """버전 줄에서 닫힌 형식만 뽑는다: 버전(R16.1.0 꼴), 리비전(R16.1-117-g… 꼴), smp/mpp, 정밀도. 원문 줄은 싣지 않는다.
    버전 후보는 점이 1–2개인 꼴이거나, 바로 앞에 `Version :`·`Revision`·`smp`/`mpp` 문맥이 있는 것만 받는다.
    여럿이면 `smp d`·`mpp s` 바로 뒤 → `Version :`·`LS-DYNA` 바로 뒤 → 마지막 후보 순으로 고른다."""
    out: dict[str, str] = {}
    rev = _REV_CAPTURE.search(line)
    if rev:
        out["revision"] = rev.group(0)
    rest = _REV_CAPTURE.sub(" ", line)
    cands = [c for c in _VER_CAPTURE.finditer(rest)
             if "." in c.group(3) or c.group(1) or _VER_CONTEXT_STRICT.search(rest[:c.start(3)])]
    m = (next((c for c in cands if c.group(1)), None)
         or next((c for c in cands if _VER_CONTEXT.search(rest[:c.start(3)])), None)
         or (cands[-1] if cands else None))
    if m:
        out["version"] = m.group(3)
        if m.group(1):
            out["mode"], out["precision"] = m.group(1).lower(), m.group(2).lower()
    if "mode" not in out:
        mode = _MODE_CAPTURE.search(line)
        if mode and out:
            out["mode"] = mode.group(1).lower()
    prec = _PREC_CAPTURE.search(line)
    if prec and "precision" not in out:
        out["precision"] = prec.group(1).lower()
    return out


def probe_logs(logs: Mapping[str, str], samples: int = 3) -> dict[str, Any]:
    """문구별 횟수. 원문 줄은 싣지 않는다:
    - `version_line`: 닫힌 형식 캡처(`version_captures`)만.
    - 종료 문구: 일치한 글자·공백 그대로(`forms` — "normal termination"의 글자와 공백뿐인 꼴).
    - 라이선스·대기: 횟수만.
    - 그 밖: `sanitize_line`을 거친 예시 줄(닫힌 어휘·숫자만). 라이선스·호스트 정보가 섞인 줄은 예시에서 뺀다."""
    out: dict[str, Any] = {}
    for key, pat in PROBES.items():
        rx = re.compile(pat)
        count = 0
        ex: list[str] = []
        forms: list[str] = []
        caps: list[dict[str, str]] = []
        for name, text in logs.items():
            for ln in text.split("\n"):
                m = rx.search(ln)
                if not m:
                    continue
                count += 1
                if key == "version_line":
                    cap = version_captures(ln)
                    if cap and cap not in caps and len(caps) < 5:
                        caps.append(cap)
                elif key in _FORM_PROBES:
                    form = re.sub(r"\s", " ", m.group(0))[:80]
                    if _term_form(form) and form not in forms and len(forms) < 3:
                        forms.append(form)
                elif key not in PROBES_COUNT_ONLY and len(ex) < samples \
                        and not _LICENSE_LINE.search(ln) and not _SENSITIVE_KEY.search(ln):
                    ex.append(f"[{safe_filename(name)}] {sanitize_line(ln.strip()[:200])}")
        rec: dict[str, Any] = {"count": count}
        if key == "version_line":
            rec["captures"] = caps
        elif key in _FORM_PROBES:
            rec["forms"] = forms
        else:
            rec["examples"] = ex
        out[key] = rec
    return out


_CYCLE_RX = re.compile(r"(?i)problem\s+cycle\s*=\s*(\d+)")


def step_info(binout: Mapping[str, Any], logs: Mapping[str, str], mo_tend: float | None, mo_dtmax: float | None,
              mo_dtout: float | None) -> dict[str, Any]:
    """스텝 수: glstat `cycle` 마지막 값 → 로그 `Problem cycle = N` 순으로 찾는다. 없으면 null."""
    out: dict[str, Any] = {"n_steps": None, "source": None}
    gl = (binout.get("blocks") or {}).get("glstat", {})
    cyc = gl.get("cycle") if isinstance(gl, Mapping) else None
    if isinstance(cyc, Mapping) and cyc.get("last") is not None:
        out.update(n_steps=int(cyc["last"]), source="binout glstat/cycle")
    if out["n_steps"] is None:
        hits = [int(m.group(1)) for t in logs.values() for m in _CYCLE_RX.finditer(t)]
        if hits:
            out.update(n_steps=max(hits), source="log 'Problem cycle'")
    t = gl.get("time") if isinstance(gl, Mapping) else None
    if isinstance(t, Mapping) and t.get("shape"):
        out["n_outputs_glstat"] = int(t["shape"][0])
    if mo_tend and mo_dtmax:
        out["min_steps_from_dtmax"] = int(round(mo_tend / mo_dtmax))  # implicit: DTMAX 가 강제하는 최소 스텝 수
    if mo_tend and mo_dtout:
        out["expected_outputs"] = int(round(mo_tend / mo_dtout)) + 1
    return out


# ======================================================================================
# 케이스 실행
# ======================================================================================
class _Never:
    def is_set(self) -> bool:
        return False


def load_support() -> Any:
    """tests/fixtures/solver/solver_support.py (시험과 같은 모듈 이름으로 한 번만 로드)."""
    if "solver_support" not in sys.modules:
        path = REPO / "tests" / "fixtures" / "solver" / "solver_support.py"
        if not path.is_file():
            raise FileNotFoundError("tests/fixtures/solver/solver_support.py not found - run from a git clone")
        spec = importlib.util.spec_from_file_location("solver_support", path)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules["solver_support"] = mod
        try:
            spec.loader.exec_module(mod)
        except BaseException:
            sys.modules.pop("solver_support", None)
            raise
    return sys.modules["solver_support"]


def polymer_material() -> Any:
    """폴리머형 기준 재료(G2 압축 픽스처와 같은 급): E 2.5 GPa, Swift 90 MPa·(0.01 + εp)^0.15 → σy/E ≈ 1.8%."""
    from matobserver.core.types import ElasticBlock, NeutralMaterial, TableRow

    rows = tuple(TableRow(ep, 90.0e6 * (0.01 + ep) ** 0.15) for ep in (0.0, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5, 0.8))
    return NeutralMaterial(elastic=ElasticBlock(2.5e9, 0.38, 1200.0), table=rows)


def _scale_output(case: Any, ratio: float) -> Any:
    """출력 간격·implicit 최대 증분에 `ratio`를 곱한 케이스(엔진 7단계 간격 흉내)."""
    eps = {mode: {**dict(p), "mo_dtout": p["mo_dtout"] * ratio, "mo_dtmax": p["mo_dtmax"] * ratio}
           for mode, p in case.engine_params_si.items()}
    out = dataclasses.replace(case.output, dt_out_s=case.output.dt_out_s * ratio, dt_max_s=case.output.dt_max_s * ratio)
    return dataclasses.replace(case, engine_params_si=eps, output=out)


#: 엔진 출력 간격 규칙(`rule_dx_ratio`)이 읽는 설정 키 — 이 값들만 복사해 `alignment.output_rule`만 바꾼 설정을 만든다.
#: 보고서에 싣지 않으므로 이 도구의 어휘가 아니다(`_NOT_VOCAB`)
_RULE_KEYS = ("alignment.grid_points", "alignment.elastic_min_points", "alignment.plastic_min_points",
              "alignment.output_oversample", "alignment.output_elastic_min_steps", "alignment.toe_fit_min_points",
              "alignment.output_max_steps", "solver.d3plot_frames")


def rule_dx_ratio(cfg: Any, rule: str, fraction: float) -> float:
    """(1.7, testspec.md §5.3) 엔진 출력 간격 규칙 `rule`(grid_min | region)의 기준 간격 Δx를 이 도구의 균일 간격
    X_u/(grid_points − 1)(`compression` 케이스 — dry-run `output_request`와 같은 근사)에 대한 비로 돌려준다.

    시험 곡선 대신 X_l = 0, X_u = 1, x_e = `fraction`인 엔진 5단계 격자(정렬 `prepare_test`와 같은 Ω1·Ω2 점 수
    n1 = max(elastic_min_points, round(N·f)), n2 = max(N − n1, plastic_min_points))를 만들고, 간격 자체는 엔진 공개 함수
    `engine.alignment.output_dx`로 계산한다(규칙·n_e 적용값을 복제하지 않는다). 출력 간격 dt_out·dt_max는 이 비를 곱한 값.
    스텝 수 상한 `alignment.output_max_steps`(엔진 `output_intervals`가 적용)는 적용하지 않는다 — 이 도구의 grid_min·region
    케이스는 상한 없는 간격으로 돈다."""
    import numpy as np

    from matobserver.engine.alignment import AlignedTest, output_dx

    view: dict[str, Any] = {k: cfg.get(k) for k in _RULE_KEYS}
    view["alignment.output_rule"] = rule
    n = int(view["alignment.grid_points"])
    n1 = max(int(view["alignment.elastic_min_points"]), int(round(n * fraction)))
    n2 = max(n - n1, int(view["alignment.plastic_min_points"]))
    grid = np.concatenate([np.linspace(0.0, fraction, n1), np.linspace(fraction, 1.0, n2 + 1)[1:]])
    region = np.array(["elastic"] * n1 + ["plastic"] * n2, dtype=object)
    empty = np.zeros(0)
    # 키워드 인자(필드 순서가 바뀌어도 틀리지 않게). 키워드 이름은 이 도구의 어휘가 아니다(`_source_strings`)
    test = AlignedTest(response_key="force", axis="displacement", x=empty, y=empty, x0=0.0, k0=None, F_peak=1.0,
                       X_l=0.0, X_u=1.0, x_fail=1.0, x_e=float(fraction), grid=grid, region=region,
                       f_exp=np.zeros_like(grid), n_elastic=n1, n_plastic=n2, elastic_raw_points=0)
    return float(output_dx(test, view)) * max(n - 1, 1)


def build_cases(ss: Any, cfg: Any, root: Path, only: Sequence[str] | None, dense: bool) -> list[dict[str, Any]]:
    """최소 케이스 정의. 각 항목: name, group, output_rule, describe, make() → (case, material).

    (1.7, G3-15) 압축 출력 간격 규칙 비교: `compression_dense` = 1.6 규칙 grid_min, `compression_region` = 1.7 기본
    region(둘 다 Ω1 = 창의 `DENSE_ELASTIC_FRACTION`, 간격은 엔진 함수 `rule_dx_ratio`). region 케이스는 균일 케이스보다
    스텝이 적어 `--skip-dense`와 무관하게 돌린다."""
    dense_ratio = rule_dx_ratio(cfg, "grid_min", DENSE_ELASTIC_FRACTION)
    region_ratio = rule_dx_ratio(cfg, "region", DENSE_ELASTIC_FRACTION)

    def bending() -> tuple[Any, Any]:
        d = root / "bending" / "in"
        mesh = ss.write_specimen(d / "mesh", nx=40, ny=5, nz=4, topology="hex8")
        jig = ss.write_jig(d / "mesh" / "jig", n_arc=12, ny=6)
        return ss.make_case("bending3p-param", d, mesh=mesh, jig=jig, x_u=0.004, cfg=cfg), ss.body_material()

    def compression(tag: str, ratio: float | None) -> Callable[[], tuple[Any, Any]]:
        def make() -> tuple[Any, Any]:
            d = root / tag / "in"
            n = 12
            mesh = ss.write_axisym_specimen(d / "mesh", nr=n, ny=2 * n)
            jig = ss.write_platen_jig(d / "mesh" / "jig", mesh, n=2 * n, elform=15)
            case = ss.make_case("compression-axisym", d, mesh=mesh, jig=jig, x_u=x_u_cmp, cfg=cfg,
                                params={"fric": 0.1})
            return (case if ratio is None else _scale_output(case, ratio)), polymer_material()
        return make

    x_u_cmp = 0.3 * ss.CYL_H  # 압축 창 끝 X_u(공칭 변형률 0.3) — 출력 규칙 비교 격자의 끝

    cases = [
        {"name": "bending", "group": "bending", "output_rule": "uniform", "make": bending,
         "describe": "3-point bending 64x10x4 mm, hex8 40x5x4, elastic-plastic, deflection 4 mm, uniform output grid"},
        {"name": "compression", "group": "compression", "output_rule": "uniform", "make": compression("compression", None),
         "describe": "axisymmetric cylinder D10 h10 mm, ELFORM 15 12x24, polymer-type table, mu 0.1, nominal strain 0.3, "
                     "uniform output grid"},
    ]
    if dense:
        cases.append(
            {"name": "compression_dense", "group": "compression", "output_rule": "grid_min", "x_u": x_u_cmp,
             "make": compression("compression_dense", dense_ratio),
             "describe": f"same as compression, output interval and implicit DTMAX x {dense_ratio:.3f} "
                         f"(engine rule grid_min with elastic range = {DENSE_ELASTIC_FRACTION:g} of the window, "
                         f"design review H3)"})
    cases.append(
        {"name": "compression_region", "group": "compression", "output_rule": "region", "x_u": x_u_cmp,
         "make": compression("compression_region", region_ratio),
         "describe": f"same as compression, output interval and implicit DTMAX x {region_ratio:.3f} "
                     f"(engine rule region with elastic range = {DENSE_ELASTIC_FRACTION:g} of the window)"})
    if only:
        cases = [c for c in cases if c["group"] in only or c["name"] in only]
    return cases


def _log_excerpts(rundir: Path, include: bool) -> dict[str, Any]:
    """로그별 줄 수. `include`(--log-excerpts)면 앞·끝 줄을 `sanitize_line`으로 걸러 싣는다(라이선스·호스트 정보 줄은
    통째로 `<redacted>`)."""
    from matobserver.solvers.lsdyna.termination import mpp_message_files

    def clean(ln: str) -> str:
        return "<redacted>" if _LICENSE_LINE.search(ln) or _SENSITIVE_KEY.search(ln) else sanitize_line(ln[:200])

    out: dict[str, Any] = {}
    names = [rundir / n for n in ("d3hsp", "messag", "mo_run.log")] + mpp_message_files(rundir)[:2]
    for p in names:
        if p.is_file():
            ht = head_tail(read_text(p))
            rec: dict[str, Any] = {"n_lines": ht["n_lines"]}
            if include:
                rec["head"] = [clean(ln) for ln in ht["head"]]
                rec["tail"] = [clean(ln) for ln in ht["tail"]]
            out[safe_filename(p.name)] = rec
    return out


def _judge_logs(adapter: Any, rundir: Path) -> tuple[dict[str, Any], dict[str, str]]:
    from matobserver.solvers.lsdyna.termination import judge, read_logs

    s = adapter.runner_settings()
    logs = read_logs(rundir) if rundir.is_dir() else {}
    info = judge(logs, termination_patterns=s.termination_patterns, license_patterns=s.license_patterns,
                 divergence_patterns=s.divergence_patterns, version_pattern=s.version_pattern)
    text = "\n".join(logs.values())
    return {"verdict": enum(info.verdict, VERDICTS), "phrase_matched": bool(info.message),
            "version": safe_version(info.version),
            # 설정의 라이선스 문구가 각각 몇 번 나왔는지(순서 = license_error_patterns 순서). 문구 본문은 싣지 않는다
            "license_pattern_hits": [_count(pat, text) for pat in s.license_patterns],
            # (1.7, G3-16) 대기·획득 문구 설정(license_wait_patterns·license_acquired_patterns, 기본 [])의 패턴별 일치 여부
            # (순서 = 설정 순서, 잘못된 정규식은 null — 대기 분류와 같이 로그 파일마다 찾는다). 문구 본문·일치한 줄은 싣지 않는다
            "license_wait_pattern_matched": [_matched(pat, logs) for pat in s.license_wait_patterns],
            "license_acquired_pattern_matched": [_matched(pat, logs) for pat in s.license_acquired_patterns],
            "license_wait_check": license_wait_check(s, logs, rundir)}, logs


def _count(pattern: str, text: str) -> int | None:
    try:
        return len(re.findall(pattern, text))
    except re.error:
        return None


def _matched(pattern: str, logs: Mapping[str, str]) -> bool | None:
    """패턴 하나가 로그 파일 가운데 하나에서라도 일치하는가. 실행기 대기 분류(`license_wait_check`)와 같은 함수
    (`license_wait_evidence` — 파일마다, 줄바꿈 정규화)로 찾는다: 파일 경계를 넘는 일치는 둘 다 세지 않는다. 잘못된 정규식은 None."""
    from matobserver.solvers.lsdyna.termination import license_wait_evidence

    try:
        re.compile(pattern)  # 로그가 없어도 잘못된 정규식은 None
        hit, _ = license_wait_evidence(logs, wait_patterns=(pattern,), acquired_patterns=())
    except re.error:
        return None
    return hit is not None


def license_wait_check(s: Any, logs: Mapping[str, str], rundir: Path) -> dict[str, Any]:
    """(1.7, G3-16·S-22) 실행기의 라이선스 대기 분류 조건(plugins.md §4.2 — 시간 초과로 끝난 시도에만 적용)을 이 로그에
    대어 본 불리언: (a) `wait_phrase` 대기 문구 일치, (b) `output_steps` binout 시간 단계 수(0 = 출력 없음, 읽지 못하면
    null = 출력 있음으로 봄), (c) `acquired_phrase` 획득 문구 일치, `license_wait` = (a) 참·(b) 0·(c) 거짓. 대기 문구 설정이
    비었으면(기본) 문구 항목과 `license_wait`는 null. 판정 함수는 실행기와 같은 것(`license_wait_evidence`)을 쓴다."""
    from matobserver.solvers.lsdyna.binout import output_time_steps
    from matobserver.solvers.lsdyna.termination import license_wait_evidence

    waits, acq = tuple(s.license_wait_patterns), tuple(s.license_acquired_patterns)
    try:
        steps = output_time_steps(rundir) if rundir.is_dir() else 0
    except Exception:  # noqa: BLE001 - 읽기 실패는 실행기와 같이 「출력 있음」(null)
        steps = None
    out: dict[str, Any] = {"wait_phrase": None, "acquired_phrase": None, "output_steps": steps, "license_wait": None}
    if not waits:
        return out
    try:
        wait, got = license_wait_evidence(logs, wait_patterns=waits, acquired_patterns=acq)
    except re.error:
        return out
    out.update(wait_phrase=wait is not None, acquired_phrase=(got is not None) if acq else None)
    out["license_wait"] = bool(wait is not None and steps == 0 and got is None)
    return out


def run_structural_case(adapter: Any, spec: Mapping[str, Any], root: Path, ncpu: int, timeout_s: float,
                        log_excerpts: bool, curves: dict[str, Any] | None = None) -> dict[str, Any]:
    """케이스 1개 실행·기록. `curves`(선택)에 추출한 하중–변위 곡선 (x, F)를 케이스 이름으로 넣는다 — 출력 규칙 비교
    (`output_rule_check`)용이고 보고서에는 싣지 않는다."""
    rec: dict[str, Any] = {"describe": spec["describe"], "ncpu": ncpu, "timeout_s": timeout_s}
    if spec.get("output_rule") in OUTPUT_RULES:
        rec["output_rule"] = spec["output_rule"]
    case, material = spec["make"]()
    workdir = root / spec["name"] / "run"
    prep = adapter.prepare(case, {"body": material}, workdir, mode="implicit")
    prim = dict(case.engine_params_si.get("implicit", {}))
    rec["intervals"] = {k: prim.get(k) for k in ("mo_tend", "mo_dend", "mo_dtout", "mo_dtmax", "mo_dtplt")}
    rec["started_utc"] = utc_now()
    with Watcher(workdir) as w:
        st = adapter.run(prep, ncpu, timeout_s, _Never())
    rec["ended_utc"] = utc_now()
    rec["first_file_s"] = dict(w.first)  # 시작 후 각 파일이 처음 생긴 시각(s) — 라이선스 대기 관찰
    rec.update(state=enum(st.state.value, STATES), mode_used=enum(st.mode_used, MODES),
               fallback_used=bool(st.fallback_used), elapsed_s=round(float(st.elapsed_s), 2),
               solver_version=safe_version(st.solver_version), license_waits=int(st.license_waits),
               warning_codes=[enum(i.code, error_codes()) for i in st.warnings])
    rundir = adapter.result_dir(prep, st)
    rec["judge"], logs = _judge_logs(adapter, rundir)
    if st.fallback_used:  # implicit 실패 원인 문구는 implicit 폴더에 있다
        rec["implicit_judge"], imp_logs = _judge_logs(adapter, Path(prep.main_file).parent)
        rec["implicit_log_probes"] = probe_logs(imp_logs)
        rec["implicit_logs"] = _log_excerpts(Path(prep.main_file).parent, log_excerpts)
    rec["log_probes"] = probe_logs(logs)
    rec["logs"] = _log_excerpts(rundir, log_excerpts)
    rec["binout"] = binout_inventory(rundir)
    rec["steps"] = step_info(rec["binout"], logs, prim.get("mo_tend"), prim.get("mo_dtmax"), prim.get("mo_dtout"))
    if rec["steps"]["n_steps"] and rec["elapsed_s"]:
        rec["steps"]["seconds_per_step"] = round(rec["elapsed_s"] / rec["steps"]["n_steps"], 4)
    try:
        ex = adapter.extract(prep, st)
        c = ex.curves.get("force_disp")
        rec["extract"] = {"ok": c is not None, "curves": sorted(k if closed_name(k) else "other" for k in ex.curves),
                          "scalars": sorted(k if closed_name(k) else "other" for k in ex.scalars),
                          "energy": {k: float(v) for k, v in dict(getattr(ex, "energy", {}) or {}).items()
                                     if closed_name(k)}}
        if c is not None:
            rec["extract"].update(n_points=int(len(c.x)), x_max_m=float(max(c.x, default=0.0)),
                                  force_max_N=float(max(c.y, default=0.0)))
            if curves is not None and spec.get("x_u"):
                curves[spec["name"]] = (list(map(float, c.x)), list(map(float, c.y)), float(spec["x_u"]))
    except Exception as e:  # noqa: BLE001 - 추출 실패도 수집 대상
        rec["extract"] = {"ok": False, "error": exc_name(e)}
    rec["disk"] = dir_usage(workdir)
    return rec


ERROR_DECK = "*KEYWORD\n*TITLE\nmatobserver g3 intentional input error\n*MATOBSERVER_NOT_A_KEYWORD\n         1\n*END\n"


def run_error_deck(adapter: Any, root: Path, ncpu: int, timeout_s: float, log_excerpts: bool) -> dict[str, Any]:
    """일부러 틀린 덱 — 오류 종료 문구와 종료 코드 동작을 본다."""
    from matobserver.solvers.lsdyna.runner import run_batch

    d = root / "error_deck" / "run"
    d.mkdir(parents=True, exist_ok=True)
    main = d / "main.k"
    main.write_text(ERROR_DECK, encoding="ascii", newline="\n")
    rec: dict[str, Any] = {"describe": "deck with an unknown keyword (expected: error termination)", "ncpu": ncpu,
                           "started_utc": utc_now()}
    with Watcher(d) as w:
        r = run_batch(adapter.runner_settings(), main, ncpu, timeout_s, _Never(), "implicit")
    rec["ended_utc"] = utc_now()
    rec["first_file_s"] = dict(w.first)
    rec.update(state=enum(r.state.value, STATES), elapsed_s=round(float(r.elapsed_s), 2), solver_version=safe_version(r.version),
               license_waits=int(r.license_waits))
    rec["judge"], logs = _judge_logs(adapter, d)
    rec["log_probes"] = probe_logs(logs)
    rec["logs"] = _log_excerpts(d, log_excerpts)
    rec["disk"] = dir_usage(d)
    return rec


def output_rule_check(cases: Mapping[str, Any], curves: Mapping[str, Any], cfg: Any) -> dict[str, Any]:
    """(1.7, G3-15 ②) 압축 출력 간격 규칙 비교 — 숫자·불리언만. grid_min = `compression_dense`, region =
    `compression_region`(Ω1 = 창의 `DENSE_ELASTIC_FRACTION`). 두 케이스가 모두 정상 종료하고 곡선을 추출했으면 엔진 5단계
    격자(X_l = 0, X_u = 압축 창 끝, x_e = f·X_u, `rule_dx_ratio`와 같은 점 수) 위에서 두 곡선을 선형 보간해
    `force_max_rel_error` = max|F_region − F_grid_min| / 격자 위 최대 |F_grid_min|, `initial_stiffness_rel_error` = Ω1
    격자점 직선 맞춤 기울기 비 − 1을 낸다. 굽힘은 실행하지 않고 Ω1 비율 `BENDING_ELASTIC_FRACTION`에서 두 규칙의 간격이
    같은지만 계산한다(`bending_same_interval`). 곡선에 NaN·inf 가 있거나 결과가 유한하지 않으면 비교 수치는 null(측정 안 됨 —
    G3-R `info`), 그 밖의 수도 유한하지 않으면 null(`_num`)."""
    import numpy as np

    g, r = cases.get("compression_dense") or {}, cases.get("compression_region") or {}
    dx_g = rule_dx_ratio(cfg, "grid_min", DENSE_ELASTIC_FRACTION)
    dx_r = rule_dx_ratio(cfg, "region", DENSE_ELASTIC_FRACTION)
    out: dict[str, Any] = {
        "elastic_fraction": DENSE_ELASTIC_FRACTION, "dx_ratio_grid_min": _num(dx_g), "dx_ratio_region": _num(dx_r),
        "bending_same_interval": rule_dx_ratio(cfg, "grid_min", BENDING_ELASTIC_FRACTION)
        == rule_dx_ratio(cfg, "region", BENDING_ELASTIC_FRACTION),
        "output_steps_grid_min": _num((g.get("steps") or {}).get("min_steps_from_dtmax")),
        "output_steps_region": _num((r.get("steps") or {}).get("min_steps_from_dtmax")),
        "steps_grid_min": _num((g.get("steps") or {}).get("n_steps")),
        "steps_region": _num((r.get("steps") or {}).get("n_steps")),
        "elapsed_s_grid_min": _num(g.get("elapsed_s")), "elapsed_s_region": _num(r.get("elapsed_s")),
        "force_max_rel_error": None, "initial_stiffness_rel_error": None, "force_limit": FORCE_RULE_LIMIT,
    }
    if not (g.get("state") == "normal" and r.get("state") == "normal"
            and "compression_dense" in curves and "compression_region" in curves):
        return out

    def curve(name: str) -> tuple[Any, Any, float]:
        x, y, x_u = curves[name]
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        i = np.argsort(x, kind="stable")
        return x[i], y[i], float(x_u)

    xg, fg, x_u = curve("compression_dense")
    xr, fr, _ = curve("compression_region")
    if not (math.isfinite(x_u) and all(bool(np.isfinite(a).all()) for a in (xg, fg, xr, fr))):
        return out  # NaN·inf 가 든 곡선은 비교하지 않는다(측정 안 됨)
    hi = min(float(x_u), float(xg[-1]), float(xr[-1])) if xg.size and xr.size else 0.0
    if not hi > 0:
        return out
    n = int(cfg.get("alignment.grid_points"))
    f = DENSE_ELASTIC_FRACTION
    n1 = max(int(cfg.get("alignment.elastic_min_points")), int(round(n * f)))
    n2 = max(n - n1, int(cfg.get("alignment.plastic_min_points")))
    x_e = f * hi
    grid = np.concatenate([np.linspace(0.0, x_e, n1), np.linspace(x_e, hi, n2 + 1)[1:]])
    g_on, r_on = np.interp(grid, xg, fg), np.interp(grid, xr, fr)
    peak = float(np.max(np.abs(g_on)))
    if peak > 0:
        out["force_max_rel_error"] = _num(float(np.max(np.abs(r_on - g_on))) / peak)
    el = grid[:n1]
    if el.size >= 2 and float(np.ptp(el)) > 0:
        kg = float(np.polyfit(el, g_on[:n1], 1)[0])
        kr = float(np.polyfit(el, r_on[:n1], 1)[0])
        if kg != 0:
            out["initial_stiffness_rel_error"] = _num(kr / kg - 1.0)
    return out


# ======================================================================================
# (1.8) G3-17 direct joint 게이트 — 결과 JSON 두 실행 비교(수·불리언·고정 어휘만)
# ======================================================================================
def _mapping(v: Any) -> Mapping[str, Any]:
    return v if isinstance(v, Mapping) else {}


def _seq(v: Any) -> list[Any]:
    return list(v) if isinstance(v, (list, tuple)) else []


def load_result(path: Path) -> tuple[Mapping[str, Any] | None, str | None]:
    """결과 JSON(E6 `GET /v1/calibrations/{job_id}/result` 본문) 1개 → (사전, None) 또는 (None, 거부 사유 `RESULT_REJECTS`).
    텍스트는 `read_text(strict=True)`로 읽는다(`--mask-file`과 같다 — 인코딩이 섞이거나 어느 인코딩으로도 읽히지 않으면 거부).
    경로·파일 이름·내용은 어디에도 싣지 않는다(호출자는 사유만 센다)."""
    try:
        if not path.is_file():
            return None, "missing"
        if path.stat().st_size > RESULT_MAX_BYTES:
            return None, "too_large"
        text = read_text(path, strict=True)
    except MixedEncodingError:
        return None, "mixed_encoding"
    except UnicodeError:
        return None, "not_text"
    except OSError:
        return None, "missing"
    try:
        obj = json.loads(text)
    except Exception:  # noqa: BLE001 - JSON 아님·지나친 중첩(RecursionError) 모두 같은 사유
        return None, "not_json"
    if not isinstance(obj, Mapping) or not isinstance(_mapping(_mapping(obj.get("metadata")).get("elastic")).get("moduli"),
                                                       Mapping):
        return None, "not_a_result"
    return obj, None


def _swift_error(slot_res: Mapping[str, Any]) -> float | None:
    """카드 테이블(유효 범위)의 Swift 참값(G3-14 재료) 대비 최대 상대 오차. 모양이 다르면 None."""
    rows = _seq(_mapping(slot_res.get("card_blocks")).get("table"))
    lim = _num(_mapping(slot_res.get("valid_range")).get("max_plastic_strain"))
    K, e0, n = G3_14_SWIFT
    errs = []
    for r in rows:
        ep, sg = _num(_mapping(r).get("plastic_strain")), _num(_mapping(r).get("true_stress"))
        if ep is None or sg is None or ep < 0 or (lim is not None and ep > lim * (1 + 1e-9)):
            continue
        errs.append(abs(sg / (K * (e0 + ep) ** n) - 1.0))
    return _num(max(errs)) if errs else None


def result_summary(res: Mapping[str, Any], kind: str) -> dict[str, Any]:
    """결과 1개의 종류 `kind` 요약(수·불리언·열거 값만): 쓴 방법·출처·joint 사유, 직접 E·joint E·카드 E, G3-14 참값 대비
    E·테이블 오차, J, 평가 수, 직접 산정 se_rel 최대·ρ_E(반쪽 기울기 비) 범위. 문자열 값은 고정 목록에 없으면 `other`."""
    md = _mapping(res.get("metadata"))
    el = _mapping(md.get("elastic"))
    mk = _mapping(_mapping(el.get("moduli")).get(kind))
    direct, joint = _mapping(mk.get("direct")), _mapping(mk.get("joint"))
    tests = [_mapping(t) for t in _seq(direct.get("per_test"))]
    se = [v for v in (_num(t.get("se_rel")) for t in tests) if v is not None]
    halves = [v for v in (_num(_mapping(r).get("halves_ratio")) for t in tests for r in _seq(t.get("runs"))) if v is not None]
    E_final = _num(mk.get("value_final"))
    slot_name = el.get("slot")
    slot = next((_mapping(s) for s in _seq(res.get("slots"))
                 if isinstance(slot_name, str) and _mapping(s).get("slot") == slot_name), {})
    return {"method": enum(el.get("method"), ELASTIC_METHODS), "used_source": enum(mk.get("used_source"), E_SOURCES),
            "joint_enabled": joint.get("enabled") is True, "joint_reason": enum(joint.get("reason"), JOINT_REASONS),
            "E_direct": _num(direct.get("value")), "E_joint": _num(joint.get("E_final")), "E_final": E_final,
            "E_rel_error": _num(E_final / G3_14_E - 1.0) if E_final else None,
            "table_max_rel_error": _swift_error(slot) if slot else None,
            "J": _num(_mapping(md.get("residuals")).get("J")),
            "evaluations": _num(_mapping(md.get("termination")).get("evaluations")),
            "se_rel_max": max(se) if se else None,
            "halves_ratio_min": min(halves) if halves else None, "halves_ratio_max": max(halves) if halves else None}


def _gate_g(summary: Mapping[str, Any]) -> float | None:
    """joint 켬 실행의 g = E_joint/E_d − 1(부호 있음). joint E가 없으면(joint 미실행) None."""
    ed, ej = _num(summary.get("E_direct")), _num(summary.get("E_joint"))
    return _num(ej / ed - 1.0) if ed and ej else None


def _role(summary: Mapping[str, Any]) -> str | None:
    """두 실행의 구분: `off` = 1.8 기본(joint 끔, 사유 `config_off`), `on` = `engine.elastic_direct.joint: on`."""
    if summary["method"] != "direct":
        return None
    if summary["joint_enabled"] and summary["joint_reason"] == "config_on":
        return "on"
    if not summary["joint_enabled"] and summary["joint_reason"] == "config_off":
        return "off"
    return None


def joint_gate(results: Sequence[str | Path], noisy: Sequence[str | Path] = ()) -> dict[str, Any]:
    """(1.8, G3-17) 무잡음 가상 시험 결과(`results` — 구성마다 1.8 기본 실행과 `joint: on` 실행)와 잡음 시드의 `joint: on`
    결과(`noisy`, 기록)로 종류별 게이트 표를 만든다. 실행 구분은 파일 이름이 아니라 결과의 `metadata.elastic.moduli.<k>.joint`
    (`enabled`·`reason`)로 한다. 판정 g₀ = |E_joint/E_d − 1|(joint 켬 실행 안의 직접 E와 joint E). 같은 종류·구분이 둘 이상이면
    처음 것을 쓰고 `unpaired`에 센다. 보고서에는 수·불리언·고정 어휘만 — 경로·파일 이름·결과의 문자열(잡 id, 슬롯 이름,
    경고 문구 등)은 싣지 않는다."""
    rejected: dict[str, int] = {}
    unpaired = 0
    kinds: dict[str, dict[str, Any]] = {}
    noisy_g: dict[str, list[float]] = {}

    def accept(paths: Sequence[str | Path]) -> list[Mapping[str, Any]]:
        out = []
        for p in paths:
            res, why = load_result(Path(p))
            if why:
                rejected[why] = rejected.get(why, 0) + 1
            else:
                out.append(res)
        return out

    for res in accept(results):
        moduli = _mapping(_mapping(_mapping(res.get("metadata")).get("elastic")).get("moduli"))
        for kind in MODULUS_KINDS:
            if kind not in moduli:
                continue
            s = result_summary(res, kind)
            role = _role(s)
            slot = kinds.setdefault(kind, {"off": None, "on": None})
            if role is None or slot[role] is not None:
                unpaired += 1
                continue
            slot[role] = s
    for res in accept(noisy):
        moduli = _mapping(_mapping(_mapping(res.get("metadata")).get("elastic")).get("moduli"))
        for kind in MODULUS_KINDS:
            if kind in moduli:
                s = result_summary(res, kind)
                g = _gate_g(s) if _role(s) == "on" else None
                if g is None:
                    unpaired += 1
                else:
                    noisy_g.setdefault(kind, []).append(abs(g))
    import numpy as np

    for kind in MODULUS_KINDS:
        rec = kinds.get(kind)
        if rec is None and kind not in noisy_g:
            continue
        rec = kinds.setdefault(kind, {"off": None, "on": None})
        g = _gate_g(rec["on"]) if rec["on"] else None
        rec.update(g0=_num(abs(g)) if g is not None else None, g0_signed=g,
                   direct_above_fe=(g < 0) if g is not None else None,
                   exceeds=(abs(g) > JOINT_GATE_LIMIT) if g is not None else None)
        gs = noisy_g.get(kind) or []
        rec["noisy"] = {"n": len(gs), "g_median": _num(float(np.median(gs))) if gs else None,
                        "g_max": _num(max(gs)) if gs else None,
                        "n_over_limit": sum(1 for v in gs if v > JOINT_GATE_LIMIT)}
    measured = {k: v["g0"] for k, v in kinds.items() if v.get("g0") is not None}
    over = any(v > JOINT_GATE_LIMIT for v in measured.values())
    complete = {"compressive", "flexural"} <= set(measured)
    return {"g_limit": JOINT_GATE_LIMIT, "true_E": G3_14_E, "true_swift": list(G3_14_SWIFT),
            "files": {"given": len(results), "noisy_given": len(noisy), "rejected": rejected, "unpaired": unpaired},
            "kinds": kinds, "complete": complete,
            "recommend_joint_on": True if over else (False if complete else None)}


# ======================================================================================
# (1.8) G3-18 압축 마찰 보정식 대조 — MAT_001 축대칭 원기둥의 겉보기 강화
# ======================================================================================
#: 계산에 읽기만 하는 설정 키(보고서에 싣지 않는다 — `_NOT_VOCAB`)
_FRICTION_KEYS = ("engine.elastic_direct.friction_beta_coeff",)


def friction_points() -> list[dict[str, Any]]:
    """G3-18 격자: 권장 μ 범위 밖(①′, 판정) → 검증 범위(①, 기록) → μ 0·ν 0.49 기준 순서(라이선스·시간으로 끊겨도 판정 점이
    먼저 남게). 원소: grid, h_over_d, mu, poisson(ν)."""
    out = []
    for grid, pairs in (("extended", EF_EXTENDED), ("primary", EF_PRIMARY), ("baseline", EF_BASELINE)):
        for hd in EF_ASPECTS:
            out.extend({"grid": grid, "h_over_d": hd, "mu": mu, "poisson": nu} for mu, nu in pairs)
    return out


def beta_coeff(cfg: Any) -> float:
    try:
        v = _num(cfg.get(_FRICTION_KEYS[0]))
    except Exception:  # noqa: BLE001
        v = None
    return float(v) if v is not None and v > 0 else EF_BETA_COEFF_DEFAULT


def _beta_formula(c: float, p: Mapping[str, Any]) -> float:
    """testspec.md §8.9.4 β = c_β·ν·μ·D₀/h₀."""
    return c * float(p["poisson"]) * float(p["mu"]) / float(p["h_over_d"])


def friction_row(p: Mapping[str, Any], c: float, k_ratio: float | None) -> dict[str, Any]:
    """점 하나의 표 행: β_식, β_LS = k_app·h₀/(E·A₀) − 1, e_β = (1 + β_LS)/(1 + β_식) − 1(마찰 보정 직접 E의 상대 오차),
    β 차 = β_식 − β_LS, 검증 범위 안인지(`in_range` — testspec.md §8.9.4)."""
    bf = _beta_formula(c, p)
    k = _num(k_ratio)
    row = {"grid": p["grid"], "h_over_d": p["h_over_d"], "mu": p["mu"], "poisson": p["poisson"], "beta_formula": _num(bf),
           "in_range": 0.5 <= p["h_over_d"] <= 2.0 and p["mu"] <= 0.2 and 0.30 <= p["poisson"] <= 0.45,
           "k_ratio": k, "beta_ls": None, "e_beta": None, "beta_diff": None}
    if k is not None and k > 0:
        row.update(beta_ls=_num(k - 1.0), e_beta=_num(k / (1.0 + bf) - 1.0), beta_diff=_num(bf - (k - 1.0)))
    return row


def friction_summary(rows: Sequence[Mapping[str, Any]], c: float) -> dict[str, Any]:
    """(1.8, G3-18) 표와 판정 기록(module-boundaries.md §8.1 G3-18): ①′(`extended`) 모든 점 |e_β| ≤ 0.75%면 `keep`(1.8 규칙
    유지). 넘으면 먼저 계수를 ①·①′ 전체로 다시 맞춘다 — c* = Σ β_LS·x / Σ x²(x = ν·μ·D₀/h₀, μ > 0 점) — c*로 ①′ 모든 점
    ≤ 0.75%이고 ① 모든 점 |β 식 − β_LS| ≤ 0.5%p면 `refit`(계수 조정 MINOR), 아니면 `femu_redecide`(「femu 전환 재결정」 —
    결정 기록에 측정 표·선택지를 올려 사용자 결정). ①′ 점이 다 측정되지 않았으면 `not_measured`. ①의 0.5%p 초과 점 수
    (`primary_over_limit`)는 계수·적용 범위 조정 결정 기록용(판정과 별도)."""
    def measured(grid: str) -> list[Mapping[str, Any]]:
        return [r for r in rows if r.get("grid") == grid and _num(r.get("e_beta")) is not None]

    ext, prim = measured("extended"), measured("primary")
    n_ext = sum(1 for r in rows if r.get("grid") == "extended")
    n_prim = sum(1 for r in rows if r.get("grid") == "primary")
    ext_max = max((abs(r["e_beta"]) for r in ext), default=None)
    prim_max = max((abs(r["beta_diff"]) for r in prim), default=None)
    fit = [r for r in ext + prim if r["mu"] > 0]
    sxx = sum((r["poisson"] * r["mu"] / r["h_over_d"]) ** 2 for r in fit)
    c_star = _num(sum(r["beta_ls"] * r["poisson"] * r["mu"] / r["h_over_d"] for r in fit) / sxx) if sxx > 0 else None
    r_ext = r_prim = None
    if c_star is not None:
        r_ext = max((abs(friction_row(r, c_star, r["k_ratio"])["e_beta"]) for r in ext), default=None)
        r_prim = max((abs(friction_row(r, c_star, r["k_ratio"])["beta_diff"]) for r in prim), default=None)
    if len(ext) < n_ext or not ext:
        verdict = "not_measured"
    elif ext_max is not None and ext_max <= EF_E_BETA_LIMIT:
        verdict = "keep"
    elif (r_ext is not None and r_ext <= EF_E_BETA_LIMIT and len(prim) == n_prim
          and (r_prim is None or r_prim <= EF_DIFF_LIMIT)):
        verdict = "refit"
    else:
        verdict = "femu_redecide"
    return {"beta_coeff": c, "E": EF_E, "strain": EF_STRAIN, "e_beta_limit": EF_E_BETA_LIMIT,
            "beta_diff_limit": EF_DIFF_LIMIT, "extended_total": n_ext, "extended_measured": len(ext),
            "extended_max_abs_e_beta": _num(ext_max), "primary_total": n_prim, "primary_measured": len(prim),
            "primary_max_abs_beta_diff": _num(prim_max),
            "primary_over_limit": sum(1 for r in prim if abs(r["beta_diff"]) > EF_DIFF_LIMIT),
            "refit_coeff": c_star, "refit_extended_max_abs_e_beta": _num(r_ext),
            "refit_primary_max_abs_beta_diff": _num(r_prim), "verdict": verdict, "rows": [dict(r) for r in rows]}


def run_friction_point(adapter: Any, ss: Any, cfg: Any, root: Path, i: int, p: Mapping[str, Any], c: float, ncpu: int,
                       timeout_s: float) -> dict[str, Any]:
    """G3-18 점 하나: 축대칭 원기둥 D 10 mm·h₀ = h₀/D₀ × 10 mm(ELFORM 15, 반지름 12요소·정사각에 가까운 요소), 강체 압판
    마찰 μ(레시피 `fric`), MAT_001 E 70 GPa·ν, 공칭 변형률 `EF_STRAIN`까지 implicit. 겉보기 기울기 k_app = 하중 10–90% 구간의
    최소제곱 기울기(`verify.recipe_checks.initial_slope`), k_ratio = k_app·h₀/(E·A₀)."""
    from matobserver.core.types import ElasticBlock, NeutralMaterial
    from matobserver.verify.recipe_checks import initial_slope

    d = root / "elastic_friction" / f"p{i:02d}"
    n = 12
    h = float(p["h_over_d"]) * ss.CYL_D
    mesh = ss.write_axisym_specimen(d / "in" / "mesh", nr=n, ny=max(4, int(round(2 * n * float(p["h_over_d"])))),
                                    height_mm=h * 1e3)
    jig = ss.write_platen_jig(d / "in" / "mesh" / "jig", mesh, n=2 * n, elform=15)
    case = ss.make_case("compression-axisym", d / "in", mesh=mesh, jig=jig, x_u=EF_STRAIN * h, cfg=cfg,
                        params={"fric": float(p["mu"])})
    mat = NeutralMaterial(elastic=ElasticBlock(EF_E, float(p["poisson"]), EF_RHO))
    prep = adapter.prepare(case, {"body": mat}, d / "run", mode="implicit")
    st = adapter.run(prep, ncpu, timeout_s, _Never())
    k_ratio = None
    if st.state.value == "normal":
        try:
            cv = adapter.extract(prep, st).curves.get("force_disp")
            k = initial_slope(cv.x, cv.y, 0.1, 0.9) if cv is not None else None
            if k is not None:
                k_ratio = k * h / (EF_E * math.pi * ss.CYL_D ** 2 / 4.0)
        except Exception:  # noqa: BLE001 - 추출 실패는 측정 안 됨(null)
            k_ratio = None
    row = friction_row(p, c, k_ratio)
    row.update(state=enum(st.state.value, STATES), mode_used=enum(st.mode_used, MODES),
               fallback_used=bool(st.fallback_used), elapsed_s=_num(round(float(st.elapsed_s), 2)))
    return row


def friction_grid(adapter: Any, ss: Any, cfg: Any, root: Path, ncpu: int, timeout_s: float,
                  progress: Callable[[str], None] = lambda s: None) -> dict[str, Any]:
    """G3-18 격자 전체를 돌려 `friction_summary` 표를 만든다. 배치 기동 실패·라이선스 시간 초과면 남은 점은 측정 안 됨."""
    c = beta_coeff(cfg)
    pts = friction_points()
    rows: list[dict[str, Any]] = []
    stop = None
    for i, p in enumerate(pts):
        if stop:
            rows.append({**friction_row(p, c, None), "skipped": stop})
            continue
        progress(f"running G3-18 point {i + 1}/{len(pts)} ...")
        try:
            row = run_friction_point(adapter, ss, cfg, root, i, p, c, ncpu, timeout_s)
        except Exception as e:  # noqa: BLE001 - 한 점의 실패가 격자 전체를 막지 않게
            row = {**friction_row(p, c, None), "exception": exc_name(e)}
            if type(e).__name__ == "SolverUnavailable":
                stop = "batch command could not be started"
        if row.get("state") == "license_timeout":
            stop = "license not available in the previous case"
        rows.append(row)
    return friction_summary(rows, c)


# ======================================================================================
# 환경·설정 요약
# ======================================================================================
def _git(*args: str) -> str | None:
    try:
        r = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def os_string(system: str, release: str) -> str:
    """운영체제: 종류(닫힌 집합) + 릴리스의 앞쪽 숫자 1–3마디만(커널 릴리스의 사용자 정의 접미사는 버린다)."""
    m = re.match(r"\d+(?:\.\d+){0,2}", release or "")
    return (system if system in SYSTEMS else "other") + (f" {m.group(0)}" if m else "")


def environment_info() -> dict[str, Any]:
    info: dict[str, Any] = {
        "os": os_string(platform.system(), platform.release()),
        "machine": enum(platform.machine(), MACHINES),
        "python": pkg_version(platform.python_version()), "cpu_count": os.cpu_count(),
    }
    for key, dist in (("matobserver_version", "matobserver"), ("lasso_version", "lasso-python"),
                      ("numpy_version", "numpy"), ("scipy_version", "scipy"), ("gmsh_version", "gmsh")):
        try:
            from importlib import metadata

            info[key] = pkg_version(metadata.version(dist))
        except Exception:  # noqa: BLE001
            info[key] = None
    try:
        import matobserver

        info["matobserver_version"] = pkg_version(getattr(matobserver, "__version__", None)) or info.get("matobserver_version")
        info["contract_schema_version"] = pkg_version(getattr(matobserver, "CONTRACT_SCHEMA_VERSION", None))
    except Exception:  # noqa: BLE001
        pass
    head = _git("rev-parse", "--short=12", "HEAD")
    info["git_commit"] = head if head and _HEX12.fullmatch(head) else None
    status = _git("status", "--porcelain", "--untracked-files=no")
    info["git_dirty"] = None if status is None else bool(status)
    # 라이선스 관련 환경변수: 이름과 설정 여부만 (LSTC_LICENSE 는 정해진 종류 값 3가지만)
    lic = {}
    for key in LICENSE_ENV_NAMES:
        v = os.environ.get(key)
        if v is None:
            continue
        lic[key] = v.lower() if key == "LSTC_LICENSE" and v.lower() in ("network", "local", "ansys") else (
            "set" if v.strip() else "empty")
    info["license_env"] = lic
    return info


_NUMERIC_KEYS = ("solver.lsdyna.ncpu", "solver.run_timeout_s", "solver.license_retry.interval_s",
                 "solver.license_retry.max_wait_s", "solver.d3plot_frames", "alignment.grid_points",
                 "alignment.elastic_min_points", "alignment.output_oversample", "budget.default_max_evaluations")
_ENUM_KEYS = {"solver.lsdyna.mode": ("smp", "mpp"), "solver.lsdyna.precision": ("single", "double"),
              "solver.keep_d3plot": ("all", "best", "none"), "solver.keep_all_files": (True, False)}
_PATTERN_KEYS = ("solver.lsdyna.termination_patterns", "solver.lsdyna.license_error_patterns",
                 "solver.lsdyna.version_pattern",
                 # (1.7, G3-16) 라이선스 대기 분류 문구 — 기본값([]) 여부·개수만(사내 PC 설정에만 등록, 본문은 싣지 않는다)
                 "solver.lsdyna.license_wait_patterns", "solver.lsdyna.license_acquired_patterns")


def _is_file(path: str) -> bool:
    """설정에 적힌 경로가 파일인가. 닿지 않는 UNC 공유(`\\\\server\\share\\…`)는 Windows가 `pathlib`의 무시 목록 밖
    OSError(네트워크 이름 조회 실패·시간 초과 등 — 그때그때 다르다)를 내므로, 조회 실패는 「파일 없음」으로 본다
    (수집이 `unexpected OSError during stage 'collect'`로 멈추지 않게)."""
    try:
        return Path(path).is_file()
    except OSError:
        return False


def config_summary(cfg: Any) -> dict[str, Any]:
    """설정 요약(허용 목록): 숫자·열거 값, 배치 명령의 실행 파일 기본 이름·치환 키, 배치 환경변수 이름과 설정 여부,
    문구 정규식이 기본값인지. 경로·명령 인자·환경변수 값·정규식 본문은 싣지 않는다."""
    def get(key: str) -> Any:
        try:
            return cfg.get(key)
        except Exception:  # noqa: BLE001
            return None

    try:
        from matobserver.core.config import default_values

        defaults = default_values()
    except Exception:  # noqa: BLE001
        defaults = {}
    script = get("solver.lsdyna.script")
    cmd = [str(a) for a in (get("solver.lsdyna.batch_command") or [])]
    first = Path(cmd[0]).name.lower() if cmd and "{" not in cmd[0] else None
    env = {str(k): v for k, v in dict(get("solver.lsdyna.batch_env") or {}).items()}

    def env_state(v: Any) -> str:
        v = str(v).strip()
        return "empty" if not v else "placeholder" if re.fullmatch(r"\{[a-z_]{1,20}\}", v) else "set"

    used = {m for a in cmd for m in re.findall(r"\{([^{}]*)\}", a)}
    out: dict[str, Any] = {
        "script": {"configured": bool(script), "exists": bool(script) and _is_file(str(script)),
                   "extension": _ext_of(str(script)) or None if script else None},
        "executable_configured": bool(get("solver.lsdyna.executable")),
        "version_command_configured": bool(get("solver.lsdyna.version_command")),
        "batch_command": {
            "n_args": len(cmd),
            "launcher": ("{script}" if cmd and cmd[0].startswith("{script}") else
                         first if first in KNOWN_LAUNCHERS else "other" if cmd else None),
            "placeholders": sorted(used & PLACEHOLDER_KEYS),
            "unknown_placeholders": len(used - PLACEHOLDER_KEYS),
            "is_default": cmd == [str(a) for a in defaults.get("solver.lsdyna.batch_command") or []],
        },
        # 이름은 고정 목록(KNOWN_ENV_NAMES)에 있는 것만 싣고 나머지는 개수만
        "batch_env": {"known": {k: env_state(v) for k, v in sorted(env.items()) if k in KNOWN_ENV_NAMES},
                      "other_count": sum(1 for k in env if k not in KNOWN_ENV_NAMES)},
    }
    for key in _NUMERIC_KEYS:
        out[key] = _num(get(key))  # NaN·inf(YAML `.nan`·`.inf`)는 null
    for key, allowed in _ENUM_KEYS.items():
        v = get(key)
        out[key] = v if v in allowed else "other"
    for key in _PATTERN_KEYS:
        v = get(key)
        out[key] = {"is_default": key in defaults and v == defaults[key],
                    "n": len(v) if isinstance(v, (list, tuple, dict)) else 1}
    return out


def lsdyna_availability(cfg: Any) -> tuple[bool, str]:
    script = cfg.get("solver.lsdyna.script")
    cmd = [str(a) for a in cfg.get("solver.lsdyna.batch_command")]
    uses_script = any("{script}" in a for a in cmd)
    if uses_script and not script:
        return False, "solver.lsdyna.script is not configured"
    if script and not _is_file(str(script)):
        return False, "solver.lsdyna.script points to a file that does not exist"
    first = cmd[0] if cmd else ""
    if first and "{" not in first and shutil.which(first) is None and not _is_file(first):
        return False, "first item of solver.lsdyna.batch_command is not an executable on this PC"
    return True, ""


# ======================================================================================
# 판정
# ======================================================================================
def judge_report(report: Mapping[str, Any]) -> list[dict[str, str]]:
    """G3 판정 항목. status: pass | fail | info(판정 불가·해당 없음). lsdyna 마커 시험이 같은 함수를 쓴다."""
    items: list[dict[str, str]] = []

    def add(i: str, title: str, status: str, detail: str) -> None:
        items.append({"id": i, "title": title, "status": status, "detail": detail})

    cases: Mapping[str, Any] = report.get("cases") or {}
    structural = {k: v for k, v in cases.items() if k != "error_deck" and "state" in v}
    if not (report.get("lsdyna") or {}).get("available"):
        add("G3-0", "LS-DYNA available", "info", str((report.get("lsdyna") or {}).get("reason") or "not available"))
        items.extend(judge_elastic(report))  # (1.8) G3-17 은 결과 파일만 읽으므로 이 PC 에 LS-DYNA 가 없어도 판정한다
        return items
    versions = sorted({str(v.get("solver_version")) for v in cases.values() if v.get("solver_version")})
    add("G3-V", "version string matched by solver.lsdyna.version_pattern",
        "pass" if any(v != "other" for v in versions) else "fail",
        ("other: the matched text is not in the R16.1.0 form - check log_probes.version_line.captures and fix "
         "version_pattern" if versions == ["other"] else ", ".join(versions))
        or "no version found in d3hsp/messag - check the d3hsp head in logs and fix version_pattern")
    normal = [k for k, v in structural.items() if (v.get("judge") or {}).get("verdict") == "normal"]
    add("G3-T1", "normal termination phrase matched", "pass" if normal else "fail",
        f"cases with normal verdict: {normal or 'none'}")
    err = cases.get("error_deck")
    if err is None or "judge" not in err:
        add("G3-T2", "error termination phrase matched", "info", "error deck was not run")
    else:
        v = err["judge"]["verdict"]
        add("G3-T2", "error termination phrase matched", "pass" if v == "error" else "fail",
            f"verdict={v}, state={err.get('state')} (expected verdict=error, state=error)")
    miss = {k: v["binout"].get("required_missing") or v["binout"].get("error") for k, v in structural.items()
            if v.get("state") == "normal" and (v["binout"].get("required_missing") or v["binout"].get("error"))}
    ran = [k for k, v in structural.items() if v.get("state") == "normal"]
    add("G3-B", "binout has the keys the extractor reads", "info" if not ran else "fail" if miss else "pass",
        json.dumps(miss, sort_keys=True) if miss else f"checked: {ran or 'no normal run'}")
    bad = {k: f"state={v.get('state')}, mode={v.get('mode_used')}, fallback={v.get('fallback_used')}"
           for k, v in structural.items()
           if v.get("state") != "normal" or v.get("mode_used") != "implicit" or v.get("fallback_used")}
    add("G3-I", "implicit converged without explicit fallback", "info" if not structural else "fail" if bad else "pass",
        json.dumps(bad, sort_keys=True) if bad else f"checked: {sorted(structural)}")
    # 판정 문구에 넣는 수는 `_num`을 거친다: NaN·inf 는 None(문구에 `nan`·`inf` 토큰이 생기지 않게)
    evals = int(_num((report.get("config") or {}).get("budget.default_max_evaluations")) or 120)
    step_bits, step_ok = [], bool(ran)
    for k in ran:
        s = structural[k].get("steps") or {}
        el = _num(structural[k].get("elapsed_s"))
        if not _num(s.get("n_steps")) or not el:
            step_ok = False
        step_bits.append(f"{k}: steps={_num(s.get('n_steps'))} (min by DTMAX {_num(s.get('min_steps_from_dtmax'))}), "
                         f"{el} s/eval, x {evals} evals = {round(float(el or 0) * evals / 3600.0, 2)} h")
    add("G3-S", "steps and time per evaluation measured", "info" if not ran else "pass" if step_ok else "fail",
        "; ".join(step_bits) or "no normal run")
    chk = report.get("output_rule_check") or {}
    err = _num(chk.get("force_max_rel_error"))
    rule_ran = all((cases.get(k) or {}).get("state") == "normal" for k in ("compression_dense", "compression_region"))
    if err is None and not rule_ran:
        add("G3-R", "output interval rule region and grid_min (compression)", "info",
            "compression_dense and compression_region did not both finish normally with a force curve "
            "(or --skip-dense / --only)")
    else:  # 두 케이스가 정상 종료했어도 곡선이 없거나 NaN·inf 가 들면 차는 측정 안 됨(info)
        stiff = _num(chk.get("initial_stiffness_rel_error"))
        add("G3-R", "output interval rule region and grid_min (compression)",
            "info" if err is None else "pass" if err <= FORCE_RULE_LIMIT else "fail",
            f"steps grid_min {_num(chk.get('steps_grid_min'))} "
            f"(min by DTMAX {_num(chk.get('output_steps_grid_min'))}), "
            f"region {_num(chk.get('steps_region'))} (min by DTMAX {_num(chk.get('output_steps_region'))}); "
            f"elapsed {_num(chk.get('elapsed_s_grid_min'))} s and {_num(chk.get('elapsed_s_region'))} s; "
            "max force difference "
            + (f"{err:.4g} of peak (limit {FORCE_RULE_LIMIT:g})" if err is not None else "not measured")
            + "; initial stiffness " + (f"{stiff:+.4g}" if stiff is not None else "not measured")
            + f"; bending same interval {chk.get('bending_same_interval')}")
    waits = {k: _num(v.get("license_waits")) for k, v in cases.items() if v.get("license_waits")}
    slow = {k: _num((v.get("first_file_s") or {}).get("solver_log")) for k, v in cases.items()
            if (_num((v.get("first_file_s") or {}).get("solver_log")) or 0) > STARTUP_DELAY_WARN_S}
    lic_states = {k: v.get("state") for k, v in cases.items() if v.get("state") in ("license_timeout", "timeout")}
    lic_bad = bool(waits or slow or lic_states)
    add("G3-L", "no license wait observed", "fail" if lic_bad else "pass" if cases else "info",
        json.dumps({"license_retries": waits, "slow_first_log_s": slow, "timeouts": lic_states}, sort_keys=True)
        if lic_bad else f"first solver log within {STARTUP_DELAY_WARN_S:g} s in all runs, no retries")
    per_eval = max((int((v.get("disk") or {}).get("total_bytes") or 0) for v in structural.values()), default=0)
    free = ((report.get("disk") or {}).get("work") or {}).get("free_bytes")
    need = per_eval * evals
    if not per_eval or free is None:
        add("G3-D", "disk space for one job", "info", "not measured")
    else:
        add("G3-D", "disk space for one job (keep-all worst case)", "pass" if free >= need else "fail",
            f"largest evaluation folder {per_eval / 1e6:.1f} MB x {evals} evals = {need / 1e9:.2f} GB, "
            f"free {free / 1e9:.1f} GB")
    items.extend(judge_elastic(report))
    return items


def _g(v: Any) -> str:
    """판정 문구의 수(`_num`을 거친다 — NaN·inf 는 「not measured」)."""
    x = _num(v)
    return f"{x:.4g}" if x is not None else "not measured"


def judge_elastic(report: Mapping[str, Any]) -> list[dict[str, str]]:
    """(1.8) G3-17·G3-18 판정 — 보고서에 그 절(`elastic_joint_gate`·`elastic_friction`)이 있을 때만 항목을 낸다.

    G3-17: 무잡음 g₀가 한 구성이라도 `JOINT_GATE_LIMIT`를 넘으면 fail(`engine.elastic_direct.joint: on` 권고 — 결정 기록 1줄·
    계약 §6 기본값 변경), 압축·굽힘 모두 이하면 pass(끔 유지), 그 밖(두 구성이 다 측정되지 않음)은 info.
    G3-18: ①′ 12점이 모두 측정되면 pass(판정 결과가 `refit`·`femu_redecide`여도 — G3 통과 조건은 표와 판정 기록), 측정되지 않은
    점이 있으면 fail. 문구에 판정 결과와 다음 조치를 적는다."""
    items: list[dict[str, str]] = []
    gate = report.get("elastic_joint_gate")
    if isinstance(gate, Mapping):
        kinds = _mapping(gate.get("kinds"))
        g0 = {k: _num(_mapping(kinds.get(k)).get("g0")) for k in ("compressive", "flexural")}
        over = [k for k, v in g0.items() if v is not None and v > JOINT_GATE_LIMIT]
        files = _mapping(gate.get("files"))
        rej = sum(int(_num(v) or 0) for v in _mapping(files.get("rejected")).values())
        detail = (f"compressive g0 {_g(g0['compressive'])}, flexural g0 {_g(g0['flexural'])} "
                  f"(limit {JOINT_GATE_LIMIT:g}, noise-free); result files {_num(files.get('given'))}, "
                  f"rejected {rej}, unpaired {_num(files.get('unpaired'))}")
        if over:
            status, detail = "fail", detail + "; recommend engine.elastic_direct.joint on (decision record and default change)"
        elif all(v is not None for v in g0.values()):
            status, detail = "pass", detail + "; keep engine.elastic_direct.joint off"
        else:
            status, detail = "info", detail + "; both configurations need a default run and a joint on run"
        items.append({"id": "G3-17", "title": "direct joint gate (noise-free virtual test)", "status": status,
                      "detail": detail})
    ef = report.get("elastic_friction")
    if isinstance(ef, Mapping):
        n, m = _num(ef.get("extended_total")), _num(ef.get("extended_measured"))
        verdict = enum(ef.get("verdict"), EF_VERDICTS)
        detail = (f"verdict {verdict}: extended grid {m} of {n} points, max abs e_beta "
                  f"{_g(ef.get('extended_max_abs_e_beta'))} (limit {EF_E_BETA_LIMIT:g}); primary grid max abs beta "
                  f"difference {_g(ef.get('primary_max_abs_beta_diff'))} (limit {EF_DIFF_LIMIT:g}, over "
                  f"{_num(ef.get('primary_over_limit'))}); refit coefficient {_g(ef.get('refit_coeff'))} "
                  f"(extended {_g(ef.get('refit_extended_max_abs_e_beta'))}, primary "
                  f"{_g(ef.get('refit_primary_max_abs_beta_diff'))})")
        detail += {"keep": "; keep the 1.8 rule", "refit": "; refit the coefficient first (decision record)",
                   "femu_redecide": "; femu switch to be decided (decision record)"}.get(verdict, "")
        status = "pass" if n and m == n else "fail"
        items.append({"id": "G3-18", "title": "compression friction correction against LS-DYNA", "status": status,
                      "detail": detail})
    return items


# ======================================================================================
# 수집
# ======================================================================================
def collect(cfg: Any, work_root: Path, *, only: Sequence[str] | None = None, dense: bool = True,
            error_deck: bool = True, timeout_s: float | None = None, ncpu: int | None = None,
            log_excerpts: bool = True, label: str | None = None,
            progress: Callable[[str], None] = lambda s: None, elastic_friction: bool = False,
            joint_results: Sequence[str | Path] = (), joint_noisy: Sequence[str | Path] = ()) -> dict[str, Any]:
    """원시(마스킹 전) 보고서. 게시용은 `finalize()`를 거친다.

    (1.8) `joint_results`·`joint_noisy`(결과 JSON 경로)가 있으면 G3-17 게이트 표(`elastic_joint_gate`)를 맨 먼저 만든다
    (LS-DYNA 와 무관, 실행 폴더를 비우기 전에 읽는다). `elastic_friction`(또는 `only`에 `elastic_friction`)이면 다른 케이스 뒤에
    G3-18 격자(`elastic_friction`)를 돈다."""
    report: dict[str, Any] = {"schema": REPORT_SCHEMA, "generated_utc": utc_now(),
                              "label": label if label in LABELS else None,
                              "environment": environment_info(), "config": config_summary(cfg), "cases": {}}
    if joint_results or joint_noisy:
        progress("reading G3-17 result files ...")
        report["elastic_joint_gate"] = joint_gate(joint_results, joint_noisy)
    ok, reason = lsdyna_availability(cfg)
    report["lsdyna"] = {"available": ok, "reason": reason or None, "version": None}
    report["disk"] = {"work": disk_free(work_root)}
    if not ok:
        report["judgement"] = judge_report(report)
        return report
    try:
        ss = load_support()
    except Exception:  # noqa: BLE001
        report["lsdyna"].update(available=False, reason="test fixtures unavailable")
        report["judgement"] = judge_report(report)
        return report
    from matobserver.solvers.lsdyna.adapter import LsDynaAdapter

    adapter = LsDynaAdapter({"config": cfg})
    ncpu = int(ncpu or cfg.get("solver.lsdyna.ncpu"))
    timeout = float(timeout_s if timeout_s else min(float(cfg.get("solver.run_timeout_s")), 1800.0))
    prepare_workdir(work_root)
    specs = build_cases(ss, cfg, work_root, only, dense)
    curves: dict[str, Any] = {}  # 출력 규칙 비교용 곡선(보고서에 싣지 않는다)
    rule_cases = any(s.get("output_rule") in ("grid_min", "region") for s in specs)
    stop_reason = None
    if error_deck and (not only or "error" in only or "error_deck" in only):
        specs = [{"name": "error_deck", "error": True}] + specs  # 가장 싸다: 배치 기동·라이선스부터 확인
    for spec in specs:
        name = spec["name"]
        if stop_reason:
            report["cases"][name] = {"skipped": stop_reason}
            continue
        # 오류 덱은 몇 초면 끝나야 한다: 상한을 짧게 두어 라이선스 대기·기동 멈춤을 먼저 드러낸다
        limit = min(timeout, ERROR_DECK_TIMEOUT_S) if spec.get("error") and not timeout_s else timeout
        progress(f"running case '{name}' (timeout {limit:g} s) ...")
        try:
            if spec.get("error"):
                rec = run_error_deck(adapter, work_root, ncpu, limit, log_excerpts)
            else:
                rec = run_structural_case(adapter, spec, work_root, ncpu, timeout, log_excerpts, curves)
        except Exception as e:  # noqa: BLE001 - 한 케이스의 실패가 수집 전체를 막지 않게
            rec = {"exception": exc_name(e)}
            if type(e).__name__ == "SolverUnavailable":
                stop_reason = "batch command could not be started"
                report["lsdyna"].update(available=False, reason="batch command could not be started")
        report["cases"][name] = rec
        progress(f"  -> state={rec.get('state', rec.get('exception'))}, elapsed={rec.get('elapsed_s')} s")
        if rec.get("state") == "license_timeout":
            stop_reason = "license not available in the previous case"
        elif spec.get("error") and rec.get("state") == "timeout":
            stop_reason = "the error deck did not finish in time (license queue or batch start problem?)"
    if rule_cases:
        report["output_rule_check"] = output_rule_check(report["cases"], curves, cfg)
    if elastic_friction or (only and "elastic_friction" in only):
        if stop_reason:
            c = beta_coeff(cfg)
            report["elastic_friction"] = friction_summary(
                [{**friction_row(p, c, None), "skipped": stop_reason} for p in friction_points()], c)
        else:
            report["elastic_friction"] = friction_grid(adapter, ss, cfg, work_root, ncpu, timeout, progress)
    report["lsdyna"]["version"] = next((v.get("solver_version") for v in report["cases"].values()
                                        if v.get("solver_version")), None)
    report["disk"]["work"] = disk_free(work_root)
    report["disk"]["work_total"] = {k: v for k, v in dir_usage(work_root).items() if k != "largest_files"}
    report["ended_utc"] = utc_now()
    report["judgement"] = judge_report(report)
    return report


WORK_MARKER = ".matobserver_g3_work"


class WorkdirNotOwned(RuntimeError):
    """지우면 안 되는 폴더를 실행 폴더로 지정했다."""


def prepare_workdir(work_root: Path) -> None:
    """실행 폴더를 비운다. 이 도구가 만든 폴더(표식 파일 있음)나 빈 폴더만 지운다."""
    if work_root.exists():
        if not work_root.is_dir() or (any(work_root.iterdir()) and not (work_root / WORK_MARKER).is_file()):
            raise WorkdirNotOwned("the run folder exists and was not created by this tool; choose another --workdir")
        shutil.rmtree(work_root, ignore_errors=True)
    work_root.mkdir(parents=True, exist_ok=True)
    (work_root / WORK_MARKER).write_text("created by scripts/g3_collect.py; safe to delete\n", encoding="ascii")


#: 로그에서 온 줄이 들어가는 필드(규칙표 경로 꼴). 여기서만 이 PC의 이름과 같은 토큰을 `<redacted>`로 바꾼다
LOG_LINE_FIELDS = ("cases/*/*log_probes/*/examples/#", "cases/*/*logs/*/head/#", "cases/*/*logs/*/tail/#")
LABEL_WORDS = {"user": "user name", "host": "host name", "domain": "domain name", "masked": "--mask word",
               DERIVED: "piece of a path or server/token variable", RANGE: "server/node name range"}


def _is_log_field(path: Sequence[str]) -> bool:
    return any(_match(path, f) for f in LOG_LINE_FIELDS)


def redact_known_in_logs(report: Any, sensitive: Sequence[tuple[str, str]]) -> Any:
    """로그에서 온 줄(예시·앞뒤 줄)에서 이 PC의 사용자·호스트·도메인·`--mask` 단어·환경 조각과 같은 낱말을 `<redacted>`로.
    이 줄들은 `sanitize_line`이 고정 어휘로 걸렀지만, 이름이 우연히 어휘 낱말(`master`, `run`)이나 숫자(사번)와 같으면
    거기서 이름이 드러날 수 있다. 낱말 경계로만 바꾼다(`run`이 이름이어도 `running`은 그대로)."""
    pats = [(re.compile(rf"(?<![0-9A-Za-z가-힣]){_value_core(label, normalize_text(v))}(?![0-9A-Za-z가-힣])",
                        re.IGNORECASE), _protects(v))
            for label, v in sorted(sensitive, key=lambda t: -len(t[1])) if v.strip()]

    def fix(line: str) -> str:
        line = normalize_text(line)
        for rx, protect in pats:
            line = _sub_outside_placeholders(rx, "<redacted>", line, protect)
        return re.sub(r"<redacted>(?:\s*<redacted>)+", "<redacted>", line)

    def walk(o: Any, path: tuple[str, ...]) -> Any:
        if isinstance(o, Mapping):
            return {k: walk(v, path + (str(k),)) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [walk(v, path + ("#",)) for v in o]
        if isinstance(o, str) and _is_log_field(path):
            return fix(o)
        return o

    return walk(report, ())


def check_report(report: Any, sensitive: Sequence[tuple[str, str]]) -> list[tuple[str, str]]:
    """쓰기 전 검사 결과 (경로, 종류). ① 규칙표 위반(`validate_report`) ② 문자열별 일반 패턴·민감 값(`find_leaks`, 엄격).
    `known_value`는 `known_value:<라벨>`(user·host·domain·masked·redacted)로 돌려준다. 경로는 이 도구의 키로만
    이루어지고(규칙에 안 맞는 키는 `?`), 걸린 값은 싣지 않는다."""
    out = list(validate_report(report))

    def kinds_of(s: str) -> list[str]:
        kinds = [k for _i, k in find_leaks([s], sensitive, strict=True)]
        return [f"known_value:{lab}" for lab in known_value_labels(s, sensitive)] + [k for k in kinds if k != "known_value"]

    def walk(o: Any, shown: tuple[str, ...]) -> None:
        if isinstance(o, Mapping):
            for k, v in o.items():
                k = str(k)
                name = k if closed_text(k) else "?"
                out.extend(("/".join(shown) or "(top)", kind) for kind in kinds_of(k))
                walk(v, shown + (name,))
        elif isinstance(o, (list, tuple)):
            for v in o:
                walk(v, shown + ("#",))
        elif isinstance(o, str):
            out.extend(("/".join(shown), kind) for kind in kinds_of(o))

    walk(report, ())
    return list(dict.fromkeys(out))


def finalize(report: Mapping[str, Any], masker: Masker) -> tuple[str, list[str]]:
    """로그 줄의 이 PC 이름 가리기(`redact_known_in_logs`) → 규칙표 검증 + 잔류 검사 → JSON 텍스트.
    반환 (텍스트, 걸린 종류 목록). 걸린 것이 있으면 호출자는 쓰지 않는다. 그 밖의 보고서 문자열은 치환하지 않는다
    (허용 목록으로만 만들어졌어야 한다). 자세한 위치는 `check_report`. NaN·inf 실수는 null 로 바꾸고(`finite_json`) JSON 은
    `allow_nan=False`로 쓴다(표준 밖 `NaN`·`Infinity`가 실리지 않는다)."""
    out = redact_known_in_logs(_json_copy(report), masker.sensitive)
    problems = check_report(out, masker.sensitive)
    leaks = sorted({kind.split(":")[0] for _, kind in problems})
    out["masking"] = {"applied": True, "leak_check": leaks}
    out["judgement"] = list(out.get("judgement") or []) + [
        {"id": "G3-M", "title": "report masking check", "status": "fail" if leaks else "pass",
         "detail": ", ".join(leaks) or "clean"}]
    return json.dumps(out, indent=1, ensure_ascii=False, allow_nan=False), leaks


def _json_copy(report: Mapping[str, Any]) -> Any:
    """보고서의 JSON 사본(NaN·inf → null, 그 밖의 JSON 밖 객체는 문자열 — 규칙표 검사가 거른다)."""
    return json.loads(json.dumps(finite_json(report), default=str, allow_nan=False))


def explain_block(report: Mapping[str, Any], masker: Masker, limit: int = 30) -> list[str]:
    """쓰기 전 검사에 걸렸을 때 화면 안내 줄: 필드 경로(이 도구의 키)와 종류, 민감 값이면 그 종류(사용자명 등)만.
    값 자체는 출력하지 않는다."""
    out = redact_known_in_logs(_json_copy(report), masker.sensitive)
    lines = []
    for where, kind in check_report(out, masker.sensitive)[:limit]:
        base, _, label = kind.partition(":")
        lines.append(f"  field {where}: {base}" + (f" (equals this PC's {LABEL_WORDS.get(label, label)})" if label else ""))
    return lines


# ======================================================================================
# CLI
# ======================================================================================
def _say(msg: str) -> None:
    print(msg, flush=True)


class UsageError(Exception):
    """인자 오류(종료 코드 2). 메시지에 경로를 넣지 않는다."""


def resolve_out(arg: str | None, default: Path, out_root: Path, overwrite: bool) -> Path:
    """출력 파일 경로: 출력 폴더(`data/g3`) 아래만, 기존 파일은 `--overwrite` 가 있어야."""
    root = out_root.resolve()
    p = (Path(arg) if arg else default)
    p = (p if p.is_absolute() else Path.cwd() / p).resolve()
    if p != root and not p.is_relative_to(root):
        raise UsageError("--out must be inside the output folder data/g3 of this clone")
    if p == root or p.is_dir():
        raise UsageError("--out must be a file name, not a folder")
    if p.exists() and not overwrite:
        raise UsageError("the output file already exists; pass --overwrite or choose another name")
    return p


def resolve_workdir(arg: str | None, out_root: Path, out: Path) -> Path:
    """실행 폴더(시작할 때 비운다): 출력 폴더 자체이거나 그것을 포함하거나 출력 파일을 포함하면 거부."""
    root = out_root.resolve()
    work = (Path(arg) if arg else root / "work")
    work = (work if work.is_absolute() else Path.cwd() / work).resolve()
    if work == root or root.is_relative_to(work) or out.is_relative_to(work):
        raise UsageError("--workdir is wiped before the run; it must not be or contain the output folder or the report")
    return work


def _mask_file(path: Path, out_arg: str | None, masker: Masker, out_root: Path, overwrite: bool,
               state: dict[str, Any] | None = None) -> int:
    """임의 텍스트 파일(pytest 출력)을 같은 규칙으로 마스킹. 실패하면 이전 결과 파일을 남기지 않는다."""
    state = {} if state is None else state
    dst = resolve_out(out_arg, out_root / f"{path.stem}.masked.txt", out_root, overwrite)
    try:
        same = path.resolve() == dst or (path.exists() and dst.exists() and path.samefile(dst))
    except OSError:
        same = False
    if same:
        raise UsageError("--out must be a different file from the --mask-file input")
    if dst.exists():
        dst.unlink()  # 실패했을 때 옛 파일이 게시되지 않게 먼저 지운다
    if not path.is_file():
        _say("FAILED: input file not found")
        return 2
    try:
        raw_text = read_text(path, strict=True)
    except MixedEncodingError:
        _say("FAILED: the input file mixes text encodings (Windows PowerShell 5.1 '>>' appends UTF-16 to a file of "
             "any encoding); nothing written. Save the whole pytest output in one go as UTF-8 (PowerShell: Out-File "
             "-Encoding utf8, without '>>') or run scripts\\windows\\g3_pytest.bat.")
        return 2
    except UnicodeError:
        _say("FAILED: the input file is not text in UTF-8, UTF-16, UTF-32 or cp949; nothing written. Save the pytest "
             "output as UTF-8 (PowerShell: Out-File -Encoding utf8) or run scripts\\windows\\g3_pytest.bat.")
        return 2
    state["stage"] = "mask"
    text, n_lines, leaks = mask_text_checked(raw_text, masker)
    if leaks:
        _say(f"FAILED: sensitive strings remain after masking ({', '.join(leaks)}); nothing written")
        return 3
    state.update(stage="write", partial=dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(text, encoding="utf-8", newline="\n")
    state["partial"] = None
    _say(f"masked copy written: {dst.relative_to(out_root.resolve()).as_posix()} (in data/g3) - post this file, "
         f"not the original. {n_lines} line(s) were removed entirely by the residue check.")
    _say("Read it once before posting: names this tool cannot know (company, project) need --mask WORD.")
    return 0


def _err(msg: str) -> None:
    try:
        print(msg, file=sys.stderr, flush=True)
    except Exception:  # noqa: BLE001 - 안내를 못 내도 실행은 계속
        pass


def _install_quiet_hooks() -> tuple[Any, Any, Any]:
    """정리 중 무시된 예외(`__del__` — lasso `Lsda.__del__`), 스레드 예외, 경고의 기본 출력은 트레이스백·파일 경로
    (site-packages, 사용자 폴더)를 화면에 낸다. 실행하는 동안 종류 이름(고정 목록, 아니면 `other`)만 내는 훅으로 바꾼다.
    원래 훅을 돌려준다(`_restore_hooks`)."""
    saved = (sys.unraisablehook, threading.excepthook, warnings.showwarning)

    def unraisable(u: Any) -> None:
        name = enum(getattr(getattr(u, "exc_type", None), "__name__", ""), EXC_NAMES)
        _err(f"note: an error was ignored during cleanup ({name}); details are not shown because they can contain paths")

    def thread_exc(a: Any) -> None:
        name = enum(getattr(getattr(a, "exc_type", None), "__name__", ""), EXC_NAMES)
        _err(f"note: a background thread stopped ({name}); details are not shown because they can contain paths")

    def show_warning(message: Any, category: Any, filename: Any, lineno: Any, file: Any = None, line: Any = None) -> None:
        name = enum(getattr(category, "__name__", ""), WARNING_NAMES)
        _err(f"note: warning ({name}); details are not shown because they can contain paths")

    sys.unraisablehook, threading.excepthook, warnings.showwarning = unraisable, thread_exc, show_warning
    return saved


def _restore_hooks(saved: tuple[Any, Any, Any]) -> None:
    try:
        gc.collect()  # 남은 순환 참조 객체의 `__del__`도 조용한 훅 아래에서 돌게 한다
    finally:
        sys.unraisablehook, threading.excepthook, warnings.showwarning = saved


def main(argv: Sequence[str] | None = None, out_root: Path | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]
        except Exception:  # noqa: BLE001
            pass
    out_root = (out_root or DEFAULT_OUT_DIR)
    ap = argparse.ArgumentParser(description="Collect G3 (real LS-DYNA) facts into one masked JSON file.")
    ap.add_argument("--config", help="config yaml (default: MATOBSERVER_CONFIG or ./config/matobserver.yaml)")
    ap.add_argument("--out", help="report file inside data/g3 of this clone (default: g3_report_<UTC>.json)")
    ap.add_argument("--overwrite", action="store_true", help="allow replacing an existing --out file")
    ap.add_argument("--workdir", help="run folder, wiped first (default: data/g3/work)")
    ap.add_argument("--only", help="comma list: bending, compression, compression_dense, compression_region, error, "
                                   "elastic_friction")
    ap.add_argument("--skip-dense", action="store_true", help="skip the dense-interval compression case (long)")
    ap.add_argument("--timeout", type=float, help="per-case time limit in seconds (default: min(run_timeout_s, 1800))")
    ap.add_argument("--ncpu", type=int, help="cores (default: solver.lsdyna.ncpu)")
    ap.add_argument("--label", choices=LABELS, help="tag stored in the report (fixed choices)")
    ap.add_argument("--mask", action="append", default=[], metavar="WORD",
                    help="extra word to mask (company name, project code ...). Repeatable. Also env MATOBSERVER_G3_MASK")
    ap.add_argument("--log-excerpts", action="store_true",
                    help="also include head/tail lines of d3hsp/messag, filtered to a fixed vocabulary")
    ap.add_argument("--keep-workdir", action="store_true", help="keep the run folder (default: deleted when all pass)")
    ap.add_argument("--mask-file", help="only mask this text file (e.g. pytest output) and exit")
    ap.add_argument("--elastic-friction", action="store_true",
                    help="(1.8, G3-18) also run the compression friction correction grid (42 short elastic runs)")
    ap.add_argument("--joint-result", action="append", default=[], metavar="FILE",
                    help="(1.8, G3-17) result JSON of a noise-free virtual test job: per configuration one default run "
                         "and one run with engine.elastic_direct.joint on. Repeatable. Only numbers are read")
    ap.add_argument("--joint-noisy", action="append", default=[], metavar="FILE",
                    help="(1.8, G3-17 record) result JSON of a noisy seed run with joint on. Repeatable")
    args = ap.parse_args(argv)
    state: dict[str, Any] = {"stage": "setup", "partial": None}
    saved_hooks = _install_quiet_hooks()
    try:
        return _run(args, out_root, state)
    except (Exception, KeyboardInterrupt) as e:  # noqa: BLE001 - 트레이스백(경로 포함)을 화면에 내지 않는다
        # 예외 이름은 고정 목록(`EXC_NAMES`)에 있을 때만 — 라이브러리·사용자 코드의 클래스 이름에 이름이 들 수 있다
        _say(f"FAILED: unexpected {exc_name(e)} during stage '{state['stage']}'. Details are not shown because they "
             f"can contain paths. Post this line as it is.")
        partial = state.get("partial")
        if partial is not None:  # 쓰다 만 출력 파일은 지운다(게시되지 않게)
            try:
                Path(partial).unlink(missing_ok=True)
            except OSError:
                pass
        return 1
    finally:
        _restore_hooks(saved_hooks)


def _run(args: argparse.Namespace, out_root: Path, state: dict[str, Any]) -> int:
    """`main`의 본문. `state["stage"]`에 지금 단계(setup·mask·config·collect·check·write·summary)를,
    `state["partial"]`에 쓰는 중인 파일을 적는다(처리되지 않은 예외의 안내·정리용)."""
    extra = list(args.mask) + [t for t in os.environ.get("MATOBSERVER_G3_MASK", "").split(",") if t.strip()]
    try:
        if args.mask_file:
            try:  # 설정을 읽을 수 있으면 배치 스크립트 경로·배치 환경 값도 민감 값에 넣는다
                from matobserver.core.config import load_config

                mcfg = load_config(args.config) if args.config else load_config()
            except Exception as e:  # noqa: BLE001 - 마스킹은 계속하되 빠진 것을 알린다(값·경로 없이)
                mcfg = None
                _say(f"WARNING: could not read the matobserver config ({exc_name(e)}), so names in the batch settings "
                     f"(batch_command, batch_env) are NOT masked. Check --config / MATOBSERVER_CONFIG and the YAML, then "
                     f"run again.")
            masker = default_masker(extra, cfg=mcfg, extra_values=[str(Path.cwd()), str(REPO), str(out_root)])
            return _mask_file(Path(args.mask_file), args.out, masker, out_root, args.overwrite, state)
        stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out = resolve_out(args.out, out_root / f"g3_report_{stamp}.json", out_root, args.overwrite)
        work = resolve_workdir(args.workdir, out_root, out)
        if any(Path(f).resolve().is_relative_to(work) for f in (*args.joint_result, *args.joint_noisy)):
            raise UsageError("--joint-result / --joint-noisy files must not be inside the run folder (it is wiped)")
    except UsageError as e:
        _say(f"FAILED: {e}")
        return 2
    state["stage"] = "config"
    try:
        from matobserver.core.config import load_config

        cfg = load_config(args.config) if args.config else load_config()
    except Exception as e:  # noqa: BLE001
        _say(f"FAILED: cannot load the matobserver config ({exc_name(e)}). Check --config / MATOBSERVER_CONFIG "
             f"and the YAML syntax.")
        return 2
    cfg_src = args.config or os.environ.get("MATOBSERVER_CONFIG") or ""
    # (1.8) G3-17 결과 파일의 경로 조각도 민감 값에 넣는다(보고서에는 경로가 실리지 않지만 로그 줄·잔류 검사 대비)
    inputs = [str(Path(f).resolve()) for f in (*args.joint_result, *args.joint_noisy)]
    masker = default_masker(extra, cfg=cfg, extra_values=[str(work), cfg_src, str(Path.cwd()), *inputs])
    only = [s.strip() for s in args.only.split(",") if s.strip()] if args.only else None

    _say(f"matobserver G3 collect - started {utc_now()}")
    state["stage"] = "collect"
    try:
        report = collect(cfg, work, only=only, dense=not args.skip_dense, timeout_s=args.timeout, ncpu=args.ncpu,
                         log_excerpts=args.log_excerpts, label=args.label, progress=_say,
                         elastic_friction=args.elastic_friction, joint_results=args.joint_result,
                         joint_noisy=args.joint_noisy)
    except WorkdirNotOwned as e:
        _say(f"FAILED: {e}")
        return 2
    state["stage"] = "check"
    text, leaks = finalize(report, masker)
    if leaks:
        _say(f"FAILED: the pre-write check stopped the report ({', '.join(leaks)}); report NOT written.")
        for line in explain_block(report, masker):
            _say(line)
        _say("The lines above name report fields and kinds only (no values); they may be posted.")
        _say("Meaning: 'format' / 'unlisted_field' / 'key' = a value outside the fixed report vocabulary (a tool problem: "
             "please post the lines above). 'known_value' = a number, version or name-like token in that field equals "
             "the name shown in brackets (words of this tool's fixed vocabulary and single letters are never counted, "
             "so short names such as 'run' or 'SMP' do not stop the report; a number that equals a name is usually a "
             "coincidence - run again). Other kinds = a path, address or token-like string.")
        _say("Do not post anything else from this run.")
        return 3
    state.update(stage="write", partial=out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8", newline="\n")
    state.update(stage="summary", partial=None)
    final = json.loads(text)
    _say("")
    if not final["lsdyna"]["available"]:
        _say(f"LS-DYNA not available (LS-DYNA 없음): {report['lsdyna']['reason']}")
        _say("No solver run was made. Set solver.lsdyna.script in the config (docs/lsdyna-checklist.md section 1).")
    for it in report["judgement"]:
        _say(f"  [{it['status'].upper():4}] {it['id']:6} {it['title']}: {it['detail']}")
    all_pass = all(it["status"] != "fail" for it in report["judgement"])
    if final["lsdyna"]["available"] and all_pass and not args.keep_workdir:
        shutil.rmtree(work, ignore_errors=True)
    elif final["lsdyna"]["available"]:
        _say("run folder kept for inspection: data/g3/work (or the --workdir you gave)")
    _say("")
    _say(f"report written: data/g3/{out.relative_to(out_root.resolve()).as_posix()}")
    _say("The report holds only fixed vocabulary, fixed-format values (versions, times) and numbers: no paths, file or "
         "variable names of yours, command lines or messages; log lines only as fixed-vocabulary words and numbers.")
    _say("Read it once before posting (docs/lsdyna-checklist.md section 3 lists what can still slip through).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
