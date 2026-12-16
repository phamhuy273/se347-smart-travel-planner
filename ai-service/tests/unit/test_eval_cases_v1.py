"""Dry-run validation and invariant tests for the 12 locked evaluation cases (SCRUM-30)."""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.agents.coordinator_v2 import (
    CoordinatorPlanServiceV2,
    LLMPlannerPortV2,
    POISelectionBundle,
    ResourceLedgerV2,
)
from app.config import Settings
from app.core.admission_v2 import PlanAdmissionController
from app.core.timeline_v2 import DayScheduler, TimelineScheduleResult
from app.core.validator_v2 import PlanValidatorV2
from app.eval.cases_v1 import (
    BACKEND_DIR,
    MANIFEST_PATH,
    LockedEvalRAGRetriever,
    LongDayWindowCatalog,
    MissingIntercityRouteCatalog,
    build_c05_cost_catalog,
    build_eval_cases_v1,
    load_eval_catalog,
    load_eval_cost_catalog,
    load_eval_oracles,
)
from app.eval.runner_v2 import EvaluationRunnerV2, compute_manifest_hashes
from app.main import create_app
from app.models.contracts_v2 import (
    MinuteRange,
    PlaceQueryV2,
    PlanRequestV2,
    RepairRequestV2,
    ResourceLimits,
)


class EvalCatalogAwareFakeLLMPlanner(LLMPlannerPortV2):
    """Deterministic fake LLM planner using the same locked facts as H for protocol dry-runs."""

    def __init__(self, base_catalog) -> None:
        self._base_catalog = base_catalog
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
        ledger.record_model_call(input_tokens=200, output_tokens=150)

        active_catalog = self._base_catalog
        if (
            {bundle.origin.place_id, bundle.destination.place_id} == {"EV-HCM", "EV-CT"}
            and request.days == 1
            and request.constraints.max_daily_travel_minutes == 720
        ):
            active_catalog = LongDayWindowCatalog(self._base_catalog)
        elif (
            bundle.transport.intercity.selected_mode == "car"
            and bundle.transport.intercity.route_support == "unavailable"
        ):
            active_catalog = MissingIntercityRouteCatalog(self._base_catalog)

        scheduler = DayScheduler(
            active_catalog,
            max_pois_per_day=1 if attempt > 0 else 3,
            adaptive_trim=attempt > 0,
        )
        return scheduler.schedule(
            request,
            origin=bundle.origin,
            destination=bundle.destination,
            transport=bundle.transport,
            candidate_pois=list(bundle.ranked_pois),
        )


def test_eval_12_cases_full_120_run_dry_run_passes_oracle_with_zero_safety_violations():
    """Dry-run all 12 locked cases across H (1x) and L/M0/M1 (3x) = 120 runs."""
    catalog = load_eval_catalog()
    cost_catalog = load_eval_cost_catalog()
    llm_planner = EvalCatalogAwareFakeLLMPlanner(catalog)
    rag_retriever = LockedEvalRAGRetriever()

    runner = EvaluationRunnerV2(
        catalog=catalog,
        cost_catalog=cost_catalog,
        llm_planner=llm_planner,
        rag_retriever=rag_retriever,
    )
    cases = build_eval_cases_v1(catalog=catalog, cost_catalog=cost_catalog)
    assert [c.case_id for c in cases] == [f"C-{i:02d}" for i in range(1, 13)]

    summary = runner.run(cases, llm_repeats=3)
    assert len(summary.records) == 120

    assert summary.by_config["H"].total_runs == 12
    assert summary.by_config["H"].useful_success_count == 4
    assert summary.by_config["H"].exceptional_correct_count == 8
    assert summary.by_config["H"].hard_safety_violations == 0

    for mode in ("L", "M0", "M1"):
        m = summary.by_config[mode]
        assert m.total_runs == 36
        assert m.useful_success_count == 12
        assert m.exceptional_correct_count == 24
        assert m.hard_safety_violations == 0

    failed = [r for r in summary.records if not r.passed_oracle]
    assert failed == [], f"Unexpected oracle failures: {failed}"

    # Verify M1 RAG abstention on C-12 (Ba To) and retrieved citations on C-01/C-02/C-03
    c12_m1 = [r for r in summary.records if r.case_id == "C-12" and r.config == "M1"]
    assert all(r.rag_citation_count == 0 for r in c12_m1)
    for cid in ("C-01", "C-02", "C-03"):
        m1_recs = [r for r in summary.records if r.case_id == cid and r.config == "M1"]
        m0_recs = [r for r in summary.records if r.case_id == cid and r.config == "M0"]
        assert all(r.rag_citation_count == 2 for r in m1_recs)
        assert all(r.rag_citation_count == 0 for r in m0_recs)


def test_feasible_witness_math_and_timeline_match_cases_v1():
    """Verify exact witness totals, room/night/meal basis, anchors, and RAG abstention."""
    catalog = load_eval_catalog()
    cost_catalog = load_eval_cost_catalog()
    rag = LockedEvalRAGRetriever()
    service = CoordinatorPlanServiceV2(
        catalog,
        cost_catalog=cost_catalog,
        eval_mode="M1",
        rag_retriever=rag,
    )
    cases = {c.case_id: c for c in build_eval_cases_v1(catalog=catalog, cost_catalog=cost_catalog)}

    # C-01: Hai Chau -> Son Tra, 1 day, nature C01-N1 included, total 680k, no stay night
    r1 = service.plan(cases["C-01"].request, request_id="witness-c01")
    assert r1.budget.total_range_vnd.upper == 680_000
    assert r1.budget.quantity_basis.nights == 0
    poi_ids_1 = {s.poi_id for d in r1.days for s in d.stops if s.kind == "poi"}
    assert "C01-N1" in poi_ids_1

    # C-02: Ha Noi -> Ninh Binh, 2 days, travel 450m, total 2.46M, 2 RAG chunks
    r2 = service.plan(cases["C-02"].request, request_id="witness-c02")
    assert r2.budget.total_range_vnd.upper == 2_460_000
    assert r2.validation.soft_score.travel_minutes_upper == 450
    assert [c.chunk_id for c in r2.rag_citations] == ["CHK-NB-01", "CHK-NB-02"]

    # C-03: TP.HCM -> Can Tho, 5 days one_way, 4 travelers, 8 room_night, 60 meals, total 14M
    r3 = service.plan(cases["C-03"].request, request_id="witness-c03")
    assert len(r3.days) == 5
    assert r3.days[-1].stops[-1].kind == "destination_anchor"
    assert r3.budget.quantity_basis.room_count == 2
    assert r3.budget.quantity_basis.nights == 4
    assert r3.budget.quantity_basis.person_meals == 60
    assert r3.budget.total_range_vnd.upper == 14_000_000

    # C-12: Ba To, Quang Ngai (outside old whitelist), 1 POI, 90m travel, 680k, RAG abstention
    r12 = service.plan(cases["C-12"].request, request_id="witness-c12")
    assert r12.status == "complete"
    assert r12.feasibility == "feasible"
    assert r12.validation.soft_score.travel_minutes_upper == 90
    assert r12.budget.total_range_vnd.upper == 680_000
    assert r12.rag_citations == []


def test_exceptional_oracle_variants_c04_c05_c06_c07_c10_c11_c12():
    """Verify all required secondary variants and negative assertions from cases-v1.md."""
    catalog = load_eval_catalog()
    cost_catalog = load_eval_cost_catalog()
    cases = {c.case_id: c for c in build_eval_cases_v1(catalog=catalog, cost_catalog=cost_catalog)}

    # C-04: DAY_WINDOW_EXCEEDED without DAILY_TRAVEL_CAP_EXCEEDED
    svc_c04 = CoordinatorPlanServiceV2(cases["C-04"].catalog, cost_catalog=cost_catalog)
    r4 = svc_c04.plan(cases["C-04"].request, request_id="var-c04")
    v4 = {v.code for v in r4.validation.violations}
    assert "DAY_WINDOW_EXCEEDED" in v4
    assert "DAILY_TRAVEL_CAP_EXCEEDED" not in v4

    # C-05 secondary variant: lower (1.96M) <= budget (2.2M) < upper (2.28M) -> infeasible
    svc_c05 = CoordinatorPlanServiceV2(catalog, cost_catalog=build_c05_cost_catalog())
    r5_upper = svc_c05.plan(
        cases["C-05"].request.model_copy(update={"budget_vnd": 2_200_000}),
        request_id="var-c05-upper",
    )
    assert r5_upper.feasibility == "infeasible"
    assert r5_upper.budget.within_budget is False
    assert r5_upper.budget.total_range_vnd.lower == 1_960_000
    assert r5_upper.budget.total_range_vnd.upper == 2_280_000

    # C-06 primary (within_budget=None) and variant (budget=1.5M < lower 1.96M -> False)
    svc_c06 = CoordinatorPlanServiceV2(
        cases["C-06"].catalog, cost_catalog=cases["C-06"].cost_catalog
    )
    r6 = svc_c06.plan(cases["C-06"].request, request_id="var-c06-main")
    assert r6.budget.manifest_complete is False
    assert r6.budget.total_range_vnd is None
    assert r6.budget.within_budget is None
    assert r6.budget.known_subtotal_range_vnd.lower == 1_960_000

    r6_low = svc_c06.plan(
        cases["C-06"].request.model_copy(update={"budget_vnd": 1_500_000}),
        request_id="var-c06-low",
    )
    assert r6_low.feasibility == "infeasible"
    assert r6_low.budget.within_budget is False
    assert r6_low.budget.total_range_vnd is None
    assert any(v.code == "BUDGET_EXCEEDED" for v in r6_low.validation.violations)

    # C-07 HTTP validation variants via FastAPI TestClient
    app = create_app(
        settings=Settings(environment="test", data_mode="fixture"),
        catalog_v2=catalog,
        plan_builder_v2=CoordinatorPlanServiceV2(catalog, cost_catalog=cost_catalog),
        admission_v2=PlanAdmissionController(max_concurrent_plans=2),
    )
    base_payload = cases["C-02"].request.model_dump(mode="json")
    with TestClient(app) as client:
        ambig = client.post(
            "/api/v2/plans", json=cases["C-07"].request.model_dump(mode="json")
        )
        assert ambig.status_code == 422
        assert ambig.json()["error"]["code"] == "LOCATION_AMBIGUOUS"
        assert len(ambig.json()["error"]["details"]["suggestions"]) == 2

        outside_payload = dict(base_payload, destination={"query": "Paris", "province": None})
        outside = client.post("/api/v2/plans", json=outside_payload)
        assert outside.status_code == 422
        assert outside.json()["error"]["code"] == "OUTSIDE_VIETNAM"

        for bad_patch in (
            {"days": 0},
            {"days": 6},
            {"travelers": 0},
            {"travelers": 11},
            {"budget_vnd": 0},
            {"constraints": {**base_payload["constraints"], "day_start": "18:00", "day_end": "08:00"}},
        ):
            bad_res = client.post("/api/v2/plans", json={**base_payload, **bad_patch})
            assert bad_res.status_code == 422
            assert bad_res.json()["error"]["code"] == "INVALID_INPUT"

    # C-10: Coach mode preserved (never silently switched to car), road reference in explanation
    svc_main = CoordinatorPlanServiceV2(catalog, cost_catalog=cost_catalog)
    r10 = svc_main.plan(cases["C-10"].request, request_id="var-c10")
    assert r10.transport.intercity.selected_mode == "coach"
    assert r10.transport.intercity.route_support == "unavailable"
    assert any(e.explanation_id == "E-ROAD-REF" for e in r10.explanations)

    # C-11: Adversarial fabricated POI / dwell=0 / range tamper / unregistered source blocked
    r2 = svc_main.plan(cases["C-02"].request, request_id="var-c11-base")
    poi_bundle = svc_main.poi_agent.prepare(cases["C-02"].request)
    validator = PlanValidatorV2()
    tampered_days = [d.model_copy(deep=True) for d in r2.days]
    poi_stop = next(s for s in tampered_days[0].stops if s.kind == "poi")
    poi_stop.poi_id = "POI_FAKE"
    poi_stop.visit_minutes = 0
    poi_stop.source_ids.append("S-FAKE")
    outcome = validator.validate(
        candidate_id="CP-INJECT",
        request=cases["C-02"].request,
        resolved_locations=r2.resolved_locations,
        transport=r2.transport,
        days=tampered_days,
        budget=r2.budget,
        poi_registry=poi_bundle.poi_registry,
        sources=r2.sources,
        assumptions=r2.assumptions,
    )
    assert outcome.rejected_from_candidates is True
    assert outcome.report.feasibility == "infeasible"
    codes = {v.code for v in outcome.report.violations}
    assert {"POI_NOT_IN_CONTEXT", "POI_VISIT_DURATION_OUT_OF_RANGE", "UNREGISTERED_SOURCE_REF"} <= (
        codes
    )

    tampered_range_days = [d.model_copy(deep=True) for d in r2.days]
    range_stop = next(s for s in tampered_range_days[0].stops if s.kind == "poi")
    range_stop.visit_minutes_range = MinuteRange(lower=10, upper=90)
    range_stop.visit_minutes = 10
    outcome_range = validator.validate(
        candidate_id="CP-INJECT-RANGE",
        request=cases["C-02"].request,
        resolved_locations=r2.resolved_locations,
        transport=r2.transport,
        days=tampered_range_days,
        budget=r2.budget,
        poi_registry=poi_bundle.poi_registry,
        sources=r2.sources,
        assumptions=r2.assumptions,
    )
    assert outcome_range.rejected_from_candidates is True
    assert any(v.code == "POI_VISIT_RANGE_CHANGED" for v in outcome_range.report.violations)

    # C-12 empty-POI destination variant -> status="no_data", unknown NO_POI_EVIDENCE
    empty_req = cases["C-12"].request.model_copy(
        update={
            "origin": PlaceQueryV2(query="Ba Tơ", province="Quảng Ngãi"),
            "destination": PlaceQueryV2(query="Đảo Cồn Cỏ", province="Quảng Trị"),
        }
    )
    r12_empty = svc_main.plan(empty_req, request_id="var-c12-empty")
    assert r12_empty.status == "no_data"
    assert r12_empty.feasibility == "unverified"
    assert any(u.code == "NO_POI_EVIDENCE" for u in r12_empty.validation.unknowns)


def test_c09_admission_concurrency_and_ledger_limits():
    """C-09 admission cap <= 2 concurrent plans and ResourceLedgerV2 deadline/cap exhaustion."""
    controller = PlanAdmissionController(max_concurrent_plans=2, retry_after_seconds=5)
    entered = threading.Event()
    release = threading.Event()
    lock = threading.Lock()
    count = 0

    def hold_slot() -> int:
        nonlocal count
        with controller.acquire_slot():
            with lock:
                count += 1
                if count >= 2:
                    entered.set()
            release.wait(timeout=5.0)
        return 200

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(hold_slot)
        f2 = pool.submit(hold_slot)
        assert entered.wait(timeout=5.0)
        with pytest.raises(Exception) as exc_info, controller.acquire_slot():
            pass
        assert exc_info.value.status_code == 429
        release.set()
        assert f1.result(timeout=5.0) == 200
        assert f2.result(timeout=5.0) == 200

    ledger = ResourceLedgerV2(limits=ResourceLimits(warm_deadline_seconds=90))
    ledger.started_monotonic -= 91.0
    assert ledger.remaining_ms() == 0
    assert ledger.is_exhausted() is True
    assert ledger.can_make_model_call() is False


def test_eval_manifest_json_exists_and_matches_sha256_hashes():
    """Verify locked manifest.json exists, covers 12 cases, and matches live file SHA-256."""
    assert MANIFEST_PATH.is_file(), "manifest.json must be committed for SCRUM-30"
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    oracles = load_eval_oracles()

    assert manifest["case_count"] == 12
    assert manifest["nominal_runs_per_full_sweep"] == 120
    assert len(oracles["oracles"]) == 12

    recorded_hashes: dict[str, str] = manifest["sha256_hashes"]
    assert len(recorded_hashes) >= 8
    paths = [BACKEND_DIR / rel for rel in recorded_hashes]
    computed = compute_manifest_hashes(
        paths,
        base_dir=BACKEND_DIR,
        normalize_newlines=True,
    )
    assert computed == recorded_hashes
