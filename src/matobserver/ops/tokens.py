"""`matobserver token new` — 서비스·관리자 토큰 발급 보조 (deploy.md §2 추가 항목, 계약 반영 대기).

* 무작위 토큰을 만들어 **파일에만** 평문으로 쓴다(표준 출력·오류·로그에 평문을 내지 않는다).
* 설정 파일 `auth.service_tokens` / `auth.admin_tokens`(api.md §2)에 넣을 `{name, sha256}` 항목을 만든다.
  설정 파일에 쓰는 것은 호출자가 `--config` 를 명시했을 때만이고, 기존 내용(주석·순서·줄 끝)은 그대로 둔다.
* 설정 파일 수정은 줄 단위 삽입이다. 삽입 결과를 다시 파싱해 「원래 데이터 + 새 항목」과 같은지 확인하고,
  같지 않으면 파일을 건드리지 않고 `None` 을 돌려준다(호출자가 항목을 출력해 사용자가 직접 넣게 한다).
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import secrets
from pathlib import Path
from typing import Any

import yaml

from ..core.config import safe_load_yaml

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
SERVICE_KEY, ADMIN_KEY = "service_tokens", "admin_tokens"
TOKEN_BYTES = 32


def new_token() -> str:
    """URL 안전 무작위 토큰 (256 비트)."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def token_sha256(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def entry_line(name: str, sha256: str) -> str:
    """설정 파일 항목 한 줄 (`- {name: "...", sha256: "..."}`)."""
    return f'- {{name: {json.dumps(name, ensure_ascii=False)}, sha256: "{sha256}"}}'


def default_token_path(name: str, home: Path | None = None) -> Path:
    return (home or Path.home()) / ".matobserver" / f"{name}.token"


def write_token_file(path: Path, token: str, *, force: bool = False) -> None:
    """토큰 파일 쓰기. 이미 있으면 `force` 가 아닌 한 `FileExistsError`. 가능하면 소유자만 읽도록 한다(POSIX 0600; Windows 는 상속 ACL)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if force else os.O_EXCL)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(token + "\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def existing_names(data: Any, list_key: str) -> list[str]:
    auth = (data or {}).get("auth") if isinstance(data, dict) else None
    items = (auth or {}).get(list_key) if isinstance(auth, dict) else None
    return [str(i.get("name")) for i in (items or []) if isinstance(i, dict)]


# ---------------------------------------------------------------------- 설정 파일 줄 단위 삽입
_COMMENT_OR_BLANK = re.compile(r"^\s*(#.*)?$")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _block_end(lines: list[str], start: int, key_indent: int, *, allow_same_indent_dash: bool) -> int:
    """`start` 줄(키 줄) 다음부터 그 키의 블록이 끝나는 줄 번호(배타). 끝의 빈 줄·주석은 블록에 넣지 않는다."""
    last = start
    i = start + 1
    while i < len(lines):
        ln = lines[i]
        if _COMMENT_OR_BLANK.match(ln):
            i += 1
            continue
        ind = _indent(ln)
        if ind > key_indent or (allow_same_indent_dash and ind == key_indent and ln.lstrip().startswith("-")):
            last = i
            i += 1
            continue
        break
    return last + 1


def _insert_entry(text: str, list_key: str, name: str, sha256: str) -> str | None:
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").split("\n")
    trailing_nl = text.endswith(("\n", "\r\n"))
    if trailing_nl and lines and lines[-1] == "":
        lines.pop()
    item = entry_line(name, sha256)
    auth_re = re.compile(r"^auth:\s*(\{\s*\}|~|null)?\s*(#.*)?$")
    auth_idx = next((i for i, ln in enumerate(lines) if auth_re.match(ln)), None)
    if auth_idx is None:
        if any(re.match(r"^auth\s*:", ln) for ln in lines):
            return None  # 흐름 스타일 등 지원하지 않는 형태
        if lines and lines[-1].strip():
            lines.append("")
        lines += ["auth:", f"  {list_key}:", f"    {item}"]
    else:
        m = auth_re.match(lines[auth_idx])
        assert m is not None
        if m.group(1):  # `auth: {}` / `auth: null` -> 블록으로 바꾼다
            lines[auth_idx] = "auth:" + ((" " + m.group(2)) if m.group(2) else "")
        end = _block_end(lines, auth_idx, 0, allow_same_indent_dash=False)
        key_re = re.compile(rf"^(\s+){re.escape(list_key)}:\s*(\[\s*\]|~|null)?\s*(#.*)?$")
        key_idx = next((i for i in range(auth_idx + 1, end) if key_re.match(lines[i])), None)
        if key_idx is None:
            child_indent = next((_indent(lines[i]) for i in range(auth_idx + 1, end) if not _COMMENT_OR_BLANK.match(lines[i])), 2)
            pad = " " * child_indent
            lines[auth_idx + 1:auth_idx + 1] = [f"{pad}{list_key}:", f"{pad}  {item}"]
        else:
            km = key_re.match(lines[key_idx])
            assert km is not None
            pad = km.group(1)
            if km.group(2):  # `key: []` -> 블록으로
                lines[key_idx] = f"{pad}{list_key}:" + ((" " + km.group(3)) if km.group(3) else "")
            kend = _block_end(lines, key_idx, len(pad), allow_same_indent_dash=True)
            first_item = next((lines[i] for i in range(key_idx + 1, kend) if lines[i].lstrip().startswith("-")), None)
            ipad = first_item[:_indent(first_item)] if first_item is not None else pad + "  "
            lines.insert(kend, f"{ipad}{item}")
    out = nl.join(lines)
    return out + nl if trailing_nl or not text else out


def add_entry_to_config_text(text: str, list_key: str, name: str, sha256: str) -> str | None:
    """설정 텍스트에 `auth.<list_key>` 항목을 추가한 새 텍스트. 안전하게 못 하면 None (원문 보존)."""
    try:
        before = safe_load_yaml(text)
    except yaml.YAMLError:
        return None
    if before is not None and not isinstance(before, dict):
        return None
    new_text = _insert_entry(text, list_key, name, sha256)
    if new_text is None:
        return None
    expected = copy.deepcopy(before) if before is not None else {}
    auth = expected.get("auth")
    if auth is None:
        auth = expected["auth"] = {}
    if not isinstance(auth, dict):
        return None
    items = auth.get(list_key)
    if items is None:
        items = auth[list_key] = []
    if not isinstance(items, list):
        return None
    items.append({"name": name, "sha256": sha256})
    try:
        after = safe_load_yaml(new_text)
    except yaml.YAMLError:
        return None
    return new_text if after == expected else None


def write_config_atomic(path: Path, text: str) -> None:
    """줄 끝을 바꾸지 않고(newline='') 임시 파일 -> 교체로 쓴다."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)
