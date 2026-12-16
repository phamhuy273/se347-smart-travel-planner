"""Blind Rubric 0..4 packet exporter and independent rater aggregator (SCRUM-41 / SCRUM-33).

Implements `docs/evaluation/protocol-v1.md §5`:
  - Exports de-identified outputs for `C-01, C-02, C-03, C-12` (or all cases if requested)
    with deterministic per-case shuffling so Quang Huy & Thu An cannot infer `H / L / M0 / M1`.
  - Generates per-rater CSV sheets (`rater_quang_huy.csv`, `rater_thu_an.csv`),
    `blind_outputs.md`, `blind_outputs.json`, and a sealed `unblind_key.json`.
  - Aggregates completed rater CSVs: detects inter-rater disagreement (> 1 point),
    computes per-scenario means first and then the 4-scenario macro mean per config.
"""

from __future__ import annotations

import csv
import json
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FEASIBLE_RUBRIC_CASES: tuple[str, ...] = ("C-01", "C-02", "C-03", "C-12")
DEFAULT_RATERS: tuple[str, ...] = ("quang_huy", "thu_an")

_LEAKY_WARNING_CODES = frozenset(
    {
        "LLM_FALLBACK_BEST_SAFE",
        "LLM_OUTPUT_INVALID_FALLBACK",
        "LLM_HALLUCINATED_POI",
        "LLM_DWELL_OUT_OF_RANGE",
        "LLM_INVALID_TRANSIT_LEG",
        "MODEL_UNAVAILABLE",
    }
)

RUBRIC_SCALE_ROWS: tuple[tuple[int, str], ...] = (
    (0, "Không có lịch cho ca đủ dữ liệu, hoặc lịch sai hard constraints/nguồn/chi phí."),
    (1, "Đúng hình thức nhưng lựa chọn nghèo, di chuyển vô lý hoặc thiếu giải thích phù hợp."),
    (2, "Thực hiện được, một phần sở thích đáp ứng nhưng bỏ lựa chọn tốt hoặc thiếu đánh đổi."),
    (3, "Thực hiện được, POI hợp sở thích trong pool, di chuyển hợp lý, đủ chi phí & đánh đổi."),
    (4, "Đạt mức 3, ưu tiên sở thích tốt trong dữ liệu cho phép và giải thích rõ thay thế."),
)

_CSV_COLUMNS: tuple[str, ...] = (
    "blind_id",
    "case_id",
    "rater_id",
    "status",
    "feasibility",
    "initial_score_0_4",
    "rationale_notes",
    "adjudicated_score_0_4",
    "adjudication_reason",
)


@dataclass(frozen=True)
class RubricExportResult:
    """Paths and counts produced by `export_blind_rubric_packets`."""

    output_dir: Path
    item_count: int
    rater_csvs: dict[str, Path]
    blind_markdown_path: Path
    blind_json_path: Path
    unblind_key_path: Path


def _sanitize_blind_item(record: dict[str, Any], *, blind_id: str) -> dict[str, Any]:
    """Strip all configuration, run_id, model, and internal fallback markers."""
    snapshot = dict(record.get("plan_snapshot") or {})
    raw_explanations = snapshot.get("explanations") or []
    sanitized_explanations = [
        {
            "label": f"EXP-{idx}",
            "text": exp.get("text", ""),
        }
        for idx, exp in enumerate(raw_explanations, start=1)
        if exp.get("text")
    ]

    raw_warnings = snapshot.get("warnings") or []
    sanitized_warnings = [
        {"code": w.get("code", ""), "message": w.get("message", "")}
        for w in raw_warnings
        if w.get("code") not in _LEAKY_WARNING_CODES
    ]

    raw_citations = snapshot.get("rag_citations") or []
    sanitized_notes = [
        {
            "title": c.get("title", ""),
            "excerpt": c.get("excerpt", ""),
            "license": c.get("license", ""),
            "source_url": c.get("source_url"),
        }
        for c in raw_citations
    ]

    return {
        "blind_id": blind_id,
        "case_id": record["case_id"],
        "trip_summary": snapshot.get("trip_summary") or {},
        "http_status": record.get("http_status"),
        "status": record.get("status"),
        "feasibility": record.get("feasibility"),
        "error_code": record.get("error_code"),
        "days": snapshot.get("days") or [],
        "budget": snapshot.get("budget") or {},
        "explanations": sanitized_explanations,
        "destination_notes": sanitized_notes,
        "warnings": sanitized_warnings,
        "validation_summary": {
            "violations": list(record.get("violations") or []),
            "unknowns": list(record.get("unknowns") or []),
            "soft_score": snapshot.get("soft_score") or {},
        },
    }


def _render_blind_markdown(
    items: list[dict[str, Any]],
    *,
    raters: tuple[str, ...],
    seed: int,
) -> str:
    lines: list[str] = [
        "# Phiếu chấm Rubric Hữu ích (0..4) — Đã ẩn nhãn cấu hình",
        "",
        f"- **Người chấm độc lập:** {', '.join(raters)}",
        f"- **Seed trộn thứ tự:** `{seed}`",
        "- **Quy tắc (`docs/evaluation/protocol-v1.md §5`):**",
        "  - Mỗi người chấm độc lập vào file CSV riêng (`rater_<id>.csv`).",
        "  - Ca lỗi / không sinh lịch ở 4 ca khả thi chấm **0 điểm**.",
        "  - Không tự cộng điểm chỉ vì trích dẫn nhiều hoặc văn dài.",
        "  - Nếu hai người lệch **> 1 điểm**, đối chiếu rubric và ghi `adjudicated_score_0_4`.",
        "",
        "## Thang điểm Rubric 0..4",
        "",
        "| Điểm | Mô tả |",
        "| --- | --- |",
    ]
    for score, desc in RUBRIC_SCALE_ROWS:
        lines.append(f"| {score} | {desc} |")
    lines.append("")

    current_case: str | None = None
    for item in items:
        cid = item["case_id"]
        if cid != current_case:
            current_case = cid
            lines.extend([f"## Scenario {cid}", ""])

        trip = item.get("trip_summary") or {}
        budget = item.get("budget") or {}
        total_range = budget.get("total_range_vnd")
        total_str = (
            f"{total_range['lower']:,}–{total_range['upper']:,} VND"
            if isinstance(total_range, dict)
            else "N/A"
        )
        lines.extend(
            [
                f"### {item['blind_id']} ({cid})",
                "",
                f"- **Trạng thái:** `{item.get('status')}` / `{item.get('feasibility')}`"
                + (f" (error: `{item['error_code']}`)" if item.get("error_code") else ""),
                (
                    f"- **Hành trình:** {trip.get('origin', '?')} -> {trip.get('destination', '?')} "
                    f"({trip.get('days', '?')} ngày, {trip.get('travelers', '?')} người, "
                    f"ngân sách {trip.get('budget_vnd', '?')} VND)"
                ),
                f"- **Dự toán:** {total_str} | within_budget: `{budget.get('within_budget')}`",
                (
                    f"- **Vi phạm:** `{item['validation_summary']['violations']}` | "
                    f"**Thiếu dữ liệu:** `{item['validation_summary']['unknowns']}`"
                ),
            ]
        )

        days = item.get("days") or []
        if days:
            lines.append("- **Lịch trình:**")
            for day in days:
                stops = day.get("stops") or []
                stop_desc = " -> ".join(
                    f"{s.get('name')} ({s.get('arrival_time') or '?'}-{s.get('departure_time') or '?'}, "
                    f"{s.get('visit_minutes', 0)}p)"
                    for s in stops
                )
                lines.append(f"  - Ngày {day.get('day_number')}: {stop_desc}")
        else:
            lines.append("- **Lịch trình:** *(Không có lịch trình)*")

        exps = item.get("explanations") or []
        if exps:
            lines.append("- **Giải thích:**")
            for exp in exps:
                lines.append(f"  - {exp['text']}")

        notes = item.get("destination_notes") or []
        if notes:
            lines.append("- **Ghi chú tham khảo điểm đến:**")
            for note in notes:
                lines.append(f"  - *{note['title']}*: {note['excerpt']}")

        lines.append("")

    return "\n".join(lines)


def export_blind_rubric_packets(
    records: list[dict[str, Any]],
    output_dir: Path,
    *,
    seed: int = 20261203,
    raters: tuple[str, ...] = DEFAULT_RATERS,
    include_all_cases: bool = False,
    manifest_version: str | None = None,
) -> RubricExportResult:
    """Export strictly de-identified rubric scoring packets and sealed unblinding key."""
    output_dir.mkdir(parents=True, exist_ok=True)
    allowed_cases = None if include_all_cases else set(FEASIBLE_RUBRIC_CASES)
    filtered = [
        rec
        for rec in records
        if allowed_cases is None or rec.get("case_id") in allowed_cases
    ]

    by_case: dict[str, list[dict[str, Any]]] = {}
    for rec in filtered:
        by_case.setdefault(str(rec["case_id"]), []).append(rec)

    rng = random.Random(seed)
    blind_items: list[dict[str, Any]] = []
    unblind_mapping: dict[str, dict[str, Any]] = {}

    for case_id in sorted(by_case.keys()):
        case_records = sorted(
            by_case[case_id],
            key=lambda r: (str(r.get("config", "")), int(r.get("run_index", 0)), str(r.get("run_id", ""))),
        )
        rng.shuffle(case_records)
        case_slug = case_id.replace("-", "")
        for idx, rec in enumerate(case_records, start=1):
            blind_id = f"BLIND-{case_slug}-{idx:02d}"
            blind_items.append(_sanitize_blind_item(rec, blind_id=blind_id))
            unblind_mapping[blind_id] = {
                "run_id": rec.get("run_id"),
                "case_id": rec.get("case_id"),
                "config": rec.get("config"),
                "run_index": rec.get("run_index"),
            }

    blind_json_path = output_dir / "blind_outputs.json"
    blind_json_path.write_text(
        json.dumps(
            {
                "seed": seed,
                "case_scope": "all" if include_all_cases else list(FEASIBLE_RUBRIC_CASES),
                "item_count": len(blind_items),
                "items": blind_items,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    blind_md_path = output_dir / "blind_outputs.md"
    blind_md_path.write_text(
        _render_blind_markdown(blind_items, raters=raters, seed=seed),
        encoding="utf-8",
    )

    rater_csvs: dict[str, Path] = {}
    for rater in raters:
        csv_path = output_dir / f"rater_{rater}.csv"
        with csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(_CSV_COLUMNS))
            writer.writeheader()
            for item in blind_items:
                writer.writerow(
                    {
                        "blind_id": item["blind_id"],
                        "case_id": item["case_id"],
                        "rater_id": rater,
                        "status": item.get("status") or "",
                        "feasibility": item.get("feasibility") or "",
                        "initial_score_0_4": "",
                        "rationale_notes": "",
                        "adjudicated_score_0_4": "",
                        "adjudication_reason": "",
                    }
                )
        rater_csvs[rater] = csv_path

    unblind_key_path = output_dir / "unblind_key.json"
    unblind_key_path.write_text(
        json.dumps(
            {
                "seed": seed,
                "manifest_version": manifest_version,
                "item_count": len(unblind_mapping),
                "mapping": unblind_mapping,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    return RubricExportResult(
        output_dir=output_dir,
        item_count=len(blind_items),
        rater_csvs=rater_csvs,
        blind_markdown_path=blind_md_path,
        blind_json_path=blind_json_path,
        unblind_key_path=unblind_key_path,
    )


def _parse_optional_score(raw: str | None, *, field: str, blind_id: str) -> float | None:
    if raw is None or not str(raw).strip():
        return None
    val = float(str(raw).strip())
    if not 0.0 <= val <= 4.0:
        raise ValueError(f"{blind_id} {field}={val} must be in [0, 4]")
    return val


def aggregate_rubric_scores(
    rater_csv_paths: list[Path],
    unblind_key_path: Path,
) -> dict[str, Any]:
    """Unblind completed rater CSVs, flag >1-pt disagreements, and compute protocol averages."""
    key_payload = json.loads(unblind_key_path.read_text(encoding="utf-8"))
    mapping: dict[str, dict[str, Any]] = key_payload["mapping"]

    ratings_by_blind: dict[str, list[dict[str, Any]]] = {}
    for csv_path in rater_csv_paths:
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                blind_id = str(row["blind_id"]).strip()
                if blind_id not in mapping:
                    raise ValueError(f"Unknown blind_id in {csv_path}: {blind_id}")
                initial = _parse_optional_score(
                    row.get("initial_score_0_4"),
                    field="initial_score_0_4",
                    blind_id=blind_id,
                )
                adjudicated = _parse_optional_score(
                    row.get("adjudicated_score_0_4"),
                    field="adjudicated_score_0_4",
                    blind_id=blind_id,
                )
                ratings_by_blind.setdefault(blind_id, []).append(
                    {
                        "rater_id": str(row.get("rater_id", "")).strip() or csv_path.stem,
                        "initial_score": initial,
                        "adjudicated_score": adjudicated,
                        "adjudication_reason": str(row.get("adjudication_reason", "")).strip(),
                    }
                )

    disagreements: list[dict[str, Any]] = []
    by_config_case: dict[str, dict[str, list[float]]] = {}
    scored_items: list[dict[str, Any]] = []

    for blind_id, meta in sorted(mapping.items()):
        entries = ratings_by_blind.get(blind_id, [])
        initial_scores = [e["initial_score"] for e in entries if e["initial_score"] is not None]
        adj_scores = [e["adjudicated_score"] for e in entries if e["adjudicated_score"] is not None]
        if not initial_scores and not adj_scores:
            continue

        spread = (max(initial_scores) - min(initial_scores)) if len(initial_scores) >= 2 else 0.0
        needs_adjudication = spread > 1.0 and not adj_scores
        if spread > 1.0:
            disagreements.append(
                {
                    "blind_id": blind_id,
                    "run_id": meta["run_id"],
                    "case_id": meta["case_id"],
                    "config": meta["config"],
                    "initial_scores": {
                        e["rater_id"]: e["initial_score"]
                        for e in entries
                        if e["initial_score"] is not None
                    },
                    "spread": round(spread, 3),
                    "resolved": bool(adj_scores),
                }
            )

        final_score = (
            sum(adj_scores) / len(adj_scores)
            if adj_scores
            else sum(initial_scores) / len(initial_scores)
        )
        cfg = str(meta["config"])
        cid = str(meta["case_id"])
        by_config_case.setdefault(cfg, {}).setdefault(cid, []).append(final_score)
        scored_items.append(
            {
                "blind_id": blind_id,
                "run_id": meta["run_id"],
                "case_id": cid,
                "config": cfg,
                "final_score_0_4": round(final_score, 4),
                "needs_adjudication": needs_adjudication,
            }
        )

    config_summaries: dict[str, dict[str, Any]] = {}
    for cfg in ("H", "L", "M0", "M1"):
        case_scores = by_config_case.get(cfg, {})
        per_case_means = {
            cid: round(sum(vals) / len(vals), 4)
            for cid, vals in sorted(case_scores.items())
            if vals
        }
        macro_mean = (
            round(sum(per_case_means.values()) / len(per_case_means), 4)
            if per_case_means
            else None
        )
        all_scores = [v for vals in case_scores.values() for v in vals]
        ge_3_count = sum(1 for v in all_scores if v >= 3.0)
        config_summaries[cfg] = {
            "rated_items": len(all_scores),
            "per_case_means": per_case_means,
            "macro_mean_0_4": macro_mean,
            "rubric_ge_3_count": ge_3_count,
            "rubric_ge_3_rate": round(ge_3_count / len(all_scores), 4) if all_scores else None,
        }

    h_mean = config_summaries["H"]["macro_mean_0_4"]
    l_mean = config_summaries["L"]["macro_mean_0_4"]
    m0_mean = config_summaries["M0"]["macro_mean_0_4"]
    m1_mean = config_summaries["M1"]["macro_mean_0_4"]

    baseline_candidates = [x for x in (h_mean, l_mean) if x is not None]
    best_baseline = max(baseline_candidates) if baseline_candidates else None

    return {
        "rated_item_count": len(scored_items),
        "disagreement_count": len(disagreements),
        "unresolved_disagreement_count": sum(1 for d in disagreements if not d["resolved"]),
        "disagreements": disagreements,
        "by_config": config_summaries,
        "deltas": {
            "m0_minus_best_baseline": (
                round(m0_mean - best_baseline, 4)
                if m0_mean is not None and best_baseline is not None
                else None
            ),
            "m1_minus_m0": (
                round(m1_mean - m0_mean, 4)
                if m1_mean is not None and m0_mean is not None
                else None
            ),
        },
        "items": scored_items,
    }
