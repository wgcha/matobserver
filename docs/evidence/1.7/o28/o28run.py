"""O-28: 후보(seq = plastic 2구간) × 선택 목적(Φ) × lsq 버전(PYTHONPATH로 선택). 사용: o28run.py <cand> <base|sq> [case...]"""
import sys, json, time
sys.path.insert(0, __import__("os").environ.get("MO_SCRATCH", ".") + "/plan17/o28c")
import numpy as np
import cands17 as C
from matobserver.engine import run as RUN
import matobserver.optimizers.lsq as LSQ

cand, sel = sys.argv[1], sys.argv[2]
cases = sys.argv[3:] or ["o28"]
C.install(cand)
if sel == "sq":
    def sq(rec):
        return float(np.dot(rec.residual, rec.residual)) + rec.J_reg

    def better(a, b):
        if b is None:
            return True
        return (not a.valid, sq(a)) < (not b.valid, sq(b))
    RUN._better = better
    _j = RUN._joint_stage

    def joint(prep, ev, services, spec, theta, plastic, *a, **k):
        jr = _j(prep, ev, services, spec, theta, plastic, *a, **k)
        jr.accepted = bool(jr.best is not None and jr.best.valid and plastic.best is not None and sq(jr.best) <= sq(plastic.best))
        return jr
    RUN._joint_stage = joint
for cs in cases:
    t = time.time()
    out = C.case(cs)
    print(json.dumps({"lsq_has_phys_floor": hasattr(LSQ.LeastSquares(dict()), "h_min_phys"), "cand": cand, "sel": sel, "case": cs, **out, "t": round(time.time() - t, 1)}), flush=True)
