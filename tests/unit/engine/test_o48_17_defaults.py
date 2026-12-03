"""(1.7) O-48 G2 재판정의 전제와 joint 예약 하한 수치 (module-boundaries.md §5.3 O-48·O-46, testspec.md §8.2).

* O-48은 G2 전 항목(O-4·O-5 굽힘, O-22–O-28 압축)을 **1.7 기본 설정**으로 다시 판정한다. 판정 자체는 분포 시험
  (`test_g2_distribution.py`·`test_g2_compression.py`, `slow`)이 하고, 이 파일은 그 시험들이 1.7 규칙을 실제로 켠 채
  돈다는 전제(픽스처가 1.6 재현 키를 덮어쓰지 않고, 설정·레지스트리 기본값이 1.7 값)를 지킨다 — 누가 픽스처에 1.6 키를
  넣으면 O-48 판정이 조용히 1.6 판정으로 바뀌기 때문이다. 판정 결과(2026-12-03, 전 항목 기준 안·원인 분리 미발동)와
  여유가 작은 항목은 module-boundaries.md O-48 「판정 결과」.
* joint 예약 하한 R_j = max(ceil(0.2·N), n_it·(d_j + 1))의 G2 구성 값: 굽힘 O-5 `mat024_table` N = 120에서 24 → 30
  (d_j = 9: E 1 + 테이블 노드 8), O-23 N = 160 32 → 32(하한 30이 20% 예약 이하 — 미발동), O-24 32 → 33(d_j = 10, μ 포함).
  1.7 초안 계약의 「24 → 33·32 → 33·32 → 36」은 d_j를 1 크게 센 값이었다(2026-12-03 정정, 측정은 그 설정 동치로 했음).
"""

from __future__ import annotations

from pathlib import Path

import pytest

import cmp_g2 as G
import g2_seeds as GB
import mo_cmp_doubles as CD
import mo_optim_doubles as D
from matobserver.core.config import Config
from matobserver.engine.context import preprocess
from matobserver.engine.run import budget_plan

#: (1.8) O-48 판정은 1.7 기본 설정 = 1.8 `femu`(1.7 재현 키 9번, module-boundaries.md O-48·O-54) — 이 파일의 잡은 femu로 고정
FEMU = {"engine.elastic_method": "femu"}

#: deploy.md §3.5 「1.6 결과 재현」 8개 중 설정 파일 키 7개: (1.6 값, 1.7 기본값)
RULES_16_17 = {
    "alignment.output_rule": ("grid_min", "region"),
    "engine.selection_objective": ("j_plus_reg", "residual_sq"),
    "engine.stages.joint.min_iterations": (0, 3),
    "engine.stages.plastic.two_phase.enabled": (False, True),
    "alignment.max_slope_search_max_iter": (0, 8),
    "alignment.noise_ratio_max": (1.0e9, 1.5),
    "engine.abort_consecutive_failures": (0, 5),
}


def test_o48_g2_fixtures_judge_with_17_defaults():
    """G2 분포 시험의 설정(압축 `cmp_g2.CFG`, 굽힘 `g2_seeds` = 빈 설정)이 1.7 규칙 키를 덮어쓰지 않고, 적용값이 1.7 기본값."""
    assert not set(G.CFG) & set(RULES_16_17), sorted(set(G.CFG) & set(RULES_16_17))
    for cfg in (Config(dict(G.CFG)), Config({})):
        for key, (_v16, v17) in RULES_16_17.items():
            assert cfg.get(key) == v17, key
        assert cfg.get("alignment.output_elastic_min_steps") == 20  # 12-03 메인 결정(n_e 적용값 max(20, 4·5))
    # 8번째(레지스트리): G2 픽스처 레지스트리의 `lsq`는 1.1.0이고 차분 물리 하한이 켜져 있다(1.6 재현은 0)
    for reg in (CD.make_registry(), D.make_registry()):
        assert reg.entry("optimizer", "lsq").version == "1.1.0"
        assert float(reg.merged_options("optimizer", "lsq")["fd_step_min_phys_rel"]) > 0


def _bending_prep(root: Path, model: str):
    x, F, _ = GB.curve(0.005, 1, plastic=True)
    t = D.make_test("t1", [D.make_run("r", x, F, width=GB.W, thickness=GB.H, span=GB.L)], D.make_manifest(),
                    {"kind": "box", "dimensions": {"total_length": GB.TL}}, store_dir=root)
    spec = D.make_spec([t], [{"slot": "body", "role": "identify", "material_model": model, "reference": D.reference()}],
                       optimizer=("", {}), elastic_optimizer=("", {}))
    svc = D.FakeServices(root, D.make_registry(), Config(dict(FEMU)))
    return preprocess(spec, svc, with_meshes=False), svc.config, int(spec.budget["max_evaluations"])


def _cyl_prep(root: Path, model: str, *, identify_mu: bool):
    fr = {"mode": "identify"} if identify_mu else {"mode": "fixed", "value": G.F["o23"]["mu"]}
    mu = 0.15 if identify_mu else G.F["o23"]["mu"]
    t, _ = G.cyl_test("t1", hd=1.0, mu_true=mu, strain_max=0.4, noise=0.005, seed=1, root=root, barrel=identify_mu,
                      friction=fr)
    spec = D.make_spec([t], [G.slot_input(model)], optimizer=("", {}), elastic_optimizer=("", {}),
                       solver=("surrogate_compression", {}), max_evaluations=160)
    svc = G._svc(root, dict(FEMU))
    return preprocess(spec, svc, with_meshes=False), svc.config, int(spec.budget["max_evaluations"])


@pytest.mark.parametrize("item, model, n_budget, base, d_joint, reserve", [
    ("O-5", "mat024_table", 120, 24, 9, 30),
    ("O-5", "mat024_coeff", 120, 24, 4, 24),
    ("O-23", "mat024_table", 160, 32, 9, 32),
    ("O-23", "mat024_coeff", 160, 32, 4, 32),
    ("O-24", "mat024_table", 160, 32, 10, 33),
    ("O-24", "mat024_coeff", 160, 32, 5, 32),
])
def test_o46_joint_reserve_in_g2_configs(tmp_path, item, model, n_budget, base, d_joint, reserve):
    """G2 구성의 joint 예약(계약 O-46·O-48·V-17 참고 수치, 2026-12-03 정정). `min_iterations = 0`이면 1.6 값(ceil(0.2·N))."""
    if item == "O-5":
        prep, cfg, n = _bending_prep(tmp_path, model)
    else:
        prep, cfg, n = _cyl_prep(tmp_path, model, identify_mu=item == "O-24")
    assert n == n_budget
    plan = budget_plan(prep, cfg, n)
    assert (plan.joint_base, plan.d_joint, plan.joint_reserve) == (base, d_joint, reserve)
    assert plan.joint_reserve == max(base, 3 * (d_joint + 1))
    off = budget_plan(prep, Config({**dict(G.CFG), **FEMU, "engine.stages.joint.min_iterations": 0}), n)
    assert off.joint_reserve == base
