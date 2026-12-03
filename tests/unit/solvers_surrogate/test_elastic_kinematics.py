"""(1.8) 계약 S20 대리모델 사례 — 탄성 운동학 선언과 「탄성 구간은 μ와 무관」(plugins.md §4.2·§4.2.1, testspec.md §8.9.7).

`surrogate_beam`·`surrogate_compression` = (`incompressible`, false, false). `surrogate_compression`은 εp = 0이면 φ = 0이라
마찰 항이 없다 — μ 0·0.1·0.3 무잡음 곡선이 탄성 구간에서 비트 동일(`end_friction = false` 선언의 근거). 레지스트리 전체 S20
계약 시험(lsdyna 포함)은 솔버 계약 시험 파일이 맡고, 이 파일은 대리모델 구현 쪽을 확인한다.
"""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest

import cmp_g2 as G
import mo_cmp_doubles as CD
import mo_optim_doubles as D
from matobserver.core import types as T
from matobserver.core.config import Config
from matobserver.engine.context import preprocess
from matobserver.engine.evaluate import materials_for
from matobserver.solvers.surrogate.adapter import ELASTIC_KINEMATICS, SurrogateBeamAdapter
from matobserver.solvers.surrogate.beam import Uniaxial
from matobserver.solvers.surrogate.compression import SurrogateCompressionAdapter, compress_uniform

DECL = T.ElasticKinematics("incompressible", False, False)


class Never:
    def is_set(self):
        return False


@pytest.mark.parametrize("cls", [SurrogateBeamAdapter, SurrogateCompressionAdapter])
def test_s20_surrogate_declaration(cls):
    caps = cls({}).capabilities()
    assert caps.elastic_kinematics == DECL == ELASTIC_KINEMATICS
    assert (caps.elastic_kinematics.lateral, caps.elastic_kinematics.end_friction,
            caps.elastic_kinematics.beam_shear) == ("incompressible", False, False)
    assert type(caps) is T.SolverCapabilities  # 확장 필드 없이 core 타입 그대로


def test_s20_registry_declarations():
    reg = CD.make_registry()
    for name in ("surrogate_beam", "surrogate_compression"):
        assert reg.create("solver", name, {}).capabilities().elastic_kinematics == DECL


def _prep(tmp_path, kind):
    if kind == "cylinder":
        t, _ = G.cyl_test("t1", hd=1.0, mu_true=0.1, strain_max=0.3, noise=0, seed=0, root=tmp_path, barrel=False,
                          friction={"mode": "fixed", "value": 0.2}, n=2000)
    else:
        Wb, Tb, Hb = 0.01, 0.008, 0.01
        x, F, *_ = CD.cmp_curve(E=G.MAT["E"], swift_p=tuple(G.MAT["swift"]), D0=0.01, h0=Hb, mu=0.2, strain_max=0.3,
                                n=2000, kind="box", A0=Wb * Tb)
        run = CD.cmp_run("b", x, F, dims={"height": Hb, "width": Wb, "thickness": Tb})
        man = CD.cmp_manifest(model="3d", barrel=False)
        t = CD.cmp_test("t1", [run], man, {"kind": "box"}, store_dir=tmp_path, friction={"mode": "fixed", "value": 0.2})
    spec = D.make_spec([t], [G.slot_input("mat024_coeff")], solver=("surrogate_compression", {}))
    svc = D.FakeServices(Path(tmp_path), CD.make_registry(), Config(dict(G.CFG)))
    prep = preprocess(spec, svc)
    mats = materials_for(prep, {**prep.initial, **G._swift_truth()}, elastic_only=False)
    return prep.tests[0].cases[0].sim_case, mats


@pytest.mark.parametrize("kind", ["cylinder", "box"])
def test_s20_compression_elastic_region_independent_of_mu(tmp_path, kind):
    """μ 0·0.1·0.3 무잡음 곡선이 탄성 구간(εp = 0)에서 비트 동일, 소성 구간에서는 μ가 하중을 올린다."""
    case, mats = _prep(tmp_path, kind)
    a = SurrogateCompressionAdapter({})
    curves = {}
    for mu in (0.0, 0.1, 0.3):
        c = dataclasses.replace(case, params_si={**case.params_si, "fric": mu})
        pr = a.prepare(c, mats, tmp_path / f"{kind}-{mu}")
        st = a.run(pr, 1, 60.0, Never())
        assert st.state == T.RunState.NORMAL
        curves[mu] = a.extract(pr, st).curves["force_disp"]
    x0 = curves[0.0].x
    assert all(np.array_equal(curves[m].x, x0) for m in curves)
    m = mats["body"]
    uni = Uniaxial.from_card(m.elastic.youngs_modulus, [(r.plastic_strain, r.true_stress) for r in m.table])
    bb = case.specimen_mesh.bbox_m  # x = 대칭 배율 적용 뒤 전체 변형량 δ(plugins.md §4.2.1)
    h0 = 2 * bb[1][2] if kind == "box" else bb[1][1] - bb[0][1]
    eps = np.log(h0 / (h0 - np.abs(x0)))
    el = eps < 0.999 * float(uni.e_nodes[0])  # 탄성 구간(항복 변형률 아래)
    assert el.sum() >= 20 and (~el).sum() >= 20
    for mu in (0.1, 0.3):
        assert curves[mu].y[el].tobytes() == curves[0.0].y[el].tobytes()
        pl = ~el & (eps > 1.2 * float(uni.e_nodes[0]))
        assert np.all(curves[mu].y[pl] > curves[0.0].y[pl])


def test_s20_compress_uniform_elastic_mu_free():
    """해석식 수준: 탄성 구간 F = σ·A (φ = 0) — μ 와 비트 동일, 금속형 재료 포함."""
    for E, sy in ((2.5e9, 4.5e7), (2.0e11, 3.5e8), (G.MAT["E"], None)):
        uni = (CD.swift_card(E, *G.MAT["swift"]) if sy is None
               else Uniaxial.from_card(E, [(0.0, sy), (0.1, 1.5 * sy), (0.4, 2.0 * sy)]))
        h0, d0 = 0.01, 0.01
        d = np.linspace(0.0, 0.3 * h0, 20001)
        r0 = compress_uniform(uni, h0, math.pi * d0**2 / 4, d, 0.0)
        el = r0["eps"] < 0.999 * float(uni.e_nodes[0])
        assert el.sum() > 50
        for mu in (0.1, 0.3, 0.5):
            r = compress_uniform(uni, h0, math.pi * d0**2 / 4, d, mu)
            assert r["F"][el].tobytes() == r0["F"][el].tobytes()
