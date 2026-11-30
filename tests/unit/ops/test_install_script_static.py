"""Windows 배포 스크립트 정적 점검 (Linux 에서 가능한 범위, deploy.md §4 B-34): install.ps1 §1.2 매개변수·§1.7 종료 코드 일치,
(1.5) update/rollback .ps1·.bat, build_package.ps1, dev_update.bat(§1.13), 인코딩, PowerShell 구문·패키지 함수 단위 시험(pwsh 가 있을 때).

실제 Windows 실행은 CI(`windows-install` 잡, scripts/windows/tests/smoke.ps1)가 검증한다.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
WIN = REPO / "scripts" / "windows"
SCRIPT = WIN / "install.ps1"
SMOKE = WIN / "tests" / "smoke.ps1"
UPDATE = WIN / "update.ps1"
ROLLBACK = WIN / "rollback.ps1"
BUILD = WIN / "build_package.ps1"
UNIT = WIN / "tests" / "unit_package.ps1"
PS_FILES = (SCRIPT, SMOKE, UPDATE, ROLLBACK, BUILD, UNIT)
LAUNCHER_BATS = (WIN / "install.bat", WIN / "update.bat", WIN / "rollback.bat")
DEV_UPDATE = WIN / "dev_update.bat"
DEPLOY = REPO / "docs" / "contracts" / "deploy.md"


def _deploy_section(start: str, end: str) -> str:
    doc = DEPLOY.read_text(encoding="utf-8")
    return doc[doc.index(start):doc.index(end)]


def _params(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8-sig")
    block = text[text.index("param("):text.index("Set-StrictMode")]
    return set(re.findall(r"\$([A-Za-z]+)\s*(?:=|,|\))", block))


def _exit_codes(path: Path) -> set[int]:
    text = path.read_text(encoding="utf-8-sig")
    return {int(m) for m in re.findall(r"(?:Stop-Install|\bexit)\s+(\d+)\b", text)}


def test_scripts_exist_with_utf8_bom_for_windows_powershell_5_1():
    for p in PS_FILES:
        assert p.is_file()
        assert p.read_bytes().startswith(b"\xef\xbb\xbf"), f"{p.name}: Windows PowerShell 5.1 이 한글을 읽으려면 UTF-8 BOM 필요"


def test_parameters_match_contract():
    text = SCRIPT.read_text(encoding="utf-8-sig")
    block = text[text.index("param("):text.index("Set-StrictMode")]
    params = set(re.findall(r"\$([A-Za-z]+)\s*(?:=|,|\))", block))
    expected = {"InstallRoot", "DataRoot", "Python", "Tag", "Repo", "GitHubTokenFile", "Package", "Wheel", "WheelDir", "LsDynaBatchScript",
                "Ncpu", "MatNexusUrl", "MatNexusTokenFile", "Port", "NonInteractive", "NoSchedule", "AtStartup", "Update", "AllowMajor",
                "Reinstall", "Rollback", "Uninstall", "PurgeData", "Force"}
    assert params == expected
    assert "[int]$Port = 8040" in block  # deploy.md §1.2 기본 포트
    if DEPLOY.exists():
        sec = _deploy_section("### 1.2 매개변수", "### 1.3 설치 단계")
        assert {m for m in re.findall(r"^\| `-([A-Za-z]+)` \|", sec, re.M)} == expected


@pytest.mark.skipif(not DEPLOY.exists(), reason="docs/ not available")
def test_exit_codes_used_are_documented():
    doc = DEPLOY.read_text(encoding="utf-8")
    sec = doc[doc.index("### 1.7 종료 코드"):doc.index("### 1.8 로그")]
    documented = {int(m) for m in re.findall(r"^\| (\d+) \|", sec, re.M)}
    used = {int(m) for m in re.findall(r"(?:Stop-Install|Stop-UpdateFailed\s+\$ctx)\s+(\d+)\b", SCRIPT.read_text(encoding="utf-8-sig"))}
    assert used <= documented, f"문서에 없는 종료 코드: {used - documented}"
    assert {10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25} <= used, f"쓰이지 않는 종료 코드: {documented - used}"
    for p in (UPDATE, ROLLBACK):  # (1.5) update/rollback 은 install.ps1 과 같은 표 (§1.7)
        assert _exit_codes(p) <= documented, f"{p.name}: 문서에 없는 종료 코드 {_exit_codes(p) - documented}"


def test_never_logs_secrets():
    text = SCRIPT.read_text(encoding="utf-8-sig")
    assert "Write-Host $svcTok" not in text and "Write-Host $admTok" not in text
    assert "sha256" in text.lower()


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="pwsh 없음")
@pytest.mark.parametrize("path", PS_FILES, ids=lambda p: p.name)
def test_powershell_syntax(path):
    code = ("$e=$null;$t=$null;[void][System.Management.Automation.Language.Parser]::ParseFile($env:PS_PARSE_TARGET,[ref]$t,[ref]$e);"
            "if($e.Count){$e|%{$_.Message};exit 1}")
    r = subprocess.run(["pwsh", "-NoProfile", "-Command", code], capture_output=True, text=True, timeout=60,
                       env={**os.environ, "PS_PARSE_TARGET": str(path)})
    assert r.returncode == 0, r.stdout + r.stderr


# ---------------------------------------------------------------------------------------------- (1.5) B-34
def test_update_and_rollback_parameters_match_contract():
    assert _params(UPDATE) == {"InstallRoot", "Package", "Tag", "Repo", "Offline", "Force", "AllowMajor", "Reinstall"}
    assert _params(ROLLBACK) == {"InstallRoot", "Force"}
    if DEPLOY.exists():
        sec = _deploy_section("### 1.11 `update.bat`", "### 1.12 `rollback.bat`")
        for name in _params(UPDATE):
            assert f"`-{name}`" in sec, f"deploy.md §1.11 에 -{name} 없음"
    text = UPDATE.read_text(encoding="utf-8-sig")
    # 업데이트 로직은 새 패키지의 install.ps1 이 실행한다(자식 프로세스), 라이브러리 모드 환경변수는 자식에 넘기지 않는다
    assert "'-Update', '-Package'" in text and "Remove-Item Env:MATOBSERVER_INSTALL_LIB" in text
    assert "'-Rollback'" in ROLLBACK.read_text(encoding="utf-8-sig")


@pytest.mark.parametrize("path", LAUNCHER_BATS + (DEV_UPDATE,), ids=lambda p: p.name)
def test_bat_files_ascii_crlf_no_activate(path):
    raw = path.read_bytes()
    raw.decode("ascii")  # 콘솔 cp949: 파일·출력 문구는 ASCII 만 (deploy.md §1.9·§1.13)
    assert raw.endswith(b"\r\n") and b"\n" not in raw.replace(b"\r\n", b""), "CRLF 줄끝만"
    text = raw.decode("ascii")
    assert not re.search(r"(?im)^\s*call\s+.*activate", text), "activate.bat 미사용"
    assert "MATOBSERVER_NO_PAUSE" in text and "pause" in text


@pytest.mark.parametrize("path", LAUNCHER_BATS, ids=lambda p: p.name)
def test_launcher_bat_is_one_block(path):
    # update 가 실행 중인 런처를 덮어써도 안전하도록 본문 전체가 한 괄호 블록이고 블록 안에서 끝난다 (deploy.md §1.11)
    lines = [ln.strip() for ln in path.read_text(encoding="ascii").splitlines() if ln.strip()]
    i = lines.index("(")
    assert lines[-1] == ")" and lines[-2].startswith("exit /b")
    assert all(ln.lower().startswith(("@echo", "rem ", "setlocal")) for ln in lines[:i])
    target = {"install.bat": "install.ps1", "update.bat": "update.ps1", "rollback.bat": "rollback.ps1"}[path.name]
    assert f'-File "%~dp0{target}" %*' in path.read_text(encoding="ascii")


def test_dev_update_bat_matches_contract():
    text = DEV_UPDATE.read_text(encoding="ascii")
    for i, needle in enumerate(["git pull --ff-only", "venv", "pip install", "matobserver doctor"], start=1):
        assert re.search(rf"echo \[{i}/4\][^\r\n]*{re.escape(needle)}", text), f"[{i}/4] {needle}"
    assert re.search(r"for %%V in \(3\.12 3\.13 3\.11\)", text) and "py -%%V -m venv .venv" in text and "py -0p" in text
    assert '".venv\\Scripts\\python.exe" -m pip install -q --upgrade pip' in text
    assert '".venv\\Scripts\\python.exe" -m pip install -q -e ".[dev]"' in text
    assert '".venv\\Scripts\\matobserver.exe" doctor' in text
    assert "config\\matobserver.yaml" in text and "MATOBSERVER_CONFIG=" in text
    assert "PyPI" in text and "matobserver_package.zip" in text
    assert "DONE" in text and "FAILED" in text
    used = {int(m) for m in re.findall(r'set "MO_RC=(\d+)"', text)} - {0}
    if DEPLOY.exists():
        sec = _deploy_section("### 1.13", "## 2. CLI 운영 명령")
        documented = {int(m) for m in re.findall(r"\| (3\d)(?:\(|\s|\|)", sec)}
        assert used == documented == {31, 32, 33, 34}


def test_package_python_tags_match_install_range_and_contract():
    inst = SCRIPT.read_text(encoding="utf-8-sig")
    lo = re.search(r"\$script:PythonMin = '3\.(\d+)'", inst).group(1)
    hi = re.search(r"\$script:PythonMax = '3\.(\d+)'", inst).group(1)
    build = BUILD.read_text(encoding="utf-8-sig")
    default = re.search(r"\[string\[\]\]\$PythonVersions = @\(([^)]*)\)", build).group(1)
    versions = [int(v) for v in re.findall(r"'3\.(\d+)'", default)]
    assert versions == list(range(int(lo), int(hi) + 1))
    if DEPLOY.exists():
        sec = _deploy_section("### 1.9", "### 1.10")
        assert "·".join(f"cp3{v}" for v in versions) in sec


def test_launchers_and_package_contents_match_contract():
    inst = SCRIPT.read_text(encoding="utf-8-sig")
    launchers = re.findall(r"'([a-z_]+\.(?:bat|ps1))'", re.search(r"\$script:LauncherFiles = @\(([^)]*)\)", inst).group(1))
    assert set(launchers) == {"update.bat", "update.ps1", "rollback.bat", "rollback.ps1", "install.ps1"}
    build = BUILD.read_text(encoding="utf-8-sig")
    copied = set(re.findall(r"'([a-z_]+\.(?:bat|ps1))'", re.search(r"foreach \(\$f in @\(([^)]*)\)\)", build).group(1)))
    assert copied == {"install.ps1", "update.ps1", "rollback.ps1", "install.bat", "update.bat", "rollback.bat"}
    for f in copied:
        assert (WIN / f).is_file()
    assert "'matobserver_package.zip'" in inst and "matobserver_package.zip" in build
    if DEPLOY.exists():
        sec = _deploy_section("### 1.10", "### 1.11")
        for f in launchers:
            assert f in sec


def test_bat_crlf_and_root_update_bat_ignored():
    attrs = (REPO / ".gitattributes").read_text(encoding="utf-8")
    assert re.search(r"^\*\.bat\s+text\s+eol=crlf", attrs, re.M)
    assert re.search(r"^/update\.bat$", (REPO / ".gitignore").read_text(encoding="utf-8"), re.M)


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="pwsh 없음")
def test_package_functions_unit_pwsh():
    r = subprocess.run(["pwsh", "-NoProfile", "-File", str(UNIT)], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0 and "UNIT PACKAGE OK" in r.stdout, r.stdout[-3000:] + r.stderr[-2000:]


def test_dev_update_bat_creates_auth_tokens_before_doctor():
    """사내 실측 D01 FAIL(auth.* 누락) 대응: doctor 전에 `token new --if-missing` 으로 서비스·관리자 토큰을 만든다."""
    raw = DEV_UPDATE.read_bytes()
    text = raw.decode("ascii")  # ASCII 만
    assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
    lines = text.splitlines()
    svc = next(i for i, ln in enumerate(lines) if "token new" in ln and "service.token" in ln)
    adm = next(i for i, ln in enumerate(lines) if "token new" in ln and "--admin" in ln and "admin.token" in ln)
    doc = next(i for i, ln in enumerate(lines) if "matobserver.exe\" doctor" in ln)
    assert svc < adm < doc
    for i in (svc, adm):
        assert "--if-missing" in lines[i] and '--config "%MATOBSERVER_CONFIG%"' in lines[i] and "%USERPROFILE%\\.matobserver\\" in lines[i]
    assert ":tokenfail" in text and text.count("goto :tokenfail") == 2
    assert all(f"[{i}/4]" in text for i in range(1, 5)) and "[5/" not in text
