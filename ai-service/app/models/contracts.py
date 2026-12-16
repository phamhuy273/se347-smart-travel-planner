"""Version-zero request and response contracts."""

import re
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

PlaceText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Interest = Literal["nature", "culture", "food", "family", "relaxation", "adventure"]
TransportPreference = Literal[
    "suggest", "car", "motorbike", "coach", "train", "flight", "walk", "other"
]
TimeText = Annotated[str, Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlaceQuery(ApiModel):
    query: PlaceText
    province: PlaceText | None = None


class TransportInput(ApiModel):
    preference: TransportPreference
    label: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=40)] | None
    ) = None

    @model_validator(mode="after")
    def validate_label(self) -> "TransportInput":
        if self.preference == "other" and self.label is None:
            raise ValueError("transport.label is required when preference is other")
        if self.preference != "other" and self.label is not None:
            raise ValueError("transport.label is only accepted for other")
        if self.label and ("@" in self.label or re.search(r"\d{7,}", self.label)):
            raise ValueError("transport.label must not contain contact details")
        return self


class TripConstraints(ApiModel):
    day_start: TimeText = "08:00"
    day_end: TimeText = "18:00"
    max_daily_travel_minutes: Annotated[int, Field(strict=True, ge=30, le=720)] = 240

    @model_validator(mode="after")
    def validate_day_window(self) -> "TripConstraints":
        if self.day_start >= self.day_end:
            raise ValueError("constraints.day_start must be before day_end")
        return self


class PlanRequest(ApiModel):
    origin: PlaceQuery
    destination: PlaceQuery
    days: Annotated[int, Field(strict=True, ge=1, le=5)]
    travelers: Annotated[int, Field(strict=True, ge=1, le=10)]
    budget_vnd: Annotated[int, Field(strict=True, gt=0)]
    interests: Annotated[list[Interest], Field(max_length=5)] = Field(default_factory=list)
    transport: TransportInput
    constraints: TripConstraints = Field(default_factory=TripConstraints)
    start_date: date | None = None

    @field_validator("start_date", mode="before")
    @classmethod
    def validate_start_date(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("start_date must use YYYY-MM-DD")
        date.fromisoformat(value)
        return value

    @model_validator(mode="after")
    def validate_interests(self) -> "PlanRequest":
        if len(self.interests) != len(set(self.interests)):
            raise ValueError("interests must not repeat")
        return self


class SourceRef(ApiModel):
    id: str
    provider: str
    kind: str
    url: str | None = None
    retrieved_at: datetime
    license_or_attribution: str | None = None


class ResolvedPlace(ApiModel):
    name: str
    province: str
    coordinates: tuple[float, float]
    source_id: str


class ResolvedLocations(ApiModel):
    origin: ResolvedPlace
    destination: ResolvedPlace


class PoiCandidate(ApiModel):
    id: str
    name: str
    coordinates: tuple[float, float] | None = None
    categories: list[Interest] = Field(default_factory=list)
    source_id: str
    opening_hours: str | None = None


class TransportSummary(ApiModel):
    selected_mode: TransportPreference
    reason: str
    route_support: Literal["supported", "unavailable"]


class ItineraryStop(ApiModel):
    poi_id: str
    name: str
    coordinates: tuple[float, float] | None = None
    suggested_visit_minutes: Annotated[int, Field(strict=True, gt=0)]
    source_id: str
    opening_hours: str | None = None


class ItineraryLeg(ApiModel):
    from_stop_id: str
    to_stop_id: str
    mode: TransportPreference
    distance_meters: Annotated[int, Field(strict=True, ge=0)] | None = None
    duration_minutes: Annotated[int, Field(strict=True, ge=0)] | None = None
    source_id: str | None = None
    availability: Literal["supported", "unavailable"]


class ItineraryDay(ApiModel):
    day_number: Annotated[int, Field(strict=True, ge=1)]
    stops: list[ItineraryStop]
    legs: list[ItineraryLeg]
    notes: list[str] = Field(default_factory=list)


class BudgetItem(ApiModel):
    category: Literal["transport", "stay", "food", "activity", "other"]
    amount_vnd: Annotated[int, Field(strict=True, ge=0)] | None
    evidence_level: Literal["verified", "estimate", "unavailable"]
    source_id: str | None = None
    assumption: str | None = None

    @model_validator(mode="after")
    def validate_evidence(self) -> "BudgetItem":
        if self.evidence_level == "unavailable" and self.amount_vnd is not None:
            raise ValueError("unavailable items must not have an amount")
        if self.evidence_level != "unavailable" and self.amount_vnd is None:
            raise ValueError("priced items must have an amount")
        if self.evidence_level == "verified" and not self.source_id:
            raise ValueError("verified items require a source_id")
        if self.evidence_level == "estimate" and not self.assumption:
            raise ValueError("estimated items require an assumption")
        return self


class BudgetSummary(ApiModel):
    items: list[BudgetItem]
    known_subtotal_vnd: Annotated[int, Field(strict=True, ge=0)]
    estimated_total_vnd: Annotated[int, Field(strict=True, ge=0)] | None
    within_budget: bool | None

    @classmethod
    def from_items(cls, items: list[BudgetItem], limit_vnd: int) -> "BudgetSummary":
        subtotal = sum(item.amount_vnd or 0 for item in items)
        complete = all(item.amount_vnd is not None for item in items)
        return cls(
            items=items,
            known_subtotal_vnd=subtotal,
            estimated_total_vnd=subtotal if complete else None,
            within_budget=False if subtotal > limit_vnd else (True if complete else None),
        )


class WarningRef(ApiModel):
    code: str
    message: str
    affected_field: str | None = None


class RagCitation(ApiModel):
    document_title: str
    source: str
    license: str
    excerpt: str | None = None


class PlanResponse(ApiModel):
    request_id: str
    generated_at: datetime
    status: Literal["complete", "partial", "no_data"]
    data_mode: Literal["live", "fixture"]
    resolved_locations: ResolvedLocations
    transport: TransportSummary
    days: list[ItineraryDay]
    budget: BudgetSummary
    sources: list[SourceRef]
    rag_citations: list[RagCitation]
    warnings: list[WarningRef]


class SearchResponse(ApiModel):
    data_mode: Literal["live", "fixture"]
    places: list[ResolvedPlace]
    sources: list[SourceRef]
