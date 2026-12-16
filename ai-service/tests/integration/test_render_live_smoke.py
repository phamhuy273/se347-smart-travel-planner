"""Exercise the deploy smoke CLI without a live account or provider calls."""

import json
import sys
from importlib import import_module
from pathlib import Path

import httpx
import pytest

from app.models.contracts_v2 import PlanRequestV2

BASE = "https://fixture.invalid"
LIMITS = {"external_http_calls": 32, "model_calls": 5, "total_tokens": 16_000}


@pytest.fixture
def live_smoke(monkeypatch):
    # The standalone CLI is outside the installed application package.
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    return import_module("live_smoke")


def mock_backend(request):
    if request.url.path == "/healthz":
        return httpx.Response(200)
    if request.url.path == "/api/v2/capabilities":
        return httpx.Response(
            200,
            json={
                "data_mode": "live",
                "providers": [
                    {"name": name, "status": "configured"}
                    for name in ("openrouteservice", "gemini")
                ],
            },
        )
    assert request.url.path == "/api/v2/plans"
    PlanRequestV2.model_validate_json(request.content)
    return httpx.Response(
        200,
        json={
            "data_mode": "live",
            "resource_usage": LIMITS,
            "sources": [
                {
                    "provider": "openrouteservice",
                    "kind": "geocoding",
                    "provenance_mode": "live",
                    "retrieved_at": "2026-12-12T09:00:00Z",
                    "attribution": "ORS fixture",
                }
            ],
            "status": "partial",
            "feasibility": "unverified",
        },
    )


def test_default_smoke_runs_four_warm_cases_and_keeps_first_failure(
    live_smoke, monkeypatch, tmp_path
):
    requests = []

    def respond(request):
        if request.method == "POST":
            requests.append(json.loads(request.content))
            if len(requests) == 1:
                return httpx.Response(504, json={"error": {"code": "REQUEST_DEADLINE_EXCEEDED"}})
        return mock_backend(request)

    client = httpx.Client(transport=httpx.MockTransport(respond))
    monkeypatch.setattr(live_smoke.httpx, "Client", lambda **kwargs: client)
    path = tmp_path / "smoke.json"
    monkeypatch.setattr(sys, "argv", ["live_smoke", "--base-url", BASE, "--out", str(path)])
    assert live_smoke.main() == 1
    report = json.loads(path.read_text(encoding="utf-8"))
    first, *warm = report["plans"]
    assert first["phase"] == "cold" and first["http_status"] == 504
    assert len(warm) == 4 and all(not result["problems"] for result in warm)
    assert [req["destination"]["query"] for req in requests[1:]] == [
        "Ninh Bình",
        "Sơn Trà",
        "Cần Thơ",
        "Ba Tơ",
    ]
    assert requests[2]["origin"]["query"] == "Hải Châu"
    assert "REQUEST_DEADLINE_EXCEEDED" in path.with_suffix(".md").read_text(encoding="utf-8")


@pytest.mark.parametrize("code,status", [("PROVIDER_QUOTA_EXHAUSTED", 503), ("BUSY", 429)])
def test_smoke_stops_at_quota(live_smoke, code, status):
    def respond(request):
        if request.method == "POST":
            return httpx.Response(status, json={"error": {"code": code}})
        return mock_backend(request)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        report = live_smoke.collect_report(client, BASE, ["bac", "nam"])
    assert report["problems"] and len(report["plans"]) == 1
    assert report["plans"][0]["error_code"] == code


def test_capability_failure_prevents_plan_requests(live_smoke):
    def respond(request):
        assert request.method == "GET"
        if request.url.path.endswith("capabilities"):
            return httpx.Response(503)
        return mock_backend(request)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        report = live_smoke.collect_report(client, BASE, ["bac"])
    assert report["plans"] == []
    assert "HTTP 503" in live_smoke.markdown(report)


def test_model_fallback_is_not_live_success_even_on_http_200(live_smoke):
    def respond(request):
        reply = mock_backend(request)
        if request.method == "POST":
            body = reply.json()
            body["warnings"] = [{"code": "MODEL_UNAVAILABLE"}]
            return httpx.Response(200, json=body)
        return reply

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        report = live_smoke.collect_report(client, BASE, ["bac", "trung"])
    assert len(report["plans"]) == 1
    assert report["plans"][0]["problems"]
    assert "MODEL_UNAVAILABLE" in live_smoke.markdown(report)


def test_snapshot_does_not_prove_live_ors(live_smoke):
    def respond(request):
        body = mock_backend(request).json()
        body["sources"][0]["provenance_mode"] = "snapshot"
        return httpx.Response(200, json=body)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = live_smoke.run_plan(client, BASE, "bac", "warm")
    assert any("openrouteservice" in problem for problem in result.problems)


def test_missing_and_excessive_counters_and_warm_timeout(live_smoke, monkeypatch):
    def respond(request):
        return httpx.Response(
            200,
            json={
                "data_mode": "live",
                "resource_usage": {
                    "external_http_calls": 33,
                    "model_calls": 6,
                    "total_tokens": 16_001,
                },
            },
        )

    monkeypatch.setattr(live_smoke, "WARM_DEADLINE_SECONDS", 0)
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = live_smoke.run_plan(client, BASE, "nam", "warm")
    assert all(any(key in problem for problem in result.problems) for key in LIMITS)
    assert any("warm request" in problem for problem in result.problems)

    def missing(request):
        body = mock_backend(request).json()
        body["resource_usage"] = {}
        return httpx.Response(200, json=body)

    with httpx.Client(transport=httpx.MockTransport(missing)) as client:
        result = live_smoke.run_plan(client, BASE, "bac", "cold")
    assert set(result.problems) == {f"missing or invalid {key}" for key in LIMITS}
