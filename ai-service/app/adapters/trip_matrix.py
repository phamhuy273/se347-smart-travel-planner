"""Bounded ORS matrix lookup and optional geometry for the accepted local legs."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from app.adapters.http import json_body
from app.core.budget import current_budget
from app.core.catalog_v2 import RouteEstimate
from app.core.errors import ApiError
from app.models.contracts_v2 import ItineraryDayV2, MinuteRange

if TYPE_CHECKING:
    from app.adapters.http import ProviderHttp

Point = tuple[float, float]


def load_pairs(
    http: ProviderHttp, base: str, profile: str, points: list[Point], source: str
) -> None:
    """Publish only valid directed pairs. Missing cells remain eligible for Directions."""
    budget = current_budget()
    if (
        len(points) < 2
        or len(points) > 48
        or budget.remaining_seconds() < 20
        or budget.external_http_calls + 6 >= budget.limits.external_http_calls
    ):
        return
    try:
        response = http.request(
            "route",
            "POST",
            f"{base}/openrouteservice/v2/matrix/{profile}",
            json={"locations": points, "metrics": ["duration", "distance"]},
        )
        body = json_body(response)
        times, distances = body["durations"], body["distances"]
        size = len(points)
        if any(
            len(table) != size or any(len(row) != size for row in table)
            for table in (times, distances)
        ):
            return
        pairs = {}
        for i, start in enumerate(points):
            for j, end in enumerate(points):
                seconds, meters = times[i][j], distances[i][j]
                if i == j or not all(
                    type(n) in (int, float) and math.isfinite(n) and n > 0
                    for n in (seconds, meters)
                ):
                    continue
                pairs["matrix", profile, start, end] = RouteEstimate(
                    distance_meters=round(meters),
                    duration_minutes=MinuteRange(
                        lower=math.floor(seconds / 60), upper=math.ceil(seconds / 60)
                    ),
                    source_ids=(source,),
                )
        if pairs:
            budget.cache.update(pairs)
            budget.cache["matrix_profile"] = profile
    except (ApiError, KeyError, TypeError, ValueError, OverflowError):
        return


def encode_line(coords: list[list[float]]) -> str:
    """Convert ORS GeoJSON lon/lat to the precision-5 polyline expected by Leaflet."""
    last = [0, 0]
    output = []
    for point in coords:
        for axis, value in enumerate((point[1], point[0])):
            if not math.isfinite(value) or abs(value) > (90 if axis == 0 else 180):
                raise ValueError("invalid coordinate")
            here = round(value * 100_000)
            delta = here - last[axis]
            last[axis] = here
            n = ~(delta << 1) if delta < 0 else delta << 1
            while n >= 32:
                output.append(chr(63 + (32 | (n & 31))))
                n >>= 5
            output.append(chr(n + 63))
    return "".join(output)


def draw_days(http: ProviderHttp, base: str, days: list[ItineraryDayV2]) -> None:
    """Batch one polyline per day. Geometry never changes validated time or cost."""
    budget = current_budget()
    profile = budget.cache.get("matrix_profile")
    if not profile:
        return
    for day in days:
        if (
            budget.remaining_seconds() < 7
            or budget.external_http_calls + 2 > budget.limits.external_http_calls
        ):
            break
        coords = {s.stop_id: s.coordinates for s in day.stops}
        for stop in day.stops:
            if stop.location_ref_stop_id:
                coords[stop.stop_id] = coords.get(stop.location_ref_stop_id)
        legs = [leg for leg in day.legs if leg.scope == "local" and leg.distance_meters]
        if not legs or all(leg.route_polyline for leg in legs):
            continue
        path = [coords.get(legs[0].from_stop_id), *(coords.get(leg.to_stop_id) for leg in legs)]
        if any(a is None or coords.get(leg.from_stop_id) != a for a, leg in zip(path, legs)):
            continue
        try:
            res = http.request(
                "route",
                "POST",
                f"{base}/openrouteservice/v2/directions/{profile}/geojson",
                json={"coordinates": path, "instructions": False},
            )
            feature = json_body(res)["features"][0]
            geometry = feature["geometry"]["coordinates"]
            cuts = feature["properties"]["way_points"]
            if len(cuts) != len(path) or any(type(n) is not int for n in cuts):
                continue
            for leg, start, end in zip(legs, cuts, cuts[1:]):
                if not leg.route_polyline and 0 <= start < end < len(geometry):
                    line = encode_line(geometry[start : end + 1])
                    if 4 <= len(line) <= 500_000:
                        leg.route_polyline = line
        except (ApiError, KeyError, IndexError, TypeError, ValueError, OverflowError):
            break
