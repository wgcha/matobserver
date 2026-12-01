"""G3 수집 도구 — 사내 LS-DYNA PC에서 한 번 실행해 G3 판단에 필요한 사실을 JSON 한 파일로 모은다.

사용 (개발 clone 최상위에서):

    scripts\\windows\\g3_collect.bat                  (Windows, 권장)
    python scripts/g3_collect.py [--config 설정.yaml]  (직접)
    python scripts/g3_collect.py --mask-file 파일      (pytest 출력 등 임의 텍스트를 같은 규칙으로 마스킹)

모으는 것 (docs/lsdyna-checklist.md §3):
  LS-DYNA 버전, 정상/오류 종료 문구, binout 블록·변수 목록, 평가 1회 스텝 수·소요 시간(굽힘·압축 최소 케이스),
  implicit 수렴 실패·explicit 폴백 여부, 라이선스 대기 관찰용 타임스탬프, 디스크 사용량, 로그 발췌.

결과 파일은 공개 게시(GitHub 이슈 댓글)를 전제로 한다. 보고서에는 구조화된 값(버전, 판정, 키 이름, 숫자, 불리언)만
싣고, 로그 줄은 어휘 허용 목록을 통과한 낱말만 남긴다. 환경변수 값·명령줄·경로·라이선스 관련 줄은 싣지 않는다.
쓰기 전에 Masker 와 독립된 잔류 검사(`find_leaks`)를 하고, 걸리면 보고서를 쓰지 않는다(종료 코드 3).
그래도 스크립트가 알 수 없는 이름(회사명, 환경에 드러나지 않는 서버 이름)이 있을 수 있으니 게시 전에 직접 확인할 것.

LS-DYNA가 없거나 배치 스크립트가 설정되지 않은 PC에서는 "LS-DYNA 없음"을 보고하고 종료 코드 0으로 끝난다.
종료 코드: 0 = 보고서 작성(LS-DYNA 없음 포함), 2 = 인자·설정 오류, 3 = 잔류 검사에 걸려 아무것도 쓰지 않음.
출력은 이 clone 의 data/g3/ 아래에만 쓴다(기존 파일은 --overwrite 가 있어야 덮어쓴다).

시험용 덱·메시는 tests/fixtures/solver/(개발 clone에만 있음)를 쓴다. `src/`는 읽기만 한다.
"""

from __future__ import annotations

import argparse
import ast
import dataclasses
import datetime as _dt
import functools
import getpass
import importlib.util
import ipaddress
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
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


# ======================================================================================
# 마스킹 — 원칙
#   1. 보고서는 허용 목록: 구조화된 값(숫자·불리언·열거·식별자)만 싣는다. 자유 텍스트는 `sanitize_line`(어휘 허용 목록)을
#      통과한 것만.
#   2. 그 위에 `Masker`(경로·주소·식별 문자열·토큰 치환)를 한 번 더 건다. pytest 출력 같은 자유 텍스트에도 같은 규칙.
#   3. 마지막에 `find_leaks`(Masker 와 다른 방식: 환경에서 모은 민감 값의 부분 문자열 검사 + 토큰 분류)로 잔류를 검사한다.
# ======================================================================================
FILE_EXTS = frozenset("k key dyn py json yaml yml log txt csv bat ps1 exe toml md cfg ini".split())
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
    r"(?i)licen|lstc|ansys|lm_|flex|server|host|token|secret|passw|pwd|credential|auth|proxy|domain|user|logon|computer|home")
_IDENTITY_ENV = (("user", "USERNAME"), ("user", "USER"), ("user", "LOGNAME"), ("host", "COMPUTERNAME"),
                 ("host", "HOSTNAME"), ("domain", "USERDOMAIN"), ("domain", "USERDNSDOMAIN"), ("host", "LOGONSERVER"),
                 ("domain", "USERDOMAIN_ROAMINGPROFILE"))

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
    passed failed skipped deselected xfailed xpassed pytest test tests assert assertionerror
    value values expected got actual less greater equal zero first last next previous current new old all any each
    status code exit exited returned return batch command script process killed
    hostname host name user username login company organization organisation serial issued customer id connect
    connection could ms compression bending traceback most recent call module key
    """.split())
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eEdD][-+]?\d+)?%?")
_DATE_TIME = re.compile(r"\d{1,4}([/-])\d{1,2}\1\d{1,4}|\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?")
_VERSION_TOKEN = re.compile(r"[Rr]\d+(?:\.\d+){0,3}")
_PLACEHOLDER = re.compile(r"<[a-z-]+>(?:\.[a-z0-9]{1,5})?")
_EDGE = "\"'()[]{}<>,;:=|*.!?#"


def _safe_piece(piece: str) -> bool:
    return (not piece or len(piece) == 1 and piece.isascii() or piece.lower() in VOCAB or bool(_NUM.fullmatch(piece)))


def _safe_token(tok: str) -> bool:
    if _PLACEHOLDER.fullmatch(tok):
        return True
    core = tok.strip(_EDGE)
    if not core or _NUM.fullmatch(core) or _DATE_TIME.fullmatch(core) or _VERSION_TOKEN.fullmatch(core):
        return True
    if core.count(".") >= 3 and core.replace(".", "").isdigit():  # IPv4 꼴
        return False
    return all(_safe_piece(p) for p in re.split(r"[_\-/=:,()+*\[\]]+", core))


def sanitize_line(line: str) -> str:
    """자유 텍스트 한 줄을 어휘 허용 목록으로 거른다: 아는 낱말·숫자·날짜·버전 토큰만 남기고 나머지는 `<redacted>`."""
    out = [tok if tok.isspace() or _safe_token(tok) else "<redacted>" for tok in re.split(r"(\s+)", line) if tok]
    return re.sub(r"<redacted>(?:\s+<redacted>)+", "<redacted>", "".join(out))


class Ext(str):
    """보고서 안의 「외부에서 온」 문자열(로그 발췌, binout 이름, 버전, OS 이름). `finalize`가 이것에만 Masker 를 건다.
    이 도구가 직접 쓴 키·문구(일반 str)는 치환하지 않는다 — 잔류 검사는 둘 다 본다."""

    __slots__ = ()


@functools.lru_cache(maxsize=1)
def _own_words() -> frozenset[str]:
    """이 스크립트의 문자열 상수에 나오는 낱말(보고서 키·문구). 환경에서 얻은 「조각」이 이와 같으면 민감 값으로 보지 않는다."""
    try:
        tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return frozenset()
    words: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            words.update(w.lower() for w in re.split(r"[^0-9A-Za-z\uac00-\ud7a3]+", node.value) if w)
    return frozenset(words)


# ---- 민감 값 수집 ------------------------------------------------------------------------
DERIVED = "redacted"  # 라벨: 환경변수·경로에서 나눈 조각. 그 밖의 라벨(user, host, domain, masked)은 식별 문자열
#: 버전·숫자 꼴 조각(3.12.7, R16.1.0, v241, 900m)은 식별 정보가 아니고 보고서의 버전 값과 겹친다 → 조각에서 뺀다
_VERSIONISH = re.compile(r"[vVrR]?\d+(?:[._-]\d+)*[A-Za-z]?")


def _pieces(value: str) -> list[str]:
    """환경변수·설정 값을 조각(서버 이름, 경로 구성 요소 등)으로 나눈다. 흔한 이름·숫자·짧은 조각은 뺀다."""
    out = []
    own = _own_words()
    for piece in re.split(r"[;,\s@=|:\\/\"']+", value or ""):
        piece = piece.strip(".")
        for cand in ([piece, piece.split(".")[0]] if "." in piece else [piece]):
            low = cand.lower()
            if len(cand) < 3 or _VERSIONISH.fullmatch(cand) or low in _COMMON_PARTS or low in VOCAB or low in own:
                continue
            if "{" in cand or "}" in cand or cand.startswith("<"):
                continue
            out.append(cand)
    return out


def collect_sensitive(env: Mapping[str, str] | None = None, cfg: Any = None, extra_terms: Iterable[str] = (),
                      extra_values: Iterable[str] = (), probe_machine: bool = True) -> list[tuple[str, str]]:
    """(라벨, 값) 목록. 사용자·호스트·도메인·`--mask` 단어는 길이와 무관하게, 그 밖(홈 경로 구성 요소, 서버·토큰
    환경변수 값, 배치 스크립트 경로·배치 환경 값)은 3자 이상 조각(라벨 `redacted`)으로 넣는다."""
    e = os.environ if env is None else env
    found: list[tuple[str, str]] = []
    if probe_machine:
        for label, getter in (("host", socket.gethostname), ("host", platform.node), ("host", socket.getfqdn),
                              ("user", getpass.getuser)):
            try:
                v = getter()
            except Exception:  # noqa: BLE001 - 환경에 따라 조회가 실패할 수 있다
                continue
            if v and not v.lower().startswith("localhost"):
                found.append((label, v))
                if label == "host" and "." in v:
                    found.append((label, v.split(".")[0]))
        try:
            found += [(DERIVED, p) for p in _pieces(str(Path.home()))]
        except (OSError, RuntimeError):
            pass
    for label, key in _IDENTITY_ENV:
        v = (e.get(key) or "").strip("\\ ")
        if v:
            found.append((label, v))
    for key, v in e.items():
        if _ENV_SENSITIVE_NAME.search(key) and v:
            found += [(DERIVED, p) for p in _pieces(v)]
    if cfg is not None:
        vals: list[str] = []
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
            vals += [str(a) for a in (v or [])]
        try:
            vals += [str(a) for a in dict(cfg.get("solver.lsdyna.batch_env") or {}).values()]
        except Exception:  # noqa: BLE001
            pass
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
_AT_TOKEN = re.compile(r"[^\s\"'<>()\[\]{},;]*@[^\s\"'<>()\[\]{},;]*")
_IP_CAND = re.compile(r"(?<![\w.:])\[?[0-9A-Fa-f:.]*[:.][0-9A-Fa-f:.]*\]?(?:%\w+)?(?![\w:])")
_HOST_PORT = re.compile(r"(?<![\w.<>/\\-])([A-Za-z][\w.-]*):(\d{2,5})(?![\w.:])")
_DOTTED = re.compile(r"(?<![\w.@/\\<-])[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?![\w-])")
_HEX = re.compile(r"(?<![A-Za-z0-9])[A-Fa-f0-9]{24,}(?![A-Za-z0-9])")
_PREFIXED_TOKEN = re.compile(r"\b(?:ghp|gho|ghu|ghs|github_pat|sk|pat|mnx|glpat)[_-][A-Za-z0-9_-]{16,}\b")
_LONG_TOKEN = re.compile(r"[A-Za-z0-9+=]{24,}")
_SECRET_KV = re.compile(
    r"(?i)([\w.-]*(?:token|secret|passw(?:or)?d|pwd|api[_-]?key|credential|auth)[\w.-]*)([\"']?\s*[:=]\s*[\"']?)([^\s\"',;<][^\s\"',;]*)")
_BEARER = re.compile(r"(?i)\b(bearer|basic)(\s+)([^\s\"',;<][^\s\"',;]*)")
_SENSITIVE_KEY = re.compile(
    r"(?i)\b(licensed to|issued by|issued to|serial number|serial no|customer(?: id| name)?|host ?name|node ?name|"
    r"user ?name|login(?: name)?|company|organi[sz]ation|license server|license file|servers?)\b(\s*[:=])?")
_LICENSE_LINE = re.compile(r"(?i)licen[sc]|lmgrd|flexnet|flexlm|lstc_|ansyslmd|checkout")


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


def _is_mixed_token(s: str) -> bool:
    return bool(re.search(r"[A-Za-z]", s) and re.search(r"\d", s))


class Masker:
    """자유 텍스트에서 경로·주소·식별 문자열·토큰을 가린다.

    `sensitive`: `collect_sensitive()`가 모은 (라벨, 값). 식별 문자열(사용자·호스트·도메인·`--mask`)은 길이와 무관하게
    전부 치환한다(대소문자 무시, 한글 포함; 2자 이하 ASCII 는 낱말 경계에서만). 조각(`redacted`)은 5자 이상이면 부분
    문자열로, 3–4자는 낱말 단위로 치환한다. `repo`: 이 폴더 아래의 실제 파일을 가리키는 경로만 상대 경로로 남긴다.
    """

    def __init__(self, sensitive: Iterable[tuple[str, str]] = (), repo: Path | None = REPO) -> None:
        self.sensitive = [(label, v) for label, v in sensitive if v and v.strip()]
        self.repo = repo.resolve() if repo else None
        self._values = []
        for label, v in sorted(self.sensitive, key=lambda t: (-len(t[1]), t[1])):
            pat = re.escape(v)
            if label != DERIVED and len(v) <= 2 and v.isascii():
                pat = rf"(?<![0-9A-Za-z_]){pat}(?![0-9A-Za-z_])"
            elif label == DERIVED and len(v) < 5:
                pat = rf"(?<![0-9A-Za-z_\uac00-\ud7a3-]){pat}(?![0-9A-Za-z_\uac00-\ud7a3-])"
            self._values.append((re.compile(pat, re.IGNORECASE), f"<{label}>"))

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
            if self._repo_rel(tok) is not None:
                return tok
            return "<path>" + _ext_of(tok) if re.search(r"\.[A-Za-z]\w{0,4}$", tok) and "<" not in tok else tok

        line = _POSIX_ABS.sub(posix, line)
        return _SLASH_REL.sub(slash_rel, line)

    # ---- 한 줄 ----
    @staticmethod
    def _dotted(m: re.Match[str]) -> str:
        tok = m.group(0)
        last = tok.rsplit(".", 1)[1].lower()
        if not last.isalpha() or last in FILE_EXTS:
            return tok
        return "<host>" if len(last) == 2 or last in GTLDS else tok

    @staticmethod
    def _host_port(m: re.Match[str]) -> str:
        host = m.group(1)
        if "." in host and host.rsplit(".", 1)[1].lower() in FILE_EXTS:
            return m.group(0)  # file.py:123
        return "<host>:<port>"

    def _line(self, s: str) -> str:
        s = _URL.sub("<url>", s)
        s = _BEARER.sub(lambda m: f"{m.group(1)}{m.group(2)}<redacted>", s)
        s = _SECRET_KV.sub(lambda m: f"{m.group(1)}{m.group(2)}<redacted>", s)
        s = self._mask_paths(s)
        s = _AT_TOKEN.sub("<redacted>", s)
        s = _IP_CAND.sub(lambda m: "<ip>" if _is_ip(m.group(0)) else m.group(0), s)
        s = _HOST_PORT.sub(self._host_port, s)
        s = _DOTTED.sub(self._dotted, s)
        for rx, rep in self._values:
            s = rx.sub(lambda _m, r=rep: r, s)
        s = _PREFIXED_TOKEN.sub("<token>", s)
        s = _HEX.sub("<hex>", s)
        return _LONG_TOKEN.sub(lambda m: "<token>" if _is_mixed_token(m.group(0)) else m.group(0), s)

    def text(self, s: str) -> str:
        """여러 줄 텍스트. 라이선스·호스트 정보 줄(과 값이 다음 줄로 넘어간 경우 그 줄)은 어휘 허용 목록으로 거른다."""
        if not s:
            return s
        out = []
        carry = 0
        for line in s.split("\n"):
            masked = self._line(line)
            key = _SENSITIVE_KEY.search(line)
            if key:  # 키까지만 남기고(어휘 허용 목록) 값은 가린다. 값이 다음 줄로 넘어갈 수 있으니 다음 줄도 거른다
                tail = line[key.end():]
                box = " |" if tail.rstrip().endswith("|") else ""
                masked = sanitize_line(self._line(line[:key.end()])) + (f" <redacted>{box}" if tail.strip(" |:=") else tail)
                carry = 1
            elif carry or _LICENSE_LINE.search(line):
                masked = sanitize_line(masked)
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


def _substring_hit(value: str, low: str, strict: bool) -> bool:
    """`value`가 `low`에 부분 문자열로 있는가. 엄격 모드(보고서)에서는 이 도구의 키·문구 낱말 「안쪽」에만 걸친 일치는
    세지 않는다(사용자명이 `used` 같은 낱말의 일부일 때의 오탐 방지). 낱말 전체와 같거나 낱말 경계를 넘으면 센다."""
    start = low.find(value)
    while start != -1:
        if not strict:
            return True
        end = start + len(value)
        a, b = start, end
        while a > 0 and (low[a - 1].isalnum()):
            a -= 1
        while b < len(low) and low[b].isalnum():
            b += 1
        token = low[a:b]
        inside_one_word = token.isalnum() and token != value
        if not (inside_one_word and token in _own_words()):
            return True
        start = low.find(value, start + 1)
    return False


def _leaks_in(s: str, sensitive: Sequence[tuple[str, str]], strict: bool) -> list[str]:
    kinds: list[str] = []
    low = s.casefold()
    for label, v in sensitive:
        vl = v.casefold()
        if label != DERIVED:
            hit = _substring_hit(vl, low, strict) if len(vl) > 2 or not vl.isascii() else vl in re.split(r"[^0-9a-z_]+", low)
        else:
            hit = _substring_hit(vl, low, strict) if len(vl) >= 5 else vl in re.split(r"[^0-9a-z_\uac00-\ud7a3-]+", low)
        if hit:
            kinds.append("known_value")
            break
    for i, ch in enumerate(s):
        if ch == ":" and 0 < i < len(s) - 1 and s[i + 1] in "\\/" and s[i - 1].isascii() and s[i - 1].isalpha() \
                and (i == 1 or not s[i - 2].isalnum()):
            kinds.append("drive_path")
            break
    if "\\\\" in s:
        kinds.append("unc_or_escaped_path")
    elif "\\" in s and (strict or any(s[i] == "\\" and (s[i - 1].isalnum() or s[i - 1] in "._~") and s[i + 1].isalnum()
                                      for i in range(1, len(s) - 1))):
        kinds.append("backslash_path")
    if "://" in s:
        kinds.append("url")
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
        for part in re.split(r"[:/,.@#]", core):
            if not part.isascii() or not _is_mixed_token(part):
                continue
            if len(part) >= 24 and all(c.isalnum() or c in "+=" for c in part):
                kinds.append("long_token")
            elif len(part) >= 30 and all(c.isalnum() or c in "+=_-" for c in part) \
                    and any(c.isupper() for c in part) and any(c.islower() for c in part):
                kinds.append("long_token")  # 밑줄·하이픈이 든 토큰(대소문자·숫자 혼합). 소문자뿐인 시험 이름은 제외
        host, sep, port = core.rpartition(":")
        if sep and port.isdigit() and 2 <= len(port) <= 5 and host[:1].isalpha() and host.isascii() \
                and all(c.isalnum() or c in "._-" for c in host) and host.rsplit(".", 1)[-1].lower() not in FILE_EXTS:
            kinds.append("host_port")
        if "." in core and core not in SAFE_DOTTED and all(c.isascii() and (c.isalnum() or c in ".-") for c in core):
            labels = core.split(".")
            last = labels[-1].lower()
            if all(labels) and last.isalpha() and len(last) >= 2 and last not in FILE_EXTS \
                    and (strict or len(last) == 2 or last in GTLDS):
                kinds.append("hostname")
    for phrase in _KEY_PHRASES:  # 라이선스·호스트 정보 줄: 키 뒤의 값은 어휘 허용 목록에 맞아야 한다
        j = low.find(phrase)
        if j != -1:
            tail = s[j + len(phrase):]
            if sanitize_line(tail) != tail:
                kinds.append("sensitive_key_value")
                break
    for w in _SECRET_WORDS:
        j = low.find(w)
        while j != -1:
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
        if carry and not strict and sanitize_line(s) != s:
            kinds.append("sensitive_key_value")  # 키 다음 줄로 넘어간 값
        low = s.casefold()
        carry = any(ph in low for ph in _KEY_PHRASES)
        for kind in dict.fromkeys(kinds):
            out.append((i, kind))
    return out


def mask_text_checked(text: str, masker: Masker) -> tuple[str, int, list[str]]:
    """자유 텍스트 마스킹 + 잔류 검사. 검사에 걸린 줄은 줄 전체를 가린다.
    반환 (텍스트, 통째로 가린 줄 수, 그래도 남은 종류 — 비어 있어야 한다)."""
    lines = masker.text(text).split("\n")
    bad = sorted({i for i, _ in find_leaks(lines, masker.sensitive)})
    for i in bad:
        lines[i] = "<line redacted>"
    return "\n".join(lines), len(bad), sorted({k for _, k in find_leaks(lines, masker.sensitive)})


# ======================================================================================
# 작은 도구
# ======================================================================================
_IDENT = re.compile(r"[A-Za-z0-9_]{1,48}")
_KNOWN_FILE = re.compile(r"(?:explicit|main\.k|contact\.k|mo_[a-z0-9_]+\.(?:k|log)|d3hsp|messag|mes\d{4,}|binout\d*|d3plot\d*|"
                         r"d3dump\d*|d3full\d*|runrsf|glstat|rcforc|nodout|matsum|adptmp|scr\d*|fake_[a-z_]+\.[a-z]+|"
                         r"\.matobserver_g3_work)")
_VERSION_OK = re.compile(r"R\d+(?:\.\d+)*(?:[-_.][A-Za-z0-9]+){0,3}(?: (?:SMP|MPP))?(?: [sd])?")


def ident(name: Any) -> str:
    """식별자(영숫자·밑줄)면 그대로, 아니면 `<redacted>` — 외부에서 온 이름(binout 키, 오류 코드)에 쓴다."""
    name = str(name)
    return Ext(name) if _IDENT.fullmatch(name) else "<redacted>"


def safe_filename(rel: str) -> str:
    """작업 폴더 안 상대 파일명: 아는 이름만 그대로, 나머지는 `other`(+ 확장자)."""
    parts = rel.split("/")
    if all(_KNOWN_FILE.fullmatch(c) for c in parts):
        return rel
    return "other" + _ext_of(parts[-1])


def safe_version(v: Any) -> str | None:
    """버전 문자열: `R16.1.0 MPP d` 꼴만 그대로 싣는다."""
    if not v:
        return None
    return Ext(v) if _VERSION_OK.fullmatch(str(v)) else "unrecognized-format"


def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_text(p: Path) -> str:
    raw = p.read_bytes()
    for enc in ("utf-8", "cp949"):
        try:
            return raw.decode(enc).replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            continue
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
        return {"error": type(e).__name__}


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
    """binout 블록 → 변수(모양·dtype), 작은 정수 메타(ids·side)는 값까지."""
    from matobserver.solvers.lsdyna.binout import binout_files

    files = binout_files(rundir)
    out: dict[str, Any] = {"files": [{"name": safe_filename(p.name), "bytes": p.stat().st_size} for p in files]}
    if not files:
        out["error"] = "no binout files"
        return out
    try:
        from lasso.dyna import Binout

        b = Binout(str(files[0]) if len(files) == 1 else str(rundir / "binout*"))
    except Exception as e:  # noqa: BLE001
        out["error"] = f"cannot open binout: {type(e).__name__}"
        return out
    blocks: dict[str, Any] = {}

    def walk(path: tuple[str, ...], depth: int) -> None:
        try:
            items = b.read(*path)
        except Exception as e:  # noqa: BLE001
            blocks["/".join(ident(c) for c in path)] = {"error": type(e).__name__}
            return
        if not isinstance(items, (list, tuple)):
            return
        names = [str(i) for i in items]
        states = [n for n in names if _STATE_DIR.fullmatch(n)]
        entry: dict[str, Any] = {}
        if states:
            entry["_state_dirs_listed"] = len(states)  # 리더가 dNNNNNN 을 변수처럼 나열하는 경우(구조 이상)
        for n in names:
            if _STATE_DIR.fullmatch(n):
                continue
            try:
                v = b.read(*path, n)
            except Exception as e:  # noqa: BLE001
                entry[ident(n)] = {"error": type(e).__name__}
                continue
            if isinstance(v, (list, tuple)) and depth < 3 and all(isinstance(x, str) for x in v):
                walk(path + (n,), depth + 1)
                continue
            info: dict[str, Any] = {"type": type(v).__name__}
            shape = getattr(v, "shape", None)
            if shape is not None:
                info = {"shape": list(shape), "dtype": str(getattr(v, "dtype", ""))}
                try:
                    flat = v.reshape(-1)
                    if n == "cycle" and flat.size:
                        info["first"], info["last"] = int(flat[0]), int(flat[-1])
                    elif n == "side" or "ids" in n:
                        info["values"] = [int(x) for x in flat[:16]]
                except Exception:  # noqa: BLE001
                    pass
            entry[ident(n)] = info
        blocks["/".join(ident(c) for c in path)] = entry

    try:
        top = [str(x) for x in b.read()]
    except Exception as e:  # noqa: BLE001
        out["error"] = f"cannot list binout: {type(e).__name__}"
        return out
    for blk in top:
        walk((blk,), 1)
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
            shape = getattr(v, "shape", None)
            if shape is None or not len(v):
                continue
            entry[n] = {"shape": list(shape), "dtype": str(getattr(v, "dtype", "")), "listed": False}
            if n == "cycle":
                entry[n]["first"], entry[n]["last"] = int(v.reshape(-1)[0]), int(v.reshape(-1)[-1])
    out["blocks"] = blocks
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


def probe_logs(logs: Mapping[str, str], samples: int = 3) -> dict[str, Any]:
    """문구별 횟수와 예시 줄. 예시는 `sanitize_line`(어휘 허용 목록)을 거친 것만 싣는다."""
    out: dict[str, Any] = {}
    for key, pat in PROBES.items():
        rx = re.compile(pat)
        count = 0
        ex: list[str] = []
        for name, text in logs.items():
            for ln in text.split("\n"):
                if rx.search(ln):
                    count += 1
                    if len(ex) < samples and key not in PROBES_COUNT_ONLY:
                        ex.append(Ext(f"[{safe_filename(name)}] {sanitize_line(ln.strip()[:200])}"))
        out[key] = {"count": count, "examples": ex}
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


def build_cases(ss: Any, cfg: Any, root: Path, only: Sequence[str] | None, dense: bool) -> list[dict[str, Any]]:
    """최소 케이스 정의. 각 항목: name, describe, make() → (case, material)."""
    grid = int(cfg.get("alignment.grid_points"))
    n_el = int(cfg.get("alignment.elastic_min_points"))
    dense_ratio = DENSE_ELASTIC_FRACTION * (grid - 1) / max(n_el - 1, 1)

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
            case = ss.make_case("compression-axisym", d, mesh=mesh, jig=jig, x_u=0.3 * ss.CYL_H, cfg=cfg,
                                params={"fric": 0.1})
            return (case if ratio is None else _scale_output(case, ratio)), polymer_material()
        return make

    cases = [
        {"name": "bending", "group": "bending", "make": bending,
         "describe": "3-point bending 64x10x4 mm, hex8 40x5x4, elastic-plastic, deflection 4 mm, uniform output grid"},
        {"name": "compression", "group": "compression", "make": compression("compression", None),
         "describe": "axisymmetric cylinder D10 h10 mm, ELFORM 15 12x24, polymer-type table, mu 0.1, nominal strain 0.3, "
                     "uniform output grid"},
    ]
    if dense:
        cases.append(
            {"name": "compression_dense", "group": "compression", "make": compression("compression_dense", dense_ratio),
             "describe": f"same as compression, output interval and implicit DTMAX x {dense_ratio:.3f} "
                         f"(engine rule with elastic range = {DENSE_ELASTIC_FRACTION:g} of the window, design review H3)"})
    if only:
        cases = [c for c in cases if c["group"] in only or c["name"] in only]
    return cases


def _log_excerpts(rundir: Path, include: bool) -> dict[str, Any]:
    """로그별 줄 수. `include`(--log-excerpts)면 앞·끝 줄을 `sanitize_line`으로 걸러 싣는다."""
    from matobserver.solvers.lsdyna.termination import mpp_message_files

    out: dict[str, Any] = {}
    names = [rundir / n for n in ("d3hsp", "messag", "mo_run.log")] + mpp_message_files(rundir)[:2]
    for p in names:
        if p.is_file():
            ht = head_tail(read_text(p))
            rec: dict[str, Any] = {"n_lines": ht["n_lines"]}
            if include:
                rec["head"] = [Ext(sanitize_line(ln[:200])) for ln in ht["head"]]
                rec["tail"] = [Ext(sanitize_line(ln[:200])) for ln in ht["tail"]]
            out[safe_filename(p.name)] = rec
    return out


def _judge_logs(adapter: Any, rundir: Path) -> tuple[dict[str, Any], dict[str, str]]:
    from matobserver.solvers.lsdyna.termination import judge, read_logs

    s = adapter.runner_settings()
    logs = read_logs(rundir) if rundir.is_dir() else {}
    info = judge(logs, termination_patterns=s.termination_patterns, license_patterns=s.license_patterns,
                 divergence_patterns=s.divergence_patterns, version_pattern=s.version_pattern)
    text = "\n".join(logs.values())
    return {"verdict": info.verdict, "phrase_matched": bool(info.message), "version": safe_version(info.version),
            # 설정의 라이선스 문구가 각각 몇 번 나왔는지(순서 = license_error_patterns 순서). 문구 본문은 싣지 않는다
            "license_pattern_hits": [_count(pat, text) for pat in s.license_patterns]}, logs


def _count(pattern: str, text: str) -> int | None:
    try:
        return len(re.findall(pattern, text))
    except re.error:
        return None


def run_structural_case(adapter: Any, spec: Mapping[str, Any], root: Path, ncpu: int, timeout_s: float,
                        log_excerpts: bool) -> dict[str, Any]:
    rec: dict[str, Any] = {"describe": spec["describe"], "ncpu": ncpu, "timeout_s": timeout_s}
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
    rec.update(state=st.state.value, mode_used=st.mode_used, fallback_used=bool(st.fallback_used),
               elapsed_s=round(float(st.elapsed_s), 2), solver_version=safe_version(st.solver_version),
               license_waits=int(st.license_waits), warning_codes=[ident(i.code) for i in st.warnings])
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
        rec["extract"] = {"ok": c is not None, "curves": sorted(ident(k) for k in ex.curves),
                          "scalars": sorted(ident(k) for k in ex.scalars),
                          "energy": {ident(k): float(v) for k, v in dict(getattr(ex, "energy", {}) or {}).items()}}
        if c is not None:
            rec["extract"].update(n_points=int(len(c.x)), x_max_m=float(max(c.x, default=0.0)),
                                  force_max_N=float(max(c.y, default=0.0)))
    except Exception as e:  # noqa: BLE001 - 추출 실패도 수집 대상
        rec["extract"] = {"ok": False, "error": type(e).__name__}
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
    rec.update(state=r.state.value, elapsed_s=round(float(r.elapsed_s), 2), solver_version=safe_version(r.version),
               license_waits=int(r.license_waits))
    rec["judge"], logs = _judge_logs(adapter, d)
    rec["log_probes"] = probe_logs(logs)
    rec["logs"] = _log_excerpts(d, log_excerpts)
    rec["disk"] = dir_usage(d)
    return rec


# ======================================================================================
# 환경·설정 요약
# ======================================================================================
def _git(*args: str) -> str | None:
    try:
        r = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def environment_info() -> dict[str, Any]:
    info: dict[str, Any] = {
        "os": Ext(re.sub(r"[^\w .()-]", "_", f"{platform.system()} {platform.release()}")[:60]),
        "machine": ident(platform.machine()),
        "python": platform.python_version(), "cpu_count": os.cpu_count(),
    }
    for mod in ("matobserver", "lasso", "numpy", "scipy", "gmsh"):
        try:
            from importlib import metadata

            info[f"{mod}_version"] = metadata.version("lasso-python" if mod == "lasso" else mod)
        except Exception:  # noqa: BLE001
            info[f"{mod}_version"] = None
    try:
        import matobserver

        info["matobserver_version"] = getattr(matobserver, "__version__", info.get("matobserver_version"))
        info["contract_schema_version"] = getattr(matobserver, "CONTRACT_SCHEMA_VERSION", None)
    except Exception:  # noqa: BLE001
        pass
    head = _git("rev-parse", "--short=12", "HEAD")
    info["git_commit"] = head
    status = _git("status", "--porcelain", "--untracked-files=no")
    info["git_dirty"] = None if status is None else bool(status)
    # 라이선스 관련 환경변수: 이름과 설정 여부만 (LSTC_LICENSE 는 정해진 종류 값 3가지만)
    lic = {}
    for key in ("LSTC_LICENSE", "LSTC_LICENSE_SERVER", "LSTC_FILE", "ANSYSLMD_LICENSE_FILE", "ANSYSLI_SERVERS",
                "LM_LICENSE_FILE", "LSTC_LICENSE_SERVER_PORT"):
        v = os.environ.get(key)
        if v is None:
            continue
        lic[key] = v.lower() if key == "LSTC_LICENSE" and v.lower() in ("network", "local", "ansys") else (
            "set" if v.strip() else "empty")
    info["license_env"] = lic
    return info


KNOWN_LAUNCHERS = frozenset("cmd cmd.exe call python python.exe python3 py py.exe powershell powershell.exe pwsh pwsh.exe "
                            "bash sh mpiexec mpiexec.exe mpirun".split())
_NUMERIC_KEYS = ("solver.lsdyna.ncpu", "solver.run_timeout_s", "solver.license_retry.interval_s",
                 "solver.license_retry.max_wait_s", "solver.d3plot_frames", "alignment.grid_points",
                 "alignment.elastic_min_points", "alignment.output_oversample", "budget.default_max_evaluations")
_ENUM_KEYS = {"solver.lsdyna.mode": ("smp", "mpp"), "solver.lsdyna.precision": ("single", "double"),
              "solver.keep_d3plot": ("all", "best", "none"), "solver.keep_all_files": (True, False)}
_PATTERN_KEYS = ("solver.lsdyna.termination_patterns", "solver.lsdyna.license_error_patterns",
                 "solver.lsdyna.version_pattern")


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
    env = dict(get("solver.lsdyna.batch_env") or {})
    out: dict[str, Any] = {
        "script": {"configured": bool(script), "exists": bool(script) and Path(str(script)).is_file(),
                   "extension": _ext_of(str(script)) or None if script else None},
        "executable_configured": bool(get("solver.lsdyna.executable")),
        "version_command_configured": bool(get("solver.lsdyna.version_command")),
        "batch_command": {
            "n_args": len(cmd),
            "launcher": ("{script}" if cmd and cmd[0].startswith("{script}") else
                         first if first in KNOWN_LAUNCHERS else "other" if cmd else None),
            "placeholders": sorted({m for a in cmd for m in re.findall(r"\{([a-z_]{1,20})\}", a)}),
            "is_default": cmd == [str(a) for a in defaults.get("solver.lsdyna.batch_command") or []],
        },
        "batch_env": {ident(k): ("empty" if not str(v).strip() else
                                 "placeholder" if re.fullmatch(r"\{[a-z_]{1,20}\}", str(v).strip()) else "set")
                      for k, v in env.items()},
    }
    for key in _NUMERIC_KEYS:
        v = get(key)
        out[key] = v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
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
    if script and not Path(str(script)).is_file():
        return False, "solver.lsdyna.script points to a file that does not exist"
    first = cmd[0] if cmd else ""
    if first and "{" not in first and shutil.which(first) is None and not Path(first).is_file():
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
        return items
    versions = sorted({str(v.get("solver_version")) for v in cases.values() if v.get("solver_version")})
    add("G3-V", "version string matched by solver.lsdyna.version_pattern", "pass" if versions else "fail",
        ", ".join(versions) or "no version found in d3hsp/messag - check the d3hsp head in logs and fix version_pattern")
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
    evals = int(((report.get("config") or {}).get("budget.default_max_evaluations")) or 120)
    step_bits, step_ok = [], bool(ran)
    for k in ran:
        s = structural[k].get("steps") or {}
        el = structural[k].get("elapsed_s")
        if not s.get("n_steps") or not el:
            step_ok = False
        step_bits.append(f"{k}: steps={s.get('n_steps')} (min by DTMAX {s.get('min_steps_from_dtmax')}), "
                         f"{el} s/eval, x{evals} evals = {round(float(el or 0) * evals / 3600.0, 2)} h")
    add("G3-S", "steps and time per evaluation measured", "info" if not ran else "pass" if step_ok else "fail",
        "; ".join(step_bits) or "no normal run")
    waits = {k: v.get("license_waits") for k, v in cases.items() if v.get("license_waits")}
    slow = {k: (v.get("first_file_s") or {}).get("solver_log") for k, v in cases.items()
            if ((v.get("first_file_s") or {}).get("solver_log") or 0) > STARTUP_DELAY_WARN_S}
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
    return items


# ======================================================================================
# 수집
# ======================================================================================
LABEL_OK = re.compile(r"[A-Za-z0-9_-]{1,40}")


def collect(cfg: Any, work_root: Path, *, only: Sequence[str] | None = None, dense: bool = True,
            error_deck: bool = True, timeout_s: float | None = None, ncpu: int | None = None,
            log_excerpts: bool = True, label: str | None = None,
            progress: Callable[[str], None] = lambda s: None) -> dict[str, Any]:
    """원시(마스킹 전) 보고서. 게시용은 `finalize()`를 거친다."""
    report: dict[str, Any] = {"schema": REPORT_SCHEMA, "generated_utc": utc_now(),
                              "label": label if label and LABEL_OK.fullmatch(label) else None,
                              "environment": environment_info(), "config": config_summary(cfg), "cases": {}}
    ok, reason = lsdyna_availability(cfg)
    report["lsdyna"] = {"available": ok, "reason": reason or None, "version": None}
    report["disk"] = {"work": disk_free(work_root)}
    if not ok:
        report["judgement"] = judge_report(report)
        return report
    try:
        ss = load_support()
    except Exception as e:  # noqa: BLE001
        report["lsdyna"].update(available=False, reason=f"test fixtures unavailable ({type(e).__name__})")
        report["judgement"] = judge_report(report)
        return report
    from matobserver.solvers.lsdyna.adapter import LsDynaAdapter

    adapter = LsDynaAdapter({"config": cfg})
    ncpu = int(ncpu or cfg.get("solver.lsdyna.ncpu"))
    timeout = float(timeout_s if timeout_s else min(float(cfg.get("solver.run_timeout_s")), 1800.0))
    prepare_workdir(work_root)
    specs = build_cases(ss, cfg, work_root, only, dense)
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
                rec = run_structural_case(adapter, spec, work_root, ncpu, timeout, log_excerpts)
        except Exception as e:  # noqa: BLE001 - 한 케이스의 실패가 수집 전체를 막지 않게
            rec = {"exception": type(e).__name__}
            if type(e).__name__ == "SolverUnavailable":
                stop_reason = "batch command could not be started"
                report["lsdyna"].update(available=False, reason="batch command could not be started")
        report["cases"][name] = rec
        progress(f"  -> state={rec.get('state', rec.get('exception'))}, elapsed={rec.get('elapsed_s')} s")
        if rec.get("state") == "license_timeout":
            stop_reason = "license not available in the previous case"
        elif spec.get("error") and rec.get("state") == "timeout":
            stop_reason = "the error deck did not finish in time (license queue or batch start problem?)"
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


def _mask_ext(o: Any, masker: Masker) -> Any:
    if isinstance(o, Ext):
        return masker.text(str(o))
    if isinstance(o, Mapping):
        return {(masker.text(str(k)) if isinstance(k, Ext) else str(k)): _mask_ext(v, masker) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_mask_ext(v, masker) for v in o]
    return o


def finalize(report: Mapping[str, Any], masker: Masker) -> tuple[str, list[str]]:
    """외부에서 온 문자열(`Ext`)에 Masker 적용 → 모든 문자열에 독립 잔류 검사(`find_leaks`, 엄격) → JSON 텍스트.
    반환 (텍스트, 잔류 종류 목록). 잔류가 있으면 호출자는 텍스트를 쓰지 않는다. 판정(`judgement`)은 마스킹 전 값."""
    masked = _mask_ext(report, masker)
    leaks = sorted({kind for _, kind in find_leaks(strings_of(masked), masker.sensitive, strict=True)})
    masked["masking"] = {"applied": True, "leak_check": leaks}
    masked["judgement"] = list(masked.get("judgement") or []) + [
        {"id": "G3-M", "title": "report masking check", "status": "fail" if leaks else "pass",
         "detail": ", ".join(leaks) or "clean"}]
    return json.dumps(masked, indent=1, ensure_ascii=False, default=str), leaks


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


def _say(msg: str) -> None:
    print(msg, flush=True)


def _mask_file(path: Path, out_arg: str | None, masker: Masker, out_root: Path, overwrite: bool) -> int:
    """임의 텍스트 파일(pytest 출력)을 같은 규칙으로 마스킹. 실패하면 이전 결과 파일을 남기지 않는다."""
    dst = resolve_out(out_arg, out_root / f"{path.stem}.masked.txt", out_root, overwrite)
    if dst.exists():
        dst.unlink()  # 실패했을 때 옛 파일이 게시되지 않게 먼저 지운다
    if not path.is_file():
        _say("FAILED: input file not found")
        return 2
    text, n_lines, leaks = mask_text_checked(read_text(path), masker)
    if leaks:
        _say(f"FAILED: sensitive strings remain after masking ({', '.join(leaks)}); nothing written")
        return 3
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(text, encoding="utf-8", newline="\n")
    _say(f"masked copy written: {dst.relative_to(out_root.resolve()).as_posix()} (in data/g3) - post this file, "
         f"not the original. {n_lines} line(s) were removed entirely by the residue check.")
    _say("Read it once before posting: names this tool cannot know (company, project) need --mask WORD.")
    return 0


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
    ap.add_argument("--only", help="comma list: bending, compression, compression_dense, error")
    ap.add_argument("--skip-dense", action="store_true", help="skip the dense-interval compression case (long)")
    ap.add_argument("--timeout", type=float, help="per-case time limit in seconds (default: min(run_timeout_s, 1800))")
    ap.add_argument("--ncpu", type=int, help="cores (default: solver.lsdyna.ncpu)")
    ap.add_argument("--label", help="short tag stored in the report (letters, digits, - and _), e.g. no-license")
    ap.add_argument("--mask", action="append", default=[], metavar="WORD",
                    help="extra word to mask (company name, project code ...). Repeatable. Also env MATOBSERVER_G3_MASK")
    ap.add_argument("--log-excerpts", action="store_true",
                    help="also include head/tail lines of d3hsp/messag, filtered to a fixed vocabulary")
    ap.add_argument("--keep-workdir", action="store_true", help="keep the run folder (default: deleted when all pass)")
    ap.add_argument("--mask-file", help="only mask this text file (e.g. pytest output) and exit")
    args = ap.parse_args(argv)

    extra = list(args.mask) + [t for t in os.environ.get("MATOBSERVER_G3_MASK", "").split(",") if t.strip()]
    try:
        if args.label and not LABEL_OK.fullmatch(args.label):
            raise UsageError("--label may contain only letters, digits, '-' and '_' (max 40)")
        if args.mask_file:
            try:  # 설정을 읽을 수 있으면 배치 스크립트 경로·배치 환경 값도 민감 값에 넣는다
                from matobserver.core.config import load_config

                mcfg = load_config(args.config) if args.config else load_config()
            except Exception:  # noqa: BLE001
                mcfg = None
            return _mask_file(Path(args.mask_file), args.out, default_masker(extra, cfg=mcfg), out_root, args.overwrite)
        stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out = resolve_out(args.out, out_root / f"g3_report_{stamp}.json", out_root, args.overwrite)
        work = resolve_workdir(args.workdir, out_root, out)
    except UsageError as e:
        _say(f"FAILED: {e}")
        return 2
    try:
        from matobserver.core.config import load_config

        cfg = load_config(args.config) if args.config else load_config()
    except Exception as e:  # noqa: BLE001
        _say(f"FAILED: cannot load the matobserver config ({type(e).__name__}). Check --config / MATOBSERVER_CONFIG "
             f"and the YAML syntax.")
        return 2
    cfg_src = args.config or os.environ.get("MATOBSERVER_CONFIG") or ""
    masker = default_masker(extra, cfg=cfg, extra_values=[str(work), cfg_src, str(Path.cwd())])
    only = [s.strip() for s in args.only.split(",") if s.strip()] if args.only else None

    _say(f"matobserver G3 collect - started {utc_now()}")
    try:
        report = collect(cfg, work, only=only, dense=not args.skip_dense, timeout_s=args.timeout, ncpu=args.ncpu,
                         log_excerpts=args.log_excerpts, label=args.label, progress=_say)
    except WorkdirNotOwned as e:
        _say(f"FAILED: {e}")
        return 2
    text, leaks = finalize(report, masker)
    if leaks:
        _say(f"FAILED: the residue check found sensitive-looking strings ({', '.join(leaks)}); report NOT written. "
             f"Re-run without --log-excerpts, or add --mask WORD.")
        return 3
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8", newline="\n")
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
    _say("Only structured values are included; paths, host, user, license server and tokens are masked and re-checked.")
    _say("Read it once before posting: names this tool cannot know (company, project) need --mask WORD.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
