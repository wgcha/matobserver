"""굽힘에 max_slope 대역(압축과 같은 규칙)을 E 창으로 쓰면? — 1.6 max_slope(굽힘 기본 설정), 13시드 sharp/gradual."""
import sys, math
sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim"); sys.path.insert(0, ".")
import numpy as np
import g2_seeds as GS, mo_cmp_doubles as CD
from matobserver.core.config import load_config
from matobserver.engine import alignment as AL
from matobserver.solvers.surrogate.beam import Section, Uniaxial, three_point_bending
import ed
cfg = load_config()
for kn, sw in (("sharp", (90e6, 0.01, 0.15)), ("gradual", (90e6, 0.001, 0.15))):
    errs, his = [], []
    for seed in range(1, 14):
        ep = np.concatenate([[0.0], np.geomspace(1e-6, 0.3, 400)])
        sec = Section.from_boxes([("body", -GS.W / 2, GS.W / 2, 0.0, GS.H)])
        d = np.linspace(0.0, GS.VDMAX, 300)
        F = three_point_bending(sec, [Uniaxial.from_card(GS.VE, list(zip(ep, CD.swift(ep, *sw))))], GS.L, d).force.copy()
        F = F + np.random.default_rng(seed).normal(0.0, 0.005 * np.max(np.abs(F)), F.shape); F[0] = 0.0
        x = d + GS.C * F
        nm = AL.normalize(x, F, cfg, compliance_m_per_n=GS.C, is_test=True)
        Fp = float(np.max(nm.y))
        fit = AL.max_slope_fit(nm.x, nm.y, Fp, cfg)
        x0 = -fit.b / fit.k
        m = (nm.x >= fit.x_fit_lo) & (nm.x <= fit.x_fit_hi)
        s_end = float(np.max(nm.y[m])); m &= nm.y >= 0.1 * s_end
        e = 6 * GS.H * (nm.x[m] - x0) / GS.L**2; s = 3 * nm.y[m] * GS.L / (2 * GS.W * GS.H**2)
        E = ed._reg(e, s)[0]
        errs.append(E / GS.VE - 1); his.append(s_end / (GS.VSW[0] * (sw[1]) ** sw[2] * 2 * GS.W * GS.H**2 / (3 * GS.L)))
    a = np.abs(errs) * 100
    print(kn, f"max_slope band E {np.median(a):.2f}/{a.max():.2f} ({np.median(errs)*100:+.2f}) band_end/F_y {np.median(his):.2f}")
