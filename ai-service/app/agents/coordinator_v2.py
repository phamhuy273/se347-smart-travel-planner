"""Coordinator & Multi-Agent LangGraph workflow for /api/v2 (Issue #9 / SCRUM-22).

Orchestrates:
  POIAgentV2 -> PlanningAgentV2 -> BudgetAgentV2 -> PlanValidatorV2
with at most 2 bounded repair rounds (1 initial attempt + 2 repair rounds),
fingerprint deduplication, domain priority-vector candidate selection, and
shared request resource accounting (`ResourceLedgerV2`).
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from typing import Literal, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.live_itinerary import improve_live, restore_schedule
from app.agents.preference_interpreter import (
    Interpretation,
    PreferenceInterpreter,
    apply_intent,
    describe_intent,
)
from app.core.budget import current_budget, ensure_request_scope
from app.core.budget_v2 import (
    SOURCE_USER_PRICE,
    BudgetCalculationResult,
    BudgetCalculator,
    CostCatalog,
    FixtureCostCatalog,
)
from app.core.catalog_v2 import CatalogPoi, PlaceCatalog
from app.core.errors import (
    ProviderNotConfigured,
    ProviderQuotaExhausted,
    ProviderTimeout,
    ProviderUnavailable,
    ResourceBudgetExhausted,
)
from app.core.timeline_v2 import (
    MAX_POIS_PER_DAY,
    DayScheduler,
    TimelineScheduleResult,
    rank_and_lock_pois,
    select_intercity_mode,
    select_local_mode,
    to_minutes,
)
from app.core.trip_preferences import preference_summary, reconcile_scores
from app.core.validator_v2 import PlanValidationOutcome, PlanValidatorV2
from app.core.visitor_info import visitor_info
from app.core.vn_regional_pois import SOURCE_VN_GUIDE_POI, vn_guide_poi_source_ref
from app.core.vn_transport_hubs import (
    SOURCE_VN_HUB_REF,
    vi_mode_label,
    vi_place_display_name,
    vn_hub_source_ref,
)
from app.models.contracts_v2 import (
    AllowedChange,
    Assumption,
    CandidatePlanV2,
    ChunkRef,
    Explanation,
    ItineraryDayV2,
    MinuteRange,
    PlanRequestV2,
    PlanResponseV2,
    RemainingBudget,
    RepairRequestV2,
    ResolvedLocationsV2,
    ResolvedPlaceV2,
    ResourceLimits,
    ResourceUsage,
    SourceRefV2,
    TransportSelection,
    WarningV2,
)

MAX_REPAIR_ROUNDS = 2
MAX_POI_QUERIES = 6
EvalMode = Literal["H", "L", "M0", "M1"]
FALLBACK_WARNING_CODES = frozenset(
    {"LLM_FALLBACK_BEST_SAFE", "LLM_OUTPUT_INVALID_FALLBACK", "MODEL_UNAVAILABLE"}
)


@dataclass(frozen=True)
class AttemptTrace:
    """Validation and fallback telemetry recorded for a single candidate attempt."""

    attempt_index: int
    candidate_id: str
    feasibility: Literal["feasible", "unverified", "infeasible"]
    status: Literal["complete", "partial", "no_data"]
    rejected_from_candidates: bool
    violation_codes: tuple[str, ...]
    unknown_codes: tuple[str, ...]
    warning_codes: tuple[str, ...]
    fallback_used: bool
    scheduled_poi_count: int
    travel_minutes_upper: int | None
    budget_upper_vnd: int | None

    @property
    def is_blocked(self) -> bool:
        return self.rejected_from_candidates or len(self.violation_codes) > 0


@dataclass(frozen=True)
class PlanExecutionTrace:
    """Execution trace across all attempts of one CoordinatorPlanServiceV2.plan call."""

    eval_mode: EvalMode
    attempts: tuple[AttemptTrace, ...]
    termination_reason: str
    rag_citation_count: int
    poi_registry_size: int

    @property
    def raw_proposals_total(self) -> int:
        return len(self.attempts)

    @property
    def raw_proposals_blocked(self) -> int:
        return sum(1 for item in self.attempts if item.is_blocked)

    @property
    def structural_rejections(self) -> int:
        return sum(1 for item in self.attempts if item.rejected_from_candidates)

    @property
    def initial_proposal_blocked(self) -> bool:
        return bool(self.attempts) and self.attempts[0].is_blocked

    @property
    def blocked_violation_codes(self) -> list[str]:
        return [
            code
            for item in self.attempts
            if item.is_blocked
            for code in item.violation_codes
        ]

    @property
    def any_fallback_used(self) -> bool:
        return any(item.fallback_used for item in self.attempts)

    def to_dict(self) -> dict:
        return {
            "eval_mode": self.eval_mode,
            "termination_reason": self.termination_reason,
            "rag_citation_count": self.rag_citation_count,
            "poi_registry_size": self.poi_registry_size,
            "raw_proposals_total": self.raw_proposals_total,
            "raw_proposals_blocked": self.raw_proposals_blocked,
            "structural_rejections": self.structural_rejections,
            "initial_proposal_blocked": self.initial_proposal_blocked,
            "blocked_violation_codes": self.blocked_violation_codes,
            "any_fallback_used": self.any_fallback_used,
            "attempts": [asdict(item) for item in self.attempts],
        }


@dataclass
class ResourceLedgerV2:
    """Tracks request-wide resource caps across initial and repair rounds."""

    limits: ResourceLimits = field(default_factory=ResourceLimits)
    started_monotonic: float = field(default_factory=time.perf_counter)
    external_http_calls: int = 0
    model_calls: int = 0
    total_tokens: int = 0
    repair_rounds: int = 0
    poi_queries: int = 0
    simulated_http_calls: int = 0

    def elapsed_ms(self) -> int:
        return max(0, int((time.perf_counter() - self.started_monotonic) * 1000))

    def remaining_ms(self) -> int:
        deadline_ms = self.limits.warm_deadline_seconds * 1000
        return max(0, deadline_ms - self.elapsed_ms())

    def record_http_call(self, count: int = 1, *, simulated: bool = False) -> None:
        if count < 0:
            raise ValueError("HTTP call count increment must be non-negative")
        self.external_http_calls += count
        if simulated:
            self.simulated_http_calls += count

    def total_http_calls(self) -> int:
        """Count model attempts once, including adapters that only report to the ledger."""
        budget = current_budget()
        shared = min(self.model_calls, budget.model_calls)
        return self.external_http_calls + budget.external_http_calls - shared

    def record_poi_query(self, count: int = 1, *, simulated: bool = False) -> None:
        if count < 0:
            raise ValueError("POI query count increment must be non-negative")
        if self.poi_queries + count > MAX_POI_QUERIES:
            raise ValueError(
                f"POI query cap exceeded ({self.poi_queries + count} > {MAX_POI_QUERIES})"
            )
        self.poi_queries += count
        self.record_http_call(count, simulated=simulated)

    def record_model_call(
        self,
        *,
        input_tokens: int = 0,
        output_tokens: int = 0,
        count_as_http: bool = True,
    ) -> None:
        """Record one LLM generation attempt; model calls are a subset of external HTTP calls."""
        self.model_calls += 1
        self.total_tokens += max(0, input_tokens) + max(0, output_tokens)
        if count_as_http:
            self.record_http_call(1)

    def can_make_model_call(self, estimated_tokens: int = 0) -> bool:
        return (
            self.model_calls < self.limits.model_calls
            and (self.total_tokens + max(0, estimated_tokens)) <= self.limits.total_tokens
            and self.external_http_calls < self.limits.external_http_calls
            and self.remaining_ms() > 0
        )

    def is_exhausted(self) -> bool:
        return (
            self.external_http_calls >= self.limits.external_http_calls
            or self.model_calls >= self.limits.model_calls
            or self.total_tokens >= self.limits.total_tokens
            or self.remaining_ms() <= 0
        )

    def remaining_budget(self, *, max_repair_rounds: int = MAX_REPAIR_ROUNDS) -> RemainingBudget:
        return RemainingBudget(
            external_http_calls=max(0, self.limits.external_http_calls - self.external_http_calls),
            model_calls=max(0, self.limits.model_calls - self.model_calls),
            total_tokens=max(0, self.limits.total_tokens - self.total_tokens),
            remaining_ms=self.remaining_ms(),
            repair_rounds=max(0, max_repair_rounds - self.repair_rounds),
        )


class LLMPlannerPortV2(Protocol):
    """Plug-in port for LLM-backed schedule generation (L / M0 / M1 modes, SCRUM-28)."""

    def propose_schedule(
        self,
        request: PlanRequestV2,
        *,
        bundle: POISelectionBundle,
        attempt: int,
        repair_request: RepairRequestV2 | None,
        ledger: ResourceLedgerV2,
    ) -> TimelineScheduleResult: ...


class RAGRetrieverPortV2(Protocol):
    """Plug-in port for SQLite FTS5/BM25 citation retrieval (M1 mode, SCRUM-38)."""

    def retrieve(
        self,
        request: PlanRequestV2,
        *,
        bundle: POISelectionBundle,
        ledger: ResourceLedgerV2,
    ) -> list[ChunkRef]: ...


@dataclass(frozen=True)
class POISelectionBundle:
    """Output of POIAgentV2 discovery, ranking, and range locking."""

    origin: ResolvedPlaceV2
    destination: ResolvedPlaceV2
    resolved_locations: ResolvedLocationsV2
    transport: TransportSelection
    ranked_pois: list[CatalogPoi]
    poi_registry: dict[str, MinuteRange]
    catalog: PlaceCatalog | None = None
    eval_mode: EvalMode | None = None
    rag_advisories: tuple[ChunkRef, ...] = ()
    dining: tuple[CatalogPoi, ...] = ()
    preference_matches: tuple[CatalogPoi, ...] = ()
    interpretation: Interpretation = field(default_factory=Interpretation)


class POIAgentV2:
    """Agent responsible for resolving locations, transport capability, and locking POI ranges."""

    def __init__(self, catalog: PlaceCatalog) -> None:
        self.catalog = catalog

    def prepare(
        self, request: PlanRequestV2, interpreter: PreferenceInterpreter | None = None,
        ledger: ResourceLedgerV2 | None = None,
    ) -> POISelectionBundle:
        origin = self.catalog.resolve(request.origin, field="origin")
        destination = self.catalog.resolve(request.destination, field="destination")
        resolved_locations = ResolvedLocationsV2(
            origin=origin,
            destination=destination,
            relation="same_province" if origin.province == destination.province else (
                "cross_province"
            ),
        )
        transport = TransportSelection(
            intercity=select_intercity_mode(self.catalog, request, origin, destination),
            local=select_local_mode(self.catalog, request, destination),
        )
        discover = getattr(self.catalog, "discover", None)
        places = (discover(destination.place_id, request.days) if callable(discover)
                  else self.catalog.list_pois(destination.place_id))
        parsed = Interpretation()
        if request.interpret_with_gemini and request.preference_note:
            parsed = (interpreter.interpret(request.preference_note, request.days, places, ledger)
                      if interpreter and ledger and self.catalog.data_mode == "live"
                      else Interpretation("fallback"))
        raw_pois = reconcile_scores(apply_intent(places, parsed), request.preference_note)
        ranked_pois, poi_registry = rank_and_lock_pois(raw_pois, list(request.interests))
        dining = tuple(p for p in ranked_pois if p.dining)
        if self.catalog.data_mode == "live":
            ranked_pois = [p for p in ranked_pois if not p.dining and p.categories != ("food",)]
        matches = tuple(p for p in raw_pois if p.preference_score)
        if matches:
            # Keep a usable pool for sparse destinations. A negative preference
            # can never force an empty day or invalidate a required meal.
            alternatives = [p for p in ranked_pois if p.preference_score >= 0]
            if len(alternatives) >= request.days:
                ranked_pois = alternatives
            dining = tuple(p for p in dining if p.preference_score >= 0)
        prime = getattr(self.catalog, "prime_matrix", None)
        if callable(prime) and request.days >= 3 and destination.coordinates:
            prime(destination.coordinates, transport.local.selected_mode, ranked_pois, dining)
        return POISelectionBundle(
            interpretation=parsed,
            dining=dining,
            preference_matches=matches,
            origin=origin,
            destination=destination,
            resolved_locations=resolved_locations,
            transport=transport,
            ranked_pois=ranked_pois,
            poi_registry=poi_registry,
            catalog=self.catalog,
        )


class BudgetAgentV2:
    """Agent responsible for generating the 7-item cost manifest and repair advice."""

    def __init__(self, cost_catalog: CostCatalog | None = None) -> None:
        self.cost_catalog = cost_catalog
        self.calculator = BudgetCalculator(cost_catalog)

    def evaluate(
        self,
        *,
        request: PlanRequestV2,
        resolved_locations: ResolvedLocationsV2,
        transport: TransportSelection,
        days: list[ItineraryDayV2],
    ) -> BudgetCalculationResult:
        return self.calculator.calculate(
            request=request,
            resolved_locations=resolved_locations,
            transport=transport,
            days=days,
            include_unknowns=True,
        )


@dataclass
class EvaluatedCandidate:
    """Internal candidate snapshot paired with its independent validation outcome."""

    candidate_id: str
    attempt_index: int
    fingerprint: tuple
    schedule_result: TimelineScheduleResult
    budget_result: BudgetCalculationResult
    sources: list[SourceRefV2]
    assumptions: list[Assumption]
    explanations: list[Explanation]
    warnings: list[WarningV2]
    outcome: PlanValidationOutcome

    @property
    def candidate_plan(self) -> CandidatePlanV2:
        return CandidatePlanV2(
            candidate_id=self.candidate_id,
            days=self.schedule_result.days,
            transport=self.schedule_result.transport,
            cost_manifest=self.budget_result.budget,
            assumptions=self.assumptions,
            source_ids=[s.id for s in self.sources],
        )


def candidate_fingerprint(days: list[ItineraryDayV2], transport: TransportSelection) -> tuple:
    """Deterministic fingerprint to prevent repeated repair candidates."""
    day_tuples = []
    for day in days:
        stops_sig = tuple(
            (s.kind, s.place_id, s.poi_id, s.visit_minutes, s.location_ref_stop_id)
            for s in day.stops
        )
        legs_sig = tuple((leg.scope, leg.mode, leg.route_support) for leg in day.legs)
        day_tuples.append((day.day_number, stops_sig, legs_sig))
    return (
        transport.intercity.selected_mode,
        transport.local.selected_mode,
        tuple(day_tuples),
    )


def candidate_priority_key(cand: EvaluatedCandidate) -> tuple:
    """Domain priority vector (trip-domain-v1.md §3):
    1. Fewer hard violations
    2. Fewer required unknowns
    3. Higher interest match
    4. Lower total travel minutes (when known)
    5. More scheduled POIs (when travel time is tied or unknown)
    6. Lower upper-bound budget
    """
    report = cand.outcome.report
    soft = report.soft_score
    travel_key = soft.travel_minutes_upper if soft.travel_minutes_upper is not None else 10**9
    budget_key = (
        soft.budget_upper_vnd
        if soft.budget_upper_vnd is not None
        else cand.budget_result.budget.known_subtotal_range_vnd.upper
    )
    return (
        len(report.violations),
        len(report.unknowns),
        -round(soft.interest_match, 3),
        travel_key,
        -len(cand.schedule_result.scheduled_pois),
        budget_key,
    )


class CoordinatorStateV2(TypedDict, total=False):
    request: PlanRequestV2
    request_id: str
    ledger: ResourceLedgerV2
    poi_bundle: POISelectionBundle
    rag_citations: list[ChunkRef]
    attempt_index: int
    repair_request: RepairRequestV2 | None
    current_schedule: TimelineScheduleResult
    current_budget: BudgetCalculationResult
    seen_fingerprints: set[tuple]
    best_valid: EvaluatedCandidate | None
    best_diagnostic: EvaluatedCandidate | None
    last_candidate: EvaluatedCandidate | None
    attempt_traces: list[AttemptTrace]
    should_repair: bool
    termination_reason: Literal[
        "accepted", "no_progress", "repair_limit", "resource_limit", "no_data"
    ]
    response: PlanResponseV2


class CoordinatorPlanServiceV2:
    """LangGraph Coordinator connecting POI, Planning, Budget, and PlanValidator for /api/v2."""

    def __init__(
        self,
        catalog: PlaceCatalog,
        *,
        cost_catalog: CostCatalog | None = None,
        use_default_cost_catalog: bool = True,
        max_pois_per_day: int = MAX_POIS_PER_DAY,
        validator: PlanValidatorV2 | None = None,
        limits: ResourceLimits | None = None,
        eval_mode: EvalMode = "M1",
        llm_planner: LLMPlannerPortV2 | None = None,
        rag_retriever: RAGRetrieverPortV2 | None = None,
        max_repair_rounds: int | None = None,
        emit_model_warning: bool = False,
        preference_interpreter: PreferenceInterpreter | None = None,
    ) -> None:
        self.catalog = catalog
        if cost_catalog is None and use_default_cost_catalog and catalog.data_mode == "fixture":
            cost_catalog = FixtureCostCatalog()
        self.cost_catalog = cost_catalog
        self.max_pois_per_day = max_pois_per_day
        self.poi_agent = POIAgentV2(catalog)
        self.budget_agent = BudgetAgentV2(cost_catalog)
        self.validator = validator or PlanValidatorV2()
        self.limits = limits or ResourceLimits()
        self.eval_mode: EvalMode = eval_mode
        self.llm_planner = llm_planner
        self.rag_retriever = rag_retriever
        if max_repair_rounds is None:
            self.max_repair_rounds = MAX_REPAIR_ROUNDS
        else:
            self.max_repair_rounds = max(0, min(MAX_REPAIR_ROUNDS, max_repair_rounds))
        self.preference_interpreter = preference_interpreter
        self.emit_model_warning = emit_model_warning
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(CoordinatorStateV2)
        graph.add_node("poi_agent", self._node_poi_agent)
        graph.add_node("planning_agent", self._node_planning_agent)
        graph.add_node("budget_agent", self._node_budget_agent)
        graph.add_node("validator", self._node_validator)
        graph.add_node("finalize", self._node_finalize)

        graph.add_edge(START, "poi_agent")
        graph.add_conditional_edges(
            "poi_agent",
            self._route_after_poi,
            {"planning_agent": "planning_agent", "finalize": "finalize"},
        )
        graph.add_edge("planning_agent", "budget_agent")
        graph.add_edge("budget_agent", "validator")
        graph.add_conditional_edges(
            "validator",
            self._route_after_validator,
            {"planning_agent": "planning_agent", "finalize": "finalize"},
        )
        graph.add_edge("finalize", END)
        return graph.compile()

    @staticmethod
    def _route_after_poi(state: CoordinatorStateV2) -> str:
        if state.get("termination_reason") == "no_data":
            return "finalize"
        return "planning_agent"

    @staticmethod
    def _route_after_validator(state: CoordinatorStateV2) -> str:
        if state.get("should_repair"):
            return "planning_agent"
        return "finalize"

    def _node_poi_agent(self, state: CoordinatorStateV2) -> dict:
        request = state["request"]
        ledger = state["ledger"]
        interpreter = self.preference_interpreter if self.eval_mode == "M1" else None
        bundle = replace(self.poi_agent.prepare(request, interpreter, ledger), eval_mode=self.eval_mode)
        if not bundle.ranked_pois:
            return {
                "poi_bundle": bundle,
                "rag_citations": [],
                "attempt_traces": [],
                "termination_reason": "no_data",
                "should_repair": False,
            }
        rag_citations: list[ChunkRef] = []
        if self.eval_mode == "M1" and self.rag_retriever is not None:
            rag_citations = list(
                self.rag_retriever.retrieve(request, bundle=bundle, ledger=ledger)
            )
            if rag_citations:
                bundle = replace(bundle, rag_advisories=tuple(rag_citations))
        return {
            "poi_bundle": bundle,
            "rag_citations": rag_citations,
            "attempt_index": 0,
            "repair_request": None,
            "seen_fingerprints": set(),
            "best_valid": None,
            "best_diagnostic": None,
            "last_candidate": None,
            "attempt_traces": [],
            "should_repair": False,
        }

    def _run_heuristic_schedule(
        self,
        *,
        request: PlanRequestV2,
        bundle: POISelectionBundle,
        attempt: int,
        repair_req: RepairRequestV2 | None,
        extra_warning: WarningV2 | None = None,
    ) -> TimelineScheduleResult:
        candidate_pois, max_per_day, adaptive_trim = self._select_pois_for_attempt(
            request=request,
            bundle=bundle,
            attempt=attempt,
            repair_req=repair_req,
        )
        scheduler = DayScheduler(
            self.catalog,
            max_pois_per_day=max_per_day,
            adaptive_trim=adaptive_trim,
        )
        schedule_res = scheduler.schedule(
            request,
            origin=bundle.origin,
            destination=bundle.destination,
            transport=bundle.transport,
            candidate_pois=candidate_pois,
        )
        if extra_warning is not None:
            schedule_res.warnings.append(extra_warning)
        return schedule_res

    def _node_planning_agent(self, state: CoordinatorStateV2) -> dict:
        request = state["request"]
        bundle = state["poi_bundle"]
        ledger = state["ledger"]
        attempt = state.get("attempt_index", 0)
        repair_req = state.get("repair_request")

        if request.extra_activity and self.catalog.data_mode == "live":
            return {"current_schedule": restore_schedule(request, bundle)}

        if (
            self.eval_mode in ("L", "M0", "M1")
            and self.llm_planner is not None
            and not bundle.interpretation.provider_failed
            and ledger.can_make_model_call()
        ):
            try:
                schedule_res = self.llm_planner.propose_schedule(
                    request,
                    bundle=bundle,
                    attempt=attempt,
                    repair_request=repair_req,
                    ledger=ledger,
                )
                return {"current_schedule": schedule_res}
            except (
                ProviderNotConfigured,
                ResourceBudgetExhausted,
                ProviderQuotaExhausted,
                ProviderUnavailable,
                ProviderTimeout,
            ):
                fallback_warning = WarningV2(
                    code="MODEL_UNAVAILABLE",
                    message="Adapter mô hình tạm thời không khả dụng; hệ thống chuyển sang bộ "
                    "lập lịch an toàn.",
                )
                return {
                    "current_schedule": self._run_heuristic_schedule(
                        request=request,
                        bundle=bundle,
                        attempt=attempt,
                        repair_req=repair_req,
                        extra_warning=fallback_warning,
                    )
                }

        extra_warning = None
        if bundle.interpretation.provider_failed:
            extra_warning = WarningV2(
                code="MODEL_UNAVAILABLE",
                message="Gemini tạm thời chưa khả dụng. VietRoute đã lập lịch từ danh mục địa điểm.",
            )
        if (
            self.emit_model_warning
            and self.eval_mode in ("L", "M0", "M1")
            and self.llm_planner is None
        ):
            extra_warning = WarningV2(
                code="MODEL_UNAVAILABLE",
                message="Chưa cấu hình adapter LLM; hệ thống dùng bộ lập lịch heuristic an toàn.",
            )
        schedule_res = self._run_heuristic_schedule(
            request=request,
            bundle=bundle,
            attempt=attempt,
            repair_req=repair_req,
            extra_warning=extra_warning,
        )
        return {"current_schedule": schedule_res}

    def _select_pois_for_attempt(
        self,
        *,
        request: PlanRequestV2,
        bundle: POISelectionBundle,
        attempt: int,
        repair_req: RepairRequestV2 | None,
    ) -> tuple[list[CatalogPoi], int, bool]:
        ranked = list(bundle.ranked_pois)
        is_live = self.catalog.data_mode == "live"
        if attempt == 0 or repair_req is None:
            return ranked, self.max_pois_per_day, is_live

        reasons = set(repair_req.reason_codes)
        interests = set(request.interests)
        time_exceeded = bool(reasons & {"DAY_WINDOW_EXCEEDED", "DAILY_TRAVEL_CAP_EXCEEDED"})
        budget_exceeded = "BUDGET_EXCEEDED" in reasons

        if budget_exceeded and not time_exceeded:
            # Repair Round 1: Step down gently in live mode (e.g. 4 -> 2 POIs/day) before 1 POI/day
            if attempt == 1 and self.max_pois_per_day > 1 and len(ranked) > request.days:
                step_per_day = 2 if (is_live and self.max_pois_per_day >= 3) else 1
                if len(ranked) > request.days * step_per_day or step_per_day == 1:
                    return ranked[: request.days * step_per_day], step_per_day, True

            # Repair Round 2 (or Round 1 when max_pois_per_day == 1):
            # Replace expensive paid POIs with free/lower-cost POIs from the ranked pool
            def poi_cost_key(poi: CatalogPoi) -> tuple[int, int, str]:
                unit_upper = 0
                if self.cost_catalog is not None:
                    quote = self.cost_catalog.activity_price(
                        poi.poi_id, bundle.destination.place_id
                    )
                    if quote is not None and quote.unit_price_range_vnd is not None:
                        unit_upper = quote.unit_price_range_vnd.upper
                overlap = len(interests & set(poi.categories))
                return (unit_upper, -overlap, poi.poi_id)

            cheaper_pois = sorted(ranked, key=poi_cost_key)
            return cheaper_pois[: request.days], 1, True

        if time_exceeded:
            if attempt == 1:
                # Enable adaptive_trim to drop trailing optional POIs that overflow day window
                return ranked, self.max_pois_per_day, True
            # Attempt 2: Pick shortest locked visit duration POIs at 1 POI per day
            shorter_pois = sorted(
                ranked,
                key=lambda p: (
                    p.visit_minutes_range.lower,
                    -len(interests & set(p.categories)),
                    p.poi_id,
                ),
            )
            return shorter_pois[: request.days], 1, True

        return ranked[: request.days], 1, True

    def _node_budget_agent(self, state: CoordinatorStateV2) -> dict:
        request = state["request"]
        bundle = state["poi_bundle"]
        schedule_res = state["current_schedule"]
        budget_res = self.budget_agent.evaluate(
            request=request,
            resolved_locations=bundle.resolved_locations,
            transport=schedule_res.transport,
            days=schedule_res.days,
        )
        return {"current_budget": budget_res}

    def _evaluate(
        self, request: PlanRequestV2, bundle: POISelectionBundle,
        schedule_res: TimelineScheduleResult, budget_res: BudgetCalculationResult,
        candidate_id: str, attempt: int,
    ) -> EvaluatedCandidate:
        sources = self._collect_sources(schedule_res, budget_res, bundle)
        assumptions = self._collect_assumptions(schedule_res, budget_res)
        explanations = list(schedule_res.explanations)
        warnings = self._collect_warnings(schedule_res, budget_res)

        outcome = self.validator.validate(
            candidate_id=candidate_id,
            request=request,
            resolved_locations=bundle.resolved_locations,
            transport=schedule_res.transport,
            days=schedule_res.days,
            budget=budget_res.budget,
            poi_registry=bundle.poi_registry,
            sources=sources,
            assumptions=assumptions,
            explanations=explanations,
            interest_match=schedule_res.interest_match,
            travel_minutes_upper=schedule_res.travel_minutes_upper,
            extra_violations=[*schedule_res.violations, *budget_res.violations],
            extra_unknowns=budget_res.unknowns,
        )

        fp = candidate_fingerprint(schedule_res.days, schedule_res.transport)

        return EvaluatedCandidate(
            candidate_id=candidate_id,
            attempt_index=attempt,
            fingerprint=fp,
            schedule_result=schedule_res,
            budget_result=budget_res,
            sources=sources,
            assumptions=assumptions,
            explanations=explanations,
            warnings=warnings,
            outcome=outcome,
        )

    def _node_validator(self, state: CoordinatorStateV2) -> dict:
        request = state["request"]
        ledger = state["ledger"]
        bundle = state["poi_bundle"]
        attempt = state.get("attempt_index", 0)
        schedule_res = state["current_schedule"]
        budget_res = state["current_budget"]
        seen_fingerprints = set(state.get("seen_fingerprints", set()))
        best_valid = state.get("best_valid")
        best_diagnostic = state.get("best_diagnostic")
        prev_candidate = state.get("last_candidate")

        candidate_id = f"CP-{attempt + 1}"

        def evaluate(schedule: TimelineScheduleResult) -> EvaluatedCandidate:
            cost = budget_res if schedule is schedule_res else self.budget_agent.evaluate(
                request=request, resolved_locations=bundle.resolved_locations,
                transport=schedule.transport, days=schedule.days,
            )
            return self._evaluate(request, bundle, schedule, cost, candidate_id, attempt)

        evaluated = evaluate(schedule_res)
        # Changing places cannot reduce the locked room/night and meal quantities.
        fixed_upper = sum(
            item.amount_range_vnd.upper for item in budget_res.budget.items
            if item.cost_id in ("C-STAY", "C-FOOD") and item.amount_range_vnd
        )
        fixed_over = (
            self.catalog.data_mode == "live"
            and fixed_upper > request.budget_vnd
            and not evaluated.outcome.rejected_from_candidates
            and {v.code for v in evaluated.outcome.report.violations} == {"BUDGET_EXCEEDED"}
        )
        if fixed_over:
            amount = f"{fixed_upper:,}".replace(",", ".")
            evaluated.warnings.append(WarningV2(
                code="FIXED_COST_LIMIT",
                message=f"Riêng tiền phòng và ăn uống có thể tới {amount} ₫ cho cả nhóm. "
                        "Đổi điểm tham quan không đủ để giảm mức dự toán cao nhất. "
                        "Hãy giảm số ngày hoặc tăng ngân sách.",
            ))
        # A valid repair can still use the remaining allowance for optional stops.
        if (
            self.catalog.data_mode == "live"
            and self.eval_mode == "M1"
            and not fixed_over
            and (attempt == 0 or evaluated.outcome.report.feasibility == "feasible")
        ):
            evaluated = improve_live(request, bundle, evaluated, evaluate, ledger)
        schedule_res = evaluated.schedule_result
        budget_res = evaluated.budget_result
        outcome = evaluated.outcome
        warnings = evaluated.warnings
        fp = evaluated.fingerprint
        is_duplicate_fp = fp in seen_fingerprints
        seen_fingerprints.add(fp)
        warning_codes = tuple(w.code for w in warnings)
        attempt_trace = AttemptTrace(
            attempt_index=attempt,
            candidate_id=candidate_id,
            feasibility=outcome.report.feasibility,
            status=outcome.status,
            rejected_from_candidates=outcome.rejected_from_candidates,
            violation_codes=tuple(v.code for v in outcome.report.violations),
            unknown_codes=tuple(u.code for u in outcome.report.unknowns),
            warning_codes=warning_codes,
            fallback_used=any(code in FALLBACK_WARNING_CODES for code in warning_codes),
            scheduled_poi_count=len(schedule_res.scheduled_pois),
            travel_minutes_upper=outcome.report.soft_score.travel_minutes_upper,
            budget_upper_vnd=outcome.report.soft_score.budget_upper_vnd,
        )
        attempt_traces = [*state.get("attempt_traces", []), attempt_trace]

        # Update best_valid and best_diagnostic if candidate is not structurally rejected
        if not outcome.rejected_from_candidates:
            if not outcome.report.violations:
                if best_valid is None or candidate_priority_key(evaluated) < (
                    candidate_priority_key(best_valid)
                ):
                    best_valid = evaluated
            else:
                if best_diagnostic is None or (
                    len(outcome.report.violations),
                    len(outcome.report.unknowns),
                    -len(schedule_res.scheduled_pois),
                    candidate_priority_key(evaluated),
                ) < (
                    len(best_diagnostic.outcome.report.violations),
                    len(best_diagnostic.outcome.report.unknowns),
                    -len(best_diagnostic.schedule_result.scheduled_pois),
                    candidate_priority_key(best_diagnostic),
                ):
                    best_diagnostic = evaluated

        if fixed_over:
            return {
                "best_valid": best_valid,
                "best_diagnostic": best_diagnostic,
                "last_candidate": evaluated,
                "attempt_traces": attempt_traces,
                "should_repair": False,
                "termination_reason": "no_progress",
            }

        # Check if we achieved a valid candidate with 0 hard violations
        if not outcome.report.violations and not outcome.rejected_from_candidates:
            return {
                "seen_fingerprints": seen_fingerprints,
                "best_valid": best_valid,
                "best_diagnostic": best_diagnostic,
                "last_candidate": evaluated,
                "attempt_traces": attempt_traces,
                "should_repair": False,
                "termination_reason": "accepted",
            }

        if request.extra_activity:
            return {
                "last_candidate": evaluated, "attempt_traces": attempt_traces,
                "should_repair": False, "termination_reason": "no_progress",
            }

        # Check if this repair attempt failed to make progress over the previous attempt
        if attempt > 0 and (
            is_duplicate_fp or not self._made_repair_progress(prev_candidate, evaluated)
        ):
            return {
                "seen_fingerprints": seen_fingerprints,
                "best_valid": best_valid,
                "best_diagnostic": best_diagnostic,
                "last_candidate": evaluated,
                "attempt_traces": attempt_traces,
                "should_repair": False,
                "termination_reason": "no_progress",
            }

        # Check resource budget before opening another repair round
        if ledger.is_exhausted() or (
            best_diagnostic and ledger.total_http_calls() + request.days * 2 + 1
            > ledger.limits.external_http_calls
        ):
            return {
                "seen_fingerprints": seen_fingerprints,
                "best_valid": best_valid,
                "best_diagnostic": best_diagnostic,
                "last_candidate": evaluated,
                "attempt_traces": attempt_traces,
                "should_repair": False,
                "termination_reason": "resource_limit",
            }

        # Check if repair ceiling (max 2 repair rounds) has been reached
        if ledger.repair_rounds >= self.max_repair_rounds:
            return {
                "seen_fingerprints": seen_fingerprints,
                "best_valid": best_valid,
                "best_diagnostic": best_diagnostic,
                "last_candidate": evaluated,
                "attempt_traces": attempt_traces,
                "should_repair": False,
                "termination_reason": "repair_limit",
            }

        repair_req = self._build_repair_request(
            evaluated, ledger, max_repair_rounds=self.max_repair_rounds
        )
        if not repair_req.allowed_changes:
            return {
                "seen_fingerprints": seen_fingerprints,
                "best_valid": best_valid,
                "best_diagnostic": best_diagnostic,
                "last_candidate": evaluated,
                "attempt_traces": attempt_traces,
                "should_repair": False,
                "termination_reason": "no_progress",
            }

        ledger.repair_rounds += 1
        return {
            "attempt_index": attempt + 1,
            "repair_request": repair_req,
            "seen_fingerprints": seen_fingerprints,
            "best_valid": best_valid,
            "best_diagnostic": best_diagnostic,
            "last_candidate": evaluated,
            "attempt_traces": attempt_traces,
            "should_repair": True,
        }

    @staticmethod
    def _made_repair_progress(
        prev: EvaluatedCandidate | None, current: EvaluatedCandidate
    ) -> bool:
        if prev is None:
            return True
        if prev.outcome.rejected_from_candidates and not current.outcome.rejected_from_candidates:
            return True
        prev_v = len(prev.outcome.report.violations)
        curr_v = len(current.outcome.report.violations)
        if curr_v < prev_v:
            return True
        if curr_v > prev_v:
            return False

        # Same violation count: check if travel time or budget overrun strictly improved
        prev_travel = prev.outcome.report.soft_score.travel_minutes_upper
        curr_travel = current.outcome.report.soft_score.travel_minutes_upper
        if (
            prev_travel is not None
            and curr_travel is not None
            and curr_travel < prev_travel
        ):
            return True

        prev_budget = (
            prev.budget_result.budget.total_range_vnd.upper
            if prev.budget_result.budget.total_range_vnd
            else prev.budget_result.budget.known_subtotal_range_vnd.upper
        )
        curr_budget = (
            current.budget_result.budget.total_range_vnd.upper
            if current.budget_result.budget.total_range_vnd
            else current.budget_result.budget.known_subtotal_range_vnd.upper
        )
        return curr_budget < prev_budget

    @staticmethod
    def _build_repair_request(
        cand: EvaluatedCandidate,
        ledger: ResourceLedgerV2,
        *,
        max_repair_rounds: int = MAX_REPAIR_ROUNDS,
    ) -> RepairRequestV2:
        violations = cand.outcome.report.violations
        reason_codes = [v.code for v in violations]
        allowed: list[AllowedChange] = []

        def _add_changes(*changes: AllowedChange) -> None:
            for change in changes:
                if change not in allowed:
                    allowed.append(change)

        if any(
            c in ("DAY_WINDOW_EXCEEDED", "DAILY_TRAVEL_CAP_EXCEEDED", "POI_OUTSIDE_OPENING_HOURS")
            for c in reason_codes
        ):
            _add_changes("remove_optional_poi", "reorder_stops", "adjust_visit_within_range")
        if any(c in ("POI_NOT_IN_CONTEXT", "DUPLICATE_POI_SCHEDULED") for c in reason_codes):
            _add_changes("replace_poi", "remove_optional_poi")
        if any(
            c in ("POI_VISIT_RANGE_CHANGED", "POI_VISIT_DURATION_OUT_OF_RANGE")
            for c in reason_codes
        ):
            _add_changes("adjust_visit_within_range", "replace_poi")
        if any(
            c
            in (
                "CLOCK_OVERLAP_OR_GAP",
                "DAILY_BREAK_MINIMUM_UNMET",
                "DAY_COUNT_MISMATCH",
                "ORIGIN_ANCHOR_MISSING",
                "RETURN_ANCHOR_MISSING",
                "DESTINATION_ANCHOR_MISSING",
                "STAY_ANCHOR_DISCONTINUITY",
                "STOP_ID_DUPLICATE",
                "LEG_SEQUENCE_INVALID",
                "BREAK_REFERENCE_INVALID",
                "INVALID_TRANSIT_LEG",
            )
            for c in reason_codes
        ):
            _add_changes("reorder_stops", "adjust_visit_within_range", "remove_optional_poi")
        if "BUDGET_EXCEEDED" in reason_codes:
            hint_changes = (
                cand.budget_result.repair_hints.suggested_changes
                if cand.budget_result.repair_hints is not None
                else ()
            )
            _add_changes(*(hint_changes or ("remove_optional_poi", "replace_poi")))

        return RepairRequestV2(
            candidate_id=cand.candidate_id,
            reason_codes=reason_codes,
            violations=violations,
            missing_cost_ids=list(cand.budget_result.budget.missing_cost_ids),
            allowed_changes=allowed,
            remaining_budget=ledger.remaining_budget(max_repair_rounds=max_repair_rounds),
        )

    def _node_finalize(self, state: CoordinatorStateV2) -> dict:
        request = state["request"]
        request_id = state["request_id"]
        ledger = state["ledger"]
        bundle = state["poi_bundle"]
        termination_reason = state.get("termination_reason", "accepted")

        if termination_reason == "no_data" or not bundle.ranked_pois:
            response = self._build_no_data_response(request, request_id, bundle, ledger)
            return {"response": response}

        chosen = state.get("best_valid") or state.get("best_diagnostic") or state.get(
            "last_candidate"
        )
        assert chosen is not None, "Coordinator must have at least one evaluated candidate"

        if "rag_citations" in state:
            rag_citations = list(state["rag_citations"])
        elif self.eval_mode == "M1" and self.rag_retriever is not None:
            rag_citations = list(
                self.rag_retriever.retrieve(request, bundle=bundle, ledger=ledger)
            )
        else:
            rag_citations = []

        total = chosen.budget_result.budget.total_range_vnd
        chosen_pois = [p for p in chosen.schedule_result.scheduled_pois if not p.dining]
        if self.catalog.data_mode == "live":
            for day in chosen.schedule_result.days:
                last = day.stops[-1] if day.stops else None
                if not last or not last.arrival_time:
                    continue
                gap = to_minutes(request.constraints.day_end) - to_minutes(last.arrival_time)
                if last.kind == "origin_anchor" and gap > 90:
                    day.free_time_reason = f"Dự kiến về đến {bundle.origin.name} lúc {last.arrival_time}."
                elif gap > 90:
                    day.free_time_reason = (
                        f"Bạn còn {gap // 60} giờ {gap % 60:02d} phút tự do đến "
                        f"{request.constraints.day_end}."
                    )
                    used = {s.poi_id for d in chosen.schedule_result.days for s in d.stops if s.poi_id}
                    venues = [p for p in bundle.ranked_pois if p.poi_id not in used and p.preference_score >= 0]
                    if total and total.upper >= request.budget_vnd:
                        day.free_time_reason = "Dự toán đã chạm ngân sách của nhóm."
                    elif chosen.outcome.report.feasibility == "feasible":
                        if venues:
                            day.available_extras.append("visit")
                        if any(p.dining == "cafe" and p.opening_hours and p.poi_id not in used
                               for p in bundle.dining) and last.arrival_time < "17:00":
                            day.available_extras.append("cafe")
                        if request.constraints.day_end >= "19:00" and any(
                            p.opening_hours and p.opening_hours[-5:] >= "19:00" for p in venues
                        ):
                            day.available_extras.append("evening")
                        if not venues:
                            day.free_time_reason = "Chưa tìm thấy thêm điểm tham quan phù hợp trong khu vực."
                        elif all(p.opening_hours and p.opening_hours[-5:] <= last.arrival_time
                                 for p in venues):
                            day.free_time_reason = "Các điểm tham quan còn lại đã đóng cửa vào giờ này."
                            day.available_extras = [x for x in day.available_extras if x == "cafe"]
                    if bundle.interpretation.intent and bundle.interpretation.intent.afternoon == "slow":
                        day.free_time_reason = "Bạn có thể dành thời gian còn lại để nghỉ ngơi theo mong muốn."
        geo_source_ids = sorted({*bundle.origin.source_ids, *bundle.destination.source_ids})
        if self.catalog.data_mode == "live":
            orig_display = vi_place_display_name(bundle.origin.name)
            dest_display = vi_place_display_name(bundle.destination.name)
            ic_mode_vi = vi_mode_label(
                chosen.schedule_result.transport.intercity.selected_mode,
                request.transport.intercity.label,
            )
            lc_mode_vi = vi_mode_label(
                chosen.schedule_result.transport.local.selected_mode,
                request.transport.local.label,
            )
            trip_label = "khứ hồi" if request.trip_type == "round_trip" else "một chiều"
            transport_phrase = (
                f"di chuyển tại chỗ bằng {lc_mode_vi}"
                if bundle.origin.place_id == bundle.destination.place_id
                else f"di chuyển liên tỉnh bằng {ic_mode_vi}, nội vùng bằng {lc_mode_vi}"
            )
            summary_text = (
                f"Lịch trình {request.days} ngày ({trip_label}) từ {orig_display} đến "
                f"{dest_display} ({transport_phrase}), gồm {len(chosen_pois)} điểm tham quan; "
                + (
                    f"dự toán {total.lower:,}–{total.upper:,} VND."
                    if total
                    else "chưa đủ dữ liệu giá để kết luận tổng chi phí."
                )
            )
        else:
            summary_text = (
                f"Lịch trình {request.days} ngày từ {bundle.origin.name} đến "
                f"{bundle.destination.name} với {len(chosen_pois)} điểm tham quan; "
                + (
                    f"dự toán {total.lower:,}–{total.upper:,} VND."
                    if total
                    else "chưa đủ dữ liệu giá để kết luận tổng chi phí."
                )
            )
        summary_exp = Explanation(
            explanation_id="E-SUMMARY",
            text=summary_text,
            source_ids=geo_source_ids,
        )
        rag_explanations = (
            [
                Explanation(
                    explanation_id=f"E-RAG-{idx}",
                    text=f"[{chunk.title}] {chunk.excerpt}",
                    citation_ids=[chunk.citation_id],
                )
                for idx, chunk in enumerate(rag_citations, start=1)
            ]
            if self.eval_mode == "M1" and self.llm_planner is not None
            else []
        )
        explanations = [summary_exp, *chosen.explanations, *rag_explanations]
        if request.preference_note:
            scheduled = {
                stop.poi_id for day in chosen.schedule_result.days for stop in day.stops
                if stop.poi_id
            }
            explanations.append(Explanation(
                explanation_id="E-PREFERENCES",
                text=preference_summary(bundle.preference_matches, scheduled),
            ))
            details = describe_intent(bundle.interpretation, bundle.preference_matches,
                                      chosen.schedule_result.days)
            for index, line in enumerate(details):
                explanations.append(Explanation(explanation_id=f"E-WISH-{index}", text=line))
        if self.catalog.data_mode == "live":
            for day in chosen.schedule_result.days:
                for stop in day.stops:
                    if stop.kind == "poi":
                        stop.visitor_info = visitor_info(stop.poi_id)
        draw = getattr(self.catalog, "draw_accepted_days", None)
        if callable(draw) and chosen.outcome.report.feasibility == "feasible":
            draw(chosen.schedule_result.days)
        usage = self._merged_resource_usage(
            ledger, repair_rounds=ledger.repair_rounds, termination_reason=termination_reason
        )

        response = PlanResponseV2(
            pace=request.pace if self.catalog.data_mode == "live" else None,
            request_id=request_id,
            generated_at=datetime.now(UTC),
            status=chosen.outcome.status,
            feasibility=chosen.outcome.report.feasibility,
            data_mode=self.catalog.data_mode,
            resolved_locations=bundle.resolved_locations,
            transport=chosen.schedule_result.transport,
            days=chosen.schedule_result.days,
            budget=chosen.budget_result.budget,
            sources=chosen.sources,
            assumptions=chosen.assumptions,
            rag_citations=rag_citations,
            explanations=explanations,
            validation=chosen.outcome.report,
            warnings=chosen.warnings,
            resource_usage=usage,
        )
        return {"response": response}

    def _build_no_data_response(
        self,
        request: PlanRequestV2,
        request_id: str,
        bundle: POISelectionBundle,
        ledger: ResourceLedgerV2,
    ) -> PlanResponseV2:
        budget_res = self.budget_agent.evaluate(
            request=request,
            resolved_locations=bundle.resolved_locations,
            transport=bundle.transport,
            days=[],
        )
        geo_source_ids = sorted({*bundle.origin.source_ids, *bundle.destination.source_ids})
        source_ids = set(geo_source_ids)
        for a in budget_res.assumptions:
            source_ids.update(a.source_ids)
        sources = self._merge_sources(source_ids, budget_res.sources)
        assumptions = list(budget_res.assumptions)
        data_label = "dữ liệu mẫu" if self.catalog.data_mode == "fixture" else "nguồn tra cứu"
        warnings: list[WarningV2] = []
        if self.catalog.data_mode == "fixture":
            warnings.append(
                WarningV2(
                    code="FIXTURE_DATA",
                    message="Kết quả dùng dữ liệu mẫu tự dựng để phát triển; không phải tra cứu trực "
                    "tiếp.",
                )
            )
        warnings.extend(budget_res.warnings)
        warnings.append(
            WarningV2(
                code="NO_POI_FOUND",
                message=f"Không tìm thấy địa điểm có nguồn tại điểm đến trong {data_label}.",
                affected_refs=[bundle.destination.place_id],
            )
        )
        outcome = self.validator.validate(
            candidate_id="CP-1",
            request=request,
            resolved_locations=bundle.resolved_locations,
            transport=bundle.transport,
            days=[],
            budget=budget_res.budget,
            poi_registry=bundle.poi_registry,
            sources=sources,
            assumptions=assumptions,
            explanations=[],
            interest_match=1.0,
            travel_minutes_upper=None,
            extra_violations=budget_res.violations,
            extra_unknowns=budget_res.unknowns,
        )
        explanations = [
            Explanation(
                explanation_id="E-SUMMARY",
                text=(
                    f"Không tìm thấy điểm tham quan có nguồn tại {bundle.destination.name} "
                    "để lập lịch trình."
                ),
                source_ids=geo_source_ids,
            )
        ]
        usage = self._merged_resource_usage(ledger, repair_rounds=0, termination_reason="no_data")
        return PlanResponseV2(
            pace=request.pace if self.catalog.data_mode == "live" else None,
            request_id=request_id,
            generated_at=datetime.now(UTC),
            status="no_data",
            feasibility=outcome.report.feasibility,
            data_mode=self.catalog.data_mode,
            resolved_locations=bundle.resolved_locations,
            transport=bundle.transport,
            days=[],
            budget=budget_res.budget,
            sources=sources,
            assumptions=assumptions,
            rag_citations=[],
            explanations=explanations,
            validation=outcome.report,
            warnings=warnings,
            resource_usage=usage,
        )

    @staticmethod
    def _merged_resource_usage(
        ledger: ResourceLedgerV2, *, repair_rounds: int, termination_reason: str
    ) -> ResourceUsage:
        req_budget = current_budget()
        merged_model_calls = max(ledger.model_calls, req_budget.model_calls)
        merged_http_calls = ledger.total_http_calls()
        merged_tokens = max(ledger.total_tokens, req_budget.total_tokens)
        return ResourceUsage(
            external_http_calls=merged_http_calls,
            model_calls=merged_model_calls,
            total_tokens=merged_tokens,
            elapsed_ms=ledger.elapsed_ms(),
            repair_rounds=repair_rounds,
            termination_reason=termination_reason,
        )

    def _collect_sources(
        self,
        schedule_res: TimelineScheduleResult,
        budget_res: BudgetCalculationResult,
        bundle: POISelectionBundle | None = None,
    ) -> list[SourceRefV2]:
        geo_ids = (
            {*bundle.origin.source_ids, *bundle.destination.source_ids}
            if bundle is not None
            else set()
        )
        source_ids = set(schedule_res.source_ids) | geo_ids
        for assumption in budget_res.assumptions:
            source_ids.update(assumption.source_ids)
        for item in budget_res.budget.items:
            source_ids.update(item.source_ids)
        return self._merge_sources(source_ids, budget_res.sources)

    def _merge_sources(
        self, source_ids: set[str], extra_sources: list[SourceRefV2]
    ) -> list[SourceRefV2]:
        sources = self.catalog.sources(source_ids)
        existing_ids = {s.id for s in sources}
        for extra in extra_sources:
            if extra.id not in existing_ids:
                sources.append(extra)
                existing_ids.add(extra.id)
        if SOURCE_USER_PRICE in source_ids and SOURCE_USER_PRICE not in existing_ids:
            sources.append(
                SourceRefV2(
                    id=SOURCE_USER_PRICE,
                    provider="user",
                    kind="price",
                    retrieved_at=datetime.now(UTC),
                    attribution="Giá do người dùng nhập; là ước tính, không phải giá đã xác minh.",
                    provenance_mode="user",
                )
            )
        if SOURCE_VN_HUB_REF in source_ids and SOURCE_VN_HUB_REF not in existing_ids:
            sources.append(vn_hub_source_ref())
        if SOURCE_VN_GUIDE_POI in source_ids and SOURCE_VN_GUIDE_POI not in existing_ids:
            sources.append(vn_guide_poi_source_ref())
        return sources

    @staticmethod
    def _collect_assumptions(
        schedule_res: TimelineScheduleResult,
        budget_res: BudgetCalculationResult,
    ) -> list[Assumption]:
        by_id: dict[str, Assumption] = {}
        for item in schedule_res.assumptions:
            by_id.setdefault(item.assumption_id, item)
        for item in budget_res.assumptions:
            by_id[item.assumption_id] = item
        return list(by_id.values())

    def _collect_warnings(
        self,
        schedule_res: TimelineScheduleResult,
        budget_res: BudgetCalculationResult,
    ) -> list[WarningV2]:
        warnings: list[WarningV2] = []
        if self.catalog.data_mode == "fixture":
            warnings.append(
                WarningV2(
                    code="FIXTURE_DATA",
                    message="Kết quả dùng dữ liệu mẫu tự dựng để phát triển; không phải tra cứu "
                    "trực tiếp.",
                )
            )
        if current_budget().cache.get("approximate_admin_route"):
            warnings.append(WarningV2(
                code="APPROXIMATE_ADMIN_ROUTE",
                message="Tâm khu vực cách xa đường ô tô. Giờ đi được ước tính từ đường gần đó "
                "trong bán kính 1,5 km. Hãy kiểm tra điểm đón trước khi đi.",
            ))
        warnings.extend(schedule_res.warnings)
        warnings.extend(budget_res.warnings)
        return warnings

    def plan_with_trace(
        self, request: PlanRequestV2, *, request_id: str
    ) -> tuple[PlanResponseV2, PlanExecutionTrace]:
        with ensure_request_scope():
            ledger = ResourceLedgerV2(limits=self.limits)
            result = self.graph.invoke(
                {
                    "request": request,
                    "request_id": request_id,
                    "ledger": ledger,
                },
                config={"recursion_limit": 25},
            )
        response = result["response"]
        bundle = result.get("poi_bundle")
        trace = PlanExecutionTrace(
            eval_mode=self.eval_mode,
            attempts=tuple(result.get("attempt_traces", [])),
            termination_reason=response.resource_usage.termination_reason,
            rag_citation_count=len(response.rag_citations),
            poi_registry_size=len(bundle.poi_registry) if bundle is not None else 0,
        )
        return response, trace

    def plan(self, request: PlanRequestV2, *, request_id: str) -> PlanResponseV2:
        response, _ = self.plan_with_trace(request, request_id=request_id)
        return response
