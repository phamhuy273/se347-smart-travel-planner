"""Bounded, deterministic live route improvements. All changes require an independent verdict."""

from __future__ import annotations

from collections.abc import Callable
from itertools import pairwise, permutations
from math import dist
from typing import TYPE_CHECKING

from app.agents.preference_interpreter import matches
from app.core.budget import current_budget
from app.core.catalog_v2 import CatalogPoi
from app.core.errors import ApiError
from app.core.timeline_v2 import (
    ACTIVITY_WINDOWS,
    PACE_TARGETS,
    DayScheduler,
    PlannedPoiSpec,
    TimelineScheduleResult,
    parse_opening_hours,
    to_minutes,
)
from app.models.contracts_v2 import PlanRequestV2

if TYPE_CHECKING:
    from app.agents.coordinator_v2 import EvaluatedCandidate, POISelectionBundle, ResourceLedgerV2


def _window(poi: CatalogPoi, slot: str) -> bool:
    hours = parse_opening_hours(poi.opening_hours)
    if not hours:
        return False
    start, end = ACTIVITY_WINDOWS[slot]
    return min(hours[1], end) - max(hours[0], start) >= poi.visit_minutes_range.lower


def _spec(poi: CatalogPoi, slot: str, duration: int) -> PlannedPoiSpec:
    rng = poi.visit_minutes_range
    return PlannedPoiSpec(
        poi.poi_id,
        poi,
        min(rng.upper, max(rng.lower, duration)),
        purpose=poi.dining or slot,
        meal_slot=slot if poi.dining == "meal" else None,
    )


def _distance(poi, a, b):
    # Cheap proximity filter only. The actual schedule uses directed provider routes.
    return dist(a, poi.coordinates) + dist(poi.coordinates, b) - dist(a, b)


def _cluster(day: list[PlannedPoiSpec], center) -> list[PlannedPoiSpec]:
    """Try just the shortest geographic ordering of at most five daytime sights."""
    if not center or not 3 <= len(day) <= 5:
        return day

    def length(order):
        path = [center, *(s.catalog_poi.coordinates for s in order), center]
        return sum(dist(a, b) for a, b in pairwise(path))

    closest = min(permutations(day), key=length)
    return list(closest) if length(closest) < 0.9 * length(day) else day


def restore_day_specs(request: PlanRequestV2, bundle: POISelectionBundle):
    """Rebuild a requested edit using current facts, never client prices or coordinates."""
    assert request.extra_activity
    index = {p.poi_id: p for p in [*bundle.ranked_pois, *bundle.dining]}
    used = set()
    days = []
    for saved in request.extra_activity.baseline:
        day = []
        meals = set()
        for stop in saved:
            p = index.get(stop.poi_id)
            if (
                p is None or stop.poi_id in used
                or not p.visit_minutes_range.lower <= stop.visit_minutes <= p.visit_minutes_range.upper
                or (p.dining or "visit") != ("visit" if stop.purpose == "evening" else stop.purpose)
                or bool(stop.meal_slot) != (p.dining == "meal")
                or stop.meal_slot in meals
            ):
                raise ApiError(422, "INVALID_INPUT", "Lịch cũ không còn khớp với dữ liệu hiện tại.")
            if stop.meal_slot:
                meals.add(stop.meal_slot)
            used.add(p.poi_id)
            day.append(_spec(p, stop.meal_slot or stop.purpose, stop.visit_minutes))
        if len(meals) > request.cost_preferences.meals_per_person_per_day:
            raise ApiError(422, "INVALID_INPUT", "Số bữa trong ngày vượt mức đã chọn.")
        days.append(day)
    return days


def restore_schedule(request: PlanRequestV2, bundle: POISelectionBundle) -> TimelineScheduleResult:
    return DayScheduler(bundle.catalog, adaptive_trim=False).schedule_day_plan(
        request, origin=bundle.origin, destination=bundle.destination, transport=bundle.transport,
        ranked_pois=[*bundle.ranked_pois, *bundle.dining], poi_registry=bundle.poi_registry,
        day_specs=restore_day_specs(request, bundle),
    )


def improve_live(
    request: PlanRequestV2,
    bundle: POISelectionBundle,
    initial: EvaluatedCandidate,
    evaluate: Callable[[TimelineScheduleResult], EvaluatedCandidate],
    ledger: ResourceLedgerV2,
) -> EvaluatedCandidate:
    """Try insertions in priority order, always reverting to the last validated itinerary."""
    errors = {v.code for v in initial.outcome.report.violations}
    # Only try to repair an hours-only rejection. The original stays rejected.
    fix_hours = errors == {"POI_OUTSIDE_OPENING_HOURS"} and not request.extra_activity
    if not bundle.catalog or (initial.outcome.rejected_from_candidates and not fix_hours):
        return initial
    if not fix_hours and errors - {"BUDGET_EXCEEDED", "DAY_WINDOW_EXCEEDED", "DAILY_TRAVEL_CAP_EXCEEDED"}:
        return initial
    base = initial.schedule_result
    by_id = {p.poi_id: p for p in bundle.ranked_pois}
    if request.extra_activity:
        by_id.update({p.poi_id: p for p in bundle.dining})
    if len(base.days) != request.days or any(
        s.poi_id not in by_id for d in base.days for s in d.stops if s.kind == "poi"
    ):
        return initial
    days = [
        [_spec(by_id[s.poi_id], "visit", s.visit_minutes) for s in d.stops if s.kind == "poi"]
        for d in base.days
    ]
    if request.extra_activity:
        days = restore_day_specs(request, bundle)
    if not all(days):
        return initial
    low, high = PACE_TARGETS[request.pace]
    scheduler = DayScheduler(bundle.catalog, max_pois_per_day=high, adaptive_trim=False)
    budget = current_budget()
    http_cap = min(ledger.limits.external_http_calls, budget.limits.external_http_calls)
    matrix = budget.cache.get("matrix_profile")
    intent = bundle.interpretation.intent
    extra = request.extra_activity
    attempts = 0
    seen: set[tuple] = set()
    best = initial
    end = to_minutes(request.constraints.day_end)
    center = bundle.destination.coordinates

    def trial(proposed: list[list[PlannedPoiSpec]], *, shorter=False) -> bool:
        nonlocal attempts, best, days
        if (
            attempts >= (80 if matrix else 24)
            or budget.remaining_seconds() < 6
            or ledger.total_http_calls() + 3 > http_cap
        ):
            return False
        key = tuple(tuple((s.poi_id, s.purpose, s.meal_slot, s.visit_minutes) for s in d)
                    for d in proposed)
        if key in seen:
            return False
        seen.add(key)
        attempts += 1
        result = scheduler.schedule_day_plan(
            request,
            origin=bundle.origin,
            destination=bundle.destination,
            transport=base.transport,
            ranked_pois=[*bundle.ranked_pois, *bundle.dining],
            poi_registry=bundle.poi_registry,
            day_specs=proposed,
        )
        result.warnings.extend(w for w in base.warnings if w.code.startswith(("MODEL_", "LLM_")))
        candidate = evaluate(result)
        if (
            candidate.outcome.report.feasibility != "feasible"
            or candidate.outcome.rejected_from_candidates
            or candidate.outcome.status != "complete"
        ):
            return False
        if shorter:
            old = best.schedule_result.travel_minutes_upper
            if (
                old is None
                or result.travel_minutes_upper is None
                or result.travel_minutes_upper >= old
            ):
                return False
        days = proposed
        best = candidate
        return True

    def insert(i: int, slot: str, at: int, minutes: int, theme: str | None = None) -> bool:
        summary = best.budget_result.budget
        total = summary.total_range_vnd
        local = next((q for q in summary.items if q.cost_id == "C-LOCAL"), None)
        if (
            total
            and local
            and local.unit == "group_leg"
            and local.unit_price_range_vnd
            and total.upper + local.unit_price_range_vnd.upper > request.budget_vnd
        ):
            return False
        specs = days[i]
        used = {s.poi_id for day in days for s in day}
        used.update(s.poi_id for j, s in pending.items() if j != i or slot != "evening")
        before = specs[at - 1].catalog_poi.coordinates if at else center
        after = specs[at].catalog_poi.coordinates if at < len(specs) else center
        pool = bundle.dining if slot not in ("visit", "evening") else bundle.ranked_pois
        timed_wish = intent and intent.on_day and intent.activity != "none"
        options = [
            p
            for p in pool
            if p.poi_id not in used
            and (not p.dining or p.dining == ("cafe" if slot == "cafe" else "meal"))
            and p.preference_score >= 0
            and (not theme or matches(p, theme))
            and (not matrix or ("matrix", matrix, before, p.coordinates) in budget.cache)
            and (not matrix or ("matrix", matrix, p.coordinates, after) in budget.cache)
            and (not timed_wish or i + 1 == intent.on_day or not matches(p, intent.activity))
            and (slot == "visit" or _window(p, slot))
            and (slot != "visit" or not p.opening_hours
                 or (parse_opening_hours(p.opening_hours) or (0, 0))[0] < 960)
        ]
        if not options or not before or not after:
            return False

        def priority(p):
            travel = 0
            if matrix:
                travel = sum(budget.cache["matrix", matrix, a, b].duration_minutes.upper
                             for a, b in ((before, p.coordinates), (p.coordinates, after)))
            return (
                slot == "evening" and i in pending and p.poi_id != pending[i].poi_id,
                -p.preference_score,
                bool(slot == "visit" and _window(p, "evening") and matrix),
                travel,
                int(_distance(p, before, after) * 100),
                -len(set(p.categories).intersection(request.interests)),
                p.poi_id not in base.preferred_extras,
                _distance(p, before, after),
            )

        for poi in sorted(options, key=priority)[:4 if matrix else 2]:
            revised = [*specs[:at], _spec(poi, slot, minutes), *specs[at:]]
            if trial([*days[:i], revised, *days[i + 1 :]]):
                return True
        return False

    def share_stops() -> None:
        """Give each day a turn before spending the next round on optional extras."""
        returning = request.days - 1 if request.trip_type == "round_trip" else -1
        slow = bool(intent and intent.afternoon == "slow")
        meal_cap = request.cost_preferences.meals_per_person_per_day

        def finish(i):
            time = best.schedule_result.days[i].stops[-1].arrival_time
            return to_minutes(time) if time else end

        def order():
            return sorted(range(request.days), key=finish)

        def sights(i):
            return sum(s.purpose in ("visit", "evening") for s in days[i])

        def meal_room(i):
            return sum(bool(s.meal_slot) for s in days[i]) < meal_cap

        def target(i):
            if i == returning:
                return 2
            if slow or request.pace == "relaxed":
                return low
            return low if i == 0 and not base.same_place else high

        # Try a day-specific wish before optional visits consume its time window.
        if intent and intent.on_day and intent.activity not in ("none", "coffee", "local_food"):
            i = intent.on_day - 1
            if (
                intent.period in ("morning", "any") and sights(i) < high
                and not any(matches(s.catalog_poi, intent.activity) for s in days[i])
            ):
                insert(i, "visit", 0, 75, theme=intent.activity)

        # Do not stretch a stay or invent a venue just to occupy free time.
        for i in order():
            if sights(i) < 2 and finish(i) + 90 < end:
                insert(i, "visit", len(days[i]), 90)
        for i in order():
            visits = [s for s in best.schedule_result.days[i].stops if s.kind == "poi"]
            boundary = next((n + 1 for n, s in enumerate(visits)
                             if s.departure_time and to_minutes(s.departure_time) >= 630),
                            len(visits))
            if meal_room(i) and end >= 750:
                insert(i, "lunch", boundary, 75 if request.pace != "intensive" else 60)
        for _ in range(high):
            changed = False
            for i in order():
                if finish(i) + 90 > end or sights(i) >= target(i):
                    continue
                if slow and sights(i) >= 2:
                    continue
                if i != returning and finish(i) >= 1005:
                    continue
                if intent and intent.on_day == i + 1 and intent.period == "afternoon" and not any(
                    matches(s.catalog_poi, intent.activity) for s in days[i]
                ) and insert(i, "visit", len(days[i]), 75, theme=intent.activity):
                    changed = True
                    continue
                if insert(i, "visit", len(days[i]), 90):
                    changed = True
            if not changed:
                break
        for i in order():
            if i == returning or finish(i) + 40 >= end:
                continue
            wants_cafe = "food" in request.interests or slow or (intent and "coffee" in intent.prefer)
            if wants_cafe and finish(i) < 1020:
                insert(i, "cafe", len(days[i]), 40)
        for i in order():
            if (
                i != returning and end >= 1110 and meal_room(i)
                and not insert(i, "dinner", len(days[i]), 60) and finish(i) > 1095
            ):
                # A short meal may still fit before the latest closing window.
                insert(i, "dinner", len(days[i]), 45)
        for i in order():
            if i != returning and end >= 1140 and finish(i) + 60 <= end and sights(i) < high:
                theme = (intent.activity if intent and intent.on_day == i + 1
                         and intent.period == "evening" and intent.activity != "none" else None)
                insert(i, "evening", len(days[i]), 60, theme=theme)
        for i in order():
            if i == 0 and not base.same_place:
                continue
            if meal_room(i) and finish(i) + 40 < end and request.constraints.day_start <= "08:00":
                insert(i, "breakfast", 0, 40)

    try:
        pending = {}
        if fix_hours:
            bad = {ref for v in initial.outcome.report.violations for ref in v.affected_refs}
            for index, day in enumerate(base.days):
                visits = [s for s in day.stops if s.kind == "poi"]
                # For a single sight, allow the model to adjust dwell time first.
                # A day swap alone would leave the same sparse itinerary.
                if len(visits) == 1:
                    continue
                for pos, stop in enumerate(visits):
                    if stop.stop_id not in bad:
                        continue
                    window = parse_opening_hours(stop.opening_hours)
                    if not window or window[1] > 12 * 60:
                        continue
                    # A morning after an overnight stay avoids the long inbound journey.
                    for target in dict.fromkeys([index, *range(1, len(days))]):
                        if target == index and pos == 0:
                            continue
                        revised = [d.copy() for d in days]
                        revised[index][pos], revised[target][0] = revised[target][0], revised[index][pos]
                        if trial(revised):
                            return best
            return initial
        if extra:
            if errors:
                return initial
            index = extra.day - 1
            duration = {"visit": 75, "cafe": 40, "evening": 60}[extra.kind]
            choices = range(len(days[index]), -1, -1) if extra.kind != "evening" else [len(days[index])]
            for position in choices:
                if insert(index, extra.kind, position, duration):
                    break
            return best
        if matrix and request.days >= 3:
            if (
                (errors or any(len(day) > high for day in days))
                and not trial([d[:2] for d in days])
                and not trial([d[:1] for d in days])
            ):
                return initial
            share_stops()
            return best
        # Reserve late-closing activities for the evening. Only accept the
        # rearrangement when it can retain all original sights in a valid itinerary.
        original_ids = {spec.poi_id for day in days for spec in day}
        for index, day in enumerate(days):
            if (
                (index == request.days - 1 and request.trip_type == "round_trip")
                or len(day) < 2
                or end < 1140
            ):
                continue
            late = next(
                (
                    s
                    for s in reversed(day)
                    if _window(s.catalog_poi, "evening")
                    and parse_opening_hours(s.catalog_poi.opening_hours)[1] >= 1200
                ),
                None,
            )
            if late:
                pending[index] = late
                core = [s for s in day if s is not late]
                if len(core) == 1 and request.pace != "relaxed":
                    extra = next(
                        (
                            p
                            for p in bundle.ranked_pois
                            if p.poi_id not in original_ids and parse_opening_hours(p.opening_hours)
                        ),
                        None,
                    )
                    if extra:
                        core.append(_spec(extra, "visit", 90))
                        original_ids.add(extra.poi_id)
                days[index] = core

        # Keep a viable daytime core before reserving the evening and meals.
        if pending or errors or any(len(d) > high for d in days):
            core_days = [day[: 2 if errors else high] for day in days]
            # Keep a sight on every day and rerun all checks for a tighter budget.
            if not trial(core_days) and (not errors or not trial([day[:1] for day in days])):
                return initial

        # A single busy arrival day can exhaust the shared routing allowance.
        # Give the shortest full days a second stop first, without moving anchors.
        if request.days >= 3:
            def finish(index: int) -> str:
                return best.schedule_result.days[index].stops[-1].arrival_time or "23:59"

            for i in sorted(range(1, request.days - 1), key=finish):
                if len(days[i]) != 1 or i in pending or finish(i) >= "12:00":
                    continue
                if insert(i, "visit", 1, 90):
                    continue
                if (
                    request.cost_preferences.meals_per_person_per_day > 0
                    and to_minutes(request.constraints.day_start) <= 480
                ):
                    insert(i, "breakfast", 0, 40)

        for i in range(request.days):
            returning = i == request.days - 1 and request.trip_type == "round_trip"
            arrival = i == 0 and not base.same_place
            target = low if arrival or returning or request.pace == "relaxed" else high

            nearby = _cluster(days[i], center)
            if nearby != days[i]:
                trial([*days[:i], nearby, *days[i + 1 :]], shorter=True)

            def count(i=i):
                return sum(s.purpose in ("visit", "evening") for s in days[i])

            def available(i=i):
                finish = best.schedule_result.days[i].stops[-1].arrival_time
                return end - to_minutes(finish) if finish else 0

            def meal_room(i=i):
                return (
                    sum(bool(s.meal_slot) for s in days[i])
                    < request.cost_preferences.meals_per_person_per_day
                )

            # Pick a lunch boundary from the actual clock, keeping at least one morning sight.
            visits = [s for s in best.schedule_result.days[i].stops if s.kind == "poi"]
            boundary = next(
                (
                    j + 1
                    for j, s in enumerate(visits)
                    if s.departure_time and to_minutes(s.departure_time) >= 645
                ),
                len(visits),
            )
            if end >= 735 and meal_room():
                insert(i, "lunch", boundary, 75 if request.pace != "intensive" else 60)
            evening = (
                not returning
                and end >= 1140
                and count() < high
                and any(_window(p, "evening") for p in bundle.ranked_pois)
            )
            while count() < target - int(evening) and available() > 90:
                if not insert(i, "visit", len(days[i]), 90):
                    break
            if not returning and end >= 1110 and meal_room():
                insert(i, "dinner", len(days[i]), 60)
            if evening and available() > 90:
                insert(i, "evening", len(days[i]), 75)
            # Additional visits stay before dinner, never after a return anchor.
            if available() > 90 and count() < target:
                at = next(
                    (
                        j
                        for j, s in enumerate(days[i])
                        if s.meal_slot == "dinner" or s.purpose == "evening"
                    ),
                    len(days[i]),
                )
                insert(i, "visit", at, 75)
            long_wait = any(
                s.kind == "break" and s.visit_minutes > 90
                for s in best.schedule_result.days[i].stops
            )
            wants_cafe = "food" in request.interests or any(
                p.dining == "cafe" and p.preference_score > 0 for p in bundle.dining
            )
            if (available() > 90 or long_wait) and wants_cafe:
                at = next(
                    (
                        j
                        for j, s in enumerate(days[i])
                        if s.meal_slot == "dinner" or s.purpose == "evening"
                    ),
                    len(days[i]),
                )
                insert(i, "cafe", at, 40)
            if (
                meal_room()
                and not any(s.meal_slot == "breakfast" for s in days[i])
                and available() > 90
                and to_minutes(request.constraints.day_start) <= 480
            ):
                insert(i, "breakfast", 0, 40)
    except ApiError:
        # Optional lookups must not discard previously accepted improvements.
        if extra or (matrix and request.days >= 3):
            return best
    if (
        not errors
        and pending
        and not original_ids.issubset({poi.poi_id for poi in best.schedule_result.scheduled_pois})
    ):
        return initial
    return best
