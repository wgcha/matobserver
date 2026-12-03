"""B-44 (1.8) 결과 다중 카드 저장·제공 (사용자 결정 F3, result.md §2 `cards[]`·§6 `ArtifactRef.modulus_kind`, api.md §4.10).

엔진 대역이 종류별 카드 2개(`slots[].cards[]`)와 카드별 artifact(`card_lsdyna`·`card_blocks_json`, `add_artifact(modulus_kind=)`)를
내면 E6 이 그대로 돌려주고(`card_blocks` = 주 카드), artifact 목록에 `modulus_kind`, 다운로드가 된다. 카드 1개 결과는 1.7 클라이언트
스키마(1.7 ArtifactRef 필드·SlotResult card_blocks — 새 키는 무시)로 검증해 통과한다. DB 마이그레이션은
tests/unit/jobs/test_b44_db_migration.py.
"""

from __future__ import annotations

import json

import jsonschema
import pytest

from be_support import calibration_body, make_hooks
from matobserver.engine.result_schema import CARD_BLOCKS

FLEX = {"elastic": {"youngs_modulus": 2.31e9, "poisson_ratio": 0.38, "density": 1200.0},
        "table": [{"plastic_strain": 0.0, "true_stress": 4.1e7}, {"plastic_strain": 0.005, "true_stress": 4.52e7}], "rate_table": None}
COMP = {**FLEX, "elastic": {**FLEX["elastic"], "youngs_modulus": 2.05e9}}

#: 1.7 클라이언트가 보는 ArtifactRef (result.md §6, 1.7 — modulus_kind 없음). 새 키는 무시(additionalProperties 허용)
ARTIFACT_REF_17 = {"type": "object", "required": ["artifact_id", "kind", "media_type", "filename", "bytes", "sha256", "slot", "test_key",
                                                  "created_at"],
                   "properties": {"artifact_id": {"type": "string", "pattern": "^art_"}, "kind": {"type": "string"},
                                  "media_type": {"type": "string"}, "filename": {"type": "string"}, "bytes": {"type": "integer"},
                                  "sha256": {"type": "string"}, "slot": {"type": ["string", "null"]},
                                  "test_key": {"type": ["string", "null"]}, "created_at": {"type": "string"}}}
RESULT_17 = {"type": "object", "required": ["schema_version", "job_id", "status", "slots", "artifacts"],
             "properties": {"status": {"const": "succeeded"}, "artifacts": {"type": "array", "items": ARTIFACT_REF_17},
                            "slots": {"type": "array", "items": {"type": "object", "required": ["slot", "card_blocks"],
                                                                 "properties": {"card_blocks": CARD_BLOCKS}}}}}


def card(kind, blocks, primary, tests):
    return {"kind": kind, "kinds": [kind], "test_keys": tests, "primary": primary, "e_source": "direct", "card_blocks": blocks}


def run_two_cards(spec, services):
    art = services.workdir("artifacts")
    ids = []
    for kind, blocks in (("flexural", FLEX), ("compressive", COMP)):
        k = art / f"body_{kind}_mat024.k"
        k.write_text(f"*KEYWORD\n$ {kind} E={blocks['elastic']['youngs_modulus']:g}\n*END\n", encoding="utf-8", newline="\n")
        j = art / f"body_{kind}_card_blocks.json"
        j.write_text(json.dumps(blocks), encoding="utf-8", newline="\n")
        ids.append(services.add_artifact(k, "card_lsdyna", slot="body", modulus_kind=kind))
        ids.append(services.add_artifact(j, "card_blocks_json", slot="body", modulus_kind=kind))
    h = art / "history.csv"
    h.write_text("eval_index,J\n", encoding="utf-8", newline="\n")
    ids.append(services.add_artifact(h, "history"))
    return {"best_J": 0.01, "artifacts": ids,
            "slots": [{"slot": "body", "card_blocks": FLEX,
                       "cards": [card("flexural", FLEX, True, ["t1"]), card("compressive", COMP, False, ["t2"])]}]}


def run_one_card(spec, services):
    art = services.workdir("artifacts")
    k = art / "body_mat024.k"
    k.write_text("*KEYWORD\n*END\n", encoding="utf-8", newline="\n")
    j = art / "body_card_blocks.json"
    j.write_text(json.dumps(FLEX), encoding="utf-8", newline="\n")
    ids = [services.add_artifact(k, "card_lsdyna", slot="body"), services.add_artifact(j, "card_blocks_json", slot="body")]
    return {"best_J": 0.01, "artifacts": ids,
            "slots": [{"slot": "body", "card_blocks": FLEX, "cards": [card("flexural", FLEX, True, ["t1"])]}]}


def finished(e, run):
    jid = e.post_job(calibration_body()).json()["job_id"]
    w = e.worker(make_hooks(run=run))
    while w.run_once():
        pass
    return jid


def test_two_cards_returned_and_artifacts_per_card(active_env):
    e = active_env
    jid = finished(e, run_two_cards)
    res = e.get(f"/v1/calibrations/{jid}/result")
    assert res.status_code == 200, res.text
    body = res.json()
    slot = body["slots"][0]
    assert [c["kind"] for c in slot["cards"]] == ["flexural", "compressive"] and [c["primary"] for c in slot["cards"]] == [True, False]
    assert slot["card_blocks"] == next(c for c in slot["cards"] if c["primary"])["card_blocks"]  # 1.7 필드 = 주 카드
    arts = {(a["kind"], a["modulus_kind"]): a for a in body["artifacts"]}
    assert set(arts) >= {("card_lsdyna", "flexural"), ("card_lsdyna", "compressive"), ("card_blocks_json", "flexural"),
                         ("card_blocks_json", "compressive"), ("history", None), ("result_json", None)}
    assert all("modulus_kind" in a for a in body["artifacts"])
    a = arts[("card_lsdyna", "compressive")]
    assert a["filename"] == "body_compressive_mat024.k" and a["slot"] == "body"
    d = e.get(f"/v1/artifacts/{a['artifact_id']}")
    assert d.status_code == 200 and "compressive E=2.05e+09" in d.text
    d = e.get(f"/v1/artifacts/{arts[('card_blocks_json', 'flexural')]['artifact_id']}")
    assert d.status_code == 200 and d.json() == FLEX
    rec = e.ctx.artifacts.get(a["artifact_id"])
    assert rec.modulus_kind == "compressive" and rec.ref()["modulus_kind"] == "compressive"


def test_single_card_result_passes_17_client_schema(active_env):
    e = active_env
    jid = finished(e, run_one_card)
    body = e.get(f"/v1/calibrations/{jid}/result").json()
    jsonschema.validate(body, RESULT_17)  # 새 키(cards·modulus_kind)는 1.7 클라이언트가 무시
    assert {a["modulus_kind"] for a in body["artifacts"]} == {None}
    assert len(body["slots"][0]["cards"]) == 1


def test_modulus_kind_only_for_card_artifacts(active_env):
    e = active_env

    def run(spec, services):
        p = services.workdir("artifacts") / "history.csv"
        p.write_text("x\n", encoding="utf-8")
        with pytest.raises(ValueError):
            services.add_artifact(p, "history", modulus_kind="flexural")
        q = services.workdir("artifacts") / "c.k"
        q.write_text("x\n", encoding="utf-8")
        with pytest.raises(ValueError):
            services.add_artifact(q, "card_lsdyna", slot="body", modulus_kind="Flexural/../x")
        services.add_artifact(q, "card_lsdyna", slot="body", modulus_kind="tensile")  # 예약 종류도 형식만 맞으면 저장
        return {"best_J": 0.0, "slots": []}

    jid = finished(e, run)
    st = e.get(f"/v1/calibrations/{jid}").json()
    assert st["status"] == "succeeded", st
    arts = e.get(f"/v1/calibrations/{jid}/result").json()["artifacts"]
    assert [a["modulus_kind"] for a in arts if a["kind"] == "card_lsdyna"] == ["tensile"]
