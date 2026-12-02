"""(a'') 최종 후보 규칙 비교: 압축 band / hybrid(band ∩ 0.8σ_pl) / plb80, 굽힘 force_window k₀ / plb80.
경우: 날카로운(G2)·완만한 꺾임 × 균일 5000·2000·원시 2만·LTTB 2만→5천, 금속 0.4/0.1. ν = 카드(0.38/0.33), 대리모델 정합 0.5."""
import sys, json, math, tempfile
from pathlib import Path
sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import h17; h17.install()
import cmp_g2 as G, g2_seeds as GS, mo_optim_doubles as D, mo_cmp_doubles as CD, cmp_g2_lttb as LT
from matobserver.core.config import Config
from matobserver.engine.context import preprocess
from matobserver.solvers.surrogate.beam import Section, Uniaxial, three_point_bending
import ed

LT.MATERIALS["polymer_g"] = {**LT.MATERIALS["polymer"], "swift": (90e6, 0.001, 0.15)}
rows = []


def cmp_case(material, strain_max, path, seed, root):
    m = LT.MATERIALS[material]
    if path in ("u5000", "u2000"):
        n = 5000 if path == "u5000" else 2000
        x, F, *_ = CD.cmp_curve(E=m["E"], swift_p=m["swift"], D0=LT.D0, h0=LT.D0, mu=0.1, strain_max=strain_max,
                                noise=0.005, seed=seed, C=0.0, n=n)
    else:
        c = LT.make_curve(material, strain_max, 0.005, seed, {"raw": "raw", "lttb": "lttb"}[path])
        x, F = c["x"], c["F"]
    run = CD.cmp_run("t1r", x, F, dims={"height": LT.D0, "diameter": LT.D0})
    man = CD.cmp_manifest(model="axisym", compliance=None, barrel=False)
    t = CD.cmp_test("t1", [run], man, {"kind": "cylinder"}, store_dir=root, friction={"mode": "fixed", "value": 0.1})
    slot = {"slot": "body", "role": "identify", "material_model": "mat024_table", "reference": D.reference(nu=m["nu"])}
    spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}), solver=("surrogate_compression", {}))
    p = preprocess(spec, G._svc(root), with_meshes=False)
    rc = p.tests[0].runs[0]; at = list(rc.aligned.values())[0]
    out = {}
    for nu, tag in ((m["nu"], "card"), (0.5, "nu05")):
        e, s = ed.cmp_ss(at, rc.dims, nu, "true")
        out[f"band_{tag}"] = ed.w_mask(e, s, ed.anchor_mask(at, e, s, "cmp"))[0]
        h = ed.w_hybrid(at, e, s, "cmp", r=0.8)
        out[f"hyb_{tag}"] = h[0] if h else math.nan
        if tag == "card" and h:
            out["hyb_se"] = h[2] / h[0]
            out["hyb_keep"] = h[6] / max(h[5], 1)
        pb = ed.w_plb(at, e, s, "cmp", r=0.8)
        out[f"plb80_{tag}"] = pb[0] if pb else math.nan
        tr = ed.w_trim(e, s, ed.anchor_mask(at, e, s, "cmp"))
        out[f"trim_{tag}"] = tr[0] if tr else math.nan
        if tag == "card" and tr:
            out["trim_n"] = float(tr[6]); out["trim_t0"] = ed.curvature_t(e[ed.anchor_mask(at, e, s, "cmp")], s[ed.anchor_mask(at, e, s, "cmp")])
    return {k: (v / m["E"] - 1 if not k.startswith("hyb_se") and not k.startswith("hyb_keep") and not k.startswith("trim_n") and not k.startswith("trim_t0") else v) for k, v in out.items()}


def bend_case(sw, seed, root):
    ep = np.concatenate([[0.0], np.geomspace(1e-6, 0.3, 400)])
    sec = Section.from_boxes([("body", -GS.W / 2, GS.W / 2, 0.0, GS.H)])
    d = np.linspace(0.0, GS.VDMAX, 300)
    F = three_point_bending(sec, [Uniaxial.from_card(GS.VE, list(zip(ep, CD.swift(ep, *sw))))], GS.L, d).force.copy()
    F = F + np.random.default_rng(seed).normal(0.0, 0.005 * np.max(np.abs(F)), F.shape); F[0] = 0.0
    x = d + GS.C * F
    tb = D.make_test("t1", [D.make_run("r", x, F, width=GS.W, thickness=GS.H, span=GS.L)], D.make_manifest(),
                     {"kind": "box", "dimensions": {"total_length": GS.TL}}, store_dir=root)
    spec = D.make_spec([tb], [{"slot": "body", "role": "identify", "material_model": "mat024_table", "reference": D.reference()}],
                       optimizer=("", {}), elastic_optimizer=("", {}))
    p = preprocess(spec, D.FakeServices(root, D.make_registry(), Config({})), with_meshes=False)
    rc = p.tests[0].runs[0]; at = list(rc.aligned.values())[0]
    dims = {**rc.dims, "span": rc.params_si["span"]}
    e, s = ed.bend_ss(at, dims)
    pb = ed.w_plb(at, e, s, "bend", r=0.8)
    tr = ed.w_trim(e, s, ed.bend_start_mask(at, e, s, 0.6))
    tr5 = ed.w_trim(e, s, ed.bend_start_mask(at, e, s, 0.5))
    return {"trim60_card": tr[0] / GS.VE - 1, "trim50_card": tr5[0] / GS.VE - 1, "trim_n": float(tr[6]),
            "trim_t0": ed.curvature_t(e[ed.bend_start_mask(at, e, s, 0.6)], s[ed.bend_start_mask(at, e, s, 0.6)]),"band_card": ed.w_mask(e, s, ed.anchor_mask(at, e, s, "bend"))[0] / GS.VE - 1,
            "plb80_card": pb[0] / GS.VE - 1, "hyb_se": pb[2] / pb[0]}


with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    for mat in ("polymer", "polymer_g"):
        for path in ("u5000", "u2000", "raw", "lttb"):
            for s in G.SEEDS:
                rows.append({"case": f"cmp/{mat}/0.4/{path}", "seed": s, **cmp_case(mat, 0.4, path, s, root)})
    for sm in (0.4, 0.1):
        for path in ("u5000", "raw", "lttb"):
            for s in G.SEEDS:
                rows.append({"case": f"cmp/metal/{sm}/{path}", "seed": s, **cmp_case("metal", sm, path, s, root)})
    for kn, sw in (("sharp", (90e6, 0.01, 0.15)), ("gradual", (90e6, 0.001, 0.15))):
        for s in G.SEEDS:
            rows.append({"case": f"bend/{kn}/300", "seed": s, **bend_case(sw, s, root)})
with open("a3.jsonl", "w") as f:
    for r in rows:
        f.write(json.dumps(r) + "\n")
from collections import defaultdict
g = defaultdict(list)
for r in rows:
    g[r["case"]].append(r)
for key, rs in g.items():
    cells = []
    for k in [k for k in rs[0] if k not in ("case", "seed")]:
        v = np.array([r.get(k, np.nan) for r in rs], float)
        if k in ("hyb_se", "hyb_keep", "trim_n", "trim_t0"):
            cells.append(f"{k}={np.median(v):.3g}")
        else:
            cells.append(f"{k}={np.median(np.abs(v))*100:.2f}/{np.max(np.abs(v))*100:.2f}({np.median(v)*100:+.2f})")
    print(key, " ".join(cells))
