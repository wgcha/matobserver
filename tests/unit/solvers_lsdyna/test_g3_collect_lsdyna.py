"""G3 수집 항목 판정 (`@pytest.mark.lsdyna` — 실제 LS-DYNA 필요, 기본 실행에서 제외).

scripts/g3_collect.py 가 모은 보고서를 같은 판정 함수(`judge_report`)로 항목별 시험으로 만든다.

* 같은 커밋에서 수집 스크립트가 쓴 보고서(`data/g3/g3_report_*.json`, 또는 환경변수 `MATOBSERVER_G3_REPORT`)가 있으면
  그것을 판정한다 — 해석을 다시 돌리지 않는다.
* 없으면 여기서 수집한다. 조밀 간격 압축 케이스(오래 걸림)는 `MATOBSERVER_G3_DENSE=1` 일 때만 포함한다.
* 배치 스크립트가 설정되지 않은 환경에서는 skip.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.lsdyna

REPO = Path(__file__).resolve().parents[3]
ITEMS = ("G3-V", "G3-T1", "G3-T2", "G3-B", "G3-I", "G3-S", "G3-R", "G3-L", "G3-D", "G3-M")


def _load():
    if "g3_collect" not in sys.modules:
        spec = importlib.util.spec_from_file_location("g3_collect", REPO / "scripts" / "g3_collect.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules["g3_collect"] = mod
        spec.loader.exec_module(mod)
    return sys.modules["g3_collect"]


def _existing_report(g) -> tuple[dict, str] | None:
    explicit = os.environ.get("MATOBSERVER_G3_REPORT")
    cands = [Path(explicit)] if explicit else sorted((REPO / "data" / "g3").glob("g3_report_*.json"), reverse=True)
    head = g.environment_info().get("git_commit")
    for p in cands:
        try:
            rep = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if rep.get("schema") != g.REPORT_SCHEMA or not (rep.get("lsdyna") or {}).get("available"):
            continue
        if explicit or (head and (rep.get("environment") or {}).get("git_commit") == head):
            return rep, p.name
    return None


@pytest.fixture(scope="module")
def g3_report(tmp_path_factory):
    from matobserver.core.config import load_config

    g = _load()
    cfg = load_config()
    if not cfg.get("solver.lsdyna.script"):
        pytest.skip("solver.lsdyna.script not configured (set MATOBSERVER_CONFIG)")
    found = _existing_report(g)
    if found is not None:
        rep, name = found
        print(f"[G3] judging existing report {name} (generated {rep.get('generated_utc')})")
        return rep
    work = tmp_path_factory.mktemp("g3_collect") / "work"
    raw = g.collect(cfg, work, dense=os.environ.get("MATOBSERVER_G3_DENSE") == "1")
    text, _leaks = g.finalize(raw, g.default_masker(cfg=cfg, extra_values=[str(work)]))
    rep = json.loads(text)  # 판정에만 쓴다. 게시용 파일은 수집 스크립트(scripts/g3_collect.py)가 쓴다
    if not rep["lsdyna"]["available"]:
        pytest.skip(f"LS-DYNA not available: {rep['lsdyna']['reason']}")
    return rep


@pytest.mark.parametrize("item_id", ITEMS)
def test_g3_collect_item(g3_report, item_id):
    """G3-V 버전, T1·T2 종료 문구, B binout 키, I implicit 수렴, S 스텝 수·시간, (1.7) R 출력 간격 규칙 region 대 grid_min,
    L 라이선스 대기, D 디스크, M 마스킹."""
    items = {i["id"]: i for i in g3_report["judgement"]}
    assert item_id in items, f"{item_id} was not judged: {sorted(items)}"
    it = items[item_id]
    print(f"[G3] {it['id']} {it['status']}: {it['title']}: {it['detail']}")
    if it["status"] == "info":
        pytest.skip(f"{it['title']}: {it['detail']}")
    assert it["status"] == "pass", f"{it['title']}: {it['detail']}"


ITEMS_18 = ("G3-17", "G3-18")


@pytest.mark.parametrize("item_id", ITEMS_18)
def test_g3_collect_item_18(g3_report, item_id):
    """(1.8) G3-17 direct joint 게이트(결과 JSON `--joint-result`), G3-18 압축 마찰 보정식 대조(`--elastic-friction`) —
    보고서에 그 절이 있을 때만 판정한다(없으면 skip). G3-17 fail = `engine.elastic_direct.joint: on` 권고(결정 기록),
    G3-18 은 표가 다 측정되면 pass(판정 결과 keep·refit·femu_redecide 는 문구에)."""
    items = {i["id"]: i for i in g3_report["judgement"]}
    if item_id not in items:
        pytest.skip(f"{item_id} not in the report (run g3_collect with --joint-result / --elastic-friction)")
    it = items[item_id]
    print(f"[G3] {it['id']} {it['status']}: {it['title']}: {it['detail']}")
    if it["status"] == "info":
        pytest.skip(f"{it['title']}: {it['detail']}")
    assert it["status"] == "pass", f"{it['title']}: {it['detail']}"
