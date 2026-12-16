"""Budget calculation engine and fixture cost catalog for /api/v2 (Issue #12).

Calculates trip budget manifest items (C-OUT, C-RETURN, C-LOCAL, C-STAY, C-FOOD,
C-ACTIVITY, C-OTHER), verifies required cost obligations, applies Decimal ceiling
arithmetic, and performs conservative budget comparison per docs/srs/trip-domain-v1.md.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal
from functools import cache
from pathlib import Path
from typing import Literal, Protocol

from app.models.contracts_v2 import (
    AllowedChange,
    Assumption,
    BudgetSummaryV2,
    CostItem,
    ItineraryDayV2,
    Leg,
    MoneyRange,
    PlanRequestV2,
    QuantityBasis,
    ResolvedLocationsV2,
    SourceRefV2,
    TransportSelection,
    UnknownRequirement,
    Violation,
    WarningV2,
)

SOURCE_PRICE = "S-FX-PRICE"
SOURCE_USER_PRICE = "S-USER-PRICE"


@dataclass(frozen=True)
class PriceQuote:
    """Standardized price quote returned by a CostCatalog."""

    unit: str
    unit_price_range_vnd: MoneyRange | None = None
    amount_range_vnd: MoneyRange | None = None
    fixed_quantity: float | None = None
    evidence_level: Literal["verified", "estimate", "unavailable", "not_applicable"] = "estimate"
    source_ids: tuple[str, ...] = (SOURCE_PRICE,)
    assumption_id: str | None = None
    assumption_text: str | None = None


class CostCatalog(Protocol):
    """Port for fetching price quotes and price source attribution."""

    @property
    def data_mode(self) -> str: ...

    def intercity_price(self, from_id: str, to_id: str, mode: str) -> PriceQuote | None: ...

    def local_price(self, place_id: str, mode: str) -> PriceQuote | None: ...

    def stay_price(self, place_id: str) -> PriceQuote | None: ...

    def food_price(self, place_id: str) -> PriceQuote | None: ...

    def activity_price(self, poi_id: str, place_id: str) -> PriceQuote | None: ...

    def other_price(self, place_id: str) -> PriceQuote | None: ...

    def sources(self, source_ids: set[str]) -> list[SourceRefV2]: ...


@dataclass(frozen=True)
class PoiCostDriver:
    """Scheduled POI cost driver ranked for upper-budget repair."""

    poi_id: str
    stop_ids: tuple[str, ...]
    unit_upper_vnd: int
    group_upper_vnd: int


@dataclass(frozen=True)
class UpperBudgetRepairHints:
    """Actionable cost-reduction signals for Coordinator/Planning repair rounds."""

    overrun_upper_vnd: int
    conservative_upper_only: bool
    mandatory_floor_lower_vnd: int
    reducible_activity_upper_vnd: int
    unrecoverable_by_poi_trim: bool
    suggested_changes: tuple[AllowedChange, ...]
    poi_cost_drivers: tuple[PoiCostDriver, ...]


@dataclass
class BudgetCalculationResult:
    """Result of budget calculation ready to embed in PlanResponseV2."""

    budget: BudgetSummaryV2
    sources: list[SourceRefV2]
    assumptions: list[Assumption]
    warnings: list[WarningV2]
    violations: list[Violation]
    unknowns: list[UnknownRequirement]
    repair_hints: UpperBudgetRepairHints | None = None


def _is_zero_distance_local_leg(leg: Leg) -> bool:
    return leg.distance_meters == 0 or "A-SAME-LOCATION" in leg.assumption_ids


@cache
def _load_prices_json() -> dict:
    path = Path(__file__).resolve().parent.parent / "data" / "dev_fixture" / "prices.json"
    return json.loads(path.read_text(encoding="utf-8"))


class FixtureCostCatalog:
    """Development fixture cost catalog reading app/data/dev_fixture/prices.json."""

    def __init__(
        self,
        *,
        raw: dict | None = None,
        retrieved_at: datetime | None = None,
        disabled_categories: set[str] | None = None,
    ) -> None:
        self._raw = raw or _load_prices_json()
        self._retrieved_at = retrieved_at or datetime.now(UTC)
        self._disabled = disabled_categories or set()
        self._intercity = self._index_intercity()
        self._local = self._raw.get("local", {})
        self._stay = self._raw.get("stay", {})
        self._food = self._raw.get("food", {})
        self._activity = self._raw.get("activity", {})
        self._other = self._raw.get("other", {})

    @property
    def data_mode(self) -> str:
        return "fixture"

    def _index_intercity(self) -> dict[tuple[str, str, str], dict]:
        table: dict[tuple[str, str, str], dict] = {}
        for item in self._raw.get("intercity", []):
            table[(item["from"], item["to"], item["mode"])] = item
            if item.get("bidirectional", False):
                table[(item["to"], item["from"], item["mode"])] = item
        return table

    def without_category(self, category: str) -> FixtureCostCatalog:
        """Create a copy of this catalog with a specific category suppressed (unavailable)."""
        new_disabled = set(self._disabled)
        new_disabled.add(category)
        return FixtureCostCatalog(
            raw=self._raw,
            retrieved_at=self._retrieved_at,
            disabled_categories=new_disabled,
        )

    def intercity_price(self, from_id: str, to_id: str, mode: str) -> PriceQuote | None:
        if "transport" in self._disabled or "intercity" in self._disabled:
            return None
        record = self._intercity.get((from_id, to_id, mode))
        if record is None:
            return None
        return PriceQuote(
            unit=record["unit"],
            unit_price_range_vnd=MoneyRange(**record["unit_price_vnd"]),
            evidence_level="estimate",
            source_ids=(SOURCE_PRICE,),
            assumption_id=f"A-PRICE-INTERCITY-{mode.upper()}",
            assumption_text=record.get("assumption"),
        )

    def local_price(self, place_id: str, mode: str) -> PriceQuote | None:
        if "transport" in self._disabled or "local" in self._disabled:
            return None
        record = self._local.get(place_id, {}).get(mode)
        if record is None:
            return None
        unit_price = (
            MoneyRange(**record["unit_price_vnd"])
            if record.get("unit_price_vnd") is not None
            else None
        )
        amount = (
            MoneyRange(**record["amount_range_vnd"])
            if record.get("amount_range_vnd") is not None
            else None
        )
        return PriceQuote(
            unit=record["unit"],
            unit_price_range_vnd=unit_price,
            amount_range_vnd=amount,
            fixed_quantity=record.get("quantity"),
            evidence_level=record.get("evidence_level", "estimate"),
            source_ids=(SOURCE_PRICE,) if record.get("evidence_level") != "not_applicable" else (),
            assumption_id=f"A-PRICE-LOCAL-{mode.upper()}",
            assumption_text=record.get("assumption"),
        )

    def stay_price(self, place_id: str) -> PriceQuote | None:
        if "stay" in self._disabled:
            return None
        record = self._stay.get(place_id)
        if record is None:
            return None
        return PriceQuote(
            unit=record["unit"],
            unit_price_range_vnd=MoneyRange(**record["unit_price_vnd"]),
            evidence_level="estimate",
            source_ids=(SOURCE_PRICE,),
            assumption_id="A-PRICE-STAY",
            assumption_text=record.get("assumption"),
        )

    def food_price(self, place_id: str) -> PriceQuote | None:
        if "food" in self._disabled:
            return None
        record = self._food.get(place_id) or self._food.get("default")
        if record is None:
            return None
        return PriceQuote(
            unit=record["unit"],
            unit_price_range_vnd=MoneyRange(**record["unit_price_vnd"]),
            evidence_level="estimate",
            source_ids=(SOURCE_PRICE,),
            assumption_id="A-PRICE-FOOD",
            assumption_text=record.get("assumption"),
        )

    def activity_price(self, poi_id: str, place_id: str) -> PriceQuote | None:
        if "activity" in self._disabled:
            return None
        record = self._activity.get(poi_id) or self._activity.get("default")
        if record is None:
            return None
        return PriceQuote(
            unit=record["unit"],
            unit_price_range_vnd=MoneyRange(**record["unit_price_vnd"]),
            evidence_level="estimate",
            source_ids=(SOURCE_PRICE,),
            assumption_id="A-PRICE-ACTIVITY",
            assumption_text=record.get("assumption"),
        )

    def other_price(self, place_id: str) -> PriceQuote | None:
        if "other" in self._disabled:
            return None
        record = self._other.get(place_id) or self._other.get("default")
        if record is None:
            return None
        unit_price = (
            MoneyRange(**record["unit_price_vnd"])
            if record.get("unit_price_vnd") is not None
            else None
        )
        amount = (
            MoneyRange(**record["amount_range_vnd"])
            if record.get("amount_range_vnd") is not None
            else None
        )
        return PriceQuote(
            unit=record["unit"],
            unit_price_range_vnd=unit_price,
            amount_range_vnd=amount,
            fixed_quantity=record.get("quantity"),
            evidence_level=record.get("evidence_level", "not_applicable"),
            source_ids=(),
            assumption_id="A-NO-OTHER",
            assumption_text=record.get("assumption"),
        )

    def sources(self, source_ids: set[str]) -> list[SourceRefV2]:
        refs: list[SourceRefV2] = []
        if SOURCE_PRICE in source_ids:
            refs.append(
                SourceRefV2(
                    id=SOURCE_PRICE,
                    provider="dev-fixture",
                    kind="price",
                    retrieved_at=self._retrieved_at,
                    attribution="Giả định giá tự dựng để phát triển; không phải báo giá thị trường.",
                    provenance_mode="snapshot",
                )
            )
        return refs


class BudgetCalculator:
    """Calculates group trip budget manifest and validates against request budget."""

    def __init__(self, cost_catalog: CostCatalog | None = None) -> None:
        self.cost_catalog = cost_catalog

    @staticmethod
    def compute_quantity_basis(request: PlanRequestV2) -> QuantityBasis:
        prefs = request.cost_preferences
        room_count = math.ceil(request.travelers / prefs.room_people)
        nights = max(0, request.days - 1)
        person_meals = request.travelers * request.days * prefs.meals_per_person_per_day
        return QuantityBasis(room_count=room_count, nights=nights, person_meals=person_meals)

    @staticmethod
    def multiply_money_range(quantity: float | Decimal, unit_price: MoneyRange) -> MoneyRange:
        """Multiply quantity by unit price range using Decimal ceiling rounding."""
        q = Decimal(str(quantity))
        lower_dec = (q * Decimal(unit_price.lower)).quantize(Decimal(1), rounding=ROUND_CEILING)
        upper_dec = (q * Decimal(unit_price.upper)).quantize(Decimal(1), rounding=ROUND_CEILING)
        return MoneyRange(lower=int(lower_dec), upper=int(upper_dec))

    def calculate(
        self,
        *,
        request: PlanRequestV2,
        resolved_locations: ResolvedLocationsV2,
        transport: TransportSelection,
        days: list[ItineraryDayV2],
        include_unknowns: bool = False,
    ) -> BudgetCalculationResult:
        basis = self.compute_quantity_basis(request)
        origin_id = resolved_locations.origin.place_id
        dest_id = resolved_locations.destination.place_id
        same_place = origin_id == dest_id

        # Extract refs from itinerary days
        legs = [leg for day in days for leg in day.legs]
        intercity_legs = [leg.leg_id for leg in legs if leg.scope == "intercity"]
        local_leg_objs = [leg for leg in legs if leg.scope == "local"]
        local_legs = [leg.leg_id for leg in local_leg_objs]
        poi_stops = [
            s.stop_id for day in days for s in day.stops
            if s.kind == "poi" and s.purpose not in ("meal", "cafe")
        ]
        meals = [s.stop_id for day in days for s in day.stops if s.purpose == "meal"]
        cafes = [s.stop_id for day in days for s in day.stops if s.purpose == "cafe"]

        items: list[CostItem] = []
        source_ids: set[str] = set()
        assumptions: dict[str, Assumption] = {}

        def record_assumption(aid: str, kind: str, text: str, sids: tuple[str, ...] = ()) -> str:
            source_ids.update(sids)
            assumptions.setdefault(
                aid,
                Assumption(
                    assumption_id=aid,
                    kind=kind,  # type: ignore[arg-type]
                    text=text,
                    source_ids=list(sids),
                ),
            )
            return aid

        # 1. C-OUT
        if same_place:
            aid = record_assumption(
                "A-NO-INTERCITY-OUT",
                "not_applicable",
                "Điểm đi và điểm đến cùng địa danh chuẩn; không có chi phí liên vùng chiều đi.",
            )
            items.append(
                CostItem(
                    cost_id="C-OUT",
                    category="transport",
                    basis_refs=[],
                    required=True,
                    quantity=0,
                    unit="group_leg",
                    amount_range_vnd=MoneyRange(lower=0, upper=0),
                    evidence_level="not_applicable",
                    assumption_ids=[aid],
                )
            )
        else:
            refs = intercity_legs[0:1] if intercity_legs else []
            quote = (
                self.cost_catalog.intercity_price(
                    origin_id, dest_id, transport.intercity.selected_mode
                )
                if self.cost_catalog
                else None
            )
            if quote and quote.unit_price_range_vnd:
                aid = record_assumption(
                    quote.assumption_id or "A-PRICE-OUT",
                    "price",
                    quote.assumption_text or "Chi phí liên vùng chiều đi ước tính.",
                    quote.source_ids,
                )
                qty = float(request.travelers) if quote.unit == "person_leg" else 1.0
                amount = self.multiply_money_range(qty, quote.unit_price_range_vnd)
                items.append(
                    CostItem(
                        cost_id="C-OUT",
                        category="transport",
                        basis_refs=refs,
                        required=True,
                        quantity=qty,
                        unit=quote.unit,
                        unit_price_range_vnd=quote.unit_price_range_vnd,
                        amount_range_vnd=amount,
                        evidence_level=quote.evidence_level,
                        source_ids=list(quote.source_ids),
                        assumption_ids=[aid],
                    )
                )
            else:
                items.append(
                    CostItem(
                        cost_id="C-OUT",
                        category="transport",
                        basis_refs=refs,
                        required=True,
                        quantity=1.0,
                        unit="group_leg",
                        evidence_level="unavailable",
                    )
                )

        # 2. C-RETURN
        if same_place:
            aid = record_assumption(
                "A-NO-INTERCITY-RET",
                "not_applicable",
                "Điểm đi và điểm đến cùng địa danh chuẩn; không có chi phí liên vùng chiều về.",
            )
            items.append(
                CostItem(
                    cost_id="C-RETURN",
                    category="transport",
                    basis_refs=[],
                    required=True,
                    quantity=0,
                    unit="group_leg",
                    amount_range_vnd=MoneyRange(lower=0, upper=0),
                    evidence_level="not_applicable",
                    assumption_ids=[aid],
                )
            )
        elif request.trip_type == "one_way":
            aid = record_assumption(
                "A-ONE-WAY",
                "not_applicable",
                "Chuyến một chiều không có chặng trở về; không phát sinh chi phí chiều về.",
            )
            items.append(
                CostItem(
                    cost_id="C-RETURN",
                    category="transport",
                    basis_refs=[],
                    required=True,
                    quantity=0,
                    unit="group_leg",
                    amount_range_vnd=MoneyRange(lower=0, upper=0),
                    evidence_level="not_applicable",
                    assumption_ids=[aid],
                )
            )
        else:
            refs = intercity_legs[1:2] if len(intercity_legs) > 1 else []
            quote = (
                self.cost_catalog.intercity_price(
                    dest_id, origin_id, transport.intercity.selected_mode
                )
                if self.cost_catalog
                else None
            )
            if quote and quote.unit_price_range_vnd:
                aid = record_assumption(
                    quote.assumption_id or "A-PRICE-RETURN",
                    "price",
                    quote.assumption_text or "Chi phí liên vùng chiều về ước tính.",
                    quote.source_ids,
                )
                qty = float(request.travelers) if quote.unit == "person_leg" else 1.0
                amount = self.multiply_money_range(qty, quote.unit_price_range_vnd)
                items.append(
                    CostItem(
                        cost_id="C-RETURN",
                        category="transport",
                        basis_refs=refs,
                        required=True,
                        quantity=qty,
                        unit=quote.unit,
                        unit_price_range_vnd=quote.unit_price_range_vnd,
                        amount_range_vnd=amount,
                        evidence_level=quote.evidence_level,
                        source_ids=list(quote.source_ids),
                        assumption_ids=[aid],
                    )
                )
            else:
                items.append(
                    CostItem(
                        cost_id="C-RETURN",
                        category="transport",
                        basis_refs=refs,
                        required=True,
                        quantity=1.0,
                        unit="group_leg",
                        evidence_level="unavailable",
                    )
                )

        # 3. C-LOCAL
        local_mode = transport.local.selected_mode
        if local_mode == "walk":
            aid = record_assumption(
                "A-WALK",
                "not_applicable",
                "Đi bộ không có chi phí vận tải trực tiếp.",
            )
            items.append(
                CostItem(
                    cost_id="C-LOCAL",
                    category="transport",
                    basis_refs=local_legs,
                    required=True,
                    quantity=0,
                    unit="group_trip",
                    amount_range_vnd=MoneyRange(lower=0, upper=0),
                    evidence_level="not_applicable",
                    assumption_ids=[aid],
                )
            )
        else:
            quote = (
                self.cost_catalog.local_price(dest_id, local_mode) if self.cost_catalog else None
            )
            if quote is None:
                items.append(
                    CostItem(
                        cost_id="C-LOCAL",
                        category="transport",
                        basis_refs=local_legs,
                        required=True,
                        quantity=None if not days else 1.0,
                        unit="group_trip",
                        evidence_level="unavailable",
                    )
                )
            elif not days:
                aid = record_assumption(
                    "A-NO-LOCAL-ITINERARY",
                    "not_applicable",
                    "Chưa có lịch trình ngày nên chưa phát sinh chặng di chuyển nội vùng.",
                )
                items.append(
                    CostItem(
                        cost_id="C-LOCAL",
                        category="transport",
                        basis_refs=[],
                        required=True,
                        quantity=0,
                        unit=quote.unit,
                        amount_range_vnd=MoneyRange(lower=0, upper=0),
                        evidence_level="not_applicable",
                        assumption_ids=[aid],
                    )
                )
            elif quote.evidence_level == "not_applicable":
                aid = record_assumption(
                    quote.assumption_id or "A-LOCAL-INCLUDED",
                    "not_applicable",
                    quote.assumption_text or "Chi phí nội vùng không tính thêm.",
                )
                items.append(
                    CostItem(
                        cost_id="C-LOCAL",
                        category="transport",
                        basis_refs=local_legs,
                        required=True,
                        quantity=0,
                        unit=quote.unit,
                        amount_range_vnd=MoneyRange(lower=0, upper=0),
                        evidence_level="not_applicable",
                        assumption_ids=[aid],
                    )
                )
            elif quote.unit == "group_trip" and quote.unit_price_range_vnd:
                actual_local_legs = [
                    leg.leg_id for leg in local_leg_objs if not _is_zero_distance_local_leg(leg)
                ]
                if local_leg_objs and not actual_local_legs:
                    aid = record_assumption(
                        "A-LOCAL-SAME-LOCATION",
                        "price",
                        "Các chặng nội vùng đều cùng vị trí (0 km); chi phí nội vùng 0 đồng.",
                        quote.source_ids,
                    )
                    items.append(
                        CostItem(
                            cost_id="C-LOCAL",
                            category="transport",
                            basis_refs=local_legs,
                            required=True,
                            quantity=0.0,
                            unit=quote.unit,
                            unit_price_range_vnd=quote.unit_price_range_vnd,
                            amount_range_vnd=MoneyRange(lower=0, upper=0),
                            evidence_level=quote.evidence_level,
                            source_ids=list(quote.source_ids),
                            assumption_ids=[aid],
                        )
                    )
                else:
                    aid = record_assumption(
                        quote.assumption_id or "A-PRICE-LOCAL",
                        "price",
                        quote.assumption_text or "Chi phí nội vùng trọn gói ước tính.",
                        quote.source_ids,
                    )
                    amount = (
                        quote.amount_range_vnd
                        if quote.amount_range_vnd is not None
                        else self.multiply_money_range(1, quote.unit_price_range_vnd)
                    )
                    items.append(
                        CostItem(
                            cost_id="C-LOCAL",
                            category="transport",
                            basis_refs=local_legs,
                            required=True,
                            quantity=1.0,
                            unit=quote.unit,
                            unit_price_range_vnd=quote.unit_price_range_vnd,
                            amount_range_vnd=amount,
                            evidence_level=quote.evidence_level,
                            source_ids=list(quote.source_ids),
                            assumption_ids=[aid],
                        )
                    )
            elif quote.unit == "group_leg" and quote.unit_price_range_vnd:
                # Count actual travel legs (excluding 0m / same_location legs; no fallback to 0m)
                actual_local_legs = [
                    leg.leg_id for leg in local_leg_objs if not _is_zero_distance_local_leg(leg)
                ]
                if not actual_local_legs:
                    aid = record_assumption(
                        "A-LOCAL-SAME-LOCATION",
                        "price",
                        "Các chặng nội vùng đều cùng vị trí (0 km); chi phí nội vùng 0 đồng.",
                        quote.source_ids,
                    )
                    items.append(
                        CostItem(
                            cost_id="C-LOCAL",
                            category="transport",
                            basis_refs=local_legs,
                            required=True,
                            quantity=0.0,
                            unit=quote.unit,
                            unit_price_range_vnd=quote.unit_price_range_vnd,
                            amount_range_vnd=MoneyRange(lower=0, upper=0),
                            evidence_level=quote.evidence_level,
                            source_ids=list(quote.source_ids),
                            assumption_ids=[aid],
                        )
                    )
                else:
                    qty = float(len(actual_local_legs))
                    aid = record_assumption(
                        quote.assumption_id or "A-PRICE-LOCAL",
                        "price",
                        quote.assumption_text or "Chi phí ô tô/xe máy nội vùng theo chặng.",
                        quote.source_ids,
                    )
                    amount = self.multiply_money_range(qty, quote.unit_price_range_vnd)
                    items.append(
                        CostItem(
                            cost_id="C-LOCAL",
                            category="transport",
                            basis_refs=local_legs,
                            required=True,
                            quantity=qty,
                            unit=quote.unit,
                            unit_price_range_vnd=quote.unit_price_range_vnd,
                            amount_range_vnd=amount,
                            evidence_level=quote.evidence_level,
                            source_ids=list(quote.source_ids),
                            assumption_ids=[aid],
                        )
                    )
            else:
                items.append(
                    CostItem(
                        cost_id="C-LOCAL",
                        category="transport",
                        basis_refs=local_legs,
                        required=True,
                        quantity=1.0,
                        unit=quote.unit,
                        evidence_level="unavailable",
                    )
                )

        # 4. C-STAY
        nights = basis.nights
        room_count = basis.room_count
        stay_quantity = room_count * nights
        if nights == 0:
            aid = record_assumption(
                "A-NO-NIGHT",
                "not_applicable",
                "Chuyến 1 ngày có 0 đêm lưu trú.",
            )
            items.append(
                CostItem(
                    cost_id="C-STAY",
                    category="stay",
                    basis_refs=[],
                    required=True,
                    quantity=0,
                    unit="room_night",
                    amount_range_vnd=MoneyRange(lower=0, upper=0),
                    evidence_level="not_applicable",
                    assumption_ids=[aid],
                )
            )
        else:
            record_assumption(
                "A-ROOMS",
                "quantity",
                f"Số phòng = ceil({request.travelers}/{request.cost_preferences.room_people}) = {room_count}; là công thức giả định, không phải phòng đã đặt.",
            )
            user_stay = (
                request.price_assumptions.stay_per_room_night_vnd
                if request.price_assumptions
                else None
            )
            if user_stay:
                source_ids.add(SOURCE_USER_PRICE)
                aid = record_assumption(
                    "A-USER-STAY",
                    "price",
                    user_stay.assumption,
                    (SOURCE_USER_PRICE,),
                )
                amount = self.multiply_money_range(stay_quantity, user_stay.range_vnd)
                items.append(
                    CostItem(
                        cost_id="C-STAY",
                        category="stay",
                        basis_refs=[],
                        required=True,
                        quantity=float(stay_quantity),
                        unit="room_night",
                        unit_price_range_vnd=user_stay.range_vnd,
                        amount_range_vnd=amount,
                        evidence_level="estimate",
                        source_ids=[SOURCE_USER_PRICE],
                        assumption_ids=[aid],
                    )
                )
            else:
                quote = self.cost_catalog.stay_price(dest_id) if self.cost_catalog else None
                if quote and quote.unit_price_range_vnd:
                    aid = record_assumption(
                        quote.assumption_id or "A-PRICE-STAY",
                        "price",
                        quote.assumption_text or "Chi phí phòng nghỉ ước tính.",
                        quote.source_ids,
                    )
                    amount = self.multiply_money_range(stay_quantity, quote.unit_price_range_vnd)
                    items.append(
                        CostItem(
                            cost_id="C-STAY",
                            category="stay",
                            basis_refs=[],
                            required=True,
                            quantity=float(stay_quantity),
                            unit="room_night",
                            unit_price_range_vnd=quote.unit_price_range_vnd,
                            amount_range_vnd=amount,
                            evidence_level=quote.evidence_level,
                            source_ids=list(quote.source_ids),
                            assumption_ids=[aid],
                        )
                    )
                else:
                    items.append(
                        CostItem(
                            cost_id="C-STAY",
                            category="stay",
                            basis_refs=[],
                            required=True,
                            quantity=float(stay_quantity),
                            unit="room_night",
                            evidence_level="unavailable",
                        )
                    )

        # 5. C-FOOD
        person_meals = basis.person_meals
        user_food = (
            request.price_assumptions.food_per_person_meal_vnd
            if request.price_assumptions
            else None
        )
        if user_food:
            source_ids.add(SOURCE_USER_PRICE)
            aid = record_assumption(
                "A-USER-FOOD",
                "price",
                user_food.assumption,
                (SOURCE_USER_PRICE,),
            )
            amount = self.multiply_money_range(person_meals, user_food.range_vnd)
            items.append(
                CostItem(
                    cost_id="C-FOOD",
                    category="food",
                    basis_refs=meals,
                    required=True,
                    quantity=float(person_meals),
                    unit="person_meal",
                    unit_price_range_vnd=user_food.range_vnd,
                    amount_range_vnd=amount,
                    evidence_level="estimate",
                    source_ids=[SOURCE_USER_PRICE],
                    assumption_ids=[aid],
                )
            )
        else:
            quote = self.cost_catalog.food_price(dest_id) if self.cost_catalog else None
            if quote and quote.unit_price_range_vnd:
                aid = record_assumption(
                    quote.assumption_id or "A-PRICE-FOOD",
                    "price",
                    quote.assumption_text or "Định mức bữa ăn tiêu chuẩn ước tính.",
                    quote.source_ids,
                )
                amount = self.multiply_money_range(person_meals, quote.unit_price_range_vnd)
                items.append(
                    CostItem(
                        cost_id="C-FOOD",
                        category="food",
                        basis_refs=meals,
                        required=True,
                        quantity=float(person_meals),
                        unit="person_meal",
                        unit_price_range_vnd=quote.unit_price_range_vnd,
                        amount_range_vnd=amount,
                        evidence_level=quote.evidence_level,
                        source_ids=list(quote.source_ids),
                        assumption_ids=[aid],
                    )
                )
            else:
                items.append(
                    CostItem(
                        cost_id="C-FOOD",
                        category="food",
                        basis_refs=meals,
                        required=True,
                        quantity=float(person_meals),
                        unit="person_meal",
                        evidence_level="unavailable",
                    )
                )

        # 6. C-ACTIVITY
        poi_stop_quotes: list[tuple[str, str, int, int]] = []
        if not days or not poi_stops:
            items.append(
                CostItem(
                    cost_id="C-ACTIVITY",
                    category="activity",
                    basis_refs=[],
                    required=True,
                    quantity=None,
                    unit="person_visit",
                    evidence_level="unavailable",
                )
            )
        else:
            activity_quantity = float(request.travelers * len(poi_stops))
            if self.cost_catalog:
                # Accumulate quotes across all POI stops
                all_quoted = True
                poi_quotes: list[PriceQuote] = []
                for day in days:
                    for stop in day.stops:
                        if stop.stop_id in poi_stops and stop.poi_id:
                            pq = self.cost_catalog.activity_price(stop.poi_id, dest_id)
                            if pq is None or pq.unit_price_range_vnd is None:
                                all_quoted = False
                                break
                            poi_quotes.append(pq)
                            poi_stop_quotes.append(
                                (
                                    stop.poi_id,
                                    stop.stop_id,
                                    pq.unit_price_range_vnd.upper,
                                    math.ceil(request.travelers * pq.unit_price_range_vnd.upper),
                                )
                            )
                if all_quoted and len(poi_quotes) == len(poi_stops):
                    # Each POI is visited by `travelers` people
                    total_lower = sum(
                        math.ceil(request.travelers * pq.unit_price_range_vnd.lower)
                        for pq in poi_quotes
                        if pq.unit_price_range_vnd
                    )
                    total_upper = sum(
                        math.ceil(request.travelers * pq.unit_price_range_vnd.upper)
                        for pq in poi_quotes
                        if pq.unit_price_range_vnd
                    )
                    first_quote = poi_quotes[0]
                    uniform_unit_price = (
                        first_quote.unit_price_range_vnd
                        if all(
                            pq.unit_price_range_vnd == first_quote.unit_price_range_vnd
                            for pq in poi_quotes
                        )
                        else None
                    )
                    price_ids = list(dict.fromkeys(
                        record_assumption(
                            quote.assumption_id or "A-PRICE-ACTIVITY",
                            "price",
                            quote.assumption_text or "Vé tham quan các điểm du lịch trong lịch trình.",
                            quote.source_ids,
                        )
                        for quote in poi_quotes
                    ))
                    items.append(
                        CostItem(
                            cost_id="C-ACTIVITY",
                            category="activity",
                            basis_refs=poi_stops,
                            required=True,
                            quantity=activity_quantity,
                            unit="person_visit",
                            unit_price_range_vnd=uniform_unit_price,
                            amount_range_vnd=MoneyRange(lower=total_lower, upper=total_upper),
                            evidence_level="estimate",
                            source_ids=sorted({sid for q in poi_quotes for sid in q.source_ids}),
                            assumption_ids=price_ids,
                        )
                    )
                else:
                    items.append(
                        CostItem(
                            cost_id="C-ACTIVITY",
                            category="activity",
                            basis_refs=poi_stops,
                            required=True,
                            quantity=activity_quantity,
                            unit="person_visit",
                            evidence_level="unavailable",
                        )
                    )
            else:
                items.append(
                    CostItem(
                        cost_id="C-ACTIVITY",
                        category="activity",
                        basis_refs=poi_stops,
                        required=True,
                        quantity=activity_quantity,
                        unit="person_visit",
                        evidence_level="unavailable",
                    )
                )

        # 7. C-OTHER
        if self.cost_catalog:
            quote = self.cost_catalog.other_price(dest_id)
            if cafes:
                # Only a dedicated estimate can replace an explicitly inapplicable extra item.
                price = getattr(self.cost_catalog, "cafe_price", None)
                quote = (
                    price(dest_id, request.travelers * len(cafes))
                    if price and quote and quote.evidence_level == "not_applicable" else None
                )
            if quote and quote.evidence_level == "not_applicable":
                aid = record_assumption(
                    quote.assumption_id or "A-NO-OTHER",
                    "not_applicable",
                    quote.assumption_text or "Dữ liệu mẫu không phát sinh chi phí khác.",
                )
                items.append(
                    CostItem(
                        cost_id="C-OTHER",
                        category="other",
                        basis_refs=cafes,
                        required=True,
                        quantity=0,
                        unit="group_trip",
                        amount_range_vnd=MoneyRange(lower=0, upper=0),
                        evidence_level="not_applicable",
                        assumption_ids=[aid],
                    )
                )
            elif quote and quote.unit_price_range_vnd:
                aid = record_assumption(
                    quote.assumption_id or "A-PRICE-OTHER",
                    "price",
                    quote.assumption_text or "Chi phí phát sinh khác ước tính.",
                    quote.source_ids,
                )
                items.append(
                    CostItem(
                        cost_id="C-OTHER",
                        category="other",
                        basis_refs=cafes,
                        required=True,
                        quantity=1.0,
                        unit=quote.unit,
                        unit_price_range_vnd=quote.unit_price_range_vnd,
                        amount_range_vnd=quote.amount_range_vnd
                        or self.multiply_money_range(1, quote.unit_price_range_vnd),
                        evidence_level=quote.evidence_level,
                        source_ids=list(quote.source_ids),
                        assumption_ids=[aid],
                    )
                )
            else:
                items.append(
                    CostItem(
                        cost_id="C-OTHER",
                        category="other",
                        basis_refs=cafes,
                        required=True,
                        quantity=None,
                        unit="group_trip",
                        evidence_level="unavailable",
                    )
                )
        else:
            items.append(
                CostItem(
                    cost_id="C-OTHER",
                    category="other",
                    basis_refs=[],
                    required=True,
                    quantity=None,
                    unit="group_trip",
                    evidence_level="unavailable",
                )
            )

        # Evaluate Totals and Budget Invariants
        missing = [item.cost_id for item in items if item.evidence_level == "unavailable"]
        priced = [item.amount_range_vnd for item in items if item.amount_range_vnd is not None]
        subtotal = MoneyRange(
            lower=sum(r.lower for r in priced), upper=sum(r.upper for r in priced)
        )
        complete = not missing
        budget_limit = request.budget_vnd

        warnings: list[WarningV2] = []
        violations: list[Violation] = []
        unknowns: list[UnknownRequirement] = []

        if subtotal.lower > budget_limit:
            within = False
        elif complete:
            within = subtotal.upper <= budget_limit
        else:
            within = None

        if missing:
            warnings.append(
                WarningV2(
                    code="PRICE_DATA_UNAVAILABLE",
                    message="Chưa có dữ liệu giá cho một số khoản; chưa kết luận tổng chi phí.",
                    affected_refs=missing,
                )
            )
            if include_unknowns:
                unknowns.append(
                    UnknownRequirement(
                        code="COST_QUOTES_MISSING",
                        affected_refs=missing,
                        requirement="Dữ liệu giá hoặc giả định chi phí cho tất cả các khoản bắt buộc.",
                        message="Các khoản chi phí còn thiếu chưa xác định được tổng chi phí.",
                    )
                )

        repair_hints: UpperBudgetRepairHints | None = None
        if within is False:
            violations.append(
                Violation(
                    code="BUDGET_EXCEEDED",
                    affected_refs=["budget"],
                    observed={"known_subtotal_lower_vnd": subtotal.lower}
                    if not complete
                    else {"total_upper_vnd": subtotal.upper},
                    limit={"budget_vnd": budget_limit},
                    message="Dự toán không đạt ngân sách theo cận trên.",
                )
            )
            repair_hints = self._build_upper_budget_repair_hints(
                items=items,
                subtotal=subtotal,
                complete=complete,
                budget_limit=budget_limit,
                origin_id=origin_id,
                dest_id=dest_id,
                same_place=same_place,
                transport=transport,
                poi_stop_quotes=poi_stop_quotes,
                poi_stop_count=len(poi_stops),
                days_count=request.days,
            )

        summary = BudgetSummaryV2(
            items=items,
            quantity_basis=basis,
            manifest_complete=complete,
            missing_cost_ids=missing,
            known_subtotal_range_vnd=subtotal,
            total_range_vnd=subtotal if complete else None,
            within_budget=within,
        )

        # Collect source references
        all_sources: list[SourceRefV2] = []
        if self.cost_catalog:
            all_sources.extend(self.cost_catalog.sources(source_ids))
        if SOURCE_USER_PRICE in source_ids:
            all_sources.append(
                SourceRefV2(
                    id=SOURCE_USER_PRICE,
                    provider="user",
                    kind="price",
                    retrieved_at=datetime.now(UTC),
                    attribution="Giá do người dùng nhập; là ước tính, không phải giá đã xác minh.",
                    provenance_mode="user",
                )
            )

        return BudgetCalculationResult(
            budget=summary,
            sources=all_sources,
            assumptions=list(assumptions.values()),
            warnings=warnings,
            violations=violations,
            unknowns=unknowns,
            repair_hints=repair_hints,
        )

    def _build_upper_budget_repair_hints(
        self,
        *,
        items: list[CostItem],
        subtotal: MoneyRange,
        complete: bool,
        budget_limit: int,
        origin_id: str,
        dest_id: str,
        same_place: bool,
        transport: TransportSelection,
        poi_stop_quotes: list[tuple[str, str, int, int]],
        poi_stop_count: int,
        days_count: int,
    ) -> UpperBudgetRepairHints:
        """Build upper-budget repair hints while keeping all mandatory cost obligations."""
        relevant_upper = subtotal.upper if complete else subtotal.lower
        overrun_upper_vnd = max(0, relevant_upper - budget_limit)
        conservative_upper_only = subtotal.lower <= budget_limit < relevant_upper

        mandatory_floor_lower_vnd = sum(
            item.amount_range_vnd.lower
            for item in items
            if item.cost_id != "C-ACTIVITY" and item.amount_range_vnd is not None
        )
        reducible_activity_upper_vnd = sum(
            item.amount_range_vnd.upper
            for item in items
            if item.cost_id == "C-ACTIVITY" and item.amount_range_vnd is not None
        )
        unrecoverable_by_poi_trim = mandatory_floor_lower_vnd > budget_limit

        grouped: dict[str, list[tuple[str, int, int]]] = {}
        for poi_id, stop_id, unit_upper, group_upper in poi_stop_quotes:
            grouped.setdefault(poi_id, []).append((stop_id, unit_upper, group_upper))

        drivers = tuple(
            sorted(
                (
                    PoiCostDriver(
                        poi_id=poi_id,
                        stop_ids=tuple(entry[0] for entry in entries),
                        unit_upper_vnd=max(entry[1] for entry in entries),
                        group_upper_vnd=sum(entry[2] for entry in entries),
                    )
                    for poi_id, entries in grouped.items()
                ),
                key=lambda d: (-d.group_upper_vnd, -d.unit_upper_vnd, d.poi_id),
            )
        )

        suggested: list[AllowedChange] = []
        if any(d.group_upper_vnd > 0 for d in drivers):
            suggested.append("replace_poi")
        if (
            poi_stop_count > days_count or any(d.group_upper_vnd > 0 for d in drivers)
        ) and "remove_optional_poi" not in suggested:
            suggested.append("remove_optional_poi")

        if self._has_cheaper_suggested_mode(
            origin_id=origin_id,
            dest_id=dest_id,
            same_place=same_place,
            transport=transport,
        ):
            suggested.append("change_suggested_mode")

        return UpperBudgetRepairHints(
            overrun_upper_vnd=overrun_upper_vnd,
            conservative_upper_only=conservative_upper_only,
            mandatory_floor_lower_vnd=mandatory_floor_lower_vnd,
            reducible_activity_upper_vnd=reducible_activity_upper_vnd,
            unrecoverable_by_poi_trim=unrecoverable_by_poi_trim,
            suggested_changes=tuple(suggested),
            poi_cost_drivers=drivers,
        )

    def _has_cheaper_suggested_mode(
        self,
        *,
        origin_id: str,
        dest_id: str,
        same_place: bool,
        transport: TransportSelection,
    ) -> bool:
        if self.cost_catalog is None:
            return False
        if not same_place and transport.intercity.requested_mode == "suggest":
            current_q = self.cost_catalog.intercity_price(
                origin_id, dest_id, transport.intercity.selected_mode
            )
            current_upper = (
                current_q.unit_price_range_vnd.upper
                if current_q and current_q.unit_price_range_vnd
                else None
            )
            if current_upper is not None:
                for alt_mode in ("walk", "motorbike", "coach", "train", "car"):
                    if alt_mode == transport.intercity.selected_mode:
                        continue
                    alt_q = self.cost_catalog.intercity_price(origin_id, dest_id, alt_mode)
                    if (
                        alt_q
                        and alt_q.unit_price_range_vnd
                        and alt_q.unit_price_range_vnd.upper < current_upper
                    ):
                        return True
        if transport.local.requested_mode == "suggest" and transport.local.selected_mode != "walk":
            current_q = self.cost_catalog.local_price(dest_id, transport.local.selected_mode)
            if (
                current_q
                and current_q.unit_price_range_vnd
                and current_q.unit_price_range_vnd.upper > 0
            ):
                return True
        return False
