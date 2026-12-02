"""(1.7 P0) 변위 채널 선택 규칙의 공개 순수 함수 — testspec.md §6(굽힘)·§13.3(압축), api.md §4.5.2 6단계(필수 채널).

1. 함수 표: 채널 이름 목록 + 요청 값 + 설정 → 고른 채널 또는 사유 코드.
2. 회귀: `map_run`이 이 함수를 호출하도록 바뀐 뒤에도 1.6 `map_run`과 같은 결과(고른 채널·변위 출처·x 값·오류 메시지 문자열)인지
   1.6 구현을 이 파일에 그대로 옮긴 참조 함수와 전수 비교한다(채널 유무·빈 배열·요청 값·설정·신율계 조합 전부).
3. Backend 사용 형태: MatNexus run 메타의 채널 이름 목록(force·time 포함)을 넘겨도 같은 채널을 고른다.
"""

from __future__ import annotations

import itertools
import re

import numpy as np
import pytest

from matobserver.core import errors as E
from matobserver.core import types as T
from matobserver.testspecs import bending as B
from matobserver.testspecs import compression as C

_CODE = re.compile(r"^([A-Z_]+):")


def _code(msg: str) -> str | None:
    m = _CODE.match(msg)
    return m.group(1) if m else None


# ====================================================================================== 1. 함수 표
BENDING_TABLE = [
    # (channels, displacement_channel, prefer_deflection) -> 채널 또는 오류 코드
    (("force", "displacement", "deflection"), "auto", False, "displacement"),  # 크로스헤드 기본(결정 2026-11-08)
    (("force", "displacement", "deflection"), "auto", True, "deflection"),
    (("force", "displacement"), "auto", True, "displacement"),  # prefer 여도 처짐계가 없으면 크로스헤드
    (("force", "deflection"), "auto", False, "deflection"),  # 크로스헤드 없고 처짐계만 → 처짐계(경고 없음)
    (("force", "deflection"), None, False, "deflection"),
    (("force", "deflection"), "", False, "deflection"),
    (("force", "displacement", "deflection"), "deflection", False, "deflection"),
    (("force", "displacement", "deflection"), "displacement", True, "displacement"),
    (("force",), "auto", False, E.CHANNEL_MISSING),
    (("force", "time"), "auto", True, E.CHANNEL_MISSING),
    (("force", "displacement"), "deflection", False, E.DISPLACEMENT_CHANNEL_UNAVAILABLE),
    (("force", "deflection"), "displacement", True, E.DISPLACEMENT_CHANNEL_UNAVAILABLE),
    (("force", "displacement", "deflection"), "strain", False, None),  # 허용 밖 값: 코드 없는 ValueError(1.6 그대로)
]


@pytest.mark.parametrize("channels,dc,prefer,expected", BENDING_TABLE)
def test_bending_select_table(channels, dc, prefer, expected):
    if expected in B.X_CHANNELS:
        assert B.select_displacement_channel(channels, dc, prefer_deflection=prefer) == expected
        assert B.select_displacement_channel(iter(channels), dc, prefer_deflection=prefer) == expected  # 임의 iterable
        return
    with pytest.raises(ValueError) as ei:
        B.select_displacement_channel(channels, dc, prefer_deflection=prefer, run_id="r1")
    assert _code(str(ei.value)) == expected


COMPRESSION_TABLE = [
    # (channels, displacement_channel, prefer_strain, extensometer) -> 채널 또는 오류 코드
    (("force", "displacement", "strain"), "auto", False, False, "displacement"),  # 크로스헤드 기본
    (("force", "displacement", "strain"), "auto", True, False, "strain"),
    (("force", "displacement"), "auto", True, False, "displacement"),
    (("force", "strain"), "auto", False, False, "strain"),  # displacement 없고 strain만 → strain(경고 없음)
    (("force", "displacement", "strain"), "auto", False, True, "strain"),  # 신율계가 있으면 auto = strain
    (("force", "displacement"), "auto", False, True, E.DISPLACEMENT_CHANNEL_UNAVAILABLE),  # 신율계 + strain 없음
    (("force", "displacement", "strain"), "displacement", True, False, "displacement"),
    (("force", "displacement", "strain"), "strain", False, False, "strain"),
    (("force", "displacement", "strain"), None, False, False, "displacement"),
    (("force",), "auto", False, False, E.CHANNEL_MISSING),
    (("force", "time"), "auto", True, False, E.CHANNEL_MISSING),
    (("force", "displacement"), "strain", False, False, E.DISPLACEMENT_CHANNEL_UNAVAILABLE),
    (("force", "strain"), "displacement", False, False, E.DISPLACEMENT_CHANNEL_UNAVAILABLE),
    (("force", "displacement", "deflection"), "deflection", False, False, E.DISPLACEMENT_CHANNEL_UNAVAILABLE),
]


@pytest.mark.parametrize("channels,dc,prefer,ext,expected", COMPRESSION_TABLE)
def test_compression_select_table(channels, dc, prefer, ext, expected):
    if expected in C.X_CHANNELS:
        assert C.select_displacement_channel(channels, dc, prefer_strain=prefer, extensometer=ext) == expected
        return
    with pytest.raises(ValueError) as ei:
        C.select_displacement_channel(channels, dc, prefer_strain=prefer, extensometer=ext, run_id="r1")
    assert _code(str(ei.value)) == expected


def test_error_messages_name_the_run_when_given():
    with pytest.raises(ValueError, match=r"missing in run r9$"):
        B.select_displacement_channel(["force"], "deflection", run_id="r9")
    with pytest.raises(ValueError, match=r"^CHANNEL_MISSING: run has neither"):
        C.select_displacement_channel([], "auto")


# ====================================================================================== 2. 1.6 map_run 회귀
def _ref_bending_1_6(run: T.RunRecord, displacement_channel, prefer_deflection: bool) -> tuple[str, str]:
    """1.6 `BendingTestSpec.map_run`의 채널 선택 부분 그대로(계약 1.6 main 8e8e5db)."""
    ch = run.channels
    has_disp = "displacement" in ch and len(np.asarray(ch["displacement"])) > 0
    has_defl = "deflection" in ch and len(np.asarray(ch["deflection"])) > 0
    sel = displacement_channel or "auto"
    if sel == "auto":
        if prefer_deflection and has_defl:
            sel = "deflection"
        elif has_disp:
            sel = "displacement"
        elif has_defl:
            sel = "deflection"
        else:
            raise ValueError(f"{E.CHANNEL_MISSING}: run {run.run_id} has neither displacement nor deflection")
    if sel not in ("displacement", "deflection"):
        raise ValueError(f"displacement_channel must be auto|displacement|deflection, got {displacement_channel!r}")
    if sel == "deflection" and not has_defl or sel == "displacement" and not has_disp:
        raise ValueError(f"{E.DISPLACEMENT_CHANNEL_UNAVAILABLE}: channel {sel!r} missing in run {run.run_id}")
    return sel, ("crosshead" if sel == "displacement" else "deflectometer")


def _ref_compression_1_6(run: T.RunRecord, displacement_channel, prefer_strain: bool, ext) -> tuple[str, str]:
    """1.6 `CompressionTestSpec._select` 그대로."""
    ch = run.channels
    has_d = "displacement" in ch and len(np.asarray(ch["displacement"])) > 0
    has_s = "strain" in ch and len(np.asarray(ch["strain"])) > 0
    sel = displacement_channel or "auto"
    if sel == "auto":
        if ext is not None or (prefer_strain and has_s):
            sel = "strain"
        elif has_d:
            sel = "displacement"
        elif has_s:
            sel = "strain"
        else:
            raise ValueError(f"{E.CHANNEL_MISSING}: run {run.run_id} has neither displacement nor strain")
    if sel not in ("displacement", "strain"):
        raise ValueError(f"{E.DISPLACEMENT_CHANNEL_UNAVAILABLE}: compression has no channel {displacement_channel!r}")
    if sel == "displacement" and not has_d or sel == "strain" and not has_s:
        raise ValueError(f"{E.DISPLACEMENT_CHANNEL_UNAVAILABLE}: channel {sel!r} missing in run {run.run_id}")
    if sel == "displacement":
        return sel, "crosshead"
    return sel, ("extensometer" if ext is not None else "compressometer")


_N = 40
_F = np.linspace(0.0, 1000.0, _N)
_STATES = ("absent", "empty", "values")  # 채널 없음 / 빈 배열(1.6: 없는 것으로 봄) / 값 있음
_DC = (None, "", "auto", "displacement", "deflection", "strain", "bogus")


def _run(rid: str, x_channels: dict[str, str], test_type_key: str) -> T.RunRecord:
    ch: dict[str, np.ndarray] = {"force": _F, "time": np.linspace(0.0, 10.0, _N)}
    for i, (name, state) in enumerate(x_channels.items()):
        if state == "empty":
            ch[name] = np.asarray([], dtype=float)
        elif state == "values":
            ch[name] = np.linspace(0.0, 1e-3 * (i + 1), _N)  # 채널마다 다른 값 → x 로 어느 채널을 골랐는지 확인
    return T.RunRecord(run_id=rid, test_type_key=test_type_key, channels=ch,
                       specimen_dimensions={"height": 0.01, "diameter": 0.01, "width": 0.01, "thickness": 0.004},
                       conditions={}, instrument=None, specimen_id=None, material_id=None, source_sha256=None,
                       fetched_hash="sha256:x")


def _bending_cases():
    for sd, sf, dc, prefer in itertools.product(_STATES, _STATES, _DC, (False, True)):
        yield {"displacement": sd, "deflection": sf}, dc, prefer


@pytest.mark.parametrize("states,dc,prefer", list(_bending_cases()))
def test_bending_map_run_matches_1_6(states, dc, prefer):
    run = _run("rb", states, "flexural")
    ts = B.BendingTestSpec({"prefer_deflection": prefer})
    try:
        ref = _ref_bending_1_6(run, dc, prefer)
    except ValueError as e:
        with pytest.raises(ValueError) as ei:
            ts.map_run(run, dc, 1e-7)
        assert str(ei.value) == str(e)  # 메시지(엔진이 앞머리 코드를 읽는다)까지 1.6과 같다
        return
    d = ts.map_run(run, dc, 1e-7)
    assert (d.x_quantity, d.displacement_source) == ref
    np.testing.assert_array_equal(d.x, np.asarray(run.channels[ref[0]], dtype=float))
    # Backend 형태(값이 있는 채널 이름 목록)로 불러도 같은 채널
    names = [k for k, v in run.channels.items() if len(v) > 0]
    assert B.select_displacement_channel(names, dc, prefer_deflection=prefer) == ref[0]


def _compression_cases():
    for sd, ss, dc, prefer, ext in itertools.product(_STATES, _STATES, _DC, (False, True), (None, {"gauge_length": 0.005})):
        yield {"displacement": sd, "strain": ss}, dc, prefer, ext


@pytest.mark.parametrize("states,dc,prefer,ext", list(_compression_cases()))
def test_compression_map_run_matches_1_6(states, dc, prefer, ext):
    run = _run("rc", states, "compression")
    ti = {"geometry": {"kind": "cylinder"}}
    if ext is not None:
        ti["extensometer"] = ext
    ts = C.CompressionTestSpec({"prefer_strain": prefer, "test_input": ti})
    try:
        ref = _ref_compression_1_6(run, dc, prefer, ext)
    except ValueError as e:
        with pytest.raises(ValueError) as ei:
            ts.map_run(run, dc, 1e-7)
        assert str(ei.value) == str(e)
        return
    d = ts.map_run(run, dc, 1e-7)
    assert (d.x_quantity, d.displacement_source) == ref
    names = [k for k, v in run.channels.items() if len(v) > 0]
    assert C.select_displacement_channel(names, dc, prefer_strain=prefer, extensometer=ext is not None) == ref[0]


def test_engine_reads_code_prefix_from_map_run_error():
    """엔진(context.py)은 map_run ValueError 메시지의 `CODE:` 앞머리로 사유 코드를 정한다 — 함수 분리 뒤에도 같다."""
    run = _run("rx", {"displacement": "absent", "deflection": "values"}, "flexural")
    with pytest.raises(ValueError) as ei:
        B.BendingTestSpec({}).map_run(run, "displacement", None)
    assert str(ei.value) == "DISPLACEMENT_CHANNEL_UNAVAILABLE: channel 'displacement' missing in run rx"
    assert str(ei.value).split(":")[0] in E.VALIDATION_CODES
