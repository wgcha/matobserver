"""M1(목적 통일) 영향 측정: 단계 최적 선택·joint 채택을 ‖r‖²(+J_reg) 기준으로. 사용: m1obj.py <base|sq> <bend_table|bend_coeff|o23_table|o24_table>"""
import sys, json
import os; sys.path.insert(0, os.environ.get("FX", __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim"))
import numpy as np
import g2_seeds as GB
import cmp_g2 as G
from matobserver.engine import run as RUN

mode, which = sys.argv[1], sys.argv[2]
CNT = {"diff_best": 0, "stages": 0, "accept_flip": 0}


def sq(rec):
    return float(np.dot(rec.residual, rec.residual)) + rec.J_reg


if mode == "sq":
    def better(a, b):
        if b is None:
            return True
        return (not a.valid, sq(a)) < (not b.valid, sq(b))
    RUN._better = better
    _joint = RUN._joint_stage

    def joint(prep, ev, services, spec, theta, plastic, *a, **k):
        jr = _joint(prep, ev, services, spec, theta, plastic, *a, **k)
        old = jr.accepted
        jr.accepted = bool(jr.best is not None and jr.best.valid and plastic.best is not None and sq(jr.best) <= sq(plastic.best))
        CNT["accept_flip"] += int(old != jr.accepted)
        return jr
    RUN._joint_stage = joint

S = range(1, 14)
if which == "bend_table":
    rows = [GB.run_one("mat024_table", 0.005, s) for s in S]
elif which == "bend_coeff":
    rows = [GB.run_one("mat024_coeff", 0.005, s) for s in S]
elif which == "o23_table":
    rows = [G.run_cyl("mat024_table", 0.005, s, hd=1.0, mu_true=0.1, mu_mode="fixed", barrel=False) for s in S]
else:
    rows = [G.run_cyl("mat024_table", 0.005, s, hd=1.0, mu_true=0.15, mu_mode="identify", barrel=True) for s in S]
E = np.abs([r["E_err"] for r in rows]); tab = np.array([r["tab_err"] for r in rows]); ratio = np.array([r["J"] / r["J_true"] for r in rows])
print(json.dumps({"mode": mode, "case": which, "E_med": round(float(np.median(E)), 5), "E_max": round(float(E.max()), 5),
                  "tab_med": round(float(np.median(tab)), 5), "tab_max": round(float(tab.max()), 5), "Jr_max": round(float(ratio.max()), 4),
                  "accept_flip": CNT["accept_flip"], "final": [r["res"]["metadata"]["termination"]["final_stage"] for r in rows].count("joint")}), flush=True)
