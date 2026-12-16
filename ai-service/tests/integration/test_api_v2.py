"""/api/v2 contract checks against the labelled development fixture (issue #11)."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agents.coordinator_v2 import CoordinatorPlanServiceV2
from app.config import Settings
from app.core.catalog_v2 import FixtureCatalog
from app.main import create_app
from app.models.contracts_v2 import PlanRequestV2

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "v2"


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(settings=Settings(environment="test", data_mode="fixture")))


def plan_body(**overrides) -> dict:
    body = json.loads((EXAMPLES / "plan_request.json").read_text(encoding="utf-8"))
    body.update(overrides)
    return body


def transport(intercity: str, local: str = "motorbike") -> dict:
    return {
        "intercity": {"preference": intercity, "label": None},
        "local": {"preference": local, "label": None},
    }


def all_ids(plan: dict) -> tuple[set[str], set[str], set[str]]:
    sources = {source["id"] for source in plan["sources"]}
    assumptions = {item["assumption_id"] for item in plan["assumptions"]}
    stops = {stop["stop_id"] for day in plan["days"] for stop in day["stops"]}
    return sources, assumptions, stops


def test_day_window_defaults_only_fill_missing_times():
    request = plan_body()
    del request["constraints"]
    window = PlanRequestV2.model_validate(request).constraints
    assert (window.day_start, window.day_end) == ("07:00", "21:00")
    window = PlanRequestV2.model_validate(plan_body(constraints={"day_start": "08:30"})).constraints
    assert (window.day_start, window.day_end) == ("08:30", "21:00")
    window = PlanRequestV2.model_validate(plan_body(constraints={"day_end": "17:30"})).constraints
    assert (window.day_start, window.day_end) == ("07:00", "17:30")


def test_capabilities_are_labelled_and_never_claim_missing_modes(client):
    response = client.get("/api/v2/capabilities")
    assert response.status_code == 200
    body = response.json()
    assert body["data_mode"] == "fixture"
    assert body["timezone"] == "Asia/Ho_Chi_Minh"
    intercity = {item["mode"]: item["capability"] for item in body["intercity_modes"]}
    assert intercity["car"] == "supported"
    assert intercity["coach"] == "unavailable"
    assert intercity["train"] == "unavailable"
    assert body["limits"]["external_http_calls"] == 32


def test_search_then_plan_follows_contract(client):
    search = client.get("/api/v2/places/search", params={"q": "ninh binh"})
    assert search.status_code == 200
    place = search.json()["places"][0]
    assert place["name"] == "Ninh Bình" and place["country_code"] == "VN"
    assert {s["id"] for s in search.json()["sources"]} >= set(place["source_ids"])

    body = plan_body(destination={"query": place["name"], "province": place["province"]})
    response = client.post("/api/v2/plans", json=body)
    assert response.status_code == 200, response.text
    plan = response.json()
    assert plan["request_id"] == response.headers["X-Request-ID"]
    assert plan["data_mode"] == "fixture"
    assert plan["status"] == "complete"
    assert plan["feasibility"] == plan["validation"]["feasibility"] == "feasible"
    assert "FIXTURE_DATA" in {w["code"] for w in plan["warnings"]}
    assert [day["day_number"] for day in plan["days"]] == [1, 2]

    sources, assumptions, stops = all_ids(plan)
    for day in plan["days"]:
        # Each consecutive stop pair has exactly one leg, in order.
        pairs = list(zip(day["stops"], day["stops"][1:]))
        assert [(leg["from_stop_id"], leg["to_stop_id"]) for leg in day["legs"]] == [
            (a["stop_id"], b["stop_id"]) for a, b in pairs
        ]
        for item in day["stops"] + day["legs"]:
            assert set(item["source_ids"]) <= sources
            assert set(item["assumption_ids"]) <= assumptions
        for stop in day["stops"]:
            if stop["kind"] == "poi":
                rng = stop["visit_minutes_range"]
                assert rng["lower"] <= stop["visit_minutes"] <= rng["upper"]
            if stop["kind"] == "break":
                assert stop["location_ref_stop_id"] in stops
    assert plan["days"][0]["stops"][0]["kind"] == "origin_anchor"
    assert plan["days"][-1]["stops"][-1]["kind"] == "origin_anchor"


def test_clock_uses_upper_duration_plus_buffer(client):
    body = plan_body(
        origin={"query": "Hải Châu", "province": "Đà Nẵng"},
        destination={"query": "Hải Châu", "province": "Đà Nẵng"},
        days=1,
        transport=transport("car", "walk"),
    )
    plan = client.post("/api/v2/plans", json=body).json()
    first_leg = plan["days"][0]["legs"][0]
    # Fixture walk 20–30 min + 15 min buffer from 08:00.
    assert first_leg["departure_time"] == "08:00"
    assert first_leg["arrival_time"] == "08:45"
    assert plan["transport"]["intercity"]["route_support"] == "not_applicable"
    assert plan["resolved_locations"]["relation"] == "same_province"


@pytest.mark.parametrize(
    ("overrides", "field"),
    [({"days": 0}, "days"), ({"budget_vnd": -1}, "budget_vnd"), ({"travelers": 11}, "travelers"),
     ({"days": 1.5}, "days"), ({"budget_vnd": True}, "budget_vnd")],
)
def test_invalid_numbers_are_rejected_with_readable_message(client, overrides, field):
    response = client.post("/api/v2/plans", json=plan_body(**overrides))
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "INVALID_INPUT" and error["retryable"] is False
    hints = {item["field"]: item["message"] for item in error["details"]["field_errors"]}
    assert field in hints and "phải" in hints[field]


def test_ambiguous_place_asks_user_to_choose(client):
    response = client.post(
        "/api/v2/plans", json=plan_body(destination={"query": "Hòa Bình", "province": None})
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "LOCATION_AMBIGUOUS"
    assert error["details"]["field"] == "destination"
    assert {s["province"] for s in error["details"]["suggestions"]} == {"Hòa Bình", "Bạc Liêu"}

    chosen = plan_body(destination={"query": "Hòa Bình", "province": "Bạc Liêu"})
    assert client.post("/api/v2/plans", json=chosen).status_code == 200


def test_unknown_and_foreign_places_are_not_guessed(client):
    unknown = client.post(
        "/api/v2/plans", json=plan_body(destination={"query": "Nơi không có", "province": None})
    )
    assert unknown.status_code == 422
    assert unknown.json()["error"]["code"] == "LOCATION_AMBIGUOUS"
    foreign = client.post(
        "/api/v2/plans", json=plan_body(destination={"query": "Paris", "province": None})
    )
    assert foreign.json()["error"]["code"] == "OUTSIDE_VIETNAM"


def test_missing_mode_duration_is_kept_missing_not_replaced_by_car(client):
    response = client.post("/api/v2/plans", json=plan_body(transport=transport("coach")))
    plan = response.json()
    assert plan["transport"]["intercity"]["selected_mode"] == "coach"
    assert plan["transport"]["intercity"]["route_support"] == "unavailable"
    intercity = [leg for d in plan["days"] for leg in d["legs"] if leg["scope"] == "intercity"]
    assert intercity and all(leg["mode"] == "coach" for leg in intercity)
    assert all(leg["duration_minutes_range"] is None for leg in intercity)
    assert plan["days"][0]["stops"][1]["arrival_time"] is None
    assert plan["feasibility"] == "unverified" and plan["status"] == "partial"
    assert "ROUTE_DURATION_MISSING" in {u["code"] for u in plan["validation"]["unknowns"]}
    road_ref = [e for e in plan["explanations"] if e["explanation_id"] == "E-ROAD-REF"]
    assert road_ref and "không dùng làm thời gian" in road_ref[0]["text"]


def test_missing_routes_do_not_hide_known_daily_travel_violations(client):
    body = plan_body(transport=transport("coach"))
    body["constraints"]["max_daily_travel_minutes"] = 30

    response = client.post("/api/v2/plans", json=body)
    assert response.status_code == 200
    plan = response.json()
    assert plan["feasibility"] == "infeasible"
    violations = [
        item for item in plan["validation"]["violations"]
        if item["code"] == "DAILY_TRAVEL_CAP_EXCEEDED"
    ]
    # Each day has three known local legs: 3 * (40 min upper + 15 min buffer).
    # The missing intercity leg comes first on day 1 and last on day 2.
    assert {tuple(item["affected_refs"]) for item in violations} == {("D1",), ("D2",)}
    assert all(item["observed"]["known_travel_minutes_upper"] == 165 for item in violations)
    assert plan["validation"]["soft_score"]["travel_minutes_upper"] is None
    assert plan["days"][0]["stops"][1]["arrival_time"] is None


@pytest.mark.parametrize("same_place", [False, True])
def test_one_way_manifest_records_return_as_not_applicable(client, same_place):
    body = plan_body(trip_type="one_way")
    if same_place:
        body["origin"] = body["destination"]

    response = client.post("/api/v2/plans", json=body)
    assert response.status_code == 200
    budget = response.json()["budget"]
    returns = [item for item in budget["items"] if item["cost_id"] == "C-RETURN"]
    assert len(returns) == 1
    item = returns[0]
    assert item["required"] is True
    assert item["quantity"] == 0
    assert item["evidence_level"] == "not_applicable"
    assert item["unit_price_range_vnd"] is None
    assert item["amount_range_vnd"] == {"lower": 0, "upper": 0}
    assert item["basis_refs"] == [] and item["assumption_ids"]
    assert "C-RETURN" not in budget["missing_cost_ids"]


def test_destination_without_poi_is_no_data(client):
    body = plan_body(
        origin={"query": "Đà Nẵng", "province": None},
        destination={"query": "Hội An", "province": None},
        transport=transport("car"),
    )
    plan = client.post("/api/v2/plans", json=body).json()
    assert plan["status"] == "no_data" and plan["days"] == []
    assert plan["resource_usage"]["termination_reason"] == "no_data"
    assert "NO_POI_FOUND" in {w["code"] for w in plan["warnings"]}


def test_budget_quantities_and_missing_prices_stay_null():
    no_price_client = TestClient(
        create_app(
            settings=Settings(environment="test", data_mode="fixture"),
            plan_builder_v2=CoordinatorPlanServiceV2(
                FixtureCatalog(), use_default_cost_catalog=False
            ),
        )
    )
    plan = no_price_client.post("/api/v2/plans", json=plan_body(travelers=3)).json()
    budget = plan["budget"]
    assert budget["quantity_basis"] == {"room_count": 2, "nights": 1, "person_meals": 18}
    assert budget["manifest_complete"] is False
    assert budget["total_range_vnd"] is None and budget["within_budget"] is None
    stay = next(item for item in budget["items"] if item["cost_id"] == "C-STAY")
    assert stay["quantity"] == 2 and stay["amount_range_vnd"] is None


def test_user_prices_are_estimates_and_over_budget_is_infeasible(client):
    prices = {
        "food_per_person_meal_vnd": {
            "range_vnd": {"lower": 900000, "upper": 1000000},
            "assumption": "Giá bữa ăn người dùng tự ước tính",
        }
    }
    plan = client.post(
        "/api/v2/plans", json=plan_body(price_assumptions=prices, budget_vnd=1_000_000)
    ).json()
    food = next(item for item in plan["budget"]["items"] if item["cost_id"] == "C-FOOD")
    assert food["evidence_level"] == "estimate"
    assert food["amount_range_vnd"] == {"lower": 10_800_000, "upper": 12_000_000}
    assert "S-USER-PRICE" in {s["id"] for s in plan["sources"]}
    assert plan["budget"]["within_budget"] is False
    assert plan["feasibility"] == "infeasible"
    assert "BUDGET_EXCEEDED" in {v["code"] for v in plan["validation"]["violations"]}


def test_live_default_v2_is_fail_closed():
    client = TestClient(create_app(settings=Settings()))
    capabilities = client.get("/api/v2/capabilities").json()
    assert capabilities["data_mode"] == "live"
    assert all(m["capability"] == "unavailable" for m in capabilities["intercity_modes"])
    for response in (
        client.get("/api/v2/places/search?q=Ninh"),
        client.post("/api/v2/plans", json=plan_body()),
    ):
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "PROVIDER_UNAVAILABLE"
    with pytest.raises(ValueError):
        create_app(settings=Settings(), catalog_v2=FixtureCatalog())


def test_plan_builder_can_be_replaced_by_coordinator_flow():
    class StubFlow:
        def plan(self, request, *, request_id):
            raise RuntimeError("called")

    app = create_app(
        settings=Settings(environment="test", data_mode="fixture"), plan_builder_v2=StubFlow()
    )
    response = TestClient(app, raise_server_exceptions=False).post(
        "/api/v2/plans", json=plan_body()
    )
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_examples_match_current_api(client):
    request = json.loads((EXAMPLES / "plan_request.json").read_text(encoding="utf-8"))
    expected = json.loads((EXAMPLES / "plan_response.json").read_text(encoding="utf-8"))
    actual = client.post("/api/v2/plans", json=request).json()
    volatile = ("request_id", "generated_at", "resource_usage", "sources")
    for key in expected:
        if key not in volatile:
            assert actual[key] == expected[key], key


def test_api_v2_rag_citations_and_abstention(client):
    # Indexed destination (Ninh Bình) returns valid ChunkRef citations
    nb_res = client.post("/api/v2/plans", json=plan_body())
    assert nb_res.status_code == 200
    nb_citations = nb_res.json()["rag_citations"]
    assert len(nb_citations) == 2
    assert all(c["license"] and c["source_url"] for c in nb_citations)

    # Unindexed destination (Hội An) abstains cleanly with []
    ha_body = plan_body(
        origin={"query": "Đà Nẵng", "province": "Đà Nẵng"},
        destination={"query": "Hội An", "province": "Quảng Nam"},
    )
    ha_res = client.post("/api/v2/plans", json=ha_body)
    assert ha_res.status_code == 200
    assert ha_res.json()["rag_citations"] == []


@pytest.mark.parametrize("note", ["x" * 301, "mail@demo.test", "Gọi 090-123-4567", "https://a.test", "Số nhà 23"])
def test_preference_note_rejects_contacts_links_and_overflow(client, note):
    response = client.post("/api/v2/plans", json=plan_body(preference_note=note))
    assert response.status_code == 422
    assert "preference_note" in response.text
    assert note not in response.text


def test_note_is_optional_and_not_serialized_or_logged(client):
    assert client.get("/api/v2/capabilities").json()["supports_preference_note"]
    body = plan_body()
    assert PlanRequestV2.model_validate(body | {"preference_note": "   "}).preference_note is None
    model = PlanRequestV2.model_validate(body | {"preference_note": "  PRIVATE_CANARY  "})
    assert model.preference_note == "PRIVATE_CANARY"
    assert "PRIVATE_CANARY" not in model.model_dump_json() + repr(model)
