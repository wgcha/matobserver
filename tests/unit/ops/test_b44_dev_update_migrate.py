"""(1.8) 개발 clone 업데이트 `dev_update.bat` 의 `db migrate` (deploy.md §3.6 DB user_version 2 -> 3, 계획 N-E 선택 항목).

0.8.0 을 받은 개발 clone 은 DB 를 한 번 마이그레이션해야 서버가 뜬다. 4단계 안에서 토큰 생성 뒤·doctor 전에 `db migrate`
(백업 `.bak-vN` 생성)를 하고, 실패(코드 1 실패 롤백·2 DB 가 더 새 버전)는 4단계 실패 코드 34 — 단계 수·종료 코드 집합은 §1.13 그대로.
"""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DEV_UPDATE = REPO / "scripts" / "windows" / "dev_update.bat"


def test_dev_update_runs_db_migrate_before_doctor_in_step_4():
    raw = DEV_UPDATE.read_bytes()
    text = raw.decode("ascii")
    assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
    lines = text.splitlines()
    step4 = next(i for i, ln in enumerate(lines) if ln.startswith("echo [4/4]"))
    adm = next(i for i, ln in enumerate(lines) if "token new" in ln and "--admin" in ln)
    mig = next(i for i, ln in enumerate(lines) if 'matobserver.exe" db migrate' in ln)
    doc = next(i for i, ln in enumerate(lines) if 'matobserver.exe" doctor' in ln)
    assert step4 < adm < mig < doc
    assert '--config "%MATOBSERVER_CONFIG%"' in lines[mig] and "--no-backup" not in lines[mig]  # 백업을 남긴다
    assert lines[mig + 1].strip() == "if errorlevel 1 goto :migratefail"
    label = lines.index(":migratefail")
    assert lines[label + 1] == 'set "MO_RC=34"' and "goto :end" in lines[label + 2:label + 6]
    assert "[5/" not in text
