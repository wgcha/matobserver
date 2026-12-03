"""O-53 편향 민감도 기록(module-boundaries.md §5.3 O-53 — 판정 아님) — 1.8 구현(direct 기본) 위 측정.

E를 참값 × (1 + b)로 고정(`params.E.fixed_value`, joint 끔 — 사유 `external_E`), b ∈ {−2, −1, −0.5, 0, +0.5, +1, +1.3, +2}%,
굽힘 O-5 `mat024_table`(g2_seeds 픽스처)·압축 O-23 h₀/D₀ 1.0 `mat024_table` 5000점(cmp_g2 픽스처, μ 고정), 잡음 0.5%, 13시드.
`biasnj`: 같은 고정에 joint 단계 자체를 끔(`engine.stages.joint.enabled: false` — 설계 측정 b1.py `bias`와 같은 구성.
1.8 기본 설정의 `bias`는 E가 외부 값이라 E joint 사유는 `external_E`이지만 1.7 joint 단계가 소성 변수만으로 돈다).
joint 회복(`biasj2`): 직접 산정 결합값 E_d,k를 참값 × (1 + b)로 바꾸고(몽키패치 — 저장소 무수정)
`engine.elastic_direct.joint: on`(±2%, 범위 중심 = 바뀐 E_d)으로 b ∈ {+2, −2, +1.3}%.

사용(저장소 루트에서, 환경 변수 MO_REPO = 저장소 루트(기본 `.`), MO_SCRATCH = 출력 폴더(기본 `.`)):
    PYTHONPATH=$MO_REPO/src python o53.py [bend|cmp|all] [variant,...]
출력: $MO_SCRATCH/o53.jsonl (한 줄 = 구성·변형 1개, 시드별 행). 요약: o53_summ.py.
"""
from __future__ import annotations

import dataclasses
import json
import os
import sys
import tempfile
import time
from pathlib import Path

REPO = os.environ.get("MO_REPO", ".")
OUT = os.path.join(os.environ.get("MO_SCRATCH", "."), "o53.jsonl")
sys.path.insert(0, os.path.join(REPO, "tests", "fixtures", "optim"))
sys.path.insert(0, os.path.join(REPO, "src"))

import numpy as np  # noqa: E402

import cmp_g2 as G  # noqa: E402
import g2_seeds as GB  # noqa: E402
import mo_optim_doubles as D  # noqa: E402
from matobserver.core.config import Config  # noqa: E402
from matobserver.engine import context as CTX  # noqa: E402
from matobserver.engine import run_calibration  # noqa: E402
from matobserver.engine.context import preprocess  # noqa: E402
from matobserver.engine.evaluate import Evaluator  # noqa: E402

BIASES = (-0.02, -0.01, -0.005, 0.0, 0.005, 0.01, 0.013, 0.02)
JOINT_BIASES = (0.02, -0.02, 0.013)
NOISE = 0.005
STATE: dict = {"E_start": None}

_compute_direct = CTX.compute_direct


def compute_direct(es, spec, tests, cfg):
    """직접 산정 뒤 종류별 결합값을 STATE["E_start"]로 바꾼다(joint 회복 변형만)."""
    _compute_direct(es, spec, tests, cfg)
    if STATE["E_start"] is not None:
        es.combined = {k: dataclasses.replace(c, value=float(STATE["E_start"])) for k, c in es.combined.items()}


CTX.compute_direct = compute_direct


def variants() -> list[str]:
    return ([f"bias{b:+g}" for b in BIASES] + [f"biasj2{b:+g}" for b in JOINT_BIASES]
            + [f"biasnj{b:+g}" for b in BIASES])


def _setup(variant: str, E_true: float) -> tuple[dict | None, dict | None]:
    """(slot params, config) — bias: E fixed_value(1.8 기본 설정 — E가 외부 값이라 1.7 joint 단계가 소성 변수만으로 돈다),
    biasnj: 같고 joint 단계 자체를 끔(`engine.stages.joint.enabled: false` — 설계 측정 b1.py `bias`와 같은 구성),
    biasj2: E_d 치환 + `engine.elastic_direct.joint: on`."""
    if variant.startswith("biasj2"):
        b = float(variant[len("biasj2"):])
        STATE["E_start"] = E_true * (1.0 + b)
        return None, {"engine.elastic_direct.joint": "on"}
    STATE["E_start"] = None
    if variant.startswith("biasnj"):
        b = float(variant[len("biasnj"):])
        return {"E": {"fixed_value": E_true * (1.0 + b)}}, {"engine.stages.joint.enabled": False}
    b = float(variant[len("bias"):])
    return {"E": {"fixed_value": E_true * (1.0 + b)}}, None


def _bend_one(seed: int, root: Path, params: dict | None, cfg: dict | None) -> dict:
    """g2_seeds._run_one 과 같은 잡(굽힘 O-5 mat024_table) — E 고정이면 `e_by_stage`가 비므로 그 항목만 뺀 사본."""
    x, F, _ep = GB.curve(NOISE, seed)
    t = D.make_test("t1", [D.make_run("r", x, F, width=GB.W, thickness=GB.H, span=GB.L)], D.make_manifest(),
                    {"kind": "box", "dimensions": {"total_length": GB.TL}}, store_dir=root)
    slot = {"slot": "body", "role": "identify", "material_model": "mat024_table", "reference": D.reference()}
    if params:
        slot["params"] = params
    svc = D.FakeServices(root, D.make_registry(), Config(cfg or {}))
    res = run_calibration(D.make_spec([t], [slot], optimizer=("", {}), elastic_optimizer=("", {})), svc)
    K, e0, n = GB.VSW
    truth = D.make_spec([t], [{"slot": "body", "role": "identify", "material_model": "mat024_coeff", "reference": D.reference()}])
    J_true = Evaluator(preprocess(truth, svc), svc, "surrogate_beam", {}, 60).evaluate(
        {"body.E": GB.VE, "body.K": K, "body.eps0": e0, "body.n": n}, "plastic", elastic_only=False).J
    s = res["slots"][0]
    tb = s["card_blocks"]["table"]
    ep = np.array([r["plastic_strain"] for r in tb])
    sg = np.array([r["true_stress"] for r in tb])
    m = ep <= s["valid_range"]["max_plastic_strain"] * (1 + 1e-9)
    return {"res": res, "E_err": s["card_blocks"]["elastic"]["youngs_modulus"] / GB.VE - 1,
            "tab_err": float(np.max(np.abs(sg[m] / GB.swift(ep[m]) - 1))), "J": res["metadata"]["residuals"]["J"],
            "J_true": J_true}


def run_bend(variant: str, seed: int) -> dict:
    params, cfg = _setup(variant, GB.VE)
    with tempfile.TemporaryDirectory(prefix="mo_o53_") as td:
        r = _bend_one(seed, Path(td), params, cfg)
    term = r["res"]["metadata"]["termination"]
    return {"seed": seed, "E": r["E_err"], "tab": r["tab_err"], "ratio": r["J"] / r["J_true"], "ev": term["evaluations"],
            "joint_ev": (term.get("per_stage", {}).get("joint") or {}).get("evaluations")}


def run_cmp(variant: str, seed: int) -> dict:
    params, cfg = _setup(variant, G.MAT["E"])
    orig = G.slot_input

    def slot_input(model, name="body", **kw):
        s = orig(model, name, **kw)
        if params:
            s["params"] = params
        return s

    G.slot_input = slot_input
    try:
        r = G.run_cyl("mat024_table", NOISE, seed, hd=1.0, mu_true=G.F["o23"]["mu"], mu_mode="fixed", barrel=False,
                      n=G.RAW_POINTS, cfg=cfg)
    finally:
        G.slot_input = orig
    term = r["res"]["metadata"]["termination"]
    return {"seed": seed, "E": r["E_err"], "tab": r["tab_err"], "ratio": r["J"] / r["J_true"], "ev": term["evaluations"],
            "joint_ev": (term.get("per_stage", {}).get("joint") or {}).get("evaluations")}


def main() -> None:
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    only = set(sys.argv[2].split(",")) if len(sys.argv) > 2 else None
    confs = [("bend", "O-5 mat024_table", run_bend), ("cmp", "O-23 h/D 1.0 mat024_table 5000", run_cmp)]
    with open(OUT, "a", encoding="utf-8") as out:
        for key, label, fn in confs:
            if which not in ("all", key):
                continue
            for v in variants():
                if only and v not in only:
                    continue
                t0 = time.time()
                rows = [fn(v, s) for s in G.SEEDS]
                out.write(json.dumps({"config": key, "label": label, "variant": v, "rows": rows,
                                      "wall_s": round(time.time() - t0, 1)}) + "\n")
                out.flush()
                print(key, v, f"{time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
