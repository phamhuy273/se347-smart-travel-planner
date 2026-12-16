"""Calendar boundaries for dated /api/v2 trip requests."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "v2"


@pytest.fixture
def client() -> TestClient:
    return TestClient(
        create_app(settings=Settings(environment="test", data_mode="fixture")),
        raise_server_exceptions=False,
    )


def plan_body(*, start_date: str, days: int) -> dict:
    body = json.loads((EXAMPLES / "plan_request.json").read_text(encoding="utf-8"))
    body.update(start_date=start_date, days=days)
    return body


@pytest.mark.parametrize(
    ("start_date", "days"),
    [("9999-12-31", 2), ("9999-12-28", 5)],
)
def test_trip_dates_beyond_supported_calendar_are_invalid_input(client, start_date, days):
    response = client.post(
        "/api/v2/plans", json=plan_body(start_date=start_date, days=days)
    )

    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "INVALID_INPUT"
    assert error["retryable"] is False
    assert "start_date" in {
        item["field"] for item in error["details"]["field_errors"]
    }


@pytest.mark.parametrize(
    ("start_date", "days", "expected_dates"),
    [
        ("9999-12-31", 1, ["9999-12-31"]),
        ("9999-12-30", 2, ["9999-12-30", "9999-12-31"]),
        (
            "9999-12-27",
            5,
            ["9999-12-27", "9999-12-28", "9999-12-29", "9999-12-30", "9999-12-31"],
        ),
        ("2028-02-28", 3, ["2028-02-28", "2028-02-29", "2028-03-01"]),
    ],
)
def test_trip_dates_within_supported_calendar_are_preserved(
    client, start_date, days, expected_dates
):
    response = client.post(
        "/api/v2/plans", json=plan_body(start_date=start_date, days=days)
    )

    assert response.status_code == 200, response.text
    assert [day["date"] for day in response.json()["days"]] == expected_dates
