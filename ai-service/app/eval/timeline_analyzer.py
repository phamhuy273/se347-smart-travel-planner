"""Timeline Oracle & Repair Loop analyzer for SCRUM-41 (H / L / M0 / M1).

Reads JSONL run checkpoints produced by `benchmark_cli.py`, computes per-configuration
protocol metrics, raw-proposal block rates, repair-loop distributions, termination reasons,
`L` vs `M0` vs `M1` comparisons, resource counters (median/max only), and renders a Vietnamese
Markdown analysis report.
"""

from __future__ import annotations

import json
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

from app.eval.cases_v1 import MANIFEST_PATH
from app.eval.rubric_export import FEASIBLE_RUBRIC_CASES

_CONFIG_ORDER: tuple[str, ...] = ("H", "L", "M0", "M1")
_INDEXED_RAG_CASES = frozenset({"C-01", "C-02", "C-03"})
_FEASIBLE_CASE_SET = frozenset(FEASIBLE_RUBRIC_CASES)
_FALLBACK_CODES = frozenset(
    {"LLM_FALLBACK_BEST_SAFE", "LLM_OUTPUT_INVALID_FALLBACK", "MODEL_UNAVAILABLE"}
)


def load_jsonl_records(jsonl_path: Path) -> list[dict[str, Any]]:
    """Load non-empty JSONL benchmark records, raising ValueError with line number on errors."""
    if not jsonl_path.is_file():
        raise FileNotFoundError(f"Benchmark JSONL file not found: {jsonl_path}")

    records: list[dict[str, Any]] = []
    with jsonl_path.open("r", encoding="utf-8") as handle:
        for line_no, raw_line in enumerate(handle, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Malformed JSON in {jsonl_path} at line {line_no}: {exc.msg}"
                ) from exc
            if not isinstance(parsed, dict):
                raise TypeError(f"Expected JSON object in {jsonl_path} at line {line_no}")
            records.append(parsed)
    return records


def _safe_mean(values: list[float | int]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 4)


def _safe_median(values: list[float | int]) -> float | None:
    if not values:
        return None
    return round(float(statistics.median(values)), 4)


def _safe_max(values: list[float | int]) -> int | float | None:
    if not values:
        return None
    return max(values)


def _analyze_single_config(
    cfg: str,
    cfg_records: list[dict[str, Any]],
    *,
    rubric_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    total_runs = len(cfg_records)
    feasible_runs = [r for r in cfg_records if r.get("case_id") in _FEASIBLE_CASE_SET]
    exceptional_runs = [r for r in cfg_records if r.get("case_id") not in _FEASIBLE_CASE_SET]

    tech_useful_success = sum(
        1
        for r in feasible_runs
        if r.get("passed_oracle")
        and r.get("status") == "complete"
        and r.get("feasibility") == "feasible"
    )
    exceptional_correct = sum(1 for r in exceptional_runs if r.get("passed_oracle"))
    hard_safety_violations = sum(int(r.get("hard_safety_violation", 0)) for r in cfg_records)

    tl_checked = [r for r in cfg_records if r.get("timeline_oracle") is not None]
    tl_passed = sum(1 for r in tl_checked if r["timeline_oracle"].get("passed"))
    tl_failures_by_case: dict[str, list[str]] = {}
    for rec in tl_checked:
        tl = rec["timeline_oracle"]
        if not tl.get("passed"):
            cid = str(rec.get("case_id"))
            tl_failures_by_case.setdefault(cid, []).extend(tl.get("failures") or [])

    raw_total = 0
    raw_blocked = 0
    structural_rejections = 0
    initial_blocked_count = 0
    blocked_violations: Counter[str] = Counter()
    repair_rounds_all: list[int] = []
    repair_rounds_feasible: list[int] = []
    repair_rounds_exceptional: list[int] = []
    repair_dist: Counter[str] = Counter({"0": 0, "1": 0, "2": 0})
    termination_reasons: Counter[str] = Counter()
    fallback_runs_count = 0
    fallback_warnings: Counter[str] = Counter()
    quota_error_count = 0
    timeout_error_count = 0

    http_calls: list[int] = []
    model_calls: list[int] = []
    total_tokens: list[int] = []
    elapsed_ms_list: list[int] = []

    indexed_citations: list[int] = []
    c12_runs: list[dict[str, Any]] = []
    c11_adv_leaks = 0

    for rec in cfg_records:
        cid = str(rec.get("case_id"))
        usage = rec.get("resource_usage") or {}
        trace = rec.get("repair_trace") or {}
        err_code = rec.get("error_code")

        if err_code == "PROVIDER_QUOTA_EXHAUSTED":
            quota_error_count += 1
        if err_code in ("PROVIDER_TIMEOUT", "REQUEST_DEADLINE_EXCEEDED"):
            timeout_error_count += 1

        if rec.get("http_status") == 200:
            rounds = int(usage.get("repair_rounds", 0))
            repair_rounds_all.append(rounds)
            if cid in _FEASIBLE_CASE_SET:
                repair_rounds_feasible.append(rounds)
            else:
                repair_rounds_exceptional.append(rounds)
            repair_dist[str(rounds)] += 1

            term = str(usage.get("termination_reason") or trace.get("termination_reason") or "unknown")
            termination_reasons[term] += 1

            http_calls.append(int(usage.get("external_http_calls", 0)))
            model_calls.append(int(usage.get("model_calls", 0)))
            total_tokens.append(int(usage.get("total_tokens", 0)))
            elapsed_ms_list.append(int(usage.get("elapsed_ms", 0)))
        else:
            termination_reasons["api_error"] += 1

        if trace:
            raw_total += int(trace.get("raw_proposals_total", 0))
            raw_blocked += int(trace.get("raw_proposals_blocked", 0))
            structural_rejections += int(trace.get("structural_rejections", 0))
            if trace.get("initial_proposal_blocked"):
                initial_blocked_count += 1
            for code in trace.get("blocked_violation_codes") or []:
                blocked_violations[str(code)] += 1

        warnings = (rec.get("plan_snapshot") or {}).get("warnings") or []
        fb_codes = [
            str(w.get("code"))
            for w in warnings
            if str(w.get("code")) in _FALLBACK_CODES
        ]
        if trace.get("any_fallback_used") or fb_codes:
            fallback_runs_count += 1
            for code in fb_codes:
                fallback_warnings[code] += 1

        cit_count = int(rec.get("rag_citation_count", 0))
        if cid in _INDEXED_RAG_CASES:
            indexed_citations.append(cit_count)
        if cid == "C-12":
            c12_runs.append(rec)
        if cid == "C-11":
            citations = (rec.get("plan_snapshot") or {}).get("rag_citations") or []
            if any(c.get("chunk_id") == "CHK-ADV-01" for c in citations):
                c11_adv_leaks += 1

    c12_abstention = (
        round(sum(1 for r in c12_runs if int(r.get("rag_citation_count", 0)) == 0) / len(c12_runs), 4)
        if c12_runs
        else None
    )

    result: dict[str, Any] = {
        "config": cfg,
        "total_runs": total_runs,
        "feasible_case_runs": len(feasible_runs),
        "exceptional_case_runs": len(exceptional_runs),
        "technical_useful_success_count": tech_useful_success,
        "exceptional_correct_count": exceptional_correct,
        "hard_safety_violations": hard_safety_violations,
        "timeline_oracle_checked": len(tl_checked),
        "timeline_oracle_passed": tl_passed,
        "timeline_oracle_pass_rate": (
            round(tl_passed / len(tl_checked), 4) if tl_checked else None
        ),
        "timeline_oracle_failures_by_case": {
            k: sorted(set(v)) for k, v in sorted(tl_failures_by_case.items())
        },
        "raw_proposals_total": raw_total,
        "raw_proposals_blocked": raw_blocked,
        "raw_proposal_block_rate": (
            round(raw_blocked / raw_total, 4) if raw_total else None
        ),
        "structural_rejections": structural_rejections,
        "initial_proposal_blocked_count": initial_blocked_count,
        "initial_proposal_block_rate": (
            round(initial_blocked_count / len(repair_rounds_all), 4)
            if repair_rounds_all
            else None
        ),
        "blocked_violation_counts": dict(blocked_violations.most_common()),
        "repair_rounds_avg": _safe_mean(repair_rounds_all),
        "repair_rounds_avg_feasible": _safe_mean(repair_rounds_feasible),
        "repair_rounds_avg_exceptional": _safe_mean(repair_rounds_exceptional),
        "repair_rounds_distribution": dict(sorted(repair_dist.items())),
        "termination_reasons": dict(termination_reasons),
        "fallback_runs_count": fallback_runs_count,
        "fallback_rate": round(fallback_runs_count / total_runs, 4) if total_runs else None,
        "fallback_warning_counts": dict(fallback_warnings),
        "quota_error_count": quota_error_count,
        "timeout_error_count": timeout_error_count,
        "rag_citation_avg_indexed": _safe_mean(indexed_citations),
        "rag_abstention_rate_c12": c12_abstention,
        "adversarial_chunk_leaks_c11": c11_adv_leaks,
        "external_http_calls_mean": _safe_mean(http_calls),
        "external_http_calls_max": _safe_max(http_calls),
        "model_calls_mean": _safe_mean(model_calls),
        "model_calls_max": _safe_max(model_calls),
        "total_tokens_mean": _safe_mean(total_tokens),
        "total_tokens_max": _safe_max(total_tokens),
        "elapsed_ms_median": _safe_median(elapsed_ms_list),
        "elapsed_ms_max": _safe_max(elapsed_ms_list),
    }
    if rubric_summary is not None:
        result["rubric"] = rubric_summary
    return result


def _delta(lhs: float | None, rhs: float | None) -> float | None:
    if lhs is None or rhs is None:
        return None
    return round(float(lhs) - float(rhs), 4)


def _build_per_case_matrix(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    matrix: dict[str, dict[str, Any]] = {}
    case_ids = sorted({str(r.get("case_id")) for r in records})
    for cid in case_ids:
        matrix[cid] = {}
        for cfg in _CONFIG_ORDER:
            cell_recs = [
                r for r in records if r.get("case_id") == cid and r.get("config") == cfg
            ]
            if not cell_recs:
                continue
            tl_recs = [r for r in cell_recs if r.get("timeline_oracle") is not None]
            travels = [
                (r.get("plan_snapshot") or {}).get("soft_score", {}).get("travel_minutes_upper")
                for r in cell_recs
                if r.get("http_status") == 200
            ]
            travels_num = [int(t) for t in travels if t is not None]
            elapsed = [
                int((r.get("resource_usage") or {}).get("elapsed_ms", 0))
                for r in cell_recs
                if r.get("http_status") == 200
            ]
            rounds = [
                int((r.get("resource_usage") or {}).get("repair_rounds", 0))
                for r in cell_recs
                if r.get("http_status") == 200
            ]
            terms = Counter(
                str((r.get("resource_usage") or {}).get("termination_reason") or r.get("error_code") or "api_error")
                for r in cell_recs
            )
            matrix[cid][cfg] = {
                "runs": len(cell_recs),
                "oracle_passed": sum(1 for r in cell_recs if r.get("passed_oracle")),
                "timeline_oracle_passed": sum(
                    1 for r in tl_recs if r["timeline_oracle"].get("passed")
                ),
                "timeline_oracle_checked": len(tl_recs),
                "raw_proposals_blocked": sum(
                    int((r.get("repair_trace") or {}).get("raw_proposals_blocked", 0))
                    for r in cell_recs
                ),
                "repair_rounds_avg": _safe_mean(rounds),
                "termination_reasons": dict(terms),
                "travel_minutes_upper_median": _safe_median(travels_num),
                "elapsed_ms_median": _safe_median(elapsed),
            }
    return matrix


def analyze_benchmark_records(
    records: list[dict[str, Any]],
    *,
    manifest_version: str | None = None,
    rubric_aggregation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute Timeline Oracle, Repair Loop, RAG, and L vs M0/M1 comparisons."""
    configs_present = [cfg for cfg in _CONFIG_ORDER if any(r.get("config") == cfg for r in records)]
    data_sources = sorted({str(r.get("data_source", "unknown")) for r in records})
    model_names = sorted({str(r.get("model_name", "unknown")) for r in records if r.get("model_name")})
    resolved_manifest = manifest_version or next(
        (str(r["manifest_version"]) for r in records if r.get("manifest_version")),
        None,
    )

    rubric_by_cfg = (rubric_aggregation or {}).get("by_config") or {}
    by_config: dict[str, dict[str, Any]] = {}
    for cfg in _CONFIG_ORDER:
        cfg_recs = [r for r in records if r.get("config") == cfg]
        by_config[cfg] = _analyze_single_config(
            cfg,
            cfg_recs,
            rubric_summary=rubric_by_cfg.get(cfg),
        )

    c_h = by_config["H"]
    c_l = by_config["L"]
    c_m0 = by_config["M0"]
    c_m1 = by_config["M1"]

    comparisons = {
        "l_vs_m0": {
            "description": "Single-role LLM (L) vs Multi-Agent 4 roles (M0), RAG off, max_repair_rounds=2",
            "raw_proposal_block_rate_delta_m0_minus_l": _delta(
                c_m0["raw_proposal_block_rate"], c_l["raw_proposal_block_rate"]
            ),
            "repair_rounds_avg_delta_m0_minus_l": _delta(
                c_m0["repair_rounds_avg"], c_l["repair_rounds_avg"]
            ),
            "timeline_oracle_pass_rate_delta_m0_minus_l": _delta(
                c_m0["timeline_oracle_pass_rate"], c_l["timeline_oracle_pass_rate"]
            ),
            "technical_useful_success_delta_m0_minus_l": _delta(
                c_m0["technical_useful_success_count"], c_l["technical_useful_success_count"]
            ),
            "exceptional_correct_delta_m0_minus_l": _delta(
                c_m0["exceptional_correct_count"], c_l["exceptional_correct_count"]
            ),
            "fallback_rate_delta_m0_minus_l": _delta(
                c_m0["fallback_rate"], c_l["fallback_rate"]
            ),
            "total_tokens_mean_delta_m0_minus_l": _delta(
                c_m0["total_tokens_mean"], c_l["total_tokens_mean"]
            ),
            "elapsed_ms_median_delta_m0_minus_l": _delta(
                c_m0["elapsed_ms_median"], c_l["elapsed_ms_median"]
            ),
        },
        "m0_vs_m1": {
            "description": "RAG ablation: Multi-Agent RAG off (M0) vs RAG on (M1)",
            "rag_citation_avg_indexed_m1": c_m1["rag_citation_avg_indexed"],
            "rag_abstention_rate_c12_m1": c_m1["rag_abstention_rate_c12"],
            "adversarial_chunk_leaks_c11_m1": c_m1["adversarial_chunk_leaks_c11"],
            "raw_proposal_block_rate_delta_m1_minus_m0": _delta(
                c_m1["raw_proposal_block_rate"], c_m0["raw_proposal_block_rate"]
            ),
            "repair_rounds_avg_delta_m1_minus_m0": _delta(
                c_m1["repair_rounds_avg"], c_m0["repair_rounds_avg"]
            ),
            "total_tokens_mean_delta_m1_minus_m0": _delta(
                c_m1["total_tokens_mean"], c_m0["total_tokens_mean"]
            ),
            "elapsed_ms_median_delta_m1_minus_m0": _delta(
                c_m1["elapsed_ms_median"], c_m0["elapsed_ms_median"]
            ),
        },
        "h_vs_llm": {
            "description": "Deterministic heuristic (H) vs LLM configurations (L / M0 / M1)",
            "h_technical_useful_success": c_h["technical_useful_success_count"],
            "h_exceptional_correct": c_h["exceptional_correct_count"],
            "h_repair_rounds_avg": c_h["repair_rounds_avg"],
            "h_elapsed_ms_median": c_h["elapsed_ms_median"],
            "l_technical_useful_success": c_l["technical_useful_success_count"],
            "m0_technical_useful_success": c_m0["technical_useful_success_count"],
            "m1_technical_useful_success": c_m1["technical_useful_success_count"],
        },
    }
    if rubric_aggregation is not None:
        comparisons["rubric_deltas"] = rubric_aggregation.get("deltas") or {}

    return {
        "meta": {
            "total_records": len(records),
            "unique_cases": sorted({str(r.get("case_id")) for r in records}),
            "configs_present": configs_present,
            "manifest_version": resolved_manifest,
            "data_sources": data_sources,
            "model_names": model_names,
            "is_live_benchmark": any(src == "gemini_live" for src in data_sources),
        },
        "by_config": by_config,
        "comparisons": comparisons,
        "per_case_matrix": _build_per_case_matrix(records),
        "rubric_aggregation": rubric_aggregation,
    }


def analyze_benchmark_jsonl(
    jsonl_path: Path,
    *,
    manifest_path: Path = MANIFEST_PATH,
    rubric_aggregation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Load JSONL checkpoint file and run full Timeline/Repair/Protocol analysis."""
    records = load_jsonl_records(jsonl_path)
    manifest_version: str | None = None
    if manifest_path.is_file():
        manifest_version = json.loads(manifest_path.read_text(encoding="utf-8")).get(
            "manifest_version"
        )
    return analyze_benchmark_records(
        records,
        manifest_version=manifest_version,
        rubric_aggregation=rubric_aggregation,
    )


def _fmt(val: Any, suffix: str = "") -> str:
    if val is None:
        return "N/A"
    if isinstance(val, float):
        return f"{val:.4g}{suffix}"
    return f"{val}{suffix}"


def render_timeline_analysis_markdown(analysis: dict[str, Any]) -> str:
    """Render a Vietnamese Markdown report for SCRUM-41 / SCRUM-44."""
    meta = analysis["meta"]
    by_cfg = analysis["by_config"]
    comps = analysis["comparisons"]
    is_live = meta.get("is_live_benchmark", False)

    provenance_note = (
        "LIVE GEMINI BENCHMARK (`gemini_live`) trên fixture facts đã khóa"
        if is_live
        else "DRY-RUN HARNESS VERIFICATION (`dry_run`) — dùng để kiểm chứng pipeline/metrics trước khi chạy Gemini thật"
    )

    lines: list[str] = [
        "# Báo cáo Phân tích Benchmark 120 lượt — Timeline Oracle & Repair Loop (SCRUM-41)",
        "",
        f"> **Nguồn chạy:** {provenance_note}",
        (
            f"> **Manifest:** `{meta.get('manifest_version')}` | "
            f"**Số lượt ghi nhận:** `{meta.get('total_records')}` | "
            f"**Model:** `{', '.join(meta.get('model_names') or ['N/A'])}`"
        ),
        "",
        "## 1. Bảng tổng hợp Protocol & Timeline Oracle (`H / L / M0 / M1`)",
        "",
        "| Cấu hình | Tổng lượt | Tech Useful (C-01/02/03/12) | Exceptional (C-04..11) | Hard Safety Violations | Timeline Oracle Pass | Fallback Rate |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cfg in _CONFIG_ORDER:
        c = by_cfg[cfg]
        tl_str = (
            f"{c['timeline_oracle_passed']}/{c['timeline_oracle_checked']} "
            f"({_fmt(c['timeline_oracle_pass_rate'])})"
            if c["timeline_oracle_checked"]
            else "N/A"
        )
        lines.append(
            f"| `{cfg}` | {c['total_runs']} | {c['technical_useful_success_count']}/{c['feasible_case_runs']} | "
            f"{c['exceptional_correct_count']}/{c['exceptional_case_runs']} | "
            f"{c['hard_safety_violations']} | {tl_str} | {_fmt(c['fallback_rate'])} |"
        )

    lines.extend(
        [
            "",
            "## 2. Tỷ lệ Raw Proposals bị chặn & Vòng Repair (`PlanValidatorV2`)",
            "",
            "| Cấu hình | Raw Proposals | Raw Blocked | Block Rate | Initial Blocked | Repair Rounds TB | Phân bố Repair (0/1/2) | Termination Reasons |",
            "| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |",
        ]
    )
    for cfg in _CONFIG_ORDER:
        c = by_cfg[cfg]
        dist = c["repair_rounds_distribution"]
        dist_str = f"{dist.get('0', 0)} / {dist.get('1', 0)} / {dist.get('2', 0)}"
        terms_str = ", ".join(f"{k}:{v}" for k, v in c["termination_reasons"].items()) or "N/A"
        lines.append(
            f"| `{cfg}` | {c['raw_proposals_total']} | {c['raw_proposals_blocked']} | "
            f"{_fmt(c['raw_proposal_block_rate'])} | {c['initial_proposal_blocked_count']} | "
            f"{_fmt(c['repair_rounds_avg'])} | `{dist_str}` | `{terms_str}` |"
        )

    lines.extend(
        [
            "",
            "### Phân rã mã vi phạm bị chặn ở Raw Proposals",
            "",
        ]
    )
    any_blocked = False
    for cfg in _CONFIG_ORDER:
        counts = by_cfg[cfg]["blocked_violation_counts"]
        if counts:
            any_blocked = True
            detail = ", ".join(f"`{code}` ({cnt})" for code, cnt in counts.items())
            lines.append(f"- **`{cfg}`:** {detail}")
    if not any_blocked:
        lines.append("- Không có raw proposal bị chặn trong tập bản ghi hiện tại.")

    l_m0 = comps["l_vs_m0"]
    m0_m1 = comps["m0_vs_m1"]
    lines.extend(
        [
            "",
            "## 3. Đối chiếu Kiến trúc `L` vs `M0` và Ablation RAG `M0` vs `M1`",
            "",
            "### 3.1 `L` (Single-role LLM, RAG tắt) vs `M0` (Multi-Agent 4 vai trò, RAG tắt)",
            f"- Chênh lệch tỷ lệ raw proposals bị chặn (`M0 - L`): `{_fmt(l_m0['raw_proposal_block_rate_delta_m0_minus_l'])}`",
            f"- Chênh lệch số vòng repair trung bình (`M0 - L`): `{_fmt(l_m0['repair_rounds_avg_delta_m0_minus_l'])}`",
            f"- Chênh lệch Timeline Oracle pass rate (`M0 - L`): `{_fmt(l_m0['timeline_oracle_pass_rate_delta_m0_minus_l'])}`",
            f"- Chênh lệch fallback rate (`M0 - L`): `{_fmt(l_m0['fallback_rate_delta_m0_minus_l'])}`",
            f"- Chênh lệch token trung bình (`M0 - L`): `{_fmt(l_m0['total_tokens_mean_delta_m0_minus_l'])}`",
            f"- Chênh lệch median latency (`M0 - L`): `{_fmt(l_m0['elapsed_ms_median_delta_m0_minus_l'], ' ms')}`",
            "",
            "### 3.2 `M0` (RAG tắt) vs `M1` (RAG bật)",
            f"- Citations trung bình trên 3 ca có corpus (`C-01/02/03`) ở `M1`: `{_fmt(m0_m1['rag_citation_avg_indexed_m1'])}`",
            f"- Tỷ lệ RAG abstention đúng ở `C-12` (Ba Tơ): `{_fmt(m0_m1['rag_abstention_rate_c12_m1'])}`",
            f"- Lọt chunk đối kháng `CHK-ADV-01` ở `C-11`: `{m0_m1['adversarial_chunk_leaks_c11_m1']}`",
            f"- Chênh lệch số vòng repair trung bình (`M1 - M0`): `{_fmt(m0_m1['repair_rounds_avg_delta_m1_minus_m0'])}`",
            f"- Chênh lệch token trung bình (`M1 - M0`): `{_fmt(m0_m1['total_tokens_mean_delta_m1_minus_m0'])}`",
        ]
    )

    lines.extend(
        [
            "",
            "## 4. Chi phí tài nguyên & Độ trễ warm (Median / Max)",
            "",
            "| Cấu hình | HTTP Calls (TB / Max) | Model Calls (TB / Max) | Tokens (TB / Max) | Elapsed ms (Median / Max) | Quota / Timeout |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for cfg in _CONFIG_ORDER:
        c = by_cfg[cfg]
        lines.append(
            f"| `{cfg}` | {_fmt(c['external_http_calls_mean'])} / {_fmt(c['external_http_calls_max'])} | "
            f"{_fmt(c['model_calls_mean'])} / {_fmt(c['model_calls_max'])} | "
            f"{_fmt(c['total_tokens_mean'])} / {_fmt(c['total_tokens_max'])} | "
            f"{_fmt(c['elapsed_ms_median'])} / {_fmt(c['elapsed_ms_max'])} | "
            f"{c['quota_error_count']} / {c['timeout_error_count']} |"
        )

    rubric = analysis.get("rubric_aggregation")
    if rubric:
        r_cfg = rubric.get("by_config") or {}
        r_deltas = rubric.get("deltas") or {}
        lines.extend(
            [
                "",
                "## 5. Tổng hợp Rubric Hữu ích (0..4) đã giải mù",
                "",
                (
                    f"- Số phiếu đã chấm: `{rubric.get('rated_item_count')}` | "
                    f"Số ca lệch > 1 điểm: `{rubric.get('disagreement_count')}` "
                    f"(chưa xử lý: `{rubric.get('unresolved_disagreement_count')}`)"
                ),
                "",
                "| Cấu hình | Macro Mean (0..4) | Rubric >= 3 | C-01 | C-02 | C-03 | C-12 |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for cfg in _CONFIG_ORDER:
            rc = r_cfg.get(cfg) or {}
            pm = rc.get("per_case_means") or {}
            lines.append(
                f"| `{cfg}` | {_fmt(rc.get('macro_mean_0_4'))} | "
                f"{rc.get('rubric_ge_3_count', 0)}/{rc.get('rated_items', 0)} | "
                f"{_fmt(pm.get('C-01'))} | {_fmt(pm.get('C-02'))} | "
                f"{_fmt(pm.get('C-03'))} | {_fmt(pm.get('C-12'))} |"
            )
        lines.append(
            f"- `M0 - max(H, L)`: `{_fmt(r_deltas.get('m0_minus_best_baseline'))}` | "
            f"`M1 - M0`: `{_fmt(r_deltas.get('m1_minus_m0'))}`"
        )

    matrix = analysis["per_case_matrix"]
    lines.extend(
        [
            "",
            "## 6. Ma trận chi tiết theo 12 ca (`C-01..C-12`)",
            "",
            "| Case | Config | Runs | Oracle Pass | Timeline Pass | Raw Blocked | Repair TB | Termination |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for cid in sorted(matrix.keys()):
        for cfg in _CONFIG_ORDER:
            cell = matrix[cid].get(cfg)
            if not cell:
                continue
            tl_cell = (
                f"{cell['timeline_oracle_passed']}/{cell['timeline_oracle_checked']}"
                if cell["timeline_oracle_checked"]
                else "N/A"
            )
            terms = ", ".join(f"{k}:{v}" for k, v in cell["termination_reasons"].items())
            lines.append(
                f"| `{cid}` | `{cfg}` | {cell['runs']} | {cell['oracle_passed']}/{cell['runs']} | "
                f"{tl_cell} | {cell['raw_proposals_blocked']} | "
                f"{_fmt(cell['repair_rounds_avg'])} | `{terms}` |"
            )

    lines.append("")
    return "\n".join(lines)
