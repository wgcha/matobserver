"""G3 수집 도구 — 사내 LS-DYNA PC에서 한 번 실행해 G3 판단에 필요한 사실을 JSON 한 파일로 모은다.

사용 (개발 clone 최상위에서):

    scripts\\windows\\g3_collect.bat                  (Windows, 권장)
    python scripts/g3_collect.py [--config 설정.yaml]  (직접)
    python scripts/g3_collect.py --mask-file 파일      (pytest 출력 등 임의 텍스트를 같은 규칙으로 마스킹)

모으는 것 (docs/lsdyna-checklist.md §3):
  LS-DYNA 버전, 정상/오류 종료 문구, binout 블록·변수 목록, 평가 1회 스텝 수·소요 시간(굽힘·압축 최소 케이스),
  implicit 수렴 실패·explicit 폴백 여부, 라이선스 대기 관찰용 타임스탬프, 디스크 사용량, 로그 발췌.

결과 파일은 공개 게시(GitHub 이슈 댓글)를 전제로 한다. 경로·호스트명·사용자명·라이선스 서버·토큰은 마스킹하고,
마지막에 남은 흔적을 다시 검사한다(`masking.leak_check`). 그래도 게시 전에 한 번 훑어볼 것.

LS-DYNA가 없거나 배치 스크립트가 설정되지 않은 PC에서는 "LS-DYNA 없음"을 보고하고 종료 코드 0으로 끝난다.
종료 코드: 0 = 보고서 작성(LS-DYNA 없음 포함), 2 = 인자·설정 오류, 3 = 마스킹 후에도 민감 문자열이 남아 보고서를 쓰지 않음.

시험용 덱·메시는 tests/fixtures/solver/(개발 clone에만 있음)를 쓴다. `src/`는 읽기만 한다.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as _dt
import getpass
import importlib.util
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
DEFAULT_OUT_DIR = Path("data") / "g3"  # /data/ 는 .gitignore 대상
LOG_HEAD_LINES = 45
LOG_TAIL_LINES = 60
ERROR_DECK_TIMEOUT_S = 300.0  # 오류 덱 케이스의 기본 시간 상한(--timeout 을 주면 그 값)
STARTUP_DELAY_WARN_S = 120.0  # 첫 로그가 이보다 늦게 생기면 라이선스 대기열 의심(G3-L)
#: 공칭 Ω1(탄성 구간) 비율 — 엔진 출력 간격 규칙을 흉내 내는 「조밀」 압축 케이스용 (설계 검토 H3: 압축 1–5%)
DENSE_ELASTIC_FRACTION = 0.03


# ======================================================================================
# 마스킹
# ======================================================================================
_SAFE_BASENAME = re.compile(
    r"(?i)^(?:d3hsp|messag|mes\d{4,}|binout\d*|d3plot\d*|d3dump\d*|glstat|rcforc|nodout|matsum|"
    r"[\w.-]+\.(?:k|key|dyn|py|json|yaml|yml|log|txt|csv|toml|md))$")
_SEG = r"[^\s\"'<>|*?:\\/\r\n]"
_WIN_PATH = re.compile(rf"(?<![A-Za-z0-9])[A-Za-z]:[\\/]+(?:{_SEG}+(?: {_SEG}+)*[\\/]+)*{_SEG}*")
_UNC_PATH = re.compile(rf"(?<![\\/\w])[\\/]{{2,}}{_SEG}+(?:[\\/]+{_SEG}*)*")
_POSIX_PATH = re.compile(r"(?<![\w.:/<>\\-])/(?:[\w.+@~-]+/)+[\w.+@~-]*")
_URL = re.compile(r"(?i)\b(?:https?|ftp|file)://[^\s\"'<>]+")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_PORT_AT_HOST = re.compile(r"\b\d{2,5}@[\w.-]+")
_IPV4 = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?!\.?\w)")
_FQDN = re.compile(r"(?i)\b[a-z0-9][\w-]*(?:\.[a-z0-9][\w-]*)*\.(?:com|net|org|kr|local|corp|lan|internal|intra|io)\b")
_HEX = re.compile(r"\b[A-Fa-f0-9]{32,}\b")
_PREFIXED_TOKEN = re.compile(r"\b(?:ghp|gho|ghu|ghs|github_pat|sk|pat|mnx|glpat)[_-][A-Za-z0-9_-]{16,}\b")
_LONG_TOKEN = re.compile(r"[A-Za-z0-9+/_=-]{40,}")
_KEY_VALUE_SECRET = re.compile(r"(?i)\b(token|password|passwd|pwd|secret|api[_-]?key)\b(\s*[:=]\s*)([^\s\"',;]+)")
_BEARER = re.compile(r"(?i)\b((?:authorization\s*[:=]\s*)?(?:bearer|basic)|authorization\s*[:=])(\s+)([^\s\"',;]+)")
#: 값 전체를 가리는 줄(키는 남긴다) — d3hsp 머리말의 라이선스·호스트 정보
_SENSITIVE_LINE = re.compile(
    r"(?im)\b(licensed to|issued by|issued to|serial number|serial no|customer(?: id| name)?|host ?name|node ?name|"
    r"user ?name|login(?: name)?|company|organi[sz]ation|license server|license file|servers?)(\s*[:=])[^\n|]*")


def _is_long_token(s: str) -> bool:
    return bool(re.search(r"[A-Z]", s) and re.search(r"[a-z]", s) and re.search(r"\d", s))


def _path_repl(m: re.Match[str]) -> str:
    base = re.split(r"[\\/]", m.group(0).rstrip("\\/"))[-1]
    return f"<path>/{base}" if base and _SAFE_BASENAME.match(base) else "<path>"


def _known_path_regex(path: str) -> re.Pattern[str]:
    """구분자(역슬래시·슬래시, 겹친 것 포함)와 대소문자 차이를 허용하는 알려진 경로 정규식."""
    parts = [re.escape(p) for p in re.split(r"[\\/]+", path)]
    return re.compile(r"[\\/]+".join(parts) + r"(?![\w-])", re.IGNORECASE)


class Masker:
    """텍스트에서 경로·호스트·사용자·라이선스 서버·토큰을 가린다.

    `paths`: (라벨, 경로) 목록 — 알려진 폴더는 `<라벨>`로 바꿔 상대 경로를 살린다(예: `<repo>/tests/...`).
    `identities`: (라벨, 문자열) 목록 — 호스트명·사용자명 등 알려진 식별 문자열(대소문자 무시, 3자 이상만).
    `extra_terms`: 사용자가 지정한 추가 단어(회사명 등, 2자 이상) → `<masked>`.
    """

    def __init__(self, paths: Iterable[tuple[str, str | os.PathLike[str]]] = (),
                 identities: Iterable[tuple[str, str]] = (), extra_terms: Iterable[str] = ()) -> None:
        plist = sorted({(str(p).rstrip("\\/"), f"<{label}>") for label, p in paths if len(str(p).rstrip("\\/")) >= 3},
                       key=lambda t: (-len(t[0]), t[0]))
        self._paths = [(_known_path_regex(s), rep) for s, rep in plist]
        ids = {(v.strip(), f"<{label}>") for label, v in identities if v and len(v.strip()) >= 3}
        ids |= {(t.strip(), "<masked>") for t in extra_terms if t and len(t.strip()) >= 2}
        self._ids = [(re.compile(re.escape(v), re.IGNORECASE), rep)
                     for v, rep in sorted(ids, key=lambda t: (-len(t[0]), t[0]))]

    def text(self, s: str) -> str:
        if not s:
            return s
        for rx, rep in self._paths:
            s = rx.sub(lambda _m, r=rep: r, s)
        s = _SENSITIVE_LINE.sub(lambda m: f"{m.group(1)}{m.group(2)} <redacted>", s)
        s = _KEY_VALUE_SECRET.sub(lambda m: f"{m.group(1)}{m.group(2)}<redacted>", s)
        s = _BEARER.sub(lambda m: f"{m.group(1)}{m.group(2)}<redacted>", s)
        s = _URL.sub("<url>", s)
        s = _PORT_AT_HOST.sub("<license-server>", s)
        s = _EMAIL.sub("<email>", s)
        s = _UNC_PATH.sub(_path_repl, s)
        s = _WIN_PATH.sub(_path_repl, s)
        s = _POSIX_PATH.sub(_path_repl, s)
        s = _IPV4.sub("<ip>", s)
        s = _FQDN.sub("<host>", s)
        for rx, rep in self._ids:
            s = rx.sub(lambda _m, r=rep: r, s)
        s = _PREFIXED_TOKEN.sub("<token>", s)
        s = _HEX.sub("<hex>", s)
        s = _LONG_TOKEN.sub(lambda m: "<token>" if _is_long_token(m.group(0)) else m.group(0), s)
        return s

    def obj(self, o: Any) -> Any:
        """JSON 형 객체의 모든 문자열(키 포함)을 마스킹."""
        if isinstance(o, str):
            return self.text(o)
        if isinstance(o, Mapping):
            return {self.text(str(k)): self.obj(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [self.obj(v) for v in o]
        return o

    def leak_check(self, text: str) -> list[str]:
        """마스킹 뒤에도 남은 민감 흔적의 「종류」 목록(값 자체는 돌려주지 않는다). 비어 있으면 통과."""
        checks = (("known_path", [rx for rx, _ in self._paths]), ("known_identity", [rx for rx, _ in self._ids]),
                  ("windows_path", [_WIN_PATH]), ("unc_path", [_UNC_PATH]), ("license_server", [_PORT_AT_HOST]),
                  ("ipv4", [_IPV4]), ("email", [_EMAIL]), ("url", [_URL]))
        return [name for name, rxs in checks if any(rx.search(text) for rx in rxs)]


def strings_of(o: Any) -> list[str]:
    """JSON 형 객체의 모든 문자열(키 포함)."""
    if isinstance(o, str):
        return [o]
    if isinstance(o, Mapping):
        return [s for k, v in o.items() for s in [str(k), *strings_of(v)]]
    if isinstance(o, (list, tuple)):
        return [s for v in o for s in strings_of(v)]
    return []


def default_masker(extra_paths: Iterable[tuple[str, str | os.PathLike[str] | None]] = (),
                   extra_terms: Iterable[str] = (), env: Mapping[str, str] | None = None) -> Masker:
    """이 PC의 호스트명·사용자명·홈·임시·저장소 경로를 아는 Masker."""
    e = os.environ if env is None else env
    paths: list[tuple[str, Any]] = [(label, p) for label, p in extra_paths if p]
    paths.append(("repo", REPO))
    for label, key in (("home", "USERPROFILE"), ("home", "HOME"), ("temp", "TEMP"), ("temp", "TMP"),
                       ("appdata", "APPDATA"), ("appdata", "LOCALAPPDATA")):
        if e.get(key):
            paths.append((label, e[key]))
    try:
        paths.append(("home", str(Path.home())))
    except (OSError, RuntimeError):
        pass
    ids: list[tuple[str, str]] = []
    for label, getter in (("host", socket.gethostname), ("host", platform.node), ("host", socket.getfqdn),
                          ("user", getpass.getuser)):
        try:
            v = getter()
        except Exception:  # noqa: BLE001 - 환경에 따라 사용자 조회가 실패할 수 있다
            continue
        if v and not v.lower().startswith("localhost"):
            ids.append((label, v))
    for label, key in (("user", "USERNAME"), ("user", "USER"), ("user", "LOGNAME"), ("host", "COMPUTERNAME"),
                       ("host", "HOSTNAME"), ("domain", "USERDOMAIN"), ("domain", "USERDNSDOMAIN"),
                       ("host", "LOGONSERVER"), ("domain", "USERDOMAIN_ROAMINGPROFILE")):
        v = (e.get(key) or "").strip("\\ ")
        if v:
            ids.append((label, v))
    return Masker(paths, ids, extra_terms)


# ======================================================================================
# 작은 도구
# ======================================================================================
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
            "largest_files": [{"name": n, "bytes": s} for s, n in files[:8]], "n_files": len(files)}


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
    out: dict[str, Any] = {"files": [{"name": p.name, "bytes": p.stat().st_size} for p in files]}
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
            blocks["/".join(path)] = {"error": type(e).__name__}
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
                entry[n] = {"error": type(e).__name__}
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
            entry[n] = info
        blocks["/".join(path)] = entry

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


def probe_logs(logs: Mapping[str, str], samples: int = 3) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, pat in PROBES.items():
        rx = re.compile(pat)
        count = 0
        ex: list[str] = []
        for name, text in logs.items():
            for ln in text.split("\n"):
                if rx.search(ln):
                    count += 1
                    if len(ex) < samples:
                        ex.append(f"[{name}] {ln.strip()[:200]}")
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
    from matobserver.solvers.lsdyna.termination import mpp_message_files

    out: dict[str, Any] = {}
    names = [rundir / n for n in ("d3hsp", "messag", "mo_run.log")] + mpp_message_files(rundir)[:2]
    for p in names:
        if p.is_file():
            ht = head_tail(read_text(p))
            out[p.name] = ht if include else {"n_lines": ht["n_lines"]}
    return out


def _judge_logs(adapter: Any, rundir: Path) -> tuple[dict[str, Any], dict[str, str]]:
    from matobserver.solvers.lsdyna.termination import judge, read_logs

    s = adapter.runner_settings()
    logs = read_logs(rundir) if rundir.is_dir() else {}
    info = judge(logs, termination_patterns=s.termination_patterns, license_patterns=s.license_patterns,
                 divergence_patterns=s.divergence_patterns, version_pattern=s.version_pattern)
    return {"verdict": info.verdict, "matched_text": info.message, "version": info.version}, logs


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
               elapsed_s=round(float(st.elapsed_s), 2), termination_message=st.termination_message,
               solver_version=st.solver_version, license_waits=int(st.license_waits),
               warnings=[{"code": i.code, "message": i.message} for i in st.warnings])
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
        rec["extract"] = {"ok": c is not None, "curves": sorted(ex.curves), "scalars": sorted(ex.scalars),
                          "energy": {k: float(v) for k, v in dict(getattr(ex, "energy", {}) or {}).items()}}
        if c is not None:
            rec["extract"].update(n_points=int(len(c.x)), x_max_m=float(max(c.x, default=0.0)),
                                  force_max_N=float(max(c.y, default=0.0)))
    except Exception as e:  # noqa: BLE001 - 추출 실패도 수집 대상
        rec["extract"] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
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
    rec.update(state=r.state.value, elapsed_s=round(float(r.elapsed_s), 2), termination_message=r.message,
               solver_version=r.version, license_waits=int(r.license_waits))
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
        "os": f"{platform.system()} {platform.release()}", "machine": platform.machine(),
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
    # 라이선스 관련 환경변수: 이름과 설정 여부만 (LSTC_LICENSE 는 종류 값만)
    lic = {}
    for key in ("LSTC_LICENSE", "LSTC_LICENSE_SERVER", "LSTC_FILE", "ANSYSLMD_LICENSE_FILE", "ANSYSLI_SERVERS",
                "LM_LICENSE_FILE", "LSTC_LICENSE_SERVER_PORT"):
        v = os.environ.get(key)
        if v is None:
            continue
        lic[key] = v.lower() if key == "LSTC_LICENSE" and v.lower() in ("network", "local", "ansys") else "set"
    info["license_env"] = lic
    return info


def config_summary(cfg: Any) -> dict[str, Any]:
    def get(key: str) -> Any:
        try:
            return cfg.get(key)
        except Exception:  # noqa: BLE001
            return None

    script = get("solver.lsdyna.script")
    out: dict[str, Any] = {
        "script": {"configured": bool(script), "exists": bool(script) and Path(str(script)).is_file(),
                   "extension": Path(str(script)).suffix.lower() if script else None},
        "executable_configured": bool(get("solver.lsdyna.executable")),
        "version_command_configured": bool(get("solver.lsdyna.version_command")),
    }
    for key in ("solver.lsdyna.batch_command", "solver.lsdyna.batch_env", "solver.lsdyna.mode", "solver.lsdyna.ncpu",
                "solver.lsdyna.precision", "solver.lsdyna.termination_patterns", "solver.lsdyna.license_error_patterns",
                "solver.lsdyna.version_pattern", "solver.run_timeout_s", "solver.license_retry.interval_s",
                "solver.license_retry.max_wait_s", "solver.d3plot_frames", "solver.keep_d3plot", "solver.keep_all_files",
                "alignment.grid_points", "alignment.elastic_min_points", "alignment.output_oversample",
                "budget.default_max_evaluations"):
        out[key] = get(key)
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
    leak = (report.get("masking") or {}).get("leak_check")
    if leak is not None:
        add("G3-M", "report masking check", "pass" if not leak else "fail", ", ".join(leak) or "clean")
    return items


# ======================================================================================
# 수집
# ======================================================================================
def collect(cfg: Any, work_root: Path, *, only: Sequence[str] | None = None, dense: bool = True,
            error_deck: bool = True, timeout_s: float | None = None, ncpu: int | None = None,
            log_excerpts: bool = True, label: str | None = None,
            progress: Callable[[str], None] = lambda s: None) -> dict[str, Any]:
    """원시(마스킹 전) 보고서. 게시용은 `finalize()`를 거친다."""
    report: dict[str, Any] = {"schema": REPORT_SCHEMA, "generated_utc": utc_now(), "label": label,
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
        report["lsdyna"].update(available=False, reason=f"test fixtures unavailable: {type(e).__name__}: {e}")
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
            rec = {"exception": f"{type(e).__name__}: {e}"}
            if type(e).__name__ == "SolverUnavailable":
                stop_reason = "batch command could not be started"
                report["lsdyna"].update(available=False, reason=f"{type(e).__name__}: {e}")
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


def finalize(report: Mapping[str, Any], masker: Masker) -> tuple[str, list[str]]:
    """마스킹(2회 — 치환이 새 흔적을 만들지 않게) → 잔류 검사 → JSON 텍스트. 반환 (텍스트, 잔류 종류 목록)."""
    masked = masker.obj(masker.obj(json.loads(json.dumps(report, default=str))))
    leaks = masker.leak_check("\n".join(strings_of(masked)))
    masked["masking"] = {"applied": True, "leak_check": leaks}
    masked["judgement"] = judge_report(masked)
    return json.dumps(masked, indent=1, ensure_ascii=False), leaks


# ======================================================================================
# CLI
# ======================================================================================
def _say(msg: str) -> None:
    print(msg, flush=True)


def _mask_file(path: Path, out: Path | None, masker: Masker) -> int:
    if not path.is_file():
        _say(f"FAILED: file not found: {path.name}")
        return 2
    text = masker.text(read_text(path))
    leaks = masker.leak_check(text)
    dst = out or path.with_name(f"{path.stem}.masked{path.suffix or '.txt'}")
    if leaks:
        _say(f"FAILED: sensitive strings remain after masking ({', '.join(leaks)}); nothing written")
        return 3
    dst.write_text(text, encoding="utf-8", newline="\n")
    _say(f"masked copy written: {dst.name} (in the same folder) - post this file, not the original")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(description="Collect G3 (real LS-DYNA) facts into one masked JSON file.")
    ap.add_argument("--config", help="config yaml (default: MATOBSERVER_CONFIG or ./config/matobserver.yaml)")
    ap.add_argument("--out", help=f"report path (default: {DEFAULT_OUT_DIR.as_posix()}/g3_report_<UTC>.json)")
    ap.add_argument("--workdir", help=f"run folder, wiped first (default: {DEFAULT_OUT_DIR.as_posix()}/work)")
    ap.add_argument("--only", help="comma list: bending, compression, compression_dense, error")
    ap.add_argument("--skip-dense", action="store_true", help="skip the dense-interval compression case (long)")
    ap.add_argument("--timeout", type=float, help="per-case time limit in seconds (default: min(run_timeout_s, 1800))")
    ap.add_argument("--ncpu", type=int, help="cores (default: solver.lsdyna.ncpu)")
    ap.add_argument("--label", help="free text stored in the report, e.g. 'no-license'")
    ap.add_argument("--mask", action="append", default=[], metavar="WORD",
                    help="extra word to mask (company name, project code ...). Repeatable. Also env MATOBSERVER_G3_MASK")
    ap.add_argument("--no-log-excerpts", action="store_true", help="do not include d3hsp/messag head and tail lines")
    ap.add_argument("--keep-workdir", action="store_true", help="keep the run folder (default: deleted when all pass)")
    ap.add_argument("--mask-file", help="only mask this text file (e.g. pytest output) and exit")
    args = ap.parse_args(argv)

    extra = list(args.mask) + [t for t in os.environ.get("MATOBSERVER_G3_MASK", "").split(",") if t.strip()]
    if args.mask_file:
        return _mask_file(Path(args.mask_file), Path(args.out) if args.out else None, default_masker(extra_terms=extra))

    try:
        from matobserver.core.config import load_config

        cfg = load_config(args.config) if args.config else load_config()
    except Exception as e:  # noqa: BLE001
        _say(f"FAILED: cannot load matobserver config: {type(e).__name__}: {default_masker().text(str(e))}")
        return 2
    work = Path(args.workdir) if args.workdir else DEFAULT_OUT_DIR / "work"
    stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) if args.out else DEFAULT_OUT_DIR / f"g3_report_{stamp}.json"
    script = cfg.get("solver.lsdyna.script")
    cfg_src = args.config or os.environ.get("MATOBSERVER_CONFIG")
    masker = default_masker(
        [("work", work.resolve()), ("script_dir", Path(str(script)).resolve().parent if script else None),
         ("config_dir", Path(cfg_src).resolve().parent if cfg_src else None), ("cwd", Path.cwd())], extra_terms=extra)
    only = [s.strip() for s in args.only.split(",") if s.strip()] if args.only else None

    _say(f"matobserver G3 collect - started {utc_now()}")
    try:
        report = collect(cfg, work, only=only, dense=not args.skip_dense, timeout_s=args.timeout, ncpu=args.ncpu,
                         log_excerpts=not args.no_log_excerpts, label=args.label, progress=_say)
    except WorkdirNotOwned as e:
        _say(f"FAILED: {e}")
        return 2
    text, leaks = finalize(report, masker)
    if leaks:
        _say(f"FAILED: sensitive strings remain after masking ({', '.join(leaks)}); report NOT written. "
             f"Re-run with --no-log-excerpts or --mask WORD.")
        return 3
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8", newline="\n")
    final = json.loads(text)
    _say("")
    if not final["lsdyna"]["available"]:
        _say(f"LS-DYNA not available (LS-DYNA 없음): {final['lsdyna']['reason']}")
        _say("No solver run was made. Set solver.lsdyna.script in the config (docs/lsdyna-checklist.md section 1).")
    for it in final["judgement"]:
        _say(f"  [{it['status'].upper():4}] {it['id']:6} {it['title']}: {it['detail']}")
    all_pass = all(it["status"] != "fail" for it in final["judgement"])
    if final["lsdyna"]["available"] and all_pass and not args.keep_workdir:
        shutil.rmtree(work, ignore_errors=True)
    elif final["lsdyna"]["available"]:
        _say(f"run folder kept for inspection: {work.as_posix()}")
    _say("")
    _say(f"report written: {out.as_posix()}")
    _say("Masked for public posting (paths, host, user, license server, tokens). Skim it once before posting.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
