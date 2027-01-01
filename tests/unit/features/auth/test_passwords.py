from app.features.auth.passwords import (
    hash_password,
    is_password_matching,
    needs_password_rehash,
)


def test_hash_and_match_password_succeeds() -> None:
    password_hash = hash_password("strong-password-123", max_concurrency=1)

    assert password_hash.startswith("$argon2id$")
    assert is_password_matching(password_hash, "strong-password-123", max_concurrency=1)
    assert not is_password_matching(password_hash, "wrong-password", max_concurrency=1)
    assert not needs_password_rehash(password_hash)


def test_invalid_hash_returns_false() -> None:
    assert not is_password_matching("not-a-valid-hash", "password", max_concurrency=1)
    assert not needs_password_rehash("not-a-valid-hash")
