"""HeiGIT/ORS + Gemini adapters, request budget and upstream error mapping.

All HTTP goes through httpx.MockTransport: these tests never open a network connection.
"""

import json

import httpx
import pytest

from app.adapters.gemini import GeminiTextModel
from app.adapters.http import ProviderHttp, parse_retry_after
from app.adapters.ors import POLICY_VISIT_RANGE, OrsCatalog
from app.config import Settings
from app.core.budget import AdmissionLimiter, BudgetLimits, RequestBudget, request_scope
from app.core.errors import (
    LocationNeedsClarification,
    ProviderQuotaExhausted,
    ProviderTimeout,
    ProviderUnavailable,
    RequestDeadlineExceeded,
    RequestLimitReached,
    ResourceBudgetExhausted,
)
from app.models.contracts_v2 import PlaceQueryV2

KEY = "test-key-not-a-secret"


def feature(name, region, lon, lat, gid=None, country="VN"):
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {
            "gid": gid or f"wof:locality:{name}",
            "name": name,
            "region": region,
            "country_a": "VNM" if country == "VN" else country,
        },
    }


class Recorder:
    """MockTransport handler that records requests and replays queued responses."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        item = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(item, Exception):
            raise item
        return item


def http(handler, name="openrouteservice", headers=None, **kwargs) -> ProviderHttp:
    client = httpx.Client(
        transport=httpx.MockTransport(handler), headers=headers or {"Authorization": KEY}
    )
    return ProviderHttp(name, client, **kwargs)


def ors(handler) -> OrsCatalog:
    return OrsCatalog(http(handler), base_url="https://ors.test")


def geo(*features):
    return httpx.Response(200, json={"type": "FeatureCollection", "features": list(features)})


# ---------- ORS geocoding ----------


def test_ors_resolve_unique_exact_match_and_key_only_in_header():
    rec = Recorder(
        geo(
            feature("Ninh Bình", "Ninh Bình", 105.97, 20.25),
            feature("Ninh Bình", "Ninh Bình", 105.97, 20.25, gid="dup"),  # duplicate layer
            feature("Ninh Binh Hotel", "Hà Nội", 105.8, 21.0),
        )
    )
    with request_scope() as budget:
        place = ors(rec).resolve(PlaceQueryV2(query="Ninh Bình"), field="destination")
    assert place.name == "Ninh Bình" and place.province == "Ninh Bình"
    assert place.coordinates == (105.97, 20.25)
    assert place.source_ids == ["S-ORS-GEO"]
    request = rec.requests[0]
    assert request.url.path == "/pelias/v1/search"
    assert request.url.params["boundary.country"] == "VN"
    assert request.headers["Authorization"] == KEY
    assert KEY not in str(request.url)
    assert budget.search_calls == 1 and budget.external_http_calls == 1


def test_ors_resolve_never_picks_first_of_several_matches():
    rec = Recorder(
        geo(
            feature("Tân Phú", "Đồng Nai", 107.3, 11.2),
            feature("Tân Phú", "Thành phố Hồ Chí Minh", 106.6, 10.8),
        )
    )
    with pytest.raises(LocationNeedsClarification) as caught:
        ors(rec).resolve(PlaceQueryV2(query="Tân Phú"), field="origin")
    assert caught.value.status_code == 422
    assert {s["province"] for s in caught.value.details["suggestions"]} == {
        "Đồng Nai",
        "Thành phố Hồ Chí Minh",
    }


def test_ors_resolve_province_filter_and_foreign_results_dropped():
    rec = Recorder(
        geo(
            feature("Tân Phú", "Đồng Nai", 107.3, 11.2),
            feature("Tân Phú", "Thành phố Hồ Chí Minh", 106.6, 10.8),
            feature("Tân Phú", "Somewhere", 1.0, 1.0, country="FR"),
        )
    )
    place = ors(rec).resolve(PlaceQueryV2(query="Tân Phú", province="Đồng Nai"), field="origin")
    assert place.province == "Đồng Nai"
    assert rec.requests[0].url.params["text"] == "Tân Phú, Đồng Nai"


def test_ors_search_dedups_and_respects_limit():
    rec = Recorder(geo(feature("Huế", "Thừa Thiên Huế", 107.58, 16.46)))
    places = ors(rec).search("Huế", limit=3)
    assert [p.name for p in places] == ["Huế"]
    assert rec.requests[0].url.params["size"] == "3"


# ---------- ORS POIs and routes ----------


def poi_feature(osm_id, name, group, lon=105.9, lat=20.2):
    return {
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {
            "osm_id": osm_id,
            "osm_type": 1,
            "osm_tags": {"name": name} if name else {},
            "category_ids": {"1": {"category_name": "x", "category_group": group}},
        },
    }


def test_ors_pois_map_categories_dedup_and_use_policy_dwell():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/pelias/v1/search":
            return geo(feature("Ninh Bình", "Ninh Bình", 105.97, 20.25))
        assert request.url.path == "/openpoiservice/v0/pois"
        body = json.loads(request.content)
        assert body["geometry"]["geojson"]["coordinates"] == [105.97, 20.25]
        return httpx.Response(
            200,
            json={
                "type": "FeatureCollection",
                "features": [
                    poi_feature(1, "Chùa A", "arts_and_culture"),
                    poi_feature(2, "Chùa A", "historic"),  # duplicate name
                    poi_feature(3, "Hang B", "natural"),
                    poi_feature(4, None, "natural"),  # unnamed → skipped
                ],
            },
        )

    catalog = ors(handler)
    with request_scope() as budget:
        place = catalog.resolve(PlaceQueryV2(query="Ninh Bình"), field="destination")
        pois = catalog.list_pois(place.place_id)
    assert [p.name for p in pois] == ["Chùa A", "Hang B"]
    assert pois[0].categories == ("culture",) and pois[1].categories == ("nature",)
    assert pois[0].visit_minutes_range == POLICY_VISIT_RANGE
    assert pois[0].visit_minutes_note
    assert budget.search_calls == 2


def test_ors_route_parses_caches_and_skips_unrouted_modes():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/pelias/v1/search":
            text = request.url.params["text"]
            if text.startswith("Hà Nội"):
                return geo(feature("Hà Nội", "Hà Nội", 105.83, 21.03))
            return geo(feature("Ninh Bình", "Ninh Bình", 105.97, 20.25))
        assert request.url.path == "/openrouteservice/v2/directions/driving-car"
        return httpx.Response(
            200, json={"routes": [{"summary": {"distance": 93512.4, "duration": 5430.0}}]}
        )

    catalog = ors(handler)
    with request_scope() as budget:
        a = catalog.resolve(PlaceQueryV2(query="Hà Nội"), field="origin")
        b = catalog.resolve(PlaceQueryV2(query="Ninh Bình"), field="destination")
        first = catalog.intercity_route(a.place_id, b.place_id, "car")
        again = catalog.intercity_route(a.place_id, b.place_id, "car")
        assert catalog.intercity_route(a.place_id, b.place_id, "motorbike") is None
        assert catalog.intercity_route(a.place_id, b.place_id, "coach") is None
    assert first == again
    assert first.route_polyline is None
    assert first.distance_meters == 93512
    assert (first.duration_minutes.lower, first.duration_minutes.upper) == (90, 91)
    # 2 geocodes + 1 directions; cached repeat and unrouted modes cost nothing.
    assert budget.external_http_calls == 3 and budget.search_calls == 2


@pytest.mark.parametrize("geometry", [[], {"coordinates": []}, "?", "z" * 500_001])
def test_bad_geometry_does_not_change_a_valid_route(geometry):
    route = {"summary": {"distance": 120, "duration": 60}, "geometry": geometry}
    catalog = ors(Recorder(httpx.Response(200, json={"routes": [route]})))
    with request_scope() as budget:
        result = catalog._route((105.0, 20.0), (106.0, 21.0), "walk")
        assert result.route_polyline is None
        assert result.distance_meters == 120
        assert budget.external_http_calls == 1


def test_ors_route_not_found_is_unavailable_not_an_error():
    rec = Recorder(httpx.Response(404, json={"error": {"code": 2010}}))
    catalog = ors(rec)
    with request_scope():
        assert catalog._route((105.0, 20.0), (106.0, 21.0), "walk") is None


def test_ors_capabilities_only_claim_routed_modes():
    intercity, local = ors(Recorder(httpx.Response(200))).capabilities()
    caps = {m.mode: m.capability for m in intercity}
    assert caps["car"] == caps["walk"] == "supported"
    assert caps["motorbike"] == "road_reference_only"
    assert caps["coach"] == caps["train"] == caps["flight"] == "unavailable"
    assert {m.mode: m.capability for m in local}["motorbike"] == "road_reference_only"


# ---------- Bounded search ≤ 6 ----------


def test_seventh_search_call_is_refused_before_it_is_sent():
    rec = Recorder(geo(feature("Huế", "Thừa Thiên Huế", 107.58, 16.46)))
    catalog = ors(rec)
    with request_scope() as budget:
        for _ in range(6):
            catalog.search("Huế", limit=1)
        with pytest.raises(ResourceBudgetExhausted) as caught:
            catalog.search("Huế", limit=1)
    assert len(rec.requests) == 6
    assert budget.search_calls == 6
    assert caught.value.status_code == 503
    assert caught.value.code == "RESOURCE_BUDGET_EXHAUSTED"
    assert caught.value.details == {"resource": "search_calls", "limit": 6}


def test_retries_count_toward_the_search_bound():
    rec = Recorder(httpx.Response(503), httpx.Response(503), geo())
    catalog = ors(rec)
    with request_scope() as budget, pytest.raises(ProviderUnavailable):
        catalog.search("Huế", limit=1)  # attempt + 1 retry
    assert budget.search_calls == 2 and len(rec.requests) == 2


def test_route_calls_do_not_use_search_budget_but_hit_http_cap():
    budget = RequestBudget(limits=BudgetLimits(external_http_calls=3))
    for _ in range(3):
        budget.charge_http("route")
    assert budget.search_calls == 0
    with pytest.raises(ResourceBudgetExhausted) as caught:
        budget.charge_http("search")
    assert caught.value.details["resource"] == "external_http_calls"


def test_budget_is_per_request():
    rec = Recorder(geo())
    catalog = ors(rec)
    for _ in range(2):
        with request_scope() as budget:
            for _ in range(6):
                catalog.search("Huế", limit=1)
        assert budget.search_calls == 6


def test_deadline_exhausted_maps_to_504_before_sending():
    rec = Recorder(geo())
    budget = RequestBudget(limits=BudgetLimits(deadline_seconds=0))
    with request_scope(budget), pytest.raises(RequestDeadlineExceeded) as caught:
        ors(rec).search("Huế", limit=1)
    assert caught.value.status_code == 504 and not rec.requests


# ---------- Upstream error normalization ----------


@pytest.mark.parametrize(
    ("response", "error", "status", "code", "retryable", "retry_after"),
    [
        (
            httpx.Response(429, headers={"Retry-After": "30"}, text="Rate limit exceeded"),
            ProviderQuotaExhausted,
            503,
            "PROVIDER_QUOTA_EXHAUSTED",
            True,
            30,
        ),
        (
            httpx.Response(403, text='{"error":"Quota exceeded"}'),
            ProviderQuotaExhausted,
            503,
            "PROVIDER_QUOTA_EXHAUSTED",
            False,
            None,
        ),
        (
            httpx.Response(401, text="bad key"),
            ProviderUnavailable,
            503,
            "PROVIDER_UNAVAILABLE",
            False,
            None,
        ),
        (httpx.Response(504), ProviderTimeout, 504, "PROVIDER_TIMEOUT", True, None),
        (
            httpx.Response(502),
            ProviderUnavailable,
            503,
            "PROVIDER_UNAVAILABLE",
            True,
            None,
        ),
    ],
)
def test_upstream_status_mapping(response, error, status, code, retryable, retry_after):
    with pytest.raises(error) as caught:
        ors(Recorder(response)).search("Huế", limit=1)
    assert caught.value.status_code == status
    assert caught.value.code == code
    assert caught.value.retryable is retryable
    assert caught.value.retry_after == retry_after
    # Upstream text never reaches the public message.
    assert "Quota exceeded" not in caught.value.message and "bad key" not in caught.value.message


def test_upstream_429_is_not_retried():
    rec = Recorder(httpx.Response(429), geo())
    with pytest.raises(ProviderQuotaExhausted):
        ors(rec).search("Huế", limit=1)
    assert len(rec.requests) == 1


def test_transient_5xx_is_retried_once_then_succeeds():
    rec = Recorder(httpx.Response(500), geo(feature("Huế", "Thừa Thiên Huế", 107.58, 16.46)))
    with request_scope() as budget:
        assert ors(rec).search("Huế", limit=1)[0].name == "Huế"
    assert len(rec.requests) == 2 and budget.external_http_calls == 2


def test_timeout_maps_to_504_without_retry():
    rec = Recorder(httpx.ReadTimeout("slow"))
    with pytest.raises(ProviderTimeout) as caught:
        ors(rec).search("Huế", limit=1)
    assert caught.value.status_code == 504 and len(rec.requests) == 1


def test_connect_timeout_retries_once_then_succeeds():
    rec = Recorder(httpx.ConnectTimeout("syn drop"), geo(feature("Huế", "Thừa Thiên Huế", 107.58, 16.46)))
    with request_scope() as budget:
        assert ors(rec).search("Huế", limit=1)[0].name == "Huế"
    assert len(rec.requests) == 2 and budget.external_http_calls == 2


def test_connect_timeout_exhausted_maps_to_504():
    rec = Recorder(httpx.ConnectTimeout("syn drop"), httpx.ConnectTimeout("syn drop again"))
    with pytest.raises(ProviderTimeout) as caught:
        ors(rec).search("Huế", limit=1)
    assert caught.value.status_code == 504 and len(rec.requests) == 2


def test_connection_errors_retry_once_then_503():
    rec = Recorder(httpx.ConnectError("down"))
    with pytest.raises(ProviderUnavailable) as caught:
        ors(rec).search("Huế", limit=1)
    assert caught.value.retryable is True and len(rec.requests) == 2


def test_non_json_upstream_body_is_provider_unavailable():
    with pytest.raises(ProviderUnavailable):
        ors(Recorder(httpx.Response(200, text="<html>"))).search("Huế", limit=1)


def test_retry_after_parsing():
    assert parse_retry_after("12") == 12
    assert parse_retry_after(None) is None
    assert parse_retry_after("soon") is None
    assert parse_retry_after("Wed, 21 Oct 2015 07:28:00 GMT") == 0


# ---------- Gemini ----------


def gemini(handler) -> GeminiTextModel:
    return GeminiTextModel(
        http(handler, name="gemini", headers={"x-goog-api-key": KEY}),
        model="gemini-test",
        base_url="https://gemini.test/v1beta",
    )


def test_gemini_generate_parses_text_and_settles_tokens():
    rec = Recorder(
        httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": "Xin chào"}, {"text": "!"}]}}],
                "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 5},
            },
        )
    )
    with request_scope() as budget:
        result = gemini(rec).generate(
            "Giải thích lịch trình",
            max_output_tokens=2048,
            temperature=0.2,
            top_p=1.0,
        )
    assert result.text == "Xin chào!"
    assert (result.input_tokens, result.output_tokens) == (12, 5)
    assert budget.total_tokens == 17 and budget.model_calls == 1
    request = rec.requests[0]
    assert request.url.path == "/v1beta/models/gemini-test:generateContent"
    assert request.headers["x-goog-api-key"] == KEY and KEY not in str(request.url)
    gen_cfg = json.loads(request.content)["generationConfig"]
    assert gen_cfg == {"maxOutputTokens": 2048, "temperature": 0.2, "topP": 1.0}


def rate_limited(quota_id: str, delay: str = "17s") -> httpx.Response:
    return httpx.Response(
        429,
        json={
            "error": {
                "code": 429,
                "status": "RESOURCE_EXHAUSTED",
                "details": [
                    {
                        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                        "violations": [{"quotaId": quota_id}],
                    },
                    {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay},
                ],
            }
        },
    )


def test_gemini_minute_rate_limit_carries_retry_after():
    with pytest.raises(ProviderQuotaExhausted) as caught:
        gemini(
            Recorder(rate_limited("GenerateRequestsPerMinutePerProjectPerModel-FreeTier"))
        ).generate("x", max_output_tokens=10)
    assert caught.value.retryable is True and caught.value.retry_after == 17


def test_gemini_daily_quota_is_not_retryable_and_keeps_reservation():
    with request_scope() as budget, pytest.raises(ProviderQuotaExhausted) as caught:
        gemini(
            Recorder(rate_limited("GenerateRequestsPerDayPerProjectPerModel-FreeTier"))
        ).generate("abc", max_output_tokens=10)
    assert caught.value.retryable is False and caught.value.retry_after is None
    assert budget.total_tokens == 13  # failed call keeps the conservative reservation


def test_gemini_invalid_key_is_unavailable():
    response = httpx.Response(
        400, json={"error": {"code": 400, "details": [{"reason": "API_KEY_INVALID"}]}}
    )
    with pytest.raises(ProviderUnavailable) as caught:
        gemini(Recorder(response)).generate("x", max_output_tokens=10)
    assert caught.value.retryable is False


def test_gemini_token_and_model_caps_refuse_before_calling():
    rec = Recorder(httpx.Response(200, json={}))
    budget = RequestBudget(limits=BudgetLimits(total_tokens=100))
    with request_scope(budget), pytest.raises(ResourceBudgetExhausted) as caught:
        gemini(rec).generate("x" * 50, max_output_tokens=60)
    assert caught.value.details["resource"] == "total_tokens" and not rec.requests

    ok = httpx.Response(
        200,
        json={
            "candidates": [{"content": {"parts": [{"text": "ok"}]}}],
            "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1},
        },
    )
    rec = Recorder(ok)
    with request_scope():
        model = gemini(rec)
        for _ in range(5):
            model.generate("x", max_output_tokens=5)
        with pytest.raises(ResourceBudgetExhausted) as caught:
            model.generate("x", max_output_tokens=5)
    assert caught.value.details["resource"] == "model_calls" and len(rec.requests) == 5


def test_gemini_blocked_empty_output_is_unavailable():
    rec = Recorder(httpx.Response(200, json={"candidates": [], "usageMetadata": {}}))
    with pytest.raises(ProviderUnavailable):
        gemini(rec).generate("x", max_output_tokens=5)


# ---------- Settings, admission ----------


def test_keys_come_from_env_and_are_not_in_repr(monkeypatch):
    monkeypatch.setenv("SE214_ORS_API_KEY", "ors-secret")
    monkeypatch.setenv("SE214_GEMINI_API_KEY", "gem-secret")
    settings = Settings.from_env()
    assert settings.ors_api_key == "ors-secret" and settings.gemini_api_key == "gem-secret"
    assert "secret" not in repr(settings)
    monkeypatch.setenv("SE214_ORS_API_KEY", "")
    assert Settings.from_env().ors_api_key is None


def test_runtime_gemini_model_defaults_to_flash_lite_and_accepts_override(monkeypatch):
    monkeypatch.delenv("SE214_GEMINI_MODEL", raising=False)
    assert Settings().gemini_model == Settings.from_env().gemini_model == "gemini-3.5-flash-lite"

    monkeypatch.setenv("SE214_GEMINI_MODEL", "configured-model")
    assert Settings.from_env().gemini_model == "configured-model"


def test_admission_limiter_rejects_with_429_instead_of_queueing():
    limiter = AdmissionLimiter(max_concurrent=1, retry_after_seconds=7)
    with limiter.admit(), pytest.raises(RequestLimitReached) as caught, limiter.admit():
        pass
    assert caught.value.status_code == 429 and caught.value.headers == {"Retry-After": "7"}
    with limiter.admit():  # slot released
        pass


def test_ors_resolve_matches_unaccented_and_joined_province_names():
    # Shapes seen on the live HeiGIT gateway: no country_code, region unaccented or joined.
    rec = Recorder(
        geo(
            feature("Hà Nội", "Hanoi", 105.85, 21.03),
            feature("Ninh Bình", "Ninh Binh", 105.975, 20.25389),
            feature("Ninh Binh", "Tien Giang", 106.377, 10.468),
        )
    )
    with request_scope():
        catalog = ors(rec)
        hn = catalog.resolve(PlaceQueryV2(query="Hà Nội", province="Hà Nội"), field="origin")
        nb = catalog.resolve(PlaceQueryV2(query="Ninh Bình", province="Ninh Bình"), field="destination")
    assert hn.coordinates == (105.85, 21.03)
    assert nb.province == "Ninh Binh"


def test_ors_drops_features_outside_vietnam():
    rec = Recorder(geo(feature("Ninh Binh", "X", 1.0, 2.0, country="THA")))
    with request_scope():
        assert ors(rec).search("Ninh Binh", limit=5) == []


def test_ors_poi_filter_uses_live_group_ids_for_every_mapped_group():
    from app.adapters.ors import MAX_POI_GROUPS, POI_GROUP_IDS, POI_GROUP_IDS_BY_NAME, POI_GROUPS

    assert set(POI_GROUP_IDS_BY_NAME) <= set(POI_GROUPS)
    assert len(POI_GROUP_IDS) <= MAX_POI_GROUPS
    # every interest tag is still reachable through the filter
    assert {POI_GROUPS[g] for g in POI_GROUP_IDS_BY_NAME} == set(POI_GROUPS.values())
    assert POI_GROUP_IDS == [220, 260, 330, 560, 620]


def test_ors_resolve_handles_vietnamese_admin_prefixes_and_english_suffixes():
    def feat_layer(name, region, lon, lat, layer):
        item = feature(name, region, lon, lat, gid=f"wof:{layer}:{name}")
        item["properties"]["layer"] = layer
        return item

    rec = Recorder(
        geo(feat_layer("Ho Chi Minh City", "Ho Chi Minh", 106.69, 10.78, "locality")),
        geo(
            feat_layer("Chi hội Tin Lành", "Quang Ngai", 108.82, 15.11, "venue"),
            feat_layer("Quang Ngai", "Quang Ngai", 108.81, 15.11, "county"),
        ),
        geo(feat_layer("Ho Chi Minh City", "Ho Chi Minh", 106.69, 10.78, "locality")),
    )
    with request_scope():
        catalog = ors(rec)
        hcm = catalog.resolve(
            PlaceQueryV2(query="Thành phố Hồ Chí Minh", province="Hồ Chí Minh"), field="origin"
        )
        qn = catalog.resolve(
            PlaceQueryV2(query="Thành phố Quảng Ngãi", province="Quảng Ngãi"), field="destination"
        )
        hcm_short = catalog.resolve(PlaceQueryV2(query="TP.HCM"), field="origin")
    assert hcm.coordinates == (106.69, 10.78)
    assert qn.name == "Quang Ngai"
    assert hcm_short.name == "Ho Chi Minh City"


def test_ors_pois_filter_noise_prioritize_attractions_and_parse_opening_hours():
    def poi_with_cat(osm_id, name, group, cat_name, hours=None, lon=108.33, lat=15.88):
        tags = {"name": name}
        if hours:
            tags["opening_hours"] = hours
        return {
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {
                "osm_id": osm_id,
                "osm_type": 1,
                "osm_tags": tags,
                "category_ids": {"1": {"category_name": cat_name, "category_group": group}},
            },
        }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/pelias/v1/search":
            return geo(feature("Hoi An", "Quang Nam", 108.335, 15.879))
        return httpx.Response(
            200,
            json={
                "type": "FeatureCollection",
                "features": [
                    poi_with_cat(1, "Sân bóng A", "leisure_and_entertainment", "pitch"),
                    poi_with_cat(2, "Hồ nước B", "natural", "water"),
                    poi_with_cat(3, "Quán cà phê C", "sustenance", "cafe", hours="Mo-Su 07:00-22:00"),
                    poi_with_cat(4, "Chùa Cầu", "tourism", "attraction", hours="Mo-Su 08:00-18:00"),
                ],
            },
        )

    catalog = ors(handler)
    with request_scope():
        place = catalog.resolve(PlaceQueryV2(query="Hội An", province="Quảng Nam"), field="destination")
        pois = catalog.list_pois(place.place_id)
    assert [p.name for p in pois] == ["Chùa Cầu", "Quán cà phê C"]
    assert pois[0].opening_hours == "08:00-18:00"
    assert pois[1].opening_hours == "07:00-22:00"


def test_ors_point_route_routes_coordinate_pairs_and_uses_cache():
    rec = Recorder(
        httpx.Response(200, json={"routes": [{"summary": {"distance": 1850, "duration": 660}}]})
    )
    catalog = ors(rec)
    with request_scope() as budget:
        first = catalog.point_route((105.97, 20.25), (105.98, 20.26), "walk")
        second = catalog.point_route((105.97, 20.25), (105.98, 20.26), "walk")
    assert first is not None and first == second
    assert first.distance_meters == 1850
    assert (first.duration_minutes.lower, first.duration_minutes.upper) == (11, 11)
    assert budget.external_http_calls == 1


def test_qualified_location_can_retry_plain_name_without_losing_province():
    def handler(request):
        if request.url.params["text"] == "hai chau":
            return geo(
                feature("Hai Chau", "Thanh Hoa", 105.8, 19.8),
                feature("Hai Chau", "Da Nang", 108.2, 16.0),
            )
        return geo(feature("Da Nang", "Da Nang", 108.3, 16.1))

    catalog = ors(handler)
    with request_scope() as budget:
        resolved = catalog.resolve(
            PlaceQueryV2(query="Hải Châu", province="Đà Nẵng"), field="origin"
        )
        assert resolved.name == "Hai Chau" and resolved.province == "Da Nang"
        assert budget.search_calls == 2
    with request_scope(), pytest.raises(LocationNeedsClarification):
        catalog.resolve(PlaceQueryV2(query="Hải Châu", province="Đồng Nai"), field="origin")
    with request_scope() as budget:
        assert len(catalog.search("Hải Châu", limit=1)) == 1
        assert budget.search_calls == 2


def test_resolve_keeps_last_search_slot_for_pois():
    catalog = ors(Recorder(geo(feature("Quảng Ngãi", "Quang Ngai", 108.8, 15.1))))
    with request_scope() as budget:
        budget.search_calls = budget.limits.search_calls - 2
        with pytest.raises(LocationNeedsClarification):
            catalog.resolve(PlaceQueryV2(query="Ba Tơ", province="Quảng Ngãi"), field="destination")
        assert budget.search_calls == budget.limits.search_calls - 1


def test_admin_center_retry_does_not_expand_poi_radius():
    center = feature("Sơn Trà", "Đà Nẵng", 108.265606, 16.119709)
    center["properties"]["layer"] = "county"
    rec = Recorder(
        geo(center),
        httpx.Response(404, json={"error": {"code": 2010}}),
        httpx.Response(200, json={"routes": [{"summary": {"distance": 13686, "duration": 1082}}]}),
    )
    catalog = ors(rec)
    with request_scope() as budget:
        place = catalog.resolve(PlaceQueryV2(query="Sơn Trà"), field="destination")
        estimate = catalog._route((108.21, 16.03), place.coordinates, "car")
        assert estimate is not None
        assert json.loads(rec.requests[-1].content)["radiuses"] == [350, 1500]
        assert budget.cache.get("approximate_admin_route")


def test_no_expanded_route_between_attractions():
    rec = Recorder(httpx.Response(404, json={"error": {"code": 2010}}))
    with request_scope():
        assert ors(rec)._route((108.21, 16.03), (108.26, 16.12), "car") is None
    assert len(rec.requests) == 1


def test_binh_phuoc_disambiguation_uses_region_not_unscoped_locality():
    province = feature("Bin Phuoc", "Bin Phuoc", 106.942146, 11.755572, gid="region:85680749")
    province["properties"]["layer"] = "region"
    other = feature("Binh Phuoc", "Ho Chi Minh", 106.71908, 10.86911, gid="local:1")
    orphan = feature("Binh Phuoc", None, 106.77636, 10.66438, gid="local:2")
    orphan["properties"]["layer"] = "locality"
    catalog = ors(Recorder(geo(province, other, orphan)))
    with request_scope():
        with pytest.raises(LocationNeedsClarification) as caught:
            catalog.resolve(PlaceQueryV2(query="Bình Phước"),field="origin")
        assert caught.value.details["suggestions"][0]["province"] == "Bình Phước"
    with request_scope():
        chosen = catalog.resolve(PlaceQueryV2(query="Bình Phước",province="Bình Phước"),field="origin")
        assert chosen.coordinates == (106.942146, 11.755572)
