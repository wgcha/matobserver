"""B-44 (1.8) DB 마이그레이션 user_version 2 -> 3 (`artifacts.modulus_kind`, deploy.md §3.6).

픽스처 `tests/fixtures/backend/db/jobstore_v2.sqlite` 는 1.7 코드(0.7.0, user_version 2)로 실제 API·워커·artifact 경로를 돌려 만든
DB 파일이다(`make_db_v2_fixture.py`). 시험은 늘 그 **복사본**으로 한다(픽스처 불변).

* 데이터 손실 없음: 모든 표의 모든 행이 마이그레이션 전후 같고(artifacts 는 기존 열 값이 같고 새 열은 NULL), integrity ok.
* 백업(`.bak-v2`)은 원본과 같은 내용, 실패 단계는 롤백(B-17 방식), 다시 실행하면 변경 없음.
* 0.7.x 로 되돌리기(rollback.bat, deploy.md §1.12·§3.6): 0.7.0 의 `jobs/db.py` 는 지금 파일에서 SCHEMA_VERSION·MIGRATIONS[3] 만
  빠진 것이라(같은 SCHEMA) 그 두 값을 0.7.0 값으로 바꿔 0.7.0 코드를 흉내 낸다 — v3 DB 는 0.7.0 이 열지 못하고(SchemaTooNew,
  CLI 종료 코드 2 → rollback.ps1 이 업데이트 직전 백업 DB 복원), 복원한 백업은 0.7.0 이 그대로 연다.
* 마이그레이션한 DB 로 0.8.0 API 를 띄우면 기존 잡 결과·artifact 다운로드·history 가 그대로, artifact 행 `modulus_kind` NULL.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from be_support import build_env
from matobserver.jobs import db as jdb
from matobserver.ops import doctor as D

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "backend" / "db"
FIX_DB = FIX / "jobstore_v2.sqlite"
V2_HEARTBEAT = jdb.MIGRATIONS[2]


def rows(path: Path) -> dict[str, list[tuple]]:
    """표마다 모든 행(정렬). artifacts 는 1.7 열만(새 열 제외)."""
    c = sqlite3.connect(path)
    try:
        out: dict[str, list[tuple]] = {}
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            cols = [r[1] for r in c.execute(f'PRAGMA table_info("{t}")') if r[1] != "modulus_kind"]
            q = ", ".join(f'"{x}"' for x in cols)
            out[t] = sorted(c.execute(f'SELECT {q} FROM "{t}"').fetchall(), key=repr)
        return out
    finally:
        c.close()


def columns(path: Path, table: str) -> list[tuple]:
    c = sqlite3.connect(path)
    try:
        return [tuple(r[1:]) for r in c.execute(f'PRAGMA table_info("{table}")')]
    finally:
        c.close()


def uv(path: Path) -> int:
    c = sqlite3.connect(path)
    try:
        return int(c.execute("PRAGMA user_version").fetchone()[0])
    finally:
        c.close()


@pytest.fixture
def v2db(tmp_path: Path) -> Path:
    p = tmp_path / "data" / "jobs.sqlite"
    p.parent.mkdir(parents=True)
    shutil.copyfile(FIX_DB, p)
    return p


def emulate_070(monkeypatch: pytest.MonkeyPatch) -> None:
    """0.7.0 `jobs/db.py` = SCHEMA_VERSION 2, MIGRATIONS {2: 하트비트} (나머지 코드는 같다)."""
    monkeypatch.setattr(jdb, "SCHEMA_VERSION", 2)
    monkeypatch.setattr(jdb, "MIGRATIONS", {2: V2_HEARTBEAT})


def test_fixture_is_a_real_v2_db():
    assert uv(FIX_DB) == 2
    assert "modulus_kind" not in [c[0] for c in columns(FIX_DB, "artifacts")]
    r = rows(FIX_DB)
    assert len(r["jobs"]) == 3 and len(r["artifacts"]) == 4 and len(r["history"]) == 3 and r["worker_heartbeat"]
    assert {a[8] for a in r["artifacts"]} >= {"card_lsdyna", "card_blocks_json", "history", "result_json"}


def test_v2_db_needs_migration_and_doctor_says_so(v2db: Path, tmp_path: Path):
    with pytest.raises(jdb.SchemaOutdated):
        jdb.Database(v2db)
    from be_support import make_config

    cfg = make_config(tmp_path)  # jobstore.sqlite_path = tmp/data/jobs.sqlite (= v2db)
    r = D.d06(cfg)
    assert r.status == D.WARN and "마이그레이션 필요" in r.detail and r.data == {"user_version": 2, "expected": 3}


def test_migrate_v2_to_v3_keeps_every_row_and_adds_null_modulus_kind(v2db: Path):
    before = rows(v2db)
    res = jdb.migrate(v2db)
    assert (res.from_version, res.to_version) == (2, 3) and jdb.SCHEMA_VERSION == 3
    assert uv(v2db) == 3
    assert rows(v2db) == before  # 모든 표·모든 행 그대로 (artifacts 는 1.7 열)
    c = sqlite3.connect(v2db)
    try:
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert c.execute("SELECT COUNT(*), COUNT(modulus_kind) FROM artifacts").fetchone() == (4, 0)  # 기존 행 NULL = 단일 카드
    finally:
        c.close()
    # 새 DB 와 마이그레이션한 DB 의 표 모양이 같다
    fresh = v2db.with_name("fresh.sqlite")
    jdb.migrate(fresh)
    c1, c2 = sqlite3.connect(v2db), sqlite3.connect(fresh)
    try:
        names = [r[0] for r in c2.execute("SELECT name FROM sqlite_master WHERE type IN ('table','index') ORDER BY name")]
        assert names == [r[0] for r in c1.execute("SELECT name FROM sqlite_master WHERE type IN ('table','index') ORDER BY name")]
    finally:
        c1.close()
        c2.close()
    for t in names:
        if not t.startswith(("sqlite_", "ix_")):
            assert columns(v2db, t) == columns(fresh, t), t
    assert columns(fresh, "artifacts")[-1] == ("modulus_kind", "TEXT", 0, None, 0)
    # 다시 실행하면 변경 없음
    again = jdb.migrate(v2db)
    assert (again.from_version, again.to_version, again.backup) == (3, 3, None)
    jdb.Database(v2db)


def test_backup_is_the_untouched_v2_db(v2db: Path):
    before = rows(v2db)
    res = jdb.migrate(v2db)
    assert res.backup is not None and res.backup.name == "jobs.sqlite.bak-v2"
    assert uv(res.backup) == 2 and rows(res.backup) == before
    assert columns(res.backup, "artifacts") == columns(FIX_DB, "artifacts")


def test_failed_step_3_rolls_back_to_v2(v2db: Path, monkeypatch: pytest.MonkeyPatch):
    before = rows(v2db)
    monkeypatch.setattr(jdb, "MIGRATIONS", {**jdb.MIGRATIONS, 3: "ALTER TABLE artifacts ADD COLUMN modulus_kind TEXT; "
                                                                "INSERT INTO no_such_table VALUES (1)"})
    with pytest.raises(sqlite3.Error):
        jdb.migrate(v2db)
    assert uv(v2db) == 2 and rows(v2db) == before
    assert "modulus_kind" not in [c[0] for c in columns(v2db, "artifacts")]
    monkeypatch.undo()
    assert jdb.migrate(v2db).to_version == 3 and rows(v2db) == before


def test_rollback_to_070_restores_pre_update_backup(v2db: Path, monkeypatch: pytest.MonkeyPatch):
    """deploy.md §3.6: 0.7.x 로 되돌릴 때는 v3 DB 를 열 수 없으므로 rollback.bat 이 업데이트 직전 백업 DB 를 복원한다."""
    before = rows(v2db)
    pre_update = v2db.with_name("pre_update_backup.sqlite")
    shutil.copyfile(v2db, pre_update)  # update.ps1 New-StateBackup 와 같은 파일 복사 백업
    jdb.migrate(v2db, backup=False)  # update.ps1: 백업 뒤 db migrate --no-backup
    # 0.8.0 으로 잡 하나를 더 돌린 셈 — v3 전용 값이 들어간 행
    c = sqlite3.connect(v2db)
    c.execute("UPDATE artifacts SET modulus_kind='flexural' WHERE kind='card_lsdyna'")
    c.commit()
    c.close()
    emulate_070(monkeypatch)
    with pytest.raises(jdb.SchemaTooNew):  # CLI 종료 코드 2 -> rollback.ps1 이 업데이트 직전 백업으로 복원
        jdb.migrate(v2db, backup=False)
    with pytest.raises(jdb.SchemaTooNew):
        jdb.Database(v2db)
    shutil.copyfile(pre_update, v2db)  # Restore-DbFromBackup
    r = jdb.migrate(v2db, backup=False)
    assert (r.from_version, r.to_version) == (2, 2)
    jdb.Database(v2db)  # 0.7.0 이 연다
    assert rows(v2db) == before


@pytest.fixture
def ops(tmp_path: Path):
    from ops_support import Ops

    o = Ops(tmp_path)
    yield o
    o.close()


def test_cli_db_migrate_on_v2_copy(ops):
    db = ops.cfg().path("jobstore.sqlite_path")
    db.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(FIX_DB, db)
    code, out, _ = ops.cli("db", "migrate", "--json")
    rep = json.loads(out)
    assert code == 0 and rep["from_version"] == 2 and rep["to_version"] == 3 and rep["backup"].endswith(".bak-v2")
    assert D.d06(ops.cfg()).status == D.OK


def test_api_on_migrated_db_serves_17_jobs_and_artifacts(v2db: Path, tmp_path: Path):
    jdb.migrate(v2db)
    shutil.copytree(FIX / "work", tmp_path / "data" / "work")
    e = build_env(tmp_path)  # jobstore.sqlite_path·paths.work_dir = 위 복사본
    try:
        c = sqlite3.connect(v2db)
        ok_job = c.execute("SELECT job_id FROM jobs WHERE status='succeeded'").fetchone()[0]
        arts = c.execute("SELECT artifact_id, kind, filename, sha256, modulus_kind FROM artifacts WHERE owner_id=?", (ok_job,)).fetchall()
        c.close()
        assert {a[1] for a in arts} == {"history", "card_lsdyna", "card_blocks_json", "result_json"}
        assert all(a[4] is None for a in arts)
        res = e.get(f"/v1/calibrations/{ok_job}/result")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "succeeded" and len(body["artifacts"]) == 4  # 저장된 1.7 결과 그대로(재작성하지 않음)
        for aid, kind, fname, sha, _ in arts:
            d = e.get(f"/v1/artifacts/{aid}")
            assert d.status_code == 200, kind
            assert d.headers["etag"] == f'"sha256:{sha}"' and fname in d.headers["content-disposition"]
            assert d.content == (FIX / "work" / ok_job / "artifacts" / fname).read_bytes()
        assert e.ctx.artifacts.get(arts[0][0]).ref()["modulus_kind"] is None
        hist = e.get(f"/v1/calibrations/{ok_job}/history").json()
        assert hist["total"] == 3
        listed = e.get("/v1/calibrations").json()
        assert listed["total"] == 3
    finally:
        e.client.close()
