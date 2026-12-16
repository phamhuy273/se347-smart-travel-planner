"""Unit and integration tests for BudgetCalculator and FixtureCostCatalog (Issue #12).

Verifies group cost obligations, quantity basis formulas, Decimal ceiling rounding,
missing price preservation (unavailable != 0), conservative upper-bound budget policy,
and the three required verification scenarios from SPRINT_02_Khanh_Hung.docx.
"""

from decimal import Decimal

from app.agents.draft_plan_v2 import DraftPlanService
from app.core.budget_v2 import (
    SOURCE_PRICE,
    BudgetCalculator,
    FixtureCostCatalog,
)
from app.core.catalog_v2 import FixtureCatalog
from app.models.contracts_v2 import (
    CostPreferences,
    IntercityPreference,
    LocalPreference,
    MoneyRange,
    PlaceQueryV2,
    PlanRequestV2,
    PriceAssumptions,
    TransportInputV2,
    TripConstraintsV2,
    UserPrice,
)


def sample_request(
    *,
    origin: str = "Hà Nội",
    origin_province: str = "Hà Nội",
    destination: str = "Ninh Bình",
    destination_province: str = "Ninh Bình",
    days: int = 2,
    travelers: int = 2,
    budget_vnd: int = 3_000_000,
    trip_type: str = "round_trip",
    intercity_mode: str = "car",
    local_mode: str = "motorbike",
    room_people: int = 2,
    meals_per_day: int = 3,
    price_assumptions: PriceAssumptions | None = None,
) -> PlanRequestV2:
    return PlanRequestV2(
        origin=PlaceQueryV2(query=origin, province=origin_province),
        destination=PlaceQueryV2(query=destination, province=destination_province),
        trip_type=trip_type,  # type: ignore[arg-type]
        days=days,
        travelers=travelers,
        budget_vnd=budget_vnd,
        interests=["culture", "nature"],
        transport=TransportInputV2(
            intercity=IntercityPreference(preference=intercity_mode),  # type: ignore[arg-type]
            local=LocalPreference(preference=local_mode),  # type: ignore[arg-type]
        ),
        constraints=TripConstraintsV2(),
        cost_preferences=CostPreferences(
            room_people=room_people,
            meals_per_person_per_day=meals_per_day,
        ),
        price_assumptions=price_assumptions,
    )


# ---------- Required Scenarios from SPRINT_02_Khanh_Hung.docx ----------


def test_case_1_2d2p_ninh_binh_within_budget_2460k():
    """Tình huống 1: 2 người đi 2 ngày Hà Nội - Ninh Bình, ngân sách 3 triệu.

    Đi/về 600.000 (2 x 300.000), nghỉ 500.000 (1 đêm x 500.000),
    ăn 12 x 80.000 = 960.000, tham quan 4 x 100.000 = 400.000 đồng.
    Tổng mẫu = 2.460.000 đồng; ngân sách 3.000.000 đồng là đủ.
    """
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog()
    service = DraftPlanService(catalog, cost_catalog=cost_catalog, max_pois_per_day=1)

    req = sample_request(budget_vnd=3_000_000)
    plan = service.plan(req, request_id="req-test-tc01")
    budget = plan.budget

    # Quantity basis
    assert budget.quantity_basis.room_count == 1  # ceil(2 / 2)
    assert budget.quantity_basis.nights == 1  # 2 - 1
    assert budget.quantity_basis.person_meals == 12  # 2 * 2 * 3

    # Status & totals
    assert budget.manifest_complete is True
    assert budget.missing_cost_ids == []
    assert budget.known_subtotal_range_vnd == MoneyRange(lower=2_460_000, upper=2_460_000)
    assert budget.total_range_vnd == MoneyRange(lower=2_460_000, upper=2_460_000)
    assert budget.within_budget is True
    budget_violations = [v for v in plan.validation.violations if v.code == "BUDGET_EXCEEDED"]
    assert len(budget_violations) == 0

    # Itemized verification
    by_id = {item.cost_id: item for item in budget.items}
    assert by_id["C-OUT"].amount_range_vnd == MoneyRange(lower=300_000, upper=300_000)
    assert by_id["C-RETURN"].amount_range_vnd == MoneyRange(lower=300_000, upper=300_000)
    assert by_id["C-LOCAL"].amount_range_vnd == MoneyRange(lower=0, upper=0)
    assert by_id["C-STAY"].amount_range_vnd == MoneyRange(lower=500_000, upper=500_000)
    assert by_id["C-FOOD"].amount_range_vnd == MoneyRange(lower=960_000, upper=960_000)
    assert by_id["C-ACTIVITY"].amount_range_vnd == MoneyRange(lower=400_000, upper=400_000)
    assert by_id["C-OTHER"].evidence_level == "not_applicable"
    assert by_id["C-OTHER"].amount_range_vnd == MoneyRange(lower=0, upper=0)

    # Attribution
    source_ids = {s.id for s in plan.sources}
    assert SOURCE_PRICE in source_ids


def test_case_2_2d2p_over_budget_1m_keeps_all_required_items():
    """Tình huống 2: Giữ các khoản trên nhưng giảm ngân sách xuống 1 triệu đồng.

    Báo vượt ngân sách; không bỏ khoản ăn hoặc nghỉ chỉ để làm tổng nhỏ hơn.
    """
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog()
    service = DraftPlanService(catalog, cost_catalog=cost_catalog, max_pois_per_day=1)

    req = sample_request(budget_vnd=1_000_000)
    plan = service.plan(req, request_id="req-test-tc02")
    budget = plan.budget

    # Still completes manifest and accurately computes total
    assert budget.manifest_complete is True
    assert budget.total_range_vnd == MoneyRange(lower=2_460_000, upper=2_460_000)
    assert budget.within_budget is False

    # Invariants: no item is dropped
    by_id = {item.cost_id: item for item in budget.items}
    assert by_id["C-STAY"].amount_range_vnd == MoneyRange(lower=500_000, upper=500_000)
    assert by_id["C-FOOD"].amount_range_vnd == MoneyRange(lower=960_000, upper=960_000)

    # Validation report reflects budget violation
    assert plan.feasibility == "infeasible"
    violations = [v for v in plan.validation.violations if v.code == "BUDGET_EXCEEDED"]
    assert len(violations) == 1
    assert violations[0].limit["budget_vnd"] == 1_000_000
    assert violations[0].observed["total_upper_vnd"] == 2_460_000


def test_case_3_2d2p_missing_stay_price_subtotal_1960k_total_null():
    """Tình huống 3: Bỏ thông tin giá nghỉ trong ví dụ đầu tiên.

    Phần đã biết bằng 1.960.000 đồng; tổng chuyến chưa xác định,
    chưa kết luận đủ ngân sách và không ghi giá nghỉ bằng 0.
    """
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog().without_category("stay")
    service = DraftPlanService(catalog, cost_catalog=cost_catalog, max_pois_per_day=1)

    req = sample_request(budget_vnd=3_000_000)
    plan = service.plan(req, request_id="req-test-tc03")
    budget = plan.budget

    # Stay price missing
    by_id = {item.cost_id: item for item in budget.items}
    stay = by_id["C-STAY"]
    assert stay.evidence_level == "unavailable"
    assert stay.amount_range_vnd is None
    assert stay.quantity == 1.0  # quantity is known (1 room x 1 night)

    # Totals & completeness
    assert budget.manifest_complete is False
    assert "C-STAY" in budget.missing_cost_ids
    assert budget.known_subtotal_range_vnd == MoneyRange(lower=1_960_000, upper=1_960_000)
    assert budget.total_range_vnd is None
    assert budget.within_budget is None

    # Warning is surfaced
    warn_codes = {w.code for w in plan.warnings}
    assert "PRICE_DATA_UNAVAILABLE" in warn_codes


# ---------- Additional Edge Cases & Invariants ----------


def test_missing_price_with_subtotal_lower_already_exceeding_budget():
    """Khi thiếu giá một khoản nhưng subtotal lower đã vượt ngân sách:

    within_budget phải lập tức là False (vi phạm chắc chắn), dù total_range_vnd vẫn là None.
    """
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog().without_category("stay")
    service = DraftPlanService(catalog, cost_catalog=cost_catalog)

    # Subtotal lower is 1.960.000 VND; budget is 1.500.000 VND
    req = sample_request(budget_vnd=1_500_000)
    plan = service.plan(req, request_id="req-test-over-subtotal")
    budget = plan.budget

    assert budget.manifest_complete is False
    assert budget.total_range_vnd is None
    assert budget.within_budget is False
    assert plan.feasibility == "infeasible"
    assert any(v.code == "BUDGET_EXCEEDED" for v in plan.validation.violations)


def test_conservative_upper_bound_policy_on_price_range():
    """Chính sách ngân sách bảo thủ:

    Khi lower <= budget < upper, within_budget phải là False theo cận trên.
    """
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog()
    service = DraftPlanService(catalog, cost_catalog=cost_catalog, max_pois_per_day=1)

    # Provide custom food price range: 80k - 120k / person / meal
    prices = PriceAssumptions(
        food_per_person_meal_vnd=UserPrice(
            range_vnd=MoneyRange(lower=80_000, upper=120_000),
            assumption="Bữa ăn ước tính 80k đến 120k",
        )
    )
    # Total lower: 600k + 500k + (12 * 80k) + 400k = 2.460.000
    # Total upper: 600k + 500k + (12 * 120k) + 400k = 2.940.000
    # Budget is set to 2.600.000 VND (lower 2.46M <= 2.6M < upper 2.94M)
    req = sample_request(budget_vnd=2_600_000, price_assumptions=prices)
    plan = service.plan(req, request_id="req-test-conservative")
    budget = plan.budget

    assert budget.manifest_complete is True
    assert budget.total_range_vnd == MoneyRange(lower=2_460_000, upper=2_940_000)
    assert budget.within_budget is False
    assert plan.feasibility == "infeasible"
    violations = [v for v in plan.validation.violations if v.code == "BUDGET_EXCEEDED"]
    assert len(violations) == 1
    assert "cận trên" in violations[0].message


def test_one_way_5d4p_c03_oracle_14m():
    """Scenario C-03 (TP.HCM -> Cần Thơ, 5 ngày, 4 người, một chiều):

    Kiểm tra trực tiếp BudgetCalculator trên các chặng và điểm dừng chuẩn của C-03.
    room_count = ceil(4 / 2) = 2
    nights = 4
    stay_quantity = 2 * 4 = 8 room_night
    person_meals = 4 * 5 * 3 = 60 person_meal
    Outbound: 1 x 500.000 = 500.000đ
    Return: not_applicable (0đ)
    Local: 10 chặng x 30.000 = 300.000đ
    Stay: 8 x 800.000 = 6.400.000đ
    Food: 60 x 100.000 = 6.000.000đ
    Activity: 4 người x 2 POI x 100.000 = 800.000đ
    Total = 14.000.000 VND.
    """
    from app.models.contracts_v2 import (
        ItineraryDayV2,
        Leg,
        ModeSelection,
        ResolvedLocationsV2,
        ResolvedPlaceV2,
        Stop,
        TransportSelection,
    )

    cost_catalog = FixtureCostCatalog()
    calc = BudgetCalculator(cost_catalog)

    user_prices = PriceAssumptions(
        stay_per_room_night_vnd=UserPrice(
            range_vnd=MoneyRange(lower=800_000, upper=800_000),
            assumption="Khách sạn 800k/phòng/đêm",
        ),
        food_per_person_meal_vnd=UserPrice(
            range_vnd=MoneyRange(lower=100_000, upper=100_000),
            assumption="Ăn uống 100k/người/bữa",
        ),
    )

    req = sample_request(
        origin="Thành phố Hồ Chí Minh",
        origin_province="Thành phố Hồ Chí Minh",
        destination="Cần Thơ",
        destination_province="Cần Thơ",
        days=5,
        travelers=4,
        trip_type="one_way",
        budget_vnd=15_000_000,
        intercity_mode="car",
        local_mode="car",
        price_assumptions=user_prices,
    )

    resolved = ResolvedLocationsV2(
        origin=ResolvedPlaceV2(
            place_id="FX-HCM",
            name="Thành phố Hồ Chí Minh",
            province="Thành phố Hồ Chí Minh",
            coordinates=(106.7009, 10.7769),
            source_ids=["S-GEO"],
        ),
        destination=ResolvedPlaceV2(
            place_id="FX-CT",
            name="Cần Thơ",
            province="Cần Thơ",
            coordinates=(105.7469, 10.0452),
            source_ids=["S-GEO"],
        ),
        relation="cross_province",
    )

    transport = TransportSelection(
        intercity=ModeSelection(
            requested_mode="car",
            selected_mode="car",
            route_support="supported",
            reason="Ô tô liên vùng.",
        ),
        local=ModeSelection(
            requested_mode="car",
            selected_mode="car",
            route_support="supported",
            reason="Ô tô nội vùng.",
        ),
    )

    # Construct 5 days with exactly 1 outbound intercity leg, 10 moving local legs, and 2 paid POIs
    stops_day1 = [
        Stop(stop_id="D1-S1", kind="origin_anchor", place_id="FX-HCM", name="HCM", visit_minutes=0),
        Stop(
            stop_id="D1-S2", kind="destination_anchor", place_id="FX-CT", name="CT", visit_minutes=0
        ),
        Stop(stop_id="D1-S3", kind="poi", poi_id="FX-CT-P1", name="POI 1", visit_minutes=90),
    ]
    legs_day1 = [
        Leg(
            leg_id="L-OUT",
            from_stop_id="D1-S1",
            to_stop_id="D1-S2",
            scope="intercity",
            mode="car",
            route_support="supported",
            buffer_minutes=15,
        ),
        Leg(
            leg_id="L-LOC-1",
            from_stop_id="D1-S2",
            to_stop_id="D1-S3",
            scope="local",
            mode="car",
            route_support="supported",
            distance_meters=6000,
            buffer_minutes=15,
        ),
        Leg(
            leg_id="L-LOC-2",
            from_stop_id="D1-S3",
            to_stop_id="D1-S2",
            scope="local",
            mode="car",
            route_support="supported",
            distance_meters=6000,
            buffer_minutes=15,
        ),
    ]
    days = [ItineraryDayV2(day_number=1, stops=stops_day1, legs=legs_day1)]

    # Days 2 to 5 each have 2 moving local legs; Day 2 has the second paid POI (P2), others are free POIs (P3)
    for d in range(2, 6):
        d_stops = [
            Stop(
                stop_id=f"D{d}-S1",
                kind="stay_area_anchor",
                place_id="FX-CT",
                name="CT Stay",
                visit_minutes=0,
            ),
            Stop(
                stop_id=f"D{d}-S2",
                kind="poi",
                poi_id="FX-CT-P2" if d == 2 else "FX-CT-P3",
                name=f"POI {d}",
                visit_minutes=60,
            ),
        ]
        d_legs = [
            Leg(
                leg_id=f"L-LOC-{2 * d - 1}",
                from_stop_id=f"D{d}-S1",
                to_stop_id=f"D{d}-S2",
                scope="local",
                mode="car",
                route_support="supported",
                distance_meters=6000,
                buffer_minutes=15,
            ),
            Leg(
                leg_id=f"L-LOC-{2 * d}",
                from_stop_id=f"D{d}-S2",
                to_stop_id=f"D{d}-S1",
                scope="local",
                mode="car",
                route_support="supported",
                distance_meters=6000,
                buffer_minutes=15,
            ),
        ]
        days.append(ItineraryDayV2(day_number=d, stops=d_stops, legs=d_legs))

    res = calc.calculate(
        request=req,
        resolved_locations=resolved,
        transport=transport,
        days=days,
    )
    budget = res.budget

    # Quantity basis
    assert budget.quantity_basis.room_count == 2
    assert budget.quantity_basis.nights == 4
    assert budget.quantity_basis.person_meals == 60

    by_id = {item.cost_id: item for item in budget.items}
    assert by_id["C-OUT"].amount_range_vnd == MoneyRange(lower=500_000, upper=500_000)
    assert by_id["C-RETURN"].evidence_level == "not_applicable"
    assert by_id["C-RETURN"].amount_range_vnd == MoneyRange(lower=0, upper=0)
    assert by_id["C-LOCAL"].quantity == 10.0
    assert by_id["C-LOCAL"].amount_range_vnd == MoneyRange(lower=300_000, upper=300_000)
    assert by_id["C-STAY"].amount_range_vnd == MoneyRange(lower=6_400_000, upper=6_400_000)
    assert by_id["C-FOOD"].amount_range_vnd == MoneyRange(lower=6_000_000, upper=6_000_000)
    assert by_id["C-ACTIVITY"].amount_range_vnd == MoneyRange(lower=800_000, upper=800_000)
    assert by_id["C-OTHER"].amount_range_vnd == MoneyRange(lower=0, upper=0)

    # Total matches witness 14.000.000 VND
    assert budget.total_range_vnd == MoneyRange(lower=14_000_000, upper=14_000_000)
    assert budget.within_budget is True


def test_decimal_ceiling_rounding_arithmetic():
    """Kiểm tra phép nhân tiền tệ bằng Decimal ROUND_CEILING cho các số lẻ."""
    calc = BudgetCalculator()

    # 1.5 * 101 = 151.5 -> ceiling = 152
    rng = MoneyRange(lower=101, upper=103)
    res = calc.multiply_money_range(1.5, rng)
    assert res.lower == 152  # 151.5 -> 152
    assert res.upper == 155  # 154.5 -> 155

    # Decimal input
    res_dec = calc.multiply_money_range(Decimal("2.333"), MoneyRange(lower=100, upper=100))
    assert res_dec.lower == 234  # 233.3 -> 234
    assert res_dec.upper == 234


def test_same_place_eliminates_both_intercity_legs():
    """Khi điểm đi và đến cùng địa danh chuẩn, cả C-OUT và C-RETURN đều là not_applicable."""
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog()
    service = DraftPlanService(catalog, cost_catalog=cost_catalog)

    req = sample_request(
        origin="Hải Châu",
        origin_province="Đà Nẵng",
        destination="Hải Châu",
        destination_province="Đà Nẵng",
        days=1,
        travelers=2,
        local_mode="walk",
    )
    plan = service.plan(req, request_id="req-test-same-place")
    by_id = {item.cost_id: item for item in plan.budget.items}

    assert by_id["C-OUT"].evidence_level == "not_applicable"
    assert by_id["C-OUT"].amount_range_vnd == MoneyRange(lower=0, upper=0)
    assert by_id["C-RETURN"].evidence_level == "not_applicable"
    assert by_id["C-RETURN"].amount_range_vnd == MoneyRange(lower=0, upper=0)
    assert by_id["C-LOCAL"].evidence_level == "not_applicable"
    assert by_id["C-STAY"].evidence_level == "not_applicable"


def test_clocal_same_location_zero_km_legs_returns_zero_estimate_not_fallback():
    """Biên C-LOCAL (SCRUM-38 / PR #18): mọi chặng nội vùng đều same_location (0 m) phải trả 0đ,
    trạng thái estimate/verified theo quote — tuyệt đối không rơi vào fallback len(local_legs).
    """
    from app.models.contracts_v2 import (
        ItineraryDayV2,
        Leg,
        ModeSelection,
        ResolvedLocationsV2,
        ResolvedPlaceV2,
        Stop,
        TransportSelection,
    )

    calc = BudgetCalculator(FixtureCostCatalog())
    req = sample_request(
        origin="Cần Thơ",
        origin_province="Cần Thơ",
        destination="Cần Thơ",
        destination_province="Cần Thơ",
        days=1,
        travelers=2,
        local_mode="car",
    )
    resolved = ResolvedLocationsV2(
        origin=ResolvedPlaceV2(
            place_id="FX-CT",
            name="Cần Thơ",
            province="Cần Thơ",
            coordinates=(105.7469, 10.0452),
            source_ids=["S-FX-GEO"],
        ),
        destination=ResolvedPlaceV2(
            place_id="FX-CT",
            name="Cần Thơ",
            province="Cần Thơ",
            coordinates=(105.7469, 10.0452),
            source_ids=["S-FX-GEO"],
        ),
        relation="same_province",
    )
    transport = TransportSelection(
        intercity=ModeSelection(
            requested_mode="car",
            selected_mode="car",
            route_support="not_applicable",
            reason="Cùng địa danh.",
        ),
        local=ModeSelection(
            requested_mode="car",
            selected_mode="car",
            route_support="supported",
            reason="Ô tô nội vùng.",
        ),
    )
    day = ItineraryDayV2(
        day_number=1,
        stops=[
            Stop(
                stop_id="D1-S1", kind="origin_anchor", place_id="FX-CT", name="CT", visit_minutes=0
            ),
            Stop(stop_id="D1-S2", kind="poi", poi_id="FX-CT-P3", name="POI", visit_minutes=60),
            Stop(
                stop_id="D1-S3",
                kind="break",
                location_ref_stop_id="D1-S2",
                name="Nghỉ",
                visit_minutes=60,
            ),
        ],
        legs=[
            Leg(
                leg_id="D1-L1",
                from_stop_id="D1-S1",
                to_stop_id="D1-S2",
                scope="local",
                mode="car",
                route_support="supported",
                distance_meters=0,
                duration_minutes_range={"lower": 0, "upper": 0},
                buffer_minutes=0,
                assumption_ids=["A-SAME-LOCATION"],
            ),
            Leg(
                leg_id="D1-L2",
                from_stop_id="D1-S2",
                to_stop_id="D1-S3",
                scope="local",
                mode="car",
                route_support="supported",
                distance_meters=0,
                duration_minutes_range={"lower": 0, "upper": 0},
                buffer_minutes=0,
                assumption_ids=["A-SAME-LOCATION"],
            ),
        ],
    )

    res = calc.calculate(request=req, resolved_locations=resolved, transport=transport, days=[day])
    c_local = next(i for i in res.budget.items if i.cost_id == "C-LOCAL")
    assert c_local.quantity == 0.0
    assert c_local.amount_range_vnd == MoneyRange(lower=0, upper=0)
    assert c_local.evidence_level == "estimate"
    assert "A-LOCAL-SAME-LOCATION" in c_local.assumption_ids


def test_clocal_no_data_empty_days_distinguishes_quoted_vs_missing_price():
    """Biên C-LOCAL khi days == [] (no_data):
    - Có báo giá -> not_applicable (0đ), không để estimate qty=0.
    - Thiếu báo giá (quote is None) -> unavailable (amount_range_vnd=None), không biến null thành 0đ.
    """
    from app.models.contracts_v2 import (
        ModeSelection,
        ResolvedLocationsV2,
        ResolvedPlaceV2,
        TransportSelection,
    )

    resolved = ResolvedLocationsV2(
        origin=ResolvedPlaceV2(
            place_id="FX-HN",
            name="Hà Nội",
            province="Hà Nội",
            coordinates=(105.8342, 21.0278),
            source_ids=["S-FX-GEO"],
        ),
        destination=ResolvedPlaceV2(
            place_id="FX-CT",
            name="Cần Thơ",
            province="Cần Thơ",
            coordinates=(105.7469, 10.0452),
            source_ids=["S-FX-GEO"],
        ),
        relation="cross_province",
    )
    transport = TransportSelection(
        intercity=ModeSelection(
            requested_mode="car",
            selected_mode="car",
            route_support="supported",
            reason="Ô tô liên vùng.",
        ),
        local=ModeSelection(
            requested_mode="car",
            selected_mode="car",
            route_support="supported",
            reason="Ô tô nội vùng.",
        ),
    )
    req = sample_request(
        destination="Cần Thơ",
        destination_province="Cần Thơ",
        local_mode="car",
    )

    # 1. Có báo giá nhưng days == [] -> not_applicable (0đ)
    quoted_res = BudgetCalculator(FixtureCostCatalog()).calculate(
        request=req, resolved_locations=resolved, transport=transport, days=[]
    )
    quoted_local = next(i for i in quoted_res.budget.items if i.cost_id == "C-LOCAL")
    assert quoted_local.evidence_level == "not_applicable"
    assert quoted_local.quantity == 0
    assert quoted_local.amount_range_vnd == MoneyRange(lower=0, upper=0)

    # 2. Thiếu báo giá và days == [] -> unavailable, amount=None (missing != 0)
    missing_res = BudgetCalculator(FixtureCostCatalog().without_category("local")).calculate(
        request=req, resolved_locations=resolved, transport=transport, days=[]
    )
    missing_local = next(i for i in missing_res.budget.items if i.cost_id == "C-LOCAL")
    assert missing_local.evidence_level == "unavailable"
    assert missing_local.amount_range_vnd is None
    assert "C-LOCAL" in missing_res.budget.missing_cost_ids


def test_upper_budget_repair_hints_preserve_mandatory_obligations():
    """Kiểm tra tín hiệu cắt giảm chi phí theo upper-budget phục vụ vòng repair."""
    from app.models.contracts_v2 import (
        ItineraryDayV2,
        ModeSelection,
        ResolvedLocationsV2,
        ResolvedPlaceV2,
        Stop,
        TransportSelection,
    )

    calc = BudgetCalculator(FixtureCostCatalog())
    resolved = ResolvedLocationsV2(
        origin=ResolvedPlaceV2(
            place_id="FX-HN",
            name="Hà Nội",
            province="Hà Nội",
            coordinates=(105.8342, 21.0278),
            source_ids=["S-FX-GEO"],
        ),
        destination=ResolvedPlaceV2(
            place_id="FX-NB",
            name="Ninh Bình",
            province="Ninh Bình",
            coordinates=(105.975, 20.2539),
            source_ids=["S-FX-GEO"],
        ),
        relation="cross_province",
    )
    transport = TransportSelection(
        intercity=ModeSelection(
            requested_mode="suggest",
            selected_mode="car",
            route_support="supported",
            reason="Đề xuất ô tô.",
        ),
        local=ModeSelection(
            requested_mode="motorbike",
            selected_mode="motorbike",
            route_support="supported",
            reason="Xe máy nội vùng.",
        ),
    )
    # 2 days, 2 travelers: mandatory = 600k (out+ret) + 500k (stay) + 960k (food) = 2.060.000 VND
    # POIs: FX-NB-P1 (100k*2 = 200k) + FX-NB-P3 (0đ) + FX-NB-P2 (100k*2 = 200k) => total 2.460.000
    days = [
        ItineraryDayV2(
            day_number=1,
            stops=[
                Stop(stop_id="D1-S3", kind="poi", poi_id="FX-NB-P1", name="P1", visit_minutes=60),
                Stop(stop_id="D1-S4", kind="poi", poi_id="FX-NB-P3", name="P3", visit_minutes=60),
            ],
            legs=[],
        ),
        ItineraryDayV2(
            day_number=2,
            stops=[
                Stop(stop_id="D2-S2", kind="poi", poi_id="FX-NB-P2", name="P2", visit_minutes=60),
            ],
            legs=[],
        ),
    ]
    prices = PriceAssumptions(
        food_per_person_meal_vnd=UserPrice(
            range_vnd=MoneyRange(lower=80_000, upper=100_000),
            assumption="Ăn uống 80k-100k/người/bữa",
        )
    )
    # Lower = 2.460.000, Upper = 2.700.000; budget = 2.500.000 => conservative upper exceedance
    req = sample_request(budget_vnd=2_500_000, intercity_mode="suggest", price_assumptions=prices)
    res = calc.calculate(request=req, resolved_locations=resolved, transport=transport, days=days)

    assert res.budget.within_budget is False
    hints = res.repair_hints
    assert hints is not None
    assert hints.conservative_upper_only is True
    assert hints.overrun_upper_vnd == 200_000
    assert hints.mandatory_floor_lower_vnd == 2_060_000
    assert hints.unrecoverable_by_poi_trim is False
    assert "replace_poi" in hints.suggested_changes
    assert "remove_optional_poi" in hints.suggested_changes
    assert "change_suggested_mode" in hints.suggested_changes
    # Paid POIs appear before free POI (FX-NB-P3)
    assert hints.poi_cost_drivers[-1].poi_id == "FX-NB-P3"
    assert hints.poi_cost_drivers[-1].group_upper_vnd == 0
