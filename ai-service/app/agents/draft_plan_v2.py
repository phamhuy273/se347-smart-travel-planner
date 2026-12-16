"""Temporary /api/v2 plan builder for integration (issue #11).

It arranges catalog data into the contract shape so the frontend, Planning and Budget
owners can integrate. In production/coordinator flows (issue #9), `CoordinatorPlanServiceV2`
implements the same `PlanBuilderV2` port with independent validation and bounded repair.
"""

import time
from datetime import UTC, datetime
from typing import Protocol

from app.core.budget_v2 import BudgetCalculator, CostCatalog
from app.core.catalog_v2 import SOURCE_GEO, CatalogPoi, PlaceCatalog
from app.core.timeline_v2 import (
    DayScheduler,
    select_intercity_mode,
    select_local_mode,
)
from app.models.contracts_v2 import (
    Assumption,
    BudgetSummaryV2,
    Explanation,
    ItineraryDayV2,
    ModeSelection,
    PlanRequestV2,
    PlanResponseV2,
    ResolvedLocationsV2,
    ResourceUsage,
    SoftScore,
    SourceRefV2,
    TransportSelection,
    UnknownRequirement,
    ValidationReport,
    Violation,
    WarningV2,
)

MAX_POIS_PER_DAY = 3
SOURCE_USER_PRICE = "S-USER-PRICE"


class PlanBuilderV2(Protocol):
    """Port for POST /api/v2/plans; the Coordinator flow implements the same method."""

    def plan(self, request: PlanRequestV2, *, request_id: str) -> PlanResponseV2: ...


class DraftPlanService:
    def __init__(
        self,
        catalog: PlaceCatalog,
        cost_catalog: CostCatalog | None = None,
        max_pois_per_day: int = MAX_POIS_PER_DAY,
    ) -> None:
        self.catalog = catalog
        self.cost_catalog = cost_catalog
        self.max_pois_per_day = max_pois_per_day

    def plan(self, request: PlanRequestV2, *, request_id: str) -> PlanResponseV2:
        started = time.perf_counter()
        draft = _DraftPlan(
            self.catalog,
            request,
            cost_catalog=self.cost_catalog,
            max_pois_per_day=self.max_pois_per_day,
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return draft.response(request_id, elapsed_ms)


class _DraftPlan:
    def __init__(
        self,
        catalog: PlaceCatalog,
        request: PlanRequestV2,
        cost_catalog: CostCatalog | None = None,
        max_pois_per_day: int = MAX_POIS_PER_DAY,
    ) -> None:
        self.catalog = catalog
        self.cost_catalog = cost_catalog
        self.max_pois_per_day = max_pois_per_day
        self.request = request
        self.origin = catalog.resolve(request.origin, field="origin")
        self.destination = catalog.resolve(request.destination, field="destination")
        self.same_place = self.origin.place_id == self.destination.place_id
        self.source_ids: set[str] = {SOURCE_GEO}
        self.extra_sources: list[SourceRefV2] = []
        self.assumptions: dict[str, Assumption] = {}
        self.warnings: list[WarningV2] = [
            WarningV2(
                code="FIXTURE_DATA",
                message="Kết quả dùng dữ liệu mẫu tự dựng để phát triển; không phải tra cứu trực "
                "tiếp.",
            ),
            WarningV2(
                code="DRAFT_PLANNER",
                message="Lịch trình là kết quả tạm do API dựng để ghép thử; chưa qua luồng "
                "Coordinator/validator của nhóm.",
            ),
        ]
        self.unknowns: list[UnknownRequirement] = [
            UnknownRequirement(
                code="DRAFT_NOT_VALIDATED",
                affected_refs=[],
                requirement="Validator độc lập kiểm ràng buộc cứng.",
                message="Chưa có validator nên không kết luận lịch khả thi.",
            )
        ]
        self.violations: list[Violation] = []
        self.explanations: list[Explanation] = []
        self.transport = TransportSelection(
            intercity=self._select_intercity(), local=self._select_local()
        )
        self.pois = self._rank_pois(
            catalog.list_pois(self.destination.place_id), self.max_pois_per_day
        )
        self.days = self._build_days() if self.pois else []
        self.budget = self._build_budget()

    def _select_intercity(self) -> ModeSelection:
        return select_intercity_mode(self.catalog, self.request, self.origin, self.destination)

    def _select_local(self) -> ModeSelection:
        return select_local_mode(self.catalog, self.request, self.destination)

    def _rank_pois(
        self, pois: list[CatalogPoi], max_pois_per_day: int = MAX_POIS_PER_DAY
    ) -> list[CatalogPoi]:
        interests = set(self.request.interests)
        ranked = sorted(pois, key=lambda poi: -len(interests & set(poi.categories)))
        return ranked[: self.request.days * max_pois_per_day]

    def _build_days(self) -> list[ItineraryDayV2]:
        scheduler = DayScheduler(
            self.catalog,
            max_pois_per_day=getattr(self, "max_pois_per_day", MAX_POIS_PER_DAY),
            adaptive_trim=getattr(self, "adaptive_trim", False),
        )
        result = scheduler.schedule(
            self.request,
            origin=self.origin,
            destination=self.destination,
            transport=self.transport,
            candidate_pois=self.pois,
        )
        self.source_ids.update(result.source_ids)
        for assumption in result.assumptions:
            self.assumptions.setdefault(assumption.assumption_id, assumption)
        self.warnings.extend(result.warnings)
        self.violations.extend(result.violations)
        self.unknowns.extend(result.unknowns)
        self.explanations.extend(result.explanations)
        self.travel_minutes_upper = result.travel_minutes_upper
        self.pois = result.scheduled_pois
        return result.days

    def _build_budget(self) -> BudgetSummaryV2:
        calculator = BudgetCalculator(self.cost_catalog)
        resolved = ResolvedLocationsV2(
            origin=self.origin,
            destination=self.destination,
            relation="same_province"
            if self.origin.province == self.destination.province
            else "cross_province",
        )
        res = calculator.calculate(
            request=self.request,
            resolved_locations=resolved,
            transport=self.transport,
            days=self.days,
        )
        for a in res.assumptions:
            self.assumptions[a.assumption_id] = a
            self.source_ids.update(a.source_ids)
        self.warnings.extend(res.warnings)
        self.violations.extend(res.violations)
        self.unknowns.extend(res.unknowns)
        self.extra_sources.extend(res.sources)
        return res.budget

    def _sources(self) -> list[SourceRefV2]:
        sources = self.catalog.sources(self.source_ids)
        existing_ids = {s.id for s in sources}
        for extra in self.extra_sources:
            if extra.id not in existing_ids:
                sources.append(extra)
                existing_ids.add(extra.id)
        if SOURCE_USER_PRICE in self.source_ids and SOURCE_USER_PRICE not in existing_ids:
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
        return sources

    def response(self, request_id: str, elapsed_ms: int) -> PlanResponseV2:
        if not self.pois:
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
            self.travel_minutes_upper = None
        feasibility = "infeasible" if self.violations else "unverified"
        legs = [leg for day in self.days for leg in day.legs]
        missing_routes = any(leg.route_support == "unavailable" for leg in legs)
        if not self.days:
            status = "no_data"
        elif self.budget.manifest_complete and not missing_routes:
            status = "complete"
        else:
            status = "partial"
        interests = set(self.request.interests)
        chosen = self.pois if self.days else []
        interest_match = (
            1.0
            if not interests or not chosen
            else sum(1 for p in chosen if interests & set(p.categories)) / len(chosen)
        )
        total = self.budget.total_range_vnd
        self.explanations.insert(
            0,
            Explanation(
                explanation_id="E-SUMMARY",
                text=(
                    f"Lịch tạm {self.request.days} ngày từ {self.origin.name} đến "
                    f"{self.destination.name} với {len(chosen)} điểm tham quan mẫu; "
                    + (
                        f"dự toán {total.lower:,}–{total.upper:,} VND."
                        if total
                        else "chưa đủ dữ liệu giá để kết luận tổng chi phí."
                    )
                ),
                source_ids=[SOURCE_GEO],
            ),
        )
        validation = ValidationReport(
            candidate_id="DRAFT-1",
            feasibility=feasibility,
            violations=self.violations,
            unknowns=self.unknowns,
            soft_score=SoftScore(
                interest_match=round(interest_match, 3),
                travel_minutes_upper=self.travel_minutes_upper,
                budget_upper_vnd=total.upper if total else None,
            ),
        )
        origin, destination = self.origin, self.destination
        return PlanResponseV2(
            request_id=request_id,
            generated_at=datetime.now(UTC),
            status=status,
            feasibility=feasibility,
            data_mode=self.catalog.data_mode,
            resolved_locations=ResolvedLocationsV2(
                origin=origin,
                destination=destination,
                relation="same_province"
                if origin.province == destination.province
                else "cross_province",
            ),
            transport=self.transport,
            days=self.days,
            budget=self.budget,
            sources=self._sources(),
            assumptions=list(self.assumptions.values()),
            explanations=self.explanations,
            validation=validation,
            warnings=self.warnings,
            resource_usage=ResourceUsage(
                elapsed_ms=elapsed_ms,
                termination_reason="accepted" if self.days else "no_data",
            ),
        )
