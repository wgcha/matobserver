from common import *
import variants as V
from matobserver.engine import objective as OBJ
with tempfile.TemporaryDirectory() as td:
    h = Harness(td)
    V.install()
    for v1, v2 in ((0, 0), (1, 0), (0, 1), (1, 1)):
        V.STATE.update(V1=bool(v1), V2=bool(v2))
        r = h.J(TRUTH, True)
        print(f"V1={v1} V2={v2} truth el-only J {r.J:.5f}", {t['test_key']: round(t['per_response'][0]['elastic'], 5) for t in r.per_test},
              {k[0]: (f"x0s {p.x0_sim:.3g}", f"k0s/k0e {p.k0_sim/p.k0_exp-1:+.4f}", int(np.sum(p.region == 'elastic'))) for k, p in r.pairs.items()})
    # 압축: 탄성 전용 곡선을 전체 카드와 같은 x0로 맞췄을 때 구간별 오차(모델 불일치만)
    V.STATE.update(V1=False, V2=False)
    rf = h.J(TRUTH, False); re = h.J(TRUTH, True)
    for key in (("t2r", "force_disp"), ("t1r", "force_disp")):
        pf, pe = rf.pairs[key], re.pairs[key]
        fs = np.interp(pe.x, pe.sim_x + pe.x0_sim - pf.x0_sim, pe.sim_y)
        for nm, reg in (("stage-region", pe.region == "elastic"), ("Omega1", pf.region == "elastic")):
            den = np.sqrt(np.sum(pe.f_exp[reg] ** 2))
            print(key[0], nm, "n", int(reg.sum()), "as-aligned", np.sqrt(np.sum((pe.f_sim[reg] - pe.f_exp[reg]) ** 2)) / den,
                  "x0 forced = full-card x0", np.sqrt(np.sum((fs[reg] - pe.f_exp[reg]) ** 2)) / den)
        at = h.prep.tests[0 if key[0] == "t1r" else 1].runs[0].aligned["force_disp"]
        g = pe.x[pf.region == "elastic"]
        d = (pe.f_exp - at.k0 * pe.x)[pf.region == "elastic"] / (at.k0 * np.maximum(g, 1e-30))
        print("   exp deviation from k0 line in Omega1: at 25/50/75/100% of x_e:", [round(float(np.interp(q * at.x_e, g, d)), 5) for q in (0.25, 0.5, 0.75, 1.0)])
    # 탄성 단계 결과 E 쌍
    init = dict(h.prep.initial)
    for v1, v2 in ((0, 0), (1, 0), (0, 1), (1, 1)):
        V.STATE.update(V1=bool(v1), V2=bool(v2))
        thE, srE = h.stage("elastic", init, cap=90)
        print(f"V1={v1} V2={v2} elastic stage: Ea {thE['a.E']/2.5e9-1:+.4f} Eb {thE['b.E']/4e9-1:+.4f} J {srE.best.J:.5f} n {srE.evaluations}; J_el(truth) {h.J(TRUTH, True).J:.5f}", flush=True)
        V.STATE.update(V1=False, V2=False)
        th, sr = h.stage("plastic", thE, None, cap=150); rep("   plastic", th, sr)
        thj, jr = h.joint(th, sr); rep("   joint", thj, jr)
