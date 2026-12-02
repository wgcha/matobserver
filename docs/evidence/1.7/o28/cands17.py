"""후보 구조를 RUN 몽키패치로 구현. 사용: python cands.py <cand> <case> [...]  (결과를 results.jsonl에 덧붙임)"""
import sys, json, math, tempfile, time
from dataclasses import replace as _rep
from pathlib import Path
sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim"); sys.path.insert(0, __import__("os").environ.get("MO_SCRATCH", ".") + "/o28"); sys.path.insert(0, __import__("os").environ.get("MO_SCRATCH", ".") + "/plan17/o28c")
import numpy as np
import cmp_g2 as G
import g2_seeds as GB
from common import build_o28, summarize
import variants as V
from matobserver.core.types import ParamSpace
from matobserver.engine import run as RUN
from matobserver.engine import run_calibration

_run_stage, _joint = RUN.run_stage, RUN._joint_stage
OPT = {"mode": "base", "e_rel": None, "starts": 1}
CFG = {}

def _e_params(prep, theta, rel):
    out = []
    for p in prep.space.params:
        if p.stage == "elastic" and not p.name.startswith("_test.") and p.name.endswith(".E"):
            e1 = float(theta[p.name])
            lo, hi = (p.lower, p.upper) if rel is None else (max(p.lower, e1 * (1 - rel)), min(p.upper, e1 * (1 + rel)))
            out.append(_rep(p, lower=lo, upper=hi, initial=min(max(e1, lo), hi)))
    return out

def _k0_init(space, base, ev):
    prep = ev.prep
    rec0 = ev.evaluate(base, "elastic", elastic_only=True); ev.finish(rec0, is_best=False)
    logs = []
    for tc in prep.tests:
        if tc.rw_override and float(tc.rw_override.get("elastic", 1.0)) == 0.0:
            continue
        for rc in tc.runs:
            for (rid, rk), p in rec0.pairs.items():
                if rid == rc.run.run_id and p.k0_exp and p.k0_sim:
                    logs.append(math.log(p.k0_exp / p.k0_sim))
    ratio = math.exp(float(np.mean(logs))) if logs else 1.0
    th = dict(base)
    for p in space.params:
        th[p.name] = min(max(float(base[p.name]) * ratio, p.lower), p.upper)
    rec1 = ev.evaluate(th, "elastic", elastic_only=True); ev.finish(rec1, is_best=True)
    return RUN.StageResult("elastic", space.names(), space, rec1, 2, 0, "converged", [rec0.objective, rec1.objective], ("k0_ratio", "0"))

def run_stage(stage, space, opt_spec, base_theta, cap, ev, services, spec, t_start, wall, first_stage, total_offset, total_budget, **kw):
    mode = OPT["mode"]
    if kw.get("record_stage") == "joint" or not ev.prep.has_plastic:
        return _run_stage(stage, space, opt_spec, base_theta, cap, ev, services, spec, t_start, wall, first_stage, total_offset, total_budget, **kw)
    if stage == "elastic" and mode == "two_k0":
        return _k0_init(space, base_theta, ev)
    if stage == "plastic" and mode in ("two_k0", "two_el"):
        ep = _e_params(ev.prep, base_theta, OPT["e_rel"])
        pl = [_rep(p, initial=float(base_theta[p.name])) for p in space.params]
        names = {p.name for p in ep + pl}
        sp = ParamSpace(tuple(ep + pl), tuple(c for c in ev.prep.space.constraints if all(n in names for n in c.params)))
        if OPT.get("lsq"):
            opt_spec = (opt_spec[0], {**dict(opt_spec[1] or {}), **OPT["lsq"]})
        return _run_stage("plastic", sp, opt_spec, base_theta, cap, ev, services, spec, t_start, wall, first_stage, total_offset, total_budget)
    if stage == "plastic" and mode == "multistart" and any(p.name.endswith(".eps0") for p in space.params):
        n = OPT["starts"]; used = 0; best = None; tot_failed = 0
        for i, (fe, fn) in enumerate([(1, 0), (4, 0.08), (0.25, -0.08), (4, -0.08), (0.25, 0.08)][:n]):
            c = max(1, (cap - used) // (n - i))
            ps = []
            byn = {p.name: p for p in space.params}
            for p in space.params:
                v = float(p.initial)
                slot, nm = p.name.rsplit(".", 1)
                if i > 0 and nm == "eps0": v = v * fe
                if i > 0 and nm == "n": v = v + fn
                if i > 0 and nm == "K" and f"{slot}.eps0" in byn and f"{slot}.n" in byn:  # σ_y 유지
                    e0, n0 = float(byn[f"{slot}.eps0"].initial), float(byn[f"{slot}.n"].initial)
                    v = v * e0 ** n0 / (e0 * fe) ** (n0 + fn)
                ps.append(_rep(p, initial=min(max(v, p.lower), p.upper)))
            sp = ParamSpace(tuple(ps), space.constraints)
            bt = {**base_theta, **{p.name: p.initial for p in ps}}
            sr = _run_stage(stage, sp, opt_spec, bt, c, ev, services, spec, t_start, wall, first_stage, total_offset + used, total_budget)
            used += sr.evaluations; tot_failed += sr.failed
            if best is None or (sr.best is not None and RUN._better(sr.best, best.best)):
                best = sr
        best.evaluations = used; best.failed = tot_failed
        return best
    if stage == "plastic" and mode == "seq":
        # 1) eps0 고정(K·n만) 2) 전체
        p1 = tuple(p for p in space.params if not p.name.endswith(".eps0"))
        if 0 < len(p1) < len(space.params):
            n1 = {p.name for p in p1}
            c1 = max(1, int(cap * OPT.get("frac", 0.4)))
            s1 = _run_stage(stage, ParamSpace(p1, tuple(c for c in space.constraints if all(n in n1 for n in c.params))), opt_spec, base_theta, c1, ev, services, spec, t_start, wall, first_stage, total_offset, total_budget)
            if s1.best is not None and s1.best.valid:
                bt = {**base_theta, **{n: s1.best.theta[n] for n in s1.names}}
                sp = ParamSpace(tuple(_rep(p, initial=float(bt[p.name])) for p in space.params), space.constraints)
                s2 = _run_stage(stage, sp, opt_spec, bt, max(1, cap - s1.evaluations), ev, services, spec, t_start, wall, False, total_offset + s1.evaluations, total_budget)
                s2.evaluations += s1.evaluations; s2.failed += s1.failed
                if s2.best is None or not RUN._better(s2.best, s1.best):
                    pass
                return s2
    if stage == "plastic" and OPT.get("lsq"):
        opt_spec = (opt_spec[0], {**dict(opt_spec[1] or {}), **OPT["lsq"]})
    return _run_stage(stage, space, opt_spec, base_theta, cap, ev, services, spec, t_start, wall, first_stage, total_offset, total_budget, **kw)

def joint(prep, ev, services, spec, theta, plastic, cap, t_start, wall, used, n_budget):
    if OPT["mode"] == "jointall":
        cap = n_budget - used
    return _joint(prep, ev, services, spec, theta, plastic, cap, t_start, wall, used, n_budget)

CANDS = {
    "base": dict(mode="base"),
    "v12": dict(mode="base", V1=True, V2=True),
    "v1": dict(mode="base", V1=True),
    "v2": dict(mode="base", V2=True),
    "jointall": dict(mode="jointall"),
    "jointall_e20": dict(mode="jointall", cfg={"engine.stages.joint.e_bound_rel": 0.2}),
    "rad10": dict(mode="base", lsq={"initial_radius": 0.1}),
    "rad05": dict(mode="base", lsq={"initial_radius": 0.05}),
    "seq": dict(mode="seq"),
    "ms2": dict(mode="multistart", starts=2),
    "ms3": dict(mode="multistart", starts=3),
    "ms3_v12": dict(mode="multistart", starts=3, V1=True, V2=True),
    "two_k0": dict(mode="two_k0", e_rel=None, cfg={"engine.stages.joint.enabled": False}),
    "two_k0r": dict(mode="two_k0", e_rel=None, lsq={"initial_radius": 0.1}, cfg={"engine.stages.joint.enabled": False}),
    "two_el": dict(mode="two_el", e_rel=None, cfg={"engine.stages.joint.enabled": False}),
    "two_el_e20": dict(mode="two_el", e_rel=0.2, cfg={"engine.stages.joint.enabled": False}),
    "two_el_e5": dict(mode="two_el", e_rel=0.05, cfg={"engine.stages.joint.enabled": False}),
    "two_el_v12": dict(mode="two_el", e_rel=None, V1=True, V2=True, cfg={"engine.stages.joint.enabled": False}),
}

def install(name):
    c = CANDS[name]
    OPT.update(mode=c["mode"], e_rel=c.get("e_rel"), starts=c.get("starts", 1), lsq=c.get("lsq"))
    CFG.clear(); CFG.update(c.get("cfg", {}))
    G.CFG.clear(); G.CFG.update(CFG)
    RUN.run_stage = run_stage; RUN._joint_stage = joint
    V.install(V1=c.get("V1", False), V2=c.get("V2", False))

def stage_info(res):
    t = res["metadata"]["termination"]
    return {k: t.get(k) for k in ("final_stage", "evaluations", "reason") if k in t}

def case(name):
    """반환 dict (핵심 수치)."""
    p = name.split(":")
    k = p[0]
    with tempfile.TemporaryDirectory(prefix="mo_c_") as td:
        if k == "o28":
            budget = int(p[1]) if len(p) > 1 else 300
            extra = {kv.split('=')[0]: float(kv.split('=')[1]) for kv in p[2].split(',')} if len(p) > 2 else {}
            spec, svc, mats = build_o28(td, budget=budget, cfg={**CFG, **extra})
            res = run_calibration(spec, svc)
            s = summarize(res, mats)
            return {"Ea": s["a"][0], "ta": s["a"][1], "Eb": s["b"][0], "tb": s["b"][1], "J": s["J"], "Jst": s["Jst"]}
        if k == "o23":  # o23:model:hd:noise:seed[:n]
            r = G.run_cyl(p[1], float(p[3]), int(p[4]), hd=float(p[2]), mu_true=0.1, mu_mode="fixed", barrel=False, root=td, n=(int(p[5]) if len(p) > 5 else None))
            return {"E": round(r["E_err"], 4), "tab": round(r["tab_err"], 4), "J": round(r["J"], 5), "ratio": round(r["J"] / r["J_true"], 3)}
        if k == "o24":  # o24:mu:noise:seed
            r = G.run_cyl("mat024_table", float(p[2]), int(p[3]), hd=1.0, mu_true=float(p[1]), mu_mode="identify", barrel=True, root=td)
            return {"E": round(r["E_err"], 4), "tab": round(r["tab_err"], 4), "dmu": round(r["mu_err"], 4), "ratio": round(r["J"] / r["J_true"], 3), "dec": r["decision"]}
        if k == "o27":  # o27:model:noise:seed
            r = G.run_o27(p[1], float(p[2]), int(p[3]), root=td)
            return {"E": round(r["E_err"], 4), "tab": round(r["tab_err"], 4), "dmu": round(r["mu_err"], 4), "ratio": round(r["J"] / r["J_true"], 3)}
        if k == "o5":  # o5:model:noise:seed
            r = GB.run_one(p[1], float(p[2]), int(p[3]), root=Path(td), cfg=dict(CFG))
            return {"E": round(r["E_err"], 4), "tab": round(r["tab_err"], 4), "J": round(r["J"], 5), "ratio": round(r["J"] / r["J_true"], 3), "fs": r["final_stage"]}
    raise SystemExit(name)

if __name__ == "__main__":
    cand = sys.argv[1]
    install(cand)
    for cs in sys.argv[2:]:
        t = time.time()
        try:
            out = case(cs)
        except Exception as e:
            out = {"error": repr(e)[:300]}
        line = json.dumps({"cand": cand, "case": cs, **out, "t": round(time.time() - t, 1)})
        print(line, flush=True)
        with open(__import__("os").environ.get("MO_SCRATCH", ".") + "/plan17/o28_results.jsonl", "a") as f:
            f.write(line + "\n")
