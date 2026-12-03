"""(1.8) 1.7 재현 설정(deploy.md §3.6 재현 키 9·10번 — `engine.elastic_method: femu`, `testspec.compression.friction_default:
identify`)에서 E3 API 동작이 1.7(0.7.0)과 같다.

기대값 `tests/fixtures/backend/r17/snapshots_070.json` 은 0.7.0 코드가 같은 요청(make_r17_snapshots.cases)을 처리한 기록이다
(응답 상태·E3 경고·400 사유·잡 입력 스냅샷). 1.8 에서 더해지는 것만 비교에서 뺀다 — 스냅샷 `schema_version`·`elastic`(해석된 요청
elastic, deploy.md §3.6 「더해지는 키」), 해석된 μ 기록 키(friction 의 `source`·`material_class`·`class_source` — 값 있는 fixed 만,
result.md §4.1 1.8 키). μ 값·모드·share_with·형상·run·예산·시드 등 나머지와 경고·오류는 그대로 같아야 한다.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

import be_support as B
from matobserver.recipes.repository import unlock_tree

R17 = Path(B.FIX) / "r17"
EXPECTED = json.loads((R17 / "snapshots_070.json").read_text(encoding="utf-8"))
KEYS_9_10 = {"engine.elastic_method": "femu", "testspec.compression.friction_default": "identify"}
FRICTION_18_KEYS = ("source", "material_class", "class_source")


def _load_cases():
    spec = importlib.util.spec_from_file_location("make_r17_snapshots", R17 / "make_r17_snapshots.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod.cases(B)


CASES = _load_cases()


def strip_18(snap: dict) -> dict:
    s = dict(snap)
    s.pop("schema_version", None)
    s.pop("elastic", None)
    tests = []
    for t in s["tests"]:
        t = dict(t)
        fr = dict(t.get("friction") or {})
        if fr.get("source") is not None:
            assert fr["source"] == "fixed_request" and fr["material_class"] is None and fr["class_source"] is None
        t["friction"] = {k: v for k, v in fr.items() if k not in FRICTION_18_KEYS}
        tests.append(t)
    s["tests"] = tests
    return s


def test_expected_fixture_was_made_by_070():
    assert EXPECTED["_generated_by"].startswith("matobserver 0.7.") and set(CASES) == set(EXPECTED) - {"_generated_by"}


@pytest.mark.parametrize("name", sorted(CASES))
def test_e3_behaviour_equals_17_with_keys_9_and_10(name, tmp_path):
    compression, fn = CASES[name]
    e = B.build_env(tmp_path, extra_plugins=compression, config_over=KEYS_9_10)
    try:
        e.activate_recipe()
        if compression:
            B.patch_recipe_manifest(e, B.RECIPE_REF, B.compression_manifest)
        resp = fn(e)
        exp = EXPECTED[name]
        assert resp.status_code == exp["status_code"], resp.text
        body = resp.json()
        if resp.status_code == 201:
            assert body["warnings"] == exp["warnings"]
            got = json.loads(e.ctx.store.get_job(body["job_id"])["spec_json"])
            assert got["schema_version"] == "1.8" and got["elastic"]["method"] == "femu"
            got.pop("request_hash", None)
            assert strip_18(got) == strip_18(exp["spec"])
        else:
            assert body["error"] == exp["error"]
        assert e.mn.count("/api/materials") == 0  # 재현 설정에서는 재료군 조회가 없다
    finally:
        e.client.close()
        unlock_tree(tmp_path / "data" / "recipes")
