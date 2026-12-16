"""No external provider or account required for routing and catalog checks."""

import json
import re

import httpx
import pytest

from app.adapters.http import ProviderHttp
from app.adapters.ors import OrsCatalog
from app.adapters.trip_matrix import encode_line, load_pairs
from app.core.budget import request_scope
from app.core.timeline_v2 import parse_opening_hours
from app.core.vn_regional_pois import regional_highlights_for

A, B = (105.1, 10.1), (105.2, 10.2)


@pytest.mark.parametrize("bad", [None, "missing", "bad_shape", "quota"])
def test_directed_pairs_have_scoped_fallback_and_no_zero_substitution(bad):
    calls = []

    def handle(req):
        calls.append(req.url.path)
        if "matrix" in req.url.path:
            assert json.loads(req.content)["locations"] == [list(A), list(B)]
            if bad == "quota":
                return httpx.Response(403)
            return httpx.Response(
                200,
                json={
                    "durations": [[0, 91], [None if bad == "missing" else 198, 0]],
                    "distances": [] if bad == "bad_shape" else [[0, 1000], [2100, 0]],
                },
            )
        return httpx.Response(
            200, json={"routes": [{"summary": {"duration": 550, "distance": 3000}}]}
        )

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        catalog = OrsCatalog(ProviderHttp("openrouteservice", client))
        with request_scope() as budget:
            load_pairs(catalog.http, catalog.base_url, "driving-car", [A, B], "S-ORS-ROUTE")
            ab = catalog.point_route(A, B, "car")
            ba = catalog.point_route(B, A, "car")
            assert ab.duration_minutes.upper == (10 if bad in ("quota", "bad_shape") else 2)
            assert ba.duration_minutes.upper == (4 if bad is None else 10)
            assert catalog.point_route(A, B, "walk").duration_minutes.upper == 10
            assert len(calls) == budget.external_http_calls
        with request_scope():
            assert catalog.point_route(A, B, "car").duration_minutes.upper == 10


def test_geojson_lon_lat_encodes_canonical_polyline():
    assert (
        encode_line([[-120.2, 38.5], [-120.95, 40.7], [-126.453, 43.252]])
        == "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
    )


@pytest.mark.parametrize(("city", "count"), [("Cần Thơ", 24), ("Ninh Bình", 19), ("Đà Nẵng", 22)])
def test_extended_data_has_locked_ids_hours_and_public_sources(city, count):
    places = regional_highlights_for(city, city, extended=True)
    assert len(places) == len({p.poi_id for p in places})
    assert sum(not p.dining for p in places) == count
    assert sum(p.dining == "meal" for p in places) >= 5
    for p in places:
        assert 102 < p.coordinates[0] < 110 and 8 < p.coordinates[1] < 24
        assert p.source_ids and p.visit_minutes_range.lower > 0
        if p.opening_hours or p.dining:
            assert re.fullmatch(r"\d\d:\d\d-\d\d:\d\d", p.opening_hours)
            assert parse_opening_hours(p.opening_hours)


def test_sauna_cannot_become_a_tourist_attraction():
    feature = {
        "geometry": {"coordinates": list(A)},
        "properties": {
            "osm_tags": {"name": "Tô Châu"},
            "category_ids": {
                "1": {"category_name": "sauna", "category_group": "leisure_and_entertainment"}
            },
        },
    }
    assert OrsCatalog._to_poi(feature) is None
