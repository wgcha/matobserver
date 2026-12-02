"""계약 1.8 O-50 잡음 0% 기준용: 직접 E(압축 max_slope 대역·ν 0.5, 굽힘 비례한도 후행 평활 0.8)를 무잡음 곡선에서 측정.
a1.py 구성 그대로 재사용, 저장소 무수정."""
import sys, json, math, tempfile
from pathlib import Path
ED = __import__("os").environ.get("MO_SCRATCH", ".") + "/elastic_direct"
sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim")
sys.path.insert(0, ED)
import numpy as np
import cmp_g2 as G, g2_seeds as GS, mo_optim_doubles as D, mo_cmp_doubles as CD, cmp_g2_lttb as LT
from matobserver.core.config import Config
from matobserver.engine.context import preprocess
import ed

def prep(spec, svc):
    return preprocess(spec, svc, with_meshes=False)

out = []
with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    m = LT.MATERIALS["polymer"]
    for name, hd, mu, sm in [("O-22", 1.5, 0.1, 0.02), ("O-23/1.0", 1.0, 0.1, 0.4), ("O-23/1.5", 1.5, 0.1, 0.4), ("O-24/0.3", 1.0, 0.3, 0.4)]:
        for n in (5000, 2000):
            t, _ = G.cyl_test("t1", hd=hd, mu_true=mu, strain_max=sm, noise=0.0, seed=1, root=root, barrel=False,
                              friction={"mode": "fixed", "value": mu}, n=n, E=m["E"], swift_p=tuple(m["swift"]))
            slot = {"slot": "body", "role": "identify", "material_model": "mat024_table", "reference": D.reference(nu=m["nu"], rho=m["rho"])}
            spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}), solver=("surrogate_compression", {}))
            p = prep(spec, G._svc(root))
            rc = p.tests[0].runs[0]; at = list(rc.aligned.values())[0]
            e5, s5 = ed.cmp_ss(at, rc.dims, 0.5, "true")
            b = ed.w_mask(e5, s5, ed.anchor_mask(at, e5, s5, "cmp"))
            out.append((name, n, "band_nu05", b[0] / m["E"] - 1, b[3]))
    for model in ("mat024_table", "mat001"):
        x, F, _ = GS.curve(0.0, 1, plastic=model != "mat001")
        t = D.make_test("t1", [D.make_run("r", x, F, width=GS.W, thickness=GS.H, span=GS.L)], D.make_manifest(),
                        {"kind": "box", "dimensions": {"total_length": GS.TL}}, store_dir=root)
        slot = {"slot": "body", "role": "identify", "material_model": model, "reference": D.reference()}
        spec = D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {}))
        p = prep(spec, D.FakeServices(root, D.make_registry(), Config({})))
        rc = p.tests[0].runs[0]; at = list(rc.aligned.values())[0]
        dims = {**rc.dims, **{k: v for k, v in rc.params_si.items() if k == "span"}}
        e, s = ed.bend_ss(at, dims)
        pp = ed.w_plb(at, e, s, "bend", r=0.8)
        out.append((f"bend/{model}", len(x), "plb80", pp[0] / GS.VE - 1, pp[3]))
for r in out:
    print("%-12s %5d %-10s %+.4f%%  pts %d" % (r[0], r[1], r[2], 100 * r[3], r[4]))
