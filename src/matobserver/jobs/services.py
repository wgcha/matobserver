"""EngineServices 구현 (module-boundaries.md §4.1) — 워커가 엔진/레시피 검증기에 주는 서비스 객체.

(1.7) `record_eval` 은 history `run_detail`(api.md §4.11)의 `termination_message` 를 저장 전에 한 번 더 가린다: 서버 작업 경로
(`paths.work_dir`·`paths.data_dir`·`recipes.store_dir`) -> `<path>`, 240자 자름. 엔진이 이미 가린 문구는 바뀌지 않는다(같은 규칙의 안전망).
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable, Literal, Mapping

from ..artifacts.service import OWNER_JOB, ArtifactService
from ..core.config import Config
from ..core.registry import Registry
from .store import JobStore


class DbCancelToken:
    """`CancelToken`: 취소 요청(DB `cancel_requested`)을 `worker.cancel_poll_s` 간격으로 확인한다 (api.md §4.12).

    한 번 True 가 되면 계속 True. 사이 호출은 캐시된 값을 돌려줘 DB 부하를 줄인다.
    """

    def __init__(self, store: JobStore, job_id: str, poll_s: float, monotonic: Callable[[], float] = time.monotonic) -> None:
        self._store, self._job_id, self._poll_s, self._mono = store, job_id, float(poll_s), monotonic
        self._set = False
        self._last = float("-inf")

    def is_set(self) -> bool:
        if self._set:
            return True
        now = self._mono()
        if now - self._last >= self._poll_s:
            self._last = now
            self._set = self._store.is_cancel_requested(self._job_id)
        return self._set


#: history `run_detail.*.termination_message` 길이 상한 (api.md §4.11)
TERMINATION_MESSAGE_MAX = 240


def mask_paths(message: str, roots: list[Path]) -> str:
    """문구 안의 서버 작업 경로(절대·원래 표기, 역슬래시·슬래시 두 표기)를 `<path>` 로 바꾼다."""
    out = message
    forms: set[str] = set()
    for p in roots:
        for f in (str(p), str(p.resolve())):
            forms.add(f)
            forms.add(f.replace("\\", "/"))
    for r in sorted(forms, key=len, reverse=True):
        if r and r not in ("/", "."):
            out = out.replace(r, "<path>")
    return out


def sanitize_run_detail(detail: Any, roots: list[Path]) -> Any:
    """`run_detail` 의 `termination_message` 가림(경로 `<path>`, 240자). 형식이 다른 값은 그대로 둔다."""
    if not isinstance(detail, Mapping):
        return detail
    out: dict[str, Any] = {}
    for case, d in detail.items():
        if isinstance(d, Mapping):
            d = dict(d)
            msg = d.get("termination_message")
            if isinstance(msg, str):
                d["termination_message"] = mask_paths(msg, roots)[:TERMINATION_MESSAGE_MAX]
        out[str(case)] = d
    return out


class NeverCancel:
    def is_set(self) -> bool:
        return False


class JobServices:
    """`EngineServices`. 잡(owner_kind="job")과 레시피 검증(owner_kind="recipe_verification") 공용."""

    def __init__(
        self,
        *,
        owner_kind: Literal["job", "recipe_verification"],
        owner_id: str,
        registry: Registry,
        config: Config,
        store: JobStore,
        artifacts: ArtifactService,
        cancel: Any,
        job_options: Mapping[str, Any] | None = None,
    ) -> None:
        self.owner_kind = owner_kind
        self.owner_id = owner_id
        self.registry = registry
        self.config = config
        self.cancel = cancel
        #: 요청에서 정해진 잡 옵션 (CalibrationSpec 에 필드가 없는 것): `plasticity_mode`, `explicit_check`(해석된 값). 계약 개정 전까지의 전달 통로.
        self.job_options: Mapping[str, Any] = dict(job_options or {})
        self._store = store
        self._artifacts = artifacts

    def workdir(self, *parts: str) -> Path:
        base = self._artifacts.work_root(self.owner_kind, self.owner_id)
        p = base.joinpath(*parts) if parts else base
        rb = base.resolve()
        if not p.resolve().is_relative_to(rb):
            raise ValueError("workdir 경로가 작업 폴더를 벗어납니다.")
        p.mkdir(parents=True, exist_ok=True)
        return p

    def add_artifact(self, path: Path, kind: str, *, slot: str | None = None, test_key: str | None = None,
                     modulus_kind: str | None = None) -> str:
        """(1.8) `modulus_kind`: 종류별 카드 artifact(`card_lsdyna`·`card_blocks_json`)의 모듈러스 종류(result.md §6,
        module-boundaries.md §4.1) — 카드가 하나면 None. 1.7 엔진처럼 인자 없이 부르면 None."""
        return self._artifacts.register(self.owner_kind, self.owner_id, path, kind, slot=slot, test_key=test_key,
                                        modulus_kind=modulus_kind)

    def _roots(self) -> list[Path]:
        out = []
        for key in ("paths.work_dir", "paths.data_dir", "recipes.store_dir"):
            try:
                out.append(self.config.path(key))
            except Exception:  # noqa: BLE001 - 키가 없는 설정(시험 대역)은 건너뛴다
                continue
        return out

    def record_eval(self, item: Mapping[str, Any]) -> None:
        if self.owner_kind == OWNER_JOB:
            if item.get("run_detail"):
                item = {**item, "run_detail": sanitize_run_detail(item["run_detail"], self._roots())}
            self._store.record_eval(self.owner_id, item)

    def progress(self, stage: str, **fields: Any) -> None:
        if self.owner_kind == OWNER_JOB:
            self._store.set_progress(self.owner_id, stage, fields)
