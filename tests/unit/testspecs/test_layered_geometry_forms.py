"""layered_box `layers`의 두 모양(N-F 수정, 1.7부터 있던 결함): 압축 TestSpec.validate 의 eighth 회문 적층 검사는 Backend 검증의
요청 모양 `{slot, thickness}`와 엔진 preflight 의 계약 모양(module-boundaries.md §4.1 GeometrySpec 원형 dict —
`[["layer:{i}", 두께]]` + `region_slots`)을 같은 결과로 판정한다(이전에는 계약 모양에서 AttributeError)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from matobserver.core import errors as E
from matobserver.testspecs.compression import CompressionTestSpec

_SPEC = importlib.util.spec_from_file_location(
    "_ts_contract_helpers", Path(__file__).resolve().parents[2] / "contract" / "test_testspec_contract.py")
H = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(H)

MAN = {**H.CMP_MANIFEST, "specimen": {"geometry_kinds": ["layered_box"], "element": {"topology": "hex8"}},
       "symmetry": {"type": "eighth"}}


def _codes(geom):
    ts = CompressionTestSpec({"test_input": {"test_key": "t1", "test_type": "compression", "geometry": geom}})
    run = H._cmp_run(dims={"height": H.H0, "width": 0.01, "thickness": 0.01})
    return {i.code for i in ts.validate({"test_key": "t1", "geometry": geom}, [run], MAN)}


@pytest.mark.parametrize("pal, layers", [
    (False, [("a", 0.004), ("b", 0.006)]),
    (True, [("a", 0.003), ("b", 0.004), ("a", 0.003)]),
])
def test_eighth_palindrome_check_reads_request_and_contract_layer_shapes(pal, layers):
    request = {"kind": "layered_box", "layers": [{"slot": s, "thickness": t} for s, t in layers]}
    contract = {"kind": "layered_box", "layers": [[f"layer:{i}", t] for i, (_s, t) in enumerate(layers)],
                "region_slots": {f"layer:{i}": s for i, (s, _t) in enumerate(layers)}}
    a, b = _codes(request), _codes(contract)
    assert (E.GEOMETRY_SYMMETRY_INCOMPATIBLE in a) == (E.GEOMETRY_SYMMETRY_INCOMPATIBLE in b) == (not pal)
    assert a == b
