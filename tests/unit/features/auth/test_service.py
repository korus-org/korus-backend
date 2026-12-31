from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest
import structlog
from pydantic import SecretStr

from app.core.clock import KST
from app.core.config import Settings
from app.db.tables.auth import User
from app.features.auth import service as auth_service
from app.features.auth.exceptions import InvalidCredentialsError
from app.features.auth.passwords import hash_password
from app.features.auth.schemas import LoginRequest

TEST_SECRET = "test-jwt-secret-key-at-least-32-bytes-long"


def _make_settings() -> Settings:
    return Settings(
        _env_file=None,
        jwt_secret_key=SecretStr(TEST_SECRET),
        auth_max_failed_login_attempts=5,
        auth_lockout_seconds=300,
        auth_password_max_concurrency=1,
    )


def _make_user(password: str) -> User:
    base_time = datetime(2026, 12, 31, 9, 0, tzinfo=KST)
    user = User(
        id=99,
        username="lock.tester",
        name="잠금시험",
        role_id=None,
        is_admin=False,
        password_hash=hash_password(password, max_concurrency=1),
        is_active=True,
        failed_login_count=0,
        lock_expires_at=None,
        created_at=base_time,
        updated_at=base_time,
    )
    user.role = None
    return user


def test_login_locks_after_five_failures_and_unlocks_after_five_minutes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current = datetime(2026, 12, 31, 10, 0, tzinfo=KST)
    monkeypatch.setattr(auth_service, "now", lambda: current)

    settings = _make_settings()
    user = _make_user("correct-password-123")
    db = MagicMock()
    db.bind = object()
    db.scalar.return_value = user

    # 5회 연속 틀리면 계정이 5분간 잠깁니다.
    for attempt in range(1, 6):
        with pytest.raises(InvalidCredentialsError):
            auth_service.login_user(
                db,
                LoginRequest(username="lock.tester", password="wrong-password"),
                settings=settings,
            )
        assert user.failed_login_count == attempt

    assert user.lock_expires_at == current + timedelta(seconds=300)

    # 잠금 기간 중에는 맞는 비밀번호로도 로그인할 수 없습니다.
    current = current + timedelta(seconds=299)
    with pytest.raises(InvalidCredentialsError):
        auth_service.login_user(
            db,
            LoginRequest(username="lock.tester", password="correct-password-123"),
            settings=settings,
        )

    # 5분이 지나면 맞는 비밀번호로 로그인되고 실패 횟수와 잠금이 초기화됩니다.
    current = current + timedelta(seconds=2)
    response, token = auth_service.login_user(
        db,
        LoginRequest(username="lock.tester", password="correct-password-123"),
        settings=settings,
    )
    assert response.id == 99
    assert token != ""
    assert user.failed_login_count == 0
    assert user.lock_expires_at is None


def test_auth_logs_do_not_contain_password_token_or_username(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings()
    user = _make_user("SuperSecretPassword!99")
    db = MagicMock()
    db.bind = object()
    db.scalar.return_value = user

    with structlog.testing.capture_logs() as captured:
        with pytest.raises(InvalidCredentialsError):
            auth_service.login_user(
                db,
                LoginRequest(username="lock.tester", password="WrongSecretPassword!"),
                settings=settings,
            )
        _, token = auth_service.login_user(
            db,
            LoginRequest(username="lock.tester", password="SuperSecretPassword!99"),
            settings=settings,
        )

    serialized = str(captured)
    assert "SuperSecretPassword!99" not in serialized
    assert "WrongSecretPassword!" not in serialized
    assert "lock.tester" not in serialized
    assert token not in serialized
