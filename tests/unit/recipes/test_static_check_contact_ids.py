"""S-15 회귀: 레시피 정적 검사의 접촉 ID 판독이 공용 .k 리더(`deck.kfile.contact_ids`)를 따른다.

recipe.md §7.1 `RECIPE_RESPONSE_ID_MISSING`: `*CONTACT_*`의 `_ID`·`_TITLE`·`_ID_TITLE` 접미(2D·3D)와
(1.4) 접미 없는 `*CONTACT_2D_*`(첫 데이터 줄 첫 칸)를 인식한다. 접미 없는 3D 접촉은 ID가 없다.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from matobserver.core.registry import Registry
from matobserver.deck import kfile
from matobserver.recipes.static_check import check_folder

from be_support import PLUGINS_DIR, FIX

SOLVER_RECIPES = FIX.parent / "solver" / "recipes"
MISSING = "RECIPE_RESPONSE_ID_MISSING"


@pytest.fixture(scope="module")
def registry():
    return Registry.from_paths([PLUGINS_DIR])


def _copy(tmp_path: Path, name: str) -> Path:
    d = tmp_path / name
    shutil.copytree(SOLVER_RECIPES / name, d)
    return d


def _set_contact_suffix(d: Path, base: str, suffix: str) -> str:
    """contact.k 의 `*<base>_ID` 키워드를 `*<base><suffix>` 로 바꾼다(데이터 줄은 그대로: 첫 줄 = `CID heading`)."""
    p = d / "deck" / "contact.k"
    text = p.read_text(encoding="utf-8")
    old = f"*{base}_ID\n"
    assert old in text
    text = text.replace(old, f"*{base}{suffix}\n")
    p.write_text(text, encoding="utf-8")
    return text


def _set_contact_id(d: Path, cid: int) -> None:
    p = d / "manifest.yaml"
    text, n = re.subn(r"contact_id: \d+", f"contact_id: {cid}", p.read_text(encoding="utf-8"))
    assert n >= 1
    p.write_text(text, encoding="utf-8")


def _errors(res):
    return [i for i in res.issues if i.severity == "error"]


CASES = [
    # (레시피, 접촉 키워드 기본 이름, 접미, 인식해야 하는가)
    ("compression-axisym", "CONTACT_2D_AUTOMATIC_SURFACE_TO_SURFACE", "", True),  # Verifier 재현 케이스
    ("compression-axisym", "CONTACT_2D_AUTOMATIC_SURFACE_TO_SURFACE", "_ID", True),
    ("compression-axisym", "CONTACT_2D_AUTOMATIC_SURFACE_TO_SURFACE", "_TITLE", True),
    ("compression-axisym", "CONTACT_2D_AUTOMATIC_SURFACE_TO_SURFACE", "_ID_TITLE", True),
    ("compression-eighth", "CONTACT_AUTOMATIC_SURFACE_TO_SURFACE", "", False),  # 3D 접미 없음: ID 없음(1.3 동작)
    ("compression-eighth", "CONTACT_AUTOMATIC_SURFACE_TO_SURFACE", "_ID", True),
    ("compression-eighth", "CONTACT_AUTOMATIC_SURFACE_TO_SURFACE", "_TITLE", True),
    ("compression-eighth", "CONTACT_AUTOMATIC_SURFACE_TO_SURFACE", "_ID_TITLE", True),
]


@pytest.mark.parametrize("recipe,base,suffix,recognized", CASES,
                         ids=[f"{r.split('-')[1]}{s or '_nosuffix'}" for r, _, s, _ in CASES])
def test_contact_id_suffix_variants(tmp_path, registry, recipe, base, suffix, recognized):
    d = _copy(tmp_path, recipe)
    text = _set_contact_suffix(d, base, suffix)
    # 공용 리더와 정적 검사가 같은 판정을 낸다(S-15).
    reader_ids = {c.cid for c in kfile.contact_ids(kfile.parse_k(text))}
    assert (1 in reader_ids) is recognized

    res = check_folder(d, registry)
    missing = [i for i in _errors(res) if i.code == MISSING and "contact_id" in i.message]
    if recognized:
        assert _errors(res) == [], [(i.code, i.message) for i in _errors(res)]
    else:
        assert len(missing) == 1


def test_axisym_unsuffixed_2d_contact_second_id(tmp_path, registry):
    """Verifier 재현: 접미 없는 2D 접촉 축대칭 레시피에서 두 번째 접촉(ID 2)도 인식."""
    d = _copy(tmp_path, "compression-axisym")
    _set_contact_suffix(d, "CONTACT_2D_AUTOMATIC_SURFACE_TO_SURFACE", "")
    _set_contact_id(d, 2)
    assert _errors(check_folder(d, registry)) == []


@pytest.mark.parametrize("suffix", ["", "_ID", "_TITLE", "_ID_TITLE"])
def test_axisym_contact_id_absent_still_reported(tmp_path, registry, suffix):
    """덱에 없는 contact_id 는 접미 표기와 무관하게 RECIPE_RESPONSE_ID_MISSING."""
    d = _copy(tmp_path, "compression-axisym")
    _set_contact_suffix(d, "CONTACT_2D_AUTOMATIC_SURFACE_TO_SURFACE", suffix)
    _set_contact_id(d, 9)
    res = check_folder(d, registry)
    assert [i.code for i in _errors(res)] == [MISSING]
