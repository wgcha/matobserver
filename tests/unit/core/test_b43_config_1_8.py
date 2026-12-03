"""B-43 (module-boundaries.md §5.4, 1.8): 새 설정 키의 기본값·예시 파일·환경변수/파일 덮어쓰기·범위 검사·`config_hash` 포함 여부,
`matnexus.material_class_aliases` 라벨 단위 병합·정규화 중복 오류, 코드 기본값 사본 일치(1.7 독립 Verifier 권고 ③).

키 표는 module-boundaries.md §6 「(1.8)」(engine 16 = `elastic_method` + `elastic_direct.*` 15 · testspec 4 · matnexus 2),
범위는 B-43 문구, 1.7 재현 값은 deploy.md §3.6. 엔진·검증은 아직 새 키를 읽지 않는다(N-0) — 여기서는 설정 계층만 판정한다.
"""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from matobserver.core.config import (
    CONFIG_KEYS,
    MATERIAL_CLASS_ALIASES_DEFAULT,
    Config,
    default_values,
    load_config,
    normalize_material_label,
    safe_load_yaml,
)
from matobserver.core.errors import ConfigError

REPO = Path(__file__).resolve().parents[3]
EXAMPLE = REPO / "config" / "matobserver.example.yaml"

#: api.md §4.5.1 기본 별칭 표(재료군 라벨 → 재료 종류)
ALIASES_DOC: dict[str, str] = {
    **{lbl: "metal" for lbl in ("metal", "metals", "금속", "steel", "alloy", "합금")},
    **{lbl: "polymer" for lbl in ("polymer", "polymers", "plastic", "plastics", "고분자", "플라스틱")},
    **{lbl: "elastomer" for lbl in ("rubber", "elastomer", "고무", "엘라스토머")},
}

#: module-boundaries.md §6 「(1.8)」 키와 기본값(괄호 값), deploy.md §3.6 표
DEFAULTS_1_8: dict[str, object] = {
    # engine (testspec.md §8.9)
    "engine.elastic_method": "direct",
    "engine.elastic_direct.joint": "off",
    "engine.elastic_direct.joint_e_bound_rel": 0.02,
    "engine.elastic_direct.on_failure": "femu",
    "engine.elastic_direct.min_points": 5,
    "engine.elastic_direct.se_rel_warn": 0.0125,
    "engine.elastic_direct.halves_tol": 0.15,
    "engine.elastic_direct.band_stress_floor": 0.1,
    "engine.elastic_direct.prop_limit_dev": 0.01,
    "engine.elastic_direct.prop_limit_window": [0.1, 0.8],
    "engine.elastic_direct.prop_limit_iterations": 2,
    "engine.elastic_direct.iso_strain_window": [0.0005, 0.0025],
    "engine.elastic_direct.stress_band": [0.1, 0.4],
    "engine.elastic_direct.friction_beta_coeff": 0.7,
    "engine.elastic_direct.friction_warn_beta": 0.005,
    "engine.elastic_direct.friction_update_tol": 0.003,  # (K1)
    # testspec (testspec.md §8.9.6·§13.5)
    "testspec.bending.elastic_window": "prop_limit",
    "testspec.compression.elastic_window": "max_slope_band",
    "testspec.compression.friction_default": "fixed",  # (μ 입력 기본)
    "testspec.compression.mu_recommended": {"polymer": 0.05, "metal": 0.3, "elastomer": 0.4},
    # matnexus (api.md §4.5.1·§4.5.3)
    "matnexus.elastic_reference_fetch": True,
    "matnexus.material_class_aliases": ALIASES_DOC,
}

#: 각 키의 유효한 기본값 아닌 값(환경변수 문자열 — YAML 스칼라/플로 문법, 기대 값)
ENV_VALUES: dict[str, tuple[str, object]] = {
    "engine.elastic_method": ("femu", "femu"),
    "engine.elastic_direct.joint": ("on", "on"),  # YAML 1.1 bool True → "on"
    "engine.elastic_direct.joint_e_bound_rel": ("0.05", 0.05),
    "engine.elastic_direct.on_failure": ("error", "error"),
    "engine.elastic_direct.min_points": ("8", 8),
    "engine.elastic_direct.se_rel_warn": ("0.02", 0.02),
    "engine.elastic_direct.halves_tol": ("0.2", 0.2),
    "engine.elastic_direct.band_stress_floor": ("0.2", 0.2),
    "engine.elastic_direct.prop_limit_dev": ("0.02", 0.02),
    "engine.elastic_direct.prop_limit_window": ("[0.2, 0.7]", [0.2, 0.7]),
    "engine.elastic_direct.prop_limit_iterations": ("3", 3),
    "engine.elastic_direct.iso_strain_window": ("[0.001, 0.003]", [0.001, 0.003]),
    "engine.elastic_direct.stress_band": ("[0.2, 0.5]", [0.2, 0.5]),
    "engine.elastic_direct.friction_beta_coeff": ("0.6", 0.6),
    "engine.elastic_direct.friction_warn_beta": ("0.01", 0.01),
    "engine.elastic_direct.friction_update_tol": ("0.005", 0.005),
    "testspec.bending.elastic_window": ("iso_chord", "iso_chord"),
    "testspec.compression.elastic_window": ("stress_band", "stress_band"),
    "testspec.compression.friction_default": ("identify", "identify"),
    # 사전 값 키는 기본값 위에 병합된다
    "testspec.compression.mu_recommended": ("{metal: 0.25}", {"polymer": 0.05, "metal": 0.25, "elastomer": 0.4}),
    "matnexus.elastic_reference_fetch": ("false", False),
    "matnexus.material_class_aliases": ("{PC: polymer}", {**ALIASES_DOC, "pc": "polymer"}),
}


def _env_name(key: str) -> str:
    return "MATOBSERVER__" + key.replace(".", "__").upper()


def _nested_yaml(key: str, raw: str) -> str:
    parts = key.split(".")
    lines = [("  " * i) + p + ":" for i, p in enumerate(parts[:-1])]
    lines.append(("  " * (len(parts) - 1)) + f"{parts[-1]}: {raw}")
    return "\n".join(lines) + "\n"


def _same(a: object, b: object) -> bool:
    """값이 같고 bool/수 구분도 같다(True == 1 같은 우연한 일치를 거른다). int·float 끼리는 수로 비교."""
    num = (int, float)
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, num) and isinstance(b, num):
        return a == b
    return type(a) is type(b) and a == b


# ---------------------------------------------------------------- 기본값·키 수
def test_key_counts_per_section():
    """계획 N-0: engine.elastic_method 1 + engine.elastic_direct.* 15(K1 friction_update_tol 포함) + testspec 4
    (elastic_window 2 + μ 입력 기본 friction_default·mu_recommended) + matnexus 2(elastic_reference_fetch·material_class_aliases)."""
    assert set(DEFAULTS_1_8) <= CONFIG_KEYS
    assert set(ENV_VALUES) == set(DEFAULTS_1_8)
    assert sum(k.startswith("engine.elastic_direct.") for k in DEFAULTS_1_8) == 15
    assert {k for k in CONFIG_KEYS if k.startswith("engine.elastic_direct.")} == {
        k for k in DEFAULTS_1_8 if k.startswith("engine.elastic_direct.")}
    counts: dict[str, int] = {}
    for k in DEFAULTS_1_8:
        sec = k.split(".")[0]
        counts[sec] = counts.get(sec, 0) + 1
    assert counts == {"engine": 16, "testspec": 4, "matnexus": 2}


def test_defaults_1_8():
    cfg = load_config(env={})
    for key, value in DEFAULTS_1_8.items():
        assert _same(cfg.get(key), value), key
    assert cfg.engine.elastic_direct.joint == "off" and cfg.engine.elastic_method == "direct"
    assert cfg.testspec.compression.mu_recommended == {"polymer": 0.05, "metal": 0.3, "elastomer": 0.4}


def test_default_alias_table_is_api_4_5_1():
    assert MATERIAL_CLASS_ALIASES_DEFAULT == ALIASES_DOC
    assert all(normalize_material_label(k) == k for k in MATERIAL_CLASS_ALIASES_DEFAULT)
    assert set(MATERIAL_CLASS_ALIASES_DEFAULT.values()) == {"polymer", "metal", "elastomer"}


def test_example_file_has_all_1_8_keys_with_defaults():
    data = yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))
    for key, value in DEFAULTS_1_8.items():
        node = data
        for p in key.split("."):
            assert isinstance(node, dict) and p in node, f"{key} missing in example file"
            node = node[p]
        assert _same(node, value), key
    assert load_config(EXAMPLE, env={}).to_flat_dict() == default_values()


# ---------------------------------------------------------------- 환경변수·파일 덮어쓰기
@pytest.mark.parametrize("key", sorted(ENV_VALUES))
def test_env_override(key: str):
    raw, expected = ENV_VALUES[key]
    cfg = load_config(env={_env_name(key): raw})
    assert _same(cfg.get(key), expected), key
    others = {k: v for k, v in cfg.to_flat_dict().items() if k != key}
    assert others == {k: v for k, v in default_values().items() if k != key}


@pytest.mark.parametrize("key", sorted(ENV_VALUES))
def test_file_override(tmp_path: Path, key: str):
    raw, expected = ENV_VALUES[key]
    p = tmp_path / "c.yaml"
    p.write_text(_nested_yaml(key, raw), encoding="utf-8")
    assert _same(load_config(p, env={}).get(key), expected), key


@pytest.mark.parametrize("raw,expected", [("on", "on"), ("off", "off"), ("'on'", "on"), ("'off'", "off"),
                                          ("true", "on"), ("false", "off"), ("yes", "on"), ("no", "off")])
def test_joint_on_off_survive_yaml_bool(tmp_path: Path, raw: str, expected: str):
    """deploy.md §3.6 `engine.elastic_direct.joint`(`off`·`on`): YAML 1.1 은 on/off 를 bool 로 읽는다 — 설정은 문자열로 받는다."""
    p = tmp_path / "c.yaml"
    p.write_text(f"engine:\n  elastic_direct:\n    joint: {raw}\n", encoding="utf-8")
    assert load_config(p, env={}).get("engine.elastic_direct.joint") == expected
    assert load_config(env={"MATOBSERVER__ENGINE__ELASTIC_DIRECT__JOINT": raw}).get("engine.elastic_direct.joint") == expected
    assert Config().with_overrides({"engine.elastic_direct.joint": safe_load_yaml(raw)}).get(
        "engine.elastic_direct.joint") == expected


def test_bool_true_coercion_only_for_on_choice_keys():
    """'on' 으로 되돌리는 것은 허용값에 on 이 있는 키뿐 — 1.7 `matnexus.source_fetch: on` 은 여전히 오류(1.7 B-39)."""
    with pytest.raises(ConfigError, match="source_fetch"):
        load_config(env={"MATOBSERVER__MATNEXUS__SOURCE_FETCH": "on"})
    with pytest.raises(ConfigError, match="on_failure"):
        Config().with_overrides({"engine.elastic_direct.on_failure": True})
    with pytest.raises(ConfigError, match="elastic_method"):
        Config().with_overrides({"engine.elastic_method": False})


# ---------------------------------------------------------------- 범위 검사 (B-43)
#: (키, 범위 밖 값의 YAML 표기) — B-43 목록 그대로
OUT_OF_RANGE: list[tuple[str, str]] = [
    ("engine.elastic_method", "auto"),
    ("engine.elastic_method", "FEMU"),
    ("engine.elastic_method", "true"),
    ("engine.elastic_direct.joint", "auto"),
    ("engine.elastic_direct.joint", "1"),
    ("engine.elastic_direct.on_failure", "fail"),
    ("engine.elastic_direct.on_failure", "off"),
    ("engine.elastic_direct.joint_e_bound_rel", "0"),
    ("engine.elastic_direct.joint_e_bound_rel", "-0.02"),
    ("engine.elastic_direct.joint_e_bound_rel", "0.51"),
    ("engine.elastic_direct.joint_e_bound_rel", ".nan"),
    ("engine.elastic_direct.min_points", "2"),
    ("engine.elastic_direct.min_points", "0"),
    ("engine.elastic_direct.min_points", "5.0"),  # 정수
    ("engine.elastic_direct.min_points", "true"),
    ("engine.elastic_direct.se_rel_warn", "0"),
    ("engine.elastic_direct.se_rel_warn", "-0.01"),
    ("engine.elastic_direct.se_rel_warn", ".nan"),
    ("engine.elastic_direct.halves_tol", "0"),
    ("engine.elastic_direct.halves_tol", "-0.15"),
    ("engine.elastic_direct.prop_limit_dev", "0"),
    ("engine.elastic_direct.prop_limit_dev", "-0.01"),
    ("engine.elastic_direct.band_stress_floor", "-0.1"),
    ("engine.elastic_direct.band_stress_floor", "1"),
    ("engine.elastic_direct.band_stress_floor", "1.5"),
    ("engine.elastic_direct.band_stress_floor", ".nan"),
    ("engine.elastic_direct.prop_limit_window", "[0.8, 0.1]"),
    ("engine.elastic_direct.prop_limit_window", "[0.5, 0.5]"),
    ("engine.elastic_direct.prop_limit_window", "[-0.1, 0.8]"),
    ("engine.elastic_direct.prop_limit_window", "[0.1, 1.1]"),
    ("engine.elastic_direct.prop_limit_window", "[0.1]"),
    ("engine.elastic_direct.prop_limit_window", "[0.1, 0.5, 0.8]"),
    ("engine.elastic_direct.prop_limit_window", "[.nan, 0.8]"),
    ("engine.elastic_direct.prop_limit_window", "[true, 0.8]"),
    ("engine.elastic_direct.prop_limit_window", "[a, b]"),
    ("engine.elastic_direct.prop_limit_window", "0.5"),
    ("engine.elastic_direct.stress_band", "[0.4, 0.1]"),
    ("engine.elastic_direct.stress_band", "[0.1, 1.2]"),
    ("engine.elastic_direct.stress_band", "[-0.1, 0.4]"),
    ("engine.elastic_direct.stress_band", "[0.2, 0.2]"),
    ("engine.elastic_direct.iso_strain_window", "[0.0025, 0.0005]"),
    ("engine.elastic_direct.iso_strain_window", "[0.001, 0.001]"),
    ("engine.elastic_direct.iso_strain_window", "[-0.0005, 0.0025]"),
    ("engine.elastic_direct.iso_strain_window", "[0.0005]"),
    ("engine.elastic_direct.iso_strain_window", "[0.0005, .nan]"),
    ("engine.elastic_direct.iso_strain_window", "[0.0005, .inf]"),  # config_hash 키는 유한값만(B-43 공통)
    ("engine.elastic_direct.prop_limit_iterations", "0"),
    ("engine.elastic_direct.prop_limit_iterations", "-1"),
    ("engine.elastic_direct.prop_limit_iterations", "1.5"),
    ("engine.elastic_direct.friction_beta_coeff", "-0.1"),
    ("engine.elastic_direct.friction_beta_coeff", ".nan"),
    ("engine.elastic_direct.friction_warn_beta", "-0.005"),
    ("engine.elastic_direct.friction_update_tol", "-0.003"),
    ("engine.elastic_direct.friction_update_tol", ".nan"),
    ("testspec.bending.elastic_window", "user"),  # user 는 요청 전용
    ("testspec.bending.elastic_window", "chord"),
    ("testspec.bending.elastic_window", "Prop_limit"),
    ("testspec.compression.elastic_window", "user"),
    ("testspec.compression.elastic_window", "max_slope"),
    ("testspec.compression.friction_default", "share_with"),
    ("testspec.compression.friction_default", "off"),
    ("testspec.compression.friction_default", "Fixed"),
    ("testspec.compression.mu_recommended", "{metal: -0.1}"),
    ("testspec.compression.mu_recommended", "{metal: .nan}"),
    ("testspec.compression.mu_recommended", "{metal: .inf}"),
    ("testspec.compression.mu_recommended", "{metal: true}"),
    ("testspec.compression.mu_recommended", "{metal: '0.3'}"),
    ("testspec.compression.mu_recommended", "{ceramic: 0.2}"),
    ("testspec.compression.mu_recommended", "{Metal: 0.3}"),  # 종류 이름은 정확히
    ("testspec.compression.mu_recommended", "[0.05, 0.3, 0.4]"),
    ("matnexus.material_class_aliases", "{Ceramic: ceramic}"),
    ("matnexus.material_class_aliases", "{steel: Metal}"),
    ("matnexus.material_class_aliases", "{steel: null}"),
    ("matnexus.material_class_aliases", "{Metal: polymer, ' metal': metal}"),  # 정규화 뒤 같은 라벨
    ("matnexus.material_class_aliases", "{PC: polymer, pc: polymer}"),  # 같은 종류여도 중복은 오류
    ("matnexus.material_class_aliases", "{1: metal}"),
    ("matnexus.material_class_aliases", "{'': metal}"),  # 빈 라벨
    ("matnexus.material_class_aliases", "{'   ': metal}"),  # 정규화 뒤 빈 라벨
    ("matnexus.material_class_aliases", "[metal]"),
    ("matnexus.elastic_reference_fetch", "'yes please'"),
    ("matnexus.elastic_reference_fetch", "1"),
    ("matnexus.elastic_reference_fetch", "null"),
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
    value = safe_load_yaml(raw)  # 설정 로더와 같은 해석
    with pytest.raises(ConfigError, match=leaf):
        Config().with_overrides({key: value})


#: 경계(포함 경계는 통과)·1.7 재현 값
IN_RANGE: list[tuple[str, object]] = [
    ("engine.elastic_method", "femu"),
    ("engine.elastic_direct.joint", "on"),
    ("engine.elastic_direct.on_failure", "error"),
    ("engine.elastic_direct.joint_e_bound_rel", 0.5),
    ("engine.elastic_direct.joint_e_bound_rel", 1e-9),
    ("engine.elastic_direct.min_points", 3),
    ("engine.elastic_direct.se_rel_warn", 1e-9),
    ("engine.elastic_direct.halves_tol", 1e-9),
    ("engine.elastic_direct.prop_limit_dev", 1e-9),
    ("engine.elastic_direct.band_stress_floor", 0),
    ("engine.elastic_direct.band_stress_floor", 0.999),
    ("engine.elastic_direct.prop_limit_window", [0, 1]),
    ("engine.elastic_direct.prop_limit_window", [0.0, 0.5]),
    ("engine.elastic_direct.stress_band", [0, 1]),
    ("engine.elastic_direct.iso_strain_window", [0, 0.01]),
    ("engine.elastic_direct.iso_strain_window", [0.0005, 5.0]),  # 상한 없음
    ("engine.elastic_direct.prop_limit_iterations", 1),
    ("engine.elastic_direct.friction_beta_coeff", 0),
    ("engine.elastic_direct.friction_warn_beta", 0),
    ("engine.elastic_direct.friction_update_tol", 0),
    ("testspec.compression.friction_default", "identify"),
    ("testspec.bending.elastic_window", "max_slope_band"),
    ("testspec.compression.elastic_window", "prop_limit"),
    ("matnexus.elastic_reference_fetch", False),
]


@pytest.mark.parametrize("key,value", IN_RANGE, ids=[f"{k}={v}" for k, v in IN_RANGE])
def test_boundary_values_accepted(key: str, value: object):
    assert Config().with_overrides({key: value}).get(key) == value


# ---------------------------------------------------------------- 사전 값: 권장 μ·재료군 별칭
def test_mu_recommended_merges_per_class():
    """권장 μ 표는 종류 단위로 기본값 위에 얹힌다(사전 값 키 공통 규칙). 0 은 허용(≥ 0)."""
    cfg = Config().with_overrides({"testspec.compression.mu_recommended": {"elastomer": 0.0}})
    assert cfg.get("testspec.compression.mu_recommended") == {"polymer": 0.05, "metal": 0.3, "elastomer": 0.0}
    env = {"MATOBSERVER__TESTSPEC__COMPRESSION__MU_RECOMMENDED__METAL": "0.2"}
    assert load_config(env=env).get("testspec.compression.mu_recommended") == {"polymer": 0.05, "metal": 0.2,
                                                                                "elastomer": 0.4}
    with pytest.raises(ConfigError, match="mu_recommended"):
        load_config(env={"MATOBSERVER__TESTSPEC__COMPRESSION__MU_RECOMMENDED__CERAMIC": "0.2"})


def test_material_class_aliases_label_merge_contract_example(tmp_path: Path):
    """B-43 예: 설정 `{plastic: elastomer, PC: polymer}` → `plastic`만 elastomer, `pc` 추가, 나머지 기본 라벨 그대로."""
    p = tmp_path / "c.yaml"
    p.write_text("matnexus:\n  material_class_aliases: {plastic: elastomer, PC: polymer}\n", encoding="utf-8")
    got = load_config(p, env={}).get("matnexus.material_class_aliases")
    assert got == {**ALIASES_DOC, "plastic": "elastomer", "pc": "polymer"}
    assert got["plastics"] == "polymer" and got["metal"] == "metal" and got["고무"] == "elastomer"


def test_material_class_aliases_normalized_label_overrides_default(tmp_path: Path):
    """설정 라벨을 정규화(앞뒤 공백·대소문자 무시)한 값이 기본 표 라벨과 같으면 설정 값이 우선 — 그 라벨만 바뀐다."""
    p = tmp_path / "c.yaml"
    p.write_text("matnexus:\n  material_class_aliases:\n    ' Steel ': polymer\n    Rubber: metal\n    Ceramics: metal\n",
                 encoding="utf-8")
    got = load_config(p, env={}).get("matnexus.material_class_aliases")
    assert got == {**ALIASES_DOC, "steel": "polymer", "rubber": "metal", "ceramics": "metal"}
    assert len(got) == len(ALIASES_DOC) + 1  # ' Steel '·Rubber 는 기본 라벨을 바꿨을 뿐 새 키가 아니다


def test_material_class_aliases_env_sub_key_and_overrides():
    env = {"MATOBSERVER__MATNEXUS__MATERIAL_CLASS_ALIASES__CERAMICS": "polymer"}
    assert load_config(env=env).get("matnexus.material_class_aliases") == {**ALIASES_DOC, "ceramics": "polymer"}
    # 파일 값 위에 환경변수(다른 출처)가 같은 라벨을 다시 주면 뒤 출처가 이긴다 — 중복 오류는 한 출처 안에서만
    cfg = Config().with_overrides({"matnexus.material_class_aliases": {"Foam": "elastomer"}})
    cfg2 = cfg.with_overrides({"matnexus.material_class_aliases": {"FOAM": "polymer"}})
    assert cfg.get("matnexus.material_class_aliases")["foam"] == "elastomer"
    assert cfg2.get("matnexus.material_class_aliases") == {**ALIASES_DOC, "foam": "polymer"}


def test_material_class_aliases_duplicate_message_names_both_labels(tmp_path: Path):
    p = tmp_path / "c.yaml"
    p.write_text("matnexus:\n  material_class_aliases:\n    Metal: polymer\n    ' metal': metal\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="material_class_aliases") as ei:
        load_config(p, env={})
    assert "'Metal'" in str(ei.value) and "' metal'" in str(ei.value)


def test_normalize_material_label():
    assert normalize_material_label("  Metal ") == "metal"
    assert normalize_material_label("PLASTICS") == "plastics"
    assert normalize_material_label(" 플라스틱\t") == "플라스틱"
    assert normalize_material_label("Rubber") == "rubber"


def test_material_class_aliases_duplicate_label_in_one_yaml_file(tmp_path: Path):
    """B-43 공통: 한 YAML 파일 안 같은 라벨 두 번(PyYAML 기본은 뒤 값만 남김)은 로드 오류 — 설정 파일 전체·환경변수 값에 적용."""
    p = tmp_path / "c.yaml"
    p.write_text("matnexus:\n  material_class_aliases:\n    Foam: polymer\n    Foam: metal\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="duplicate key 'Foam'"):
        load_config(p, env={})
    with pytest.raises(ConfigError, match="MATERIAL_CLASS_ALIASES"):
        load_config(env={"MATOBSERVER__MATNEXUS__MATERIAL_CLASS_ALIASES": "{Foam: polymer, Foam: metal}"})
    # 설정 파일의 다른 키·섹션도 같다(섹션이 두 번이면 앞 섹션 값이 조용히 사라지던 것)
    p.write_text("api:\n  port: 9001\nsolver:\n  lsdyna:\n    ncpu: 2\napi:\n  host: 0.0.0.0\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="duplicate key 'api'"):
        load_config(p, env={})
    # 중복이 없으면 그대로, YAML 병합 키(<<)도 그대로. 레지스트리·레시피용 기본 로더는 1.7 동작(뒤 값)
    p.write_text("base: &b {port: 9001}\napi:\n  <<: *b\n  host: 0.0.0.0\n", encoding="utf-8")
    assert safe_load_yaml(p.read_text(encoding="utf-8"), unique_keys=True)["api"] == {"port": 9001, "host": "0.0.0.0"}
    assert safe_load_yaml("a: 1\na: 2\n") == {"a": 2}


def test_material_class_aliases_empty_label_is_load_error(tmp_path: Path):
    """B-43 공통: 정규화 뒤 빈 라벨("" — 공백만 있는 라벨 포함)은 로드 오류(빈 재료군은 api.md §4.5.1 「null」)."""
    for raw in ('"": metal', '"  ": polymer', '"\t": elastomer'):
        p = tmp_path / "c.yaml"
        p.write_text(f"matnexus:\n  material_class_aliases:\n    {raw}\n", encoding="utf-8")
        with pytest.raises(ConfigError, match="empty after normalization"):
            load_config(p, env={})
    with pytest.raises(ConfigError, match="empty after normalization"):
        Config().with_overrides({"matnexus.material_class_aliases": {" ": "metal"}})


@pytest.mark.parametrize("key,raw", [
    ("alignment.noise_ratio_max", ".inf"),  # 1.7 키 — 하한(>= 1)만 있어 범위 검사를 통과하던 값
    ("engine.elastic_direct.se_rel_warn", ".inf"),  # 1.8 키
    ("objective.shortfall_penalty", ".nan"),  # 범위 없는 1.0 키
    ("testspec.compression.mu_bounds", "[0.0, .inf]"),  # 목록 안의 수
    ("objective.region_weights", "{plastic: .nan}"),  # 사전 안의 수
])
def test_config_hash_numbers_must_be_finite(tmp_path: Path, key: str, raw: str):
    """B-43 공통(12-03 정정): `config_hash`에 들어가는 수치 키는 유한값만 — inf·nan 은 1.7 키 포함 로드 오류
    (전에는 로드를 통과하고 finalize 의 해시 JSON 에서 ValueError)."""
    p = tmp_path / "c.yaml"
    p.write_text(_nested_yaml(key, raw), encoding="utf-8")
    leaf = key.rsplit(".", 1)[1]
    with pytest.raises(ConfigError, match=leaf):
        load_config(p, env={})
    with pytest.raises(ConfigError, match=leaf):
        load_config(env={_env_name(key): raw})
    with pytest.raises(ConfigError, match="finite"):
        Config().with_overrides({key: safe_load_yaml(raw)})


def test_non_hashed_numbers_keep_1_7_behaviour():
    """`config_hash` 밖 수치 키는 그대로(유한성 검사 없음 — 1.7 동작). 하위집합 사본 = engine/finalize.py 상수."""
    from matobserver.core import config as C
    from matobserver.engine import finalize as F

    assert Config().with_overrides({"solver.license_retry.max_wait_s": math.inf}).get("solver.license_retry.max_wait_s") == math.inf
    assert (C.CONFIG_HASH_PREFIXES, C.CONFIG_HASH_KEYS) == (F.CONFIG_HASH_PREFIXES, F.CONFIG_HASH_KEYS)
    cfg = load_config(EXAMPLE, env={})
    assert _hash(cfg).startswith("sha256:")  # 기본값은 모두 유한 — 해시 계산 가능


# ---------------------------------------------------------------- 1.7 재현 설정 (deploy.md §3.6)
def test_1_7_reproduction_settings_load(tmp_path: Path):
    """deploy.md §3.6 1.7 재현 키 9번 `engine.elastic_method: femu`, 10번 `testspec.compression.friction_default: identify`."""
    p = tmp_path / "c.yaml"
    p.write_text("engine:\n  elastic_method: femu\ntestspec:\n  compression:\n    friction_default: identify\n",
                 encoding="utf-8")
    cfg = load_config(p, env={})
    assert cfg.engine.elastic_method == "femu" and cfg.testspec.compression.friction_default == "identify"
    assert cfg.engine.elastic_direct.joint == "off"  # 같은 섹션의 다른 새 키는 기본값 그대로
    assert {k: v for k, v in cfg.to_flat_dict().items()
            if k not in ("engine.elastic_method", "testspec.compression.friction_default")} == {
        k: v for k, v in default_values().items() if k not in ("engine.elastic_method", "testspec.compression.friction_default")}


# ---------------------------------------------------------------- config_hash 포함 여부
def _hash(cfg: Config) -> str:
    from matobserver.engine.finalize import config_hash

    return config_hash(cfg)


@pytest.mark.parametrize("key", sorted(k for k in DEFAULTS_1_8 if k.startswith(("engine.", "testspec."))))
def test_new_engine_testspec_keys_are_in_config_hash(key: str):
    base = Config()
    changed = base.with_overrides({key: ENV_VALUES[key][1]})
    assert changed.get(key) != base.get(key)
    assert _hash(changed) != _hash(base), key


@pytest.mark.parametrize("key", sorted(k for k in DEFAULTS_1_8 if k.startswith("matnexus.")))
def test_new_matnexus_keys_are_outside_config_hash(key: str):
    """B-43: `matnexus.elastic_reference_fetch`(기록용)·`material_class_aliases`(유도된 종류·μ는 request_hash)는 밖."""
    base = Config()
    changed = base.with_overrides({key: ENV_VALUES[key][1]})
    assert changed.get(key) != base.get(key)
    assert _hash(changed) == _hash(base), key


# ---------------------------------------------------------------- 기본값 사본 일치 (B-43, 권고 ③)
class _CfgWithout:
    """`engine.abort_consecutive_failures`가 없는 설정(시험 대역) — 그 키는 KeyError, 나머지는 core 기본값."""

    def __init__(self, missing: bool) -> None:
        self._cfg = Config()
        self._missing = missing

    def get(self, key: str):
        if key == "engine.abort_consecutive_failures":
            if self._missing:
                raise KeyError(key)
            return None
        return self._cfg.get(key)


def _evaluator_streak_limit(cfg: object) -> int:
    from matobserver.engine.evaluate import Evaluator

    reg = SimpleNamespace(resolve_name=lambda t, n: n, enabled_entry=lambda t, n: None,
                          create=lambda t, n, o: object())
    ev = Evaluator(SimpleNamespace(), SimpleNamespace(config=cfg, registry=reg), "stub", {}, 1.0)
    return ev.streak.limit


def test_default_copies_match_core_config():
    """설정 없는 호출·시험 대역용으로 코드에 둔 기본값 사본이 `core/config.py` 기본값과 같다(한 시험이 사본 전부를 대조).

    사본: `engine/alignment.py` `DEFAULTS`(키마다), `matnexus/source.py` `SourceOptions`(`matnexus.source_*` 4개),
    `engine/evaluate.py` 연속 실패 n_f 대체값(`engine.abort_consecutive_failures`), `engine/elastic_direct.py` `DEFAULTS`(키마다),
    `core/types.py` `ElasticInput.friction_beta_coeff` 기본값. 사본 파일은 읽기만 한다 — 다르면 이 시험이 실패한다.
    """
    from matobserver.core.types import ElasticInput
    from matobserver.engine import alignment as AL
    from matobserver.engine import elastic_direct as ED
    from matobserver.matnexus.source import SourceOptions

    cfg = Config()
    bad: list[str] = []

    def cmp(where: str, key: str, copy_value: object) -> None:
        if key not in CONFIG_KEYS:
            bad.append(f"{where}: {key} is not a config key")
        elif not _same(copy_value, cfg.get(key)):
            bad.append(f"{where}: {key} copy={copy_value!r} core={cfg.get(key)!r}")

    for key, value in AL.DEFAULTS.items():
        cmp("engine/alignment.py DEFAULTS", key, value)
    for key, value in ED.DEFAULTS.items():
        cmp("engine/elastic_direct.py DEFAULTS", key, value)
    source_map = {"max_bytes": "matnexus.source_max_bytes", "max_points": "matnexus.source_max_points",
                  "timeout_s": "matnexus.source_timeout_s", "rel_tol": "matnexus.source_match_rel_tol"}
    so = SourceOptions()
    if {f.name for f in dataclasses.fields(SourceOptions)} != set(source_map):
        bad.append(f"matnexus/source.py SourceOptions fields changed: {[f.name for f in dataclasses.fields(SourceOptions)]}")
    for name, key in source_map.items():
        cmp("matnexus/source.py SourceOptions", key, getattr(so, name, None))
    for missing in (True, False):  # 키가 없는 설정(KeyError) · 값이 null 인 설정 — 둘 다 대체값
        cmp(f"engine/evaluate.py n_f fallback ({'KeyError' if missing else 'None'})", "engine.abort_consecutive_failures",
            _evaluator_streak_limit(_CfgWithout(missing)))
    beta = {f.name: f.default for f in dataclasses.fields(ElasticInput)}["friction_beta_coeff"]
    cmp("core/types.py ElasticInput.friction_beta_coeff", "engine.elastic_direct.friction_beta_coeff", beta)

    assert not bad, "기본값 사본이 core/config.py 와 다르다:\n" + "\n".join(bad)
    assert AL.DEFAULTS and ED.DEFAULTS
    assert math.isclose(cfg.get("engine.elastic_direct.friction_beta_coeff"), 0.7)
