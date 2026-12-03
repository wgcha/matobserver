"""엔진 → lsq: explicit 폴백 평가는 다른 평가와 똑같이 최적화기에 쓰인다(lsq 1.1.0 폴백 격리 제거, 사용자 결정 2026-12-02).

엔진은 폴백 여부를 최적화기에 넘기지 않는다 — `components`는 1.0.0과 같이 `J_data`·`J_reg`·`residual:NNNNNNN`뿐. 폴백 사실은
평가·케이스 로그 줄(`fallback=1`, `+fallback`)과 이력 `mode_used`·(1.7) `run_detail.fallback_used`, 결과
`per_stage.*.evaluations_fallback`에 남는다(계약 O-44 (b))."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import jsonschema

import mo_optim_doubles as D
from matobserver.core.config import Config
from matobserver.core.registry import PluginEntry
from matobserver.engine import run_calibration
from matobserver.engine import run as RUN
from matobserver.engine.evaluate import RESIDUAL_PREFIX
from matobserver.engine.result_schema import RESULT_SCHEMA
from matobserver.optimizers.lsq import LeastSquares

W, H, L, E_TRUE = 0.010, 0.004, 0.064, 2.3e9
REF_1_0_0 = PluginEntry("optimizer", "lsq_1_0_0", "lsq_ref_1_0_0:RegisteredLeastSquares100", "1.0.0")
FALLBACK_CALLS = [1, 2, 5, 9, 10, 11, 17, 23, 24, 31]  # 탄성 첫 스텐실·시험점, 소성 단계 일부


def _spec(tmp: Path, solver, *, noise=0.003, n_eval=12, optimizer=("lsq", {})):
    x, F = D.synthetic_curve({"body": (E_TRUE, D.swift_table(1e8, 0.02, 0.2))}, width=W, thickness=H, span=L,
                             d_max=0.008, compliance=1.8e-7, noise=noise, seed=1)
    runs = [D.make_run("r0", x, F, width=W, thickness=H, span=L, test_speed=3.3e-5)]
    t = D.make_test("t1", runs, D.make_manifest(), {"kind": "box", "dimensions": {"total_length": 0.08}}, store_dir=tmp)
    return D.make_spec([t], [{"slot": "body", "role": "identify", "material_model": "mat024_coeff",
                              "reference": D.reference()}],
                       optimizer=optimizer, elastic_optimizer=optimizer, solver=solver, max_evaluations=n_eval)


def _svc(tmp: Path, sub: str, cfg=None):
    # (1.8) 1.0.0 대조는 1.7 단계 구조(elastic 단계 lsq) — femu(1.7 재현 키 9번) 고정
    return D.FakeServices(tmp / sub, D.make_registry([*D.double_entries(), REF_1_0_0]),
                          Config({"engine.elastic_method": "femu", **(cfg or {})}))


def _hist(svc):
    return [(e["stage"], e["theta"], e["J"], e["status"]) for e in svc.evals]


def test_fallback_evaluations_feed_lsq_like_1_0_0(tmp_path, monkeypatch):
    """폴백 평가(곡선 5% 편차)가 섞인 실행: lsq 1.1.0(차분 간격 하한 0 — 1.0.0과의 유일한 차이를 끈다)과 lsq 1.0.0 기준
    구현의 평가 수열(θ·J·상태)·결과가 비트 단위로 같다. 최적화기는 폴백 표시를 받지 않고, 폴백은 로그·이력에만 남는다."""
    seen: list[set[str]] = []
    orig = LeastSquares.tell

    def spy(self, thetas, outcomes):
        seen.append({k for k in outcomes[0].components if not k.startswith(RESIDUAL_PREFIX)})
        orig(self, thetas, outcomes)

    monkeypatch.setattr(LeastSquares, "tell", spy)
    solver = ("fallback_beam", {"fallback_calls": FALLBACK_CALLS, "bias": 1.05})
    cfg = {"engine.stages.joint.enabled": False}  # joint 는 설정 최적화기 이름(lsq, 옵션 {})로 돌아 하한이 켜진다
    out = {}
    for key, opt in (("1.1.0", ("lsq", {"fd_step_min_phys_rel": 0.0})), ("1.0.0", ("lsq_1_0_0", {}))):
        svc = _svc(tmp_path, key.replace(".", "_"), cfg)
        res = run_calibration(_spec(tmp_path, solver, n_eval=40, optimizer=opt), svc)
        out[key] = (res, svc)
    (r1, s1), (r0, s0) = out["1.1.0"], out["1.0.0"]
    mode = [e["mode_used"]["t1/t1-c1"] for e in s1.evals]
    assert [i for i, m in enumerate(mode) if m == "explicit"] == [i for i in FALLBACK_CALLS if i < len(mode)]
    assert {e["stage"] for e in s1.evals if e["mode_used"]["t1/t1-c1"] == "explicit"} >= {"elastic", "plastic"}
    assert _hist(s1) == _hist(s0)
    assert r1["metadata"]["residuals"]["J"] == r0["metadata"]["residuals"]["J"]
    assert r1["slots"][0]["card_blocks"] == r0["slots"][0]["card_blocks"]
    # 최적화기에 넘긴 components = J_data·J_reg·잔차(1.0.0과 같음). 폴백 키 없음
    assert seen and all(k == {"J_data", "J_reg"} for k in seen)
    # 폴백 사실은 이력(mode_used·(1.7) run_detail.fallback_used)·결과(evaluations_fallback)·로그 줄에 남는다(O-44 (b))
    jsonschema.validate(r1, RESULT_SCHEMA)
    fb_idx = [i for i, m in enumerate(mode) if m == "explicit"]
    assert [i for i, e in enumerate(s1.evals) if e["run_detail"]["t1/t1-c1"]["fallback_used"]] == fb_idx
    per = r1["metadata"]["termination"]["per_stage"]
    n_fb_stage = sum(1 for i in fb_idx if s1.evals[i]["stage"] in per)
    assert sum(v["evaluations_fallback"] for v in per.values()) == n_fb_stage > 0
    lsq_keys = {"iterations", "retries", "frozen_columns", "frozen_stalls", "scalar_fallbacks", "rejected_trials",
                "final_radius", "degraded"}  # plugins.md §4.1 — explicit 폴백 키(fallback_used·center_*) 없음
    assert all(set(v["optimizer_stats"]) == lsq_keys for v in per.values()), per
    log = (s1.workdir() / RUN.JOB_LOG_NAME).read_text(encoding="utf-8")
    fb_evals = {int(m) for m in re.findall(r"eval (\d{5}) stage=\S+ .* fallback=1 ", log)}
    assert fb_evals == {i for i, m in enumerate(mode) if m == "explicit"}
    assert len(re.findall(r"eval \d{5} case t1/t1-c1: state=normal mode=explicit fallback=1 ", log)) == len(fb_evals)
    assert "+fallback" in log


def test_all_evaluations_fallback_runs_like_no_fallback(tmp_path, monkeypatch):
    """I2(a) 엔진 재현: implicit 이 늘 실패해 모든 평가가 explicit 폴백(편차 없음, bias 1.0)인 레시피, 예산 60 — 폴백이 없는
    실행과 평가 수열·결과·lsq 집계가 같다(기본 lsq 1.1.0, 옵션 기본값)."""
    robust: list[tuple[int, dict]] = []
    orig = LeastSquares.tell
    count = iter(range(1_000_000))

    def spy(self, thetas, outcomes):
        orig(self, thetas, outcomes)
        if "_spy_no" not in self.__dict__:  # 단계마다 새 인스턴스(id()는 해제 뒤 재사용될 수 있어 쓰지 않는다)
            self._spy_no = next(count)
        robust.append((self._spy_no, dict(self._robust)))

    monkeypatch.setattr(LeastSquares, "tell", spy)
    out = {}
    for key, calls in (("all", list(range(10_000))), ("none", [])):
        svc = _svc(tmp_path, key)
        res = run_calibration(_spec(tmp_path, ("fallback_beam", {"fallback_calls": calls, "bias": 1.0}), noise=0.0,
                                    n_eval=60), svc)
        last: dict[int, dict] = {}
        for oid, rb in robust:
            last[oid] = rb
        out[key] = (res, svc, list(last.values()))
        robust.clear()
    (ra, sa, rba), (rn, sn, rbn) = out["all"], out["none"]
    assert {m for e in sa.evals for m in e["mode_used"].values()} == {"explicit"}
    assert {m for e in sn.evals for m in e["mode_used"].values()} == {"implicit"}
    assert [(e["stage"], e["theta"], e["J"]) for e in sa.evals] == [(e["stage"], e["theta"], e["J"]) for e in sn.evals]
    J = ra["metadata"]["residuals"]["J"]
    assert J == rn["metadata"]["residuals"]["J"] and J < 1e-4, J
    assert len(rba) == len(rbn) >= 2 and rba == rbn
    assert ra["metadata"]["traceability"]["plugins"]["optimizer"] == {"lsq": "1.1.0"}


def test_fallback_warning_lines_are_logged(tmp_path, caplog):
    """폴백 평가는 WARNING 케이스 줄(`mode=explicit fallback=1`)과 평가 줄(`fallback=1`, 케이스 `+fallback`)로 남는다."""
    svc = _svc(tmp_path, "a")
    with caplog.at_level(logging.INFO, logger="matobserver.engine"):
        run_calibration(_spec(tmp_path, ("fallback_beam", {"fallback_calls": [0, 3]})), svc)
    msgs = [r.getMessage() for r in caplog.records if r.name == "matobserver.engine"]
    case = [m for m in msgs if re.search(r"eval \d{5} case t1/t1-c1: state=normal mode=explicit fallback=1 ", m)]
    ev = [m for m in msgs if re.search(r"eval \d{5} stage=\S+ .*fallback=1 .*t1/t1-c1:normal:explicit\+fallback:", m)]
    assert [m[m.index("eval ") + 5:][:5] for m in case] == ["00000", "00003"]
    assert [m[m.index("eval ") + 5:][:5] for m in ev] == ["00000", "00003"]
