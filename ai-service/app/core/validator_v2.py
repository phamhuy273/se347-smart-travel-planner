"""Independent PlanValidator for /api/v2 (Issue #9 / SCRUM-22).

Combines timeline invariants (`TimelineValidator`), group cost manifest and arithmetic
verification (`BudgetCalculator`), and provenance/reference integrity checks without
relying on LLM assertions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.core.budget_v2 import BudgetCalculator
from app.core.timeline_v2 import TimelineValidator
from app.models.contracts_v2 import (
    Assumption,
    BudgetSummaryV2,
    Explanation,
    ItineraryDayV2,
    MinuteRange,
    MoneyRange,
    PlanRequestV2,
    ResolvedLocationsV2,
    SoftScore,
    SourceRefV2,
    TransportSelection,
    UnknownRequirement,
    ValidationReport,
    Violation,
)

REQUIRED_COST_IDS = ("C-OUT", "C-RETURN", "C-LOCAL", "C-STAY", "C-FOOD", "C-ACTIVITY")

STRUCTURAL_REJECT_CODES = frozenset(
    {
        "POI_NOT_IN_CONTEXT",
        "POI_VISIT_RANGE_CHANGED",
        "POI_VISIT_DURATION_OUT_OF_RANGE",
        "POI_OUTSIDE_OPENING_HOURS",
        "DUPLICATE_POI_SCHEDULED",
        "INVALID_TRANSIT_LEG",
        "STOP_ID_DUPLICATE",
        "LEG_SEQUENCE_INVALID",
        "BREAK_REFERENCE_INVALID",
        "TRANSPORT_MODE_CHANGED",
        "UNREGISTERED_SOURCE_REF",
        "UNREGISTERED_ASSUMPTION_REF",
        "COST_MANIFEST_INCOMPLETE",
        "COST_QUANTITY_BASIS_MISMATCH",
        "COST_ARITHMETIC_MISMATCH",
        "COST_SUBTOTAL_MISMATCH",
    }
)


@dataclass(frozen=True)
class PlanValidationOutcome:
    """Complete outcome of independent validation on a CandidatePlan."""

    report: ValidationReport
    status: Literal["complete", "partial", "no_data"]
    rejected_from_candidates: bool


class PlanValidatorV2:
    """Independent validator enforcing timeline, budget, and provenance invariants."""

    def __init__(self, timeline_validator: TimelineValidator | None = None) -> None:
        self.timeline_validator = timeline_validator or TimelineValidator()

    def validate(
        self,
        *,
        candidate_id: str,
        request: PlanRequestV2,
        resolved_locations: ResolvedLocationsV2,
        transport: TransportSelection,
        days: list[ItineraryDayV2],
        budget: BudgetSummaryV2,
        poi_registry: dict[str, MinuteRange],
        sources: list[SourceRefV2],
        assumptions: list[Assumption],
        explanations: list[Explanation] | None = None,
        interest_match: float = 1.0,
        travel_minutes_upper: int | None = None,
        extra_violations: list[Violation] | None = None,
        extra_unknowns: list[UnknownRequirement] | None = None,
    ) -> PlanValidationOutcome:
        explanations = explanations or []
        violations: list[Violation] = list(extra_violations or [])
        unknowns: list[UnknownRequirement] = list(extra_unknowns or [])

        # 1. Timeline & locked POI dwell validation
        timeline_res = self.timeline_validator.validate(
            request,
            resolved_locations,
            days,
            poi_registry=poi_registry,
        )
        violations.extend(timeline_res.violations)
        unknowns.extend(timeline_res.unknowns)

        # Check that all POI stops belong to the locked request context
        for day in days:
            for stop in day.stops:
                if stop.kind == "poi" and (stop.poi_id is None or stop.poi_id not in poi_registry):
                    violations.append(
                        Violation(
                            code="POI_NOT_IN_CONTEXT",
                            affected_refs=[stop.stop_id],
                            observed={"poi_id": stop.poi_id},
                            limit={"allowed_poi_ids": sorted(poi_registry.keys())},
                            message=(
                                f"Điểm dừng {stop.stop_id} tham chiếu POI '{stop.poi_id}' "
                                "không nằm trong danh mục đã khóa của chuyến đi."
                            ),
                        )
                    )

        # 2. Concrete transport mode preservation
        req_intercity = request.transport.intercity.preference
        if req_intercity != "suggest" and transport.intercity.selected_mode != req_intercity:
            violations.append(
                Violation(
                    code="TRANSPORT_MODE_CHANGED",
                    affected_refs=["transport.intercity"],
                    observed={"selected_mode": transport.intercity.selected_mode},
                    limit={"requested_mode": req_intercity},
                    message=(
                        "Không được tự ý thay đổi phương tiện liên vùng cụ thể "
                        f"('{req_intercity}') mà người dùng đã chọn."
                    ),
                )
            )

        req_local = request.transport.local.preference
        if req_local != "suggest" and transport.local.selected_mode != req_local:
            violations.append(
                Violation(
                    code="TRANSPORT_MODE_CHANGED",
                    affected_refs=["transport.local"],
                    observed={"selected_mode": transport.local.selected_mode},
                    limit={"requested_mode": req_local},
                    message=(
                        "Không được tự ý thay đổi phương tiện nội vùng cụ thể "
                        f"('{req_local}') mà người dùng đã chọn."
                    ),
                )
            )

        # 3. Budget & required manifest verification
        self._validate_budget(request, budget, violations, unknowns)
        if any(s.purpose in ("meal", "cafe") for d in days for s in d.stops):
            items = {item.cost_id: item for item in budget.items}
            meals = [s.stop_id for d in days for s in d.stops if s.purpose == "meal"]
            cafes = [s.stop_id for d in days for s in d.stops if s.purpose == "cafe"]
            visits = [s.stop_id for d in days for s in d.stops
                      if s.kind == "poi" and s.purpose not in ("meal", "cafe")]
            expected = {"C-FOOD": meals, "C-ACTIVITY": visits}
            if cafes:
                expected["C-OTHER"] = cafes
            for cid, refs in expected.items():
                item = items.get(cid)
                if item is None or (sorted(item.basis_refs) != sorted(refs)
                             or (cid == "C-FOOD" and item.quantity != budget.quantity_basis.person_meals)
                             or (cid == "C-ACTIVITY" and item.quantity != len(visits) * request.travelers)
                             or (cid == "C-OTHER" and item.evidence_level == "not_applicable")):
                    violations.append(Violation(
                        code="COST_ACTIVITY_MISMATCH",
                        affected_refs=[cid],
                        observed={"stops": item.basis_refs, "quantity": item.quantity} if item else {},
                        limit={"stops": refs},
                        message="Khoản chi không khớp với loại điểm dừng trong lịch.",
                    ))

        # 4. Provenance & reference integrity across stops, legs, budget items, explanations
        self._validate_references(
            days=days,
            budget=budget,
            explanations=explanations,
            sources=sources,
            assumptions=assumptions,
            violations=violations,
        )

        dedup_violations = self._deduplicate_violations(violations)
        dedup_unknowns = self._deduplicate_unknowns(unknowns)

        rejected = any(v.code in STRUCTURAL_REJECT_CODES for v in dedup_violations)
        if dedup_violations:
            feasibility: Literal["feasible", "unverified", "infeasible"] = "infeasible"
        elif dedup_unknowns:
            feasibility = "unverified"
        else:
            feasibility = "feasible"

        legs = [leg for day in days for leg in day.legs]
        missing_routes = any(leg.route_support == "unavailable" for leg in legs)
        empty_poi_days = any(not any(s.kind == "poi" for s in day.stops) for day in days)
        if not days:
            status: Literal["complete", "partial", "no_data"] = "no_data"
        elif budget.manifest_complete and not missing_routes and not empty_poi_days:
            status = "complete"
        else:
            status = "partial"

        computed_travel = (
            travel_minutes_upper
            if travel_minutes_upper is not None
            else timeline_res.travel_minutes_upper
        )
        budget_upper = budget.total_range_vnd.upper if budget.total_range_vnd is not None else None

        report = ValidationReport(
            candidate_id=candidate_id,
            feasibility=feasibility,
            violations=dedup_violations,
            unknowns=dedup_unknowns,
            soft_score=SoftScore(
                interest_match=round(max(0.0, min(1.0, interest_match)), 3),
                travel_minutes_upper=computed_travel if days else None,
                budget_upper_vnd=budget_upper,
            ),
        )
        return PlanValidationOutcome(
            report=report,
            status=status,
            rejected_from_candidates=rejected,
        )

    def _validate_budget(
        self,
        request: PlanRequestV2,
        budget: BudgetSummaryV2,
        violations: list[Violation],
        unknowns: list[UnknownRequirement],
    ) -> None:
        by_id = {item.cost_id: item for item in budget.items}
        missing_obligations = sorted(set(REQUIRED_COST_IDS) - set(by_id.keys()))
        non_required = [item.cost_id for item in budget.items if not item.required]
        if missing_obligations or non_required or len(by_id) != len(budget.items):
            violations.append(
                Violation(
                    code="COST_MANIFEST_INCOMPLETE",
                    affected_refs=missing_obligations or non_required,
                    observed={"present_cost_ids": [item.cost_id for item in budget.items]},
                    limit={"required_cost_ids": list(REQUIRED_COST_IDS)},
                    message="Bảng kê chi phí thiếu hạng mục nghĩa vụ bắt buộc hoặc bị trùng mã.",
                )
            )

        expected_basis = BudgetCalculator.compute_quantity_basis(request)
        if budget.quantity_basis != expected_basis:
            violations.append(
                Violation(
                    code="COST_QUANTITY_BASIS_MISMATCH",
                    affected_refs=["budget.quantity_basis"],
                    observed=budget.quantity_basis.model_dump(),
                    limit=expected_basis.model_dump(),
                    message="Cơ sở số lượng phòng/đêm/bữa không khớp thông số yêu cầu.",
                )
            )

        known_lower = 0
        known_upper = 0
        unavailable_ids: list[str] = []

        for item in budget.items:
            if item.evidence_level == "unavailable" or item.quantity is None:
                unavailable_ids.append(item.cost_id)
                continue
            if item.evidence_level in ("verified", "estimate"):
                if item.amount_range_vnd is None or (
                    item.unit_price_range_vnd is None and item.cost_id != "C-ACTIVITY"
                ):
                    violations.append(
                        Violation(
                            code="COST_ARITHMETIC_MISMATCH",
                            affected_refs=[item.cost_id],
                            observed={"amount_range_vnd": None},
                            limit={"required": "non_null_price_and_amount"},
                            message=f"Khoản {item.cost_id} thiếu đơn giá hoặc thành tiền.",
                        )
                    )
                    continue
                if item.unit_price_range_vnd is not None:
                    expected_amount = BudgetCalculator.multiply_money_range(
                        item.quantity, item.unit_price_range_vnd
                    )
                    if item.amount_range_vnd != expected_amount:
                        violations.append(
                            Violation(
                                code="COST_ARITHMETIC_MISMATCH",
                                affected_refs=[item.cost_id],
                                observed=item.amount_range_vnd.model_dump(),
                                limit=expected_amount.model_dump(),
                                message=(
                                    f"Thành tiền của khoản {item.cost_id} không khớp phép nhân "
                                    "Decimal làm tròn lên."
                                ),
                            )
                        )
                known_lower += item.amount_range_vnd.lower
                known_upper += item.amount_range_vnd.upper

        expected_subtotal = MoneyRange(lower=known_lower, upper=known_upper)
        if budget.known_subtotal_range_vnd != expected_subtotal:
            violations.append(
                Violation(
                    code="COST_SUBTOTAL_MISMATCH",
                    affected_refs=["budget.known_subtotal_range_vnd"],
                    observed=budget.known_subtotal_range_vnd.model_dump(),
                    limit=expected_subtotal.model_dump(),
                    message="Tổng tạm tính các khoản đã biết không khớp tổng từng hạng mục.",
                )
            )

        if unavailable_ids:
            if budget.manifest_complete or budget.total_range_vnd is not None:
                violations.append(
                    Violation(
                        code="COST_MANIFEST_INCOMPLETE",
                        affected_refs=unavailable_ids,
                        observed={
                            "manifest_complete": budget.manifest_complete,
                            "total_range_vnd": (
                                budget.total_range_vnd.model_dump()
                                if budget.total_range_vnd
                                else None
                            ),
                        },
                        limit={"manifest_complete": False, "total_range_vnd": None},
                        message="Không được kết luận tổng chi phí khi vẫn còn khoản thiếu báo giá.",
                    )
                )
            unknowns.append(
                UnknownRequirement(
                    code="COST_QUOTES_MISSING",
                    affected_refs=unavailable_ids,
                    requirement="Đủ báo giá cho tất cả các hạng mục chi phí bắt buộc.",
                    message=(
                        "Chưa đủ báo giá cho các hạng mục: "
                        + ", ".join(unavailable_ids)
                        + "; không gán khoản thiếu bằng 0 đồng."
                    ),
                )
            )
        else:
            if not budget.manifest_complete or budget.total_range_vnd != expected_subtotal:
                violations.append(
                    Violation(
                        code="COST_SUBTOTAL_MISMATCH",
                        affected_refs=["budget.total_range_vnd"],
                        observed=(
                            budget.total_range_vnd.model_dump() if budget.total_range_vnd else None
                        ),
                        limit=expected_subtotal.model_dump(),
                        message="Tổng chi phí chuyến đi không khớp tổng các hạng mục đầy đủ.",
                    )
                )

        # Conservative budget check
        if known_lower > request.budget_vnd:
            violations.append(
                Violation(
                    code="BUDGET_EXCEEDED",
                    affected_refs=["budget"],
                    observed={"known_subtotal_lower_vnd": known_lower},
                    limit={"budget_vnd": request.budget_vnd},
                    message="Chi phí tối thiểu của các khoản đã có giá vượt ngân sách.",
                )
            )
        elif budget.total_range_vnd is not None and budget.total_range_vnd.upper > (
            request.budget_vnd
        ):
            violations.append(
                Violation(
                    code="BUDGET_EXCEEDED",
                    affected_refs=["budget"],
                    observed={
                        "total_lower_vnd": budget.total_range_vnd.lower,
                        "total_upper_vnd": budget.total_range_vnd.upper,
                    },
                    limit={"budget_vnd": request.budget_vnd},
                    message=(
                        f"Tổng chi phí dự kiến theo cận trên ({budget.total_range_vnd.upper:,} "
                        f"VND) vượt ngân sách nhóm ({request.budget_vnd:,} VND)."
                    ),
                )
            )

    def _validate_references(
        self,
        *,
        days: list[ItineraryDayV2],
        budget: BudgetSummaryV2,
        explanations: list[Explanation],
        sources: list[SourceRefV2],
        assumptions: list[Assumption],
        violations: list[Violation],
    ) -> None:
        known_sources = {s.id for s in sources}
        known_assumptions = {a.assumption_id for a in assumptions}

        missing_sources: set[str] = set()
        missing_assumptions: set[str] = set()

        for day in days:
            for stop in day.stops:
                missing_sources.update(set(stop.source_ids) - known_sources)
                missing_assumptions.update(set(stop.assumption_ids) - known_assumptions)
            for leg in day.legs:
                missing_sources.update(set(leg.source_ids) - known_sources)
                missing_assumptions.update(set(leg.assumption_ids) - known_assumptions)

        for item in budget.items:
            missing_sources.update(set(item.source_ids) - known_sources)
            missing_assumptions.update(set(item.assumption_ids) - known_assumptions)

        for exp in explanations:
            missing_sources.update(set(exp.source_ids) - known_sources)
            missing_assumptions.update(set(exp.assumption_ids) - known_assumptions)

        if missing_sources:
            violations.append(
                Violation(
                    code="UNREGISTERED_SOURCE_REF",
                    affected_refs=sorted(missing_sources),
                    observed={"unregistered_source_ids": sorted(missing_sources)},
                    limit={"registered_source_ids": sorted(known_sources)},
                    message="Phát hiện tham chiếu nguồn dữ liệu không tồn tại trong sổ nguồn.",
                )
            )

        if missing_assumptions:
            violations.append(
                Violation(
                    code="UNREGISTERED_ASSUMPTION_REF",
                    affected_refs=sorted(missing_assumptions),
                    observed={"unregistered_assumption_ids": sorted(missing_assumptions)},
                    limit={"registered_assumption_ids": sorted(known_assumptions)},
                    message="Phát hiện tham chiếu giả định không tồn tại trong danh mục giả định.",
                )
            )

    @staticmethod
    def _deduplicate_violations(items: list[Violation]) -> list[Violation]:
        seen: set[tuple[str, tuple[str, ...]]] = set()
        result: list[Violation] = []
        for item in items:
            key = (item.code, tuple(item.affected_refs))
            if key not in seen:
                seen.add(key)
                result.append(item)
        return result

    @staticmethod
    def _deduplicate_unknowns(items: list[UnknownRequirement]) -> list[UnknownRequirement]:
        seen: set[tuple[str, tuple[str, ...]]] = set()
        result: list[UnknownRequirement] = []
        for item in items:
            key = (item.code, tuple(item.affected_refs))
            if key not in seen:
                seen.add(key)
                result.append(item)
        return result
