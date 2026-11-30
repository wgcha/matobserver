"""(엔진용 사본) 1.4 공통 타입 필드 호환 (core/types.py가 1.4 필드를 아직 갖지 않을 때만 쓰는 국소 확장).

계약(plugins.md §1·§4, testspec.md §3)의 1.4 선택 필드(기본값 = 1.3 동작)를 core 타입에 그 필드가 있으면 그대로,
없으면 같은 이름의 frozen dataclass 하위 클래스(필드 추가)로 만든다. core가 1.4로 갱신되면 이 모듈은 core 타입을 그대로 돌려준다.
공통 타입 자체는 수정하지 않는다(소유 Impl-Backend).
"""

from __future__ import annotations

from dataclasses import MISSING, dataclass, field, fields
from typing import Any

from matobserver.core import types as T

# 클래스 이름 → {필드: 기본값(또는 0-인자 팩토리 callable)}
EXT: dict[str, dict[str, Any]] = {
    "ResponseDef": {"evaluate_at": None, "scalar_baseline": None},
    "ResponseWindow": {"toe_method": None},
    "ReferencePointRequest": {"kind": "node"},
    "OutputRequest": {"field_percentile": None},
    "Extracted": {"field_percentile": dict},
    "MaterialCapabilities": {"family": "j2_plasticity"},
    "SolverCapabilities": {"model_dimensions": lambda: frozenset({"3d"}),
                           "material_families": lambda: frozenset({"j2_plasticity"})},
    "MeshResult": {"model_dimension": "3d", "load_axis": "z"},
    "RunRecord": {"specimen_meta": dict},
}
_SUB: dict[type, type] = {}


def _extended(cls: type) -> type:
    have = {f.name for f in fields(cls)}
    extra = {k: v for k, v in EXT.get(cls.__name__, {}).items() if k not in have}
    if not extra:
        return cls
    sub = _SUB.get(cls)
    if sub is None:
        ns: dict[str, Any] = {"__annotations__": {k: Any for k in extra}, "__module__": cls.__module__,
                              "__qualname__": cls.__qualname__}
        for k, v in extra.items():
            ns[k] = field(default_factory=v) if callable(v) else field(default=v)
        params = cls.__dataclass_params__  # type: ignore[attr-defined]
        sub = dataclass(frozen=True, eq=params.eq)(type(cls.__name__, (cls,), ns))
        _SUB[cls] = sub
    return sub


def build(cls: type, **kw: Any) -> Any:
    """`cls(**kw)` — kw에 core 타입에 없는 1.4 필드가 있으면 확장 하위 클래스로 만든다."""
    have = {f.name for f in fields(cls)}
    if all(k in have for k in kw):
        return cls(**kw)
    return _extended(cls)(**kw)


def has_field(cls: type, name: str) -> bool:
    return any(f.name == name for f in fields(cls))


def default_of(cls_name: str, name: str) -> Any:
    v = EXT.get(cls_name, {}).get(name, MISSING)
    return v() if callable(v) else v


def response_def(**kw: Any) -> T.ResponseDef:
    return build(T.ResponseDef, **kw)


def response_window(**kw: Any) -> T.ResponseWindow:
    return build(T.ResponseWindow, **kw)


def ref_point(name: str, locate: Any, kind: str = "node") -> T.ReferencePointRequest:
    if kind == "node" and not has_field(T.ReferencePointRequest, "kind"):
        return T.ReferencePointRequest(name, locate)
    return build(T.ReferencePointRequest, name=name, locate=locate, kind=kind)
