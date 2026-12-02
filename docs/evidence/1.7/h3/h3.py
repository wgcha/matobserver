"""H3 출력 간격 규칙 후보: Δx_out = min(Δx_Ω2/k, (x_e − X_l)/n_e). 대리모델 G2(O-23 구성)로 수치 영향·스텝 수.
사용: h3.py <n_e|base> <model> <seeds> [hd]"""
import sys, json
sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim")
import numpy as np
import cmp_g2 as G
from matobserver.engine import alignment as AL

arg, model, seeds = sys.argv[1], sys.argv[2], [int(s) for s in sys.argv[3].split(",")]
hd = float(sys.argv[4]) if len(sys.argv) > 4 else 1.0
K = 4.0
STEPS = []
_orig = AL.AlignedTest.grid_dx_min.fget


def dxmin(self):
    old = _orig(self)
    if arg == "base" or self.n_plastic <= 0 or len(self.grid) < 2:
        new = old
    else:
        n_e = float(arg)
        g2 = self.grid[self.region == "plastic"]
        d2 = float(np.min(np.diff(np.concatenate([[self.x_e], g2]))))
        new = min(d2, K * (self.x_e - self.X_l) / n_e)
    STEPS.append((self.X_u / (old / K), self.X_u / (new / K), (self.x_e - self.X_l) / (self.X_u - self.X_l)))
    return new


AL.AlignedTest.grid_dx_min = property(dxmin)
rows = []
for s in seeds:
    r = G.run_cyl(model, 0.005 if s > 0 else 0.0, s, hd=hd, mu_true=0.1, mu_mode="fixed", barrel=False)
    rows.append((r["E_err"], r["tab_err"], r["J"] / r["J_true"], r["J"]))
a = np.array(rows)
st = np.array(STEPS)
print(json.dumps({"n_e": arg, "model": model, "hd": hd, "n": len(rows), "E_med": round(float(np.median(np.abs(a[:, 0]))), 5), "E_max": round(float(np.abs(a[:, 0]).max()), 5),
                  "tab_med": round(float(np.median(a[:, 1])), 5), "tab_max": round(float(a[:, 1].max()), 5), "Jr_max": round(float(a[:, 2].max()), 4),
                  "steps_old": round(float(np.median(st[:, 0]))), "steps_new": round(float(np.median(st[:, 1]))), "omega1_frac": round(float(np.median(st[:, 2])), 4),
                  "J_first": a[0, 3]}), flush=True)
