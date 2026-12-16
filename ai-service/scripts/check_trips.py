"""Opt-in live checks, run with python scripts/check_trips.py CASE ..."""

import os
import sys

import httpx

CASES = {
    "family": (
        "Hà Nội",
        "Ninh Bình",
        2,
        "car",
        "family",
        "Gia đình có người cao tuổi, tránh leo núi và Hang Múa, muốn đi Tràng An.",
    ),
    "hike": (
        "Hà Nội",
        "Ninh Bình",
        2,
        "car",
        "adventure",
        "Muốn leo núi ở Hang Múa, không đi chùa.",
    ),
    "scooter": ("Đà Nẵng", "Hội An", 1, "motorbike", "culture", "Thích phố cổ, không đi biển."),
    "museum": (
        "Hội An",
        "Đà Nẵng",
        1,
        "car",
        "culture",
        "Ưu tiên Bảo tàng Điêu khắc Chăm, tránh đi chùa.",
    ),
    "food": (
        "Hồ Chí Minh",
        "Cần Thơ",
        2,
        "car",
        "food",
        "Thích ẩm thực địa phương và chợ nổi, tránh chùa.",
    ),
    "quiet": (
        "Đà Nẵng",
        "Huế",
        2,
        "car",
        "relaxation",
        "Lịch thong thả, ưu tiên Đại Nội Huế, tránh quán cà phê.",
    ),
    "budget": ("Hà Nội", "Ninh Bình", 2, "car", "nature", "Ưu tiên thiên nhiên và đi thuyền."),
    "city": (
        "Hà Nội",
        "Hà Nội",
        1,
        "motorbike",
        "culture",
        "Muốn thăm Văn Miếu và di tích lịch sử.",
    ),
}


def check(case):
    origin, destination, days, mode, interest, note = CASES[case]
    req = {
        "origin": {"query": origin},
        "destination": {"query": destination},
        "start_date": "2027-03-12",
        "days": days,
        "travelers": 2,
        "interests": [interest],
        "budget_vnd": 400000 if case == "budget" else 6500000,
        "transport": {k: {"preference": mode} for k in ("intercity", "local")},
        "constraints": {"day_start": "08:00", "day_end": "18:00", "max_daily_travel_minutes": 360},
        "pace": "relaxed" if case in ("quiet", "family") else "balanced",
        "preference_note": note,
        "interpret_with_gemini": True,
    }
    url = os.getenv("AI_SERVICE_URL", "http://127.0.0.1:8000")
    response = httpx.post(url + "/api/v2/plans", json=req, timeout=100)
    obj = response.json()
    if not response.is_success:
        print(
            case,
            response.status_code,
            obj.get("error", {}).get("code"),
            obj.get("error", {}).get("retryable"),
            response.headers.get("retry-after"),
        )
        if response.status_code in (429, 503):
            raise SystemExit(2)
        return False
    visits = [s for d in obj["days"] for s in d["stops"] if s["kind"] == "poi"]
    legs = [l for d in obj["days"] for l in d["legs"] if l["distance_meters"] != 0]
    names = [s["name"] for s in visits]
    print(
        case,
        obj["status"],
        obj["feasibility"],
        obj["resource_usage"]["model_calls"],
        obj["budget"]["total_range_vnd"],
        [w["code"] for w in obj["warnings"]],
    )
    print(names, [v["code"] for v in obj["validation"]["violations"]])
    print(
        "ticket",
        [(s["name"], s["visitor_info"]["price"]) for s in visits if s.get("visitor_info")],
        "scooter",
        sum("S-VALHALLA-SCOOTER" in l["source_ids"] for l in legs),
        len(legs),
    )
    ok = (
        obj["data_mode"] == "live"
        and obj["status"] == "complete"
        and len(obj["days"]) == days
        and bool(visits)
        and len(set(names)) == len(names)
        and all(s["arrival_time"] for s in visits)
        and obj["feasibility"] == ("infeasible" if case == "budget" else "feasible")
        and obj["resource_usage"]["model_calls"] > 0
    )
    if mode == "motorbike":
        ok &= bool(legs) and all("S-VALHALLA-SCOOTER" in l["source_ids"] for l in legs)
    text = " ".join(names).casefold()
    required = {
        "family": "tràng an",
        "hike": "hang múa",
        "scooter": "phố cổ",
        "museum": "điêu khắc chăm",
        "quiet": "đại nội",
        "food": "chợ nổi",
        "city": "văn miếu",
    }
    avoid = {
        "family": "hang múa",
        "hike": "chùa",
        "scooter": "biển",
        "museum": "chùa",
        "food": "chùa",
    }
    if case in required:
        ok &= required[case] in text
    if case in avoid:
        ok &= avoid[case] not in text
    if any(w["code"] == "MODEL_UNAVAILABLE" for w in obj["warnings"]):
        ok = False
    print("PASS" if ok else "REVIEW")
    return ok


if __name__ == "__main__":
    if not sys.argv[1:]:
        raise SystemExit("Choose case names: " + ", ".join(CASES))
    results = [check(key) for key in sys.argv[1:]]
    raise SystemExit(0 if all(results) else 1)
