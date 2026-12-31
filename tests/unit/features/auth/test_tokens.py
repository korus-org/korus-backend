import jwt
import pytest
from pydantic import SecretStr

from app.core.clock import now
from app.core.config import Settings
from app.features.auth.exceptions import AuthConfigError, InvalidTokenError
from app.features.auth.tokens import (
    JWT_ALGORITHM,
    create_access_token,
    decode_access_token,
)

TEST_SECRET = "test-jwt-secret-key-at-least-32-bytes-long"


def _make_settings(secret: str = TEST_SECRET, expire_seconds: int = 28_800) -> Settings:
    return Settings(
        _env_file=None,
        jwt_secret_key=SecretStr(secret),
        auth_access_token_expire_seconds=expire_seconds,
    )


def test_create_and_decode_access_token_contains_only_minimal_claims() -> None:
    settings = _make_settings()
    token = create_access_token(42, settings=settings)

    payload = jwt.decode(token, TEST_SECRET, algorithms=[JWT_ALGORITHM])
    assert set(payload.keys()) == {"sub", "iat", "exp"}
    assert payload["sub"] == "42"
    assert payload["exp"] - payload["iat"] == 28_800
    assert decode_access_token(token, settings=settings) == 42


def test_decode_rejects_expired_token() -> None:
    settings = _make_settings()
    expired_at = int(now().timestamp()) - 10
    token = jwt.encode(
        {"sub": "1", "iat": expired_at - 100, "exp": expired_at},
        TEST_SECRET,
        algorithm=JWT_ALGORITHM,
    )

    with pytest.raises(InvalidTokenError):
        decode_access_token(token, settings=settings)


def test_decode_rejects_tampered_and_wrong_secret_tokens() -> None:
    settings = _make_settings()
    token = create_access_token(7, settings=settings)
    tampered = token[:-4] + ("aaaa" if not token.endswith("aaaa") else "bbbb")

    with pytest.raises(InvalidTokenError):
        decode_access_token(tampered, settings=settings)

    other_settings = _make_settings("another-jwt-secret-key-at-least-32-bytes!!")
    with pytest.raises(InvalidTokenError):
        decode_access_token(token, settings=other_settings)


def test_decode_rejects_disallowed_algorithm() -> None:
    hs512_secret = "a" * 64
    settings = _make_settings(secret=hs512_secret)
    issued_at = int(now().timestamp())
    token = jwt.encode(
        {"sub": "1", "iat": issued_at, "exp": issued_at + 600},
        hs512_secret,
        algorithm="HS512",
    )

    with pytest.raises(InvalidTokenError):
        decode_access_token(token, settings=settings)


def test_missing_secret_key_raises_auth_config_error() -> None:
    settings = _make_settings(secret="")

    with pytest.raises(AuthConfigError):
        create_access_token(1, settings=settings)

    with pytest.raises(AuthConfigError):
        decode_access_token("any.token.value", settings=settings)
