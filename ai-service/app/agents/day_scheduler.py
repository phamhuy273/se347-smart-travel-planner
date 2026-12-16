"""Planning Agent & daily itinerary scheduler entrypoint for /api/v2 (Issue #10).

Provides `PlanningAgentV2` and `schedule_daily_itinerary` for the Coordinator flow (Issue #9)
and re-exports `DayScheduler`, `TimelineValidator`, `TimelineScheduleResult`, and
`TimelineValidationResult` from `app.core.timeline_v2`.
"""

from __future__ import annotations

from app.agents.llm_planner_v2 import (
    LLMOutputParseError,
    LLMPlannedDay,
    LLMPlannedStop,
    LLMPlanningAgentV2,
    LLMScheduleProposal,
    LLMTransitLegProposal,
    ModelGenerationResult,
    PlanningModelClient,
    build_planning_prompts,
    parse_llm_schedule_output,
)
from app.core.catalog_v2 import CatalogPoi, PlaceCatalog
from app.core.timeline_v2 import (
    DEFAULT_POI_VISIT_RANGE,
    MAX_POIS_PER_DAY,
    REPAIR_INVARIANT_CODES,
    DayScheduler,
    PlannedPoiSpec,
    RepairInvariantsResult,
    TimelineScheduleResult,
    TimelineValidationResult,
    TimelineValidator,
    check_repair_invariants,
    parse_opening_hours,
    rank_and_lock_pois,
    select_intercity_mode,
    select_local_mode,
    to_clock,
    to_minutes,
)
from app.models.contracts_v2 import (
    PlanRequestV2,
    ResolvedPlaceV2,
    TransportSelection,
)

__all__ = [
    "DEFAULT_POI_VISIT_RANGE",
    "MAX_POIS_PER_DAY",
    "REPAIR_INVARIANT_CODES",
    "DayScheduler",
    "LLMOutputParseError",
    "LLMPlannedDay",
    "LLMPlannedStop",
    "LLMPlanningAgentV2",
    "LLMScheduleProposal",
    "LLMTransitLegProposal",
    "ModelGenerationResult",
    "PlannedPoiSpec",
    "PlanningAgentV2",
    "PlanningModelClient",
    "RepairInvariantsResult",
    "TimelineScheduleResult",
    "TimelineValidationResult",
    "TimelineValidator",
    "build_planning_prompts",
    "check_repair_invariants",
    "parse_llm_schedule_output",
    "parse_opening_hours",
    "rank_and_lock_pois",
    "schedule_daily_itinerary",
    "select_intercity_mode",
    "select_local_mode",
    "to_clock",
    "to_minutes",
]


class PlanningAgentV2:
    """Planning Agent responsible for daily itinerary generation and timeline verification."""

    def __init__(
        self,
        catalog: PlaceCatalog,
        *,
        max_pois_per_day: int = MAX_POIS_PER_DAY,
        adaptive_trim: bool = True,
    ) -> None:
        self.catalog = catalog
        self.scheduler = DayScheduler(
            catalog,
            max_pois_per_day=max_pois_per_day,
            adaptive_trim=adaptive_trim,
        )
        self.validator = TimelineValidator()

    def plan_days(
        self,
        request: PlanRequestV2,
        *,
        origin: ResolvedPlaceV2 | None = None,
        destination: ResolvedPlaceV2 | None = None,
        transport: TransportSelection | None = None,
        candidate_pois: list[CatalogPoi] | None = None,
    ) -> TimelineScheduleResult:
        """Schedule daily itinerary stops, anchors, breaks, and legs."""
        return self.scheduler.schedule(
            request,
            origin=origin,
            destination=destination,
            transport=transport,
            candidate_pois=candidate_pois,
        )


def schedule_daily_itinerary(
    catalog: PlaceCatalog,
    request: PlanRequestV2,
    *,
    adaptive_trim: bool = True,
    max_pois_per_day: int = MAX_POIS_PER_DAY,
    origin: ResolvedPlaceV2 | None = None,
    destination: ResolvedPlaceV2 | None = None,
    transport: TransportSelection | None = None,
    candidate_pois: list[CatalogPoi] | None = None,
) -> TimelineScheduleResult:
    """Convenience helper to build a daily itinerary from a catalog and PlanRequestV2."""
    scheduler = DayScheduler(
        catalog,
        max_pois_per_day=max_pois_per_day,
        adaptive_trim=adaptive_trim,
    )
    return scheduler.schedule(
        request,
        origin=origin,
        destination=destination,
        transport=transport,
        candidate_pois=candidate_pois,
    )
