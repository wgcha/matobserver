"""S-4 종료 판정: Normal/Error termination, 라이선스 오류, 수렴 실패, 버전, 초기 관통 (로그 픽스처)."""

from __future__ import annotations

from pathlib import Path

import pytest

from matobserver.core.config import Config
from matobserver.solvers.lsdyna.adapter import DEFAULT_DIVERGENCE_PATTERNS, DEFAULT_PENETRATION_PATTERN
from matobserver.solvers.lsdyna.termination import initial_penetration_mm, judge

LOGS = Path(__file__).resolve().parents[2] / "fixtures" / "solver" / "logs"
CFG = Config()


def _judge(d3hsp: str = "", messag: str = "", run_log: str = ""):
    logs = {k: v for k, v in (("d3hsp", d3hsp), ("messag", messag), ("mo_run.log", run_log)) if v}
    return judge(logs, termination_patterns=CFG.get("solver.lsdyna.termination_patterns"),
                 license_patterns=CFG.get("solver.lsdyna.license_error_patterns"),
                 divergence_patterns=DEFAULT_DIVERGENCE_PATTERNS, version_pattern=CFG.get("solver.lsdyna.version_pattern"))


@pytest.mark.parametrize("name, verdict, version", [
    ("normal_implicit.txt", "normal", "R13.1.1"),
    ("normal_mpp.txt", "normal", "R12.0.0"),
    ("error.txt", "error", "R13.1.1"),
    ("license.txt", "license", "R13.1.1"),
    ("diverged.txt", "diverged", "R13.1.1"),
    ("truncated.txt", "unknown", "R13.1.1"),
])
def test_log_fixtures(name, verdict, version):
    info = _judge(d3hsp=(LOGS / name).read_text())
    assert info.verdict == verdict
    assert info.version is not None and info.version.startswith(version)


def test_license_in_run_log_without_termination():
    assert _judge(run_log=(LOGS / "license_no_term.txt").read_text()).verdict == "license"


def test_license_word_in_header_is_not_a_license_error():
    header = "Licensed to: ACME license server\n" + "\n".join(f"line {i}" for i in range(100))
    assert _judge(d3hsp=header + "\n E r r o r    t e r m i n a t i o n\n").verdict == "error"
    assert _judge(d3hsp=header + "\n N o r m a l    t e r m i n a t i o n\n").verdict == "normal"


def test_error_wins_over_normal_and_messag_alone():
    assert _judge(messag=" N o r m a l    t e r m i n a t i o n").verdict == "normal"
    assert _judge(d3hsp="Normal termination", messag="Error termination").verdict == "error"


def test_initial_penetration_max_in_mm():
    text = (LOGS / "penetration.txt").read_text()
    assert initial_penetration_mm(text, DEFAULT_PENETRATION_PATTERN) == pytest.approx(3.5e-3)
    assert initial_penetration_mm((LOGS / "normal_implicit.txt").read_text(), DEFAULT_PENETRATION_PATTERN) is None


# ---------------------------------------------------------------- R16.1 MPP double (사내 .bat, Intel MPI 2018)
#: solver.yaml 주석의 권장 version_pattern (이름 그룹 → "R16.1.0 MPP d")
NAMED_VERSION_PATTERN = r"(?:(?P<mode>(?i:smp|mpp))\s+(?P<prec>[sd])\s+)?(?P<ver>R\d+(?:\.\d+)*[^\s|]*)"


def test_r16_mpp_double_header_default_pattern_reads_release_only():
    text = (LOGS / "normal_mpp_r16.txt").read_text()
    info = _judge(d3hsp=text)
    assert info.verdict == "normal"
    assert info.version == "R16.1.0"  # 기본 패턴: 릴리스만(mpp·d 는 버전 앞에 소문자로 와서 안 잡힌다)


@pytest.mark.parametrize("text, expected", [
    ((LOGS / "normal_mpp_r16.txt").read_text(), "R16.1.0 MPP d"),
    (" Version : smp d R13.1.1\n", "R13.1.1 SMP d"),
    (" Version : mpp s R16.1\n", "R16.1 MPP s"),
    ("LS-DYNA R16.1.0\n", "R16.1.0"),
])
def test_named_version_pattern_normalizes_mode_precision(text, expected):
    info = judge({"d3hsp": text}, termination_patterns=CFG.get("solver.lsdyna.termination_patterns"),
                 license_patterns=(), divergence_patterns=(), version_pattern=NAMED_VERSION_PATTERN)
    assert info.version == expected


def test_batch_script_error_text_is_not_a_termination_message():
    """사내 .bat 의 'E r r o r: ...'(띄어쓰기) 는 종료 문구가 아니다 — 실패는 종료 코드로 판정한다(runner)."""
    info = _judge(run_log=(LOGS / "batch_init_fail.txt").read_text())
    assert info.verdict == "unknown"


def test_mpp_rank_message_files_are_judged(tmp_path):
    from matobserver.solvers.lsdyna.termination import read_logs

    (tmp_path / "d3hsp").write_text(" Version : mpp d R16.1.0\n")
    (tmp_path / "mes0000").write_text(" Version : mpp d R16.1.0\n N o r m a l    t e r m i n a t i o n\n")
    (tmp_path / "mes0001").write_text(" *** Error 10234\n E r r o r    t e r m i n a t i o n\n")
    (tmp_path / "mes0000.bak").write_text("ignored")
    logs = read_logs(tmp_path)
    assert set(logs) == {"d3hsp", "mes0000", "mes0001"}
    info = judge(logs, termination_patterns=CFG.get("solver.lsdyna.termination_patterns"), license_patterns=(),
                 divergence_patterns=(), version_pattern=CFG.get("solver.lsdyna.version_pattern"))
    assert info.verdict == "error"
