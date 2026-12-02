"""전체 식별(O-23 구성) — 1.7 후보 H1(+H2) 몽키패치 대 현행. 사용: ident17.py <mode:old|new> <material> <strain> <path> <seeds,..> [sigma]"""
import sys, math, json, time
sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim")
sys.path.insert(0, __import__("os").environ.get("MO_SCRATCH", ".") + "/plan17")
import numpy as np
import cmp_g2_lttb as L
from matobserver.engine import alignment as AL
import rule

mode, mat, st, path, seeds = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4], [int(s) for s in sys.argv[5].split(",")]
rule.PARAMS["sigma"] = sys.argv[6] if len(sys.argv) > 6 else "scaled"
REG = {}
CUR = {"limit": None}
STAT = {"reduced": 0, "tests": 0, "nl": 0}

if mode == "new":
    _prep, _asim = AL.prepare_test, AL.align_sim
    LASTINFO = {}

    def msf(x, y, F_peak, cfg, *, w_abs=None):
        if w_abs is None:
            fit, info = rule.fit17(x, y, F_peak, cfg)
            LASTINFO.clear(); LASTINFO.update(info)
            return fit
        fit, _ = rule.fit17(x, y, F_peak, cfg, w_abs=w_abs, x_limit=CUR["limit"])
        return fit

    def prep(x, y, response, cfg, **kw):
        LASTINFO.clear()
        at = _prep(x, y, response, cfg, **kw)
        STAT["tests"] += 1
        if LASTINFO.get("n_reduce", 0) > 0:
            STAT["reduced"] += 1
            STAT["nl"] += int(bool(LASTINFO.get("nonlinear")))
            x_end = LASTINFO["x_end"]  # 시험 1단계 후 좌표(원점 이동 전)
            REG[id(at)] = (at, x_end - at.x0 + max(at.x0, 0.0))
        return at

    def asim(test, sim, cfg, **kw):
        ent = REG.get(id(test))
        CUR["limit"] = ent[1] if ent else None
        try:
            return _asim(test, sim, cfg, **kw)
        finally:
            CUR["limit"] = None

    AL.max_slope_fit, AL.prepare_test, AL.align_sim = msf, prep, asim

import os
NE = os.environ.get("H3_NE")
STEPS = []
if NE:
    _orig = AL.AlignedTest.grid_dx_min.fget

    def dxmin(self):
        old = _orig(self)
        if self.n_plastic <= 0 or len(self.grid) < 2:
            return old
        g2 = self.grid[self.region == "plastic"]
        d2 = float(np.min(np.diff(np.concatenate([[self.x_e], g2]))))
        new = min(d2, 4.0 * (self.x_e - self.X_l) / float(NE))
        STEPS.append((round(self.X_u / (old / 4.0)), round(self.X_u / (new / 4.0))))
        return new
    AL.AlignedTest.grid_dx_min = property(dxmin)

for s in seeds:
    t0 = time.time()
    r = L.run_ident(mat, st, 0.005, s, path)
    print(json.dumps({"mode": mode, "mat": mat, "st": st, "path": path, "seed": s, "E": round(r["E_err"], 5), "tab": round(r["tab_err"], 5),
                      "Jr": round(r["J"] / r["J_true"], 4), "J": r["J"], "codes": r["codes"], "stat": dict(STAT), "steps": (STEPS[-1] if STEPS else None), "t": round(time.time() - t0)}), flush=True)
