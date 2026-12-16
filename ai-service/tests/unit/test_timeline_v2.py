"""Unit and domain invariant tests for the /api/v2 daily itinerary scheduler (Issue #10)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from app.agents.day_scheduler import (
    PlanningAgentV2,
    schedule_daily_itinerary,
    to_minutes,
)
from app.core.catalog_v2 import FixtureCatalog, RouteEstimate
from app.models.contracts_v2 import (
    MinuteRange,
    PlanRequestV2,
    ResolvedLocationsV2,
)

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "examples" / "v2"


def make_request(**overrides) -> PlanRequestV2:
    base = {
        "origin": {"query": "Hà Nội", "province": "Hà Nội"},
        "destination": {"query": "Ninh Bình", "province": "Ninh Bình"},
        "trip_type": "round_trip",
        "days": 2,
        "travelers": 2,
        "budget_vnd": 5_000_000,
        "interests": ["nature", "culture"],
        "transport": {
            "intercity": {"preference": "car", "label": None},
            "local": {"preference": "motorbike", "label": None},
        },
        "constraints": {
            "day_start": "08:00",
            "day_end": "18:00",
            "max_daily_travel_minutes": 360,
            "transfer_buffer_minutes": 15,
            "min_break_minutes_per_day": 60,
        },
        "cost_preferences": {"room_people": 2, "meals_per_person_per_day": 3},
        "price_assumptions": None,
        "start_date": None,
    }
    base.update(overrides)
    return PlanRequestV2.model_validate(base)


class LongIntercityCatalog(FixtureCatalog):
    """Fixture catalog override where intercity leg takes 315m + 15m buffer = 330m each way."""

    def intercity_route(self, from_id: str, to_id: str, mode: str) -> RouteEstimate | None:
        base = super().intercity_route(from_id, to_id, mode)
        if base is None:
            return None
        return RouteEstimate(
            distance_meters=250_000,
            duration_minutes=MinuteRange(lower=300, upper=315),
            source_ids=base.source_ids,
        )


# ---------------------------------------------------------------------------
# 1. Three Mandatory Scenarios from SPRINT_02_Duc_Huy.docx
# ---------------------------------------------------------------------------


def test_scenario_1_valid_2day_round_trip_hanoi_ninh_binh():
    """TC-01: Hà Nội -> Ninh Bình, 2 ngày khứ hồi, đủ chặng đi/về, không chồng lấn giờ."""
    catalog = FixtureCatalog()
    request = make_request()
    result = schedule_daily_itinerary(catalog, request, adaptive_trim=True)

    assert result.status == "complete"
    assert result.feasibility == "feasible"
    assert result.violations == []
    assert result.unknowns == []
    assert [d.day_number for d in result.days] == [1, 2]
    assert result.travel_minutes_upper == 620

    # Day 1 starts at Hà Nội (origin_anchor) and ends at Ninh Bình (stay_area_anchor)
    d1 = result.days[0]
    assert d1.stops[0].kind == "origin_anchor" and d1.stops[0].place_id == "FX-HN"
    assert d1.stops[1].kind == "destination_anchor" and d1.stops[1].place_id == "FX-NB"
    assert d1.stops[-1].kind == "stay_area_anchor" and d1.stops[-1].place_id == "FX-NB"
    assert d1.legs[0].scope == "intercity" and d1.legs[0].mode == "car"
    assert d1.legs[0].departure_time == "08:00" and d1.legs[0].arrival_time == "10:25"
    assert d1.stops[-1].arrival_time == "17:10"

    # Day 2 starts at Ninh Bình (stay_area_anchor) and returns to Hà Nội (origin_anchor)
    d2 = result.days[1]
    assert d2.stops[0].kind == "stay_area_anchor" and d2.stops[0].place_id == "FX-NB"
    assert d2.stops[-2].kind == "destination_anchor" and d2.stops[-2].place_id == "FX-NB"
    assert d2.stops[-1].kind == "origin_anchor" and d2.stops[-1].place_id == "FX-HN"
    assert d2.legs[-1].scope == "intercity" and d2.legs[-1].mode == "car"
    assert d2.legs[-1].departure_time == "14:45" and d2.legs[-1].arrival_time == "17:10"

    # Verify non-overlapping clock progression across all stops and legs
    for day in result.days:
        for leg, prev_stop, next_stop in zip(day.legs, day.stops, day.stops[1:]):
            assert leg.from_stop_id == prev_stop.stop_id
            assert leg.to_stop_id == next_stop.stop_id
            assert leg.departure_time == prev_stop.departure_time
            assert leg.arrival_time == next_stop.arrival_time
            step = leg.duration_minutes_range.upper + leg.buffer_minutes
            assert to_minutes(leg.arrival_time) == to_minutes(leg.departure_time) + step
            assert (
                to_minutes(next_stop.departure_time)
                == to_minutes(next_stop.arrival_time) + next_stop.visit_minutes
            )


def test_scenario_2_infeasible_600m_day_window_vs_660m_intercity_legs():
    """TC-02: Khung ngày 600 phút (08:00–18:00) nhưng riêng 2 chặng đi/về đã cần 660 phút.

    Bắt buộc:
    - Báo không đủ thời gian (feasibility = 'infeasible', DAY_WINDOW_EXCEEDED).
    - Không tự thêm ngày (giữ nguyên days = 1).
    - Không tự bỏ chặng về (vẫn kết thúc tại origin_anchor FX-HN).
    - Không ép thời gian tham quan POI về 0 phút.
    """
    catalog = LongIntercityCatalog()
    request = make_request(
        days=1,
        trip_type="round_trip",
        constraints={
            "day_start": "08:00",
            "day_end": "18:00",
            "max_daily_travel_minutes": 600,
            "transfer_buffer_minutes": 15,
            "min_break_minutes_per_day": 60,
        },
    )
    result = schedule_daily_itinerary(catalog, request, adaptive_trim=True)

    assert result.feasibility == "infeasible"
    # Strictly keeps 1 day; never silently expands to 2 days
    assert len(result.days) == 1
    day = result.days[0]

    # Strictly keeps outbound and return intercity legs; never drops return leg
    assert day.stops[0].kind == "origin_anchor" and day.stops[0].place_id == "FX-HN"
    assert day.stops[-1].kind == "origin_anchor" and day.stops[-1].place_id == "FX-HN"
    intercity_legs = [leg for leg in day.legs if leg.scope == "intercity"]
    assert len(intercity_legs) == 2
    assert sum(leg.duration_minutes_range.upper + leg.buffer_minutes for leg in intercity_legs) == (
        660
    )

    # Never shrinks POI visit_minutes to 0
    poi_stops = [s for s in day.stops if s.kind == "poi"]
    assert poi_stops and all(s.visit_minutes >= s.visit_minutes_range.lower >= 1 for s in poi_stops)

    codes = {v.code for v in result.violations}
    assert "DAY_WINDOW_EXCEEDED" in codes
    assert "DAILY_TRAVEL_CAP_EXCEEDED" in codes


def test_scenario_3_missing_route_duration_propagates_null_clocks_and_never_uses_zero():
    """TC-03: Một chặng chưa có thời gian di chuyển đáng tin cậy (coach Hà Nội -> Ninh Bình).

    Bắt buộc:
    - Giữ route_support = 'unavailable', duration_minutes_range = None (không gán 0 phút).
    - Không lấy thời gian ô tô thay vào lịch; chỉ ghi tham khảo ở E-ROAD-REF.
    - Các điểm phụ thuộc sau chặng thiếu giờ có arrival_time/departure_time = None.
    - Các điểm trước chặng thiếu giờ (như đầu Ngày 2 trước chặng về) vẫn giữ nguyên giờ hợp lệ.
    """
    catalog = FixtureCatalog()
    request = make_request(
        transport={
            "intercity": {"preference": "coach", "label": None},
            "local": {"preference": "motorbike", "label": None},
        }
    )
    result = schedule_daily_itinerary(catalog, request, adaptive_trim=True)

    assert result.status == "partial"
    assert result.feasibility == "unverified"
    assert result.transport.intercity.selected_mode == "coach"
    assert result.transport.intercity.route_support == "unavailable"
    assert result.travel_minutes_upper is None

    # Day 1: D1-L1 is intercity coach (unavailable) -> D1-S1 has 08:00, subsequent stops are None
    d1 = result.days[0]
    assert d1.stops[0].departure_time == "08:00"
    assert d1.legs[0].route_support == "unavailable"
    assert d1.legs[0].duration_minutes_range is None
    assert d1.legs[0].departure_time == "08:00"
    assert d1.legs[0].arrival_time is None
    assert all(s.arrival_time is None and s.departure_time is None for s in d1.stops[1:])

    # Day 2: Local stops before return intercity leg D2-L5 still have valid clocks!
    d2 = result.days[1]
    assert d2.stops[0].departure_time == "08:00"
    assert d2.stops[1].arrival_time == "08:55" and d2.stops[1].departure_time == "10:55"
    assert d2.stops[-2].arrival_time == "14:45"
    assert d2.legs[-1].route_support == "unavailable"
    assert d2.legs[-1].duration_minutes_range is None
    assert d2.legs[-1].departure_time == "14:45"
    assert d2.legs[-1].arrival_time is None
    assert d2.stops[-1].arrival_time is None and d2.stops[-1].departure_time is None

    assert "ROUTE_DURATION_MISSING" in {u.code for u in result.unknowns}
    assert "ROUTE_MODE_UNSUPPORTED" in {w.code for w in result.warnings}
    road_refs = [e for e in result.explanations if e.explanation_id == "E-ROAD-REF"]
    assert len(road_refs) == 1 and "không dùng làm thời gian của 'coach'" in road_refs[0].text


# ---------------------------------------------------------------------------
# 2. Adaptive POI Trimming, Reordering, and Trip Structural Invariants
# ---------------------------------------------------------------------------


def test_adaptive_trim_drops_excess_pois_to_fit_day_window_without_zeroing_dwell():
    """Khi lịch 1 ngày quá dày (3 POI cần 870p > 600p), tự động bớt POI để vừa khung 600p."""
    catalog = FixtureCatalog()
    request = make_request(
        days=1,
        trip_type="round_trip",
        constraints={
            "day_start": "08:00",
            "day_end": "18:00",
            "max_daily_travel_minutes": 450,
            "transfer_buffer_minutes": 15,
            "min_break_minutes_per_day": 60,
        },
    )

    # Without adaptive_trim: 3 POIs overflow both day_end (22:30) and travel cap (510m > 450m)
    untrimmed = schedule_daily_itinerary(catalog, request, adaptive_trim=False)
    assert untrimmed.feasibility == "infeasible"
    assert {"DAY_WINDOW_EXCEEDED", "DAILY_TRAVEL_CAP_EXCEEDED"} <= {
        v.code for v in untrimmed.violations
    }

    # With adaptive_trim=True: trims 2 trailing POIs, keeps 1 POI at full 90m dwell, ends at 17:10
    trimmed = schedule_daily_itinerary(catalog, request, adaptive_trim=True)
    assert trimmed.feasibility == "feasible"
    assert trimmed.violations == []
    assert len(trimmed.scheduled_pois) == 1
    assert trimmed.scheduled_pois[0].visit_minutes_range.lower == 90
    assert len(trimmed.dropped_poi_ids) == 2
    assert "POI_TRIMMED_FOR_TIME" in {w.code for w in trimmed.warnings}
    assert trimmed.days[0].stops[-1].arrival_time == "17:10"
    assert trimmed.travel_minutes_upper == 400


def test_one_way_and_same_place_anchor_rules():
    """Chuyến 1 chiều kết thúc ở destination_anchor; cùng địa danh không tạo chặng liên tỉnh."""
    catalog = FixtureCatalog()
    one_way_req = make_request(trip_type="one_way", days=2)
    one_way_res = schedule_daily_itinerary(catalog, one_way_req, adaptive_trim=True)
    assert one_way_res.days[-1].stops[-1].kind == "destination_anchor"
    assert one_way_res.days[-1].stops[-1].place_id == "FX-NB"
    intercity_legs = [
        leg for d in one_way_res.days for leg in d.legs if leg.scope == "intercity"
    ]
    assert len(intercity_legs) == 1 and intercity_legs[0].leg_id == "D1-L1"

    same_place_req = make_request(
        origin={"query": "Hải Châu", "province": "Đà Nẵng"},
        destination={"query": "Hải Châu", "province": "Đà Nẵng"},
        days=1,
        transport={
            "intercity": {"preference": "suggest", "label": None},
            "local": {"preference": "walk", "label": None},
        },
    )
    same_res = schedule_daily_itinerary(catalog, same_place_req, adaptive_trim=True)
    assert same_res.same_place is True
    assert same_res.transport.intercity.route_support == "not_applicable"
    assert all(leg.scope == "local" for leg in same_res.days[0].legs)


def test_multi_day_5_days_overnight_continuity_and_dates():
    """Chuyến 5 ngày giữ liên tục stay_area_anchor qua 4 đêm và gán đúng ngày lịch."""
    catalog = FixtureCatalog()
    request = make_request(days=5, start_date="2026-11-10")
    result = schedule_daily_itinerary(catalog, request, adaptive_trim=True)

    assert len(result.days) == 5
    assert [d.date for d in result.days] == [
        date(2026, 11, 10),
        date(2026, 11, 11),
        date(2026, 11, 12),
        date(2026, 11, 13),
        date(2026, 11, 14),
    ]
    # Ninh Bình has 4 fixture POIs, so Day 5 has no POI and triggers INSUFFICIENT_POI warning
    assert "INSUFFICIENT_POI" in {w.code for w in result.warnings}
    assert result.status == "partial"

    for idx in range(4):
        end_prev = result.days[idx].stops[-1]
        start_next = result.days[idx + 1].stops[0]
        assert end_prev.kind == "stay_area_anchor"
        assert start_next.kind == "stay_area_anchor"
        assert end_prev.place_id == start_next.place_id == "FX-NB"
        assert end_prev.stop_id != start_next.stop_id


# ---------------------------------------------------------------------------
# 3. Independent TimelineValidator Invariant Tests
# ---------------------------------------------------------------------------


def test_timeline_validator_catches_tampered_dwell_and_missing_return_anchor():
    """TimelineValidator phát hiện POI bị ép về 0 phút, đổi range đã khóa hoặc bỏ chặng về."""
    catalog = FixtureCatalog()
    agent = PlanningAgentV2(catalog, adaptive_trim=True)
    request = make_request()
    result = agent.plan_days(request)
    resolved = ResolvedLocationsV2(
        origin=result.origin,
        destination=result.destination,
        relation="cross_province",
    )

    # Clean schedule passes independent validator with 0 violations
    clean_check = agent.validator.validate(
        request, resolved, result.days, poi_registry=result.poi_registry
    )
    assert clean_check.feasibility == "feasible"
    assert clean_check.violations == []

    # Tamper 1: force POI visit_minutes to 0 and alter visit_minutes_range
    bad_days = [d.model_copy(deep=True) for d in result.days]
    poi_stop = next(s for s in bad_days[0].stops if s.kind == "poi")
    poi_stop.visit_minutes = 0
    poi_stop.visit_minutes_range = MinuteRange(lower=10, upper=20)
    # Tamper 2: replace final origin_anchor on round_trip with destination_anchor
    bad_days[-1].stops[-1].kind = "destination_anchor"
    bad_days[-1].stops[-1].place_id = "FX-NB"

    tampered_check = agent.validator.validate(
        request, resolved, bad_days, poi_registry=result.poi_registry
    )
    assert tampered_check.feasibility == "infeasible"
    violation_codes = {v.code for v in tampered_check.violations}
    assert "POI_VISIT_RANGE_CHANGED" in violation_codes
    assert "POI_VISIT_DURATION_OUT_OF_RANGE" in violation_codes
    assert "RETURN_ANCHOR_MISSING" in violation_codes

    report = agent.validator.to_validation_report(
        "CAND-TEST", tampered_check, interest_match=result.interest_match
    )
    assert report.candidate_id == "CAND-TEST"
    assert report.feasibility == "infeasible"


def test_timeline_examples_file_matches_scheduler_output():
    """Kiểm tra file ví dụ bàn giao timeline_examples_v2.json khớp hoàn toàn với DayScheduler."""
    examples_path = EXAMPLES_DIR / "timeline_examples_v2.json"
    assert examples_path.exists()
    payload = json.loads(examples_path.read_text(encoding="utf-8"))
    assert len(payload["scenarios"]) == 3

    # Verify Scenario 1 in JSON matches live scheduler output
    sc1 = payload["scenarios"][0]
    req1 = PlanRequestV2.model_validate(sc1["request"])
    res1 = schedule_daily_itinerary(FixtureCatalog(), req1, adaptive_trim=True)
    assert sc1["result"]["feasibility"] == res1.feasibility == "feasible"
    assert sc1["result"]["travel_minutes_upper"] == res1.travel_minutes_upper == 620
    assert len(sc1["result"]["days"]) == len(res1.days) == 2

    # Verify Scenario 2 in JSON matches LongIntercityCatalog output
    sc2 = payload["scenarios"][1]
    req2 = PlanRequestV2.model_validate(sc2["request"])
    res2 = schedule_daily_itinerary(LongIntercityCatalog(), req2, adaptive_trim=True)
    assert sc2["result"]["feasibility"] == res2.feasibility == "infeasible"
    assert {v["code"] for v in sc2["result"]["violations"]} == {
        v.code for v in res2.violations
    }

    # Verify Scenario 3 in JSON matches coach missing route output
    sc3 = payload["scenarios"][2]
    req3 = PlanRequestV2.model_validate(sc3["request"])
    res3 = schedule_daily_itinerary(FixtureCatalog(), req3, adaptive_trim=True)
    assert sc3["result"]["feasibility"] == res3.feasibility == "unverified"
    assert sc3["result"]["unknowns"][0]["code"] == "ROUTE_DURATION_MISSING"


def test_heuristic_scheduler_waits_for_poi_opening_hours():
    """Heuristic DayScheduler must wait until opening_hours start rather than arriving early."""
    from app.core.catalog_v2 import CatalogPoi
    from app.core.timeline_v2 import DayScheduler
    from app.models.contracts_v2 import MinuteRange

    base = FixtureCatalog()
    poi_with_hours = CatalogPoi(
        poi_id="FX-OPEN-1",
        name="Bảo tàng Mở Cửa 09:30",
        coordinates=(105.97, 20.25),
        categories=("culture",),
        visit_minutes_range=MinuteRange(lower=60, upper=60),
        source_ids=("S-FX-POI",),
        opening_hours="09:30-17:00",
    )
    req = PlanRequestV2(
        origin={"query": "Ninh Bình", "province": "Ninh Bình"},
        destination={"query": "Ninh Bình", "province": "Ninh Bình"},
        trip_type="round_trip",
        days=1,
        travelers=2,
        budget_vnd=2_000_000,
        interests=["culture"],
        transport={
            "intercity": {"preference": "car"},
            "local": {"preference": "car"},
        },
        constraints={"day_start": "08:00", "day_end": "18:00", "max_daily_travel_minutes": 180},
    )
    res = DayScheduler(base, adaptive_trim=True).schedule(req, candidate_pois=[poi_with_hours])
    poi_stop = next(s for s in res.days[0].stops if s.kind == "poi")
    assert poi_stop.arrival_time == "09:30"
    assert poi_stop.departure_time == "10:30"
    assert res.feasibility == "feasible"
    assert not any(v.code == "POI_OUTSIDE_OPENING_HOURS" for v in res.violations)
