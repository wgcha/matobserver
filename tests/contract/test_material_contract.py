"""MaterialModel 계약 테스트 M1–M8 (plugins.md §5.3). 소유: Impl-Optim."""

from __future__ import annotations

import math

import numpy as np
import pytest

from matobserver.core.types import ElasticBlock, NeutralMaterial, TableRow, neutral_material_violations

PLUGIN_TYPE = "material_model"
REF = NeutralMaterial(ElasticBlock(2.0e9, 0.38, 1200.0), (TableRow(0.0, 4.0e7), TableRow(0.05, 5.0e7)))
HINTS = {"E0": 2.2e9, "sigma_y0": 4.0e7, "eps_p_max0": 0.05}
CONFIGS = [{}, {"hardening_law": "voce"}, {"hardening_law": "swift_voce"}, {"table_nodes": 5, "node_spacing": "linear"},
           {"node_spacing": "explicit", "strain_nodes": [0.0, 0.002, 0.01, 0.05]}]


def _model(make_plugin, opts=None, hints=HINTS, ref=REF):
    try:
        m = make_plugin(opts or {})
    except (ValueError, TypeError):
        pytest.skip("option set not applicable to this model")
    m.bind(ref)
    m.initial_guess(hints)
    return m


def _points(space, rng, n):
    pts = [{p.name: p.lower for p in space.params}, {p.name: p.upper for p in space.params},
           {p.name: p.initial for p in space.params}]
    for _ in range(n):
        th = {}
        for p in space.params:
            u = rng.random()
            th[p.name] = math.exp(math.log(p.lower) + u * math.log(p.upper / p.lower)) if p.scale == "log" else \
                p.lower + u * (p.upper - p.lower)
        pts.append(th)
    return pts


@pytest.mark.parametrize("opts", CONFIGS)
def test_m1_param_space(make_plugin, opts):
    m = _model(make_plugin, opts)
    sp = m.param_space()
    names = sp.names()
    assert len(set(names)) == len(names)
    stages = m.capabilities().stages
    for p in sp.params:
        assert p.lower < p.upper
        assert p.initial is not None and p.lower <= p.initial <= p.upper
        assert p.stage in stages
        if p.scale == "log":
            assert p.lower > 0


@pytest.mark.parametrize("opts", CONFIGS)
def test_m2_invariants(make_plugin, opts):
    m = _model(make_plugin, opts)
    rng = np.random.default_rng(0)
    bad = 0
    for th in _points(m.param_space(), rng, 500):
        bad += bool(neutral_material_violations(m.to_neutral(th)))
    assert bad == 0


def test_m2_no_hints(make_plugin):
    m = _model(make_plugin, {}, hints={}, ref=None)
    rng = np.random.default_rng(1)
    for th in _points(m.param_space(), rng, 50):
        assert not neutral_material_violations(m.to_neutral(th))


def test_m3_determinism(make_plugin):
    a, b = _model(make_plugin), _model(make_plugin)
    th = {p.name: p.initial for p in a.param_space().params}
    assert a.param_space() == b.param_space()
    assert a.to_neutral(th).to_card_blocks() == b.to_neutral(th).to_card_blocks()


def test_m4_card_block_keys(make_plugin):
    m = _model(make_plugin)
    cb = m.to_neutral({p.name: p.initial for p in m.param_space().params}).to_card_blocks()
    assert set(cb) == {"elastic", "table", "rate_table"}
    assert set(cb["elastic"]) == {"youngs_modulus", "poisson_ratio", "density"}
    if cb["table"] is not None:
        assert all(set(r) == {"plastic_strain", "true_stress"} for r in cb["table"])


def test_m5_nu_rho_from_reference(make_plugin):
    m = _model(make_plugin)
    nm = m.to_neutral({p.name: p.initial for p in m.param_space().params})
    assert nm.elastic.poisson_ratio == REF.elastic.poisson_ratio
    assert nm.elastic.density == REF.elastic.density


def test_m6_produces_table_flag(make_plugin):
    m = _model(make_plugin)
    nm = m.to_neutral({p.name: p.initial for p in m.param_space().params})
    if not m.capabilities().produces_table:
        assert nm.table is None
    else:
        assert nm.table is not None


def test_m7_coeff_analytic(make_plugin, plugin_name):
    if plugin_name != "mat024_coeff":
        pytest.skip("mat024_coeff only")
    for law in ("swift", "voce", "swift_voce"):
        m = _model(make_plugin, {"hardening_law": law})
        th = {p.name: p.initial for p in m.param_space().params}
        th.update({"K": 6.0e8, "eps0": 0.004, "n": 0.22, "sigma_y": 3.0e8, "Q": 1.5e8, "b": 35.0, "alpha": 0.3})
        th = {k: v for k, v in th.items() if k in m.param_space().names()}
        for row in m.to_neutral(th).table:
            e = row.plastic_strain
            sw = th.get("K", 0) * (th.get("eps0", 1) + e) ** th.get("n", 1) if "K" in th else 0.0
            vo = th["sigma_y"] + th["Q"] * (1 - math.exp(-th["b"] * e)) if "Q" in th else 0.0
            ref = {"swift": sw, "voce": vo, "swift_voce": th.get("alpha", 0) * sw + (1 - th.get("alpha", 0)) * vo}[law]
            assert abs(row.true_stress - ref) <= 1e-9 * ref


def test_m8_table_monotonic(make_plugin, plugin_name):
    if plugin_name != "mat024_table":
        pytest.skip("mat024_table only")
    m = _model(make_plugin, {"table_nodes": 9})
    rng = np.random.default_rng(5)
    viol = 0
    for th in _points(m.param_space(), rng, 500):
        s = [r.true_stress for r in m.to_neutral(th).table]
        viol += any(b < a for a, b in zip(s, s[1:]))
    assert viol == 0


def test_m9_call_order(make_plugin):
    """(1.1) bind → initial_guess → param_space 순서에서 initial 이 경계 안, 같은 순서면 결정적."""
    spaces = []
    for _ in range(2):
        m = make_plugin({})
        m.bind(REF)
        g = m.initial_guess(HINTS)
        sp = m.param_space()
        for p in sp.params:
            assert p.lower <= p.initial <= p.upper
            if p.name in g:
                assert p.lower <= g[p.name] <= p.upper
        spaces.append(sp)
    assert spaces[0] == spaces[1]


def test_m10_resolved_options_and_regularization(make_plugin, plugin_name):
    m = _model(make_plugin, {})
    ro = m.resolved_options()
    assert isinstance(ro, dict)
    if plugin_name != "mat024_table":
        return
    assert "max_strain" in ro and "smoothing_weight" in ro
    th = {p.name: p.initial for p in m.param_space().params}
    lin = dict(th)
    nodes = np.asarray(m.nodes)
    slope = 1e9
    for i in range(1, len(nodes)):
        lin[f"dsig_{i}"] = slope * (nodes[i] - nodes[i - 1])
    r = m.regularization_residuals(lin)
    assert len(r) == len(nodes) - 2 and np.allclose(r, 0.0, atol=1e-9)
    m0 = _model(make_plugin, {"smoothing_weight": 0.0})
    assert m0.regularization_residuals(th).size == 0
    auto = _model(make_plugin, {"max_strain_auto": True, "max_strain": 0.2})
    assert auto.resolved_options()["max_strain"] == pytest.approx(min(0.2, HINTS["eps_p_max0"] + HINTS["sigma_y0"] / HINTS["E0"]))



def _rand_theta(m, rng):
    th = {}
    for p in m.param_space().params:
        u = rng.random()
        th[p.name] = math.exp(math.log(p.lower) + u * math.log(p.upper / p.lower)) if p.scale == "log" else \
            p.lower + u * (p.upper - p.lower)
    return th


@pytest.mark.parametrize("opts", [{}, {"table_nodes": 5, "node_spacing": "linear"},
                                  {"node_spacing": "explicit", "strain_nodes": [0.0, 0.002, 0.01, 0.05, 0.2]},
                                  {"smoothing_weight": 0.3, "first_node_strain": 0.005}])
def test_m10_s_ref_is_sigma_y_over_first_node(make_plugin, plugin_name, opts):
    """(1.6) 계약 M10: r_i = √w·(s_{i+1} − s_i)/s_ref, s_ref = σ_y/ε₁(ε₁ = 첫 비영 노드 εp) — 임의 θ에서 ≤1e-12."""
    if plugin_name != "mat024_table":
        pytest.skip("mat024_table 전용")
    m = _model(make_plugin, opts)
    nodes = np.asarray(m.nodes)
    w = float(m.resolved_options()["smoothing_weight"])
    rng = np.random.default_rng(7)
    for _ in range(20):
        th = _rand_theta(m, rng)
        sig = th["sigma_y"] + np.concatenate([[0.0], np.cumsum([max(0.0, th[f"dsig_{i}"]) for i in range(1, len(nodes))])])
        s = np.diff(sig) / np.diff(nodes)
        want = math.sqrt(w) * np.diff(s) / (th["sigma_y"] / nodes[1])
        got = m.regularization_residuals(th)
        assert got.shape == want.shape
        assert np.max(np.abs(got - want)) <= 1e-12 * max(1.0, float(np.max(np.abs(want))))


def test_m10_max_strain_auto_formula(make_plugin, plugin_name):
    """(1.6) plugins.md §4.3: table max(eps_p_max0 + σ_y0/E0, 2·first_node_strain) — 설정 0.2는 상한 아님,
    coeff max(0.2, 1.2·(eps_p_max0 + σ_y0/E0))."""
    if plugin_name not in ("mat024_table", "mat024_coeff"):
        pytest.skip("mat024 전용")
    for hints in (HINTS, {"E0": 2.5e9, "sigma_y0": 4.5e7, "eps_p_max0": 0.45}, {"eps_p_max0": 0.0005}):
        m = _model(make_plugin, {"max_strain_auto": True}, hints=hints)
        hi = hints["eps_p_max0"] + (hints["sigma_y0"] / hints["E0"] if "E0" in hints else 0.0)
        got = m.resolved_options()["max_strain"]
        if plugin_name == "mat024_table":
            assert got == pytest.approx(max(hi, 2 * 0.002), rel=1e-12)
            assert m.nodes[-1] == pytest.approx(got, rel=1e-12)
        else:
            assert got == pytest.approx(max(0.2, 1.2 * hi), rel=1e-12)


# ---- (1.4) M11·M12 ----
FLOW_E = np.linspace(0.0, 0.4, 16)
FLOW_S = 9.0e7 * (0.01 + FLOW_E) ** 0.15
FLOW = {**{f"flow_eps_{k:02d}": float(v) for k, v in enumerate(FLOW_E)},
        **{f"flow_sig_{k:02d}": float(v) for k, v in enumerate(FLOW_S)}}
HINTS_C = {"E0": 2.5e9, "sigma_y0": 4.5e7, "eps_p_max0": 0.45}


def test_m11_family_j2(make_plugin):
    m = _model(make_plugin)
    assert getattr(m.capabilities(), "family", "j2_plasticity") == "j2_plasticity"
    nm = m.to_neutral({p.name: p.initial for p in m.param_space().params})
    assert getattr(nm, "family", "j2_plasticity") == "j2_plasticity" and dict(getattr(nm, "blocks", {})) == {}
    assert set(nm.to_card_blocks()) == {"elastic", "table", "rate_table"}


def test_m12_flow_hints(make_plugin, plugin_name):
    plain = _model(make_plugin, {}, hints=HINTS_C)
    sp0 = plain.param_space()
    hinted = _model(make_plugin, {}, hints={**HINTS_C, **FLOW, "mu0": 0.1})
    sp = hinted.param_space()
    assert [(p.name, p.lower, p.upper) for p in sp.params] == [(p.name, p.lower, p.upper) for p in sp0.params]
    for p in sp.params:
        assert p.lower <= p.initial <= p.upper
    again = _model(make_plugin, {}, hints=HINTS_C)
    assert again.param_space() == sp0  # 힌트 없으면 1.3과 같은 initial(비트 동일)
    init = {p.name: p.initial for p in sp.params}
    if plugin_name == "mat024_table":
        nodes = np.asarray(hinted.nodes)
        want = np.maximum.accumulate(np.interp(nodes, FLOW_E, FLOW_S))
        got = hinted.node_stresses(init)
        assert np.max(np.abs(got / want - 1)) <= 1e-9
    elif plugin_name == "mat024_coeff":
        init0 = {p.name: p.initial for p in sp0.params}
        assert hinted.flow_rms(init) <= hinted.flow_rms(init0)
        assert hinted.flow_rms(init) <= 1e-3
    else:
        assert init == {p.name: p.initial for p in sp0.params}


# ---- (1.7) M13 ----
def test_m13_plastic_phase1_fixed(make_plugin, plugin_name):
    """(1.7) 계약 M13(plugins.md §4.3): `plastic_phase1_fixed`의 이름은 모두 `param_space()`의 plastic 단계 지역 이름이고
    plastic 변수 전부는 아니다(1구간에 풀 변수가 남음). 1.7 값: `mat024_coeff` swift = ("eps0",), 그 밖 ()."""
    for opts in CONFIGS:
        m = _model(make_plugin, opts) if opts else _model(make_plugin)
        fixed = tuple(m.capabilities().plastic_phase1_fixed)
        plastic = [p.name for p in m.param_space().params if p.stage == "plastic"]
        assert set(fixed) <= set(plastic) and (not fixed or len(fixed) < len(plastic)), (opts, fixed, plastic)
        law = getattr(m, "law", None)
        want = ("eps0",) if (plugin_name == "mat024_coeff" and law == "swift") else ()
        assert fixed == want, (plugin_name, opts, fixed)
