"""로그인 상태 확인(CurrentUser)과 직위·관리자 권한 검증 의존성입니다."""

from collections.abc import Callable
from typing import Annotated

import structlog
from fastapi import Depends, HTTPException, Request, status

from app.core.config import Settings, get_settings
from app.db.session import get_session_factory
from app.db.tables.auth import RoleCode
from app.features.auth import service
from app.features.auth.exceptions import (
    AuthConfigError,
    AuthDatabaseError,
    InvalidTokenError,
)
from app.features.auth.schemas import UserResponse
from app.features.auth.tokens import decode_access_token

logger = structlog.get_logger(__name__)

UNAUTHORIZED_DETAIL = "로그인이 필요합니다."
ADMIN_REQUIRED_DETAIL = "시스템 관리자 권한이 필요합니다."
UNASSIGNED_ROLE_DETAIL = "직위가 배정되지 않아 이 기능을 사용할 수 없습니다."
FORBIDDEN_ROLE_DETAIL = "이 기능을 사용할 권한이 없습니다."


def get_current_user(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> UserResponse:
    """HttpOnly 쿠키의 JWT를 검증하고 DB에서 최신 계정·직위를 조회한 뒤 세션을 즉시 반환합니다."""
    token = request.cookies.get(settings.auth_cookie_name)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=UNAUTHORIZED_DETAIL,
        )

    try:
        user_id = decode_access_token(token, settings=settings)
    except AuthConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=exc.message,
        ) from exc
    except InvalidTokenError as exc:
        logger.warning("auth_token_rejected", error_code=exc.code)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=UNAUTHORIZED_DETAIL,
        ) from exc

    # OCR·LLM처럼 오래 걸리는 요청이 DB 커넥션을 계속 점유하지 않도록 조회 직후 세션을 닫습니다.
    with get_session_factory()() as db:
        try:
            user = service.get_active_user(db, user_id)
        except AuthDatabaseError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=exc.message,
            ) from exc

    if user is None:
        logger.warning(
            "auth_token_rejected",
            user_id=user_id,
            error_code="inactive_or_missing_user",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=UNAUTHORIZED_DETAIL,
        )
    return user


CurrentUser = Annotated[UserResponse, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> UserResponse:
    """시스템 관리자(is_admin=True) 권한을 확인합니다."""
    if not user.is_admin:
        logger.warning(
            "authorization_blocked",
            user_id=user.id,
            error_code="admin_required",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=ADMIN_REQUIRED_DETAIL,
        )
    return user


AdminUser = Annotated[UserResponse, Depends(require_admin)]


def require_assigned_role(
    user: CurrentUser,
) -> UserResponse:
    """업무 직위가 배정된 사용자인지 확인합니다.

    시스템 관리자 권한(is_admin)과 업무 직위(role)는 분리되어 있으므로,
    업무 직위가 미배정(role=None)이면 is_admin 여부와 무관하게 403으로 차단합니다.
    """
    if user.role is None:
        logger.warning(
            "authorization_blocked",
            user_id=user.id,
            error_code="role_unassigned",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=UNASSIGNED_ROLE_DETAIL,
        )
    return user


AssignedRoleUser = Annotated[UserResponse, Depends(require_assigned_role)]


def require_role(
    *role_codes: RoleCode | str,
    allow_admin: bool = False,
) -> Callable[[CurrentUser], UserResponse]:
    """허용된 업무 직위 코드 중 하나를 보유한 사용자인지 확인하는 의존성을 반환합니다.

    기본값(allow_admin=False)에서는 업무 직위와 시스템 관리자 권한을 엄격히 분리해
    is_admin=True라도 허용된 업무 직위가 없으면 403으로 차단합니다.
    시스템 관리자에게도 함께 열어야 하는 API는 allow_admin=True를 명시합니다.
    """
    if not role_codes:
        raise ValueError(
            "require_role에는 최소 1개 이상의 직위 코드를 지정해야 합니다."
        )

    allowed_codes = frozenset(str(code) for code in role_codes)

    def check_role(user: CurrentUser) -> UserResponse:
        if allow_admin and user.is_admin:
            return user
        if user.role is None:
            logger.warning(
                "authorization_blocked",
                user_id=user.id,
                error_code="role_unassigned",
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=UNASSIGNED_ROLE_DETAIL,
            )
        if user.role.code not in allowed_codes:
            logger.warning(
                "authorization_blocked",
                user_id=user.id,
                error_code="insufficient_role",
                user_role_code=user.role.code,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=FORBIDDEN_ROLE_DETAIL,
            )
        return user

    return check_role
