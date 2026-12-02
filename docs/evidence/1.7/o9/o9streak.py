"""C2: O-9(30% 실패, seed 4, 40평가)의 예산 단계 최장 연속 「곡선 없는 평가」 길이. 메인 체크아웃 시험 도우미 재사용."""
import sys, tempfile
sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim"); sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/unit/engine")
sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests")
import test_engine_paths as T
from matobserver.engine import run_calibration
with tempfile.TemporaryDirectory() as td:
    from pathlib import Path
    td = Path(td)
    svc = T._svc(td)
    spec = T._spec(td, solver=("flaky_beam", {"fail_rate": 0.3, "seed": 4}), n_eval=40)
    res = run_calibration(spec, svc)
    best = cur = 0; seq = []
    for h in svc.evals:
        if h["stage"] in ("diagnostics", "roundtrip", "explicit_check"):
            continue
        nocurve = all(v == "error" for v in h["run_status"].values())
        seq.append(int(nocurve))
        cur = cur + 1 if nocurve else 0
        best = max(best, cur)
    print("cases/eval", len(svc.evals[0]["run_status"]), "evals", len(seq), "failed", sum(seq), "max_streak", best, "".join(map(str, seq)))
