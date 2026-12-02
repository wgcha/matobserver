"""(a) 직접 E 오차 분포 — 정렬(1–5단계)만 돌리고 창 규칙별 E를 낸다. 최적화 없음.
사용: a1.py <group> [h17]   group ∈ cmp | cmp_lttb | metal | bend
출력: a1_<group>.jsonl (구성·시드별 방법별 E 상대오차)"""
import sys, json, math, tempfile
from pathlib import Path

sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import cmp_g2 as G, g2_seeds as GS, mo_optim_doubles as D, mo_cmp_doubles as CD, cmp_g2_lttb as LT
from matobserver.core.config import Config
from matobserver.engine.context import preprocess
import ed

group = sys.argv[1]
if "h17" in sys.argv[2:] or group in ("metal", "cmp_lttb"):
    import h17
    h17.install()
SEEDS = G.SEEDS
OUT = Path(__file__).resolve().parent / f"a1_{group}.jsonl"
fo = OUT.open("w")


def methods_cmp(at, dims, nu, E_true, e_y):
    out = {}
    e, s = ed.cmp_ss(at, dims, nu, "eng")
    out["iso_eng"] = ed.w_iso(e, s)[0]
    et, st = ed.cmp_ss(at, dims, nu, "true")
    out["iso_true"] = ed.w_iso(et, st)[0]
    h0 = dims["height"]
    A0 = math.pi * dims["diameter"] ** 2 / 4 if "diameter" in dims else dims["width"] * dims["thickness"]
    out["k0"] = at.k0 * h0 / A0
    m = ed.anchor_mask(at, et, st, "cmp")
    b = ed.w_mask(et, st, m)
    out["band_true"] = b[0]
    out["band_lohi"] = b[4]
    e5, s5 = ed.cmp_ss(at, dims, 0.5, "true")
    out["band_nu05"] = ed.w_mask(e5, s5, ed.anchor_mask(at, e5, s5, "cmp"))[0]
    for r in (0.5, 0.8, 0.95):
        p = ed.w_pl(at, et, st, "cmp", r=r)
        out[f"pl{int(r*100)}"] = p[0] if p else math.nan
        if r == 0.8 and p:
            out["pl80_epl_over_ey"] = p[5] / e_y
            out["pl80_win"] = p[4]
            out["pl80_se"] = p[2] / p[0]
    for r in (0.8, 0.9):
        p = ed.w_plb(at, et, st, "cmp", r=r)
        out[f"plb{int(r*100)}"] = p[0] if p else math.nan
        p5 = ed.w_plb(at, e5, s5, "cmp", r=r)
        out[f"plb{int(r*100)}_nu05"] = p5[0] if p5 else math.nan
        if r == 0.8 and p:
            out["plb80_se"] = p[2] / p[0]
            out["plb80_epl_over_ey"] = p[5] / e_y
    p = ed.w_knee(at, et, st, "cmp", r=0.8)
    out["knee80"] = p[0] if p else math.nan
    q = ed.w_prec(at, et, st, "cmp", target=0.0025, r=0.8)
    out["prec"] = q[0] if q else math.nan
    out["prec_capped"] = bool(q[5]) if q and len(q) > 5 else None
    for f in (0.5, 0.9):
        out[f"oracle{int(f*100)}"] = ed.w_oracle(et, st, e_y, f)[0]
    out["xe_over_xy"] = at.x_e / (h0 * (1 - math.exp(-e_y)))
    out["band_hi_over_xy"] = (at.x_toe_fit_hi or math.nan) / (h0 * (1 - math.exp(-e_y)))
    return {k: (v / E_true - 1 if (isinstance(v, float) and k not in ("pl80_epl_over_ey", "pl80_se", "xe_over_xy", "band_hi_over_xy", "plb80_se", "plb80_epl_over_ey")
                                   and not k.endswith("lohi")) else v) for k, v in out.items()}


def prep_of(spec, svc):
    p = preprocess(spec, svc, with_meshes=False)
    errs = [i.code for i in p.issues if i.severity == "error"]
    return p, errs


def run_cmp(cfgname, hd, mu, strain_max, n, seed, root, material="polymer", path=None):
    m = LT.MATERIALS[material]
    E_true = m["E"]
    K, e0, nn = m["swift"]
    e_y = K * e0**nn / E_true
    if path is None:
        t, _ = G.cyl_test("t1", hd=hd, mu_true=mu, strain_max=strain_max, noise=0.005, seed=seed, root=root, barrel=False,
                          friction={"mode": "fixed", "value": mu}, n=n, E=E_true, swift_p=tuple(m["swift"]))
    else:
        c = LT.make_curve(material, strain_max, 0.005, seed, path)
        run = CD.cmp_run("t1r", c["x"], c["F"], dims={"height": c["h0"], "diameter": LT.D0})
        man = CD.cmp_manifest(model="axisym", compliance=None, barrel=False)
        t = CD.cmp_test("t1", [run], man, {"kind": "cylinder"}, store_dir=root, friction={"mode": "fixed", "value": LT.MU})
    slot = {"slot": "body", "role": "identify", "material_model": "mat024_table",
            "reference": D.reference(nu=m["nu"], rho=m["rho"])}
    spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}), solver=("surrogate_compression", {}))
    p, errs = prep_of(spec, G._svc(root))
    rc = p.tests[0].runs[0]
    at = list(rc.aligned.values())[0]
    row = {"cfg": cfgname, "n": n, "seed": seed, "path": path or "uniform", "material": material, "errs": errs}
    row.update(methods_cmp(at, rc.dims, m["nu"], E_true, e_y))
    return row


def run_bend(seed, root, model="mat024_table"):
    x, F, _ = GS.curve(0.005, seed, plastic=model != "mat001")
    t = D.make_test("t1", [D.make_run("r", x, F, width=GS.W, thickness=GS.H, span=GS.L)], D.make_manifest(),
                    {"kind": "box", "dimensions": {"total_length": GS.TL}}, store_dir=root)
    slot = {"slot": "body", "role": "identify", "material_model": model, "reference": D.reference()}
    spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}))
    p, errs = prep_of(spec, D.FakeServices(root, D.make_registry(), Config({})))
    rc = p.tests[0].runs[0]
    at = list(rc.aligned.values())[0]
    dims = {**rc.dims, **{k: v for k, v in rc.params_si.items() if k == "span"}}
    E_true = GS.VE
    e_y = GS.VSW[0] * GS.VSW[1] ** GS.VSW[2] / E_true
    e, s = ed.bend_ss(at, dims)
    out = {"iso": ed.w_iso(e, s)[0], "k0": at.k0 * dims["span"] ** 3 / (4 * dims["width"] * dims["thickness"] ** 3)}
    m = ed.anchor_mask(at, e, s, "bend")
    out["band"] = ed.w_mask(e, s, m)[0]
    for r in (0.5, 0.8, 0.95):
        pp = ed.w_pl(at, e, s, "bend", r=r)
        out[f"pl{int(r*100)}"] = pp[0] if pp else math.nan
        if r == 0.8 and pp:
            out["pl80_epl_over_ey"] = pp[5] / e_y
            out["pl80_se"] = pp[2] / pp[0]
    for r in (0.8, 0.9):
        pp = ed.w_plb(at, e, s, "bend", r=r)
        out[f"plb{int(r*100)}"] = pp[0] if pp else math.nan
        if r == 0.8 and pp:
            out["plb80_se"] = pp[2] / pp[0]
    pp = ed.w_knee(at, e, s, "bend", r=0.8)
    out["knee80"] = pp[0] if pp else math.nan
    q = ed.w_prec(at, e, s, "bend", target=0.0025, r=0.8)
    out["prec"] = q[0] if q else math.nan
    out["prec_capped"] = bool(q[5]) if q and len(q) > 5 else None
    for f in (0.5, 0.9):
        out[f"oracle{int(f*100)}"] = ed.w_oracle(e, s, e_y, f)[0]
    sf = ed.shear_factor(dims, 0.38)
    out["pl80_shearcorr"] = out["pl80"] * sf
    out["plb80_shearcorr"] = out["plb80"] * sf
    row = {"cfg": f"O-5/{model}", "n": len(x), "seed": seed, "errs": errs, "shear_factor": sf}
    for k, v in out.items():
        row[k] = (v / E_true - 1) if isinstance(v, float) and k not in ("pl80_epl_over_ey", "pl80_se", "plb80_se") else v
    return row


with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    rows = []
    if group == "cmp":
        cfgs = [("O-22", 1.5, 0.1, 0.02), ("O-23/1.0", 1.0, 0.1, 0.4), ("O-23/1.5", 1.5, 0.1, 0.4),
                ("O-24/0.05", 1.0, 0.05, 0.4), ("O-24/0.15", 1.0, 0.15, 0.4), ("O-24/0.3", 1.0, 0.3, 0.4)]
        for name, hd, mu, sm in cfgs:
            for n in (5000, 2000):
                for s in SEEDS:
                    rows.append(run_cmp(name, hd, mu, sm, n, s, root))
    elif group == "cmp_lttb":
        for path in ("lttb", "raw"):
            for s in SEEDS:
                rows.append(run_cmp("O-23/1.0", 1.0, 0.1, 0.4, None, s, root, "polymer", path))
    elif group == "metal":
        for sm in (0.4, 0.1):
            for path in ("uniform", "raw", "lttb"):
                for s in SEEDS:
                    rows.append(run_cmp(f"metal/{sm}", 1.0, 0.1, sm, None, s, root, "metal", path))
    elif group == "bend":
        for model in ("mat024_table", "mat001"):
            for s in SEEDS:
                rows.append(run_bend(s, root, model))
    for r in rows:
        fo.write(json.dumps(r, default=float) + "\n")
fo.close()
print("wrote", OUT, len(rows))
