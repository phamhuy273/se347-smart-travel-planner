"""API contract checks with an explicitly labelled test-only fixture provider."""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.core.errors import ProviderQuotaExhausted, ProviderTimeout
from app.core.providers import FixturePlacesProvider
from app.main import create_app


def request_body(destination: str = "Ninh Bình", days: int = 1) -> dict:
    return {
        "origin": {"query": "Hà Nội", "province": "Hà Nội"},
        "destination": {"query": destination},
        "days": days,
        "travelers": 2,
        "budget_vnd": 3_000_000,
        "interests": ["nature", "food"],
        "transport": {"preference": "suggest"},
    }


def test_live_default_is_fail_closed():
    client = TestClient(create_app(settings=Settings()))
    assert client.get("/healthz").json() == {"status": "ok"}
    for method, url, payload in (
        ("post", "/api/v1/plans", request_body()),
        ("get", "/api/v1/places/search?q=Ninh", None),
    ):
        response = getattr(client, method)(url, json=payload) if payload else client.get(url)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "PROVIDER_UNAVAILABLE"
        assert response.json()["request_id"] == response.headers["X-Request-ID"]


def test_fixture_requires_nonproduction_mode():
    with pytest.raises(ValueError):
        Settings(environment="production", data_mode="fixture")
    with pytest.raises(ValueError):
        create_app(settings=Settings(), provider=FixturePlacesProvider())


def test_fixture_plan_has_provenance_and_missing_price_is_null():
    client = TestClient(create_app(settings=Settings(environment="test", data_mode="fixture")))
    response = client.post("/api/v1/plans", json=request_body())
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["request_id"] == response.headers["X-Request-ID"]
    assert result["data_mode"] == "fixture"
    assert result["status"] == "partial"
    assert result["resolved_locations"]["origin"]["coordinates"] == [105.8342, 21.0278]
    assert result["transport"]["route_support"] == "unavailable"
    assert result["budget"]["estimated_total_vnd"] is None
    assert result["budget"]["within_budget"] is None
    assert all(item["amount_vnd"] is None for item in result["budget"]["items"])
    assert result["rag_citations"] == []
    source_ids = {source["id"] for source in result["sources"]}
    assert result["days"][0]["stops"][0]["source_id"] in source_ids
    assert all(source["provider"] == "test-fixture" for source in result["sources"])


def test_empty_poi_is_no_data_not_provider_error():
    client = TestClient(create_app(settings=Settings(environment="test", data_mode="fixture")))
    response = client.post("/api/v1/plans", json=request_body(destination="Hội An"))
    assert response.status_code == 200
    assert response.json()["status"] == "no_data"
    assert response.json()["days"] == []
    assert "NO_POI_FOUND" in {warning["code"] for warning in response.json()["warnings"]}


def test_invalid_and_ambiguous_inputs_use_envelope():
    client = TestClient(create_app(settings=Settings(environment="test", data_mode="fixture")))
    invalid = client.post("/api/v1/plans", json=request_body(days=6))
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "INVALID_INPUT"
    assert "body.days" in invalid.json()["error"]["details"]["fields"]
    ambiguous = client.post("/api/v1/plans", json=request_body(destination="Unknown"))
    assert ambiguous.status_code == 422
    assert ambiguous.json()["error"]["code"] == "LOCATION_AMBIGUOUS"
    outside = client.post("/api/v1/plans", json=request_body(destination="Paris"))
    assert outside.status_code == 422
    assert outside.json()["error"]["code"] == "OUTSIDE_VIETNAM"


def test_search_is_explicitly_fixture_and_validated():
    client = TestClient(create_app(settings=Settings(environment="test", data_mode="fixture")))
    response = client.get("/api/v1/places/search?q=Ninh&limit=5")
    assert response.status_code == 200
    assert response.json()["data_mode"] == "fixture"
    assert response.json()["places"][0]["name"] == "Ninh Bình"
    blank = client.get("/api/v1/places/search?q=%20%20")
    assert blank.status_code == 422
    assert blank.json()["error"]["code"] == "INVALID_INPUT"


def test_cors_allows_only_configured_frontend_origin():
    app = create_app(
        settings=Settings(
            environment="test",
            data_mode="fixture",
            allowed_origins=("http://localhost:5173",),
        )
    )
    client = TestClient(app)
    allowed = client.options(
        "/api/v1/plans",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    blocked = client.options(
        "/api/v1/plans",
        headers={"Origin": "https://unlisted.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in blocked.headers


def test_fake_provider_quota_and_timeout_use_contract_envelope():
    class FailingProvider(FixturePlacesProvider):
        def resolve(self, query, *, field):
            raise ProviderTimeout()

        def search(self, query, *, limit):
            raise ProviderQuotaExhausted()

    client = TestClient(
        create_app(
            settings=Settings(environment="test", data_mode="fixture"),
            provider=FailingProvider(),
        )
    )
    plan = client.post("/api/v1/plans", json=request_body())
    assert plan.status_code == 504
    assert plan.json()["error"]["code"] == "PROVIDER_TIMEOUT"
    assert plan.json()["error"]["retryable"] is True
    search = client.get("/api/v1/places/search?q=Ninh")
    assert search.status_code == 503
    assert search.json()["error"]["code"] == "PROVIDER_QUOTA_EXHAUSTED"
    assert search.json()["error"]["retryable"] is True
