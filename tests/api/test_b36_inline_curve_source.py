"""(1.7) B-36: inline `curve_source` 표기·채널 점 수 상한 `api.inline_max_points`(400 `CURVE_TOO_MANY_POINTS`), 20만 점 무손실,
`fetched_hash` 불변, E3 경고 `CURVE_DOWNSAMPLED_INPUT` (api.md §4.5·§7.1·§7.4, result.md §4.10)."""

from __future__ import annotations

import json

import pytest

from be_support import build_env, calibration_body, error_codes, inline_run
from matobserver.recipes.repository import unlock_tree

#: 1.6(기준 커밋 2dca21b) 정규화가 flexural_inline_run.json 에 낸 fetched_hash — curve_source 와 무관하게 불변 (B-36)
HASH_16_INLINE = "sha256:59aab5cf4636d51082fa7b4ea7e40d27e4abcbf98b79a66e20f17c78110d024f"


def saved_run(e, job_id, run_id):
    p = e.ctx.artifacts.work_root("job", job_id) / "inputs" / "runs" / (run_id.replace(":", "_") + ".json")
    return json.loads(p.read_text(encoding="utf-8"))


@pytest.fixture
def env_over(tmp_path):
    made = []

    def _make(**kw):
        e = build_env(tmp_path / f"e{len(made)}", **kw)
        e.activate_recipe()
        made.append(e)
        return e

    yield _make
    for e in made:
        e.client.close()
        if (e.root / "data" / "recipes").exists():
            unlock_tree(e.root / "data" / "recipes")


@pytest.mark.parametrize("cs", [None, "original", "downsampled"])
def test_b36_curve_source_recorded_hash_unchanged(active_env, cs):
    run = inline_run()
    if cs is not None:
        run["curve_source"] = cs
    r = active_env.post_job(calibration_body(inline_runs=[run]))
    assert r.status_code == 201, r.text
    saved = saved_run(active_env, r.json()["job_id"], "inline:spec01")
    assert saved["specimen_meta"]["curve_source"] == cs and "curve_fetch" not in saved["specimen_meta"]
    assert saved["fetched_hash"] == HASH_16_INLINE
    ws = [w for w in r.json()["warnings"] if w["code"] == "CURVE_DOWNSAMPLED_INPUT"]
    if cs == "downsampled":
        assert ws == [{"code": "CURVE_DOWNSAMPLED_INPUT", "message": ws[0]["message"], "test_key": "t1", "run_id": "inline:spec01"}]
    else:
        assert not ws


def test_b36_curve_source_other_values_schema_invalid(active_env):
    for bad in ("smoothed", "ORIGINAL", 1, True):
        run = inline_run()
        run["curve_source"] = bad
        r = active_env.post_job(calibration_body(inline_runs=[run]))
        assert r.status_code == 400 and error_codes(r) == ["SCHEMA_INVALID"], (bad, r.text)
        assert r.json()["error"]["details"][0]["field"] == "inline_runs[0].curve_source"


def test_b36_too_many_points_context(env_over):
    e = env_over(config_over={"api.inline_max_points": 79})  # 픽스처 run 은 채널당 80점
    r = e.post_job(calibration_body(inline_runs=[inline_run("big01")]))
    assert r.status_code == 400 and error_codes(r) == ["CURVE_TOO_MANY_POINTS"], r.text
    d = r.json()["error"]["details"][0]
    assert d["context"] == {"run_key": "big01", "points": 80, "limit": 79}
    assert d["test_key"] == "t1" and d["run_id"] == "inline:big01" and d["field"] == "inline_runs[0].channels"
    assert set(d) == {"code", "message", "field", "test_key", "run_id", "context"}
    e2 = env_over(config_over={"api.inline_max_points": 80})  # 상한과 같으면 통과
    assert e2.post_job(calibration_body()).status_code == 201


def _big_run(n: int) -> dict:
    disp = [i * 1e-8 for i in range(n)]
    force = [min(i * 1e-3, 150.0) + (i % 7) * 1e-4 for i in range(n)]
    r = inline_run("raw20k")
    r["channels"] = {"displacement": {"unit": "m", "values": disp}, "force": {"unit": "N", "values": force}}
    r["curve_source"] = "original"
    return r


def test_b36_200k_points_pass_untruncated_and_200001_rejected(active_env):
    """기본 상한(200000) 이하 20만 점 inline run 은 잘리지 않고 RunRecord.channels 에 그대로, 1점 넘으면 400."""
    run = _big_run(200000)
    r = active_env.post_job(calibration_body(inline_runs=[run]))
    assert r.status_code == 201, r.text[:500]
    saved = saved_run(active_env, r.json()["job_id"], "inline:raw20k")
    assert len(saved["channels"]["displacement"]) == 200000 and len(saved["channels"]["force"]) == 200000
    assert saved["channels"]["displacement"] == run["channels"]["displacement"]["values"]
    assert saved["channels"]["force"] == run["channels"]["force"]["values"]
    run["channels"]["displacement"]["values"].append(2.0e-3)
    run["channels"]["force"]["values"].append(150.0)
    r = active_env.post_job(calibration_body(inline_runs=[run]))
    assert r.status_code == 400 and error_codes(r) == ["CURVE_TOO_MANY_POINTS"]
    assert r.json()["error"]["details"][0]["context"] == {"run_key": "raw20k", "points": 200001, "limit": 200000}
