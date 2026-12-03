"""(1.8) 압축 μ 입력 기본 — 엔진 경로 (module-boundaries.md O-58 (c)–(g), testspec.md §13.5, result.md §4.1·§4.10).

해석 함수 단위 시험(O-58 (a)(b)(f) 함수 부분)은 `tests/unit/testspecs/test_friction_resolve.py`(N-B). 여기서는 엔진이 그 함수를
쓰는 경로: (c) 기본 경로 잡(μ 변수·체크 없음, 결과 friction 키, direct `corrections.mu_used`·`mu_source`), (d) `femu`에서도 같은
해석, (e) 엔진 직접 호출(슬롯 `material_class`만, 정할 수 없으면 `INTERNAL_ERROR`, Backend 해석값은 그대로), (f) 1.7 재현 설정
`friction_default: identify`(생략 = 식별 — v0.7.0과 비트 동일, 값 없는 fixed = 레시피 fric), (g) O-27f G2 판정(O-49 기본 경로,
13시드, 기준 단언 — 기대값 계약 계획 §4.5: `mat024_table` 압축 카드 E 0.21/0.84%, 굽힘 카드 0.14/0.50%, 테이블 1.36/2.00%).
"""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

import cmp_g2 as G
import mo_optim_doubles as D
import o54_snapshot as O54
from matobserver.core import errors as E
from matobserver.core.errors import EngineFailure
from matobserver.engine.context import preprocess
from matobserver.engine.run import run_calibration

H27 = G.F["o27"]["compression"]["h_over_D"]
R17 = {"testspec.compression.friction_default": "identify"}


def _cyl(key, root, friction, *, hd=1.0, mu=0.1, barrel=False):
    t, _ = G.cyl_test(key, hd=hd, mu_true=mu, strain_max=0.4, noise=0.0, seed=0, root=root, barrel=barrel,
                      friction=friction, n=2000)
    return t


def _spec(tests, *, solver="kin_friction", top=None, material_class=None, budget=30):
    slot = G.slot_input("mat024_coeff", **({"material_class": material_class} if material_class else {}))
    spec = D.make_spec(tests, [slot], optimizer=("", {}), elastic_optimizer=("", {}), solver=(solver, {}),
                       max_evaluations=budget)
    return dataclasses.replace(spec, friction=dict(top or {}))


def _friction(res, tk="t1"):
    return next(t for t in res["metadata"]["tests"] if t["test_key"] == tk)["friction"]


# ---------------------------------------------------------------- (c) 기본 경로 잡
@pytest.mark.parametrize("case", ["request_value", "recommended"])
def test_o58c_default_path_job(tmp_path, case):
    fr = {"mode": "fixed", "value": 0.12} if case == "request_value" else None
    spec = _spec([_cyl("t1", tmp_path, fr)], material_class=("polymer" if case == "recommended" else None))
    svc = G.svc_kin(tmp_path)
    res = run_calibration(spec, svc)
    assert all("_test.t1.mu" not in h["theta"] for h in svc.evals)
    assert "friction_check" not in {h["stage"] for h in svc.evals}
    assert "friction_check" not in res["metadata"]["termination"]["per_stage"]
    codes = [w["code"] for w in res["metadata"]["warnings"]]
    assert E.FRICTION_HARDENING_CORRELATION not in codes
    f = _friction(res)
    pt = res["metadata"]["elastic"]["moduli"]["compressive"]["direct"]["per_test"][0]["corrections"]
    if case == "request_value":
        assert f == {"mode": "fixed", "value": 0.12, "source": "fixed_request", "share_with": None, "check": None,
                     "material_class": None, "class_source": None}
        assert (pt["mu_used"], pt["mu_source"]) == (0.12, "fixed_request")
        assert E.FRICTION_RECOMMENDED_USED not in codes
    else:
        assert f == {"mode": "fixed", "value": 0.05, "source": "recommended_polymer", "share_with": None, "check": None,
                     "material_class": "polymer", "class_source": "request"}
        assert (pt["mu_used"], pt["mu_source"]) == (0.05, "recommended")
        w = [x for x in res["metadata"]["warnings"] if x["code"] == E.FRICTION_RECOMMENDED_USED]
        assert len(w) == 1 and w[0]["test_key"] == "t1"
        assert w[0]["context"] == {"mu": 0.05, "material_class": "polymer", "class_source": "request", "family": None}
    assert res["metadata"]["elastic"]["moduli"]["compressive"]["joint"]["reason"] == "config_off"


def test_o58c_family_derived_by_backend_is_recorded(tmp_path):
    """Backend 해석값(`source` 있는 fixed, MatNexus 재료군 유도)은 엔진이 다시 해석하지 않고, 결과에 `family`(run 라벨)."""
    t = _cyl("t1", tmp_path, {"mode": "fixed", "value": 0.3, "source": "recommended_metal", "material_class": "metal",
                              "class_source": "matnexus_family"})
    r0 = t.runs[0]
    t = dataclasses.replace(t, runs=(dataclasses.replace(r0, specimen_meta={**dict(r0.specimen_meta),
                                                                            "material_family_label": "Steel"}),))
    res = run_calibration(_spec([t]), G.svc_kin(tmp_path))
    assert _friction(res) == {"mode": "fixed", "value": 0.3, "source": "recommended_metal", "share_with": None,
                              "check": None, "material_class": "metal", "class_source": "matnexus_family",
                              "family": "Steel"}
    w = [x for x in res["metadata"]["warnings"] if x["code"] == E.FRICTION_RECOMMENDED_USED]
    assert w[0]["context"] == {"mu": 0.3, "material_class": "metal", "class_source": "matnexus_family", "family": "Steel"}
    fc = [x for x in res["metadata"]["warnings"] if x["code"] == E.ELASTIC_FRICTION_CORRECTED]
    assert fc and fc[0]["context"]["in_range"] is False and fc[0]["context"]["mu_source"] == "recommended"


# ---------------------------------------------------------------- (d) femu에서도 같은 해석
def test_o58d_femu_same_resolution(tmp_path):
    spec = _spec([_cyl("t1", tmp_path, None)], material_class="metal")
    res = run_calibration(spec, G.svc_kin(tmp_path, {"engine.elastic_method": "femu"}))
    assert res["metadata"]["elastic"]["method"] == "femu"
    f = _friction(res)
    assert (f["source"], f["value"], f["material_class"]) == ("recommended_metal", 0.3, "metal")
    codes = [w["code"] for w in res["metadata"]["warnings"]]
    assert E.FRICTION_RECOMMENDED_USED in codes and not set(codes) & set(E.ELASTIC_WARNING_CODES)


# ---------------------------------------------------------------- (e) 엔진 직접 호출
def test_o58e_engine_direct_call(tmp_path):
    prep = preprocess(_spec([_cyl("t1", tmp_path, None)], material_class="elastomer"), G.svc_kin(tmp_path),
                      with_meshes=False)
    tc = prep.tests[0]
    assert tc.friction["source"] == "recommended_elastomer" and tc.runs[0].params_si["fric"] == 0.4
    with pytest.raises(EngineFailure) as ei:
        preprocess(_spec([_cyl("t1", tmp_path, None)]), G.svc_kin(tmp_path), with_meshes=False)
    assert ei.value.code == E.INTERNAL_ERROR and E.FRICTION_VALUE_REQUIRED in str(ei.value)
    with pytest.raises(EngineFailure):  # 값 없는 fixed도 1.8 기본에서는 권장값 해석 대상
        preprocess(_spec([_cyl("t1", tmp_path, {"mode": "fixed"})]), G.svc_kin(tmp_path), with_meshes=False)
    # 최상위 friction 값은 시험별 생략에 적용(시험별 > 최상위)
    prep = preprocess(_spec([_cyl("t1", tmp_path, None)], top={"mode": "fixed", "value": 0.07}), G.svc_kin(tmp_path),
                      with_meshes=False)
    assert prep.tests[0].friction["source"] == "fixed_request" and prep.tests[0].runs[0].params_si["fric"] == 0.07
    # mode null = TestSpec 기본(friction_default = fixed) → 값을 레시피 fric 에 반영(N-B friction_mode 로 통일)
    prep = preprocess(_spec([_cyl("t1", tmp_path, {"mode": None, "value": 0.09})]), G.svc_kin(tmp_path),
                      with_meshes=False)
    assert prep.tests[0].runs[0].params_si["fric"] == 0.09


# ---------------------------------------------------------------- (f) 1.7 재현 설정
def test_o58f_repro_omitted_is_identify_bit_identical_to_v070(tmp_path):
    """`friction_default: identify` + femu: 생략 = 식별 — v0.7.0의 O-24(명시 identify)와 결과·history 지문이 같다."""
    import json
    from pathlib import Path

    ref = json.loads(Path(O54.__file__).with_name("o54_v070.json").read_text(encoding="utf-8"))["jobs"]["O-24"]
    orig = G.cyl_test

    def omitted(*a, **kw):  # O-24 픽스처의 friction={"mode": "identify"} → 생략, 최상위 friction 없음
        kw["friction"] = None
        return orig(*a, **kw)

    orig_run = G.run_calibration
    G.cyl_test = omitted
    G.run_calibration = lambda spec, svc: orig_run(dataclasses.replace(spec, friction={}), svc)
    try:
        fp = O54.fingerprint("O-24", cfg=dict(O54.REPRO_CFG))
    finally:
        G.cyl_test, G.run_calibration = orig, orig_run
    assert (fp["result"], fp["history"]) == (ref["result"], ref["history"])


def test_o58f_repro_fixed_without_value_is_recipe_fric(tmp_path):
    for method in ("femu", "direct"):
        spec = _spec([_cyl("t1", tmp_path / method, {"mode": "fixed"})], budget=20)
        svc = G.svc_kin(tmp_path / method, {**R17, "engine.elastic_method": method})
        res = run_calibration(spec, svc)
        assert _friction(res) == {"mode": "fixed", "value": 0.1, "source": "fixed_request", "share_with": None,
                                  "check": None, "material_class": None, "class_source": None}
        codes = [w["code"] for w in res["metadata"]["warnings"]]
        assert E.FRICTION_RECOMMENDED_USED not in codes
    # 생략된 시험을 share_with 대상으로 둔 요청 — 1.7처럼 통과(생략 = 식별)
    t1 = _cyl("t1", tmp_path / "s", None)
    t2 = _cyl("t2", tmp_path / "s", {"share_with": "t1"}, hd=1.5)
    prep = preprocess(_spec([t1, t2]), G.svc_kin(tmp_path / "s", R17), with_meshes=False)
    assert "_test.t1.mu" in prep.space.names() and prep.tests[1].share_from == "t1"
    assert not [i for i in prep.issues if i.severity == "error"]


# ---------------------------------------------------------------- (g) O-27f G2 판정 (O-49 기본 경로)
@pytest.mark.parametrize("model", ["mat024_coeff", "mat024_table"])
def test_o27f_noise_free(tmp_path, model):
    r = G.run_o27(model, 0.0, 0, root=tmp_path, friction={"mode": "fixed", "value": 0.15})
    assert max(abs(v) for v in r["E_err_kind"].values()) <= 0.01 and r["tab_err"] <= 0.03, r
    assert r["res"]["metadata"]["elastic"]["moduli"]["compressive"]["direct"]["friction_update"] is None
    assert "friction_check" not in r["res"]["metadata"]["termination"]["per_stage"]


@pytest.mark.slow
@pytest.mark.parametrize("model", ["mat024_coeff", "mat024_table"])
def test_o27f_distribution(model):
    """O-27f(module-boundaries.md O-49 기본 경로): 압축 friction = fixed 0.15(참값) — 압축 카드 E 중앙 ≤0.75%·최대 ≤1.5%,
    굽힘 카드 E 중앙 ≤0.5%·최대 ≤1.5%, 테이블 중앙 ≤3%·최대 ≤5%, J/J(참값) ≤1.2 전 시드. joint·체크 없음."""
    rows = [G.run_o27(model, 0.005, s, friction={"mode": "fixed", "value": 0.15}) for s in G.SEEDS]
    Ec = np.abs([r["E_err_kind"]["compressive"] for r in rows])
    Ef = np.abs([r["E_err_kind"]["flexural"] for r in rows])
    tab = np.array([r["tab_err"] for r in rows])
    ratio = np.array([r["J"] / r["J_true"] for r in rows])
    ev = [r["res"]["metadata"]["termination"]["evaluations"] for r in rows]
    print(f"\nO-27f {model}: E_comp med {np.median(Ec) * 100:.3f}% max {Ec.max() * 100:.3f}% | E_flex med "
          f"{np.median(Ef) * 100:.3f}% max {Ef.max() * 100:.3f}% | tab med {np.median(tab) * 100:.2f}% max "
          f"{tab.max() * 100:.2f}% | J ratio max {ratio.max():.4f} | evals med {np.median(ev):.0f}")
    assert np.median(Ec) <= 0.0075 and Ec.max() <= 0.015, Ec
    assert np.median(Ef) <= 0.005 and Ef.max() <= 0.015, Ef
    assert np.median(tab) <= 0.03 and tab.max() <= 0.05, tab
    assert np.all(ratio <= 1.2), ratio
    assert all("joint" not in r["res"]["metadata"]["termination"]["per_stage"] for r in rows)
