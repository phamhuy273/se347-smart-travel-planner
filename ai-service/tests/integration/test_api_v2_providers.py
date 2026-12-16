"""/api/v2 wired to mocked ORS/Gemini: capabilities, bounded plans and error envelopes.

httpx.MockTransport stands in for the providers; no network calls are made.
"""

import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.adapters.http import ProviderHttp
from app.adapters.ors import OrsCatalog
from app.config import Settings
from app.core.budget import AdmissionLimiter, current_budget
from app.main import create_app

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "v2"
KEY = "test-key-not-a-secret"
LIVE = Settings(environment="test", data_mode="live")


def plan_body() -> dict:
    return json.loads((EXAMPLES / "plan_request.json").read_text(encoding="utf-8"))


def geo(name, region, lon, lat):
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {
                    "gid": f"g:{name}",
                    "name": name,
                    "region": region,
                    "country_a": "VNM",
                },
            }
        ],
    }


class FakeOrs:
    def __init__(self, overrides=None):
        self.overrides = overrides or {}
        self.paths: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.paths.append(path)
        if path in self.overrides:
            override = self.overrides[path]
            if isinstance(override, Exception):
                raise override
            return override
        if path == "/pelias/v1/search":
            if request.url.params["text"].startswith("Hà Nội"):
                return httpx.Response(200, json=geo("Hà Nội", "Hà Nội", 105.83, 21.03))
            return httpx.Response(200, json=geo("Ninh Bình", "Ninh Bình", 105.97, 20.25))
        if path == "/openpoiservice/v0/pois":
            features = [
                {
                    "geometry": {"type": "Point", "coordinates": [105.9 + i / 100, 20.2]},
                    "properties": {
                        "osm_id": i,
                        "osm_type": 1,
                        "osm_tags": {"name": f"Điểm {i}"},
                        "category_ids": {"1": {"category_group": "natural"}},
                    },
                }
                for i in range(4)
            ]
            return httpx.Response(200, json={"features": features})
        if path.startswith("/openrouteservice/v2/directions/"):
            return httpx.Response(
                200,
                json={"routes": [{
                    "summary": {"distance": 93000, "duration": 5400},
                    "geometry": "_p~iF~ps|U_ulLnnqC_mqNvxq`@",
                }]},
            )
        return httpx.Response(404)


def live_client(handler, **kwargs) -> TestClient:
    client = httpx.Client(transport=httpx.MockTransport(handler), headers={"Authorization": KEY})
    catalog = OrsCatalog(ProviderHttp("openrouteservice", client), base_url="https://ors.test")
    return TestClient(
        create_app(settings=LIVE, catalog_v2=catalog, **kwargs), raise_server_exceptions=False
    )


def assert_safe_envelope(response):
    body = response.json()
    assert set(body) == {"request_id", "error"}
    assert set(body["error"]) == {"code", "message", "retryable", "details"}
    assert response.headers["X-Request-ID"] == body["request_id"]
    text = response.text
    assert KEY not in text and "Traceback" not in text and "ors.test" not in text
    return body["error"]


def test_capabilities_without_keys_report_providers_unavailable():
    for settings in (Settings(), Settings(environment="test", data_mode="fixture")):
        body = TestClient(create_app(settings=settings)).get("/api/v2/capabilities").json()
        assert {p["name"]: p["status"] for p in body["providers"]} == {
            "openrouteservice": "unavailable",
            "gemini": "unavailable",
        }


def test_keys_from_settings_wire_live_adapters_without_network():
    settings = Settings(environment="test", data_mode="live", ors_api_key=KEY, gemini_api_key=KEY)
    app = create_app(settings=settings)
    body = TestClient(app).get("/api/v2/capabilities").json()
    assert {p["name"]: p["status"] for p in body["providers"]} == {
        "openrouteservice": "configured",
        "gemini": "configured",
    }
    assert {m["mode"]: m["capability"] for m in body["intercity_modes"]}["car"] == "supported"
    assert KEY not in json.dumps(body)


def test_fixture_mode_ignores_keys():
    settings = Settings(
        environment="test", data_mode="fixture", ors_api_key=KEY, gemini_api_key=KEY
    )
    body = TestClient(create_app(settings=settings)).get("/api/v2/capabilities").json()
    assert body["data_mode"] == "fixture"
    assert all(p["status"] == "unavailable" for p in body["providers"])


def test_live_plan_uses_ors_within_search_bound():
    fake = FakeOrs()
    response = live_client(fake).post("/api/v2/plans", json=plan_body())
    assert response.status_code == 200, response.text
    plan = response.json()
    assert plan["data_mode"] == "live"
    assert "FIXTURE_DATA" not in {w["code"] for w in plan["warnings"]}
    legs = [leg for day in plan["days"] for leg in day["legs"]]
    assert any(leg["route_polyline"] == "_p~iF~ps|U_ulLnnqC_mqNvxq`@" for leg in legs)
    assert all(
        not leg.get("route_polyline") or "S-ORS-ROUTE" in leg["source_ids"] for leg in legs
    )
    search = [p for p in fake.paths if p in ("/pelias/v1/search", "/openpoiservice/v0/pois")]
    assert len(search) <= 6
    assert plan["resource_usage"]["external_http_calls"] == len(fake.paths)
    ids = {s["id"] for s in plan["sources"]}
    assert {"S-ORS-GEO", "S-ORS-POI", "S-ORS-ROUTE"} <= ids
    by_id = {s["id"]: s["provenance_mode"] for s in plan["sources"]}
    for ors_id in ("S-ORS-GEO", "S-ORS-POI", "S-ORS-ROUTE"):
        assert by_id[ors_id] == "live"
    assert "snapshot" not in set(by_id.values())
    # Every referenced source exists in the response.
    for key in ("origin", "destination"):
        loc = plan["resolved_locations"][key]
        assert set(loc["source_ids"]) <= ids


def test_planner_exceeding_six_searches_gets_resource_budget_error():
    fake = FakeOrs()

    class GreedyFlow:
        def __init__(self, catalog):
            self.catalog = catalog

        def plan(self, request, *, request_id):
            for _ in range(10):
                self.catalog.search("Ninh Bình", limit=1)
            raise AssertionError("budget should have stopped the loop")

    client = httpx.Client(transport=httpx.MockTransport(fake), headers={"Authorization": KEY})
    catalog = OrsCatalog(ProviderHttp("openrouteservice", client), base_url="https://ors.test")
    app = create_app(settings=LIVE, catalog_v2=catalog, plan_builder_v2=GreedyFlow(catalog))
    response = TestClient(app).post("/api/v2/plans", json=plan_body())
    assert response.status_code == 503
    error = assert_safe_envelope(response)
    assert error["code"] == "RESOURCE_BUDGET_EXHAUSTED"
    assert error["retryable"] is False
    assert len(fake.paths) == 6


def test_upstream_rate_limit_becomes_503_with_retry_after():
    fake = FakeOrs(
        {"/pelias/v1/search": httpx.Response(429, headers={"Retry-After": "42"}, text=KEY)}
    )
    response = live_client(fake).post("/api/v2/plans", json=plan_body())
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "42"
    error = assert_safe_envelope(response)
    assert error["code"] == "PROVIDER_QUOTA_EXHAUSTED" and error["retryable"] is True


def test_upstream_daily_quota_is_not_retryable():
    fake = FakeOrs({"/openpoiservice/v0/pois": httpx.Response(403, text="Quota exceeded")})
    response = live_client(fake).post("/api/v2/plans", json=plan_body())
    assert response.status_code == 503
    assert "Retry-After" not in response.headers
    error = assert_safe_envelope(response)
    assert error["code"] == "PROVIDER_QUOTA_EXHAUSTED" and error["retryable"] is False


def test_upstream_down_becomes_provider_unavailable():
    fake = FakeOrs({"/pelias/v1/search": httpx.Response(503)})
    response = live_client(fake).get("/api/v2/places/search?q=Ninh")
    assert response.status_code == 503
    assert assert_safe_envelope(response)["code"] == "PROVIDER_UNAVAILABLE"
    assert len(fake.paths) == 2  # one retry


def test_upstream_timeout_becomes_504():
    fake = FakeOrs({"/openrouteservice/v2/directions/driving-car": httpx.ReadTimeout("slow")})
    response = live_client(fake).post("/api/v2/plans", json=plan_body())
    assert response.status_code == 504
    error = assert_safe_envelope(response)
    assert error["code"] == "PROVIDER_TIMEOUT" and error["retryable"] is True


def test_full_instance_answers_429_request_limit_reached():
    app = create_app(settings=Settings(environment="test", data_mode="fixture"))
    app.state.admission = AdmissionLimiter(max_concurrent=1, retry_after_seconds=3)
    with app.state.admission.admit():  # another plan is already running
        response = TestClient(app).post("/api/v2/plans", json=plan_body())
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "3"
    error = assert_safe_envelope(response)
    assert error["code"] == "REQUEST_LIMIT_REACHED" and error["retryable"] is True
    # Slot freed: the next plan is admitted.
    assert TestClient(app).post("/api/v2/plans", json=plan_body()).status_code == 200


def test_each_plan_request_gets_a_fresh_budget():
    seen = []

    class Probe:
        def plan(self, request, *, request_id):
            budget = current_budget()
            seen.append(id(budget))
            budget.charge_http("search")
            raise RuntimeError("stop")

    client = TestClient(
        create_app(
            settings=Settings(environment="test", data_mode="fixture"), plan_builder_v2=Probe()
        ),
        raise_server_exceptions=False,
    )
    for _ in range(2):
        assert client.post("/api/v2/plans", json=plan_body()).status_code == 500
    assert len(set(seen)) == 2


def test_live_plan_produces_complete_feasible_itinerary_with_local_clocks_costs_and_rag():
    fake = FakeOrs()
    body = plan_body()
    body["transport"]["local"] = {"preference": "walk", "label": None}
    response = live_client(fake).post("/api/v2/plans", json=body)
    assert response.status_code == 200, response.text
    plan = response.json()

    assert plan["status"] == "complete"
    assert plan["feasibility"] == "feasible"
    assert plan["budget"]["manifest_complete"] is True
    assert plan["budget"]["total_range_vnd"] is not None
    assert plan["budget"]["within_budget"] is True
    assert len(plan["rag_citations"]) >= 1
    assert any(s["id"] == "S-VN-REF-PRICE" and s["provenance_mode"] == "catalog" for s in plan["sources"])

    for day in plan["days"]:
        pois = [s for s in day["stops"] if s["kind"] == "poi"]
        assert len(pois) >= 1
        for stop in day["stops"]:
            assert stop["arrival_time"] is not None
            assert stop["departure_time"] is not None
        local_legs = [
            leg for leg in day["legs"] if leg["scope"] == "local" and leg["distance_meters"] != 0
        ]
        assert len(local_legs) >= 1
        for leg in local_legs:
            assert leg["route_support"] == "supported"
            assert leg["duration_minutes_range"] is not None
            assert "S-ORS-ROUTE" in leg["source_ids"]
