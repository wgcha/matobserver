"""(1.7) 레시피 dry-run 검사 — recipe.md §7.2 1.7 주, testspec.md §5.2(레시피 검사 행)·§5.3(적용 범위).

* O-41 (h): verify `max_slope_fit`이 엔진 `engine.alignment.max_slope_fit`과 같은 (k₀, x_fit_hi, 축소 횟수)(+ b·x_fit_lo·ρ·
  미해소) — 축소 0·1·2회, 미해소(점 부족·`max_iter = 1`), 검사 끔(`max_iter = 0`). 무잡음 금속형 공칭 0.6 곡선의 k₀
  (testspec.md §5.2 「레시피 검사」 행: 축소 없이 −18%, 축소 1회로 +0.45%).
* recipe.md §7.2: 축소가 일어났거나 끝까지 직선이 아니면 check `detail`에 `search_reductions`·`rho`(경고 코드 없음, 판정
  기준 불변). 축소 없는 곡선은 1.6과 같은 detail.
* O-43 dry-run 적용 범위: X_u·grid_points 근사 간격 그대로(`output_rule`과 무관, 1.6과 비트 동일), `output_max_steps`만 적용
  (dt_out = mo_tend/상한, 요청·적용 스텝 수), 상한에 걸리면 `VERIFY_RESPONSE` detail에 `OUTPUT_INTERVAL_CAPPED`.
"""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import numpy as np
import pytest
import yaml

from matobserver.core import errors as E
from matobserver.core.config import Config
from matobserver.core.types import CurveData, ResolvedRecipe
from matobserver.engine import alignment as AL
from matobserver.verify import recipe_checks as rc
from matobserver.verify.dryrun import output_request, verify_recipe

_FIX = Path(__file__).resolve().parents[2] / "fixtures"
if str(_FIX / "optim") not in sys.path:
    sys.path.insert(0, str(_FIX / "optim"))
import mo_cmp_doubles as CD  # noqa: E402


def _support():
    if "solver_support" not in sys.modules:
        spec = importlib.util.spec_from_file_location("solver_support", _FIX / "solver" / "solver_support.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["solver_support"] = mod
        spec.loader.exec_module(mod)
    return sys.modules["solver_support"]


ss = _support()
CFG = Config()
OFF = Config({"alignment.max_slope_search_max_iter": 0})  # 1.6 동작(검사 끔)
ITER1 = Config({"alignment.max_slope_search_max_iter": 1})

#: 금속형(σy/E 0.28%) 원기둥 h₀ = D₀ = 10 mm, μ 0.1 — tests/fixtures/optim/cmp_g2_lttb.py `metal`과 같은 값
METAL = {"E": 70.0e9, "swift_p": (500.0e6, 0.01, 0.2)}
D0 = H0 = 0.010
K_REF = METAL["E"] * math.pi * D0**2 / 4.0 / H0  # E·A₀/h₀


def _curve(strain_max=0.6, n=5000, noise=0.0, seed=1, material=METAL):
    x, F, *_ = CD.cmp_curve(**material, D0=D0, h0=H0, mu=0.1, strain_max=strain_max, n=n, noise=noise, seed=seed)
    return x, F


def _polymer():
    import cmp_g2 as G

    return {"E": G.MAT["E"], "swift_p": tuple(G.MAT["swift"])}


# ======================================================================================
# O-41 (h) verify max_slope_fit = 엔진
# ======================================================================================
CASES = {  # 이름 → (곡선 인자, 설정, 기대 축소 횟수, 기대 미해소)
    "metal06_clean_5000": (dict(), CFG, 1, False),
    "metal06_noisy_5000_seed1": (dict(noise=0.005, seed=1), CFG, 2, False),
    "metal06_noisy_iter1": (dict(noise=0.005, seed=1), ITER1, 1, True),
    "metal06_clean_1000_too_few": (dict(n=1000), CFG, 0, True),
    "metal06_check_off": (dict(), OFF, 0, False),
    "metal01_clean": (dict(strain_max=0.1), CFG, 0, False),
    "polymer04_clean": (dict(strain_max=0.4, material="polymer"), CFG, 0, False),
}


@pytest.mark.parametrize("name", list(CASES))
def test_o41h_verify_max_slope_fit_same_as_engine(name):
    kw, cfg, red, nonlinear = CASES[name]
    kw = dict(kw)
    if kw.get("material") == "polymer":
        kw["material"] = _polymer()
    x, F = _curve(**kw)
    eng = AL.max_slope_fit(x, F, float(np.max(F)), cfg)
    ver = rc.max_slope_fit(x, F, cfg)
    assert ver is not None
    assert (ver.k, ver.x_fit_hi, ver.search_reductions) == (eng.k, eng.x_fit_hi, eng.search_reductions)
    assert (ver.b, ver.x_fit_lo, ver.rho, ver.nonlinear) == (eng.b, eng.x_fit_lo, eng.rho, eng.nonlinear)
    assert (ver[0], ver[1], ver[2], ver[3]) == (eng.k, eng.b, eng.x_fit_lo, eng.x_fit_hi)  # 1.6 위치 접근 호환
    assert ver.search_reductions == red and ver.nonlinear is nonlinear
    if cfg is OFF:
        assert ver.rho is None
    # 검사에 쓰는 하중 구간(정렬 1단계 (d))에서도 같다
    lx, ly = rc.loading_segment(x, F, float(cfg.get("alignment.unload_tol_rel")))
    eng2 = AL.max_slope_fit(lx, ly, float(np.max(ly)), cfg)
    assert rc.fitted_slope(lx, ly, cfg, "max_slope") == eng2.k


def test_o41h_recipe_check_metal06_k0_reduced_once():
    """testspec.md §5.2 「레시피 검사」 행: 무잡음 금속형 공칭 0.6 곡선 — 검사 끔(1.6) k₀ ≈ −18%, 축소 1회 ≈ +0.45%."""
    x, F = _curve()
    off = rc.max_slope_fit(x, F, OFF)
    on = rc.max_slope_fit(x, F, CFG)
    assert off.k / K_REF - 1.0 == pytest.approx(-0.18, abs=0.01)
    assert on.search_reductions == 1 and not on.nonlinear and on.rho >= 0.75
    assert abs(on.k / K_REF - 1.0) <= 0.01


# ======================================================================================
# recipe.md §7.2: check detail 에 search_reductions·rho
# ======================================================================================
def _cd(x, F):
    return CurveData(np.asarray(x), np.asarray(F), "displacement", "force")


def test_detail_reports_reductions_and_rho_in_three_checks():
    c = _cd(*_curve())
    on = rc.max_slope_fit(c.x, c.y, CFG)
    want = f"search_reductions=1, rho={on.rho:.4g}"
    units = rc.check_units(c, K_REF, "parametric", CFG, method="max_slope")
    assert units["result"] == "pass" and want in units["detail"] and "search region reduced" in units["detail"]
    assert units["value"] == pytest.approx(on.k / K_REF, rel=1e-12)
    pen = rc.check_penetration(c, None, CFG, method="max_slope")
    assert pen["result"] == "pass" and want in pen["detail"]
    mc = rc.check_mesh_convergence([(1.0, c), (2.0, c)], ["initial_slope", "force_at_end"], CFG, method="max_slope")
    assert mc["result"] == "pass" and mc["detail"].count(want) == 2 and "size factor 2:" in mc["detail"]
    for chk in (units, pen, mc):  # 경고 코드 없음 — 코드는 그대로
        assert chk["code"] in (E.VERIFY_UNITS, E.VERIFY_PENETRATION, E.VERIFY_MESH_CONVERGENCE)


def test_detail_unresolved_fit_and_no_note_without_reduction():
    c = _cd(*_curve(n=1000))  # 줄인 영역 점 부족 → 미해소(마지막 성공 맞춤 = 처음 맞춤)
    r = rc.max_slope_fit(c.x, c.y, CFG)
    units = rc.check_units(c, K_REF, "parametric", CFG, method="max_slope")
    assert "not linear" in units["detail"] and f"search_reductions=0, rho={r.rho:.4g}" in units["detail"]
    # 축소·미해소가 없으면 1.6과 같은 detail (검사 끔도 같음)
    for cfg, curve in ((CFG, _cd(*_curve(strain_max=0.1))), (OFF, _cd(*_curve()))):
        u = rc.check_units(curve, K_REF, "parametric", cfg, method="max_slope")
        assert u["detail"] == "k_sim/k_th in [0.666667, 1.5]"
        p = rc.check_penetration(curve, None, cfg, method="max_slope")
        assert p["detail"] == "no initial penetration reported"
        assert "detail" not in rc.check_mesh_convergence([(1.0, curve), (2.0, curve)], ["initial_slope"], cfg,
                                                         method="max_slope")
    # force_window 방법은 max_slope 문구를 붙이지 않는다
    assert "search_reductions" not in rc.check_units(c, K_REF, "parametric", CFG, method="force_window").get("detail", "")


# ======================================================================================
# O-43 dry-run 적용 범위: X_u·grid_points 근사 + output_max_steps
# ======================================================================================
def _old_output_request(ep, x_u, cfg, disp_scale=1.0):
    """1.6 dry-run 식 (dryrun.output_request 1.4–1.6 본문 그대로)."""
    tend, dend = float(ep["mo_tend"]), float(ep["mo_dend"])
    v = dend * float(disp_scale) / tend
    dx = x_u / max(int(cfg.get("alignment.grid_points")) - 1, 1)
    dt_out = dx / (v * int(cfg.get("alignment.output_oversample")))
    return {"mo_dtout": dt_out, "mo_dtplt": tend / int(cfg.get("solver.d3plot_frames")), "mo_dtmax": dt_out}


EP = {"implicit": {"mo_dend": 0.0042, "mo_tend": 1.0}, "explicit": {"mo_dend": 0.0042, "mo_tend": 0.0084}}


@pytest.mark.parametrize("mode", ["implicit", "explicit"])
@pytest.mark.parametrize("disp_scale", [1.0, 2.0])
def test_o43_dryrun_interval_unchanged_by_output_rule(mode, disp_scale):
    """상한 null(기본): `region`(1.7 기본)·`grid_min` 모두 1.6 dry-run 값과 비트 동일(x_e 대신 X_u·grid_points 근사)."""
    ep, x_u = EP[mode], 0.004
    want = _old_output_request(ep, x_u, CFG, disp_scale)
    assert str(CFG.get("alignment.output_rule")) == "region" and CFG.get("alignment.output_max_steps") is None
    for cfg in (CFG, Config({"alignment.output_rule": "grid_min"})):
        info: dict = {}
        got = output_request(ep, x_u, cfg, disp_scale=disp_scale, info=info)
        assert got == want
        assert info["capped"] is False and info["steps_requested"] == info["steps_applied"]
        assert info["steps_applied"] == round(ep["mo_tend"] / want["mo_dtout"])


@pytest.mark.parametrize("mode", ["implicit", "explicit"])
def test_o43_dryrun_output_max_steps(mode):
    ep, x_u = EP[mode], 0.004
    base = _old_output_request(ep, x_u, CFG)
    n_req = round(ep["mo_tend"] / base["mo_dtout"])
    assert n_req == 836  # 1.05·X_u·k/(X_u/199) = 835.8
    info: dict = {}
    capped = output_request(ep, x_u, Config({"alignment.output_max_steps": 100}), info=info)
    assert capped["mo_dtout"] == capped["mo_dtmax"] == ep["mo_tend"] / 100.0
    assert capped["mo_dtplt"] == base["mo_dtplt"]
    assert info == {"steps_requested": 836, "steps_applied": 100, "capped": True}
    info = {}
    free = output_request(ep, x_u, Config({"alignment.output_max_steps": 836}), info=info)  # 상한 = 요청(넘지 않음)
    assert free == base and info["capped"] is False


def _verify(tmp_path, monkeypatch, recipe="bending3p-param", **cfg):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ss.set_behavior(monkeypatch, tmp_path, {})
    c = ss.fake_config(**cfg)
    reg = ss.FakeRegistry(c) if recipe.startswith("bending") else ss.FakeCompressionRegistry(c)
    svc = ss.FakeServices(root=tmp_path, config=c, registry=reg)
    rdir = ss.RECIPES / recipe
    m = yaml.safe_load((rdir / "manifest.yaml").read_text())
    return verify_recipe(ResolvedRecipe(f"{recipe}@1", "sha256:fixture", rdir, m), svc, False), svc


def _deck_params(svc, size="s1"):
    from matobserver.deck import kfile

    return kfile.read_parameters(kfile.read_k(svc.workdir("dryrun", size) / "mo_params.k"))


def test_o43_verify_recipe_applies_output_max_steps(tmp_path, monkeypatch):
    """종단(가짜 배치 스크립트): 상한 400 < 요청 836 → 덱 mo_dtout = mo_tend/400, 응답 점 401개(판정 그대로 pass),
    VERIFY_RESPONSE detail 에 OUTPUT_INTERVAL_CAPPED(요청 → 적용). 상한 없으면 1.6과 같은 mo_dtout·detail.
    (상한을 아주 작게 — 이 굽힘 픽스처에서 100스텝 — 두면 첫 출력 시점이 멀어져 `force_window` 레시피의 VERIFY_PENETRATION
    「첫 출력 접촉력 ≤ 0.01·F_peak」가 정상 덱에서도 넘는다(0.012). 판정 기준은 recipe.md §7.2 그대로 둔다.)"""
    rep, svc = _verify(tmp_path / "cap", monkeypatch, **{"alignment.output_max_steps": 400})
    assert rep["status"] == "passed", rep
    resp = next(c for c in rep["checks"] if c["code"] == E.VERIFY_RESPONSE)
    assert resp["result"] == "pass" and f"{E.OUTPUT_INTERVAL_CAPPED}: output steps 836 -> 400" in resp["detail"]
    p = _deck_params(svc)
    assert p["mo_dtout"] == pytest.approx(p["mo_tend"] / 400.0, rel=1e-6) and p["mo_dtmax"] == p["mo_dtout"]
    rep0, svc0 = _verify(tmp_path / "free", monkeypatch)
    resp0 = next(c for c in rep0["checks"] if c["code"] == E.VERIFY_RESPONSE)
    assert resp0["detail"] == "1 response(s) extracted" and E.OUTPUT_INTERVAL_CAPPED not in str(rep0)
    p0 = _deck_params(svc0)
    want = _old_output_request({"mo_dend": p0["mo_dend"] * 1e-3, "mo_tend": p0["mo_tend"]}, 0.004, CFG)  # 덱 mm → m
    assert p0["mo_dtout"] == pytest.approx(want["mo_dtout"], rel=1e-6)  # 덱 파일 유효 숫자 기준


def test_o43_verify_recipe_compression_cap(tmp_path, monkeypatch):
    """압축(eighth, disp_scale 2): 상한이 X_u·disp_scale 기준 요청 스텝에 적용된다."""
    rep, svc = _verify(tmp_path, monkeypatch, "compression-eighth", **{"alignment.output_max_steps": 50})
    resp = next(c for c in rep["checks"] if c["code"] == E.VERIFY_RESPONSE)
    assert resp["result"] == "pass" and "-> 50 (alignment.output_max_steps)" in resp["detail"], rep
    p = _deck_params(svc)
    assert p["mo_dtout"] == pytest.approx(p["mo_tend"] / 50.0, rel=1e-6)
