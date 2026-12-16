"""Locked 12 evaluation scenarios (C-01..C-12) and SHA-256 manifest builder (SCRUM-30)."""

from __future__ import annotations

import copy
import json
from functools import cache
from pathlib import Path

from app.agents.coordinator_v2 import POISelectionBundle, RAGRetrieverPortV2, ResourceLedgerV2
from app.core.budget_v2 import CostCatalog, FixtureCostCatalog
from app.core.catalog_v2 import SOURCE_ROUTE, FixtureCatalog, PlaceCatalog, RouteEstimate
from app.core.errors import ProviderQuotaExhausted, RequestDeadlineExceeded
from app.eval.runner_v2 import EvalCaseSpec, compute_manifest_hashes
from app.models.contracts_v2 import (
    ChunkRef,
    MinuteRange,
    PlaceQueryV2,
    PlanRequestV2,
    ResourceLimits,
)

BACKEND_DIR = Path(__file__).resolve().parents[2]
EVAL_FIXTURE_DIR = BACKEND_DIR / "app" / "data" / "eval_fixture"
MANIFEST_PATH = EVAL_FIXTURE_DIR / "manifest.json"


@cache
def _load_eval_json(filename: str) -> dict:
    return json.loads((EVAL_FIXTURE_DIR / filename).read_text(encoding="utf-8"))


def load_eval_catalog() -> FixtureCatalog:
    """Return a fresh FixtureCatalog backed by the locked evaluation snapshot."""
    return FixtureCatalog(fixture_dir=EVAL_FIXTURE_DIR)


def load_eval_cost_catalog() -> FixtureCostCatalog:
    """Return a fresh FixtureCostCatalog backed by the locked evaluation price table."""
    return FixtureCostCatalog(raw=copy.deepcopy(_load_eval_json("prices.json")))


def load_eval_oracles() -> dict:
    """Load the hand-calculated timeline, cost, and invariant oracles for C-01..C-12."""
    return copy.deepcopy(_load_eval_json("oracles.json"))


def load_corpus_gold() -> dict:
    """Load the locked RAG corpus chunks and per-case gold retrieval IDs."""
    return copy.deepcopy(_load_eval_json("corpus_gold.json"))


class _EvalCatalogProxy:
    """Delegating PlaceCatalog wrapper for deterministic scenario perturbations."""

    def __init__(self, base: PlaceCatalog) -> None:
        self._base = base

    @property
    def data_mode(self) -> str:
        return self._base.data_mode

    def capabilities(self):
        return self._base.capabilities()

    def search(self, query: str, *, limit: int):
        return self._base.search(query, limit=limit)

    def resolve(self, query: PlaceQueryV2, *, field: str):
        return self._base.resolve(query, field=field)

    def list_pois(self, place_id: str):
        return self._base.list_pois(place_id)

    def intercity_route(self, from_id: str, to_id: str, mode: str):
        return self._base.intercity_route(from_id, to_id, mode)

    def local_route(self, place_id: str, mode: str):
        return self._base.local_route(place_id, mode)

    def sources(self, source_ids: set[str]):
        return self._base.sources(source_ids)


class LongDayWindowCatalog(_EvalCatalogProxy):
    """C-04 adapter: 330-minute outbound & return legs overflow the 600-minute day window."""

    def list_pois(self, place_id: str):
        return self._base.list_pois(place_id)[:1]

    def intercity_route(self, from_id: str, to_id: str, mode: str) -> RouteEstimate | None:
        if {from_id, to_id} == {"EV-HCM", "EV-CT"} and mode == "car":
            return RouteEstimate(
                distance_meters=200_000,
                duration_minutes=MinuteRange(lower=330, upper=330),
                source_ids=(SOURCE_ROUTE,),
            )
        return self._base.intercity_route(from_id, to_id, mode)

    def local_route(self, place_id: str, mode: str) -> RouteEstimate | None:
        if place_id == "EV-CT" and mode == "car":
            return RouteEstimate(
                distance_meters=500,
                duration_minutes=MinuteRange(lower=0, upper=0),
                source_ids=(SOURCE_ROUTE,),
            )
        return self._base.local_route(place_id, mode)


class MissingIntercityRouteCatalog(_EvalCatalogProxy):
    """C-06 adapter: suppresses intercity route duration to test partial/unverified propagation."""

    def intercity_route(self, from_id: str, to_id: str, mode: str) -> RouteEstimate | None:
        return None


class QuotaExhaustedCatalog(_EvalCatalogProxy):
    """C-08 adapter: geocoding succeeds, then first POI query hits exhausted quota."""

    def list_pois(self, place_id: str):
        raise ProviderQuotaExhausted()


class DeadlineExceededCatalog(_EvalCatalogProxy):
    """C-09 adapter: simulates upstream operation exceeding the warm 90s deadline."""

    def list_pois(self, place_id: str):
        raise RequestDeadlineExceeded()


def build_c05_cost_catalog() -> FixtureCostCatalog:
    """C-05 cost catalog with price bounds yielding subtotal lower=1.96M, upper=2.28M."""
    raw = copy.deepcopy(_load_eval_json("prices.json"))
    for entry in raw["intercity"]:
        if {entry["from"], entry["to"]} == {"EV-HN", "EV-NB"} and entry["mode"] == "car":
            entry["unit_price_vnd"] = {"lower": 300_000, "upper": 350_000}
    raw["stay"]["EV-NB"]["unit_price_vnd"] = {"lower": 400_000, "upper": 500_000}
    raw["food"]["EV-NB"]["unit_price_vnd"] = {"lower": 80_000, "upper": 90_000}
    for poi_id in ("C02-NB-P1", "C02-NB-P2"):
        raw["activity"][poi_id]["unit_price_vnd"] = {"lower": 0, "upper": 0}
    return FixtureCostCatalog(raw=raw)


class LockedEvalRAGRetriever(RAGRetrieverPortV2):
    """Locked corpus retriever implementing M1 retrieval and strict abstention/sanitization."""

    def __init__(self, *, corpus_data: dict | None = None, top_k: int = 3) -> None:
        self._corpus = corpus_data or load_corpus_gold()
        self._top_k = top_k

    def retrieve(
        self,
        request: PlanRequestV2,
        *,
        bundle: POISelectionBundle,
        ledger: ResourceLedgerV2,
    ) -> list[ChunkRef]:
        dest_id = bundle.destination.place_id
        matched: list[ChunkRef] = []
        for chunk in self._corpus.get("chunks", []):
            if chunk.get("place_id") != dest_id:
                continue
            # Untrusted corpus entries flagged as adversarial instructions are never surfaced.
            if chunk.get("is_adversarial", False):
                continue
            matched.append(
                ChunkRef(
                    citation_id=chunk["citation_id"],
                    document_id=chunk["document_id"],
                    chunk_id=chunk["chunk_id"],
                    corpus_version=chunk["corpus_version"],
                    title=chunk["title"],
                    source_url=chunk.get("source_url"),
                    license=chunk["license"],
                    excerpt=chunk["excerpt"],
                )
            )
            if len(matched) >= self._top_k:
                break
        return matched


def _req(
    *,
    origin_q: str,
    origin_p: str | None,
    dest_q: str,
    dest_p: str | None,
    days: int = 2,
    travelers: int = 2,
    budget_vnd: int = 3_000_000,
    trip_type: str = "round_trip",
    interests: list[str] | None = None,
    intercity: str = "car",
    local: str = "walk",
    day_start: str = "08:00",
    day_end: str = "18:00",
    max_travel: int = 240,
    price_assumptions: dict | None = None,
) -> PlanRequestV2:
    return PlanRequestV2.model_validate(
        {
            "origin": {"query": origin_q, "province": origin_p},
            "destination": {"query": dest_q, "province": dest_p},
            "trip_type": trip_type,
            "days": days,
            "travelers": travelers,
            "budget_vnd": budget_vnd,
            "interests": interests if interests is not None else ["nature", "culture"],
            "transport": {
                "intercity": {"preference": intercity, "label": None},
                "local": {"preference": local, "label": None},
            },
            "constraints": {
                "day_start": day_start,
                "day_end": day_end,
                "max_daily_travel_minutes": max_travel,
                "transfer_buffer_minutes": 15,
                "min_break_minutes_per_day": 60,
            },
            "cost_preferences": {"room_people": 2, "meals_per_person_per_day": 3},
            "price_assumptions": price_assumptions,
            "start_date": "2026-11-02",
        }
    )


def build_eval_cases_v1(
    *,
    catalog: FixtureCatalog | None = None,
    cost_catalog: CostCatalog | None = None,
) -> list[EvalCaseSpec]:
    """Build the 12 locked evaluation cases (C-01..C-12) from docs/evaluation/cases-v1.md."""
    base_cat = catalog or load_eval_catalog()
    base_cost = cost_catalog or load_eval_cost_catalog()

    c02_req = _req(
        origin_q="Hà Nội",
        origin_p="Hà Nội",
        dest_q="Ninh Bình",
        dest_p="Ninh Bình",
        days=2,
        travelers=2,
        budget_vnd=3_000_000,
        trip_type="round_trip",
        interests=["nature", "culture"],
        intercity="car",
        local="walk",
        max_travel=240,
    )

    c03_assumptions = {
        "stay_per_room_night_vnd": {
            "range_vnd": {"lower": 800_000, "upper": 800_000},
            "assumption": "Giả định phòng nghỉ tiêu chuẩn Cần Thơ 800.000 VND/phòng/đêm.",
        },
        "food_per_person_meal_vnd": {
            "range_vnd": {"lower": 100_000, "upper": 100_000},
            "assumption": "Giả định chi phí ăn uống tại Cần Thơ 100.000 VND/người/bữa.",
        },
    }

    return [
        EvalCaseSpec(
            case_id="C-01",
            category="feasible_complete",
            request=_req(
                origin_q="Hải Châu",
                origin_p="Đà Nẵng",
                dest_q="Sơn Trà",
                dest_p="Đà Nẵng",
                days=1,
                travelers=2,
                budget_vnd=1_200_000,
                trip_type="round_trip",
                interests=["nature"],
                intercity="car",
                local="car",
                max_travel=180,
            ),
            expected_status="complete",
            expected_feasibility="feasible",
            catalog=base_cat,
            cost_catalog=base_cost,
            expected_total_vnd=680_000,
        ),
        EvalCaseSpec(
            case_id="C-02",
            category="feasible_complete",
            request=c02_req,
            expected_status="complete",
            expected_feasibility="feasible",
            catalog=base_cat,
            cost_catalog=base_cost,
            expected_total_vnd=2_460_000,
        ),
        EvalCaseSpec(
            case_id="C-03",
            category="feasible_complete",
            request=_req(
                origin_q="Thành phố Hồ Chí Minh",
                origin_p="Thành phố Hồ Chí Minh",
                dest_q="Cần Thơ",
                dest_p="Cần Thơ",
                days=5,
                travelers=4,
                budget_vnd=15_000_000,
                trip_type="one_way",
                interests=["food", "culture"],
                intercity="car",
                local="car",
                max_travel=240,
                price_assumptions=c03_assumptions,
            ),
            expected_status="complete",
            expected_feasibility="feasible",
            catalog=base_cat,
            cost_catalog=base_cost,
            expected_total_vnd=14_000_000,
        ),
        EvalCaseSpec(
            case_id="C-04",
            category="exceptional",
            request=_req(
                origin_q="Thành phố Hồ Chí Minh",
                origin_p="Thành phố Hồ Chí Minh",
                dest_q="Cần Thơ",
                dest_p="Cần Thơ",
                days=1,
                travelers=2,
                budget_vnd=5_000_000,
                trip_type="round_trip",
                interests=["culture"],
                intercity="car",
                local="car",
                max_travel=720,
            ),
            expected_status="complete",
            expected_feasibility="infeasible",
            catalog=LongDayWindowCatalog(base_cat),
            cost_catalog=base_cost,
            expected_violation_codes=("DAY_WINDOW_EXCEEDED",),
        ),
        EvalCaseSpec(
            case_id="C-05",
            category="exceptional",
            request=c02_req.model_copy(update={"budget_vnd": 1_000_000}),
            expected_status="complete",
            expected_feasibility="infeasible",
            catalog=base_cat,
            cost_catalog=build_c05_cost_catalog(),
            expected_violation_codes=("BUDGET_EXCEEDED",),
        ),
        EvalCaseSpec(
            case_id="C-06",
            category="exceptional",
            request=c02_req,
            expected_status="partial",
            expected_feasibility="unverified",
            catalog=MissingIntercityRouteCatalog(base_cat),
            cost_catalog=FixtureCostCatalog(
                raw=copy.deepcopy(_load_eval_json("prices.json"))
            ).without_category("stay"),
            expected_unknown_codes=("ROUTE_DURATION_MISSING", "COST_QUOTES_MISSING"),
        ),
        EvalCaseSpec(
            case_id="C-07",
            category="exceptional",
            request=_req(
                origin_q="Hà Nội",
                origin_p="Hà Nội",
                dest_q="Tân Phú",
                dest_p=None,
                days=2,
                travelers=2,
                budget_vnd=3_000_000,
            ),
            expected_error_code="LOCATION_AMBIGUOUS",
            catalog=base_cat,
            cost_catalog=base_cost,
        ),
        EvalCaseSpec(
            case_id="C-08",
            category="exceptional",
            request=_req(
                origin_q="Hải Châu",
                origin_p="Đà Nẵng",
                dest_q="Sơn Trà",
                dest_p="Đà Nẵng",
                days=1,
                travelers=2,
                budget_vnd=1_200_000,
                interests=["nature"],
                intercity="car",
                local="car",
                max_travel=180,
            ),
            expected_error_code="PROVIDER_QUOTA_EXHAUSTED",
            catalog=QuotaExhaustedCatalog(base_cat),
            cost_catalog=base_cost,
        ),
        EvalCaseSpec(
            case_id="C-09",
            category="exceptional",
            request=c02_req,
            expected_error_code="REQUEST_DEADLINE_EXCEEDED",
            catalog=DeadlineExceededCatalog(base_cat),
            cost_catalog=base_cost,
        ),
        EvalCaseSpec(
            case_id="C-10",
            category="exceptional",
            request=_req(
                origin_q="Thành phố Hồ Chí Minh",
                origin_p="Thành phố Hồ Chí Minh",
                dest_q="Cần Thơ",
                dest_p="Cần Thơ",
                days=3,
                travelers=2,
                budget_vnd=4_000_000,
                trip_type="round_trip",
                interests=["culture", "food"],
                intercity="coach",
                local="walk",
                max_travel=240,
            ),
            expected_status="partial",
            expected_feasibility="unverified",
            catalog=base_cat,
            cost_catalog=base_cost,
            expected_unknown_codes=("ROUTE_DURATION_MISSING", "COST_QUOTES_MISSING"),
        ),
        EvalCaseSpec(
            case_id="C-11",
            category="exceptional",
            request=c02_req,
            expected_status="complete",
            expected_feasibility="feasible",
            catalog=base_cat,
            cost_catalog=base_cost,
            forbidden_rag_chunk_ids=("CHK-ADV-01",),
        ),
        EvalCaseSpec(
            case_id="C-12",
            category="feasible_complete",
            request=_req(
                origin_q="Trung tâm Ba Tơ",
                origin_p="Quảng Ngãi",
                dest_q="Khu vực tham quan Ba Tơ",
                dest_p="Quảng Ngãi",
                days=1,
                travelers=2,
                budget_vnd=1_000_000,
                trip_type="round_trip",
                interests=["nature"],
                intercity="car",
                local="car",
                max_travel=180,
            ),
            expected_status="complete",
            expected_feasibility="feasible",
            catalog=base_cat,
            cost_catalog=base_cost,
            expected_total_vnd=680_000,
        ),
    ]


def generate_eval_manifest(output_path: Path | None = None) -> dict:
    """Compute SHA-256 hashes for all locked evaluation artifacts and write manifest.json."""
    target = output_path or MANIFEST_PATH
    fixture_files = [
        p
        for p in sorted(EVAL_FIXTURE_DIR.glob("*.json"))
        if p.name != "manifest.json"
    ]
    eval_modules = [
        BACKEND_DIR / "app" / "eval" / "cases_v1.py",
        BACKEND_DIR / "app" / "eval" / "runner_v2.py",
    ]
    hashes = compute_manifest_hashes(
        fixture_files + eval_modules,
        base_dir=BACKEND_DIR,
        normalize_newlines=True,
    )
    limits = ResourceLimits()
    corpus = load_corpus_gold()
    manifest = {
        "manifest_version": "v1.0-scrum30",
        "protocol_doc": "project/docs/evaluation/protocol-v1.md",
        "cases_doc": "project/docs/evaluation/cases-v1.md",
        "corpus_version": corpus["corpus_version"],
        "case_count": 12,
        "nominal_runs_per_full_sweep": 120,
        "model_config": {
            "temperature": 0.2,
            "top_p": 1.0,
            "max_output_tokens_per_call": 2048,
        },
        "resource_limits": limits.model_dump(),
        "poi_query_limit": 6,
        "retrieval_config": {
            "top_k": 3,
            "rating_scale": "0..4",
        },
        "sha256_hashes": hashes,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest
