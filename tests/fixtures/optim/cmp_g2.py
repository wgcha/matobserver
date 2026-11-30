"""G2-압축 실행기 (module-boundaries.md §5.3 O-22–O-28·O-37). 픽스처 = compression/g2_compression.json.

각 함수는 잡 하나를 `run_calibration`으로 돌리고 판정용 수치(E·테이블·μ 오차, J/J(참값), 경고)를 돌려준다.
테이블 오차 = 유효 범위 안 테이블 노드 응력의 Swift 참값 대비 최대 상대오차.
"""

from __future__ import annotations

import math
import tempfile
from pathlib import Path
from typing import Any

import numpy as np

import mo_cmp_doubles as CD
import mo_optim_doubles as D
from matobserver.core.config import Config
from matobserver.engine import run_calibration
from matobserver.engine.context import preprocess
from matobserver.engine.evaluate import Evaluator

F = CD.FIX
MAT = F["material"]
SEEDS = CD.SEEDS


def _svc(root: Path, cfg: dict | None = None):
    return D.FakeServices(Path(root), CD.make_registry(), Config(cfg or {}))


def _ref():
    return D.reference(nu=MAT["nu"], rho=MAT["rho"])


# testspec.md §8.3 정칙화 기준 기울기 s_ref = σ_y/max_strain 은 압축(max_strain ≈ 0.5)에서 기본 w = 0.01의 J_reg가 데이터 J를
# 수백 배 압도한다(무잡음 테이블 오차 27%). G2-압축 테이블 잡은 슬롯 옵션 smoothing_weight = 0 (계약 미해결 보고).
TABLE_OPTS = {"smoothing_weight": 0.0}


def slot_input(model: str, name: str = "body", **kw) -> dict:
    s = {"slot": name, "role": "identify", "material_model": model, "reference": _ref(), **kw}
    if model == "mat024_table":
        s["options"] = {**TABLE_OPTS, **dict(kw.get("options") or {})}
    return s


def table_err(slot_res: dict, swift_p, *, use_valid=True) -> float:
    tb = slot_res["card_blocks"]["table"]
    ep = np.array([r["plastic_strain"] for r in tb])
    sg = np.array([r["true_stress"] for r in tb])
    lim = slot_res["valid_range"]["max_plastic_strain"] if (use_valid and slot_res.get("valid_range")) else ep[-1]
    m = ep <= lim * (1 + 1e-9)
    return float(np.max(np.abs(sg[m] / CD.swift(ep[m], *swift_p) - 1)))


def cyl_test(key, *, hd, mu_true, strain_max, noise, seed, root, barrel=True, friction=None, C=None, E=None,
             swift_p="default", n=None, D0=None, manifest_kw=None, x_cap=None, cmp_opts=None):
    D0 = D0 or F["cylinder"]["D0"]
    h0 = hd * D0
    C = F["compliance_m_per_n"] if C is None else C
    swift_p = tuple(MAT["swift"]) if swift_p == "default" else swift_p
    x, Fv, Dt, Dn, ep_end = CD.cmp_curve(E=E or MAT["E"], swift_p=swift_p, D0=D0, h0=h0, mu=mu_true,
                                         strain_max=strain_max, noise=noise, seed=seed, C=C,
                                         n=n or F["raw_points"], opts=cmp_opts)
    run = CD.cmp_run(f"{key}r", x, Fv, dims={"height": h0, "diameter": D0}, barrel=(Dn if barrel else None))
    man = CD.cmp_manifest(model="axisym", compliance=(C if C else None), barrel=barrel, **(manifest_kw or {}))
    t = CD.cmp_test(key, [run], man, {"kind": "cylinder"}, store_dir=Path(root), friction=friction)
    return t, {"D_true": Dt, "eps_p_end": ep_end, "h0": h0, "D0": D0}


def j_true(spec, svc, truth_theta: dict[str, float]) -> float:
    ev = Evaluator(preprocess(spec, svc), svc, spec.solver[0], spec.solver[1], 60)
    return ev.evaluate(truth_theta, "plastic", elastic_only=False).J


def run_o22(noise: float, seed: int, *, root=None) -> dict[str, Any]:
    root = Path(root or tempfile.mkdtemp())
    c = F["o22"]
    t, _ = cyl_test("t1", hd=c["h_over_D"], mu_true=c["mu"], strain_max=c["strain_max"], noise=noise, seed=seed,
                    root=root, barrel=False, friction={"mode": "fixed", "value": c["mu"]}, swift_p=None)
    slot = {"slot": "body", "role": "identify", "material_model": "mat001", "reference": _ref()}
    spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}), solver=("surrogate_compression", {}))
    res = run_calibration(spec, _svc(root))
    return {"res": res, "E_err": res["slots"][0]["card_blocks"]["elastic"]["youngs_modulus"] / MAT["E"] - 1}


def _swift_truth(slot="body", E=None, swift_p=None):
    K, e0, n = swift_p or MAT["swift"]
    return {f"{slot}.E": E or MAT["E"], f"{slot}.K": K, f"{slot}.eps0": e0, f"{slot}.n": n}


def run_cyl(model: str, noise: float, seed: int, *, hd: float, mu_true: float, mu_mode: str, barrel: bool,
            strain_max: float = 0.4, root=None, budget: int = 160, cfg=None, with_truth=True) -> dict[str, Any]:
    """O-23(μ 고정)·O-24(μ 식별 + 배럴링)·O-25(μ 식별, 배럴링 없음)."""
    root = Path(root or tempfile.mkdtemp())
    fr = {"mode": "fixed", "value": mu_true} if mu_mode == "fixed" else {"mode": "identify"}
    t, info = cyl_test("t1", hd=hd, mu_true=mu_true, strain_max=strain_max, noise=noise, seed=seed, root=root,
                       barrel=barrel, friction=fr)
    slot = slot_input(model)
    spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}), solver=("surrogate_compression", {}),
                       max_evaluations=budget)
    svc = _svc(root, cfg)
    res = run_calibration(spec, svc)
    s = res["slots"][0]
    out: dict[str, Any] = {"res": res, "E_err": s["card_blocks"]["elastic"]["youngs_modulus"] / MAT["E"] - 1,
                           "tab_err": table_err(s, MAT["swift"]), "J": res["metadata"]["residuals"]["J"],
                           "eps_p_true": info["eps_p_end"]}
    tm = res["metadata"]["tests"][0]
    if mu_mode != "fixed":
        fr_ = tm["friction"]
        out["mu"] = fr_["value"]
        out["mu_err"] = abs(fr_["value"] - mu_true)
        out["decision"] = (fr_.get("check") or {}).get("decision")
    post = res["metadata"]["identifiability"]["post_fit"]
    fd = [p["friction"] for p in post if "friction" in p]
    out["friction_diag"] = fd[0] if fd else None
    out["codes"] = sorted({w["code"] for w in res["metadata"]["warnings"]})
    out["recs"] = [r["action"] for r in res["metadata"]["identifiability"]["recommendations"]]
    if with_truth:
        truth_spec = D.make_spec([t], [{"slot": "body", "role": "identify", "material_model": "mat024_coeff",
                                        "reference": _ref()}], solver=("surrogate_compression", {}))
        th = _swift_truth()
        if mu_mode != "fixed":
            th["_test.t1.mu"] = mu_true
        out["J_true"] = j_true(truth_spec, svc, th)
    return out


def run_o26(case: str, noise: float, seed: int = 1, *, root=None, budget: int = 40) -> dict[str, Any]:
    """μ 민감도 체크 판정 픽스처 (testspec.md §8.4): E 고정 70 GPa, Swift 참값 initial, μ_true 0.1, max_slope."""
    root = Path(root or tempfile.mkdtemp())
    c = F["o26"]
    cc = c["cases"][case]
    t, info = cyl_test("t1", hd=cc["h_over_D"], mu_true=c["mu_true"], strain_max=cc["strain_max"], noise=noise,
                       seed=seed, root=root, barrel=False, friction={"mode": "identify"}, C=0.0, E=c["E"],
                       swift_p=tuple(c["swift"]), D0=c["D0"])
    K, e0, n = c["swift"]
    slot = {"slot": "body", "role": "identify", "material_model": "mat024_coeff", "reference": _ref(),
            "params": {"E": {"fixed_value": c["E"]}, "K": {"initial": K}, "eps0": {"initial": e0}, "n": {"initial": n}}}
    spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}), solver=("surrogate_compression", {}),
                       max_evaluations=budget)
    svc = _svc(root)
    res = run_calibration(spec, svc)
    tm = res["metadata"]["tests"][0]
    return {"res": res, "check": tm["friction"]["check"], "friction": tm["friction"], "svc": svc, "spec": spec}
