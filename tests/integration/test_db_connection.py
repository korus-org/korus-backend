import os

import pytest
from fastapi.testclient import TestClient

from app.db.session import check_db_connection, close_engine, get_session_factory
from app.main import app

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        os.getenv("RUN_DB_TESTS") != "1",
        reason="실제 PostgreSQL 컨테이너가 켜진 상태에서 RUN_DB_TESTS=1로 실행합니다.",
    ),
]


def test_postgresql_connection_and_pgvector_extension() -> None:
    close_engine()
    session = get_session_factory()()
    try:
        is_pgvector_enabled = check_db_connection(session)
    finally:
        session.close()

    assert is_pgvector_enabled is True


def test_health_db_endpoint_with_real_postgresql() -> None:
    close_engine()
    response = TestClient(app).get("/health/db")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "is_pgvector_enabled": True}
