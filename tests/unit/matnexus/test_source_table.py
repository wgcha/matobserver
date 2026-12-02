"""(1.7) B-40 단위: `/source` 원본 표 읽기·열 대응 규칙 (api.md §4.5.2 「지원 범위」, testspec.md §5.5 「열 대응」).

표 읽기는 MatNexus 파서 동작(공개 API 로 관찰되는 결과: `row_count`·`/curve` 점)과 같은 규칙을 계약대로 독립 구현한 것이다.
"""

from __future__ import annotations

import numpy as np
import pytest

from matobserver.matnexus.source import (CurvePair, SourceContentError, is_number, match_source_channels, read_source_table,
                                         source_basename, unit_scale)

import mn_source as ms


def read(text: str | bytes, *, pv: str | None = "zwick_tra:1", name: str | None = "a.tra", max_points: int = 200000):
    data = text.encode("utf-8") if isinstance(text, str) else text
    return read_source_table(data, parser_version=pv, source_filename=name, max_points=max_points)


def unsupported(text, **kw) -> dict:
    with pytest.raises(SourceContentError) as ei:
        read(text, **kw)
    assert ei.value.code == "SOURCE_FORMAT_UNSUPPORTED"
    return ei.value.context


SIMPLE = '"Specimen number",1," "\n"Travel","Force","Time"\n"mm","N","s"\n0,0,0\n1,2,3\n2,4,6\n'


# ---------------------------------------------------------------- 수·단위
@pytest.mark.parametrize("s,ok", [("1", True), ("-1.5", True), ("+.5", True), ("5.", True), ("1.46484e-007", True),
                                  ("1E5", True), ("nan", False), ("inf", False), ("-Infinity", False), ("1_000", False),
                                  ("1,000", False), ("1,5", False), ("", False), ("Unknown", False), ("0x10", False)])
def test_number_rule(s, ok):
    """십진 실수만 수(nan·inf·자릿수 밑줄·천 단위 쉼표·소수점 쉼표는 수가 아님)."""
    assert is_number(s) is ok


@pytest.mark.parametrize("raw,scale", [("mm", 1e-3), ("MM", 1e-3), ("(mm)", 1e-3), ("[mm]", 1e-3), ("m", 1.0), ("cm", 1e-2),
                                       ("N", 1.0), ("n", 1.0), ("kN", 1e3), ("KN", 1e3), ("s", 1.0), ("sec", 1.0), ("SEC", 1.0),
                                       ("Sec", 1.0), ("(sec)", 1.0), ("ms", 1e-3), ("min", 60.0), ("um", 1e-6), ("\u00b5m", 1e-6),
                                       ("\u03bcm", 1e-6), ("%", 0.01), ("mm/mm", 1.0), ("", 1.0), ("-", 1.0), ("1", 1.0)])
def test_unit_table(raw, scale):
    assert unit_scale(raw) == pytest.approx(scale, rel=0, abs=0)


@pytest.mark.parametrize("raw", ["UM", "\u00b5M", "MM/MM", "in", "lbf", "mN", "m/m", "MPa", "((mm))", "(mm", "°C"])
def test_units_outside_table_are_not_recognized(raw):
    """대소문자 무시는 m·cm·mm·N·kN·s·sec·ms·min 뿐, 괄호는 한 겹만, MatNexus 가 환산하지 않는 단위는 표에 없음."""
    assert unit_scale(raw) is None


def test_basename_strips_upload_path_and_cuts_255():
    assert source_basename("uploads/2026/11/run/source/spec01.tra") == "spec01.tra"
    assert source_basename("C:\\data\\lab\\spec01.csv") == "spec01.csv"
    assert len(source_basename("d/" + "x" * 400)) == 255
    assert source_basename(None) is None


# ---------------------------------------------------------------- 표 읽기
def test_simple_table_si_and_rows():
    t = read(SIMPLE)
    assert t.names == ["Travel", "Force", "Time"] and t.units == ["mm", "N", "s"] and t.rows == 3 and t.delimiter == ","
    np.testing.assert_array_equal(t.columns[0], np.array([0.0, 1.0, 2.0]) * 1e-3)
    np.testing.assert_array_equal(t.columns[1], [0.0, 2.0, 4.0])


def test_single_numeric_summary_line_is_not_a_table():
    """요약 줄 사이에 수치 한 줄만 있으면 그 줄은 표가 아니다(표 시작 = 연속 두 수치 줄)."""
    text = '"Specimen number",1," "\n1,2\n"Yield strain","Unknown"\n"Travel","Force"\n"mm","N"\n0,0\n1,2\n'
    t = read(text)
    assert t.names == ["Travel", "Force"] and t.rows == 2


def test_blank_lines_are_dropped_and_not_counted():
    """모든 칸이 공백인 줄은 버린다(줄 세기에서도 뺀다) — 이름·단위 줄과 표 사이에 있어도 헤더 판정에 영향 없음."""
    text = '"Travel","Force"\n\n , \n"mm","N"\n\n0,0\n   \n1,2\n,\n2,4\n'
    t = read(text)
    assert t.units == ["mm", "N"] and t.rows == 3


def test_missing_cells_stay_missing_and_table_continues():
    """수로 읽히지 않는 칸(빈 칸·문자열 Unknown)은 결측으로 남고 표가 이어진다. 행 수 = 결측 칸이 있는 행 포함."""
    text = SIMPLE + "3,Unknown,9\n,8,12\n5,10,15\n"
    t = read(text)
    assert t.rows == 6
    assert np.isnan(t.columns[1][3]) and np.isnan(t.columns[0][4]) and t.columns[2][5] == 15.0


def test_rows_with_other_cell_count_are_skipped_to_end_of_file():
    """칸 수가 표 첫 줄과 다른 줄(잘린 마지막 줄·뒤쪽 요약)은 건너뛰고 파일 끝까지 같은 칸 수 줄을 읽는다."""
    text = SIMPLE + '"Summary","x"\n3,6,9\n4,8\n'
    t = read(text)
    assert t.rows == 4 and t.columns[2][-1] == 9.0


def test_quoted_cells_and_semicolon_and_tab():
    t = read('"A";"B"\n"(mm)";"[N]"\n"0";"0"\n"1.5";"2"\n')
    assert t.delimiter == ";" and t.rows == 2 and t.columns[0][1] == pytest.approx(1.5e-3)
    t = read("A\tB\nmm\tsec\n0\t0\n1\t2\n")
    assert t.delimiter == "\t" and t.columns[1][1] == 2.0


def test_comma_tried_before_semicolon():
    """쉼표 → 세미콜론 → 탭 순으로, 표 시작을 찾는 첫 구분자."""
    text = '"a;b","c"\n"mm","N"\n1;2,3\n4;5,6\n"x";"y"\n"mm";"N"\n1;2\n3;4\n'
    t = read(text)
    assert t.delimiter == ";" and t.rows == 2  # 쉼표로는 「1;2」 칸이 수가 아니어서 표가 없다


@pytest.mark.parametrize("text,cause", [
    ('"Travel","Force"\n0,0\n1,2\n', "no_header"),  # 단위 줄 없는 CSV
    ('"title"\n"Travel","Force"\n0,0\n1,2\n', "no_header"),  # 위 두 줄의 칸 수가 다름
    ('"A";"B"\n"mm";"N"\n0,5;1,5\n1,5;2,5\n', "no_table"),  # 소수점 쉼표
    ('"A","B","C"\n"in","lbf","s"\n0,0,0\n1,2,3\n', "units"),  # 알아본 단위 < 2
    ('{"x": [0, 1], "y": [0, 2]}\n', "no_table"),  # JSON
    ('"A","B"\n"mm","N"\nnan,inf\n1_000,2\n', "no_table"),  # nan·inf·1_000 은 수가 아님
])
def test_unsupported_formats(text, cause):
    ctx = unsupported(text, name="uploads/x/y/spec.csv", pv="profile:dept-a")
    assert ctx == {"cause": cause, "source_filename": "spec.csv", "parser_version": "profile:dept-a"}


def test_xlsx_bytes_unsupported():
    """스프레드시트(zip 이진) — 단일 바이트 코덱으로는 읽히지만 수치 표가 없다 (결정적 바이트: 압축 없음·고정 시각)."""
    ctx = unsupported(ms.xlsx_bytes(), name="lab\\2026\\run.xlsx", pv=None)
    assert ctx == {"cause": "no_table", "source_filename": "run.xlsx", "parser_version": None}


def test_encoding_order_zwick_cp1252_vs_profile_cp949():
    """UTF-8 실패 시 zwick_tra: 는 CP1252(µm 통과), 그 밖은 CP949 → CP1252 순 — CP1252 µm 이 CP949 로 읽혀 단위를 모르게 된다."""
    raw = '"Travel","Force","Time"\n"\u00b5m","N","s"\n0,0,0\n1500,2,3\n'.encode("cp1252")
    t = read(raw, pv="zwick_tra:1")
    assert t.encoding == "cp1252" and t.units[0] == "\u00b5m" and t.columns[0][1] == pytest.approx(1.5e-3)
    t2 = read(raw, pv="profile:dept-a")
    assert t2.encoding == "cp949" and t2.scales[0] is None  # 대응 후보에서 빠진다
    t3 = read("\ufeff" + SIMPLE)  # UTF-8 BOM 허용
    assert t3.encoding == "utf-8-sig" and t3.rows == 3


def test_undecodable_bytes_cause_encoding():
    ctx = unsupported(b"\x81\x8d\x8f\x90\x9d\xff\xfe" * 3, pv="zwick_tra:1")  # UTF-8·CP1252 모두 실패
    assert ctx["cause"] == "encoding"


def test_rows_over_limit_too_large():
    with pytest.raises(SourceContentError) as ei:
        read(SIMPLE, max_points=2)
    assert ei.value.code == "SOURCE_TOO_LARGE" and ei.value.context == {"cause": "rows", "points": 3, "limit": 2}


# ---------------------------------------------------------------- 열 대응
def _pairs(table, run: ms.SourceRun):
    return {ch: CurvePair.from_points(ch, body["points"]) for ch, body in run.curves.items()}


def _match(src: ms.SourceTable, run: ms.SourceRun, required="displacement", tol=1e-6, row_count=None):
    t = read_source_table(run.data, parser_version="zwick_tra:1", source_filename="a.tra", max_points=200000)
    rc = run.curves["displacement"]["row_count"] if row_count is None else row_count
    return t, match_source_channels(t, _pairs(t, run), required_x=required, channel_order=run.detail["channels"],
                                    rel_tol=tol, row_count=rc)


def small_table(n=400, seed=3) -> ms.SourceTable:
    t = ms.flexural_table(n, seed)
    return t


def test_match_lttb_subsequence_and_values():
    src = small_table()
    run = ms.build_run("r", src, max_points=60)
    t, res = _match(src, run)
    assert res.columns == {"force": 1, "displacement": 0, "time": 2} and not res.dropped
    assert all(len(v) == 400 for v in res.channels.values())
    raw = np.array([float(r[0]) for r in src.rows])
    np.testing.assert_allclose(res.channels["displacement"], raw * 1e-3, rtol=1e-12, atol=0)


def test_first_point_zero_matched_by_absolute_term():
    """`/curve` 첫 점 0 과 원본의 0 이 아닌 아주 작은 값이 절대항 r·S_c 로 대응된다 (상대항만이면 실패)."""
    src = small_table()
    src.rows[0] = ["1e-9", "1e-7", "0"]
    run = ms.build_run("r", src, max_points=60)
    run.curves["displacement"]["points"][0] = [0.0, 0.0]
    run.curves["time"]["points"][0] = [0.0, 0.0]
    _, res = _match(src, run)
    assert res.channels["displacement"][0] == pytest.approx(1e-12) and res.channels["force"][0] == pytest.approx(1e-7)


def test_same_column_in_two_units_counts_once_and_uses_lower_index():
    """같은 변위를 mm·m 로 함께 적은 열(환산 값이 부동소수 차만)은 하나로 보아 번호가 작은 열을 쓴다."""
    src = small_table()
    src.names.insert(0, "Travel m")
    src.units.insert(0, "m")
    for r in src.rows:
        r.insert(0, format(float(r[0]) / 1000.0, ".8g"))
    src.channel_cols = {"displacement": 1, "force": 2, "time": 3}
    run = ms.build_run("r", src, max_points=60)
    _, res = _match(src, run)
    assert res.columns["displacement"] == 0 and res.columns["force"] == 2


def test_ambiguous_columns_equal_only_on_curve_rows():
    """`/curve` 점이 놓인 행에서만 같고 나머지가 다른 두 열 -> 모호(candidates = 열 번호)."""
    src = small_table()
    run0 = ms.build_run("r", src, max_points=60)
    picked = {round(p[0] * 1000, 9) for p in run0.curves["displacement"]["points"]}
    src.names.append("Travel 2")
    src.units.append("mm")
    for r in src.rows:
        v = float(r[0])
        r.append(r[0] if round(v, 9) in picked else format(v * 1.01 + 0.001, ".8g"))
    run = ms.build_run("r", src, max_points=60)
    with pytest.raises(SourceContentError) as ei:
        _match(src, run)
    assert ei.value.code == "SOURCE_FORMAT_MISMATCH"
    assert ei.value.context == {"cause": "ambiguous", "channel": "displacement", "candidates": [0, 3], "rows": 400, "row_count": 400}


def test_row_count_mismatch_and_no_match():
    src = small_table()
    run = ms.build_run("r", src, max_points=60)
    with pytest.raises(SourceContentError) as ei:
        _match(src, run, row_count=401)
    assert ei.value.context == {"cause": "row_count", "channel": None, "candidates": [], "rows": 400, "row_count": 401}
    src.units[0] = "m"  # 단위 줄만 m 로 바꾼 mm 파일
    run = ms.build_run("r", src, max_points=60, mn_units={"displacement": "mm"})
    with pytest.raises(SourceContentError) as ei:
        _match(src, run)
    assert ei.value.context == {"cause": "no_match", "channel": "displacement", "candidates": [], "rows": 400, "row_count": 400}


def test_non_required_unmatched_channel_is_dropped_not_error():
    """필수가 아닌 채널(원본에 열이 없는 계산 채널)은 대응이 없으면 버리고 기록한다."""
    src = small_table()
    disp = src.mn_column(0)
    run = ms.build_run("r", src, max_points=60, extra_channels={"strain": [None if v is None else v / 0.018 for v in disp]})
    _, res = _match(src, run)
    assert "strain" not in res.channels and res.dropped == ["strain"]
    with pytest.raises(SourceContentError) as ei:  # 필수이면 대응 실패
        _match(src, run, required="strain")
    assert ei.value.context["cause"] == "no_match" and ei.value.context["channel"] == "strain"


def test_missing_rows_are_removed_from_the_pair_like_curve():
    src = small_table()
    src.rows[10][0] = "Unknown"
    src.rows[20][1] = ""
    run = ms.build_run("r", src, max_points=60)
    _, res = _match(src, run)
    assert all(len(v) == 398 for v in res.channels.values()) and "time" in res.channels


def test_tolerance_rejects_values_beyond_relative_plus_absolute():
    src = small_table()
    run = ms.build_run("r", src, max_points=60)
    body = run.curves["displacement"]
    k = len(body["points"]) // 2
    body["points"][k][0] *= 1.0 + 1e-4  # 상대 1e-4 차 -> r = 1e-6 밖
    with pytest.raises(SourceContentError) as ei:
        _match(src, run)
    assert ei.value.context["cause"] == "no_match"
    _, res = _match(src, run, tol=1e-3)  # 허용치를 넓히면 통과
    assert res.columns["displacement"] == 0
