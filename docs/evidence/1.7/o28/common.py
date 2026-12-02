import sys, tempfile, time, json
from pathlib import Path
sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim")
sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/src")
import numpy as np
import cmp_g2 as G

def stages(res):
    out = []
    for s in res["metadata"].get("stages", []):
        out.append({k: s.get(k) for k in ("stage", "evaluations", "reason", "best_J", "accepted", "theta") if k in s})
    return out

def run_o28(**kw):
    t = time.time()
    with tempfile.TemporaryDirectory(prefix="mo_o28_") as td:
        r = G.run_o28(root=td, **kw)
    r["time"] = time.time() - t
    return r

import mo_cmp_doubles as CD
import mo_optim_doubles as D
from matobserver.engine.context import preprocess
from matobserver.engine.evaluate import Evaluator
from matobserver.engine import run_calibration

def build_o28(root, *, budget=300, Cc=2.0e-8, Cb=None, slots_override=None, cfg=None, npts=None, bend_pts=300, model="mat024_coeff"):
    root = Path(root)
    c = G.F["o28"]
    mats = {s: (v["E"], tuple(v["swift"])) for s, v in c["slots"].items()}
    layers = [(s, t) for s, t in c["layers"]]
    tb = G.bending_test("t1", root, noise=0.0, seed=0, slots_layers=layers, mats=mats, C=Cb)
    cc = c["compression"]
    W = c["width"]; T_ = W; H = cc["height"]
    from matobserver.solvers.surrogate.compression import compress_layers
    unis = {s: CD.swift_card(*mats[s][:1], *mats[s][1]) for s in mats}
    d = np.linspace(0.0, cc["strain_max"] * H, npts or G.RAW_POINTS)
    clayers = [(s, t) for s, t in cc["layers"]]
    Fv = compress_layers([(s, t, W * T_) for s, t in clayers], unis, "z", d, cc["mu"])["F"]
    run = CD.cmp_run("t2r", d + Cc * Fv, Fv, dims={"height": H, "width": W, "thickness": T_})
    man = CD.cmp_manifest(model="3d", slots=[s for s, _ in layers], layered=True, symmetry="quarter", barrel=False,
                          compliance=(Cc if Cc else None))
    geom = {"kind": "layered_box", "stack_axis": "z", "dimensions": {"width": W, "thickness": T_, "height": H},
            "layers": [{"slot": s, "thickness": t} for s, t in clayers]}
    tc_ = CD.cmp_test("t2", [run], man, geom, store_dir=root, friction={"mode": "fixed", "value": cc["mu"]})
    slots = slots_override or [G.slot_input(model, name=s) for s in mats]
    spec = D.make_spec([tb, tc_], slots, mode="B", optimizer=("", {}), elastic_optimizer=("", {}),
                       solver=("surrogate_compression", {}), max_evaluations=budget)
    svc = G._svc(root, cfg)
    return spec, svc, mats

TRUTH = {"a.E": 2.5e9, "a.K": 90e6, "a.eps0": 0.01, "a.n": 0.15, "b.E": 4e9, "b.K": 150e6, "b.eps0": 0.01, "b.n": 0.12}

def summarize(res, mats):
    out = {}
    for s in res["slots"]:
        e_t, sw = mats[s["slot"]]
        out[s["slot"]] = (round(s["card_blocks"]["elastic"]["youngs_modulus"] / e_t - 1, 4), round(G.table_err(s, sw), 4))
    out["J"] = round(res["metadata"]["residuals"]["J"], 5)
    out["Jst"] = {k: round(v, 5) for k, v in res["metadata"]["residuals"]["J_stage"].items()}
    return out

def comp(rec):
    return {t["test_key"]: (round(t["per_response"][0]["elastic"] or 0, 5), round(t["per_response"][0]["plastic"] or 0, 5)) for t in rec.per_test}

from dataclasses import replace as _rep
from matobserver.core.types import ParamSpace
from matobserver.engine import run as RUN
import time as _time

class Harness:
    def __init__(self, td, **kw):
        self.spec, self.svc, self.mats = build_o28(td, **kw)
        self.prep = preprocess(self.spec, self.svc)
        self.ev = Evaluator(self.prep, self.svc, self.spec.solver[0], self.spec.solver[1], 60)
        self.t0 = _time.monotonic()
    def J(self, th, elastic_only=False):
        return self.ev.evaluate(th, "x", elastic_only=elastic_only, record=False)
    def stage(self, st, base, init=None, cap=150, opt=None, names=None):
        sub = RUN._subset(self.prep.space, st)
        ps = [(_rep(p, initial=float(init[p.name])) if init and p.name in init else p) for p in sub.params if names is None or p.name in names]
        sub = ParamSpace(tuple(ps), sub.constraints if names is None else ())
        th = dict(base)
        if init: th.update({p.name: p.initial for p in ps})
        sr = RUN.run_stage(st, sub, opt or RUN._stage_optimizer(self.spec, self.svc.config, st), th, cap, self.ev, self.svc, self.spec, self.t0, 1e9, False, 0, 300)
        out = dict(base); out.update({n: sr.best.theta[n] for n in sr.names})
        return out, sr
    def joint(self, theta, sr, cap=60):
        jr = RUN._joint_stage(self.prep, self.ev, self.svc, self.spec, theta, sr, cap, self.t0, 1e9, 0, 300)
        out = dict(theta)
        if jr.accepted: out.update({n: jr.best.theta[n] for n in jr.names})
        return out, jr

def swift_err(th, slot, epmax):
    # table err equivalent: max rel err of swift curve vs truth on [0, epmax]
    ep = np.concatenate([[0.0], np.geomspace(1e-4, epmax, 60)])
    f = lambda K, e0, n: K * (e0 + ep) ** n
    t = f(TRUTH[slot + ".K"], TRUTH[slot + ".eps0"], TRUTH[slot + ".n"])
    return float(np.max(np.abs(f(th[slot + ".K"], th[slot + ".eps0"], th[slot + ".n"]) / t - 1)))
EP = {"a": 0.357, "b": 0.237}
def rep(tag, th, sr=None, h=None):
    s = f"{tag}: Ea {th['a.E']/2.5e9-1:+.4f} Eb {th['b.E']/4e9-1:+.4f} tab a {swift_err(th,'a',EP['a']):.4f} b {swift_err(th,'b',EP['b']):.4f}"
    if sr is not None: s += f" | J {sr.best.J:.5f} n {sr.evaluations} {sr.reason}"
    s += " | " + " ".join(f"{k.split('.')[0]}.{k.split('.')[1]}={v:.4g}" for k, v in th.items() if not k.endswith(".E"))
    print(s, flush=True)
