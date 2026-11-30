"""`surrogate_compression` (plugins.md §4.2.1) — S15(대칭 배율)·S16(nodout_radial_max)·형상·field_percentile·굽힘 위임."""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest

import cmp_g2 as G
import mo_cmp_doubles as CD
import mo_optim_doubles as D
from matobserver.core.config import Config
from matobserver.engine.context import preprocess
from matobserver.engine.evaluate import materials_for
from matobserver.solvers.surrogate.adapter import IncompatibleCase, SurrogateBeamAdapter
from matobserver.solvers.surrogate.beam import Uniaxial
from matobserver.solvers.surrogate.compression import SurrogateCompressionAdapter, compress_uniform


class Never:
    def is_set(self):
        return False


def _prep(tmp_path, *, barrel=True, manifest_kw=None, geometry=None, dims=None, model="axisym"):
    if model == "axisym":
        t, _ = G.cyl_test("t1", hd=1.0, mu_true=0.1, strain_max=0.3, noise=0, seed=0, root=tmp_path, barrel=barrel,
                          friction={"mode": "fixed", "value": 0.2}, n=2000, manifest_kw=manifest_kw)
    else:
        W, T, H = 0.01, 0.008, 0.01
        x, F, *_ = CD.cmp_curve(E=G.MAT["E"], swift_p=tuple(G.MAT["swift"]), D0=0.01, h0=H, mu=0.2, strain_max=0.3,
                                n=2000, kind="box", A0=W * T)
        run = CD.cmp_run("b", x, F, dims={"height": H, "width": W, "thickness": T})
        man = CD.cmp_manifest(model="3d", barrel=False, **(manifest_kw or {}))
        t = CD.cmp_test("t1", [run], man, {"kind": "box"}, store_dir=tmp_path, friction={"mode": "fixed", "value": 0.2})
    spec = D.make_spec([t], [G.slot_input("mat024_coeff")], solver=("surrogate_compression", {}))
    svc = D.FakeServices(Path(tmp_path), CD.make_registry(), Config(dict(G.CFG)))
    prep = preprocess(spec, svc)
    th = {**prep.initial, **G._swift_truth()}
    mats = materials_for(prep, th, elastic_only=False)
    return prep.tests[0].cases[0].sim_case, mats


def _run(a, case, mats, wd):
    pr = a.prepare(case, mats, wd)
    st = a.run(pr, 1, 60.0, Never())
    return a.extract(pr, st)


def _uni():
    return CD.swift_card(G.MAT["E"], *G.MAT["swift"])


def test_capabilities():
    c = SurrogateCompressionAdapter({}).capabilities()
    assert {"nodout_radial_max", "field_percentile", "field_max"} <= set(c.extractors)
    assert getattr(c, "model_dimensions") == frozenset({"3d", "axisym"}) and c.supports_overrides is False
    assert c.card_format is None and c.unit_system == "mm-N-s-tonne"


def test_s16_radial_max_curve_and_scalar(tmp_path):
    case, mats = _prep(tmp_path)
    a = SurrogateCompressionAdapter({})
    ex = _run(a, case, mats, tmp_path / "r")
    f, b = ex.curves["force_disp"], ex.curves["barrel_diameter"]
    assert b.y_quantity == "diameter" and np.all(np.diff(b.x) > 0) and np.all(b.y > 0)
    assert np.array_equal(b.x, f.x)
    pr = case.specimen_mesh
    D0, h0 = 2 * pr.bbox_m[1][0], pr.bbox_m[1][1]
    r = compress_uniform(Uniaxial.from_card(mats["body"].elastic.youngs_modulus,
                                            [(t.plastic_strain, t.true_stress) for t in mats["body"].table]),
                         h0, math.pi * D0**2 / 4, b.x, 0.2)
    assert np.max(np.abs(b.y - r["D"]) / r["D"]) <= 1e-9
    assert np.max(np.abs(f.y - r["F"]) / np.maximum(r["F"], 1e-30)) <= 1e-9
    # evaluate_at 없음 → scalars(마지막 시점)
    resp = [dataclasses.replace(x, evaluate_at=None) if x.kind == "scalar" else x for x in case.responses]
    ex2 = _run(a, dataclasses.replace(case, responses=tuple(resp)), mats, tmp_path / "r2")
    assert "barrel_diameter" not in ex2.curves and ex2.scalars["barrel_diameter"] == pytest.approx(b.y[-1], rel=1e-12)
    fp = getattr(ex, "field_percentile", {})
    assert fp["body"]["p"] == 90.0 and fp["body"]["value"] == ex.field_max["body"]["eff_plastic_strain"]


def test_s15_symmetry_scale(tmp_path):
    """eighth(force 4, disp 2) 와 none 매니페스트의 같은 box: 추출 곡선이 배율만 다르고 결과는 같다(≤1e-9)."""
    c8, m8 = _prep(tmp_path / "e", model="3d", manifest_kw={"symmetry": "eighth"})
    cq, mq = _prep(tmp_path / "q", model="3d", manifest_kw={"symmetry": "quarter"})
    a = SurrogateCompressionAdapter({})
    e8 = _run(a, c8, m8, tmp_path / "r8").curves["force_disp"]
    eq = _run(a, cq, mq, tmp_path / "rq").curves["force_disp"]
    uni = Uniaxial.from_card(m8["body"].elastic.youngs_modulus,
                             [(t.plastic_strain, t.true_stress) for t in m8["body"].table])
    for cv in (e8, eq):  # 두 매니페스트 모두 x = 전체 변형량, y = 전체 하중 (해석식과 ≤1e-9)
        r = compress_uniform(uni, 0.01, 0.01 * 0.008, cv.x, 0.2, kind="box")
        assert np.max(np.abs(cv.y - r["F"])) <= 1e-9 * np.max(r["F"])
    assert e8.x[-1] == pytest.approx(eq.x[-1], rel=1e-12)
    assert c8.engine_params_si["implicit"]["mo_dend"] == pytest.approx(cq.engine_params_si["implicit"]["mo_dend"] / 2)


def test_frustum_and_overrides_incompatible(tmp_path):
    case, mats = _prep(tmp_path, barrel=False)
    m = case.specimen_mesh
    fr = dataclasses.replace(m, reference_volume_m3=m.reference_volume_m3 * 0.8)
    with pytest.raises(IncompatibleCase):
        SurrogateCompressionAdapter({}).prepare(dataclasses.replace(case, specimen_mesh=fr), mats, tmp_path / "f")


def test_bending_delegates_to_beam(tmp_path):
    x, F = D.synthetic_curve({"body": (2.3e9, None)}, width=0.01, thickness=0.004, span=0.064, d_max=0.003)
    t = D.make_test("t1", [D.make_run("r", x, F, width=0.01, thickness=0.004, span=0.064)], D.make_manifest(),
                    {"kind": "box", "dimensions": {"total_length": 0.08}}, store_dir=tmp_path)
    spec = D.make_spec([t], [{"slot": "body", "role": "identify", "material_model": "mat024_coeff",
                              "reference": D.reference()}], solver=("surrogate_compression", {}))
    svc = D.FakeServices(Path(tmp_path), CD.make_registry(), Config())
    prep = preprocess(spec, svc)
    case = prep.tests[0].cases[0].sim_case
    mats = materials_for(prep, prep.initial, elastic_only=False)
    a = _run(SurrogateCompressionAdapter({}), case, mats, tmp_path / "c").curves["force_disp"]
    b = _run(SurrogateBeamAdapter({}), case, mats, tmp_path / "b").curves["force_disp"]
    assert np.array_equal(a.x, b.x) and np.array_equal(a.y, b.y)
