"""Backend 테스트 공용 도구 (소유: Impl-Backend).

`--import-mode=importlib` 라 conftest 를 import 할 수 없으므로, 각 테스트 폴더의 conftest 가 이 모듈을 sys.path 에 올려
`from be_support import *` 로 픽스처를 노출한다.

* 실제 레지스트리(config/plugins.d)와 실제 TestSpec·재료·메셔 플러그인을 쓰고, 엔진(`run_calibration`·`preflight`)과
  레시피 검증기(`verify_recipe`)만 대역으로 주입한다. MatNexus 는 `httpx.MockTransport` 로 기록 응답을 돌려준다(외부 호출 없음).
* 모든 경로는 tmp_path 아래다.
"""

from __future__ import annotations

import copy
import hashlib
import io
import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

import httpx
import pytest
from fastapi.testclient import TestClient

from matobserver.api.app import create_app
from matobserver.core.config import Config
from matobserver.core.registry import Registry
from matobserver.jobs.worker import Worker
from matobserver.matnexus.client import MatNexusClient
from matobserver.recipes.repository import unlock_tree
from matobserver.validation.hooks import EngineHooks

FIX = Path(__file__).resolve().parent
SHARED = FIX.parent / "shared"
#: (1.8) MatNexus 처리 결과·입력·재료 응답 기록 픽스처(공개 API 응답 모양만, api.md §4.5.1·§4.5.3)
PROCESSING = FIX.parent / "matnexus" / "processing"
REPO_ROOT = FIX.parents[2]
PLUGINS_DIR = REPO_ROOT / "config" / "plugins.d"
RECIPE_DIR = FIX / "recipes" / "bending3p-param"

SVC_TOKEN = "svc-token-for-tests"
ADMIN_TOKEN = "admin-token-for-tests"
MN_BASE = "http://matnexus.test"

RUN_ID = "6f1c2a3b-0000-4000-8000-000000000001"
RUN_ID_BAD = "6f1c2a3b-0000-4000-8000-0000000000ff"
RUN_ID_MISSING = "6f1c2a3b-0000-4000-8000-0000000000aa"
SPECIMEN_ID = "5a5a5a5a-0000-4000-8000-000000000001"
MATERIAL_ID = "3c3c3c3c-0000-4000-8000-000000000001"
RECIPE_REF = "bending3p-param@1"
COMP_RUN_ID = "6f1c2a3b-0000-4000-8000-0000000000c1"
COMP_RUN_ID_2 = "6f1c2a3b-0000-4000-8000-0000000000c2"
COMP_SPECIMEN_ID = "5a5a5a5a-0000-4000-8000-0000000000c1"


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def load_json(*parts: str) -> Any:
    return json.loads(FIX.joinpath(*parts).read_text(encoding="utf-8"))


def load_processing(name: str) -> Any:
    """(1.8) tests/fixtures/matnexus/processing/<name>.json"""
    return json.loads((PROCESSING / f"{name}.json").read_text(encoding="utf-8"))


def inline_run(run_key: str = "spec01") -> dict[str, Any]:
    r = json.loads((SHARED / "flexural_inline_run.json").read_text(encoding="utf-8"))
    r["run_key"] = run_key
    return r


def compression_inline_run(run_key: str = "cmp01", **over: Any) -> dict[str, Any]:
    r = json.loads((SHARED / "compression_inline_run.json").read_text(encoding="utf-8"))
    r["run_key"] = run_key
    r.update(over)
    return r


# ---------------------------------------------------------------------- 설정
def make_config(root: Path, **over: Any) -> Config:
    flat: dict[str, Any] = {
        "paths.data_dir": str(root / "data"),
        "paths.work_dir": str(root / "data" / "work"),
        "jobstore.sqlite_path": str(root / "data" / "jobs.sqlite"),
        "recipes.store_dir": str(root / "data" / "recipes"),
        "auth.service_tokens": [{"name": "matnexus-test", "sha256": sha256_hex(SVC_TOKEN)}],
        "auth.admin_tokens": [{"name": "admin-test", "sha256": sha256_hex(ADMIN_TOKEN)}],
        "matnexus.base_url": MN_BASE,
        "matnexus.token": "mn-test-token",
        "matnexus.timeout_s": 2.0,
        "registry.paths": [str(PLUGINS_DIR)],
        "worker.cancel_poll_s": 0,
        "cli.poll_interval_s": 0.01,
    }
    flat.update(over)
    return Config(flat)


# ---------------------------------------------------------------------- MatNexus 대역
class FakeMatNexus:
    """기록 응답을 돌려주는 MatNexus 대역. `calls` 에 (method, path) 를 쌓는다."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.mode: str | None = None  # None | "5xx" | "timeout" | "401"
        # (1.8) 처리 결과·입력(run 별, api.md §4.5.3)·재료(재료 id 별, §4.5.1). 없으면 처리 결과·입력은 빈 목록, 재료는 404.
        # `path_modes`: 경로 접두 -> "5xx" | "timeout" | "404" (그 경로만 실패 — 예 {"/api/processing/results": "5xx"})
        self.processing_results: dict[str, list[Any]] = {}
        self.processing_inputs: dict[str, list[Any]] = {}
        self.materials: dict[str, dict[str, Any]] = {}
        self.path_modes: dict[str, str] = {}
        self.runs: dict[str, dict[str, Any]] = {RUN_ID: load_json("matnexus", "run_flexural.json"),
                                                RUN_ID_BAD: load_json("matnexus", "run_unparsed.json")}
        self.curves: dict[tuple[str, str], dict[str, Any]] = {
            ("displacement", "force"): load_json("matnexus", "curve_displacement_force.json"),
            ("time", "force"): load_json("matnexus", "curve_time_force.json"),
        }
        self.dimensions: dict[str, dict[str, Any]] = {SPECIMEN_ID: load_json("matnexus", "dimensions_flexural.json"),
                                                      COMP_SPECIMEN_ID: load_json("matnexus", "dimensions_compression_circle.json")}
        # (1.4) 압축 run·곡선·시험 실효 치수 (MatNexus v1.352 응답 기록)
        self.runs[COMP_RUN_ID] = load_json("matnexus", "run_compression.json")
        self.curves[("displacement", "force", COMP_RUN_ID)] = load_json("matnexus", "curve_compression_displacement_force.json")
        self.curves[("strain", "force", COMP_RUN_ID)] = load_json("matnexus", "curve_compression_strain_force.json")
        self.curves[("time", "force", COMP_RUN_ID)] = load_json("matnexus", "curve_compression_time_force.json")
        self.instrument_dims: dict[str, dict[str, Any]] = {COMP_RUN_ID: load_json("matnexus", "instrument_dimensions_compression.json")}

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append((request.method, path))
        if self.mode == "timeout":
            raise httpx.ReadTimeout("timeout", request=request)
        if self.mode == "5xx":
            return httpx.Response(503, json={"detail": "unavailable"})
        if self.mode == "401":
            return httpx.Response(401, json={"detail": "unauthorized"})
        for prefix, pm in self.path_modes.items():
            if path.startswith(prefix):
                if pm == "timeout":
                    raise httpx.ReadTimeout("timeout", request=request)
                return httpx.Response({"5xx": 503, "404": 404, "403": 403}[pm], json={"detail": pm})
        parts = path.strip("/").split("/")
        if parts[:2] == ["api", "processing"] and len(parts) == 3 and parts[2] in ("results", "inputs"):
            rid = request.url.params.get("test_run_id")
            if rid not in self.runs:
                return httpx.Response(404, json={"detail": "not found"})
            src = self.processing_results if parts[2] == "results" else self.processing_inputs
            return httpx.Response(200, json=src.get(rid, []))
        if parts[:2] == ["api", "materials"] and len(parts) == 3:
            mat = self.materials.get(parts[2])
            return httpx.Response(200, json=mat) if mat else httpx.Response(404, json={"detail": "not found"})
        if parts[:2] == ["api", "test-runs"] and len(parts) == 3:
            run = self.runs.get(parts[2])
            return httpx.Response(200, json=run) if run else httpx.Response(404, json={"detail": "not found"})
        if parts[:2] == ["api", "test-runs"] and len(parts) == 4 and parts[3] == "curve":
            if parts[2] not in self.runs:
                return httpx.Response(404, json={"detail": "not found"})
            key = (request.url.params.get("x"), request.url.params.get("y"))
            body = self.curves.get(key + (parts[2],)) or self.curves.get(key)
            return httpx.Response(200, json=body) if body else httpx.Response(422, json={"detail": "unknown channel"})
        if parts[:2] == ["api", "test-runs"] and len(parts) == 4 and parts[3] == "instrument-dimensions":
            body = self.instrument_dims.get(parts[2])
            return httpx.Response(200, json=body) if body else httpx.Response(404, json={"detail": "not found"})
        if parts[:2] == ["api", "specimens"] and len(parts) == 4 and parts[3] == "dimensions":
            body = self.dimensions.get(parts[2])
            return httpx.Response(200, json=body) if body else httpx.Response(404, json={"detail": "not found"})
        return httpx.Response(404, json={"detail": "no route"})

    def client(self, config: Config) -> MatNexusClient:
        return MatNexusClient.from_config(config, transport=httpx.MockTransport(self.handler))

    def count(self, prefix: str) -> int:
        """(1.8) 경로가 `prefix` 로 시작하는 호출 수."""
        return sum(1 for _, p in self.calls if p.startswith(prefix))


# ---------------------------------------------------------------------- 엔진 대역
def passing_verification(recipe: Any, services: Any, strict: bool) -> dict[str, Any]:
    return {"status": "passed", "checks": [{"code": "CHK_DEFAULT_RUN", "result": "pass"}], "artifacts": []}


def rejecting_verification(recipe: Any, services: Any, strict: bool) -> dict[str, Any]:
    return {"status": "failed", "checks": [{"code": "CHK_DEFAULT_RUN", "result": "fail", "detail": "합성 실패"}], "artifacts": []}


def fake_result(job_id: str = "") -> dict[str, Any]:
    return {
        "best_J": 0.01,
        "materials": [{"slot": "body", "card_blocks": {"elastic": {"youngs_modulus": 7.0e10, "poisson_ratio": 0.3, "density": 2700.0}}}],
        "warnings": [],
    }


def fake_run_calibration(spec: Any, services: Any) -> dict[str, Any]:
    """평가 3건과 artifact 1건을 남기고 성공한다."""
    services.progress("preprocess")
    services.progress("elastic", stage_iter=0, max_evaluations=spec.budget["max_evaluations"])
    for i in range(3):
        services.record_eval({"eval_index": i, "stage": "elastic" if i < 2 else "plastic", "theta": {"body.E": 7.0e10 + i},
                              "J": 1.0 / (i + 1), "status": "ok", "wall_time_s": 0.1, "is_best": True})
    out = services.workdir("artifacts") / "history.csv"
    out.write_text("eval_index,J\n0,1.0\n1,0.5\n2,0.33\n", encoding="utf-8", newline="\n")
    services.add_artifact(out, "history")
    return fake_result()


# ---------------------------------------------------------------------- (1.8) 압축 μ 해석 대역
@dataclass
class FakeFrictionResolution:
    """`testspecs.compression.FrictionResolution` 대역 — validation/hooks.py `ResolveFriction` 규약에서 Backend 가 읽는 속성."""

    status: str  # "passthrough" | "resolved" | "needs_family" | "error"
    friction: dict[str, Any] | None
    issues: tuple[Any, ...] = ()


def fake_resolve_friction(test_friction: Mapping[str, Any] | None, top_friction: Mapping[str, Any] | None = None, *,
                          friction_default: str = "fixed", mu_recommended: Mapping[str, float] | None = None,
                          slot_classes: Any = (), run_families: Any = None, inline_runs: bool = False,
                          aliases: Mapping[str, str] | None = None, test_key: str | None = None,
                          field_path: str | None = None) -> FakeFrictionResolution:
    """**시험 전용 대역** — N-B(Impl-Optim)의 압축 μ 해석 순수 함수(`testspecs.compression.resolve_compression_friction`)가 병합되기
    전까지 Backend 시험이 쓴다(운영 경로에는 없다). testspec.md §13.5 「μ 해석」·api.md §4.6 「압축 μ 해석」 표를 옮긴 것."""
    from matobserver.core import errors as _E
    from matobserver.core.config import normalize_material_label
    from matobserver.core.types import Issue

    eff = dict(test_friction) if test_friction is not None else (
        None if top_friction is None else {k: v for k, v in top_friction.items() if k != "share_with"})
    fr = dict(eff or {})
    mode = "shared" if fr.get("share_with") is not None else str(fr.get("mode", friction_default))
    if mode in ("shared", "identify"):  # 1번: 식별(선택 기능)·공유 — 1.4 규칙 그대로
        return FakeFrictionResolution("passthrough", eff)
    if fr.get("value") is not None:  # 2번: 사용자 입력
        return FakeFrictionResolution("resolved", {"mode": "fixed", "value": float(fr["value"]), "source": "fixed_request",
                                                   "material_class": None, "class_source": None})
    if friction_default == "identify":  # 1.7 재현 설정: 값 없는 fixed 는 해석하지 않는다(레시피 fric)
        return FakeFrictionResolution("passthrough", eff)
    ctx_tk = {"test_key": test_key} if test_key is not None else {}

    def error(reason: str, **extra: Any) -> FakeFrictionResolution:
        iss = Issue(_E.FRICTION_VALUE_REQUIRED, f"압축 시험 {test_key}의 마찰계수 μ를 정할 수 없습니다 — tests[].friction.value 또는 "
                    "materials.slots[].material_class 를 입력하세요", "error", field_path, {**ctx_tk, "reason": reason, **extra})
        return FakeFrictionResolution("error", eff, (iss,))

    given = {c for c in slot_classes if c is not None}
    family = None
    if len(given) > 1:
        return error("class_conflict")
    if given:
        cls, cls_src = next(iter(given)), "request"
    elif inline_runs:
        return error("inline_runs")
    elif run_families is None:
        return FakeFrictionResolution("needs_family", eff)
    else:
        labels = list(run_families)
        table = {normalize_material_label(k): v for k, v in (aliases or {}).items()}
        if not labels or any(lb is None or not str(lb).strip() for lb in labels):
            return error("no_material_class")
        derived = [table.get(normalize_material_label(str(lb))) for lb in labels]
        if None in derived:
            return error("unmapped_family", family=labels[derived.index(None)])
        if len(set(derived)) > 1:
            return error("class_conflict")
        cls, cls_src, family = derived[0], "matnexus_family", labels[0]
    mu = float((mu_recommended or {})[cls])
    warn = Issue(_E.FRICTION_RECOMMENDED_USED, f"압축 시험 {test_key}의 μ 가 요청에 없어 {cls} 권장값 {mu:g} 를 씁니다.", "warning",
                 field_path, {**ctx_tk, "mu": mu, "material_class": cls, "class_source": cls_src, "family": family})
    return FakeFrictionResolution("resolved", {"mode": "fixed", "value": mu, "source": f"recommended_{cls}", "material_class": cls,
                                               "class_source": cls_src}, (warn,))


def default_resolve_friction() -> Callable[..., Any]:
    """N-B 의 실제 함수가 있으면 그것, 없으면 대역(병합 전)."""
    return EngineHooks.discover().resolve_friction or fake_resolve_friction


_DEFAULT = object()


def make_hooks(run: Callable[..., Any] | None = fake_run_calibration, preflight: Callable[..., Any] | None = None,
               verify: Callable[..., Any] | None = passing_verification, resolve_friction: Any = _DEFAULT) -> EngineHooks:
    rf = default_resolve_friction() if resolve_friction is _DEFAULT else resolve_friction
    return EngineHooks(run_calibration=run, preflight=preflight, verify_recipe=verify, resolve_friction=rf)


# ---------------------------------------------------------------------- 레시피 번들
def folder_zip(folder: Path, mutate: Callable[[dict[str, bytes]], None] | None = None) -> bytes:
    files = {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}
    if mutate:
        mutate(files)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(files):
            zf.writestr(name, files[name])
    return buf.getvalue()


def recipe_zip(*, version: int | None = None, recipe_id: str | None = None, edit_manifest: Callable[[str], str] | None = None,
               extra: Mapping[str, bytes] | None = None, drop: tuple[str, ...] = ()) -> bytes:
    def mutate(files: dict[str, bytes]) -> None:
        text = files["manifest.yaml"].decode()
        if version is not None or recipe_id is not None or edit_manifest is not None:
            text = text.replace("\r\n", "\n")  # 체크아웃이 CRLF 여도 줄 단위 치환이 맞도록 (해시는 어차피 바뀌는 시험들)
        if version is not None:
            text = text.replace("version: 1\n", f"version: {version}\n", 1)
        if recipe_id is not None:
            text = text.replace("recipe_id: bending3p-param", f"recipe_id: {recipe_id}", 1)
        if edit_manifest is not None:
            text = edit_manifest(text)
        files["manifest.yaml"] = text.encode()
        for d in drop:
            files.pop(d, None)
        for k, v in (extra or {}).items():
            files[k] = v

    return folder_zip(RECIPE_DIR, mutate)


STP_RECIPE_REF = "bending3p-stp@1"


def _stp_manifest(text: str) -> str:
    """(1.4) stp 를 허용하는 레시피는 symmetry none (recipe.md §4.3, RECIPE_STP_SYMMETRY_INVALID)."""
    text = text.replace("symmetry: {type: quarter, planes: [x0, y0], force_scale: 4.0}", "symmetry: {type: none, planes: [], force_scale: 1.0}", 1)
    return text.replace("geometry_kinds: [box, layered_box]", "geometry_kinds: [box, layered_box, stp]", 1)


def stp_recipe_zip() -> bytes:
    """STP 지오메트리를 쓰는 요청용 레시피 bending3p-stp@1 (대칭 없음)."""
    return recipe_zip(recipe_id="bending3p-stp", edit_manifest=_stp_manifest)


# ---------------------------------------------------------------------- 가짜 플러그인 (레지스트리 확장용)
from matobserver.materials.mat001 import Mat001  # noqa: E402
from matobserver.solvers.surrogate.adapter import SurrogateBeamAdapter  # noqa: E402
from matobserver.testspecs.bending import BendingTestSpec  # noqa: E402
import dataclasses  # noqa: E402


class ImplicitOnlySolver(SurrogateBeamAdapter):
    """implicit 만, 덮어쓰기 미지원인 솔버 대역 (SOLVER_ANALYSIS_UNSUPPORTED·EXPLICIT_CHECK_UNAVAILABLE 시험용)."""

    name = "implicit_only"

    def capabilities(self):
        return dataclasses.replace(super().capabilities(), analysis_modes=frozenset({"implicit"}), supports_overrides=False)


class LsdynaOnlyMat(Mat001):
    """lsdyna 만 지원하는 재료 모델 대역 (MATERIAL_SOLVER_INCOMPATIBLE 시험용)."""

    name = "lsdyna_only_mat"

    def capabilities(self):
        return dataclasses.replace(super().capabilities(), solvers=frozenset({"lsdyna"}))


class AnySolverMat001(Mat001):
    """축대칭 대역 솔버를 포함해 모든 대역 솔버를 지원하는 재료 모델 대역 (압축 검증 시험용)."""

    name = "mat001_any"

    def capabilities(self):
        return dataclasses.replace(super().capabilities(), solvers=frozenset({"surrogate_beam", "lsdyna", "axisym_solver"}))


class FamilyMat001(Mat001):
    """비-J2 재료군을 선언하는 재료 모델 대역 (MATERIAL_FAMILY_UNSUPPORTED 시험용)."""

    name = "family_mat"

    def capabilities(self):
        return dataclasses.replace(super().capabilities(), family="hyperelastic")


class AxisymSolver(SurrogateBeamAdapter):
    """축대칭(`axisym`)까지 지원하는 솔버 대역. 기본 `surrogate_beam` 은 3D 만 지원한다."""

    name = "axisym_solver"

    def capabilities(self):
        return dataclasses.replace(super().capabilities(), model_dimensions=frozenset({"3d", "axisym"}))


class FakeCompressionSpec(BendingTestSpec):
    """압축 TestSpec 대역(Backend 검증 시험용; 실제 TestSpec 은 Impl-Optim 소유). MatNexus `compression` 을 맡고, 허용 형상·필수 채널·치수·
    μ 변수(`param_space`)·`resolve_geometry_kind` 만 계약대로 흉내 낸다. `validate` 는 아무것도 보고하지 않는다."""

    name = "compression"
    matnexus_test_type_keys = ("compression",)
    load_mode = "uniaxial_compression"

    def allowed_geometries(self):
        return ("cylinder", "frustum", "box", "layered_box", "stp")

    def required_channels(self):
        return (("force",), ("displacement", "strain"))

    def required_dimensions(self):
        return ("height",)

    def validate(self, test_input, runs, manifest):
        return []

    def param_space(self, test_input, manifest):
        from matobserver.core.types import ParamSpace, ParamSpec

        fr = test_input.get("friction") or {"mode": "identify"}
        if fr.get("share_with") is None and fr.get("mode", "identify") == "identify":
            return ParamSpace(params=(ParamSpec("mu", "1", 0.0, 0.5, 0.1, "linear", "plastic"),))
        return ParamSpace(params=())

    def param_targets(self):
        return {"mu": "recipe:fric"}

    def resolve_geometry_kind(self, geometry_input, runs):
        kind = geometry_input.get("kind", "auto")
        if kind != "auto":
            return kind
        cs = {(r.specimen_meta or {}).get("cross_section") for r in runs} - {None}
        if len(cs) == 1:
            return {"circle": "cylinder", "rectangle": "box"}.get(next(iter(cs)), "auto")
        return "auto"


class FakeAxisymMesher:
    """cylinder·frustum 메셔 대역 (실제는 Impl-Mesh 소유). 검증만 한다."""

    role = "specimen"
    version = "1.0.0"
    name = "cylinder"

    def __init__(self, options=None) -> None:
        self.options = dict(options or {})

    def validate(self, spec):
        return []

    def mesh(self, spec, options, out_dir):  # pragma: no cover - 검증 단계에서는 부르지 않는다
        raise NotImplementedError


class FakeFrustumMesher(FakeAxisymMesher):
    name = "frustum"


_REPLACED_BY_FAKES = {("test_spec", "compression"), ("geometry_mesher", "cylinder"), ("geometry_mesher", "frustum")}

EXTRA_PLUGINS_YAML = """\
schema_version: "1.0"
plugins:
  - {type: solver, name: implicit_only, class: "be_support:ImplicitOnlySolver", version: "1.0.0", enabled: true}
  - {type: solver, name: axisym_solver, class: "be_support:AxisymSolver", version: "1.0.0", enabled: true}
  - {type: material_model, name: lsdyna_only_mat, class: "be_support:LsdynaOnlyMat", version: "1.0.0", enabled: true}
  - {type: material_model, name: mat001_any, class: "be_support:AnySolverMat001", version: "1.0.0", enabled: true}
  - {type: material_model, name: family_mat, class: "be_support:FamilyMat001", version: "1.0.0", enabled: true}
  - {type: test_spec, name: compression, class: "be_support:FakeCompressionSpec", version: "1.0.0", enabled: true}
  - {type: geometry_mesher, name: cylinder, class: "be_support:FakeAxisymMesher", version: "1.0.0", enabled: true}
  - {type: geometry_mesher, name: frustum, class: "be_support:FakeFrustumMesher", version: "1.0.0", enabled: true}
"""


def base_plugins_dir(root: Path) -> Path:
    """`config/plugins.d` 의 복사본에서 대역이 대신할 항목(압축 TestSpec·축대칭 메셔)을 뺀다.

    다른 소유자가 같은 이름의 실제 플러그인을 등록해도(레지스트리는 중복을 거부한다) 이 시험은 대역으로만 돈다."""
    import yaml

    d = root / "base_plugins.d"
    d.mkdir(parents=True, exist_ok=True)
    for f in sorted(PLUGINS_DIR.glob("*.yaml")):
        doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        doc["plugins"] = [e for e in doc.get("plugins") or [] if (e.get("type"), e.get("name")) not in _REPLACED_BY_FAKES]
        (d / f.name).write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return d


def extra_plugins_dir(root: Path) -> Path:
    d = root / "extra_plugins.d"
    d.mkdir(parents=True, exist_ok=True)
    (d / "extra.yaml").write_text(EXTRA_PLUGINS_YAML, encoding="utf-8")
    return d


def compression_manifest(m: dict[str, Any], *, axisym: bool = True, symmetry: str | None = None) -> dict[str, Any]:
    """굽힘 레시피 매니페스트를 압축 레시피 모양으로 바꾼다(검증 단계 시험용; 정적 검사를 거치지 않는다)."""
    m = copy.deepcopy(m)
    m["test_type"] = "compression"
    if axisym:
        m["symmetry"] = {"type": "axisym", "planes": [], "force_scale": 1.0}
        m["specimen"]["geometry_kinds"] = ["cylinder", "frustum"]
        m["specimen"]["element"]["topology"] = "quad4_axisym"
        for sl in m["material_slots"]:
            sl["section"] = {"keyword": "SECTION_SHELL", "elform": 15}
    else:
        m["symmetry"] = {"type": symmetry or "eighth", "planes": [], "force_scale": 1.0}
        m["specimen"]["geometry_kinds"] = ["box", "layered_box"]
    return m


def patch_recipe_manifest(env: "Env", recipe_ref: str, mutate: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
    """레시피 저장소 조회를 가로채 `recipe_ref` 의 매니페스트를 `mutate` 로 바꿔 돌려준다 (레시피 내용·해시는 그대로)."""
    repo = env.ctx.recipes
    orig = repo.get_best
    rid, _, ver = recipe_ref.partition("@")

    def get_best(recipe_id: str, version: int):
        row = orig(recipe_id, version)
        if row is not None and recipe_id == rid and version == int(ver):
            row = dict(row)
            row["manifest"] = mutate(row["manifest"])
        return row

    repo.get_best = get_best  # type: ignore[method-assign]


# ---------------------------------------------------------------------- 환경
@dataclass
class Env:
    root: Path
    config: Config
    registry: Registry
    mn: FakeMatNexus
    hooks: EngineHooks
    app: Any
    client: TestClient
    svc: dict[str, str] = field(default_factory=lambda: {"Authorization": f"Bearer {SVC_TOKEN}"})
    admin: dict[str, str] = field(default_factory=lambda: {"Authorization": f"Bearer {ADMIN_TOKEN}"})

    @property
    def ctx(self) -> Any:
        return self.app.state.ctx

    def worker(self, hooks: EngineHooks | None = None) -> Worker:
        c = self.ctx
        return Worker(config=self.config, registry=self.registry, store=c.store, recipes=c.recipes, artifacts=c.artifacts,
                      hooks=hooks or self.hooks, clock=c.clock)

    # --- 레시피
    def add_recipe(self, data: bytes | None = None, *, strict: bool = False, headers: Mapping[str, str] | None = None) -> httpx.Response:
        data = data if data is not None else recipe_zip()
        return self.client.post("/v1/admin/recipes", files={"bundle": ("recipe.zip", data, "application/zip")},
                                data={"strict": "true" if strict else "false"}, headers=dict(headers or self.admin))

    def activate_recipe(self, data: bytes | None = None) -> str:
        """등록 -> 워커가 (대역) 검증 -> active. recipe_ref 를 돌려준다."""
        r = self.add_recipe(data)
        assert r.status_code in (200, 202), r.text
        while self.worker().run_once():
            pass
        return r.json()["recipe_ref"]

    # --- 잡
    def post_job(self, body: Mapping[str, Any], headers: Mapping[str, str] | None = None, **kw: Any) -> httpx.Response:
        h = dict(self.svc)
        h.update(headers or {})
        return self.client.post("/v1/calibrations", json=body, headers=h, **kw)

    def get(self, path: str, **kw: Any) -> httpx.Response:
        return self.client.get(path, headers=self.svc, **kw)


def calibration_body(**over: Any) -> dict[str, Any]:
    """검증을 통과하는 단일 시험 약식 요청 (inline run, 모드 A, mat024 계수형)."""
    body: dict[str, Any] = {
        "schema_version": "1.0",
        "name": "시험 잡",
        "test_type": "bending",
        "recipe": RECIPE_REF,
        "geometry": {"kind": "box"},
        "inline_runs": [inline_run()],
        "materials": {"mode": "A", "slots": [{
            "slot": "body", "role": "identify", "material_model": "mat024",
            "reference": {"elastic": {"poisson_ratio": 0.33, "density": 2700.0}},
        }]},
        "budget": {"max_evaluations": 20},
    }
    body.update(over)
    return body


def mn_body(**over: Any) -> dict[str, Any]:
    """MatNexus run ID 로 가져오는 요청."""
    b = calibration_body(test_run_ids=[RUN_ID])
    b.pop("inline_runs")
    b.update(over)
    return b


def build_env(tmp_path: Path, *, hooks: EngineHooks | None = None, config_over: Mapping[str, Any] | None = None,
              mn: FakeMatNexus | None = None, clock: Any = None, extra_plugins: bool = False) -> Env:
    over = dict(config_over or {})
    if extra_plugins:
        over["registry.paths"] = [str(base_plugins_dir(tmp_path)), str(extra_plugins_dir(tmp_path))]
    config = make_config(tmp_path, **over)
    registry = Registry.from_config(config)
    mn = mn or FakeMatNexus()
    hooks = hooks if hooks is not None else make_hooks()
    kw: dict[str, Any] = {}
    if clock is not None:
        kw["clock"] = clock
    app = create_app(config, registry, matnexus=mn.client(config), hooks=hooks, discover_hooks=False, **kw)
    return Env(root=tmp_path, config=config, registry=registry, mn=mn, hooks=hooks, app=app, client=TestClient(app))


@pytest.fixture
def env(tmp_path: Path):
    e = build_env(tmp_path)
    yield e
    e.client.close()
    store = tmp_path / "data" / "recipes"
    if store.exists():
        unlock_tree(store)


# ---------------------------------------------------------------------- (1.4) 압축 요청·환경
#: (1.8) 1.4–1.7 압축 시험(μ 생략 = 식별, 값 없는 fixed = 레시피 fric)을 그 규칙 그대로 검증하는 환경 설정 — 1.7 재현 키 10번
#: (deploy.md §3.6). 1.8 기본(μ 입력·권장값·FRICTION_VALUE_REQUIRED)은 tests/api/test_b45_friction_default.py.
FRICTION_17: dict[str, Any] = {"testspec.compression.friction_default": "identify"}
SLOT_ANY = {"slot": "body", "role": "identify", "material_model": "mat001_any",
            "reference": {"elastic": {"poisson_ratio": 0.3, "density": 7800.0}}}


def mats(*slots: Mapping[str, Any], mode: str = "A") -> dict[str, Any]:
    return {"mode": mode, "slots": list(slots)}


def cmp_post(e: "Env", **over: Any) -> httpx.Response:
    """압축 cylinder 요청 (축대칭 레시피·축대칭 솔버 대역; 레시피 매니페스트는 `ecmp` 픽스처가 압축 모양으로 바꿔 둔다)."""
    b = calibration_body(test_type="compression", geometry={"kind": "cylinder", "height": 0.018, "diameter": 0.012},
                         inline_runs=[compression_inline_run()], solver="axisym_solver", materials=mats(SLOT_ANY))
    b.update(over)
    return e.post_job(b)


@pytest.fixture
def ecmp(tmp_path: Path):
    """압축(축대칭) 레시피로 바꿔 끼운 환경: 대역 TestSpec·메셔·솔버 포함. (1.8) 압축 μ 는 1.7 규칙(FRICTION_17)."""
    e = build_env(tmp_path, extra_plugins=True, config_over=FRICTION_17)
    e.activate_recipe()
    patch_recipe_manifest(e, RECIPE_REF, compression_manifest)
    yield e
    e.client.close()
    store = tmp_path / "data" / "recipes"
    if store.exists():
        unlock_tree(store)


@pytest.fixture
def active_env(env: Env):
    """레시피 bending3p-param@1 이 active 인 환경."""
    env.activate_recipe()
    return env


@pytest.fixture
def make_env(tmp_path: Path):
    made: list[Env] = []

    def _make(**kw: Any) -> Env:
        e = build_env(tmp_path, **kw)
        made.append(e)
        return e

    yield _make
    for e in made:
        e.client.close()
    store = tmp_path / "data" / "recipes"
    if store.exists():
        unlock_tree(store)


def error_codes(resp: httpx.Response) -> list[str]:
    """400 응답의 details[].code 목록."""
    return [d["code"] for d in resp.json()["error"]["details"]]


def deep(obj: Any) -> Any:
    return copy.deepcopy(obj)


__all__ = [n for n in dir() if not n.startswith("_")]
