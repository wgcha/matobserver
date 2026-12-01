"""G3 수집 도구(scripts/g3_collect.py): 허용 목록 보고서, 마스킹, 독립 잔류 검사, LS-DYNA 없는 환경, 가짜 솔버 전 구간.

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
THIS = "tests/unit/scripts/test_g3_collect.py"


def _load():
    if "g3_collect" not in sys.modules:
        spec = importlib.util.spec_from_file_location("g3_collect", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["g3_collect"] = mod
        spec.loader.exec_module(mod)
    return sys.modules["g3_collect"]


g = _load()

#: 시험용 환경(이 PC 의 실제 값은 쓰지 않는다): 한글 사용자명, 2자 호스트명, 서버·토큰 환경변수
ENV = {"USERNAME": "완기", "COMPUTERNAME": "PC", "USERDOMAIN": "ACMECORP", "USERPROFILE": r"C:\Users\hong.gildong",
       "LOGONSERVER": r"\\DC01-SEOUL", "LSTC_LICENSE_SERVER": "licsrv01", "MATOBSERVER_TOKEN": "secret123",
       "ANSYSLMD_LICENSE_FILE": r"1055@flexhost07;D:\flexlm\acme_site.lic", "PATH": r"C:\notsecret\bin"}


def _masker(*terms):
    return g.default_masker(terms, env=ENV)


def _clean(out: str, m=None) -> list:
    m = m or _masker()
    return g.find_leaks(out.split("\n"), m.sensitive)


# ================================================================ 마스킹: Verifier 재현 입력
REPRO = [
    # 1. IPv6
    ("addr fe80::1ff:fe23:4567:890a and 2001:db8::1 end", ["fe80", "4567", "890a", "2001", "db8"], ["<ip>", "end"]),
    ("listen [2001:db8::7]:8443 ok", ["2001", "db8"], ["<ip>"]),
    # 2. 포트 없는 라이선스 서버·호스트명
    ("could not connect to license server licsrv01", ["licsrv01"], ["license server", "<redacted>"]),
    ("License server  licsrv01", ["licsrv01"], ["License server"]),
    ("retry licsrv01:31010 now", ["licsrv01", "31010"], ["now"]),
    ("LSTC_LICENSE_SERVER=licsrv01", ["licsrv01"], []),
    ("unknown host otherbox:27000 refused", ["otherbox", "27000"], ["<host>:<port>"]),
    # 3. 알려진 폴더 아래 하위 폴더·파일명도 남기지 않는다
    (r"open C:\Users\x\projX\main.k failed", ["Users", "projX", "main"], ["<path>.k"]),
    ("see file:///C:/Users/u/projX/a.k here", ["Users", "projX", "a.k"], ["<url>", "here"]),
    (r"cfg C:\Users\hong.gildong\AppData\Local\matobserver\matobserver.yaml", ["hong", "AppData", "matobserver"], ["<path>.yaml"]),
    # 4. 3자 미만·한글 식별자
    ("user 완기 on PC (pc) done", ["완기", " PC ", "(pc)"], ["<user>", "<host>", "done"]),
    ("host dc01-seoul domain AcmeCorp", ["dc01", "seoul", "acme"], ["<host>", "<domain>"]),
    # 추가 누락: 토큰
    ('MATOBSERVER_TOKEN=secret123 auth_token=abc999 "token": "secret123"', ["secret123", "abc999"], ["<redacted>"]),
    ("Authorization: Bearer abcDEF123456ghiJKL", ["abcDEF"], ["<redacted>"]),
    ("key ghp_0123456789abcdefghijABCDEFGHIJ0123 x", ["ghp_0123"], ["<token>"]),
    ("sha256:9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08", ["9f86d081"], ["<hex>"]),
    ("blob QWxhZGRpbjpvcGVuIHNlc2FtZQ0123456789abcdefGHIJKLMNOP==", ["QWxhZGRpbjpv"], ["<token>"]),
    # TLD 목록 밖 FQDN
    ("hosts x.samsung.co.jp and srv.example.de up", ["samsung", "example"], ["<host>", "up"]),
    ("node cae-node7.rnd.example.com is up", ["cae-node7", "rnd"], ["<host>", "is up"]),
    # 상대 경로, \\?\UNC, UNC
    (r"rel ..\projX\dept and more", ["projX", "dept"], ["<path>", "and more"]),
    (r"long \\?\UNC\srv\share\f.k", ["srv", "share", "UNC"], ["<path>.k"]),
    (r"long \\?\C:\very\deep\tree\x.log", ["very", "deep", "tree"], ["<path>.log"]),
    (r"script \\fileserver01\share\tools\run_mpp.bat", ["fileserver01", "share", "run_mpp"], ["<path>.bat"]),
    ("up ../projX/dept/a.k and ~/secret/b.py", ["projX", "dept", "secret"], ["<path>.k", "<path>.py"]),
    # 다음 줄로 넘어간 "Licensed to:" 값
    ("     |  Licensed to:                                |\n     |     ACME Advanced Institute                  |\n"
     "     |  Version : mpp d R16.1.0    Date: 06/27/2025    |", ["ACME", "Institute"], ["Licensed to:", "R16.1.0"]),
    ("     |  Licensed to: ACME Advanced Institute        |", ["ACME", "Institute"], ["Licensed to: <redacted>", "|"]),
    ("  Hostname : whatever-box\n  Platform : WINDOWS X64 MS-MPI", ["whatever-box"], ["Hostname : <redacted>", "WINDOWS X64 MS-MPI"]),
    # JSON 이스케이프 경로, 8.3 경로, 공백 든 경로
    (r'json "C:\\Users\\hong.gildong\\AppData\\x.log", "n": 3', ["Users", "hong", "AppData"], ['"<path>.log"', '"n": 3']),
    (r"short C:\PROGRA~1\ANSYSI~1\v241\lsdyna.exe i=main.k", ["PROGRA", "ANSYSI", "v241", "lsdyna.exe"], ["<path>.exe"]),
    (r'input "C:\Program Files\ANSYS Inc\v241\ansys\bin\winx64\lsdyna_dp.exe" i=main.k',
     ["Program", "ANSYS", "v241", "lsdyna_dp"], ['"<path>.exe"', "i=main.k"]),
    (r"reading E:\cae\jobs\run 7\main.k now", ["cae", "jobs", "run 7"], ["<path>.k"]),
    (r"at D:\my proj\x.py:12: in test_a", ["my proj", "x.py"], ["<path>.py:12: in test_a"]),
    ("log /opt/lstc/secret-site/bin/ls-dyna_mpp end", ["secret-site"], ["<path>", "end"]),
    # 라이선스 서버·IP·메일·환경변수 조각
    ("LSTC_LICENSE_SERVER=31010@lic-srv-01", ["31010", "lic-srv"], []),
    ("checkout failed for 1055@flexhost07 feature dyna", ["1055@", "flexhost07"], ["checkout failed"]),
    ("reading acme_site.lic from flexlm folder", ["acme_site"], ["reading"]),
    ("connect 10.24.133.7 port 1055", ["10.24", "133.7"], ["<ip>", "port 1055"]),
    ("contact cae.admin@example.co.kr please", ["cae.admin", "example"], ["please"]),
    ("see https://intra.example.com/wiki/lsdyna?x=1 for help", ["intra", "wiki"], ["<url>", "for help"]),
]


@pytest.mark.parametrize("raw, absent, present", REPRO)
def test_mask_removes_sensitive_text(raw, absent, present):
    m = _masker()
    out = m.text(raw)
    for a in absent:
        assert a.lower() not in out.lower(), out
    for p in present:
        assert p in out, out
    assert _clean(out, m) == [], out
    assert m.text(out) == out  # 멱등


@pytest.mark.parametrize("raw", [r[0] for r in REPRO])
def test_independent_residue_check_flags_every_raw_input(raw):
    """잔류 검사는 Masker 와 다른 방식으로 같은 입력을 잡아야 한다(Masker 가 놓쳐도 보고서가 나가지 않게)."""
    m = _masker()
    assert g.find_leaks(raw.split("\n"), m.sensitive), raw  # 줄 모드(자유 텍스트)
    if "\n" not in raw:
        assert g.find_leaks([raw], m.sensitive, strict=True), raw  # 보고서 모드


def test_report_strings_from_this_file_are_kept_as_repo_paths():
    m = _masker()
    assert m.text(f"{THIS}::test_x PASSED") == f"{THIS}::test_x PASSED"
    win = THIS.replace("/", "\\")
    assert m.text(f"{win}:12: AssertionError") == f"{THIS}:12: AssertionError"  # Windows 역슬래시 → 저장소 상대 경로
    assert m.text(f"{REPO / THIS}:33: in main") == f"{THIS}:33: in main"
    assert m.text(f"rootdir: {REPO}") == "rootdir: <path>"
    assert m.text("tests/unit/nope/missing_file.py::test_a") == "<path>.py::test_a"  # 저장소에 없는 파일은 가린다


@pytest.mark.parametrize("raw", [
    " N o r m a l    t e r m i n a t i o n                      11/30/26 10:00:00",
    "     |  Version : mpp d R16.1.0    Date: 06/27/2025    |",
    "     |  Revision: R16.1-117-g4b5b2b2   Time: 10:00:00  |",
    " Problem cycle      =      4060   problem time = 1.0000E+00",
    "tests/unit/solvers_lsdyna/test_adapter.py::test_s16_axisym_cylinder_implicit_slope_and_g3_data PASSED",
    "elout/solid sig_xx shape [837, 26] dtype float64 ratio 1.0E-10 N/mm/s",
    "==================================== 3 passed, 9 skipped in 12.34s ====================================",
    " *** Error 10234 (KEY+234) bad deck; memory=230m; elapsed 1.5 s; step 12/836",
    "2026-12-01T07:11:53Z started, 07:11:53 elapsed 0.25 s",
])
def test_mask_keeps_diagnostic_text(raw):
    assert _masker().text(raw) == raw
    assert _clean(raw) == []


def test_mask_extra_terms_any_length():
    m = _masker("Hanbit", "x")
    assert m.text("project HANBIT by x and xy") == "project <masked> by <masked> and xy"


# ================================================================ 민감 값 수집
def test_collect_sensitive_identities_any_length_and_env_pieces():
    vals = dict((v, label) for label, v in g.collect_sensitive(ENV, probe_machine=False))
    assert vals["완기"] == "user" and vals["PC"] == "host" and vals["ACMECORP"] == "domain" and vals["DC01-SEOUL"] == "host"
    for piece in ("licsrv01", "secret123", "hong.gildong", "hong", "flexhost07", "acme_site.lic"):
        assert vals[piece] == g.DERIVED, piece
    # 흔한 이름·숫자·이 도구의 어휘·관련 없는 변수(PATH)는 넣지 않는다
    for skip in ("Users", "1055", "notsecret", "bin", "flexlm", "license"):
        assert skip not in vals and skip.lower() not in {v.lower() for v in vals}, skip


def test_collect_sensitive_reads_config_values():
    cfg = {"solver.lsdyna.script": r"D:\cae_team7\dyna\run_site.bat", "solver.lsdyna.batch_env": {"LSTC_SERVER": "licbox9"},
           "solver.lsdyna.batch_command": ["cmd", "/c", "{script}", "i={main}", "memory=900m", r"E:\mpi_acme\mpiexec.exe"]}
    vals = {v for _, v in g.collect_sensitive({}, cfg, probe_machine=False)}
    assert {"cae_team7", "run_site.bat", "licbox9", "mpi_acme"} <= vals
    assert not any("{" in v for v in vals) and "cmd" not in vals and "900m" not in vals  # 숫자·버전 꼴은 뺀다
    versions = g.collect_sensitive({}, {"solver.lsdyna.script": r"C:\LSDYNA\R16.1.0\v241\py3.12.7\run_site.bat"},
                                   probe_machine=False)
    assert {v for _, v in versions} == {"py3.12.7", "py3", "run_site.bat", "run_site"}


# ================================================================ 어휘 허용 목록
@pytest.mark.parametrize("raw, expected", [
    (" *** Error 10234 (KEY+234) nonlinear solver failed to converge at cycle 12", None),
    (" N o r m a l    t e r m i n a t i o n   11/30/26 10:00:00", None),
    ("     |  Version : mpp d R16.1.0    Date: 06/27/2025    |", None),
    (" *** Error could not connect to license server licsrv01", " *** Error could not connect to license server <redacted>"),
    ("input file C:\\cae\\x.k on host box7 at 10.1.2.3", "input file <redacted> on host <redacted> at <redacted>"),
    ("normal.termination weird.host.name", "<redacted>"),
    ("Traceback: KeyError 'acme_secret' in projX", "Traceback: <redacted> in <redacted>"),
])
def test_sanitize_line_keeps_only_known_words(raw, expected):
    assert g.sanitize_line(raw) == (raw if expected is None else expected)


# ================================================================ 잔류 검사
@pytest.mark.parametrize("raw, kind, strict", [
    ("value licsrv.corpnet here", "hostname", True),          # 모르는 접미사: 엄격 모드(보고서)에서만
    ("regex x.\\d+ here", "backslash_path", False),
    ("a\\b", "backslash_path", True),
    ("id abc123def456ghi789jkl012mno", "long_token", False),
    ("mail a@b", "at_token", False),
    ("api_key: hunter2", "secret_value", False),
    ("go to /srv/acme/x", "posix_or_relative_path", False),
    ("x 1.2.3.4 y", "ip_address", False),
    ("retry box7:27000", "host_port", False),
    ("Hostname : box7", "sensitive_key_value", False),
    ("key ghp_0123456789abcdefghijABCDEFGHIJ0123", "long_token", False),
    ("sha256:9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08", "long_token", False),
    ("svn://box/repo", "url", False),
    ("C:/x", "drive_path", False),
])
def test_find_leaks_kinds(raw, kind, strict):
    assert kind in {k for _, k in g.find_leaks([raw], [], strict=strict)}


def test_find_leaks_returns_kinds_not_values_and_respects_safe_strings():
    m = _masker()
    leaks = g.find_leaks(["ok", "by 완기 on licsrv01", "pc"], m.sensitive)
    assert leaks == [(1, "known_value"), (2, "known_value")]
    safe = ["solver.lsdyna.script is not configured", "solver.lsdyna.mode", "main.k", "explicit/mo_specimen.k",
            "R16.1.0 MPP d", "Linux 6.18.44-fc-v1045", "2026-12-01T07:11:53Z", "x120 evals = 0.07 h; 1.5 MB",
            "[d3hsp] N o r m a l    t e r m i n a t i o n", "budget.default_max_evaluations", "0.6.0", "07dede44de81"]
    assert g.find_leaks(safe, m.sensitive, strict=True) == []


def test_strict_check_ignores_usernames_inside_this_tools_own_words():
    """사용자명이 보고서 키·문구 낱말의 일부(예: `mode_used` 안의 `use`)여도 오탐하지 않고, 따로 나오면 잡는다."""
    sens = [("user", "use"), ("user", "lee")]
    assert g.find_leaks(["mode_used", "fallback_used", "elapsed_s", "no license wait observed"], sens, strict=True) == []
    assert g.find_leaks(["run by use", "host of lee", "x-use_d"], sens, strict=True) == [
        (0, "known_value"), (1, "known_value"), (2, "known_value")]
    assert g.find_leaks(["mode_used"], sens) == [(0, "known_value")]  # 자유 텍스트 모드는 그대로 부분 문자열


def test_mask_text_checked_removes_lines_the_masker_missed():
    m = _masker()
    odd = "tok Abcdef_12345_Ghijkl_67890_Mnopqr_xyz"  # Masker 규칙에 없는 꼴 → 잔류 검사가 잡아 줄째 가린다
    assert m.text(odd) == odd
    text, n, left = g.mask_text_checked(f"line one\n{odd}\nlast licsrv01:31010", m)
    assert text.split("\n") == ["line one", "<line redacted>", "last <host>:<port>"] and n == 1 and left == []


# ================================================================ 보고서: 허용 목록
def test_config_summary_never_carries_values():
    ss = g.load_support()
    cfg = ss.fake_config(**{
        "solver.lsdyna.script": r"D:\cae_team7\dyna\run_site.bat",
        "solver.lsdyna.batch_command": ["cmd", "/c", "{script}", "i={main}", r"lic=31010@licbox9", r"E:\mpi_acme\x.exe"],
        "solver.lsdyna.batch_env": {"LSTC_LICENSE_SERVER": "licbox9", "MO_NCPU": "{ncpu}", "EMPTY": "", "bad key!": "v"},
        "solver.lsdyna.license_error_patterns": ["licbox9 is down"],
        "solver.lsdyna.version_pattern": r"acme-build (?P<ver>R\d+)",
    })
    summ = g.config_summary(cfg)
    text = json.dumps(summ)
    for bad in ("cae_team7", "run_site", "licbox9", "31010", "mpi_acme", "acme-build", "is down", "bad key"):
        assert bad not in text, bad
    assert summ["batch_command"] == {"n_args": 6, "launcher": "cmd", "placeholders": ["main", "script"], "is_default": False}
    assert summ["batch_env"] == {"LSTC_LICENSE_SERVER": "set", "MO_NCPU": "placeholder", "EMPTY": "empty", "<redacted>": "set"}
    assert summ["script"] == {"configured": True, "exists": False, "extension": ".bat"}
    assert summ["solver.lsdyna.license_error_patterns"] == {"is_default": False, "n": 1}
    assert summ["solver.lsdyna.termination_patterns"]["is_default"] is True
    assert summ["solver.lsdyna.mode"] == "smp" and summ["budget.default_max_evaluations"] == 120


def test_external_names_versions_and_files_are_allowlisted():
    assert g.ident("x_force") == "x_force" and g.ident("C:\\x") == "<redacted>" and g.ident("a b") == "<redacted>"
    assert g.safe_version("R16.1.0 MPP d") == "R16.1.0 MPP d" and g.safe_version("R13.1.1 SMP d") == "R13.1.1 SMP d"
    assert g.safe_version("R16 built on licbox9") == "unrecognized-format" and g.safe_version(None) is None
    assert g.safe_filename("explicit/mo_specimen.k") == "explicit/mo_specimen.k" and g.safe_filename("mes0003") == "mes0003"
    assert g.safe_filename("PC-HONG.log") == "other.log" and g.safe_filename("acme/run.out") == "other"


def test_probe_logs_counts_and_sanitized_examples():
    logs = {"d3hsp": " *** Warning 1\n N o r m a l    t e r m i n a t i o n\n *** Error opening C:\\cae\\x.k on box7\n",
            "messag": "convergence failure\ncould not connect to license server licsrv01\nwaiting in queue at licsrv01\n"}
    p = g.probe_logs(logs)
    assert p["normal_termination"]["count"] == 1 and p["warning"]["count"] == 1 and p["error"]["count"] == 1
    assert p["convergence"]["examples"] == ["[messag] convergence failure"]
    assert p["license"] == {"count": 1, "examples": []} and p["queue_or_wait"] == {"count": 1, "examples": []}
    text = json.dumps(p)
    assert "licsrv01" not in text and "cae" not in text and "box7" not in text
    assert all(isinstance(e, g.Ext) for v in p.values() for e in v["examples"])


def test_finalize_masks_external_strings_only_and_keeps_schema():
    m = _masker()
    raw = {"lsdyna": {"available": True, "reason": None},
           "cases": {"bending": {"license_waits": 0, "note": g.Ext("seen on PC by 완기"), g.Ext("x_force"): 1}},
           "config": {"batch_env": {"MO_NCPU": "placeholder"}, "solver.lsdyna.mode": "smp"},
           "judgement": [{"id": "G3-L", "title": "no license wait observed", "status": "pass", "detail": "ok"}]}
    text, leaks = g.finalize(raw, m)
    out = json.loads(text)
    assert leaks == [] and out["cases"]["bending"] == {"license_waits": 0, "note": "seen on <host> by <user>", "x_force": 1}
    assert out["config"] == raw["config"] and out["judgement"][0] == raw["judgement"][0]
    assert out["masking"] == {"applied": True, "leak_check": []}
    assert out["judgement"][-1] == {"id": "G3-M", "title": "report masking check", "status": "pass", "detail": "clean"}


@pytest.mark.parametrize("value, kind", [
    ("licsrv.corpnet", "hostname"), ("by 완기", "known_value"), ("C:\\x\\y", "drive_path"), ("fe80::1", "ip_address"),
])
def test_finalize_reports_residue_in_plain_strings(value, kind):
    """허용 목록을 빠져나온 문자열(일반 str — Masker 를 거치지 않음)은 잔류 검사가 잡는다."""
    text, leaks = g.finalize({"lsdyna": {"available": True}, "cases": {"x": {"oops": value}}}, _masker())
    assert kind in leaks and json.loads(text)["judgement"][-1]["status"] == "fail"


# ================================================================ 보조 함수
def test_head_tail_and_dir_usage(tmp_path):
    ht = g.head_tail("\n".join(f"l{i}" for i in range(500)) + "\n\n")
    assert ht["n_lines"] == 500 and ht["head"][0] == "l0" and ht["tail"][-1] == "l499"
    assert len(ht["head"]) == g.LOG_HEAD_LINES and len(ht["tail"]) == g.LOG_TAIL_LINES
    assert g.head_tail("a\nb")["tail"] == []
    (tmp_path / "explicit").mkdir()
    for name, n in (("binout0000", 300), ("d3plot01", 200), ("d3hsp", 10), ("mes0001", 5), ("main.k", 7),
                    ("explicit/binout", 100), ("PC-HONG.bin", 1)):
        (tmp_path / name).write_bytes(b"x" * n)
    u = g.dir_usage(tmp_path)
    assert u["total_bytes"] == 623 and u["n_files"] == 7
    assert u["by_kind_bytes"] == {"binout": 400, "d3plot": 200, "deck": 7, "log": 15, "other": 1}
    assert u["largest_files"][0] == {"name": "binout0000", "bytes": 300}
    assert u["largest_files"][-1] == {"name": "other", "bytes": 1}  # 모르는 파일명은 싣지 않는다
    assert g.disk_free(tmp_path / "not" / "yet")["free_bytes"] > 0


def test_step_info_sources():
    binout = {"blocks": {"glstat": {"cycle": {"first": 0, "last": 4060}, "time": {"shape": [837]}}}}
    s = g.step_info(binout, {}, 1.0, 1.0 / 836, 1.0 / 836)
    assert s["n_steps"] == 4060 and s["source"].startswith("binout") and s["n_outputs_glstat"] == 837
    assert s["min_steps_from_dtmax"] == 836 and s["expected_outputs"] == 837
    s = g.step_info({"blocks": {}}, {"d3hsp": " Problem cycle      =       912\n", "messag": "problem cycle = 12"}, None, None, None)
    assert s["n_steps"] == 912 and "log" in s["source"]
    assert g.step_info({}, {"d3hsp": "nothing"}, 1.0, 0.01, 0.01)["n_steps"] is None


# ================================================================ 판정
def _case(**kw):
    base = {"state": "normal", "mode_used": "implicit", "fallback_used": False, "elapsed_s": 30.0, "license_waits": 0,
            "solver_version": "R16.1.0 MPP d", "judge": {"verdict": "normal"}, "first_file_s": {"solver_log": 1.0},
            "binout": {"required_missing": {}}, "steps": {"n_steps": 800, "min_steps_from_dtmax": 836},
            "disk": {"total_bytes": 50_000_000}}
    base.update(kw)
    return base


def _report(**cases):
    return {"lsdyna": {"available": True}, "config": {"budget.default_max_evaluations": 120}, "cases": cases,
            "disk": {"work": {"free_bytes": 100_000_000_000}}}


def _status(report):
    return {i["id"]: i["status"] for i in g.judge_report(report)}


def test_judge_all_pass():
    err = {"state": "error", "judge": {"verdict": "error"}, "license_waits": 0, "first_file_s": {"solver_log": 0.5},
           "solver_version": "R16.1.0 MPP d"}
    st = _status(_report(error_deck=err, bending=_case(), compression=_case()))
    assert st == {k: "pass" for k in ("G3-V", "G3-T1", "G3-T2", "G3-B", "G3-I", "G3-S", "G3-L", "G3-D")}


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


# ================================================================ CLI
def _fake_cfg_file(tmp_path) -> Path:
    ss = g.load_support()
    cfg = tmp_path / "c.yaml"
    cfg.write_text("solver:\n  lsdyna:\n    script: '" + ss.FAKE_SCRIPT.as_posix() + "'\n    batch_command: ['"
                   + Path(sys.executable).as_posix() + "', '{script}', 'i={main}']\n", encoding="utf-8")
    return cfg


def test_default_output_folder_is_repo_based():
    assert g.DEFAULT_OUT_DIR == REPO / "data" / "g3"


def test_cli_without_lsdyna_reports_and_exits_zero(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("MATOBSERVER_CONFIG", raising=False)
    cfg = tmp_path / "empty.yaml"
    cfg.write_text("{}\n", encoding="utf-8")
    root = tmp_path / "g3"
    rc = g.main(["--config", str(cfg), "--out", str(root / "report.json")], out_root=root)
    printed = capsys.readouterr().out
    assert rc == 0
    assert "LS-DYNA not available (LS-DYNA 없음)" in printed and "solver.lsdyna.script is not configured" in printed
    assert str(tmp_path) not in printed
    text = (root / "report.json").read_text(encoding="utf-8")
    rep = json.loads(text)
    assert rep["schema"] == g.REPORT_SCHEMA and rep["lsdyna"]["available"] is False and rep["cases"] == {}
    assert rep["masking"]["leak_check"] == [] and str(tmp_path) not in text
    assert [i["id"] for i in rep["judgement"]] == ["G3-0", "G3-M"]
    assert not (root / "work").exists()  # 해석을 돌리지 않았다


def test_cli_missing_script_file_is_also_no_lsdyna(tmp_path, capsys):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("solver:\n  lsdyna:\n    script: '" + (tmp_path / "nope_site.bat").as_posix() + "'\n", encoding="utf-8")
    root = tmp_path / "g3"
    assert g.main(["--config", str(cfg), "--out", str(root / "r.json")], out_root=root) == 0
    assert "LS-DYNA 없음" in capsys.readouterr().out
    text = (root / "r.json").read_text(encoding="utf-8")
    assert json.loads(text)["lsdyna"]["available"] is False and "nope_site" not in text


def test_cli_bad_config_exits_2_without_printing_paths(tmp_path, capsys):
    assert g.main(["--config", str(tmp_path / "missing.yaml")], out_root=tmp_path / "g3") == 2
    out = capsys.readouterr().out
    assert "FAILED" in out and str(tmp_path) not in out and "missing.yaml" not in out


def test_cli_out_must_stay_in_output_folder_and_not_overwrite(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("MATOBSERVER_CONFIG", raising=False)
    cfg = tmp_path / "empty.yaml"
    cfg.write_text("{}\n", encoding="utf-8")
    root = tmp_path / "g3"
    outside = tmp_path / "elsewhere.json"
    assert g.main(["--config", str(cfg), "--out", str(outside)], out_root=root) == 2 and not outside.exists()
    assert g.main(["--config", str(cfg), "--out", str(root / ".." / "esc.json")], out_root=root) == 2
    assert g.main(["--config", str(cfg), "--out", str(root)], out_root=root) == 2
    target = root / "r.json"
    assert g.main(["--config", str(cfg), "--out", str(target)], out_root=root) == 0
    target.write_text("keep me", encoding="utf-8")
    assert g.main(["--config", str(cfg), "--out", str(target)], out_root=root) == 2
    assert target.read_text(encoding="utf-8") == "keep me"  # 덮어쓰지 않았다
    assert g.main(["--config", str(cfg), "--out", str(target), "--overwrite"], out_root=root) == 0
    assert json.loads(target.read_text(encoding="utf-8"))["schema"] == g.REPORT_SCHEMA
    assert "FAILED" in capsys.readouterr().out
    assert g.main(["--config", str(cfg), "--label", "bad label!"], out_root=root) == 2


@pytest.mark.parametrize("workdir", ["ROOT", "ROOT/..", "ROOT/sub"])
def test_cli_workdir_must_not_contain_the_output(tmp_path, workdir, monkeypatch):
    """실행 폴더는 시작할 때 비운다 — 출력 폴더 자체·그 상위·보고서가 든 폴더면 거부(방금 쓴 보고서가 지워지지 않게)."""
    root = tmp_path / "g3"
    (root / "sub").mkdir(parents=True)
    keep = root / "old_report.json"
    keep.write_text("keep", encoding="utf-8")
    monkeypatch.setattr(g, "collect", lambda *a, **k: pytest.fail("must not run"))
    wd = workdir.replace("ROOT", str(root))
    assert g.main(["--config", str(_fake_cfg_file(tmp_path)), "--workdir", wd, "--out", str(root / "sub" / "r.json")],
                  out_root=root) == 2
    assert keep.read_text(encoding="utf-8") == "keep"


def test_cli_exit_3_when_residue_check_fails(tmp_path, capsys, monkeypatch):
    """잔류 검사에 걸리면 보고서를 쓰지 않고 종료 코드 3."""
    root = tmp_path / "g3"
    leaky = {"schema": g.REPORT_SCHEMA, "lsdyna": {"available": True, "reason": None}, "cases": {"x": {"oops": "licsrv.corpnet"}},
             "config": {}, "judgement": []}
    monkeypatch.setattr(g, "collect", lambda *a, **k: leaky)
    rc = g.main(["--config", str(_fake_cfg_file(tmp_path)), "--out", str(root / "r.json")], out_root=root)
    out = capsys.readouterr().out
    assert rc == 3 and "report NOT written" in out and "hostname" in out and "corpnet" not in out
    assert not (root / "r.json").exists() and not list(root.glob("*.json"))


def test_cli_mask_file(tmp_path, capsys):
    root = tmp_path / "g3"
    src = tmp_path / "pytest_raw.txt"
    src.write_text(f"rootdir: {tmp_path}\r\nFAILED {THIS}::test_a - at D:\\secret proj\\run\\main.k\r\n"
                   "E   license server licsrv77 refused 10.9.8.7\r\n", encoding="utf-8")
    dst = root / "pytest.txt"
    assert g.main(["--mask-file", str(src), "--out", str(dst)], out_root=root) == 0
    text = dst.read_text(encoding="utf-8")
    assert str(tmp_path) not in text and "secret" not in text and "licsrv77" not in text and "10.9.8.7" not in text
    assert f"{THIS}::test_a" in text and "<path>.k" in text
    assert g.main(["--mask-file", str(src), "--out", str(dst)], out_root=root) == 2  # 덮어쓰기는 명시해야
    assert g.main(["--mask-file", str(src), "--out", str(dst), "--overwrite"], out_root=root) == 0
    assert g.main(["--mask-file", str(src), "--out", str(tmp_path / "outside.txt")], out_root=root) == 2
    assert g.main(["--mask-file", str(src)], out_root=root) == 0 and (root / "pytest_raw.masked.txt").is_file()
    assert str(tmp_path) not in capsys.readouterr().out


def test_cli_mask_file_failure_removes_the_previous_result(tmp_path, monkeypatch):
    """마스킹이 실패하면 이전 결과 파일도 남기지 않는다(옛 파일이 게시되지 않게)."""
    root = tmp_path / "g3"
    root.mkdir()
    dst = root / "pytest_lsdyna.txt"
    src = tmp_path / "raw.txt"
    src.write_text("anything\n", encoding="utf-8")
    dst.write_text("old masked output", encoding="utf-8")
    monkeypatch.setattr(g, "mask_text_checked", lambda text, m: (text, 0, ["hostname"]))
    assert g.main(["--mask-file", str(src), "--out", str(dst), "--overwrite"], out_root=root) == 3
    assert not dst.exists()
    dst.write_text("old masked output", encoding="utf-8")
    assert g.main(["--mask-file", str(tmp_path / "none.txt"), "--out", str(dst), "--overwrite"], out_root=root) == 2
    assert not dst.exists()


# ================================================================ 가짜 솔버 전 구간
def test_collect_with_fake_solver_end_to_end(tmp_path):
    ss = g.load_support()
    work = tmp_path / "work"
    cfg = ss.fake_config()
    raw = g.collect(cfg, work, dense=False, log_excerpts=True, label="unit-test")
    assert raw["lsdyna"]["available"] is True and raw["lsdyna"]["version"] == "R13.1.1 SMP d" and raw["label"] == "unit-test"
    assert list(raw["cases"]) == ["error_deck", "bending", "compression"]
    for name in ("bending", "compression"):
        c = raw["cases"][name]
        assert c["state"] == "normal" and c["mode_used"] == "implicit" and not c["fallback_used"], c
        assert c["binout"]["required_missing"] == {} and c["binout"]["blocks"]["rcforc"]["side"]["values"]
        assert c["extract"]["ok"] and c["extract"]["n_points"] > 20
        assert c["steps"]["min_steps_from_dtmax"] == 836 and c["disk"]["by_kind_bytes"]["binout"] > 0
        assert c["started_utc"] <= c["ended_utc"] and "solver_log" in c["first_file_s"]
        assert c["logs"]["d3hsp"]["head"] and c["log_probes"]["normal_termination"]["count"] >= 1
        assert c["judge"] == {"verdict": "normal", "phrase_matched": True, "version": "R13.1.1 SMP d",
                              "license_pattern_hits": [0, 0, 0, 0, 0]}
        assert c["log_probes"]["version_line"]["examples"][0].split() == "[d3hsp] | Version : smp d R13.1.1 |".split()
        assert "termination_message" not in c and "warnings" not in c  # 자유 텍스트 필드는 없다
    err = raw["cases"]["error_deck"]
    assert err["state"] == "error" and "termination_message" not in err
    # 가짜 솔버의 traceback(경로 포함)은 어휘 허용 목록을 거쳐 실린다
    head = "\n".join(err["logs"]["mo_run.log"]["head"])
    assert "<redacted>" in head and ".py" not in head and "fixtures" not in head and "\\" not in head
    m = g.default_masker(env=ENV, cfg=cfg, extra_values=[str(work)])
    text, leaks = g.finalize(raw, m)
    assert leaks == [] and str(tmp_path) not in text and str(REPO) not in text and "fake_lsdyna" not in text
    out = json.loads(text)
    st = {i["id"]: i["status"] for i in out["judgement"]}
    assert st["G3-V"] == st["G3-T1"] == st["G3-B"] == st["G3-I"] == st["G3-L"] == st["G3-M"] == "pass"
    assert out["config"]["batch_command"]["launcher"] in ("python", "python.exe", "python3", "other")
    assert out["config"]["batch_env"] == {"MO_NCPU": "placeholder"}


def test_cli_with_fake_solver_writes_report_and_keeps_it(tmp_path, capsys):
    """보고서를 쓴 뒤 실행 폴더를 지워도 보고서는 남는다."""
    root = tmp_path / "g3"
    rc = g.main(["--config", str(_fake_cfg_file(tmp_path)), "--only", "error", "--out", str(root / "r.json")], out_root=root)
    assert rc == 0 and (root / "r.json").is_file()
    rep = json.loads((root / "r.json").read_text(encoding="utf-8"))
    assert list(rep["cases"]) == ["error_deck"] and rep["masking"]["leak_check"] == []
    assert str(tmp_path) not in capsys.readouterr().out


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


# ================================================================ 실행 폴더 보호·오류 덱 시간 상한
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
    root = tmp_path / "g3"
    assert g.main(["--config", str(_fake_cfg_file(tmp_path)), "--workdir", str(foreign), "--out", str(root / "r.json")],
                  out_root=root) == 2
    assert "FAILED" in capsys.readouterr().out and not (root / "r.json").exists()
    assert (foreign / "thesis.docx").read_bytes() == b"keep"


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


# ================================================================ Windows 래퍼
@pytest.mark.parametrize("name", ["g3_collect.bat", "g3_pytest.bat"])
def test_windows_wrappers_are_ascii_crlf_and_use_clone_venv(name):
    raw = (WIN / name).read_bytes()
    text = raw.decode("ascii")
    assert raw.endswith(b"\r\n") and b"\n" not in raw.replace(b"\r\n", b""), "CRLF 줄끝만"
    assert r".venv\Scripts\python.exe" in text and r"scripts\g3_collect.py" in text and "MATOBSERVER_NO_PAUSE" in text
    assert "activate" not in text.replace("activate.bat is not used", "")


def test_g3_pytest_bat_never_leaves_an_old_masked_file():
    text = (WIN / "g3_pytest.bat").read_bytes().decode("ascii")
    delete = text.index(r'del "data\g3\pytest_lsdyna.txt"')
    run = text.index("-m pytest -m lsdyna")
    mask = text.index("--mask-file")
    assert delete < run < mask and "--overwrite" in text[mask:]
