"""(a') 창 규칙 비교 — 날카로운 항복(G2 Swift ε0 0.01) 대 완만한 꺾임(Swift ε0 0.001: 항복 32 MPa → εp 1%에서 46 MPa).
압축 O-23 구성(h/D 1.0, μ 0.1 고정, 0.4) 5000·2000점, 굽힘 G2(300점). 13시드. ν 변환 두 가지(0.5 = 대리모델 정합, 0.38 = 카드)."""
import sys, json, math, tempfile
from pathlib import Path
sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import cmp_g2 as G, g2_seeds as GS, mo_optim_doubles as D, mo_cmp_doubles as CD
from matobserver.core.config import Config
from matobserver.engine.context import preprocess
from matobserver.solvers.surrogate.beam import Section, Uniaxial, three_point_bending
import ed

KNEES = {"sharp": (90e6, 0.01, 0.15), "gradual": (90e6, 0.001, 0.15)}
rows = []


def meths(at, e, s, kind):
    o = {}
    o["band"] = ed.w_mask(e, s, ed.anchor_mask(at, e, s, kind))[0]
    for r in (0.5, 0.7, 0.8, 0.9):
        p = ed.w_pl(at, e, s, kind, r=r); o[f"pl{int(r*100)}"] = p[0] if p else math.nan
        p = ed.w_plb(at, e, s, kind, r=r); o[f"plb{int(r*100)}"] = p[0] if p else math.nan
        p = ed.w_knee(at, e, s, kind, r=r); o[f"knee{int(r*100)}"] = p[0] if p else math.nan
        if r == 0.8 and p:
            o["knee_sk"] = p[6]
    return o


with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    for kn, sw in KNEES.items():
        for n in (5000, 2000):
            for seed in G.SEEDS:
                t, _ = G.cyl_test("t1", hd=1.0, mu_true=0.1, strain_max=0.4, noise=0.005, seed=seed, root=root, barrel=False,
                                  friction={"mode": "fixed", "value": 0.1}, n=n, swift_p=sw)
                slot = {"slot": "body", "role": "identify", "material_model": "mat024_table", "reference": D.reference()}
                spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}), solver=("surrogate_compression", {}))
                p = preprocess(spec, G._svc(root), with_meshes=False)
                rc = p.tests[0].runs[0]; at = list(rc.aligned.values())[0]
                for nu in (0.5, 0.38):
                    e, s = ed.cmp_ss(at, rc.dims, nu, "true")
                    o = meths(at, e, s, "cmp")
                    rows.append({"test": "cmp", "knee": kn, "n": n, "nu": nu, "seed": seed,
                                 **{k: (v / 2.5e9 - 1 if k != "knee_sk" else v / 1e6) for k, v in o.items()}})
        for seed in G.SEEDS:
            ep = np.concatenate([[0.0], np.geomspace(1e-6, 0.3, 400)])
            sec = Section.from_boxes([("body", -GS.W / 2, GS.W / 2, 0.0, GS.H)])
            d = np.linspace(0.0, GS.VDMAX, 300)
            mat = Uniaxial.from_card(GS.VE, list(zip(ep, CD.swift(ep, *sw))))
            F = three_point_bending(sec, [mat], GS.L, d).force.copy()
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
            o = meths(at, e, s, "bend")
            o["k0"] = at.k0 * dims["span"] ** 3 / (4 * dims["width"] * dims["thickness"] ** 3)
            rows.append({"test": "bend", "knee": kn, "n": 300, "nu": 0.38, "seed": seed,
                         **{k: (v / 2.5e9 - 1 if k != "knee_sk" else v / 1e6) for k, v in o.items()}})
with open("a2.jsonl", "w") as f:
    for r in rows:
        f.write(json.dumps(r) + "\n")
from collections import defaultdict
g = defaultdict(list)
for r in rows:
    g[(r["test"], r["knee"], r["n"], r["nu"])].append(r)
ks = [k for k in rows[0] if k not in ("test", "knee", "n", "nu", "seed")] + ["k0"]
for key, rs in g.items():
    cells = []
    for k in ks:
        v = np.array([r.get(k, np.nan) for r in rs], float)
        if np.all(np.isnan(v)):
            continue
        if k == "knee_sk":
            cells.append(f"{k}={np.median(v):.1f}MPa"); continue
        cells.append(f"{k}={np.median(np.abs(v))*100:.2f}/{np.max(np.abs(v))*100:.2f}({np.median(v)*100:+.2f})")
    print(key, " ".join(cells))
