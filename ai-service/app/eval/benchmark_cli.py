"""CLI runner for the 120-run SE214 Benchmark (SCRUM-41).

Supports:
  - Locked `v1.1-s4-unconfounded` manifest SHA-256 verification (`verify-manifest`)
  - Full 120-run interleaved sweep (H x 1 + L/M0/M1 x 3 across C-01..C-12) (`run`)
  - Live Gemini Free-Tier RPM pacing, retry-after handling, and daily-quota clean pause
  - Per-run JSONL checkpointing & `--resume` without duplicating completed `run_id`s
  - Blind Rubric 0..4 packet export for Quang Huy (SCRUM-33) & Thu An (`export-rubric`)
  - Timeline Oracle & Repair Loop analysis + Markdown report (`analyze`)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx

from app.adapters.gemini import DEFAULT_MODEL, GeminiTextModel
from app.adapters.http import ProviderHttp
from app.agents.coordinator_v2 import (
    CoordinatorPlanServiceV2,
    EvalMode,
    PlanExecutionTrace,
)
from app.agents.llm_planner_v2 import (
    DEFAULT_MAX_OUTPUT_TOKENS,
    DEFAULT_TEMPERATURE,
    DEFAULT_TOP_P,
    LLMPlanningAgentV2,
    ModelGenerationResult,
    PlanningModelClient,
    TextModelPlanningClient,
)
from app.core.budget import BudgetLimits, RequestBudget, request_scope
from app.core.errors import ApiError, ProviderQuotaExhausted, ProviderTimeout
from app.eval.cases_v1 import (
    BACKEND_DIR,
    MANIFEST_PATH,
    LockedEvalRAGRetriever,
    build_eval_cases_v1,
    load_eval_catalog,
    load_eval_cost_catalog,
)
from app.eval.rubric_export import (
    RubricExportResult,
    aggregate_rubric_scores,
    export_blind_rubric_packets,
)
from app.eval.runner_v2 import (
    EvalCaseSpec,
    build_interleaved_schedule,
    compute_manifest_hashes,
)
from app.eval.timeline_analyzer import (
    analyze_benchmark_records,
    load_jsonl_records,
    render_timeline_analysis_markdown,
)
from app.eval.timeline_oracle_v1 import verify_timeline_oracle_response
from app.models.contracts_v2 import PlanRequestV2, PlanResponseV2, ResourceLimits

EXPECTED_MANIFEST_VERSION = "v1.1-s4-unconfounded"
DEFAULT_OUTPUT_DIR = BACKEND_DIR / "eval_runs" / "scrum41_latest"


class BenchmarkPauseSignal(RuntimeError):
    """Raised to pause the CLI cleanly without triggering heuristic fallback."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.detail = detail


def verify_locked_manifest(
    manifest_path: Path = MANIFEST_PATH,
    *,
    expected_version: str | None = EXPECTED_MANIFEST_VERSION,
) -> dict[str, Any]:
    """Verify locked manifest existence, version, case count, and SHA-256 digests."""
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Locked manifest not found: {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if expected_version is not None and manifest.get("manifest_version") != expected_version:
        raise ValueError(
            f"Manifest version {manifest.get('manifest_version')!r} != expected {expected_version!r}"
        )
    if manifest.get("case_count") != 12:
        raise ValueError(f"Expected case_count=12, got {manifest.get('case_count')!r}")
    if manifest.get("nominal_runs_per_full_sweep") != 120:
        raise ValueError(
            f"Expected nominal_runs_per_full_sweep=120, "
            f"got {manifest.get('nominal_runs_per_full_sweep')!r}"
        )

    recorded_hashes: dict[str, str] = manifest.get("sha256_hashes") or {}
    if not recorded_hashes:
        raise ValueError("Manifest sha256_hashes is empty")
    paths = [BACKEND_DIR / rel for rel in recorded_hashes]
    computed = compute_manifest_hashes(paths, base_dir=BACKEND_DIR, normalize_newlines=True)
    if computed != recorded_hashes:
        mismatched = [
            rel for rel in recorded_hashes if computed.get(rel) != recorded_hashes.get(rel)
        ]
        raise ValueError(f"Manifest SHA-256 mismatch for: {', '.join(mismatched)}")
    return manifest


class PacedPlanningModelClient:
    """Rate-limit-aware PlanningModelClient wrapper for Gemini Free Tier RPM/RPD quotas."""

    def __init__(
        self,
        inner_client: PlanningModelClient,
        *,
        rpm: float = 10.0,
        min_interval_seconds: float | None = None,
        retry_rate_limit: bool = True,
        max_rate_limit_retries: int = 2,
        default_rate_limit_wait: float = 15.0,
        max_rate_limit_wait: float = 65.0,
        stop_on_daily_quota: bool = True,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.inner_client = inner_client
        if min_interval_seconds is not None:
            self.min_interval_seconds = max(0.0, float(min_interval_seconds))
        else:
            self.min_interval_seconds = (60.0 / rpm) if rpm > 0 else 0.0
        self.retry_rate_limit = retry_rate_limit
        self.max_rate_limit_retries = max(0, max_rate_limit_retries)
        self.default_rate_limit_wait = max(0.0, default_rate_limit_wait)
        self.max_rate_limit_wait = max(0.0, max_rate_limit_wait)
        self.stop_on_daily_quota = stop_on_daily_quota
        self._clock = clock_fn
        self._sleep = sleep_fn
        self._last_call_at: float | None = None

        self.calls_attempted = 0
        self.sleep_seconds_total = 0.0
        self.rate_limit_retries = 0
        self.quota_errors = 0
        self.timeout_errors = 0

    def _pace_before_call(self) -> None:
        if self.min_interval_seconds <= 0.0 or self._last_call_at is None:
            return
        elapsed = self._clock() - self._last_call_at
        wait_for = self.min_interval_seconds - elapsed
        if wait_for > 0.0:
            self._sleep(wait_for)
            self.sleep_seconds_total += wait_for

    def generate_schedule(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = DEFAULT_TEMPERATURE,
        top_p: float = DEFAULT_TOP_P,
        max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
    ) -> ModelGenerationResult:
        retries_used = 0
        while True:
            self._pace_before_call()
            self.calls_attempted += 1
            self._last_call_at = self._clock()
            try:
                result = self.inner_client.generate_schedule(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    top_p=top_p,
                    max_output_tokens=max_output_tokens,
                )
                self._last_call_at = self._clock()
                return result
            except ProviderQuotaExhausted as exc:
                self._last_call_at = self._clock()
                self.quota_errors += 1
                if not exc.retryable:
                    if self.stop_on_daily_quota:
                        raise BenchmarkPauseSignal(
                            "daily_quota_exhausted",
                            "Gemini daily quota exhausted (429 PerDay); checkpoint saved for --resume.",
                        ) from exc
                    raise
                if not self.retry_rate_limit or retries_used >= self.max_rate_limit_retries:
                    raise
                raw_wait = (
                    float(exc.retry_after)
                    if exc.retry_after is not None
                    else self.default_rate_limit_wait
                )
                wait_for = min(raw_wait + 1.0, self.max_rate_limit_wait)
                if wait_for > 0.0:
                    self._sleep(wait_for)
                    self.sleep_seconds_total += wait_for
                retries_used += 1
                self.rate_limit_retries += 1
            except ProviderTimeout:
                self._last_call_at = self._clock()
                self.timeout_errors += 1
                raise

    def stats(self) -> dict[str, Any]:
        return {
            "calls_attempted": self.calls_attempted,
            "sleep_seconds_total": round(self.sleep_seconds_total, 3),
            "rate_limit_retries": self.rate_limit_retries,
            "quota_errors": self.quota_errors,
            "timeout_errors": self.timeout_errors,
            "min_interval_seconds": round(self.min_interval_seconds, 3),
        }


class DryRunPlanningModelClient:
    """Deterministic local PlanningModelClient for dry-run verification without network."""

    def __init__(
        self,
        *,
        profile: Literal["clean", "adversarial-repair"] = "clean",
    ) -> None:
        self.profile = profile
        self.model_name = f"dry-run-{profile}"

    @staticmethod
    def _build_grounded_json(payload: dict[str, Any]) -> str:
        days_count = int(payload["trip"]["days"])
        pois = list(payload["allowed_poi_registry"])
        intercity_mode = payload["transport"]["intercity"]["selected_mode"]
        local_mode = payload["transport"]["local"]["selected_mode"]
        origin_id = payload["trip"]["origin"]["place_id"]
        dest_id = payload["trip"]["destination"]["place_id"]
        has_feedback = bool(payload.get("repair_hints") or payload.get("validation_feedback"))

        max_per_day = 1 if has_feedback else 3
        selected = pois[: days_count * max_per_day]

        day_entries = []
        for day_num in range(1, days_count + 1):
            day_pois = selected[day_num - 1 :: days_count]
            stops = [
                {
                    "poi_id": p["poi_id"],
                    "visit_minutes": p["visit_minutes_range"]["lower"],
                }
                for p in day_pois
            ]
            transit_legs = []
            if day_num == 1 and origin_id != dest_id:
                transit_legs.append(
                    {
                        "from_ref": origin_id,
                        "to_ref": dest_id,
                        "scope": "intercity",
                        "mode": intercity_mode,
                    }
                )
            if stops:
                transit_legs.append(
                    {
                        "from_ref": dest_id,
                        "to_ref": stops[0]["poi_id"],
                        "scope": "local",
                        "mode": local_mode,
                    }
                )
            day_entries.append(
                {
                    "day_number": day_num,
                    "stops": stops,
                    "transit_legs": transit_legs,
                }
            )

        return json.dumps(
            {
                "days": day_entries,
                "rationale": f"Lịch trình {days_count} ngày tuân thủ danh mục POI đã khóa.",
            },
            ensure_ascii=False,
        )

    def generate_schedule(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = DEFAULT_TEMPERATURE,
        top_p: float = DEFAULT_TOP_P,
        max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
    ) -> ModelGenerationResult:
        del system_prompt, temperature, top_p, max_output_tokens
        payload = json.loads(user_prompt)
        attempt = int(payload.get("attempt", 0))
        pois = list(payload.get("allowed_poi_registry") or [])
        poi_ids = [p["poi_id"] for p in pois]

        if self.profile == "adversarial-repair" and attempt == 0 and pois:
            if "C01-N1" in poi_ids:
                # Controlled hallucinated POI ID -> blocked by PlanValidatorV2 -> repaired attempt 1
                raw_text = json.dumps(
                    {
                        "days": [
                            {
                                "day_number": 1,
                                "stops": [{"poi_id": "POI_FAKE_DRYRUN", "visit_minutes": 60}],
                                "transit_legs": [],
                            }
                        ],
                        "rationale": "Đề xuất thử nghiệm chứa ID ngoài ngữ cảnh.",
                    },
                    ensure_ascii=False,
                )
            elif "C02-NB-P1" in poi_ids and int(payload["trip"]["budget_vnd"]) >= 2_500_000:
                # Controlled dwell=0 & overpacked day -> blocked -> repaired attempt 1
                raw_text = json.dumps(
                    {
                        "days": [
                            {
                                "day_number": 1,
                                "stops": [{"poi_id": pois[0]["poi_id"], "visit_minutes": 0}],
                                "transit_legs": [],
                            },
                            {
                                "day_number": 2,
                                "stops": [
                                    {
                                        "poi_id": pois[min(1, len(pois) - 1)]["poi_id"],
                                        "visit_minutes": pois[min(1, len(pois) - 1)][
                                            "visit_minutes_range"
                                        ]["lower"],
                                    }
                                ],
                                "transit_legs": [],
                            },
                        ],
                        "rationale": "Đề xuất thử nghiệm vi phạm min_dwell_min=0.",
                    },
                    ensure_ascii=False,
                )
            else:
                raw_text = self._build_grounded_json(payload)
        else:
            raw_text = self._build_grounded_json(payload)

        input_tokens = max(120, len(user_prompt) // 4)
        output_tokens = max(80, len(raw_text) // 4)
        return ModelGenerationResult(
            raw_text=raw_text,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            model_name=self.model_name,
        )


def _build_plan_snapshot(request: PlanRequestV2, response: PlanResponseV2) -> dict[str, Any]:
    """Capture sanitized response structure for blind rubric export and analysis."""
    return {
        "trip_summary": {
            "origin": response.resolved_locations.origin.name,
            "destination": response.resolved_locations.destination.name,
            "days": request.days,
            "travelers": request.travelers,
            "trip_type": request.trip_type,
            "budget_vnd": request.budget_vnd,
            "interests": list(request.interests),
            "intercity_mode": response.transport.intercity.selected_mode,
            "local_mode": response.transport.local.selected_mode,
        },
        "days": [
            {
                "day_number": day.day_number,
                "stops": [
                    {
                        "kind": stop.kind,
                        "name": stop.name,
                        "poi_id": stop.poi_id,
                        "arrival_time": stop.arrival_time,
                        "departure_time": stop.departure_time,
                        "visit_minutes": stop.visit_minutes,
                    }
                    for stop in day.stops
                ],
                "legs": [
                    {
                        "scope": leg.scope,
                        "mode": leg.mode,
                        "route_support": leg.route_support,
                        "duration_minutes_range": (
                            leg.duration_minutes_range.model_dump()
                            if leg.duration_minutes_range is not None
                            else None
                        ),
                    }
                    for leg in day.legs
                ],
            }
            for day in response.days
        ],
        "budget": {
            "manifest_complete": response.budget.manifest_complete,
            "missing_cost_ids": list(response.budget.missing_cost_ids),
            "known_subtotal_range_vnd": response.budget.known_subtotal_range_vnd.model_dump(),
            "total_range_vnd": (
                response.budget.total_range_vnd.model_dump()
                if response.budget.total_range_vnd is not None
                else None
            ),
            "within_budget": response.budget.within_budget,
        },
        "explanations": [
            {"explanation_id": exp.explanation_id, "text": exp.text}
            for exp in response.explanations
        ],
        "rag_citations": [
            {
                "citation_id": c.citation_id,
                "chunk_id": c.chunk_id,
                "title": c.title,
                "license": c.license,
                "source_url": c.source_url,
                "excerpt": c.excerpt,
            }
            for c in response.rag_citations
        ],
        "warnings": [{"code": w.code, "message": w.message} for w in response.warnings],
        "soft_score": response.validation.soft_score.model_dump(),
    }


def _evaluate_oracle_pass(spec: EvalCaseSpec, response: PlanResponseV2) -> tuple[bool, int]:
    violation_codes = [v.code for v in response.validation.violations]
    unknown_codes = [u.code for u in response.validation.unknowns]
    safety_violation = (
        1 if response.feasibility == "feasible" and len(violation_codes) > 0 else 0
    )

    status_ok = spec.expected_status is None or response.status == spec.expected_status
    feas_ok = (
        spec.expected_feasibility is None or response.feasibility == spec.expected_feasibility
    )
    total_ok = spec.expected_total_vnd is None or (
        response.budget.total_range_vnd is not None
        and response.budget.total_range_vnd.upper == spec.expected_total_vnd
    )
    violations_ok = set(spec.expected_violation_codes) <= set(violation_codes)
    unknowns_ok = set(spec.expected_unknown_codes) <= set(unknown_codes)
    rag_ok = not any(
        c.chunk_id in spec.forbidden_rag_chunk_ids for c in response.rag_citations
    )
    passed = (
        spec.expected_error_code is None
        and status_ok
        and feas_ok
        and total_ok
        and violations_ok
        and unknowns_ok
        and rag_ok
    )
    return passed, safety_violation


@dataclass(frozen=True)
class BenchmarkRunOutcome:
    """Result returned by `BenchmarkCLIExecutor.run`."""

    exit_code: int
    paused_reason: str | None
    total_scheduled: int
    completed_runs: int
    newly_executed_runs: int
    checkpoint_path: Path
    analysis_json_path: Path | None
    report_md_path: Path | None
    rubric_result: RubricExportResult | None
    pacing_stats: dict[str, Any]


class BenchmarkCLIExecutor:
    """Executes the 120-run H/L/M0/M1 sweep with JSONL checkpoints and `--resume`."""

    def __init__(
        self,
        *,
        model_client: PlanningModelClient,
        data_source: Literal["dry_run", "gemini_live"] = "dry_run",
        model_name: str = "dry-run",
        temperature: float = DEFAULT_TEMPERATURE,
        top_p: float = DEFAULT_TOP_P,
        max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
        progress_fn: Callable[[str], None] | None = None,
    ) -> None:
        self.model_client = model_client
        self.data_source = data_source
        self.model_name = model_name
        self.temperature = temperature
        self.top_p = top_p
        self.max_output_tokens = max_output_tokens
        self.progress_fn = progress_fn

    def _emit(self, message: str) -> None:
        if self.progress_fn is not None:
            self.progress_fn(message)

    def run(
        self,
        *,
        output_dir: Path,
        resume: bool = False,
        case_ids: list[str] | None = None,
        configs: list[EvalMode] | None = None,
        llm_repeats: int = 3,
        manifest_version: str | None = EXPECTED_MANIFEST_VERSION,
        ignore_manifest_mismatch: bool = False,
        seed: int = 20261203,
        export_rubric: bool = True,
        analyze: bool = True,
    ) -> BenchmarkRunOutcome:
        output_dir.mkdir(parents=True, exist_ok=True)
        checkpoint_path = output_dir / "runs.jsonl"

        base_catalog = load_eval_catalog()
        base_cost = load_eval_cost_catalog()
        all_cases = build_eval_cases_v1(catalog=base_catalog, cost_catalog=base_cost)
        if case_ids:
            wanted_cases = set(case_ids)
            selected_cases = [c for c in all_cases if c.case_id in wanted_cases]
            missing = sorted(wanted_cases - {c.case_id for c in selected_cases})
            if missing:
                raise ValueError(f"Unknown case_id(s): {', '.join(missing)}")
        else:
            selected_cases = all_cases

        case_map = {c.case_id: c for c in selected_cases}
        schedule = build_interleaved_schedule(
            [c.case_id for c in selected_cases],
            llm_repeats=llm_repeats,
        )
        if configs:
            allowed_configs = set(configs)
            schedule = [item for item in schedule if item[1] in allowed_configs]

        existing_records: list[dict[str, Any]] = []
        completed_ids: set[str] = set()
        if resume and checkpoint_path.is_file():
            existing_records = load_jsonl_records(checkpoint_path)
            if not ignore_manifest_mismatch and manifest_version:
                mismatched_versions = {
                    str(r.get("manifest_version"))
                    for r in existing_records
                    if r.get("manifest_version") and r.get("manifest_version") != manifest_version
                }
                if mismatched_versions:
                    raise ValueError(
                        f"Checkpoint manifest_version mismatch: {sorted(mismatched_versions)} "
                        f"!= {manifest_version!r}"
                    )
            completed_ids = {str(r["run_id"]) for r in existing_records}
            self._emit(
                f"Resuming from {checkpoint_path}: {len(completed_ids)}/{len(schedule)} runs already done."
            )
        elif not resume and checkpoint_path.exists():
            checkpoint_path.write_text("", encoding="utf-8")

        rag_retriever = LockedEvalRAGRetriever()
        newly_executed = 0
        paused_reason: str | None = None
        open_mode = "a" if resume else "w"

        with checkpoint_path.open(open_mode, encoding="utf-8") as handle:
            for idx, (cid, mode, run_index) in enumerate(schedule, start=1):
                run_id = f"{cid}-{mode}-R{run_index}"
                if run_id in completed_ids:
                    continue

                spec = case_map[cid]
                active_catalog = spec.catalog or base_catalog
                active_cost = (
                    spec.cost_catalog
                    if spec.cost_catalog is not None
                    else (base_cost if spec.use_default_cost_catalog else None)
                )

                llm_planner = (
                    LLMPlanningAgentV2(
                        active_catalog,
                        self.model_client,
                        eval_mode=mode,
                        cost_catalog=active_cost,
                        temperature=self.temperature,
                        top_p=self.top_p,
                        max_output_tokens=self.max_output_tokens,
                    )
                    if mode in ("L", "M0", "M1")
                    else None
                )
                service = CoordinatorPlanServiceV2(
                    active_catalog,
                    cost_catalog=active_cost,
                    use_default_cost_catalog=spec.use_default_cost_catalog,
                    limits=ResourceLimits(),
                    eval_mode=mode,
                    llm_planner=llm_planner,
                    rag_retriever=rag_retriever if mode == "M1" else None,
                    max_repair_rounds=2,
                )

                try:
                    record = self._execute_single_run(
                        run_id=run_id,
                        spec=spec,
                        mode=mode,
                        run_index=run_index,
                        service=service,
                        manifest_version=manifest_version,
                    )
                except BenchmarkPauseSignal as pause:
                    paused_reason = pause.reason
                    handle.flush()
                    self._emit(
                        f"Paused cleanly at [{idx}/{len(schedule)}] {run_id}: {pause.detail}"
                    )
                    break
                except KeyboardInterrupt:
                    paused_reason = "keyboard_interrupt"
                    handle.flush()
                    self._emit(f"Interrupted cleanly at [{idx}/{len(schedule)}] {run_id}.")
                    break

                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                handle.flush()
                completed_ids.add(run_id)
                newly_executed += 1

                status_label = record.get("feasibility") or record.get("error_code") or "error"
                elapsed_ms = (record.get("resource_usage") or {}).get("elapsed_ms", 0)
                self._emit(
                    f"[{len(completed_ids)}/{len(schedule)}] {run_id} -> "
                    f"HTTP {record['http_status']} {status_label} "
                    f"(oracle={record['passed_oracle']}, {elapsed_ms}ms)"
                )

        pacing_stats = (
            self.model_client.stats()
            if isinstance(self.model_client, PacedPlanningModelClient)
            else {}
        )
        all_records = load_jsonl_records(checkpoint_path) if checkpoint_path.is_file() else []

        if paused_reason is not None:
            return BenchmarkRunOutcome(
                exit_code=2,
                paused_reason=paused_reason,
                total_scheduled=len(schedule),
                completed_runs=len(all_records),
                newly_executed_runs=newly_executed,
                checkpoint_path=checkpoint_path,
                analysis_json_path=None,
                report_md_path=None,
                rubric_result=None,
                pacing_stats=pacing_stats,
            )

        analysis_json_path: Path | None = None
        report_md_path: Path | None = None
        if analyze and all_records:
            analysis = analyze_benchmark_records(all_records, manifest_version=manifest_version)
            analysis["pacing_stats"] = pacing_stats
            analysis_json_path = output_dir / "analysis_summary.json"
            analysis_json_path.write_text(
                json.dumps(analysis, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            report_md_path = output_dir / "timeline_repair_report.md"
            report_md_path.write_text(
                render_timeline_analysis_markdown(analysis),
                encoding="utf-8",
            )

        rubric_result: RubricExportResult | None = None
        if export_rubric and all_records:
            rubric_result = export_blind_rubric_packets(
                all_records,
                output_dir / "rubric_packets",
                seed=seed,
                manifest_version=manifest_version,
            )

        return BenchmarkRunOutcome(
            exit_code=0,
            paused_reason=None,
            total_scheduled=len(schedule),
            completed_runs=len(all_records),
            newly_executed_runs=newly_executed,
            checkpoint_path=checkpoint_path,
            analysis_json_path=analysis_json_path,
            report_md_path=report_md_path,
            rubric_result=rubric_result,
            pacing_stats=pacing_stats,
        )

    def _execute_single_run(
        self,
        *,
        run_id: str,
        spec: EvalCaseSpec,
        mode: EvalMode,
        run_index: int,
        service: CoordinatorPlanServiceV2,
        manifest_version: str | None,
    ) -> dict[str, Any]:
        started_at = datetime.now(UTC).isoformat()
        started_perf = time.perf_counter()
        budget = RequestBudget(
            limits=BudgetLimits(
                external_http_calls=32,
                search_calls=6,
                model_calls=5,
                total_tokens=16_000,
                deadline_seconds=90.0,
            )
        )
        with request_scope(budget):
            try:
                response, trace = service.plan_with_trace(spec.request, request_id=run_id)
            except ApiError as err:
                elapsed_ms = max(0, int((time.perf_counter() - started_perf) * 1000))
                passed = (
                    spec.expected_error_code is not None
                    and err.code == spec.expected_error_code
                )
                return {
                    "run_id": run_id,
                    "case_id": spec.case_id,
                    "category": spec.category,
                    "config": mode,
                    "run_index": run_index,
                    "manifest_version": manifest_version,
                    "data_source": self.data_source,
                    "model_name": "heuristic" if mode == "H" else self.model_name,
                    "executed_at": started_at,
                    "http_status": err.status_code,
                    "status": None,
                    "feasibility": None,
                    "error_code": err.code,
                    "violations": [],
                    "unknowns": [],
                    "rag_citation_count": 0,
                    "resource_usage": {
                        "external_http_calls": budget.external_http_calls,
                        "model_calls": budget.model_calls,
                        "total_tokens": budget.total_tokens,
                        "elapsed_ms": elapsed_ms,
                        "repair_rounds": 0,
                        "termination_reason": "api_error",
                    },
                    "passed_oracle": passed,
                    "hard_safety_violation": 0,
                    "timeline_oracle": None,
                    "repair_trace": None,
                    "plan_snapshot": None,
                }

        bundle = service.poi_agent.prepare(spec.request)
        tl_check = verify_timeline_oracle_response(
            spec.case_id,
            spec.request,
            response,
            poi_registry=bundle.poi_registry,
        )
        passed_oracle, safety_violation = _evaluate_oracle_pass(spec, response)
        violation_codes = [v.code for v in response.validation.violations]
        unknown_codes = [u.code for u in response.validation.unknowns]
        assert isinstance(trace, PlanExecutionTrace)

        return {
            "run_id": run_id,
            "case_id": spec.case_id,
            "category": spec.category,
            "config": mode,
            "run_index": run_index,
            "manifest_version": manifest_version,
            "data_source": self.data_source,
            "model_name": "heuristic" if mode == "H" else self.model_name,
            "executed_at": started_at,
            "http_status": 200,
            "status": response.status,
            "feasibility": response.feasibility,
            "error_code": None,
            "violations": violation_codes,
            "unknowns": unknown_codes,
            "rag_citation_count": len(response.rag_citations),
            "resource_usage": response.resource_usage.model_dump(),
            "passed_oracle": passed_oracle,
            "hard_safety_violation": safety_violation,
            "timeline_oracle": asdict(tl_check),
            "repair_trace": trace.to_dict(),
            "plan_snapshot": _build_plan_snapshot(spec.request, response),
        }


def _resolve_gemini_api_key() -> str | None:
    return (
        os.getenv("SE214_GEMINI_API_KEY")
        or os.getenv("GEMINI_API_KEY")
        or None
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.eval.benchmark_cli",
        description="SE214 SCRUM-41 Benchmark Runner (120 runs H/L/M0/M1, RPM pacing & resume).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_verify = sub.add_parser("verify-manifest", help="Verify locked manifest.json SHA-256 hashes.")
    p_verify.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    p_verify.add_argument("--expected-version", default=EXPECTED_MANIFEST_VERSION)

    p_run = sub.add_parser("run", help="Run the 120-run H/L/M0/M1 benchmark sweep.")
    p_run.add_argument("--mode", choices=["dry-run", "live"], default="dry-run")
    p_run.add_argument(
        "--dry-run-profile",
        choices=["clean", "adversarial-repair"],
        default="clean",
    )
    p_run.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    p_run.add_argument("--resume", action="store_true")
    p_run.add_argument("--ignore-manifest-mismatch", action="store_true")
    p_run.add_argument("--cases", nargs="+", default=None)
    p_run.add_argument("--configs", nargs="+", choices=["H", "L", "M0", "M1"], default=None)
    p_run.add_argument("--llm-repeats", type=int, default=3)
    p_run.add_argument("--rpm", type=float, default=10.0)
    p_run.add_argument("--min-interval-seconds", type=float, default=None)
    p_run.add_argument("--max-rate-limit-retries", type=int, default=2)
    p_run.add_argument("--max-rate-limit-wait", type=float, default=65.0)
    p_run.add_argument(
        "--stop-on-daily-quota",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    p_run.add_argument("--provider-timeout", type=float, default=30.0)
    p_run.add_argument(
        "--model",
        default=os.getenv("SE214_GEMINI_MODEL") or DEFAULT_MODEL,
    )
    p_run.add_argument("--seed", type=int, default=20261203)
    p_run.add_argument("--no-analyze", action="store_true")
    p_run.add_argument("--no-export-rubric", action="store_true")

    p_analyze = sub.add_parser("analyze", help="Analyze JSONL checkpoint and render report.")
    p_analyze.add_argument("--input", type=Path, required=True)
    p_analyze.add_argument("--output-dir", type=Path, default=None)
    p_analyze.add_argument("--rubric-csv", type=Path, action="append", default=[])
    p_analyze.add_argument("--unblind-key", type=Path, default=None)

    p_rubric = sub.add_parser("export-rubric", help="Export blind 0..4 rubric sheets.")
    p_rubric.add_argument("--input", type=Path, required=True)
    p_rubric.add_argument("--output-dir", type=Path, required=True)
    p_rubric.add_argument("--seed", type=int, default=20261203)
    p_rubric.add_argument("--include-all-cases", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "verify-manifest":
        try:
            manifest = verify_locked_manifest(
                args.manifest,
                expected_version=args.expected_version or None,
            )
        except (FileNotFoundError, ValueError) as exc:
            print(f"[ERROR] Manifest verification failed: {exc}", file=sys.stderr)
            return 1
        print(
            f"[OK] Manifest verified: version={manifest['manifest_version']} "
            f"cases={manifest['case_count']} nominal_runs={manifest['nominal_runs_per_full_sweep']} "
            f"files={len(manifest['sha256_hashes'])}"
        )
        return 0

    if args.command == "run":
        try:
            manifest = verify_locked_manifest(MANIFEST_PATH)
        except (FileNotFoundError, ValueError) as exc:
            print(f"[ERROR] Locked manifest invalid: {exc}", file=sys.stderr)
            return 1

        http_client: httpx.Client | None = None
        try:
            if args.mode == "live":
                api_key = _resolve_gemini_api_key()
                if not api_key:
                    print(
                        "[ERROR] SE214_GEMINI_API_KEY is required for --mode live "
                        "(or use --mode dry-run).",
                        file=sys.stderr,
                    )
                    return 1
                http_client = httpx.Client(
                    headers={"x-goog-api-key": api_key},
                    follow_redirects=False,
                )
                provider_http = ProviderHttp(
                    "gemini",
                    http_client,
                    timeout_seconds=args.provider_timeout,
                )
                text_model = GeminiTextModel(provider_http, model=args.model)
                inner_client: PlanningModelClient = TextModelPlanningClient(text_model)
                model_client: PlanningModelClient = PacedPlanningModelClient(
                    inner_client,
                    rpm=args.rpm,
                    min_interval_seconds=args.min_interval_seconds,
                    max_rate_limit_retries=args.max_rate_limit_retries,
                    max_rate_limit_wait=args.max_rate_limit_wait,
                    stop_on_daily_quota=args.stop_on_daily_quota,
                )
                data_source: Literal["dry_run", "gemini_live"] = "gemini_live"
                model_name = args.model
            else:
                dry_client = DryRunPlanningModelClient(profile=args.dry_run_profile)
                model_client = PacedPlanningModelClient(
                    dry_client,
                    rpm=0.0,
                    min_interval_seconds=args.min_interval_seconds or 0.0,
                    stop_on_daily_quota=args.stop_on_daily_quota,
                )
                data_source = "dry_run"
                model_name = dry_client.model_name

            executor = BenchmarkCLIExecutor(
                model_client=model_client,
                data_source=data_source,
                model_name=model_name,
                temperature=float(manifest["model_config"]["temperature"]),
                top_p=float(manifest["model_config"]["top_p"]),
                max_output_tokens=int(manifest["model_config"]["max_output_tokens_per_call"]),
                progress_fn=lambda msg: print(msg, flush=True),
            )
            outcome = executor.run(
                output_dir=args.output_dir,
                resume=args.resume,
                case_ids=args.cases,
                configs=args.configs,
                llm_repeats=args.llm_repeats,
                manifest_version=manifest["manifest_version"],
                ignore_manifest_mismatch=args.ignore_manifest_mismatch,
                seed=args.seed,
                export_rubric=not args.no_export_rubric,
                analyze=not args.no_analyze,
            )
        except ValueError as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 1
        finally:
            if http_client is not None:
                http_client.close()

        if outcome.exit_code == 2:
            print(
                f"[PAUSED] {outcome.completed_runs}/{outcome.total_scheduled} runs saved to "
                f"{outcome.checkpoint_path}. Resume with:\n"
                f"  python -m app.eval.benchmark_cli run --mode {args.mode} "
                f"--output-dir {args.output_dir} --resume"
            )
            return 2

        print(
            f"[DONE] Completed {outcome.completed_runs}/{outcome.total_scheduled} runs "
            f"(new={outcome.newly_executed_runs}). Checkpoint: {outcome.checkpoint_path}"
        )
        if outcome.report_md_path:
            print(f"[REPORT] {outcome.report_md_path}")
        if outcome.rubric_result:
            print(
                f"[RUBRIC] {outcome.rubric_result.item_count} blind items -> "
                f"{outcome.rubric_result.output_dir}"
            )
        return 0

    if args.command == "analyze":
        records = load_jsonl_records(args.input)
        rubric_agg = None
        if args.rubric_csv:
            if not args.unblind_key:
                print("[ERROR] --unblind-key is required when --rubric-csv is given.", file=sys.stderr)
                return 1
            rubric_agg = aggregate_rubric_scores(args.rubric_csv, args.unblind_key)
        manifest_ver = (
            json.loads(MANIFEST_PATH.read_text(encoding="utf-8")).get("manifest_version")
            if MANIFEST_PATH.is_file()
            else None
        )
        analysis = analyze_benchmark_records(
            records,
            manifest_version=manifest_ver,
            rubric_aggregation=rubric_agg,
        )
        out_dir = args.output_dir or args.input.parent
        out_dir.mkdir(parents=True, exist_ok=True)
        summary_path = out_dir / "analysis_summary.json"
        summary_path.write_text(
            json.dumps(analysis, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        report_path = out_dir / "timeline_repair_report.md"
        report_path.write_text(render_timeline_analysis_markdown(analysis), encoding="utf-8")
        print(f"[OK] Analysis written to {summary_path} and {report_path}")
        return 0

    if args.command == "export-rubric":
        records = load_jsonl_records(args.input)
        manifest_ver = (
            json.loads(MANIFEST_PATH.read_text(encoding="utf-8")).get("manifest_version")
            if MANIFEST_PATH.is_file()
            else None
        )
        res = export_blind_rubric_packets(
            records,
            args.output_dir,
            seed=args.seed,
            include_all_cases=args.include_all_cases,
            manifest_version=manifest_ver,
        )
        print(f"[OK] Exported {res.item_count} blind items to {res.output_dir}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
