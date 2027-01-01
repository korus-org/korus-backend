import pytest
from pydantic import SecretStr, ValidationError

from app.core.settings.auth import MIN_JWT_SECRET_BYTES, AuthSettings


def test_auth_settings_defaults() -> None:
    settings = AuthSettings(_env_file=None)

    assert settings.is_jwt_configured is False
    assert settings.auth_cookie_name == "korus_access_token"
    assert settings.auth_cookie_secure is False
    assert settings.auth_access_token_expire_seconds == 8 * 60 * 60
    assert settings.auth_max_failed_login_attempts == 5
    assert settings.auth_lockout_seconds == 5 * 60


def test_auth_settings_accepts_valid_jwt_secret() -> None:
    settings = AuthSettings(
        _env_file=None,
        jwt_secret_key=SecretStr("a" * MIN_JWT_SECRET_BYTES),
    )

    assert settings.is_jwt_configured is True


def test_auth_settings_rejects_short_jwt_secret() -> None:
    with pytest.raises(ValidationError):
        AuthSettings(
            _env_file=None,
            jwt_secret_key=SecretStr("a" * (MIN_JWT_SECRET_BYTES - 1)),
        )


def test_auth_settings_rejects_whitespace_only_jwt_secret() -> None:
    with pytest.raises(ValidationError):
        AuthSettings(
            _env_file=None,
            jwt_secret_key=SecretStr(" " * MIN_JWT_SECRET_BYTES),
        )
