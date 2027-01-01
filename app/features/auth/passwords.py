"""Argon2id 기반 비밀번호 해싱과 대조를 수행합니다."""

import threading
from functools import lru_cache

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# OWASP 권장 설정 (메모리 19MiB, 반복 2, 병렬 1)
_PASSWORD_HASHER = PasswordHasher(
    time_cost=2,
    memory_cost=19_456,
    parallelism=1,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)


@lru_cache(maxsize=8)
def _get_concurrency_semaphore(max_concurrency: int) -> threading.BoundedSemaphore:
    """512MiB 컨테이너에서 동시 Argon2id 연산으로 메모리가 넘치지 않도록 상한을 둡니다."""
    return threading.BoundedSemaphore(value=max(1, max_concurrency))


@lru_cache(maxsize=1)
def _get_dummy_password_hash() -> str:
    """존재하지 않는 아이디 로그인 시 응답 시간 차이를 줄이기 위한 더미 해시입니다."""
    return _PASSWORD_HASHER.hash("korus-dummy-password-for-timing-equalization")


def hash_password(password: str, *, max_concurrency: int = 2) -> str:
    """평문 비밀번호를 Argon2id 해시 문자열로 변환합니다."""
    semaphore = _get_concurrency_semaphore(max_concurrency)
    with semaphore:
        return _PASSWORD_HASHER.hash(password)


def is_password_matching(
    password_hash: str, password: str, *, max_concurrency: int = 2
) -> bool:
    """저장된 Argon2id 해시와 입력 비밀번호가 일치하는지 확인합니다."""
    semaphore = _get_concurrency_semaphore(max_concurrency)
    with semaphore:
        try:
            return _PASSWORD_HASHER.verify(password_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False


def needs_password_rehash(password_hash: str) -> bool:
    """저장된 해시 파라미터가 현재 기준과 달라 재해싱이 필요한지 확인합니다."""
    try:
        return _PASSWORD_HASHER.check_needs_rehash(password_hash)
    except InvalidHashError:
        return False


def burn_dummy_password_check(password: str, *, max_concurrency: int = 2) -> None:
    """없는 아이디나 비활성 계정 로그인 시 실제 대조와 비슷한 시간을 소모합니다."""
    is_password_matching(
        _get_dummy_password_hash(),
        password,
        max_concurrency=max_concurrency,
    )
