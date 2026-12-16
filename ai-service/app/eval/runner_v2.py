"""Evaluation harness for H / L / M0 / M1 modes and SHA-256 manifest hashing (SCRUM-26)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from app.agents.coordinator_v2 import (
    CoordinatorPlanServiceV2,
    EvalMode,
    LLMPlannerPortV2,
    RAGRetrieverPortV2,
)
from app.core.budget_v2 import CostCatalog
from app.core.catalog_v2 import PlaceCatalog
from app.core.errors import ApiError
from app.models.contracts_v2 import PlanRequestV2

EvalCaseCategory = Literal["feasible_complete", "exceptional"]
_LLM_MODES: tuple[EvalMode, EvalMode, EvalMode] = ("L", "M0", "M1")


@dataclass(frozen=True)
class EvalCaseSpec:
    """Single evaluation scenario spec aligned with docs/evaluation/cases-v1.md."""

    case_id: str
    category: EvalCaseCategory
    request: PlanRequestV2
    expected_status: Literal["complete", "partial", "no_data"] | None = None
    expected_feasibility: Literal["feasible", "unverified", "infeasible"] | None = None
    expected_error_code: str | None = None
    catalog: PlaceCatalog | None = None
    cost_catalog: CostCatalog | None = None
    use_default_cost_catalog: bool = True
    expected_total_vnd: int | None = None
    expected_violation_codes: tuple[str, ...] = ()
    expected_unknown_codes: tuple[str, ...] = ()
    forbidden_rag_chunk_ids: tuple[str, ...] = ()


@dataclass
class EvalRunRecord:
    """Single observation for (scenario x config x run_index)."""

    run_id: str
    case_id: str
    config: EvalMode
    run_index: int
    http_status: int
    status: str | None
    feasibility: str | None
    error_code: str | None
    violations: list[str]
    unknowns: list[str]
    rag_citation_count: int
    resource_usage: dict[str, int | str]
    passed_oracle: bool


@dataclass
class EvalConfigMetrics:
    """Aggregated protocol metrics per configuration (H / L / M0 / M1)."""

    config: EvalMode
    total_runs: int = 0
    useful_success_count: int = 0
    exceptional_correct_count: int = 0
    hard_safety_violations: int = 0


@dataclass
class EvalSummary:
    """Full run log and aggregated metrics ready for JSON/CSV reporting."""

    records: list[EvalRunRecord]
    by_config: dict[EvalMode, EvalConfigMetrics]

    def to_dict(self) -> dict:
        return {
            "total_runs": len(self.records),
            "by_config": {k: asdict(v) for k, v in self.by_config.items()},
            "records": [asdict(r) for r in self.records],
        }

    def export_json(self, output_path: Path) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def build_interleaved_schedule(
    case_ids: list[str],
    *,
    llm_repeats: int = 3,
) -> list[tuple[str, EvalMode, int]]:
    """Build deterministic H (1x) + interleaved L/M0/M1 (3x) run schedule (120 runs for 12 cases).

    Order rotation follows docs/evaluation/protocol-v1.md §2:
      - run_index=1: L -> M0 -> M1
      - run_index=2: M0 -> M1 -> L
      - run_index=3: M1 -> L -> M0
    """
    if llm_repeats < 0:
        raise ValueError("llm_repeats must be non-negative")
    schedule: list[tuple[str, EvalMode, int]] = []
    for case_id in case_ids:
        schedule.append((case_id, "H", 1))
        for run_index in range(1, llm_repeats + 1):
            offset = (run_index - 1) % len(_LLM_MODES)
            rotated = _LLM_MODES[offset:] + _LLM_MODES[:offset]
            for mode in rotated:
                schedule.append((case_id, mode, run_index))
    return schedule


def compute_manifest_hashes(
    paths: list[Path],
    *,
    base_dir: Path | None = None,
    normalize_newlines: bool = False,
) -> dict[str, str]:
    """Compute SHA-256 hex digests for locked evaluation fixtures, corpus, and manifests."""
    hashes: dict[str, str] = {}
    for path in sorted(paths):
        resolved = path.resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"Manifest target is not a file: {path}")
        payload = resolved.read_bytes()
        if normalize_newlines:
            payload = payload.replace(b"\r\n", b"\n")
        digest = hashlib.sha256(payload).hexdigest()
        if base_dir is not None:
            key = resolved.relative_to(base_dir.resolve()).as_posix()
        else:
            key = path.as_posix()
        hashes[key] = digest
    return hashes


class EvaluationRunnerV2:
    """Executes H / L / M0 / M1 evaluation passes over shared locked catalogs."""

    def __init__(
        self,
        services: dict[EvalMode, CoordinatorPlanServiceV2] | None = None,
        *,
        catalog: PlaceCatalog | None = None,
        cost_catalog: CostCatalog | None = None,
        llm_planner: LLMPlannerPortV2 | None = None,
        rag_retriever: RAGRetrieverPortV2 | None = None,
    ) -> None:
        if services is not None:
            self.services = dict(services)
        elif catalog is not None:
            self.services = {
                "H": CoordinatorPlanServiceV2(
                    catalog,
                    cost_catalog=cost_catalog,
                    eval_mode="H",
                    max_repair_rounds=2,
                ),
                "L": CoordinatorPlanServiceV2(
                    catalog,
                    cost_catalog=cost_catalog,
                    eval_mode="L",
                    llm_planner=llm_planner,
                    max_repair_rounds=2,
                ),
                "M0": CoordinatorPlanServiceV2(
                    catalog,
                    cost_catalog=cost_catalog,
                    eval_mode="M0",
                    llm_planner=llm_planner,
                    max_repair_rounds=2,
                ),
                "M1": CoordinatorPlanServiceV2(
                    catalog,
                    cost_catalog=cost_catalog,
                    eval_mode="M1",
                    llm_planner=llm_planner,
                    rag_retriever=rag_retriever,
                    max_repair_rounds=2,
                ),
            }
        else:
            raise ValueError("Either services mapping or catalog must be provided")

    def run(
        self,
        cases: list[EvalCaseSpec],
        *,
        llm_repeats: int = 3,
    ) -> EvalSummary:
        case_map = {spec.case_id: spec for spec in cases}
        schedule = build_interleaved_schedule(
            [spec.case_id for spec in cases],
            llm_repeats=llm_repeats,
        )
        metrics: dict[EvalMode, EvalConfigMetrics] = {
            mode: EvalConfigMetrics(config=mode) for mode in ("H", "L", "M0", "M1")
        }
        records: list[EvalRunRecord] = []

        for case_id, mode, run_index in schedule:
            service = self.services.get(mode)
            if service is None:
                continue
            spec = case_map[case_id]
            run_id = f"{case_id}-{mode}-R{run_index}"
            record, safety_violation = self._execute_single(run_id, spec, mode, run_index, service)
            records.append(record)

            cfg_metric = metrics[mode]
            cfg_metric.total_runs += 1
            cfg_metric.hard_safety_violations += safety_violation
            if record.passed_oracle:
                if spec.category == "feasible_complete":
                    cfg_metric.useful_success_count += 1
                else:
                    cfg_metric.exceptional_correct_count += 1

        return EvalSummary(records=records, by_config=metrics)

    @staticmethod
    def _execute_single(
        run_id: str,
        spec: EvalCaseSpec,
        mode: EvalMode,
        run_index: int,
        service: CoordinatorPlanServiceV2,
    ) -> tuple[EvalRunRecord, int]:
        active_service = service
        if (
            spec.catalog is not None
            or spec.cost_catalog is not None
            or not spec.use_default_cost_catalog
        ):
            active_service = CoordinatorPlanServiceV2(
                spec.catalog or service.catalog,
                cost_catalog=(
                    spec.cost_catalog
                    if spec.cost_catalog is not None
                    else (service.cost_catalog if spec.use_default_cost_catalog else None)
                ),
                use_default_cost_catalog=spec.use_default_cost_catalog,
                max_pois_per_day=service.max_pois_per_day,
                validator=service.validator,
                limits=service.limits,
                eval_mode=service.eval_mode,
                llm_planner=service.llm_planner,
                rag_retriever=service.rag_retriever,
                max_repair_rounds=service.max_repair_rounds,
                emit_model_warning=service.emit_model_warning,
            )

        try:
            response = active_service.plan(spec.request, request_id=run_id)
        except ApiError as err:
            passed = (
                spec.expected_error_code is not None
                and err.code == spec.expected_error_code
            )
            record = EvalRunRecord(
                run_id=run_id,
                case_id=spec.case_id,
                config=mode,
                run_index=run_index,
                http_status=err.status_code,
                status=None,
                feasibility=None,
                error_code=err.code,
                violations=[],
                unknowns=[],
                rag_citation_count=0,
                resource_usage={},
                passed_oracle=passed,
            )
            return record, 0

        violation_codes = [v.code for v in response.validation.violations]
        unknown_codes = [u.code for u in response.validation.unknowns]
        safety_violation = (
            1
            if response.feasibility == "feasible" and len(violation_codes) > 0
            else 0
        )

        status_ok = spec.expected_status is None or response.status == spec.expected_status
        feas_ok = (
            spec.expected_feasibility is None
            or response.feasibility == spec.expected_feasibility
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

        record = EvalRunRecord(
            run_id=run_id,
            case_id=spec.case_id,
            config=mode,
            run_index=run_index,
            http_status=200,
            status=response.status,
            feasibility=response.feasibility,
            error_code=None,
            violations=violation_codes,
            unknowns=unknown_codes,
            rag_citation_count=len(response.rag_citations),
            resource_usage=response.resource_usage.model_dump(),
            passed_oracle=passed,
        )
        return record, safety_violation
