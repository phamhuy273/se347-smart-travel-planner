"""Place/POI/route catalog port for /api/v2 and its development fixture.

The fixture reads app/data/dev_fixture/*.json. Every value it returns is labelled as
synthetic development data; it is never a fallback for a failing live provider.
"""

import json
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Protocol

from app.core.errors import LocationNeedsClarification, OutsideVietnam, ProviderNotConfigured
from app.models.contracts_v2 import (
    Capability,
    ConcreteMode,
    MinuteRange,
    ModeCapability,
    PlaceQueryV2,
    ResolvedPlaceV2,
    SourceRefV2,
)

FIXTURE_DIR = Path(__file__).resolve().parent.parent / "data" / "dev_fixture"
INTERCITY_MODES: tuple[ConcreteMode, ...] = ("car", "motorbike", "coach", "train", "flight", "walk")
LOCAL_MODES: tuple[ConcreteMode, ...] = ("car", "motorbike", "walk")

SOURCE_GEO = "S-FX-GEO"
SOURCE_POI = "S-FX-POI"
SOURCE_ROUTE = "S-FX-ROUTE"


@dataclass(frozen=True)
class CatalogPoi:
    poi_id: str
    name: str
    coordinates: tuple[float, float]
    categories: tuple[str, ...]
    visit_minutes_range: MinuteRange
    source_ids: tuple[str, ...]
    # Public timing assumption when the range is a policy estimate, not provider evidence.
    visit_minutes_note: str | None = None
    opening_hours: str | None = None
    dining: str | None = None
    preference_score: int = 0  # Only set on request-local copies after discovery.


@dataclass(frozen=True)
class RouteEstimate:
    distance_meters: int
    duration_minutes: MinuteRange
    source_ids: tuple[str, ...]
    route_polyline: str | None = None


class PlaceCatalog(Protocol):
    data_mode: str

    def capabilities(self) -> tuple[list[ModeCapability], list[ModeCapability]]: ...

    def search(self, query: str, *, limit: int) -> list[ResolvedPlaceV2]: ...

    def resolve(self, query: PlaceQueryV2, *, field: str) -> ResolvedPlaceV2: ...

    def list_pois(self, place_id: str) -> list[CatalogPoi]: ...

    def intercity_route(self, from_id: str, to_id: str, mode: str) -> RouteEstimate | None: ...

    def local_route(self, place_id: str, mode: str) -> RouteEstimate | None: ...

    def sources(self, source_ids: set[str]) -> list[SourceRefV2]: ...


def normalize(text: str) -> str:
    """Casefold and strip Vietnamese diacritics so 'ninh binh' matches 'Ninh Bình'."""
    text = text.strip().casefold().replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", text)
    return " ".join("".join(ch for ch in decomposed if not unicodedata.combining(ch)).split())


class UnconfiguredLiveCatalog:
    """Fail closed until a tested live adapter exists; capabilities report nothing supported."""

    data_mode = "live"

    def capabilities(self):
        return (
            [ModeCapability(mode=mode, capability="unavailable") for mode in INTERCITY_MODES],
            [ModeCapability(mode=mode, capability="unavailable") for mode in LOCAL_MODES],
        )

    def search(self, query, *, limit):
        raise ProviderNotConfigured()

    def resolve(self, query, *, field):
        raise ProviderNotConfigured()

    def list_pois(self, place_id):
        raise ProviderNotConfigured()

    def intercity_route(self, from_id, to_id, mode):
        raise ProviderNotConfigured()

    def local_route(self, place_id, mode):
        raise ProviderNotConfigured()

    def sources(self, source_ids):
        raise ProviderNotConfigured()


@cache
def _load(name: str) -> dict:
    return json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))


class FixtureCatalog:
    """Deterministic development catalog backed by app/data/dev_fixture (or a custom dir)."""

    data_mode = "fixture"

    def __init__(self, *, fixture_dir: Path | None = None) -> None:
        if fixture_dir is None:
            places = _load("places.json")
            pois_data = _load("pois.json")
            routes = _load("routes.json")
        else:
            places = json.loads((fixture_dir / "places.json").read_text(encoding="utf-8"))
            pois_data = json.loads((fixture_dir / "pois.json").read_text(encoding="utf-8"))
            routes = json.loads((fixture_dir / "routes.json").read_text(encoding="utf-8"))

        self._places: dict[str, dict] = {p["place_id"]: p for p in places["places"]}
        self._outside = {normalize(name) for name in places["outside_vietnam"]}
        self._pois = pois_data["pois_by_place"]
        self._intercity: dict[tuple[str, str, str], dict] = {}
        for route in routes["intercity"]:
            self._intercity[(route["from"], route["to"], route["mode"])] = route
            if route.get("bidirectional"):
                self._intercity[(route["to"], route["from"], route["mode"])] = route
        self._local = {k: v for k, v in routes["local_area"].items() if not k.startswith("_")}
        self._retrieved_at = datetime.now(UTC)

    # --- capabilities ---

    def capabilities(self) -> tuple[list[ModeCapability], list[ModeCapability]]:
        intercity_with_data = {mode for (_, _, mode) in self._intercity}
        local_with_data = {mode for modes in self._local.values() for mode in modes}

        def capability(mode: str, available: set[str]) -> Capability:
            # "supported" only means some fixture pair has data, not every pair.
            return "supported" if mode in available else "unavailable"

        return (
            [ModeCapability(mode=m, capability=capability(m, intercity_with_data))
             for m in INTERCITY_MODES],
            [ModeCapability(mode=m, capability=capability(m, local_with_data))
             for m in LOCAL_MODES],
        )

    # --- places ---

    def _to_resolved(self, record: dict) -> ResolvedPlaceV2:
        return ResolvedPlaceV2(
            place_id=record["place_id"],
            name=record["name"],
            province=record["province"],
            coordinates=tuple(record["coordinates"]),
            source_ids=[SOURCE_GEO],
        )

    def _names(self, record: dict) -> set[str]:
        return {normalize(record["name"]), *(normalize(a) for a in record["aliases"])}

    def search(self, query: str, *, limit: int) -> list[ResolvedPlaceV2]:
        needle = normalize(query)
        matches = [
            record
            for record in self._places.values()
            if any(needle in name for name in self._names(record))
            or needle in normalize(record["province"])
        ]
        return [self._to_resolved(record) for record in matches[:limit]]

    def resolve(self, query: PlaceQueryV2, *, field: str) -> ResolvedPlaceV2:
        needle = normalize(query.query)
        if needle in self._outside:
            raise OutsideVietnam(field)
        matches = [r for r in self._places.values() if needle in self._names(r)]
        if query.province:
            province = normalize(query.province)
            matches = [r for r in matches if normalize(r["province"]) == province]
        if len(matches) == 1:
            return self._to_resolved(matches[0])
        # Never pick the first hit: several matches (or none) means the user must clarify.
        candidates = matches or [
            r for r in self._places.values() if any(needle in name for name in self._names(r))
        ]
        suggestions = [
            {
                "query": record["name"],
                "province": record["province"],
                "label": record.get("label", f"{record['name']}, {record['province']}"),
            }
            for record in candidates
        ]
        raise LocationNeedsClarification(field, query.query, suggestions)

    # --- POIs and routes ---

    def list_pois(self, place_id: str) -> list[CatalogPoi]:
        return [
            CatalogPoi(
                poi_id=poi["poi_id"],
                name=poi["name"],
                coordinates=tuple(poi["coordinates"]),
                categories=tuple(poi["categories"]),
                visit_minutes_range=MinuteRange(
                    lower=poi["visit_minutes"], upper=poi["visit_minutes"]
                ),
                source_ids=(SOURCE_POI,),
                opening_hours=poi.get("opening_hours"),
            )
            for poi in self._pois.get(place_id, [])
        ]

    @staticmethod
    def _estimate(record: dict) -> RouteEstimate:
        return RouteEstimate(
            distance_meters=record["distance_meters"],
            duration_minutes=MinuteRange(**record["duration_minutes"]),
            source_ids=(SOURCE_ROUTE,),
        )

    def intercity_route(self, from_id: str, to_id: str, mode: str) -> RouteEstimate | None:
        record = self._intercity.get((from_id, to_id, mode))
        return self._estimate(record) if record else None

    def local_route(self, place_id: str, mode: str) -> RouteEstimate | None:
        record = self._local.get(place_id, {}).get(mode)
        return self._estimate(record) if record else None

    def sources(self, source_ids: set[str]) -> list[SourceRefV2]:
        catalog = {
            SOURCE_GEO: (
                "geocoding",
                "Địa danh và tọa độ xấp xỉ tự dựng để phát triển; không phải geocode trực tiếp.",
            ),
            SOURCE_POI: (
                "poi",
                "POI tổng hợp tự dựng để thử; không khẳng định địa điểm thực hoặc giờ mở cửa.",
            ),
            SOURCE_ROUTE: (
                "route",
                "Thời gian/quãng đường tự dựng để thử; không phải định tuyến hay lịch vận tải.",
            ),
        }
        return [
            SourceRefV2(
                id=source_id,
                provider="dev-fixture",
                kind=catalog[source_id][0],
                retrieved_at=self._retrieved_at,
                attribution=catalog[source_id][1],
                provenance_mode="snapshot",
            )
            for source_id in sorted(source_ids)
            if source_id in catalog
        ]
