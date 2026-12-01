"""LsDynaAdapter: fallback(S-7), cleanup·keep 매핑(S-10), RunOverrides(S-11 덱 부분), 1요소(S-9, 가짜),
그리고 LS-DYNA 실행 필요 항목(@pytest.mark.lsdyna: S-6, S-11 explicit 실행, tet10 실행, 1요소 실제 실행)."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import numpy as np
import pytest

from matobserver.core.config import Config, load_config
from matobserver.core.errors import FALLBACK_EXPLICIT_USED, IncompatibleOverride
from matobserver.core.types import RunOverrides, RunState, TableRow, NeutralMaterial, ElasticBlock
from matobserver.deck import kfile
from matobserver.solvers.lsdyna.adapter import LsDynaAdapter, SolverRunFailed, keep_level

_FIX = Path(__file__).resolve().parents[2] / "fixtures" / "solver"


def _support():
    if "solver_support" not in sys.modules:
        spec = importlib.util.spec_from_file_location("solver_support", _FIX / "solver_support.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["solver_support"] = mod
        spec.loader.exec_module(mod)
    return sys.modules["solver_support"]


ss = _support()


class Never:
    def is_set(self):
        return False


OVR = RunOverrides(section_by_slot={"body": {"elform": 1, "hourglass": {"ihq": 6, "qm": 0.1}}}, forbid_mass_scaling=True)


# ---------------------------------------------------------------- S-7
def test_s7_implicit_failure_falls_back_to_explicit(tmp_path, monkeypatch):
    a = ss.fake_adapter()
    case = ss.make_case("bending3p-param", tmp_path)
    prep = a.prepare(case, {"body": ss.body_material()}, tmp_path / "run")
    assert (tmp_path / "run" / "explicit" / "main.k").is_file()
    ss.set_behavior(monkeypatch, tmp_path, {"implicit": "diverge", "explicit": "normal"})
    st = a.run(prep, 2, 30, Never())
    assert st.state is RunState.NORMAL and st.fallback_used is True and st.mode_used == "explicit"
    assert st.warnings[0].code == FALLBACK_EXPLICIT_USED
    ex = a.extract(prep, st)
    assert len(ex.curves["force_disp"].x) > 20 and "ke_ie_ratio_max" in ex.energy
    ss.set_behavior(monkeypatch, tmp_path, {"implicit": "error", "explicit": "error"})
    st = a.run(prep, 2, 30, Never())
    assert st.state is RunState.ERROR and st.fallback_used


def test_no_fallback_when_none_or_timeout(tmp_path, monkeypatch):
    a = ss.fake_adapter()
    fixed = ss.make_case("bending3p-fixed", tmp_path)  # fallback: none
    prep = a.prepare(fixed, {"body": ss.body_material()}, tmp_path / "run")
    assert not (tmp_path / "run" / "explicit").exists()
    ss.set_behavior(monkeypatch, tmp_path, {"implicit": "error"})
    st = a.run(prep, 1, 30, Never())
    assert st.state is RunState.ERROR and not st.fallback_used


# ---------------------------------------------------------------- S-10
def _populate(d: Path):
    names = ["main.k", "contact.k", "mo_params.k", "mo_output.k", "binout", "binout0001", "d3hsp", "messag", "mes0000",
             "mo_run.log", "d3plot", "d3plot01", "d3dump01", "runrsf", "d3full01", "scr0000", "adptmp", "fake_x.count"]
    for n in names:
        (d / n).write_text("x")


KEEP_DECK_LOG = {"main.k", "contact.k", "mo_params.k", "mo_output.k", "binout", "binout0001", "d3hsp", "messag",
                 "mes0000", "mo_run.log"}


@pytest.mark.parametrize("keep, expected", [
    ("all", None),
    ("results", KEEP_DECK_LOG | {"d3plot", "d3plot01"}),
    ("minimal", KEEP_DECK_LOG),
])
def test_s10_cleanup_keep_levels_and_inside_only(tmp_path, keep, expected):
    a = ss.fake_adapter()
    case = ss.make_case("bending3p-param", tmp_path)
    prep = a.prepare(case, {"body": ss.body_material()}, tmp_path / "run")
    for f in (tmp_path / "run").rglob("*"):
        if f.is_file():
            f.unlink()
    _populate(prep.workdir)
    (prep.workdir / "explicit").mkdir(exist_ok=True)
    _populate(prep.workdir / "explicit")
    outside = tmp_path / "outside_d3dump01"
    outside.write_text("keep me")
    try:
        (prep.workdir / "link_d3dump").symlink_to(outside)
        has_link = True
    except (OSError, NotImplementedError):  # Windows: 심볼릭 링크 권한 없음
        has_link = False
    a.cleanup(prep, keep)
    assert outside.read_text() == "keep me"
    if has_link:
        assert (prep.workdir / "link_d3dump").is_symlink()
    for d in (prep.workdir, prep.workdir / "explicit"):
        left = {p.name for p in d.iterdir() if p.is_file() and not p.is_symlink()}
        assert left == (set(left) if expected is None else expected)
        if expected is None:
            assert "d3dump01" in left


def test_s10_keep_all_files_disables_cleanup(tmp_path):
    a = ss.fake_adapter(**{"solver.keep_all_files": True})
    case = ss.make_case("bending3p-param", tmp_path)
    prep = a.prepare(case, {"body": ss.body_material()}, tmp_path / "run")
    (prep.workdir / "d3dump01").write_text("x")
    a.cleanup(prep, "minimal")
    assert (prep.workdir / "d3dump01").exists()


@pytest.mark.parametrize("mode, best, other", [("best", "results", "minimal"), ("all", "results", "results"),
                                                 ("none", "minimal", "minimal")])
def test_s10_keep_d3plot_mapping(mode, best, other):
    cfg = Config({"solver.keep_d3plot": mode})
    assert keep_level(cfg, best=True) == best and keep_level(cfg, best=False) == other
    assert keep_level(Config({"solver.keep_d3plot": mode, "solver.keep_all_files": True}), best=False) == "all"


# ---------------------------------------------------------------- S-11 (덱 부분)
def test_s11_overrides_write_elform_hourglass_and_force_explicit(tmp_path):
    a = ss.fake_adapter()
    case = ss.make_case("bending3p-param", tmp_path)
    prep = a.prepare(case, {"body": ss.body_material()}, tmp_path / "chk", overrides=OVR)
    assert prep.mode == "explicit" and not (tmp_path / "chk" / "explicit").exists()
    blocks = kfile.read_k(tmp_path / "chk" / "mo_mat_body.k")
    assert kfile.split_fields(next(b for b in blocks if b.name == "SECTION_SOLID").lines[0])[1] == "1"
    hg = next(b for b in blocks if b.name == "HOURGLASS")
    hgid = kfile.split_fields(hg.lines[0])[0]
    assert kfile.split_fields(hg.lines[0])[1:3] == ["6", "0.1"]
    assert kfile.split_fields(next(b for b in blocks if b.name == "PART").lines[1])[4] == hgid
    assert "*CONTROL_TIMESTEP" in (tmp_path / "chk" / "mo_controls.k").read_text()
    with pytest.raises(ValueError):
        a.prepare(case, {"body": ss.body_material()}, tmp_path / "chk2", mode="implicit", overrides=OVR)


def test_s11_mass_scaling_is_incompatible_override(tmp_path):
    a = ss.fake_adapter()
    fixed = ss.make_case("bending3p-fixed", tmp_path)
    with pytest.raises(IncompatibleOverride):
        a.prepare(fixed, {"body": ss.body_material()}, tmp_path / "chk", overrides=OVR)
    a.prepare(fixed, {"body": ss.body_material()}, tmp_path / "chk_ok",
              overrides=RunOverrides(section_by_slot={}, forbid_mass_scaling=False))


def test_s11_explicit_check_run_with_fake_records_ke_ie(tmp_path, monkeypatch):
    a = ss.fake_adapter()
    case = ss.make_case("bending3p-param", tmp_path)
    prep = a.prepare(case, {"body": ss.body_material()}, tmp_path / "chk", overrides=OVR)
    ss.set_behavior(monkeypatch, tmp_path, {"explicit": "normal", "implicit": "error"})
    st = a.run(prep, 2, 30, Never())
    assert st.state is RunState.NORMAL and st.mode_used == "explicit" and not st.fallback_used
    assert a.extract(prep, st).energy["ke_ie_ratio_max"] == pytest.approx(0.001, rel=1e-6)


# ---------------------------------------------------------------- S-9 (가짜 배치로 배선 확인)
@pytest.mark.parametrize("table", [
    ((0.0, 3.5e8), (0.02, 4.55e8), (0.1, 5.6e8), (0.2, 6.3e8)),
    ((0.0, 4.0e7), (0.01, 4.8e7), (0.05, 6.0e7)),
])
def test_s9_single_element_reproduces_table_fake(tmp_path, table):
    a = ss.fake_adapter()
    m = NeutralMaterial(ElasticBlock(2.1e11 if table[0][1] > 1e8 else 2.0e9, 0.3, 7850.0),
                        tuple(TableRow(e, s) for e, s in table))
    c = a.single_element_uniaxial(m, table[-1][0], tmp_path / "se", 30)
    assert c.x_quantity == "eff_plastic_strain" and c.y_quantity == "true_stress"
    sel = (c.x > 1e-4) & (c.x <= table[-1][0])  # 입력 테이블 범위 안만 비교(밖은 솔버 외삽)
    ref = np.interp(c.x[sel], [e for e, _ in table], [s for _, s in table])
    assert np.max(np.abs(c.y[sel] - ref) / ref) <= 0.01
    assert c.x.max() >= table[-1][0]


def test_single_element_failure_raises(tmp_path, monkeypatch):
    a = ss.fake_adapter(**{"solver.lsdyna.batch_command": [sys.executable, "-c", "import sys; sys.exit(1)"]})
    with pytest.raises(SolverRunFailed):
        a.single_element_uniaxial(ss.body_material(), 0.05, tmp_path / "se", 10)


# ================================================================ LS-DYNA 실제 실행 (기본 제외)
def _real_adapter() -> LsDynaAdapter:
    cfg = load_config()
    if not cfg.get("solver.lsdyna.script"):
        pytest.skip("solver.lsdyna.script not configured (set MATOBSERVER_CONFIG)")
    return LsDynaAdapter({"config": cfg})


def _real_case(tmp_path, topology="hex8", x_u=0.0004):
    mesh = ss.write_specimen(tmp_path / "mesh", nx=40, ny=5, nz=4, topology=topology)
    jig = ss.write_jig(tmp_path / "mesh" / "jig", n_arc=12, ny=6)
    case = ss.make_case("bending3p-param", tmp_path, mesh=mesh, jig=jig, x_u=x_u)
    if topology != "hex8":
        import dataclasses

        slots = tuple(dataclasses.replace(b, section={"keyword": "SECTION_SOLID", "elform": 13 if topology == "tet4" else 16})
                      for b in case.slots)
        case = dataclasses.replace(case, slots=slots)
    return case


@pytest.mark.lsdyna
def test_s6_bending_sample_deck_implicit_matches_beam_theory(tmp_path):
    """S-6: 3점굽힘 샘플 덱 implicit 정상 종료, F-δ 초기 기울기 vs 보 이론 4Ebh³/L³ ≤5%."""
    a = _real_adapter()
    case = _real_case(tmp_path)
    mat = ss.body_material(E=2.0e9, sy=None)
    prep = a.prepare(case, {"body": mat}, tmp_path / "run", mode="implicit")
    st = a.run(prep, int(a.config.get("solver.lsdyna.ncpu")), float(a.config.get("solver.run_timeout_s")), Never())
    assert st.state is RunState.NORMAL and st.mode_used == "implicit", st.termination_message
    c = a.extract(prep, st).curves["force_disp"]
    assert len(c.x) >= 20
    from matobserver.verify.recipe_checks import beam_stiffness, initial_slope

    k = initial_slope(c.x, c.y, 0.1, 0.4)
    k_th = beam_stiffness(2.0e9, ss.WIDTH, ss.THICK, ss.SPAN)
    assert abs(k / k_th - 1.0) <= 0.05


@pytest.mark.lsdyna
def test_s11_explicit_check_run_records_ke_ie(tmp_path):
    a = _real_adapter()
    case = _real_case(tmp_path)
    prep = a.prepare(case, {"body": ss.body_material()}, tmp_path / "chk", overrides=OVR)
    st = a.run(prep, int(a.config.get("solver.lsdyna.ncpu")), float(a.config.get("solver.run_timeout_s")), Never())
    assert st.state is RunState.NORMAL and st.mode_used == "explicit"
    ex = a.extract(prep, st)
    assert "ke_ie_ratio_max" in ex.energy and np.isfinite(ex.energy["ke_ie_ratio_max"])


@pytest.mark.lsdyna
@pytest.mark.parametrize("topology", ["tet4"])
def test_tet_specimen_runs_without_negative_volume(tmp_path, topology):
    """module-boundaries.md §2 주: tet 샘플 덱 실제 실행. tet10은 Impl-Mesh 픽스처(tests/fixtures/mesh/)가 생기면
    그 파일로 같은 검사를 한다(없으면 skip)."""
    a = _real_adapter()
    case = _real_case(tmp_path, topology=topology)
    prep = a.prepare(case, {"body": ss.body_material(sy=None)}, tmp_path / "run", mode="implicit")
    st = a.run(prep, int(a.config.get("solver.lsdyna.ncpu")), float(a.config.get("solver.run_timeout_s")), Never())
    assert st.state is RunState.NORMAL, st.termination_message
    assert "negative volume" not in (Path(prep.main_file).parent / "d3hsp").read_text().lower()


@pytest.mark.lsdyna
def test_tet10_mesh_fixture_runs(tmp_path):
    import dataclasses

    mesh_fix = Path(__file__).resolve().parents[2] / "fixtures" / "mesh"
    cands = sorted(mesh_fix.glob("*tet10*.k")) if mesh_fix.is_dir() else []
    if not cands:
        pytest.skip("no tet10 sample in tests/fixtures/mesh/ (Impl-Mesh)")
    a = _real_adapter()
    case = _real_case(tmp_path)
    md = kfile.read_mesh(cands[0])
    assert md.solid_kind() == "tet10"
    pid = next(iter(md.solids.values()))[0]
    mesh = dataclasses.replace(case.specimen_mesh, mesh_path=cands[0])
    slots = tuple(dataclasses.replace(b, part_ids=(pid,), section={"keyword": "SECTION_SOLID", "elform": 16})
                  for b in case.slots)
    case = dataclasses.replace(case, specimen_mesh=mesh, slots=slots)
    prep = a.prepare(case, {"body": ss.body_material(sy=None)}, tmp_path / "run", mode="implicit")
    st = a.run(prep, int(a.config.get("solver.lsdyna.ncpu")), float(a.config.get("solver.run_timeout_s")), Never())
    assert st.state is RunState.NORMAL, st.termination_message
    assert "negative volume" not in (Path(prep.main_file).parent / "d3hsp").read_text().lower()


@pytest.mark.lsdyna
def test_s9_single_element_real_run(tmp_path):
    a = _real_adapter()
    m = NeutralMaterial(ElasticBlock(2.1e11, 0.3, 7850.0),
                        (TableRow(0.0, 3.5e8), TableRow(0.02, 4.55e8), TableRow(0.1, 5.6e8), TableRow(0.2, 6.3e8)))
    c = a.single_element_uniaxial(m, 0.2, tmp_path / "se", float(a.config.get("solver.run_timeout_s")))
    sel = (c.x > 1e-3) & (c.x <= m.table[-1].plastic_strain)
    ref = np.interp(c.x[sel], [r.plastic_strain for r in m.table], [r.true_stress for r in m.table])
    assert np.max(np.abs(c.y[sel] - ref) / ref) <= float(a.config.get("verify.roundtrip_tol"))


# ================================================================ (1.4) 압축: 능력·family (가짜) + 실제 실행 S-16·S-17
import dataclasses  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402

from matobserver.core.errors import IncompatibleMaterial  # noqa: E402


def test_capabilities_14_and_version():
    a = ss.fake_adapter()
    c = a.capabilities()
    assert a.version == "1.1.0" and LsDynaAdapter.version == "1.1.0"
    assert {"nodout_radial_max", "field_percentile"} <= c.extractors
    assert getattr(c, "model_dimensions", a.MODEL_DIMENSIONS) == frozenset({"3d", "axisym"})
    assert getattr(c, "material_families", a.MATERIAL_FAMILIES) == frozenset({"j2_plasticity"})


def test_s17_family_and_blocks_rejected_on_prepare_and_render(tmp_path):
    a = ss.fake_adapter()
    el = ss.compression_material().elastic
    case = ss.make_case("compression-axisym", tmp_path)
    with pytest.raises(IncompatibleMaterial, match="family"):
        a.prepare(case, {"body": ss.NeutralMaterial14(el, family="crushable_foam")}, tmp_path / "x")
    with pytest.raises(IncompatibleMaterial, match="blocks"):
        a.prepare(case, {"body": ss.NeutralMaterial14(el, blocks={"hyperelastic": {"c10": 1.0}})}, tmp_path / "y")
    with pytest.raises(IncompatibleMaterial):
        a.render_card(ss.NeutralMaterial14(el, family="cohesive"), case.slots[0], {})


def test_axisym_thickness_option_written(tmp_path):
    a = ss.fake_adapter()
    a.options["axisym_thickness_mm"] = 10.0
    case = ss.make_case("compression-axisym", tmp_path)
    prep = a.prepare(case, {"body": ss.compression_material()}, tmp_path / "t10")
    sec = next(b for b in kfile.read_k(prep.workdir / "mo_mat_body.k") if b.name == "SECTION_SHELL")
    assert [float(v) for v in kfile.split_fields(sec.lines[1])[:4]] == [10.0] * 4
    # implicit + fallback explicit 덱도 같은 옵션
    sec2 = next(b for b in kfile.read_k(prep.workdir / "explicit" / "mo_mat_body.k") if b.name == "SECTION_SHELL")
    assert kfile.split_fields(sec2.lines[1]) == kfile.split_fields(sec.lines[1])


# ---------------------------------------------------------------- 실제 LS-DYNA (G3 근거 데이터 기록)
def _g3_record(tmp_path, name: str, data: dict) -> None:
    """G3 비교값 기록: tmp 폴더 JSON + 환경변수 MATOBSERVER_G3_DIR 이 있으면 그 폴더에도(Verifier 수집용)."""
    text = json.dumps(data, indent=2, sort_keys=True, default=float)
    (tmp_path / f"{name}.json").write_text(text)
    out = os.environ.get("MATOBSERVER_G3_DIR")
    if out:
        Path(out).mkdir(parents=True, exist_ok=True)
        (Path(out) / f"{name}.json").write_text(text)
    print(f"[G3] {name}: {text}")


def _real_compression_case(tmp_path, recipe, *, n=12, x_u=0.0002, mu=0.0, elform=None, sub="c"):
    d = tmp_path / sub
    if recipe == "compression-axisym":
        mesh = ss.write_axisym_specimen(d / "mesh", nr=n, ny=2 * n)
    elif recipe == "compression-quarter":
        mesh = ss.write_quarter_box(d / "mesh", nx=n // 2, ny=n // 2, nz=n)
    else:
        mesh = ss.write_eighth_box(d / "mesh", nx=n // 2, ny=n // 2, nz=n // 2)
    jig = ss.write_platen_jig(d / "mesh" / "jig", mesh, n=2 * n, elform=elform or 15)
    case = ss.make_case(recipe, d, mesh=mesh, jig=jig, x_u=x_u, params={"fric": mu})
    if elform is not None and recipe == "compression-axisym":
        slots = tuple(dataclasses.replace(b, section={**dict(b.section), "elform": elform}) for b in case.slots)
        case = dataclasses.replace(case, slots=slots)
    return case


def _run_real(a, case, mat, workdir):
    prep = a.prepare(case, {"body": mat}, workdir, mode="implicit")
    st = a.run(prep, int(a.config.get("solver.lsdyna.ncpu")), float(a.config.get("solver.run_timeout_s")), Never())
    return prep, st


def _k0(c):
    from matobserver.core.config import Config
    from matobserver.verify.recipe_checks import fitted_slope

    return fitted_slope(c.x, c.y, Config(), "max_slope")


@pytest.mark.lsdyna
def test_s16_axisym_cylinder_implicit_slope_and_g3_data(tmp_path):
    """S-16: 축대칭 원기둥 h/D = 1 implicit 정상 종료·음 면적 없음, 무마찰(μ = 0) 초기 기울기 vs E·A₀/h₀ ≤3%.
    기록(G3-1·2·3·4·5): ELFORM 14·15·3D eighth hex8 기울기, μ = 0.1·공칭 0.3 하중, rcforc 접촉 1 존재, hourglass/내부
    에너지 비, 두께 칸 1.0 vs 10.0 결과 차."""
    a = _real_adapter()
    E = 7.0e10
    elastic = ss.compression_material(E=E, sy=None)
    k_th = E * math.pi * ss.CYL_D ** 2 / 4.0 / ss.CYL_H
    g3: dict = {"k_th_N_per_m": k_th}
    curves = {}
    for elform in (15, 14):
        case = _real_compression_case(tmp_path, "compression-axisym", elform=elform, sub=f"e{elform}")
        prep, st = _run_real(a, case, elastic, tmp_path / f"run{elform}")
        assert st.state is RunState.NORMAL and st.mode_used == "implicit", st.termination_message
        d3hsp = (Path(prep.main_file).parent / "d3hsp").read_text(errors="replace").lower()
        assert "negative volume" not in d3hsp and "negative area" not in d3hsp
        ex = a.extract(prep, st)
        c = ex.curves["force_disp"]
        assert len(c.x) >= 20, "G3-3: rcforc contact 1 (2D contact) output missing"
        curves[elform] = c
        g3[f"elform{elform}_k_ratio"] = _k0(c) / k_th
        try:
            from matobserver.solvers.lsdyna.binout import open_binout

            src = open_binout(Path(prep.main_file).parent)
            hg = np.asarray(src.read("glstat", "hourglass_energy"), float)
            ie = np.asarray(src.read("glstat", "internal_energy"), float)
            g3[f"elform{elform}_hourglass_ie_ratio_max"] = float(np.max(hg[1:] / np.maximum(ie[1:], 1e-30)))  # G3-4
        except Exception as e:  # noqa: BLE001
            g3[f"elform{elform}_hourglass_ie_ratio_max"] = f"unavailable: {e!r}"
    assert abs(g3["elform15_k_ratio"] - 1.0) <= 0.03  # S-16 판정 (G3-2: force_scale 2π 가정 포함)
    # G3-5: 두께 칸 10.0
    a10 = _real_adapter()
    a10.options["axisym_thickness_mm"] = 10.0
    case = _real_compression_case(tmp_path, "compression-axisym", sub="t10")
    prep, st = _run_real(a10, case, elastic, tmp_path / "run_t10")
    c10 = a10.extract(prep, st).curves["force_disp"]
    g3["thickness_10_vs_1_max_rel_diff"] = float(np.max(np.abs(c10.y - curves[15].y)) / np.max(np.abs(curves[15].y)))
    # G3-1: 3D eighth hex8 기준 해
    case8 = _real_compression_case(tmp_path, "compression-eighth", sub="e8")
    prep8, st8 = _run_real(a, case8, elastic, tmp_path / "run8")
    assert st8.state is RunState.NORMAL, st8.termination_message
    k8 = _k0(a.extract(prep8, st8).curves["force_disp"])
    g3["hex8_eighth_k_ratio"] = k8 / k_th
    g3["elform15_vs_hex8_slope_diff"] = g3["elform15_k_ratio"] * k_th / k8 - 1.0
    g3["elform14_vs_hex8_slope_diff"] = g3["elform14_k_ratio"] * k_th / k8 - 1.0
    # G3-1: μ = 0.1, 공칭 변형률 0.3 하중(ELFORM 14·15·hex8)
    plastic = ss.compression_material(E=E, sy=2.0e8)
    x_u = 0.3 * ss.CYL_H
    for tag, recipe, ef in (("elform15", "compression-axisym", 15), ("elform14", "compression-axisym", 14),
                            ("hex8", "compression-eighth", None)):
        cs = _real_compression_case(tmp_path, recipe, x_u=x_u, mu=0.1, elform=ef, sub=f"p_{tag}")
        pp, sp = _run_real(a, cs, plastic, tmp_path / f"runp_{tag}")
        g3[f"{tag}_mu0.1_state"] = sp.state.value
        if sp.state is RunState.NORMAL:
            cc = a.extract(pp, sp).curves["force_disp"]
            g3[f"{tag}_mu0.1_F_at_0.3_N"] = float(np.interp(x_u, cc.x, cc.y))
    _g3_record(tmp_path, "s16_axisym", g3)


@pytest.mark.lsdyna
def test_s17_eighth_box_slope_and_quarter_comparison(tmp_path):
    """S-17: 3D eighth box 초기 기울기 vs E·W·T/h₀ ≤3%, μ = 0.1 소성 하중이 quarter 전 높이 모델과 ≤1%(G3-11)."""
    a = _real_adapter()
    E = 7.0e10
    k_th = E * ss.BOX_W * ss.BOX_T / ss.BOX_H
    case = _real_compression_case(tmp_path, "compression-eighth", sub="el")
    prep, st = _run_real(a, case, ss.compression_material(E=E, sy=None), tmp_path / "run_el")
    assert st.state is RunState.NORMAL, st.termination_message
    k = _k0(a.extract(prep, st).curves["force_disp"])
    g3 = {"eighth_k_ratio": k / k_th}
    assert abs(k / k_th - 1.0) <= 0.03
    plastic = ss.compression_material(E=E, sy=2.0e8)
    x_u = 0.3 * ss.BOX_H
    loads = {}
    for recipe in ("compression-eighth", "compression-quarter"):
        cs = _real_compression_case(tmp_path, recipe, x_u=x_u, mu=0.1, sub=f"p_{recipe}")
        pp, sp = _run_real(a, cs, plastic, tmp_path / f"runp_{recipe}")
        assert sp.state is RunState.NORMAL, sp.termination_message
        cc = a.extract(pp, sp).curves["force_disp"]
        loads[recipe] = float(np.interp(x_u, cc.x, cc.y))
    g3.update({f"{r}_F_at_0.3_N": v for r, v in loads.items()})
    rel = abs(loads["compression-eighth"] / loads["compression-quarter"] - 1.0)
    g3["eighth_vs_quarter_rel_diff"] = rel
    _g3_record(tmp_path, "s17_eighth", g3)
    assert rel <= 0.01  # G3-11


@pytest.mark.lsdyna
def test_g3_9_axisym_mu03_to_nominal_06_implicit(tmp_path):
    """G3-9: 축대칭 μ = 0.3 에서 공칭 0.6 까지 implicit 정상 종료(기록 + 판정)."""
    a = _real_adapter()
    cs = _real_compression_case(tmp_path, "compression-axisym", x_u=0.6 * ss.CYL_H, mu=0.3, sub="g39")
    pp, sp = _run_real(a, cs, ss.compression_material(), tmp_path / "run_g39")
    _g3_record(tmp_path, "g3_9_axisym_mu03", {"state": sp.state.value, "mode_used": sp.mode_used,
                                              "message": sp.termination_message})
    assert sp.state is RunState.NORMAL and sp.mode_used == "implicit"
