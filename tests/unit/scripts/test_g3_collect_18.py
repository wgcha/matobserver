"""(1.8) G3 수집 도구 G3-17(direct joint 게이트 — 결과 JSON 두 실행 비교)·G3-18(압축 마찰 보정식 대조 격자).

새 보고서 절(`elastic_joint_gate`·`elastic_friction`)은 1.7 까지의 구조를 그대로 따른다: 허용 목록(`FIELD_RULES`·`KEY_RULES`)으로
수·불리언·고정 어휘만 싣고, 쓰기 전에 규칙표 검사와 독립 잔류 검사(`find_leaks`, 종료 코드 3)를 한다. 결과 JSON 은 사내 잡의
산출물이라 경로·호스트·사내 낱말이 들 수 있다 — 그 문자열은 보고서·화면 어디에도 나오지 않아야 한다(누출 시험).
"""

from __future__ import annotations

import importlib.util
import json
import math
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "g3_collect.py"


def _load():
    if "g3_collect" not in sys.modules:
        spec = importlib.util.spec_from_file_location("g3_collect", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["g3_collect"] = mod
        spec.loader.exec_module(mod)
    return sys.modules["g3_collect"]


g = _load()

ENV = {"USERNAME": "kimcs", "COMPUTERNAME": "PC-HONG", "USERDOMAIN": "ACMECORP", "USERPROFILE": r"C:\Users\kimcs",
       "LSTC_LICENSE_SERVER": "31010@licsrv01", "PATH": r"C:\notsecret\bin"}
#: 결과 JSON 에 섞는 민감 문자열 — 보고서·화면 어디에도 나오면 안 된다
SECRETS = ("acme", "zetaplant", "licsrv01", "cpu-12", "kimcs", "hanbit", "10.24.133.7", "secret123", "/home/",
           "\\\\", "c:\\", "d:/", "ghp_", "cal_0", "art_", "body_zeta")
K_SW, E0_SW, N_SW = g.G3_14_SWIFT


def _swift(ep: float) -> float:
    return K_SW * (E0_SW + ep) ** N_SW


def _modulus(E_d: float, *, joint_on: bool, E_joint: float | None = None, source: str | None = None,
             reason: str | None = None) -> dict:
    E_fin = E_joint if (joint_on and E_joint is not None) else E_d
    return {"test_keys": ["t1"], "used_source": source or ("direct_joint" if joint_on else "direct"), "value_final": E_fin,
            "direct": {"value": E_d, "window_rule": "max_slope_band",
                       "per_test": [{"test_key": "t1", "E": E_d, "se_rel": 0.004,
                                     "runs": [{"run_id": "r1", "halves_ratio": 1.02}, {"run_id": "r2", "halves_ratio": 0.97}]}]},
            "joint": {"enabled": joint_on, "reason": reason or ("config_on" if joint_on else "config_off"),
                      "bound": [E_d * 0.98, E_d * 1.02] if joint_on else None,
                      "E_final": E_joint if joint_on else None,
                      "rel_change": (E_joint / E_d - 1) if joint_on and E_joint else None}}


def _result(moduli: dict, *, table_err: float = 0.01, evaluations: int = 70, J: float = 0.012, method: str = "direct",
            slot: str = "body") -> dict:
    eps = (0.0, 0.01, 0.05, 0.1, 0.2, 0.4)
    table = [{"plastic_strain": e, "true_stress": _swift(e) * (1 + (table_err if e == 0.05 else 0.0))} for e in eps]
    table[-1]["true_stress"] *= 1.5  # 유효 범위(0.2) 밖 행 — 오차에 들어가지 않는다
    return {"schema_version": "1.8", "job_id": "cal_01", "status": "succeeded",
            "slots": [{"slot": slot, "card_blocks": {"elastic": {"youngs_modulus": 7e10}, "table": table},
                       "valid_range": {"max_plastic_strain": 0.2}}],
            "metadata": {"elastic": {"method": method, "slot": slot, "moduli": moduli},
                         "residuals": {"J": J}, "termination": {"evaluations": evaluations}},
            "artifacts": []}


def _write(path: Path, obj) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


def _four(tmp_path: Path, *, g_cmp: float = 0.002, g_flex: float = -0.001) -> list[Path]:
    """압축·굽힘 구성마다 1.8 기본(joint 끔)과 joint 켬 결과."""
    E = g.G3_14_E
    out = []
    for kind, gg in (("compressive", g_cmp), ("flexural", g_flex)):
        Ed = E * 1.001
        out.append(_write(tmp_path / f"{kind}_off.json", _result({kind: _modulus(Ed, joint_on=False)}, evaluations=67)))
        out.append(_write(tmp_path / f"{kind}_on.json",
                          _result({kind: _modulus(Ed, joint_on=True, E_joint=Ed * (1 + gg))}, evaluations=104, J=0.011)))
    return out


# ================================================================ G3-17 표
def test_joint_gate_pairs_default_and_joint_on_runs_by_result_content(tmp_path):
    files = _four(tmp_path)
    gate = g.joint_gate(list(reversed(files)))  # 순서·파일 이름이 아니라 결과의 joint 기록으로 짝짓는다
    assert gate["files"] == {"given": 4, "noisy_given": 0, "rejected": {}, "unpaired": 0}
    c, f = gate["kinds"]["compressive"], gate["kinds"]["flexural"]
    assert c["g0"] == pytest.approx(0.002) and c["g0_signed"] == pytest.approx(0.002) and c["direct_above_fe"] is False
    assert f["g0"] == pytest.approx(0.001) and f["direct_above_fe"] is True and not c["exceeds"] and not f["exceeds"]
    assert gate["complete"] is True and gate["recommend_joint_on"] is False
    off, on = c["off"], c["on"]
    assert (off["method"], off["used_source"], off["joint_enabled"], off["joint_reason"]) == ("direct", "direct", False,
                                                                                            "config_off")
    assert (on["used_source"], on["joint_enabled"], on["joint_reason"]) == ("direct_joint", True, "config_on")
    assert off["E_rel_error"] == pytest.approx(0.001) and on["E_rel_error"] == pytest.approx(1.001 * 1.002 - 1)
    assert off["table_max_rel_error"] == pytest.approx(0.01) and off["evaluations"] == 67 and on["J"] == 0.011
    assert off["se_rel_max"] == 0.004 and (off["halves_ratio_min"], off["halves_ratio_max"]) == (0.97, 1.02)
    assert c["noisy"] == {"n": 0, "g_median": None, "g_max": None, "n_over_limit": 0}
    assert "tensile" not in gate["kinds"]


@pytest.mark.parametrize("g_cmp, g_flex, drop, status, recommend", [
    (0.002, -0.004, None, "pass", False),
    (0.0051, 0.001, None, "fail", True),           # 압축 하나라도 넘으면 joint on 권고
    (0.001, -0.009, None, "fail", True),           # 굽힘(부호 무관)
    (0.002, 0.001, "flexural", "info", None),      # 굽힘 구성이 없으면 판정 불가
    (0.009, 0.001, "flexural", "fail", True),      # 한 구성만 있어도 넘으면 권고
])
def test_g3_17_judgement(tmp_path, g_cmp, g_flex, drop, status, recommend):
    files = [p for p in _four(tmp_path, g_cmp=g_cmp, g_flex=g_flex) if not (drop and p.name.startswith(drop))]
    rep = {"lsdyna": {"available": True}, "cases": {}, "elastic_joint_gate": g.joint_gate(files)}
    assert rep["elastic_joint_gate"]["recommend_joint_on"] is recommend
    item = {i["id"]: i for i in g.judge_report(rep)}["G3-17"]
    assert item["status"] == status and g.closed_text(item["detail"]) and g.closed_text(item["title"])
    assert ("recommend engine.elastic_direct.joint on" in item["detail"]) == (status == "fail")


def test_g3_17_noisy_seeds_are_recorded_not_judged(tmp_path):
    files = _four(tmp_path)
    Ed = g.G3_14_E
    noisy = [_write(tmp_path / f"n{i}.json", _result({"flexural": _modulus(Ed, joint_on=True, E_joint=Ed * (1 + gg))}))
             for i, gg in enumerate((0.001, -0.008, 0.003))]
    noisy.append(_write(tmp_path / "n_off.json", _result({"flexural": _modulus(Ed, joint_on=False)})))  # joint 끔 → 안 씀
    gate = g.joint_gate(files, noisy)
    n = gate["kinds"]["flexural"]["noisy"]
    assert n["n"] == 3 and n["g_median"] == pytest.approx(0.003) and n["g_max"] == pytest.approx(0.008)
    assert n["n_over_limit"] == 1 and gate["files"]["unpaired"] == 1 and gate["recommend_joint_on"] is False


def test_g3_17_without_lsdyna_is_still_judged():
    """G3-17 은 결과 파일만 읽으므로 LS-DYNA 가 없는 PC 에서도 판정한다(1.7 항목은 G3-0 만)."""
    rep = {"lsdyna": {"available": False, "reason": "solver.lsdyna.script is not configured"},
           "elastic_joint_gate": {"kinds": {}, "files": {"given": 0, "rejected": {}, "unpaired": 0}}}
    assert [(i["id"], i["status"]) for i in g.judge_report(rep)] == [("G3-0", "info"), ("G3-17", "info")]


def test_judgement_has_no_1_8_items_without_their_sections():
    """1.7 보고서 모양(새 절 없음)에는 G3-17·G3-18 항목이 없다 — 1.7 판정 목록 불변."""
    rep = {"lsdyna": {"available": True}, "config": {}, "cases": {}, "disk": {}}
    assert not {"G3-17", "G3-18"} & {i["id"] for i in g.judge_report(rep)}


# ================================================================ G3-17 누출 시험: 결과 파일의 문자열은 하나도 싣지 않는다
def _poisoned_result(kind: str, joint_on: bool) -> dict:
    """사내 잡 결과에 섞일 수 있는 문자열(경로·호스트·IP·토큰·사내 낱말)을 모든 문자열 자리와 수 자리에 넣는다."""
    Ed = g.G3_14_E
    res = _result({kind: _modulus(Ed, joint_on=joint_on, E_joint=Ed * 1.003)}, slot="body_zeta")
    res["job_id"] = "cal_0ACME_zetaplant"
    res["artifacts"] = [{"artifact_id": "art_1", "path": r"D:\acme\zetaplant\run_kc\card.k", "kind": "card_lsdyna"},
                        {"path": "/home/kimcs/acme/result.json"}]
    md = res["metadata"]
    md["warnings"] = [{"code": "ACME_SECRET", "message": "host cpu-12.rnd.acmecorp.local 10.24.133.7 licsrv01:31010"}]
    md["traceability"] = {"matnexus": {"base_url": "https://mnx.acme.local:8443/api", "token": "ghp_0123456789abcdef0123"}}
    md["tests"] = [{"test_key": "t1_hanbit", "friction": {"family": "zetaplant polymer"}}]
    el = md["elastic"]
    el["primary_kind"] = "acme_kind"
    el["moduli"]["acme_corp"] = {"value_final": 1.0, "used_source": "secret123"}  # 고정 목록 밖 종류 키
    mk = el["moduli"][kind]
    mk["test_keys"] = [r"\\fileserver01\acme\t1"]
    mk["direct"]["window_rule"] = "D:/acme/rule"
    mk["direct"]["per_test"][0]["se_rel"] = "0.004 on cpu-12"  # 수 자리의 문자열 → null
    mk["direct"]["per_test"][0]["conversion"] = {"nu_source": "C:\\Users\\kimcs\\nu.txt"}
    mk["matnexus_adopted"] = {"runs": [{"result_id": "zetaplant-7", "method": "acme regression"}]}
    if not joint_on:
        mk["used_source"] = "licsrv01.acme.local"  # 열거 밖 값 → other
    return res


def test_g3_17_result_strings_never_reach_the_report(tmp_path):
    files = [_write(tmp_path / "acme_zetaplant" / f"{k}_{r}_kimcs.json", _poisoned_result(k, r == "on"))
             for k in ("compressive", "flexural") for r in ("off", "on")]
    raw = {"schema": g.REPORT_SCHEMA, "lsdyna": {"available": False, "reason": "not available"}, "cases": {},
           "elastic_joint_gate": g.joint_gate(files)}
    gate = raw["elastic_joint_gate"]
    assert set(gate["kinds"]) == {"compressive", "flexural"}  # 고정 목록 밖 종류 키(acme_corp)는 싣지 않는다
    off = gate["kinds"]["compressive"]["off"]
    assert off["used_source"] == "other" and off["se_rel_max"] is None and gate["kinds"]["compressive"]["g0"] == pytest.approx(0.003)
    raw["judgement"] = g.judge_report(raw)
    m = g.default_masker(env=ENV, extra_values=[str(f) for f in files])
    text, leaks = g.finalize(raw, m)
    assert leaks == [], leaks
    low = text.lower()
    for bad in SECRETS:
        assert bad not in low, bad
    out = json.loads(text)
    assert g.validate_report(out) == [] and out["judgement"][-1] == {"id": "G3-M", "title": "report masking check",
                                                                    "status": "pass", "detail": "clean"}


def test_cli_g3_17_without_lsdyna_writes_a_closed_report_and_prints_no_paths(tmp_path, capsys, monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MATOBSERVER_CONFIG", raising=False)
    cfg = tmp_path / "empty.yaml"
    cfg.write_text("{}\n", encoding="utf-8")
    d = tmp_path / "acme_zetaplant" / "kimcs results"
    files = [_write(d / f"{k}_{r}.json", _poisoned_result(k, r == "on")) for k in ("compressive", "flexural")
             for r in ("off", "on")]
    bad = _write(d / "broken_acme.json", {"not": "a result", "path": r"D:\acme\x"})
    root = tmp_path / "g3"
    argv = ["--config", str(cfg), "--out", str(root / "r.json")]
    for f in (*files, bad):
        argv += ["--joint-result", str(f)]
    argv += ["--joint-noisy", str(d / "missing_acme.json")]
    rc = g.main(argv, out_root=root)
    printed = capsys.readouterr().out
    assert rc == 0, printed
    text = (root / "r.json").read_text(encoding="utf-8")
    rep = json.loads(text)
    for bad_word in (*SECRETS, "kimcs results", "broken_acme", "missing_acme"):
        assert bad_word not in text.lower() and bad_word not in printed.lower(), bad_word
    assert str(tmp_path) not in printed and str(tmp_path) not in text
    gate = rep["elastic_joint_gate"]
    assert gate["files"] == {"given": 5, "noisy_given": 1, "rejected": {"not_a_result": 1, "missing": 1}, "unpaired": 0}
    assert [i["id"] for i in rep["judgement"]] == ["G3-0", "G3-17", "G3-M"]
    assert {i["id"]: i["status"] for i in rep["judgement"]}["G3-17"] == "pass"
    assert rep["masking"]["leak_check"] == [] and g.validate_report(rep) == []
    assert "[PASS] G3-17" in printed


def _utf16_appended(obj) -> bytes:
    """PowerShell 5.1 `>>` 꼴: UTF-8 본문 뒤에 UTF-16 LE 로 덧붙인 줄."""
    return json.dumps(obj).encode("utf-8") + "\n D:\\acme\\zetaplant\n".encode("utf-16-le")


@pytest.mark.parametrize("name, data, reason", [
    ("utf16_bom", None, None),                                            # 한 인코딩(UTF-16 BOM)은 읽는다
    ("mixed", "MIXED", "mixed_encoding"),
    ("undecodable", b"\x81\xff\xfe{\"metadata\": 1} acme \xc3", "not_text"),
    ("not_json", "{metadata: acme}".encode("utf-8"), "not_json"),
    ("deep", ("[" * 100000 + "]" * 100000).encode("ascii"), "not_json"),
    ("no_elastic", json.dumps({"metadata": {"elastic": {"method": "direct"}}}).encode("utf-8"), "not_a_result"),
    ("array", b"[1, 2]", "not_a_result"),
])
def test_g3_17_input_encodings_and_shapes(tmp_path, name, data, reason):
    res = _result({"compressive": _modulus(g.G3_14_E, joint_on=False)})
    p = tmp_path / f"{name}.json"
    if data is None:
        p.write_bytes(b"\xff\xfe" + json.dumps(res).encode("utf-16-le"))
    elif data == "MIXED":
        p.write_bytes(_utf16_appended(res))
    else:
        p.write_bytes(data)
    obj, why = g.load_result(p)
    assert why == reason and ((obj is None) == (reason is not None))
    gate = g.joint_gate([p])
    assert gate["files"]["rejected"] == ({reason: 1} if reason else {})
    assert "acme" not in json.dumps(gate) and "zetaplant" not in json.dumps(gate)


def test_g3_17_rejects_missing_and_too_large_files(tmp_path, monkeypatch):
    p = _write(tmp_path / "big.json", _result({"compressive": _modulus(g.G3_14_E, joint_on=False)}))
    monkeypatch.setattr(g, "RESULT_MAX_BYTES", 10)
    assert g.load_result(p) == (None, "too_large")
    assert g.load_result(tmp_path / "nope.json") == (None, "missing")
    assert g.load_result(tmp_path) == (None, "missing")  # 폴더


def test_g3_17_non_finite_and_odd_numbers_become_null(tmp_path):
    """결과의 수 자리에 NaN·inf·문자열·불리언이 있으면 null(판정 문구는 「not measured」, JSON 표준 유지)."""
    res = _result({"compressive": _modulus(g.G3_14_E, joint_on=True, E_joint=g.G3_14_E * 1.001)})
    mk = res["metadata"]["elastic"]["moduli"]["compressive"]
    mk["direct"]["value"] = float("nan")
    mk["value_final"] = True
    res["metadata"]["termination"]["evaluations"] = "70"
    p = tmp_path / "r.json"
    p.write_text(json.dumps(res), encoding="utf-8")  # json.dumps 는 NaN 을 그대로 쓴다(표준 밖) — 읽을 수는 있다
    gate = g.joint_gate([p])
    on = gate["kinds"]["compressive"]["on"]
    assert on["E_direct"] is None and on["E_final"] is None and on["evaluations"] is None
    assert gate["kinds"]["compressive"]["g0"] is None and gate["recommend_joint_on"] is None
    rep = {"lsdyna": {"available": True}, "cases": {}, "elastic_joint_gate": gate}
    item = {i["id"]: i for i in g.judge_report(rep)}["G3-17"]
    assert item["status"] == "info" and "not measured" in item["detail"] and g.closed_text(item["detail"])
    text, leaks = g.finalize(rep, g.Masker([]))
    assert leaks == [] and "NaN" not in text


def test_cli_rejects_result_files_inside_the_run_folder(tmp_path, capsys, monkeypatch):
    """실행 폴더는 시작할 때 비운다 — 그 안의 결과 파일을 받으면 지워진다(종료 코드 2, 경로는 출력하지 않는다)."""
    monkeypatch.delenv("MATOBSERVER_CONFIG", raising=False)
    cfg = tmp_path / "empty.yaml"
    cfg.write_text("{}\n", encoding="utf-8")
    root = tmp_path / "g3"
    f = _write(root / "work" / "acme_on.json", _result({"compressive": _modulus(g.G3_14_E, joint_on=False)}))
    rc = g.main(["--config", str(cfg), "--out", str(root / "r.json"), "--joint-result", str(f)], out_root=root)
    out = capsys.readouterr().out
    assert rc == 2 and "acme" not in out and str(tmp_path) not in out and f.is_file()


# ================================================================ 새 필드 규칙표: 주입된 값은 쓰기 전 검사에서 막힌다
@pytest.mark.parametrize("patch, kind", [
    ({"elastic_joint_gate": {"kinds": {"compressive": {"on": {"used_source": r"D:\acme\x"}}}}}, "format"),
    ({"elastic_joint_gate": {"kinds": {"compressive": {"off": {"joint_reason": "config_off on cpu-12"}}}}}, "format"),
    ({"elastic_joint_gate": {"kinds": {"flexural": {"on": {"method": "direct@licsrv01"}}}}}, "format"),
    ({"elastic_joint_gate": {"kinds": {"flexural": {"on": {"slot": "body_zeta"}}}}}, "unlisted_field"),
    ({"elastic_joint_gate": {"kinds": {"compressive": {"g0": "0.001 acme"}}}}, "unlisted_field"),
    ({"elastic_joint_gate": {"kinds": {"acme_corp": {"g0": 0.001}}}}, "key"),
    ({"elastic_joint_gate": {"kinds": {"region": {"g0": 0.001}}}}, "key"),           # 도구 낱말이어도 종류 목록 밖
    ({"elastic_joint_gate": {"files": {"rejected": {"acme": 1}}}}, "key"),
    ({"elastic_joint_gate": {"files": {"name": "result_kimcs.json"}}}, "unlisted_field"),
    ({"elastic_friction": {"verdict": "keep on cpu-12"}}, "format"),
    ({"elastic_friction": {"rows": [{"grid": "acme"}]}}, "format"),
    ({"elastic_friction": {"rows": [{"state": "normal", "host": "cpu-12"}]}}, "unlisted_field"),
    ({"elastic_friction": {"rows": [{"exception": "AcmeSecretError"}]}}, "format"),
    ({"elastic_friction": {"rows": [{"skipped": "license on licsrv01"}]}}, "format"),
    ({"elastic_friction": {"node-07": 1.0}}, "key"),
    ({"judgement": [{"id": "G3-17", "status": "pass", "detail": "compressive g0 0.001 on cpu-12"}]}, "format"),
    ({"judgement": [{"id": "G3-19", "status": "pass", "detail": "x"}]}, "format"),
])
def test_validate_report_rejects_injected_values_in_1_8_fields(patch, kind):
    assert kind in {k for _p, k in g.validate_report(patch)}
    text, leaks = g.finalize(patch, g.default_masker(env=ENV))
    assert kind in leaks and json.loads(text)["judgement"][-1]["status"] == "fail"
    shown = " ".join(w for w, _k in g.check_report(patch, []))
    assert not any(x in shown for x in ("cpu-12", "acme", "licsrv01", "zeta", "kimcs", "node-07")), shown


# ================================================================ G3-18 표·판정
def _rows(k_of, *, drop_extended: int = 0, c: float = 0.7):
    pts = g.friction_points()
    rows = [g.friction_row(p, c, k_of(p)) for p in pts]
    for r in [r for r in rows if r["grid"] == "extended"][:drop_extended]:
        r.update(k_ratio=None, beta_ls=None, e_beta=None, beta_diff=None)
    return rows


def _x(p):
    return p["poisson"] * p["mu"] / p["h_over_d"]


def test_friction_points_cover_the_contract_grid():
    pts = g.friction_points()
    ext = {(p["h_over_d"], p["mu"], p["poisson"]) for p in pts if p["grid"] == "extended"}
    assert len(ext) == 12 and ext == {(h, mu, nu) for h in (0.5, 1.0, 2.0) for mu in (0.3, 0.4) for nu in (0.30, 0.49)}
    prim = {(p["h_over_d"], p["mu"], p["poisson"]) for p in pts if p["grid"] == "primary"}
    assert prim == {(h, mu, nu) for h in (0.5, 1.0, 2.0) for mu in (0.0, 0.1, 0.2) for nu in (0.30, 0.38, 0.45)}
    assert [p["grid"] for p in pts[:12]] == ["extended"] * 12  # 판정 점을 먼저 돈다
    assert len(pts) == 42 and {p["grid"] for p in pts[-3:]} == {"baseline"}


def test_friction_row_formulas():
    p = {"grid": "extended", "h_over_d": 0.5, "mu": 0.3, "poisson": 0.3}
    r = g.friction_row(p, 0.7, 1.12)
    assert r["beta_formula"] == pytest.approx(0.7 * 0.3 * 0.3 * 2) and r["beta_ls"] == pytest.approx(0.12)
    assert r["e_beta"] == pytest.approx(1.12 / 1.126 - 1) and r["beta_diff"] == pytest.approx(0.126 - 0.12)
    assert r["in_range"] is False and g.friction_row({**p, "mu": 0.2, "h_over_d": 1.0}, 0.7, None)["in_range"] is True
    assert g.friction_row(p, 0.7, float("nan"))["e_beta"] is None


@pytest.mark.parametrize("k_of, verdict", [
    (lambda p: 1 + 0.7 * _x(p) * 1.002, "keep"),                     # 식이 맞는다(0.2% 상대 편향)
    (lambda p: 1 + 0.8 * _x(p), "refit"),                             # 계수만 다르다: c* = 0.8 로 모두 맞는다
    (lambda p: 1 + 0.7 * _x(p) + (0.03 if p["mu"] >= 0.3 else 0.0), "femu_redecide"),  # 범위 밖만 크게 어긋남
])
def test_friction_summary_verdicts(k_of, verdict):
    s = g.friction_summary(_rows(k_of), 0.7)
    assert s["verdict"] == verdict and s["extended_measured"] == s["extended_total"] == 12
    assert s["primary_total"] == 27 and s["primary_measured"] == 27
    if verdict == "refit":
        assert s["refit_coeff"] == pytest.approx(0.8) and s["refit_extended_max_abs_e_beta"] < 1e-12
        assert s["extended_max_abs_e_beta"] > g.EF_E_BETA_LIMIT and s["primary_over_limit"] > 0
    if verdict == "keep":
        assert s["extended_max_abs_e_beta"] <= g.EF_E_BETA_LIMIT and s["primary_over_limit"] == 0
    rep = {"lsdyna": {"available": True}, "cases": {}, "elastic_friction": s}
    item = {i["id"]: i for i in g.judge_report(rep)}["G3-18"]
    assert item["status"] == "pass" and item["detail"].startswith(f"verdict {verdict}") and g.closed_text(item["detail"])
    assert g.validate_report({"elastic_friction": s, "judgement": [item]}) == []


def test_friction_summary_incomplete_extended_grid_fails():
    s = g.friction_summary(_rows(lambda p: 1 + 0.7 * _x(p), drop_extended=1), 0.7)
    assert s["verdict"] == "not_measured" and s["extended_measured"] == 11
    item = {i["id"]: i for i in g.judge_report({"lsdyna": {"available": True}, "cases": {}, "elastic_friction": s})}["G3-18"]
    assert item["status"] == "fail" and "11 of 12" in item["detail"] and g.closed_text(item["detail"])


def test_beta_coeff_comes_from_the_engine_setting():
    ss = g.load_support()
    assert g.beta_coeff(ss.fake_config()) == pytest.approx(0.7)
    assert g.beta_coeff(ss.fake_config(**{"engine.elastic_direct.friction_beta_coeff": 0.65})) == pytest.approx(0.65)


def test_collect_friction_grid_with_fake_solver(tmp_path):
    """가짜 솔버로 G3-18 격자 전체(42점)를 돈다: 점마다 시편 높이·μ·ν 가 덱에 들어가고, 보고서는 규칙표·잔류 검사를 통과한다.
    가짜 솔버는 탄성 구간에 마찰이 없어(φ = 0) β_LS ≈ 0 이다."""
    ss = g.load_support()
    cfg = ss.fake_config()
    work = tmp_path / "work"
    raw = g.collect(cfg, work, only=["elastic_friction"], error_deck=False)
    assert raw["cases"] == {} and "output_rule_check" not in raw
    ef = raw["elastic_friction"]
    rows = ef["rows"]
    assert len(rows) == 42 and all(r["state"] == "normal" and r["mode_used"] == "implicit" for r in rows), rows[0]
    assert all(abs(r["k_ratio"] - 1) < 0.01 for r in rows)  # 가짜 솔버: 탄성 마찰 없음
    # 식(c 0.7)과는 범위 밖 점이 크게 어긋나지만 계수 재적합(c* ≈ 0)으로는 모두 맞는다 → `refit`
    assert ef["extended_measured"] == 12 and ef["extended_max_abs_e_beta"] > 0.05
    assert ef["verdict"] == "refit" and ef["refit_coeff"] < 0.05
    assert sorted({r["h_over_d"] for r in rows}) == [0.5, 1.0, 2.0]
    st = {i["id"]: i["status"] for i in raw["judgement"]}
    assert st["G3-18"] == "pass" and "G3-17" not in st
    text, leaks = g.finalize(raw, g.default_masker(env=ENV, cfg=cfg, extra_values=[str(work)]))
    assert leaks == [] and str(tmp_path) not in text
    out = json.loads(text)
    assert g.validate_report(out) == []
    for r in out["elastic_friction"]["rows"]:
        assert all(isinstance(v, (int, float, bool)) or v is None or k in ("grid", "state", "mode_used")
                   for k, v in r.items()), r


def test_friction_point_deck_uses_height_friction_and_poisson(tmp_path):
    """점 하나의 덱: 시편 높이 = h₀/D₀ × D, 압판 마찰 = μ(레시피 `fric`), MAT_001 ν."""
    ss = g.load_support()
    cfg = ss.fake_config()
    from matobserver.solvers.lsdyna.adapter import LsDynaAdapter

    a = LsDynaAdapter({"config": cfg})
    p = {"grid": "extended", "h_over_d": 2.0, "mu": 0.4, "poisson": 0.49}
    row = g.run_friction_point(a, ss, cfg, tmp_path, 3, p, 0.7, 1, 60.0)
    run = tmp_path / "elastic_friction" / "p03" / "run"
    params = (run / "mo_params.k").read_text()
    assert "R fric,4.0000000000e-01" in params
    mats = (run / "mo_mat_body.k").read_text()
    assert "*MAT_ELASTIC" in mats and "keyword=MAT_001" in mats and "0.49" in mats and "70000.0" in mats
    lines = (run / "mo_specimen.k").read_text().splitlines()
    start = lines.index("*NODE") + 1
    end = next(i for i in range(start, len(lines)) if lines[i].startswith("*"))
    nodes_y = [float(ln[24:40]) for ln in lines[start:end]]
    assert max(nodes_y) == pytest.approx(20.0)  # mm, h₀ = 2·D₀
    assert row["state"] == "normal" and row["beta_formula"] == pytest.approx(0.7 * 0.49 * 0.4 / 2.0)


def test_collect_friction_grid_stops_after_batch_start_failure(tmp_path, monkeypatch):
    """배치 기동 실패(SolverUnavailable)면 남은 점은 돌리지 않고 `skipped`(고정 문구) — 측정 안 됨이라 G3-18 fail."""
    ss = g.load_support()
    cfg = ss.fake_config()
    calls = []

    class SolverUnavailable(Exception):
        pass

    def boom(*a, **k):
        calls.append(1)
        raise SolverUnavailable("cannot start D:\\acme\\run.bat on cpu-12")

    monkeypatch.setattr(g, "run_friction_point", boom)
    raw = g.collect(cfg, tmp_path / "work", only=["elastic_friction"], error_deck=False)
    rows = raw["elastic_friction"]["rows"]
    assert len(calls) == 1 and rows[0]["exception"] == "SolverUnavailable"  # 고정 목록의 종류 이름만(메시지 없음)
    assert all(r.get("skipped") == "batch command could not be started" for r in rows[1:])
    assert {i["id"]: i["status"] for i in raw["judgement"]}["G3-18"] == "fail"
    text, leaks = g.finalize(raw, g.default_masker(env=ENV, cfg=cfg))
    assert leaks == [] and "acme" not in text.lower() and "cpu-12" not in text


#: 2차 Verifier 꼴 재현 줄(이름+번호 호스트, 경로, IP, 라이선스 줄) — G3-18 점의 로그에 섞는다
POISON_LINES = [" Executing on host cpu-12 with master-3 ... version R16", " elapsed time on cpu-12.rnd.acmecorp in "
                "/home/kc/proj and C:\\Users\\kc\\x.k", "     |  Licensed to: ACME Advanced Institute       |",
                " reformation retry on node-07 by acme_secret 31010@licsrv01 10.1.2.3"]


def test_cli_friction_grid_with_poisoned_logs_writes_a_closed_report(tmp_path, capsys, monkeypatch):
    """G3-18 을 CLI 로(`--elastic-friction --only elastic_friction`, 격자는 줄여서) — 로그에 사내 이름·경로가 섞여도 보고서에는
    수·고정 어휘만, 종료 코드 0. 화면에도 경로가 없다."""
    ss = g.load_support()
    monkeypatch.setenv("USERNAME", "kc")
    monkeypatch.setenv("USERDOMAIN", "HANBIT")
    monkeypatch.setattr(g, "EF_ASPECTS", (1.0,))
    monkeypatch.setattr(g, "EF_PRIMARY", ((0.1, 0.30),))
    monkeypatch.setattr(g, "EF_EXTENDED", ((0.3, 0.30), (0.4, 0.49)))
    monkeypatch.setattr(g, "EF_BASELINE", ())
    d = tmp_path / "wrap"
    d.mkdir()
    (d / "inject.json").write_text(json.dumps({"lines": POISON_LINES}), encoding="utf-8")
    wrapper = d / "wrap_lsdyna.py"
    wrapper.write_text(
        "import json, subprocess, sys\nfrom pathlib import Path\n"
        f"FAKE = {str(ss.FAKE_SCRIPT)!r}\n"
        "inj = json.loads((Path(__file__).parent / 'inject.json').read_text(encoding='utf-8'))\n"
        "main = next(a.split('=', 1)[1] for a in sys.argv[1:] if a.lower().startswith('i='))\n"
        "d = (Path.cwd() / main).resolve().parent\n"
        "rc = subprocess.call([sys.executable, FAKE, *sys.argv[1:]])\n"
        "head = ''.join(ln + '\\n' for ln in inj['lines'])\n"
        "for name in ('d3hsp', 'messag'):\n"
        "    p = d / name\n"
        "    p.write_text(head + (p.read_text(encoding='utf-8') if p.is_file() else ''), encoding='utf-8')\n"
        "print(head, flush=True)\n"
        "sys.exit(rc)\n", encoding="utf-8")
    cfg = tmp_path / "c.yaml"
    cfg.write_text("solver:\n  run_timeout_s: 60\n  lsdyna:\n    script: '" + wrapper.as_posix() + "'\n    batch_command: ['"
                   + Path(sys.executable).as_posix() + "', '{script}', 'i={main}']\n    batch_env:\n"
                   "      MO_NCPU: '{ncpu}'\n      ACME_SITE_LIC: 'zetaplant'\n", encoding="utf-8")
    root = tmp_path / "g3"
    rc = g.main(["--config", str(cfg), "--only", "elastic_friction", "--elastic-friction", "--log-excerpts",
                 "--out", str(root / "r.json")], out_root=root)
    printed = capsys.readouterr().out
    assert rc == 0, printed
    text = (root / "r.json").read_text(encoding="utf-8")
    rep = json.loads(text)
    for bad in ("cpu-12", "master-3", "node-07", "acme", "licsrv", "10.1.2.3", "/home", "institute", "hanbit", "zetaplant"):
        assert bad not in text.lower() and bad not in printed.lower(), bad
    assert rep["cases"] == {} and len(rep["elastic_friction"]["rows"]) == 3
    assert rep["masking"]["leak_check"] == [] and g.validate_report(rep) == []
    assert [i["id"] for i in rep["judgement"]][-2:] == ["G3-18", "G3-M"]
    assert "G3-18" in printed and str(tmp_path) not in printed


def test_numbers_in_new_sections_are_finite_json():
    s = g.friction_summary([g.friction_row({"grid": "extended", "h_over_d": 1.0, "mu": 0.3, "poisson": 0.3}, 0.7, math.inf)], 0.7)
    rep = {"lsdyna": {"available": True}, "cases": {}, "elastic_friction": s}
    rep["judgement"] = g.judge_report(rep)
    text, leaks = g.finalize(rep, g.Masker([]))
    assert leaks == [] and "Infinity" not in text and json.loads(text)["elastic_friction"]["rows"][0]["k_ratio"] is None
