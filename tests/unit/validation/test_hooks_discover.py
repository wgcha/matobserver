"""validation/hooks.py discover — 훅 주입 없이 실제 모듈에서 찾는다 (module-boundaries.md §4.1·§4.2)."""

from __future__ import annotations

from matobserver.validation.hooks import EngineHooks


def test_discover_finds_real_entry_points():
    h = EngineHooks.discover()
    assert callable(h.run_calibration)
    assert callable(h.preflight)
    assert callable(h.verify_recipe)  # matobserver.verify 가 verify_recipe 를 재수출해야 한다
    from matobserver.testspecs.compression import resolve_compression_friction

    assert h.resolve_friction is resolve_compression_friction  # (1.8) 압축 μ 해석 순수 함수(N-B) — 1.8 기본 압축 요청이 500 이 아니다
