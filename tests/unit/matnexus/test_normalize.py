"""InlineRun 정규화 (api.md §4.5)."""

from __future__ import annotations

import pytest

from matobserver.matnexus.normalize import InlineRunError, normalize_inline_run

from be_support import inline_run


def test_normalizes_to_run_record():
    r = normalize_inline_run(inline_run("abc"))
    assert r.run_id == "inline:abc" and r.test_type_key == "flexural" and r.instrument == "UTM-01" and r.specimen_id == "S-01"
    assert set(r.channels) == {"time", "displacement", "force"} and r.material_id is None
    assert r.specimen_dimensions["span"] == 0.064 and r.conditions["temperature"] == 296.15


def test_hash_depends_on_data_only():
    a, b = normalize_inline_run(inline_run("x")), normalize_inline_run(inline_run("y"))
    assert a.fetched_hash == b.fetched_hash and a.run_id != b.run_id
    run = inline_run("x")
    run["channels"]["force"]["values"][3] += 0.5
    assert normalize_inline_run(run).fetched_hash != a.fetched_hash


@pytest.mark.parametrize("mutate,code", [
    (lambda r: r["channels"]["force"].update(unit="kN"), "CHANNEL_UNIT_INVALID"),
    (lambda r: r["channels"]["displacement"].update(unit="mm"), "CHANNEL_UNIT_INVALID"),
    (lambda r: r["channels"]["time"].update(unit="min"), "CHANNEL_UNIT_INVALID"),
    (lambda r: r["channels"]["force"].update(values=r["channels"]["force"]["values"][:-1]), "INLINE_RUN_INVALID"),
    (lambda r: r["channels"]["force"].update(values=[]), "INLINE_RUN_INVALID"),
    (lambda r: r["channels"]["force"]["values"].__setitem__(2, float("nan")), "INLINE_RUN_INVALID"),
    (lambda r: r["channels"]["force"]["values"].__setitem__(2, "x"), "INLINE_RUN_INVALID"),
    (lambda r: r["channels"].update(bogus={"unit": "N", "values": [1.0]}), "INLINE_RUN_INVALID"),
    (lambda r: r["specimen_dimensions"].update(width=float("inf")), "INLINE_RUN_INVALID"),
])
def test_invalid_inline_runs(mutate, code):
    run = inline_run()
    mutate(run)
    with pytest.raises(InlineRunError) as ei:
        normalize_inline_run(run)
    assert ei.value.code == code and ei.value.field


def test_api_duplicate_run_key_with_different_data_across_tests(active_env):
    e = active_env
    from be_support import calibration_body

    b = calibration_body()
    t1 = {k: b.pop(k) for k in ("test_type", "recipe", "geometry", "inline_runs")}
    t2 = {**t1, "inline_runs": [inline_run()]}
    t2["inline_runs"][0]["channels"]["force"]["values"][5] += 1.0
    b["tests"] = [{**t1, "test_key": "a"}, {**t2, "test_key": "b"}]
    r = e.post_job(b)
    assert r.status_code == 400 and "SCHEMA_INVALID" in [d["code"] for d in r.json()["error"]["details"]]
    t2["inline_runs"] = [inline_run()]  # 같은 데이터면 허용
    b["tests"][1] = {**t2, "test_key": "b"}
    assert e.post_job(b).status_code == 201


# ---------------------------------------------------------------- (1.4) scalars · specimen_meta (B-25·B-26)
from be_support import compression_inline_run  # noqa: E402


def test_compression_inline_run_maps_strain_and_meta():
    r = normalize_inline_run(compression_inline_run())
    assert r.test_type_key == "compression" and {"force", "displacement", "strain", "time"} <= set(r.channels)
    assert r.specimen_meta == {"cross_section": "circle", "area_m2": None, "standard": None, "curve_origin": "measured",
                               "dimension_sources": {"height": "request", "diameter": "request"},
                               "curve_source": None}  # (1.7) 표기 생략 = 모름(B-36), inline 은 curve_fetch 키 없음
    assert r.scalars == {}


def test_inline_scalars_fill_record_and_change_hash_only_when_present():
    base = normalize_inline_run(compression_inline_run())
    with_s = normalize_inline_run(compression_inline_run(scalars={"barrel_diameter": 0.0135}))
    assert with_s.scalars == {"barrel_diameter": 0.0135} and with_s.fetched_hash != base.fetched_hash
    assert normalize_inline_run(compression_inline_run(scalars={})).fetched_hash == base.fetched_hash


@pytest.mark.parametrize("scalars", [{"bogus": 1.0}, {"barrel_diameter": 0.0}, {"barrel_diameter": -1.0}, {"barrel_diameter": float("nan")}])
def test_invalid_inline_scalars(scalars):
    with pytest.raises(InlineRunError) as ei:
        normalize_inline_run(compression_inline_run(scalars=scalars))
    assert ei.value.code == "SCALAR_INPUT_INVALID" and ei.value.field.startswith("scalars.")


def test_flexural_hash_and_meta_defaults_unchanged():
    r = normalize_inline_run(inline_run())
    assert r.specimen_meta["curve_origin"] == "measured" and r.scalars == {}
