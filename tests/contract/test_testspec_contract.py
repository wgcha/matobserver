"""TestSpec 계약 테스트 T1–T18 (plugins.md §5.5). 소유: Impl-Optim.

T1–T10은 굽힘 픽스처(flexural run) 기준이라 `bending`에서, 압축(1.4)은 T11–T18(`compression`)에서 같은 항목을 검사한다.
T3·T4·T7·T8·T10은 레지스트리의 모든 TestSpec에 대해 돈다.
"""

from __future__ import annotations

import dataclasses
import json
import math

import numpy as np
import pytest

from matobserver.core import errors as E
from matobserver.core import types as T

PLUGIN_TYPE = "test_spec"

CMP_MANIFEST = {
    "test_type": "compression",
    "symmetry": {"type": "axisym", "force_scale": 6.283185307179586, "disp_scale": 1.0},
    "specimen": {"geometry_kinds": ["cylinder", "frustum"], "element": {"topology": "quad4_axisym"}},
    "parameters": [{"name": "fric", "default": 0.1, "range": [0.0, 1.0]}],
    "compliance": {"value_m_per_n": 2e-8},
    "responses": [{"response_key": "force_disp", "test_channel": "force", "axis": "displacement",
                   "extractor": {"y": {"name": "rcforc_resultant", "contact_id": 1, "component": "y", "sign": -1,
                                       "scale": "symmetry"},
                                 "x": {"name": "nodout_disp", "node": {"ref": "platen_top_ref"}, "component": "y",
                                       "sign": -1}},
                   "alt_axes": {"strain_platen": {"x": {"name": "nodout_rel_disp", "node": {"ref": "platen_top_ref"},
                                                        "ref_nodes": [{"ref": "platen_bottom_ref"}], "component": "y",
                                                        "sign": -1}},
                                "strain_gauge": {"x": {"name": "nodout_rel_disp", "node": {"ref": "gauge_top"},
                                                       "ref_nodes": [{"ref": "gauge_bottom"}], "component": "y",
                                                       "sign": -1}}},
                   "weight": 1.0, "window": {"split": "auto"}},
                  {"response_key": "barrel_diameter", "kind": "scalar", "test_channel": "barrel_diameter",
                   "extractor": {"value": {"name": "nodout_radial_max", "node_set": {"ref": "outer_surface"}, "axis": "y"},
                                 "x": {"name": "nodout_disp", "node": {"ref": "platen_top_ref"}, "component": "y",
                                       "sign": -1}},
                   "evaluate_at": "final_x"}],
}
H0, D0 = 0.010, 0.010


def _cmp_curve(n=400, E=2.5e9, sy=4.5e7, eps_max=0.3, flip=False):
    """균일 무마찰 압축(완전 선형 경화 단순 모델): x 크로스헤드, F."""
    eps_n = np.linspace(0.0, eps_max, n)
    d = eps_n * H0
    e = np.log(H0 / (H0 - d))
    sig = np.where(E * e < sy, E * e, sy + 0.05 * E * (e - sy / E))
    A = np.pi * D0**2 / 4 * H0 / (H0 - d)
    F = sig * A
    return (-d, -F) if flip else (d, F)


def _cmp_run(*, flip=False, barrel=None, channels=None, dims=None, meta=None, scalars=None, rid="c1", speed=1e-5):
    x, F = _cmp_curve(flip=flip)
    ch = channels if channels is not None else {"force": F, "displacement": x, "time": np.linspace(0, 300, len(x))}
    kw = dict(run_id=rid, test_type_key="compression", channels=ch,
              specimen_dimensions=dims if dims is not None else {"height": H0, "diameter": D0},
              conditions={"temperature": 296.15, **({"test_speed": speed} if speed else {})}, instrument="UTM-02",
              specimen_id="C-1", material_id=None, source_sha256=None, fetched_hash="sha256:c",
              scalars=(scalars if scalars is not None else ({"barrel_diameter": barrel} if barrel else {})))
    if any(f.name == "specimen_meta" for f in dataclasses.fields(T.RunRecord)):
        kw["specimen_meta"] = dict(meta or {})
    return T.RunRecord(**kw)


MANIFEST = {
    "specimen": {"geometry_kinds": ["box", "layered_box", "stp"]},
    "parameters": [{"name": "span", "default": 0.064, "matnexus_key": "span"}],
    "responses": [{"response_key": "force_disp", "test_channel": "force", "axis": "displacement",
                   "extractor": {"y": {"name": "rcforc_resultant", "contact_id": 1, "component": "z", "sign": -1,
                                       "scale": "symmetry"},
                                 "x": {"name": "nodout_disp", "node": {"ref": "indenter_ref"}, "component": "z", "sign": -1}},
                   "alt_axes": {"deflection": {"x": {"name": "nodout_rel_disp", "node": {"ref": "midspan_bottom"},
                                                     "ref_nodes": [{"ref": "support_top"}], "component": "z", "sign": -1}}},
                   "weight": 1.0, "window": {"split": "auto"}}],
}


@pytest.fixture(scope="module")
def flex_run(fixtures_dir):
    doc = json.loads((fixtures_dir / "optim" / "flexural_run.json").read_text(encoding="utf-8"))
    ch = {k: np.asarray(v["values"], dtype=float) for k, v in doc["channels"].items()}
    return T.RunRecord(run_id="inline:" + doc["run_key"], test_type_key=doc["test_type_key"], channels=ch,
                       specimen_dimensions=doc["specimen_dimensions"], conditions=doc["conditions"],
                       instrument=doc["instrument"], specimen_id=doc["specimen_ref"], material_id=None,
                       source_sha256=None, fetched_hash="sha256:x")


def _bending_only(plugin_name):
    if plugin_name != "bending":
        pytest.skip("flexural 픽스처 기준 항목(압축은 T11–T18)")


def _ti(kind="box", **kw):
    d = {"test_key": "t1", "geometry": {"kind": kind}, "recipe_params": {}}
    d.update(kw)
    return d


def test_t1_map_run_si_and_channel_rule(plugin_name, make_plugin, flex_run):
    _bending_only(plugin_name)
    ts = make_plugin({})
    assert flex_run.test_type_key in ts.matnexus_test_type_keys
    d = ts.map_run(flex_run, "auto", 1.8e-7)
    assert d.x_quantity == "displacement" and d.displacement_source == "crosshead"  # 크로스헤드 기본
    assert np.array_equal(d.y, flex_run.channels["force"])
    d2 = make_plugin({"prefer_deflection": True}).map_run(flex_run, "auto", 1.8e-7)
    assert d2.x_quantity == "deflection" and d2.compliance_m_per_n is None
    d3 = ts.map_run(flex_run, "deflection", 1.8e-7)
    assert d3.displacement_source == "deflectometer"
    no_disp = T.RunRecord(**{**flex_run.__dict__, "channels": {k: v for k, v in flex_run.channels.items()
                                                              if k != "displacement"}})
    assert ts.map_run(no_disp, "auto", None).x_quantity == "deflection"


def test_t2_missing_channels_dims(plugin_name, make_plugin, flex_run):
    _bending_only(plugin_name)
    ts = make_plugin({})
    bad = T.RunRecord(**{**flex_run.__dict__, "channels": {"time": flex_run.channels["time"]},
                         "specimen_dimensions": {"width": 0.01}})
    codes = {i.code for i in ts.validate(_ti(), [bad], {})}
    assert E.CHANNEL_MISSING in codes and E.SPECIMEN_DIMENSION_MISSING in codes
    four = T.RunRecord(**{**flex_run.__dict__, "specimen_dimensions": {**flex_run.specimen_dimensions, "load_span": 0.02}})
    assert E.TEST_VARIANT_UNSUPPORTED in {i.code for i in ts.validate(_ti(), [four], MANIFEST)}
    assert E.GEOMETRY_KIND_NOT_ALLOWED in {i.code for i in ts.validate(_ti("cylinder"), [flex_run], MANIFEST)}
    short = T.RunRecord(**{**flex_run.__dict__, "specimen_dimensions": {**flex_run.specimen_dimensions, "span": 0.012}})
    assert E.GEOMETRY_DIMENSION_INVALID in {i.code for i in ts.validate(_ti(), [short], MANIFEST)}
    mid = T.RunRecord(**{**flex_run.__dict__, "specimen_dimensions": {**flex_run.specimen_dimensions, "span": 0.03}})
    iss = ts.validate(_ti(), [mid], MANIFEST)
    assert [i.severity for i in iss if i.code == E.BEAM_THEORY_APPROXIMATE] == ["warning"]
    assert ts.validate(_ti(), [flex_run], MANIFEST) == []


def _cases(plugin_name):
    if plugin_name == "bending":
        return MANIFEST, ("displacement", "deflection")
    return CMP_MANIFEST, ("displacement", "strain")


def test_t3_extractors_supported(plugin_name, make_plugin, registry):
    ts = make_plugin({"test_input": {"geometry": {"kind": "cylinder"}}})
    man, xqs = _cases(plugin_name)
    if plugin_name != "bending":
        ts.map_run(_cmp_run(barrel=0.0105), "auto", None)  # 배럴링 응답 활성
    names = set()
    for xq in xqs:
        for r in ts.responses(man, xq):
            names |= {ex.name for ex in r.extractor.values()}
    checked = 0
    for sname in registry.names("solver"):
        try:
            caps = registry.create("solver", sname, {}).capabilities()
        except Exception:
            continue
        if plugin_name != "bending" and "nodout_radial_max" not in caps.extractors:
            continue  # 1차 솔버(surrogate_beam)는 압축 추출기를 선언하지 않는다
        assert names <= set(caps.extractors), (sname, names - set(caps.extractors))
        checked += 1
    assert checked >= 1


def test_t4_allowed_geometries_registered(make_plugin, registry):
    meshers = set(registry.names("geometry_mesher"))
    if not meshers:
        pytest.skip("geometry_mesher 미등록(Impl-Mesh 병합 전)")
    assert set(make_plugin({}).allowed_geometries()) <= meshers


def test_t5_beam_theory_E0(plugin_name, make_plugin):
    _bending_only(plugin_name)
    ts = make_plugin({})
    E0, b, h, L = 2.31e9, 0.0101, 0.004, 0.064
    k = 4 * E0 * b * h**3 / L**3
    x = np.linspace(0, 0.003, 200)
    y = k * x
    d = T.TestData("r", "displacement", x, y, "crosshead", None, {}, {"width": b, "thickness": h, "span": L}, {})
    g = T.GeometrySpec("box", {"width": b, "thickness": h, "total_length": 0.08})
    hints = ts.initial_hints([d], g, {"span": L})
    assert abs(hints["E0"] / E0 - 1) <= 1e-3
    assert hints["eps_p_max0"] >= 0.01
    assert ts.initial_hints([d], T.GeometrySpec("stp", {}), {"span": L}) == {}


def test_t6_no_compliance_in_map_run(plugin_name, make_plugin, flex_run):
    _bending_only(plugin_name)
    d = make_plugin({}).map_run(flex_run, "displacement", 1.8e-7)
    assert np.array_equal(d.x, flex_run.channels["displacement"])  # 비트 동일
    assert d.compliance_m_per_n == 1.8e-7


def test_t7_determinism(plugin_name, make_plugin, flex_run):
    run = flex_run if plugin_name == "bending" else _cmp_run(barrel=0.0105)
    man = _cases(plugin_name)[0]
    o = {"test_input": {"geometry": {"kind": "cylinder"}}}
    a, b = make_plugin(dict(o)), make_plugin(dict(o))
    da, db = a.map_run(run, "auto", 1e-7), b.map_run(run, "auto", 1e-7)
    assert np.array_equal(da.x, db.x) and np.array_equal(da.y, db.y)
    assert a.responses(man, "displacement") == b.responses(man, "displacement")


def test_t8_param_space_targets(plugin_name, make_plugin):
    ts = make_plugin({})
    sp = ts.param_space(_ti(), _cases(plugin_name)[0])
    assert isinstance(sp, T.ParamSpace)
    assert set(sp.names()) == set(ts.param_targets())


def test_t9_reference_strain_rate(plugin_name, make_plugin, flex_run):
    _bending_only(plugin_name)
    ts = make_plugin({})
    h, V, L = 0.004, 3.3e-5, 0.064
    g = T.GeometrySpec("box", {"width": 0.01, "thickness": h, "total_length": 0.08})
    d = ts.map_run(flex_run, "displacement", None)
    info = ts.reference_strain_rate(d, g, {"span": L})
    assert info.velocity_source == "condition.test_speed"
    assert abs(info.value_1_s - 6 * h * V / L**2) <= 1e-12 * (6 * h * V / L**2)
    nospeed = T.TestData(**{**d.__dict__, "meta": {**d.meta, "conditions": {}}})
    i2 = ts.reference_strain_rate(nospeed, g, {"span": L})
    t, x = d.meta["time"], d.x
    v_exp = float(np.median(np.diff(x[: int(np.argmax(d.y)) + 1]) / np.diff(t[: int(np.argmax(d.y)) + 1])))
    assert i2.velocity_source == "time_channel" and math.isclose(i2.value_1_s, 6 * h * v_exp / L**2, rel_tol=1e-12)
    none = T.TestData(**{**d.__dict__, "meta": {"conditions": {}}})
    i3 = ts.reference_strain_rate(none, g, {"span": L})
    assert i3.value_1_s is None and i3.velocity_source == "none"


def test_t10_load_mode(make_plugin):
    assert make_plugin({}).load_mode in {"three_point_bending", "four_point_bending", "uniaxial_compression",
                                          "dynamic_bending"}


# ======================================================================================
# (1.4) compression T11–T18
# ======================================================================================
def _cmp(plugin_name, make_plugin, **ti):
    if plugin_name != "compression":
        pytest.skip("compression 전용 항목")
    base = {"test_key": "t1", "test_type": "compression", "geometry": {"kind": "cylinder"}}
    base.update(ti)
    return make_plugin({"test_input": base})


def test_t11_map_run_sign_and_channels(plugin_name, make_plugin):
    ts = _cmp(plugin_name, make_plugin)
    pos = _cmp_run()
    neg = _cmp_run(flip=True)
    d = ts.map_run(neg, "auto", 2e-8)
    assert d.meta["sign_flipped"] == {"force": True, "x": True}
    assert np.array_equal(d.x, -np.asarray(neg.channels["displacement"]))  # T6: 부호만, 비트 동일
    assert np.array_equal(d.y, pos.channels["force"])
    assert d.x_quantity == "displacement" and d.displacement_source == "crosshead" and d.compliance_m_per_n == 2e-8
    assert ts.map_run(pos, "auto", 2e-8).meta["sign_flipped"] == {"force": False, "x": False}
    eps = np.asarray(pos.channels["displacement"]) / H0
    both = _cmp_run(channels={"force": pos.channels["force"], "displacement": pos.channels["displacement"], "strain": eps})
    assert ts.map_run(both, "auto", 2e-8).x_quantity == "displacement"  # auto = 크로스헤드 기본
    ps = _cmp(plugin_name, make_plugin, prefer_strain=True)
    ps = make_plugin({"prefer_strain": True, "test_input": {"geometry": {"kind": "cylinder"}}})
    dc = ps.map_run(both, "auto", 2e-8)
    assert dc.x_quantity == "strain" and dc.displacement_source == "compressometer" and dc.compliance_m_per_n is None
    assert np.array_equal(dc.x, eps * H0)
    only_s = _cmp_run(channels={"force": pos.channels["force"], "strain": eps})
    assert ts.map_run(only_s, "auto", None).x_quantity == "strain"
    ex = _cmp(plugin_name, make_plugin, extensometer={"gauge_length": 0.004})
    de = ex.map_run(both, "auto", 2e-8)
    assert de.displacement_source == "extensometer" and np.array_equal(de.x, eps * 0.004)
    with pytest.raises(ValueError):
        ts.map_run(only_s, "displacement", None)


def test_t12_geometry_dimensions_and_kind(plugin_name, make_plugin, registry, flex_run):
    if plugin_name == "bending":
        ts = make_plugin({})
        gd = ts.geometry_dimensions("box", flex_run, {"kind": "box"}, {"span": 0.064, "overhang": 0.008})
        dims = flex_run.specimen_dimensions
        exp = {k: float(dims[k]) for k in ("width", "thickness") if k in dims}
        exp["total_length"] = float(dims.get("total_length") or 0.064 + 0.016)
        assert gd == exp
        assert ts.resolve_geometry_kind({"kind": "box"}, [flex_run]) == "box"
        return
    ts = _cmp(plugin_name, make_plugin)
    r = _cmp_run(dims={"height": 0.012, "diameter": 0.008})
    assert ts.geometry_dimensions("cylinder", r, {"kind": "cylinder", "height": 0.011}, {}) == {"height": 0.011,
                                                                                            "diameter": 0.008}
    circ = _cmp_run(meta={"cross_section": "circle"}, dims={"height": 0.01, "width": 0.01, "thickness": 0.01})
    assert ts.resolve_geometry_kind({"kind": "auto"}, [circ]) == "cylinder"
    rect = _cmp_run(meta={"cross_section": "rectangle"})
    assert ts.resolve_geometry_kind({"kind": "auto"}, [rect]) == "box"
    assert ts.resolve_geometry_kind({"kind": "auto"}, [_cmp_run()]) == "cylinder"  # diameter만
    wt = _cmp_run(dims={"height": 0.01, "width": 0.01, "thickness": 0.005})
    assert ts.resolve_geometry_kind({"kind": "auto"}, [wt]) == "box"
    amb = _cmp_run(dims={"height": 0.01, "width": 0.01, "thickness": 0.005, "diameter": 0.01})
    assert ts.resolve_geometry_kind({"kind": "auto"}, [amb]) == "auto"
    iss = ts.validate({"test_key": "t1", "geometry": {"kind": "auto"}}, [amb], CMP_MANIFEST)
    assert E.GEOMETRY_KIND_AMBIGUOUS in {i.code for i in iss}


def test_t13_param_space_friction(plugin_name, make_plugin):
    ts = _cmp(plugin_name, make_plugin)
    # (1.8) friction 생략 = TestSpec 기본 `friction_default`(1.8 기본 fixed — testspec.md §13.5): μ 변수 없음
    assert ts.param_space({"friction": None}, CMP_MANIFEST).params == ()
    assert ts.param_targets() == {}
    # 1.4–1.7 동작(생략 = 식별)은 1.7 재현 설정 friction_default: identify
    ts = make_plugin({"test_input": {"test_key": "t1", "test_type": "compression", "geometry": {"kind": "cylinder"}},
                      "friction_default": "identify"})
    sp = ts.param_space({"friction": None}, CMP_MANIFEST)
    (p,) = sp.params
    assert (p.name, p.stage, p.lower, p.upper, p.initial, p.scale) == ("mu", "plastic", 0.0, 0.5, 0.1, "linear")
    assert ts.param_targets() == {"mu": "recipe:fric"}
    sp = ts.param_space({"friction": {"mode": "identify", "lower": 0.05, "upper": 0.3, "initial": 0.2}}, CMP_MANIFEST)
    assert (sp.params[0].lower, sp.params[0].upper, sp.params[0].initial) == (0.05, 0.3, 0.2)
    assert ts.param_space({"friction": {"mode": "fixed", "value": 0.12}}, CMP_MANIFEST).params == ()
    assert ts.param_targets() == {}
    assert ts.param_space({"friction": {"share_with": "t2"}}, CMP_MANIFEST).params == ()
    assert ts.param_targets() == {}


def test_t14_initial_hints(plugin_name, make_plugin):
    ts = _cmp(plugin_name, make_plugin)
    E0, sy = 7.0e10, 2.0e8  # 항복 변형률 작게(F_e/A₀의 단면 변화 영향 < 0.3%)
    x, F = _cmp_curve(n=4000, E=E0, sy=sy)
    A0 = np.pi * D0**2 / 4
    k0 = E0 * A0 / H0
    xe = 0.9 * sy / E0 * H0
    d = T.TestData("r", "displacement", x, F, "crosshead", None, {}, {"height": H0, "diameter": D0},
                   {"k0": k0, "x_elastic_end": xe, "X_u": float(x[-1])})
    g = T.GeometrySpec("cylinder", {"height": H0, "diameter": D0})
    h = ts.initial_hints([d], g, {})
    assert abs(h["E0"] / E0 - 1) <= 1e-3
    xs = sy / E0 * H0 * 1.001
    d2 = T.TestData("r", "displacement", x, F, "crosshead", None, {}, {}, {"k0": k0, "x_elastic_end": xs,
                                                                         "X_u": float(x[-1])})
    h2 = ts.initial_hints([d2], g, {})
    assert abs(h2["sigma_y0"] / sy - 1) <= 1e-2
    eps = np.array([v for k, v in sorted(h2.items()) if k.startswith("flow_eps_")])
    sig = np.array([v for k, v in sorted(h2.items()) if k.startswith("flow_sig_")])
    assert len(eps) >= 8 and np.all(np.diff(eps) > 0) and np.all(np.diff(sig) >= 0)
    ref = sy + 0.05 * E0 * (eps + sig / E0 - sy / E0)  # 입력 유동곡선(진응력 vs 진소성변형률)
    m = eps > 0.01
    assert np.max(np.abs(sig[m] / ref[m] - 1)) <= 1e-2
    gf = T.GeometrySpec("frustum", {"height": H0, "top_diameter": 0.008, "bottom_diameter": 0.010})
    hf = ts.initial_hints([d], gf, {})
    assert abs(hf["E0"] / (4 * H0 * k0 / (np.pi * 0.008 * 0.010)) - 1) <= 1e-12
    assert "flow_eps_00" not in hf
    assert ts.initial_hints([d], T.GeometrySpec("stp", {}), {}) == {}


def test_t15_reference_strain_rate(plugin_name, make_plugin):
    ts = _cmp(plugin_name, make_plugin)
    g = T.GeometrySpec("cylinder", {"height": H0, "diameter": D0})
    d = ts.map_run(_cmp_run(speed=1e-5), "auto", None)
    info = ts.reference_strain_rate(d, g, {})
    assert info.formula == "V/h" and info.velocity_source == "condition.test_speed"
    assert abs(info.value_1_s - 1e-5 / H0) <= 1e-12 * (1e-5 / H0)
    d2 = ts.map_run(_cmp_run(speed=None), "auto", None)
    i2 = ts.reference_strain_rate(d2, g, {})
    t, x, y = d2.meta["time"], d2.x, d2.y
    p = int(np.argmax(y))
    v = float(np.median(np.diff(x[: p + 1]) / np.diff(t[: p + 1])))
    assert i2.velocity_source == "time_channel" and math.isclose(i2.value_1_s, v / H0, rel_tol=1e-12)
    d3 = T.TestData(**{**d2.__dict__, "meta": {"conditions": {}}})
    assert ts.reference_strain_rate(d3, g, {}).value_1_s is None


def test_t16_validate_codes(plugin_name, make_plugin):
    ts = _cmp(plugin_name, make_plugin)
    r = _cmp_run()

    def codes(ti, runs=(r,), man=CMP_MANIFEST):
        return {i.code for i in ts.validate({"test_key": "t1", **ti}, list(runs), man)}

    assert codes({"geometry": {"kind": "cylinder"}}) == set()
    assert E.CHANNEL_MISSING in codes({"geometry": {"kind": "cylinder"}},
                                      [_cmp_run(channels={"force": r.channels["force"]})])
    assert E.SPECIMEN_DIMENSION_MISSING in codes({"geometry": {"kind": "cylinder"}}, [_cmp_run(dims={"height": H0})])
    assert E.DISPLACEMENT_CHANNEL_UNAVAILABLE in codes({"geometry": {"kind": "cylinder"},
                                                        "displacement_channel": "deflection"})
    assert E.DISPLACEMENT_CHANNEL_UNAVAILABLE in codes({"geometry": {"kind": "cylinder"}, "displacement_channel": "strain"})
    assert E.GEOMETRY_KIND_NOT_ALLOWED in codes({"geometry": {"kind": "box"}},
                                                [_cmp_run(dims={"height": H0, "width": 0.01, "thickness": 0.01})])
    assert E.GEOMETRY_KIND_AMBIGUOUS in codes({"geometry": {"kind": "auto"}}, [_cmp_run(dims={"height": H0})])
    assert E.GEOMETRY_DIMENSION_INVALID in codes({"geometry": {"kind": "cylinder"}},
                                                 [_cmp_run(dims={"height": 0.001, "diameter": D0})])
    assert E.GEOMETRY_DIMENSION_INVALID in codes(
        {"geometry": {"kind": "frustum", "top_diameter": 0.010, "bottom_diameter": 0.008}})
    assert E.GEOMETRY_DIMENSION_INVALID in codes(
        {"geometry": {"kind": "box", "dimensions": {"total_length": 0.08}}},
        [_cmp_run(dims={"height": H0, "width": 0.01, "thickness": 0.01})],
        {**CMP_MANIFEST, "specimen": {"geometry_kinds": ["box", "layered_box"], "element": {"topology": "hex8"}},
         "symmetry": {"type": "eighth"}})
    lay = {"kind": "layered_box", "layers": [{"slot": "a", "thickness": 0.004}, {"slot": "b", "thickness": 0.006}]}
    assert E.GEOMETRY_SYMMETRY_INCOMPATIBLE in codes(
        {"geometry": lay}, [_cmp_run(dims={"height": H0, "width": 0.01, "thickness": 0.01})],
        {**CMP_MANIFEST, "specimen": {"geometry_kinds": ["layered_box"], "element": {"topology": "hex8"}},
         "symmetry": {"type": "eighth"}})
    assert E.EXTENSOMETER_INVALID in codes({"geometry": {"kind": "cylinder"}, "extensometer": {"gauge_length": 0.02}},
                                           [_cmp_run(channels={**r.channels, "strain": r.channels["displacement"] / H0})])
    assert E.EXTENSOMETER_INVALID in codes({"geometry": {"kind": "cylinder"}, "extensometer": {"gauge_length": 0.004},
                                            "displacement_channel": "displacement"})
    jt = {"t1": {"test_type": "compression", "friction": {"share_with": "t2"}},
          "t2": {"test_type": "compression", "friction": {"mode": "fixed", "value": 0.1}}}
    assert E.FRICTION_SHARE_INVALID in codes({"geometry": {"kind": "cylinder"}, "friction": {"share_with": "t2"},
                                              "job_tests": jt})
    assert E.FRICTION_SHARE_INVALID in codes({"geometry": {"kind": "cylinder"}, "friction": {"share_with": "t1"}})
    assert E.COMPLIANCE_IDENTIFY_UNSUPPORTED in codes({"geometry": {"kind": "cylinder"},
                                                       "compliance": {"mode": "identify"},
                                                       "all_identify_E_fixed": False})
    assert E.SCALAR_INPUT_INVALID in codes({"geometry": {"kind": "cylinder"}}, [_cmp_run(barrel=0.009)])
    assert E.SCALAR_INPUT_INVALID in codes({"geometry": {"kind": "cylinder"}}, [_cmp_run(scalars={"foo": 1.0})])
    box_man = {**CMP_MANIFEST, "specimen": {"geometry_kinds": ["box"], "element": {"topology": "hex8"}},
               "symmetry": {"type": "eighth"}}
    assert E.SCALAR_RESPONSE_UNSUPPORTED in codes(
        {"geometry": {"kind": "box"}}, [_cmp_run(dims={"height": H0, "width": 0.01, "thickness": 0.01}, barrel=0.012)],
        box_man)
    iss = ts.validate({"test_key": "t1", "geometry": {"kind": "cylinder"}}, [_cmp_run(dims={"height": 0.03,
                                                                                          "diameter": D0})], CMP_MANIFEST)
    assert [i.severity for i in iss if i.code == E.COMPRESSION_BUCKLING_RISK] == ["warning"]
    iss = ts.validate({"test_key": "t1", "geometry": {"kind": "cylinder"}}, [_cmp_run(meta={"area_m2": 1.0e-4})],
                      CMP_MANIFEST)
    assert [i.severity for i in iss if i.code == E.DIMENSION_AREA_MISMATCH] == ["warning"]


def test_t17_responses(plugin_name, make_plugin, registry):
    ts = _cmp(plugin_name, make_plugin)
    ts.map_run(_cmp_run(), "auto", None)
    rs = ts.responses(CMP_MANIFEST, "displacement")
    assert [r.response_key for r in rs] == ["force_disp"]  # 값 있는 run 없음 → 배럴링 비활성
    assert rs[0].window.toe_method == "max_slope"
    ts.map_run(_cmp_run(rid="c2", barrel=0.0105), "auto", None)
    rs = ts.responses(CMP_MANIFEST, "displacement")
    b = next(r for r in rs if r.response_key == "barrel_diameter")
    assert b.kind == "scalar" and b.evaluate_at == "final_x" and b.scalar_baseline == D0 and b.weight == 0.5
    assert b.extractor["x"] == rs[0].extractor["x"]
    caps = registry.create("solver", "surrogate_compression", {}).capabilities()
    assert {e.name for r in rs for e in r.extractor.values()} <= set(caps.extractors)
    st = ts.responses(CMP_MANIFEST, "strain")
    assert st[0].axis == "strain" and st[0].extractor["x"].name == "nodout_rel_disp"
    bx = make_plugin({"test_input": {"geometry": {"kind": "box"}}})
    bx.map_run(_cmp_run(dims={"height": H0, "width": 0.01, "thickness": 0.01}, barrel=0.012), "auto", None)
    assert [r.kind for r in bx.responses(CMP_MANIFEST, "displacement")] == ["curve"]


def test_t18_dimension_source_and_compliance(plugin_name, make_plugin):
    ts = _cmp(plugin_name, make_plugin)
    mat = _cmp_run(meta={"dimension_sources": {"height": "material", "diameter": "measured"}})
    iss = ts.validate({"test_key": "t1", "geometry": {"kind": "cylinder"}}, [mat], CMP_MANIFEST)
    assert E.SPECIMEN_DIMENSION_MISSING in {i.code for i in iss}
    ok = ts.validate({"test_key": "t1", "geometry": {"kind": "cylinder", "height": H0}}, [mat], CMP_MANIFEST)
    assert E.SPECIMEN_DIMENSION_MISSING not in {i.code for i in ok}
    sp = ts.param_space({"friction": {"mode": "fixed", "value": 0.1}, "compliance": {"mode": "identify"}}, CMP_MANIFEST)
    (c,) = sp.params
    assert (c.name, c.unit, c.stage, c.scale, c.lower, c.upper, c.initial) == ("compliance", "m/N", "elastic", "log",
                                                                                1e-9, 1e-5, 2e-8)
    assert ts.param_targets() == {"compliance": "sim:compliance"}
    assert E.COMPLIANCE_IDENTIFY_UNSUPPORTED in {i.code for i in ts.validate(
        {"test_key": "t1", "geometry": {"kind": "cylinder"}, "compliance": {"mode": "identify"},
         "displacement_channel": "strain"},
        [_cmp_run(channels={"force": _cmp_run().channels["force"], "strain": _cmp_run().channels["displacement"] / H0})],
        CMP_MANIFEST)}
