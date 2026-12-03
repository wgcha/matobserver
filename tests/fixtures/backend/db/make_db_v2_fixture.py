"""1.7(패키지 0.7.0, DB user_version 2) 코드로 실제 JobStore DB 를 만들어 픽스처로 저장한다 (B-44 DB 마이그레이션 시험용).

이 스크립트는 **0.7.0 코드**로 실행해야 한다(현재 코드로 돌리면 user_version 3 DB 가 만들어져 픽스처가 아니다):

    git worktree add --detach <임시 폴더> <1.7 커밋 또는 v0.7.0 태그>
    PYTHONPATH=<임시 폴더>/src python tests/fixtures/backend/db/make_db_v2_fixture.py <임시 폴더>

만드는 것(실제 API·워커·artifact 서비스 경로를 그대로 탄다 — 대역은 엔진·레시피 검증기·MatNexus 뿐):
* 레시피 등록·검증 통과(레시피 표·검증 artifact), 성공 잡 1건(history 3행, artifact `history`·`card_lsdyna`·`card_blocks_json`·
  `result_json`, 멱등 키), 실패 잡 1건(엔진 실패 코드), 대기 잡 1건(큐 행), 워커 하트비트.
* 출력: `jobstore_v2.sqlite`(VACUUM) 와 `work/<job_id>/artifacts/*`(성공 잡 artifact 파일). DB 안의 임시 절대 경로는 없어야 한다
  (스크립트가 확인한다 — 공개 저장소).
"""

from __future__ import annotations

import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

OUT = Path(__file__).resolve().parent


def main(checkout: Path) -> None:
    sys.path.insert(0, str(checkout / "tests" / "fixtures" / "backend"))
    import be_support as B  # 0.7.0 의 Backend 시험 도구
    from matobserver import __version__
    from matobserver.core.errors import EngineFailure
    from matobserver.jobs import db as jdb

    assert jdb.SCHEMA_VERSION == 2, f"0.7.0 코드(DB user_version 2)로 실행하세요 — 지금 {jdb.SCHEMA_VERSION} ({__version__})"

    def engine_ok(spec, services):
        services.progress("preprocess")
        services.progress("elastic", stage_iter=0, max_evaluations=spec.budget["max_evaluations"])
        for i in range(3):
            services.record_eval({"eval_index": i, "stage": "elastic" if i < 2 else "plastic", "theta": {"body.E": 7.0e10 + i},
                                  "J": 1.0 / (i + 1), "status": "ok", "wall_time_s": 0.1, "is_best": i == 2})
        art = services.workdir("artifacts")
        (art / "history.csv").write_text("eval_index,J\n0,1.0\n1,0.5\n2,0.33\n", encoding="utf-8", newline="\n")
        (art / "body_mat024.k").write_text("*KEYWORD\n*MAT_PIECEWISE_LINEAR_PLASTICITY\n$ 1.7 single card\n*END\n",
                                            encoding="utf-8", newline="\n")
        (art / "body_card_blocks.json").write_text('{"elastic": {"youngs_modulus": 7.0e10}}\n', encoding="utf-8", newline="\n")
        ids = [services.add_artifact(art / "history.csv", "history"),
               services.add_artifact(art / "body_mat024.k", "card_lsdyna", slot="body"),
               services.add_artifact(art / "body_card_blocks.json", "card_blocks_json", slot="body")]
        res = B.fake_result()
        res["artifacts"] = ids
        return res

    def engine_fail(spec, services):
        raise EngineFailure("BUDGET_EXHAUSTED_NO_VALID", "유효 평가 없음")

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        e = B.build_env(root, hooks=B.make_hooks(run=engine_ok))
        try:
            e.activate_recipe()
            ok = e.post_job(B.calibration_body(name="1.7 성공 잡"), headers={"Idempotency-Key": "fixture-key-1"})
            assert ok.status_code == 201, ok.text
            e.worker().run_once()
            bad = e.post_job(B.calibration_body(name="1.7 실패 잡"))
            e.worker(B.make_hooks(run=engine_fail)).run_once()
            queued = e.post_job(B.calibration_body(name="1.7 대기 잡"))
            assert bad.status_code == 201 and queued.status_code == 201
            with e.ctx.db.tx() as c:
                c.execute("INSERT OR REPLACE INTO worker_heartbeat (id, ts, pid, job_id) VALUES (1, 1764720000.0, 4242, NULL)")
            job_id = ok.json()["job_id"]
        finally:
            e.client.close()
            B.unlock_tree(root / "data" / "recipes")
        db = root / "data" / "jobs.sqlite"
        c = sqlite3.connect(db)
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        c.execute("PRAGMA journal_mode=DELETE")
        c.execute("VACUUM")
        assert c.execute("PRAGMA user_version").fetchone()[0] == 2
        dump = "\n".join(c.iterdump())
        c.close()
        for bad_text in (str(root), td, "/tmp", "\\\\"):
            assert bad_text not in dump, f"DB 에 절대 경로가 남았습니다: {bad_text!r}"
        shutil.copyfile(db, OUT / "jobstore_v2.sqlite")
        dst = OUT / "work" / job_id / "artifacts"
        if (OUT / "work").exists():
            shutil.rmtree(OUT / "work")
        shutil.copytree(root / "data" / "work" / job_id / "artifacts", dst)
        print(f"0.7.0 ({__version__}) DB -> {OUT / 'jobstore_v2.sqlite'}, artifacts -> {dst}")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
