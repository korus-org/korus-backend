"""실제 PostgreSQL에서 확정 측정값의 전체 교체와 조회를 검증합니다."""

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.db.session import close_engine, get_session_factory
from app.db.tables.reports import Reading, Report
from app.main import app
from scripts.create_sample_report import create_sample_report

ROOT = Path(__file__).resolve().parents[2]

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        os.getenv("RUN_DB_TESTS") != "1",
        reason="실제 PostgreSQL 컨테이너가 켜진 상태에서 RUN_DB_TESTS=1로 실행합니다.",
    ),
]


@pytest.fixture
def report_id() -> Iterator[int]:
    close_engine()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    created_id = create_sample_report()
    yield created_id
    with get_session_factory()() as session:
        session.execute(delete(Report).where(Report.id == created_id))
        session.commit()
        # 보고서를 지우면 측정값도 함께 지워져야 합니다.
        remaining_count = session.scalar(
            select(func.count())
            .select_from(Reading)
            .where(Reading.report_id == created_id)
        )
    close_engine()
    assert remaining_count == 0


def create_payload(reading_no: int, value: str, **overrides: Any) -> dict[str, Any]:
    return {
        "reading_no": reading_no,
        "label": "thickness",
        "value": value,
        "unit": "um",
        "is_modified": True,
    } | overrides


def test_saving_again_replaces_all_readings(report_id: int) -> None:
    url = f"/api/v1/reports/{report_id}/readings"
    with TestClient(app) as client:
        assert client.get(url).json() == []

        first = client.post(
            url,
            json={"readings": [create_payload(2, "2.349"), create_payload(1, "10.20")]},
        )
        assert first.status_code == 201
        assert [item["value"] for item in first.json()] == ["10.20", "2.349"]

        replacement = create_payload(
            1,
            "10.31",
            image_width=1000,
            image_height=500,
            bounding_poly=[{"x": 100, "y": 100}],
        )
        second = client.post(url, json={"readings": [replacement]})
        assert second.status_code == 201
        assert second.json()[0]["bounding_poly"] == [{"x": 0.1, "y": 0.2}]
        assert client.get(url).json() == second.json()

        # 없는 파일을 넣은 요청은 실패하고 앞서 저장한 값이 그대로 남습니다.
        failed = client.post(
            url,
            json={"readings": [create_payload(1, "1", stored_file_id=2**62)]},
        )
        assert failed.status_code == 404
        assert client.get(url).json() == second.json()
