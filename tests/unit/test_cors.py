import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.db.session import get_db
from app.main import app

# .env에 다른 주소를 적은 컴퓨터에서도 통과하도록 실제 설정에서 읽습니다.
ALLOWED_ORIGIN = get_settings().cors_allow_origin_list[0]


def test_preflight_from_allowed_origin_succeeds() -> None:
    response = TestClient(app).options(
        "/api/v1/reports/ocr",
        headers={
            "Origin": ALLOWED_ORIGIN,
            "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == ALLOWED_ORIGIN
    assert response.headers["Access-Control-Allow-Credentials"] == "true"


def test_unknown_origin_gets_no_cors_permission() -> None:
    response = TestClient(app).get(
        "/health", headers={"Origin": "https://unknown.example.com"}
    )

    assert "Access-Control-Allow-Origin" not in response.headers


def test_unexpected_error_is_readable_from_frontend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_error() -> None:
        raise RuntimeError("private-error-detail")

    monkeypatch.setitem(app.dependency_overrides, get_db, raise_error)
    response = TestClient(app).get("/health/db", headers={"Origin": ALLOWED_ORIGIN})

    assert response.status_code == 500
    assert response.json() == {"detail": "서버에서 오류가 발생했습니다."}
    assert response.headers["Access-Control-Allow-Origin"] == ALLOWED_ORIGIN
    assert "X-Request-ID" in response.headers["Access-Control-Expose-Headers"]
    assert response.headers["X-Request-ID"]
