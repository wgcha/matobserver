"""F1(시험 종류별 E) O-27 측정: 굽힘 FE는 굽힘 직접 E(고정), 압축 FE는 압축 E(직접 E 시작, μ 식별이라 joint ±2%로 정밀화 — D4).
몽키패치만(저장소 무수정): 대리모델 어댑터 prepare에서 굽힘 케이스의 E를 E_flex로 바꿈, elastic 단계 건너뜀, E0 힌트 = E_comp.
사용: f1.py <model> <variant: f1|f1_off> [seeds]"""
import sys, json, math, time, tempfile
from pathlib import Path
from dataclasses import replace
ED = __import__("os").environ.get("MO_SCRATCH", ".") + "/elastic_direct"
sys.path.insert(0, __import__("os").environ.get("MO_REPO", ".") + "/tests/fixtures/optim")
sys.path.insert(0, ED)
import numpy as np
import cmp_g2 as G, mo_optim_doubles as D
from matobserver.engine import run_calibration
from matobserver.engine import run as RUN
from matobserver.engine import context as CTX
from matobserver.engine.context import preprocess
import matobserver.solvers.surrogate.compression as SCM
import ed

model, variant = sys.argv[1], sys.argv[2]
ZERO = variant.endswith("_z")
variant = variant[:-2] if ZERO else variant
SEEDS = [int(s) for s in sys.argv[3].split(",")] if len(sys.argv) > 3 else list(range(1, 14))
STATE = {"skip_elastic": False, "E0": None, "E_flex": None, "bend_key": "t1"}
_so = RUN.stages_of
def stages_of(space):
    st = _so(space)
    if STATE["skip_elastic"] and "elastic" in st and "plastic" in st:
        st = [s for s in st if s != "elastic"]
    return st
RUN.stages_of = stages_of
_agg = CTX.aggregate_hints
def agg(tests, cfg):
    h = _agg(tests, cfg)
    return {**h, "E0": float(STATE["E0"])} if STATE["E0"] is not None else h
CTX.aggregate_hints = agg
_prep = SCM.SurrogateCompressionAdapter.prepare
def prepare(self, case, materials, workdir, mode=None, overrides=None):
    if STATE["E_flex"] is not None and case.test_key == STATE["bend_key"]:
        materials = {k: replace(m, elastic=replace(m.elastic, youngs_modulus=float(STATE["E_flex"]))) for k, m in materials.items()}
    return _prep(self, case, materials, workdir, mode=mode, overrides=overrides)
SCM.SurrogateCompressionAdapter.prepare = prepare

def per_test_E(prep):
    out = {}
    for tc in prep.tests:
        Es = []
        for rc in tc.runs:
            at = next((a for a in rc.aligned.values() if a.ok), None)
            if tc.is_compression:
                e, s = ed.cmp_ss(at, rc.dims, 0.5, "true")
                r = ed.w_mask(e, s, ed.anchor_mask(at, e, s, "cmp"))
            else:
                dims = {**rc.dims, "span": rc.params_si.get("span", rc.dims.get("span"))}
                e, s = ed.bend_ss(at, dims)
                r = ed.w_plb(at, e, s, "bend", r=0.8)
            Es.append(r[0])
        out[tc.key] = float(np.mean(Es))
    return out

def with_E(spec, p):
    slots = []
    for s in spec.materials.slots:
        s = dict(s); s["params"] = {**dict(s.get("params") or {}), "E": p}; slots.append(s)
    return replace(spec, materials=replace(spec.materials, slots=tuple(slots)))

def one(seed):
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        c = G.F["o27"]["compression"]
        tb = G.bending_test("t1", root, noise=0.005, seed=seed)
        tc_, _ = G.cyl_test("t2", hd=c["h_over_D"], mu_true=c["mu_true"], strain_max=c["strain_max"], noise=0.005,
                            seed=seed, root=root, barrel=True, friction={"mode": "identify"}, n=None)
        spec = D.make_spec([tb, tc_], [G.slot_input(model)], optimizer=("", {}), elastic_optimizer=("", {}),
                           solver=("surrogate_compression", {}), max_evaluations=200)
        svc = G._svc(root)
        prep = preprocess(spec, svc, with_meshes=False)
        Et = per_test_E(prep)
        E_true = G.MAT["E"]
        STATE.update(E_flex=Et["t1"], E0=Et["t2"])
        if variant == "f1":
            sp = with_E(spec, {"initial": Et["t2"]}); STATE["skip_elastic"] = True
            svc2 = replace(svc, config=svc.config.with_overrides({"engine.stages.joint.e_bound_rel": 0.02, "engine.multi_test.zero_uncalibrated_compression_elastic": ZERO}))
        else:
            sp = with_E(spec, {"fixed_value": Et["t2"]}); STATE["skip_elastic"] = False
            svc2 = replace(svc, config=svc.config.with_overrides({"engine.stages.joint.enabled": False, "engine.multi_test.zero_uncalibrated_compression_elastic": ZERO}))
        t0 = time.time()
        res = run_calibration(sp, svc2)
        STATE.update(E_flex=None, E0=None, skip_elastic=False)
        s = res["slots"][0]
        sw = tuple(G.MAT["swift"])
        truth = D.make_spec([tb, tc_], [{"slot": "body", "role": "identify", "material_model": "mat024_coeff", "reference": G._ref()}],
                            solver=("surrogate_compression", {}))
        K, e0, nn = sw
        jt = G.j_true(truth, svc2, {"body.E": E_true, "body.K": K, "body.eps0": e0, "body.n": nn, "_test.t2.mu": c["mu_true"]})
        tm = {t["test_key"]: t for t in res["metadata"]["tests"]}
        term = res["metadata"]["termination"]
        return {"seed": seed, "Eflex": Et["t1"] / E_true - 1, "Ecomp_d": Et["t2"] / E_true - 1,
                "Ecomp": s["card_blocks"]["elastic"]["youngs_modulus"] / E_true - 1, "tab": G.table_err(s, sw),
                "Jr": res["metadata"]["residuals"]["J"] / jt, "dmu": abs(tm["t2"]["friction"]["value"] - c["mu_true"]),
                "evals": term["evaluations"], "final": term["final_stage"], "t": round(time.time() - t0, 1)}

rows = [one(s) for s in SEEDS]
mm = lambda a: [round(float(np.median(np.abs(a)) * 100), 2), round(float(np.max(np.abs(a)) * 100), 2)]
print(json.dumps({"model": model, "variant": variant, "Eflex": mm([r["Eflex"] for r in rows]),
                  "Ecomp_direct": mm([r["Ecomp_d"] for r in rows]), "Ecomp_final": mm([r["Ecomp"] for r in rows]),
                  "tab": mm([r["tab"] for r in rows]), "Jr_max": round(max(r["Jr"] for r in rows), 3),
                  "dmu": [round(float(np.median([r["dmu"] for r in rows])), 4), round(max(r["dmu"] for r in rows), 4)],
                  "evals_med": float(np.median([r["evals"] for r in rows])), "joint_final": sum(r["final"] == "joint" for r in rows),
                  "t_med": float(np.median([r["t"] for r in rows]))}), flush=True)
