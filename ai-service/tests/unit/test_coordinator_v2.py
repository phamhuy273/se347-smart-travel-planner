"""Unit and integration tests for CoordinatorPlanServiceV2 and PlanValidatorV2 (Issue #9 / SCRUM-22)."""

from __future__ import annotations

import json
from pathlib import Path

from app.agents.coordinator_v2 import (
    CoordinatorPlanServiceV2,
    ResourceLedgerV2,
    candidate_fingerprint,
)
from app.core.budget_v2 import BudgetCalculator, FixtureCostCatalog
from app.core.catalog_v2 import FixtureCatalog
from app.core.validator_v2 import PlanValidatorV2
from app.models.contracts_v2 import (
    CostItem,
    MoneyRange,
    PlanRequestV2,
    ResourceLimits,
)

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "examples" / "v2"


def make_request(**overrides) -> PlanRequestV2:
    base = {
        "origin": {"query": "Hà Nội", "province": "Hà Nội"},
        "destination": {"query": "Ninh Bình", "province": "Ninh Bình"},
        "days": 2,
        "travelers": 2,
        "trip_type": "round_trip",
        "budget_vnd": 5_000_000,
        "start_date": "2026-10-10",
        "interests": ["nature", "culture"],
        "transport": {
            "intercity": {"preference": "car", "label": None},
            "local": {"preference": "motorbike", "label": None},
        },
        "constraints": {
            "day_start": "08:00",
            "day_end": "20:00",
            "max_daily_travel_minutes": 360,
            "min_break_minutes_per_day": 60,
        },
    }
    base.update(overrides)
    return PlanRequestV2.model_validate(base)


def test_tc_09_01_feasible_2d2p_hanoi_ninh_binh():
    """TC-09-01: Valid 2D2P round-trip Hà Nội -> Ninh Bình returns complete & feasible on CP-1."""
    service = CoordinatorPlanServiceV2(FixtureCatalog(), cost_catalog=FixtureCostCatalog())
    request = make_request()

    plan = service.plan(request, request_id="req-tc-09-01")

    assert plan.status == "complete"
    assert plan.feasibility == "feasible"
    assert plan.validation.feasibility == "feasible"
    assert plan.validation.candidate_id == "CP-1"
    assert plan.validation.violations == []
    assert plan.validation.unknowns == []
    assert plan.resource_usage.repair_rounds == 0
    assert plan.resource_usage.termination_reason == "accepted"

    # Verify anchors and locked POI visit durations
    assert len(plan.days) == 2
    assert plan.days[0].stops[0].kind == "origin_anchor"
    assert plan.days[0].stops[-1].kind == "stay_area_anchor"
    assert plan.days[1].stops[0].kind == "stay_area_anchor"
    assert plan.days[1].stops[-1].kind == "origin_anchor"

    poi_stops = [s for d in plan.days for s in d.stops if s.kind == "poi"]
    assert len(poi_stops) == 4
    for stop in poi_stops:
        assert stop.visit_minutes >= 60
        assert stop.visit_minutes_range is not None
        assert stop.visit_minutes_range.lower <= stop.visit_minutes <= stop.visit_minutes_range.upper

    # Verify complete group budget manifest
    assert plan.budget.manifest_complete is True
    assert plan.budget.within_budget is True
    assert plan.budget.total_range_vnd == MoneyRange(lower=2_660_000, upper=2_660_000)
    assert [item.cost_id for item in plan.budget.items] == [
        "C-OUT",
        "C-RETURN",
        "C-LOCAL",
        "C-STAY",
        "C-FOOD",
        "C-ACTIVITY",
        "C-OTHER",
    ]


def test_tc_09_02_infeasible_budget_and_time_after_bounded_repair():
    """TC-09-02: Infeasible budget (1M VND) and infeasible time window stop after bounded repair
    and never break hard constraints (anchors, positive locked dwell, required cost items).
    """
    service = CoordinatorPlanServiceV2(FixtureCatalog(), cost_catalog=FixtureCostCatalog())

    # Subcase A: Budget 1,000,000 VND cannot cover mandatory transport + stay + food
    tight_budget_req = make_request(budget_vnd=1_000_000)
    budget_plan = service.plan(tight_budget_req, request_id="req-tc-09-02-budget")

    assert budget_plan.status == "complete"
    assert budget_plan.feasibility == "infeasible"
    assert budget_plan.validation.feasibility == "infeasible"
    assert budget_plan.resource_usage.repair_rounds == 2
    assert budget_plan.resource_usage.termination_reason == "repair_limit"
    assert any(v.code == "BUDGET_EXCEEDED" for v in budget_plan.validation.violations)

    # Hard constraints must remain intact even when infeasible
    assert budget_plan.days[0].stops[0].kind == "origin_anchor"
    assert budget_plan.days[-1].stops[-1].kind == "origin_anchor"
    for day in budget_plan.days:
        assert any(s.kind == "break" and s.visit_minutes >= 60 for s in day.stops)
        for stop in day.stops:
            if stop.kind == "poi":
                assert stop.visit_minutes >= 60
    assert {item.cost_id for item in budget_plan.budget.items} >= {
        "C-OUT",
        "C-RETURN",
        "C-LOCAL",
        "C-STAY",
        "C-FOOD",
        "C-ACTIVITY",
    }

    # Subcase B: 1-day round-trip with 10-hour window vs tight daily travel cap
    tight_time_req = make_request(
        days=1,
        constraints={
            "day_start": "08:00",
            "day_end": "18:00",
            "max_daily_travel_minutes": 120,
            "min_break_minutes_per_day": 60,
        },
    )
    time_plan = service.plan(tight_time_req, request_id="req-tc-09-02-time")

    assert time_plan.feasibility == "infeasible"
    assert time_plan.resource_usage.repair_rounds <= 2
    assert time_plan.resource_usage.termination_reason in ("no_progress", "repair_limit")
    violation_codes = {v.code for v in time_plan.validation.violations}
    assert violation_codes & {"DAY_WINDOW_EXCEEDED", "DAILY_TRAVEL_CAP_EXCEEDED"}
    # Dwell is never shrunk to 0
    assert all(
        s.visit_minutes >= 60 for d in time_plan.days for s in d.stops if s.kind == "poi"
    )


def test_tc_09_03_partial_unverified_and_no_data_without_zero_fabrication():
    """TC-09-03: Missing stay price, missing coach route duration, and no-POI destination
    report partial/unverified or no_data without fabricating 0 duration or 0 cost.
    """
    catalog = FixtureCatalog()

    # Subcase A: Missing stay quote
    no_stay_service = CoordinatorPlanServiceV2(
        catalog, cost_catalog=FixtureCostCatalog().without_category("stay")
    )
    stay_plan = no_stay_service.plan(make_request(), request_id="req-tc-09-03-stay")

    assert stay_plan.status == "partial"
    assert stay_plan.feasibility == "unverified"
    assert stay_plan.budget.manifest_complete is False
    assert stay_plan.budget.total_range_vnd is None
    assert stay_plan.budget.within_budget is None
    assert stay_plan.budget.known_subtotal_range_vnd == MoneyRange(
        lower=2_160_000, upper=2_160_000
    )
    assert "C-STAY" in stay_plan.budget.missing_cost_ids
    assert any(u.code == "COST_QUOTES_MISSING" for u in stay_plan.validation.unknowns)

    # Subcase B: Missing intercity coach route duration & price
    full_service = CoordinatorPlanServiceV2(catalog, cost_catalog=FixtureCostCatalog())
    coach_req = make_request(
        transport={
            "intercity": {"preference": "coach", "label": None},
            "local": {"preference": "motorbike", "label": None},
        }
    )
    coach_plan = full_service.plan(coach_req, request_id="req-tc-09-03-coach")

    assert coach_plan.status == "partial"
    assert coach_plan.feasibility == "unverified"
    intercity_legs = [
        leg for day in coach_plan.days for leg in day.legs if leg.scope == "intercity"
    ]
    assert len(intercity_legs) == 2
    assert all(
        leg.mode == "coach" and leg.duration_minutes_range is None for leg in intercity_legs
    )
    unknown_codes = {u.code for u in coach_plan.validation.unknowns}
    assert {"ROUTE_DURATION_MISSING", "COST_QUOTES_MISSING"} <= unknown_codes

    # Subcase C: Destination without POIs (Hội An) -> status="no_data"
    hoi_an_req = make_request(
        origin={"query": "Đà Nẵng", "province": "Đà Nẵng"},
        destination={"query": "Hội An", "province": "Quảng Nam"},
    )
    no_data_plan = full_service.plan(hoi_an_req, request_id="req-tc-09-03-nodata")

    assert no_data_plan.status == "no_data"
    assert no_data_plan.feasibility == "unverified"
    assert no_data_plan.days == []
    assert no_data_plan.resource_usage.repair_rounds == 0
    assert no_data_plan.resource_usage.termination_reason == "no_data"
    assert any(w.code == "NO_POI_FOUND" for w in no_data_plan.warnings)
    assert any(u.code == "NO_POI_EVIDENCE" for u in no_data_plan.validation.unknowns)


def test_bounded_repair_recovers_budget_and_time_violations():
    """Verify that Repair Round 1 can recover both budget overruns and dense-day window overruns."""
    service = CoordinatorPlanServiceV2(FixtureCatalog(), cost_catalog=FixtureCostCatalog())

    # 1. Budget repair: 4 POIs cost 2,660,000 VND (> 2,500,000), Repair Round 1 reduces to 2 POIs
    # costing 2,460,000 VND (<= 2,500,000) -> feasible on CP-2!
    budget_repair_req = make_request(budget_vnd=2_500_000)
    repaired_budget_plan = service.plan(budget_repair_req, request_id="req-repair-budget-1")

    assert repaired_budget_plan.status == "complete"
    assert repaired_budget_plan.feasibility == "feasible"
    assert repaired_budget_plan.validation.candidate_id == "CP-2"
    assert repaired_budget_plan.resource_usage.repair_rounds == 1
    assert repaired_budget_plan.resource_usage.termination_reason == "accepted"
    assert repaired_budget_plan.budget.total_range_vnd == MoneyRange(
        lower=2_460_000, upper=2_460_000
    )
    assert repaired_budget_plan.budget.within_budget is True

    # 2. Time-window repair: Same-province 1-day trip with 3 POIs/day where 3 POIs overflow 15:30,
    # and Repair Round 1 enables adaptive_trim to drop trailing POI and fit <= 15:30.
    dense_service = CoordinatorPlanServiceV2(
        FixtureCatalog(), cost_catalog=FixtureCostCatalog(), max_pois_per_day=3
    )
    dense_time_req = make_request(
        origin={"query": "Ninh Bình", "province": "Ninh Bình"},
        destination={"query": "Ninh Bình", "province": "Ninh Bình"},
        days=1,
        constraints={
            "day_start": "08:00",
            "day_end": "15:30",
            "max_daily_travel_minutes": 300,
            "min_break_minutes_per_day": 60,
        },
    )
    repaired_time_plan = dense_service.plan(dense_time_req, request_id="req-repair-time-1")

    assert repaired_time_plan.status == "complete"
    assert repaired_time_plan.feasibility == "feasible"
    assert repaired_time_plan.validation.candidate_id == "CP-2"
    assert repaired_time_plan.resource_usage.repair_rounds == 1
    assert repaired_time_plan.resource_usage.termination_reason == "accepted"
    assert any(w.code == "POI_TRIMMED_FOR_TIME" for w in repaired_time_plan.warnings)


def test_resource_limit_stops_repair_when_budget_exhausted():
    """Verify ResourceLedgerV2 halts repair with termination_reason='resource_limit'."""
    exhausted_limits = ResourceLimits(
        external_http_calls=0,
        model_calls=0,
        total_tokens=0,
        warm_deadline_seconds=90,
    )
    service = CoordinatorPlanServiceV2(
        FixtureCatalog(),
        cost_catalog=FixtureCostCatalog(),
        limits=exhausted_limits,
    )
    ledger = ResourceLedgerV2(limits=exhausted_limits)
    assert ledger.is_exhausted() is True

    plan = service.plan(make_request(budget_vnd=1_000_000), request_id="req-resource-limit")
    assert plan.feasibility == "infeasible"
    assert plan.resource_usage.repair_rounds == 0
    assert plan.resource_usage.termination_reason == "resource_limit"


def test_plan_validator_rejects_tampered_poi_transport_provenance_and_budget():
    """PlanValidatorV2 must independently reject structural tampering from candidate selection."""
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog()
    service = CoordinatorPlanServiceV2(catalog, cost_catalog=cost_catalog)
    request = make_request()
    base_plan = service.plan(request, request_id="req-validator-base")
    poi_bundle = service.poi_agent.prepare(request)
    validator = PlanValidatorV2()

    # 1. Tamper POI ID outside poi_registry -> POI_NOT_IN_CONTEXT
    tampered_days_poi = [day.model_copy(deep=True) for day in base_plan.days]
    poi_stop = next(s for s in tampered_days_poi[0].stops if s.kind == "poi")
    poi_stop.poi_id = "POI-HALLUCINATED-999"
    outcome_poi = validator.validate(
        candidate_id="CP-TAMPER-POI",
        request=request,
        resolved_locations=base_plan.resolved_locations,
        transport=base_plan.transport,
        days=tampered_days_poi,
        budget=base_plan.budget,
        poi_registry=poi_bundle.poi_registry,
        sources=base_plan.sources,
        assumptions=base_plan.assumptions,
    )
    assert outcome_poi.rejected_from_candidates is True
    assert any(v.code == "POI_NOT_IN_CONTEXT" for v in outcome_poi.report.violations)

    # 2. Tamper transport mode away from explicit user request -> TRANSPORT_MODE_CHANGED
    tampered_transport = base_plan.transport.model_copy(deep=True)
    tampered_transport.intercity.selected_mode = "coach"
    outcome_transport = validator.validate(
        candidate_id="CP-TAMPER-MODE",
        request=request,
        resolved_locations=base_plan.resolved_locations,
        transport=tampered_transport,
        days=base_plan.days,
        budget=base_plan.budget,
        poi_registry=poi_bundle.poi_registry,
        sources=base_plan.sources,
        assumptions=base_plan.assumptions,
    )
    assert outcome_transport.rejected_from_candidates is True
    assert any(v.code == "TRANSPORT_MODE_CHANGED" for v in outcome_transport.report.violations)

    # 3. Tamper source_ids on a stop -> UNREGISTERED_SOURCE_REF
    tampered_days_src = [day.model_copy(deep=True) for day in base_plan.days]
    tampered_days_src[0].stops[0].source_ids.append("S-FAKE-UNREGISTERED")
    outcome_src = validator.validate(
        candidate_id="CP-TAMPER-SRC",
        request=request,
        resolved_locations=base_plan.resolved_locations,
        transport=base_plan.transport,
        days=tampered_days_src,
        budget=base_plan.budget,
        poi_registry=poi_bundle.poi_registry,
        sources=base_plan.sources,
        assumptions=base_plan.assumptions,
    )
    assert outcome_src.rejected_from_candidates is True
    assert any(v.code == "UNREGISTERED_SOURCE_REF" for v in outcome_src.report.violations)

    # 4. Tamper cost item arithmetic -> COST_ARITHMETIC_MISMATCH
    tampered_budget = base_plan.budget.model_copy(deep=True)
    stay_item: CostItem = next(i for i in tampered_budget.items if i.cost_id == "C-STAY")
    stay_item.amount_range_vnd = MoneyRange(lower=100_000, upper=100_000)
    outcome_budget = validator.validate(
        candidate_id="CP-TAMPER-BUDGET",
        request=request,
        resolved_locations=base_plan.resolved_locations,
        transport=base_plan.transport,
        days=base_plan.days,
        budget=tampered_budget,
        poi_registry=poi_bundle.poi_registry,
        sources=base_plan.sources,
        assumptions=base_plan.assumptions,
    )
    assert outcome_budget.rejected_from_candidates is True
    assert any(v.code == "COST_ARITHMETIC_MISMATCH" for v in outcome_budget.report.violations)
    assert BudgetCalculator is not None
    assert candidate_fingerprint(base_plan.days, base_plan.transport) is not None


def test_coordinator_examples_file_matches_service_output():
    """Ensure backend/examples/v2/coordinator_examples_v2.json stays in sync with CoordinatorPlanServiceV2."""
    examples_path = EXAMPLES_DIR / "coordinator_examples_v2.json"
    assert examples_path.exists(), "coordinator_examples_v2.json must exist"
    saved = json.loads(examples_path.read_text(encoding="utf-8"))

    catalog = FixtureCatalog()
    full_service = CoordinatorPlanServiceV2(catalog, cost_catalog=FixtureCostCatalog())
    no_stay_service = CoordinatorPlanServiceV2(
        catalog, cost_catalog=FixtureCostCatalog().without_category("stay")
    )

    tc1 = full_service.plan(make_request(), request_id="tc-09-01").model_dump(mode="json")
    tc2 = full_service.plan(make_request(budget_vnd=1_000_000), request_id="tc-09-02").model_dump(
        mode="json"
    )
    tc3 = no_stay_service.plan(make_request(), request_id="tc-09-03").model_dump(mode="json")

    for scenario_key, actual in (
        ("tc_09_01_feasible_2d2p", tc1),
        ("tc_09_02_infeasible_budget_after_repair", tc2),
        ("tc_09_03_partial_missing_stay_price", tc3),
    ):
        expected = saved[scenario_key]
        assert actual["status"] == expected["status"]
        assert actual["feasibility"] == expected["feasibility"]
        assert actual["validation"] == expected["validation"]
        assert actual["budget"] == expected["budget"]
        assert (
            actual["resource_usage"]["repair_rounds"]
            == expected["resource_usage"]["repair_rounds"]
        )
        assert (
            actual["resource_usage"]["termination_reason"]
            == expected["resource_usage"]["termination_reason"]
        )
