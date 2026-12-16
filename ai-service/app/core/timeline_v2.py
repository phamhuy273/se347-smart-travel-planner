"""Daily itinerary scheduler and independent timeline validator for /api/v2 (Issue #10).

Builds multi-day or single-day travel schedules from resolved places, POI candidates, and
route estimates. Enforces conservative clock progression (`departure + upper + buffer`),
locked POI visit duration ranges, mandatory trip anchors (`origin_anchor`,
`destination_anchor`, `stay_area_anchor`), daily breaks, adaptive POI trimming/reordering
for dense days, and missing route duration propagation per docs/srs/trip-domain-v1.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import timedelta
from itertools import pairwise
from typing import Literal

from app.core.catalog_v2 import SOURCE_ROUTE, CatalogPoi, PlaceCatalog, RouteEstimate, normalize
from app.core.vn_transport_hubs import (
    SOURCE_VN_HUB_REF,
    build_live_anchor_name,
    build_practical_trip_tips,
    build_projected_day_schedule_note,
    estimate_reference_transit_guide,
    resolve_hub,
    vi_mode_label,
    vi_place_display_name,
)
from app.models.contracts_v2 import (
    Assumption,
    Explanation,
    ItineraryDayV2,
    Leg,
    MinuteRange,
    ModeSelection,
    PlanRequestV2,
    ResolvedLocationsV2,
    ResolvedPlaceV2,
    SoftScore,
    Stop,
    TransportSelection,
    UnknownRequirement,
    ValidationReport,
    Violation,
    WarningV2,
)

MAX_POIS_PER_DAY = 3
PACE_TARGETS = {"relaxed": (2, 3), "balanced": (3, 4), "intensive": (4, 5)}
ACTIVITY_WINDOWS = {
    "breakfast": (420, 540),
    "lunch": (690, 810),
    "cafe": (870, 1020),
    "dinner": (1050, 1170),
    "evening": (1080, 1260),
}
DEFAULT_POI_VISIT_RANGE = MinuteRange(lower=30, upper=120)
MINUTES_PER_DAY = 24 * 60
_OPENING_HOURS_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$")


def _is_beach_name(name: str) -> bool:
    norm = normalize(name)
    return "bai bien" in norm or "bien " in norm


def parse_opening_hours(window: str | None) -> tuple[int, int] | None:
    """Parse 'HH:MM-HH:MM' into (open_minutes, close_minutes), or None if absent/unparseable."""
    if not window:
        return None
    match = _OPENING_HOURS_RE.fullmatch(window.strip())
    if not match:
        return None
    open_m = int(match.group(1)) * 60 + int(match.group(2))
    close_m = int(match.group(3)) * 60 + int(match.group(4))
    if open_m >= close_m:
        return None
    return open_m, close_m


def to_minutes(clock: str) -> int:
    """Convert HH:MM clock text to minutes from midnight."""
    hours, minutes = clock.split(":")
    return int(hours) * 60 + int(minutes)


def to_clock(minutes: int | None) -> str | None:
    """Convert minutes from midnight to HH:MM, or None if unknown/overflowing the day."""
    if minutes is None or minutes < 0 or minutes >= MINUTES_PER_DAY:
        return None
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


@dataclass
class TimelineScheduleResult:
    """Output of DayScheduler ready for Coordinator, BudgetCalculator, or PlanResponseV2."""

    origin: ResolvedPlaceV2
    destination: ResolvedPlaceV2
    same_place: bool
    transport: TransportSelection
    poi_registry: dict[str, MinuteRange]
    ranked_pois: list[CatalogPoi]
    scheduled_pois: list[CatalogPoi]
    dropped_poi_ids: list[str]
    days: list[ItineraryDayV2]
    travel_minutes_upper: int | None
    interest_match: float
    feasibility: Literal["feasible", "unverified", "infeasible"]
    status: Literal["complete", "partial", "no_data"]
    source_ids: set[str] = field(default_factory=set)
    assumptions: list[Assumption] = field(default_factory=list)
    warnings: list[WarningV2] = field(default_factory=list)
    violations: list[Violation] = field(default_factory=list)
    unknowns: list[UnknownRequirement] = field(default_factory=list)
    explanations: list[Explanation] = field(default_factory=list)
    preferred_extras: tuple[str, ...] = ()


@dataclass(frozen=True)
class PlannedPoiSpec:
    """Explicit POI stop selection for materializing LLM-proposed day plans (SCRUM-28)."""

    poi_id: str
    catalog_poi: CatalogPoi | None = None
    visit_minutes: int | None = None
    opening_hours: str | None = None
    purpose: str | None = None
    meal_slot: str | None = None


@dataclass(frozen=True)
class RepairInvariantsResult:
    """Outcome of checking hard repair invariants (days, anchors, opening hours, dwell, overlap)."""

    passed: bool
    violated_codes: tuple[str, ...]
    violations: list[Violation]


@dataclass
class TimelineValidationResult:
    """Independent validation outcome for an itinerary timeline."""

    feasibility: Literal["feasible", "unverified", "infeasible"]
    violations: list[Violation]
    unknowns: list[UnknownRequirement]
    travel_minutes_upper: int | None


def select_intercity_mode(
    catalog: PlaceCatalog,
    request: PlanRequestV2,
    origin: ResolvedPlaceV2,
    destination: ResolvedPlaceV2,
) -> ModeSelection:
    """Resolve intercity transport preference without silently overriding concrete user choices."""
    requested = request.transport.intercity.preference
    is_live = catalog.data_mode == "live"
    same_place = origin.place_id == destination.place_id
    data_label = "dữ liệu mẫu" if catalog.data_mode == "fixture" else "dữ liệu tuyến OpenRouteService"
    if requested == "motorbike" and getattr(catalog, "scooter", None):
        data_label = "Valhalla (xe máy)"
    if same_place:
        return ModeSelection(
            requested_mode=requested,
            selected_mode="car" if requested == "suggest" else requested,
            route_support="not_applicable",
            reason="Điểm đi và điểm đến cùng địa danh chuẩn; không có chặng liên vùng.",
        )
    orig_id, dest_id = origin.place_id, destination.place_id
    if requested == "suggest":
        for mode in ("car", "motorbike", "coach", "train", "flight"):
            if catalog.intercity_route(orig_id, dest_id, mode):
                mode_display = vi_mode_label(mode) if is_live else f"'{mode}'"
                return ModeSelection(
                    requested_mode=requested,
                    selected_mode=mode,
                    route_support="supported",
                    reason=f"Đề xuất {mode_display} vì {data_label} có thời gian tuyến cho mode này."
                    if not is_live
                    else f"Đề xuất {mode_display} vì {data_label} hỗ trợ định tuyến cho chặng này.",
                )
        return ModeSelection(
            requested_mode=requested,
            selected_mode="car",
            route_support="unavailable",
            reason=(
                "Dữ liệu tuyến OpenRouteService chưa có tuyến liên vùng; tạm hiển thị Ô tô, chưa xác minh."
                if is_live
                else f"{data_label.capitalize()} không có tuyến liên vùng; tạm hiển thị ô tô, chưa xác minh."
            ),
        )
    supported = catalog.intercity_route(orig_id, dest_id, requested) is not None
    req_display = vi_mode_label(requested, request.transport.intercity.label)
    if is_live:
        if supported:
            reason = (
                f"Phương tiện {req_display} do người dùng chọn; thời gian di chuyển ước tính từ "
                f"{data_label}."
            )
        elif requested == "motorbike":
            reason = (
                "Phương tiện Xe máy do người dùng chọn; OpenRouteService chưa hỗ trợ định tuyến "
                "riêng cho xe máy, dùng tham khảo đường bộ để ước tính khung giờ."
            )
        else:
            reason = (
                f"Phương tiện {req_display} do người dùng chọn; chưa có lịch chạy trực tuyến, "
                "dùng bến/ga/sân bay và khung giờ tham khảo."
            )
    else:
        reason = (
            f"Phương tiện do người dùng chọn; thời gian là ước tính tuyến từ {data_label}."
            if supported
            else f"Phương tiện do người dùng chọn; {data_label} chưa có thời gian cho mode này."
        )
    return ModeSelection(
        requested_mode=requested,
        selected_mode=requested,
        route_support="supported" if supported else "unavailable",
        reason=reason,
    )


def select_local_mode(
    catalog: PlaceCatalog,
    request: PlanRequestV2,
    destination: ResolvedPlaceV2,
) -> ModeSelection:
    """Resolve local transport preference at the destination area."""
    requested = request.transport.local.preference
    is_live = catalog.data_mode == "live"
    area = destination.place_id
    data_label = "dữ liệu mẫu" if catalog.data_mode == "fixture" else "dữ liệu tuyến OpenRouteService"
    if requested == "motorbike" and getattr(catalog, "scooter", None):
        data_label = "Valhalla (xe máy)"
    has_point_route = callable(getattr(catalog, "point_route", None))
    supported_point_modes: set[str] = set()
    if has_point_route:
        _, local_caps = catalog.capabilities()
        supported_point_modes = {m.mode for m in local_caps if m.capability == "supported"}

    def _local_supported(mode: str) -> bool:
        if has_point_route:
            return mode in supported_point_modes
        return catalog.local_route(area, mode) is not None

    if requested == "suggest":
        mode_order = ("car", "motorbike", "walk") if is_live else ("walk", "motorbike", "car")
        for mode in mode_order:
            if _local_supported(mode):
                return ModeSelection(
                    requested_mode=requested,
                    selected_mode=mode,
                    route_support="supported",
                    reason=(
                        f"Đề xuất '{mode}' vì dữ liệu mẫu có thời gian nội vùng."
                        if not is_live
                        else f"Đề xuất {vi_mode_label(mode)} vì {data_label} hỗ trợ định tuyến nội vùng."
                    ),
                )
        return ModeSelection(
            requested_mode=requested,
            selected_mode="car",
            route_support="unavailable",
            reason=(
                "Dữ liệu mẫu không có thời gian nội vùng; tạm hiển thị ô tô, chưa xác minh."
                if not is_live
                else f"{data_label.capitalize()} chưa có thời gian nội vùng; tạm hiển thị Ô tô, chưa xác minh."
            ),
        )
    supported = _local_supported(requested)
    req_display = vi_mode_label(requested, request.transport.local.label)
    if not is_live:
        reason = (
            "Phương tiện tại chỗ do người dùng chọn; dùng thời gian nội vùng của dữ liệu mẫu."
            if supported
            else "Phương tiện tại chỗ do người dùng chọn; dữ liệu mẫu chưa có thời gian."
        )
    else:
        reason = (
            f"Phương tiện tại chỗ {req_display} do người dùng chọn; dùng {data_label}."
            if supported
            else (
                f"Phương tiện tại chỗ {req_display} do người dùng chọn; {data_label} chưa hỗ trợ "
                "định tuyến tự động cho phương tiện này."
            )
        )
    return ModeSelection(
        requested_mode=requested,
        selected_mode=requested,
        route_support="supported" if supported else "unavailable",
        reason=reason,
    )


def rank_and_lock_pois(
    pois: list[CatalogPoi],
    interests: list[str],
    *,
    max_candidates: int | None = None,
) -> tuple[list[CatalogPoi], dict[str, MinuteRange]]:
    """Rank POIs by user interest match and lock each POI's visit_minutes_range."""
    interest_set = set(interests)
    ranked = sorted(
        pois, key=lambda poi: (-poi.preference_score, -len(interest_set & set(poi.categories)))
    )
    if max_candidates is not None:
        ranked = ranked[:max_candidates]
    registry: dict[str, MinuteRange] = {}
    for poi in pois:
        rng = poi.visit_minutes_range
        if rng.lower < 1 or rng.lower > rng.upper:
            rng = DEFAULT_POI_VISIT_RANGE
        registry[poi.poi_id] = MinuteRange(lower=rng.lower, upper=rng.upper)
    return ranked, registry


class DayScheduler:
    """Schedules daily stops, anchors, breaks, and legs with conservative clock rules.

    Parameters
    ----------
    catalog:
        PlaceCatalog providing resolved places, POIs, and route durations.
    max_pois_per_day:
        Upper bound on POIs considered per day (default 3).
    adaptive_trim:
        When True, if a day's assigned POIs exceed the day window or daily travel cap,
        the scheduler reorders or drops trailing POIs on that day so the schedule fits
        within the time budget—without ever setting a POI's visit_minutes to 0 or below
        its locked minimum, and without ever altering the requested day count or anchors.
        When False, keeps the fixed round-robin assignment for exact snapshot compatibility.
    """

    def __init__(
        self,
        catalog: PlaceCatalog,
        *,
        max_pois_per_day: int = MAX_POIS_PER_DAY,
        adaptive_trim: bool = False,
    ) -> None:
        self.catalog = catalog
        self.max_pois_per_day = max_pois_per_day
        self.adaptive_trim = adaptive_trim

    def schedule(
        self,
        request: PlanRequestV2,
        *,
        origin: ResolvedPlaceV2 | None = None,
        destination: ResolvedPlaceV2 | None = None,
        transport: TransportSelection | None = None,
        candidate_pois: list[CatalogPoi] | None = None,
    ) -> TimelineScheduleResult:
        """Build the daily itinerary and evaluate timeline constraints."""
        resolved_origin = origin or self.catalog.resolve(request.origin, field="origin")
        resolved_dest = destination or self.catalog.resolve(
            request.destination, field="destination"
        )
        same_place = resolved_origin.place_id == resolved_dest.place_id
        selected_transport = transport or TransportSelection(
            intercity=select_intercity_mode(self.catalog, request, resolved_origin, resolved_dest),
            local=select_local_mode(self.catalog, request, resolved_dest),
        )

        raw_pois = (
            candidate_pois
            if candidate_pois is not None
            else self.catalog.list_pois(resolved_dest.place_id)
        )
        ranked_pois, poi_registry = rank_and_lock_pois(
            raw_pois,
            list(request.interests),
            max_candidates=request.days * self.max_pois_per_day,
        )

        ctx = _ScheduleContext(
            catalog=self.catalog,
            request=request,
            origin=resolved_origin,
            destination=resolved_dest,
            same_place=same_place,
            transport=selected_transport,
            poi_registry=poi_registry,
            ranked_pois=ranked_pois,
            adaptive_trim=self.adaptive_trim,
            max_pois_per_day=self.max_pois_per_day,
        )
        return ctx.build()

    def schedule_day_plan(
        self,
        request: PlanRequestV2,
        *,
        origin: ResolvedPlaceV2,
        destination: ResolvedPlaceV2,
        transport: TransportSelection,
        ranked_pois: list[CatalogPoi],
        poi_registry: dict[str, MinuteRange],
        day_specs: list[list[PlannedPoiSpec]],
    ) -> TimelineScheduleResult:
        """Materialize an explicit per-day POI plan with conservative clocks and anchors.

        Used by LLMPlanningAgentV2 (SCRUM-28) so LLM proposals share the exact same anchor,
        break, route-lookup, and conservative clock (`departure + upper + buffer`) semantics as
        the heuristic scheduler, while preserving any out-of-context POI IDs or out-of-range
        dwell values so PlanValidatorV2 independently catches and rejects them.
        """
        same_place = origin.place_id == destination.place_id
        ctx = _ScheduleContext(
            catalog=self.catalog,
            request=request,
            origin=origin,
            destination=destination,
            same_place=same_place,
            transport=transport,
            poi_registry=poi_registry,
            ranked_pois=ranked_pois,
            adaptive_trim=self.adaptive_trim,
        )
        return ctx.build_from_day_specs(day_specs)


class _ScheduleContext:
    def __init__(
        self,
        *,
        catalog: PlaceCatalog,
        request: PlanRequestV2,
        origin: ResolvedPlaceV2,
        destination: ResolvedPlaceV2,
        same_place: bool,
        transport: TransportSelection,
        poi_registry: dict[str, MinuteRange],
        ranked_pois: list[CatalogPoi],
        adaptive_trim: bool,
        max_pois_per_day: int = MAX_POIS_PER_DAY,
    ) -> None:
        self.catalog = catalog
        self.request = request
        self.origin = origin
        self.destination = destination
        self.same_place = same_place
        self.transport = transport
        self.poi_registry = poi_registry
        self.ranked_pois = ranked_pois
        self.adaptive_trim = adaptive_trim
        self.max_pois_per_day = max_pois_per_day

        self.geo_source_ids = sorted({*origin.source_ids, *destination.source_ids})
        self.source_ids: set[str] = set(self.geo_source_ids)
        self.data_label = "dữ liệu mẫu" if catalog.data_mode == "fixture" else "nguồn tra cứu"
        self.assumptions: dict[str, Assumption] = {}
        self.warnings: list[WarningV2] = []
        self.violations: list[Violation] = []
        self.unknowns: list[UnknownRequirement] = []
        self.explanations: list[Explanation] = []
        self.scheduled_pois: list[CatalogPoi] = []
        self.dropped_poi_ids: list[str] = []
        self.travel_minutes_upper: int | None = None

    def _assume(self, assumption_id: str, kind: str, text: str, sources=()) -> str:
        self.source_ids.update(sources)
        self.assumptions.setdefault(
            assumption_id,
            Assumption(assumption_id=assumption_id, kind=kind, text=text, source_ids=list(sources)),
        )
        return assumption_id

    def _anchor(
        self,
        stop_id: str,
        kind: str,
        place: ResolvedPlaceV2,
        *,
        role: str | None = None,
    ) -> dict:
        is_live = self.catalog.data_mode == "live"
        display_place = vi_place_display_name(place.name) if is_live else place.name
        assumption_ids = []
        if kind == "stay_area_anchor":
            assumption_ids.append(
                self._assume(
                    "A-STAY-AREA",
                    "stay_area",
                    f"Khu vực lưu trú dùng tọa độ đại diện của {display_place}; chưa chọn chỗ nghỉ "
                    "thực.",
                    list(place.source_ids),
                )
            )
        if (
            is_live
            and kind in ("origin_anchor", "destination_anchor")
            and not self.same_place
            and self.transport.intercity.selected_mode in ("coach", "train", "flight")
        ):
            assumption_ids.append(
                self._assume(
                    "A-HUB-REF",
                    "access",
                    "Điểm đón/trả (bến xe, nhà ga, sân bay) là đầu mối tham khảo tại địa phương; "
                    "xác nhận điểm đón chính xác với nhà vận chuyển khi đặt vé.",
                    [SOURCE_VN_HUB_REF],
                )
            )

        coords = place.coordinates
        if is_live and role is not None:
            partner = self.destination if place.place_id == self.origin.place_id else self.origin
            if kind == "destination_anchor" and not self.same_place:
                hub = resolve_hub(
                    display_place,
                    place.province,
                    self.transport.intercity.selected_mode,
                    partner_coords=partner.coordinates,
                )
                if hub.hub_coordinates is not None:
                    coords = hub.hub_coordinates
            name = build_live_anchor_name(
                role=role,
                place=place,
                intercity_mode=self.transport.intercity.selected_mode,
                intercity_label=self.request.transport.intercity.label,
                partner_place=partner,
            )
        else:
            name = place.name

        return {
            "stop_id": stop_id,
            "kind": kind,
            "place_id": place.place_id,
            "name": name,
            "coordinates": coords,
            "visit_minutes": 0,
            "source_ids": list(place.source_ids),
            "assumption_ids": assumption_ids,
            "_location": place.place_id,
        }

    @staticmethod
    def _live_target_dwell(
        poi: CatalogPoi,
        day_poi_count: int,
        *,
        is_return_day: bool = False,
    ) -> int:
        norm = normalize(poi.name)
        if any(
            kw in norm
            for kw in (
                "khu du lich",
                "trang an",
                "tam coc",
                "bai dinh",
                "ngu hanh son",
                "rung dua",
                "co do hoa lu",
                "thien vien",
                "lang du lich",
                "ba na",
                "fansipan",
                "dai noi",
            )
        ):
            target = 120 if day_poi_count <= 1 else 105
        elif any(kw in norm for kw in ("bao tang", "pho co", "hang mua", "lang gom", "bai bien", "bien ")):
            target = 105 if day_poi_count <= 1 else 90
        elif any(kw in norm for kw in ("nha co", "cho noi", "thanh dien hai")):
            target = 75
        elif any(kw in norm for kw in ("cho ", "chua ong", "chua cau", "hoi quan", "nha tho")):
            target = 60
        elif any(kw in norm for kw in ("cau ", "tuong ")):
            target = 45
        elif day_poi_count <= 1:
            target = 105
        else:
            target = 75 if ({"nature", "culture", "adventure"} & set(poi.categories)) else 60

        if is_return_day and day_poi_count == 2:
            return max(target, 60 if "cau rong" in norm else 75)
        return target

    def _poi_stop(
        self,
        stop_id: str,
        poi: CatalogPoi,
        *,
        day_poi_count: int = 2,
        is_return_day: bool = False,
    ) -> dict:
        self.source_ids.update(poi.source_ids)
        locked_range = self.poi_registry.get(poi.poi_id, poi.visit_minutes_range)
        # Never allow 0-minute POI visits; always respect locked minimum.
        if self.catalog.data_mode == "live":
            target = self._live_target_dwell(
                poi, day_poi_count, is_return_day=is_return_day
            )
            visit_minutes = min(locked_range.upper, max(locked_range.lower, target))
        else:
            visit_minutes = max(1, locked_range.lower)
        dwell = self._assume(
            "A-DWELL",
            "timing",
            poi.visit_minutes_note
            or "Thời lượng tham quan lấy từ dữ liệu mẫu dạng {n,n}; không xác nhận thời lượng thực.",
            list(poi.source_ids),
        )
        assumption_ids = []
        if poi.opening_hours is None:
            access = self._assume(
                "A-ACCESS",
                "access",
                f"Giả định POI tiếp cận được trong giờ đặt lịch; {self.data_label} không có giờ mở "
                "cửa.",
                list(poi.source_ids),
            )
            assumption_ids.append(access)
        assumption_ids.append(dwell)
        return {
            "stop_id": stop_id,
            "kind": "poi",
            "poi_id": poi.poi_id,
            "name": poi.name,
            "coordinates": poi.coordinates,
            "visit_minutes": visit_minutes,
            "visit_minutes_range": locked_range,
            "opening_hours": poi.opening_hours,
            "source_ids": list(poi.source_ids),
            "assumption_ids": assumption_ids,
            "_location": poi.poi_id,
        }

    def _break_stop(self, stop_id: str, ref: dict) -> dict:
        minutes = self.request.constraints.min_break_minutes_per_day
        is_live = self.catalog.data_mode == "live"
        note = self._assume(
            "A-BREAK",
            "timing",
            f"Nghỉ/ăn uống {minutes} phút tại cùng khu vực điểm trước; không tự chọn quán cụ thể.",
        )
        label_prefix = "Nghỉ trưa & ăn uống gần" if is_live else "Nghỉ và ăn uống gần"
        return {
            "stop_id": stop_id,
            "kind": "break",
            "location_ref_stop_id": ref["stop_id"],
            "name": f"{label_prefix} {ref['name']}",
            "visit_minutes": minutes,
            "assumption_ids": [note],
            "_coordinates": ref.get("coordinates"),
            "_location": ref["_location"],
        }

    def _day_stops(self, day: int, day_pois: list[CatalogPoi]) -> list[dict]:
        prefix = f"D{day}-S"
        stops: list[dict] = []
        is_live = self.catalog.data_mode == "live"

        def add(builder, *args, **kwargs):
            stops.append(builder(f"{prefix}{len(stops) + 1}", *args, **kwargs))

        if day == 1:
            if self.same_place:
                add(self._anchor, "origin_anchor", self.origin, role="same_place_origin")
            else:
                add(self._anchor, "origin_anchor", self.origin, role="outbound_origin")
                add(self._anchor, "destination_anchor", self.destination, role="outbound_dest")
        else:
            add(self._anchor, "stay_area_anchor", self.destination, role="stay_checkout")

        if is_live and (day > 1 or self.same_place) and len(day_pois) >= 2 and (
            to_minutes(self.request.constraints.day_start) <= 9 * 60 + 30
        ):
            break_after_index = 1
        else:
            break_after_index = 0

        is_return_day = (
            day == self.request.days
            and self.request.trip_type == "round_trip"
            and not self.same_place
        )
        for index, poi in enumerate(day_pois):
            add(
                self._poi_stop,
                poi,
                day_poi_count=len(day_pois),
                is_return_day=is_return_day,
            )
            if index == break_after_index and self.request.constraints.min_break_minutes_per_day > 0:
                add(self._break_stop, stops[-1])

        if day < self.request.days:
            add(self._anchor, "stay_area_anchor", self.destination, role="stay_checkin")
        elif self.request.trip_type == "round_trip":
            if self.same_place:
                add(self._anchor, "origin_anchor", self.origin, role="same_place_end")
            else:
                add(self._anchor, "destination_anchor", self.destination, role="return_dest")
                add(self._anchor, "origin_anchor", self.origin, role="return_origin")
        else:
            end_role = "same_place_end"
            add(self._anchor, "destination_anchor", self.destination, role=end_role)
        return stops

    def _leg(self, leg_id: str, start: dict, end: dict) -> dict:
        local = self.transport.local.selected_mode
        leg = {"leg_id": leg_id, "from_stop_id": start["stop_id"], "to_stop_id": end["stop_id"]}
        if start["_location"] == end["_location"]:
            same = self._assume(
                "A-SAME-LOCATION",
                "timing",
                "Hai điểm liên tiếp cùng vị trí; không phát sinh di chuyển (same_location).",
            )
            return leg | {
                "scope": "local",
                "mode": local,
                "route_support": "supported",
                "distance_meters": 0,
                "duration": {"lower": 0, "upper": 0},
                "buffer_minutes": 0,
                "source_ids": [],
                "assumption_ids": [same],
            }
        places = {start["_location"], end["_location"]}
        intercity = not self.same_place and places == {
            self.origin.place_id,
            self.destination.place_id,
        }
        used_point_route = False
        if intercity:
            mode = self.transport.intercity.selected_mode
            route = self.catalog.intercity_route(start["_location"], end["_location"], mode)
        else:
            mode = local
            point_router = getattr(self.catalog, "point_route", None)
            start_coords = start.get("coordinates") or start.get("_coordinates")
            end_coords = end.get("coordinates") or end.get("_coordinates")
            if callable(point_router) and start_coords is not None and end_coords is not None:
                route = point_router(start_coords, end_coords, mode)
                used_point_route = True
            else:
                route = self.catalog.local_route(self.destination.place_id, mode)
        buffer = self.request.constraints.transfer_buffer_minutes
        assumption_ids = [
            self._assume(
                "A-BUFFER",
                "timing",
                f"Dành thêm {buffer} phút mỗi chặng có di chuyển; dùng cận trên thời gian tuyến.",
            )
        ]
        if (
            not intercity
            and not used_point_route
            and (route is not None or self.catalog.data_mode == "fixture")
        ):
            local_sources = list(route.source_ids) if route is not None else [SOURCE_ROUTE]
            assumption_ids.append(
                self._assume(
                    "A-LOCAL-AREA",
                    "timing",
                    "Mọi chặng nội vùng trong dữ liệu mẫu dùng cùng một khoảng thời gian điển "
                    "hình của khu vực; không phải tuyến thật.",
                    local_sources,
                )
            )
        leg |= {
            "scope": "intercity" if intercity else "local",
            "mode": mode,
            "buffer_minutes": buffer,
            "assumption_ids": assumption_ids,
        }
        if route is None:
            return leg | {
                "route_support": "unavailable",
                "distance_meters": None,
                "duration": None,
                "source_ids": [],
            }
        self.source_ids.update(route.source_ids)
        return leg | {
            "route_support": "supported",
            "distance_meters": route.distance_meters,
            "route_polyline": route.route_polyline,
            "duration": route.duration_minutes.model_dump(),
            "source_ids": list(route.source_ids),
        }

    def _poi_stop_from_spec(self, stop_id: str, spec: PlannedPoiSpec) -> dict:
        if spec.catalog_poi is None:
            # Ungrounded / hallucinated POI ID preserved for independent PlanValidatorV2 rejection.
            visit_minutes = max(0, spec.visit_minutes if spec.visit_minutes is not None else 60)
            return {
                "stop_id": stop_id,
                "kind": "poi",
                "poi_id": spec.poi_id,
                "name": spec.poi_id,
                "coordinates": None,
                "visit_minutes": visit_minutes,
                "visit_minutes_range": None,
                "opening_hours": spec.opening_hours,
                "source_ids": [],
                "assumption_ids": [],
                "_location": spec.poi_id,
            }
        stop = self._poi_stop(stop_id, spec.catalog_poi)
        if spec.visit_minutes is not None:
            stop["visit_minutes"] = max(0, spec.visit_minutes)
        if spec.opening_hours is not None and self.catalog.data_mode != "live":
            stop["opening_hours"] = spec.opening_hours
        if self.catalog.data_mode == "live":
            stop["purpose"] = spec.purpose or "visit"
            stop["meal_slot"] = spec.meal_slot
        return stop

    def _day_stops_from_specs(
        self, day: int, total_days: int, day_specs: list[PlannedPoiSpec]
    ) -> list[dict]:
        prefix = f"D{day}-S"
        stops: list[dict] = []
        is_live = self.catalog.data_mode == "live"

        def add(builder, *args, **kwargs):
            stops.append(builder(f"{prefix}{len(stops) + 1}", *args, **kwargs))

        if day == 1:
            if self.same_place:
                add(self._anchor, "origin_anchor", self.origin, role="same_place_origin")
            else:
                add(self._anchor, "origin_anchor", self.origin, role="outbound_origin")
                add(self._anchor, "destination_anchor", self.destination, role="outbound_dest")
        else:
            add(self._anchor, "stay_area_anchor", self.destination, role="stay_checkout")

        if is_live and (day > 1 or self.same_place) and len(day_specs) >= 2 and (
            to_minutes(self.request.constraints.day_start) <= 9 * 60 + 30
        ):
            break_after_index = 1
        else:
            break_after_index = 0

        # Initial model proposals have no purpose yet. They still need the same
        # bounded opening wait as enriched visits, before independent validation.
        if is_live and day_specs:
            self._time_activities(day, stops, day_specs, break_after_index)
        else:
            for index, spec in enumerate(day_specs):
                add(self._poi_stop_from_spec, spec)
                if index == break_after_index and self.request.constraints.min_break_minutes_per_day > 0:
                    add(self._break_stop, stops[-1])

        if day < total_days:
            add(self._anchor, "stay_area_anchor", self.destination, role="stay_checkin")
        elif self.request.trip_type == "round_trip":
            if self.same_place:
                add(self._anchor, "origin_anchor", self.origin, role="same_place_end")
            else:
                add(self._anchor, "destination_anchor", self.destination, role="return_dest")
                add(self._anchor, "origin_anchor", self.origin, role="return_origin")
        else:
            add(self._anchor, "destination_anchor", self.destination, role="same_place_end")
        return stops

    def _time_activities(
        self, day: int, stops: list[dict], specs: list[PlannedPoiSpec], break_after: int
    ) -> None:
        """Insert explicit rest at the preceding location. Routes reuse the directed cache."""
        start = to_minutes(self.request.constraints.day_start)
        _, _, clock, _, _, _ = self._simulate_day_stops(day, stops, start)
        minimum = self.request.constraints.min_break_minutes_per_day
        rest_after = next(
            (i for i, s in enumerate(specs) if s.meal_slot == "lunch"),
            min(break_after, len(specs) - 1),
        )

        def rest(minutes: int, label: str) -> None:
            nonlocal clock, minimum
            if minutes <= 0:
                return
            previous = stops[-1]
            if previous["kind"] == "break":
                previous["visit_minutes"] += minutes
            else:
                stops.append({
                    "kind": "break",
                    "stop_id": f"D{day}-S{len(stops)+1}",
                    "name": label,
                    "location_ref_stop_id": previous["stop_id"],
                    "visit_minutes": minutes,
                    "_coordinates": previous.get("coordinates"),
                    "_location": previous["_location"],
                })
            minimum = max(0, minimum - minutes)
            if clock is not None:
                clock += minutes

        for i, spec in enumerate(specs):
            stop = self._poi_stop_from_spec("pending", spec)
            leg = self._leg("preview", stops[-1], stop)
            if clock is not None and leg["duration"] is not None:
                travel = leg["duration"]["upper"] + leg["buffer_minutes"]
                slot = spec.meal_slot or spec.purpose
                earliest = ACTIVITY_WINDOWS.get(slot, (0, 0))[0]
                opening = parse_opening_hours(stop.get("opening_hours"))
                if opening:
                    earliest = max(earliest, opening[0])
                wait = earliest - clock - travel
                if 0 < wait <= 90:
                    rest(wait, "Nghỉ tại chỗ trước chặng tiếp theo")
                elif 90 < wait <= 150 and slot == "dinner":
                    rest(wait, "Tự do tại chỗ trước bữa tối · chưa có điểm dừng phù hợp")
                clock += travel + stop["visit_minutes"]
            else:
                clock = None
            stop["stop_id"] = f"D{day}-S{len(stops)+1}"
            stops.append(stop)
            if i == rest_after:
                label = "Nghỉ tại chỗ sau bữa trưa" if spec.meal_slot == "lunch" else "Nghỉ tại chỗ"
                if not any(s.meal_slot == "lunch" for s in specs) and clock is not None and 645 <= clock <= 810:
                    label = "Nghỉ và tự chọn bữa trưa tại khu vực này"
                rest(minimum, label)

    def _simulate_day_stops(
        self, day: int, stops: list[dict], day_start: int
    ) -> tuple[list[dict], list[dict], int | None, int, bool, list[str]]:
        legs = [
            self._leg(f"D{day}-L{i + 1}", a, b) for i, (a, b) in enumerate(pairwise(stops))
        ]
        clock: int | None = day_start
        stops[0]["arrival_time"] = stops[0]["departure_time"] = clock
        travel = 0
        missing_duration = False
        day_missing_legs: list[str] = []
        for leg, stop in zip(legs, stops[1:]):
            leg["departure_time"] = clock
            if leg["duration"] is None:
                day_missing_legs.append(leg["leg_id"])
                clock = None
                missing_duration = True
            else:
                leg_minutes = leg["duration"]["upper"] + leg["buffer_minutes"]
                travel += leg_minutes
                if clock is not None:
                    clock += leg_minutes
            leg["arrival_time"] = stop["arrival_time"] = clock
            if clock is not None:
                clock += stop["visit_minutes"]
            stop["departure_time"] = clock
        if self.catalog.data_mode == "live":
            is_ret = (
                day == self.request.days
                and self.request.trip_type == "round_trip"
                and not self.same_place
            )
            for idx, s in enumerate(stops):
                if s.get("kind") != "break" or not isinstance(s.get("name"), str):
                    continue
                arr_t = s.get("arrival_time")
                next_stop = stops[idx + 1] if idx + 1 < len(stops) else None
                if (
                    is_ret
                    and next_stop is not None
                    and next_stop.get("kind") == "destination_anchor"
                    and arr_t is not None
                    and arr_t >= 10 * 60 + 45
                    and s["name"].startswith("Nghỉ trưa & ăn uống gần ")
                ):
                    loc_label = s["name"][len("Nghỉ trưa & ăn uống gần ") :]
                    prefix_lbl = (
                        "Ăn trưa sớm & nghỉ ngơi trước khi ra điểm đón chiều về gần "
                        if arr_t < 11 * 60 + 30
                        else "Ăn trưa & nghỉ ngơi trước khi ra điểm đón chiều về gần "
                    )
                    s["name"] = prefix_lbl + loc_label
                elif (
                    arr_t is not None
                    and arr_t < 10 * 60 + 45
                    and s["name"].startswith("Nghỉ trưa & ăn uống")
                ):
                    s["name"] = s["name"].replace(
                        "Nghỉ trưa & ăn uống", "Nghỉ giải lao & ăn nhẹ", 1
                    )
        return stops, legs, clock, travel, missing_duration, day_missing_legs

    def _adjust_live_afternoon_beach_break(
        self, day: int, stops: list[dict], day_start: int, day_end: int
    ) -> list[dict]:
        """Extend midday break before an afternoon beach stop so travelers avoid 12:00-15:00 sun."""
        if self.catalog.data_mode != "live" or not (day > 1 or self.same_place):
            return stops
        target_break_idx = next(
            (
                i
                for i in range(len(stops) - 1)
                if stops[i].get("kind") == "break"
                and stops[i + 1].get("kind") == "poi"
                and _is_beach_name(str(stops[i + 1].get("name") or ""))
            ),
            None,
        )
        if target_break_idx is None:
            return stops

        probe = [dict(s) for s in stops]
        sim_stops, _, end_clock, _, _, _ = self._simulate_day_stops(day, probe, day_start)
        arr_beach = sim_stops[target_break_idx + 1].get("arrival_time")
        if arr_beach is None or end_clock is None or not (11 * 60 + 30 <= arr_beach < 15 * 60):
            return stops

        target_arr = 15 * 60 + 15
        max_extra = (day_end - 15) - end_clock
        beach_stop = sim_stops[target_break_idx + 1]
        opening = parse_opening_hours(beach_stop.get("opening_hours"))
        if opening is not None:
            max_extra = min(max_extra, opening[1] - (arr_beach + beach_stop["visit_minutes"]))
        extra_wait = min(target_arr - arr_beach, max_extra)
        if extra_wait < 30:
            return stops

        adjusted = [dict(s) for s in stops]
        adjusted[target_break_idx]["visit_minutes"] += extra_wait
        ref_name = (
            adjusted[target_break_idx - 1]["name"]
            if target_break_idx > 0
            else self.destination.name
        )
        adjusted[target_break_idx]["name"] = (
            f"Nghỉ trưa, ăn uống & nghỉ tránh nắng buổi trưa (gần {ref_name} / tại khách sạn)"
        )
        return adjusted

    def _insert_opening_wait_breaks(
        self, day: int, stops: list[dict], day_start: int
    ) -> list[dict]:
        """Represent waiting before a POI's opening_hours as a break stop so clocks stay consistent."""
        out: list[dict] = [dict(stops[0])]
        clock: int | None = day_start + out[0]["visit_minutes"]
        for raw_stop in stops[1:]:
            stop = dict(raw_stop)
            prev = out[-1]
            probe_leg = self._leg("D-PROBE", prev, stop)
            if probe_leg["duration"] is None or clock is None:
                clock = None
                out.append(stop)
                continue
            arr = clock + probe_leg["duration"]["upper"] + probe_leg["buffer_minutes"]
            if stop.get("kind") == "poi":
                opening = parse_opening_hours(stop.get("opening_hours"))
                if opening is not None and arr < opening[0]:
                    wait_min = opening[0] - arr
                    if prev.get("kind") == "break":
                        prev["visit_minutes"] += wait_min
                    else:
                        wait_note = self._assume(
                            "A-BREAK-WAIT",
                            "timing",
                            "Chèn khoảng nghỉ chờ điểm tham quan đến giờ mở cửa thực tế.",
                        )
                        out.append(
                            {
                                "stop_id": "TEMP",
                                "kind": "break",
                                "location_ref_stop_id": prev["stop_id"],
                                "name": f"Nghỉ chờ mở cửa {stop['name']}",
                                "visit_minutes": wait_min,
                                "assumption_ids": [wait_note],
                                "_coordinates": prev.get("coordinates") or prev.get("_coordinates"),
                                "_location": prev["_location"],
                            }
                        )
                    arr = opening[0]
            clock = arr + stop["visit_minutes"]
            out.append(stop)

        # Re-number stop IDs cleanly and update break references.
        for idx, item in enumerate(out):
            item["stop_id"] = f"D{day}-S{idx + 1}"
            if item.get("kind") == "break" and idx > 0:
                item["location_ref_stop_id"] = out[idx - 1]["stop_id"]
        return out

    def _simulate_day(
        self, day: int, day_pois: list[CatalogPoi], day_start: int, day_end: int | None = None
    ) -> tuple[list[dict], list[dict], int | None, int, bool, list[str]]:
        stops = self._day_stops(day, day_pois)
        stops = self._insert_opening_wait_breaks(day, stops, day_start)
        resolved_end = (
            day_end if day_end is not None else to_minutes(self.request.constraints.day_end)
        )
        stops = self._adjust_live_afternoon_beach_break(day, stops, day_start, resolved_end)
        return self._simulate_day_stops(day, stops, day_start)

    def _fits_day_constraints(
        self, end_clock: int | None, travel: int, day_end: int
    ) -> bool:
        max_travel = self.request.constraints.max_daily_travel_minutes
        if travel > max_travel:
            return False
        return not (end_clock is not None and end_clock > day_end)

    def _select_day_pois_adaptively(
        self,
        day: int,
        initial_pois: list[CatalogPoi],
        day_start: int,
        day_end: int,
    ) -> tuple[list[CatalogPoi], list[str]]:
        """Reorder or drop trailing POIs when a day is too dense, without shrinking dwell to 0."""
        if not initial_pois or not self.adaptive_trim:
            return initial_pois, []

        _, _, end_clock, travel, _, _ = self._simulate_day(day, initial_pois, day_start)
        if self._fits_day_constraints(end_clock, travel, day_end):
            return initial_pois, []

        interests = set(self.request.interests)
        # Reorder candidates: keep highest interest match first, tie-break by shorter visit duration
        ordered = sorted(
            initial_pois,
            key=lambda p: (
                -p.preference_score, -len(interests & set(p.categories)), p.visit_minutes_range.lower
            ),
        )

        # Try progressively smaller subsets from ordered list down to 1 POI
        for count in range(len(ordered), 0, -1):
            candidate = ordered[:count]
            _, _, cand_clock, cand_travel, _, _ = self._simulate_day(day, candidate, day_start)
            if self._fits_day_constraints(cand_clock, cand_travel, day_end):
                kept_ids = {p.poi_id for p in candidate}
                dropped = [p.poi_id for p in initial_pois if p.poi_id not in kept_ids]
                return candidate, dropped

        # Try each individual POI in case a shorter-dwell POI fits alone
        for poi in sorted(initial_pois, key=lambda p: p.visit_minutes_range.lower):
            candidate = [poi]
            _, _, cand_clock, cand_travel, _, _ = self._simulate_day(day, candidate, day_start)
            if self._fits_day_constraints(cand_clock, cand_travel, day_end):
                dropped = [p.poi_id for p in initial_pois if p.poi_id != poi.poi_id]
                return candidate, dropped

        # Even 1 POI cannot fit (e.g., mandatory intercity legs alone exceed day window).
        # Keep the top POI with its full locked visit duration (never 0) so violations are reported.
        best_single = [ordered[0]]
        dropped = [p.poi_id for p in initial_pois if p.poi_id != ordered[0].poi_id]
        return best_single, dropped

    def _check_day(self, day: int, end_clock: int | None, travel: int, day_end: int) -> None:
        constraints = self.request.constraints
        if end_clock is not None and end_clock > day_end:
            self.violations.append(
                Violation(
                    code="DAY_WINDOW_EXCEEDED",
                    affected_refs=[f"D{day}"],
                    observed={"end_time_minutes": end_clock},
                    limit={"day_end": constraints.day_end},
                    message=f"Ngày {day} kết thúc sau {constraints.day_end}.",
                )
            )
        if travel > constraints.max_daily_travel_minutes:
            self.violations.append(
                Violation(
                    code="DAILY_TRAVEL_CAP_EXCEEDED",
                    affected_refs=[f"D{day}"],
                    observed={"known_travel_minutes_upper": travel},
                    limit={"max_daily_travel_minutes": constraints.max_daily_travel_minutes},
                    message=f"Các chặng đã có dữ liệu của ngày {day} vượt giới hạn di chuyển "
                    "theo cận trên.",
                )
            )

    def _report_gaps(
        self, missing_legs: list[str], empty_days: list[str], trimmed_pois: list[str]
    ) -> None:
        if missing_legs:
            self.warnings.append(
                WarningV2(
                    code="ROUTE_MODE_UNSUPPORTED",
                    message="Chưa có thời gian di chuyển cho phương tiện đã chọn ở một số chặng; "
                    "giờ phụ thuộc các chặng này để trống.",
                    affected_refs=missing_legs,
                )
            )
            self.unknowns.append(
                UnknownRequirement(
                    code="ROUTE_DURATION_MISSING",
                    affected_refs=missing_legs,
                    requirement="Thời gian chặng theo đúng phương tiện đã chọn.",
                    message="Không lấy thời gian ô tô thay cho phương tiện khác.",
                )
            )
            self._road_reference()
        if empty_days:
            self.warnings.append(
                WarningV2(
                    code="INSUFFICIENT_POI",
                    message="Chưa đủ địa điểm có nguồn để lấp đầy tất cả các ngày.",
                    affected_refs=empty_days,
                )
            )
        if trimmed_pois:
            self.warnings.append(
                WarningV2(
                    code="POI_TRIMMED_FOR_TIME",
                    message="Đã giảm bớt điểm tham quan để lịch nằm trong khung giờ hoạt động và "
                    "giới hạn di chuyển mà không ép thời gian tham quan về 0 phút.",
                    affected_refs=trimmed_pois,
                )
            )

    def _road_reference(self) -> RouteEstimate | None:
        mode = self.transport.intercity.selected_mode
        if self.same_place or mode == "car" or self.transport.intercity.route_support != (
            "unavailable"
        ):
            return None
        car = self.catalog.intercity_route(self.origin.place_id, self.destination.place_id, "car")
        if car is None:
            return None
        self.source_ids.update(car.source_ids)
        mode_label = (
            vi_mode_label(mode, self.request.transport.intercity.label)
            if self.catalog.data_mode == "live"
            else f"'{mode}'"
        )
        self.explanations.append(
            Explanation(
                explanation_id="E-ROAD-REF",
                text=(
                    f"Tham khảo đường bộ bằng ô tô: khoảng {car.distance_meters // 1000} km, "
                    f"{car.duration_minutes.lower}–{car.duration_minutes.upper} phút. Số liệu "
                    f"này không dùng làm thời gian của {mode_label}."
                ),
                source_ids=list(car.source_ids),
            )
        )
        return car

    def _add_live_transport_explanation(self, days: list[ItineraryDayV2]) -> None:
        """Add clear Vietnamese hub, mode, and reference timing guidance in live mode."""
        if self.catalog.data_mode != "live" or not days:
            return
        outbound_leg = next(
            (leg for leg in days[0].legs if leg.scope == "intercity"),
            None,
        )
        return_leg = next(
            (leg for leg in reversed(days[-1].legs) if leg.scope == "intercity"),
            None,
        )
        road_ref = None
        if (
            not self.same_place
            and self.transport.intercity.selected_mode != "car"
            and self.transport.intercity.route_support == "unavailable"
        ):
            road_ref = self.catalog.intercity_route(
                self.origin.place_id, self.destination.place_id, "car"
            )
        guide_text = estimate_reference_transit_guide(
            origin=self.origin,
            destination=self.destination,
            same_place=self.same_place,
            transport=self.transport,
            intercity_label=self.request.transport.intercity.label,
            local_label=self.request.transport.local.label,
            day_start=self.request.constraints.day_start,
            outbound_dep=outbound_leg.departure_time if outbound_leg else None,
            outbound_arr=outbound_leg.arrival_time if outbound_leg else None,
            outbound_distance_m=outbound_leg.distance_meters if outbound_leg else None,
            return_dep=return_leg.departure_time if return_leg else None,
            return_arr=return_leg.arrival_time if return_leg else None,
            road_reference=road_ref,
            trip_type=self.request.trip_type,
        )
        exp_sources: list[str] = [*self.geo_source_ids]
        if not self.same_place:
            self.source_ids.add(SOURCE_VN_HUB_REF)
            exp_sources.append(SOURCE_VN_HUB_REF)
        if outbound_leg and outbound_leg.source_ids:
            exp_sources.extend(outbound_leg.source_ids)
        if road_ref and road_ref.source_ids:
            self.source_ids.update(road_ref.source_ids)
            exp_sources.extend(road_ref.source_ids)
        dedup_sources = list(dict.fromkeys(exp_sources))
        if (
            not self.same_place
            and outbound_leg is not None
            and outbound_leg.route_support == "unavailable"
        ):
            projected_note = build_projected_day_schedule_note(
                day_stops=days[0].stops,
                day_legs=days[0].legs,
                origin=self.origin,
                destination=self.destination,
                mode=self.transport.intercity.selected_mode,
                day_start=self.request.constraints.day_start,
                road_reference=road_ref,
                trip_type=self.request.trip_type,
            )
            if projected_note:
                self.explanations.insert(
                    0,
                    Explanation(
                        explanation_id="E-TIMING-GUIDE",
                        text=projected_note,
                        source_ids=dedup_sources,
                    ),
                )
        day1_end = (
            to_minutes(days[0].stops[-1].arrival_time)
            if days and days[0].stops and days[0].stops[-1].arrival_time
            else None
        )
        practical_tips = build_practical_trip_tips(
            destination_name=self.destination.name,
            intercity_mode=self.transport.intercity.selected_mode,
            local_mode=self.transport.local.selected_mode,
            scheduled_poi_names=[p.name for p in self.scheduled_pois],
            day1_end_clock=day1_end,
            day_start=self.request.constraints.day_start,
        )
        if practical_tips:
            self.explanations.append(
                Explanation(
                    explanation_id="E-PRACTICAL-TIPS",
                    text=practical_tips,
                    source_ids=dedup_sources,
                )
            )
        self.explanations.insert(
            0,
            Explanation(
                explanation_id="E-TRANSPORT-HUB",
                text=guide_text,
                source_ids=dedup_sources,
            ),
        )

    def _to_day(self, day: int, stops: list[dict], legs: list[dict]) -> ItineraryDayV2:
        start = self.request.start_date
        return ItineraryDayV2(
            day_number=day,
            date=start + timedelta(days=day - 1) if start else None,
            stops=[
                Stop(
                    **{k: v for k, v in s.items() if not k.startswith("_") and "time" not in k},
                    arrival_time=to_clock(s["arrival_time"]),
                    departure_time=to_clock(s["departure_time"]),
                )
                for s in stops
            ],
            legs=[
                Leg(
                    **{k: v for k, v in leg.items() if k != "duration" and "time" not in k},
                    duration_minutes_range=leg["duration"],
                    departure_time=to_clock(leg["departure_time"]),
                    arrival_time=to_clock(leg["arrival_time"]),
                )
                for leg in legs
            ],
        )

    @staticmethod
    def _order_day_pois_for_comfort(pois: list[CatalogPoi]) -> list[CatalogPoi]:
        """Put early-closing morning sights first and beaches/bridges late in the day."""
        def sort_key(poi: CatalogPoi) -> tuple[int]:
            opening = parse_opening_hours(poi.opening_hours)
            if opening is not None and opening[1] <= 12 * 60 + 30:
                return (-1,)
            norm = normalize(poi.name)
            if any(kw in norm for kw in ("bai bien", "bien ", "cau rong", "cau tinh yeu", "pho co hoa lu")):
                return (1,)
            return (0,)

        return sorted(pois, key=sort_key)

    def _live_day_pois(self) -> list[list[CatalogPoi]]:
        """Allocate POIs per day in live mode: keep early sights Day 2+, return days & Day 1 balanced."""
        days = self.request.days
        if days <= 1 or self.same_place:
            return [
                self._order_day_pois_for_comfort(self.ranked_pois[d - 1 :: days])
                for d in range(1, days + 1)
            ]

        morning_only: list[CatalogPoi] = []
        regular: list[CatalogPoi] = []
        for poi in self.ranked_pois:
            opening = parse_opening_hours(poi.opening_hours)
            if opening is not None and opening[1] <= 12 * 60 + 30:
                morning_only.append(poi)
            else:
                regular.append(poi)

        # Cross-province Day 1 arrives mid-morning: cap to 2 POIs (never early-closing morning sights).
        # Reserve one sight per later day when a repair keeps only one per day.
        day1_cap = min(2, self.max_pois_per_day, max(1, len(self.ranked_pois) - days + 1))
        day1_pois = regular[:day1_cap]
        remaining = morning_only + regular[day1_cap:]
        if not day1_pois and remaining:
            day1_pois = remaining[:1]
            remaining = remaining[1:]

        later_days = days - 1
        final_day_cap = (
            2
            if (
                self.request.trip_type == "round_trip"
                and self.transport.intercity.selected_mode in ("flight", "coach", "train")
            )
            else self.max_pois_per_day
        )
        buckets: list[list[CatalogPoi]] = [day1_pois, *([] for _ in range(later_days))]
        if later_days >= 2 and self.request.trip_type == "round_trip":
            beach_pois = [p for p in remaining if _is_beach_name(p.name)]
            non_beach = [p for p in remaining if not _is_beach_name(p.name)]
            middle_days = later_days - 1
            placed_beaches: list[tuple[int, CatalogPoi]] = []
            # Reserve middle-day afternoon slots for beaches so beaches never land on return morning.
            reserved_beach = [0] * middle_days
            for b_idx, b_poi in enumerate(beach_pois):
                m_idx = b_idx % middle_days
                if reserved_beach[m_idx] < self.max_pois_per_day:
                    reserved_beach[m_idx] += 1
                    placed_beaches.append((m_idx + 1, b_poi))
            for item_idx, poi in enumerate(non_beach):
                for offset in range(later_days):
                    target_idx = 1 + ((item_idx + offset) % later_days)
                    if target_idx == days - 1:
                        cap = final_day_cap
                    else:
                        cap = max(0, self.max_pois_per_day - reserved_beach[target_idx - 1])
                    if len(buckets[target_idx]) < cap:
                        buckets[target_idx].append(poi)
                        break
            for target_idx, b_poi in placed_beaches:
                if len(buckets[target_idx]) < self.max_pois_per_day:
                    buckets[target_idx].append(b_poi)
        else:
            for item_idx, poi in enumerate(remaining):
                for offset in range(later_days):
                    target_idx = 1 + ((item_idx + offset) % later_days)
                    cap = final_day_cap if target_idx == days - 1 else self.max_pois_per_day
                    if len(buckets[target_idx]) < cap:
                        buckets[target_idx].append(poi)
                        break
        # Balance if return day ended empty while an earlier bucket has >1
        if later_days >= 2 and not buckets[-1] and len(buckets[1]) > 1:
            non_beach_idx = next(
                (i for i in range(len(buckets[1]) - 1, -1, -1) if not _is_beach_name(buckets[1][i].name)),
                None,
            )
            if non_beach_idx is not None:
                buckets[-1].append(buckets[1].pop(non_beach_idx))
        return [self._order_day_pois_for_comfort(b) for b in buckets]

    def build(self) -> TimelineScheduleResult:
        if not self.ranked_pois:
            self.warnings.append(
                WarningV2(
                    code="NO_POI_FOUND",
                    message="Không tìm thấy địa điểm có nguồn tại điểm đến trong dữ liệu mẫu.",
                    affected_refs=[self.destination.place_id],
                )
            )
            self.unknowns.append(
                UnknownRequirement(
                    code="NO_POI_EVIDENCE",
                    affected_refs=[self.destination.place_id],
                    requirement="Ít nhất một POI có nguồn tại điểm đến.",
                    message="Không có POI để lập lịch.",
                )
            )
            return TimelineScheduleResult(
                origin=self.origin,
                destination=self.destination,
                same_place=self.same_place,
                transport=self.transport,
                poi_registry=self.poi_registry,
                ranked_pois=[],
                scheduled_pois=[],
                dropped_poi_ids=[],
                days=[],
                travel_minutes_upper=None,
                interest_match=1.0,
                feasibility="unverified",
                status="no_data",
                source_ids=self.source_ids,
                assumptions=list(self.assumptions.values()),
                warnings=self.warnings,
                violations=self.violations,
                unknowns=self.unknowns,
                explanations=self.explanations,
            )

        constraints = self.request.constraints
        day_start = to_minutes(constraints.day_start)
        day_end = to_minutes(constraints.day_end)
        days: list[ItineraryDayV2] = []
        missing_legs: list[str] = []
        empty_days: list[str] = []
        all_travel: list[int | None] = []

        live_alloc = self._live_day_pois() if self.catalog.data_mode == "live" else None
        for day in range(1, self.request.days + 1):
            if live_alloc is not None:
                initial_day_pois = live_alloc[day - 1]
            else:
                initial_day_pois = self.ranked_pois[day - 1 :: self.request.days]
            day_pois, dropped = self._select_day_pois_adaptively(
                day, initial_day_pois, day_start, day_end
            )
            self.dropped_poi_ids.extend(dropped)
            self.scheduled_pois.extend(day_pois)
            if not day_pois:
                empty_days.append(f"D{day}")

            stops, legs, end_clock, travel, missing_duration, day_missing = self._simulate_day(
                day, day_pois, day_start
            )
            missing_legs.extend(day_missing)
            all_travel.append(None if missing_duration else travel)
            self._check_day(day, end_clock, travel, day_end)
            days.append(self._to_day(day, stops, legs))

        self.travel_minutes_upper = None if None in all_travel else sum(all_travel)
        self._report_gaps(missing_legs, empty_days, self.dropped_poi_ids)
        self._add_live_transport_explanation(days)

        interests = set(self.request.interests)
        chosen = self.scheduled_pois if days else []
        interest_match = (
            1.0
            if not interests or not chosen
            else round(sum(1 for p in chosen if interests & set(p.categories)) / len(chosen), 3)
        )

        if self.violations:
            feasibility: Literal["feasible", "unverified", "infeasible"] = "infeasible"
        elif self.unknowns or missing_legs:
            feasibility = "unverified"
        else:
            feasibility = "feasible"

        status: Literal["complete", "partial", "no_data"] = (
            "partial" if missing_legs or empty_days else "complete"
        )

        return TimelineScheduleResult(
            origin=self.origin,
            destination=self.destination,
            same_place=self.same_place,
            transport=self.transport,
            poi_registry=self.poi_registry,
            ranked_pois=self.ranked_pois,
            scheduled_pois=self.scheduled_pois,
            dropped_poi_ids=self.dropped_poi_ids,
            days=days,
            travel_minutes_upper=self.travel_minutes_upper,
            interest_match=interest_match,
            feasibility=feasibility,
            status=status,
            source_ids=self.source_ids,
            assumptions=list(self.assumptions.values()),
            warnings=self.warnings,
            violations=self.violations,
            unknowns=self.unknowns,
            explanations=self.explanations,
        )

    def build_from_day_specs(
        self, day_specs: list[list[PlannedPoiSpec]]
    ) -> TimelineScheduleResult:
        """Build a TimelineScheduleResult directly from explicit per-day PlannedPoiSpec lists."""
        if not self.ranked_pois:
            return self.build()

        constraints = self.request.constraints
        day_start = to_minutes(constraints.day_start)
        day_end = to_minutes(constraints.day_end)
        total_days = min(5, max(1, len(day_specs))) if day_specs else self.request.days
        normalized_specs = day_specs[:5] if day_specs else [[] for _ in range(self.request.days)]

        days: list[ItineraryDayV2] = []
        missing_legs: list[str] = []
        empty_days: list[str] = []
        all_travel: list[int | None] = []
        scheduled_ids: set[str] = set()

        for day in range(1, total_days + 1):
            specs_for_day = normalized_specs[day - 1]
            if not specs_for_day:
                empty_days.append(f"D{day}")
            for spec in specs_for_day:
                if spec.catalog_poi is not None:
                    self.scheduled_pois.append(spec.catalog_poi)
                    scheduled_ids.add(spec.catalog_poi.poi_id)

            stops = self._day_stops_from_specs(day, total_days, specs_for_day)
            stops, legs, end_clock, travel, missing_duration, day_missing = (
                self._simulate_day_stops(day, stops, day_start)
            )
            missing_legs.extend(day_missing)
            all_travel.append(None if missing_duration else travel)
            self._check_day(day, end_clock, travel, day_end)
            days.append(self._to_day(day, stops, legs))

        self.dropped_poi_ids = [
            p.poi_id for p in self.ranked_pois if p.poi_id not in scheduled_ids
        ]
        self.travel_minutes_upper = None if None in all_travel else sum(all_travel)
        self._report_gaps(missing_legs, empty_days, [])
        self._add_live_transport_explanation(days)

        interests = set(self.request.interests)
        chosen = self.scheduled_pois if days else []
        interest_match = (
            1.0
            if not interests or not chosen
            else round(sum(1 for p in chosen if interests & set(p.categories)) / len(chosen), 3)
        )

        if self.violations:
            feasibility: Literal["feasible", "unverified", "infeasible"] = "infeasible"
        elif self.unknowns or missing_legs:
            feasibility = "unverified"
        else:
            feasibility = "feasible"

        status: Literal["complete", "partial", "no_data"] = (
            "partial" if missing_legs or empty_days else "complete"
        )

        return TimelineScheduleResult(
            origin=self.origin,
            destination=self.destination,
            same_place=self.same_place,
            transport=self.transport,
            poi_registry=self.poi_registry,
            ranked_pois=self.ranked_pois,
            scheduled_pois=self.scheduled_pois,
            dropped_poi_ids=self.dropped_poi_ids,
            days=days,
            travel_minutes_upper=self.travel_minutes_upper,
            interest_match=interest_match,
            feasibility=feasibility,
            status=status,
            source_ids=self.source_ids,
            assumptions=list(self.assumptions.values()),
            warnings=self.warnings,
            violations=self.violations,
            unknowns=self.unknowns,
            explanations=self.explanations,
        )


class TimelineValidator:
    """Independent deterministic validator for itinerary timelines (docs/srs/trip-domain-v1.md)."""

    def validate(
        self,
        request: PlanRequestV2,
        resolved_locations: ResolvedLocationsV2,
        days: list[ItineraryDayV2],
        *,
        poi_registry: dict[str, MinuteRange] | None = None,
    ) -> TimelineValidationResult:
        """Check hard timeline invariants: anchors, locked dwell ranges, breaks, clocks, caps."""
        violations: list[Violation] = []
        unknowns: list[UnknownRequirement] = []

        if not days:
            unknowns.append(
                UnknownRequirement(
                    code="NO_POI_EVIDENCE",
                    affected_refs=[resolved_locations.destination.place_id],
                    requirement="Ít nhất một POI có nguồn tại điểm đến.",
                    message="Không có POI để lập lịch.",
                )
            )
            return TimelineValidationResult(
                feasibility="unverified",
                violations=violations,
                unknowns=unknowns,
                travel_minutes_upper=None,
            )

        if len(days) != request.days:
            violations.append(
                Violation(
                    code="DAY_COUNT_MISMATCH",
                    affected_refs=[f"D{d.day_number}" for d in days],
                    observed={"scheduled_days": len(days)},
                    limit={"requested_days": request.days},
                    message=f"Số ngày trong lịch ({len(days)}) khác số ngày yêu cầu "
                    f"({request.days}).",
                )
            )

        origin_id = resolved_locations.origin.place_id
        dest_id = resolved_locations.destination.place_id
        first_stop = days[0].stops[0] if days[0].stops else None
        if first_stop is None or first_stop.kind != "origin_anchor" or (
            first_stop.place_id != origin_id
        ):
            violations.append(
                Violation(
                    code="ORIGIN_ANCHOR_MISSING",
                    affected_refs=["D1"],
                    observed={"first_stop_kind": first_stop.kind if first_stop else None},
                    limit={"expected_place_id": origin_id},
                    message="Ngày 1 phải bắt đầu tại điểm xuất phát (origin_anchor).",
                )
            )

        last_day = days[-1]
        last_stop = last_day.stops[-1] if last_day.stops else None
        if request.trip_type == "round_trip":
            if last_stop is None or last_stop.kind != "origin_anchor" or (
                last_stop.place_id != origin_id
            ):
                violations.append(
                    Violation(
                        code="RETURN_ANCHOR_MISSING",
                        affected_refs=[f"D{last_day.day_number}"],
                        observed={"last_stop_kind": last_stop.kind if last_stop else None},
                        limit={"expected_place_id": origin_id, "trip_type": "round_trip"},
                        message="Chuyến khứ hồi phải có chặng về kết thúc tại điểm xuất phát.",
                    )
                )
        else:
            if last_stop is None or last_stop.kind != "destination_anchor" or (
                last_stop.place_id != dest_id
            ):
                violations.append(
                    Violation(
                        code="DESTINATION_ANCHOR_MISSING",
                        affected_refs=[f"D{last_day.day_number}"],
                        observed={"last_stop_kind": last_stop.kind if last_stop else None},
                        limit={"expected_place_id": dest_id, "trip_type": "one_way"},
                        message="Chuyến một chiều phải kết thúc tại khu vực điểm đến.",
                    )
                )

        # Check overnight stay_area_anchor continuity across consecutive days
        for prev_day, next_day in pairwise(days):
            prev_end = prev_day.stops[-1] if prev_day.stops else None
            next_start = next_day.stops[0] if next_day.stops else None
            if (
                prev_end is None
                or next_start is None
                or prev_end.kind != "stay_area_anchor"
                or next_start.kind != "stay_area_anchor"
                or prev_end.place_id != next_start.place_id
            ):
                violations.append(
                    Violation(
                        code="STAY_ANCHOR_DISCONTINUITY",
                        affected_refs=[f"D{prev_day.day_number}", f"D{next_day.day_number}"],
                        observed={
                            "prev_end_place": prev_end.place_id if prev_end else None,
                            "next_start_place": next_start.place_id if next_start else None,
                        },
                        limit={"require_matching_stay_area_anchor": True},
                        message=f"Điểm lưu trú cuối ngày {prev_day.day_number} và đầu ngày "
                        f"{next_day.day_number} không liên tục.",
                    )
                )

        seen_stop_ids: set[str] = set()
        day_start_min = to_minutes(request.constraints.day_start)
        day_end_min = to_minutes(request.constraints.day_end)
        max_travel = request.constraints.max_daily_travel_minutes
        min_break = request.constraints.min_break_minutes_per_day
        missing_legs: list[str] = []
        all_day_travel: list[int | None] = []

        for day in days:
            day_ref = f"D{day.day_number}"
            stop_map = {s.stop_id: s for s in day.stops}
            for s in day.stops:
                if s.stop_id in seen_stop_ids:
                    violations.append(
                        Violation(
                            code="STOP_ID_DUPLICATE",
                            affected_refs=[s.stop_id],
                            observed={"stop_id": s.stop_id},
                            limit={"unique": True},
                            message=f"Trùng mã điểm dừng {s.stop_id}.",
                        )
                    )
                seen_stop_ids.add(s.stop_id)

                if s.kind == "poi":
                    if poi_registry and s.poi_id in poi_registry:
                        locked = poi_registry[s.poi_id]
                        if s.visit_minutes_range != locked:
                            violations.append(
                                Violation(
                                    code="POI_VISIT_RANGE_CHANGED",
                                    affected_refs=[s.stop_id],
                                    observed={
                                        "range": s.visit_minutes_range.model_dump()
                                        if s.visit_minutes_range
                                        else None
                                    },
                                    limit={"locked_range": locked.model_dump()},
                                    message=f"Khoảng thời gian tham quan đã khóa của {s.stop_id} "
                                    "bị thay đổi.",
                                )
                            )
                    rng = s.visit_minutes_range
                    if rng is None or s.visit_minutes < 1 or not (
                        rng.lower <= s.visit_minutes <= rng.upper
                    ):
                        violations.append(
                            Violation(
                                code="POI_VISIT_DURATION_OUT_OF_RANGE",
                                affected_refs=[s.stop_id],
                                observed={"visit_minutes": s.visit_minutes},
                                limit=rng.model_dump() if rng else {"min": 1},
                                message=f"Thời lượng tham quan tại {s.stop_id} nằm ngoài khoảng "
                                "cho phép hoặc bị ép về 0.",
                            )
                        )

                if s.arrival_time is not None and s.departure_time is not None:
                    arr_m = to_minutes(s.arrival_time)
                    dep_m = to_minutes(s.departure_time)
                    if dep_m != arr_m + s.visit_minutes:
                        violations.append(
                            Violation(
                                code="CLOCK_OVERLAP_OR_GAP",
                                affected_refs=[s.stop_id],
                                observed={
                                    "arrival_time": s.arrival_time,
                                    "departure_time": s.departure_time,
                                    "visit_minutes": s.visit_minutes,
                                },
                                limit={"expected_departure": to_clock(arr_m + s.visit_minutes)},
                                message=f"Giờ đến và giờ rời của {s.stop_id} không khớp thời "
                                "lượng tham quan.",
                            )
                        )
                    if s.kind == "poi" and s.opening_hours:
                        opening = parse_opening_hours(s.opening_hours)
                        if opening is not None:
                            open_m, close_m = opening
                            if arr_m < open_m or dep_m > close_m:
                                violations.append(
                                    Violation(
                                        code="POI_OUTSIDE_OPENING_HOURS",
                                        affected_refs=[s.stop_id],
                                        observed={
                                            "arrival_time": s.arrival_time,
                                            "departure_time": s.departure_time,
                                        },
                                        limit={"opening_hours": s.opening_hours},
                                        message=(
                                            f"Điểm tham quan {s.stop_id} nằm ngoài giờ mở cửa "
                                            f"({s.opening_hours})."
                                        ),
                                    )
                                )

            meals = [s.meal_slot for s in day.stops if s.purpose == "meal"]
            if (None in meals or len(set(meals)) != len(meals)
                    or len(meals) > request.cost_preferences.meals_per_person_per_day):
                violations.append(Violation(
                    code="INVALID_MEAL_COUNT", affected_refs=[f"D{day.day_number}"],
                    observed={"slots": meals},
                    limit={"max": request.cost_preferences.meals_per_person_per_day},
                    message="Bữa chính bị trùng hoặc vượt số bữa đã dự toán.",
                ))
            for stop in day.stops:
                slot = stop.meal_slot or stop.purpose
                if stop.meal_slot and stop.purpose != "meal":
                    violations.append(Violation(
                        code="INVALID_MEAL_SLOT", affected_refs=[stop.stop_id],
                        observed={"purpose": stop.purpose}, limit={"purpose": "meal"},
                        message="Chỉ bữa chính được gắn khung giờ ăn.",
                    ))
                if slot in ACTIVITY_WINDOWS:
                    start, end = ACTIVITY_WINDOWS[slot]
                    if (stop.kind != "poi" or not parse_opening_hours(stop.opening_hours)
                            or not stop.arrival_time or not stop.departure_time
                            or to_minutes(stop.arrival_time) < start or to_minutes(stop.departure_time) > end):
                        violations.append(Violation(
                            code="ACTIVITY_OUTSIDE_WINDOW", affected_refs=[stop.stop_id],
                            observed={"slot": slot}, limit={"start": start, "end": end},
                            message="Hoạt động thiếu giờ mở cửa hoặc nằm ngoài khung giờ phù hợp.",
                        ))

            # Check break references and minimum daily break
            has_pois = any(s.kind == "poi" for s in day.stops)
            break_total = sum(s.visit_minutes for s in day.stops if s.kind == "break")
            if has_pois and break_total < min_break:
                violations.append(
                    Violation(
                        code="DAILY_BREAK_MINIMUM_UNMET",
                        affected_refs=[day_ref],
                        observed={"break_minutes": break_total},
                        limit={"min_break_minutes_per_day": min_break},
                        message=f"Tổng thời gian nghỉ ngày {day.day_number} chưa đạt mức tối "
                        f"thiểu {min_break} phút.",
                    )
                )
            for idx, s in enumerate(day.stops):
                if s.kind == "break":
                    prev_stop = day.stops[idx - 1] if idx > 0 else None
                    if (
                        prev_stop is None
                        or prev_stop.kind == "break"
                        or s.location_ref_stop_id != prev_stop.stop_id
                    ):
                        violations.append(
                            Violation(
                                code="BREAK_REFERENCE_INVALID",
                                affected_refs=[s.stop_id],
                                observed={"location_ref_stop_id": s.location_ref_stop_id},
                                limit={
                                    "expected_ref": prev_stop.stop_id if prev_stop else None
                                },
                                message=f"Điểm nghỉ {s.stop_id} phải tham chiếu điểm dừng ngay "
                                "trước đó trong cùng ngày.",
                            )
                        )

            # Check leg sequence and conservative clock propagation
            expected_pairs = [(a.stop_id, b.stop_id) for a, b in pairwise(day.stops)]
            actual_pairs = [(leg.from_stop_id, leg.to_stop_id) for leg in day.legs]
            if actual_pairs != expected_pairs:
                violations.append(
                    Violation(
                        code="LEG_SEQUENCE_INVALID",
                        affected_refs=[day_ref],
                        observed={"leg_pairs": actual_pairs},
                        limit={"expected_pairs": expected_pairs},
                        message=f"Chuỗi chặng di chuyển của ngày {day.day_number} không khớp thứ "
                        "tự các điểm dừng.",
                    )
                )

            day_travel = 0
            day_missing = False
            expected_clock: int | None = day_start_min
            for leg in day.legs:
                to_stop = stop_map.get(leg.to_stop_id)
                if leg.route_support == "unavailable" or leg.duration_minutes_range is None:
                    missing_legs.append(leg.leg_id)
                    day_missing = True
                    expected_clock = None
                    if leg.arrival_time is not None or (
                        to_stop is not None and to_stop.arrival_time is not None
                    ):
                        violations.append(
                            Violation(
                                code="CLOCK_OVERLAP_OR_GAP",
                                affected_refs=[leg.leg_id],
                                observed={"arrival_time": leg.arrival_time},
                                limit={"expected": None},
                                message=f"Chặng {leg.leg_id} chưa có thời gian di chuyển nhưng "
                                "vẫn gán giờ đến cụ thể.",
                            )
                        )
                else:
                    step = leg.duration_minutes_range.upper + leg.buffer_minutes
                    day_travel += step
                    if expected_clock is not None:
                        if leg.departure_time != to_clock(expected_clock):
                            violations.append(
                                Violation(
                                    code="CLOCK_OVERLAP_OR_GAP",
                                    affected_refs=[leg.leg_id],
                                    observed={"departure_time": leg.departure_time},
                                    limit={"expected_departure": to_clock(expected_clock)},
                                    message=f"Giờ xuất phát của chặng {leg.leg_id} bị lệch.",
                                )
                            )
                        expected_clock += step
                        expected_arr = to_clock(expected_clock)
                        if leg.arrival_time != expected_arr or (
                            to_stop is not None and to_stop.arrival_time != expected_arr
                        ):
                            violations.append(
                                Violation(
                                    code="CLOCK_OVERLAP_OR_GAP",
                                    affected_refs=[leg.leg_id],
                                    observed={"arrival_time": leg.arrival_time},
                                    limit={"expected_arrival": expected_arr},
                                    message=f"Giờ đến của chặng {leg.leg_id} không tuân thủ "
                                    "quy tắc departure + upper + buffer.",
                                )
                            )
                        if to_stop is not None:
                            expected_clock += to_stop.visit_minutes

            if expected_clock is not None and expected_clock > day_end_min:
                violations.append(
                    Violation(
                        code="DAY_WINDOW_EXCEEDED",
                        affected_refs=[day_ref],
                        observed={"end_time_minutes": expected_clock},
                        limit={"day_end": request.constraints.day_end},
                        message=f"Ngày {day.day_number} kết thúc sau "
                        f"{request.constraints.day_end}.",
                    )
                )
            if day_travel > max_travel:
                violations.append(
                    Violation(
                        code="DAILY_TRAVEL_CAP_EXCEEDED",
                        affected_refs=[day_ref],
                        observed={"known_travel_minutes_upper": day_travel},
                        limit={"max_daily_travel_minutes": max_travel},
                        message=f"Các chặng đã có dữ liệu của ngày {day.day_number} vượt giới "
                        "hạn di chuyển theo cận trên.",
                    )
                )
            all_day_travel.append(None if day_missing else day_travel)

        if missing_legs:
            unknowns.append(
                UnknownRequirement(
                    code="ROUTE_DURATION_MISSING",
                    affected_refs=missing_legs,
                    requirement="Thời gian chặng theo đúng phương tiện đã chọn.",
                    message="Không lấy thời gian ô tô thay cho phương tiện khác.",
                )
            )

        travel_upper = None if None in all_day_travel else sum(all_day_travel)
        if violations:
            feasibility: Literal["feasible", "unverified", "infeasible"] = "infeasible"
        elif unknowns:
            feasibility = "unverified"
        else:
            feasibility = "feasible"

        return TimelineValidationResult(
            feasibility=feasibility,
            violations=violations,
            unknowns=unknowns,
            travel_minutes_upper=travel_upper,
        )

    def to_validation_report(
        self,
        candidate_id: str,
        validation_result: TimelineValidationResult,
        *,
        interest_match: float = 1.0,
        budget_upper_vnd: int | None = None,
    ) -> ValidationReport:
        """Convert TimelineValidationResult into the API v2 ValidationReport contract."""
        return ValidationReport(
            candidate_id=candidate_id,
            feasibility=validation_result.feasibility,
            violations=validation_result.violations,
            unknowns=validation_result.unknowns,
            soft_score=SoftScore(
                interest_match=round(interest_match, 3),
                travel_minutes_upper=validation_result.travel_minutes_upper,
                budget_upper_vnd=budget_upper_vnd,
            ),
        )


REPAIR_INVARIANT_CODES = frozenset(
    {
        "DAY_COUNT_MISMATCH",
        "ORIGIN_ANCHOR_MISSING",
        "RETURN_ANCHOR_MISSING",
        "DESTINATION_ANCHOR_MISSING",
        "STAY_ANCHOR_DISCONTINUITY",
        "STOP_ID_DUPLICATE",
        "POI_VISIT_RANGE_CHANGED",
        "POI_VISIT_DURATION_OUT_OF_RANGE",
        "POI_OUTSIDE_OPENING_HOURS",
        "CLOCK_OVERLAP_OR_GAP",
        "LEG_SEQUENCE_INVALID",
        "BREAK_REFERENCE_INVALID",
        "DAILY_BREAK_MINIMUM_UNMET",
    }
)


def check_repair_invariants(
    request: PlanRequestV2,
    resolved_locations: ResolvedLocationsV2,
    days: list[ItineraryDayV2],
    *,
    poi_registry: dict[str, MinuteRange] | None = None,
) -> RepairInvariantsResult:
    """Verify hard repair invariants (SCRUM-28):

    1. Preserves requested day count within 1..5.
    2. Preserves round-trip / one-way and overnight stay anchors.
    3. Respects POI opening hours when provided.
    4. Keeps every POI dwell strictly positive (`min_dwell_min > 0`) inside locked `poi_registry`.
    5. Produces zero timeline overlaps (`CLOCK_OVERLAP_OR_GAP`) or broken leg/break references.
    """
    validation = TimelineValidator().validate(
        request,
        resolved_locations,
        days,
        poi_registry=poi_registry,
    )
    invariant_violations = [
        v for v in validation.violations if v.code in REPAIR_INVARIANT_CODES
    ]
    codes = tuple(dict.fromkeys(v.code for v in invariant_violations))
    return RepairInvariantsResult(
        passed=not invariant_violations,
        violated_codes=codes,
        violations=invariant_violations,
    )
