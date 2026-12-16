"""Deterministic model and graph invariants."""

from datetime import date

import pytest
from pydantic import ValidationError

from app.agents.planning_graph import PlanService
from app.core.providers import FixturePlacesProvider
from app.models.contracts import BudgetItem, BudgetSummary, PlanRequest


def plan_request(destination: str = "Ninh Bình", days: int = 1) -> PlanRequest:
    return PlanRequest.model_validate(
        {
            "origin": {"query": "Hà Nội", "province": "Hà Nội"},
            "destination": {"query": destination},
            "days": days,
            "travelers": 2,
            "budget_vnd": 3_000_000,
            "interests": ["nature", "food"],
            "transport": {"preference": "suggest"},
        }
    )


@pytest.mark.parametrize("days", [0, 6, 1.5])
def test_days_outside_contract_fail(days):
    payload = plan_request().model_dump()
    payload["days"] = days
    with pytest.raises(ValidationError):
        PlanRequest.model_validate(payload)


def test_other_transport_requires_safe_label():
    payload = plan_request().model_dump()
    payload["transport"] = {"preference": "other"}
    with pytest.raises(ValidationError):
        PlanRequest.model_validate(payload)
    payload["transport"]["label"] = "Call 0123456789"
    with pytest.raises(ValidationError):
        PlanRequest.model_validate(payload)


def test_day_window_must_increase():
    payload = plan_request().model_dump()
    payload["constraints"] = {"day_start": "18:00", "day_end": "08:00"}
    with pytest.raises(ValidationError):
        PlanRequest.model_validate(payload)


@pytest.mark.parametrize("start_date", [20261004, "04/10/2026", "2026-02-30"])
def test_start_date_is_valid_iso_date(start_date):
    payload = plan_request().model_dump()
    payload["start_date"] = start_date
    with pytest.raises(ValidationError):
        PlanRequest.model_validate(payload)


def test_start_date_round_trips_through_python_model_dump():
    payload = plan_request().model_dump()
    payload["start_date"] = "2026-10-05"
    request = PlanRequest.model_validate(payload)

    assert request.start_date == date(2026, 10, 5)
    assert PlanRequest.model_validate(request.model_dump()).start_date == date(2026, 10, 5)


def test_budget_partial_unknown_and_known_overrun():
    items = [
        BudgetItem(
            category="food",
            amount_vnd=200_000,
            evidence_level="estimate",
            assumption="100000 VND per traveler for two travelers",
        ),
        BudgetItem(category="transport", amount_vnd=None, evidence_level="unavailable"),
    ]
    within_unknown = BudgetSummary.from_items(items, limit_vnd=300_000)
    assert within_unknown.known_subtotal_vnd == 200_000
    assert within_unknown.estimated_total_vnd is None
    assert within_unknown.within_budget is None
    overrun = BudgetSummary.from_items(items, limit_vnd=100_000)
    assert overrun.estimated_total_vnd is None
    assert overrun.within_budget is False


def test_budget_rejects_fake_verified_or_unavailable_amount():
    with pytest.raises(ValidationError):
        BudgetItem(category="food", amount_vnd=100, evidence_level="verified")
    with pytest.raises(ValidationError):
        BudgetItem(category="food", amount_vnd=100, evidence_level="unavailable")
    with pytest.raises(ValidationError):
        BudgetItem(category="food", amount_vnd=-1, evidence_level="estimate", assumption="x")


def test_graph_is_acyclic_and_ends_after_four_nodes():
    service = PlanService(FixturePlacesProvider(), data_mode="fixture")
    updates = list(service.graph.stream({"request": plan_request(), "step_count": 0}))
    assert [next(iter(update)) for update in updates] == [
        "coordinator",
        "poi_agent",
        "planning_agent",
        "budget_agent",
    ]
    assert updates[-1]["budget_agent"]["step_count"] == 4
