from common import *
with tempfile.TemporaryDirectory() as td:
    spec, svc, mats = build_o28(td)
    prep = preprocess(spec, svc)
    ev = Evaluator(prep, svc, spec.solver[0], spec.solver[1], 60)
    print("initial", prep.initial)
    for tc in prep.tests:
        for rc in tc.runs:
            for k, at in rc.aligned.items():
                print(tc.key, "x0", at.x0, "k0", at.k0, "x_e", at.x_e, "X_u", at.X_u, "fit_hi", at.x_toe_fit_hi, "w", at.x_toe_window_m, "nel", at.n_elastic, "npl", at.n_plastic, "tm", at.toe_method, "Fpeak", at.F_peak)
    r = ev.evaluate(TRUTH, "elastic", elastic_only=True, record=False)
    print("truth elastic-only J", r.J, comp(r))
    for k, p in r.pairs.items():
        print("  ", k, "x0_sim", p.x0_sim, "k0e", p.k0_exp, "k0s", p.k0_sim, "n_el", int(np.sum(p.region=="elastic")), "n_ex", int(np.sum(p.region=="excluded")))
    r = ev.evaluate(TRUTH, "plastic", elastic_only=False, record=False)
    print("truth full J", r.J, "Jreg", r.J_reg, comp(r))
    for k, p in r.pairs.items():
        print("  ", k, "x0_sim", p.x0_sim, "k0e", p.k0_exp, "k0s", p.k0_sim)
        d = (p.f_sim - p.f_exp) / np.max(p.f_exp)
        i = np.nanargmax(np.abs(d)); print("   max rel dev", d[i], "at x", p.x[i], "region", p.region[i], "x_e", p.x_e)
    np.save(__import__("os").environ.get("MO_SCRATCH", ".") + "/o28/pairs_truth.npy", {k[0]: (p.x, p.f_exp, p.f_sim, p.region) for k, p in r.pairs.items()}, allow_pickle=True)
