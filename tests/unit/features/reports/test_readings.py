from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.tables.reports import Reading, Report
from app.features.files import service as files_service
from app.main import app

READINGS_URL = "/api/v1/reports/5/readings"


def create_payload(**overrides: Any) -> dict[str, Any]:
    return {
        "reading_no": 1,
        "label": "thickness",
        "value": "10.24",
        "unit": "um",
        "is_modified": False,
    } | overrides


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> Mock:
    session = Mock(spec=Session)
    session.scalar.return_value = Report(id=5)

    def assign_ids() -> None:
        for number, record in enumerate(session.add_all.call_args.args[0], start=101):
            record.id = number

    session.flush.side_effect = assign_ids
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: session)
    return session


@pytest.fixture
def client(db: Mock) -> TestClient:
    return TestClient(app)


def test_pixel_coordinates_are_saved_as_ratios(client: TestClient, db: Mock) -> None:
    reading = create_payload(
        image_width=4096,
        image_height=3072,
        bounding_poly=[{"x": 3120.0, "y": 2840.0}, {"x": 4100.0, "y": -2.0}],
    )

    response = client.post(READINGS_URL, json={"readings": [reading]})

    assert response.status_code == 201
    body = response.json()[0]
    assert body["bounding_poly"] == [
        {"x": 0.761719, "y": 0.924479},
        {"x": 1.0, "y": 0.0},
    ]
    assert body["confirmed_by"] is None
    assert body["confirmed_at"].endswith("+09:00")
    db.commit.assert_called_once()


@pytest.mark.parametrize(
    ("value", "expected"),
    [("10.20", "10.20"), (10.24, "10.24"), (3, "3"), ("-0.000001", "-0.000001")],
)
def test_value_keeps_exact_decimal_text(
    value: str | float, expected: str, client: TestClient, db: Mock
) -> None:
    response = client.post(
        READINGS_URL, json={"readings": [create_payload(value=value)]}
    )

    assert response.json()[0]["value"] == expected
    assert db.add_all.call_args.args[0][0].value == Decimal(expected)


def test_readings_are_returned_in_reading_no_order(client: TestClient) -> None:
    readings = [create_payload(reading_no=number) for number in (3, 1, 2)]

    response = client.post(READINGS_URL, json={"readings": readings})

    assert [reading["reading_no"] for reading in response.json()] == [1, 2, 3]


@pytest.mark.parametrize(
    "readings",
    [
        [],
        [create_payload(reading_no=0)],
        [create_payload(), create_payload()],
        [create_payload(value="1O.24")],
        [create_payload(value="NaN")],
        [create_payload(value="1_000")],
        [create_payload(value="1.1234567")],
        [create_payload(image_width=-1, image_height=10)],
        [create_payload(image_width=10)],
        [create_payload(bounding_poly=[{"x": 3120, "y": 2840}])],
    ],
)
def test_invalid_readings_return_400_without_saving(
    readings: list[dict[str, Any]], client: TestClient, db: Mock
) -> None:
    response = client.post(READINGS_URL, json={"readings": readings})

    assert response.status_code == 400
    assert isinstance(response.json()["detail"], str)
    db.execute.assert_not_called()
    db.commit.assert_not_called()


def test_missing_report_returns_404(client: TestClient, db: Mock) -> None:
    db.scalar.return_value = None
    db.get.return_value = None

    saved = client.post(READINGS_URL, json={"readings": [create_payload()]})
    listed = client.get(READINGS_URL)

    assert saved.status_code == listed.status_code == 404
    db.execute.assert_not_called()


def test_missing_stored_file_returns_404_and_keeps_existing_readings(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, db: Mock
) -> None:
    monkeypatch.setattr(files_service, "get_stored_file", Mock(return_value=None))

    response = client.post(
        READINGS_URL, json={"readings": [create_payload(stored_file_id=12)]}
    )

    assert response.status_code == 404
    assert "12번 파일" in response.json()["detail"]
    db.execute.assert_not_called()


def test_database_failure_rolls_back_and_returns_503(
    client: TestClient, db: Mock
) -> None:
    error = OperationalError("select", {}, Exception("down"))
    db.commit.side_effect = error
    db.get.side_effect = error

    saved = client.post(READINGS_URL, json={"readings": [create_payload()]})
    listed = client.get(READINGS_URL)

    assert saved.status_code == listed.status_code == 503
    db.rollback.assert_called_once()


def test_saved_time_is_returned_in_korean_time(client: TestClient, db: Mock) -> None:
    db.get.return_value = Report(id=5)
    db.scalars.return_value.all.return_value = [
        Reading(
            **create_payload(value=Decimal("10.20")),
            id=1,
            report_id=5,
            confirmed_at=datetime(2026, 12, 26, 11, 31, 15, tzinfo=UTC),
        )
    ]

    body = client.get(READINGS_URL).json()[0]

    assert body["value"] == "10.20"
    assert body["confirmed_at"] == "2026-12-26T20:31:15+09:00"
