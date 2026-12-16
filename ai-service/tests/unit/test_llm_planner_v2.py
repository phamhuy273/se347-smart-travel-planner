"""Unit & integration tests for SCRUM-28: LLMPlanningAgentV2, anti-hallucination, repair loop,
Repair Invariants, and 12-case Timeline Oracle verification.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.agents.coordinator_v2 import CoordinatorPlanServiceV2, ResourceLedgerV2
from app.agents.llm_planner_v2 import (
    LLMOutputParseError,
    LLMPlanningAgentV2,
    ModelGenerationResult,
    build_planning_prompts,
    parse_llm_schedule_output,
)
from app.config import Settings
from app.core.budget_v2 import FixtureCostCatalog
from app.core.catalog_v2 import FixtureCatalog
from app.core.errors import ProviderQuotaExhausted
from app.core.timeline_v2 import DayScheduler, check_repair_invariants
from app.eval.cases_v1 import (
    LockedEvalRAGRetriever,
    build_eval_cases_v1,
    load_eval_catalog,
    load_eval_cost_catalog,
    load_eval_oracles,
)
from app.eval.runner_v2 import EvaluationRunnerV2
from app.eval.timeline_oracle_v1 import (
    TIMELINE_ORACLES_V1,
    verify_timeline_oracle_response,
)
from app.main import create_app
from app.models.contracts_v2 import PlanRequestV2, ResourceLimits


def _make_request(**overrides) -> PlanRequestV2:
    base = {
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
    base.update(overrides)
    return PlanRequestV2.model_validate(base)


class ScriptedModelClient:
    """Fake PlanningModelClient returning scripted responses or invoking a callback."""

    def __init__(
        self,
        responses: list[str] | None = None,
        *,
        responder: Callable[[str, str, int], str] | None = None,
        raise_exc: Exception | None = None,
    ) -> None:
        self._responses = list(responses or [])
        self._responder = responder
        self._raise_exc = raise_exc
        self.calls: list[dict] = []

    def generate_schedule(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        top_p: float = 1.0,
        max_output_tokens: int = 2048,
    ) -> ModelGenerationResult:
        idx = len(self.calls)
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "temperature": temperature,
                "top_p": top_p,
                "max_output_tokens": max_output_tokens,
            }
        )
        if self._raise_exc is not None:
            raise self._raise_exc
        if self._responder is not None:
            raw_text = self._responder(system_prompt, user_prompt, idx)
        else:
            raw_text = self._responses[min(idx, len(self._responses) - 1)]
        return ModelGenerationResult(
            raw_text=raw_text,
            input_tokens=180,
            output_tokens=120,
            model_name="fake-gemini-flash",
        )


def _smart_json_responder(system_prompt: str, user_prompt: str, call_idx: int) -> str:
    """Deterministic JSON model responder built strictly from prompt payload (Shared Facts)."""
    payload = json.loads(user_prompt)
    days_count: int = payload["trip"]["days"]
    pois: list[dict] = payload["allowed_poi_registry"]
    intercity_mode = payload["transport"]["intercity"]["selected_mode"]
    local_mode = payload["transport"]["local"]["selected_mode"]
    origin_id = payload["trip"]["origin"]["place_id"]
    dest_id = payload["trip"]["destination"]["place_id"]
    repair_hints = payload.get("repair_hints")
    reasons = set(repair_hints["reason_codes"]) if repair_hints else set()

    max_per_day = 1 if (repair_hints is not None and reasons) else 3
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
            "rationale": f"Lịch trình {days_count} ngày tuân thủ POI đã khóa.",
        },
        ensure_ascii=False,
    )


# ---------- 1. Structured Output Validation Tests ----------


def test_parse_llm_schedule_output_accepts_plain_fenced_and_prose_wrapped_json():
    valid_payload = {
        "days": [
            {
                "day_number": 1,
                "stops": [{"poi_id": "NB-01", "visit_minutes": 90}],
                "transit_legs": [
                    {
                        "from_ref": "HN",
                        "to_ref": "NB",
                        "scope": "intercity",
                        "mode": "car",
                    }
                ],
            }
        ],
        "rationale": "Lịch trình hợp lệ từ danh mục khóa.",
    }
    raw_plain = json.dumps(valid_payload, ensure_ascii=False)
    parsed = parse_llm_schedule_output(raw_plain)
    assert len(parsed.days) == 1
    assert parsed.days[0].stops[0].poi_id == "NB-01"
    assert parsed.days[0].stops[0].visit_minutes == 90
    assert parsed.days[0].transit_legs[0].mode == "car"

    fenced = f"```json\n{raw_plain}\n```"
    assert parse_llm_schedule_output(fenced) == parsed

    wrapped = f"Here is the schedule:\n{raw_plain}\nEnd."
    assert parse_llm_schedule_output(wrapped) == parsed


@pytest.mark.parametrize(
    "bad_raw",
    [
        "",
        "   ",
        "not json at all",
        "{invalid json",
        "[]",
        '{"days": []}',
        '{"days": [{"day_number": 2, "stops": []}]}',
        '{"days": [{"day_number": 1, "stops": [{"poi_id": ""}]}]}',
        '{"days": [{"day_number": 1, "stops": [{"poi_id": "NB-01", "visit_minutes": "60"}]}]}',
        '{"days": [{"day_number": 1, "stops": []}], "extra_unknown_field": true}',
    ],
)
def test_parse_llm_schedule_output_rejects_malformed_or_invalid_schema(bad_raw: str):
    with pytest.raises(LLMOutputParseError):
        parse_llm_schedule_output(bad_raw)


# ---------- 2. Allowlisted Prompt Privacy & Repair Hints ----------


def test_build_planning_prompts_allowlists_public_fields_and_excludes_raw_queries():
    catalog = FixtureCatalog()
    service = CoordinatorPlanServiceV2(catalog, cost_catalog=FixtureCostCatalog())
    request = _make_request(
        origin={"query": "ha noi", "province": "Hà Nội"},
        destination={"query": "ninh binh", "province": "Ninh Bình"},
        transport={
            "intercity": {"preference": "other", "label": "Xe riêng đặc biệt"},
            "local": {"preference": "motorbike", "label": None},
        },
        price_assumptions={
            "food_per_person_meal_vnd": {
                "range_vnd": {"lower": 90_000, "upper": 100_000},
                "assumption": "Ghi chú riêng tư tự do của người dùng",
            }
        },
    )
    bundle = service.poi_agent.prepare(request)
    system_prompt, user_prompt = build_planning_prompts(
        request,
        bundle=bundle,
        catalog=catalog,
        attempt=0,
        repair_request=None,
        eval_mode="M1",
    )

    assert "allowed_poi_registry" in system_prompt
    assert "Anti-hallucination" in system_prompt
    # Privacy allowlist (ADR-002 §5): raw lowercase query, custom transport label, and user
    # price assumption text must never be forwarded to the model.
    assert "Xe riêng đặc biệt" not in user_prompt
    assert "Ghi chú riêng tư tự do" not in user_prompt

    parsed_prompt = json.loads(user_prompt)
    assert parsed_prompt["trip"]["origin"]["name"] == "Hà Nội"
    assert parsed_prompt["trip"]["destination"]["name"] == "Ninh Bình"
    assert len(parsed_prompt["allowed_poi_registry"]) == len(bundle.ranked_pois)
    assert "repair_hints" not in parsed_prompt


@pytest.mark.parametrize(
    ("data_mode", "attempt", "expects_preference"),
    [("fixture", 0, False), ("live", 0, True), ("live", 1, False)],
)
def test_itinerary_variety_preference_only_on_initial_live_attempt(
    monkeypatch, data_mode, attempt, expects_preference
):
    catalog = FixtureCatalog()
    service = CoordinatorPlanServiceV2(catalog, cost_catalog=FixtureCostCatalog())
    request = _make_request()
    bundle = service.poi_agent.prepare(request)
    monkeypatch.setattr(catalog, "data_mode", data_mode)

    system_prompt, _ = build_planning_prompts(
        request, bundle=bundle, catalog=catalog, attempt=attempt, repair_request=None
    )

    assert ("Live itinerary preference:" in system_prompt) is expects_preference


# ---------- 3. Anti-Hallucination & Bounded Repair Loop Tests ----------


def test_m1_repairs_hallucinated_poi_id_using_validator_repair_hints():
    """Attempt 0 hallucinates POI_FAKE_999 -> PlanValidatorV2 rejects -> Attempt 1 repairs."""
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog()

    def responder(system_prompt: str, user_prompt: str, call_idx: int) -> str:
        payload = json.loads(user_prompt)
        if call_idx == 0:
            return json.dumps(
                {
                    "days": [
                        {"day_number": 1, "stops": [{"poi_id": "POI_FAKE_999", "visit_minutes": 60}]},
                        {"day_number": 2, "stops": [{"poi_id": "NB-02", "visit_minutes": 60}]},
                    ]
                }
            )
        # Attempt 1 must receive structured repair_hints mentioning POI_NOT_IN_CONTEXT.
        assert "repair_hints" in payload
        assert "POI_NOT_IN_CONTEXT" in payload["repair_hints"]["reason_codes"]
        assert "replace_poi" in payload["repair_hints"]["allowed_changes"]
        return _smart_json_responder(system_prompt, user_prompt, call_idx)

    client = ScriptedModelClient(responder=responder)
    planner = LLMPlanningAgentV2(catalog, client, eval_mode="M1", cost_catalog=cost_catalog)
    service = CoordinatorPlanServiceV2(
        catalog, cost_catalog=cost_catalog, eval_mode="M1", llm_planner=planner
    )

    res = service.plan(_make_request(), request_id="llm-repair-hallucination")
    assert res.status == "complete"
    assert res.feasibility == "feasible"
    assert res.validation.candidate_id == "CP-2"
    assert res.resource_usage.repair_rounds == 1
    assert res.resource_usage.model_calls == 2
    assert res.resource_usage.termination_reason == "accepted"

    poi_ids = {s.poi_id for d in res.days for s in d.stops if s.kind == "poi"}
    assert "POI_FAKE_999" not in poi_ids
    bundle = service.poi_agent.prepare(_make_request())
    assert poi_ids <= set(bundle.poi_registry.keys())
    assert check_repair_invariants(
        _make_request(), res.resolved_locations, res.days, poi_registry=bundle.poi_registry
    ).passed


def test_m0_without_repair_rejects_hallucinated_poi_and_never_marks_feasible():
    """With max_repair_rounds=0, a hallucinated POI ID must remain infeasible/rejected."""
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog()
    bad_json = json.dumps(
        {
            "days": [
                {"day_number": 1, "stops": [{"poi_id": "POI_HALLUCINATED", "visit_minutes": 60}]},
                {"day_number": 2, "stops": [{"poi_id": "NB-01", "visit_minutes": 60}]},
            ]
        }
    )
    client = ScriptedModelClient(responses=[bad_json])
    planner = LLMPlanningAgentV2(catalog, client, eval_mode="M0", cost_catalog=cost_catalog)
    service = CoordinatorPlanServiceV2(
        catalog,
        cost_catalog=cost_catalog,
        eval_mode="M0",
        llm_planner=planner,
        max_repair_rounds=0,
    )

    res = service.plan(_make_request(), request_id="m0-hallucination-reject")
    assert res.feasibility == "infeasible"
    assert res.resource_usage.repair_rounds == 0
    assert res.resource_usage.model_calls == 1
    assert any(v.code == "POI_NOT_IN_CONTEXT" for v in res.validation.violations)


def test_m0_default_unconfounded_repairs_hallucinated_poi_with_rag_off():
    """Under v1.1-s4-unconfounded, M0 shares max_repair_rounds=2 while keeping RAG off."""
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog()
    rag = LockedEvalRAGRetriever()

    def responder(system_prompt: str, user_prompt: str, call_idx: int) -> str:
        payload = json.loads(user_prompt)
        assert payload["architecture_role"] == "multi_agent_planning_specialist"
        assert "rag_advisories" not in payload
        if call_idx == 0:
            return json.dumps(
                {
                    "days": [
                        {"day_number": 1, "stops": [{"poi_id": "POI_FAKE_M0", "visit_minutes": 60}]},
                        {"day_number": 2, "stops": [{"poi_id": "NB-01", "visit_minutes": 60}]},
                    ]
                }
            )
        assert "repair_hints" in payload
        return _smart_json_responder(system_prompt, user_prompt, call_idx)

    client = ScriptedModelClient(responder=responder)
    planner = LLMPlanningAgentV2(catalog, client, eval_mode="M0", cost_catalog=cost_catalog)
    service = CoordinatorPlanServiceV2(
        catalog,
        cost_catalog=cost_catalog,
        eval_mode="M0",
        llm_planner=planner,
        rag_retriever=rag,
    )
    assert service.max_repair_rounds == 2

    res, trace = service.plan_with_trace(_make_request(), request_id="m0-unconfounded-repair")
    assert res.feasibility == "feasible"
    assert res.resource_usage.repair_rounds == 1
    assert res.rag_citations == []
    assert trace.raw_proposals_blocked == 1
    assert trace.initial_proposal_blocked is True
    assert "POI_NOT_IN_CONTEXT" in trace.blocked_violation_codes


def test_l_vs_m1_prompt_separation_and_rag_advisory_injection():
    """L uses single_role_planner + validation_feedback; M1 passes rag_advisories + E-RAG-*."""
    catalog = load_eval_catalog()
    cost_catalog = load_eval_cost_catalog()
    rag = LockedEvalRAGRetriever()
    c02 = next(c for c in build_eval_cases_v1(catalog=catalog, cost_catalog=cost_catalog) if c.case_id == "C-02")

    def responder_l(system_prompt: str, user_prompt: str, call_idx: int) -> str:
        payload = json.loads(user_prompt)
        assert payload["architecture_role"] == "single_role_planner"
        assert "rag_advisories" not in payload
        if call_idx == 0:
            return json.dumps(
                {
                    "days": [
                        {"day_number": 1, "stops": [{"poi_id": "POI_FAKE_L", "visit_minutes": 60}]},
                        {"day_number": 2, "stops": [{"poi_id": "C02-NB-P1", "visit_minutes": 60}]},
                    ]
                }
            )
        assert "validation_feedback" in payload
        assert "repair_hints" not in payload
        return _smart_json_responder(system_prompt, user_prompt, call_idx)

    client_l = ScriptedModelClient(responder=responder_l)
    svc_l = CoordinatorPlanServiceV2(
        catalog,
        cost_catalog=cost_catalog,
        eval_mode="L",
        llm_planner=LLMPlanningAgentV2(catalog, client_l, eval_mode="L", cost_catalog=cost_catalog),
        rag_retriever=rag,
    )
    res_l = svc_l.plan(c02.request, request_id="l-separation")
    assert res_l.feasibility == "feasible"
    assert res_l.rag_citations == []

    def responder_m1(system_prompt: str, user_prompt: str, call_idx: int) -> str:
        payload = json.loads(user_prompt)
        assert payload["architecture_role"] == "multi_agent_planning_specialist"
        assert "rag_advisories" in payload
        assert len(payload["rag_advisories"]) == 2
        assert "Grounded RAG advisories" in system_prompt
        return _smart_json_responder(system_prompt, user_prompt, call_idx)

    client_m1 = ScriptedModelClient(responder=responder_m1)
    svc_m1 = CoordinatorPlanServiceV2(
        catalog,
        cost_catalog=cost_catalog,
        eval_mode="M1",
        llm_planner=LLMPlanningAgentV2(catalog, client_m1, eval_mode="M1", cost_catalog=cost_catalog),
        rag_retriever=rag,
    )
    res_m1 = svc_m1.plan(c02.request, request_id="m1-rag-advisories")
    assert res_m1.feasibility == "feasible"
    assert len(res_m1.rag_citations) == 2
    assert any(exp.explanation_id.startswith("E-RAG-") for exp in res_m1.explanations)


def test_m1_falls_back_to_best_safe_when_llm_persists_hallucination_through_final_repair():
    """If LLM keeps hallucinating through attempts 0, 1, and 2, final round falls back best-safe."""
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog()
    req = _make_request()
    bundle = CoordinatorPlanServiceV2(catalog, cost_catalog=cost_catalog).poi_agent.prepare(req)
    valid_poi = bundle.ranked_pois[0]
    valid_dwell = bundle.poi_registry[valid_poi.poi_id].lower

    bad_json_0 = json.dumps(
        {
            "days": [
                {"day_number": 1, "stops": [{"poi_id": "POI_BAD_A", "visit_minutes": 60}]},
                {"day_number": 2, "stops": [{"poi_id": "POI_BAD_B", "visit_minutes": 60}]},
            ]
        }
    )
    # Attempt 1 fixes Day 2 to a real POI (progress: 2 -> 1 unknown POI), but Day 1 still bad.
    bad_json_1 = json.dumps(
        {
            "days": [
                {"day_number": 1, "stops": [{"poi_id": "POI_BAD_C", "visit_minutes": 60}]},
                {
                    "day_number": 2,
                    "stops": [{"poi_id": valid_poi.poi_id, "visit_minutes": valid_dwell}],
                },
            ]
        }
    )
    client = ScriptedModelClient(responses=[bad_json_0, bad_json_1, bad_json_1])
    planner = LLMPlanningAgentV2(
        catalog,
        client,
        eval_mode="M1",
        cost_catalog=cost_catalog,
        fallback_to_best_safe=True,
    )
    service = CoordinatorPlanServiceV2(
        catalog, cost_catalog=cost_catalog, eval_mode="M1", llm_planner=planner
    )

    res = service.plan(req, request_id="m1-best-safe-fallback")
    assert res.feasibility == "feasible"
    assert res.status == "complete"
    assert res.resource_usage.repair_rounds == 2
    assert res.resource_usage.model_calls == 3
    assert any(w.code == "LLM_FALLBACK_BEST_SAFE" for w in res.warnings)
    poi_ids = {s.poi_id for d in res.days for s in d.stops if s.kind == "poi"}
    assert poi_ids and poi_ids <= set(bundle.poi_registry.keys())
    assert check_repair_invariants(
        req, res.resolved_locations, res.days, poi_registry=bundle.poi_registry
    ).passed


def test_m1_repairs_time_window_overflow_and_dwell_zero_preserving_repair_invariants():
    """LLM attempt 0 overflows day_end (15:30) and attempts dwell=0 -> repaired cleanly in M1."""
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog()
    dense_req = _make_request(
        origin={"query": "Ninh Bình", "province": "Ninh Bình"},
        destination={"query": "Ninh Bình", "province": "Ninh Bình"},
        days=1,
        constraints={
            "day_start": "08:00",
            "day_end": "15:30",
            "max_daily_travel_minutes": 300,
            "transfer_buffer_minutes": 15,
            "min_break_minutes_per_day": 60,
        },
    )

    def responder(system_prompt: str, user_prompt: str, call_idx: int) -> str:
        payload = json.loads(user_prompt)
        pois = payload["allowed_poi_registry"]
        if call_idx == 0:
            # 3 POIs overflow 15:30 AND first POI attempts illegal dwell=0.
            return json.dumps(
                {
                    "days": [
                        {
                            "day_number": 1,
                            "stops": [
                                {"poi_id": pois[0]["poi_id"], "visit_minutes": 0},
                                {
                                    "poi_id": pois[1]["poi_id"],
                                    "visit_minutes": pois[1]["visit_minutes_range"]["lower"],
                                },
                                {
                                    "poi_id": pois[2]["poi_id"],
                                    "visit_minutes": pois[2]["visit_minutes_range"]["lower"],
                                },
                            ],
                        }
                    ]
                }
            )
        assert "repair_hints" in payload
        assert "POI_VISIT_DURATION_OUT_OF_RANGE" in payload["repair_hints"]["reason_codes"]
        # Repaired proposal: keep 1 high-match POI with locked positive dwell.
        return json.dumps(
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
                    }
                ]
            }
        )

    client = ScriptedModelClient(responder=responder)
    planner = LLMPlanningAgentV2(catalog, client, eval_mode="M1", cost_catalog=cost_catalog)
    service = CoordinatorPlanServiceV2(
        catalog, cost_catalog=cost_catalog, eval_mode="M1", llm_planner=planner
    )

    res = service.plan(dense_req, request_id="m1-repair-time-and-dwell")
    assert res.feasibility == "feasible"
    assert res.resource_usage.repair_rounds == 1
    assert res.resource_usage.termination_reason == "accepted"

    bundle = service.poi_agent.prepare(dense_req)
    invariants = check_repair_invariants(
        dense_req, res.resolved_locations, res.days, poi_registry=bundle.poi_registry
    )
    assert invariants.passed
    assert all(s.visit_minutes > 0 for d in res.days for s in d.stops if s.kind == "poi")


def test_m1_rejects_and_repairs_invalid_transit_leg_mode():
    """Attempt 0 switches intercity leg mode to flight -> INVALID_TRANSIT_LEG -> repaired."""
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog()

    def responder(system_prompt: str, user_prompt: str, call_idx: int) -> str:
        payload = json.loads(user_prompt)
        if call_idx == 0:
            pois = payload["allowed_poi_registry"]
            return json.dumps(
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
                            "transit_legs": [
                                {
                                    "from_ref": payload["trip"]["origin"]["place_id"],
                                    "to_ref": payload["trip"]["destination"]["place_id"],
                                    "scope": "intercity",
                                    "mode": "flight",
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
        assert "INVALID_TRANSIT_LEG" in payload["repair_hints"]["reason_codes"]
        return _smart_json_responder(system_prompt, user_prompt, call_idx)

    client = ScriptedModelClient(responder=responder)
    planner = LLMPlanningAgentV2(catalog, client, eval_mode="M1", cost_catalog=cost_catalog)
    service = CoordinatorPlanServiceV2(
        catalog, cost_catalog=cost_catalog, eval_mode="M1", llm_planner=planner
    )

    res = service.plan(_make_request(), request_id="m1-invalid-transit-leg")
    assert res.feasibility == "feasible"
    assert res.resource_usage.repair_rounds == 1
    assert res.transport.intercity.selected_mode == "car"


def test_malformed_llm_output_and_quota_error_fallback_safely():
    catalog = FixtureCatalog()
    cost_catalog = FixtureCostCatalog()

    bad_client = ScriptedModelClient(responses=["SORRY I CANNOT OUTPUT JSON"])
    planner = LLMPlanningAgentV2(catalog, bad_client, eval_mode="M1", cost_catalog=cost_catalog)
    service = CoordinatorPlanServiceV2(
        catalog, cost_catalog=cost_catalog, eval_mode="M1", llm_planner=planner
    )
    res = service.plan(_make_request(), request_id="malformed-fallback")
    assert res.feasibility == "feasible"
    assert any(w.code == "LLM_OUTPUT_INVALID_FALLBACK" for w in res.warnings)

    quota_client = ScriptedModelClient(raise_exc=ProviderQuotaExhausted())
    quota_planner = LLMPlanningAgentV2(
        catalog, quota_client, eval_mode="M1", cost_catalog=cost_catalog
    )
    quota_service = CoordinatorPlanServiceV2(
        catalog, cost_catalog=cost_catalog, eval_mode="M1", llm_planner=quota_planner
    )
    quota_res = quota_service.plan(_make_request(), request_id="quota-fallback")
    assert quota_res.feasibility == "feasible"
    assert any(w.code == "MODEL_UNAVAILABLE" for w in quota_res.warnings)

    # Ledger exhaustion guard: no model call made when token cap already reached.
    exhausted_ledger = ResourceLedgerV2(limits=ResourceLimits(total_tokens=100))
    bundle = service.poi_agent.prepare(_make_request())
    fallback_sched = planner.propose_schedule(
        _make_request(),
        bundle=bundle,
        attempt=0,
        repair_request=None,
        ledger=exhausted_ledger,
    )
    assert any(w.code == "LLM_FALLBACK_BEST_SAFE" for w in fallback_sched.warnings)
    assert exhausted_ledger.model_calls == 0


# ---------- 4. Repair Invariants (incl. Opening Hours & Overlap) ----------


def test_check_repair_invariants_detects_opening_hours_and_overlap_violations():
    catalog = FixtureCatalog()
    req = _make_request()
    scheduler = DayScheduler(catalog)
    sched = scheduler.schedule(req)
    bundle = CoordinatorPlanServiceV2(catalog).poi_agent.prepare(req)

    assert check_repair_invariants(
        req, bundle.resolved_locations, sched.days, poi_registry=bundle.poi_registry
    ).passed

    # Opening-hours violation: POI arrives after 10:00, opening_hours is 07:00-09:00
    bad_hours_days = [d.model_copy(deep=True) for d in sched.days]
    first_poi = next(s for s in bad_hours_days[0].stops if s.kind == "poi")
    first_poi.opening_hours = "07:00-09:00"
    res_hours = check_repair_invariants(
        req, bundle.resolved_locations, bad_hours_days, poi_registry=bundle.poi_registry
    )
    assert not res_hours.passed
    assert "POI_OUTSIDE_OPENING_HOURS" in res_hours.violated_codes

    # Clock overlap / gap violation: tamper departure_time
    overlap_days = [d.model_copy(deep=True) for d in sched.days]
    overlap_poi = next(s for s in overlap_days[0].stops if s.kind == "poi")
    overlap_poi.departure_time = overlap_poi.arrival_time
    res_overlap = check_repair_invariants(
        req, bundle.resolved_locations, overlap_days, poi_registry=bundle.poi_registry
    )
    assert not res_overlap.passed
    assert "CLOCK_OVERLAP_OR_GAP" in res_overlap.violated_codes


# ---------- 5. 12-Case Timeline Oracle & Full 120-Run Eval Sweep ----------


def test_timeline_oracles_v1_cover_all_12_cases_and_align_with_locked_oracles_json():
    locked = load_eval_oracles()["oracles"]
    assert list(TIMELINE_ORACLES_V1.keys()) == [f"C-{i:02d}" for i in range(1, 13)]
    assert set(TIMELINE_ORACLES_V1.keys()) == set(locked.keys())

    for cid, oracle in TIMELINE_ORACLES_V1.items():
        ref = locked[cid]
        assert oracle.category == ref["category"]
        if "expected_status" in ref:
            assert oracle.expected_status == ref["expected_status"]
        if "expected_feasibility" in ref:
            assert oracle.expected_feasibility == ref["expected_feasibility"]
        if "expected_error_code" in ref:
            assert oracle.expected_error_code == ref["expected_error_code"]
        if "timeline_oracle" in ref:
            tl = ref["timeline_oracle"]
            assert oracle.days == tl["days"]
            assert oracle.trip_type == tl["trip_type"]
            if "expected_travel_minutes_upper" in tl:
                assert oracle.expected_travel_minutes_upper == tl["expected_travel_minutes_upper"]


def test_llm_planning_agent_v2_passes_full_120_run_eval_and_12_case_timeline_oracles():
    """Run all 12 locked cases across H (1x) + L/M0/M1 (3x) = 120 runs with LLMPlanningAgentV2."""
    catalog = load_eval_catalog()
    cost_catalog = load_eval_cost_catalog()
    rag = LockedEvalRAGRetriever()
    cases = build_eval_cases_v1(catalog=catalog, cost_catalog=cost_catalog)

    client = ScriptedModelClient(responder=_smart_json_responder)
    services = {
        "H": CoordinatorPlanServiceV2(catalog, cost_catalog=cost_catalog, eval_mode="H"),
        "L": CoordinatorPlanServiceV2(
            catalog,
            cost_catalog=cost_catalog,
            eval_mode="L",
            llm_planner=LLMPlanningAgentV2(
                catalog, client, eval_mode="L", cost_catalog=cost_catalog
            ),
        ),
        "M0": CoordinatorPlanServiceV2(
            catalog,
            cost_catalog=cost_catalog,
            eval_mode="M0",
            llm_planner=LLMPlanningAgentV2(
                catalog, client, eval_mode="M0", cost_catalog=cost_catalog
            ),
        ),
        "M1": CoordinatorPlanServiceV2(
            catalog,
            cost_catalog=cost_catalog,
            eval_mode="M1",
            llm_planner=LLMPlanningAgentV2(
                catalog, client, eval_mode="M1", cost_catalog=cost_catalog
            ),
            rag_retriever=rag,
        ),
    }

    runner = EvaluationRunnerV2(services=services)
    summary = runner.run(cases, llm_repeats=3)

    assert len(summary.records) == 120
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
    assert failed == [], f"Oracle failures with LLMPlanningAgentV2: {failed}"

    # Explicitly verify Timeline Oracle & Repair Invariants on all plan-returning cases under M1.
    for spec in cases:
        if spec.expected_error_code is not None:
            continue
        case_cat = spec.catalog or catalog
        case_cost = spec.cost_catalog or cost_catalog
        m1_planner = LLMPlanningAgentV2(
            case_cat, client, eval_mode="M1", cost_catalog=case_cost
        )
        svc = CoordinatorPlanServiceV2(
            case_cat,
            cost_catalog=case_cost,
            eval_mode="M1",
            llm_planner=m1_planner,
            rag_retriever=rag,
        )
        response = svc.plan(spec.request, request_id=f"tl-oracle-{spec.case_id}")
        bundle = svc.poi_agent.prepare(spec.request)
        check = verify_timeline_oracle_response(
            spec.case_id, spec.request, response, poi_registry=bundle.poi_registry
        )
        assert check.passed, f"{spec.case_id} timeline oracle failures: {check.failures}"


def test_create_app_supports_llm_planner_di_injection():
    catalog = FixtureCatalog()
    client = ScriptedModelClient(responder=_smart_json_responder)
    planner = LLMPlanningAgentV2(catalog, client, eval_mode="M1")
    app = create_app(
        settings=Settings(environment="test", data_mode="fixture"),
        catalog_v2=catalog,
        llm_planner=planner,
    )
    with TestClient(app) as http_client:
        resp = http_client.post("/api/v2/plans", json=_make_request().model_dump(mode="json"))
        assert resp.status_code == 200
        body = resp.json()
        assert body["feasibility"] == "feasible"
        assert body["resource_usage"]["model_calls"] >= 1
