from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.features.auth import dependencies as auth_dependencies
from app.features.auth import service as auth_service
from app.features.auth.exceptions import (
    AuthConfigError,
    DuplicateUsernameError,
    InvalidCredentialsError,
)
from app.features.auth.schemas import RoleSummaryResponse, UserResponse
from app.features.auth.tokens import create_access_token
from app.main import app

TEST_SECRET = "test-jwt-secret-key-at-least-32-bytes-long"


def _make_settings(*, cookie_secure: bool = False) -> Settings:
    return Settings(
        _env_file=None,
        jwt_secret_key=SecretStr(TEST_SECRET),
        auth_cookie_secure=cookie_secure,
    )


@pytest.fixture
def auth_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    settings = _make_settings()
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    with TestClient(app) as client:
        yield client


def test_signup_returns_201_with_unassigned_role(
    monkeypatch: pytest.MonkeyPatch, auth_client: TestClient
) -> None:
    expected = UserResponse(
        id=1,
        username="new.user",
        name="김신규",
        is_admin=False,
        role=None,
    )
    monkeypatch.setattr(auth_service, "create_user", lambda *a, **kw: expected)

    response = auth_client.post(
        "/api/v1/auth/signup",
        json={
            "username": "new.user",
            "password": "strong-password-123",
            "name": " 김신규 ",
        },
    )

    assert response.status_code == 201
    assert response.json() == {
        "id": 1,
        "username": "new.user",
        "name": "김신규",
        "is_admin": False,
        "role": None,
    }


def test_signup_duplicate_username_returns_409(
    monkeypatch: pytest.MonkeyPatch, auth_client: TestClient
) -> None:
    def _raise_duplicate(*args: object, **kwargs: object) -> UserResponse:
        raise DuplicateUsernameError(
            "duplicate_username", "이미 사용 중인 아이디입니다."
        )

    monkeypatch.setattr(auth_service, "create_user", _raise_duplicate)

    response = auth_client.post(
        "/api/v1/auth/signup",
        json={
            "username": "existing.user",
            "password": "strong-password-123",
            "name": "김중복",
        },
    )

    assert response.status_code == 409
    assert response.json() == {"detail": "이미 사용 중인 아이디입니다."}


def test_signup_invalid_payload_returns_422(auth_client: TestClient) -> None:
    blank_name = auth_client.post(
        "/api/v1/auth/signup",
        json={"username": "valid.user", "password": "strong-password", "name": "   "},
    )
    assert blank_name.status_code == 422

    short_password = auth_client.post(
        "/api/v1/auth/signup",
        json={"username": "valid.user", "password": "short", "name": "홍길동"},
    )
    assert short_password.status_code == 422


def test_login_sets_httponly_cookie_and_omits_token_from_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings(cookie_secure=True)
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)

    expected_user = UserResponse(
        id=3,
        username="tech.lead",
        name="이기술",
        is_admin=False,
        role=RoleSummaryResponse(id=2, code="technical_manager", name="기술책임자(정)"),
    )
    token = create_access_token(3, settings=settings)
    monkeypatch.setattr(
        auth_service, "login_user", lambda *a, **kw: (expected_user, token)
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/login",
            json={"username": "tech.lead", "password": "strong-password-123"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == 3
    assert body["role"]["code"] == "technical_manager"
    assert "token" not in body
    assert "access_token" not in body

    set_cookie = response.headers["set-cookie"]
    assert "korus_access_token=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=lax" in set_cookie
    assert "Secure" in set_cookie


def test_login_invalid_credentials_returns_401_and_missing_secret_returns_503(
    monkeypatch: pytest.MonkeyPatch, auth_client: TestClient
) -> None:
    def _raise_invalid(*args: object, **kwargs: object) -> tuple[UserResponse, str]:
        raise InvalidCredentialsError(
            "invalid_credentials", "아이디 또는 비밀번호가 올바르지 않습니다."
        )

    monkeypatch.setattr(auth_service, "login_user", _raise_invalid)
    unauthorized = auth_client.post(
        "/api/v1/auth/login",
        json={"username": "ghost", "password": "wrong-password"},
    )
    assert unauthorized.status_code == 401

    def _raise_config(*args: object, **kwargs: object) -> tuple[UserResponse, str]:
        raise AuthConfigError(
            "missing_jwt_secret_key", "서버의 인증 설정이 올바르지 않습니다."
        )

    monkeypatch.setattr(auth_service, "login_user", _raise_config)
    unavailable = auth_client.post(
        "/api/v1/auth/login",
        json={"username": "ghost", "password": "wrong-password"},
    )
    assert unavailable.status_code == 503


def test_logout_is_idempotent_without_cookie(auth_client: TestClient) -> None:
    response = auth_client.post("/api/v1/auth/logout")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert "korus_access_token=" in response.headers["set-cookie"]


def test_me_requires_valid_cookie_and_releases_db_session_immediately(
    monkeypatch: pytest.MonkeyPatch, auth_client: TestClient
) -> None:
    assert auth_client.get("/api/v1/auth/me").status_code == 401

    settings = _make_settings()
    token = create_access_token(5, settings=settings)

    session_state = {"closed": False}
    fake_db = MagicMock()

    @contextmanager
    def _fake_session_cm() -> Iterator[MagicMock]:
        try:
            yield fake_db
        finally:
            session_state["closed"] = True

    monkeypatch.setattr(
        auth_dependencies,
        "get_session_factory",
        lambda: _fake_session_cm,
    )
    expected_user = UserResponse(
        id=5,
        username="admin.user",
        name="관리자",
        is_admin=True,
        role=None,
    )
    monkeypatch.setattr(auth_service, "get_active_user", lambda db, uid: expected_user)

    auth_client.cookies.set("korus_access_token", token)
    response = auth_client.get("/api/v1/auth/me")
    assert response.status_code == 200
    assert response.json()["is_admin"] is True
    assert response.json()["role"] is None
    assert session_state["closed"] is True

    # 비활성 계정이면 401을 반환합니다.
    monkeypatch.setattr(auth_service, "get_active_user", lambda db, uid: None)
    inactive = auth_client.get("/api/v1/auth/me")
    assert inactive.status_code == 401
