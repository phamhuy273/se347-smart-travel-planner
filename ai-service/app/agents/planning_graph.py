"""Finite Coordinator -> POI -> Planning -> Budget graph for the P1 spike and v2 Coordinator."""

from datetime import UTC, datetime
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.coordinator_v2 import (
    BudgetAgentV2,
    CoordinatorPlanServiceV2,
    CoordinatorStateV2,
    EvalMode,
    LLMPlannerPortV2,
    POIAgentV2,
    RAGRetrieverPortV2,
    ResourceLedgerV2,
    candidate_fingerprint,
    candidate_priority_key,
)
from app.core.providers import PlacesProvider
from app.models.contracts import (
    BudgetItem,
    BudgetSummary,
    ItineraryDay,
    ItineraryStop,
    PlanRequest,
    PlanResponse,
    PoiCandidate,
    ResolvedLocations,
    ResolvedPlace,
    SourceRef,
    TransportSummary,
    WarningRef,
)

__all__ = [
    "BudgetAgentV2",
    "CoordinatorPlanServiceV2",
    "CoordinatorStateV2",
    "EvalMode",
    "LLMPlannerPortV2",
    "POIAgentV2",
    "PlanService",
    "PlanState",
    "RAGRetrieverPortV2",
    "ResourceLedgerV2",
    "candidate_fingerprint",
    "candidate_priority_key",
]


class PlanState(TypedDict, total=False):
    request: PlanRequest
    origin: ResolvedPlace
    destination: ResolvedPlace
    sources: list[SourceRef]
    pois: list[PoiCandidate]
    days: list[ItineraryDay]
    transport: TransportSummary
    budget: BudgetSummary
    warnings: list[WarningRef]
    status: str
    step_count: int


class PlanService:
    def __init__(self, provider: PlacesProvider, *, data_mode: str) -> None:
        self.provider = provider
        self.data_mode = data_mode
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(PlanState)
        graph.add_node("coordinator", self._coordinate)
        graph.add_node("poi_agent", self._select_pois)
        graph.add_node("planning_agent", self._plan_days)
        graph.add_node("budget_agent", self._estimate_budget)
        graph.add_edge(START, "coordinator")
        graph.add_edge("coordinator", "poi_agent")
        graph.add_edge("poi_agent", "planning_agent")
        graph.add_edge("planning_agent", "budget_agent")
        graph.add_edge("budget_agent", END)
        return graph.compile()

    def _coordinate(self, state: PlanState) -> dict:
        request = state["request"]
        origin, origin_source = self.provider.resolve(request.origin, field="origin")
        destination, destination_source = self.provider.resolve(
            request.destination, field="destination"
        )
        selected_mode = request.transport.preference
        return {
            "origin": origin,
            "destination": destination,
            "sources": [origin_source, destination_source],
            "transport": TransportSummary(
                selected_mode=selected_mode,
                reason=(
                    "Chưa có nguồn tuyến để đề xuất phương tiện."
                    if selected_mode == "suggest"
                    else "Phương tiện do người dùng chọn; chưa xác minh tuyến hoặc lịch chạy."
                ),
                route_support="unavailable",
            ),
            "step_count": state["step_count"] + 1,
        }

    def _select_pois(self, state: PlanState) -> dict:
        pois, sources = self.provider.list_pois(state["destination"])
        return {
            "pois": pois[:10],
            "sources": state["sources"] + sources,
            "step_count": state["step_count"] + 1,
        }

    def _plan_days(self, state: PlanState) -> dict:
        request = state["request"]
        pois = state["pois"]
        if not pois:
            return {"days": [], "step_count": state["step_count"] + 1}
        days = []
        for number in range(1, request.days + 1):
            day_pois = pois[number - 1 :: request.days]
            stops = [
                ItineraryStop(
                    poi_id=poi.id,
                    name=poi.name,
                    coordinates=poi.coordinates,
                    suggested_visit_minutes=90,
                    source_id=poi.source_id,
                    opening_hours=poi.opening_hours,
                )
                for poi in day_pois
            ]
            days.append(
                ItineraryDay(
                    day_number=number,
                    stops=stops,
                    legs=[],
                    notes=["Giờ tham quan và tuyến di chuyển chưa được xác minh."],
                )
            )
        return {"days": days, "step_count": state["step_count"] + 1}

    def _estimate_budget(self, state: PlanState) -> dict:
        # No pricing adapter exists yet. These items are unavailable, never fabricated.
        items = [
            BudgetItem(category=category, amount_vnd=None, evidence_level="unavailable")
            for category in ("transport", "stay", "food", "activity")
        ]
        budget = BudgetSummary.from_items(items, state["request"].budget_vnd)
        warnings = []
        if not state["pois"]:
            warnings.append(
                WarningRef(
                    code="NO_POI_FOUND", message="Không tìm thấy địa điểm trong nguồn dữ liệu."
                )
            )
        else:
            warnings.append(
                WarningRef(
                    code="ROUTE_MODE_UNSUPPORTED",
                    message="Chưa có dữ liệu tuyến phù hợp với phương tiện đã chọn.",
                )
            )
            if any(not day.stops for day in state["days"]):
                warnings.append(
                    WarningRef(
                        code="INSUFFICIENT_POI",
                        message="Chưa đủ địa điểm có nguồn để lấp đầy tất cả các ngày.",
                    )
                )
        warnings.append(
            WarningRef(
                code="PRICE_DATA_UNAVAILABLE",
                message="Chưa có dữ liệu giá để kết luận tổng chi phí hoặc mức phù hợp ngân sách.",
                affected_field="budget",
            )
        )
        return {
            "budget": budget,
            "warnings": warnings,
            "status": "partial" if state["pois"] else "no_data",
            "step_count": state["step_count"] + 1,
        }

    def plan(self, request: PlanRequest, *, request_id: str) -> PlanResponse:
        result = self.graph.invoke(
            {"request": request, "step_count": 0},
            config={"recursion_limit": 10},
        )
        if result["step_count"] != 4:
            raise RuntimeError("Unexpected graph step count")
        return PlanResponse(
            request_id=request_id,
            generated_at=datetime.now(UTC),
            status=result["status"],
            data_mode=self.data_mode,
            resolved_locations=ResolvedLocations(
                origin=result["origin"], destination=result["destination"]
            ),
            transport=result["transport"],
            days=result["days"],
            budget=result["budget"],
            sources=result["sources"],
            rag_citations=[],
            warnings=result["warnings"],
        )
