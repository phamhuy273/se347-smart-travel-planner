"""Directed scooter routes. Use a separate HTTP client without provider secrets."""

import math
import threading
import time

from app.core.budget import current_budget
from app.core.catalog_v2 import RouteEstimate
from app.core.errors import ProviderQuotaExhausted, ProviderTimeout, ProviderUnavailable
from app.models.contracts_v2 import MinuteRange

DEMO = "https://valhalla1.openstreetmap.de"
SOURCE = "S-VALHALLA-SCOOTER"
_lock = threading.Lock()
_next_call = 0.0


def _pace_demo():
    global _next_call
    with _lock:
        time.sleep(max(0, _next_call - time.monotonic()))
        _next_call = time.monotonic() + 1.1


class ScooterRouter:
    def __init__(self, http, url):
        self.http = http
        self.url = url.rstrip("/")

    def route(self, start, end):
        cache = current_budget().cache
        key = ("scooter", start, end)
        if key in cache:
            return cache[key]
        if cache.get("scooter_offline"):
            return None
        cache[key] = None
        if self.url == DEMO:
            _pace_demo()
        try:
            reply = self.http.request(
                "route",
                "POST",
                self.url + "/route",
                json={
                    "locations": [{"lon": x, "lat": y} for x, y in (start, end)],
                    "costing": "motor_scooter",
                    "units": "kilometers",
                    "directions_type": "none",
                },
                accept_status=frozenset({400, 404}),
            )
            if not reply.is_success:
                return None
            summary = reply.json()["trip"]["summary"]
            length, seconds = float(summary["length"]), float(summary["time"])
            if not (0 <= length < math.inf and 0 <= seconds < math.inf):
                return None
            if start != end and (not seconds or not length):
                return None
            result = RouteEstimate(
                distance_meters=round(length * 1000),
                duration_minutes=MinuteRange(
                    lower=math.floor(seconds / 60), upper=math.ceil(seconds / 60)
                ),
                source_ids=(SOURCE,),
            )
        except (ProviderUnavailable, ProviderQuotaExhausted, ProviderTimeout):
            cache["scooter_offline"] = True
            return None
        except (KeyError, ValueError, TypeError, OverflowError):
            return None
        cache[key] = result
        return result
