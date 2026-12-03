"""G3 수집 도구(scripts/g3_collect.py): 허용 목록 보고서, 마스킹, 독립 잔류 검사, LS-DYNA 없는 환경, 가짜 솔버 전 구간.

실제 LS-DYNA 판정은 tests/unit/solvers_lsdyna/test_g3_collect_lsdyna.py (`@pytest.mark.lsdyna`).
"""

from __future__ import annotations

import importlib.util
import json
import re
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
    (" *** Error 10234 nonlinear solver failed to converge at cycle 12", None),
    (" *** Error 10234 (KEY+234) bad deck", " *** Error 10234 <redacted> deck"),
    (" N o r m a l    t e r m i n a t i o n   11/30/26 10:00:00", None),
    ("     |  Version : mpp d R16.1.0    Date: 06/27/2025    |", None),
    (" *** Error could not connect to license server licsrv01", " *** Error could not connect to license server <redacted>"),
    ("input file C:\\cae\\x.k on host box7 at 10.1.2.3", "input file <redacted> on host <redacted> at <redacted>"),
    ("normal.termination weird.host.name", "<redacted>"),
    ("Traceback: KeyError 'acme_secret' in projX", "Traceback: <redacted> in <redacted>"),
    # 2차 Verifier: 낱말+숫자 꼴 호스트명은 낱말이 어휘에 있어도 가린다
    (" Executing on host cpu-12 with master-3 version R16", " <redacted> on host <redacted> with <redacted> version <redacted>"),
    (" error on node-07 (linux-x64-01) host-1 R16.1.0", " error on <redacted> R16.1.0"),
    (" memory 230m serial 1234567890 x 12345678", " memory <redacted> serial <redacted> x 12345678"),
    # 꺾쇠에 든 낱말은 이 도구의 자리표시 목록에 있을 때만 자리표시로 본다
    ("user <kimcs> at <cpu-node> in <module> <redacted>", "user <redacted> at <redacted> in <module> <redacted>"),
    # 전각·제로폭 변형은 정규화한 뒤 거르고, ASCII 가 아닌 숫자는 숫자로 보지 않는다
    ("cycle \uff11\uff12 on \uff43\uff50\uff55\uff0d\uff11\uff12", "cycle 12 on <redacted>"),
    ("memory on cpu-\u200b12 node", "memory on <redacted> node"),
    ("step \u0661\u0662\u0663 done", "step <redacted> done"),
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
    ("key ghp_0123456789abcdefghij0123456789abcd", "long_token", False),   # 소문자·숫자뿐인 접두_긴토큰
    ("key mnx_k3j4h5g6f7d8s9a0q1w2e3r4", "long_token", True),
    ("hosts srv01.rnd.acmecorp", "hostname", False),                    # 목록 밖 최상위 도메인이라도 점 2개 이상
    ("see acme/dept/run here", "relative_path", False),                  # 확장자 없는 슬래시 상대 경로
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


def test_strict_check_ignores_names_that_are_this_tools_own_words():
    """보고서(엄격) 검사는 닫힌 어휘 낱말·한 글자 토큰을 이름과 비교하지 않는다(그 자리의 글자는 이 도구가 정한 것).
    닫힌 어휘가 아닌 토큰(숫자·버전·이름 꼴)이 이름과 통째로 같으면 잡는다."""
    sens = [("user", "use"), ("user", "lee"), ("domain", "SMP"), ("user", "d"), ("host", "20231234")]
    assert g.find_leaks(["mode_used", "fallback_used", "run by use", "R13.1.1 SMP d", "no license wait observed"],
                        sens, strict=True) == []
    assert g.find_leaks(["host of lee", "steps=20231234", "x-use_d"], sens, strict=True) == [(0, "known_value"),
                                                                                           (1, "known_value")]
    assert g.known_value_labels("host of lee and 20231234", sens) == ["host", "user"]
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
        "solver.lsdyna.batch_env": {"LSTC_LICENSE_SERVER": "licbox9", "MO_NCPU": "{ncpu}", "EMPTY": "", "bad key!": "v",
                                    "ACME_SITE_LIC": "x", "MO_ACME_PROJ": "y", "OMP_NUM_THREADS": ""},
        "solver.lsdyna.license_error_patterns": ["licbox9 is down"],
        "solver.lsdyna.version_pattern": r"acme-build (?P<ver>R\d+)",
    })
    summ = g.config_summary(cfg)
    text = json.dumps(summ)
    for bad in ("cae_team7", "run_site", "licbox9", "31010", "mpi_acme", "acme-build", "is down", "bad key", "ACME", "EMPTY"):
        assert bad not in text, bad
    assert summ["batch_command"] == {"n_args": 6, "launcher": "cmd", "placeholders": ["main", "script"],
                                     "unknown_placeholders": 0, "is_default": False}
    # 2차 Verifier: 이름은 고정 목록(MO_NCPU, LS-DYNA·OpenMP 표준 변수)만, 나머지(MO_ACME_PROJ 포함)는 개수만
    assert summ["batch_env"] == {"known": {"LSTC_LICENSE_SERVER": "set", "MO_NCPU": "placeholder", "OMP_NUM_THREADS": "empty"},
                                 "other_count": 4}
    assert summ["script"] == {"configured": True, "exists": False, "extension": ".bat"}
    assert summ["solver.lsdyna.license_error_patterns"] == {"is_default": False, "n": 1}
    assert summ["solver.lsdyna.termination_patterns"]["is_default"] is True
    assert summ["solver.lsdyna.mode"] == "smp" and summ["budget.default_max_evaluations"] == 120


def test_external_names_versions_and_files_are_allowlisted():
    assert g.closed_name("x_force") and g.closed_name("sliding_interface_energy")
    for bad in ("C:\\x", "a b", "acme_force", "cpu12", "x_force2"):
        assert not g.closed_name(bad), bad
    assert g.safe_version("R16.1.0 MPP d") == "R16.1.0 MPP d" and g.safe_version("R13.1.1 SMP d") == "R13.1.1 SMP d"
    assert g.safe_version("R16 built on licbox9") == "other" and g.safe_version(None) is None
    # 3차 Verifier N2: 점 없는 R+숫자는 SMP/MPP 가 붙었을 때만, 점 3개(IPv4 꼴)는 버전이 아니다
    for v, out in (("R740", "other"), ("R10.20.30.40", "other"), ("R16 MPP d", "R16 MPP d"), ("R16.1", "R16.1")):
        assert g.safe_version(v) == out, v
    assert g.safe_filename("explicit/mo_specimen.k") == "explicit/mo_specimen.k" and g.safe_filename("mes0003") == "mes0003"
    for std in ("d3hsp", "messag", "glstat", "binout", "binout0003", "d3plot", "d3plot12", "d3dump01", "mo_controls.k"):
        assert g.safe_filename(std) == std, std
    # 2차 Verifier: 모르는 파일명은 이름 없이 <other> + 아는 확장자만
    for name, out in (("PC-HONG.log", "<other>.log"), ("acme/run.out", "<other>.out"), ("cpu-12", "<other>"),
                      ("d3plot_acme", "<other>"), ("binout_kc", "<other>"), ("acme_secret_project.k", "<other>.k"),
                      ("sub/d3hsp", "<other>"), ("node-07.bin", "<other>")):
        assert g.safe_filename(name) == out, name
    assert g.enum("float64", g.DTYPES) == "float64" and g.enum("acme", g.DTYPES) == "other"


def test_probe_logs_counts_and_sanitized_examples():
    logs = {"d3hsp": " *** Warning 1\n N o r m a l    t e r m i n a t i o n\n *** Error opening C:\\cae\\x.k on box7\n",
            "messag": "convergence failure\ncould not connect to license server licsrv01\nwaiting in queue at licsrv01\n"}
    p = g.probe_logs(logs)
    assert p["normal_termination"]["count"] == 1 and p["warning"]["count"] == 1 and p["error"]["count"] == 1
    assert p["convergence"]["examples"] == ["[messag] convergence failure"]
    assert p["license"] == {"count": 1, "examples": []} and p["queue_or_wait"] == {"count": 1, "examples": []}
    assert p["normal_termination"]["forms"] == ["N o r m a l    t e r m i n a t i o n"]
    text = json.dumps(p)
    assert "licsrv01" not in text and "cae" not in text and "box7" not in text


@pytest.mark.parametrize("line, cap", [
    ("     |  Version : mpp d R16.1.0    Date: 06/27/2025    |", {"version": "R16.1.0", "mode": "mpp", "precision": "d"}),
    ("     |  Revision: R16.1-117-g4b5b2b2   Time: 10:00:00  |", {"revision": "R16.1-117-g4b5b2b2"}),
    (" Executing on host cpu-12 with master-3 ... version R16", {"version": "R16"}),
    (" host R740-01 runs ls-dyna version R13.1.1 smp", {"version": "R13.1.1", "mode": "smp"}),
    (" ls-dyna version R9.3.1 on host R2 double precision", {"version": "R9.3.1", "precision": "double"}),
    (" version unknown on node-07", {}),
    # 3차 Verifier N2: 점 없는 R+숫자는 Version·Revision·smp/mpp 문맥 뒤에서만, IPv4 꼴(점 3개)은 받지 않는다
    (" Hostname R740 version", {}),
    (" addr R10.20.30.40 version", {}),
    (" version R10.20.30.40", {}),
    (" LS-DYNA R740 node", {}),
    (" Revision R16 on host R2", {"version": "R16"}),
    (" LS-DYNA version: smp R13 build", {"version": "R13", "mode": "smp"}),
    (" build R16.1 on host R740 (version)", {"version": "R16.1"}),
])
def test_version_line_keeps_only_closed_format_captures(line, cap):
    """2차 Verifier: 버전 줄은 원문을 싣지 않고 닫힌 형식(버전·리비전·smp/mpp·정밀도)만 뽑는다."""
    assert g.version_captures(line) == cap
    p = g.probe_logs({"d3hsp": line + "\n"})["version_line"]
    assert "examples" not in p and p["captures"] == ([cap] if cap else [])
    for bad in ("cpu-12", "master-3", "node-07", "R740", "R2\"", "host", "R10.20"):
        assert bad not in json.dumps(p), bad


def test_finalize_redacts_this_pcs_names_only_in_log_lines_and_keeps_schema():
    m = g.Masker([("host", "master"), ("user", "run"), ("user", "20231234")])
    raw = {"lsdyna": {"available": True, "reason": None},
           "cases": {"bending": {"license_waits": 0, "describe": "run on master",
                                 "logs": {"d3hsp": {"n_lines": 3, "head": ["run on master 20231234 running"]}},
                                 "log_probes": {"warning": {"count": 1, "examples": ["[d3hsp] warning on master"]}}}},
           "config": {"batch_env": {"known": {"MO_NCPU": "placeholder"}, "other_count": 0}, "solver.lsdyna.mode": "smp"},
           "judgement": [{"id": "G3-L", "title": "no license wait observed", "status": "pass", "detail": "no normal run"}]}
    text, leaks = g.finalize(raw, m)
    out = json.loads(text)
    b = out["cases"]["bending"]
    assert leaks == [] and b["describe"] == "run on master"  # 이 도구가 쓴 문구는 그대로
    assert b["logs"]["d3hsp"]["head"] == ["<redacted> on <redacted> running"]
    assert b["log_probes"]["warning"]["examples"] == ["[d3hsp] warning on <redacted>"]
    assert out["config"] == raw["config"] and out["judgement"][0] == raw["judgement"][0]
    assert out["masking"] == {"applied": True, "leak_check": []}
    assert out["judgement"][-1] == {"id": "G3-M", "title": "report masking check", "status": "pass", "detail": "clean"}


@pytest.mark.parametrize("value, kind", [
    ("licsrv.corpnet", "hostname"), ("by 완기", "known_value"), ("C:\\x\\y", "drive_path"), ("fe80::1", "ip_address"),
])
def test_finalize_reports_residue_in_plain_strings(value, kind):
    """규칙표에 없는 필드(`unlisted_field`)와, 규칙표의 필드라도 형식에 맞지 않는 값(`format`)은 막고 잔류 검사도 잡는다."""
    text, leaks = g.finalize({"lsdyna": {"available": True}, "cases": {"x": {"oops": value}}}, _masker())
    assert kind in leaks and "unlisted_field" in leaks and json.loads(text)["judgement"][-1]["status"] == "fail"
    text, leaks = g.finalize({"lsdyna": {"available": True}, "cases": {"x": {"describe": value}}}, _masker())
    assert kind in leaks and "format" in leaks


# ================================================================ 보고서 규칙표(필드별 허용 형식)
def _table_violations(report) -> list:
    """보고서 JSON 을 재귀 순회해, 모든 키가 닫힌 어휘이고 모든 문자열이 규칙표(`FIELD_RULES`)의 경로·형식에 맞는지 본다.
    (`validate_report`와 별도로 시험 쪽에서 순회한다.)"""
    bad = []

    def walk(o, path):
        if isinstance(o, dict):
            for k, v in o.items():
                if not g._key_ok(path, str(k)):  # 닫힌 어휘 + 데이터에서 오는 키는 그 사전의 목록(KEY_RULES)
                    bad.append(("/".join(path), "key"))
                walk(v, path + (str(k),))
        elif isinstance(o, list):
            for v in o:
                walk(v, path + ("#",))
        elif isinstance(o, str):
            rule = g._rule_for(path)
            if rule is None:
                bad.append(("/".join(path), "unlisted_field"))
            elif not rule(o):
                bad.append(("/".join(path), "format"))
        else:
            assert o is None or isinstance(o, (bool, int, float)), path

    walk(report, ())
    return bad


@pytest.mark.parametrize("patch, kind", [
    ({"cases": {"bending": {"note": "R16.1.0"}}}, "unlisted_field"),                   # 표에 없는 문자열 필드
    ({"cases": {"bending": {"state": "normal on cpu-12"}}}, "format"),                 # 열거 밖 값
    ({"cases": {"bending": {"solver_version": "R16 cpu-12"}}}, "format"),              # 닫힌 형식 밖
    ({"cases": {"bending": {"disk": {"largest_files": [{"name": "cpu-12.log"}]}}}}, "format"),
    ({"cases": {"bending": {"log_probes": {"warning": {"examples": ["on master-3"]}}}}}, "format"),
    ({"config": {"batch_env": {"known": {"ACME_LIC": "set"}}}}, "key"),
    ({"config": {"batch_env": {"known": {"MATOBSERVER_G3_MASK": "set"}}}}, "key"),      # 닫힌 어휘여도 그 사전의 목록 밖
    ({"cases": {"bending": {"disk": {"by_kind_bytes": {"acme": 1}}}}}, "key"),
    ({"cases": {"node-07": {"elapsed_s": 1.0}}}, "key"),                               # 닫힌 어휘가 아닌 키
    ({"environment": {"os": "Linux 6.1-acme"}}, "format"),
    ({"cases": {"bending": {"describe": "run on <kimcs>"}}}, "format"),                # 목록 밖 자리표시 꼴
    # (1.7) 9차 권고 3: 출력 규칙 열거 밖 값, 불리언·수 자리에 문자열 주입
    ({"cases": {"compression_region": {"output_rule": "region on cpu-12"}}}, "format"),
    ({"cases": {"compression_region": {"output_rule": "grid"}}}, "format"),
    ({"cases": {"bending": {"judge": {"license_wait_check": {"wait_phrase": "tokens in use on cpu-12"}}}}}, "unlisted_field"),
    ({"cases": {"bending": {"judge": {"license_wait_check": {"license_wait": "true"}}}}}, "unlisted_field"),
    ({"cases": {"bending": {"judge": {"license_wait_pattern_matched": ["queued on master-3"]}}}}, "unlisted_field"),
    ({"cases": {"bending": {"implicit_judge": {"license_acquired_pattern_matched": ["granted"]}}}}, "unlisted_field"),
    ({"cases": {"bending": {"judge": {"license_pattern_hits": ["node-07"]}}}}, "unlisted_field"),
    ({"output_rule_check": {"force_max_rel_error": "0.001 cpu-12"}}, "unlisted_field"),
    ({"output_rule_check": {"node-07": 1.0}}, "key"),
    ({"judgement": [{"id": "G3-R", "status": "pass", "detail": "max force difference nan on cpu-12"}]}, "format"),
])
def test_validate_report_rejects_values_outside_the_table(patch, kind):
    assert kind in {k for _p, k in g.validate_report(patch)} and kind in {k for _p, k in _table_violations(patch)}
    text, leaks = g.finalize(patch, _masker())
    assert kind in leaks and json.loads(text)["judgement"][-1]["status"] == "fail"
    shown = [w for w, _k in g.check_report(patch, [])]
    assert not any(x in " ".join(shown) for x in ("cpu-12", "master-3", "node-07", "ACME", "acme")), shown


def test_tool_vocabulary_has_no_example_names():
    """닫힌 어휘(보고서 검증)와 이 도구의 낱말(민감 조각 제외)은 독스트링을 빼고 만든다 — 설명용 예시 이름이
    닫힌 어휘가 되거나, 같은 이름의 실제 환경 조각이 민감 값에서 빠지지 않게."""
    for name in ("cpu-12", "node-07", "master-3", "acme", "srv01", "kimcs", "hong", "licsrv01", "hanbit", "kc", "zetacorp",
                 "r750", "rnd", "zetaplant", "lic7"):
        assert name not in g._closed_tokens() and name not in g._own_words(), name
    assert {"normal", "termination", "bending", "known_value"} <= g._closed_tokens()


OWN_WORDS_SNAPSHOT = Path(__file__).with_name("g3_own_words.txt")


def test_own_words_snapshot():
    """9차 권고 2: `_own_words`(같은 이름의 경로·환경 조각·배치 인자를 민감 값에서 빼는 이 도구의 낱말) 스냅샷. 목록이 바뀌면
    실패한다 — 낱말이 늘면 그 이름의 조각이 가려지지 않으므로, 보고서 키·문구로 꼭 필요한지 보고 스냅샷 파일을 고쳐 의도적으로
    갱신한다(실패 메시지에 늘고 준 낱말이 나온다)."""
    lines = OWN_WORDS_SNAPSHOT.read_text(encoding="utf-8").splitlines()
    want = [ln for ln in lines if ln and not ln.startswith("#")]
    got = sorted(g._own_words())
    added, removed = sorted(set(got) - set(want)), sorted(set(want) - set(got))
    assert not added and not removed, f"_own_words changed (update {OWN_WORDS_SNAPSHOT.name} deliberately): " \
                                      f"added {added}, removed {removed}"
    assert want == got  # 정렬·중복 없음
    # 1.7 증가분(보고서 키·판정 문구의 낱말)만 남는다
    assert {"region", "acquired", "curve", "both", "normally", "difference", "dx", "fraction"} <= set(got)


@pytest.mark.parametrize("word", ["stable", "4g", "1f", "toe", "fit", "maxsize", "ensure", "metavar", "help", "store_true"])
def test_vocabulary_skips_format_specs_call_options_and_read_only_config_keys(word):
    """9차 권고 2: 문자열 상수 추출 규칙 — f-문자열 서식 지정자(`{x:.4g}`), dict()·update() 밖 호출의 키워드 인자 이름·값
    (`np.argsort(kind="stable")`, `json.dumps(ensure_ascii=...)`, argparse `help=`), 계산에만 읽는 설정 키(`_RULE_KEYS` —
    toe, fit)는 어휘가 아니다."""
    assert word not in g._own_words() and word not in g._closed_tokens()
    assert "kind" not in g._closed_tokens()  # 키워드 이름 `kind=`(own_words 의 kind 는 보고서 키 by_kind_bytes 에서)
    assert {"wait_phrase", "acquired_phrase", "license_wait"} <= g._closed_tokens()  # .update(키=…)의 키는 어휘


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
    assert u["largest_files"][-1] == {"name": "<other>", "bytes": 1}  # 모르는 파일명은 싣지 않는다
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
    # (1.7) G3-R(출력 규칙 비교)는 grid_min·region 두 케이스가 없으면 판정 불가(info)
    assert st == {**{k: "pass" for k in ("G3-V", "G3-T1", "G3-T2", "G3-B", "G3-I", "G3-S", "G3-L", "G3-D")}, "G3-R": "info"}


@pytest.mark.parametrize("item, cases", [
    ("G3-V", {"bending": _case(solver_version=None)}),
    ("G3-V", {"bending": _case(solver_version="other")}),                 # 버전 꼴이 아닌 문자열만 잡힘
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
    with pytest.raises(SystemExit) as e:  # --label 은 고정 선택지만
        g.main(["--config", str(cfg), "--label", "bad label!"], out_root=root)
    assert e.value.code == 2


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


def test_cli_exit_3_names_field_and_kind_of_name_but_never_the_value(tmp_path, capsys, monkeypatch):
    root = tmp_path / "g3"
    monkeypatch.setenv("USERNAME", "20231234")
    leaky = {"schema": g.REPORT_SCHEMA, "lsdyna": {"available": True, "reason": None},
             "cases": {"bending": {"describe": "steps 20231234", "state": "normal"}}, "config": {}, "judgement": []}
    monkeypatch.setattr(g, "collect", lambda *a, **k: leaky)
    rc = g.main(["--config", str(_fake_cfg_file(tmp_path)), "--out", str(root / "r.json")], out_root=root)
    out = capsys.readouterr().out
    assert rc == 3 and "field cases/bending/describe: known_value (equals this PC's user name)" in out
    assert "20231234" not in out and not (root / "r.json").exists()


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


def test_cli_mask_file_refuses_the_input_as_output(tmp_path, capsys):
    root = tmp_path / "g3"
    root.mkdir()
    src = root / "pytest_raw.txt"
    src.write_text("rootdir: C:\\Users\\kc\\x\n", encoding="utf-8")
    assert g.main(["--mask-file", str(src), "--out", str(src), "--overwrite"], out_root=root) == 2
    assert src.read_text(encoding="utf-8") == "rootdir: C:\\Users\\kc\\x\n"  # 원본을 지우거나 덮어쓰지 않았다
    assert "different file" in capsys.readouterr().out


#: pytest 출력 쪽 비차단 권고 재현: 2자 사용자명+밑줄, 전각·제로폭, 목록 밖 최상위 도메인 FQDN, 확장자 없는 상대 경로
PYTEST_REPRO = [
    ("E   AssertionError: assert 'kc_work' == 'x'", ["kc_work", "kc"], ["<user>_work"]),
    ("E   kc-work and KC.", ["kc-work", "kc."], ["<user>-work"]),
    ("user \uff4b\uff43 on \uff21\uff23\uff2d\uff25\uff23\uff2f\uff32\uff30 done", ["\uff4b", "ACME"], ["<user>", "<domain>"]),
    ("user k\u200bc and AC\u200dMECORP", ["k\u200bc", "ACME"], ["<user>", "<domain>"]),
    ("hosts srv01.rnd.acmecorp and lic.cae.acme-internal up", ["srv01", "rnd", "acmecorp", "acme-internal"], ["<host>", "up"]),
    ("see acme/dept/run and N/mm/s", ["acme", "dept"], ["<path>", "N/mm/s"]),
    ("sync C:\\Users\\kc\\OneDrive - Hanbit Tech\\x.k", ["Hanbit", "OneDrive"], ["<path>.k"]),
    ("synced to Hanbit Tech today", ["Hanbit"], ["<redacted>", "today"]),
    ("client WS-HONG01 connected", ["WS-HONG01"], ["<host>"]),
]


@pytest.mark.parametrize("raw, absent, present", PYTEST_REPRO)
def test_mask_pytest_output_advisories(raw, absent, present):
    env = {"USERNAME": "kc", "USERDOMAIN": "ACMECORP", "CLIENTNAME": "WS-HONG01",
           "OneDriveCommercial": "C:\\Users\\kc\\OneDrive - Hanbit Tech"}
    m = g.default_masker(env=env)
    text, _n, left = g.mask_text_checked(raw, m)
    for a in absent:
        assert a.lower() not in text.lower(), text
    for x in present:
        assert x in text, text
    assert left == [] and g.find_leaks(raw.split("\n"), m.sensitive), raw


@pytest.mark.parametrize("raw", [
    "lasso.dyna.binout.Binout matobserver.solvers.lsdyna.runner.SolverUnavailable np.testing.assert_allclose",
    "concurrent.futures.process.BrokenProcessPool importlib.metadata.version os.path.join",
    "platform linux -- Python 3.13.18, pytest-9.1.1, pluggy-1.6.0 conftest.py R16.1.0 0.6.0",
    "tests/unit/solvers_lsdyna/test_adapter.py::test_x PASSED tests/unit/scripts and/or input/output",
])
def test_mask_pytest_output_keeps_module_paths_files_and_versions(raw):
    m = _masker()
    assert m.text(raw) == raw and _clean(raw, m) == []


def test_cli_mask_file_also_masks_cwd_repo_clientname_and_onedrive(tmp_path, monkeypatch):
    root = tmp_path / "g3"
    work = tmp_path / "Hanbit_CAE_team" / "matobserver_clone"
    work.mkdir(parents=True)
    monkeypatch.chdir(work)
    monkeypatch.setenv("CLIENTNAME", "WS-HONG01")
    monkeypatch.setenv("OneDriveCommercial", str(tmp_path / "OneDrive - Daejin Precision"))
    monkeypatch.setattr(g, "REPO", tmp_path / "Hanbit_CAE_team" / "matobserver_clone")
    src = tmp_path / "raw.txt"
    src.write_text("cwd Hanbit_CAE_team / matobserver_clone from WS-HONG01, sync Daejin Precision\n", encoding="utf-8")
    assert g.main(["--mask-file", str(src), "--out", str(root / "m.txt")], out_root=root) == 0
    text = (root / "m.txt").read_text(encoding="utf-8")
    for bad in ("Hanbit", "matobserver_clone", "WS-HONG01", "Daejin"):
        assert bad not in text, text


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
    raw = g.collect(cfg, work, dense=False, log_excerpts=True, label="rerun")
    assert raw["lsdyna"]["available"] is True and raw["lsdyna"]["version"] == "R13.1.1 SMP d" and raw["label"] == "rerun"
    # (1.7) region 케이스는 균일 케이스보다 스텝이 적어 --skip-dense(dense=False)와 무관하게 돈다
    assert list(raw["cases"]) == ["error_deck", "bending", "compression", "compression_region"]
    region_steps = round(836 / g.rule_dx_ratio(cfg, "region", g.DENSE_ELASTIC_FRACTION))
    for name, rule, steps in (("bending", "uniform", 836), ("compression", "uniform", 836),
                              ("compression_region", "region", region_steps)):
        c = raw["cases"][name]
        assert c["state"] == "normal" and c["mode_used"] == "implicit" and not c["fallback_used"], c
        assert c["output_rule"] == rule
        assert c["binout"]["required_missing"] == {} and c["binout"]["blocks"]["rcforc"]["side"]["values"]
        assert c["extract"]["ok"] and c["extract"]["n_points"] > 20
        assert c["steps"]["min_steps_from_dtmax"] == steps and c["disk"]["by_kind_bytes"]["binout"] > 0
        assert c["started_utc"] <= c["ended_utc"] and "solver_log" in c["first_file_s"]
        assert c["logs"]["d3hsp"]["head"] and c["log_probes"]["normal_termination"]["count"] >= 1
        assert c["judge"] == {"verdict": "normal", "phrase_matched": True, "version": "R13.1.1 SMP d",
                              "license_pattern_hits": [0, 0, 0, 0, 0],
                              # (1.7, G3-16) 대기·획득 문구 설정이 비면(기본) 불리언 목록은 비고 분류 항목은 null
                              "license_wait_pattern_matched": [], "license_acquired_pattern_matched": [],
                              "license_wait_check": {"wait_phrase": None, "acquired_phrase": None,
                                                     "output_steps": steps + 1, "license_wait": None}}
        assert c["log_probes"]["version_line"]["captures"] == [{"version": "R13.1.1", "mode": "smp", "precision": "d"}]
        assert "termination_message" not in c and "warnings" not in c  # 자유 텍스트 필드는 없다
    assert raw["output_rule_check"]["force_max_rel_error"] is None  # grid_min(dense) 케이스가 없으면 비교 없음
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
    assert out["config"]["batch_env"] == {"known": {"MO_NCPU": "placeholder"}, "other_count": 0}
    assert g.validate_report(out) == [] and _table_violations(out) == []


def test_cli_with_fake_solver_writes_report_and_keeps_it(tmp_path, capsys):
    """보고서를 쓴 뒤 실행 폴더를 지워도 보고서는 남는다."""
    root = tmp_path / "g3"
    rc = g.main(["--config", str(_fake_cfg_file(tmp_path)), "--only", "error", "--out", str(root / "r.json")], out_root=root)
    assert rc == 0 and (root / "r.json").is_file()
    rep = json.loads((root / "r.json").read_text(encoding="utf-8"))
    assert list(rep["cases"]) == ["error_deck"] and rep["masking"]["leak_check"] == []
    assert str(tmp_path) not in capsys.readouterr().out


#: 2차 Verifier 재현 입력(전부 환경에 없는 값 — find_leaks 가 아니라 보고서 구조가 막아야 한다)
VERIFIER2_LOG_LINES = [
    " Executing on host cpu-12 with master-3 ... version R16",
    " Executing on host node-07 (linux-x64-01) host-1 version R16.1.0",
    " *** Warning 21 memory on node-07 cpu-12 kc_work",
    " *** Warning 22 penetration on host-1 master-3 at 10.1.2.3 and fe80::1",
    " problem cycle = 5 on master-3 user kc",
    " elapsed time on cpu-12.rnd.acmecorp in /home/kc/proj and C:\\Users\\kc\\x.k",
    " implicit step on linux-x64-01 serial 1234567890",
    "     |  Licensed to: ACME Advanced Institute       |",
    "     |  Hostname : cpu-12                          |",
    " reformation retry on node-07 by acme_secret 31010@licsrv01",
]
VERIFIER2_FILES = {"PC-HONG_report.bin": 3_000_000, "acme_secret_project.k": 2_900_000, "cpu-12.log": 2_800_000,
                   "d3plot_acme": 2_700_000, "binout_kc": 2_600_000, "node-07": 2_500_000, "d3plot01": 2_400_000}
VERIFIER2_ENV = {"ACME_SITE_LIC": "x", "CORP_PROXY_HOST": "proxy01", "kc_work_dir": "", "MO_ACME_PROJ": "y",
                 "MO_NCPU": "{ncpu}", "LSTC_LICENSE": "network", "OMP_NUM_THREADS": "1"}
VERIFIER2_ABSENT = ("cpu-12", "master-3", "node-07", "linux-x64-01", "host-1", "acme", "corp", "proxy", "kc_work", "pc-hong",
                    "secret", "10.1.2.3", "fe80", "licsrv", "31010", "1234567890", "/home", "\\\\", "@", "binout_kc",
                    "d3plot_acme", "institute", "hanbit")


def _wrapped_fake_cfg(tmp_path, lines, files, batch_env) -> Path:
    """가짜 솔버를 감싼 배치 스크립트: 원래 출력에 재현 줄(d3hsp·messag 앞, stdout)과 큰 파일을 더한다."""
    ss = g.load_support()
    d = tmp_path / "wrap"
    d.mkdir()
    (d / "inject.json").write_text(json.dumps({"lines": lines, "files": files}), encoding="utf-8")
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
        "for fname, size in inj['files'].items():\n"
        "    (d / fname).write_bytes(b'x' * size)\n"
        "print(head, flush=True)\n"
        "sys.exit(rc)\n", encoding="utf-8")
    cfg = tmp_path / "c.yaml"
    env = "".join(f"      {k}: '{v}'\n" for k, v in batch_env.items())
    cfg.write_text("solver:\n  poll_interval_s: 0.05\n  kill_grace_s: 1.0\n  run_timeout_s: 60\n"
                   "  license_retry:\n    interval_s: 0.1\n    max_wait_s: 0.35\n"
                   "  lsdyna:\n    script: '" + wrapper.as_posix() + "'\n    batch_command: ['"
                   + Path(sys.executable).as_posix() + "', '{script}', 'i={main}']\n    batch_env:\n" + env, encoding="utf-8")
    return cfg


def test_cli_end_to_end_with_verifier2_inputs_writes_a_closed_report(tmp_path, capsys, monkeypatch):
    """2차 Verifier 재현: 낱말+숫자 꼴 호스트명이 든 로그 줄, 고정 목록 밖 batch_env 이름, 모르는 파일명 —
    환경에 없는 값이라 잔류 검사로는 못 잡는다. 보고서는 종료 코드 0으로 쓰이되 그 값은 하나도 없어야 한다."""
    monkeypatch.setenv("USERNAME", "kc")
    monkeypatch.setenv("USERDOMAIN", "HANBIT")
    root = tmp_path / "g3"
    cfg = _wrapped_fake_cfg(tmp_path, VERIFIER2_LOG_LINES, VERIFIER2_FILES, VERIFIER2_ENV)
    rc = g.main(["--config", str(cfg), "--skip-dense", "--log-excerpts", "--label", "rerun", "--keep-workdir",
                 "--out", str(root / "r.json")], out_root=root)
    printed = capsys.readouterr().out
    assert rc == 0, printed
    text = (root / "r.json").read_text(encoding="utf-8")
    rep = json.loads(text)
    for bad in VERIFIER2_ABSENT:
        assert bad not in text.lower(), bad
    assert g.validate_report(rep) == [] and _table_violations(rep) == []
    assert rep["masking"]["leak_check"] == [] and list(rep["cases"]) == ["error_deck", "bending", "compression",
                                                                         "compression_region"]
    b = rep["cases"]["bending"]
    # 1. 버전 줄은 닫힌 형식 캡처만, 그 밖의 예시 줄에서 이름+번호 꼴은 <redacted>
    assert {"version": "R16"} in b["log_probes"]["version_line"]["captures"]
    assert "examples" not in b["log_probes"]["version_line"]
    assert b["log_probes"]["warning"]["examples"] and all("<redacted>" in e for e in b["log_probes"]["warning"]["examples"])
    assert any("<redacted>" in ln for ln in b["logs"]["d3hsp"]["head"])
    # 2. batch_env 이름은 고정 목록만, 나머지는 개수만
    assert rep["config"]["batch_env"] == {"known": {"LSTC_LICENSE": "set", "MO_NCPU": "placeholder", "OMP_NUM_THREADS": "set"},
                                          "other_count": 4}
    # 3. 모르는 파일명은 <other>(+확장자), 표준 이름(d3plot01)은 그대로
    names = [f["name"] for f in b["disk"]["largest_files"]]
    assert names[:7] == ["<other>", "<other>.k", "<other>.log", "<other>", "<other>", "<other>", "d3plot01"], names
    for bad in VERIFIER2_ABSENT:
        assert bad not in printed.lower(), bad


@pytest.mark.parametrize("name", ["run", "lsdyna", "SMP", "an", "in", "ok", "d"])
def test_cli_short_names_that_are_tool_words_do_not_block_the_report(tmp_path, capsys, monkeypatch, name):
    """사용자명·도메인이 이 도구의 어휘 낱말이거나 한 글자여도 정상 보고서는 막히지 않는다(종료 코드 0).
    로그에서 온 줄에서는 그 낱말을 가린다."""
    for var in ("USERNAME", "USERDOMAIN", "COMPUTERNAME"):
        monkeypatch.setenv(var, name)
    root = tmp_path / "g3"
    rc = g.main(["--config", str(_fake_cfg_file(tmp_path)), "--only", "error,bending", "--log-excerpts",
                 "--out", str(root / "r.json")], out_root=root)
    out = capsys.readouterr().out
    assert rc == 0, out
    rep = json.loads((root / "r.json").read_text(encoding="utf-8"))
    assert rep["masking"]["leak_check"] == [] and rep["lsdyna"]["version"] == "R13.1.1 SMP d"
    assert g.validate_report(rep) == []
    lines = [ln for c in rep["cases"].values() for lg in (c.get("logs") or {}).values() for ln in lg.get("head", [])]
    assert lines and not any(re.search(rf"(?<![0-9A-Za-z]){re.escape(name)}(?![0-9A-Za-z])", ln, re.I) for ln in lines)


def test_dense_case_follows_engine_interval_rule(tmp_path):
    """조밀(grid_min)·region 케이스의 출력 간격 = 엔진 함수 `output_dx`(testspec.md §5.3)가 정한 간격(균일 간격 대비 비)."""
    ss = g.load_support()
    cfg = ss.fake_config()
    specs = {c["name"]: c for c in g.build_cases(ss, cfg, tmp_path, None, True)}
    assert list(specs) == ["bending", "compression", "compression_dense", "compression_region"]
    assert [specs[n]["output_rule"] for n in specs] == ["uniform", "uniform", "grid_min", "region"]
    base, _ = specs["compression"]["make"]()
    # grid_min: Ω1 점 수가 하한 elastic_min_points(30)로 올라가 Δx_Ω1 = f·X_u/29 이 지배(1.6 규칙)
    # region: Δx_out = min(Δx_Ω2/k, (x_e − X_l)/n_e) — Δx_Ω2 = (1 − f)·X_u/170, k·f·X_u/n_e = 4·0.03/20 → Ω2 간격이 지배
    f = g.DENSE_ELASTIC_FRACTION
    for name, ratio in (("compression_dense", f * 199 / 29), ("compression_region", (1 - f) / 170 * 199)):
        c, _ = specs[name]["make"]()
        assert c.output.dt_max_s == pytest.approx(base.output.dt_max_s * ratio), name
        assert c.engine_params_si["implicit"]["mo_dtmax"] == pytest.approx(
            base.engine_params_si["implicit"]["mo_dtmax"] * ratio), name
    assert [c["name"] for c in g.build_cases(ss, cfg, tmp_path, ["bending"], True)] == ["bending"]
    assert [c["name"] for c in g.build_cases(ss, cfg, tmp_path, None, False)] == ["bending", "compression",
                                                                                  "compression_region"]


def test_rule_dx_ratio_follows_engine_settings():
    """간격 규칙은 엔진 함수가 정한다: n_e 적용값(max(설정값, 4·toe_fit_min_points))·Ω1 하한·굽힘 비율에서 두 규칙 같음."""
    ss = g.load_support()
    f = g.DENSE_ELASTIC_FRACTION
    # n_e 를 크게 하면 region 의 Ω1 항 k·f/n_e 가 지배한다
    big = ss.fake_config(**{"alignment.output_elastic_min_steps": 600})
    assert g.rule_dx_ratio(big, "region", f) == pytest.approx(4 * f / 600 * 199)
    # 설정값이 4·toe_fit_min_points 보다 작으면 적용값은 하한(4·6 = 24)
    small = ss.fake_config(**{"alignment.output_elastic_min_steps": 1, "alignment.toe_fit_min_points": 6})
    assert g.rule_dx_ratio(small, "region", f) == pytest.approx(min((1 - f) / 170, 4 * f / 24) * 199)
    # 굽힘 G2 픽스처 비율(Ω1 ≥ 하한)에서는 두 규칙이 같은 간격(O-43)
    cfg = ss.fake_config()
    assert g.rule_dx_ratio(cfg, "grid_min", g.BENDING_ELASTIC_FRACTION) == g.rule_dx_ratio(cfg, "region",
                                                                                          g.BENDING_ELASTIC_FRACTION)


def _rule_curves(f_g, f_r, x_u=0.003):
    """비교용 합성 곡선: grid_min 은 촘촘한 출력, region 은 성긴 출력(같은 함수에서 뽑음)."""
    import numpy as np

    xg = np.linspace(0.0, 1.05 * x_u, 4061)
    xr = np.linspace(0.0, 1.05 * x_u, 737)
    return {"compression_dense": (list(xg), list(f_g(xg)), x_u), "compression_region": (list(xr), list(f_r(xr)), x_u)}


def test_output_rule_check_numbers():
    """F-δ 차 = 엔진 격자 위 |ΔF| 최대 / 최대 하중, 초기 강성 차 = Ω1 격자 직선 맞춤 기울기 비 − 1."""
    import numpy as np

    ss = g.load_support()
    cfg = ss.fake_config()
    cases = {"compression_dense": {"state": "normal", "steps": {"n_steps": 4100, "min_steps_from_dtmax": 4060},
                                   "elapsed_s": 9.0},
             "compression_region": {"state": "normal", "steps": {"n_steps": 750, "min_steps_from_dtmax": 736},
                                    "elapsed_s": 2.0}}
    x_e = g.DENSE_ELASTIC_FRACTION * 0.003

    def bilinear(x):
        return np.where(x <= x_e, 1e6 * x, 1e6 * x_e + 1e5 * (x - x_e))

    same = g.output_rule_check(cases, _rule_curves(bilinear, bilinear), cfg)
    # 같은 함수라도 region 의 성긴 출력은 꺾임 근처 선형 보간 차만큼 다르다(이것이 측정하려는 값)
    assert 0 < same["force_max_rel_error"] < 1e-3 and abs(same["initial_stiffness_rel_error"]) < 1e-3
    assert (same["steps_grid_min"], same["steps_region"], same["output_steps_region"]) == (4100, 750, 736)
    assert same["bending_same_interval"] is True and same["force_limit"] == g.FORCE_RULE_LIMIT
    off = g.output_rule_check(cases, _rule_curves(bilinear, lambda x: bilinear(x) * 1.01), cfg)
    assert off["force_max_rel_error"] == pytest.approx(0.01, abs=1e-3)
    assert off["initial_stiffness_rel_error"] == pytest.approx(0.01, abs=1e-3)
    # 한쪽이 정상 종료가 아니거나 곡선이 없으면 비교 수치 없음
    bad = dict(cases, compression_region={"state": "timeout"})
    assert g.output_rule_check(bad, _rule_curves(bilinear, bilinear), cfg)["force_max_rel_error"] is None
    assert g.output_rule_check(cases, {}, cfg)["initial_stiffness_rel_error"] is None


def _rule_cases():
    return {"compression_dense": _case(steps={"n_steps": 4100, "min_steps_from_dtmax": 4060}, elapsed_s=9.0),
            "compression_region": _case(steps={"n_steps": 750, "min_steps_from_dtmax": 736}, elapsed_s=2.0)}


def _no_nan(text: str):
    """표준 JSON 인가(`NaN`·`Infinity` 없음)."""
    def bad(c):
        raise AssertionError(f"non-standard JSON constant {c}")

    return json.loads(text, parse_constant=bad)


@pytest.mark.parametrize("which, value, idx", [
    ("compression_region", float("nan"), [200]),                 # 9차 재현: region 곡선 y[200] = NaN
    ("compression_region", float("nan"), list(range(200, 260))),  # 격자점에 걸리는 NaN 구간
    ("compression_region", float("inf"), [200]),
    ("compression_dense", float("nan"), [100]),                 # grid_min 곡선 NaN → 기울기 NaN 이 JSON 에 실리던 경우
    ("compression_dense", float("-inf"), list(range(100, 400))),
])
def test_output_rule_check_non_finite_curves_are_not_measured(which, value, idx):
    """9차 권고 1: 곡선에 NaN·inf 가 있으면 비교 수치는 null, G3-R 은 info 「not measured」(문구에 nan·inf 없음 → 규칙표
    통과), 보고서 JSON 에 NaN·Infinity 가 없다."""
    import numpy as np

    ss = g.load_support()
    cfg = ss.fake_config()
    curves = _rule_curves(lambda x: 1e6 * x, lambda x: 1e6 * x)
    x, y, x_u = curves[which]
    y = np.array(y)
    y[idx] = value
    curves[which] = (x, list(y), x_u)
    cases = _rule_cases()
    chk = g.output_rule_check(cases, curves, cfg)
    assert chk["force_max_rel_error"] is None and chk["initial_stiffness_rel_error"] is None
    assert chk["steps_grid_min"] == 4100 and chk["elapsed_s_region"] == 2.0  # 나머지 수치는 남는다
    rep = {**_report(**cases), "output_rule_check": chk}
    item = {i["id"]: i for i in g.judge_report(rep)}["G3-R"]
    assert item["status"] == "info" and "not measured" in item["detail"] and g.closed_text(item["detail"])
    assert not re.search(r"(?i)\b(nan|inf)\b", item["detail"]), item["detail"]
    rep["judgement"] = g.judge_report(rep)
    assert g.validate_report({"judgement": rep["judgement"], "output_rule_check": chk}) == []
    text, leaks = g.finalize(rep, g.Masker([]))
    out = _no_nan(text)
    assert leaks == [] and out["output_rule_check"]["initial_stiffness_rel_error"] is None


def test_judge_and_finalize_turn_non_finite_numbers_into_null():
    """9차 권고 1: 손댄·옛 보고서의 NaN·inf 수(비교 수치·스텝·시간·설정·에너지)는 판정 문구에서 None/「not measured」, JSON 에서
    null — `allow_nan=False`로 써도 실패(종료 코드 1)하지 않는다."""
    nan, inf = float("nan"), float("inf")
    cases = _rule_cases()
    cases["compression_region"]["elapsed_s"] = inf
    cases["compression_dense"]["steps"] = {"n_steps": 4100, "min_steps_from_dtmax": nan}
    cases["compression_dense"]["extract"] = {"ok": True, "energy": {"kinetic_energy": nan}, "force_max_N": -inf}
    rep = {**_report(**cases), "output_rule_check": {"force_max_rel_error": nan, "initial_stiffness_rel_error": inf,
                                                     "dx_ratio_region": inf, "steps_grid_min": nan,
                                                     "elapsed_s_region": inf, "bending_same_interval": True}}
    rep["config"] = {"budget.default_max_evaluations": nan, "alignment.output_oversample": inf}
    items = {i["id"]: i for i in g.judge_report(rep)}
    for k in ("G3-R", "G3-S", "G3-D"):
        assert g.closed_text(items[k]["detail"]) and not re.search(r"(?i)\b(nan|inf)", items[k]["detail"]), items[k]
    assert items["G3-R"]["status"] == "info" and "max force difference not measured" in items["G3-R"]["detail"]
    rep["judgement"] = list(items.values())
    text, _leaks = g.finalize(rep, g.Masker([]))
    out = _no_nan(text)
    assert out["output_rule_check"]["force_max_rel_error"] is None and out["output_rule_check"]["dx_ratio_region"] is None
    assert out["cases"]["compression_dense"]["extract"] == {"ok": True, "energy": {"kinetic_energy": None},
                                                            "force_max_N": None}
    assert out["config"] == {"budget.default_max_evaluations": None, "alignment.output_oversample": None}
    assert g.finite_json({"a": [1, True, 2.5, nan, "x", None]}) == {"a": [1, True, 2.5, None, "x", None]}
    assert g._num(nan) is None and g._num(True) is None and g._num("1") is None and g._num(3) == 3


def test_config_summary_numbers_are_finite():
    """설정의 수가 NaN·inf(YAML `.nan`·`.inf`)여도 설정 요약에는 null."""
    class Cfg:
        def get(self, key):
            return {"solver.lsdyna.ncpu": float("nan"), "alignment.grid_points": float("inf"),
                    "budget.default_max_evaluations": 120}.get(key)

    out = g.config_summary(Cfg())
    assert out["solver.lsdyna.ncpu"] is None and out["alignment.grid_points"] is None
    assert out["budget.default_max_evaluations"] == 120


@pytest.mark.parametrize("err, status", [(0.001, "pass"), (0.0051, "fail"), (None, "info")])
def test_judge_output_rule_item(err, status):
    rep = _report(bending=_case(), compression=_case())
    rep["output_rule_check"] = {"force_max_rel_error": err, "initial_stiffness_rel_error": 0.0, "steps_grid_min": 4100,
                                "steps_region": 750, "bending_same_interval": True}
    items = {i["id"]: i for i in g.judge_report(rep)}
    assert items["G3-R"]["status"] == status and g.closed_text(items["G3-R"]["detail"])
    # 두 케이스가 정상 종료했는데 차가 없으면(곡선 없음·NaN) 수치는 싣고 차는 「not measured」
    rep = _report(**_rule_cases())
    rep["output_rule_check"] = {"force_max_rel_error": err, "initial_stiffness_rel_error": None, "steps_grid_min": 4100}
    item = {i["id"]: i for i in g.judge_report(rep)}["G3-R"]
    assert item["status"] == status and g.closed_text(item["detail"]) and "steps grid_min 4100" in item["detail"]
    assert ("max force difference not measured" in item["detail"]) == (err is None)


def test_collect_output_rule_comparison_with_fake_solver(tmp_path):
    """grid_min(조밀)·region 두 케이스를 가짜 솔버로 돌려 비교 항목(G3-R)이 보고서 규칙표·잔류 검사를 통과한다."""
    ss = g.load_support()
    cfg = ss.fake_config()
    work = tmp_path / "work"
    raw = g.collect(cfg, work, only=["compression_dense", "compression_region"], error_deck=False)
    assert list(raw["cases"]) == ["compression_dense", "compression_region"]
    chk = raw["output_rule_check"]
    assert chk["output_steps_grid_min"] > 5 * chk["output_steps_region"]  # 1.6 규칙은 Ω1 격자 간격이 전 구간을 지배
    assert chk["force_max_rel_error"] <= g.FORCE_RULE_LIMIT and abs(chk["initial_stiffness_rel_error"]) < 1e-3
    assert {i["id"]: i["status"] for i in raw["judgement"]}["G3-R"] == "pass"
    text, leaks = g.finalize(raw, g.default_masker(env=ENV, cfg=cfg, extra_values=[str(work)]))
    assert leaks == [] and str(tmp_path) not in text
    out = json.loads(text)
    assert g.validate_report(out) == [] and _table_violations(out) == []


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


@pytest.mark.parametrize("name", ["g3_collect.bat", "g3_pytest.bat"])
def test_windows_wrappers_echo_no_path_inside_blocks(name):
    """괄호 블록 안의 echo 에 경로 변수(%~dp0, %CD% 등)가 있으면 경로에 `)`가 들었을 때 블록이 깨진다."""
    depth = 0
    for line in (WIN / name).read_bytes().decode("ascii").split("\r\n"):
        body = line.strip()
        if depth and body.lower().startswith("echo"):
            assert "%~" not in body and "%CD%" not in body.upper() and "%MATOBSERVER_CONFIG%" not in body.upper(), line
        if not body.lower().startswith("rem"):
            depth += body.count("(") - body.count(")")


def test_g3_pytest_bat_never_leaves_an_old_masked_file():
    text = (WIN / "g3_pytest.bat").read_bytes().decode("ascii")
    delete = text.index(r'del "data\g3\pytest_lsdyna.txt"')
    run = text.index("-m pytest -m lsdyna")
    mask = text.index("--mask-file")
    assert delete < run < mask and "--overwrite" in text[mask:]


# ================================================================ 3차 Verifier: 점 표기 가운데 마디·호스트 자리·날짜·버전 꼴·예외
#: B1 재현 환경: NetBIOS 도메인 + DNS 도메인(가운데 마디가 회사명) + `포트@호스트`(호스트가 버전 꼴)
B1_ENV = {"USERDOMAIN": "RND", "USERDNSDOMAIN": "RND.ZETACORP.LOCAL", "LSTC_LICENSE_SERVER": "31010@r750"}
B1_LINES = ["connect to zetacorp refused", "ok ZETACORP build", "connect to r750 refused"]
#: 드문 꼴: 낱말 중간 ANSI 색 코드, 보이지 않는 문자(U+3164·U+17B4·U+200B), JSON \u 이스케이프
RARE_LINES = ["build zeta\x1b[31mcorp\x1b[0m done", "ok ZETA\u3164CORP x", "ok zeta\u17b4corp y", "ok r\u200b750 z",
              'json "\\u007aetacorp" and "\\u0072750" end']
B1_ABSENT = ("zetacorp", "r750")
#: N1 날짜·시각(한국어 Windows %DATE%·%TIME% 포함)과 N2 버전 꼴 오인 줄
DATE_LINES = ["2026-12-02 (수) 10:00:00.12 started", " Date: 2026.12.02  Time: 오후 3:04:05",
              " started at 2026-12-02T10:00:00+09:00, Wed Dec 02 10:00:00 2026"]
VERSIONISH_LINES = [" Hostname R740 version", " addr R10.20.30.40 version"]


def _set_env(monkeypatch, env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)


def test_collect_sensitive_dotted_middle_labels_and_host_positions():
    """B1: 점 표기 값은 통째로·첫 마디와 3자 이상 마디 모두(일반 접미사 제외), `포트@호스트`의 호스트는 버전 꼴이어도."""
    vals = {v.lower(): label for label, v in g.collect_sensitive(B1_ENV, probe_machine=False)}
    assert vals["rnd.zetacorp.local"] == vals["zetacorp"] == vals["rnd"] == "domain"
    assert vals["r750"] == g.DERIVED and "local" not in vals and "31010" not in vals
    assert g._pieces("27000@lic7.cae.zetacorp.co.kr") == ["lic7.cae.zetacorp.co.kr", "lic7", "cae", "zetacorp"]
    assert g._pieces("r750:1055") == ["r750"] and g._pieces("https://r750:8443/api") == ["r750"]
    assert "r750" not in g._pieces(r"D:\LSDYNA\R16.1.0\v241\r750\x.k")  # 경로 속 버전 꼴은 호스트 자리가 아니면 뺀다(한계)


def test_collect_sensitive_machine_fqdn_labels(monkeypatch):
    """B1: 이 PC의 FQDN(socket.getfqdn)도 첫 마디와 가운데 마디를 같은 라벨(host)로 넣는다."""
    monkeypatch.setattr(g.socket, "getfqdn", lambda: "ws01.rnd.zetacorp.local")
    monkeypatch.setattr(g.socket, "gethostname", lambda: "ws01")
    vals = {(label, v) for label, v in g.collect_sensitive({}, probe_machine=True)}
    assert {("host", "ws01.rnd.zetacorp.local"), ("host", "ws01"), ("host", "rnd"), ("host", "zetacorp")} <= vals
    assert not {v for _l, v in vals} & {"local", "LOCAL"}


def test_collect_sensitive_whole_values_of_license_server_key_variables():
    """N4: 이름에 LIC·SERVER·HOST·TOKEN·KEY·SECRET·PASS가 든 환경변수(표준 밖 이름 포함)는 값 전체도 넣는다."""
    env = {"LSDYNA_LIC": "27000@lic7.cae.zetacorp.co.kr", "SITE_KEY": "zk-9f8e", "LIC_SRV": "r750:1055",
           "MY_PASS": "hunter2", "X_SERVER_PORT": "31010", "LSTC_LICENSE": "network", "SITE_NAME": "zetaplant",
           "LIC_HEAD": "31010@head"}
    vals = {v.lower() for _label, v in g.collect_sensitive(env, probe_machine=False)}
    assert {"27000@lic7.cae.zetacorp.co.kr", "lic7", "cae", "zetacorp", "zk-9f8e", "r750:1055", "r750", "hunter2",
            "31010@head"} <= vals
    # 포트·흔한 낱말·2자 마디는 넣지 않고, 이름이 목록에 없는 변수(SITE_NAME)는 한계로 남는다. 서버 이름 변수(LIC_HEAD)의
    # 값은 이 도구의 낱말(head)이어도 넣는다(9차 권고 2 — 서버·노드 이름에는 도구 어휘 예외가 없다)
    assert not vals & {"31010", "network", "co", "kr", "1055", "27000", "zetaplant"}
    assert "head" in vals


@pytest.mark.parametrize("raw, norm", [
    ("zeta\x1b[31mcorp\x1b[0m", "zetacorp"), ("\x1b]0;title\x07ok", "ok"), ("a\x9b1mb", "ab"),
    ("ZETA\u3164CORP", "ZETACORP"), ("zeta\u17b4corp", "zetacorp"), ("\uffa0kc\u115f\u2800", "kc"), ("k\ufe0fc", "kc"),
    ("\\u007aeta\\u0063orp", "zetacorp"), ("\\ud83d\\ude00 x", "\U0001f600 x"), ("\\ud800 x", " x"),
    ("a\\u000ab", "a b"), ("\\u005cu007a", "z"), ("\\u001b[31mred", "red"),
    ("C:\\\\Users\\\\ubeef", "C:\\\\Users\\\\ubeef"),  # 이스케이프된 역슬래시 + u 는 이스케이프가 아니다
])
def test_normalize_text_removes_ansi_invisible_and_unescapes_u(raw, norm):
    assert g.normalize_text(raw) == norm
    assert g.normalize_text(norm) == norm


@pytest.mark.parametrize("raw", DATE_LINES)
def test_dates_kept_by_sanitize_line_are_closed_text(raw):
    """N1: sanitize_line 이 남기는 날짜·시각은 closed_text 도 받는다(로그 줄이 보고서를 막지 않게)."""
    assert g.sanitize_line(raw) == raw and g.closed_text(raw)
    assert g.find_leaks([raw], [], strict=True) == []


@pytest.mark.parametrize("raw", ["10.1.2.3", "at 10.1.2.3 x", "2026-12-02acme", "acme-2026-12-02", "10:00:00/acme",
                                 "cpu-12 2026-12-02", "2026-12-02T10:00:00 node-07"])
def test_closed_text_date_forms_do_not_open_names_or_ipv4(raw):
    assert not g.closed_text(raw)


def test_cli_mask_file_verifier3_inputs(tmp_path, capsys, monkeypatch):
    """B1 재현(--mask-file 경로): 도메인 가운데 마디·버전 꼴 서버 이름이 낱말로 나와도 남지 않는다. 드문 꼴도."""
    _set_env(monkeypatch, B1_ENV)
    root = tmp_path / "g3"
    src = tmp_path / "raw.txt"
    raw_lines = B1_LINES + RARE_LINES
    src.write_text("\n".join(raw_lines) + "\n", encoding="utf-8")
    m = g.default_masker()
    for ln in raw_lines:  # 독립 잔류 검사도 원문을 잡는다(줄 모드·보고서 모드)
        assert g.find_leaks([ln], m.sensitive) and g.find_leaks([ln], m.sensitive, strict=True), ln
    assert g.main(["--mask-file", str(src), "--out", str(root / "m.txt")], out_root=root) == 0
    text = (root / "m.txt").read_text(encoding="utf-8")
    for bad in B1_ABSENT:
        assert bad not in text.lower(), text
    lines = text.split("\n")
    assert lines[:3] == ["connect to <domain> refused", "ok <domain> build", "connect to <redacted> refused"], lines
    assert lines[3] == "build <domain> done" and "\x1b" not in text and "\u3164" not in text and "\u17b4" not in text
    assert str(tmp_path) not in capsys.readouterr().out


def test_cli_report_with_verifier3_inputs_writes_a_closed_report(tmp_path, capsys, monkeypatch):
    """B1·N1·N2 재현(보고서 경로): 같은 환경과 로그 줄(날짜·버전 꼴 이름 포함)로 --log-excerpts 실행 → 종료 코드 0,
    이름은 하나도 없고 날짜는 그대로, 버전 캡처에 R740·IPv4 꼴이 없다."""
    _set_env(monkeypatch, B1_ENV)
    root = tmp_path / "g3"
    cfg = _wrapped_fake_cfg(tmp_path, B1_LINES + RARE_LINES + DATE_LINES + VERSIONISH_LINES, {}, {"MO_NCPU": "{ncpu}"})
    rc = g.main(["--config", str(cfg), "--only", "error,bending", "--log-excerpts", "--keep-workdir",
                 "--out", str(root / "r.json")], out_root=root)
    printed = capsys.readouterr().out
    assert rc == 0, printed
    text = (root / "r.json").read_text(encoding="utf-8")
    for bad in B1_ABSENT + ("r740", "10.20.30", "\\u00", "\x1b"):
        assert bad not in text.lower(), bad
        assert bad not in printed.lower(), bad
    rep = json.loads(text)
    assert g.validate_report(rep) == [] and _table_violations(rep) == [] and rep["masking"]["leak_check"] == []
    head = rep["cases"]["bending"]["logs"]["d3hsp"]["head"]
    for ln in DATE_LINES:
        assert ln in head, head
    caps = [c for case in rep["cases"].values() for c in case["log_probes"]["version_line"]["captures"]]
    assert caps and {c.get("version") for c in caps} <= {None, "R13.1.1"}, caps


def test_cli_without_lsdyna_exits_zero_with_verifier3_environment(tmp_path, capsys, monkeypatch):
    """민감 값이 늘어도(B1·N4 환경) LS-DYNA 없는 PC에서는 "LS-DYNA 없음" 보고 후 종료 코드 0."""
    _set_env(monkeypatch, {**B1_ENV, "LSDYNA_LIC": "27000@lic7.cae.zetacorp.co.kr", "SITE_KEY": "zk-9f8e"})
    monkeypatch.delenv("MATOBSERVER_CONFIG", raising=False)
    cfg = tmp_path / "empty.yaml"
    cfg.write_text("{}\n", encoding="utf-8")
    root = tmp_path / "g3"
    assert g.main(["--config", str(cfg), "--out", str(root / "r.json")], out_root=root) == 0
    assert "LS-DYNA not available (LS-DYNA 없음)" in capsys.readouterr().out
    rep = json.loads((root / "r.json").read_text(encoding="utf-8"))
    assert rep["lsdyna"]["available"] is False and rep["masking"]["leak_check"] == []


def test_cli_unexpected_exception_shows_kind_and_stage_only(tmp_path, capsys, monkeypatch):
    """N3: 처리되지 않은 예외(실행 폴더 권한 오류)는 트레이스백·경로 없이 예외 종류와 단계 이름만, 종료 코드 1."""
    secret = tmp_path / "zetacorp_dept" / "work"

    def denied(_work_root):
        raise PermissionError(13, "Access is denied", str(secret))

    monkeypatch.setattr(g, "prepare_workdir", denied)
    root = tmp_path / "g3"
    rc = g.main(["--config", str(_fake_cfg_file(tmp_path)), "--out", str(root / "r.json")], out_root=root)
    cap = capsys.readouterr()
    shown = cap.out + cap.err
    assert rc == 1 and "FAILED: unexpected PermissionError during stage 'collect'" in cap.out
    assert "zetacorp" not in shown and str(tmp_path) not in shown and "Traceback" not in shown
    assert not (root / "r.json").exists()


@pytest.mark.parametrize("exc", [OSError(5, "I/O error", "C:/Users/kc/zetacorp/raw.txt"), KeyboardInterrupt()])
def test_cli_mask_file_unexpected_exception_exits_1(tmp_path, capsys, monkeypatch, exc):
    def boom(_text, _masker):
        raise exc

    monkeypatch.setattr(g, "mask_text_checked", boom)
    root = tmp_path / "g3"
    src = tmp_path / "raw.txt"
    src.write_text("ok\n", encoding="utf-8")
    rc = g.main(["--mask-file", str(src), "--out", str(root / "m.txt")], out_root=root)
    out = capsys.readouterr().out
    assert rc == 1 and f"unexpected {type(exc).__name__} during stage 'mask'" in out
    assert "zetacorp" not in out and "kc" not in out and str(tmp_path) not in out and not (root / "m.txt").exists()


def test_cli_unexpected_error_while_writing_removes_the_partial_file(tmp_path, capsys, monkeypatch):
    root = tmp_path / "g3"
    src = tmp_path / "raw.txt"
    src.write_text("ok\n", encoding="utf-8")
    orig = Path.write_text

    def half_written(self, *a, **k):
        orig(self, "partial", encoding="utf-8")
        raise OSError(28, "No space left on device", str(self))

    monkeypatch.setattr(Path, "write_text", half_written)
    rc = g.main(["--mask-file", str(src), "--out", str(root / "m.txt")], out_root=root)
    out = capsys.readouterr().out
    assert rc == 1 and "during stage 'write'" in out and str(tmp_path) not in out
    assert not (root / "m.txt").exists()


# ================================================================ 4차 Verifier: 서버·노드 이름 변수, 2자 마디, 자리표시, 날짜, 훅
#: B1' 재현: 라이선스 서버 변수의 버전 꼴 서버명이 포트 없는 꼴(FQDN, `@호스트`, 쉼표·콜론·세미콜론 목록)
B1P_LINES = ["connect r750 r760 refused", "retry R750, r760:31010 and rnd.zetacorp up"]
B1P_ENVS = [
    ({"LSTC_LICENSE_SERVER": "r750.rnd.zetacorp.local"}, ("r750", "rnd", "zetacorp")),
    ({"LM_LICENSE_FILE": "@r750"}, ("r750",)),
    ({"LM_LICENSE_FILE": "27000@r750,r760"}, ("r750", "r760")),
    ({"LM_LICENSE_FILE": "1055@r750:r760"}, ("r750", "r760")),
    ({"LM_LICENSE_FILE": "r750;r760"}, ("r750", "r760")),
    ({"LSTC_LICENSE_SERVER": "r750.rnd.zetacorp.local", "LM_LICENSE_FILE": "@r760"}, ("r750", "r760", "rnd", "zetacorp")),
]
_LICENSE_VARS = ("LSTC_LICENSE_SERVER", "LM_LICENSE_FILE", "ANSYSLMD_LICENSE_FILE", "ANSYSLI_SERVERS", "LSTC_LICENSE")


def _mask_file_cli(tmp_path, lines, name="m.txt"):
    """--mask-file 종단 실행 → (종료 코드, 마스킹본 또는 None, 화면 출력)."""
    root = tmp_path / "g3"
    src = tmp_path / f"raw_{name}"
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    rc = g.main(["--mask-file", str(src), "--out", str(root / name)], out_root=root)
    out = root / name
    return rc, (out.read_text(encoding="utf-8") if out.is_file() else None)


@pytest.mark.parametrize("env, names", B1P_ENVS)
def test_cli_mask_file_versionish_license_servers_without_port(tmp_path, capsys, monkeypatch, env, names):
    """B1': 라이선스 서버 변수의 값은 포트가 없어도 모든 조각(FQDN 마디 포함)을 버전 꼴 필터 없이 민감 값으로."""
    for var in _LICENSE_VARS:
        monkeypatch.delenv(var, raising=False)
    _set_env(monkeypatch, env)
    m = g.default_masker()
    for ln in B1P_LINES:  # 독립 잔류 검사도 원문을 잡는다
        assert g.find_leaks([ln], m.sensitive), ln
    rc, text = _mask_file_cli(tmp_path, B1P_LINES)
    assert rc == 0, capsys.readouterr().out
    words = set(re.findall(r"[0-9a-z]+", text.lower()))
    for bad in names:
        assert bad not in words, (bad, text)
    assert text.startswith("connect <redacted> ") and "31010" not in text
    vals = {v.lower() for _l, v in m.sensitive}
    assert not vals & {"27000", "1055", "31010", "local"}  # 포트 숫자·일반 접미사는 넣지 않는다


def test_collect_sensitive_host_variables_skip_version_filter_and_ports():
    env = {"LSTC_LICENSE_SERVER": "r750.rnd.zetacorp.local", "LM_LICENSE_FILE": "27000@r751,r752;1055@r753:r754",
           "ANSYSLMD_LICENSE_FILE": r"1055@r755;D:\flexlm\R16.1.0\x.lic", "LSTC_LICENSE": "network"}
    vals = {v.lower(): label for label, v in g.collect_sensitive(env, probe_machine=False)}
    for name in ("r750", "rnd", "zetacorp", "r751", "r752", "r753", "r754", "r755"):
        assert vals[name] == g.DERIVED, name
    assert not set(vals) & {"27000", "1055", "local", "network", "r16.1.0"}  # 경로 속 버전 꼴은 여전히 뺀다(한계)


#: 9차 권고 2 재현: 서버 이름·도메인 마디가 이 도구의 낱말(1.7 판정 문구·키, 부산물이던 stable·4g·toe)과 같다
TOOLWORD_ENV = {"LSTC_LICENSE_SERVER": "27000@dx;27001@stable;27002@toe;27003@acquired;27004@region;27005@4g",
                "USERDNSDOMAIN": "pc7.region.zetacorp.local"}
TOOLWORD_NAMES = ("dx", "stable", "toe", "acquired", "region", "4g", "pc7", "zetacorp")
TOOLWORD_LINES = ["connect dx stable toe acquired region 4g ok", "license server toe refused",
                  "host pc7 in region zetacorp done", "3 passed in 1.2s"]


def test_collect_sensitive_server_and_domain_values_get_no_tool_word_exemption():
    """9차 권고 2: 서버·노드 이름 변수의 값과 도메인 마디는 이 도구의 낱말(`_own_words`)이어도 민감 값에 넣는다(로그 어휘·흔한
    이름만 뺀다). 경로·그 밖 조각과 배치 인자는 이 도구의 낱말(2자 포함)을 뺀다(한계 ④)."""
    vals = {v.lower(): label for label, v in g.collect_sensitive(TOOLWORD_ENV, probe_machine=False)}
    for name in TOOLWORD_NAMES:
        assert name in vals, name
    assert vals["region"] == vals["pc7"] == vals["zetacorp"] == "domain" and vals["toe"] == g.DERIVED
    assert "local" not in vals and "27000" not in vals
    # 로그 어휘·흔한 이름은 서버 이름 변수에서도 뺀다(`server`, `network`)
    vals = {v.lower() for _l, v in g.collect_sensitive({"LM_LICENSE_FILE": "27000@server;1055@network"}, probe_machine=False)}
    assert not vals & {"server", "network"}
    # 배치 인자·경로 조각: 도구 낱말(2자 `dx` 포함)은 빠진다
    assert g._arg_tokens("-hosts region dx zbox8") == ["zbox8"] and g._pieces(r"D:\region\zbox8\x.k") == ["zbox8", "x.k"]


def test_cli_mask_file_server_and_domain_names_equal_to_tool_words(tmp_path, capsys, monkeypatch):
    """9차 권고 2 재현(--mask-file): 1.7 에서 도구 어휘가 늘어 가려지지 않던 서버·도메인 마디(dx, stable, toe, acquired,
    region, 4g)를 main 과 같이 가린다."""
    _clear_host_env(monkeypatch)
    _set_env(monkeypatch, TOOLWORD_ENV)
    rc, text = _mask_file_cli(tmp_path, TOOLWORD_LINES)
    assert rc == 0, capsys.readouterr().out
    for name in TOOLWORD_NAMES:
        assert name not in re.split(r"[^0-9a-z]+", text.lower()), (name, text)
    lines = text.split("\n")
    assert lines[0].startswith("connect <") and lines[0].endswith("> ok") and lines[2].endswith("> done")
    assert lines[3] == "3 passed in 1.2s" and g.LINE_REDACTED not in text


def test_cli_server_names_equal_to_tool_words_do_not_block_the_report(tmp_path, capsys, monkeypatch):
    """9차 권고 2: 서버·도메인 이름이 보고서 낱말(region)과 같아도 보고서(region 케이스·G3-R 포함)는 막히지 않는다(종료 코드 0)
    — 보고서 검사는 닫힌 어휘 토큰을 세지 않는다. LS-DYNA 없는 PC 에서도 종료 코드 0."""
    _clear_host_env(monkeypatch)
    _set_env(monkeypatch, TOOLWORD_ENV)
    root = tmp_path / "g3"
    rc = g.main(["--config", str(_fake_cfg_file(tmp_path)), "--only", "compression_region,error", "--log-excerpts",
                 "--out", str(root / "r.json")], out_root=root)
    assert rc == 0, capsys.readouterr().out
    rep = _no_nan((root / "r.json").read_text(encoding="utf-8"))
    assert rep["masking"]["leak_check"] == [] and g.validate_report(rep) == []
    assert rep["cases"]["compression_region"]["output_rule"] == "region" and "output_rule_check" in rep
    monkeypatch.delenv("MATOBSERVER_CONFIG", raising=False)
    cfg = tmp_path / "empty.yaml"
    cfg.write_text("{}\n", encoding="utf-8")
    assert g.main(["--config", str(cfg), "--out", str(root / "none.json")], out_root=root) == 0
    rep = _no_nan((root / "none.json").read_text(encoding="utf-8"))
    assert rep["lsdyna"]["available"] is False and rep["masking"]["leak_check"] == []


#: 2자 마디(두 글자 회사명)·2음절 한글 마디: 도메인 값에서는 최상위 도메인·2단계·일반 접미사만 빼고 넣는다
SHORT_LABEL_CASES = [
    ({"USERDNSDOMAIN": "RND.LG.LOCAL"}, ["login LG ok", "site lg, done", "x LG_TEAM y", "(lg) and lg-1"], ("lg",)),
    ({"USERDNSDOMAIN": "rnd.제타.kr"}, ["connect 제타 ok", "제타의 서버", "사내 망 제타서버"], ("제타",)),
    ({"LSTC_LICENSE_SERVER": "lic7.lg.co.kr"}, ["connect lg refused", "server lg, retry", "lg_x and lg-1"], ("lg",)),
    ({"LM_LICENSE_FILE": "27000@ab;27000@서버7.제타.kr"}, ["connect ab and ab_x, 제타의 서버7"], ("ab", "제타", "서버7")),
]


@pytest.mark.parametrize("env, lines, names", SHORT_LABEL_CASES)
def test_cli_mask_file_two_letter_domain_labels(tmp_path, capsys, monkeypatch, env, lines, names):
    for var in ("USERDNSDOMAIN", "USERDOMAIN") + _LICENSE_VARS:
        monkeypatch.delenv(var, raising=False)
    _set_env(monkeypatch, env)
    rc, text = _mask_file_cli(tmp_path, lines)
    assert rc == 0, capsys.readouterr().out
    for name in names:
        if name.isascii():
            assert name not in re.split(r"[^0-9a-z]+", text.lower()), text  # 영숫자 낱말 경계에서
        else:
            assert not re.search(r"(?<![가-힣])" + name, text), text  # 앞이 한글이 아닌 곳(뒤의 조사 포함)
    assert g.LINE_REDACTED not in text, text  # 줄째 가리지 않고 낱말만
    vals = {v.lower() for _l, v in g.default_masker().sensitive}
    assert not vals & {"co", "kr", "local"}  # 2단계·최상위·일반 접미사는 넣지 않는다


def test_two_letter_labels_do_not_mangle_other_words_or_block(tmp_path, capsys, monkeypatch):
    """2자 마디를 넣어도 다른 낱말(`lg2`, `algo`, `베제타`)과 보통의 pytest 출력은 그대로, 줄째 가림 없음(오탐 없음)."""
    _set_env(monkeypatch, {"USERDNSDOMAIN": "RND.LG.LOCAL", "USERDOMAIN": "RND", "LSTC_LICENSE_SERVER": "lic7.lg.co.kr"})
    keep = ["algo lg2 xlg kr co.", "그 베제타 시험", " Problem cycle      =      4060   problem time = 1.0000E+00",
            "tests/unit/solvers_lsdyna/test_adapter.py::test_x PASSED tests/unit/scripts and/or input/output",
            "==================================== 3 passed, 9 skipped in 12.34s ===================================="]
    m = g.default_masker()
    text, n, left = g.mask_text_checked("\n".join(keep), m)
    assert text.split("\n") == keep and n == 0 and left == []
    rc, out = _mask_file_cli(tmp_path, keep)
    assert rc == 0 and out.split("\n")[:-1] == keep


#: 패턴 밖이던 HPC 노드·호스트 목록 변수(MS-MPI HPC Pack, SLURM, PBS, LSF, MPI)
def _hpc_env(tmp_path):
    nodefile = tmp_path / "zetaspool" / "aux" / "nodes"
    nodefile.parent.mkdir(parents=True)
    nodefile.write_text("secretnode99\n", encoding="utf-8")  # 내용은 읽지 않는다(경로만 가린다)
    return {"CCP_NODES": "2 cn01 4 cn02 4", "CCP_SCHEDULER": "headnode7", "SLURM_NODELIST": "gpu[01-03,07]",
            "SLURM_JOB_NODELIST": "rack[1-2]-n[01-02]", "LSB_HOSTS": "hpca hpca hpcb", "LSB_MCPU_HOSTS": "hpcc 4 hpcd 4",
            "PBS_NODEFILE": str(nodefile), "MPI_HOSTS": "mh01,mh02", "HOSTNAME": "ws07"}


HPC_NAMES = ("cn01", "cn02", "headnode7", "gpu01", "gpu02", "gpu03", "gpu07", "rack1-n01", "rack2-n02", "hpca", "hpcb",
             "hpcc", "hpcd", "mh01", "mh02", "ws07")


def test_collect_sensitive_hpc_node_variables(tmp_path):
    vals = {v.lower() for _l, v in g.collect_sensitive(_hpc_env(tmp_path), probe_machine=False)}
    assert set(HPC_NAMES) | {"zetaspool"} <= vals
    assert "secretnode99" not in vals and not vals & {"2", "4", "gpu04", "gpu05"}
    assert g._expand_hostlist("cn[01-03,07]") == ["cn", "cn01", "cn02", "cn03", "cn07"]
    assert g._expand_hostlist("n[0-99999]") == ["n", "n[0-99999]"]  # 상한 초과: 펼치지 않고 패턴(라벨 RANGE)으로
    assert len(g._expand_hostlist("n[1-256]")) == 1 + g._HOSTLIST_LIMIT


def test_cli_mask_file_hpc_node_variables(tmp_path, capsys, monkeypatch):
    _set_env(monkeypatch, _hpc_env(tmp_path))
    lines = ["ran on " + " ".join(HPC_NAMES[:8]), "and " + ", ".join(HPC_NAMES[8:]) + " with 4 ranks",
             "nodes listed in zetaspool"]
    rc, text = _mask_file_cli(tmp_path, lines)
    assert rc == 0, capsys.readouterr().out
    for bad in HPC_NAMES + ("zetaspool",):
        assert bad not in text.lower(), (bad, text)
    assert "with 4 ranks" in text and g.LINE_REDACTED not in text


#: N-a: 식별 값이 자리표시 문자열의 일부(`ted` ⊂ `<redacted>`, `ken` ⊂ `<token>`, `main` ⊂ `<domain>`, `path`)
PLACEHOLDER_PART_CASES = [
    ({"USERNAME": "ted"}, ["build by ted ok", "  Hostname : box"], ["build by <user> ok", "  Hostname : <redacted>"]),
    ({"USERNAME": "ken"}, ["key ghp_0123456789abcdefghijABCDEFGHIJ0123 x by ken"], ["key <token> x by <user>"]),
    ({"USERDNSDOMAIN": "MAIN.ZETACORP.LOCAL"}, ["connect main and zetacorp", "host main.zetacorp.local up"],
     ["connect <domain> and <domain>", "host <host> up"]),
    ({"USERNAME": "path"}, ['open "C:\\x\\a.k" by path'], ['open "<path>.k" by <user>']),
    ({"USERNAME": "line"}, ["tok Abcdef_12345_Ghijkl_67890_Mnopqr_xyz", "line 3 ok"], [g.LINE_REDACTED, "<user> 3 ok"]),
    ({"USERNAME": "py"}, ["at D:\\cae\\x.py:12 by py"], ["at <path>.py:12 by <user>"]),
]


@pytest.mark.parametrize("env, lines, expected", PLACEHOLDER_PART_CASES)
def test_cli_mask_file_names_inside_placeholders(tmp_path, capsys, monkeypatch, env, lines, expected):
    for var in ("USERNAME", "USERDNSDOMAIN", "USERDOMAIN"):
        monkeypatch.delenv(var, raising=False)
    _set_env(monkeypatch, env)
    rc, text = _mask_file_cli(tmp_path, lines)
    assert rc == 0, capsys.readouterr().out
    assert text.split("\n")[:-1] == expected


def test_find_leaks_ignores_placeholders_and_redacted_line_after_a_key_line():
    sens = [("user", "ted"), ("user", "ken"), ("domain", "main"), ("user", "line")]
    lines = ["  Hostname : <redacted>", g.LINE_REDACTED, "x <token> <domain> <path>.k"]
    assert g.find_leaks(lines, sens) == []
    assert g.find_leaks(["by ted", "Hostname : box"], sens) == [(0, "known_value"), (1, "sensitive_key_value")]


#: N-b: 공백 토큰의 앞뒤 `_EDGE` 문자에 붙은 날짜(`sanitize_line`은 남긴다) — closed_text 도 받아야 한다
EDGE_DATE_LINES = [" :2026-12-02 x", ".2026-12-02", " (2026-12-02), [10:00:00] |2026.12.02|"]


@pytest.mark.parametrize("raw", EDGE_DATE_LINES)
def test_dates_with_edge_characters_are_closed_text(raw):
    kept = g.sanitize_line(raw)
    assert kept == raw and g.closed_text(kept) and g.find_leaks([kept], [], strict=True) == []
    assert not g.closed_text(raw.replace("2026", "acme2026"))


def test_cli_report_with_verifier4_inputs_writes_a_closed_report(tmp_path, capsys, monkeypatch):
    """B1'·2자 마디·HPC 노드·N-b 재현(보고서 경로): 같은 환경과 로그 줄로 --log-excerpts 실행 → 종료 코드 0, 이름은
    하나도 없고 날짜 줄은 그대로(오탐으로 막히지 않음)."""
    _set_env(monkeypatch, {"LSTC_LICENSE_SERVER": "r750.rnd.zetacorp.local", "LM_LICENSE_FILE": "27000@r751,r760",
                           "USERDNSDOMAIN": "RND.LG.LOCAL", "USERDOMAIN": "RND", **_hpc_env(tmp_path)})
    root = tmp_path / "g3"
    log = B1P_LINES + ["memory on lg node cn01 and gpu02", "warning lg in 제타 x"] + EDGE_DATE_LINES
    cfg = _wrapped_fake_cfg(tmp_path, log, {}, {"MO_NCPU": "{ncpu}", "LSTC_LICENSE_SERVER": "r752"})
    rc = g.main(["--config", str(cfg), "--only", "error,bending", "--log-excerpts", "--out", str(root / "r.json")],
                out_root=root)
    printed = capsys.readouterr().out
    assert rc == 0, printed
    text = (root / "r.json").read_text(encoding="utf-8")
    words = set(re.findall(r"[0-9a-z]+", text.lower()))
    for bad in ("r750", "r751", "r752", "r760", "rnd", "zetacorp", "lg", "cn01", "gpu02", "제타"):
        assert bad not in words and bad not in text, bad
    rep = json.loads(text)
    assert g.validate_report(rep) == [] and _table_violations(rep) == [] and rep["masking"]["leak_check"] == []
    head = rep["cases"]["bending"]["logs"]["d3hsp"]["head"]
    for ln in EDGE_DATE_LINES:
        assert ln in head, head


def test_cli_without_lsdyna_exits_zero_with_verifier4_environment(tmp_path, capsys, monkeypatch):
    _set_env(monkeypatch, {"LM_LICENSE_FILE": "r750;r760", "USERDNSDOMAIN": "RND.LG.LOCAL", "USERNAME": "ted",
                           **_hpc_env(tmp_path)})
    monkeypatch.delenv("MATOBSERVER_CONFIG", raising=False)
    cfg = tmp_path / "empty.yaml"
    cfg.write_text("{}\n", encoding="utf-8")
    root = tmp_path / "g3"
    assert g.main(["--config", str(cfg), "--out", str(root / "r.json")], out_root=root) == 0
    assert "LS-DYNA not available (LS-DYNA 없음)" in capsys.readouterr().out
    rep = json.loads((root / "r.json").read_text(encoding="utf-8"))
    assert rep["lsdyna"]["available"] is False and rep["masking"]["leak_check"] == []


def test_cli_hides_cleanup_thread_and_warning_details_and_restores_hooks(tmp_path, capsys, monkeypatch):
    """N-c: 열 수 없는 binout(lasso `Lsda.__del__`), 다른 `__del__`·스레드 예외, 경고는 종류 이름만 — 트레이스백·
    site-packages·사용자 경로 없이. 끝나면 원래 훅으로 돌아간다."""
    import threading
    import warnings

    secret = tmp_path / "zetacorp_dept" / "run"
    secret.mkdir(parents=True)
    (secret / "binout").write_bytes(bytes(range(256)) * 4)
    orig = g.collect

    class Leaky:
        def __del__(self):
            raise RuntimeError(f"cleanup failed in {secret}")

    def boom():
        raise ValueError(f"thread failed in {secret}")

    def noisy(cfg, work, **kw):
        assert g.binout_inventory(secret)["error"] in g.BINOUT_ERRORS
        Leaky()
        warnings.warn(f"odd value in {secret}", UserWarning)
        th = threading.Thread(target=boom)
        th.start()
        th.join()
        return orig(cfg, work, **kw)

    monkeypatch.setattr(g, "collect", noisy)
    cfg = tmp_path / "empty.yaml"
    cfg.write_text("{}\n", encoding="utf-8")
    hooks = (sys.unraisablehook, threading.excepthook, warnings.showwarning)
    root = tmp_path / "g3"
    rc = g.main(["--config", str(cfg), "--out", str(root / "r.json")], out_root=root)
    cap = capsys.readouterr()
    shown = cap.out + cap.err
    assert rc == 0 and "LS-DYNA 없음" in cap.out, shown
    for bad in ("zetacorp", str(tmp_path), "site-packages", "Traceback", "lsda", ".py"):
        assert bad not in shown, (bad, shown)
    assert "(RuntimeError)" in cap.err and "(ValueError)" in cap.err and "warning (UserWarning)" in cap.err
    assert (sys.unraisablehook, threading.excepthook, warnings.showwarning) == hooks


def test_cli_unexpected_exception_with_unknown_class_name_shows_other(tmp_path, capsys, monkeypatch):
    """N-d: 고정 목록(EXC_NAMES)에 없는 예외 이름은 `other`로만."""
    ZetacorpLicenseError = type("ZetacorpLicenseError", (RuntimeError,), {})

    def denied(_work_root):
        raise ZetacorpLicenseError("no")

    monkeypatch.setattr(g, "prepare_workdir", denied)
    root = tmp_path / "g3"
    rc = g.main(["--config", str(_fake_cfg_file(tmp_path)), "--out", str(root / "r.json")], out_root=root)
    out = capsys.readouterr().out
    assert rc == 1 and "FAILED: unexpected other during stage 'collect'" in out and "Zetacorp" not in out


# ================================================================ 5차 Verifier: 조사 붙은 조각, 배치 인자, 범위 목록, 하이픈 어휘, 속도
#: B1 재현: 3–4자 서버·노드 조각(ASCII·한글) 뒤에 한글 조사가 붙은 줄
B1K_ENV = {"LM_LICENSE_FILE": "27000@r750,r760", "CCP_NODES": "cn01 4 hpca 4", "LSTC_LICENSE_SERVER": "27000@제타서버",
           "ANSYSLI_SERVERS": "2325@서버팜"}
B1K_LINES = ["r750에 연결 실패", "r750에서 라이선스 대기", "cn01의 메모리", "hpca로 전송", "제타서버의 라이선스",
             "서버팜에 접속, r760은 대기"]
B1K_NAMES = ("r750", "r760", "cn01", "hpca", "제타서버", "서버팜")


def _clear_host_env(monkeypatch):
    for var in _LICENSE_VARS + ("CCP_NODES", "CCP_SCHEDULER", "SLURM_NODELIST", "SLURM_JOB_NODELIST", "LSB_HOSTS",
                                "LSB_MCPU_HOSTS", "MPI_HOSTS", "USERDNSDOMAIN", "USERDOMAIN"):
        monkeypatch.delenv(var, raising=False)


def test_cli_mask_file_names_followed_by_korean_particles(tmp_path, capsys, monkeypatch):
    """B1: 3–4자 ASCII 조각은 한글을 경계로(조사 허용), 3–4음절 한글 조각은 앞 경계만 — Masker 와 잔류 검사 모두."""
    _clear_host_env(monkeypatch)
    _set_env(monkeypatch, B1K_ENV)
    m = g.default_masker()
    for ln in B1K_LINES:  # 독립 잔류 검사도 원문을 잡는다
        assert g.find_leaks([ln], m.sensitive) == [(0, "known_value")], ln
    rc, text = _mask_file_cli(tmp_path, B1K_LINES)
    assert rc == 0, capsys.readouterr().out
    for name in B1K_NAMES:
        assert name not in text, (name, text)
    assert text.split("\n")[:-1] == ["<redacted>에 연결 실패", "<redacted>에서 라이선스 대기", "<redacted>의 메모리",
                                     "<redacted>로 전송", "<redacted>의 라이선스", "<redacted>에 접속, <redacted>은 대기"]
    # 경계는 그대로: ASCII 낱말·밑줄·하이픈에 붙은 꼴, 앞이 한글인 한글 조각은 이름으로 보지 않는다(오탐 없음)
    keep = ["xr750 r750x r750_a", "베제타서버 시험"]
    out, n, left = g.mask_text_checked("\n".join(keep), m)
    assert out.split("\n") == keep and n == 0 and left == []


#: 권고 1: 버전 꼴 서버명이 배치 명령 인자·이름에 HOST 가 없는 배치 환경 값·UNC 서버 마디에 있는 경우
BATCH_ARGS = ["mpiexec", "-hosts", "2", "r750", "4", "r760", "4", "-np", "8", "lsdyna_mpp_dp.exe", "i={main}",
              "memory=900m", "ncpu=-8", "-host=r761", "R16", "R16.1.0", "--machinefile", "jobid=zjob7"]
BATCH_ENV = {"MACHINES": "r760 zbox8", "MO_NCPU": "{ncpu}", "OMP_NUM_THREADS": "4", "SITE_SHARE": r"\\r780\lic\site.lic"}
BATCH_NAMES = ("r750", "r760", "r761", "zbox8", "zjob7", "r770", "r780")


def _batch_cfg_file(tmp_path) -> Path:
    cfg = tmp_path / "batch.yaml"
    env = "".join(f"      {k}: '{v}'\n" for k, v in BATCH_ENV.items())
    cfg.write_text("solver:\n  lsdyna:\n    script: '\\\\r770\\share\\run_mpp.bat'\n    batch_command: ["
                   + ", ".join(f"'{a}'" for a in BATCH_ARGS) + "]\n    batch_env:\n" + env, encoding="utf-8")
    return cfg


def test_collect_sensitive_batch_args_env_values_and_unc_servers():
    cfg = {"solver.lsdyna.script": r"\\r770\share\run_mpp.bat", "solver.lsdyna.batch_command": BATCH_ARGS,
           "solver.lsdyna.batch_env": BATCH_ENV}
    vals = {v.lower() for _l, v in g.collect_sensitive({}, cfg, probe_machine=False)}
    assert set(BATCH_NAMES) <= vals
    # 숫자·단위 붙은 숫자·점 버전·LS-DYNA 주 버전, 옵션 플래그, 키=값의 키, 알려진 실행 파일, 자리표시는 넣지 않는다
    assert not vals & {"2", "4", "8", "900m", "-8", "r16", "r16.1.0", "-hosts", "hosts", "-np", "np", "machinefile",
                       "mpiexec", "lsdyna_mpp_dp.exe", "memory", "ncpu", "jobid", "{main}", "{ncpu}", "host"}
    assert g._arg_tokens("-n 2 r75 R16 r19 R20 2000mb 3.12 cmd") == ["r75", "R20"]  # LS-DYNA 주 버전 꼴은 R0–R19 만
    assert g._unc_hosts(r"x \\?\UNC\r790\s\a.k and //r791/s and https://r792/api") == ["r790", "r791", "r792"]
    assert g._pieces(r"\\r770\share\x.k")[0] == "r770"  # UNC 서버 마디는 호스트 자리 — 버전 꼴 필터를 건너뛴다


def test_cli_mask_file_batch_args_env_values_and_unc_servers(tmp_path, capsys, monkeypatch):
    _clear_host_env(monkeypatch)
    cfg = _batch_cfg_file(tmp_path)
    lines = ["connect r750 refused, retry r760", "MACHINES r760 zbox8 jobid zjob7", "copy from r770 and r780 failed",
             "r761에서 대기"]
    keep = ["mpiexec -np 8 lsdyna_mpp_dp.exe memory=900m version R16.1.0"]
    root = tmp_path / "g3"
    src = tmp_path / "raw.txt"
    src.write_text("\n".join(lines + keep) + "\n", encoding="utf-8")
    rc = g.main(["--config", str(cfg), "--mask-file", str(src), "--out", str(root / "m.txt")], out_root=root)
    assert rc == 0, capsys.readouterr().out
    text = (root / "m.txt").read_text(encoding="utf-8")
    for name in BATCH_NAMES:
        assert name not in text.lower(), (name, text)
    assert text.split("\n")[len(lines)] == keep[0] and g.LINE_REDACTED not in text, text
    from matobserver.core.config import load_config

    m = g.default_masker(env={}, cfg=load_config(str(cfg)))
    for ln in lines:  # 독립 잔류 검사도 원문을 잡는다
        assert g.find_leaks([ln], m.sensitive) == [(0, "known_value")], ln


#: 권고 2: 펼치기에 너무 큰(256 초과) SLURM 대괄호 목록은 접두사+숫자 패턴으로
RANGE_ENV = {"SLURM_NODELIST": "n[0-300],rack[1-20]-gpu[01-30]", "SLURM_JOB_NODELIST": "cn[1-3]"}


def test_collect_sensitive_large_hostlists_become_prefix_number_patterns():
    sens = g.collect_sensitive(RANGE_ENV, probe_machine=False)
    assert ("range", "n[0-300]") in sens and ("range", "rack[1-20]-gpu[01-30]") in sens
    assert {v for _l, v in sens} >= {"rack", "cn", "cn1", "cn3"} and len(sens) < 20  # 작은 목록은 그대로 펼친다
    assert g.known_value_labels("steps n17 and rack3-gpu07", sens) == ["range"]
    assert g.known_value_labels("R16.1.0 SMP d 17", sens) == []
    assert not g._is_range_value("[0-300]") and not g._is_range_value("7[0-300]")  # 숫자뿐인 패턴은 만들지 않는다


def test_cli_mask_file_large_hostlist_patterns(tmp_path, capsys, monkeypatch):
    _clear_host_env(monkeypatch)
    _set_env(monkeypatch, RANGE_ENV)
    lines = ["ran on n0 n17 n300 and n4711", "list n[0-300] rack3-gpu07 rack20-gpu30", "n12에서 대기, n12_log"]
    m = g.default_masker()
    for ln in lines:
        assert g.find_leaks([ln], m.sensitive) == [(0, "known_value")], ln
    keep = ["xn12 n12x n 12 rack-gpu1 3 passed in 1.23s"]
    rc, text = _mask_file_cli(tmp_path, lines + keep)
    assert rc == 0, capsys.readouterr().out
    assert text.split("\n")[:-1] == ["ran on <redacted> <redacted> <redacted> and <redacted>",
                                     "list <redacted> <redacted> <redacted>",
                                     "<redacted>에서 대기, <redacted>_log"] + keep, text


#: 권고 3: 2자 도메인 마디(`LS`·`MS`)·짧은 이름이 고정 어휘 하이픈 낱말(`LS-DYNA`, `MS-MPI`)을 깨지 않는다
HYPHEN_CASES = [
    ({"USERDNSDOMAIN": "RND.LS.LOCAL"}, ["LS-DYNA R16.1.0 on ls-dyna_mpp", "LS team, ls."],
     ["LS-DYNA R16.1.0 on ls-dyna_mpp", "<domain> team, <domain>."]),
    ({"USERDNSDOMAIN": "MS.ZETACORP.LOCAL"}, ["MS-MPI and Intel-MPI ok", "ms said"], ["MS-MPI and Intel-MPI ok", "<domain> said"]),
    ({"USERDOMAIN": "DYNA"}, ["LS-DYNA run", "dyna box"], ["LS-DYNA run", "<domain> box"]),
]


@pytest.mark.parametrize("env, lines, expected", HYPHEN_CASES)
def test_cli_mask_file_short_names_keep_hyphenated_vocabulary(tmp_path, capsys, monkeypatch, env, lines, expected):
    _clear_host_env(monkeypatch)
    _set_env(monkeypatch, env)
    rc, text = _mask_file_cli(tmp_path, lines)
    assert rc == 0, capsys.readouterr().out
    assert text.split("\n")[:-1] == expected
    m = g.default_masker()
    assert g.find_leaks(expected, m.sensitive) == [] and g.find_leaks([lines[-1]], m.sensitive) == [(0, "known_value")]
    # 이름이 하이픈 낱말보다 길면 보호하지 않는다(`ls-dyna-zeta` 꼴 이름은 그대로 가린다)
    assert g.Masker([("masked", "ls-dyna-zeta")]).text("x ls-dyna-zeta y") == "x <masked> y"


V5_ENV = {**B1K_ENV, **RANGE_ENV, "USERDNSDOMAIN": "RND.LS.LOCAL", "USERDOMAIN": "RND"}


def test_cli_report_with_verifier5_inputs_writes_a_closed_report(tmp_path, capsys, monkeypatch):
    """B1·권고 1–3 재현(보고서 경로): 같은 환경·배치 환경 값·로그 줄로 --log-excerpts 실행 → 종료 코드 0, 이름은 없고
    `LS-DYNA`는 그대로(2자 도메인 `LS`가 깨지 않음)."""
    _clear_host_env(monkeypatch)
    _set_env(monkeypatch, V5_ENV)
    root = tmp_path / "g3"
    log = B1K_LINES + ["ran on n17 and rack3-gpu07 with zbox8", " LS-DYNA job on LS by r760"]
    cfg = _wrapped_fake_cfg(tmp_path, log, {}, {"MO_NCPU": "{ncpu}", "MACHINES": "r760 zbox8"})
    rc = g.main(["--config", str(cfg), "--only", "error,bending", "--log-excerpts", "--out", str(root / "r.json")],
                out_root=root)
    printed = capsys.readouterr().out
    assert rc == 0, printed
    text = (root / "r.json").read_text(encoding="utf-8")
    words = set(re.findall(r"[0-9a-z가-힣]+", text.lower().replace("ls-dyna", " ")))
    for bad in B1K_NAMES + ("n17", "rack3", "gpu07", "zbox8", "rnd", "ls"):
        assert bad not in words, bad
    rep = json.loads(text)
    assert g.validate_report(rep) == [] and _table_violations(rep) == [] and rep["masking"]["leak_check"] == []
    head = rep["cases"]["bending"]["logs"]["d3hsp"]["head"]
    assert " LS-DYNA <redacted> on <redacted> by <redacted>" in head, "|".join(head)


def test_cli_without_lsdyna_exits_zero_with_verifier5_environment(tmp_path, capsys, monkeypatch):
    _clear_host_env(monkeypatch)
    _set_env(monkeypatch, V5_ENV)
    monkeypatch.delenv("MATOBSERVER_CONFIG", raising=False)
    root = tmp_path / "g3"
    assert g.main(["--config", str(_batch_cfg_file(tmp_path)), "--out", str(root / "r.json")], out_root=root) == 0
    out = capsys.readouterr().out
    assert "LS-DYNA not available (LS-DYNA 없음)" in out
    rep = json.loads((root / "r.json").read_text(encoding="utf-8"))
    assert rep["lsdyna"]["available"] is False and rep["masking"]["leak_check"] == []
    for name in BATCH_NAMES + B1K_NAMES:
        assert name not in out, name


def test_unreachable_unc_script_is_missing_not_unexpected_error(tmp_path, capsys, monkeypatch):
    """닿지 않는 UNC 공유의 `stat`은 Windows에서 pathlib 무시 목록 밖 OSError(네트워크 이름 조회 실패·시간 초과)를 낸다 —
    CI Windows 러너에서 `\\\\r770\\share\\run_mpp.bat`가 간헐적으로 그랬다. 「파일 없음」(LS-DYNA 없음, 종료 코드 0)으로 본다."""
    import errno

    real_stat = Path.stat

    def stat(self, *a, **kw):
        if "r770" in str(self):
            raise OSError(errno.ETIMEDOUT, "network path unreachable")
        return real_stat(self, *a, **kw)

    monkeypatch.setattr(Path, "stat", stat)
    cfg = g.load_support().fake_config(**{"solver.lsdyna.script": r"\\r770\share\run_mpp.bat",
                                          "solver.lsdyna.batch_command": BATCH_ARGS})
    with pytest.raises(OSError):
        Path(r"\\r770\share\run_mpp.bat").is_file()  # 대역이 실제로 무시 목록 밖 오류를 낸다
    assert g._is_file(r"\\r770\share\run_mpp.bat") is False
    assert g.config_summary(cfg)["script"]["exists"] is False
    assert g.lsdyna_availability(cfg) == (False, "solver.lsdyna.script points to a file that does not exist")
    test_cli_without_lsdyna_exits_zero_with_verifier5_environment(tmp_path, capsys, monkeypatch)


#: 권고 6: 대소문자 섞인 긴 시험 이름·매개변수(pytest 노드 ID)는 긴 토큰으로 보지 않는다
NODE_ID_LINES = [
    (f"{THIS}::TestVerifier5CollectSensitiveHostVariables::test_Mixed_Case_Name_With_Digits_42"
     "[LongParamAbc123Def456Ghi789] PASSED [ 50%]"),
    f"FAILED {THIS}::test_cli_mask_file_HPC_node_variables_Verifier5x - assert 1",
    f"{THIS}::test_s16axisymcylinderimplicitslope2 PASSED",
]


def test_pytest_node_ids_are_not_long_tokens():
    m = _masker()
    text, n, left = g.mask_text_checked("\n".join(NODE_ID_LINES), m)
    assert text.split("\n") == NODE_ID_LINES and n == 0 and left == []
    # 노드 ID 밖의 같은 꼴은 그대로 잡는다(줄째 가림·토큰 치환)
    odd = ["tok Abcdef_12345_Ghijkl_67890_Mnopqr_xyz", f"{THIS}::test_x ghp_0123456789abcdefghijABCDEFGHIJ0123",
           "id TestVerifier5CollectSensitiveHostVariables"]
    text, n, left = g.mask_text_checked("\n".join(odd), m)
    assert text.split("\n") == [g.LINE_REDACTED, f"{THIS}::test_x <token>", "id <token>"] and n == 1 and left == []
    assert {k for _i, k in g.find_leaks(odd, [])} == {"long_token"}


#: 권고 4: 민감 값 130개에서 줄당 비용이 민감 값 수에 거의 비례하지 않는다(값마다 정규식을 돌리지 않고 부분 문자열 사전 검사)
PERF_SENSITIVE = ([("user", "kimcs"), ("host", "WS-ZETA07"), ("domain", "RND.ZETACORP.LOCAL"), ("domain", "ZETACORP"),
                   ("domain", "RND"), ("host", "제타"), ("masked", "Hanbit Tech"), ("range", "n[0-300]"),
                   (g.DERIVED, "제타서버"), (g.DERIVED, "zbox8")]
                  + [(g.DERIVED, f"lic{i:02d}") for i in range(40)] + [(g.DERIVED, f"cn{i:02d}") for i in range(40)]
                  + [(g.DERIVED, f"hpc{c}") for c in "abcdefghijklmnopqrstuvwxyz"]
                  + [(g.DERIVED, f"r{750 + i}") for i in range(14)])
PERF_LINES = [
    f"{THIS}::test_cli_mask_file_hpc_node_variables[env3-lines3] PASSED     [ 50%]",
    "E   AssertionError: assert {'a': 1, 'b': 2} == {'a': 1}",
    "        assert g.main(['--config', str(cfg), '--out', str(root / 'r.json')], out_root=root) == 0",
    " Problem cycle      =      4060   problem time = 1.0000E+00",
    "matobserver/solvers/lsdyna/runner.py:123: in run",
    "==================== 3 passed, 9 skipped in 12.34s ====================",
]


def _timed_mask(text, sensitive):
    import time

    t0 = time.perf_counter()
    out = g.mask_text_checked(text, g.Masker(sensitive))
    return time.perf_counter() - t0, out


def test_masking_speed_with_130_sensitive_values():
    assert len(PERF_SENSITIVE) == 130
    small = "\n".join(f"{PERF_LINES[i % len(PERF_LINES)]} {i}" for i in range(5000))
    base, _ = _timed_mask(small, [])
    with_values, _ = _timed_mask(small, PERF_SENSITIVE)
    assert with_values < 2.5 * base + 0.2, (base, with_values)  # 이전: 약 5.7배
    big = "\n".join(f"{PERF_LINES[i % len(PERF_LINES)]} {i}" for i in range(100_000))
    took, (text, n, left) = _timed_mask(big, PERF_SENSITIVE)
    assert took < 45.0, took  # 이전: 같은 PC 에서 약 73초(Verifier: 30만 줄 약 6분)
    assert n == 0 and left == [] and text.split("\n")[1] == PERF_LINES[1] + " 1"


#: 권고 5: 한 줄 길이에 선형 — 앞쪽 고정 없는 정규식(`_AT_TOKEN`, `_SECRET_KV`, `_IP_CAND`)이 긴 낱말 연속에서 제곱으로 늘지 않게
LONG_LINE_SHAPES = {
    "word": lambda n: "a" * n + " x", "token_run": lambda n: "token" * (n // 5) + " x", "pwd_run": lambda n: "pwd" * (n // 3),
    "one_dot": lambda n: "1." * (n // 2) + "x", "colon": lambda n: "a:" * (n // 2) + "x", "dotted": lambda n: "a." * (n // 2) + "_",
    "slash": lambda n: "a/" * (n // 2) + "x", "backslash": lambda n: "a\\" * (n // 2) + "x", "at_end": lambda n: "a" * n + "@",
    "hex": lambda n: "a" * n + "g", "spaces_path": lambda n: "C:\\" + "a " * (n // 2), "names": lambda n: "kimcs r750 " * (n // 11),
    "license": lambda n: "license server " + "a " * (n // 2), "hangul": lambda n: "제타서버의 " * (n // 6),
}


@pytest.mark.parametrize("shape", sorted(LONG_LINE_SHAPES))
def test_long_lines_take_linear_time(shape):
    took, (_text, _n, left) = _timed_mask(LONG_LINE_SHAPES[shape](100_000), PERF_SENSITIVE)
    assert took < 3.0, took  # 이전: 낱말 연속 2만 자 21초·4만 자 71초, `1.` 2만 자 12.8초
    assert left == []


# ================================================================ 6차 Verifier: UTF-16 입력, 튜닝 변수 값, 노드 ID 의 키 낱말, 설정 경고
#: 권고 1: Windows PowerShell 5.1 의 `>`·`Out-File`은 UTF-16 LE(BOM 있음)로 저장한다. BOM 없는 UTF-16·UTF-32 도 알아본다
ENCODED_TEXT = "r770의 메모리\r\nzbox8 ok — 3 passed in 1.23s\n"
ENCODINGS = {
    "utf-8": lambda t: t.encode("utf-8"), "utf-8-bom": lambda t: b"\xef\xbb\xbf" + t.encode("utf-8"),
    "utf-16-le-bom": lambda t: b"\xff\xfe" + t.encode("utf-16-le"), "utf-16-be-bom": lambda t: b"\xfe\xff" + t.encode("utf-16-be"),
    "utf-16-le": lambda t: t.encode("utf-16-le"), "utf-16-be": lambda t: t.encode("utf-16-be"),
    "utf-32-le-bom": lambda t: b"\xff\xfe\x00\x00" + t.encode("utf-32-le"),
    "utf-32-be-bom": lambda t: b"\x00\x00\xfe\xff" + t.encode("utf-32-be"),
    "utf-32-le": lambda t: t.encode("utf-32-le"), "utf-32-be": lambda t: t.encode("utf-32-be"),
    "cp949": lambda t: t.replace("—", "-").encode("cp949"),
}


@pytest.mark.parametrize("enc", sorted(ENCODINGS))
def test_read_text_recognizes_boms_and_bomless_wide_encodings(tmp_path, enc):
    p = tmp_path / "out.txt"
    p.write_bytes(ENCODINGS[enc](ENCODED_TEXT))
    want = ENCODED_TEXT.replace("\r\n", "\n")
    assert g.read_text(p, strict=True) == (want.replace("—", "-") if enc == "cp949" else want)


def test_read_text_rejects_undecodable_bytes_only_in_strict_mode(tmp_path):
    p = tmp_path / "bad.txt"
    p.write_bytes(b"r770 \x80\xff\xfe\x81 ok\n")  # UTF-8 도 cp949 도 아니다
    with pytest.raises(UnicodeError):
        g.read_text(p, strict=True)
    assert g.read_text(p).startswith("r770 \ufffd")  # LS-DYNA 로그(엄격하지 않음)는 대체 문자로 읽는다
    odd = tmp_path / "odd.txt"
    odd.write_bytes(b"\xff\xfe" + "r770".encode("utf-16-le") + b"\x00")  # BOM 은 UTF-16 인데 바이트 수가 홀수
    with pytest.raises(UnicodeError):
        g.read_text(odd, strict=True)


def _env_cfg_file(tmp_path, batch_env, name="env.yaml") -> Path:
    cfg = tmp_path / name
    env = "".join(f"      {k}: '{v}'\n" for k, v in batch_env.items())
    cfg.write_text("solver:\n  lsdyna:\n    script: 'C:/x/run_mpp.bat'\n    batch_env:\n" + env, encoding="utf-8")
    return cfg


@pytest.mark.parametrize("enc", ["utf-16-le-bom", "utf-16-le", "utf-16-be-bom", "utf-8-bom", "cp949"])
def test_cli_mask_file_utf16_input_masks_batch_env_names(tmp_path, capsys, monkeypatch, enc):
    """재현: batch_env `MACHINES: 'zbox8 r770'`, `r770의 메모리`를 UTF-16 LE(BOM 있음·없음)로 저장한 --mask-file 입력 —
    이전에는 한글이 깨지며 ASCII 가 이름에 붙어(`r770X…`) 이름이 남았다."""
    _clear_host_env(monkeypatch)
    cfg = _env_cfg_file(tmp_path, {"MACHINES": "zbox8 r770"})
    root = tmp_path / "g3"
    src = tmp_path / "raw.txt"
    src.write_bytes(ENCODINGS[enc]("r770의 메모리\r\nzbox8 대기\r\n"))
    rc = g.main(["--config", str(cfg), "--mask-file", str(src), "--out", str(root / "m.txt")], out_root=root)
    assert rc == 0, capsys.readouterr().out
    assert (root / "m.txt").read_text(encoding="utf-8") == "<redacted>의 메모리\n<redacted> 대기\n"


def test_cli_mask_file_rejects_undecodable_input_with_exit_2(tmp_path, capsys):
    root = tmp_path / "g3"
    root.mkdir()
    dst = root / "m.txt"
    dst.write_text("old masked copy", encoding="utf-8")
    src = tmp_path / "raw.txt"
    src.write_bytes(b"r770 \x80\xff\xfe\x81 ok\n")
    rc = g.main(["--mask-file", str(src), "--out", str(dst), "--overwrite"], out_root=root)
    out = capsys.readouterr().out
    assert rc == 2 and not dst.exists()  # 이전 결과도 남기지 않는다
    assert "not text in UTF-8, UTF-16, UTF-32 or cp949" in out and "UTF-8" in out and str(tmp_path) not in out


#: 권고 2: OpenMP·MPI·MKL 튜닝 변수의 키워드·숫자 값은 이름이 아니다(이름에 HOST·NODE 가 든 변수와 목록 밖 낱말은 그대로)
TUNING_ENV = {"OMP_PROC_BIND": "close", "OMP_PLACES": "cores", "KMP_AFFINITY": "granularity=fine,compact,1,0",
              "I_MPI_PIN_DOMAIN": "core", "I_MPI_PIN_ORDER": "scatter", "MKL_CBWR": "AVX2", "KMP_HW_SUBSET": "1s,4c,2t",
              "I_MPI_HYDRA_BOOTSTRAP": "service", "OMP_WAIT_POLICY": "passive", "KMP_CPUINFO_MASK": "0xff",
              "I_MPI_FABRICS": "shm:ofi", "OMP_SCHEDULE": "dynamic,4", "MKL_THREADING_LAYER": "sequential",
              "I_MPI_HYDRA_HOST_FILE": "zbox9", "OMP_DISPLAY_ENV": "zetanode7", "MACHINES": "spread r790"}
TUNING_KEPT = ("zbox9", "zetanode7", "r790", "spread")  # HOST 변수의 값, 목록 밖 낱말, 튜닝 변수가 아닌 변수의 값
TUNING_DROPPED = ("close", "cores", "fine", "compact", "scatter", "avx2", "1s", "4c", "2t", "service", "passive", "0xff",
                  "shm", "ofi", "dynamic", "sequential", "granularity")


def test_collect_sensitive_skips_tuning_keywords_and_numbers():
    sens = g.collect_sensitive({}, {"solver.lsdyna.batch_env": TUNING_ENV}, probe_machine=False)
    vals = {v.lower() for _l, v in sens}
    assert set(TUNING_KEPT) <= vals and not vals & set(TUNING_DROPPED), sorted(vals)
    # 이름 마디에 HOST·NODE·LIC… 가 든 변수의 값은 튜닝 변수로 보지 않는다(`OMP_WAIT_POLICY`의 `lic`은 마디 처음이 아니다)
    for host_var in ("I_MPI_HYDRA_HOST_FILE", "OMPI_MCA_orte_default_hostfile", "I_MPI_HYDRA_NODES", "MKL_LICENSE"):
        sens = g.collect_sensitive({}, {"solver.lsdyna.batch_env": {host_var: "core"}}, probe_machine=False)
        assert ("redacted", "core") in sens, host_var
    assert g._tuning_var("OMP_WAIT_POLICY") and not g._tuning_var("MACHINES") and not g._tuning_var("")
    sens = g.collect_sensitive({"MACHINES": "x"}, {"solver.lsdyna.batch_env": {"I_MPI_PIN_DOMAIN": "core"}}, probe_machine=False)
    assert sens == []
    # 이 PC 환경변수도 같이: `I_MPI_PIN_DOMAIN`(이름에 DOMAIN)의 `core`는 넣지 않는다
    assert g.collect_sensitive({"I_MPI_PIN_DOMAIN": "core", "I_MPI_AUTH_KEY": "zetakey9"}, probe_machine=False) \
        == [("redacted", "zetakey9")]
    # 튜닝 키워드는 이 도구의 어휘가 아니다 — 다른 변수의 같은 이름(`compact` 클러스터)은 그대로 넣는다
    assert "compact" not in g._own_words() and "compact" not in g._closed_tokens()
    assert ("redacted", "compact") in g.collect_sensitive({"CCP_SCHEDULER": "compact"}, probe_machine=False)


def test_cli_mask_file_tuning_values_do_not_mask_common_words(tmp_path, capsys, monkeypatch):
    _clear_host_env(monkeypatch)
    cfg = _env_cfg_file(tmp_path, TUNING_ENV)
    keep = ["closed file, compact scatter service passive dynamic sequential fine 1s 4c 0xff",
            "tests/unit/core/test_config.py::test_load_defaults PASSED [ 10%]", "3 passed in 1.23s"]
    hide = ["copy from zbox9 to zetanode7, r790 failed"]
    root = tmp_path / "g3"
    src = tmp_path / "raw.txt"
    src.write_text("\n".join(keep + hide) + "\n", encoding="utf-8")
    rc = g.main(["--config", str(cfg), "--mask-file", str(src), "--out", str(root / "m.txt")], out_root=root)
    assert rc == 0, capsys.readouterr().out
    assert (root / "m.txt").read_text(encoding="utf-8").split("\n")[:-1] == keep + [
        "copy from <redacted> to <redacted>, <redacted> failed"]


#: 권고 3: 파일명·시험 이름에 auth·token·secret·license·customer 가 든 pytest 노드 ID 는 키 이름·라이선스 줄 규칙에 걸리지 않는다
NODE_KEY_LINES = [
    "tests/api/test_b3_auth.py::test_token_never_echoed PASSED [ 10%]",
    "PASSED tests/unit/cli/test_token.py::test_token_file_roundtrip",
    "tests/contract/test_solver_contract.py::test_s7_license_retry_then_license_timeout PASSED",
    "FAILED tests/unit/ops/test_b18_file_secret.py::test_secret_from_file - assert 1",
    "[gw0] [ 50%] PASSED tests/api/test_b3_auth.py::test_no_token_is_401_auth_required[GET-/v1/calibrations]",
    "tests/api/test_b3_auth.py::test_health_needs_no_token",
]
NODE_KEY_MASKED = NODE_KEY_LINES[:4] + [
    "[gw0] [ 50%] PASSED tests/api/test_b3_auth.py::test_no_token_is_401_auth_required[<path>]", NODE_KEY_LINES[5]]


def test_pytest_node_ids_with_key_words_in_names_are_kept():
    m = g.Masker([(g.DERIVED, "licsrv01")])
    text, n, left = g.mask_text_checked("\n".join(NODE_KEY_LINES), m)
    assert text.split("\n") == NODE_KEY_MASKED and n == 0 and left == []
    raw_kinds = {k for _i, k in g.find_leaks(NODE_KEY_LINES, m.sensitive)}  # 원문: 매개변수 속 `/v1/…`만(상대 경로 꼴)
    assert raw_kinds <= {"relative_path"} and g.find_leaks(["<path>.py::test_customer_name x"], []) == []
    # 노드 ID 밖(뒤에 이어진 값, 매개변수, 메시지)은 그대로 가린다
    odd = ["tests/api/test_b3_auth.py::test_x token=abc123", "tests/api/test_b3_auth.py::test_auth=secret9",
           ("FAILED tests/contract/test_solver_contract.py::test_s7_license_retry_then_license_timeout - license server "
            "licsrv01 down"), "auth_token=tests/api/test_b3_auth.py::test_x", "tests/api/test_b3_auth.py::test_x[token=abc12]"]
    text, n, left = g.mask_text_checked("\n".join(odd), m)
    for bad in ("abc123", "secret9", "licsrv01", "abc12"):
        assert bad not in text, (bad, text)
    assert text.split("\n")[0] == "tests/api/test_b3_auth.py::test_x token=<redacted>" and left == []
    assert {k for _i, k in g.find_leaks(odd, m.sensitive)} >= {"secret_value", "known_value"}


def test_cli_mask_file_node_ids_with_key_words(tmp_path, capsys):
    rc, text = _mask_file_cli(tmp_path, NODE_KEY_LINES)
    assert rc == 0, capsys.readouterr().out
    assert text.split("\n")[:-1] == NODE_KEY_MASKED


#: 권고 4: --mask-file 이 설정을 읽지 못하면 배치 설정 값이 민감 값에서 빠졌다고 화면에 한 줄 알린다(값·경로 없이)
def test_cli_mask_file_warns_when_the_config_cannot_be_read(tmp_path, capsys):
    root = tmp_path / "g3"
    src = tmp_path / "raw.txt"
    src.write_text("3 passed\n", encoding="utf-8")
    bad = tmp_path / "secretproj_cfg.yaml"
    bad.write_text("solver: [unclosed\n", encoding="utf-8")
    for cfg in (tmp_path / "missing_zeta.yaml", bad):
        assert g.main(["--config", str(cfg), "--mask-file", str(src), "--out", str(root / "m.txt"), "--overwrite"],
                      out_root=root) == 0
        out = capsys.readouterr().out
        warn = [ln for ln in out.split("\n") if ln.startswith("WARNING:")]
        assert len(warn) == 1 and "batch settings" in warn[0] and "NOT masked" in warn[0], out
        assert str(tmp_path) not in out and "zeta" not in out and "secretproj" not in out
    assert g.main(["--config", str(_env_cfg_file(tmp_path, {"MACHINES": "r790"})), "--mask-file", str(src), "--out",
                   str(root / "m.txt"), "--overwrite"], out_root=root) == 0
    assert "WARNING" not in capsys.readouterr().out


# ================================================================ 7차 Verifier: 혼합 인코딩, 노드 ID 의 라이선스 줄, 노드 ID 꼴 값·튜닝 변수
#: 권고 1: Windows PowerShell 5.1 의 `>>`는 기존 파일의 인코딩과 무관하게 UTF-16 LE 로 덧붙인다. 접합부 바이트 수가 짝수면
#: 한쪽이 깨진 글자(주로 한자)로 읽혀 이름이 남고, 깨진 글자를 원래 인코딩으로 되돌리면 이름·홈 경로·서버가 복원된다
MIXED_TEXT = "r770의 메모리\r\nzbox8 대기 C:\\Users\\wangi\\x.k\r\nlicense zetalic01 실패\r\n"
MIXED_NAMES = ("r770", "zbox8", "wangi", "zetalic01")
#: 정상 출력(한 인코딩): 한글(널 바이트가 하위 자리에 오는 `대`·`가` 포함), 흔한 기호, 상자 그리기, 한글 호환 자모, 그림 문자,
#: 한자 한 글자, 대체 문자만 든 문자열
LEGIT_TEXT = (f"{THIS}::test_load_defaults PASSED [ 10%]\r\n"
              "결과 대기 가능 — 정상 종료 확인 … ═══ ※ ≥ 0.5 ㅋㅋ \U0001F680 ✅ 「결과」 結 →\r\n"
              "E   AssertionError: '정상 종료' not in '\ufffd\ufffd\ufffd \ufffd\ufffd\ufffd\ufffd'\r\n"
              "==================== 3 passed, 9 skipped in 12.34s ====================\r\n")
_BIG16 = (LEGIT_TEXT * 60).encode("utf-16-le")
MIXED_INPUTS = {
    "utf8+utf16le": MIXED_TEXT.encode() + MIXED_TEXT.encode("utf-16-le"),  # 재현 1(BOM 없는 UTF-16 으로 판정)
    "bom16+cp949": b"\xff\xfe" + MIXED_TEXT.encode("utf-16-le") + MIXED_TEXT.encode("cp949"),  # 재현 2
    "cp949+utf16le": MIXED_TEXT.encode("cp949") + MIXED_TEXT.encode("utf-16-le"),
    "bom16+utf8": b"\xff\xfe" + MIXED_TEXT.encode("utf-16-le") + MIXED_TEXT.encode(),
    "big16+short-ascii": b"\xff\xfe" + _BIG16 + b"r770\r\n",  # 작은 비-UTF-16 구간(바이트 쌍 꼴 연속)
    "big16+short-korean": b"\xff\xfe" + _BIG16 + "대기\r\n".encode(),  # 깨진 글자 비율
    "big16+big-utf8": b"\xff\xfe" + _BIG16 + (LEGIT_TEXT * 60).encode(),  # 블록 상위 자리에 널이 없다
    "big-utf8+utf16le": (LEGIT_TEXT * 60).encode() + "zbox8 r770\r\n".encode("utf-16-le"),  # UTF-8 로 판정 + 널 바이트
    "utf16le+utf16be": b"\xff\xfe" + _BIG16 + MIXED_TEXT.encode("utf-16-be"),
    "utf16-misaligned": b"\xff\xfe" + _BIG16 + b"x" + _BIG16 + b"y",  # 정렬이 어긋난 UTF-16(하위 자리 널)
}


@pytest.mark.parametrize("case", sorted(MIXED_INPUTS))
def test_read_text_rejects_mixed_encodings_only_in_strict_mode(tmp_path, case):
    p = tmp_path / "mixed.txt"
    p.write_bytes(MIXED_INPUTS[case])
    with pytest.raises(g.MixedEncodingError):
        g.read_text(p, strict=True)
    assert isinstance(g.read_text(p), str)  # LS-DYNA 로그(엄격하지 않음)는 지금처럼 읽는다


LEGIT_ENCODINGS = {
    "utf-8": lambda t: t.encode(), "utf-8-bom": lambda t: b"\xef\xbb\xbf" + t.encode(),
    "utf-16-le-bom": lambda t: b"\xff\xfe" + t.encode("utf-16-le"), "utf-16-le": lambda t: t.encode("utf-16-le"),
    "utf-16-be-bom": lambda t: b"\xfe\xff" + t.encode("utf-16-be"),
    "utf-32-le-bom": lambda t: b"\xff\xfe\x00\x00" + t.encode("utf-32-le"),
    "cp949": lambda t: t.encode("cp949", errors="ignore"),
}


@pytest.mark.parametrize("enc", sorted(LEGIT_ENCODINGS))
def test_read_text_accepts_single_encoding_files_with_symbols_and_hangul(tmp_path, enc):
    text = LEGIT_TEXT * 60
    p = tmp_path / "out.txt"
    p.write_bytes(LEGIT_ENCODINGS[enc](text))
    want = (text.encode("cp949", errors="ignore").decode("cp949") if enc == "cp949" else text).replace("\r\n", "\n")
    assert g.read_text(p, strict=True) == want


def test_mixed_encoding_checks_each_layer():
    # UTF-8·cp949 로 읽은 파일의 널 바이트
    assert g._mixed_encoding(b"ok\x00", "utf-8", "ok\x00") and g._mixed_encoding(b"ok\x00", "cp949", "ok\x00")
    # UTF-16 블록: 상위 바이트 자리에 널이 하나도 없는 64바이트 이상 블록(ASCII 없는 구간), 하위 자리 널이 더 많은 블록(정렬 어긋남)
    hangul = ("정상종료확인" * 700).encode("utf-16-le")
    body = _BIG16[:4096] + hangul
    assert g._mixed_encoding(body, "utf-16-le", body.decode("utf-16-le"))
    assert not g._mixed_encoding(_BIG16, "utf-16-le", _BIG16.decode("utf-16-le"))
    shifted = b"x" + _BIG16[:8191]
    assert g._mixed_encoding(shifted, "utf-16-le", shifted.decode("utf-16-le"))
    be = (LEGIT_TEXT * 60).encode("utf-16-be")
    assert not g._mixed_encoding(be, "utf-16-be", be.decode("utf-16-be"))
    # 1바이트 글자 둘을 한 글자로 읽은 꼴의 연속(`r770\r\n` → 3글자)
    assert g._byte_pair_run(b"r770\r\n".decode("utf-16-le"))
    assert g._byte_pair_run(b"\x00r\x007\x000".decode("utf-16-le"))  # 정렬이 어긋난 UTF-16 의 ASCII
    for ok in ("메모리", "……※═══", "ㅋㅋ", "結果", "\U0001F680✅", "「결과」"):
        assert not g._byte_pair_run(ok), ok
    # 깨진 글자 비율(한자·사용자 정의 영역·미할당). 대체 문자만 든 줄, 한자 한두 글자는 정상
    assert g._garbled_line("대기\r\n".encode().decode("utf-16-le")) and g._garbled_line("漢字表記 확인")
    for ok in ("'\ufffd\ufffd\ufffd \ufffd\ufffd\ufffd\ufffd'", "결과(結果) 확인", "정상 종료 — 3 passed"):
        assert not g._garbled_line(ok), ok


@pytest.mark.parametrize("case", ["utf8+utf16le", "bom16+cp949"])
def test_cli_mask_file_rejects_mixed_encodings_with_exit_2(tmp_path, capsys, monkeypatch, case):
    """재현: batch_env `MACHINES: 'zbox8 r770 zetalic01'` + `>>`로 섞인 입력 — 이전에는 종료 코드 0 이고 한쪽이 깨진 글자로
    게시본에 남았다(UTF-16 LE 로 다시 부호화하면 이름·홈 경로·서버가 복원)."""
    _clear_host_env(monkeypatch)
    cfg = _env_cfg_file(tmp_path, {"MACHINES": "zbox8 r770 zetalic01"})
    root = tmp_path / "g3"
    root.mkdir()
    dst = root / "m.txt"
    dst.write_text("old masked copy", encoding="utf-8")
    src = tmp_path / "raw.txt"
    src.write_bytes(MIXED_INPUTS[case])
    rc = g.main(["--config", str(cfg), "--mask-file", str(src), "--out", str(dst), "--overwrite"], out_root=root)
    out = capsys.readouterr().out
    assert rc == 2 and not dst.exists(), out  # 이전 결과도 남기지 않는다
    assert "mixes text encodings" in out and "'>>'" in out and "UTF-8" in out and str(tmp_path) not in out
    assert not any(n in out for n in MIXED_NAMES)
    # 한 인코딩으로만 저장한 같은 내용은 그대로 가린다
    for data in (MIXED_TEXT.encode(), b"\xff\xfe" + MIXED_TEXT.encode("utf-16-le"), MIXED_TEXT.encode("cp949")):
        src.write_bytes(data)
        assert g.main(["--config", str(cfg), "--mask-file", str(src), "--out", str(dst), "--overwrite"],
                      out_root=root) == 0
        text = dst.read_text(encoding="utf-8")
        assert not any(n in text for n in MIXED_NAMES) and text.startswith("<redacted>의 메모리\n"), text


#: 권고 2: 노드 ID(파일 경로·시험 이름)에만 license·hostname 낱말이 있어도 같은 줄의 매개변수·노드 ID 밖은 어휘로 거른다
NODE_LICENSE_LINES = [
    f"{THIS}::test_license_server[zbox99] PASSED",
    f"FAILED {THIS}::test_license_c - RuntimeError: cannot reach zetalic99",
    f"{THIS}::test_hostname_lookup[r750-zbox99] PASSED [ 50%]",
    "FAILED tests/test_license.py::test_c - RuntimeError: cannot reach zetalic99",
]
NODE_LICENSE_MASKED = [
    f"{THIS}::test_license_server[<redacted>] PASSED",
    f"FAILED {THIS}::test_license_c <redacted> cannot <redacted>",
    f"{THIS}::test_hostname_lookup[<redacted>] PASSED [ 50%]",
    "FAILED <path>.py::test_c <redacted> cannot <redacted>",
]


def test_license_words_only_in_node_ids_still_filter_the_rest_of_the_line():
    text, n, left = g.mask_text_checked("\n".join(NODE_LICENSE_LINES), g.Masker([]))
    assert text.split("\n") == NODE_LICENSE_MASKED and n == 0 and left == []
    for bad in ("zbox99", "zetalic99", "r750"):
        assert bad not in text
    # 잔류 검사도 줄 전체로 본다: 노드 ID 의 hostname 뒤, 노드 ID 밖의 값
    assert ("sensitive_key_value" in {k for _i, k in g.find_leaks([NODE_LICENSE_LINES[2]], [])})
    # 노드 ID 밖에 값이 없으면 그대로(6차: 파일명·시험 이름의 키 낱말은 남긴다)
    kept = [f"{THIS}::test_license_server PASSED [ 10%]", f"{THIS}::TestCustomer::test_hostname[] PASSED"]
    assert g.mask_text_checked("\n".join(kept), g.Masker([]))[0].split("\n") == kept


def test_cli_mask_file_license_words_in_node_ids(tmp_path, capsys):
    rc, text = _mask_file_cli(tmp_path, NODE_LICENSE_LINES)
    assert rc == 0, capsys.readouterr().out
    assert text.split("\n")[:-1] == NODE_LICENSE_MASKED


#: 권고 3: 키 이름 규칙은 키가 노드 ID 밖이면 값이 노드 ID 꼴이어도 가린다
SECRET_NODE_LINES = ["token: hunter2.py::x", "password = s3cr3t.py::abc", f"auth_header: {THIS}::test_y",
                     f"{THIS}::test_token_x token: hunter2.py::x"]
SECRET_NODE_MASKED = ["token: <redacted>", "password = <redacted>", "auth_header: <redacted>",
                      f"{THIS}::test_token_x token: <redacted>"]


def test_secret_values_shaped_like_node_ids_are_masked():
    text, n, left = g.mask_text_checked("\n".join(SECRET_NODE_LINES), g.Masker([]))
    assert text.split("\n") == SECRET_NODE_MASKED and n == 0 and left == []
    for bad in ("hunter2", "s3cr3t"):
        assert bad not in text
    assert all("secret_value" in {k for _i, k in g.find_leaks([ln], [])} for ln in SECRET_NODE_LINES)
    # 키 낱말이 노드 ID 의 파일 경로·시험 이름 안이면(6차) 그대로
    assert g.mask_text_checked("\n".join(NODE_KEY_LINES[:4]), g.Masker([]))[0].split("\n") == NODE_KEY_LINES[:4]


def test_tuning_vars_with_user_key_pass_token_secret_auth_are_not_tuning():
    for name in ("MKL_USER", "I_MPI_AUTH_KEY", "KMP_PASSWORD", "OMP_TOKEN_FILE", "I_MPI_SECRET", "MKL_KEY"):
        assert not g._tuning_var(name), name
    assert g._tuning_var("OMP_PROC_BIND") and g._tuning_var("I_MPI_PIN_DOMAIN") and g._tuning_var("OMP_WAIT_POLICY")
    env = {"MKL_USER": "service", "I_MPI_AUTH_KEY": "1234a", "OMP_PLACES": "cores", "KMP_CPUINFO_MASK": "0xff"}
    vals = {v for _l, v in g.collect_sensitive({}, {"solver.lsdyna.batch_env": env}, probe_machine=False)}
    assert {"service", "1234a"} <= vals and not vals & {"cores", "0xff"}, sorted(vals)


#: `-genv 이름 값`·`-env 이름 값`·`-x 이름=값`(한 인자에 이어 쓴 꼴 포함)의 값은 그 변수가 튜닝 변수면 튜닝 키워드 규칙으로
GENV_ARGS = ["mpiexec", "-genv", "I_MPI_PIN_DOMAIN", "core", "-env", "OMP_PROC_BIND", "close",
             "-x", "KMP_AFFINITY=compact", "-genv I_MPI_PIN_ORDER scatter", "/genv", "OMP_PLACES", "sockets",
             "-hosts", "1", "r750", "4", "-genv", "MACHINE_LIST", "zbox9", "-genv", "I_MPI_AUTH_KEY", "1234a",
             "-genv", "I_MPI_HYDRA_HOST_FILE", "core7x"]


def test_batch_command_env_flags_apply_tuning_keywords():
    pairs = g._arg_env_pairs(GENV_ARGS)
    assert ("I_MPI_PIN_DOMAIN", "core") in pairs and ("KMP_AFFINITY", "KMP_AFFINITY=compact") in pairs
    assert ("I_MPI_PIN_ORDER", "scatter") in pairs and ("OMP_PLACES", "sockets") in pairs and ("", "r750") in pairs
    vals = {v for _l, v in g.collect_sensitive({}, {"solver.lsdyna.batch_command": GENV_ARGS}, probe_machine=False)}
    assert {"r750", "zbox9", "1234a", "core7x"} <= vals, sorted(vals)
    assert not vals & {"core", "close", "compact", "scatter", "sockets"}, sorted(vals)
    # 튜닝 변수가 아닌 자리의 같은 낱말은 그대로 넣는다
    other = ["-hosts", "close", "-genv", "MACHINES", "compact"]
    vals = {v for _l, v in g.collect_sensitive({}, {"solver.lsdyna.batch_command": other}, probe_machine=False)}
    assert {"close", "compact"} <= vals


def test_cli_mask_file_batch_command_env_flags(tmp_path, capsys, monkeypatch):
    _clear_host_env(monkeypatch)
    cfg = tmp_path / "genv.yaml"
    cfg.write_text("solver:\n  lsdyna:\n    script: 'C:/x/run_mpp.bat'\n    batch_command: ["
                   + ", ".join(f"'{a}'" for a in GENV_ARGS) + "]\n", encoding="utf-8")
    keep = ["closed file, compact scatter sockets", "tests/unit/core/test_config.py::test_load_defaults PASSED [ 10%]"]
    root = tmp_path / "g3"
    src = tmp_path / "raw.txt"
    src.write_text("\n".join(keep + ["copy from r750 to zbox9 failed"]) + "\n", encoding="utf-8")
    rc = g.main(["--config", str(cfg), "--mask-file", str(src), "--out", str(root / "m.txt")], out_root=root)
    assert rc == 0, capsys.readouterr().out
    assert (root / "m.txt").read_text(encoding="utf-8").split("\n")[:-1] == keep + [
        "copy from <redacted> to <redacted> failed"]


# ================================================================ 8차 Verifier: UTF-16 뒤의 짧은 한글 위주 1바이트 인코딩 줄, 괄호 보존
#: 권고 1: UTF-16 본문 뒤에 붙은 짧은 한글 위주 cp949 줄은 바이트 쌍 꼴·깨진 글자 비율로 드러나지 않는다(이전: 종료 코드 0,
#: 끝에 `㝲〷ꆿ…` — 다시 부호화하면 이름 복원). 1바이트 인코딩의 CR·LF 가 UTF-16 코드 단위에 들어간 꼴로 거부한다
NODE_BODY = "tests/unit/solvers_lsdyna/test_adapter.py::test_case PASSED [ 50%]\r\n" * 40
SHORT_CP949_LINES = ["r770에서 돌린 결과\r\n", "아래는 zbox8 서버의 시험 결과입니다.\r\n", "시험 장비: r770 (재실행)\r\n"]


@pytest.mark.parametrize("bom, body_enc", [(b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"), (b"", "utf-16-le")])
@pytest.mark.parametrize("line", SHORT_CP949_LINES)
def test_read_text_rejects_short_cp949_lines_after_utf16(tmp_path, bom, body_enc, line):
    p = tmp_path / "mixed.txt"
    for tail in (line.encode("cp949"), line.encode("utf-8")):
        data = bom + NODE_BODY.encode(body_enc) + tail
        if len(data) % 2:
            continue  # 홀수 길이는 UTF-16 으로 읽히지 않는다(이미 거부)
        p.write_bytes(data)
        with pytest.raises(UnicodeError):  # 섞임으로(MixedEncodingError) 또는 UTF-16 으로 읽히지 않아서(대리 쌍 깨짐) 거부
            g.read_text(p, strict=True)


def test_read_text_rejects_random_short_appends_after_utf16(tmp_path):
    """무작위 덧붙임: 짝수 길이 cp949 한 줄(한글 위주, ASCII 이름 섞임)과 다른 바이트 순서의 UTF-16 한 줄."""
    import random

    rnd = random.Random(20261203)
    words = ["시험", "결과", "장비", "서버", "에서", "돌린", "재실행", "확인", "실패", "대기", "정상", "종료", "입니다", "의"]
    names = ["r770", "zbox8", "zetalic01", "cn01", "wangi", "A1"]
    p = tmp_path / "mixed.txt"
    for _ in range(200):
        line = " ".join(rnd.choice(words + names[: rnd.randint(0, len(names))]) for _ in range(rnd.randint(1, 6)))
        cp = (line + "\r\n").encode("cp949")
        if len(cp) % 2:
            cp = (line + ".\r\n").encode("cp949")
        le, be = NODE_BODY.encode("utf-16-le"), NODE_BODY.encode("utf-16-be")
        other_be, other_le = (line + "\r\n").encode("utf-16-be"), (line + "\r\n").encode("utf-16-le")
        for data in (b"\xff\xfe" + le + cp, b"\xfe\xff" + be + cp, b"\xff\xfe" + le + other_be, b"\xfe\xff" + be + other_le):
            p.write_bytes(data)
            with pytest.raises(UnicodeError):  # 섞임 또는 UTF-16 으로 읽히지 않음 — 어느 쪽이든 종료 코드 2
                g.read_text(p, strict=True)
    # 정상 UTF-16(LE·BE, 한글·기호 포함)은 그대로 읽는다
    big = LEGIT_TEXT * 60
    for data in (b"\xff\xfe" + big.encode("utf-16-le"), b"\xfe\xff" + big.encode("utf-16-be"),
                 b"\xff\xfe" + NODE_BODY.encode("utf-16-le"), NODE_BODY.encode("utf-16-be")):
        p.write_bytes(data)
        assert g.read_text(p, strict=True).startswith(("tests/", f"{THIS}"))


def test_mixed_encoding_crlf_inside_utf16_code_units():
    for raw in (b"a\x00\r\n", b"\x00a\r\n"):  # 붙은 CR·LF 바이트(짝수·홀수 자리)
        assert g._mixed_encoding(raw, "utf-16-le", raw.decode("utf-16-le"))
    assert g._mixed_encoding("xഊ".encode("utf-16-le"), "utf-16-le", "xഊ")  # 상위 바이트 0x0D
    ok = "결과\r\n".encode("utf-16-le")
    assert not g._mixed_encoding(ok, "utf-16-le", ok.decode("utf-16-le"))


def test_cli_mask_file_rejects_short_cp949_line_after_utf16(tmp_path, capsys, monkeypatch):
    """재현: batch_env `MACHINES: 'zbox8 r770 zetalic01'`, UTF-16 LE 본문 + cp949 `r770에서 돌린 결과`."""
    _clear_host_env(monkeypatch)
    cfg = _env_cfg_file(tmp_path, {"MACHINES": "zbox8 r770 zetalic01"})
    root = tmp_path / "g3"
    src = tmp_path / "raw.txt"
    src.write_bytes(b"\xff\xfe" + NODE_BODY.encode("utf-16-le") + SHORT_CP949_LINES[0].encode("cp949"))
    rc = g.main(["--config", str(cfg), "--mask-file", str(src), "--out", str(root / "m.txt")], out_root=root)
    out = capsys.readouterr().out
    assert rc == 2 and not (root / "m.txt").exists() and "mixes text encodings" in out, out


#: 권고 3: 키 이름 규칙의 값 끝에 붙은 짝 없는 닫는 괄호는 남긴다(`[token=hunter2]` → `[token=<redacted>]`)
def test_secret_values_keep_closing_brackets():
    m = g.Masker([])
    cases = {"[token=hunter2] x": "[token=<redacted>] x", "f(password=abc)": "f(password=<redacted>)",
             "{secret: s3cr3t}": "{secret: <redacted>}", "token=abc[1]": "token=<redacted>",
             "tests/api/test_b3_auth.py::test_x[token=abc12]": "tests/api/test_b3_auth.py::test_x[token=<redacted>]"}
    text, n, left = g.mask_text_checked("\n".join(cases), m)
    assert text.split("\n") == list(cases.values()) and n == 0 and left == []
    assert g._split_closers("hunter2])") == ("hunter2", "])") and g._split_closers("a(b)") == ("a(b)", "")


#: 권고 2(문서 §2·§5): 감지는 휴리스틱이다 — 섞이지 않은 파일도 거부되는 알려진 꼴(한자가 많은 줄, UTF-16 의 `─`가 많은 구간)
@pytest.mark.parametrize("line", ["rootdir: C:\\Users\\王小明\\matobserver", "D:\\データ\\試験結果\\matobserver"])
def test_read_text_known_false_positive_hanja_lines(tmp_path, line):
    p = tmp_path / "out.txt"
    for data in ((line + "\r\n3 passed\r\n").encode(), b"\xff\xfe" + (line + "\r\n3 passed\r\n").encode("utf-16-le")):
        p.write_bytes(data)
        with pytest.raises(g.MixedEncodingError):  # UTF-8 로 다시 저장해도 풀리지 않는다(§2: ASCII·한글 경로로 옮긴다)
            g.read_text(p, strict=True)


def test_read_text_known_false_positive_box_drawing_in_utf16(tmp_path):
    p = tmp_path / "out.txt"
    text = ("─" * 80 + "\r\n") * 40 + "3 passed\r\n"
    p.write_bytes(b"\xff\xfe" + text.encode("utf-16-le"))
    with pytest.raises(g.MixedEncodingError):
        g.read_text(p, strict=True)
    p.write_bytes(text.encode())  # UTF-8 로 저장하면 읽는다
    assert g.read_text(p, strict=True).startswith("─")


# ================================================================ (1.7, G3-16) 라이선스 대기·획득 문구 일치 여부(불리언)
def _write_binout_one_step(rundir: Path) -> None:
    spec = importlib.util.spec_from_file_location("binout_writer", REPO / "tests" / "fixtures" / "solver" / "binout_writer.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.write_binout(rundir / "binout", {"glstat": {"time": [0.0], "series": {"kinetic_energy": [0.0],
                                                                                 "internal_energy": [0.0]}}})


def test_license_pattern_booleans_and_wait_check(tmp_path):
    """패턴별 일치 여부(설정 순서, 잘못된 정규식은 null)와 실행기 분류 조건 (a)(b)(c) 대조. 문구 본문은 싣지 않는다."""
    ss = g.load_support()
    a = ss.fake_adapter(**{"solver.lsdyna.license_wait_patterns": [ss.LICENSE_WAIT_PATTERN, "never seen xyz"],
                           "solver.lsdyna.license_acquired_patterns": [ss.LICENSE_ACQUIRED_PATTERN]})
    run = tmp_path / "run"
    run.mkdir()
    (run / "d3hsp").write_text(" LS-DYNA started\n fake-lsdyna: all license tokens in use, request queued\n")
    j, _ = g._judge_logs(a, run)
    assert j["license_wait_pattern_matched"] == [True, False] and j["license_acquired_pattern_matched"] == [False]
    assert j["license_wait_check"] == {"wait_phrase": True, "acquired_phrase": False, "output_steps": 0, "license_wait": True}
    # (b) binout 출력이 있으면 대기로 분류하지 않는다
    _write_binout_one_step(run)
    j, _ = g._judge_logs(a, run)
    assert j["license_wait_check"]["output_steps"] == 1 and j["license_wait_check"]["license_wait"] is False
    (run / "binout").unlink()
    # (c) 획득 문구가 있으면 대기로 분류하지 않는다
    (run / "messag").write_text(" fake-lsdyna: license token granted\n")
    j, _ = g._judge_logs(a, run)
    assert j["license_acquired_pattern_matched"] == [True] and j["license_wait_check"]["license_wait"] is False
    # 대기 문구 설정이 비면(기본) 분류 항목은 null, 잘못된 정규식은 null
    j, _ = g._judge_logs(ss.fake_adapter(), run)
    assert j["license_wait_pattern_matched"] == [] and j["license_wait_check"]["license_wait"] is None
    assert g._matched("(", {"d3hsp": "x"}) is None and g._matched("(", {}) is None
    assert g._matched("lic", {"d3hsp": "license"}) is True and g._matched("lic", {}) is False
    assert all(isinstance(v, (bool, int)) or v is None for v in j["license_wait_check"].values())


def test_license_pattern_booleans_use_the_same_per_file_basis_as_the_wait_check(tmp_path):
    """9차 권고 3: 패턴별 불리언과 대기 분류(a)(c)는 같은 기준(로그 파일마다 — 실행기 `license_wait_evidence`)이다. 파일
    경계를 넘는 일치(d3hsp 끝 `request` + messag 앞 `queued`, messag 끝 `granted` + mes0000 앞 `now`)는 둘 다 세지 않는다
    (이어 붙인 텍스트로 찾던 불리언은 참이었다)."""
    ss = g.load_support()
    a = ss.fake_adapter(**{"solver.lsdyna.license_wait_patterns": [r"request\s+queued", r"tokens queued$"],
                           "solver.lsdyna.license_acquired_patterns": [r"granted\s+now"]})
    run = tmp_path / "run"
    run.mkdir()
    (run / "d3hsp").write_text(" waiting: request", encoding="utf-8")
    (run / "messag").write_text("queued later\n token granted", encoding="utf-8")
    (run / "mes0000").write_text("now ok\n all tokens queued\n", encoding="utf-8")
    j, logs = g._judge_logs(a, run)
    joined = "\n".join(logs.values())
    assert re.search(r"request\s+queued", joined) and re.search(r"granted\s+now", joined)  # 이어 붙이면 일치한다
    assert j["license_wait_pattern_matched"] == [False, True]
    assert j["license_acquired_pattern_matched"] == [False]
    assert j["license_wait_check"] == {"wait_phrase": True, "acquired_phrase": False, "output_steps": 0, "license_wait": True}
    # 파일 경계 일치뿐인 패턴만 설정하면 불리언도 대기 문구도 거짓
    a1 = ss.fake_adapter(**{"solver.lsdyna.license_wait_patterns": [r"request\s+queued"]})
    j, _ = g._judge_logs(a1, run)
    assert j["license_wait_pattern_matched"] == [False] and j["license_wait_check"]["wait_phrase"] is False


def test_collect_license_wait_report_carries_booleans_not_phrases(tmp_path, monkeypatch):
    """라이선스 대기열 모사(굽힘 케이스, 시도 상한 1 s): 보고서에는 패턴 일치 불리언·분류 결과·횟수만, 대기·획득 문구
    원문과 정규식은 없다."""
    ss = g.load_support()
    ss.set_behavior(monkeypatch, tmp_path, {"implicit": "license_wait", "wait_logs": ["stdout", "d3hsp"]})
    cfg = ss.fake_config(**{"solver.lsdyna.license_wait_patterns": [ss.LICENSE_WAIT_PATTERN],
                            "solver.lsdyna.license_acquired_patterns": [ss.LICENSE_ACQUIRED_PATTERN]})
    work = tmp_path / "work"
    raw = g.collect(cfg, work, only=["bending"], error_deck=False, timeout_s=1.0, label="no-license")
    err = raw["cases"]["bending"]
    assert err["state"] == "license_timeout" and err["license_waits"] >= 1, err.get("state")
    assert err["judge"]["license_wait_pattern_matched"] == [True]
    assert err["judge"]["license_acquired_pattern_matched"] == [False]
    assert err["judge"]["license_wait_check"] == {"wait_phrase": True, "acquired_phrase": False, "output_steps": 0,
                                                  "license_wait": True}
    assert raw["config"]["solver.lsdyna.license_wait_patterns"] == {"is_default": False, "n": 1}
    assert raw["config"]["solver.lsdyna.license_acquired_patterns"] == {"is_default": False, "n": 1}
    text, leaks = g.finalize(raw, g.default_masker(env=ENV, cfg=cfg, extra_values=[str(work)]))
    assert leaks == [] and g.validate_report(json.loads(text)) == [] and _table_violations(json.loads(text)) == []
    for phrase in ("tokens in use", "request queued", "token granted", ss.LICENSE_WAIT_PATTERN, ss.LICENSE_ACQUIRED_PATTERN):
        assert phrase not in text, phrase
