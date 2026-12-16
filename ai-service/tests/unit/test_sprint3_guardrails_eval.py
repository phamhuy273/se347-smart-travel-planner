"""Unit and integration tests for SCRUM-26: Admission Control, H/L/M0/M1 & Eval Runner."""

from __future__ import annotations

import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agents.coordinator_v2 import (
    MAX_POI_QUERIES,
    CoordinatorPlanServiceV2,
    POISelectionBundle,
    ResourceLedgerV2,
)
from app.config import Settings
from app.core.admission_v2 import PlanAdmissionController
from app.core.budget_v2 import FixtureCostCatalog
from app.core.catalog_v2 import FixtureCatalog
from app.core.errors import ProviderQuotaExhausted, RequestLimitReached
from app.core.timeline_v2 import DayScheduler, TimelineScheduleResult
from app.eval.runner_v2 import (
    EvalCaseSpec,
    EvaluationRunnerV2,
    build_interleaved_schedule,
    compute_manifest_hashes,
)
from app.main import create_app
from app.models.contracts_v2 import (
    ChunkRef,
    PlanRequestV2,
    PlanResponseV2,
    RepairRequestV2,
    ResourceLimits,
)


def make_v2_request(**overrides) -> PlanRequestV2:
    base = {
        "origin": {"query": "Hà Nội", "province": "Hà Nội"},
        "destination": {"query": "Ninh Bình", "province": "Ninh Bình"},
        "days": 2,
        "travelers": 2,
        "trip_type": "round_trip",
        "budget_vnd": 5_000_000,
        "start_date": "2026-10-10",
        "interests": ["nature", "culture"],
        "transport": {
            "intercity": {"preference": "car", "label": None},
            "local": {"preference": "motorbike", "label": None},
        },
        "constraints": {
            "day_start": "08:00",
            "day_end": "20:00",
            "max_daily_travel_minutes": 360,
            "min_break_minutes_per_day": 60,
        },
    }
    base.update(overrides)
    return PlanRequestV2.model_validate(base)


class FakeLLMPlanner:
    """Test double implementing LLMPlannerPortV2 on top of DayScheduler."""

    def __init__(
        self,
        catalog: FixtureCatalog,
        *,
        fail_with_quota: bool = False,
    ) -> None:
        self.catalog = catalog
        self.fail_with_quota = fail_with_quota
        self.calls = 0

    def propose_schedule(
        self,
        request: PlanRequestV2,
        *,
        bundle: POISelectionBundle,
        attempt: int,
        repair_request: RepairRequestV2 | None,
        ledger: ResourceLedgerV2,
    ) -> TimelineScheduleResult:
        self.calls += 1
        ledger.record_model_call(input_tokens=120, output_tokens=80)
        if self.fail_with_quota:
            raise ProviderQuotaExhausted()
        max_per_day = 1 if (attempt > 0 and repair_request is not None) else 3
        scheduler = DayScheduler(
            self.catalog,
            max_pois_per_day=max_per_day,
            adaptive_trim=attempt > 0,
        )
        pois = list(bundle.ranked_pois[:3] if max_per_day > 1 else bundle.ranked_pois[:2])
        return scheduler.schedule(
            request,
            origin=bundle.origin,
            destination=bundle.destination,
            transport=bundle.transport,
            candidate_pois=pois,
        )


class FakeRAGRetriever:
    """Test double implementing RAGRetrieverPortV2 returning a sourced chunk."""

    def __init__(self) -> None:
        self.calls = 0

    def retrieve(
        self,
        request: PlanRequestV2,
        *,
        bundle: POISelectionBundle,
        ledger: ResourceLedgerV2,
    ) -> list[ChunkRef]:
        self.calls += 1
        return [
            ChunkRef(
                citation_id="CIT-NB-01",
                document_id="DOC-NB",
                chunk_id="CHUNK-01",
                corpus_version="v1-test",
                title="Lưu ý tham quan Tràng An",
                source_url="https://example.org/trang-an-guide",
                license="CC-BY-4.0",
                excerpt="Nên mang mũ nón và nước uống khi tham quan khu sinh thái.",
            )
        ]


def test_admission_controller_caps_concurrent_slots_and_releases():
    controller = PlanAdmissionController(max_concurrent_plans=2, retry_after_seconds=7)
    assert controller.active_count == 0

    with controller.acquire_slot():
        assert controller.active_count == 1
        with controller.acquire_slot():
            assert controller.active_count == 2
            with pytest.raises(RequestLimitReached) as exc_info, controller.acquire_slot():
                pass
            assert exc_info.value.status_code == 429
            assert exc_info.value.code == "REQUEST_LIMIT_REACHED"
            assert exc_info.value.retryable is True
            assert exc_info.value.retry_after_seconds == 7
        assert controller.active_count == 1
    assert controller.active_count == 0


def test_api_v2_returns_429_with_retry_after_when_concurrency_cap_reached():
    entered = threading.Event()
    entered_lock = threading.Lock()
    entered_count = 0
    release = threading.Event()
    real_service = CoordinatorPlanServiceV2(FixtureCatalog(), cost_catalog=FixtureCostCatalog())

    class BlockingPlanBuilder:
        def plan(self, request: PlanRequestV2, *, request_id: str) -> PlanResponseV2:
            nonlocal entered_count
            with entered_lock:
                entered_count += 1
                if entered_count >= 2:
                    entered.set()
            release.wait(timeout=5.0)
            return real_service.plan(request, request_id=request_id)

    app = create_app(
        settings=Settings(environment="test", data_mode="fixture"),
        catalog_v2=FixtureCatalog(),
        plan_builder_v2=BlockingPlanBuilder(),
        admission_v2=PlanAdmissionController(max_concurrent_plans=2, retry_after_seconds=5),
    )
    payload = make_v2_request().model_dump(mode="json")

    with TestClient(app) as client:
        with ThreadPoolExecutor(max_workers=2) as pool:
            fut1 = pool.submit(client.post, "/api/v2/plans", json=payload)
            fut2 = pool.submit(client.post, "/api/v2/plans", json=payload)
            assert entered.wait(timeout=5.0)

            third = client.post("/api/v2/plans", json=payload)
            assert third.status_code == 429
            assert third.headers.get("Retry-After") == "5"
            body = third.json()
            assert body["error"]["code"] == "REQUEST_LIMIT_REACHED"
            assert body["error"]["retryable"] is True
            assert body["error"]["details"]["retry_after_seconds"] == 5

            release.set()
            assert fut1.result(timeout=5.0).status_code == 200
            assert fut2.result(timeout=5.0).status_code == 200

        after = client.post("/api/v2/plans", json=payload)
        assert after.status_code == 200


def test_resource_ledger_v2_counters_poi_queries_and_caps():
    ledger = ResourceLedgerV2(limits=ResourceLimits())

    for _ in range(MAX_POI_QUERIES):
        ledger.record_poi_query(simulated=True)
    assert ledger.poi_queries == MAX_POI_QUERIES
    assert ledger.external_http_calls == MAX_POI_QUERIES
    assert ledger.simulated_http_calls == MAX_POI_QUERIES

    with pytest.raises(ValueError, match="POI query cap exceeded"):
        ledger.record_poi_query()

    assert ledger.can_make_model_call(estimated_tokens=500) is True
    for _ in range(5):
        ledger.record_model_call(input_tokens=100, output_tokens=50)

    # model_calls=5 is a subset of external_http_calls (6 + 5 = 11)
    assert ledger.model_calls == 5
    assert ledger.external_http_calls == 11
    assert ledger.total_tokens == 750
    assert ledger.can_make_model_call() is False
    assert ledger.is_exhausted() is True

    token_ledger = ResourceLedgerV2(limits=ResourceLimits(total_tokens=16_000))
    token_ledger.record_model_call(input_tokens=10_000, output_tokens=5_500)
    assert token_ledger.can_make_model_call(estimated_tokens=600) is False
    assert token_ledger.can_make_model_call(estimated_tokens=500) is True


def test_coordinator_eval_modes_h_l_m0_m1_isolation_and_fallback():
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog()
    request = make_v2_request()
    rag = FakeRAGRetriever()

    # H mode: no LLM calls, no RAG citations
    llm_h = FakeLLMPlanner(catalog)
    svc_h = CoordinatorPlanServiceV2(
        catalog, cost_catalog=cost_catalog, eval_mode="H", llm_planner=llm_h, rag_retriever=rag
    )
    res_h = svc_h.plan(request, request_id="mode-h")
    assert llm_h.calls == 0
    assert res_h.resource_usage.model_calls == 0
    assert res_h.rag_citations == []

    # L mode: uses LLM planner, RAG stays off
    llm_l = FakeLLMPlanner(catalog)
    svc_l = CoordinatorPlanServiceV2(
        catalog, cost_catalog=cost_catalog, eval_mode="L", llm_planner=llm_l, rag_retriever=rag
    )
    res_l = svc_l.plan(request, request_id="mode-l")
    assert llm_l.calls >= 1
    assert res_l.resource_usage.model_calls == llm_l.calls
    assert res_l.resource_usage.total_tokens == 200 * llm_l.calls
    assert res_l.resource_usage.external_http_calls == llm_l.calls
    assert res_l.rag_citations == []

    # M0 mode (v1.1-s4-unconfounded): uses LLM planner + up to 2 repair rounds, RAG stays off
    llm_m0 = FakeLLMPlanner(catalog)
    svc_m0 = CoordinatorPlanServiceV2(
        catalog, cost_catalog=cost_catalog, eval_mode="M0", llm_planner=llm_m0, rag_retriever=rag
    )
    assert svc_m0.max_repair_rounds == 2
    res_m0 = svc_m0.plan(make_v2_request(budget_vnd=500_000), request_id="mode-m0")
    assert res_m0.feasibility == "infeasible"
    assert res_m0.resource_usage.repair_rounds <= 2
    assert res_m0.rag_citations == []

    # Explicit max_repair_rounds=0 still disables repair rounds when requested
    llm_m0_no_repair = FakeLLMPlanner(catalog)
    svc_m0_no_repair = CoordinatorPlanServiceV2(
        catalog,
        cost_catalog=cost_catalog,
        eval_mode="M0",
        llm_planner=llm_m0_no_repair,
        rag_retriever=rag,
        max_repair_rounds=0,
    )
    res_m0_no_repair = svc_m0_no_repair.plan(
        make_v2_request(budget_vnd=500_000), request_id="mode-m0-no-repair"
    )
    assert res_m0_no_repair.feasibility == "infeasible"
    assert res_m0_no_repair.resource_usage.repair_rounds == 0
    assert res_m0_no_repair.resource_usage.termination_reason == "repair_limit"
    assert res_m0_no_repair.rag_citations == []

    # M1 mode: uses LLM planner + RAG citations + up to 2 repairs
    llm_m1 = FakeLLMPlanner(catalog)
    svc_m1 = CoordinatorPlanServiceV2(
        catalog, cost_catalog=cost_catalog, eval_mode="M1", llm_planner=llm_m1, rag_retriever=rag
    )
    res_m1 = svc_m1.plan(request, request_id="mode-m1")
    assert llm_m1.calls >= 1
    assert len(res_m1.rag_citations) == 1
    assert res_m1.rag_citations[0].citation_id == "CIT-NB-01"

    # Graceful fallback when LLM adapter raises ProviderQuotaExhausted
    quota_llm = FakeLLMPlanner(catalog, fail_with_quota=True)
    svc_fb = CoordinatorPlanServiceV2(
        catalog, cost_catalog=cost_catalog, eval_mode="M1", llm_planner=quota_llm, rag_retriever=rag
    )
    res_fb = svc_fb.plan(request, request_id="mode-fb")
    assert res_fb.feasibility == "feasible"
    assert any(w.code == "MODEL_UNAVAILABLE" for w in res_fb.warnings)


def test_build_interleaved_schedule_produces_120_runs_for_12_cases():
    case_ids = [f"C-{i:02d}" for i in range(1, 13)]
    schedule = build_interleaved_schedule(case_ids, llm_repeats=3)

    assert len(schedule) == 120
    by_mode = {m: [item for item in schedule if item[1] == m] for m in ("H", "L", "M0", "M1")}
    assert len(by_mode["H"]) == 12
    assert len(by_mode["L"]) == 36
    assert len(by_mode["M0"]) == 36
    assert len(by_mode["M1"]) == 36

    c01_modes = [(m, r) for cid, m, r in schedule if cid == "C-01"]
    assert c01_modes == [
        ("H", 1),
        ("L", 1),
        ("M0", 1),
        ("M1", 1),
        ("M0", 2),
        ("M1", 2),
        ("L", 2),
        ("M1", 3),
        ("L", 3),
        ("M0", 3),
    ]


def test_evaluation_runner_v2_executes_cases_and_hashes_manifest(tmp_path: Path):
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog()
    llm = FakeLLMPlanner(catalog)
    rag = FakeRAGRetriever()

    runner = EvaluationRunnerV2(
        catalog=catalog,
        cost_catalog=cost_catalog,
        llm_planner=llm,
        rag_retriever=rag,
    )
    cases = [
        EvalCaseSpec(
            case_id="C-02",
            category="feasible_complete",
            request=make_v2_request(),
            expected_status="complete",
            expected_feasibility="feasible",
        ),
        EvalCaseSpec(
            case_id="C-05",
            category="exceptional",
            request=make_v2_request(budget_vnd=500_000),
            expected_status="complete",
            expected_feasibility="infeasible",
        ),
        EvalCaseSpec(
            case_id="C-07",
            category="exceptional",
            request=make_v2_request(destination={"query": "Hòa Bình", "province": None}),
            expected_error_code="LOCATION_AMBIGUOUS",
        ),
    ]

    summary = runner.run(cases, llm_repeats=3)
    assert len(summary.records) == 30
    for mode in ("H", "L", "M0", "M1"):
        metric = summary.by_config[mode]
        expected_useful = 1 if mode == "H" else 3
        expected_exceptional = 2 if mode == "H" else 6
        assert metric.useful_success_count == expected_useful
        assert metric.exceptional_correct_count == expected_exceptional
        assert metric.hard_safety_violations == 0

    m1_c02 = [r for r in summary.records if r.case_id == "C-02" and r.config == "M1"]
    m0_c02 = [r for r in summary.records if r.case_id == "C-02" and r.config == "M0"]
    assert all(r.rag_citation_count == 1 for r in m1_c02)
    assert all(r.rag_citation_count == 0 for r in m0_c02)

    out_file = tmp_path / "eval_summary.json"
    summary.export_json(out_file)
    exported = json.loads(out_file.read_text(encoding="utf-8"))
    assert exported["total_runs"] == 30

    sample_a = tmp_path / "facts" / "places.json"
    sample_a.parent.mkdir(parents=True, exist_ok=True)
    sample_a.write_bytes(b'{"places": []}')
    hashes = compute_manifest_hashes([sample_a, out_file], base_dir=tmp_path)
    assert hashes == {
        "eval_summary.json": hashlib.sha256(out_file.read_bytes()).hexdigest(),
        "facts/places.json": hashlib.sha256(b'{"places": []}').hexdigest(),
    }
