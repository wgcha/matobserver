"""B-39 (module-boundaries.md §5.4, 1.7): 새 설정 키의 기본값·예시 파일·환경변수 덮어쓰기·범위 검사·`config_hash` 포함 여부.

키 표는 module-boundaries.md §6 「(1.7)」(alignment 9 · engine 6 · api 1 · solver.lsdyna 2 · matnexus 5), 범위는 B-39 문구,
1.6 재현 값은 deploy.md §3.5. 엔진은 아직 새 키를 읽지 않는다(P0) — 여기서는 설정 계층만 판정한다.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from matobserver.core.config import CONFIG_KEYS, Config, default_values, load_config, safe_load_yaml
from matobserver.core.errors import ConfigError

REPO = Path(__file__).resolve().parents[3]
EXAMPLE = REPO / "config" / "matobserver.example.yaml"

#: module-boundaries.md §6 「(1.7)」 키와 기본값(괄호 값)
DEFAULTS_1_7: dict[str, object] = {
    # alignment (testspec.md §5.2·§5.3·§5.4)
    "alignment.max_slope_knee_tol": 0.25,
    "alignment.max_slope_search_shrink": 0.5,
    "alignment.max_slope_search_max_iter": 8,
    "alignment.noise_block_points": 8,
    "alignment.noise_min_blocks": 32,
    "alignment.noise_ratio_max": 1.5,
    "alignment.output_rule": "region",
    "alignment.output_elastic_min_steps": 20,  # (12-03 메인 결정) 1.7 초안 12
    "alignment.output_max_steps": None,
    # engine (testspec.md §8·§8.2·§8.7·§8.8)
    "engine.selection_objective": "residual_sq",
    "engine.stages.joint.min_iterations": 3,
    "engine.stages.plastic.two_phase.enabled": True,
    "engine.stages.plastic.two_phase.min_plastic_slots": 2,
    "engine.stages.plastic.two_phase.first_fraction": 0.4,
    "engine.abort_consecutive_failures": 5,
    # api (api.md §4.5)
    "api.inline_max_points": 200000,
    # solver.lsdyna (plugins.md §4.2)
    "solver.lsdyna.license_wait_patterns": [],
    "solver.lsdyna.license_acquired_patterns": [],
    # matnexus (api.md §4.5.2, testspec.md §5.5)
    "matnexus.source_fetch": "auto",
    "matnexus.source_max_bytes": 52428800,
    "matnexus.source_max_points": 200000,
    "matnexus.source_timeout_s": 120,
    "matnexus.source_match_rel_tol": 1e-6,
}

#: 각 키의 유효한 기본값 아닌 값(환경변수 문자열 — YAML 스칼라/플로 문법, 기대 값)
ENV_VALUES: dict[str, tuple[str, object]] = {
    "alignment.max_slope_knee_tol": ("0.3", 0.3),
    "alignment.max_slope_search_shrink": ("0.25", 0.25),
    "alignment.max_slope_search_max_iter": ("0", 0),
    "alignment.noise_block_points": ("4", 4),
    "alignment.noise_min_blocks": ("16", 16),
    "alignment.noise_ratio_max": ("1.0e9", 1.0e9),
    "alignment.output_rule": ("grid_min", "grid_min"),
    "alignment.output_elastic_min_steps": ("30", 30),
    "alignment.output_max_steps": ("5000", 5000),
    "engine.selection_objective": ("j_plus_reg", "j_plus_reg"),
    "engine.stages.joint.min_iterations": ("0", 0),
    "engine.stages.plastic.two_phase.enabled": ("false", False),
    "engine.stages.plastic.two_phase.min_plastic_slots": ("3", 3),
    "engine.stages.plastic.two_phase.first_fraction": ("0.5", 0.5),
    "engine.abort_consecutive_failures": ("0", 0),
    "api.inline_max_points": ("1000", 1000),
    "solver.lsdyna.license_wait_patterns": ("['Waiting for (a )?license']", ["Waiting for (a )?license"]),
    "solver.lsdyna.license_acquired_patterns": ("[License acquired, 'checked out']", ["License acquired", "checked out"]),
    "matnexus.source_fetch": ("require", "require"),
    "matnexus.source_max_bytes": ("1048576", 1048576),
    "matnexus.source_max_points": ("50000", 50000),
    "matnexus.source_timeout_s": ("30.5", 30.5),
    "matnexus.source_match_rel_tol": ("1e-3", 1e-3),
}


def _env_name(key: str) -> str:
    return "MATOBSERVER__" + key.replace(".", "__").upper()


def _nested_yaml(key: str, raw: str) -> str:
    parts = key.split(".")
    lines = [("  " * i) + p + ":" for i, p in enumerate(parts[:-1])]
    lines.append(("  " * (len(parts) - 1)) + f"{parts[-1]}: {raw}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 기본값·키 수
def test_key_counts_per_section():
    """계획 P0: alignment 9 · engine 6 · api 1 · solver.lsdyna 2 · matnexus 5 = 23."""
    assert set(DEFAULTS_1_7) <= CONFIG_KEYS
    counts: dict[str, int] = {}
    for k in DEFAULTS_1_7:
        sec = "solver.lsdyna" if k.startswith("solver.lsdyna.") else k.split(".")[0]
        counts[sec] = counts.get(sec, 0) + 1
    assert counts == {"alignment": 9, "engine": 6, "api": 1, "solver.lsdyna": 2, "matnexus": 5}
    assert set(ENV_VALUES) == set(DEFAULTS_1_7)


def test_defaults_1_7():
    cfg = load_config(env={})
    for key, value in DEFAULTS_1_7.items():
        got = cfg.get(key)
        assert got == value and type(got) is type(value), key


def test_example_file_has_all_1_7_keys_with_defaults():
    data = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    for key, value in DEFAULTS_1_7.items():
        node = data
        for p in key.split("."):
            assert isinstance(node, dict) and p in node, f"{key} missing in example file"
            node = node[p]
        assert node == value, key
    assert load_config(EXAMPLE, env={}).to_flat_dict() == default_values()


# ---------------------------------------------------------------- 환경변수·파일 덮어쓰기
@pytest.mark.parametrize("key", sorted(ENV_VALUES))
def test_env_override(key: str):
    raw, expected = ENV_VALUES[key]
    cfg = load_config(env={_env_name(key): raw})
    assert cfg.get(key) == expected
    others = {k: v for k, v in cfg.to_flat_dict().items() if k != key}
    assert others == {k: v for k, v in default_values().items() if k != key}


@pytest.mark.parametrize("key", sorted(ENV_VALUES))
def test_file_override(tmp_path: Path, key: str):
    raw, expected = ENV_VALUES[key]
    p = tmp_path / "c.yaml"
    p.write_text(_nested_yaml(key, raw), encoding="utf-8")
    assert load_config(p, env={}).get(key) == expected


@pytest.mark.parametrize("raw", ["off", "'off'", "no", "false"])
def test_source_fetch_off_survives_yaml_bool(tmp_path: Path, raw: str):
    """deploy.md §3.5 「`matnexus.source_fetch: off`」: YAML 1.1 은 off/no/false 를 bool 로 읽는다 — 설정은 'off' 로 받는다."""
    p = tmp_path / "c.yaml"
    p.write_text(f"matnexus:\n  source_fetch: {raw}\n", encoding="utf-8")
    assert load_config(p, env={}).get("matnexus.source_fetch") == "off"
    assert load_config(env={"MATOBSERVER__MATNEXUS__SOURCE_FETCH": raw}).get("matnexus.source_fetch") == "off"


@pytest.mark.parametrize("raw", ["on", "true", "yes", "sometimes", "1", "AUTO"])
def test_source_fetch_other_values_rejected(raw: str):
    with pytest.raises(ConfigError, match="source_fetch"):
        load_config(env={"MATOBSERVER__MATNEXUS__SOURCE_FETCH": raw})


def test_bool_false_coercion_only_for_off_choice_keys():
    """'off' 로 되돌리는 것은 허용값에 off 가 있는 키뿐 — 다른 문자열 선택 키에 false 는 여전히 타입 오류."""
    with pytest.raises(ConfigError, match="output_rule"):
        load_config(env={"MATOBSERVER__ALIGNMENT__OUTPUT_RULE": "off"})
    with pytest.raises(ConfigError, match="selection_objective"):
        Config().with_overrides({"engine.selection_objective": False})
    assert Config().with_overrides({"engine.stages.plastic.two_phase.enabled": False}).get(
        "engine.stages.plastic.two_phase.enabled") is False


# ---------------------------------------------------------------- 범위 검사 (B-39)
#: (키, 범위 밖 값의 YAML 표기) — B-39 목록 그대로
OUT_OF_RANGE: list[tuple[str, str]] = [
    ("alignment.output_elastic_min_steps", "0"),
    ("alignment.output_elastic_min_steps", "1001"),
    ("alignment.output_elastic_min_steps", "-5"),
    ("alignment.output_elastic_min_steps", "12.0"),  # 정수
    ("alignment.max_slope_knee_tol", "0.09"),
    ("alignment.max_slope_knee_tol", "0.51"),
    ("alignment.max_slope_knee_tol", ".nan"),
    ("alignment.max_slope_search_shrink", "0"),
    ("alignment.max_slope_search_shrink", "1"),
    ("alignment.max_slope_search_shrink", "1.5"),
    ("alignment.max_slope_search_shrink", "-0.5"),
    ("alignment.max_slope_search_max_iter", "-1"),
    ("alignment.max_slope_search_max_iter", "2.5"),
    ("alignment.noise_ratio_max", "0.99"),
    ("alignment.noise_ratio_max", "0"),
    ("alignment.noise_ratio_max", ".nan"),
    ("alignment.noise_block_points", "1"),
    ("alignment.noise_block_points", "0"),
    ("alignment.noise_min_blocks", "1"),
    ("alignment.output_max_steps", "0"),
    ("alignment.output_max_steps", "-100"),
    ("alignment.output_rule", "auto"),
    ("engine.stages.plastic.two_phase.first_fraction", "0.09"),
    ("engine.stages.plastic.two_phase.first_fraction", "0.91"),
    ("engine.stages.plastic.two_phase.first_fraction", "1"),
    ("engine.stages.plastic.two_phase.min_plastic_slots", "1"),
    ("engine.stages.plastic.two_phase.min_plastic_slots", "0"),
    ("engine.stages.joint.min_iterations", "-1"),
    ("engine.abort_consecutive_failures", "-1"),
    ("engine.abort_consecutive_failures", "5.0"),  # 정수, 0 = 끔
    ("engine.abort_consecutive_failures", "true"),
    ("engine.selection_objective", "j"),
    ("engine.selection_objective", "residual"),
    ("matnexus.source_fetch", "always"),
    ("matnexus.source_max_bytes", "0"),
    ("matnexus.source_max_bytes", "-1"),
    ("matnexus.source_max_points", "0"),
    ("matnexus.source_timeout_s", "0"),
    ("matnexus.source_timeout_s", "-1.5"),
    ("matnexus.source_match_rel_tol", "0"),
    ("matnexus.source_match_rel_tol", "-1e-6"),
    ("matnexus.source_match_rel_tol", "1.1e-3"),
    ("matnexus.source_match_rel_tol", "0.5"),
    ("solver.lsdyna.license_wait_patterns", "['(unclosed']"),
    ("solver.lsdyna.license_wait_patterns", "[1, 2]"),
    ("solver.lsdyna.license_acquired_patterns", "'License acquired'"),  # 목록이어야 함
    ("solver.lsdyna.license_acquired_patterns", "['[bad']"),
]


@pytest.mark.parametrize("key,raw", OUT_OF_RANGE, ids=[f"{k}={v}" for k, v in OUT_OF_RANGE])
def test_out_of_range_is_config_load_error(tmp_path: Path, key: str, raw: str):
    p = tmp_path / "c.yaml"
    p.write_text(_nested_yaml(key, raw), encoding="utf-8")
    leaf = key.rsplit(".", 1)[1]
    with pytest.raises(ConfigError, match=leaf):
        load_config(p, env={})
    with pytest.raises(ConfigError, match=leaf):
        load_config(env={_env_name(key): raw})
    value = safe_load_yaml(raw)  # 설정 로더와 같은 해석(`-1e-6` 등 과학 표기를 실수로)
    with pytest.raises(ConfigError, match=leaf):
        Config().with_overrides({key: value})


#: 경계·1.6 재현 값(포함 경계는 통과)
IN_RANGE: list[tuple[str, object]] = [
    ("alignment.output_elastic_min_steps", 1),
    ("alignment.output_elastic_min_steps", 1000),
    ("alignment.max_slope_knee_tol", 0.1),
    ("alignment.max_slope_knee_tol", 0.5),
    ("alignment.max_slope_search_shrink", 1e-6),
    ("alignment.max_slope_search_shrink", 0.999),
    ("alignment.max_slope_search_max_iter", 0),
    ("alignment.noise_ratio_max", 1),
    ("alignment.noise_ratio_max", 1.0e9),
    ("alignment.noise_block_points", 2),
    ("alignment.noise_min_blocks", 2),
    ("alignment.output_max_steps", None),
    ("alignment.output_max_steps", 1),
    ("engine.stages.plastic.two_phase.first_fraction", 0.1),
    ("engine.stages.plastic.two_phase.first_fraction", 0.9),
    ("engine.stages.plastic.two_phase.min_plastic_slots", 2),
    ("engine.stages.joint.min_iterations", 0),
    ("engine.abort_consecutive_failures", 0),
    ("matnexus.source_match_rel_tol", 1e-3),
    ("matnexus.source_match_rel_tol", 1e-12),
    ("matnexus.source_timeout_s", 0.5),
    ("matnexus.source_max_bytes", 1),
    ("matnexus.source_max_points", 1),
]


@pytest.mark.parametrize("key,value", IN_RANGE, ids=[f"{k}={v}" for k, v in IN_RANGE])
def test_boundary_values_accepted(key: str, value: object):
    assert Config().with_overrides({key: value}).get(key) == value


def test_1_6_reproduction_settings_load(tmp_path: Path):
    """deploy.md §3.5: 1.6 결과 재현 8개 중 설정 파일 7개(+ 데이터 경로 source_fetch: off)가 그대로 로드된다."""
    p = tmp_path / "c.yaml"
    p.write_text(
        "alignment:\n  output_rule: grid_min\n  max_slope_search_max_iter: 0\n  noise_ratio_max: 1.0e9\n"
        "engine:\n  selection_objective: j_plus_reg\n  abort_consecutive_failures: 0\n"
        "  stages:\n    joint:\n      min_iterations: 0\n    plastic:\n      two_phase:\n        enabled: false\n"
        "matnexus:\n  source_fetch: off\n", encoding="utf-8")
    cfg = load_config(p, env={})
    assert (cfg.alignment.output_rule, cfg.alignment.max_slope_search_max_iter, cfg.alignment.noise_ratio_max) == (
        "grid_min", 0, 1.0e9)
    assert (cfg.engine.selection_objective, cfg.engine.abort_consecutive_failures,
            cfg.engine.stages.joint.min_iterations, cfg.engine.stages.plastic.two_phase.enabled) == (
        "j_plus_reg", 0, 0, False)
    assert cfg.engine.stages.plastic.optimizer == "lsq"  # 같은 섹션의 기존 키는 기본값 그대로
    assert cfg.matnexus.source_fetch == "off"


# ---------------------------------------------------------------- config_hash 포함 여부
def _hash(cfg: Config) -> str:
    from matobserver.engine.finalize import config_hash

    return config_hash(cfg)


@pytest.mark.parametrize("key", sorted(k for k in DEFAULTS_1_7 if k.startswith(("alignment.", "engine."))))
def test_new_alignment_engine_keys_are_in_config_hash(key: str):
    base = Config()
    changed = base.with_overrides({key: ENV_VALUES[key][1]})
    assert _hash(changed) != _hash(base), key


@pytest.mark.parametrize("key", sorted(k for k in DEFAULTS_1_7 if not k.startswith(("alignment.", "engine."))))
def test_api_lsdyna_matnexus_keys_are_outside_config_hash(key: str):
    base = Config()
    changed = base.with_overrides({key: ENV_VALUES[key][1]})
    assert changed.get(key) != base.get(key)
    assert _hash(changed) == _hash(base), key


def test_all_matnexus_keys_outside_config_hash():
    """B-39: `matnexus.*`는 `config_hash` 밖(`source_fetch` 적용값은 해석된 요청 → `request_hash`)."""
    base = Config()
    over = {"matnexus.base_url": "http://mnx.invalid", "matnexus.timeout_s": 5.0, "matnexus.curve_max_points": 1200,
            "matnexus.source_fetch": "off", "matnexus.source_max_points": 7}
    assert _hash(base.with_overrides(over)) == _hash(base)
