"""Monkeypatch variants of the elastic-stage alignment."""
import math
from dataclasses import replace
import numpy as np
from matobserver.engine import alignment as AL
_orig = AL.align_sim
STATE = {"V1": False, "V2": False}

def _fit_hi_force_window(test, cfg):
    hi = float(AL.cget(cfg, "alignment.toe_fit_hi"))
    reach = np.nonzero(test.y >= hi * test.F_peak)[0]
    return float(test.x[reach[0]]) if reach.size else None

def region_v2(test, cfg):
    reg = test.region
    xh = _fit_hi_force_window(test, cfg)
    if xh is None: return reg
    el = reg == "elastic"
    keep = el & (test.grid <= xh)
    if int(np.sum(keep)) < int(AL.cget(cfg, "alignment.elastic_min_raw_points")): return reg
    out = np.array(reg, dtype=object).copy(); out[el & ~keep] = "excluded"
    return out

def align_sim(test, sim, cfg, *, quasi_static=True, sim_compliance=None, elastic_only=False):
    if elastic_only and STATE["V1"] and test.toe_method == "max_slope" and test.x_toe_fit_hi is not None \
            and sim is not None and len(np.asarray(sim.x)) >= 2:
        norm = AL.normalize(sim.x, sim.y, cfg, is_test=False, sim_compliance=sim_compliance)
        ratio = float(AL.cget(cfg, "alignment.contact_force_ratio"))
        m = (norm.x <= test.x_toe_fit_hi + test.x0) & (norm.y >= ratio * test.F_peak)
        if int(np.sum(m)) >= 3:
            k, b = np.polyfit(norm.x[m], norm.y[m], 1)
            x0 = -b / k
            xs = norm.x - x0; keep = xs > 0
            xs = np.concatenate([[0.0], xs[keep]]); ys = np.concatenate([[0.0], norm.y[keep]])
            grid = test.grid
            inr = (grid >= xs[0]) & (grid <= xs[-1])
            f_sim = np.where(inr, np.interp(grid, xs, ys), np.nan)
            span = test.X_u - test.X_l
            s = max(0.0, (test.X_u - float(xs[-1])) / span) if span > 0 else 0.0
            return AL.AlignedPair(grid, test.f_exp, f_sim, AL.elastic_stage_region(test, cfg), float(min(s, 1.0)), inr,
                                  test.X_l, test.X_u, test.x_e, float(xs[-1]), test.k0, float(k), xs, ys, x0_sim=float(x0))
    p = _orig(test, sim, cfg, quasi_static=quasi_static, sim_compliance=sim_compliance, elastic_only=elastic_only)
    if elastic_only and STATE["V2"] and test.toe_method != "max_slope":
        p = replace(p, region=region_v2(test, cfg))
    return p

def install(V1=False, V2=False):
    STATE.update(V1=V1, V2=V2)
    AL.align_sim = align_sim
