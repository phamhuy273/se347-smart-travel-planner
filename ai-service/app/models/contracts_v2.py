"""Request and response contracts for /api/v2 (docs/architecture/api-contract-v1.md)."""

import re
from datetime import date, datetime
from datetime import date as Date
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)

from app.models.contracts import ApiModel, Interest, PlaceText, TimeText

StrictInt = Annotated[int, Field(strict=True)]
NonNegativeInt = Annotated[int, Field(strict=True, ge=0)]
Coordinates = tuple[float, float]
IntercityMode = Literal["suggest", "car", "motorbike", "coach", "train", "flight", "walk", "other"]
LocalMode = Literal["suggest", "car", "motorbike", "walk", "other"]
ConcreteMode = Literal["car", "motorbike", "coach", "train", "flight", "walk", "other"]
RouteSupport = Literal["supported", "unavailable", "not_applicable"]
Capability = Literal["supported", "road_reference_only", "unavailable"]
DataMode = Literal["live", "fixture"]
PublicText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


def _reject_contact_details(text: str, field: str) -> str:
    if "@" in text or re.search(r"\d{7,}", text):
        raise ValueError(f"{field} must not contain contact details")
    return text


_PHONE_NUMBER = re.compile(r"(?<!\d)\+?\d(?:[\s().-]*\d){8,}(?!\d)")
_STREET_ADDRESS = re.compile(
    r"(?:^|,\s*)(?:(?:số|so)\s+)?\d+[a-z]?(?:[/\-]\d+[a-z]?)*\s+(?=[^\W\d_])",
    re.IGNORECASE,
)


def _validate_public_place(value: str) -> str:
    _reject_contact_details(value, "place")
    if _PHONE_NUMBER.search(value) or _STREET_ADDRESS.search(value):
        raise ValueError("use a public place name without a private address or contact details")
    return value


PublicPlaceText = Annotated[PlaceText, AfterValidator(_validate_public_place)]


# ---------- Request ----------


class PlaceQueryV2(ApiModel):
    query: PublicPlaceText
    province: PublicPlaceText | None = None


class IntercityPreference(ApiModel):
    preference: IntercityMode
    label: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40)] | None
    ) = None

    @model_validator(mode="after")
    def validate_label(self):
        if self.preference == "other" and self.label is None:
            raise ValueError("label is required when preference is other")
        if self.preference != "other" and self.label is not None:
            raise ValueError("label is only accepted for other")
        if self.label:
            _reject_contact_details(self.label, "label")
        return self


class LocalPreference(IntercityPreference):
    preference: LocalMode


class TransportInputV2(ApiModel):
    intercity: IntercityPreference
    local: LocalPreference


class TripConstraintsV2(ApiModel):
    day_start: TimeText = "07:00"
    day_end: TimeText = "21:00"
    max_daily_travel_minutes: Annotated[int, Field(strict=True, ge=30, le=720)] = 240
    transfer_buffer_minutes: Annotated[int, Field(strict=True, ge=0, le=60)] = 15
    min_break_minutes_per_day: Annotated[int, Field(strict=True, ge=0, le=180)] = 60

    @model_validator(mode="after")
    def validate_day_window(self):
        if self.day_start >= self.day_end:
            raise ValueError("constraints.day_start must be before day_end")
        return self


class CostPreferences(ApiModel):
    room_people: Annotated[int, Field(strict=True, ge=1, le=4)] = 2
    meals_per_person_per_day: Annotated[int, Field(strict=True, ge=1, le=3)] = 3


class MoneyRange(ApiModel):
    lower: NonNegativeInt
    upper: NonNegativeInt

    @model_validator(mode="after")
    def validate_order(self):
        if self.lower > self.upper:
            raise ValueError("lower must not exceed upper")
        return self


class MinuteRange(MoneyRange):
    pass


class UserPrice(ApiModel):
    range_vnd: MoneyRange
    assumption: PublicText

    @field_validator("assumption")
    @classmethod
    def validate_assumption(cls, value: str) -> str:
        return _reject_contact_details(value, "assumption")


class PriceAssumptions(ApiModel):
    food_per_person_meal_vnd: UserPrice | None = None
    stay_per_room_night_vnd: UserPrice | None = None


class SavedVisit(ApiModel):
    poi_id: Annotated[str, StringConstraints(min_length=1, max_length=180)]
    visit_minutes: Annotated[int, Field(strict=True, ge=1, le=720)]
    purpose: Literal["visit", "meal", "cafe", "evening"]
    meal_slot: Literal["breakfast", "lunch", "dinner"] | None = None


class ExtraActivity(ApiModel):
    baseline: list[Annotated[list[SavedVisit], Field(min_length=1, max_length=12)]] = Field(
        min_length=1, max_length=5
    )
    day: Annotated[int, Field(strict=True, ge=1, le=5)]
    kind: Literal["visit", "cafe", "evening"]


class PlanRequestV2(ApiModel):
    interpret_with_gemini: bool = Field(default=False, strict=True, exclude=True)
    extra_activity: ExtraActivity | None = Field(default=None, exclude_if=lambda x: x is None)
    preference_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = Field(
        default=None, repr=False, exclude=True
    )

    @field_validator("preference_note")
    @classmethod
    def validate_preference_note(cls, value: str | None) -> str | None:
        if not value:
            return None
        _reject_contact_details(value, "preference_note")
        if _PHONE_NUMBER.search(value) or re.search(
            r"(?:https?://|www\.|\b(?:số nhà|địa chỉ|dia chi|so nha)\s*:?\s*\d)", value, re.IGNORECASE
        ):
            raise ValueError("use public places and travel preferences only")
        return value

    pace: Literal["relaxed", "balanced", "intensive"] = "balanced"
    origin: PlaceQueryV2
    destination: PlaceQueryV2
    trip_type: Literal["round_trip", "one_way"] = "round_trip"
    days: Annotated[int, Field(strict=True, ge=1, le=5)]
    travelers: Annotated[int, Field(strict=True, ge=1, le=10)]
    budget_vnd: Annotated[int, Field(strict=True, gt=0)]
    interests: Annotated[list[Interest], Field(max_length=5)] = Field(default_factory=list)
    transport: TransportInputV2
    constraints: TripConstraintsV2 = Field(default_factory=TripConstraintsV2)
    cost_preferences: CostPreferences = Field(default_factory=CostPreferences)
    price_assumptions: PriceAssumptions | None = None
    start_date: date | None = None

    @field_validator("start_date", mode="before")
    @classmethod
    def validate_start_date(cls, value: object, info: ValidationInfo) -> object:
        if value is None:
            return None
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("start_date must use YYYY-MM-DD")
        start = date.fromisoformat(value)
        days = info.data.get("days")
        if days is not None and days - 1 > (date.max - start).days:
            raise ValueError("start_date and days must fit within the supported calendar")
        return value

    @model_validator(mode="after")
    def validate_interests(self):
        if self.extra_activity and (
            self.extra_activity.day > self.days or len(self.extra_activity.baseline) != self.days
        ):
            raise ValueError("extra activity must fit the requested days")
        if len(self.interests) != len(set(self.interests)):
            raise ValueError("interests must not repeat")
        return self


# ---------- Shared response parts ----------


class SourceRefV2(ApiModel):
    id: str
    provider: str
    kind: Literal["geocoding", "poi", "route", "price", "rag", "policy"]
    url: str | None = None
    retrieved_at: datetime
    source_updated_at: datetime | None = None
    attribution: str
    provenance_mode: Literal["live", "snapshot", "catalog", "user"]


class ResolvedPlaceV2(ApiModel):
    place_id: str
    name: str
    province: str
    country_code: Literal["VN"] = "VN"
    coordinates: Coordinates
    source_ids: list[str]


class SearchResponseV2(ApiModel):
    data_mode: DataMode
    places: list[ResolvedPlaceV2]
    sources: list[SourceRefV2]


class ModeCapability(ApiModel):
    mode: ConcreteMode
    capability: Capability


class ResourceLimits(ApiModel):
    external_http_calls: int = 32
    model_calls: int = 5
    total_tokens: int = 16000
    warm_deadline_seconds: int = 90
    max_concurrent_plans: int = 2


class ProviderStatus(ApiModel):
    """Whether an adapter is wired (key present). "configured" is not a quota guarantee."""

    name: Literal["openrouteservice", "gemini"]
    kinds: list[Literal["geocoding", "poi", "route", "text_model"]]
    status: Literal["configured", "unavailable"]


class CapabilitiesResponse(ApiModel):
    supports_gemini_preferences: bool = False
    supports_extra_activity: bool = False
    supports_pace: bool = False
    supports_preference_note: bool = False
    status: Literal["ok"] = "ok"
    data_mode: DataMode
    checked_at: datetime
    timezone: Literal["Asia/Ho_Chi_Minh"] = "Asia/Ho_Chi_Minh"
    intercity_modes: list[ModeCapability]
    local_modes: list[ModeCapability]
    limits: ResourceLimits = Field(default_factory=ResourceLimits)
    providers: list[ProviderStatus] = Field(default_factory=list)


# ---------- Plan response ----------


class ResolvedLocationsV2(ApiModel):
    origin: ResolvedPlaceV2
    destination: ResolvedPlaceV2
    relation: Literal["same_province", "cross_province"]


class ModeSelection(ApiModel):
    requested_mode: IntercityMode
    selected_mode: ConcreteMode
    route_support: RouteSupport
    reason: str


class TransportSelection(ApiModel):
    intercity: ModeSelection
    local: ModeSelection


class Stop(ApiModel):
    visitor_info: dict | None = Field(default=None, exclude_if=lambda x: x is None)
    purpose: Literal["visit", "meal", "cafe", "evening"] | None = Field(
        default=None, exclude_if=lambda x: x is None
    )
    meal_slot: Literal["breakfast", "lunch", "dinner"] | None = Field(
        default=None, exclude_if=lambda x: x is None
    )
    stop_id: str
    kind: Literal["origin_anchor", "destination_anchor", "stay_area_anchor", "poi", "break"]
    place_id: str | None = None
    poi_id: str | None = None
    location_ref_stop_id: str | None = None
    name: str
    coordinates: Coordinates | None = None
    arrival_time: TimeText | None = None
    departure_time: TimeText | None = None
    visit_minutes: NonNegativeInt
    visit_minutes_range: MinuteRange | None = None
    opening_hours: str | None = None
    source_ids: list[str] = Field(default_factory=list)
    assumption_ids: list[str] = Field(default_factory=list)


class Leg(ApiModel):
    leg_id: str
    from_stop_id: str
    to_stop_id: str
    scope: Literal["intercity", "local"]
    mode: ConcreteMode
    route_support: Literal["supported", "unavailable"]
    route_polyline: str | None = Field(
        default=None, max_length=500_000, exclude_if=lambda path: path is None
    )
    distance_meters: NonNegativeInt | None = None
    duration_minutes_range: MinuteRange | None = None
    buffer_minutes: NonNegativeInt
    departure_time: TimeText | None = None
    arrival_time: TimeText | None = None
    source_ids: list[str] = Field(default_factory=list)
    assumption_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def unavailable_has_no_duration(self):
        if self.route_support == "unavailable" and self.duration_minutes_range is not None:
            raise ValueError("unavailable legs must not carry a duration")
        return self


class ItineraryDayV2(ApiModel):
    available_extras: list[Literal["visit", "cafe", "evening"]] = Field(
        default_factory=list, exclude_if=lambda x: not x
    )
    free_time_reason: str | None = Field(default=None, exclude_if=lambda x: x is None)
    day_number: Annotated[int, Field(strict=True, ge=1, le=5)]
    date: Date | None = None
    stops: list[Stop]
    legs: list[Leg]


class CostItem(ApiModel):
    cost_id: str
    category: Literal["transport", "stay", "food", "activity", "other"]
    basis_refs: list[str] = Field(default_factory=list)
    required: bool = True
    quantity: Annotated[float, Field(ge=0)] | None
    unit: str
    unit_price_range_vnd: MoneyRange | None = None
    amount_range_vnd: MoneyRange | None = None
    evidence_level: Literal["verified", "estimate", "unavailable", "not_applicable"]
    source_ids: list[str] = Field(default_factory=list)
    assumption_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_evidence(self):
        if self.evidence_level == "unavailable" and self.amount_range_vnd is not None:
            raise ValueError("unavailable items must not have an amount")
        if self.evidence_level in ("verified", "estimate") and self.amount_range_vnd is None:
            raise ValueError("priced items must have an amount")
        if self.evidence_level == "not_applicable" and (
            self.quantity != 0 or self.amount_range_vnd != MoneyRange(lower=0, upper=0)
        ):
            raise ValueError("not_applicable items must have quantity 0 and amount 0")
        return self


class QuantityBasis(ApiModel):
    room_count: NonNegativeInt
    nights: NonNegativeInt
    person_meals: NonNegativeInt


class BudgetSummaryV2(ApiModel):
    items: list[CostItem]
    quantity_basis: QuantityBasis
    manifest_complete: bool
    missing_cost_ids: list[str]
    known_subtotal_range_vnd: MoneyRange
    total_range_vnd: MoneyRange | None
    within_budget: bool | None


class Assumption(ApiModel):
    assumption_id: str
    kind: Literal["timing", "access", "stay_area", "price", "quantity", "not_applicable"]
    text: str
    source_ids: list[str] = Field(default_factory=list)


class ChunkRef(ApiModel):
    citation_id: str
    document_id: str
    chunk_id: str
    corpus_version: str
    title: str
    source_url: str | None = None
    license: str
    source_updated_at: datetime | None = None
    excerpt: str


class Explanation(ApiModel):
    explanation_id: str
    text: str
    source_ids: list[str] = Field(default_factory=list)
    citation_ids: list[str] = Field(default_factory=list)
    assumption_ids: list[str] = Field(default_factory=list)


class Violation(ApiModel):
    code: str
    affected_refs: list[str]
    observed: dict
    limit: dict
    message: str


class UnknownRequirement(ApiModel):
    code: str
    affected_refs: list[str]
    requirement: str
    message: str


class SoftScore(ApiModel):
    interest_match: Annotated[float, Field(ge=0, le=1)]
    travel_minutes_upper: NonNegativeInt | None
    budget_upper_vnd: NonNegativeInt | None


class ValidationReport(ApiModel):
    candidate_id: str
    feasibility: Literal["feasible", "unverified", "infeasible"]
    violations: list[Violation] = Field(default_factory=list)
    unknowns: list[UnknownRequirement] = Field(default_factory=list)
    soft_score: SoftScore


class WarningV2(ApiModel):
    code: str
    message: str
    affected_refs: list[str] = Field(default_factory=list)


class ResourceUsage(ApiModel):
    external_http_calls: NonNegativeInt = 0
    model_calls: NonNegativeInt = 0
    total_tokens: NonNegativeInt = 0
    elapsed_ms: NonNegativeInt = 0
    repair_rounds: Annotated[int, Field(strict=True, ge=0, le=2)] = 0
    termination_reason: Literal[
        "accepted", "no_progress", "repair_limit", "resource_limit", "no_data"
    ]


class PlanResponseV2(ApiModel):
    pace: Literal["relaxed", "balanced", "intensive"] | None = Field(default=None, exclude_if=lambda x: x is None)
    request_id: str
    generated_at: datetime
    timezone: Literal["Asia/Ho_Chi_Minh"] = "Asia/Ho_Chi_Minh"
    status: Literal["complete", "partial", "no_data"]
    feasibility: Literal["feasible", "unverified", "infeasible"]
    data_mode: DataMode
    resolved_locations: ResolvedLocationsV2
    transport: TransportSelection
    days: list[ItineraryDayV2]
    budget: BudgetSummaryV2
    sources: list[SourceRefV2]
    assumptions: list[Assumption]
    rag_citations: list[ChunkRef] = Field(default_factory=list)
    explanations: list[Explanation] = Field(default_factory=list)
    validation: ValidationReport
    warnings: list[WarningV2]
    resource_usage: ResourceUsage

    @model_validator(mode="after")
    def feasibility_matches_validation(self):
        if self.feasibility != self.validation.feasibility:
            raise ValueError("feasibility must match validation.feasibility")
        return self


# ---------- Internal Coordinator & Validator contracts (api-contract-v1.md §6) ----------

AllowedChange = Literal[
    "remove_optional_poi",
    "replace_poi",
    "adjust_visit_within_range",
    "reorder_stops",
    "change_stay_area",
    "change_suggested_mode",
]


class RemainingBudget(ApiModel):
    external_http_calls: NonNegativeInt = 32
    model_calls: NonNegativeInt = 5
    total_tokens: NonNegativeInt = 16000
    remaining_ms: NonNegativeInt = 90000
    repair_rounds: Annotated[int, Field(strict=True, ge=0, le=2)] = 2


class RepairRequestV2(ApiModel):
    candidate_id: str
    reason_codes: list[str]
    violations: list[Violation] = Field(default_factory=list)
    missing_cost_ids: list[str] = Field(default_factory=list)
    allowed_changes: list[AllowedChange] = Field(default_factory=list)
    remaining_budget: RemainingBudget = Field(default_factory=RemainingBudget)


class CandidatePlanV2(ApiModel):
    candidate_id: str
    days: list[ItineraryDayV2]
    transport: TransportSelection
    cost_manifest: BudgetSummaryV2
    assumptions: list[Assumption] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
