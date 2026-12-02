"""d3hsp/messag 판독: 종료 판정, 버전, 라이선스 오류, 수렴 실패, 초기 관통 (plugins.md §4.2, recipe.md §7.2).

문구·정규식은 설정(`solver.lsdyna.termination_patterns`, `license_error_patterns`, `version_pattern`, (1.7)
`license_wait_patterns`·`license_acquired_patterns`)과 플러그인 옵션(`divergence_patterns`, `penetration_pattern`)에서만 온다.

MPP: `messag` 대신 랭크별 `mes0000`, `mes0001`, ... 을 쓴다(d3hsp 는 같은 이름). 판정은 모든 `mes####`를 읽는다.
버전 정규식에 이름 그룹 `ver`(필수)·`mode`·`prec`가 있으면 "R16.1.0 MPP d" 형태로 정규화한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Literal, Mapping, Sequence

from ...deck.kfile import normalize_newlines

LOG_FILES = ("d3hsp", "messag", "mes0000")
RUN_LOG = "mo_run.log"  # 배치 스크립트 stdout/stderr (어댑터가 작업 폴더에 쓴다)

Verdict = Literal["normal", "error", "diverged", "license", "unknown"]


@dataclass(frozen=True)
class TerminationInfo:
    verdict: Verdict
    message: str  # 판정 근거 문구(없으면 "")
    version: str | None


_MES_RE = re.compile(r"mes\d{4,}")


def mpp_message_files(rundir: Path) -> list[Path]:
    """MPP 랭크별 메시지 파일 `mes0000`, `mes0001`, ... (이름순)."""
    return sorted(p for p in Path(rundir).iterdir() if p.is_file() and _MES_RE.fullmatch(p.name))


def read_logs(rundir: Path, names: Sequence[str] = LOG_FILES + (RUN_LOG,)) -> dict[str, str]:
    """`names` + (MPP) 모든 `mes####`."""
    paths = [Path(rundir) / n for n in names]
    paths += [p for p in mpp_message_files(rundir) if p.name not in names]
    out = {}
    for p in paths:
        if p.is_file():
            out[p.name] = normalize_newlines(p.read_bytes().decode("utf-8", errors="replace"))
    return out


def _version(m: re.Match[str]) -> str:
    gi = m.re.groupindex
    if "ver" in gi:
        parts = [m.group("ver")]
        if "mode" in gi and m.group("mode"):
            parts.append(m.group("mode").upper())
        if "prec" in gi and m.group("prec"):
            parts.append(m.group("prec").lower())
        return " ".join(p.strip() for p in parts)
    return (m.group(1) if m.groups() else m.group(0)).strip()


LICENSE_TAIL_LINES = 60


def _tail(text: str, n: int = LICENSE_TAIL_LINES) -> str:
    return "\n".join(normalize_newlines(text).split("\n")[-n:])


def _search(patterns: Iterable[str], text: str) -> str | None:
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.group(0)
    return None


def judge(logs: Mapping[str, str], *, termination_patterns: Mapping[str, Sequence[str]],
          license_patterns: Sequence[str], divergence_patterns: Sequence[str], version_pattern: str) -> TerminationInfo:
    """우선순위: Error termination(라이선스 → license, 수렴 실패 → diverged, 그 외 error) > Normal termination >
    문구 없음(라이선스 문구 → license, 그 외 unknown)."""
    logs = {k: normalize_newlines(v) for k, v in logs.items()}  # Windows LS-DYNA 로그(CRLF) 허용
    solver_names = [n for n in LOG_FILES if n in logs] + sorted(n for n in logs if n not in LOG_FILES and n != RUN_LOG)
    solver_text = "\n".join(logs[n] for n in solver_names)
    # 라이선스 문구는 각 로그의 끝부분에서만 찾는다(d3hsp 머리말의 'Licensed to' 등 오검출 방지)
    tail_text = "\n".join(_tail(logs[n]) for n in solver_names + ([RUN_LOG] if RUN_LOG in logs else []))
    version = None
    for n in solver_names + [RUN_LOG]:
        if n in logs:
            m = re.search(version_pattern, logs[n])
            if m:
                version = _version(m)
                break
    err = _search(termination_patterns.get("error", ()), solver_text)
    lic = _search(license_patterns, tail_text)
    div = _search(divergence_patterns, solver_text)
    if err is not None:
        if lic is not None:
            return TerminationInfo("license", lic, version)
        if div is not None:
            return TerminationInfo("diverged", f"{err} ({div})", version)
        return TerminationInfo("error", err, version)
    normal = _search(termination_patterns.get("normal", ()), solver_text)
    if normal is not None:
        return TerminationInfo("normal", normal, version)
    if lic is not None:
        return TerminationInfo("license", lic, version)
    if div is not None:
        return TerminationInfo("diverged", div, version)
    return TerminationInfo("unknown", "", version)


def license_wait_evidence(logs: Mapping[str, str], *, wait_patterns: Sequence[str],
                          acquired_patterns: Sequence[str]) -> tuple[str | None, str | None]:
    """(1.7) 라이선스 대기 분류 조건 (a)·(c)의 로그 근거 (plugins.md §4.2, testspec.md §8.8): (대기 문구 첫 일치, 획득 문구
    첫 일치). 로그 전체(d3hsp·messag·MPP mes####·배치 표준 출력 `mo_run.log`)를 파일마다 찾는다(끝부분 한정 없음 — 대기
    문구는 기동 직후에 찍히고 획득 문구는 그 뒤 어디든 올 수 있다). 패턴 목록이 비면 그 항목은 None."""
    texts = [normalize_newlines(logs[n]) for n in (list(LOG_FILES) + sorted(set(logs) - set(LOG_FILES))) if n in logs]

    def first(patterns: Sequence[str]) -> str | None:
        for t in texts:
            hit = _search(patterns, t)
            if hit is not None:
                return hit
        return None

    return first(wait_patterns), first(acquired_patterns)


def initial_penetration_mm(d3hsp_text: str, pattern: str) -> float | None:
    """d3hsp 초기 관통 보고의 최대값(파일 단위 mm). 보고가 없으면 None. `pattern`의 첫 그룹이 수치."""
    vals = []
    d3hsp_text = normalize_newlines(d3hsp_text)
    for m in re.finditer(pattern, d3hsp_text, flags=re.IGNORECASE):
        try:
            vals.append(abs(float(m.group(1))))
        except (ValueError, IndexError):
            continue
    return max(vals) if vals else None
