"""`lsq` 최적화기: 차분 기반 국소 최소제곱(신뢰 영역) — plugins.md §4.1, P-5(탄성 단계 기본).

두 동작 방식(ask/tell 하나의 계약 안에서):

* **잔차 모드(Gauss–Newton / Levenberg–Marquardt)**: `EvalOutcome.components`에 `residual:` 접두 키(엔진이 넣는 잔차 벡터,
  키 사전순 = 벡터 순서)가 있으면 전진 차분 야코비안으로 LM 단계를 밟는다. 반복당 평가 d+1회.
* **스칼라 모드**: 잔차가 없으면 단위 좌표의 국소 2차 모형(d ≤ `full_quadratic_max_d`면 완전 2차, 그 이상은 대각)을
  J와 J² 둘에 맞춰 신뢰 영역 Newton 후보 1–2개를 평가한다(J가 이차 함수이든 노름(√이차)이든 빠르게 수렴).

옵션: `fd_step_rel`(0.01, 단위 좌표 차분 간격), `max_iter`(50), `ftol`(1e-6, 상대 개선 수렴 판정),
`xtol`(1e-7), `initial_radius`(0.25), `full_quadratic_max_d`(3), `residual_prefix`("residual:"),
`fd_step_min_phys_rel`(0.01), `fd_step_max_unit`(0.25), `frozen_max_stalls`(8). 배포 기본값은
`config/plugins.d/optim.yaml`의 lsq `defaults`(코드 기본값과 같은 값).

실제 솔버(잡음·실패 가능 응답) 대비(설계 검토 H4):

* **차분 간격 물리 하한**: 변수별 단위 간격 = max(`fd_step_rel`, 물리 상대 간격 `fd_step_min_phys_rel`에 해당하는 단위 간격),
  상한 `fd_step_max_unit`. 범위가 좁은 변수(joint 단계 E ±5% → `fd_step_rel`만으로는 물리 0.1%)의 차분이 솔버 잡음에
  묻히지 않게 한다. 0이면 하한 없음(하한 도입 전 동작).
* **벌점 평가의 야코비안 격리(잔차 모드)**: 오염 = `EvalOutcome.penalized`(해석 실패·시간 초과·범위 부족)뿐이다. 벌점 스텐실
  점은 반대 방향으로 1회 재평가하고, 그래도 벌점이면 그 변수를 그 반복에서 고정(열 0)한다. 쓸 수 있는 열이 하나도 없거나
  중심점이 벌점이면 그 반복은 스칼라 모드로 명시적으로 전환한다(벌점 포함 J만 신뢰).
* **explicit 폴백 평가는 구분하지 않는다**(1.0.0과 같음): implicit 실패 뒤 explicit 폴백으로 얻은 평가도 다른 평가와 똑같이
  야코비안·시험점 채택에 쓴다. 폴백 여부로 평가를 가르면 시간에 따라·간헐적으로 폴백이 섞이는 실행에서 열이 자주 비어 1.0.0
  보다 늦게 또는 거짓으로 멈췄다(통합 Verifier 3차, 사용자 결정 2026-12-02). 폴백 사실은 엔진 로그(평가·케이스 줄)에만 남는다.
* **시험점 채택(1.0.0과 같음)**: J(잔차 모드는 ‖r‖²) 비교로 채택한다. 벌점 시험점만 깨끗한(벌점 아닌) 중심을 대체하지
  못한다(`rejected_trials`). 중심이 벌점이면 J 비교 그대로(벌점 영역 탈출).
* **고정 열이 있는 반복**: 수렴(`converged`) 판정과 작은 단계(`small_steps`) 집계를 하지 않는다(고정 변수는 움직여 보지
  못했으므로). 그 반복이 수렴으로 끝날 상황(단계가 `xtol` 아래·기울기 0·신뢰 반경 붕괴·작은 개선)이면 「정체」로 세고,
  같은 중심에서 고정 변수만 간격을 반으로 줄여(최소 1/16배) 다시 잰다(다른 열은 재사용; 고정이 풀리면 신뢰 반경·감쇠를
  초기 수준으로 되돌린다). 고정 열이 없는 반복이 한 번도 끼지 않은 채 정체가 `frozen_max_stalls`회를 넘으면 사유
  `frozen`으로 끝낸다(`StopSignal(stop=True, reason="exhausted", detail="frozen")`). 결과 JSON `per_stage.reason`은 계약
  1.6대로 `converged`이고 구분은 `reason_detail`(= `StopSignal.detail`)이다.
  고정이 풀린 변수의 간격은 반복마다 2배씩 원래 값으로 돌아간다. 잔차 0(J ≤ 1e-28)은 고정과 무관하게 수렴.
* 횟수는 `state()["impl"]["robust"]`에 남는다: `retries`·`frozen_columns`·`frozen_stalls`·`scalar_fallbacks`·
  `rejected_trials`(벌점 시험점만 나와 채택하지 못한 횟수).

종료 표기(계약 1.7, plugins.md §4.1 — 기록 전용, ask 수열과 무관):

* `StopSignal.detail`: reason `converged` → `small_steps`·`radius_collapsed`·`zero_gradient`·`all_at_bounds`·
  `no_trial_point`·`zero_objective`·`no_variables`, reason `exhausted` → `max_iter`·`frozen`. 멈추지 않았으면 `""`.
  `stop_detail()`(엔진 로그 `opt_stop=`)은 같은 판정의 묶음 값(`converged`·`max_iter`·`frozen`, 멈추지 않았으면 `none`).
* `diagnostics()`: `{iterations, retries, frozen_columns, frozen_stalls, scalar_fallbacks, rejected_trials, final_radius,
  degraded}` — `iterations` = `state()["impl"]["iter"]`, `final_radius` = `state()["impl"]["radius"]`, 나머지 카운터 =
  `state()["impl"]["robust"]`. `degraded`는 종료 시점 상태로 판정한다(메인 결정 2026-12-03): (i) detail `frozen`, 또는
  (ii) 마지막 반복이 스칼라 전환(중심 벌점 또는 쓸 열 없음 — 잔차가 없어 처음부터 스칼라 모드인 것은 제외)이었거나 마지막
  야코비안(`state()["impl"]["model"]`, 잔차 모형)에 고정 열이 있음. 단 detail `zero_objective`면 거짓. 누적 카운터는 기록만
  하고 판정에 쓰지 않는다(벌점 평가가 중간에 있었어도 회복해 수렴하면 거짓).

버전: 1.1.0 — 위 항목(차분 간격 하한·벌점 평가 야코비안 격리·고정 열 처리)으로 같은 입력의 제안점이 1.0.0과 달라질 수 있다
(벌점·고정이 없는 응답에서는 차분 간격 하한만 차이 — 하한이 `fd_step_rel` 이하인 공간에서는 1.0.0과 같은 수열; 상태 형식은
호환 — 1.0.0 상태를 복원할 수 있다).
"""

from __future__ import annotations

import math
from typing import Any, ClassVar, Mapping

import numpy as np

from matobserver.core.types import StopSignal

from ._common import BaseOptimizer

_MATCH_TOL = 1e-9
_FROZEN_SHRINK = 0.5  # 고정된 변수의 다음 차분 간격 배율(반복마다)
_FROZEN_MIN_SCALE = 1.0 / 16.0  # 간격 배율 하한


class LeastSquares(BaseOptimizer):
    name: ClassVar[str] = "lsq"
    version: ClassVar[str] = "1.1.0"
    max_batch: ClassVar[int] = 1

    def __init__(self, options: Mapping[str, Any] | None = None) -> None:
        super().__init__(options)
        o = self.options
        self.h = float(o.get("fd_step_rel", 0.01))
        self.max_iter = int(o.get("max_iter", 50))
        self.ftol = float(o.get("ftol", 1e-6))
        self.xtol = float(o.get("xtol", 1e-7))
        self.radius0 = float(o.get("initial_radius", 0.25))
        self.full_qd = int(o.get("full_quadratic_max_d", 3))
        self.prefix = str(o.get("residual_prefix", "residual:"))
        self.damping_floor = float(o.get("damping_floor", 1e-4))
        self.h_min_phys = max(0.0, float(o.get("fd_step_min_phys_rel", 0.01)))
        self.h_max = float(o.get("fd_step_max_unit", 0.25))
        self.frozen_max_stalls = max(0, int(o.get("frozen_max_stalls", 8)))
        self._reset_impl()

    def _reset_impl(self) -> None:
        self._phase = "start"  # start | center | stencil | trial | done
        self._plan: list[dict[str, Any]] = []
        self._center: dict[str, Any] | None = None  # {"u","J","r","bad"(벌점)}
        self._radius = self.radius0
        self._mu = 1e-3
        self._mode: str | None = None  # "gn" | "scalar" (반복마다 정한다)
        self._gn_off = False  # 잔차가 없거나 길이가 달라 잔차 모드를 영구히 끈 상태
        self._robust = {"retries": 0, "frozen_columns": 0, "frozen_stalls": 0, "scalar_fallbacks": 0,
                        "rejected_trials": 0}
        self._model: dict[str, Any] | None = None
        self._iter = 0
        self._small_steps = 0
        self._stop_reason = "none"  # converged | exhausted(max_iter) | frozen — 1.0.0부터의 상태 값(호환 때문에 유지)
        self._stop_detail = ""  # (1.7) StopSignal.detail — 종료한 판정의 세부 사유(plugins.md §4.1)
        self._fd_scale: list[float] = []  # 변수별 차분 간격 배율(고정되면 줄고, 풀리면 돌아온다)
        self._frozen_streak = 0  # 고정이 풀리지 않은 채 이어진 정체 횟수
        self._reuse: list[int] = []  # 고정 변수만 다시 재는 스텐실에서 직전 모형의 열을 그대로 쓰는 변수

    def _on_setup(self) -> None:
        self._reset_impl()

    # ---- ask ----
    def _propose(self) -> np.ndarray:
        for _ in range(3):
            for e in self._plan:
                if not e["asked"]:
                    e["asked"] = True
                    return np.asarray(e["u"], dtype=float)
            if self._plan and all(e["J"] is not None for e in self._plan):
                self._advance()
                continue
            if not self._plan and self._phase in ("start", "center", "stencil", "trial"):
                self._advance()
                continue
            break
        # 계획점이 모두 결과 대기 중이거나 종료됨 → 탐색용 무작위 실현 가능점(이력에만 반영)
        return self._random_feasible()

    # ---- tell ----
    def _on_tell(self, index: int) -> None:
        u = np.asarray(self._X[index])
        th = self._T[index]
        J = self._y[index]
        r = self._residuals(index)
        target = None
        for e in self._plan:
            if e["asked"] and e["J"] is None and e["theta"] == th:
                target = e
                break
        if target is None:
            for e in self._plan:
                if e["asked"] and e["J"] is None and np.max(np.abs(np.asarray(e["u"]) - u)) <= _MATCH_TOL:
                    target = e
                    break
        if target is not None:
            target["J"] = J
            target["r"] = r
            target["bad"] = bool(self._pen[index])  # 오염 = 벌점뿐(폴백 여부는 보지 않는다, 1.0.0과 같음)
        if self._plan and all(e["J"] is not None for e in self._plan):
            self._advance()

    def _residuals(self, index: int) -> list[float] | None:
        comp = self._comp[index]
        keys = sorted(k for k in comp if k.startswith(self.prefix))
        if not keys:
            return None
        return [comp[k] for k in keys]

    @staticmethod
    def _trial_tainted(e: Mapping[str, Any]) -> bool:
        """깨끗한(벌점 아닌) 중심을 대체할 수 없는 시험점: 벌점뿐(해석 방식은 보지 않는다 — 1.0.0과 같이 J 비교로 채택)."""
        return bool(e.get("bad", False))

    def _scales(self) -> np.ndarray:
        d = self.codec.d
        if len(self._fd_scale) != d:
            self._fd_scale = [1.0] * d
        return np.asarray(self._fd_scale, dtype=float)

    # ---- 상태 기계 ----
    def _entry(self, u: np.ndarray, var: int | None = None, retry: bool = False) -> dict[str, Any]:
        u = np.clip(np.asarray(u, dtype=float), 0.0, 1.0)
        if self.codec.has_constraints and self._center is not None:
            u = self.codec.repair(u, np.asarray(self._center["u"]))
        theta = self.codec.from_unit(u)
        return {"u": [float(v) for v in self.codec.to_unit(theta)], "theta": theta, "asked": False, "J": None, "r": None,
                "bad": False, "var": var, "retry": retry}

    @staticmethod
    def _new_center(e: Mapping[str, Any]) -> dict[str, Any]:
        return {"u": e["u"], "J": e["J"], "r": e["r"], "bad": bool(e.get("bad", False))}

    def _advance(self) -> None:
        if self._phase == "done":
            self._plan = []
            return
        if self._phase == "start":
            bi = self._best_index()
            if bi is None:
                self._phase = "center"
                self._plan = [self._entry(self.codec.initial_unit())]
                return
            self._set_center_from_history(bi)
            self._plan_stencil()
            return
        if self._phase == "center":
            self._center = self._new_center(self._plan[0])
            self._plan_stencil()
            return
        if self._phase == "stencil":
            if self._build_model():
                self._plan_trial()
            return
        if self._phase == "trial":
            self._evaluate_trial()
            return

    def _set_center_from_history(self, bi: int) -> None:
        self._center = {"u": list(self._X[bi]), "J": self._y[bi], "r": self._residuals(bi), "bad": bool(self._pen[bi])}

    def _objective(self, J: float, r: list[float] | None) -> float:
        if self._mode == "gn" and r is not None:
            return float(np.dot(r, r))
        return J

    def _steps(self, c: np.ndarray) -> np.ndarray:
        """변수별 단위 좌표 차분 간격: `fd_step_rel`과 물리 상대 하한(`fd_step_min_phys_rel`) 중 큰 쪽, 상한 `fd_step_max_unit`.
        고정됐던 변수는 배율(`_fd_scale`, 기본 1)만큼 줄인다."""
        hs = np.full(self.codec.d, self.h)
        if self.h_min_phys > 0.0 and self.codec.d:
            need = np.minimum(self.codec.unit_step_for_rel(c, self.h_min_phys), max(self.h_max, self.h))
            hs = np.maximum(hs, need)
        return hs * self._scales()

    # 차분점 계획
    def _plan_stencil(self, force_scalar: bool = False, only: list[int] | None = None) -> None:
        """중심 주변 차분점. `only`: 잔차 모드에서 그 변수만 다시 잰다(나머지 열은 직전 모형에서 재사용 — 같은 중심의
        고정 열 재측정)."""
        assert self._center is not None
        if self._iter >= self.max_iter:
            self._finish("exhausted", "max_iter")
            return
        c = np.asarray(self._center["u"], dtype=float)
        d = self.codec.d
        if self._center["r"] is None:
            self._gn_off = True
        if self._gn_off:
            self._mode = "scalar"
        elif force_scalar or self._center.get("bad"):
            # 벌점 중심의 잔차로는 차분하지 않는다(또는 쓸 수 있는 열이 없다): 이 반복만 스칼라 모드(벌점 포함 J)
            self._mode = "scalar"
            self._robust["scalar_fallbacks"] += 1
        else:
            self._mode = "gn"
        hs = self._steps(c)
        pts: list[tuple[np.ndarray, int | None]] = []
        self._reuse = []
        if self._mode == "gn":
            probe = range(d) if only is None else sorted(set(only))
            if only is not None:
                self._reuse = [i for i in range(d) if i not in set(only)]
            for i in probe:
                h = float(hs[i])
                s = 1.0 if c[i] + h <= 1.0 else -1.0
                p = c.copy()
                p[i] += s * h
                pts.append((p, i))
        else:
            sgn = np.where(c + hs <= 1.0, 1.0, -1.0)
            for i in range(d):
                h = float(hs[i])
                if c[i] + h <= 1.0 and c[i] - h >= 0.0:
                    offs = (h, -h)
                elif c[i] + h > 1.0:
                    offs = (-h, -2 * h)
                else:
                    offs = (h, 2 * h)
                for o in offs:
                    p = c.copy()
                    p[i] += o
                    pts.append((p, i))
            if d <= self.full_qd:
                for i in range(d):
                    for j in range(i + 1, d):
                        p = c.copy()
                        p[i] += sgn[i] * float(hs[i])
                        p[j] += sgn[j] * float(hs[j])
                        pts.append((p, None))
        self._plan = [self._entry(p, var) for p, var in pts]
        self._phase = "stencil"
        if not self._plan:  # d == 0
            self._finish("converged", "no_variables")

    def _build_model(self) -> bool:
        assert self._center is not None
        c = np.asarray(self._center["u"], dtype=float)
        d = self.codec.d
        P = np.array([np.asarray(e["u"]) - c for e in self._plan])
        if self._mode == "gn":
            rc = np.asarray(self._center["r"], dtype=float)
            var = [e["var"] if e.get("var") is not None else int(np.argmax(np.abs(P[k]))) for k, e in enumerate(self._plan)]
            # (1) 벌점 스텐실 점은 반대 방향으로 1회 재평가
            retry: list[dict[str, Any]] = []
            for k, e in enumerate(self._plan):
                if not e.get("bad") or e.get("retry") or e.get("retried"):
                    continue
                e["retried"] = True
                i, step = var[k], float(P[k, var[k]])
                q = c.copy()
                q[i] -= step
                if abs(step) < 1e-15 or q[i] < -1e-12 or q[i] > 1.0 + 1e-12:
                    continue  # 반대쪽이 범위 밖
                ne = self._entry(q, i, retry=True)
                if abs(ne["u"][i] - c[i]) >= 1e-15:  # 제약 repair로 중심에 붙으면 쓸 수 없다
                    retry.append(ne)
            if retry:
                self._robust["retries"] += len(retry)
                self._plan = self._plan + retry
                return False
            # (2) 깨끗한 점만으로 열 구성. 잔차 길이가 다르면(계약 밖) 잔차 모드를 끈다
            clean = [k for k, e in enumerate(self._plan) if not e.get("bad")]
            if any(self._plan[k]["r"] is None or len(self._plan[k]["r"]) != len(rc) for k in clean):
                self._gn_off = True
                self._plan_stencil()
                return False
            Jac = np.zeros((len(rc), d))
            done: set[int] = set()
            reused: set[int] = set()
            prev = self._model if (self._reuse and self._model and self._model.get("kind") == "gn") else None
            if prev is not None and np.shape(prev["Jac"]) == Jac.shape:
                # 같은 중심에서 고정 변수만 다시 재는 중: 나머지 열은 직전 모형 그대로
                PJ = np.asarray(prev["Jac"], dtype=float)
                for i in self._reuse:
                    Jac[:, i] = PJ[:, i]
                    reused.add(i)
                done |= reused
            for k in clean:
                i, step = var[k], float(P[k, var[k]])
                if i in done:
                    continue
                if abs(step) < 1e-15:
                    done.add(i)  # 1.0.0과 같음: 움직일 수 없는 변수는 열 0
                    continue
                Jac[:, i] = (np.asarray(self._plan[k]["r"]) - rc) / step
                done.add(i)
            allvars = set(var) | reused
            frozen = sorted(allvars - done)  # 양쪽 다 벌점 → 이 반복에서 고정(열 0 → 단계 성분 0)
            if frozen and len(frozen) == len(allvars):
                # 쓸 수 있는 열이 없다 → 이 반복은 스칼라 모드로 명시적 전환
                self._plan_stencil(force_scalar=True)
                return False
            sc = self._scales()
            measured = sorted(done - reused)
            for i in frozen:
                sc[i] = max(sc[i] * _FROZEN_SHRINK, _FROZEN_MIN_SCALE)
            for i in measured:
                sc[i] = min(1.0, sc[i] / _FROZEN_SHRINK)
            self._fd_scale = [float(v) for v in sc]
            if reused and measured:
                # 고정이 풀렸다: 고정 상태에서 줄어든 신뢰 반경·늘어난 감쇠를 초기값 수준으로 되돌린다
                self._radius = max(self._radius, self.radius0)
                self._mu = min(self._mu, 1e-3)
            if not frozen:
                self._frozen_streak = 0
            self._robust["frozen_columns"] += len(frozen)
            self._model = {"kind": "gn", "Jac": Jac.tolist(), "rc": rc.tolist(), "frozen": frozen}
            return True
        # 스칼라: J 와 J² 2차 회귀
        Jc = float(self._center["J"])
        ys = np.array([e["J"] for e in self._plan], dtype=float)
        full = d <= self.full_qd
        X = np.vstack([np.zeros(d), P])
        Y = np.concatenate([[Jc], ys])
        feats = _quad_features(X, full)
        models = {}
        for key, vals in (("J", Y), ("J2", Y * Y)):
            coef, *_ = np.linalg.lstsq(feats, vals, rcond=None)
            g, H = _unpack_quad(coef, d, full)
            models[key] = {"g": g.tolist(), "H": H.tolist()}
        self._model = {"kind": "scalar", **models}
        return True

    def _plan_trial(self) -> None:
        if self._phase == "done":
            return
        assert self._center is not None and self._model is not None
        c = np.asarray(self._center["u"], dtype=float)
        cands: list[np.ndarray] = []
        if self._model["kind"] == "gn":
            Jac = np.asarray(self._model["Jac"])
            rc = np.asarray(self._model["rc"])
            A = Jac.T @ Jac
            g = Jac.T @ rc
            if np.linalg.norm(g) <= 1e-300:
                self._converged_or_stall("zero_gradient")
                return
            d = len(g)
            # 활성 집합: 경계에 붙어 있고 기울기가 바깥을 향하는 변수는 이번 단계에서 고정(사영 LM)
            free = np.array([not ((c[i] <= 1e-12 and g[i] > 0) or (c[i] >= 1 - 1e-12 and g[i] < 0)) for i in range(d)])
            if not np.any(free):
                self._converged_or_stall("all_at_bounds")
                return
            Af = A[np.ix_(free, free)]
            gf = g[free]
            # 감쇠 하한: 둔감 변수(유효 범위 밖 테이블 노드 등)의 diag≈0 이 단계를 지배해 신뢰 반경에 잘려
            # 유효 방향 이동이 사라지는 것을 막는다(최대 대각의 1e-4 를 하한으로).
            dmax = float(np.max(np.diag(Af))) if Af.size else 1.0
            D = np.maximum(np.diag(Af), self.damping_floor * max(dmax, 1e-300))
            try:
                pf = -np.linalg.solve(Af + self._mu * np.diag(D), gf)
            except np.linalg.LinAlgError:
                pf = -gf / max(float(np.max(D)), 1e-300)
            p = np.zeros(d)
            p[free] = pf
            nrm = float(np.linalg.norm(p))
            if nrm > self._radius:
                p *= self._radius / nrm
            cands.append(np.clip(c + p, 0.0, 1.0))
        else:
            for key in ("J", "J2"):
                g = np.asarray(self._model[key]["g"])
                H = np.asarray(self._model[key]["H"])
                p = _trust_step(g, H, self._radius)
                cands.append(np.clip(c + p, 0.0, 1.0))
        uniq: list[np.ndarray] = []
        for q in cands:
            if np.max(np.abs(q - c)) <= self.xtol:
                continue
            if all(np.max(np.abs(q - o)) > 1e-12 for o in uniq):
                uniq.append(q)
        if not uniq:
            self._converged_or_stall("no_trial_point")
            return
        self._plan = [self._entry(q) for q in uniq]
        self._phase = "trial"

    def _evaluate_trial(self) -> None:
        assert self._center is not None
        # 벌점 아닌 중심은 벌점 시험점으로 대체하지 않는다(그 밖에는 1.0.0과 같은 J 비교)
        guard = not self._center.get("bad")

        def _f(e: Mapping[str, Any]) -> float:
            return math.inf if (guard and self._trial_tainted(e)) else self._objective(e["J"], e["r"])

        best = min(self._plan, key=_f)
        f_new = _f(best)
        f_old = self._objective(self._center["J"], self._center["r"])
        if guard and all(self._trial_tainted(e) for e in self._plan):
            self._robust["rejected_trials"] += 1
        c = np.asarray(self._center["u"])
        step = float(np.linalg.norm(np.asarray(best["u"]) - c))
        frozen = self._frozen_now()
        if f_new < f_old:
            rel = (f_old - f_new) / max(abs(f_old), 1e-300)
            self._center = self._new_center(best)
            self._iter += 1
            if self._mode == "gn":
                self._mu = max(self._mu / 3.0, 1e-10)
            self._radius = min(1.0, max(self._radius, 2.0 * step))
            if f_new <= 1e-28:
                self._finish("converged", "zero_objective")
                return
            small = rel < self.ftol or step < self.xtol
            if frozen:
                # 고정 열이 있는 반복: 작은 단계를 수렴 근거로 세지 않는다(정체로만 센다). 새 중심에서 전체 스텐실
                self._small_steps = 0
                if small and self._stall_limit_reached():
                    return
            else:
                self._small_steps = self._small_steps + 1 if small else 0
                if self._small_steps >= 2:
                    self._finish("converged", "small_steps")
                    return
            self._plan_stencil()
        else:
            if self._mode == "gn":
                self._mu *= 4.0
                self._radius = max(step * 0.5, 1e-12)
            else:
                self._radius = max(min(self._radius, step) * 0.25, 0.0)
            if self._radius < self.xtol or self._mu > 1e10:
                self._converged_or_stall("radius_collapsed")
                return
            self._plan_trial()

    # 고정 열(설계 검토 I2-b)
    def _frozen_now(self) -> list[int]:
        m = self._model
        if self._mode != "gn" or not m or m.get("kind") != "gn":
            return []
        return [int(i) for i in m.get("frozen", [])]

    def _stall_limit_reached(self) -> bool:
        """정체 1회를 센다. 고정이 `frozen_max_stalls`회 연속 풀리지 않았으면 사유 `frozen`으로 끝내고 True."""
        self._frozen_streak += 1
        self._robust["frozen_stalls"] += 1
        if self._frozen_streak > self.frozen_max_stalls:
            self._finish("frozen", "frozen")
            return True
        return False

    def _converged_or_stall(self, detail: str) -> None:
        """수렴으로 끝날 상황(`detail` = 그 판정). 고정 열이 없으면 `converged`. 있으면 정체로 세고 같은 중심에서 고정 변수만
        줄인 간격으로 다시 잰다."""
        frozen = self._frozen_now()
        if not frozen:
            self._finish("converged", detail)
            return
        self._small_steps = 0
        if self._stall_limit_reached():
            return
        self._plan_stencil(only=frozen)

    def _finish(self, reason: str, detail: str) -> None:
        self._phase = "done"
        self._plan = []
        self._stop_reason = reason
        self._stop_detail = detail

    def suggest_stop(self) -> StopSignal:
        if self._phase == "done" and not self._pending_initial:
            return StopSignal(stop=True, reason="converged" if self._stop_reason == "converged" else "exhausted",
                              detail=self._stop_detail)
        return StopSignal(stop=False, reason="none")

    def diagnostics(self) -> dict[str, Any]:
        """(1.7) 단계 통계(plugins.md §4.1, JSON 직렬화 가능). 엔진이 단계 종료 시 결과 `optimizer_stats`에 그대로 기록한다.
        관찰 전용 — 상태·ask 수열을 바꾸지 않는다."""
        rb = self._robust
        detail = self._stop_detail if self._phase == "done" else ""
        m = self._model
        last_jac_frozen = bool(m and m.get("kind") == "gn" and m.get("frozen"))
        # 마지막 반복의 스칼라 전환(벌점 중심·쓸 열 없음). 잔차가 없어 영구 스칼라 모드(_gn_off)인 것은 정상 동작
        last_scalar_fallback = self._mode == "scalar" and not self._gn_off
        degraded = detail != "zero_objective" and (detail == "frozen" or last_scalar_fallback or last_jac_frozen)
        return {
            "iterations": int(self._iter),
            "retries": int(rb["retries"]),
            "frozen_columns": int(rb["frozen_columns"]),
            "frozen_stalls": int(rb["frozen_stalls"]),
            "scalar_fallbacks": int(rb["scalar_fallbacks"]),
            "rejected_trials": int(rb["rejected_trials"]),
            "final_radius": float(self._radius),
            "degraded": bool(degraded),
        }

    def stop_detail(self) -> str:
        """내부 종료 사유(엔진 `stage end` 로그의 `opt_stop`): `converged`·`max_iter`·`frozen`, 아직 끝나지 않았으면 `none`
        (그때는 엔진이 단계를 끝낸 것이고 엔진 사유 budget·wall_time·stagnation은 같은 줄의 `reason=`에 있다). 상태 값
        `exhausted`(1.0.0부터 `max_iter` 소진에 쓰는 값, 상태 호환 때문에 그대로 둔다)는 `max_iter`로 낸다. `converged`는
        `StopSignal.detail`의 수렴 계열 7개(`small_steps` … `no_variables`)를 묶은 값이다(plugins.md §4.1)."""
        return "max_iter" if self._stop_reason == "exhausted" else str(self._stop_reason)

    # ---- 상태 ----
    def _state_impl(self) -> dict[str, Any]:
        return {
            "phase": self._phase, "plan": _plain(self._plan), "center": _plain(self._center),
            "radius": self._radius, "mu": self._mu, "mode": self._mode, "model": _plain(self._model),
            "iter": self._iter, "small_steps": self._small_steps, "stop_reason": self._stop_reason,
            "stop_detail": self._stop_detail, "gn_off": self._gn_off, "robust": dict(self._robust),
            "fd_scale": list(self._fd_scale),
            "frozen_streak": self._frozen_streak, "reuse": list(self._reuse),
        }

    def _restore_impl(self, data: Mapping[str, Any]) -> None:
        self._reset_impl()
        if not data:
            return
        self._phase = data["phase"]
        self._plan = [dict(e, theta=dict(e["theta"])) for e in data["plan"]]
        self._center = dict(data["center"]) if data["center"] is not None else None
        self._radius = float(data["radius"])
        self._mu = float(data["mu"])
        self._mode = data["mode"]
        self._model = data["model"]
        self._iter = int(data["iter"])
        self._small_steps = int(data["small_steps"])
        self._stop_reason = data["stop_reason"]
        # 1.7 이전 상태(키 없음): 묶음 값에서 정할 수 있는 것만 채운다(수렴 세부 사유는 알 수 없어 빈 문자열)
        legacy = {"exhausted": "max_iter", "frozen": "frozen"}.get(self._stop_reason, "")
        self._stop_detail = str(data.get("stop_detail", legacy))
        self._gn_off = bool(data.get("gn_off", self._mode == "scalar"))  # 1.0.0 상태: scalar 는 영구였다
        # 폴백 격리가 있던 1.1.0 개발판 상태: 오염 표시를 벌점으로 되돌리고 폴백 키·집계를 버린다
        for e in [*self._plan, *([self._center] if self._center is not None else [])]:
            if "pen" in e:
                e["bad"] = bool(e.pop("pen"))
            e.pop("fb", None)
        self._robust.update({k: int(v) for k, v in dict(data.get("robust", {})).items() if k in self._robust})
        self._fd_scale = [float(v) for v in data.get("fd_scale", [])]
        self._frozen_streak = int(data.get("frozen_streak", 0))
        self._reuse = [int(i) for i in data.get("reuse", [])]


def _plain(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_plain(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, np.generic):
        return obj.item()
    return obj


def _quad_features(P: np.ndarray, full: bool) -> np.ndarray:
    n, d = P.shape
    cols = [np.ones(n)]
    cols += [P[:, i] for i in range(d)]
    if full:
        for i in range(d):
            for j in range(i, d):
                cols.append(P[:, i] * P[:, j])
    else:
        cols += [P[:, i] ** 2 for i in range(d)]
    return np.column_stack(cols)


def _unpack_quad(coef: np.ndarray, d: int, full: bool) -> tuple[np.ndarray, np.ndarray]:
    g = coef[1 : 1 + d].copy()
    H = np.zeros((d, d))
    k = 1 + d
    if full:
        for i in range(d):
            for j in range(i, d):
                if i == j:
                    H[i, i] = 2.0 * coef[k]
                else:
                    H[i, j] = H[j, i] = coef[k]
                k += 1
    else:
        for i in range(d):
            H[i, i] = 2.0 * coef[k + i]
    return g, H


def _trust_step(g: np.ndarray, H: np.ndarray, radius: float) -> np.ndarray:
    """min gᵀp + ½pᵀHp, ‖p‖ ≤ radius (고유분해 + μ 이분)."""
    d = len(g)
    if d == 0 or not np.all(np.isfinite(g)) or not np.all(np.isfinite(H)):
        return np.zeros(d)
    Hs = 0.5 * (H + H.T)
    lam, Q = np.linalg.eigh(Hs)
    gq = Q.T @ g
    gn = float(np.linalg.norm(g))
    if gn <= 1e-300:
        return np.zeros(d)

    def step(mu: float) -> np.ndarray:
        return -(Q @ (gq / (lam + mu)))

    lam_min = float(lam.min())
    if lam_min > 1e-14 * max(1.0, float(np.abs(lam).max())):
        p = step(0.0)
        if np.linalg.norm(p) <= radius:
            return p
    lo = max(0.0, -lam_min) + 1e-14 * max(1.0, float(np.abs(lam).max()))
    hi = lo + gn / max(radius, 1e-300) + float(np.abs(lam).max()) + 1.0
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if np.linalg.norm(step(mid)) > radius:
            lo = mid
        else:
            hi = mid
    p = step(hi)
    if not np.all(np.isfinite(p)):
        p = -g / gn * radius
    return p
