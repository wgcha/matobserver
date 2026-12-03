"""SolverAdapter 계약 테스트 S1–S20 (plugins.md §5.2). 소유: Impl-Solver.

레지스트리의 `enabled: true` solver 전부에 대해 매개변수화된다(conftest `plugin_name`). 구현별 차이(가짜 실행 환경,
고장 주입, 생성 재료 파일 읽기)는 아래 `Harness`가 맡고 판정은 공통이다.

* `lsdyna`: 실행 없는 단위는 가짜 배치 스크립트(tests/fixtures/solver/fake_lsdyna.py). 실제 실행 항목은
  tests/unit/solvers_lsdyna/test_adapter.py 의 `@pytest.mark.lsdyna`.
* `surrogate_beam`(Impl-Optim 기준 구현): 고장 주입은 매니페스트 `surrogate` 키. 라이선스 모사(S7)는 해당 없음 → skip.
  구현이 레지스트리에 없으면 매개변수화되지 않는다.
* (1.4) S14–S18: 압축 픽스처 레시피(compression-axisym, compression-eighth). core 1.4 타입(`MeshResult.model_dimension`
  등)이 아직 없으면 tests 스텁(solver_support `*14`)으로 `lsdyna`만 돌리고, 다른 구현은 core 반영 후 판정한다.
* (1.7) S19 라이선스 대기 분류는 `lsdyna`만(plugins.md §4.2 「대리모델 솔버는 해당 없음」): 가짜 배치 스크립트 동작
  `license_wait`(대기 문구만 쓰고 시간 초과까지 머묾, 선택: 획득 문구·binout 1단계). 문구·패턴은 시험 전용(G3-16 전).
* (1.8) S20 탄성 운동학 선언: `lsdyna` 선언·레지스트리 버전(module-boundaries.md S-23)은 바로 판정한다. 대리모델
  (`surrogate_beam`·`surrogate_compression`) 선언과 압축 대리모델 탄성 구간 μ 무관 사례는 대리모델 선언 코드
  (Impl-Optim, 구현 묶음 N-B)를 판정하므로, 대리모델이 아직 1.7 상태(1.7 레지스트리 버전 + 선언 없음)이면
  「N-B 병합 뒤 활성」으로 skip하고 선언이 들어오면(또는 버전이 오르면) 자동으로 판정한다.
"""

from __future__ import annotations

import dataclasses
import hashlib
import importlib.util
import json
import math
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from matobserver.core.config import Config
from matobserver.core.errors import IncompatibleMaterial, IncompatibleOverride
from matobserver.core.types import (
    ElasticBlock,
    ElasticKinematics,
    NeutralMaterial,
    RunOverrides,
    RunState,
    SolverAdapter,
    SolverCapabilities,
    TableRow,
)

PLUGIN_TYPE = "solver"
_FIX = Path(__file__).resolve().parents[1] / "fixtures" / "solver"


def _support():
    if "solver_support" not in sys.modules:
        spec = importlib.util.spec_from_file_location("solver_support", _FIX / "solver_support.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["solver_support"] = mod
        spec.loader.exec_module(mod)
    return sys.modules["solver_support"]


ss = _support()
CFG = Config()


class Never:
    def is_set(self) -> bool:
        return False


class Flag:
    def __init__(self) -> None:
        self.ev = threading.Event()

    def is_set(self) -> bool:
        return self.ev.is_set()


# ======================================================================================
# 구현별 하네스
# ======================================================================================
class Harness:
    grace_s = float(CFG.get("solver.kill_grace_s"))
    poll_s = float(CFG.get("solver.poll_interval_s"))

    def __init__(self, make_plugin, monkeypatch, tmp: Path) -> None:
        self.make_plugin, self.mp, self.tmp = make_plugin, monkeypatch, tmp

    def adapter(self) -> Any:
        return self.make_plugin({})

    def case(self, recipe: str = "bending3p-param", sub: str = "c"):
        rdir = self.tmp / "recipes" / recipe
        if not rdir.exists():
            shutil.copytree(ss.RECIPES / recipe, rdir)
        return ss.make_case(recipe, self.tmp / sub, recipe_dir=rdir)

    def inject(self, case, fault: str):
        """fault ∈ normal|error|hang|license|fail_implicit|mass_scaling → (case, cancel 토큰) 또는 pytest.skip."""
        return case, Never()

    def read_material(self, prepared, slot: str, mid: int) -> NeutralMaterial:
        pytest.skip("no material reader for this adapter")

    def check_override_deck(self, prepared) -> None:
        pytest.skip("no deck inspection for this adapter")

    # ---- (1.4) ----
    def compression_case(self, recipe: str = "compression-axisym", sub: str = "cc", **kw):
        rdir = self.tmp / "recipes" / recipe
        if not rdir.exists():
            shutil.copytree(ss.RECIPES / recipe, rdir)
        return ss.make_case(recipe, self.tmp / sub, recipe_dir=rdir, **kw)

    def check_axisym_deck(self, prepared, elform: int, hourglass) -> None:
        pytest.skip("no deck inspection for this adapter")

    def reference_radial_max(self) -> None:
        pytest.skip("no reference result fixture for this adapter")

    def reference_field_percentile(self) -> None:
        pytest.skip("no reference result fixture for this adapter")

    def symmetry_source(self) -> None:
        pytest.skip("no raw-result symmetry check for this adapter")

    # ---- (1.7) ----
    def license_wait_run(self, sub: str, behavior: dict, *, wait_patterns=(), acquired_patterns=(), timeout_s: float,
                         max_wait_s: float):
        pytest.skip("license wait classification applies to lsdyna only (plugins.md §4.2)")

    #: S15 「배율만 다른 두 매니페스트」를 같은 원시 결과의 재추출로 비교할 수 있는가(LS-DYNA: binout 은 매니페스트와 무관).
    #: 해석적 대리모델은 매니페스트 배율로 원시값을 만들므로(전체 응답 = 원시 × 배율이 항등) 해당 없음.
    raw_output_rescaled = False


class LsDynaHarness(Harness):
    raw_output_rescaled = True

    def __init__(self, *a) -> None:
        super().__init__(*a)
        self.cfg = ss.fake_config()
        self.grace_s = float(self.cfg.get("solver.kill_grace_s"))
        self.poll_s = float(self.cfg.get("solver.poll_interval_s"))

    def adapter(self):
        return self.make_plugin({"config": self.cfg})

    def inject(self, case, fault):
        if fault == "mass_scaling":
            return self.case("bending3p-fixed", "mass"), Never()
        beh = {"normal": {}, "error": {"implicit": "error", "explicit": "error"},
               "hang": {"implicit": "hang", "explicit": "hang"}, "license": {"implicit": "license"},
               "fail_implicit": {"implicit": "diverge", "explicit": "normal"}}[fault]
        ss.set_behavior(self.mp, self.tmp, beh)
        return case, Never()

    def read_material(self, prepared, slot, mid):
        from matobserver.deck.materials import read_materials

        return read_materials((prepared.workdir / f"mo_mat_{slot}.k").read_text())[mid].material

    def check_axisym_deck(self, prepared, elform, hourglass):
        from matobserver.deck import kfile

        blocks = kfile.read_k(prepared.workdir / "mo_mat_body.k")
        assert not any(b.name == "SECTION_SOLID" for b in blocks)
        sec = next(b for b in blocks if b.name == "SECTION_SHELL")
        assert kfile.split_fields(sec.lines[0])[:2] == ["101", str(elform)]
        assert [float(v) for v in kfile.split_fields(sec.lines[1])[:4]] == [1.0] * 4  # G3-5
        part = next(b for b in blocks if b.name == "PART")
        assert kfile.split_fields(part.lines[1])[:3] == ["1", "101", "101"]
        hg = [b for b in blocks if b.name == "HOURGLASS"]
        if hourglass is None:
            assert not hg and kfile.split_fields(part.lines[1])[4] == "0"
        else:
            assert kfile.split_fields(hg[0].lines[0])[:3] == ["101", str(hourglass["ihq"]), str(hourglass["qm"])]
            assert kfile.split_fields(part.lines[1])[4] == "101"

    def reference_radial_max(self):
        """lsdyna: 기준 binout 픽스처(reference_compression)에서 직경 = 2·max r — 기대 CSV 와 ≤1e-9."""
        from matobserver.solvers.lsdyna.binout import open_binout
        from matobserver.solvers.lsdyna.extract import ExtractSettings, extract_case

        ref = _FIX / "reference_compression"
        case = self.compression_case(sub="ref_rm")
        case = dataclasses.replace(
            case, specimen_mesh=dataclasses.replace(case.specimen_mesh, mesh_path=ref / "specimen_axisym.k"),
            jig_mesh=dataclasses.replace(case.jig_mesh, reference_nodes={"platen_top_ref": 5000001, "platen_bottom_ref": 5000099}))
        ex = extract_case(open_binout(ref), case, ref, "implicit", ExtractSettings(), field_reader=lambda d, c: {})
        exp = np.loadtxt(ref / "expected.csv", delimiter=",", comments="#")
        b = ex.curves["barrel_diameter"]
        np.testing.assert_allclose(b.x, exp[:, 1], rtol=0, atol=1e-12)
        np.testing.assert_allclose(b.y, exp[:, 3], rtol=0, atol=1e-9)

    def reference_field_percentile(self):
        """lsdyna: 기준 d3plot 픽스처(축대칭·3D) — field_percentile p90 이 기대값과 ≤1e-9(단정밀도 값 기준)."""
        from matobserver.core.types import SlotBinding
        from matobserver.solvers.lsdyna.extract import ExtractSettings, extract_case

        exp = json.loads((_FIX / "reference_d3plot" / "expected.json").read_text())
        for kind, recipe in (("axisym", "compression-axisym"), ("solid3d", "compression-eighth")):
            case = self.compression_case(recipe, sub=f"ref_fp_{kind}")
            sec = dict(case.slots[0].section)
            case = dataclasses.replace(case, slots=(SlotBinding("body", (1,), 101, 101, sec, 1101),
                                                    SlotBinding("skin", (2,), 102, 102, sec, 1102)))
            ex = extract_case(None, case, _FIX / "reference_d3plot" / kind, "implicit", ExtractSettings())
            for slot, v in exp[kind]["field_percentile"].items():
                assert abs(ex.field_percentile[slot]["value"] - float(np.float32(v))) <= 1e-9

    def symmetry_source(self):
        """lsdyna: 1.3 굽힘 quarter 레시피 + stp 메시(symmetry none) → 배율 1(같은 binout, 메시 symmetry 만 다름)."""
        case = self.case(sub="symsrc")
        a, prep, st = _run(self, case, sub="symsrc_run")
        quarter = a.extract(prep, st).curves["force_disp"]
        stp = dataclasses.replace(case, specimen_mesh=dataclasses.replace(case.specimen_mesh, symmetry="none"))
        none = a.extract(dataclasses.replace(prep, case=stp), st).curves["force_disp"]
        np.testing.assert_allclose(none.y * case.manifest["symmetry"]["force_scale"], quarter.y, rtol=1e-12)
        np.testing.assert_allclose(none.x, quarter.x, rtol=0, atol=1e-15)

    def license_wait_run(self, sub, behavior, *, wait_patterns=(), acquired_patterns=(), timeout_s, max_wait_s):
        """(1.7) S19: 대기·획득 패턴을 설정한 어댑터로 가짜 배치 스크립트 `behavior` 실행 → (RunStatus, 시도 횟수, 소요)."""
        cfg = ss.fake_config(**{"solver.lsdyna.license_wait_patterns": list(wait_patterns),
                                "solver.lsdyna.license_acquired_patterns": list(acquired_patterns),
                                "solver.license_retry.max_wait_s": max_wait_s})
        a = self.make_plugin({"config": cfg})
        ss.set_behavior(self.mp, self.tmp, behavior)
        prep = a.prepare(self.case(sub=sub), _mat(), self.tmp / f"{sub}_run")
        t0 = time.monotonic()
        st = a.run(prep, 1, timeout_s, Never())
        took = time.monotonic() - t0
        log = prep.workdir / "mo_run.log"
        return st, took, (log.read_text() if log.is_file() else "")

    def check_override_deck(self, prepared):
        from matobserver.deck import kfile

        blocks = kfile.read_k(prepared.workdir / "mo_mat_body.k")
        sec = kfile.split_fields(next(b for b in blocks if b.name == "SECTION_SOLID").lines[0])
        hg = kfile.split_fields(next(b for b in blocks if b.name == "HOURGLASS").lines[0])
        part = kfile.split_fields(next(b for b in blocks if b.name == "PART").lines[1])
        assert sec[1] == "1" and hg[1:3] == ["6", "0.1"] and part[4] == hg[0]


class SurrogateHarness(Harness):
    def _with(self, case, **sim):
        m = dict(case.manifest)
        m["surrogate"] = {**(m.get("surrogate") or {}), **sim}
        return dataclasses.replace(case, manifest=m)

    def inject(self, case, fault):
        if fault == "error":
            return self._with(case, force_state="error"), Never()
        if fault == "hang":
            return self._with(case, simulated_runtime_s=1e9), Never()
        if fault == "fail_implicit":
            return self._with(case, fail_implicit=True), Never()
        if fault == "mass_scaling":
            return self._with(case, mass_scaling=True), Never()
        if fault == "license":
            pytest.skip("surrogate_beam has no license mechanism")
        return case, Never()

    def read_material(self, prepared, slot, mid):
        doc = json.loads(Path(prepared.main_file).read_text())
        cb = doc["materials"][slot]
        e = cb["elastic"]
        table = cb.get("table")
        return NeutralMaterial(ElasticBlock(e["youngs_modulus"], e["poisson_ratio"], e["density"]),
                               None if table is None else tuple(TableRow(r["plastic_strain"], r["true_stress"]) for r in table))


HARNESSES = {"lsdyna": LsDynaHarness, "surrogate_beam": SurrogateHarness,
             "surrogate_compression": SurrogateHarness}  # (1.4) 같은 매니페스트 `surrogate` 고장 주입 키


_READY: dict[str, str | None] = {}


def _smoke(h: Harness) -> str | None:
    """구현 준비 확인: 정상 케이스 prepare→run→extract 가 예외 없이 끝나는가. 계약 판정과 무관한 예외
    (TypeError·NameError 등 = 구현 미완성)면 사유 문자열."""
    try:
        a = h.adapter()
        case, cancel = h.inject(h.case(sub="smoke"), "normal")
        prep = a.prepare(case, _mat(), h.tmp / "smoke_run")
        a.extract(prep, a.run(prep, 1, 30.0, cancel))
    except pytest.skip.Exception:
        raise
    except Exception as e:  # noqa: BLE001
        return f"{type(e).__name__}: {e}"
    return None


@pytest.fixture
def h14(h, plugin_name) -> Harness:
    """(1.4) 계약 S14–S18: core 1.4 타입 반영 전에는 lsdyna(스텁 사용)만 판정."""
    if plugin_name != "lsdyna" and not ss.CORE_14:
        pytest.skip("core 1.4 types not merged yet: only lsdyna runs S14-S18 with test stubs")
    return h


@pytest.fixture
def h(plugin_name, make_plugin, monkeypatch, tmp_path) -> Harness:
    harness = HARNESSES.get(plugin_name, Harness)(make_plugin, monkeypatch, tmp_path)
    if plugin_name != "lsdyna":  # 다른 소유자 구현(surrogate_beam: Impl-Optim)이 미완성이면 skip
        if plugin_name not in _READY:
            _READY[plugin_name] = _smoke(harness)
        if _READY[plugin_name] is not None:
            pytest.skip(f"{plugin_name} implementation not ready: {_READY[plugin_name]}")
    return harness


def _mat() -> dict[str, NeutralMaterial]:
    return {"body": ss.body_material()}


def _snapshot(root: Path, exclude: Path) -> dict[str, str]:
    out = {}
    for p in root.rglob("*"):
        if p.is_file() and exclude not in p.parents:
            out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _run(h, case, fault="normal", timeout_s=30.0, sub="run", mode=None, overrides=None):
    a = h.adapter()
    case, cancel = h.inject(case, fault)
    prep = a.prepare(case, _mat(), h.tmp / sub, mode=mode, overrides=overrides)
    return a, prep, a.run(prep, 1, timeout_s, cancel)


# ======================================================================================
# S1–S12
# ======================================================================================
def test_s1_capabilities(h):
    a = h.adapter()
    assert isinstance(a, SolverAdapter)
    c = a.capabilities()
    assert c.unit_system == "mm-N-s-tonne"
    assert c.analysis_modes and c.analysis_modes <= {"implicit", "explicit"}
    assert {"rcforc_resultant", "nodout_disp"} <= c.extractors
    assert {"MAT_001", "MAT_024"} <= c.material_keywords
    assert isinstance(c.extension_keys, frozenset) and isinstance(c.supports_overrides, bool)


def test_s2_prepare_writes_only_inside_workdir(h):
    case = h.case()
    work = h.tmp / "work"
    before = _snapshot(h.tmp, work)
    h.adapter().prepare(case, _mat(), work)
    assert _snapshot(h.tmp, work) == before  # 레시피 사본·메시·그 밖 파일 변화 0건
    assert any(work.iterdir())


def test_s3_prepare_deterministic(h):
    case = h.case()
    a = h.adapter()

    def digest(d: Path):
        return {str(p.relative_to(d)): hashlib.sha256(p.read_bytes()).hexdigest() for p in d.rglob("*") if p.is_file()}

    pa = a.prepare(case, _mat(), h.tmp / "a")
    pb = h.adapter().prepare(case, _mat(), h.tmp / "b")
    assert digest(pa.workdir) == digest(pb.workdir)


def test_s4_normal_error_timeout(h):
    _, _, st = _run(h, h.case(), "normal", sub="ok")
    assert st.state is RunState.NORMAL
    _, _, st = _run(h, h.case(), "error", sub="err")
    assert st.state is RunState.ERROR
    timeout = 1.0
    t0 = time.monotonic()
    _, _, st = _run(h, h.case(), "hang", timeout_s=timeout, sub="hang")
    assert st.state is RunState.TIMEOUT
    assert time.monotonic() - t0 <= timeout + h.grace_s + 1.0  # +1 s: 프로세스 기동 여유


def test_s5_extract_si_monotonic_positive_symmetry_scaled(h):
    case = h.case()
    a, prep, st = _run(h, case)
    c = a.extract(prep, st).curves["force_disp"]
    assert len(c.x) >= 20 and len(c.x) == len(c.y)
    assert np.all(np.diff(c.x) >= 0) and c.x[-1] > c.x[0]  # 하중 구간 x 단조
    assert np.all(c.y[1:] > 0)  # 힘 양수(압입 방향)
    dend = case.engine_params_si[st.mode_used]["mo_dend"]
    assert c.x[-1] == pytest.approx(dend, rel=1e-6)  # SI(m): 덱 mm → m 환산 확인
    # 대칭 배율: scale 생략 응답과 비교하면 force_scale 배
    r = case.responses[0]
    y_noscale = dataclasses.replace(r.extractor["y"], args={k: v for k, v in r.extractor["y"].args.items() if k != "scale"})
    case2 = dataclasses.replace(case, responses=(dataclasses.replace(r, extractor={**r.extractor, "y": y_noscale}),))
    prep2 = dataclasses.replace(prep, case=case2)
    c2 = a.extract(prep2, st).curves["force_disp"]
    np.testing.assert_allclose(c.y, c2.y * case.manifest["symmetry"]["force_scale"], rtol=1e-12)


def test_s6_material_roundtrip_units(h):
    m = NeutralMaterial(ElasticBlock(2.3456789e9, 0.3812345, 1234.56789),
                        (TableRow(0.0, 4.123456e7), TableRow(0.0123456, 4.81e7), TableRow(0.0567, 6.0123456e7)))
    case = h.case()
    prep = h.adapter().prepare(case, {"body": m}, h.tmp / "rt")
    b = case.slots[0]
    back = h.read_material(prep, "body", b.mid)
    for f in ("youngs_modulus", "poisson_ratio", "density"):
        assert getattr(back.elastic, f) == pytest.approx(getattr(m.elastic, f), rel=1e-6)
    assert len(back.table) == len(m.table)
    for r0, r1 in zip(m.table, back.table):
        assert r1.plastic_strain == pytest.approx(r0.plastic_strain, rel=1e-6, abs=1e-12)
        assert r1.true_stress == pytest.approx(r0.true_stress, rel=1e-6)
    if isinstance(h, LsDynaHarness):  # Pa→MPa, kg/m³→tonne/mm³ 를 파일 원값으로 확인
        from matobserver.deck.materials import read_materials

        raw = read_materials((prep.workdir / "mo_mat_body.k").read_text())[b.mid].raw
        assert raw["e"] == pytest.approx(2345.6789, rel=1e-9) and raw["ro"] == pytest.approx(1.23456789e-9, rel=1e-9)


def test_s7_license_retry_then_license_timeout(h):
    a, prep, st = _run(h, h.case(), "license")
    assert st.state is RunState.LICENSE_TIMEOUT and st.license_waits >= 1


def test_s8_unsupported_extension_raises(h):
    m = NeutralMaterial(ElasticBlock(2e9, 0.38, 1200.0), extensions={"nosolver.unknown_keyword": {"x": 1.0}})
    with pytest.raises(IncompatibleMaterial):
        h.adapter().prepare(h.case(), {"body": m}, h.tmp / "ext")


def test_s9_cancel_token(h):
    a = h.adapter()
    case, _ = h.inject(h.case(), "hang")
    prep = a.prepare(case, _mat(), h.tmp / "cancel")
    tok = Flag()
    delay = 0.5 if isinstance(h, LsDynaHarness) else 0.0
    if delay:
        threading.Timer(delay, tok.ev.set).start()
    else:
        tok.ev.set()
    t0 = time.monotonic()
    st = a.run(prep, 1, 60.0, tok)
    assert st.state is RunState.CANCELLED
    assert time.monotonic() - t0 <= delay + h.poll_s + h.grace_s + 1.0


@pytest.mark.parametrize("keep", ["all", "results", "minimal"])
def test_s10_cleanup_inside_only(h, keep):
    a, prep, st = _run(h, h.case(), sub=f"cl_{keep}")
    sentinel = h.tmp / "outside_d3dump01"
    sentinel.write_text("x")
    before_out = _snapshot(h.tmp, prep.workdir)
    before_in = {p for p in prep.workdir.rglob("*") if p.is_file()}
    a.cleanup(prep, keep)
    assert _snapshot(h.tmp, prep.workdir) == before_out
    after_in = {p for p in prep.workdir.rglob("*") if p.is_file()}
    assert prep.main_file in after_in  # 덱은 모든 단계에서 남는다
    if keep == "all":
        assert after_in == before_in
    assert a.extract(prep, st).curves["force_disp"].x.size > 0  # 결과(binout 등)도 남는다


def test_s11_single_element_reproduces_table(h):
    a = h.adapter()
    table = ((0.0, 3.5e8), (0.02, 4.55e8), (0.1, 5.6e8), (0.2, 6.3e8))
    m = NeutralMaterial(ElasticBlock(2.1e11, 0.3, 7850.0), tuple(TableRow(e, s) for e, s in table))
    c = a.single_element_uniaxial(m, 0.2, h.tmp / "se", 60.0)
    sel = (c.x > 1e-4) & (c.x <= table[-1][0])
    assert sel.sum() >= 5
    ref = np.interp(c.x[sel], [e for e, _ in table], [s for _, s in table])
    assert np.max(np.abs(c.y[sel] - ref) / ref) <= float(CFG.get("verify.roundtrip_tol"))


def test_s12_run_overrides(h):
    a = h.adapter()
    if not a.capabilities().supports_overrides:
        pytest.skip("supports_overrides=False")
    ov = RunOverrides(section_by_slot={"body": {"elform": 1, "hourglass": {"ihq": 6, "qm": 0.1}}}, forbid_mass_scaling=True)
    case, cancel = h.inject(h.case(), "fail_implicit")  # implicit이 실패하도록 해도 fallback 없이 explicit 고정
    prep = a.prepare(case, _mat(), h.tmp / "ov", overrides=ov)
    assert prep.mode == "explicit"
    h.check_override_deck(prep) if isinstance(h, LsDynaHarness) else None
    st = a.run(prep, 1, 30.0, cancel)
    assert st.state is RunState.NORMAL and st.mode_used == "explicit" and st.fallback_used is False
    ms_case, _ = h.inject(h.case(sub="ms"), "mass_scaling")
    with pytest.raises(IncompatibleOverride):
        a.prepare(ms_case, _mat(), h.tmp / "ov_ms", overrides=ov)


def test_s13_render_card(h, plugin_name):
    """(1.1) render_card: 결과 NeutralMaterial(절단·외삽 행 반영) → 카드 → .k 리더 재파싱 ≤1e-6, 마지막 행 보존.
    card_format=None 이면 NotImplementedError."""
    a = h.adapter()
    caps = a.capabilities()
    has_field = any(f.name == "card_format" for f in dataclasses.fields(caps))
    fmt = getattr(caps, "card_format", None) if has_field else ("lsdyna_k" if plugin_name == "lsdyna" else None)
    slot = ss.make_case("bending3p-param", h.tmp / "c13").slots[0]
    # 유효 범위 0.05에서 절단 + 0.08까지 외삽한 결과 테이블을 흉내 낸 행
    neutral = NeutralMaterial(ElasticBlock(2.3456789e9, 0.3812345, 1234.56789),
                              (TableRow(0.0, 4.123456e7), TableRow(0.0123456, 4.81e7), TableRow(0.05, 5.98765e7),
                               TableRow(0.08, 6.4321987e7)))
    if fmt is None:
        with pytest.raises(NotImplementedError):
            a.render_card(neutral, slot, {"title": "x", "header_comments": []})
        return
    assert fmt == "lsdyna_k"
    text = a.render_card(neutral, slot, {"title": "result body", "header_comments": ["job=job_x", "source=result"]})
    assert "$ job=job_x" in text and "mm - N - s - tonne" in text and "slot=body" in text
    from matobserver.deck.materials import read_materials

    back = read_materials(text)[slot.mid].material
    for f in ("youngs_modulus", "poisson_ratio", "density"):
        assert getattr(back.elastic, f) == pytest.approx(getattr(neutral.elastic, f), rel=1e-6)
    assert len(back.table) == len(neutral.table)
    for r0, r1 in zip(neutral.table, back.table):
        assert r1.plastic_strain == pytest.approx(r0.plastic_strain, rel=1e-6, abs=1e-12)
        assert r1.true_stress == pytest.approx(r0.true_stress, rel=1e-6)
    assert back.table[-1].plastic_strain == pytest.approx(0.08, rel=1e-12)
    assert back.table[-1].true_stress == pytest.approx(6.4321987e7, rel=1e-12)
    elastic = NeutralMaterial(neutral.elastic)
    assert read_materials(a.render_card(elastic, slot, {}))[slot.mid].keyword == "MAT_001"


# ======================================================================================
# (1.4) S14–S18
# ======================================================================================
def _cmat() -> dict[str, NeutralMaterial]:
    return {"body": ss.compression_material()}


def _incompatible_case():
    from matobserver.deck.assemble import incompatible_case_error

    return incompatible_case_error()


def _dims(a) -> frozenset:
    caps = a.capabilities()
    if any(f.name == "model_dimensions" for f in dataclasses.fields(caps)):
        return caps.model_dimensions
    return getattr(a, "MODEL_DIMENSIONS", frozenset({"3d"}))


def test_s14_axisym_section_hourglass_or_incompatible_case(h14):
    """S14: model_dimensions 에 axisym 이 있으면 *SECTION_SHELL(ELFORM = 매니페스트, 14·15 만)·슬롯 *PART·hourglass 반영,
    없으면 축대칭 케이스 → IncompatibleCase."""
    a = h14.adapter()
    case = h14.compression_case()
    if "axisym" not in _dims(a):
        with pytest.raises(_incompatible_case()):
            a.prepare(case, _cmat(), h14.tmp / "ax")
        return
    prep = a.prepare(case, _cmat(), h14.tmp / "ax15")
    h14.check_axisym_deck(prep, 15, None)
    hg = {"ihq": 6, "qm": 0.1}
    b14 = dataclasses.replace(case.slots[0], section={"keyword": "SECTION_SHELL", "elform": 14, "hourglass": hg})
    prep14 = a.prepare(dataclasses.replace(case, slots=(b14,)), _cmat(), h14.tmp / "ax14")
    h14.check_axisym_deck(prep14, 14, hg)
    b13 = dataclasses.replace(case.slots[0], section={"keyword": "SECTION_SHELL", "elform": 13})
    with pytest.raises(_incompatible_case()):
        a.prepare(dataclasses.replace(case, slots=(b13,)), _cmat(), h14.tmp / "ax13")
    # S-19: 축대칭 + RunOverrides → IncompatibleOverride (엔진은 사전에 skip — 방어 경로)
    with pytest.raises(IncompatibleOverride):
        a.prepare(case, _cmat(), h14.tmp / "axov",
                  overrides=RunOverrides(section_by_slot={"body": {"elform": 15}}, forbid_mass_scaling=False))


@pytest.mark.parametrize("recipe,f_ratio,x_ratio", [("compression-eighth", 4.0, 2.0),
                                                    ("compression-axisym", 2.0 * np.pi, 1.0)])
def test_s15_symmetry_scales_force_and_disp(h14, recipe, f_ratio, x_ratio):
    """S15: 배율만 다른 두 매니페스트(대칭 배율 vs 1)로 같은 결과를 추출 — rcforc ×force_scale, nodout ×disp_scale."""
    a = h14.adapter()
    if recipe == "compression-axisym" and "axisym" not in _dims(a):
        pytest.skip("adapter has no axisym model dimension")
    if not h14.raw_output_rescaled:
        pytest.skip("analytic surrogate: raw output is generated from the manifest scale (S15 raw re-extraction n/a)")
    case = h14.compression_case(recipe, sub=f"s15_{recipe}")
    case, cancel = h14.inject(case, "normal")
    prep = a.prepare(case, _cmat(), h14.tmp / f"s15run_{recipe}")
    st = a.run(prep, 1, 60.0, cancel)
    assert st.state is RunState.NORMAL
    c = a.extract(prep, st).curves["force_disp"]
    man1 = {**case.manifest, "symmetry": {**case.manifest["symmetry"], "force_scale": 1.0, "disp_scale": 1.0}}
    c1 = a.extract(dataclasses.replace(prep, case=dataclasses.replace(case, manifest=man1)), st).curves["force_disp"]
    assert len(c.x) >= 20
    np.testing.assert_allclose(c.y, f_ratio * c1.y, rtol=1e-9, atol=1e-9)
    np.testing.assert_allclose(c.x, x_ratio * c1.x, rtol=1e-9, atol=1e-15)
    # 전체 변형량 기준 x 의 끝 = mo_dend·disp_scale
    dend = case.engine_params_si[st.mode_used]["mo_dend"]
    assert c.x[-1] == pytest.approx(dend * x_ratio, rel=1e-6)


def test_s16_nodout_radial_max(h14):
    """S16: evaluate_at = final_x → curves[response_key](x 단조, y > 0, y_quantity diameter), 아니면 scalars(마지막 값)."""
    a = h14.adapter()
    if "axisym" not in _dims(a):
        pytest.skip("adapter has no axisym model dimension")
    case = h14.compression_case(sub="s16")
    assert "nodout_radial_max" in a.capabilities().extractors
    case, cancel = h14.inject(case, "normal")
    prep = a.prepare(case, _cmat(), h14.tmp / "s16run")
    st = a.run(prep, 1, 60.0, cancel)
    ex = a.extract(prep, st)
    b = ex.curves["barrel_diameter"]
    assert b.y_quantity == "diameter" and len(b.x) >= 20
    assert np.all(np.diff(b.x) >= 0) and b.x[-1] > b.x[0] and np.all(b.y > 0)
    assert b.y[0] == pytest.approx(ss.CYL_D, rel=1e-6)  # 초기 직경 D₀
    assert b.y[-1] > b.y[0]  # 배럴링
    r = next(r for r in case.responses if r.response_key == "barrel_diameter")
    plain = dataclasses.replace(case, responses=(dataclasses.replace(r, evaluate_at=None),))
    ex2 = a.extract(dataclasses.replace(prep, case=plain), st)
    assert ex2.scalars["barrel_diameter"] == pytest.approx(b.y[-1], rel=1e-9)
    h14.reference_radial_max()


def test_s17_non_j2_family_rejected(h14):
    """S17: material_families 밖 family(예: 초탄성)의 NeutralMaterial → IncompatibleMaterial."""
    a = h14.adapter()
    caps = a.capabilities()
    fams = caps.material_families if any(f.name == "material_families" for f in dataclasses.fields(caps)) \
        else getattr(a, "MATERIAL_FAMILIES", frozenset({"j2_plasticity"}))
    assert "j2_plasticity" in fams
    el = ss.compression_material().elastic
    hyper = ss.NeutralMaterial14(elastic=el, family="hyperelastic", blocks={"hyperelastic": {"model": "mooney_rivlin"}})
    with pytest.raises(IncompatibleMaterial):
        a.prepare(h14.case(sub="s17"), {"body": hyper}, h14.tmp / "s17")
    ok = ss.NeutralMaterial14(elastic=el, family="j2_plasticity")
    a.prepare(h14.case(sub="s17ok"), {"body": ok}, h14.tmp / "s17ok")


def test_s18_symmetry_source_mesh_and_field_percentile(h14):
    """S18: 대칭 배율 출처 = 메시 symmetry(stp → 1), field_percentile(체적 가중 p) — 요청 p 가 있을 때만."""
    h14.symmetry_source()
    a = h14.adapter()
    recipe = "compression-axisym" if "axisym" in _dims(a) else "compression-eighth"
    case = h14.compression_case(recipe, sub="s18")
    case, cancel = h14.inject(case, "normal")
    prep = a.prepare(case, _cmat(), h14.tmp / "s18run")
    st = a.run(prep, 1, 60.0, cancel)
    ex = a.extract(prep, st)
    fp = ex.field_percentile["body"]
    assert fp["p"] == 90.0 and 0.0 < fp["value"] <= ex.field_max["body"]["eff_plastic_strain"] + 1e-12
    off = dataclasses.replace(case, output=ss.OutputRequest14(case.output.dt_out_s, case.output.dt_plot_s,
                                                              case.output.dt_max_s, ()))
    assert a.extract(dataclasses.replace(prep, case=off), st).field_percentile == {}
    h14.reference_field_percentile()


# ======================================================================================
# (1.7) S19 라이선스 대기 분류 (plugins.md §4.2, testspec.md §8.8, module-boundaries.md S-22)
# ======================================================================================
_S19_TIMEOUT = 1.0  # 시도당 실행 시간 상한 (가짜 스크립트 기동 ≈0.1 s 뒤 대기 문구)


def test_s19_license_wait_retry_then_license_timeout(h):
    """대기 문구만 쓰고 시간 초과까지 머무는 배치 + `license_wait_patterns`에 그 문구 → TIMEOUT이 아니라 대기:
    재시도(interval 0.1 s) 후 누적(시도 경과 합)이 max_wait_s(1.6 s)를 넘으면 LICENSE_TIMEOUT, license_waits ≥ 1,
    termination_message에 분류 근거 문구."""
    st, took, _ = h.license_wait_run("s19w", {"implicit": "license_wait"}, wait_patterns=[ss.LICENSE_WAIT_PATTERN],
                                     acquired_patterns=[ss.LICENSE_ACQUIRED_PATTERN], timeout_s=_S19_TIMEOUT,
                                     max_wait_s=1.6)
    assert st.state is RunState.LICENSE_TIMEOUT and st.license_waits >= 1, st
    assert st.state is not RunState.TIMEOUT
    assert "license wait" in st.termination_message and "license tokens in use" in st.termination_message
    # 시도 1(≈1.05 s) + interval 0.1 ≤ 1.6 → 재시도, 시도 2 뒤 누적 > 1.6 → LICENSE_TIMEOUT (느린 기계면 시도 1에서 끝)
    assert st.license_waits <= 2 and took <= 2 * (_S19_TIMEOUT + h.grace_s) + 0.1 + 2.0


@pytest.mark.parametrize("variant", ["no_patterns", "output", "acquired"])
def test_s19_not_license_wait_is_timeout(h, variant):
    """1.6 동작(TIMEOUT): 패턴이 비었거나(기본), binout 출력이 1건이라도 있거나, 대기 문구 뒤에 획득 문구가 있으면."""
    beh = {"implicit": "license_wait"}
    pats = [ss.LICENSE_WAIT_PATTERN]
    if variant == "no_patterns":
        pats = []
    elif variant == "output":
        beh["partial_output"] = True
    else:
        beh["acquired_message"] = True
    st, took, log = h.license_wait_run(f"s19{variant}", beh, wait_patterns=pats,
                                       acquired_patterns=[ss.LICENSE_ACQUIRED_PATTERN], timeout_s=_S19_TIMEOUT,
                                       max_wait_s=600.0)
    assert st.state is RunState.TIMEOUT and st.license_waits == 0, st
    assert "license tokens in use" in log  # 대기 문구는 로그에 있었다
    if variant == "no_patterns":
        assert st.termination_message == f"timeout after {_S19_TIMEOUT:g} s"  # 1.6과 같은 판정·문구
    else:
        assert "not classified as license wait" in st.termination_message
        assert ("1 output step" if variant == "output" else "license acquired") in st.termination_message
    assert took <= _S19_TIMEOUT + h.grace_s + 1.0


# ======================================================================================
# (1.8) S20 탄성 운동학 선언 (plugins.md §4.2·§4.2.1·§5.2, module-boundaries.md S-23)
# ======================================================================================
_INCOMPRESSIBLE = ElasticKinematics(lateral="incompressible", end_friction=False, beam_shear=False)
#: 저장소 구현의 선언(plugins.md §5.2 S20). 표에 없는 저장소 구현도 선언해야 한다(값은 그 구현의 계약 절이 정한다)
_S20_DECLARED = {"lsdyna": ElasticKinematics(lateral="poisson", end_friction=True, beam_shear=True),
                 "surrogate_beam": _INCOMPRESSIBLE, "surrogate_compression": _INCOMPRESSIBLE}
#: 계약 1.7의 `lsdyna` 레지스트리 버전 — 1.8 선언은 MINOR 상승으로 표시한다(S-23)
_LSDYNA_17_VERSION = (1, 1, 0)
_SOLVER_YAML = Path(__file__).resolve().parents[2] / "config" / "plugins.d" / "solver.yaml"
#: 대리모델의 계약 1.7 레지스트리 버전(optim.yaml, Impl-Optim). 대리모델 선언·탄성 구간 μ 무관은 구현 묶음 N-B가 넣는다
_SURROGATE_17_VERSIONS = {"surrogate_beam": "1.0.0", "surrogate_compression": "1.0.0"}
_NB_PENDING = "N-B 병합 뒤 활성"


def _skip_until_surrogate_declared(plugin_name: str, a: Any) -> None:
    """대리모델이 아직 1.7 상태(1.7 레지스트리 버전이고 선언 없음)면 「N-B 병합 뒤 활성」으로 skip한다. 선언이 들어오거나
    버전이 오르면 판정한다 — 버전만 오르고 선언이 없으면 S20 실패로 드러난다. `lsdyna`는 skip하지 않는다."""
    if (plugin_name in _SURROGATE_17_VERSIONS and a.capabilities().elastic_kinematics is None
            and getattr(a, "version", None) == _SURROGATE_17_VERSIONS[plugin_name]):
        pytest.skip(f"{_NB_PENDING}: {plugin_name} {a.version} has no elastic_kinematics declaration yet "
                    "(surrogate declaration is owned by Impl-Optim, plugins.md §4.2.1)")


def test_s20_elastic_kinematics_declared(h, plugin_name):
    """S20: 저장소 구현은 모두 선언 — `lsdyna` = (`poisson`, true, true), `surrogate_beam`·`surrogate_compression` =
    (`incompressible`, false, false)."""
    a = h.adapter()
    _skip_until_surrogate_declared(plugin_name, a)
    k = a.capabilities().elastic_kinematics
    assert isinstance(k, ElasticKinematics), f"{plugin_name}: elastic_kinematics not declared ({k!r})"
    assert k.lateral in ("poisson", "incompressible")
    assert type(k.end_friction) is bool and type(k.beam_shear) is bool
    if plugin_name in _S20_DECLARED:
        assert k == _S20_DECLARED[plugin_name]


def test_s23_lsdyna_declaration_and_registry_minor(registry):
    """S-23(S20, `lsdyna`): `capabilities().elastic_kinematics = ElasticKinematics("poisson", True, True)`,
    레지스트리 `solver.yaml`의 `version` MINOR 증가(1.7 = 1.1.0, MAJOR 불변), 클래스 `version`·로드된 레지스트리와 일치."""
    raw = yaml.safe_load(_SOLVER_YAML.read_text(encoding="utf-8"))
    ent = [p for p in raw["plugins"] if p.get("type") == "solver" and p.get("name") == "lsdyna"]
    assert len(ent) == 1 and ent[0].get("enabled", True) is True
    ver = ent[0]["version"]
    major, minor, _ = (int(v) for v in ver.split("."))
    assert major == _LSDYNA_17_VERSION[0] and minor > _LSDYNA_17_VERSION[1], ver
    assert registry.entry("solver", "lsdyna").version == ver
    a = registry.create("solver", "lsdyna", {"config": ss.fake_config()})
    assert type(a).version == ver
    assert a.capabilities().elastic_kinematics == ElasticKinematics(lateral="poisson", end_friction=True,
                                                                    beam_shear=True)


@pytest.mark.parametrize("recipe,h0", [("compression-axisym", ss.CYL_H), ("compression-eighth", ss.BOX_H)])
def test_s20_surrogate_compression_elastic_load_mu_independent(registry, tmp_path, recipe, h0):
    """S20: `surrogate_compression` 탄성 구간 하중이 μ와 무관 — μ 0·0.1·0.3 무잡음 곡선이 탄성 구간에서 비트 동일
    (`end_friction = false` 선언의 근거). 탄성 구간 = 균일 진변형률 ln(h₀/(h₀ − x)) < σ_y/E(x = 전체 변형량)."""
    if "surrogate_compression" not in registry.names("solver", enabled_only=True):
        pytest.skip("surrogate_compression not enabled")
    a = registry.create("solver", "surrogate_compression", {})
    _skip_until_surrogate_declared("surrogate_compression", a)
    E, sy = 2.0e9, 4.0e7  # ε_y = 0.02 → 하중 구간 앞쪽 약 10 %가 탄성 구간
    mat = {"body": ss.compression_material(E=E, sy=sy)}
    curves = {}
    for mu in (0.0, 0.1, 0.3):
        case = ss.make_case(recipe, tmp_path / f"c{mu}", params={"fric": mu})
        prep = a.prepare(case, mat, tmp_path / f"run{mu}")
        st = a.run(prep, 1, 30.0, Never())
        assert st.state is RunState.NORMAL
        curves[mu] = a.extract(prep, st).curves["force_disp"]
    ref = curves[0.0]
    elastic = ref.x < -h0 * math.expm1(-sy / E) * (1.0 - 1e-6)
    assert elastic.sum() >= 20 and not elastic.all()
    for mu in (0.1, 0.3):
        c = curves[mu]
        assert np.array_equal(c.x, ref.x)
        diff = np.nonzero(c.y[elastic] != ref.y[elastic])[0]
        assert diff.size == 0, f"mu={mu}: elastic load differs from mu=0 at x={ref.x[elastic][diff[:3]]}"
        assert c.y[-1] > ref.y[-1]  # 소성 구간에는 마찰이 들어간다(μ가 실제로 바뀐 실행)


def _undeclared(a: Any) -> Any:
    """1.7 플러그인처럼 `elastic_kinematics`를 넘기지 않고 만든 capabilities(필드 없음 → 기본 None)를 돌려주는 가짜
    어댑터. 같은 인스턴스의 `capabilities`만 바꾼다(덱·실행·추출은 원래 구현)."""
    declared = a.capabilities

    def capabilities() -> SolverCapabilities:
        c = declared()
        return SolverCapabilities(**{f.name: getattr(c, f.name) for f in dataclasses.fields(SolverCapabilities)
                                     if f.name != "elastic_kinematics"})

    a.capabilities = capabilities
    return a


def _undeclared_harness(h: Harness, mp: pytest.MonkeyPatch, sub: str) -> Harness:
    base = type(h)

    class Undeclared(base):  # type: ignore[misc, valid-type]
        def adapter(self):
            return _undeclared(base.adapter(self))

    tmp = h.tmp / sub
    tmp.mkdir(parents=True)
    return Undeclared(h.make_plugin, mp, tmp)


#: 선언 없는 가짜 어댑터로 다시 도는 기존 계약 시험(이름, 함수, 매개변수). S4(시간 초과)·S7·S9·S19는 실행 루프의 시간·
#: 재시도 판정만 보고 capabilities를 읽지 않으므로 다시 돌리지 않는다(같은 실행 경로를 위 원래 시험이 판정한다).
_S20_REPLAY = (
    ("S1", test_s1_capabilities, {}),
    ("S2", test_s2_prepare_writes_only_inside_workdir, {}),
    ("S3", test_s3_prepare_deterministic, {}),
    ("S5", test_s5_extract_si_monotonic_positive_symmetry_scaled, {}),
    ("S6", test_s6_material_roundtrip_units, {}),
    ("S8", test_s8_unsupported_extension_raises, {}),
    ("S10", test_s10_cleanup_inside_only, {"keep": "results"}),
    ("S11", test_s11_single_element_reproduces_table, {}),
    ("S12", test_s12_run_overrides, {}),
    ("S13", test_s13_render_card, {}),
)
_S20_REPLAY_14 = (  # h14 조건(lsdyna 또는 core 1.4 타입)일 때만 — 원래 시험과 같은 조건
    ("S14", test_s14_axisym_section_hourglass_or_incompatible_case, {}),
    ("S15e", test_s15_symmetry_scales_force_and_disp, {"recipe": "compression-eighth", "f_ratio": 4.0, "x_ratio": 2.0}),
    ("S15a", test_s15_symmetry_scales_force_and_disp,
     {"recipe": "compression-axisym", "f_ratio": 2.0 * np.pi, "x_ratio": 1.0}),
    ("S16", test_s16_nodout_radial_max, {}),
    ("S17", test_s17_non_j2_family_rejected, {}),
    ("S18", test_s18_symmetry_source_mesh_and_field_percentile, {}),
)


def test_s20_undeclared_fake_adapter_passes_contract(h, plugin_name):
    """S20: 선언 없는 가짜 어댑터(필드 없음 = None)도 기존 계약 시험을 통과한다. 선언은 capabilities에만 있고 덱 바이트·
    실행 상태·추출 곡선을 바꾸지 않는다(S-23 「덱·실행 경로 변경 없음」)."""
    probe = _undeclared(h.adapter())
    assert isinstance(probe, SolverAdapter) and probe.capabilities().elastic_kinematics is None
    # 선언 어댑터 vs 선언 없는 가짜: 같은 케이스 → 같은 덱 바이트·상태·곡선
    case, cancel = h.inject(h.case(sub="s20dc"), "normal")
    out = {}
    for tag, a in (("declared", h.adapter()), ("undeclared", _undeclared(h.adapter()))):
        prep = a.prepare(case, _mat(), h.tmp / f"s20_{tag}")
        digest = {str(p.relative_to(prep.workdir)): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in prep.workdir.rglob("*") if p.is_file()}
        st = a.run(prep, 1, 30.0, cancel)
        out[tag] = (digest, st.state, st.mode_used, a.extract(prep, st).curves["force_disp"])
    (d1, s1, m1, c1), (d0, s0, m0, c0) = out["declared"], out["undeclared"]
    assert d1 == d0 and (s1, m1) == (s0, m0) and s1 is RunState.NORMAL
    assert np.array_equal(c1.x, c0.x) and np.array_equal(c1.y, c0.y)
    # 기존 계약 시험을 선언 없는 가짜 어댑터로(시험마다 새 작업 폴더·새 monkeypatch — 원래 시험과 같은 출발 상태)
    replay = _S20_REPLAY + (_S20_REPLAY_14 if (plugin_name == "lsdyna" or ss.CORE_14) else ())
    ran, not_applicable = [], []
    for label, fn, kw in replay:
        with pytest.MonkeyPatch.context() as mp:
            hu = _undeclared_harness(h, mp, f"undeclared_{label}")
            args = {**kw, "plugin_name": plugin_name} if fn is test_s13_render_card else kw
            try:
                fn(hu, **args)
            except pytest.skip.Exception:
                not_applicable.append(label)  # 원래 시험도 이 구현에서 같은 사유로 skip
                continue
            except Exception as e:  # noqa: BLE001
                raise AssertionError(f"{label} fails for {plugin_name} without elastic_kinematics: {e!r}") from e
        ran.append(label)
    assert "S1" in ran and len(ran) >= 6, (ran, not_applicable)
