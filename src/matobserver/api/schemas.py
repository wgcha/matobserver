"""요청·응답 스키마 (api.md §3–§8). 요청은 엄격(`extra="forbid"`), 응답에 모르는 필드는 클라이언트가 무시한다.

수치는 모두 SI. 요청 모델의 숫자는 JSON 숫자만 받는다(문자열 숫자 거부, bool 거부).
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, field_validator, model_validator

from .. import CONTRACT_SCHEMA_VERSION

SCHEMA_VERSION = CONTRACT_SCHEMA_VERSION
SCHEMA_MAJOR, SCHEMA_MINOR = (int(_p) for _p in SCHEMA_VERSION.split("."))

Number = Annotated[float, Field(strict=True)]  # int 허용(JSON 정수), 문자열·bool 거부

TEST_KEY_RE = r"^[a-z0-9_]{1,16}$"
SLOT_RE = r"^[a-z][a-z0-9_]{0,15}$"
RECIPE_REF_RE = r"^[a-z0-9][a-z0-9-]{2,63}@[1-9][0-9]*$"
RUN_KEY_RE = r"^[A-Za-z0-9_.-]{1,64}$"
UUID_RE = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"


class _Req(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------- 요청: 시험
class InlineChannel(_Req):
    unit: StrictStr
    values: list[Number]


class InlineRun(_Req):
    run_key: StrictStr = Field(pattern=RUN_KEY_RE)
    test_type_key: StrictStr
    channels: dict[StrictStr, InlineChannel]
    specimen_dimensions: dict[StrictStr, Number] | None = None
    conditions: dict[StrictStr, Any] | None = None
    instrument: StrictStr | None = None
    specimen_ref: StrictStr | None = None
    scalars: dict[StrictStr, Number] | None = None  # (1.4) run 스칼라 측정값(SI), 예: barrel_diameter
    specimen_meta: "SpecimenMeta | None" = None  # (1.4) MatNexus 어휘 시편·곡선 메타
    curve_source: Literal["original", "downsampled"] | None = None  # (1.7) 곡선 표본 원천 표기(생략 = 모름), api.md §4.5


class SpecimenMeta(_Req):
    cross_section: StrictStr | None = None  # circle | rectangle | … (MatNexus 어휘, 열린 값)
    curve_origin: Literal["measured", "digitized", "deck_restored", "synthetic"] | None = None


class Layer(_Req):
    slot: StrictStr = Field(pattern=SLOT_RE)
    thickness: Number


class Placement(_Req):
    mode: Literal["auto", "explicit"] = "auto"
    translate: Annotated[list[Number], Field(min_length=3, max_length=3)] | None = None
    rotate_deg: Annotated[list[Number], Field(min_length=3, max_length=3)] | None = None


class BodySlot(_Req):
    body: StrictInt | StrictStr
    slot: StrictStr = Field(pattern=SLOT_RE)


class GeometryInput(_Req):
    kind: StrictStr
    dimensions: dict[StrictStr, Number] | None = None
    layers: list[Layer] | None = None
    stack_axis: Literal["z", "y"] | None = None
    file_id: StrictStr | None = None
    placement: Placement | None = None
    body_slots: list[BodySlot] | None = None
    diameter: Number | None = None  # (1.4) cylinder
    top_diameter: Number | None = None
    bottom_diameter: Number | None = None
    height: Number | None = None


class UserWindow(_Req):
    x_min: Number
    x_max: Number


class Extensometer(_Req):
    gauge_length: Number


class ComplianceInput(_Req):
    mode: Literal["recipe", "identify"]
    lower: Number | None = None
    upper: Number | None = None
    initial: Number | None = None


class RegionWeights(_Req):
    elastic: Number = Field(ge=0)
    plastic: Number = Field(ge=0)


class FrictionInput(_Req):
    """(1.4) `share_with` 이면 mode·값 필드는 쓰지 않는다(위반은 검증 단계의 400 FRICTION_SHARE_INVALID)."""

    mode: Literal["fixed", "identify"] | None = None
    value: Number | None = Field(default=None, ge=0)
    lower: Number | None = None
    upper: Number | None = None
    initial: Number | None = None
    share_with: StrictStr | None = Field(default=None, pattern=TEST_KEY_RE)

    @model_validator(mode="after")
    def _mode_required(self) -> "FrictionInput":
        if self.mode is None and self.share_with is None:
            raise ValueError("mode 가 필요합니다 (share_with 를 쓰지 않는 경우).")
        return self


class TestInput(_Req):
    __test__ = False  # pytest 수집 방지

    test_key: StrictStr | None = Field(default=None, pattern=TEST_KEY_RE)
    test_type: StrictStr
    recipe: StrictStr = Field(pattern=RECIPE_REF_RE)
    geometry: GeometryInput
    test_run_ids: list[StrictStr] | None = None
    inline_runs: list[InlineRun] | None = None
    displacement_channel: Literal["auto", "displacement", "deflection", "strain"] = "auto"
    recipe_params: dict[StrictStr, Number] | None = None
    user_window: UserWindow | None = None
    weight: Number = Field(default=1.0, gt=0)
    friction: FrictionInput | None = None  # (1.4) 시험별 마찰(최상위보다 우선)
    run_scalars: dict[StrictStr, dict[StrictStr, Number]] | None = None  # (1.4) {run_id: {key: SI 값}}
    extensometer: Extensometer | None = None  # (1.4) 압축 strain 채널의 신율계
    compliance: ComplianceInput | None = None  # (1.4)
    region_weights: RegionWeights | None = None  # (1.4)
    source_fetch: Literal["auto", "require", "off"] | None = None  # (1.7) MatNexus 원본 /source 조회(api.md §4.5.2), 생략 = 설정

    @field_validator("region_weights")
    @classmethod
    def _region_weights_not_both_zero(cls, rw: "RegionWeights | None") -> "RegionWeights | None":
        if rw is not None and rw.elastic == 0 and rw.plastic == 0:
            raise ValueError("region_weights 의 elastic 과 plastic 이 모두 0 일 수 없습니다.")
        return rw


#: 단일 시험 약식으로 최상위에 둘 수 있는 TestInput 필드 (test_key 제외: 약식은 자동 t1)
SHORTHAND_FIELDS = ("test_type", "recipe", "geometry", "test_run_ids", "inline_runs", "displacement_channel",
                    "recipe_params", "user_window", "weight", "run_scalars", "extensometer", "compliance", "region_weights",
                    "source_fetch")


# ---------------------------------------------------------------------- 요청: 재료
class ElasticIn(_Req):
    youngs_modulus: Number | None = None
    poisson_ratio: Number | None = None
    density: Number | None = None


class TableRowIn(_Req):
    plastic_strain: Number
    true_stress: Number


class CardBlocksIn(_Req):
    elastic: ElasticIn | None = None
    table: list[TableRowIn] | None = None
    rate_table: dict[StrictStr, Any] | None = None


class ParamOverride(_Req):
    lower: Number | None = None
    upper: Number | None = None
    initial: Number | None = None
    fixed_value: Number | None = None


class SlotInput(_Req):
    slot: StrictStr = Field(pattern=SLOT_RE)
    role: Literal["identify", "fixed"]
    material_model: StrictStr
    options: dict[StrictStr, Any] | None = None
    reference: CardBlocksIn | None = None
    params: dict[StrictStr, ParamOverride] | None = None
    member_position: StrictInt | None = Field(default=None, ge=0)
    # (1.8) 재료 종류(확장 가능 enum, api.md §4.3) — 압축 μ 를 요청에 주지 않았을 때 권장값을 고르는 데만 쓴다(§4.6 「압축 μ 해석」)
    material_class: Literal["polymer", "metal", "elastomer"] | None = None


class MaterialsInput(_Req):
    mode: Literal["A", "B"]
    slots: list[SlotInput]


# ---------------------------------------------------------------------- 요청: 부가
class NamedOptions(_Req):
    name: StrictStr
    options: dict[StrictStr, Any] | None = None


PluginRef = Union[StrictStr, NamedOptions]


class BudgetInput(_Req):
    max_evaluations: StrictInt | None = Field(default=None, ge=1)
    max_wall_time_s: Number | None = Field(default=None, gt=0)
    run_timeout_s: Number | None = Field(default=None, gt=0)


class Hourglass(_Req):
    ihq: StrictInt | None = None
    qm: Number | None = None


class SectionOverride(_Req):
    elform: StrictInt | None = None
    hourglass: Hourglass | None = None


class ExplicitSection(SectionOverride):
    slots: dict[StrictStr, SectionOverride] | None = None


class ExplicitCheckInput(_Req):
    enabled: StrictBool
    tests: list[StrictStr] | None = None
    section: ExplicitSection | None = None
    loading_velocity: Number | None = Field(default=None, gt=0)
    max_ke_ratio: Number | None = None


class MaterialRef(_Req):
    matnexus_material_id: StrictStr = Field(pattern=UUID_RE)


#: (1.8) 탄성 직접 산정 창 규칙 (testspec.md §8.9.6, api.md §4.6.2). `user` 는 요청 전용
ELASTIC_WINDOWS = ("max_slope_band", "prop_limit", "iso_chord", "stress_band", "user")
#: (1.8) `elastic.user_window` 축 (키 하나만 — 0개·2개 이상은 검증 ① 의 400 ELASTIC_WINDOW_INVALID `axis`)
ELASTIC_USER_AXES = ("strain", "stress", "displacement")


class ElasticUserWindow(_Req):
    """(1.8) `{strain|stress|displacement: [lo, hi]}` — 단위 1·Pa·m(원점 이동 뒤 x'). 키 개수·범위(0 ≤ lo < hi, 유한)는
    스키마가 아니라 검증 ① 이 `ELASTIC_WINDOW_INVALID`(`axis`·`range`)로 본다(api.md §7.4). 정의 밖 키·두 수가 아닌 값은 SCHEMA_INVALID."""

    strain: Annotated[list[Number], Field(min_length=2, max_length=2)] | None = None
    stress: Annotated[list[Number], Field(min_length=2, max_length=2)] | None = None
    displacement: Annotated[list[Number], Field(min_length=2, max_length=2)] | None = None


class ElasticRequest(_Req):
    """(1.8) api.md §4.6.2 — 탄성 E 를 정하는 방법·창·출처. 모든 필드 선택(생략 = 설정 기본)."""

    method: Literal["direct", "femu"] | None = None
    window: Literal["max_slope_band", "prop_limit", "iso_chord", "stress_band", "user"] | None = None
    user_window: ElasticUserWindow | None = None
    source: Literal["computed", "matnexus_adopted"] | None = None


class CalibrationRequest(_Req):
    schema_version: StrictStr
    name: StrictStr | None = Field(default=None, max_length=200)
    material_ref: MaterialRef | None = None
    tests: list[TestInput]
    materials: MaterialsInput
    plasticity_mode: Literal["coeff", "table"] | None = None
    optimizer: PluginRef | None = None
    elastic_optimizer: PluginRef | None = None
    solver: PluginRef | None = None
    friction: FrictionInput | None = None
    budget: BudgetInput | None = None
    seed: StrictInt | None = Field(default=None, ge=0)
    explicit_check: ExplicitCheckInput | None = None
    elastic: ElasticRequest | None = None  # (1.8) api.md §4.6.2


class RetireRequest(_Req):
    schema_version: StrictStr | None = None
    reason: StrictStr = Field(min_length=1, max_length=500)


# ---------------------------------------------------------------------- 응답 (문서화·계약 테스트용 형태)
class Warning_(BaseModel):
    code: str
    message: str
    test_key: str | None = None


class ArtifactRef(BaseModel):
    """result.md §6 (문서화·계약 시험용 형태). (1.8) `modulus_kind`: 종류별 카드가 여럿인 잡의 `card_lsdyna`·`card_blocks_json`
    에 그 카드의 모듈러스 종류, 그 밖 null."""

    artifact_id: str
    kind: str
    media_type: str
    filename: str
    bytes: int
    sha256: str
    slot: str | None = None
    test_key: str | None = None
    modulus_kind: str | None = None
    created_at: str


class JobCreated(BaseModel):
    schema_version: str = SCHEMA_VERSION
    job_id: str
    status: str
    created_at: str
    warnings: list[dict[str, Any]] = []


class FileOut(BaseModel):
    schema_version: str = SCHEMA_VERSION
    file_id: str
    purpose: str
    filename: str
    bytes: int
    sha256: str
    created_at: str
