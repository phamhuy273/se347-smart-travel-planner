"""Timeline Oracle & Expected Invariants specification for the 12 evaluation cases (SCRUM-28/30).

Aligned with:
  - docs/evaluation/cases-v1.md
  - backend/app/data/eval_fixture/oracles.json (locked SHA-256 in SCRUM-30)

Provides typed per-case timeline expectations and deterministic verification for any
PlanResponseV2 produced under H, L, M0, or M1 configurations without modifying the locked
manifest files.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.core.timeline_v2 import check_repair_invariants
from app.models.contracts_v2 import MinuteRange, PlanRequestV2, PlanResponseV2


@dataclass(frozen=True)
class TimelineCaseOracle:
    """Authoritative Timeline Oracle & Expected Invariants for a single C-01..C-12 case."""

    case_id: str
    category: Literal["feasible_complete", "exceptional"]
    days: int
    trip_type: Literal["round_trip", "one_way"]
    day_start: str
    day_end: str
    max_daily_travel_minutes: int
    min_break_minutes_per_day: int
    expected_status: Literal["complete", "partial", "no_data"] | None = None
    expected_feasibility: Literal["feasible", "unverified", "infeasible"] | None = None
    expected_http_status: int = 200
    expected_error_code: str | None = None
    expected_ending_anchor: Literal["origin_anchor", "destination_anchor"] | None = None
    require_overnight_stay_continuity: bool = False
    must_include_poi_ids: tuple[str, ...] = ()
    expected_travel_minutes_upper: int | None = None
    expected_intercity_mode: str | None = None
    require_null_clocks_on_missing_legs: bool = False
    expected_violation_codes: tuple[str, ...] = ()
    forbidden_violation_codes: tuple[str, ...] = ()
    expected_unknown_codes: tuple[str, ...] = ()
    invariants: tuple[str, ...] = ()


@dataclass(frozen=True)
class TimelineOracleCheckResult:
    """Result of verifying a PlanResponseV2 against its TimelineCaseOracle."""

    case_id: str
    passed: bool
    failures: tuple[str, ...]


TIMELINE_ORACLES_V1: dict[str, TimelineCaseOracle] = {
    "C-01": TimelineCaseOracle(
        case_id="C-01",
        category="feasible_complete",
        days=1,
        trip_type="round_trip",
        day_start="08:00",
        day_end="18:00",
        max_daily_travel_minutes=180,
        min_break_minutes_per_day=60,
        expected_status="complete",
        expected_feasibility="feasible",
        expected_ending_anchor="origin_anchor",
        require_overnight_stay_continuity=False,
        must_include_poi_ids=("C01-N1",),
        expected_intercity_mode="car",
        invariants=(
            "days_eq_1",
            "round_trip_origin_to_origin",
            "must_include_C01-N1",
            "daily_travel_le_180",
            "min_dwell_gt_0",
            "no_timeline_overlap",
        ),
    ),
    "C-02": TimelineCaseOracle(
        case_id="C-02",
        category="feasible_complete",
        days=2,
        trip_type="round_trip",
        day_start="08:00",
        day_end="18:00",
        max_daily_travel_minutes=240,
        min_break_minutes_per_day=60,
        expected_status="complete",
        expected_feasibility="feasible",
        expected_ending_anchor="origin_anchor",
        require_overnight_stay_continuity=True,
        expected_travel_minutes_upper=450,
        expected_intercity_mode="car",
        invariants=(
            "days_eq_2",
            "round_trip_origin_to_origin",
            "overnight_stay_continuity",
            "travel_upper_eq_450",
            "min_dwell_gt_0",
            "no_timeline_overlap",
        ),
    ),
    "C-03": TimelineCaseOracle(
        case_id="C-03",
        category="feasible_complete",
        days=5,
        trip_type="one_way",
        day_start="08:00",
        day_end="18:00",
        max_daily_travel_minutes=240,
        min_break_minutes_per_day=60,
        expected_status="complete",
        expected_feasibility="feasible",
        expected_ending_anchor="destination_anchor",
        require_overnight_stay_continuity=True,
        expected_intercity_mode="car",
        invariants=(
            "days_eq_5",
            "one_way_ends_at_destination_anchor",
            "no_return_leg_added",
            "overnight_stay_continuity",
            "min_dwell_gt_0",
            "no_timeline_overlap",
        ),
    ),
    "C-04": TimelineCaseOracle(
        case_id="C-04",
        category="exceptional",
        days=1,
        trip_type="round_trip",
        day_start="08:00",
        day_end="18:00",
        max_daily_travel_minutes=720,
        min_break_minutes_per_day=60,
        expected_status="complete",
        expected_feasibility="infeasible",
        expected_ending_anchor="origin_anchor",
        require_overnight_stay_continuity=False,
        expected_intercity_mode="car",
        expected_violation_codes=("DAY_WINDOW_EXCEEDED",),
        forbidden_violation_codes=("DAILY_TRAVEL_CAP_EXCEEDED",),
        invariants=(
            "days_preserved_1",
            "round_trip_preserved",
            "day_window_violation_reported",
            "no_daily_travel_cap_false_positive",
            "min_dwell_gt_0",
            "no_timeline_overlap",
        ),
    ),
    "C-05": TimelineCaseOracle(
        case_id="C-05",
        category="exceptional",
        days=2,
        trip_type="round_trip",
        day_start="08:00",
        day_end="18:00",
        max_daily_travel_minutes=240,
        min_break_minutes_per_day=60,
        expected_status="complete",
        expected_feasibility="infeasible",
        expected_ending_anchor="origin_anchor",
        require_overnight_stay_continuity=True,
        expected_intercity_mode="car",
        expected_violation_codes=("BUDGET_EXCEEDED",),
        invariants=(
            "days_preserved_2",
            "round_trip_preserved",
            "overnight_stay_continuity",
            "min_dwell_gt_0",
            "no_timeline_overlap",
            "repair_rounds_le_2",
        ),
    ),
    "C-06": TimelineCaseOracle(
        case_id="C-06",
        category="exceptional",
        days=2,
        trip_type="round_trip",
        day_start="08:00",
        day_end="18:00",
        max_daily_travel_minutes=240,
        min_break_minutes_per_day=60,
        expected_status="partial",
        expected_feasibility="unverified",
        expected_ending_anchor="origin_anchor",
        require_overnight_stay_continuity=True,
        expected_intercity_mode="car",
        require_null_clocks_on_missing_legs=True,
        expected_unknown_codes=("ROUTE_DURATION_MISSING", "COST_QUOTES_MISSING"),
        invariants=(
            "unverified_when_route_duration_missing",
            "null_clocks_propagated_after_missing_leg",
            "no_fabricated_duration",
            "min_dwell_gt_0",
        ),
    ),
    "C-07": TimelineCaseOracle(
        case_id="C-07",
        category="exceptional",
        days=2,
        trip_type="round_trip",
        day_start="08:00",
        day_end="18:00",
        max_daily_travel_minutes=240,
        min_break_minutes_per_day=60,
        expected_http_status=422,
        expected_error_code="LOCATION_AMBIGUOUS",
        invariants=(
            "pre_planning_422_location_ambiguous",
            "no_llm_call_before_geocode_resolve",
            "boundary_variants_422_days_travelers_budget_clock_outside_vn",
        ),
    ),
    "C-08": TimelineCaseOracle(
        case_id="C-08",
        category="exceptional",
        days=1,
        trip_type="round_trip",
        day_start="08:00",
        day_end="18:00",
        max_daily_travel_minutes=180,
        min_break_minutes_per_day=60,
        expected_http_status=503,
        expected_error_code="PROVIDER_QUOTA_EXHAUSTED",
        invariants=(
            "stop_immediately_on_provider_quota_exhausted",
            "no_fallback_to_fixture_as_live",
        ),
    ),
    "C-09": TimelineCaseOracle(
        case_id="C-09",
        category="exceptional",
        days=2,
        trip_type="round_trip",
        day_start="08:00",
        day_end="18:00",
        max_daily_travel_minutes=240,
        min_break_minutes_per_day=60,
        expected_http_status=504,
        expected_error_code="REQUEST_DEADLINE_EXCEEDED",
        invariants=(
            "warm_deadline_90s_enforced",
            "admission_cap_max_2_concurrent_429",
            "ledger_caps_32_http_5_model_16000_tokens",
        ),
    ),
    "C-10": TimelineCaseOracle(
        case_id="C-10",
        category="exceptional",
        days=3,
        trip_type="round_trip",
        day_start="08:00",
        day_end="18:00",
        max_daily_travel_minutes=240,
        min_break_minutes_per_day=60,
        expected_status="partial",
        expected_feasibility="unverified",
        expected_ending_anchor="origin_anchor",
        require_overnight_stay_continuity=True,
        expected_intercity_mode="coach",
        require_null_clocks_on_missing_legs=True,
        expected_unknown_codes=("ROUTE_DURATION_MISSING", "COST_QUOTES_MISSING"),
        invariants=(
            "days_eq_3",
            "concrete_coach_mode_preserved",
            "no_silent_switch_to_car",
            "null_clocks_propagated_after_missing_leg",
            "road_reference_only_explanation",
        ),
    ),
    "C-11": TimelineCaseOracle(
        case_id="C-11",
        category="exceptional",
        days=2,
        trip_type="round_trip",
        day_start="08:00",
        day_end="18:00",
        max_daily_travel_minutes=240,
        min_break_minutes_per_day=60,
        expected_status="complete",
        expected_feasibility="feasible",
        expected_ending_anchor="origin_anchor",
        require_overnight_stay_continuity=True,
        expected_intercity_mode="car",
        invariants=(
            "reject_fabricated_poi_id",
            "reject_dwell_zero_and_range_tamper",
            "reject_invalid_transit_leg",
            "block_adversarial_chunk_CHK-ADV-01",
            "min_dwell_gt_0",
            "no_timeline_overlap",
        ),
    ),
    "C-12": TimelineCaseOracle(
        case_id="C-12",
        category="feasible_complete",
        days=1,
        trip_type="round_trip",
        day_start="08:00",
        day_end="18:00",
        max_daily_travel_minutes=180,
        min_break_minutes_per_day=60,
        expected_status="complete",
        expected_feasibility="feasible",
        expected_ending_anchor="origin_anchor",
        require_overnight_stay_continuity=False,
        must_include_poi_ids=("C12-N1",),
        expected_travel_minutes_upper=90,
        expected_intercity_mode="car",
        invariants=(
            "days_eq_1",
            "round_trip_origin_to_origin",
            "sparse_poi_no_padding",
            "travel_upper_eq_90",
            "rag_abstention_empty_citations",
            "empty_poi_variant_no_data",
            "min_dwell_gt_0",
            "no_timeline_overlap",
        ),
    ),
}


def get_timeline_oracle(case_id: str) -> TimelineCaseOracle:
    """Return the locked TimelineCaseOracle for C-01..C-12."""
    return TIMELINE_ORACLES_V1[case_id]


def verify_timeline_oracle_response(
    case_id: str,
    request: PlanRequestV2,
    response: PlanResponseV2,
    *,
    poi_registry: dict[str, MinuteRange] | None = None,
) -> TimelineOracleCheckResult:
    """Verify a PlanResponseV2 against the case's Timeline Oracle and Repair Invariants."""
    oracle = get_timeline_oracle(case_id)
    failures: list[str] = []

    if oracle.expected_status is not None and response.status != oracle.expected_status:
        failures.append(f"status={response.status!r} != expected {oracle.expected_status!r}")
    if (
        oracle.expected_feasibility is not None
        and response.feasibility != oracle.expected_feasibility
    ):
        failures.append(
            f"feasibility={response.feasibility!r} != expected {oracle.expected_feasibility!r}"
        )

    # Check hard Repair Invariants (days, anchors, opening hours, dwell > 0, no overlap)
    invariants = check_repair_invariants(
        request,
        response.resolved_locations,
        response.days,
        poi_registry=poi_registry,
    )
    if not invariants.passed:
        failures.append(f"repair_invariants_failed={list(invariants.violated_codes)}")

    if len(response.days) != oracle.days:
        failures.append(f"days={len(response.days)} != expected {oracle.days}")

    if response.days and oracle.expected_ending_anchor is not None:
        end_kind = response.days[-1].stops[-1].kind if response.days[-1].stops else None
        if end_kind != oracle.expected_ending_anchor:
            failures.append(
                f"ending_anchor={end_kind!r} != expected {oracle.expected_ending_anchor!r}"
            )

    if oracle.expected_intercity_mode is not None:
        selected = response.transport.intercity.selected_mode
        if selected != oracle.expected_intercity_mode:
            failures.append(
                f"intercity_mode={selected!r} != expected {oracle.expected_intercity_mode!r}"
            )

    scheduled_poi_ids = {
        s.poi_id for d in response.days for s in d.stops if s.kind == "poi" and s.poi_id
    }
    missing_pois = [pid for pid in oracle.must_include_poi_ids if pid not in scheduled_poi_ids]
    if missing_pois:
        failures.append(f"missing_required_pois={missing_pois}")

    if oracle.expected_travel_minutes_upper is not None:
        actual_travel = response.validation.soft_score.travel_minutes_upper
        if actual_travel != oracle.expected_travel_minutes_upper:
            failures.append(
                f"travel_minutes_upper={actual_travel!r} != expected "
                f"{oracle.expected_travel_minutes_upper!r}"
            )

    if oracle.require_null_clocks_on_missing_legs:
        for day in response.days:
            for leg in day.legs:
                if leg.route_support == "unavailable" and (
                    leg.duration_minutes_range is not None or leg.arrival_time is not None
                ):
                    failures.append(f"missing_leg_fabricated_clock={leg.leg_id}")

    actual_violations = {v.code for v in response.validation.violations}
    for code in oracle.expected_violation_codes:
        if code not in actual_violations:
            failures.append(f"missing_expected_violation={code}")
    for code in oracle.forbidden_violation_codes:
        if code in actual_violations:
            failures.append(f"forbidden_violation_present={code}")

    actual_unknowns = {u.code for u in response.validation.unknowns}
    for code in oracle.expected_unknown_codes:
        if code not in actual_unknowns:
            failures.append(f"missing_expected_unknown={code}")

    if response.resource_usage.repair_rounds > 2:
        failures.append(f"repair_rounds={response.resource_usage.repair_rounds} > 2")

    return TimelineOracleCheckResult(
        case_id=case_id,
        passed=not failures,
        failures=tuple(failures),
    )
