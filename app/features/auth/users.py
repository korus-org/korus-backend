"""신규 직원 계정 생성과 활성 사용자 조회를 처리합니다."""

import time

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.core.clock import now
from app.core.config import Settings
from app.db.tables.auth import User
from app.features.auth.exceptions import (
    AuthDatabaseError,
    DuplicateUsernameError,
)
from app.features.auth.passwords import hash_password
from app.features.auth.schemas import (
    RoleSummaryResponse,
    SignupRequest,
    UserResponse,
)

logger = structlog.get_logger(__name__)


def check_database_available(db: Session) -> None:
    """DB 세션이 연결된 상태인지 확인합니다."""
    if db.bind is None:
        raise AuthDatabaseError(
            "database_disabled",
            "데이터베이스에 연결할 수 없습니다.",
        )


def to_user_response(record: User) -> UserResponse:
    """User DB 행을 API 응답 모델로 변환합니다."""
    role = (
        None
        if record.role is None
        else RoleSummaryResponse(
            id=record.role.id,
            code=record.role.code,
            name=record.role.name,
        )
    )
    return UserResponse(
        id=record.id,
        username=record.username,
        name=record.name,
        is_admin=record.is_admin,
        role=role,
    )


def create_user(
    db: Session,
    payload: SignupRequest,
    *,
    settings: Settings,
) -> UserResponse:
    """직위 미배정(role_id=None, is_admin=False, is_active=True) 계정을 생성합니다."""
    started_at = time.perf_counter()
    check_database_available(db)

    try:
        existing_id = db.scalar(
            select(User.id).where(User.username == payload.username)
        )
    except SQLAlchemyError as exc:
        logger.warning(
            "user_signup_failed",
            error_code="database_read_failed",
            duration_ms=round((time.perf_counter() - started_at) * 1000, 2),
        )
        raise AuthDatabaseError(
            "database_read_failed", "데이터베이스에 연결할 수 없습니다."
        ) from exc

    if existing_id is not None:
        logger.warning(
            "user_signup_failed",
            error_code="duplicate_username",
            duration_ms=round((time.perf_counter() - started_at) * 1000, 2),
        )
        raise DuplicateUsernameError(
            "duplicate_username", "이미 사용 중인 아이디입니다."
        )

    password_hash = hash_password(
        payload.password,
        max_concurrency=settings.auth_password_max_concurrency,
    )
    current_time = now()
    record = User(
        username=payload.username,
        name=payload.name,
        role_id=None,
        is_admin=False,
        password_hash=password_hash,
        is_active=True,
        failed_login_count=0,
        lock_expires_at=None,
        created_at=current_time,
        updated_at=current_time,
    )

    try:
        db.add(record)
        db.commit()
        db.refresh(record)
    except IntegrityError as exc:
        db.rollback()
        logger.warning(
            "user_signup_failed",
            error_code="duplicate_username",
            duration_ms=round((time.perf_counter() - started_at) * 1000, 2),
        )
        raise DuplicateUsernameError(
            "duplicate_username", "이미 사용 중인 아이디입니다."
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        logger.warning(
            "user_signup_failed",
            error_code="database_write_failed",
            duration_ms=round((time.perf_counter() - started_at) * 1000, 2),
        )
        raise AuthDatabaseError(
            "database_write_failed", "계정을 저장하지 못했습니다."
        ) from exc

    logger.info(
        "user_signup_succeeded",
        user_id=record.id,
        duration_ms=round((time.perf_counter() - started_at) * 1000, 2),
    )
    return UserResponse(
        id=record.id,
        username=record.username,
        name=record.name,
        is_admin=record.is_admin,
        role=None,
    )


def get_active_user(db: Session, user_id: int) -> UserResponse | None:
    """활성 상태인 직원 계정과 직위를 조회합니다."""
    check_database_available(db)
    try:
        user = db.scalar(
            select(User)
            .options(joinedload(User.role))
            .where(User.id == user_id, User.is_active.is_(True))
        )
    except SQLAlchemyError as exc:
        logger.warning(
            "auth_user_lookup_failed",
            user_id=user_id,
            error_code="database_read_failed",
        )
        raise AuthDatabaseError(
            "database_read_failed", "데이터베이스에 연결할 수 없습니다."
        ) from exc
    if user is None:
        return None
    return to_user_response(user)
