"""Check cold/warm startup, three regions and sparse data on a live deployment.

Usage (from `backend/`):

    .\\.venv\\Scripts\\python.exe scripts\\live_smoke.py --base-url https://<service>.onrender.com

Run it after the service has been idle for at least 15 minutes, so the first request
measures a Render Free cold start. The script needs no API key: provider keys live in the
host's environment. Check free-tier quotas first. At most one initial plan and
one warm plan per selected region are sent. Stop on quota or rate limits.

Output: a JSON report (`--out`) and a Markdown table on stdout, ready to paste into the
SCRUM-34 evidence. Exit code 1 when any check fails.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import httpx

WARM_DEADLINE_SECONDS = 90
MAX_EXTERNAL_HTTP = 32
MAX_MODEL_CALLS = 5
MAX_TOKENS = 16_000
COLD_WAIT_SECONDS = 180  # Render Free wake-up is usually 30–60 s; allow slack.


def _request(
    origin: dict,
    destination: dict,
    *,
    trip_type: str,
    days: int,
    intercity: str,
    local: str,
    interests: list[str],
    budget_vnd: int,
) -> dict:
    return {
        "origin": origin,
        "destination": destination,
        "trip_type": trip_type,
        "days": days,
        "travelers": 2,
        "budget_vnd": budget_vnd,
        "interests": interests,
        "transport": {
            "intercity": {"preference": intercity, "label": None},
            "local": {"preference": local, "label": None},
        },
        "constraints": {
            "day_start": "08:00",
            "day_end": "18:00",
            "max_daily_travel_minutes": 360,
            "transfer_buffer_minutes": 15,
            "min_break_minutes_per_day": 60,
        },
        "cost_preferences": {"room_people": 2, "meals_per_person_per_day": 3},
        "price_assumptions": None,
        "start_date": None,
    }


# Fixed live cases for SCRUM-34, separate from the locked benchmark.
REGIONS: dict[str, dict] = {
    "bac": _request(
        {"query": "Hà Nội", "province": "Hà Nội"},
        {"query": "Ninh Bình", "province": "Ninh Bình"},
        trip_type="round_trip",
        days=2,
        intercity="car",
        local="motorbike",
        interests=["nature", "culture"],
        budget_vnd=5_000_000,
    ),
    "trung": _request(
        {"query": "Hải Châu", "province": "Đà Nẵng"},
        {"query": "Sơn Trà", "province": "Đà Nẵng"},
        trip_type="round_trip",
        days=1,
        intercity="car",
        local="car",
        interests=["nature"],
        budget_vnd=1_200_000,
    ),
    "nam": _request(
        {"query": "Hồ Chí Minh", "province": None},
        {"query": "Cần Thơ", "province": None},
        trip_type="round_trip",
        days=2,
        intercity="coach",
        local="motorbike",
        interests=["food", "culture"],
        budget_vnd=4_000_000,
    ),
    "ba-to": _request(
        {"query": "Quảng Ngãi", "province": "Quảng Ngãi"},
        {"query": "Ba Tơ", "province": "Quảng Ngãi"},
        trip_type="round_trip",
        days=1,
        intercity="car",
        local="car",
        interests=["nature"],
        budget_vnd=1_000_000,
    ),
}


@dataclass
class PlanResult:
    region: str
    phase: str  # "cold" or "warm"
    http_status: int | None
    client_seconds: float
    data_mode: str | None = None
    status: str | None = None
    feasibility: str | None = None
    error_code: str | None = None
    resource_usage: dict = field(default_factory=dict)
    warning_codes: list[str] = field(default_factory=list)
    ors_sources: list[dict] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def wait_until_healthy(client: httpx.Client, base: str) -> tuple[float, int]:
    """Seconds until the first /healthz 200, counting from the first attempt; and tries."""
    start = time.perf_counter()
    tries = 0
    while time.perf_counter() - start < COLD_WAIT_SECONDS:
        tries += 1
        try:
            response = client.get(f"{base}/healthz", timeout=60)
            if response.status_code == 429:
                response.raise_for_status()
            if response.status_code == 200:
                return time.perf_counter() - start, tries
        except httpx.RequestError:
            pass
        time.sleep(2)
    raise TimeoutError("service did not wake up")


def warm_healthz(client: httpx.Client, base: str, samples: int = 5) -> list[float]:
    times = []
    for _ in range(samples):
        start = time.perf_counter()
        client.get(f"{base}/healthz", timeout=30).raise_for_status()
        times.append(time.perf_counter() - start)
    return times


def check_capabilities(client: httpx.Client, base: str) -> tuple[dict, list[str]]:
    response = client.get(f"{base}/api/v2/capabilities", timeout=30)
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict) or not isinstance(body.get("providers"), list):
        raise TypeError("invalid capabilities")
    problems = []
    if body.get("data_mode") != "live":
        problems.append(f"data_mode={body.get('data_mode')!r}, expected 'live'")
    providers = {p.get("name"): p.get("status") for p in body["providers"] if isinstance(p, dict)}
    for name in ("openrouteservice", "gemini"):
        if providers.get(name) != "configured":
            problems.append(f"provider {name} is {providers.get(name)!r}, expected 'configured'")
    return {"data_mode": body.get("data_mode"), "providers": providers}, problems


def run_plan(client: httpx.Client, base: str, region: str, phase: str) -> PlanResult:
    start = time.perf_counter()
    try:
        reply = client.post(f"{base}/api/v2/plans", json=REGIONS[region], timeout=150)
    except httpx.HTTPError as exc:
        seconds = time.perf_counter() - start
        return PlanResult(region, phase, None, seconds, problems=[type(exc).__name__])
    seconds = time.perf_counter() - start
    result = PlanResult(region, phase, reply.status_code, round(seconds, 2))
    if phase == "warm" and seconds > WARM_DEADLINE_SECONDS:
        result.problems.append(f"warm request took {seconds:.1f}s > 90s")
    try:
        body = reply.json()
    except ValueError:
        result.problems.append("response is not JSON")
        return result
    if not isinstance(body, dict):
        result.problems.append("response is not an object")
        return result
    if reply.status_code != 200:
        error = body.get("error")
        if isinstance(error, dict):
            result.error_code = error.get("code")
        result.problems.append(f"HTTP {reply.status_code} {result.error_code}")
        return result
    usage = body.get("resource_usage")
    if not isinstance(usage, dict):
        result.problems.append("missing resource_usage")
        return result
    result.data_mode = body.get("data_mode")
    result.status = body.get("status")
    result.feasibility = body.get("feasibility")
    warnings = body.get("warnings")
    if isinstance(warnings, list):
        result.warning_codes = [
            w["code"] for w in warnings if isinstance(w, dict) and isinstance(w.get("code"), str)
        ]
    # A quota error can become a successful heuristic response in CoordinatorV2.
    if "MODEL_UNAVAILABLE" in result.warning_codes:
        result.problems.append("MODEL_UNAVAILABLE: heuristic fallback")
    sources = body.get("sources")
    if isinstance(sources, list):
        result.ors_sources = [
            {key: s.get(key) for key in ("kind", "retrieved_at", "source_updated_at", "attribution")}
            for s in sources
            if isinstance(s, dict)
            and s.get("provider") == "openrouteservice"
            and s.get("provenance_mode") == "live"
        ]
    if not result.ors_sources or any(
        not s["retrieved_at"] or not s["attribution"] for s in result.ors_sources
    ):
        result.problems.append("missing live openrouteservice evidence")
    if result.data_mode != "live":
        result.problems.append(f"data_mode={result.data_mode!r}")
    for name, minimum, maximum in (
        ("external_http_calls", 1, MAX_EXTERNAL_HTTP),
        ("model_calls", 1, MAX_MODEL_CALLS),
        ("total_tokens", 0, MAX_TOKENS),
    ):
        value = usage.get(name)
        if type(value) is not int:
            result.problems.append(f"missing or invalid {name}")
            continue
        result.resource_usage[name] = value
        if not minimum <= value <= maximum:
            result.problems.append(f"{name}={value} outside {minimum}..{maximum}")
    return result


def collect_report(client: httpx.Client, base: str, regions: list[str]) -> dict:
    report = {
        "base_url": base,
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "regions": regions,
        "cold_start": None,
        "capability_status": "chưa kiểm tra",
        "problems": [],
        "plans": [],
    }
    stage = "cold /healthz"
    try:
        seconds, tries = wait_until_healthy(client, base)
        report["cold_start"] = {"healthz_seconds": round(seconds, 2), "healthz_tries": tries}
        stage = "/api/v2/capabilities"
        capabilities, problems = check_capabilities(client, base)
        report["capabilities"] = capabilities
        report["capability_status"] = "lỗi" if problems else "OK"
        if problems:
            report["problems"].extend(problems)
            return report

        # Report the first business request separately from the warm samples.
        cases = [("cold", regions[0])] + [("warm", region) for region in regions]
        for phase, region in cases:
            stage = f"{phase} {region}"
            result = run_plan(client, base, region, phase)
            report["plans"].append(asdict(result))
            if result.http_status == 429 or result.error_code == "PROVIDER_QUOTA_EXHAUSTED":
                report["problems"].append("Dừng kiểm thử do giới hạn tần suất hoặc quota.")
                break
            if "MODEL_UNAVAILABLE" in result.warning_codes:
                report["problems"].append("Dừng để kiểm tra trạng thái và quota Gemini.")
                break
            if phase == "cold":
                stage = "warm /healthz"
                report["warm_healthz_median_ms"] = (
                    statistics.median(warm_healthz(client, base)) * 1000
                )
    except httpx.HTTPStatusError as exc:
        report["problems"].append(f"{stage}: HTTP {exc.response.status_code}")
    except (httpx.HTTPError, TimeoutError, TypeError, ValueError) as exc:
        report["problems"].append(f"{stage}: {type(exc).__name__}")
    return report


def markdown(report: dict) -> str:
    cold = report["cold_start"]
    lines = [
        f"Live smoke `{report['base_url']}` — {report['started_at']}",
        "",
    ]
    if cold:
        lines.append(
            f"- Cold start: `/healthz` 200 sau **{cold['healthz_seconds']:.1f}s** "
            f"({cold['healthz_tries']} lần thử)"
        )
    if "warm_healthz_median_ms" in report:
        lines.append(f"- Warm `/healthz`: median **{report['warm_healthz_median_ms']:.0f} ms**")
    lines.extend(f"- {problem}" for problem in report["problems"])
    lines += [
        f"- Capabilities: {report['capability_status']}",
        "",
        "| Miền | Pha | HTTP | Thời gian (s) | status / feasibility | HTTP ra ngoài | Model calls | Tokens | Vấn đề |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in report["plans"]:
        usage = r["resource_usage"]
        lines.append(
            f"| {r['region']} | {r['phase']} | {r['http_status']} | {r['client_seconds']} | "
            f"{r['status']} / {r['feasibility']} | {usage.get('external_http_calls', '-')} | "
            f"{usage.get('model_calls', '-')} | {usage.get('total_tokens', '-')} | "
            f"{'; '.join(r['problems']) or 'OK'} |"
        )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--base-url", required=True, help="Deployed backend origin, no trailing slash"
    )
    parser.add_argument("--regions", nargs="+", choices=sorted(REGIONS), default=list(REGIONS))
    parser.add_argument("--out", type=Path, default=Path("live_smoke_report.json"))
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    origin = httpx.URL(base)
    if (
        origin.scheme not in {"http", "https"}
        or not origin.host
        or origin.userinfo
        or origin.path != "/"
        or origin.query
        or origin.fragment
    ):
        parser.error("--base-url must be an origin without credentials, query or path")

    with httpx.Client(headers={"User-Agent": "se214-live-smoke"}) as client:
        report = collect_report(client, base, args.regions)

    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    table = markdown(report)
    md_path = args.out.with_suffix(".md")
    md_path.write_text(table + "\n", encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
    print(table)
    print(f"\nJSON: {args.out.resolve()}\nMarkdown: {md_path.resolve()}")
    failed = report["problems"] or any(p["problems"] for p in report["plans"])
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
