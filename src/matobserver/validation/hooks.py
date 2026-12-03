"""다른 소유자(엔진·검증기)의 진입점을 느슨하게 붙이는 어댑터.

* `run_calibration(spec, services) -> Mapping`      : `matobserver.engine.run:run_calibration` (module-boundaries.md §4.1)
* `preflight(spec_draft, services) -> list[Issue]`  : `matobserver.engine:preflight` 또는 `matobserver.engine.preflight:preflight` (§4.1, 순수 함수)
* `verify_recipe(recipe, services, strict) -> dict` : `matobserver.verify:verify_recipe` 또는 `matobserver.verify.recipe:verify_recipe` (§4.2)
* (1.8) `resolve_friction(test_friction, top_friction, *, friction_default, mu_recommended, slot_classes, run_families, inline_runs,
  aliases, test_key, field_path) -> FrictionResolution` : `matobserver.testspecs.compression:resolve_compression_friction` — 압축 μ
  해석 순수 함수(testspec.md §13.5 「μ 해석」 순서 1–4·권장값·슬롯 종류 결정·`friction_default`, module-boundaries.md §11 「(μ 입력
  기본) 압축 μ 해석 순수 함수」 — Impl-Optim 소유, Backend 검증 ⑤ 직후와 엔진 직접 호출이 함께 쓴다). Backend 의 호출 경계는
  `validation/pipeline.py` `_Validator._resolve_test_friction` 하나다.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

RunCalibration = Callable[[Any, Any], Mapping[str, Any]]
Preflight = Callable[[Any, Any], Sequence[Any]]
VerifyRecipe = Callable[[Any, Any, bool], Mapping[str, Any]]
#: (1.8) 압축 μ 해석 — 호출 규약(N-B `resolve_compression_friction` 인터페이스, Backend 가 쓰는 부분):
#:   fn(test_friction, top_friction, *, friction_default, mu_recommended, slot_classes, inline_runs, aliases, test_key, field_path
#:      [, run_families]) -> FrictionResolution
#:   - test_friction·top_friction: 요청 `tests[].friction`·최상위 `friction`(요청 그대로, 없으면 None)
#:   - slot_classes: 시험이 쓰는 슬롯들의 `SlotInput.material_class`(값 없는 슬롯 None), inline_runs: 그 시험이 inline run 인가
#:   - run_families: 처음에는 주지 않는다. 결과 `status == "needs_family"`(슬롯 값이 없어 MatNexus 재료군이 필요)이면 Backend 가 그
#:     시험 run 마다 `GET /api/materials/{material_id}` `family` 라벨(재료당 1회)을 모아 한 번 더 부른다
#:   FrictionResolution 에서 읽는 속성: `status`("passthrough" | "resolved" | "needs_family" | "error"), `friction`(resolved 면
#:   해석된 friction — 해석된 요청·스냅샷의 그 시험 friction), `issues`(Issue — 400 FRICTION_VALUE_REQUIRED·경고
#:   FRICTION_RECOMMENDED_USED, context 에 test_key)
ResolveFriction = Callable[..., Any]

_RUN = (("matobserver.engine.run", "run_calibration"), ("matobserver.engine", "run_calibration"))
_PREFLIGHT = (("matobserver.engine", "preflight"), ("matobserver.engine.preflight", "preflight"))
_VERIFY = (("matobserver.verify", "verify_recipe"), ("matobserver.verify.recipe", "verify_recipe"))
_RESOLVE_FRICTION = (("matobserver.testspecs.compression", "resolve_compression_friction"),)


def _resolve(candidates: Sequence[tuple[str, str]]) -> Callable[..., Any] | None:
    for mod_name, attr in candidates:
        try:
            mod = importlib.import_module(mod_name)
        except ImportError:
            continue
        fn = getattr(mod, attr, None)
        if callable(fn):
            return fn
    return None


@dataclass
class EngineHooks:
    run_calibration: RunCalibration | None = None
    preflight: Preflight | None = None
    verify_recipe: VerifyRecipe | None = None
    resolve_friction: ResolveFriction | None = None  # (1.8) 압축 μ 해석 순수 함수 (N-B)

    @classmethod
    def discover(cls) -> "EngineHooks":
        return cls(run_calibration=_resolve(_RUN), preflight=_resolve(_PREFLIGHT), verify_recipe=_resolve(_VERIFY),
                   resolve_friction=_resolve(_RESOLVE_FRICTION))

    def with_missing_discovered(self) -> "EngineHooks":
        """주입되지 않은 항목만 import 로 찾아 채운다."""
        found = EngineHooks.discover()
        return EngineHooks(
            run_calibration=self.run_calibration or found.run_calibration,
            preflight=self.preflight or found.preflight,
            verify_recipe=self.verify_recipe or found.verify_recipe,
            resolve_friction=self.resolve_friction or found.resolve_friction,
        )
