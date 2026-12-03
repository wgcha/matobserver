"""G2-압축 실행기 (module-boundaries.md §5.3 O-22–O-28·O-37·O-40). 픽스처 = compression/g2_compression.json.

각 함수는 잡 하나를 `run_calibration`으로 돌리고 판정용 수치(E·테이블·μ 오차, J/J(참값), 경고)를 돌려준다.
테이블 오차 = 유효 범위 안 테이블 노드 응력의 Swift 참값 대비 최대 상대오차.

(1.6) 판정은 **기본 설정**(module-boundaries.md §5.3 G2-압축 주): 잡 설정·슬롯 옵션으로 `alignment.max_slope_*`·
`smoothing_weight`·`first_node_strain`을 바꾸지 않고, 곡선은 MatNexus `/curve` 상한(`matnexus.curve_max_points`)과 같은
5000점(`raw_points`)으로 준다. 2000점 변형은 `n` 인자(O-39 점 수 민감도).

`root`가 없으면 `tempfile.TemporaryDirectory`로 만들고 실행 후 지운다(1.4–1.5 픽스처의 임시 폴더 누수 수정).

(1.7) 판정은 1.7 기본 설정(module-boundaries.md §5.3 G2 1.7 주: 출력 간격 `region`, 선택 목적 Φ, joint 하한, plastic 2구간,
`lsq` 1.1.0). `run_o28(cfg=…)`는 O-45 (a)의 `max_slope` 창 폭 변형(`alignment.max_slope_window_frac`)용 잡 설정 인자다.
"""

from __future__ import annotations

import functools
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


def with_root(fn):
    """`root=None`이면 임시 폴더를 만들어 넘기고 함수가 끝나면 지운다(결과 dict만 돌려받는 호출용)."""

    @functools.wraps(fn)
    def wrapper(*a, root=None, **kw):
        if root is not None:
            return fn(*a, root=Path(root), **kw)
        with tempfile.TemporaryDirectory(prefix="mo_g2c_") as td:
            return fn(*a, root=Path(td), **kw)

    return wrapper


def _svc(root: Path, cfg: dict | None = None):
    return D.FakeServices(Path(root), CD.make_registry(), Config({**CFG, **(cfg or {})}))


def _ref():
    return D.reference(nu=MAT["nu"], rho=MAT["rho"])


# (1.6) 기본 설정: 잡 설정·테이블 슬롯 옵션 없음(1.4–1.5의 창 0.05·smoothing 0·first_node 0.01 제거).
TABLE_OPTS: dict = dict(F.get("table_options") or {})
CFG: dict = dict(F.get("config") or {})
RAW_POINTS = int(F["raw_points"])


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


@with_root
def run_o22(noise: float, seed: int, *, root=None, n: int | None = None, cfg=None) -> dict[str, Any]:
    root = Path(root)
    c = F["o22"]
    t, _ = cyl_test("t1", hd=c["h_over_D"], mu_true=c["mu"], strain_max=c["strain_max"], noise=noise, seed=seed,
                    root=root, barrel=False, friction={"mode": "fixed", "value": c["mu"]}, swift_p=None, n=n)
    slot = {"slot": "body", "role": "identify", "material_model": "mat001", "reference": _ref()}
    spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}), solver=("surrogate_compression", {}))
    res = run_calibration(spec, _svc(root, cfg))
    return {"res": res, "E_err": res["slots"][0]["card_blocks"]["elastic"]["youngs_modulus"] / MAT["E"] - 1}


def _swift_truth(slot="body", E=None, swift_p=None):
    K, e0, n = swift_p or MAT["swift"]
    return {f"{slot}.E": E or MAT["E"], f"{slot}.K": K, f"{slot}.eps0": e0, f"{slot}.n": n}


@with_root
def run_cyl(model: str, noise: float, seed: int, *, hd: float, mu_true: float, mu_mode: str, barrel: bool,
            strain_max: float = 0.4, root=None, budget: int = 160, cfg=None, with_truth=True,
            n: int | None = None) -> dict[str, Any]:
    """O-23(μ 고정)·O-24(μ 식별 + 배럴링)·O-25(μ 식별, 배럴링 없음)."""
    root = Path(root)
    fr = {"mode": "fixed", "value": mu_true} if mu_mode == "fixed" else {"mode": "identify"}
    t, info = cyl_test("t1", hd=hd, mu_true=mu_true, strain_max=strain_max, noise=noise, seed=seed, root=root,
                       barrel=barrel, friction=fr, n=n)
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


@with_root
def run_o26(case: str, noise: float, seed: int = 1, *, root=None, budget: int = 40) -> dict[str, Any]:
    """μ 민감도 체크 판정 픽스처 (testspec.md §8.4): E 고정 70 GPa, Swift 참값 initial, μ_true 0.1, max_slope."""
    root = Path(root)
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


def bending_test(key, root, *, noise, seed, slots_layers=None, mats=None, swift_p=None, E=None, C=None):
    """O-27·O-28 굽힘 시험(G2 굽힘 노이즈 모델 그대로). mats: {slot: (E, swift)}; 층상이면 slots_layers."""
    from matobserver.solvers.surrogate.beam import Section, three_point_bending

    b = F["o27"]["bending"] if slots_layers is None else {**F["o28"], **F["o28"]["bending"]}
    W, Hh, L, TL, dmax = b["width"], b["thickness"], b["span"], b["total_length"], b["d_max"]
    C = b.get("compliance_m_per_n", 1.8e-7) if C is None else C
    if slots_layers is None:
        sec = Section.from_boxes([("body", -W / 2, W / 2, 0.0, Hh)])
        unis = [CD.swift_card(E or MAT["E"], *(swift_p or MAT["swift"]))]
        man = D.make_manifest(compliance=C)
        geom = {"kind": "box", "dimensions": {"total_length": TL}}
    else:
        boxes = D.section_boxes(W, Hh, slots_layers, "z")
        sec = Section.from_boxes(boxes)
        unis = [CD.swift_card(mats[s][0], *mats[s][1]) for s in sec.slots]
        man = D.make_manifest(slots=[s for s, _ in slots_layers], compliance=C, layered_regions=True)
        geom = {"kind": "layered_box", "dimensions": {"total_length": TL}, "stack_axis": "z",
                "layers": [{"slot": s, "thickness": t} for s, t in slots_layers]}
    d = np.linspace(0.0, dmax, 300)
    Fv = three_point_bending(sec, unis, L, d).force
    if noise > 0:
        Fv = Fv + np.random.default_rng(seed).normal(0.0, noise * np.max(np.abs(Fv)), Fv.shape)
        Fv[0] = 0.0
    run = D.make_run(f"{key}r", d + C * Fv, Fv, width=W, thickness=Hh, span=L)
    return D.make_test(key, [run], man, geom, store_dir=Path(root))


@with_root
def run_o27(model: str, noise: float, seed: int, *, root=None, budget: int = 200, n: int | None = None, cfg=None,
            friction: dict | None = None) -> dict[str, Any]:
    """굽힘 box + 압축 원기둥(배럴링, μ identify) 같은 재료 슬롯, 단일 솔버 surrogate_compression.

    (1.8) `cfg` = 잡 설정 덮어쓰기(`engine.elastic_method: femu` 등), `friction` = 압축 시험 friction(기본 `{"mode": "identify"}`
    — O-27 선택 기능 경로. O-27f는 `{"mode": "fixed", "value": 0.15}` — module-boundaries.md O-49 기본 경로)."""
    root = Path(root)
    c = F["o27"]["compression"]
    tb = bending_test("t1", root, noise=noise, seed=seed)
    tc_, info = cyl_test("t2", hd=c["h_over_D"], mu_true=c["mu_true"], strain_max=c["strain_max"], noise=noise,
                         seed=seed, root=root, barrel=True, friction=(friction or {"mode": "identify"}), n=n)
    spec = D.make_spec([tb, tc_], [slot_input(model)], optimizer=("", {}), elastic_optimizer=("", {}),
                       solver=("surrogate_compression", {}), max_evaluations=budget)
    svc = _svc(root, cfg)
    res = run_calibration(spec, svc)
    s = res["slots"][0]
    tm = {t["test_key"]: t for t in res["metadata"]["tests"]}
    truth = D.make_spec([tb, tc_], [{"slot": "body", "role": "identify", "material_model": "mat024_coeff",
                                     "reference": _ref()}], solver=("surrogate_compression", {}))
    th = {**_swift_truth()}
    if (friction or {"mode": "identify"}).get("mode") == "identify":
        th["_test.t2.mu"] = c["mu_true"]
    return {"res": res, "E_err": s["card_blocks"]["elastic"]["youngs_modulus"] / MAT["E"] - 1,
            "E_err_kind": {c_["kind"]: c_["card_blocks"]["elastic"]["youngs_modulus"] / MAT["E"] - 1 for c_ in s["cards"]
                           if c_.get("kind")} if "cards" in s else {},
            "tab_err": table_err(s, MAT["swift"]), "mu": tm["t2"]["friction"]["value"],
            "mu_err": abs(tm["t2"]["friction"]["value"] - c["mu_true"]),
            "decision": (tm["t2"]["friction"].get("check") or {}).get("decision"),
            "J": res["metadata"]["residuals"]["J"], "J_true": j_true(truth, svc, th),
            "codes": sorted({w["code"] for w in res["metadata"]["warnings"]})}


def o28_spec(root, *, budget: int = 300, slots_override=None, tests=("bending", "compression"), third_slot=False):
    """O-28 잡 명세(모드 B 탄소성, 무잡음): 2슬롯 layered_box 굽힘(stack z) + 압축(stack z, 직렬).

    판정 코드 시험용 변형: `tests`로 시험을 하나만 남기거나(단일 시험 2소성 슬롯), `third_slot=True`로 슬롯 b의 층을
    b·c 둘로 나눠(c 재료 = b 참값) 3소성 슬롯을 만든다. 반환 (spec, {slot: (E, swift)}).
    """
    root = Path(root)
    c = F["o28"]
    mats = {s: (v["E"], tuple(v["swift"])) for s, v in c["slots"].items()}
    cc = c["compression"]

    def split(layers):
        out = []
        for s, t in layers:
            out += [("b", t / 2), ("c", t / 2)] if (third_slot and s == "b") else [(s, t)]
        return out

    if third_slot:
        mats["c"] = mats["b"]
    layers = split(c["layers"])
    clayers = split(cc["layers"])
    names = list(mats)
    W = c["width"]
    T_ = W
    H = cc["height"]
    from matobserver.solvers.surrogate.compression import compress_layers

    tl = []
    if "bending" in tests:
        tl.append(bending_test("t1", root, noise=0.0, seed=0, slots_layers=layers, mats=mats))
    if "compression" in tests:
        unis = {s: CD.swift_card(*mats[s][:1], *mats[s][1]) for s in mats}
        d = np.linspace(0.0, cc["strain_max"] * H, RAW_POINTS)
        Fv = compress_layers([(s, t, W * T_) for s, t in clayers], unis, "z", d, cc["mu"])["F"]
        Cc = 2.0e-8  # 교정된 압축(미교정이면 §8.5 규칙으로 압축 탄성 가중이 0이 되어 두 E가 굽힘 하나로만 정해진다)
        run = CD.cmp_run("t2r", d + Cc * Fv, Fv, dims={"height": H, "width": W, "thickness": T_})
        man = CD.cmp_manifest(model="3d", slots=names, layered=True, symmetry="quarter", barrel=False, compliance=Cc)
        geom = {"kind": "layered_box", "stack_axis": "z", "dimensions": {"width": W, "thickness": T_, "height": H},
                "layers": [{"slot": s, "thickness": t} for s, t in clayers]}
        tl.append(CD.cmp_test("t2", [run], man, geom, store_dir=root, friction={"mode": "fixed", "value": cc["mu"]}))
    slots = slots_override or [slot_input("mat024_coeff", name=s) for s in names]
    spec = D.make_spec(tl, slots, mode="B", optimizer=("", {}), elastic_optimizer=("", {}),
                       solver=("surrogate_compression", {}), max_evaluations=budget)
    return spec, mats


@with_root
def o28_preflight(*, root=None, cfg=None, **kw) -> list[tuple[str, str]]:
    """O-28 판정 코드: `preflight`가 낸 (code, severity) 목록. kw는 `o28_spec` 변형 인자."""
    from matobserver.engine.run import preflight

    spec, _ = o28_spec(root, **kw)
    return [(i.code, i.severity) for i in preflight(spec, _svc(Path(root), cfg))]


@with_root
def run_o28(*, root=None, budget: int = 300, slots_override=None, cfg=None) -> dict[str, Any]:
    """모드 B 탄소성: 2슬롯 layered_box 굽힘(stack z) + 압축(stack z, 직렬). 무잡음. (1.7) `cfg` = 잡 설정 덮어쓰기."""
    root = Path(root)
    spec, mats = o28_spec(root, budget=budget, slots_override=slots_override)
    res = run_calibration(spec, _svc(root, cfg))
    out = {"res": res}
    for s in res["slots"]:
        e_t, sw = mats[s["slot"]]
        out[s["slot"]] = {"E_err": s["card_blocks"]["elastic"]["youngs_modulus"] / e_t - 1,
                          "tab_err": table_err(s, sw)}
    return out


@with_root
def run_o37(*, root=None, budget: int = 80, noise: float = 0.0, seed: int = 0) -> dict[str, Any]:
    """C 식별 옵션: E fixed_value, 곡선에 참 C 가산(시험측 보정 없음, 해석측 x += C·F)."""
    root = Path(root)
    c = F["o37"]
    t, _ = cyl_test("t1", hd=c["h_over_D"], mu_true=c["mu"], strain_max=c["strain_max"], noise=noise, seed=seed,
                    root=root, barrel=False, friction={"mode": "fixed", "value": c["mu"]}, C=c["C_true"])
    t = CD.cmp_test("t1", t.runs, {**t.recipe.manifest, "compliance": None}, t.geometry, store_dir=root,
                    friction={"mode": "fixed", "value": c["mu"]}, compliance={"mode": "identify"})
    K, e0, n = MAT["swift"]
    slot = slot_input("mat024_coeff", params={"E": {"fixed_value": c["E"]}})
    spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}), solver=("surrogate_compression", {}),
                       max_evaluations=budget)
    res = run_calibration(spec, _svc(root))
    tm = res["metadata"]["tests"][0]
    C = tm["identified_params"]["compliance"]["value"]
    return {"res": res, "C": C, "C_err": C / c["C_true"] - 1, "compliance": res["metadata"]["compliance"][0],
            "tab_err": table_err(res["slots"][0], MAT["swift"])}


# ======================================================================================
# (1.8) 탄성 직접 산정 시험용 솔버 대역 — 운동학 선언만 바꾼 surrogate_compression + 케이스별 E 기록
# (module-boundaries.md O-51·O-55 (e)(e″) — 「가짜 운동학 선언 `end_friction = true`, 탄성 하중이 μ에 걸리지 않아도 됨」)
# ======================================================================================
from dataclasses import replace as _replace  # noqa: E402

from matobserver.core.registry import PluginEntry  # noqa: E402
from matobserver.core.types import ElasticKinematics  # noqa: E402
from matobserver.solvers.surrogate.compression import SurrogateCompressionAdapter  # noqa: E402


class KinSpy(SurrogateCompressionAdapter):
    """운동학 선언 `KIN`(None = 미선언)과 `prepare` 호출 기록(`calls` = [(test_key, case_id, {slot: E})] — 평가 순)."""

    version = "0.0.1"
    KIN: ElasticKinematics | None = ElasticKinematics("incompressible", False, False)
    calls: list = []

    def capabilities(self):
        return _replace(super().capabilities(), elastic_kinematics=self.KIN)

    def prepare(self, case, materials, workdir, mode=None, overrides=None):
        type(self).calls.append((case.test_key, case.case_id, {s: float(m.elastic.youngs_modulus)
                                                               for s, m in materials.items()}))
        return super().prepare(case, materials, workdir, mode, overrides)


class KinFrictionSpy(KinSpy):  # lsdyna 와 같은 선언 (poisson, true, true)
    name = "kin_friction"
    KIN = ElasticKinematics("poisson", True, True)
    calls: list = []


class KinShearSpy(KinSpy):  # (poisson, false, true)
    name = "kin_shear"
    KIN = ElasticKinematics("poisson", False, True)
    calls: list = []


class KinNoneSpy(KinSpy):  # 대리모델과 같은 선언 (incompressible, false, false)
    name = "kin_none"
    calls: list = []


class KinUndeclaredSpy(KinSpy):  # 1.7 이전 제3자 솔버 — 선언 없음
    name = "kin_undeclared"
    KIN = None
    calls: list = []


KIN_SOLVERS = {"kin_friction": "KinFrictionSpy", "kin_shear": "KinShearSpy", "kin_none": "KinNoneSpy",
               "kin_undeclared": "KinUndeclaredSpy"}


def kin_entries() -> list:
    return [PluginEntry("solver", n, f"cmp_g2:{c}", "0.0.1") for n, c in KIN_SOLVERS.items()]


def svc_kin(root: Path, cfg: dict | None = None):
    """운동학 대역 솔버가 등록된 서비스(기본 설정 + `cfg`)."""
    return D.FakeServices(Path(root), CD.make_registry(kin_entries()), Config({**CFG, **(cfg or {})}))


class KinCardSpy(KinSpy):
    """`render_card` 대역(card_format = lsdyna_k) — 종류별 카드 렌더링·artifact(O-57 (e)). `RENDERED` = [{neutral, slot, options}]."""

    name = "kin_card"
    calls: list = []
    RENDERED: list = []

    def capabilities(self):
        return _replace(super().capabilities(), card_format="lsdyna_k")

    def render_card(self, neutral, slot, options):
        type(self).RENDERED.append({"neutral": neutral, "slot": slot, "options": dict(options)})
        el = neutral.elastic
        rows = "".join(f"{r.plastic_strain!r},{r.true_stress!r}\n" for r in (neutral.table or ()))
        return f"*MAT_024\n$ {options.get('title')}\nE={el.youngs_modulus!r} nu={el.poisson_ratio!r}\n{rows}"


KIN_SOLVERS["kin_card"] = "KinCardSpy"
