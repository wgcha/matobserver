"""`matobserver token new`: 무작위 토큰 파일 저장(평문은 파일에만), sha256 항목을 설정 `auth.*` 에 추가(--config 지정 시만, 기존 내용 보존)."""

from __future__ import annotations

import hashlib
import io
import json
import os
import stat

import pytest
import yaml

from matobserver import cli
from matobserver.core.config import load_config, safe_load_yaml

OK, USAGE = 0, 1


def run(*argv, env=None):
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(list(argv), env=env or {}, stdout=out, stderr=err, stdin=io.StringIO(""))
    return code, out.getvalue(), err.getvalue()


def sha(path):
    return hashlib.sha256(path.read_text(encoding="utf-8").strip().encode()).hexdigest()


CONFIG = """\
# 사내 설정 (주석은 보존된다)
api:
  port: 8080   # 포트

auth:
  # api.md §2
  service_tokens: []
  admin_tokens: []

files:
  max_bytes: 209715200
"""


@pytest.fixture
def cfg(tmp_path):
    p = tmp_path / "matobserver.yaml"
    p.write_text(CONFIG, encoding="utf-8", newline="")
    return p


# ---------------------------------------------------------------- 파일·출력
def test_token_goes_to_file_only_and_digest_is_printed(tmp_path):
    tok = tmp_path / "t" / "svc.token"
    code, out, err = run("token", "new", "--name", "matnexus", "--out", str(tok))
    assert code == OK and tok.is_file()
    plain = tok.read_text(encoding="utf-8").strip()
    assert len(plain) >= 43  # 256 비트 URL 안전 base64
    assert plain not in out and plain not in err  # 평문은 어떤 출력에도 없다
    assert sha(tok) in out and "matnexus (service)" in out and str(tok) in out
    assert f'- {{name: "matnexus", sha256: "{sha(tok)}"}}' in out  # --config 없으면 항목을 출력만
    if os.name == "posix":
        assert stat.S_IMODE(tok.stat().st_mode) == 0o600


def test_tokens_are_random(tmp_path):
    a, b = tmp_path / "a.token", tmp_path / "b.token"
    run("token", "new", "--out", str(a))
    run("token", "new", "--out", str(b))
    assert a.read_text() != b.read_text()


def test_existing_token_file_is_not_overwritten_without_force(tmp_path):
    tok = tmp_path / "s.token"
    tok.write_text("keep\n", encoding="utf-8")
    code, _, err = run("token", "new", "--out", str(tok))
    assert code == USAGE and "이미 있습니다" in err and tok.read_text() == "keep\n"
    assert run("token", "new", "--out", str(tok), "--force")[0] == OK and tok.read_text() != "keep\n"


def test_default_out_is_under_home_matobserver(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    code, out, _ = run("token", "new", "--admin")
    assert code == OK and (tmp_path / ".matobserver" / "admin.token").is_file() and "admin (admin)" in out


def test_json_output_has_no_plaintext(tmp_path):
    tok = tmp_path / "s.token"
    code, out, _ = run("token", "new", "--name", "x", "--out", str(tok), "--json")
    body = json.loads(out)
    assert code == OK and body["sha256"] == sha(tok) and body["kind"] == "service" and body["config_updated"] is False
    assert tok.read_text().strip() not in out


@pytest.mark.parametrize("name", ["a b", "한글", "x" * 65, "_lead"])
def test_invalid_name(tmp_path, name):
    code, _, err = run("token", "new", "--name", name, "--out", str(tmp_path / "x.token"))
    assert code == USAGE and "--name" in err and not (tmp_path / "x.token").exists()


# ---------------------------------------------------------------- 설정 파일
def test_config_entry_added_and_rest_preserved(tmp_path, cfg):
    tok = tmp_path / "svc.token"
    code, out, _ = run("token", "new", "--name", "svc", "--out", str(tok), "--config", str(cfg))
    assert code == OK and "설정에 추가했습니다" in out
    text = cfg.read_text(encoding="utf-8")
    assert "# 사내 설정 (주석은 보존된다)" in text and "port: 8080   # 포트" in text and "# api.md §2" in text and "max_bytes: 209715200" in text
    data = safe_load_yaml(text)
    assert data["auth"]["service_tokens"] == [{"name": "svc", "sha256": sha(tok)}] and data["auth"]["admin_tokens"] == []
    assert data["api"] == {"port": 8080} and data["files"] == {"max_bytes": 209715200}
    # 서버가 읽는 설정으로도 그대로 로드된다
    assert load_config(cfg, env={}).get("auth.service_tokens") == [{"name": "svc", "sha256": sha(tok)}]


def test_admin_and_service_lists_and_second_entry(tmp_path, cfg):
    assert run("token", "new", "--name", "svc", "--out", str(tmp_path / "s.t"), "--config", str(cfg))[0] == OK
    assert run("token", "new", "--admin", "--name", "adm", "--out", str(tmp_path / "a.t"), "--config", str(cfg))[0] == OK
    assert run("token", "new", "--name", "svc2", "--out", str(tmp_path / "s2.t"), "--config", str(cfg))[0] == OK
    d = safe_load_yaml(cfg.read_text(encoding="utf-8"))["auth"]
    assert [x["name"] for x in d["service_tokens"]] == ["svc", "svc2"] and [x["name"] for x in d["admin_tokens"]] == ["adm"]
    assert d["admin_tokens"][0]["sha256"] == sha(tmp_path / "a.t")


def test_existing_entries_and_comments_inside_list_are_kept(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text('auth:\n  service_tokens:\n    - {name: "old", sha256: "aa"}   # 기존\n    # 주석\n  admin_tokens:\n    - {name: "adm0", sha256: "bb"}\nfiles: {max_bytes: 1}\n',
                 encoding="utf-8")
    assert run("token", "new", "--name", "new", "--out", str(tmp_path / "n.t"), "--config", str(p))[0] == OK
    text = p.read_text(encoding="utf-8")
    assert '{name: "old", sha256: "aa"}   # 기존' in text and "# 주석" in text
    d = safe_load_yaml(text)
    assert [x["name"] for x in d["auth"]["service_tokens"]] == ["old", "new"] and [x["name"] for x in d["auth"]["admin_tokens"]] == ["adm0"]
    assert d["files"] == {"max_bytes": 1}


@pytest.mark.parametrize("text", ["api: {port: 1}\n", "", "# only comment\n", "auth: {}\n", "auth:\n", "auth:\n  admin_tokens: []\n",
                                  "auth:\n  service_tokens:\n  - {name: a, sha256: bb}\nfiles: {}\n"])
def test_config_shapes(tmp_path, text):
    p = tmp_path / "c.yaml"
    p.write_text(text, encoding="utf-8")
    before = safe_load_yaml(text) or {}
    assert run("token", "new", "--name", "n1", "--out", str(tmp_path / "n.t"), "--config", str(p))[0] == OK
    after = safe_load_yaml(p.read_text(encoding="utf-8"))
    names = [x["name"] for x in after["auth"]["service_tokens"]]
    assert names[-1] == "n1"
    expected = {k: v for k, v in before.items() if k != "auth"}
    assert {k: v for k, v in after.items() if k != "auth"} == expected
    old_auth = before.get("auth") or {}
    assert {k: v for k, v in after["auth"].items() if k != "service_tokens"} == {k: v for k, v in old_auth.items() if k != "service_tokens"}


def test_crlf_line_endings_are_preserved(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_bytes(CONFIG.replace("\n", "\r\n").encode("utf-8"))
    assert run("token", "new", "--name", "n1", "--out", str(tmp_path / "n.t"), "--config", str(p))[0] == OK
    raw = p.read_bytes()
    assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
    assert safe_load_yaml(raw.decode("utf-8"))["auth"]["service_tokens"][0]["name"] == "n1"


def test_duplicate_name_in_config_is_refused_and_nothing_is_written(tmp_path, cfg):
    assert run("token", "new", "--name", "svc", "--out", str(tmp_path / "a.t"), "--config", str(cfg))[0] == OK
    before = cfg.read_bytes()
    code, _, err = run("token", "new", "--name", "svc", "--out", str(tmp_path / "b.t"), "--config", str(cfg))
    assert code == USAGE and "같은 이름" in err and cfg.read_bytes() == before and not (tmp_path / "b.t").exists()


def test_missing_config_file_is_an_error_not_created(tmp_path):
    p = tmp_path / "nope.yaml"
    code, _, err = run("token", "new", "--out", str(tmp_path / "x.t"), "--config", str(p))
    assert code == USAGE and "설정 파일이 없습니다" in err and not p.exists() and not (tmp_path / "x.t").exists()


def test_config_is_not_touched_without_explicit_config_flag(tmp_path, cfg):
    before = cfg.read_bytes()
    # 환경변수 MATOBSERVER_CONFIG 나 기본 경로만으로는 설정을 쓰지 않는다
    code, out, _ = run("token", "new", "--out", str(tmp_path / "x.t"), env={"MATOBSERVER_CONFIG": str(cfg)})
    assert code == OK and cfg.read_bytes() == before and "다음 항목을 추가하세요" in out


def test_unpatchable_config_is_left_untouched_with_snippet(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("auth: {service_tokens: [], admin_tokens: []}\n", encoding="utf-8")  # 흐름 스타일: 줄 단위 삽입 불가
    before = p.read_bytes()
    code, out, err = run("token", "new", "--name", "n1", "--out", str(tmp_path / "x.t"), "--config", str(p))
    assert code == USAGE and p.read_bytes() == before and "자동으로 고칠 수 없어" in err and 'name: "n1"' in out
    assert (tmp_path / "x.t").is_file()  # 토큰 파일은 만들어졌고 항목은 출력됐다


def test_invalid_yaml_config(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("a: [unclosed\n", encoding="utf-8")
    code, _, err = run("token", "new", "--out", str(tmp_path / "x.t"), "--config", str(p))
    assert code == USAGE and "읽을 수 없습니다" in err and not (tmp_path / "x.t").exists()


# ---------------------------------------------------------------- --if-missing (dev_update.bat)
def test_if_missing_is_idempotent(tmp_path, cfg):
    tok = tmp_path / "s.t"
    args = ("token", "new", "--if-missing", "--force", "--name", "dev-service", "--out", str(tok), "--config", str(cfg))
    assert run(*args)[0] == OK
    first_cfg, first_tok = cfg.read_bytes(), tok.read_bytes()
    code, out, _ = run(*args)
    assert code == OK and "건너뜁니다" in out and cfg.read_bytes() == first_cfg and tok.read_bytes() == first_tok
    # 관리자 목록은 별개
    assert run("token", "new", "--if-missing", "--force", "--admin", "--name", "dev-admin", "--out", str(tmp_path / "a.t"), "--config", str(cfg))[0] == OK
    d = safe_load_yaml(cfg.read_text(encoding="utf-8"))["auth"]
    assert len(d["service_tokens"]) == 1 and len(d["admin_tokens"]) == 1


def test_if_missing_requires_config(tmp_path):
    code, _, err = run("token", "new", "--if-missing", "--out", str(tmp_path / "x.t"))
    assert code == USAGE and "--config" in err and not (tmp_path / "x.t").exists()


def test_doctor_d01_passes_after_tokens_are_created(tmp_path):
    """사내 실측: auth.service_tokens·admin_tokens 누락으로 D01 이 FAIL 했다 — 토큰 생성 후에는 해당 사유가 사라진다."""
    from matobserver.ops.doctor import REQUIRED_KEYS

    p = tmp_path / "c.yaml"
    p.write_text("api: {port: 8080}\n", encoding="utf-8")
    assert "auth.service_tokens" in REQUIRED_KEYS and "auth.admin_tokens" in REQUIRED_KEYS
    for extra in ((), ("--admin",)):
        assert run("token", "new", *extra, "--if-missing", "--name", f"d{len(extra)}", "--out", str(tmp_path / f"{len(extra)}.t"), "--config", str(p))[0] == OK
    cfgd = load_config(p, env={})
    assert cfgd.get("auth.service_tokens") and cfgd.get("auth.admin_tokens")
