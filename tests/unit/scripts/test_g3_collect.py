"""G3 수집 도구(scripts/g3_collect.py): 마스킹 단위 시험, 판정 함수, LS-DYNA 없는 환경 동작, 가짜 솔버 전 구간.

실제 LS-DYNA 판정은 tests/unit/solvers_lsdyna/test_g3_collect_lsdyna.py (`@pytest.mark.lsdyna`).
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "g3_collect.py"
WIN = REPO / "scripts" / "windows"


def _load():
    if "g3_collect" not in sys.modules:
        spec = importlib.util.spec_from_file_location("g3_collect", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["g3_collect"] = mod
        spec.loader.exec_module(mod)
    return sys.modules["g3_collect"]


g = _load()


def _masker(**kw):
    return g.Masker(
        paths=[("repo", r"D:\work\matobserver"), ("home", r"C:\Users\hong.gildong"), ("work", "/srv/jobs/g3 work")],
        identities=[("host", "SEC-CAE-PC042"), ("user", "hong.gildong"), ("domain", "ACMECORP")],
        extra_terms=kw.get("extra_terms", ()))


# ---------------------------------------------------------------- 마스킹
@pytest.mark.parametrize("raw, absent, present", [
    # 알려진 폴더는 라벨로 바꾸고 상대 경로는 살린다 (구분자·대소문자·이스케이프 차이 허용)
    (r"File D:\work\matobserver\tests\unit\x.py:12", ["D:\\work", "work\\matobserver"], ["<repo>", "x.py:12"]),
    ("file d:/WORK/matobserver/src/a.py", ["WORK", "d:/"], ["<repo>/src/a.py"]),
    (r"json C:\\Users\\hong.gildong\\AppData\\x.log", ["hong", "Users"], ["<home>"]),
    ("cwd /srv/jobs/g3 work/bending/run/d3hsp", ["/srv", "jobs"], ["<work>/bending/run/d3hsp"]),
    # 모르는 Windows 경로: 공백 있는 폴더 포함 전체를 가리고, 안전한 파일명만 남긴다
    (r'input "C:\Program Files\ANSYS Inc\v241\ansys\bin\winx64\lsdyna_dp.exe" i=main.k',
     ["Program", "ANSYS", "v241", "lsdyna_dp"], ["<path>", "i=main.k"]),
    (r"reading E:\cae\jobs\run 7\main.k now", ["cae", "jobs", "run 7"], ["<path>/main.k", "now"]),
    (r"open X:/proj_secret/d3hsp failed", ["proj_secret", "X:/"], ["<path>/d3hsp", "failed"]),
    # UNC, POSIX
    (r"script \\fileserver01\share\tools\run_mpp.bat ok", ["fileserver01", "share", "run_mpp"], ["<path>", "ok"]),
    ("log /opt/lstc/secret-site/bin/ls-dyna_mpp end", ["lstc", "secret-site"], ["<path>", "end"]),
    # 식별 문자열: 대소문자 무시
    ("host sec-cae-pc042 user HONG.GILDONG dom AcmeCorp", ["sec-cae", "HONG", "Acme"], ["<host>", "<user>", "<domain>"]),
    # 라이선스 서버·IP·메일·URL
    ("LSTC_LICENSE_SERVER=31010@lic-srv-01", ["31010", "lic-srv"], ["<license-server>"]),
    ("connect 10.24.133.7 port 1055", ["10.24", "133.7"], ["<ip>", "port 1055"]),
    ("contact cae.admin@example.co.kr please", ["cae.admin", "example"], ["<email>"]),
    ("see https://intra.example.com/wiki/lsdyna?x=1 for help", ["intra", "wiki"], ["<url>", "for help"]),
    ("node cae-node7.rnd.example.com is up", ["cae-node7", "rnd"], ["<host>", "is up"]),
    # d3hsp 머리말: 키는 남기고 값은 가린다
    ("     |  Licensed to: ACME Advanced Institute        |", ["ACME", "Institute"], ["Licensed to: <redacted>", "|"]),
    ("  Hostname : whatever-box\n  Platform : WINDOWS X64 MS-MPI", ["whatever-box"], ["Hostname : <redacted>", "WINDOWS X64 MS-MPI"]),
    (" License server = flexhost.site", ["flexhost"], ["License server = <redacted>"]),
    # 토큰·해시
    ("Authorization: Bearer abcDEF123456ghiJKL", ["abcDEF"], ["<redacted>"]),
    ("token=s3cr3t-value-1 next", ["s3cr3t"], ["token=<redacted>", "next"]),
    ("key ghp_0123456789abcdefghijABCDEFGHIJ0123 x", ["ghp_0123"], ["<token>"]),
    ("sha256:9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08", ["9f86d081"], ["<hex>"]),
    ("blob QWxhZGRpbjpvcGVuIHNlc2FtZQ0123456789abcdefGHIJKLMNOP==", ["QWxhZGRpbjpv"], ["<token>"]),
])
def test_mask_removes_sensitive_text(raw, absent, present):
    out = _masker().text(raw)
    for a in absent:
        assert a.lower() not in out.lower(), out
    for p in present:
        assert p in out, out
    assert _masker().leak_check(out) == [], out
    assert _masker().text(out) == out  # 멱등


@pytest.mark.parametrize("raw", [
    " N o r m a l    t e r m i n a t i o n                      11/30/26 10:00:00",
    "     |  Version : mpp d R16.1.0    Date: 06/27/2025    |",
    "     |  Revision: R16.1-117-g4b5b2b2   Time: 10:00:00  |",
    " Problem cycle      =      4060   problem time = 1.0000E+00",
    "tests/unit/solvers_lsdyna/test_adapter.py::test_s16_axisym_cylinder_implicit_slope_and_g3_data PASSED",
    "elout/solid sig_xx shape [837, 26] dtype float64 ratio 1.0E-10 N/mm/s",
    "(?:(?P<mode>(?i:smp|mpp))\\s+(?P<prec>[sd])\\s+)?(?P<ver>R\\d+(?:\\.\\d+)*[^\\s|]*)",
    "batch_command ['{script}', 'i={main}'] MO_NCPU={ncpu}",
    "==================================== 3 passed, 9 skipped in 12.34s ====================================",
    " *** Error 10234 (KEY+234) bad deck; memory=230m; elapsed 1.5 s; step 12/836",
])
def test_mask_keeps_diagnostic_text(raw):
    assert _masker().text(raw) == raw
    assert _masker().leak_check(raw) == []


def test_mask_extra_terms_and_short_values():
    m = g.Masker(identities=[("user", "ab")], extra_terms=["Hanbit", "x"])
    assert m.text("project HANBIT by ab") == "project <masked> by ab"  # 3자 미만 식별자·2자 미만 단어는 건너뜀


def test_mask_obj_masks_keys_and_nested_values_and_leak_check_names_kinds():
    m = _masker()
    raw = {"C:\\Users\\hong.gildong\\a.k": ["host SEC-CAE-PC042", {"n": 3, "p": "10.1.2.3"}], "ok": 1.5, "none": None}
    out = m.obj(raw)
    text = json.dumps(out)
    assert "hong" not in text and "SEC-CAE" not in text and "10.1.2.3" not in text
    assert out["ok"] == 1.5 and out["none"] is None and "<home>\\a.k" in out
    assert m.leak_check("\n".join(g.strings_of(out))) == []
    kinds = m.leak_check("x SEC-CAE-PC042 y D:\\work\\matobserver z 1055@srv 10.0.0.1 a@b.com E:\\q\\r")
    assert {"known_identity", "known_path", "license_server", "ipv4", "email", "windows_path"} <= set(kinds)
    assert all("SEC" not in k for k in kinds)  # 종류만 돌려준다


def test_default_masker_knows_this_machine(tmp_path):
    env = {"USERPROFILE": r"C:\Users\kim.cs", "USERNAME": "kim.cs", "COMPUTERNAME": "RND-WS-77", "USERDOMAIN": "CORPNET",
           "LOGONSERVER": r"\\DC01-SEOUL", "TEMP": r"C:\Users\kim.cs\AppData\Local\Temp"}
    m = g.default_masker([("work", tmp_path)], env=env)
    out = m.text(rf"{tmp_path}\run\d3hsp by kim.cs on rnd-ws-77 (CORPNET, dc01-seoul) "
                 r"C:\Users\kim.cs\AppData\Local\Temp\pytest-of-kim.cs\x and " + str(REPO / "src" / "a.py"))
    for bad in ("kim.cs", "rnd-ws-77", "RND-WS", "CORPNET", "dc01", str(tmp_path), str(REPO)):
        assert bad.lower() not in out.lower(), out
    assert "<repo>" in out and "<work>" in out and "<temp>" in out


def test_finalize_masks_report_and_reports_no_leaks(tmp_path):
    raw = {"lsdyna": {"available": False, "reason": rf"script {tmp_path}\run.bat missing on SEC-CAE-PC042"},
           "cases": {}, "config": {}}
    text, leaks = g.finalize(raw, g.Masker([("work", tmp_path)], [("host", "SEC-CAE-PC042")]))
    assert leaks == [] and str(tmp_path) not in text and "SEC-CAE" not in text
    out = json.loads(text)
    assert out["masking"] == {"applied": True, "leak_check": []}
    assert out["judgement"][0]["id"] == "G3-0" and out["judgement"][0]["status"] == "info"


# ---------------------------------------------------------------- 보조 함수
def test_head_tail_and_dir_usage(tmp_path):
    ht = g.head_tail("\n".join(f"l{i}" for i in range(500)) + "\n\n")
    assert ht["n_lines"] == 500 and ht["head"][0] == "l0" and ht["tail"][-1] == "l499"
    assert len(ht["head"]) == g.LOG_HEAD_LINES and len(ht["tail"]) == g.LOG_TAIL_LINES
    assert g.head_tail("a\nb")["tail"] == []
    (tmp_path / "explicit").mkdir()
    for name, n in (("binout0000", 300), ("d3plot01", 200), ("d3hsp", 10), ("mes0001", 5), ("main.k", 7),
                    ("explicit/binout", 100), ("x.bin", 1)):
        (tmp_path / name).write_bytes(b"x" * n)
    u = g.dir_usage(tmp_path)
    assert u["total_bytes"] == 623 and u["n_files"] == 7
    assert u["by_kind_bytes"] == {"binout": 400, "d3plot": 200, "deck": 7, "log": 15, "other": 1}
    assert u["largest_files"][0] == {"name": "binout0000", "bytes": 300}
    assert g.disk_free(tmp_path / "not" / "yet")["free_bytes"] > 0


def test_step_info_sources():
    binout = {"blocks": {"glstat": {"cycle": {"first": 0, "last": 4060}, "time": {"shape": [837]}}}}
    s = g.step_info(binout, {}, 1.0, 1.0 / 836, 1.0 / 836)
    assert s["n_steps"] == 4060 and s["source"].startswith("binout") and s["n_outputs_glstat"] == 837
    assert s["min_steps_from_dtmax"] == 836 and s["expected_outputs"] == 837
    s = g.step_info({"blocks": {}}, {"d3hsp": " Problem cycle      =       912\n", "messag": "problem cycle = 12"}, None, None, None)
    assert s["n_steps"] == 912 and "log" in s["source"]
    assert g.step_info({}, {"d3hsp": "nothing"}, 1.0, 0.01, 0.01)["n_steps"] is None


def test_probe_logs_counts_and_examples():
    logs = {"d3hsp": " *** Warning 1\n N o r m a l    t e r m i n a t i o n\n *** Error x\n", "messag": "convergence failure\n"}
    p = g.probe_logs(logs)
    assert p["normal_termination"]["count"] == 1 and p["warning"]["count"] == 1 and p["error"]["count"] == 1
    assert p["convergence"]["examples"] == ["[messag] convergence failure"]


# ---------------------------------------------------------------- 판정
def _case(**kw):
    base = {"state": "normal", "mode_used": "implicit", "fallback_used": False, "elapsed_s": 30.0, "license_waits": 0,
            "solver_version": "R16.1.0 MPP d", "judge": {"verdict": "normal"}, "first_file_s": {"solver_log": 1.0},
            "binout": {"required_missing": {}}, "steps": {"n_steps": 800, "min_steps_from_dtmax": 836},
            "disk": {"total_bytes": 50_000_000}}
    base.update(kw)
    return base


def _report(**cases):
    return {"lsdyna": {"available": True}, "config": {"budget.default_max_evaluations": 120}, "cases": cases,
            "disk": {"work": {"free_bytes": 100_000_000_000}}, "masking": {"leak_check": []}}


def _status(report):
    return {i["id"]: i["status"] for i in g.judge_report(report)}


def test_judge_all_pass():
    err = {"state": "error", "judge": {"verdict": "error"}, "license_waits": 0, "first_file_s": {"solver_log": 0.5},
           "solver_version": "R16.1.0 MPP d"}
    st = _status(_report(error_deck=err, bending=_case(), compression=_case()))
    assert st == {k: "pass" for k in ("G3-V", "G3-T1", "G3-T2", "G3-B", "G3-I", "G3-S", "G3-L", "G3-D", "G3-M")}


@pytest.mark.parametrize("item, cases", [
    ("G3-V", {"bending": _case(solver_version=None)}),
    ("G3-T1", {"bending": _case(state="error", judge={"verdict": "unknown"})}),
    ("G3-T2", {"error_deck": {"state": "error", "judge": {"verdict": "unknown"}}, "bending": _case()}),
    ("G3-B", {"bending": _case(binout={"required_missing": {"rcforc": ["side"]}})}),
    ("G3-I", {"bending": _case(mode_used="explicit", fallback_used=True)}),
    ("G3-I", {"bending": _case(state="diverged")}),
    ("G3-S", {"bending": _case(steps={"n_steps": None})}),
    ("G3-L", {"bending": _case(license_waits=2)}),
    ("G3-L", {"bending": _case(first_file_s={"solver_log": 400.0})}),
    ("G3-L", {"bending": _case(state="timeout")}),
    ("G3-D", {"bending": _case(disk={"total_bytes": 2_000_000_000})}),
])
def test_judge_fail_items(item, cases):
    assert _status(_report(**cases))[item] == "fail"


def test_judge_not_available_is_info_only():
    items = g.judge_report({"lsdyna": {"available": False, "reason": "solver.lsdyna.script is not configured"}})
    assert [(i["id"], i["status"]) for i in items] == [("G3-0", "info")]


# ---------------------------------------------------------------- CLI: LS-DYNA 없음, 파일 마스킹
def test_cli_without_lsdyna_reports_and_exits_zero(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("MATOBSERVER_CONFIG", raising=False)
    cfg = tmp_path / "empty.yaml"
    cfg.write_text("{}\n", encoding="utf-8")
    out = tmp_path / "report.json"
    rc = g.main(["--config", str(cfg), "--out", str(out), "--workdir", str(tmp_path / "w")])
    printed = capsys.readouterr().out
    assert rc == 0
    assert "LS-DYNA not available (LS-DYNA 없음)" in printed and "solver.lsdyna.script is not configured" in printed
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["schema"] == g.REPORT_SCHEMA and rep["lsdyna"]["available"] is False and rep["cases"] == {}
    assert rep["masking"]["leak_check"] == [] and str(tmp_path) not in out.read_text(encoding="utf-8")
    assert not (tmp_path / "w").exists()  # 해석을 돌리지 않았다


def test_cli_missing_script_file_is_also_no_lsdyna(tmp_path, capsys):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("solver:\n  lsdyna:\n    script: '" + (tmp_path / "nope.bat").as_posix() + "'\n", encoding="utf-8")
    out = tmp_path / "r.json"
    assert g.main(["--config", str(cfg), "--out", str(out), "--workdir", str(tmp_path / "w")]) == 0
    assert "LS-DYNA 없음" in capsys.readouterr().out
    text = out.read_text(encoding="utf-8")
    assert json.loads(text)["lsdyna"]["available"] is False and "nope.bat" not in text


def test_cli_bad_config_exits_2(tmp_path, capsys):
    assert g.main(["--config", str(tmp_path / "missing.yaml")]) == 2
    assert str(tmp_path) not in capsys.readouterr().out


def test_cli_mask_file(tmp_path, capsys):
    src = tmp_path / "pytest_raw.txt"
    src.write_text(f"rootdir: {tmp_path}\r\nFAILED tests/unit/x.py::test_a - at D:\\secret proj\\run\\main.k\r\n", encoding="utf-8")
    dst = tmp_path / "pytest.txt"
    assert g.main(["--mask-file", str(src), "--out", str(dst)]) == 0
    text = dst.read_text(encoding="utf-8")
    assert str(tmp_path) not in text and "secret" not in text and "tests/unit/x.py::test_a" in text and "main.k" in text
    assert g.main(["--mask-file", str(tmp_path / "none.txt")]) == 2


# ---------------------------------------------------------------- 가짜 솔버 전 구간
def test_collect_with_fake_solver_end_to_end(tmp_path):
    ss = g.load_support()
    work = tmp_path / "work"
    raw = g.collect(ss.fake_config(), work, dense=False)
    assert raw["lsdyna"]["available"] is True and raw["lsdyna"]["version"] == "R13.1.1 SMP d"
    assert list(raw["cases"]) == ["error_deck", "bending", "compression"]
    for name in ("bending", "compression"):
        c = raw["cases"][name]
        assert c["state"] == "normal" and c["mode_used"] == "implicit" and not c["fallback_used"], c
        assert c["binout"]["required_missing"] == {} and c["binout"]["blocks"]["rcforc"]["side"]["values"]
        assert c["extract"]["ok"] and c["extract"]["n_points"] > 20
        assert c["steps"]["min_steps_from_dtmax"] == 836 and c["disk"]["by_kind_bytes"]["binout"] > 0
        assert c["started_utc"] <= c["ended_utc"] and "solver_log" in c["first_file_s"]
        assert c["logs"]["d3hsp"]["head"] and c["log_probes"]["normal_termination"]["count"] >= 1
    assert raw["cases"]["error_deck"]["state"] == "error"
    text, leaks = g.finalize(raw, g.default_masker([("work", work)]))
    assert leaks == [] and str(tmp_path) not in text and str(REPO) not in text
    st = {i["id"]: i["status"] for i in json.loads(text)["judgement"]}
    assert st["G3-V"] == st["G3-T1"] == st["G3-B"] == st["G3-I"] == st["G3-L"] == st["G3-M"] == "pass"


def test_dense_case_follows_engine_interval_rule(tmp_path):
    ss = g.load_support()
    cfg = ss.fake_config()
    specs = {c["name"]: c for c in g.build_cases(ss, cfg, tmp_path, None, True)}
    assert list(specs) == ["bending", "compression", "compression_dense"]
    base, _ = specs["compression"]["make"]()
    dense, _ = specs["compression_dense"]["make"]()
    ratio = g.DENSE_ELASTIC_FRACTION * 199 / 29
    assert dense.output.dt_max_s == pytest.approx(base.output.dt_max_s * ratio)
    assert dense.engine_params_si["implicit"]["mo_dtmax"] == pytest.approx(base.engine_params_si["implicit"]["mo_dtmax"] * ratio)
    assert [c["name"] for c in g.build_cases(ss, cfg, tmp_path, ["bending"], True)] == ["bending"]


# ---------------------------------------------------------------- Windows 래퍼
@pytest.mark.parametrize("name", ["g3_collect.bat", "g3_pytest.bat"])
def test_windows_wrappers_are_ascii_and_use_clone_venv(name):
    raw = (WIN / name).read_bytes()
    raw.decode("ascii")
    text = raw.decode("ascii")
    assert r".venv\Scripts\python.exe" in text and r"scripts\g3_collect.py" in text and "MATOBSERVER_NO_PAUSE" in text
    assert "activate" not in text.replace("activate.bat is not used", "")


# ---------------------------------------------------------------- 실행 폴더 보호·오류 덱 시간 상한
def test_workdir_is_wiped_only_when_owned_or_empty(tmp_path, capsys):
    own = tmp_path / "own"
    g.prepare_workdir(own)
    (own / "old.bin").write_bytes(b"x")
    g.prepare_workdir(own)  # 표식이 있으면 비운다
    assert sorted(p.name for p in own.iterdir()) == [g.WORK_MARKER]
    empty = tmp_path / "empty"
    empty.mkdir()
    g.prepare_workdir(empty)
    assert (empty / g.WORK_MARKER).is_file()
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / "thesis.docx").write_bytes(b"keep")
    with pytest.raises(g.WorkdirNotOwned):
        g.prepare_workdir(foreign)
    assert (foreign / "thesis.docx").read_bytes() == b"keep"
    ss = g.load_support()
    cfg = tmp_path / "c.yaml"
    cfg.write_text("solver:\n  lsdyna:\n    script: '" + ss.FAKE_SCRIPT.as_posix() + "'\n    batch_command: ['"
                   + Path(sys.executable).as_posix() + "', '{script}', 'i={main}']\n", encoding="utf-8")
    assert g.main(["--config", str(cfg), "--workdir", str(foreign), "--out", str(tmp_path / "r.json")]) == 2
    assert "FAILED" in capsys.readouterr().out and not (tmp_path / "r.json").exists()
    assert (foreign / "thesis.docx").is_file()


def test_error_deck_timeout_stops_remaining_cases(tmp_path, monkeypatch):
    """오류 덱이 시간 안에 끝나지 않으면(라이선스 대기열 모사) 뒤 케이스를 돌리지 않고 G3-L 을 실패로 남긴다."""
    ss = g.load_support()
    monkeypatch.setattr(g, "run_error_deck", lambda *a, **k: {"state": "timeout", "elapsed_s": 300.0, "license_waits": 0,
                                                              "judge": {"verdict": "unknown"}, "first_file_s": {}})
    raw = g.collect(ss.fake_config(), tmp_path / "work", dense=False)
    assert raw["cases"]["error_deck"]["state"] == "timeout"
    assert "skipped" in raw["cases"]["bending"] and "skipped" in raw["cases"]["compression"]
    st = {i["id"]: i["status"] for i in raw["judgement"]}
    assert st["G3-L"] == "fail" and st["G3-T2"] == "fail"
