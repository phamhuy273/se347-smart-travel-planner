"""Replaceable place provider; fixture data is deliberately non-production."""

from datetime import UTC, datetime
from typing import Protocol

from app.core.errors import LocationAmbiguous, OutsideVietnam, ProviderNotConfigured
from app.models.contracts import PlaceQuery, PoiCandidate, ResolvedPlace, SourceRef


class PlacesProvider(Protocol):
    def resolve(self, query: PlaceQuery, *, field: str) -> tuple[ResolvedPlace, SourceRef]: ...

    def search(self, query: str, *, limit: int) -> tuple[list[ResolvedPlace], list[SourceRef]]: ...

    def list_pois(
        self, destination: ResolvedPlace
    ) -> tuple[list[PoiCandidate], list[SourceRef]]: ...


class UnconfiguredLiveProvider:
    """Fail closed until a real HeiGIT adapter has its own tested implementation."""

    def resolve(self, query: PlaceQuery, *, field: str) -> tuple[ResolvedPlace, SourceRef]:
        raise ProviderNotConfigured()

    def search(self, query: str, *, limit: int) -> tuple[list[ResolvedPlace], list[SourceRef]]:
        raise ProviderNotConfigured()

    def list_pois(self, destination: ResolvedPlace) -> tuple[list[PoiCandidate], list[SourceRef]]:
        raise ProviderNotConfigured()


# Deliberately tiny, approximate, and not an assertion about present-day POI availability.
_FIXTURE_PLACES: dict[str, tuple[str, str, tuple[float, float]]] = {
    "hà nội": ("Hà Nội", "Hà Nội", (105.8342, 21.0278)),
    "ninh bình": ("Ninh Bình", "Ninh Bình", (105.9750, 20.2539)),
    "đà nẵng": ("Đà Nẵng", "Đà Nẵng", (108.2022, 16.0544)),
    "hội an": ("Hội An", "Quảng Nam", (108.3380, 15.8794)),
    "thành phố hồ chí minh": (
        "Thành phố Hồ Chí Minh",
        "Thành phố Hồ Chí Minh",
        (106.7009, 10.7769),
    ),
}


class FixturePlacesProvider:
    """Small deterministic development/test fixture, never a live data fallback."""

    @staticmethod
    def _source(source_id: str, kind: str) -> SourceRef:
        return SourceRef(
            id=source_id,
            provider="test-fixture",
            kind=kind,
            retrieved_at=datetime.now(UTC),
            license_or_attribution="Synthetic development fixture; not live travel data",
        )

    def resolve(self, query: PlaceQuery, *, field: str) -> tuple[ResolvedPlace, SourceRef]:
        key = query.query.casefold()
        if key in ("paris", "london", "tokyo"):
            raise OutsideVietnam(field)
        record = _FIXTURE_PLACES.get(key)
        if record is None or (query.province and query.province.casefold() != record[1].casefold()):
            raise LocationAmbiguous(field)
        source_id = f"fixture-place-{key.replace(' ', '-')}"
        return (
            ResolvedPlace(
                name=record[0], province=record[1], coordinates=record[2], source_id=source_id
            ),
            self._source(source_id, "geocoding"),
        )

    def search(self, query: str, *, limit: int) -> tuple[list[ResolvedPlace], list[SourceRef]]:
        matches = [
            self.resolve(PlaceQuery(query=name), field="q")
            for name in _FIXTURE_PLACES
            if query.casefold() in name
        ][:limit]
        return [place for place, _ in matches], [source for _, source in matches]

    def list_pois(self, destination: ResolvedPlace) -> tuple[list[PoiCandidate], list[SourceRef]]:
        # These are synthetic test labels, intentionally not claims about real places.
        if destination.name == "Hội An":
            return [], []
        source_id = f"fixture-poi-{destination.name.casefold().replace(' ', '-')}"
        candidate = PoiCandidate(
            id=source_id,
            name=f"Fixture POI near {destination.name}",
            coordinates=destination.coordinates,
            categories=["culture"],
            source_id=source_id,
        )
        return [candidate], [self._source(source_id, "poi")]
