"""엔진 → lsq 폴백 격리 연결: explicit 폴백으로 얻은 평가는 `components["fallback_used"]` = 1로 최적화기에 전달되고,
lsq(1.1.0)는 그 스텐실 점을 야코비안 열에 쓰지 않는다(반대 방향 재평가). 결과·이력 스키마는 그대로다."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import numpy as np

import mo_optim_doubles as D
from matobserver.core.config import Config
from matobserver.engine import run_calibration
from matobserver.engine.evaluate import FALLBACK_KEY, RESIDUAL_PREFIX
from matobserver.engine.result_schema import RESULT_SCHEMA
from matobserver.optimizers.lsq import LeastSquares

W, H, L, E_TRUE = 0.010, 0.004, 0.064, 2.3e9


def _spec(tmp: Path, solver):
    x, F = D.synthetic_curve({"body": (E_TRUE, D.swift_table(1e8, 0.02, 0.2))}, width=W, thickness=H, span=L,
                             d_max=0.008, compliance=1.8e-7, noise=0.003, seed=1)
    runs = [D.make_run("r0", x, F, width=W, thickness=H, span=L, test_speed=3.3e-5)]
    t = D.make_test("t1", runs, D.make_manifest(), {"kind": "box", "dimensions": {"total_length": 0.08}}, store_dir=tmp)
    return D.make_spec([t], [{"slot": "body", "role": "identify", "material_model": "mat024_coeff",
                              "reference": D.reference()}],
                       optimizer=("lsq", {}), elastic_optimizer=("lsq", {}), solver=solver, max_evaluations=12)


def _run(tmp: Path, sub: str, solver, monkeypatch):
    """식별 실행 + lsq.tell 감시. 반환: (결과, 서비스, 탄성 단계 tell 기록 [(theta, components, robust, model)])."""
    tells: list[tuple[int, dict, dict, dict, object]] = []
    orig = LeastSquares.tell

    def spy(self, thetas, outcomes):
        orig(self, thetas, outcomes)
        tells.append((id(self), dict(thetas[0]), dict(outcomes[0].components), dict(self._robust),
                      json.loads(json.dumps(self._model)) if self._model else None, [list(u) for u in self._X]))

    monkeypatch.setattr(LeastSquares, "tell", spy)
    svc = D.FakeServices(tmp / sub, D.make_registry(D.double_entries()), Config({}))
    res = run_calibration(_spec(tmp, solver), svc)
    first = tells[0][0]
    return res, svc, [t[1:] for t in tells if t[0] == first]  # 첫 최적화기 = 탄성 단계


def _resid(comp) -> np.ndarray:
    return np.array([comp[k] for k in sorted(comp) if k.startswith(RESIDUAL_PREFIX)])


def test_fallback_flag_reaches_lsq_and_column_is_isolated(tmp_path, monkeypatch):
    # run 호출 1 = 탄성 단계 첫 스텐실(+E) 평가 → 폴백(곡선 5% 편차)
    res, svc, el = _run(tmp_path, "fb", ("fallback_beam", {"fallback_calls": [1], "bias": 1.05}), monkeypatch)
    assert [e["mode_used"]["t1/t1-c1"] for e in svc.evals[:3]] == ["implicit", "explicit", "implicit"]
    assert [c[1][FALLBACK_KEY] for c in el[:3]] == [0.0, 1.0, 0.0]
    assert all(c[1][FALLBACK_KEY] == 0.0 for c in el[3:])
    (t0, c0, _, _, _), (t1, c1, rb1, _, _), (t2, c2, rb2, model, X) = el[:3]
    # 폴백 스텐실 점은 벌점이 아니지만(상태 ok) 열에 쓰이지 않고, 반대 방향으로 1회 재평가된다
    assert svc.evals[1]["status"] == "ok"
    assert rb1["retries"] == 1 and rb2 == {"retries": 1, "frozen_columns": 0, "scalar_fallbacks": 0, "rejected_trials": 0}
    assert t2["body.E"] < t0["body.E"] < t1["body.E"]
    # 야코비안 열 = 깨끗한 재평가 점의 차분. 폴백 점의 차분(편차 5%/간격 → 전혀 다른 값)은 섞이지 않았다
    assert model["kind"] == "gn" and model["frozen"] == []
    jac = np.array(model["Jac"])[:, 0]
    r0, r1, r2 = _resid(c0), _resid(c1), _resid(c2)
    col_clean = (r2 - r0) / (X[2][0] - X[0][0])
    col_fb = (r1 - r0) / (X[1][0] - X[0][0])
    assert np.allclose(jac, col_clean, rtol=1e-12, atol=0.0)
    assert np.linalg.norm(col_fb - col_clean) > 0.5 * np.linalg.norm(col_clean)
    # 결과·이력 스키마 불변: components 는 최적화기 전용이라 이력·결과에 fallback_used 키가 없다
    jsonschema.validate(res, RESULT_SCHEMA)
    assert FALLBACK_KEY not in json.dumps(svc.evals) and all(FALLBACK_KEY not in e["J_components"] for e in svc.evals)
    assert res["metadata"]["traceability"]["plugins"]["optimizer"] == {"lsq": "1.1.0"}


def test_no_fallback_no_retry_same_engine_path(tmp_path, monkeypatch):
    """대조: 폴백이 없으면 재평가 없이 첫 스텐실 점이 그대로 열이 된다(같은 어댑터, 같은 입력)."""
    res, svc, el = _run(tmp_path, "ok", ("fallback_beam", {"fallback_calls": []}), monkeypatch)
    assert all(c[1][FALLBACK_KEY] == 0.0 for c in el) and el[-1][2]["retries"] == 0
    (_, c0, _, _, _), (_, c1, _, model, X) = el[:2]
    assert np.allclose(np.array(model["Jac"])[:, 0], (_resid(c1) - _resid(c0)) / (X[1][0] - X[0][0]), rtol=1e-12, atol=0.0)
    assert {e["mode_used"]["t1/t1-c1"] for e in svc.evals} == {"implicit"}
