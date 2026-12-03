"""1.7(0.7.0) 코드로 E3 요청 몇 개를 처리한 결과(응답 상태·경고·오류 사유·잡 입력 스냅샷)를 기록한다 — 1.8 의 1.7 재현 설정
(deploy.md §3.6 재현 키 9·10번)에서 API 동작이 1.7 과 같은지 대조하는 시험(tests/api/test_r17_reproduction.py)의 기대값.

**0.7.0 코드로 실행한다**(현재 코드로 돌리면 기대값이 아니다):

    git worktree add --detach <임시 폴더> <1.7 커밋 또는 v0.7.0 태그>
    PYTHONPATH=<임시 폴더>/src python tests/fixtures/backend/r17/make_r17_snapshots.py <임시 폴더>

요청 목록 `cases()` 는 시험 파일이 같은 것을 import 해 1.8 에서 다시 보낸다(1.7·1.8 의 be_support 요청 도우미는 같다).
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

OUT = Path(__file__).resolve().parent / "snapshots_070.json"


def cases(B: Any) -> dict[str, tuple[bool, Callable[[Any], Any]]]:
    """이름 -> (압축 대역 환경 여부, 요청 함수(env) -> httpx 응답). B = be_support 모듈."""
    def two_cmp(e, t1_friction=None):
        t1 = {"test_key": "k1", "test_type": "compression", "recipe": B.RECIPE_REF,
              "geometry": {"kind": "cylinder", "height": 0.018, "diameter": 0.012}, "inline_runs": [B.compression_inline_run("r1")]}
        if t1_friction is not None:
            t1["friction"] = t1_friction
        t2 = dict(copy.deepcopy(t1), test_key="k2", inline_runs=[B.compression_inline_run("r2")], friction={"share_with": "k1"})
        return e.post_job({"schema_version": "1.7", "tests": [t1, t2], "materials": {"mode": "A", "slots": [B.SLOT_ANY]},
                           "solver": "axisym_solver", "budget": {"max_evaluations": 20}})

    def cmp_mn(e, **over):
        b = B.calibration_body(test_type="compression", geometry={"kind": "auto"}, test_run_ids=[B.COMP_RUN_ID],
                               solver="axisym_solver", materials={"mode": "A", "slots": [B.SLOT_ANY]})
        b.pop("inline_runs")
        b.update(over)
        return e.post_job(b)

    return {
        "bend_inline": (False, lambda e: e.post_job(B.calibration_body())),
        "bend_matnexus": (False, lambda e: e.post_job(B.mn_body())),
        "bend_top_identify_400": (False, lambda e: e.post_job(B.calibration_body(friction={"mode": "identify"}))),
        "bend_fixed_value": (False, lambda e: e.post_job(B.calibration_body(friction={"mode": "fixed", "value": 0.2}))),
        "cmp_omitted": (True, lambda e: B.cmp_post(e)),
        "cmp_fixed_no_value": (True, lambda e: B.cmp_post(e, friction={"mode": "fixed"})),
        "cmp_fixed_value": (True, lambda e: B.cmp_post(e, friction={"mode": "fixed", "value": 0.12})),
        "cmp_identify_bounds": (True, lambda e: B.cmp_post(e, friction={"mode": "identify", "lower": 0.0, "upper": 0.3})),
        "cmp_share_omitted_target": (True, two_cmp),
        "cmp_share_fixed_target_400": (True, lambda e: two_cmp(e, {"mode": "fixed", "value": 0.1})),
        "cmp_matnexus_auto": (True, cmp_mn),
        "cmp_matnexus_fixed_no_value": (True, lambda e: cmp_mn(e, friction={"mode": "fixed"})),
    }


def record(resp: Any, e: Any) -> dict[str, Any]:
    body = resp.json()
    out: dict[str, Any] = {"status_code": resp.status_code}
    if resp.status_code == 201:
        out["warnings"] = body["warnings"]
        spec = json.loads(e.ctx.store.get_job(body["job_id"])["spec_json"])
        spec.pop("request_hash", None)
        out["spec"] = spec
    else:
        out["error"] = body["error"]
    return out


def make_env(B: Any, root: Path, compression: bool) -> Any:
    e = B.build_env(root, extra_plugins=compression)
    e.activate_recipe()
    if compression:
        B.patch_recipe_manifest(e, B.RECIPE_REF, B.compression_manifest)
    return e


def main(checkout: Path) -> None:
    sys.path.insert(0, str(checkout / "tests" / "fixtures" / "backend"))
    import be_support as B
    from matobserver import __version__

    assert __version__.startswith("0.7."), f"0.7.0 코드로 실행하세요 — 지금 {__version__}"
    result: dict[str, Any] = {"_generated_by": f"matobserver {__version__}"}
    with tempfile.TemporaryDirectory() as td:
        for i, (name, (cmp, fn)) in enumerate(cases(B).items()):
            e = make_env(B, Path(td) / f"e{i}", cmp)
            try:
                result[name] = record(fn(e), e)
            finally:
                e.client.close()
                B.unlock_tree(Path(td) / f"e{i}" / "data" / "recipes")
    text = json.dumps(result, ensure_ascii=False, indent=1, sort_keys=True)
    assert td not in text and "/tmp" not in text
    OUT.write_text(text + "\n", encoding="utf-8")
    print(f"{len(result) - 1} cases -> {OUT}")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
