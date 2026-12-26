import json
from collections.abc import Iterator
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.exc import OperationalError

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.session import check_db_connection, close_engine, get_db
from app.main import app


@pytest.fixture(autouse=True)
def reset_overrides_and_logging() -> Iterator[None]:
    yield
    app.dependency_overrides.clear()
    configure_logging(log_level="INFO", log_format="console")


def _make_mock_session(*, pgvector_row: tuple[int] | None) -> MagicMock:
    session = MagicMock()
    select_one_result = MagicMock()
    ext_result = MagicMock()
    ext_result.first.return_value = pgvector_row
    session.execute.side_effect = [select_one_result, ext_result]
    return session


def test_database_url_is_masked_in_settings() -> None:
    settings = Settings(
        _env_file=None,
        database_url=SecretStr(
            "postgresql+psycopg://korus:super-secret-pw@db:5432/korus"
        ),
    )

    assert "super-secret-pw" not in repr(settings)
    assert "super-secret-pw" not in json.dumps(settings.model_dump(mode="json"))


def test_check_db_connection_returns_true_when_pgvector_enabled() -> None:
    session = _make_mock_session(pgvector_row=(1,))

    assert check_db_connection(session) is True


def test_check_db_connection_returns_false_when_pgvector_missing() -> None:
    session = _make_mock_session(pgvector_row=None)

    assert check_db_connection(session) is False


def test_check_db_connection_logs_error_type_without_leaking_password(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(log_level="INFO", log_format="json")
    session = MagicMock()
    session.execute.side_effect = OperationalError(
        "SELECT 1",
        {},
        Exception("password authentication failed for secret-db-pw"),
    )

    with pytest.raises(OperationalError):
        check_db_connection(session)

    captured_out = capsys.readouterr().out
    assert "db_health_check_failed" in captured_out
    assert "OperationalError" in captured_out
    assert "secret-db-pw" not in captured_out


def test_health_db_returns_200_when_db_reachable() -> None:
    session = _make_mock_session(pgvector_row=(1,))

    def _override_db() -> Iterator[Any]:
        yield session

    app.dependency_overrides[get_db] = _override_db

    response = TestClient(app).get("/health/db")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "is_pgvector_enabled": True}


def test_health_db_returns_503_when_db_unreachable() -> None:
    session = MagicMock()
    session.execute.side_effect = OperationalError(
        "SELECT 1",
        {},
        Exception("connection refused"),
    )

    def _override_db() -> Iterator[Any]:
        yield session

    app.dependency_overrides[get_db] = _override_db

    response = TestClient(app).get("/health/db")

    assert response.status_code == 503
    assert response.json() == {"detail": "데이터베이스에 연결할 수 없습니다."}


def test_health_db_returns_disabled_when_database_url_is_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "")
    get_settings.cache_clear()
    close_engine()
    try:
        response = TestClient(app).get("/health/db")
    finally:
        # 다음 테스트가 원래 설정으로 다시 만들도록 캐시를 비웁니다.
        get_settings.cache_clear()
        close_engine()

    assert response.status_code == 200
    assert response.json() == {"status": "disabled", "is_pgvector_enabled": False}
