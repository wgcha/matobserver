"""(1.8) O-54 femu 비트 재현 대조 (module-boundaries.md O-54, deploy.md §3.6 1.7 재현 키 9·10번).

대표 시드(1)의 G2 잡(O-4, O-5 `mat024_table`·`mat024_coeff`, O-22, O-23 h₀/D₀ 1.0 `mat024_table` 5000점, O-24 μ 0.15,
O-27, O-28)을 돌려 결과 JSON·history의 **지문**(sha256)을 만든다. 1.7 구현(v0.7.0 = `dc5ba33`)에서 만든 지문은
`o54_v070.json`이고, 시험(`tests/unit/engine/test_elastic_stage.py`)은 같은 잡을 현재 코드의 `femu` 두 경로 — 설정
`engine.elastic_method: femu`(+ `testspec.compression.friction_default: identify`), 요청 `elastic.method: "femu"`(설정 direct)
— 로 돌려 같은 지문인지 본다.

비교 대상(계약 O-54): 결과 JSON에서 아래 제외 필드를 뺀 나머지 전부, artifact 목록(종류·파일 이름·슬롯·시험 — 개수·종류 같음),
history의 θ 수열·J·단계·상태(`J_components`는 제외 — N-B 대리모델 φ = 0 정정의 ulp 차, findings 2026-12-03, 문구 「history
θ·J·termination·경고」). 제외: 시각(`created_at`·`finished_at`·`wall_time_s`·history `started_at`·`wall_time_s`·`run_detail`),
`schema_version`·버전 문자열(`matobserver_version`·플러그인·어댑터 버전, 대리모델 `solver_version` = 「이름 버전」), `config_hash`·`request_hash`·`input_hash`, 1.8 새 키
(`metadata.elastic`, `traceability.matnexus.elastic_results`, `slots[].cards`, `e_by_stage[].kind`, `artifacts[].modulus_kind`,
`metadata.tests[].friction.material_class`·`class_source`), artifact 내용 해시·크기(작업 폴더 절대 경로가 든 zip이 있다).

생성(1.7 기준 지문): `PYTHONPATH=<v0.7.0>/src:<v0.7.0>/tests/fixtures/optim python o54_snapshot.py <out.json>` — 이 파일
(과 `numeric_env.py`)만 v0.7.0 픽스처 폴더 옆에 두고 실행한다(1.7 코드에는 1.8 설정 키가 없으므로 설정 덮어쓰기 없이 돈다).

지문은 만든 **수치 환경**(CPU별 OpenBLAS 커널·numpy·scipy 판·OS — `numeric_env.py`)에서만 비트 단위로 다시 나온다.
`o54_v070.json`의 `env`는 지문이 재현되는 환경(개발 컨테이너)이고, 시험은 그 환경에서만 지문을 비교하며 다른 환경
(GitHub Actions 러너 등)에서는 평가 수·J(상대 허용오차)로 비교한다(`assert_reference`).
"""

from __future__ import annotations

import dataclasses
import hashlib
import inspect
import json
import math
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

SEED = 1
NOISE = 0.005
#: 1.7 재현 키 9·10번(deploy.md §3.6) — 1.8 코드에서만 넣는다
REPRO_CFG = {"engine.elastic_method": "femu", "testspec.compression.friction_default": "identify"}
#: 요청 `elastic.method: "femu"`(설정은 1.8 기본 direct) — 해석된 요청 모양(api.md §4.6.2)
REQUEST_FEMU = {"method": "femu", "method_requested": "femu", "window": None, "user_window": None, "source": "computed",
                "adopted": None}

_TRACE_DROP = ("config_hash", "request_hash", "input_hash", "matobserver_version", "plugins")


def _clean_floats(o: Any) -> Any:
    if isinstance(o, float) and not math.isfinite(o):
        return repr(o)
    if isinstance(o, dict):
        return {k: _clean_floats(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean_floats(v) for v in o]
    return o


def comparable_result(res: dict[str, Any]) -> dict[str, Any]:
    """O-54 비교 대상만 남긴 결과(제외 필드를 뺀 깊은 사본)."""
    r = json.loads(json.dumps(res, default=str))
    for k in ("created_at", "finished_at", "schema_version"):
        r.pop(k, None)
    for s in r.get("slots", []):
        s.pop("cards", None)
    md = r.get("metadata", {})
    md.pop("elastic", None)
    tr = md.get("traceability", {})
    for k in _TRACE_DROP:
        tr.pop(k, None)
    (tr.get("solver") or {}).pop("adapter_version", None)
    (tr.get("solver") or {}).pop("solver_version", None)  # 대리모델은 어댑터 이름·버전 문자열
    (tr.get("matnexus") or {}).pop("elastic_results", None)
    term = md.get("termination", {})
    term.pop("wall_time_s", None)
    for e in term.get("e_by_stage", []) or []:
        e.pop("kind", None)
    for t in md.get("tests", []) or []:
        fr = t.get("friction")
        if isinstance(fr, dict):
            fr.pop("material_class", None)
            fr.pop("class_source", None)
    r["artifacts"] = [[a.get("kind"), a.get("filename"), a.get("slot"), a.get("test_key")] for a in r.get("artifacts", [])]
    return _clean_floats(r)


def comparable_history(evals: list[dict[str, Any]]) -> list[Any]:
    return _clean_floats([[h["eval_index"], h["stage"], h["theta"], h["J"], h["status"], h.get("stage_phase"),
                           h.get("is_best"), h.get("run_status"), h.get("mode_used")] for h in evals])


def digest(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _jobs() -> dict[str, Callable[..., dict[str, Any]]]:
    import cmp_g2 as G
    import g2_seeds as GB

    def kw(fn: Callable[..., Any], cfg: dict[str, Any] | None) -> dict[str, Any]:
        return {"cfg": cfg} if (cfg and "cfg" in inspect.signature(fn).parameters) else {}

    return {
        "O-4": lambda root, cfg: GB.run_one("mat001", NOISE, SEED, root=root, **kw(GB.run_one, cfg)),
        "O-5_table": lambda root, cfg: GB.run_one("mat024_table", NOISE, SEED, root=root, **kw(GB.run_one, cfg)),
        "O-5_coeff": lambda root, cfg: GB.run_one("mat024_coeff", NOISE, SEED, root=root, **kw(GB.run_one, cfg)),
        "O-22": lambda root, cfg: G.run_o22(NOISE, SEED, root=root, **kw(G.run_o22, cfg)),
        "O-23": lambda root, cfg: G.run_cyl("mat024_table", NOISE, SEED, hd=1.0, mu_true=G.F["o23"]["mu"], mu_mode="fixed",
                                            barrel=False, root=root, with_truth=False, **kw(G.run_cyl, cfg)),
        "O-24": lambda root, cfg: G.run_cyl("mat024_table", NOISE, SEED, hd=G.F["o24"]["h_over_D"], mu_true=0.15,
                                            mu_mode="identify", barrel=True, root=root, with_truth=False,
                                            **kw(G.run_cyl, cfg)),
        "O-27": lambda root, cfg: G.run_o27("mat024_table", NOISE, SEED, root=root, **kw(G.run_o27, cfg)),
        "O-28": lambda root, cfg: G.run_o28(root=root, **kw(G.run_o28, cfg)),
    }


JOB_NAMES = ("O-4", "O-5_table", "O-5_coeff", "O-22", "O-23", "O-24", "O-27", "O-28")


def fingerprint(name: str, *, cfg: dict[str, Any] | None = None, elastic: dict[str, Any] | None = None,
                keep: dict[str, Any] | None = None) -> dict[str, Any]:
    """잡 하나를 돌려 `{result, history, J, evaluations}`(지문 + 읽기 쉬운 값). `elastic`이면 요청 `CalibrationSpec.elastic`을
    그 값으로 바꿔 돈다. `keep`(선택)에 비교 대상 원본(`result`·`history`)을 담는다(불일치 진단용)."""
    import cmp_g2 as G
    import g2_seeds as GB

    captured: list[Any] = []
    mods = (G, GB)
    origs = [m.run_calibration for m in mods]

    def wrap(orig: Callable[..., Any]) -> Callable[..., Any]:
        def run(spec: Any, svc: Any) -> Any:
            if elastic is not None:
                spec = dataclasses.replace(spec, elastic=dict(elastic))
            res = orig(spec, svc)
            captured.append(list(svc.evals))
            return res

        return run

    try:
        for m, o in zip(mods, origs):
            m.run_calibration = wrap(o)
        with tempfile.TemporaryDirectory(prefix="mo_o54_") as td:
            out = _jobs()[name](Path(td), cfg)
    finally:
        for m, o in zip(mods, origs):
            m.run_calibration = o
    res = out["res"]
    cr, ch = comparable_result(res), comparable_history(captured[0])
    if keep is not None:
        keep.update({"result": cr, "history": ch})
    return {"result": digest(cr), "history": digest(ch), "J": res["metadata"]["residuals"]["J"],
            "evaluations": res["metadata"]["termination"]["evaluations"]}


REFERENCE = Path(__file__).with_name("o54_v070.json")


def load_reference() -> dict[str, Any]:
    """`o54_v070.json` 전체: `jobs`(잡별 지문·J·평가 수), `env`(지문이 비트 단위로 재현되는 수치 환경 — numeric_env.py)."""
    return json.loads(REFERENCE.read_text(encoding="utf-8"))


def assert_reference(name: str, fp: dict[str, Any], what: str = "") -> None:
    """`fp`(`fingerprint` 반환값)가 v0.7.0 기준과 같다. 기준 수치 환경(`env`)이면 결과·history 지문(sha256) 비트 비교, 다른
    환경(CPU별 BLAS 커널·numpy 판·OS — numeric_env.py)이면 지문은 비교할 수 없으므로 평가 수 그대로·J 상대
    `numeric_env.REL_TOL`(+ `ReferenceEnvWarning`)."""
    import numeric_env as NE

    data = load_reference()
    ref, env = data["jobs"][name], data.get("env")
    if NE.same_env(env):
        assert (fp["result"], fp["history"]) == (ref["result"], ref["history"]), (what or name, fp, ref)
        return
    NE.assert_matches_reference({"J": fp["J"], "evaluations": fp["evaluations"]},
                                {"J": ref["J"], "evaluations": ref["evaluations"]}, env, what or name)


def _env() -> dict[str, str] | None:
    try:  # v0.7.0 픽스처 폴더 옆에서 돌릴 때는 numeric_env.py도 함께 둔다(없으면 env 없음 → 시험은 늘 허용오차 비교)
        import numeric_env as NE
    except ImportError:
        return None
    return NE.numeric_env()


def main(argv: list[str]) -> int:
    out = {"seed": SEED, "noise": NOISE, "jobs": {n: fingerprint(n) for n in JOB_NAMES}, "env": _env()}
    Path(argv[1]).write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
