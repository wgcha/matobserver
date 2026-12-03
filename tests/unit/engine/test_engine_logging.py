"""엔진 로그(M5·묶음 B): 로그가 수치 결과를 바꾸지 않음 + 단계·평가·실패 로그 내용 + 잡 폴더 engine.log + 경로 가림."""

from __future__ import annotations

import json
import logging
import math
import re
from pathlib import Path

import pytest

import mo_optim_doubles as D
from matobserver.core import errors as E
from matobserver.core.config import Config
from matobserver.core.errors import EngineFailure
from matobserver.engine import run as RUN
from matobserver.engine import run_calibration
from matobserver.engine.evaluate import log_text

W, H, L, E_TRUE = 0.010, 0.004, 0.064, 2.3e9
TIME_KEYS = {"created_at", "finished_at", "started_at", "wall_time_s", "elapsed_s"}
LOGGER = "matobserver.engine"


def _spec(tmp: Path, *, solver=("surrogate_beam", {}), n_eval=30):
    runs = []
    for i in range(2):
        x, F = D.synthetic_curve({"body": (E_TRUE, D.swift_table(1e8, 0.02, 0.2))}, width=W, thickness=H, span=L,
                                 d_max=0.008, compliance=1.8e-7, noise=0.003, seed=i + 1)
        runs.append(D.make_run(f"r{i}", x, F, width=W * (1 + 0.002 * i), thickness=H, span=L, test_speed=3.3e-5))
    t = D.make_test("t1", runs, D.make_manifest(), {"kind": "box", "dimensions": {"total_length": 0.08}}, store_dir=tmp)
    return D.make_spec([t], [{"slot": "body", "role": "identify", "material_model": "mat024_coeff",
                              "reference": D.reference()}],
                       optimizer=("bo", {}), solver=solver, max_evaluations=n_eval, seed=20261108)


def _svc(tmp: Path, sub: str, cfg=None):
    # (1.8) 1.7 단계 구조(elastic 단계)의 로그를 본다 — femu(1.7 재현 키 9번) 고정
    return D.FakeServices(tmp / sub, D.make_registry(D.double_entries()),
                          Config({"engine.elastic_method": "femu", **dict(cfg or {})}))


# (1.7) 1.6 규칙 키(deploy.md §3.5 중 이 엔진 경로에 닿는 것 — 굽힘은 출력 간격이 같고 정렬 가드는 폴리머 곡선에서 발동 안 함)
RULES_16 = {"engine.selection_objective": "j_plus_reg", "engine.stages.joint.min_iterations": 0,
            "engine.stages.plastic.two_phase.enabled": False, "alignment.output_rule": "grid_min",
            "engine.abort_consecutive_failures": 0}
_CORE = ("reason", "evaluations", "best_eval_index", "accepted")


def _strip(obj):
    if isinstance(obj, dict):
        return {k: _strip(v) for k, v in obj.items() if k not in TIME_KEYS}
    if isinstance(obj, list):
        return [_strip(v) for v in obj]
    return obj


def _dump(obj) -> str:
    return json.dumps(_strip(obj), sort_keys=True, default=str)


@pytest.fixture
def engine_level():
    """시험 동안만 엔진 로거 레벨을 바꾼다(setLevel — 레벨 캐시까지 갱신) → 끝나면 복원."""
    lg = logging.getLogger(LOGGER)
    prev = lg.level
    yield lg.setLevel
    lg.setLevel(prev)


def _msgs(caplog, level=None):
    return [r.getMessage() for r in caplog.records if r.name == LOGGER and (level is None or r.levelno == level)]


def test_logging_does_not_change_results(tmp_path, caplog):
    """로그 꺼짐(전부 차단) vs DEBUG까지 켬: 결과 JSON·평가 이력(θ, J, 상태)이 시간 필드만 빼고 완전히 같다."""
    solver = ("flaky_beam", {"fail_rate": 0.3, "seed": 4})  # 실패·벌점 경로의 로그도 포함
    logging.disable(logging.CRITICAL)
    try:
        s_off = _svc(tmp_path, "off")
        r_off = run_calibration(_spec(tmp_path, solver=solver, n_eval=40), s_off)
    finally:
        logging.disable(logging.NOTSET)
    assert not (s_off.workdir() / RUN.JOB_LOG_NAME).exists()
    with caplog.at_level(logging.DEBUG, logger=LOGGER):
        s_on = _svc(tmp_path, "on")
        r_on = run_calibration(_spec(tmp_path, solver=solver, n_eval=40), s_on)
    assert _msgs(caplog)  # 실제로 로그가 나온 실행과 비교했다
    assert _dump(r_on) == _dump(r_off)
    assert _dump(s_on.evals) == _dump(s_off.evals)
    assert [p[0] for p in s_on.progress_log] == [p[0] for p in s_off.progress_log]


def test_stage_and_eval_log_content(tmp_path, caplog):
    svc = _svc(tmp_path, "a")
    with caplog.at_level(logging.INFO, logger=LOGGER):
        run_calibration(_spec(tmp_path), svc)
    msgs = _msgs(caplog)
    assert all(m.startswith("job=") for m in msgs)
    assert sum("calibration start:" in m for m in msgs) == 1 and "calibration end: ok" in msgs[-1]
    start = next(m for m in msgs if "calibration start:" in m)
    assert "solver=surrogate_beam/" in start and "stages=[elastic,plastic]" in start and "max_evaluations=30" in start
    # 단계 시작·종료가 짝을 이루고, 종료 줄에 사유·평가 수가 있다
    for st in ("elastic", "plastic", "diagnostics"):
        assert sum(f"stage {st} start:" in m for m in msgs) == 1, st
        assert sum(f"stage {st} end:" in m for m in msgs) == 1, st
    stage_evals = {}
    for m in msgs:
        mt = re.search(r"stage (\w+) end: reason=(\w+) opt_stop=(\w+) evals=(\d+) failed=(\d+) best_eval=(\d+) "
                       r"best_J=(\S+)", m)
        if mt:
            stage_evals[mt.group(1)] = int(mt.group(4))
            # 최적화기가 멈췄으면 그 내부 사유(예산·정체와 겹쳐 reason 이 엔진 사유여도), 멈추지 않았으면 none
            assert (mt.group(3) in ("converged", "max_iter", "frozen") if mt.group(2) == "converged"
                    else mt.group(3) in ("none", "converged", "max_iter", "frozen")), m
    hist_stages = [h["stage"] for h in svc.evals]
    for st, n in stage_evals.items():
        assert n == hist_stages.count(st)
    assert {"elastic", "plastic"} <= set(stage_evals)
    # 평가마다 1줄: 번호·단계·J·J_data·J_reg·솔버 시간·케이스 상태·θ — history와 같은 값
    ev = [m for m in msgs if re.search(r"eval \d{5} stage=", m)]
    assert len(ev) == len(svc.evals)
    for m, h in zip(ev, svc.evals):
        mt = re.search(r"eval (\d{5}) stage=(\w+) J=(\S+) J_data=(\S+) J_reg=(\S+) status=(\w+) valid=(\d) best=(\d) "
                       r"fallback=(\d) solver_s=(\S+) wall_s=(\S+) cases=\[(.*?)\] theta=\{(.*)\}$", m)
        assert mt, m
        assert int(mt.group(1)) == h["eval_index"] and mt.group(2) == h["stage"]
        assert float(mt.group(4)) == pytest.approx(h["J"], rel=1e-6)
        assert float(mt.group(3)) == pytest.approx(float(mt.group(4)) + float(mt.group(5)), rel=1e-5)
        assert mt.group(6) == h["status"] and int(mt.group(8)) == int(h["is_best"])
        assert "t1/t1-c1:normal:" in mt.group(12)
        th = dict(kv.split("=") for kv in mt.group(13).split())
        assert set(th) == set(h["theta"])
        for k, v in h["theta"].items():
            assert float(th[k]) == pytest.approx(v, rel=1e-5)
    assert not _msgs(caplog, logging.ERROR)


def _stage_ends(caplog) -> dict[str, tuple[str, str]]:
    ends = {}
    for m in _msgs(caplog):
        mt = re.search(r"stage (\w+) end: reason=(\w+) opt_stop=(\w+) evals=", m)
        if mt:
            ends[mt.group(1)] = (mt.group(2), mt.group(3))
    return ends


def test_stage_end_logs_optimizer_stop_reason(tmp_path, caplog):
    """`stage end` 줄(계약 1.7 로그 키): `reason=` 단계 종료 사유(결과 JSON per_stage.reason 과 같은 값), `opt_stop=` 최적화기
    내부 종료 사유 — 최적화기가 스스로 멈췄으면 그 사유(lsq: converged·max_iter·frozen), 멈추지 않았으면 none."""
    import dataclasses

    spec = dataclasses.replace(_spec(tmp_path, n_eval=60), elastic_optimizer=("lsq", {"max_iter": 2}))
    svc = _svc(tmp_path, "a")
    with caplog.at_level(logging.INFO, logger=LOGGER):
        res = run_calibration(spec, svc)
    ends = _stage_ends(caplog)
    assert ends["elastic"] == ("converged", "max_iter"), ends  # max_iter 2 → lsq 스스로 끝냄, 엔진 사유는 converged
    for st, (reason, stop) in ends.items():
        assert stop in ("converged", "max_iter", "frozen") if reason == "converged" else stop != "-", (st, ends)
    assert ("budget", "none") in ends.values(), ends  # 엔진이 끝낸 단계(최적화기는 멈추지 않음)도 하나 이상 확인
    per = res["metadata"]["termination"]["per_stage"]
    assert per["elastic"]["reason"] == "converged" and "opt_stop" not in per["elastic"]
    assert {st: per[st]["reason"] for st in ends} == {st: r for st, (r, _) in ends.items()}


def test_optimizer_stop_on_last_budget_evaluation_keeps_budget_reason(tmp_path, caplog):
    """겹침: 예산 17 → 탄성 상한 ceil(0.3·17) = 6, 탄성 lsq 가 바로 6번째 평가에서 converged. 결과 per_stage.reason 은 main
    (07dede4)·계약 1.7과 같이 엔진 사유 budget, 로그는 `reason=budget opt_stop=converged`(lsq 사유는 로그에만)."""
    import dataclasses

    spec = dataclasses.replace(_spec(tmp_path, n_eval=60), elastic_optimizer=("lsq", {}))
    with caplog.at_level(logging.INFO, logger=LOGGER):
        res = run_calibration(spec, _svc(tmp_path, "free"))
    assert _stage_ends(caplog)["elastic"] == ("converged", "converged")
    assert res["metadata"]["termination"]["per_stage"]["elastic"]["evaluations"] == 6  # 예산이 넉넉할 때 lsq 평가 수
    caplog.clear()
    spec = dataclasses.replace(_spec(tmp_path, n_eval=17), elastic_optimizer=("lsq", {}))
    with caplog.at_level(logging.INFO, logger=LOGGER):
        res = run_calibration(spec, _svc(tmp_path, "tight", RULES_16))
    term = res["metadata"]["termination"]
    # main(07dede4, lsq 1.0.0)으로 같은 요청을 돌린 termination(wall_time_s 빼고 e_by_stage 까지 같음) — (1.7) 1.6 규칙 키로
    # 되돌리면 1.6 값 그대로(1.7 추가 필드는 _CORE 밖)
    assert {st: {k: v[k] for k in _CORE if k in v} for st, v in term["per_stage"].items()} == {
        "elastic": {"reason": "budget", "evaluations": 6, "best_eval_index": 2},
        "plastic": {"reason": "budget", "evaluations": 7, "best_eval_index": 6},
        "joint": {"reason": "budget", "evaluations": 4, "best_eval_index": 13, "accepted": True}}
    assert (term["reason"], term["evaluations"], term["evaluations_failed"], term["final_stage"]) == ("budget", 17, 0, "joint")
    ends = _stage_ends(caplog)
    assert ends["elastic"] == ("budget", "converged")
    assert {st: r for st, (r, _) in ends.items()} == {st: v["reason"] for st, v in term["per_stage"].items()}
    # (1.7) 겹침의 reason_detail = 최적화기 StopSignal.detail(로그 opt_stop 과 같은 판정), 엔진이 끝낸 단계는 reason
    per = term["per_stage"]
    assert per["elastic"]["reason_detail"] in ("small_steps", "radius_collapsed", "zero_gradient", "all_at_bounds",
                                               "no_trial_point", "zero_objective", "no_variables")
    for st in ("plastic", "joint"):
        assert (per[st]["reason_detail"] == per[st]["reason"]) == (ends[st][1] == "none"), (st, per[st], ends)
    # (1.7) 기본 설정: joint 예약 하한 max(ceil(0.2·17), 3·(d_j + 1) = 15) → plastic 시작 시 클램프(P_min = d_p + 1 = 4):
    # 남은 11 − 15 = −4 < 4 → 예약 15 − 8 = 7(R_base 4 위), plastic 상한 4 (testspec.md §8.2)
    res17 = run_calibration(spec, _svc(tmp_path, "tight17"))
    t17 = res17["metadata"]["termination"]
    assert (t17["per_stage"]["plastic"]["evaluations"], t17["per_stage"]["joint"]["reserved_evaluations"],
            t17["per_stage"]["joint"]["evaluations"]) == (4, 7, 7)
    assert t17["budget_recommended"] == 3 * ((1 + 1) + (3 + 1) + (4 + 1)) and t17["evaluations"] == 17
    bw = [w for w in res17["metadata"]["warnings"] if w["code"] == E.BUDGET_BELOW_RECOMMENDED]
    assert len(bw) == 1 and bw[0]["context"] == {"max_evaluations": 17, "recommended": 33, "d_elastic": 1,
                                                 "d_plastic": 3, "d_joint": 4}


class _StubOpt:
    """`stop_after`번째 tell 뒤 정지를 알리는 최적화기 대역(run_stage 판정 순서 시험용)."""

    def __init__(self, stop_after: int) -> None:
        self.k, self.n = stop_after, 0

    def setup(self, space, seed, initial_points):
        pass

    def ask(self, n=1):
        return [{"x": 0.5}]

    def tell(self, thetas, outcomes):
        self.n += 1

    def suggest_stop(self):
        from matobserver.core.types import StopSignal

        return StopSignal(stop=self.n >= self.k, reason="converged" if self.n >= self.k else "none")

    def stop_detail(self):
        return "frozen" if self.n >= self.k else "none"


@pytest.mark.parametrize("stop_after, cap, expect", [
    (4, 4, ("budget", "frozen", 4)),  # 최적화기 정지 = 예산 소진 평가 → 사유는 budget(1.6), 로그 opt_stop 은 최적화기 사유
    (11, 100, ("stagnation", "frozen", 11)),  # 최적화기 정지 = 정체 판정 평가(창 5·(1+1) = 10, 11번째) → stagnation
    (10, 4, ("budget", "none", 4)),
    (100, 100, ("stagnation", "none", 11)),
    (3, 100, ("converged", "frozen", 3)),
])
def test_run_stage_reason_order_and_opt_stop(caplog, stop_after, cap, expect):
    """run_stage 판정 순서는 1.6 그대로(예산 → 시간 → 최적화기 정지, 정체는 평가 직후). opt_stop 은 최적화기가 멈췄으면
    그 사유(겹침 포함), 아니면 none."""
    import time
    from types import SimpleNamespace

    from matobserver.core.types import EvalOutcome, ParamSpace, ParamSpec

    opt = _StubOpt(stop_after)
    reg = SimpleNamespace(resolve_name=lambda t, n: n, enabled_entry=lambda t, n: SimpleNamespace(version="0"),
                          create=lambda t, n, o: opt)
    svc = SimpleNamespace(config=Config({}), registry=reg, progress=lambda *a, **k: None)
    counter = iter(range(10_000))

    def evaluate(theta, stage, elastic_only):  # J 일정 → 창 뒤 정체
        return SimpleNamespace(eval_index=next(counter), J=1.0, objective=1.0, valid=True, failed=False,
                               outcome=lambda: EvalOutcome(1.0, False, {}))

    ev = SimpleNamespace(evaluate=evaluate, finish=lambda rec, is_best: None, log_tag="", prep=SimpleNamespace(has_plastic=False))
    space = ParamSpace((ParamSpec("x", "1", 0.0, 1.0, 0.5, "linear", "elastic"),))
    with caplog.at_level(logging.INFO, logger=LOGGER):
        sr = RUN.run_stage("elastic", space, ("stub", {}), {"x": 0.5}, cap, ev, svc, SimpleNamespace(seed=0),
                           time.monotonic(), 3600.0, False, 0, cap)
    assert (sr.reason, _stage_ends(caplog)["elastic"][1], sr.evaluations) == expect


def test_failed_evaluations_are_logged_with_state(tmp_path, caplog):
    svc = _svc(tmp_path, "a")
    with caplog.at_level(logging.INFO, logger=LOGGER):
        run_calibration(_spec(tmp_path, solver=("flaky_beam", {"fail_rate": 0.3, "seed": 4}), n_eval=40), svc)
    warn = _msgs(caplog, logging.WARNING)
    n_failed = sum("error" in h["run_status"].values() for h in svc.evals)
    assert n_failed > 0
    case_lines = [m for m in warn if re.search(r"eval \d{5} case t1/t1-c1: state=error ", m)]
    assert len(case_lines) == n_failed and all("end='E r r o r'" in m for m in case_lines)
    eval_lines = [m for m in warn if "status=failed" in m]
    assert len(eval_lines) == n_failed and all("t1/t1-c1:error:" in m for m in eval_lines)
    assert all(r.levelno == logging.WARNING for r in caplog.records
               if "status=failed" in r.getMessage() or "status=penalized" in r.getMessage())


def test_engine_failure_is_logged_with_code(tmp_path, caplog):
    svc = _svc(tmp_path, "a")
    with caplog.at_level(logging.INFO, logger=LOGGER):
        with pytest.raises(EngineFailure) as ei:
            run_calibration(_spec(tmp_path, solver=("flaky_beam", {"fail_rate": 1.0})), svc)
    assert ei.value.code == E.ALL_INITIAL_RUNS_FAILED
    errs = _msgs(caplog, logging.ERROR)
    assert any(f"stage elastic abort: {E.ALL_INITIAL_RUNS_FAILED}" in m for m in errs)
    assert f"calibration end: failed code={E.ALL_INITIAL_RUNS_FAILED}" in errs[-1]


def test_job_log_file_written_and_handler_released(tmp_path, caplog):
    """잡 작업 폴더 engine.log(worker_error.log와 같은 폴더)에 같은 줄이 남고, 실행 뒤 핸들러가 남지 않는다. 경로 미노출."""
    lg = logging.getLogger(LOGGER)
    before = list(lg.handlers)
    svc = _svc(tmp_path, "a")
    with caplog.at_level(logging.INFO, logger=LOGGER):
        run_calibration(_spec(tmp_path, n_eval=12), svc)
        with pytest.raises(EngineFailure):
            run_calibration(_spec(tmp_path, solver=("flaky_beam", {"fail_rate": 1.0})), _svc(tmp_path, "b"))
    assert lg.handlers == before
    text = (svc.workdir() / RUN.JOB_LOG_NAME).read_text(encoding="utf-8")
    lines = text.splitlines()
    assert "calibration start:" in lines[0] and "calibration end: ok" in lines[-1]
    assert sum(bool(re.search(r"eval \d{5} stage=", ln)) for ln in lines) == len(svc.evals)
    assert "calibration end: failed" in (tmp_path / "b" / "cal_TEST" / RUN.JOB_LOG_NAME).read_text(encoding="utf-8")
    for m in [text, *_msgs(caplog)]:
        assert str(tmp_path) not in m


@pytest.mark.parametrize("raw, kept, gone", [
    (r"FileNotFoundError(2, 'No such file', 'C:\\LSDYNA\\program\\ls-dyna_smp.exe')", "FileNotFoundError", "LSDYNA"),
    ("open /data/mo/work/j1/evals/00001/t1-c1/main.k failed", "failed", "/data/mo"),
    (r"license \\licsrv01\share\server.lic", "license", "licsrv01"),
    ("see D:/work/a.k", "see", "work"),
])
def test_log_text_hides_absolute_paths(raw, kept, gone):
    out = log_text(raw)
    assert kept in out and gone not in out and "<path>" in out


@pytest.mark.parametrize("raw, expect", [
    # 따옴표로 싼 경로(공백 포함): 따옴표 안 전체
    (r"FileNotFoundError(2, 'No such file', 'C:\\Program Files\\LSTC\\ls-dyna smp.exe')",
     "FileNotFoundError(2, 'No such file', '<path>')"),
    ('open "/data/my work/run 1" failed', 'open "<path>" failed'),
    (r"PermissionError(13, 'denied', '\\\\licsrv01\\share name\\server one.lic')", "PermissionError(13, 'denied', '<path>')"),
    # 따옴표 없는 경로(공백 포함): 구분자·확장자가 이어지는 끝까지
    (r"cannot open C:\Program Files (x86)\LSTC\ls dyna\main file.k failed badly", "cannot open <path> failed badly"),
    (r"license \\licsrv01\share name\server one.lic missing", "license <path> missing"),
    ("see D:/work dir/a b.k now", "see <path> now"),
    ("open /data/my work/j 1/main.k failed at 3.2 N/mm", "open <path> failed at 3.2 N/mm"),
    (r"C:\my dir\my big file.k: No such file", "<path>: No such file"),
    (r"copy C:\a b\c.k to /srv/x y/z.k done", "copy <path> to <path> done"),
])
def test_log_text_hides_whole_path_with_spaces(raw, expect):
    assert log_text(raw) == expect


def test_log_text_keeps_non_paths_near_paths():
    """경로가 아닌 글자(케이스 ID·단위·종료 문구)는 남는다."""
    assert log_text("case t1/t1-c1 slope 3.2 N/mm end='E r r o r'") == "case t1/t1-c1 slope 3.2 N/mm end='E r r o r'"
    assert log_text(r"C:\work\a.k not found (code 2)") == "<path> not found (code 2)"


def test_job_log_written_without_logging_setup(tmp_path, engine_level):
    """워커 없이 엔진을 직접 부르는 경로(로거 유효 레벨 WARNING): engine.log에는 INFO 평가 줄까지 남고,
    상위 로거(루트 핸들러)로는 INFO가 새로 나가지 않으며, 엔진 로거의 레벨·propagate·핸들러와 루트 설정은 그대로다."""
    lg, root = logging.getLogger(LOGGER), logging.getLogger()
    engine_level(logging.WARNING)

    class _Collect(logging.Handler):  # 루트에 붙은 레벨 0 핸들러(서버 로그 파일·콘솔 대역)
        def emit(self, record):
            seen.append(record)

    seen: list[logging.LogRecord] = []
    probe = _Collect(level=logging.NOTSET)
    root.addHandler(probe)
    try:
        before = (lg.level, lg.propagate, list(lg.handlers), root.level, list(root.handlers))
        svc = _svc(tmp_path, "a")
        run_calibration(_spec(tmp_path, solver=("flaky_beam", {"fail_rate": 0.3, "seed": 4}), n_eval=20), svc)
        after = (lg.level, lg.propagate, list(lg.handlers), root.level, list(root.handlers))
    finally:
        root.removeHandler(probe)
    assert after == before
    lines = (svc.workdir() / RUN.JOB_LOG_NAME).read_text(encoding="utf-8").splitlines()
    assert "calibration start:" in lines[0] and "calibration end: ok" in lines[-1]
    assert sum(bool(re.search(r"eval \d{5} stage=", ln)) for ln in lines) == len(svc.evals)
    assert any(" INFO " in ln and "status=ok" in ln for ln in lines)
    recs = [r for r in seen if r.name == LOGGER]
    assert recs and all(r.levelno >= logging.WARNING for r in recs)  # 경고(실패 평가)는 그대로 전달, INFO는 파일에만
    assert len(recs) == sum(" WARNING " in ln or " ERROR " in ln for ln in lines)


def test_job_log_level_restored_after_failure(tmp_path, engine_level):
    lg = logging.getLogger(LOGGER)
    engine_level(logging.ERROR)
    with pytest.raises(EngineFailure):
        run_calibration(_spec(tmp_path, solver=("flaky_beam", {"fail_rate": 1.0})), _svc(tmp_path, "b"))
    assert lg.level == logging.ERROR and lg.propagate is True and RUN._level_saved is None and RUN._level_users == 0
    text = (tmp_path / "b" / "cal_TEST" / RUN.JOB_LOG_NAME).read_text(encoding="utf-8")
    assert "calibration start:" in text and "calibration end: failed" in text


def test_log_text_keeps_plain_text_single_line_and_bounded():
    assert log_text("t1/t1-c1 3.2 N/mm at 1e-3 m/s") == "t1/t1-c1 3.2 N/mm at 1e-3 m/s"
    assert log_text("E r r o r  termination\n at   cycle 12") == "E r r o r termination at cycle 12"
    assert len(log_text("x" * 1000)) == 240


# ---------------------------------------------------------------- (I2) 경로 가림 보강·설정 없는 실행의 조용함
@pytest.mark.parametrize("raw, expect", [
    # 슬래시 UNC(//host/share)
    ("open //fs01/share/run/main.k failed", "open <path> failed"),
    ("open //fs01/share name/run 1/main.k failed", "open <path> failed"),
    # 공백 든 긴 파일명·폴더명의 뒷단어(POSIX 2단어 이상, Windows 4단어 이상)
    ("open /data/run/my test file.k failed", "open <path> failed"),
    ("open /data/run/my long test file name here.k failed", "open <path> failed"),
    ("open /data/my long dir name/x.k failed", "open <path> failed"),
    (r"open C:\dir\a b c d e.k failed", "open <path> failed"),
    (r"open C:\dir\my very long file name for the run.k failed", "open <path> failed"),
    (r"open C:\a very long folder name here\x.k failed", "open <path> failed"),
    (r"license \\srv\share\one two three four five.lic missing", "license <path> missing"),
    # 탭·U+3000(전각 공백)·NBSP 뒤
    ("open C:\\work\\run\tdir\\main.k failed", "open <path> failed"),
    ("open C:\\work\\시험\u3000결과\\main.k failed", "open <path> failed"),
    ("open /data/시험\u3000결과/main.k failed", "open <path> failed"),
    ("open /data/run/a b\tc.k failed", "open <path> failed"),
    ("open /data/run/a\u00a0b.k failed", "open <path> failed"),
    # 경로 뒤 경로 아닌 글자는 남는다
    ("open /data/x/a.k at 3.2 N/mm for case t1/t1-c1", "open <path> at 3.2 N/mm for case t1/t1-c1"),
    ("open //fs01/x.k (code 2); case t1/t1-c1", "open <path> (code 2); case t1/t1-c1"),
    ("a // b and c//d", "a // b and c//d"),
])
def test_log_text_hides_unc_forward_long_names_and_unicode_spaces(raw, expect):
    assert log_text(raw) == expect


# ---------------------------------------------------------------- (J) 경로 가림: 꺾쇠·확장자 없는 마지막 요소·두 경로 사이 문구·앞 글자
@pytest.mark.parametrize("raw, expect", [
    # 꺾쇠로 싼 경로(공백 포함 가능): 꺾쇠까지 통째로
    ("open </data/x/y.k> failed", "open <path> failed"),
    (r"open <C:\Users\Wan Gi Cha\x.k> failed", "open <path> failed"),
    ("open </data/my dir/x.k>", "open <path>"),
    ("open </data/x/y.k", "open <<path>"),  # 닫는 꺾쇠가 없어도 경로는 가린다
    ("redirect >/tmp/x/log", "redirect ><path>"),
    # 공백 든 마지막 요소 뒤에 구분자가 없음(확장자 없는 폴더·사용자 이름): 뒤따르는 일반 단어까지
    (r"home C:\Users\Wan Gi Cha", "home <path>"),
    (r"home C:\Users\Wan Gi Cha: access denied", "home <path>: access denied"),
    (r"home C:\Users\Wan Gi Cha (code 5)", "home <path> (code 5)"),
    (r"home C:\Users\Wan Gi Cha, retrying", "home <path>, retrying"),
    (r"home=\\srv\share\Wan Gi Cha; next", "home=<path>; next"),
    ("home /home/Wan Gi Cha", "home <path>"),
    ("home C:\\Users\\차 완기", "home <path>"),
    # 두 경로 사이 문구는 남는다(새 절대 경로로 시작하는 토큰은 앞 경로에 잇지 않는다)
    (r"open C:\a\b.k because the license server at C:\c.lic is down",
     "open <path> because the license server at <path> is down"),
    (r"open C:\a\b.k because the server at D:/c.lic is down", "open <path> because the server at <path> is down"),
    (r"open \\srv\a\b.k because the server at \\srv\c.lic is down", "open <path> because the server at <path> is down"),
    ("open /a/b.k because the server at /c/d.lic is down", "open <path> because the server at <path> is down"),
    (r"copy C:\a\b.k /data/x/y.k", "copy <path> <path>"),
    # 드라이브 문자는 단어 중간에서 시작하지 않는다(앞 글자를 먹지 않는다)
    ("err:/x", "err:/x"),
    ("err:/data/x/y.k", "err:<path>"),
    (r"err:C:\x\y.k", "err:<path>"),
    (r"bar:\x not a path", r"bar:\x not a path"),
])
def test_log_text_angle_brackets_bare_last_element_and_word_boundaries(raw, expect):
    assert log_text(raw) == expect


# ---------------------------------------------------------------- (B2) 경로 가림: 공백 2개 이상 든 중간 요소·`/` 구분 Windows·file URI
@pytest.mark.parametrize("raw, expect", [
    # 확장자 없는 요소 뒤 일반 단어 + 구분자 든 토큰 → 경로로 잇는다(수정 전: 셋째 낱말부터 노출 "<path> Su/job/d3hsp …")
    ("Error: /work/u/Kim Min Su/job/d3hsp not found", "Error: <path>"),  # 확장자 없는 끝 요소 뒤 단어는 (3)대로 가림
    ("Error: /work/u/Kim Min Su/job/d3hsp (code 2)", "Error: <path> (code 2)"),
    ("Error: /work/u/Kim Min Su/job/main.k not found", "Error: <path> not found"),
    ("C:/Users/Wan Gi Cha/AppData/x", "<path>"),
    ("//srv/share/Wan Gi Cha/run 3/out", "<path>"),
    ("C:/Users/Wan Gi Cha/x y z/w.k", "<path>"),
    ("open C:/Users/Wan Gi Cha/x y z/w.k failed", "open <path> failed"),
    (r"open C:\Users\Wan Gi Cha\x y z/w.k failed", "open <path> failed"),
    ("/a/b c d e/f g h/i", "<path>"),
    ("home /home/Wan Gi Cha: denied", "home <path>: denied"),
    # file URI: 스킴부터 통째로(수정 전: 전체 노출)
    ("file:///data/x/y.k", "<path>"),
    ("open file:///data/x/y.k failed", "open <path> failed"),
    ("open file://host/share/x.k (code 2)", "open <path> (code 2)"),
    ("see file:///C:/Users/a b/x.k done", "see <path> done"),
    ("url=FILE:///x/y z/w.k ok", "url=<path> ok"),
    ("open 'file:///data/my dir/x.k' failed", "open '<path>' failed"),
    ("open <file:///data/x y/z.k> failed", "open <path> failed"),
    # 확장자로 끝난 경로 뒤의 `/` 든 낱말은 남는다(단위·케이스 ID). URI 가 아닌 "file:"·단어 중간 file: 은 그대로
    ("open /data/x/a.k at 3.2 N/mm for case t1/t1-c1", "open <path> at 3.2 N/mm for case t1/t1-c1"),
    ("file: nothing", "file: nothing"),
    ("profile:/x", "profile:/x"),
])
def test_log_text_hides_multi_space_elements_and_file_uris(raw, expect):
    out = log_text(raw)
    assert out == expect
    for leak in ("Su", "Cha", "AppData", "srv", "data", "Users", "host"):
        if leak in raw and leak not in expect:
            assert leak not in out, (raw, out)


_LONG = {
    "win_words": lambda n: "C:\\x" + " word" * n,
    "posix_words": lambda n: "/a/b" + " word" * n,
    "posix_alternating": lambda n: "/a/b w " * n,
    "win_alternating": lambda n: "C:\\a b " * n,
    "unc_fwd_dots": lambda n: "//h/s" + " w.w" * n,
    "open_quote": lambda n: "'/" + "x " * n,
    "terminated_at_end": lambda n: "C:\\x" + " a" * n + " b.k",
    "posix_terminated_at_end": lambda n: "/x/y" + "\u3000a" * n + "\tb.k",
    "dotted_word": lambda n: "/x/y " + "a." * n,
    "slash_token": lambda n: "/x/y a/" + "b" * n,
    "slashes": lambda n: "/" * n,
    "drives": lambda n: "C:\\" * n,
    # (J) 꺾쇠·확장자 없는 꼬리·새 경로 앞 멈춤·단어 중간 드라이브 문자
    "win_tail_then_path": lambda n: "C:\\x" + " a" * n + " C:\\y.k",
    "win_ext_words_then_path": lambda n: "C:\\x.k" + " a" * n + " C:\\y.k",
    "angle_unclosed_win": lambda n: "<C:\\" + "x " * n,
    "angle_unclosed_posix": lambda n: "</a/" + "x " * n,
    "angle_many": lambda n: "</a/b>" * n,
    "angle_lt_many": lambda n: "<" * n + "/a/b",
    "err_colon": lambda n: "err:" * n + "/x",
    "posix_tail_paren": lambda n: "/x/y" + " a" * n + " (b",
    "tail_colon_words": lambda n: "C:\\x" + " a:" * n,
    "drive_letters_words": lambda n: "C:\\x" + " a C" * n + ":\\",
    # (B2) 확장자 없는 요소 뒤 단어 + 구분자 토큰, file URI
    "posix_bare_terminated_at_end": lambda n: "/x/y" + " a" * n + " b/c",
    "win_fwd_bare_terminated_at_end": lambda n: "C:/x" + " a" * n + " b/c",
    "unc_fwd_bare_terminated_at_end": lambda n: "//h/s" + " a" * n + " b/c",
    "posix_bare_repeated": lambda n: "/x/y" + " a b/c" * n,
    "bare_words_paren": lambda n: "/x/y" + " a" * n + " (b/c",
    "ext_words_sep": lambda n: "/x/y.k" + " a" * n + " b/c",
    "bare_sep_ext_alternating": lambda n: "/x/y" + " a b.k c d/e" * n,
    "bare_words_colon": lambda n: "/x/y" + " a:" * n + " b/c",
    "bare_seps_only": lambda n: "/x/y" + " /" * n,
    "file_uri_slashes": lambda n: "file:" + "/" * n,
    "file_uri_many": lambda n: "file:///a " * n,
    "file_word_many": lambda n: "file: " * n + "/x/y",
}


def _best_time(s: str) -> float:
    import time

    best = math.inf
    for _ in range(3):
        t = time.perf_counter()
        log_text(s)
        best = min(best, time.perf_counter() - t)
    return best


@pytest.mark.parametrize("kind", sorted(_LONG))
def test_log_text_linear_time_on_long_lines(kind):
    """긴 줄(수십만 자)에서도 선형 시간: 입력 16배 → 시간 16배 근처(2차면 256배). 끝에서야 종결되는 경로는 전부 가린다."""
    make = _LONG[kind]
    t_small, t_big = _best_time(make(4000)), _best_time(make(64000))
    assert t_big < 2.0 and t_big < 64 * t_small + 0.05, (t_small, t_big)
    if kind.endswith("terminated_at_end"):
        assert log_text(make(64000)) == "<path>"


def test_unconfigured_run_is_silent_but_job_log_keeps_warnings(tmp_path, monkeypatch):
    """로깅 설정이 없는 실행(루트 핸들러 없음): 실패·폴백 평가 WARNING 이 logging.lastResort(stderr)로 나가지 않는다.
    잡 폴더 engine.log 에는 WARNING 줄이 그대로 남는다."""
    root = logging.getLogger()
    hits: list[logging.LogRecord] = []

    class _Probe(logging.Handler):
        def emit(self, record):
            hits.append(record)

    monkeypatch.setattr(logging, "lastResort", _Probe(logging.WARNING))
    saved = root.handlers[:]
    for h in saved:  # pytest 캡처 핸들러도 뗀다 = 설정 없는 CLI 실행
        root.removeHandler(h)
    try:
        assert logging.getLogger(LOGGER).getEffectiveLevel() == logging.WARNING
        svc = _svc(tmp_path, "a")
        run_calibration(_spec(tmp_path, solver=("flaky_beam", {"fail_rate": 0.3, "seed": 4}), n_eval=20), svc)
        svc_fb = _svc(tmp_path, "fb")
        run_calibration(_spec(tmp_path, solver=("fallback_beam", {"fallback_calls": list(range(5))}), n_eval=12), svc_fb)
    finally:
        for h in saved:
            root.addHandler(h)
    assert hits == []
    lines = (svc.workdir() / RUN.JOB_LOG_NAME).read_text(encoding="utf-8").splitlines()
    assert sum(" WARNING " in ln and "status=failed" in ln for ln in lines) == sum(
        "error" in h["run_status"].values() for h in svc.evals) > 0
    fb = (svc_fb.workdir() / RUN.JOB_LOG_NAME).read_text(encoding="utf-8")
    assert "fallback=1" in fb and " WARNING " in fb
