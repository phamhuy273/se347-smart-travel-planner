"""Unit and integration tests for SCRUM-41 Benchmark CLI, Pacing/Resume, Rubric & Analysis."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import httpx
import pytest

from app.adapters.gemini import GeminiTextModel
from app.adapters.http import ProviderHttp
from app.agents.coordinator_v2 import CoordinatorPlanServiceV2
from app.agents.llm_planner_v2 import (
    LLMPlanningAgentV2,
    ModelGenerationResult,
    TextModelPlanningClient,
)
from app.core.budget import RequestBudget, request_scope
from app.core.budget_v2 import FixtureCostCatalog
from app.core.catalog_v2 import FixtureCatalog
from app.core.errors import ProviderQuotaExhausted
from app.eval.benchmark_cli import (
    BenchmarkCLIExecutor,
    BenchmarkPauseSignal,
    DryRunPlanningModelClient,
    PacedPlanningModelClient,
    main,
    verify_locked_manifest,
)
from app.eval.cases_v1 import MANIFEST_PATH
from app.eval.rubric_export import (
    FEASIBLE_RUBRIC_CASES,
    aggregate_rubric_scores,
    export_blind_rubric_packets,
)
from app.eval.timeline_analyzer import (
    analyze_benchmark_jsonl,
    load_jsonl_records,
    render_timeline_analysis_markdown,
)
from app.models.contracts_v2 import PlanRequestV2


def _sample_request() -> PlanRequestV2:
    return PlanRequestV2.model_validate(
        {
            "origin": {"query": "Hà Nội", "province": "Hà Nội"},
            "destination": {"query": "Ninh Bình", "province": "Ninh Bình"},
            "days": 2,
            "travelers": 2,
            "trip_type": "round_trip",
            "budget_vnd": 5_000_000,
            "start_date": "2026-11-02",
            "interests": ["nature", "culture"],
            "transport": {
                "intercity": {"preference": "car", "label": None},
                "local": {"preference": "motorbike", "label": None},
            },
            "constraints": {
                "day_start": "08:00",
                "day_end": "20:00",
                "max_daily_travel_minutes": 360,
                "transfer_buffer_minutes": 15,
                "min_break_minutes_per_day": 60,
            },
        }
    )


def test_verify_locked_manifest_v1_1_unconfounded():
    manifest = verify_locked_manifest(MANIFEST_PATH)
    assert manifest["manifest_version"] == "v1.1-s4-unconfounded"
    assert manifest["case_count"] == 12
    assert manifest["nominal_runs_per_full_sweep"] == 120
    assert manifest["repair_rounds_policy"] == {"H": 2, "L": 2, "M0": 2, "M1": 2}
    assert manifest["model_config"] == {
        "temperature": 0.2,
        "top_p": 1.0,
        "max_output_tokens_per_call": 2048,
    }


def test_gemini_and_text_model_planning_client_forward_sampling_params():
    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "days": [{"day_number": 1, "stops": []}],
                                            "rationale": "ok",
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ],
                "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 25},
            },
        )

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport, headers={"x-goog-api-key": "secret-key"}) as client:
        provider_http = ProviderHttp("gemini", client, timeout_seconds=10.0)
        gemini_model = GeminiTextModel(
            provider_http,
            model="gemini-2.5-flash",
            base_url="https://gemini.test/v1beta",
        )
        planning_client = TextModelPlanningClient(gemini_model)
        with request_scope(RequestBudget()):
            gen = planning_client.generate_schedule(
                system_prompt="SYS",
                user_prompt="USR",
                temperature=0.2,
                top_p=1.0,
                max_output_tokens=2048,
            )

    assert gen.input_tokens == 50
    assert gen.output_tokens == 25
    assert len(captured_requests) == 1
    body = json.loads(captured_requests[0].content)
    assert body["generationConfig"] == {
        "maxOutputTokens": 2048,
        "temperature": 0.2,
        "topP": 1.0,
    }


def test_plan_with_trace_captures_raw_blocked_and_fallback_telemetry():
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog()

    class BadThenGoodClient:
        def __init__(self) -> None:
            self.calls = 0

        def generate_schedule(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
            temperature: float = 0.2,
            top_p: float = 1.0,
            max_output_tokens: int = 2048,
        ) -> ModelGenerationResult:
            del system_prompt, temperature, top_p, max_output_tokens
            self.calls += 1
            payload = json.loads(user_prompt)
            if self.calls == 1:
                raw = json.dumps(
                    {
                        "days": [
                            {"day_number": 1, "stops": [{"poi_id": "POI_FAKE", "visit_minutes": 60}]},
                            {"day_number": 2, "stops": [{"poi_id": "NB-01", "visit_minutes": 60}]},
                        ]
                    }
                )
            else:
                pois = payload["allowed_poi_registry"]
                raw = json.dumps(
                    {
                        "days": [
                            {
                                "day_number": 1,
                                "stops": [
                                    {
                                        "poi_id": pois[0]["poi_id"],
                                        "visit_minutes": pois[0]["visit_minutes_range"]["lower"],
                                    }
                                ],
                            },
                            {
                                "day_number": 2,
                                "stops": [
                                    {
                                        "poi_id": pois[1]["poi_id"],
                                        "visit_minutes": pois[1]["visit_minutes_range"]["lower"],
                                    }
                                ],
                            },
                        ]
                    }
                )
            return ModelGenerationResult(raw_text=raw, input_tokens=100, output_tokens=80)

    planner = LLMPlanningAgentV2(
        catalog, BadThenGoodClient(), eval_mode="M0", cost_catalog=cost_catalog
    )
    service = CoordinatorPlanServiceV2(
        catalog, cost_catalog=cost_catalog, eval_mode="M0", llm_planner=planner
    )
    response, trace = service.plan_with_trace(_sample_request(), request_id="trace-test")

    assert response.feasibility == "feasible"
    assert trace.eval_mode == "M0"
    assert trace.raw_proposals_total == 2
    assert trace.raw_proposals_blocked == 1
    assert trace.structural_rejections == 1
    assert trace.initial_proposal_blocked is True
    assert "POI_NOT_IN_CONTEXT" in trace.blocked_violation_codes
    assert trace.any_fallback_used is False


def test_paced_planning_model_client_spacing_retry_and_daily_quota_pause():
    fake_now = [100.0]
    sleeps: list[float] = []

    def fake_clock() -> float:
        return fake_now[0]

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        fake_now[0] += seconds

    class FlakyClient:
        def __init__(self) -> None:
            self.calls = 0

        def generate_schedule(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
            temperature: float = 0.2,
            top_p: float = 1.0,
            max_output_tokens: int = 2048,
        ) -> ModelGenerationResult:
            del system_prompt, user_prompt, temperature, top_p, max_output_tokens
            self.calls += 1
            if self.calls == 2:
                raise ProviderQuotaExhausted(retryable=True, retry_after=5)
            if self.calls == 4:
                raise ProviderQuotaExhausted(retryable=False, retry_after=None)
            return ModelGenerationResult(raw_text='{"days": []}', input_tokens=10, output_tokens=10)

    paced = PacedPlanningModelClient(
        FlakyClient(),
        rpm=10.0,  # min_interval = 6.0s
        retry_rate_limit=True,
        max_rate_limit_retries=2,
        stop_on_daily_quota=True,
        clock_fn=fake_clock,
        sleep_fn=fake_sleep,
    )

    # Call 1: no prior sleep
    paced.generate_schedule(system_prompt="s", user_prompt="u")
    assert sleeps == []

    # Call 2: paces 6.0s before attempt 2, hits retryable 429(retry_after=5) -> sleeps 6.0s -> succeeds
    paced.generate_schedule(system_prompt="s", user_prompt="u")
    assert sleeps == [6.0, 6.0]
    assert paced.rate_limit_retries == 1

    # Call 3: paces 6.0s, hits non-retryable daily 429 -> raises BenchmarkPauseSignal
    with pytest.raises(BenchmarkPauseSignal) as caught:
        paced.generate_schedule(system_prompt="s", user_prompt="u")
    assert caught.value.reason == "daily_quota_exhausted"
    assert paced.quota_errors == 2


def test_benchmark_cli_checkpoint_and_resume_after_daily_quota_pause(tmp_path: Path):
    class InterruptAfterNCallsClient:
        def __init__(self, fail_on_llm_call: int) -> None:
            self._inner = DryRunPlanningModelClient(profile="clean")
            self._fail_on_llm_call = fail_on_llm_call
            self.llm_calls = 0

        def generate_schedule(
            self,
            *,
            system_prompt: str,
            user_prompt: str,
            temperature: float = 0.2,
            top_p: float = 1.0,
            max_output_tokens: int = 2048,
        ) -> ModelGenerationResult:
            self.llm_calls += 1
            if self.llm_calls == self._fail_on_llm_call:
                raise ProviderQuotaExhausted(retryable=False, retry_after=None)
            return self._inner.generate_schedule(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=temperature,
                top_p=top_p,
                max_output_tokens=max_output_tokens,
            )

    out_dir = tmp_path / "sweep"
    interrupting_client = PacedPlanningModelClient(
        InterruptAfterNCallsClient(fail_on_llm_call=30),
        rpm=0.0,
        stop_on_daily_quota=True,
    )
    exec_part1 = BenchmarkCLIExecutor(
        model_client=interrupting_client,
        data_source="dry_run",
        model_name="dry-run-clean",
    )
    outcome1 = exec_part1.run(output_dir=out_dir, resume=False)
    assert outcome1.exit_code == 2
    assert outcome1.paused_reason == "daily_quota_exhausted"
    assert 0 < outcome1.completed_runs < 120

    partial_records = load_jsonl_records(outcome1.checkpoint_path)
    assert len(partial_records) == outcome1.completed_runs
    first_ids = [r["run_id"] for r in partial_records]
    assert len(set(first_ids)) == len(first_ids)

    # Resume with clean client -> completes remaining runs up to 120 without duplicates
    resuming_client = PacedPlanningModelClient(
        DryRunPlanningModelClient(profile="clean"),
        rpm=0.0,
        stop_on_daily_quota=True,
    )
    exec_part2 = BenchmarkCLIExecutor(
        model_client=resuming_client,
        data_source="dry_run",
        model_name="dry-run-clean",
    )
    outcome2 = exec_part2.run(output_dir=out_dir, resume=True)
    assert outcome2.exit_code == 0
    assert outcome2.completed_runs == 120
    assert outcome2.newly_executed_runs == 120 - outcome1.completed_runs

    all_records = load_jsonl_records(outcome2.checkpoint_path)
    assert len(all_records) == 120
    assert len({r["run_id"] for r in all_records}) == 120
    assert all(r["passed_oracle"] for r in all_records)
    assert all(r["hard_safety_violation"] == 0 for r in all_records)
    assert all(
        r["timeline_oracle"]["passed"]
        for r in all_records
        if r["timeline_oracle"] is not None
    )


def test_live_mode_fails_closed_without_api_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.delenv("SE214_GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    rc = main(["run", "--mode", "live", "--output-dir", str(tmp_path / "live")])
    assert rc == 1


def test_blind_rubric_export_has_zero_config_leakage_and_aggregates_correctly(tmp_path: Path):
    out_dir = tmp_path / "full_adv"
    rc = main(
        [
            "run",
            "--mode",
            "dry-run",
            "--dry-run-profile",
            "adversarial-repair",
            "--output-dir",
            str(out_dir),
        ]
    )
    assert rc == 0

    rubric_dir = out_dir / "rubric_packets"
    blind_json_path = rubric_dir / "blind_outputs.json"
    blind_md_path = rubric_dir / "blind_outputs.md"
    qh_csv = rubric_dir / "rater_quang_huy.csv"
    ta_csv = rubric_dir / "rater_thu_an.csv"
    unblind_path = rubric_dir / "unblind_key.json"

    assert blind_json_path.is_file()
    assert blind_md_path.is_file()
    assert qh_csv.is_file()
    assert ta_csv.is_file()
    assert unblind_path.is_file()

    blind_payload = json.loads(blind_json_path.read_text(encoding="utf-8"))
    # 4 feasible cases (C-01, C-02, C-03, C-12) x (1 H + 3 L + 3 M0 + 3 M1) = 40 items
    assert blind_payload["item_count"] == 40
    assert {item["case_id"] for item in blind_payload["items"]} == set(FEASIBLE_RUBRIC_CASES)

    # Zero leakage check across all rater-facing files
    leaky_markers = (
        '"config"',
        '"run_id"',
        '"eval_mode"',
        '"model_calls"',
        '"attempt_traces"',
        "E-LLM-PLAN",
        "E-RAG-",
        "LLM_FALLBACK_BEST_SAFE",
        "MODEL_UNAVAILABLE",
        "-M0-",
        "-M1-",
    )
    for artifact in (blind_json_path, blind_md_path, qh_csv, ta_csv):
        text = artifact.read_text(encoding="utf-8")
        for marker in leaky_markers:
            assert marker not in text, f"Leakage marker {marker!r} found in {artifact.name}"

    unblind = json.loads(unblind_path.read_text(encoding="utf-8"))
    assert unblind["item_count"] == 40
    mapping = unblind["mapping"]

    # Fill simulated rater scores with one >1-pt disagreement resolved via adjudication
    first_blind_id = next(iter(mapping.keys()))
    for csv_path, rater_offset in ((qh_csv, 0), (ta_csv, 1)):
        rows = list(csv.DictReader(csv_path.open("r", encoding="utf-8")))
        for row in rows:
            cfg = mapping[row["blind_id"]]["config"]
            base_score = {"H": 2.0, "L": 3.0, "M0": 3.5, "M1": 4.0}[cfg]
            if row["blind_id"] == first_blind_id:
                row["initial_score_0_4"] = "1" if rater_offset == 0 else "4"
                row["adjudicated_score_0_4"] = "3"
                row["adjudication_reason"] = "Thống nhất sau đối chiếu rubric."
            else:
                row["initial_score_0_4"] = str(base_score)
        with csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    agg = aggregate_rubric_scores([qh_csv, ta_csv], unblind_path)
    assert agg["rated_item_count"] == 40
    assert agg["disagreement_count"] == 1
    assert agg["unresolved_disagreement_count"] == 0
    assert agg["by_config"]["M1"]["macro_mean_0_4"] >= agg["by_config"]["M0"]["macro_mean_0_4"]
    assert agg["deltas"]["m0_minus_best_baseline"] is not None
    assert agg["deltas"]["m1_minus_m0"] is not None


def test_timeline_analyzer_and_cli_subcommands_adversarial_repair(tmp_path: Path):
    out_dir = tmp_path / "adv_run"
    assert main(["verify-manifest"]) == 0
    rc = main(
        [
            "run",
            "--mode",
            "dry-run",
            "--dry-run-profile",
            "adversarial-repair",
            "--output-dir",
            str(out_dir),
        ]
    )
    assert rc == 0

    runs_jsonl = out_dir / "runs.jsonl"
    analysis = analyze_benchmark_jsonl(runs_jsonl)
    assert analysis["meta"]["total_records"] == 120
    assert analysis["meta"]["is_live_benchmark"] is False

    # H has no hallucination/dwell violations; L / M0 / M1 block attempt 0 on C-01 & C-02 & repair
    assert "POI_NOT_IN_CONTEXT" not in analysis["by_config"]["H"]["blocked_violation_counts"]
    assert (
        "POI_VISIT_DURATION_OUT_OF_RANGE"
        not in analysis["by_config"]["H"]["blocked_violation_counts"]
    )
    for mode in ("L", "M0", "M1"):
        m = analysis["by_config"][mode]
        assert m["total_runs"] == 36
        assert m["technical_useful_success_count"] == 12
        assert m["exceptional_correct_count"] == 24
        assert m["hard_safety_violations"] == 0
        assert m["raw_proposals_blocked"] > analysis["by_config"]["H"]["raw_proposals_blocked"]
        assert "POI_NOT_IN_CONTEXT" in m["blocked_violation_counts"]
        assert "POI_VISIT_DURATION_OUT_OF_RANGE" in m["blocked_violation_counts"]
        assert m["repair_rounds_avg"] > 0
        assert m["elapsed_ms_median"] is not None
        assert m["elapsed_ms_max"] is not None

    # M1 RAG checks
    assert analysis["by_config"]["M1"]["rag_citation_avg_indexed"] == 2.0
    assert analysis["by_config"]["M1"]["rag_abstention_rate_c12"] == 1.0
    assert analysis["by_config"]["M1"]["adversarial_chunk_leaks_c11"] == 0

    report_md = render_timeline_analysis_markdown(analysis)
    assert "DRY-RUN HARNESS VERIFICATION" in report_md
    assert "L` (Single-role LLM, RAG tắt) vs `M0`" in report_md
    assert "Ma trận chi tiết theo 12 ca" in report_md

    # Test analyze and export-rubric subcommands directly
    re_analyze_dir = tmp_path / "re_analyze"
    assert (
        main(
            [
                "analyze",
                "--input",
                str(runs_jsonl),
                "--output-dir",
                str(re_analyze_dir),
            ]
        )
        == 0
    )
    assert (re_analyze_dir / "analysis_summary.json").is_file()
    assert (re_analyze_dir / "timeline_repair_report.md").is_file()

    re_rubric_dir = tmp_path / "re_rubric"
    assert (
        main(
            [
                "export-rubric",
                "--input",
                str(runs_jsonl),
                "--output-dir",
                str(re_rubric_dir),
                "--include-all-cases",
            ]
        )
        == 0
    )
    re_blind = json.loads((re_rubric_dir / "blind_outputs.json").read_text(encoding="utf-8"))
    assert re_blind["item_count"] == 120

    # Direct export_blind_rubric_packets check
    res = export_blind_rubric_packets(load_jsonl_records(runs_jsonl), tmp_path / "direct_rubric")
    assert res.item_count == 40
