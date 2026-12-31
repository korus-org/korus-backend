"""로그인 인증과 잠금 처리 진입점입니다."""

import time
from datetime import timedelta

import structlog
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.core.clock import KST, now
from app.core.config import Settings
from app.db.tables.auth import User
from app.features.auth import users
from app.features.auth.exceptions import (
    AuthDatabaseError,
    InvalidCredentialsError,
)
from app.features.auth.passwords import (
    burn_dummy_password_check,
    hash_password,
    is_password_matching,
    needs_password_rehash,
)
from app.features.auth.schemas import LoginRequest, SignupRequest, UserResponse
from app.features.auth.tokens import check_jwt_secret_key, create_access_token

logger = structlog.get_logger(__name__)

INVALID_CREDENTIALS_MESSAGE = "아이디 또는 비밀번호가 올바르지 않습니다."


def _elapsed_ms(started_at: float) -> float:
    return round((time.perf_counter() - started_at) * 1000, 2)


def _reject_login_with_dummy_check(
    db: Session,
    *,
    password: str,
    settings: Settings,
    event_name: str,
    error_code: str,
    started_at: float,
    user_id: int | None = None,
    reason: str | None = None,
) -> None:
    """없는 아이디·비활성·잠긴 계정 로그인 거절 시 타이밍 균일화 후 401 예외를 발생시킵니다."""
    burn_dummy_password_check(
        password, max_concurrency=settings.auth_password_max_concurrency
    )
    db.rollback()
    fields: dict[str, object] = {
        "error_code": error_code,
        "duration_ms": _elapsed_ms(started_at),
    }
    if user_id is not None:
        fields["user_id"] = user_id
    if reason is not None:
        fields["reason"] = reason
    logger.warning(event_name, **fields)
    raise InvalidCredentialsError("invalid_credentials", INVALID_CREDENTIALS_MESSAGE)


def _commit_login_update(db: Session, *, user_id: int, started_at: float) -> None:
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.warning(
            "user_login_failed",
            user_id=user_id,
            error_code="database_write_failed",
            duration_ms=_elapsed_ms(started_at),
        )
        raise AuthDatabaseError(
            "database_write_failed", "데이터베이스에 연결할 수 없습니다."
        ) from exc


def create_user(
    db: Session,
    payload: SignupRequest,
    *,
    settings: Settings,
) -> UserResponse:
    """직위 미배정(role_id=None, is_admin=False, is_active=True) 계정을 생성합니다."""
    return users.create_user(db, payload, settings=settings)


def get_active_user(db: Session, user_id: int) -> UserResponse | None:
    """활성 상태인 직원 계정과 직위를 조회합니다."""
    return users.get_active_user(db, user_id)


def login_user(
    db: Session,
    payload: LoginRequest,
    *,
    settings: Settings,
) -> tuple[UserResponse, str]:
    """아이디·비밀번호·잠금 상태를 확인하고 사용자 정보와 JWT 액세스 토큰을 반환합니다."""
    started_at = time.perf_counter()
    check_jwt_secret_key(settings)
    users.check_database_available(db)

    try:
        # role_id가 NULL 가능하므로 outer join에서 users 행만 잠급니다.
        user = db.scalar(
            select(User)
            .options(joinedload(User.role))
            .where(User.username == payload.username)
            .with_for_update(of=User)
        )
    except SQLAlchemyError as exc:
        logger.warning(
            "user_login_failed",
            error_code="database_read_failed",
            duration_ms=_elapsed_ms(started_at),
        )
        raise AuthDatabaseError(
            "database_read_failed", "데이터베이스에 연결할 수 없습니다."
        ) from exc

    if user is None:
        _reject_login_with_dummy_check(
            db,
            password=payload.password,
            settings=settings,
            event_name="user_login_failed",
            error_code="invalid_credentials",
            reason="user_not_found",
            started_at=started_at,
        )
    assert user is not None

    current_time = now()
    if not user.is_active:
        _reject_login_with_dummy_check(
            db,
            password=payload.password,
            settings=settings,
            event_name="user_login_blocked",
            error_code="inactive_user",
            user_id=user.id,
            started_at=started_at,
        )

    lock_expires_at = (
        None if user.lock_expires_at is None else user.lock_expires_at.astimezone(KST)
    )
    if lock_expires_at is not None and lock_expires_at > current_time:
        _reject_login_with_dummy_check(
            db,
            password=payload.password,
            settings=settings,
            event_name="user_login_blocked",
            error_code="account_locked",
            user_id=user.id,
            started_at=started_at,
        )

    is_matched = is_password_matching(
        user.password_hash,
        payload.password,
        max_concurrency=settings.auth_password_max_concurrency,
    )
    if not is_matched:
        if lock_expires_at is not None and lock_expires_at <= current_time:
            user.failed_login_count = 1
            user.lock_expires_at = None
        else:
            user.failed_login_count += 1

        is_locked = user.failed_login_count >= settings.auth_max_failed_login_attempts
        if is_locked:
            user.lock_expires_at = current_time + timedelta(
                seconds=settings.auth_lockout_seconds
            )
        user.updated_at = current_time
        _commit_login_update(db, user_id=user.id, started_at=started_at)

        logger.warning(
            "user_login_blocked" if is_locked else "user_login_failed",
            user_id=user.id,
            error_code="account_locked" if is_locked else "invalid_credentials",
            reason="wrong_password",
            failed_login_count=user.failed_login_count,
            duration_ms=_elapsed_ms(started_at),
        )
        raise InvalidCredentialsError(
            "invalid_credentials", INVALID_CREDENTIALS_MESSAGE
        )

    user.failed_login_count = 0
    user.lock_expires_at = None
    if needs_password_rehash(user.password_hash):
        user.password_hash = hash_password(
            payload.password,
            max_concurrency=settings.auth_password_max_concurrency,
        )
    user.updated_at = current_time
    user_response = users.to_user_response(user)
    _commit_login_update(db, user_id=user.id, started_at=started_at)

    access_token = create_access_token(user.id, settings=settings)
    logger.info(
        "user_login_succeeded",
        user_id=user.id,
        duration_ms=_elapsed_ms(started_at),
    )
    return user_response, access_token
