"""Unit & mocked-live integration tests for VN transport hubs, POI quality & schedule clarity."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from app.adapters.http import ProviderHttp
from app.adapters.ors import OrsCatalog
from app.agents.coordinator_v2 import CoordinatorPlanServiceV2
from app.core.live_reference_costs import LiveReferenceCostCatalog
from app.core.timeline_v2 import DayScheduler
from app.core.vn_transport_hubs import (
    SOURCE_VN_HUB_REF,
    resolve_hub,
    vi_mode_label,
    vi_place_display_name,
)
from app.models.contracts_v2 import PlanRequestV2

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "v2"
KEY = "test-key-not-a-secret"


def test_vi_place_display_name_converts_unaccented_but_keeps_vietnamese():
    assert vi_place_display_name("Hanoi") == "Hà Nội"
    assert vi_place_display_name("Ho Chi Minh City") == "TP. Hồ Chí Minh"
    assert vi_place_display_name("Da Nang") == "Đà Nẵng"
    assert vi_place_display_name("Quang Ngai") == "Quảng Ngãi"
    assert vi_place_display_name("Hà Nội") == "Hà Nội"
    assert vi_place_display_name("Chợ Bến Thành") == "Chợ Bến Thành"


def test_resolve_hub_is_direction_aware_and_honest_for_indirect_towns():
    south_coach = resolve_hub("Hà Nội", "Hà Nội", "coach", partner_coords=(105.97, 20.25))
    assert "Giáp Bát" in south_coach.hub_name
    north_coach = resolve_hub("Hà Nội", "Hà Nội", "coach", partner_coords=(103.84, 22.34))
    assert "Mỹ Đình" in north_coach.hub_name

    mekong_coach = resolve_hub("TP. Hồ Chí Minh", "TP. Hồ Chí Minh", "coach", partner_coords=(105.78, 10.03))
    assert "Miền Tây" in mekong_coach.hub_name
    east_coach = resolve_hub("TP. Hồ Chí Minh", "TP. Hồ Chí Minh", "coach", partner_coords=(108.45, 11.94))
    assert "Miền Đông" in east_coach.hub_name

    hoian_flight = resolve_hub("Hội An", "Quảng Nam", "flight")
    assert "Đà Nẵng" in hoian_flight.hub_name and "(DAD)" in hoian_flight.hub_name
    assert hoian_flight.direct_service is False
    assert hoian_flight.hub_note is not None

    ninhbinh_train = resolve_hub("Ninh Bình", "Ninh Bình", "train")
    assert "Ga Ninh Bình" in ninhbinh_train.hub_name
    assert vi_mode_label("coach") == "Xe khách"


class _RealisticLiveOrsFake:
    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/pelias/v1/search":
            text = request.url.params["text"]
            if "Ninh" in text:
                return httpx.Response(
                    200,
                    json={
                        "features": [
                            {
                                "geometry": {"type": "Point", "coordinates": [105.97, 20.25]},
                                "properties": {
                                    "gid": "wof:locality:nb",
                                    "name": "Ninh Binh",
                                    "region": "Ninh Binh",
                                    "layer": "locality",
                                    "country_a": "VNM",
                                },
                            }
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "features": [
                        {
                            "geometry": {"type": "Point", "coordinates": [105.83, 21.03]},
                            "properties": {
                                "gid": "wof:locality:hn",
                                "name": "Hanoi",
                                "region": "Hanoi",
                                "layer": "locality",
                                "country_a": "VNM",
                            },
                        }
                    ]
                },
            )
        if path == "/openpoiservice/v0/pois":
            return httpx.Response(
                200,
                json={
                    "features": [
                        {
                            "geometry": {"type": "Point", "coordinates": [105.975, 20.255]},
                            "properties": {
                                "osm_id": 101,
                                "osm_type": 1,
                                "osm_tags": {"name": "Bruecke"},
                                "category_ids": {"1": {"category_name": "attraction", "category_group": "tourism"}},
                            },
                        },
                        {
                            "geometry": {"type": "Point", "coordinates": [105.976, 20.256]},
                            "properties": {
                                "osm_id": 102,
                                "osm_type": 1,
                                "osm_tags": {"name": "Khách sạn Hoa Lư"},
                                "category_ids": {"1": {"category_name": "hotel", "category_group": "tourism"}},
                            },
                        },
                        {
                            "geometry": {"type": "Point", "coordinates": [105.971, 20.258]},
                            "properties": {
                                "osm_id": 103,
                                "osm_type": 1,
                                "osm_tags": {"name": "Núi Kỳ Lân", "opening_hours": "07:00-18:00"},
                                "category_ids": {"1": {"category_name": "peak", "category_group": "natural"}},
                            },
                        },
                        {
                            "geometry": {"type": "Point", "coordinates": [105.968, 20.254]},
                            "properties": {
                                "osm_id": 104,
                                "osm_type": 1,
                                "osm_tags": {"name": "Chùa Bái Đính", "opening_hours": "07:30-18:00"},
                                "category_ids": {"1": {"category_name": "temple", "category_group": "historic"}},
                            },
                        },
                        {
                            "geometry": {"type": "Point", "coordinates": [105.972, 20.252]},
                            "properties": {
                                "osm_id": 105,
                                "osm_type": 1,
                                "osm_tags": {"name": "Bảo tàng Ninh Bình", "opening_hours": "08:00-17:00"},
                                "category_ids": {"1": {"category_name": "museum", "category_group": "arts_and_culture"}},
                            },
                        },
                        {
                            "geometry": {"type": "Point", "coordinates": [105.979, 20.251]},
                            "properties": {
                                "osm_id": 106,
                                "osm_type": 1,
                                "osm_tags": {"name": "Quảng trường Đinh Tiên Hoàng"},
                                "category_ids": {"1": {"category_name": "park", "category_group": "leisure_and_entertainment"}},
                            },
                        },
                    ]
                },
            )
        if path.startswith("/openrouteservice/v2/directions/"):
            coords = json.loads(request.content)["coordinates"]
            dist_deg = abs(coords[0][0] - coords[1][0]) + abs(coords[0][1] - coords[1][1])
            if dist_deg > 0.3:
                return httpx.Response(200, json={"routes": [{"summary": {"distance": 94000, "duration": 5400}}]})
            return httpx.Response(200, json={"routes": [{"summary": {"distance": 1800, "duration": 420}}]})
        return httpx.Response(404)


def _live_service() -> CoordinatorPlanServiceV2:
    client = httpx.Client(
        transport=httpx.MockTransport(_RealisticLiveOrsFake()),
        headers={"Authorization": KEY},
    )
    catalog = OrsCatalog(ProviderHttp("openrouteservice", client), base_url="https://ors.test")
    return CoordinatorPlanServiceV2(
        catalog,
        cost_catalog=LiveReferenceCostCatalog(),
        eval_mode="H",
    )


def _base_req(**overrides) -> PlanRequestV2:
    raw = json.loads((EXAMPLES / "plan_request.json").read_text(encoding="utf-8"))
    raw.update(overrides)
    return PlanRequestV2.model_validate(raw)


def test_ors_filters_foreign_stubs_clubs_canteens_and_hotels_from_live_pois():
    client = httpx.Client(
        transport=httpx.MockTransport(_RealisticLiveOrsFake()),
        headers={"Authorization": KEY},
    )
    catalog = OrsCatalog(
        ProviderHttp("openrouteservice", client),
        base_url="https://ors.test",
        enable_regional_highlights=True,
    )
    from app.core.budget import request_scope

    with request_scope():
        place = catalog.resolve(_base_req().destination, field="destination")
        assert vi_place_display_name(place.name) == "Ninh Bình"
        pois = catalog.list_pois(place.place_id)
    poi_names = [p.name for p in pois]
    assert "Bruecke" not in poi_names
    assert "Khách sạn Hoa Lư" not in poi_names
    assert {"Núi Kỳ Lân", "Chùa Bái Đính", "Bảo tàng Ninh Bình"} <= set(poi_names)
    assert "Khu du lịch sinh thái Tràng An" in poi_names


def test_motorbike_guide_avoids_airline_jargon_and_can_tho_note_has_no_double_parens():
    from app.core.vn_transport_hubs import estimate_reference_transit_guide
    from app.models.contracts_v2 import ModeSelection, ResolvedPlaceV2, TransportSelection

    dn = ResolvedPlaceV2(
        place_id="ORS:dn", name="Da Nang", province="Da Nang", coordinates=(108.22, 16.07), source_ids=["S-ORS-GEO"]
    )
    ha = ResolvedPlaceV2(
        place_id="ORS:ha", name="Hoi An", province="Quang Nam", coordinates=(108.33, 15.88), source_ids=["S-ORS-GEO"]
    )
    moto_guide = estimate_reference_transit_guide(
        origin=dn,
        destination=ha,
        same_place=False,
        transport=TransportSelection(
            intercity=ModeSelection(
                requested_mode="motorbike", selected_mode="motorbike", route_support="unavailable", reason="r"
            ),
            local=ModeSelection(
                requested_mode="walk", selected_mode="walk", route_support="supported", reason="r"
            ),
        ),
        intercity_label=None,
        local_label=None,
        day_start="08:30",
        outbound_dep="08:30",
        outbound_arr=None,
        outbound_distance_m=None,
        return_dep=None,
        return_arr=None,
        road_reference=None,
        trip_type="one_way",
    )
    assert "lịch vé trực tuyến" not in moto_guide
    assert "điểm trung chuyển" not in moto_guide
    assert "Xe máy" in moto_guide

    hcm = ResolvedPlaceV2(
        place_id="ORS:hcm", name="Ho Chi Minh City", province="Ho Chi Minh", coordinates=(106.69, 10.78), source_ids=["S-ORS-GEO"]
    )
    ct = ResolvedPlaceV2(
        place_id="ORS:ct", name="Can Tho", province="Can Tho", coordinates=(105.78, 10.03), source_ids=["S-ORS-GEO"]
    )
    coach_guide = estimate_reference_transit_guide(
        origin=hcm,
        destination=ct,
        same_place=False,
        transport=TransportSelection(
            intercity=ModeSelection(
                requested_mode="coach", selected_mode="coach", route_support="unavailable", reason="r"
            ),
            local=ModeSelection(
                requested_mode="car", selected_mode="car", route_support="supported", reason="r"
            ),
        ),
        intercity_label=None,
        local_label=None,
        day_start="08:00",
        outbound_dep="08:00",
        outbound_arr=None,
        outbound_distance_m=None,
        return_dep=None,
        return_arr=None,
        road_reference=None,
        trip_type="round_trip",
    )
    assert "))" not in coach_guide
    assert "Bến xe Miền Tây" in coach_guide


def test_live_car_itinerary_produces_vietnamese_anchors_realistic_dwell_and_hub_guide():
    service = _live_service()
    req = _base_req(
        transport={
            "intercity": {"preference": "car", "label": None},
            "local": {"preference": "car", "label": None},
        }
    )
    plan = service.plan(req, request_id="test-live-car")
    assert plan.status == "complete"
    assert plan.feasibility == "feasible"
    assert "Trung tâm Hà Nội" in plan.days[0].stops[0].name
    assert "lưu trú trung tâm Ninh Bình" in plan.days[0].stops[-1].name

    poi_visits = [s.visit_minutes for d in plan.days for s in d.stops if s.kind == "poi"]
    assert poi_visits and all(v >= 75 for v in poi_visits)

    for d in plan.days:
        for s in d.stops:
            if s.kind == "break" and s.arrival_time is not None and s.arrival_time < "10:45":
                assert not s.name.startswith("Nghỉ trưa")

    exp_by_id = {e.explanation_id: e for e in plan.explanations}
    assert "E-TRANSPORT-HUB" in exp_by_id
    assert "Ô tô" in exp_by_id["E-TRANSPORT-HUB"].text
    assert any(s.id == SOURCE_VN_HUB_REF and s.provenance_mode == "catalog" for s in plan.sources)


def test_live_coach_keeps_honest_unverified_legs_and_provides_concrete_stations():
    service = _live_service()
    req = _base_req(
        transport={
            "intercity": {"preference": "coach", "label": None},
            "local": {"preference": "car", "label": None},
        }
    )
    plan = service.plan(req, request_id="test-live-coach")
    assert plan.transport.intercity.selected_mode == "coach"
    assert plan.transport.intercity.route_support == "unavailable"
    assert plan.feasibility == "unverified"
    assert "ROUTE_DURATION_MISSING" in {u.code for u in plan.validation.unknowns}
    assert plan.days[0].stops[1].arrival_time is None

    outbound = plan.days[0].stops[0]
    dest_entry = plan.days[0].stops[1]
    assert "Bến xe Giáp Bát" in outbound.name
    assert "Bến xe Ninh Bình" in dest_entry.name

    exp_by_id = {e.explanation_id: e for e in plan.explanations}
    assert "E-TRANSPORT-HUB" in exp_by_id
    assert "E-TIMING-GUIDE" in exp_by_id
    assert "Khung giờ dự kiến tham khảo Ngày 1" in exp_by_id["E-TIMING-GUIDE"].text
    assert "Xe khách" in exp_by_id["E-TRANSPORT-HUB"].text
    assert "Bến xe Giáp Bát" in exp_by_id["E-TRANSPORT-HUB"].text
    assert "Bến xe Ninh Bình" in exp_by_id["E-TRANSPORT-HUB"].text
    assert "thời gian di chuyển ước tính" in exp_by_id["E-TRANSPORT-HUB"].text
    assert any(a.assumption_id == "A-HUB-REF" for a in plan.assumptions)
    assert any(s.id == SOURCE_VN_HUB_REF and s.provenance_mode == "catalog" for s in plan.sources)
    assert DayScheduler is not None


def test_live_day_allocation_keeps_early_morning_pois_out_of_cross_province_day1():
    from app.core.catalog_v2 import CatalogPoi
    from app.models.contracts_v2 import MinuteRange

    client = httpx.Client(
        transport=httpx.MockTransport(_RealisticLiveOrsFake()),
        headers={"Authorization": KEY},
    )
    catalog = OrsCatalog(ProviderHttp("openrouteservice", client), base_url="https://ors.test")
    service = CoordinatorPlanServiceV2(catalog, cost_catalog=LiveReferenceCostCatalog(), eval_mode="H")
    # Monkey-patch list_pois on catalog instance to include an early-morning 05:30-11:00 sight
    orig_list = catalog.list_pois

    def patched_list(place_id: str):
        base = orig_list(place_id)
        early = CatalogPoi(
            poi_id="VN-GUIDE:floating-market",
            name="Chợ nổi Cái Răng",
            coordinates=(105.7445, 10.0020),
            categories=("culture", "food"),
            visit_minutes_range=MinuteRange(lower=30, upper=120),
            source_ids=("S-ORS-POI",),
            opening_hours="05:30-11:00",
        )
        return [early, *base]

    catalog.list_pois = patched_list  # type: ignore[method-assign]
    req = _base_req(
        interests=["culture", "food"],
        transport={
            "intercity": {"preference": "coach", "label": None},
            "local": {"preference": "car", "label": None},
        },
    )
    plan = service.plan(req, request_id="test-early-morning")
    day1_names = [s.name for s in plan.days[0].stops if s.kind == "poi"]
    day2_names = [s.name for s in plan.days[1].stops if s.kind == "poi"]
    assert "Chợ nổi Cái Răng" not in day1_names
    assert "Chợ nổi Cái Răng" in day2_names
    assert len(day1_names) <= 2


def test_hub_coordinates_practical_tips_and_category_dwell_tuning():
    from app.core.catalog_v2 import CatalogPoi
    from app.core.vn_transport_hubs import build_practical_trip_tips
    from app.models.contracts_v2 import MinuteRange

    ct_hub = resolve_hub("Cần Thơ", "Cần Thơ", "coach")
    assert ct_hub.hub_coordinates is not None
    assert ct_hub.hub_coordinates == (105.7586, 10.0059)

    bridge = CatalogPoi(
        poi_id="P1",
        name="Cầu Rồng",
        coordinates=(108.22, 16.06),
        categories=("culture",),
        visit_minutes_range=MinuteRange(lower=30, upper=120),
        source_ids=("S-ORS-POI",),
    )
    trangan = CatalogPoi(
        poi_id="P2",
        name="Khu du lịch sinh thái Tràng An",
        coordinates=(105.9195, 20.2515),
        categories=("nature", "culture"),
        visit_minutes_range=MinuteRange(lower=30, upper=120),
        source_ids=("S-VN-GUIDE-POI",),
    )
    from app.core.timeline_v2 import _ScheduleContext

    assert _ScheduleContext._live_target_dwell(bridge, 2) == 45
    assert _ScheduleContext._live_target_dwell(trangan, 2) == 105

    tips = build_practical_trip_tips(
        destination_name="Hội An",
        intercity_mode="motorbike",
        local_mode="walk",
        scheduled_poi_names=["Khu Phố cổ Hội An"],
        day1_end_clock=None,
    )
    assert tips is not None and "gửi xe" in tips


def test_ors_resolve_auto_picks_major_vn_city_and_filters_campus_or_unaccented_pois():
    from app.core.budget import request_scope
    from app.core.errors import LocationNeedsClarification
    from app.models.contracts_v2 import PlaceQueryV2

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/pelias/v1/search":
            q = request.url.params["text"]
            if "Hội An" in q:
                return httpx.Response(
                    200,
                    json={
                        "type": "FeatureCollection",
                        "features": [
                            {
                                "type": "Feature",
                                "geometry": {"type": "Point", "coordinates": [108.335, 15.879]},
                                "properties": {"gid": "wof:1", "name": "Hoi An", "region": "Quang Nam", "country_a": "VNM"},
                            },
                            {
                                "type": "Feature",
                                "geometry": {"type": "Point", "coordinates": [105.6, 18.3]},
                                "properties": {"gid": "wof:2", "name": "Hoi An", "region": "Ha Tinh", "country_a": "VNM"},
                            },
                        ],
                    },
                )
            if "Cần Thơ" in q:
                return httpx.Response(
                    200,
                    json={
                        "type": "FeatureCollection",
                        "features": [
                            {
                                "type": "Feature",
                                "geometry": {"type": "Point", "coordinates": [105.78, 10.03]},
                                "properties": {"gid": "wof:ct", "name": "Can Tho", "region": "Can Tho", "country_a": "VNM"},
                            }
                        ],
                    },
                )
            return httpx.Response(
                200,
                json={
                    "type": "FeatureCollection",
                    "features": [
                        {
                            "type": "Feature",
                            "geometry": {"type": "Point", "coordinates": [107.3, 11.2]},
                            "properties": {"gid": "wof:tp1", "name": "Tân Phú", "region": "Đồng Nai", "country_a": "VNM"},
                        },
                        {
                            "type": "Feature",
                            "geometry": {"type": "Point", "coordinates": [106.6, 10.8]},
                            "properties": {"gid": "wof:tp2", "name": "Tân Phú", "region": "Thành phố Hồ Chí Minh", "country_a": "VNM"},
                        },
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                "type": "FeatureCollection",
                "features": [
                    {
                        "geometry": {"type": "Point", "coordinates": [105.77, 10.03]},
                        "properties": {
                            "osm_id": 201,
                            "osm_type": 1,
                            "osm_tags": {"name": "Khuôn viên Nông Nghiệp"},
                            "category_ids": {"1": {"category_name": "park", "category_group": "leisure_and_entertainment"}},
                        },
                    },
                    {
                        "geometry": {"type": "Point", "coordinates": [105.771, 10.031]},
                        "properties": {
                            "osm_id": 202,
                            "osm_type": 1,
                            "osm_tags": {"name": "Vườn Bàng"},
                            "category_ids": {"1": {"category_name": "park", "category_group": "leisure_and_entertainment"}},
                        },
                    },
                    {
                        "geometry": {"type": "Point", "coordinates": [105.781, 10.032]},
                        "properties": {
                            "osm_id": 203,
                            "osm_type": 1,
                            "osm_tags": {"name": "Chua Ong Unaccented"},
                            "category_ids": {"1": {"category_name": "temple", "category_group": "historic"}},
                        },
                    },
                ],
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler), headers={"Authorization": KEY})
    catalog = OrsCatalog(
        ProviderHttp("openrouteservice", client),
        base_url="https://ors.test",
        enable_regional_highlights=True,
    )
    with request_scope():
        ha = catalog.resolve(PlaceQueryV2(query="Hội An"), field="destination")
        assert ha.province == "Quang Nam"
        ct = catalog.resolve(PlaceQueryV2(query="Cần Thơ"), field="destination")
        pois = catalog.list_pois(ct.place_id)
        try:
            catalog.resolve(PlaceQueryV2(query="Tân Phú"), field="origin")
            raise AssertionError("Expected LocationNeedsClarification for ambiguous commune")
        except LocationNeedsClarification as exc:
            assert exc.status_code == 422

    poi_names = [p.name for p in pois]
    assert "Khuôn viên Nông Nghiệp" not in poi_names
    assert "Vườn Bàng" not in poi_names
    assert "Chua Ong Unaccented" not in poi_names
    assert poi_names[:4] == [
        "Bến Ninh Kiều",
        "Bến tàu đi Chợ nổi Cái Răng",
        "Nhà cổ Bình Thủy",
        "Thiền viện Trúc Lâm Phương Nam",
    ]


def test_live_midday_beach_is_shifted_to_cool_afternoon_without_violations():
    def dn_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/pelias/v1/search":
            text = request.url.params["text"]
            if "Hà Nội" in text:
                feat = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [105.83, 21.03]}, "properties": {"gid": "wof:hn", "name": "Hanoi", "region": "Ha Noi", "country_a": "VNM"}}
            else:
                feat = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [108.22, 16.07]}, "properties": {"gid": "wof:dn", "name": "Da Nang", "region": "Da Nang", "country_a": "VNM"}}
            return httpx.Response(200, json={"type": "FeatureCollection", "features": [feat]})
        if path == "/openpoiservice/v0/pois":
            return httpx.Response(200, json={"type": "FeatureCollection", "features": []})
        if path.startswith("/openrouteservice/v2/directions/"):
            return httpx.Response(200, json={"routes": [{"summary": {"distance": 3500, "duration": 360}}]})
        return httpx.Response(404)

    client = httpx.Client(transport=httpx.MockTransport(dn_handler), headers={"Authorization": KEY})
    catalog = OrsCatalog(
        ProviderHttp("openrouteservice", client),
        base_url="https://ors.test",
        enable_regional_highlights=True,
    )
    service = CoordinatorPlanServiceV2(catalog, cost_catalog=LiveReferenceCostCatalog(), eval_mode="H")
    req = _base_req(
        destination={"query": "Đà Nẵng", "province": "Đà Nẵng"},
        days=3,
        travelers=2,
        budget_vnd=15000000,
        interests=["nature", "culture", "food"],
        transport={"intercity": {"preference": "flight", "label": None}, "local": {"preference": "car", "label": None}},
    )
    plan = service.plan(req, request_id="test-dn-beach-afternoon")
    assert not plan.validation.violations
    beach_stops = [
        (d.day_number, s)
        for d in plan.days
        for s in d.stops
        if s.kind == "poi" and "Bãi biển Mỹ Khê" in s.name
    ]
    assert beach_stops, "Expected Bãi biển Mỹ Khê in Đà Nẵng 3-day itinerary"
    day_num, beach = beach_stops[0]
    assert day_num >= 2
    assert beach.arrival_time is not None and beach.arrival_time >= "15:00"
    assert plan.days[day_num - 1].stops[-1].arrival_time <= "18:00"
