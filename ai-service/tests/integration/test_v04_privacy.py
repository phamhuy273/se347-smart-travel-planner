"""V-04 regression tests with synthetic input and offline transports."""

import json
import logging
from pathlib import Path
from urllib.parse import quote_plus

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.gemini import GeminiTextModel
from app.adapters.http import ProviderHttp
from app.adapters.ors import OrsCatalog
from app.config import Settings
from app.core.catalog_v2 import FixtureCatalog
from app.main import create_app

EXAMPLE = Path(__file__).resolve().parents[2] / "examples/v2/plan_request.json"
RAW_QUERY = "12 Duong Gia Lap, QA-RawQuery"
PHONE = "202-555-0100"
EMAIL = "qa-privacy@example.invalid"
UPSTREAM_MARKER = "QA-UpstreamEcho"
HEADER_CANARY = "QA-SyntheticProviderHeader"


def assert_private_values_absent(text, values):
    # Report only the check name, never the matched content.
    for name, value in values.items():
        if value in text:
            pytest.fail(f"V-04 privacy value found: {name}", pytrace=False)


@pytest.mark.parametrize("status_code", [200, 400])
def test_gemini_boundary_and_provider_logs_are_safe(caplog, status_code):
    prompts = []

    def upstream(request):
        assert request.headers["x-goog-api-key"] == HEADER_CANARY
        payload = json.loads(request.content)
        prompt = payload["contents"][0]["parts"][0]["text"]
        prompts.append(prompt)
        if status_code == 200:
            # A valid HTTP response enables the success logging path. The empty
            # candidate list exercises the planner's normal safe fallback.
            return httpx.Response(200, json={"candidates": []})
        # Upstreams can echo a submitted prompt or rejected parameter in a 400.
        return httpx.Response(400, json={"message": f"{UPSTREAM_MARKER}: {prompt}"})

    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    data["origin"]["query"] = "ha noi"
    data["price_assumptions"] = {
        "food_per_person_meal_vnd": {
            "range_vnd": {"lower": 80_000, "upper": 85_000},
            "assumption": "QA-PrivateNote at home",
        }
    }
    with httpx.Client(
        transport=httpx.MockTransport(upstream),
        headers={"x-goog-api-key": HEADER_CANARY},
    ) as outbound:
        app = create_app(
            settings=Settings(environment="test", data_mode="fixture"),
            catalog_v2=FixtureCatalog(),
            text_model=GeminiTextModel(ProviderHttp("gemini", outbound)),
        )
        with caplog.at_level(logging.INFO), TestClient(app) as client:
            response = client.post("/api/v2/plans", json=data)

    assert response.status_code == 200
    assert prompts, "Positive control: the request must reach GeminiTextModel"
    private_values = {
        "unresolved public query": "ha noi",
        "free-text price note": "QA-PrivateNote",
    }
    for prompt in prompts:
        assert "Hà Nội" in prompt and "allowed_poi_registry" in prompt
        assert_private_values_absent(prompt, private_values)
    if status_code == 400:
        assert "gemini returned unexpected HTTP 400" in caplog.text
    else:
        assert any(
            record.name == "httpx" and record.getMessage().endswith('200"')
            for record in caplog.records
        )
    assert_private_values_absent(
        caplog.text,
        private_values | {
            "raw prompt marker": "allowed_poi_registry",
            "raw upstream body": UPSTREAM_MARKER,
            "provider header": HEADER_CANARY,
        },
    )


def test_location_query_is_absent_from_http_logs(caplog):
    query = "Hà Nội"
    geocoder_queries = []

    def upstream(request):
        geocoder_queries.append(request.url.params["text"])

        def match(name, layer):
            return {
                "geometry": {"coordinates": [105.8, 21.0]},
                "properties": {"name": name, "layer": layer, "country_a": "VNM"},
            }

        return httpx.Response(
            200, json={"features": [match(query, "locality"), match(RAW_QUERY, "address")]}
        )

    with httpx.Client(transport=httpx.MockTransport(upstream)) as outbound:
        app = create_app(
            settings=Settings(environment="test", data_mode="live"),
            catalog_v2=OrsCatalog(ProviderHttp("openrouteservice", outbound)),
        )
        with caplog.at_level(logging.INFO), TestClient(app) as client:
            response = client.get("/api/v2/places/search", params={"q": query})

    assert response.status_code == 200
    assert [place["name"] for place in response.json()["places"]] == [query]
    assert geocoder_queries == [query]
    # TestClient may log its own inbound request through a separate HTTP client logger.
    outbound_logs = [r.getMessage() for r in caplog.records if r.name == "httpx"]
    assert any("pelias/v1/search" in message for message in outbound_logs)
    assert_private_values_absent(
        "\n".join(outbound_logs), {"outbound query parameter": "?text="}
    )


@pytest.mark.parametrize("private_value", [RAW_QUERY, EMAIL, PHONE])
def test_private_location_is_rejected_before_provider_calls(private_value, caplog):
    calls = []

    def upstream(request):
        calls.append(request.method)
        return httpx.Response(200, json={"features": []})

    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    data["origin"]["query"] = private_value
    with httpx.Client(transport=httpx.MockTransport(upstream)) as outbound:
        app = create_app(
            settings=Settings(environment="test", data_mode="live"),
            catalog_v2=OrsCatalog(ProviderHttp("openrouteservice", outbound)),
        )
        # Starlette's newer TestClient uses a separate client that logs the inbound URL.
        with (
            caplog.at_level(logging.INFO),
            caplog.at_level(logging.WARNING, logger="httpx2"),
            TestClient(app) as client,
        ):
            search = client.get("/api/v2/places/search", params={"q": private_value})
            plan = client.post("/api/v2/plans", json=data)

    assert search.status_code == plan.status_code == 422
    assert calls == []
    for text in (search.text, plan.text, caplog.text):
        assert_private_values_absent(text, {"private location": private_value})


def test_uvicorn_access_log_preserves_status_without_request_target_or_client_address(caplog):
    create_app(settings=Settings(environment="test", data_mode="fixture"))
    logger = logging.getLogger("uvicorn.access")
    with caplog.at_level(logging.INFO, logger=logger.name):
        logger.info(
            '%s - "%s %s HTTP/%s" %d',
            "192.0.2.7",
            "GET",
            f"/{quote_plus(RAW_QUERY)}?q={quote_plus(EMAIL)}",
            "1.1",
            200,
        )

    message = caplog.records[-1].getMessage()
    assert "GET - HTTP/1.1" in message
    assert message.endswith("200")
    assert_private_values_absent(
        message,
        {
            "path marker": "QA-RawQuery",
            "query marker": "example.invalid",
            "client address": "192.0.2.7",
        },
    )
