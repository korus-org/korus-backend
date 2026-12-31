"""회원가입, 로그인, 로그아웃, 내 정보 조회 API 라우터입니다."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.api.schemas import ErrorResponse
from app.core.config import Settings, get_settings
from app.db.session import DbSession
from app.features.auth import service
from app.features.auth.dependencies import CurrentUser
from app.features.auth.exceptions import (
    AuthConfigError,
    AuthDatabaseError,
    DuplicateUsernameError,
    InvalidCredentialsError,
)
from app.features.auth.schemas import (
    LoginRequest,
    LogoutResponse,
    SignupRequest,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["로그인"])


@router.post(
    "/signup",
    status_code=status.HTTP_201_CREATED,
    summary="신규 직원 회원가입",
    description=(
        "아이디, 비밀번호, 이름으로 신규 직원 계정을 생성합니다. "
        "가입 직후에는 업무 직위가 미배정(role=null, is_admin=false, is_active=true) 상태이며, "
        "로그인·로그아웃·내 정보 조회만 가능합니다. 관리자가 직위를 부여하면 업무 API를 사용할 수 있습니다."
    ),
    openapi_extra={"x-spec-status": "draft", "x-db-write": "users 저장"},
    responses={
        409: {
            "model": ErrorResponse,
            "description": "이미 사용 중인 로그인 아이디입니다.",
        },
        503: {
            "model": ErrorResponse,
            "description": "데이터베이스에 연결하거나 계정을 저장하지 못했습니다.",
        },
    },
)
def create_user(
    payload: SignupRequest,
    db: DbSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> UserResponse:
    try:
        return service.create_user(db, payload, settings=settings)
    except DuplicateUsernameError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=exc.message,
        ) from exc
    except AuthDatabaseError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=exc.message,
        ) from exc


@router.post(
    "/login",
    summary="로그인 (JWT HttpOnly 쿠키 발급)",
    description=(
        "아이디와 비밀번호를 확인한 뒤 JWT 액세스 토큰을 HttpOnly, SameSite=Lax 쿠키로 발급하고 "
        "현재 직원 정보(이름, 시스템 관리자 여부, 배정 직위)를 반환합니다. "
        "5회 연속 비밀번호가 틀리면 5분간 로그인이 잠깁니다."
    ),
    openapi_extra={
        "x-spec-status": "draft",
        "x-db-write": "users 로그인 실패 횟수·잠금 갱신",
    },
    responses={
        401: {
            "model": ErrorResponse,
            "description": "아이디·비밀번호가 틀리거나 계정이 잠김·비활성 상태입니다.",
        },
        503: {
            "model": ErrorResponse,
            "description": "인증 설정(JWT_SECRET_KEY)이 누락되었거나 데이터베이스에 연결할 수 없습니다.",
        },
    },
)
def login_user(
    payload: LoginRequest,
    response: Response,
    db: DbSession,
    settings: Annotated[Settings, Depends(get_settings)],
) -> UserResponse:
    try:
        user, access_token = service.login_user(db, payload, settings=settings)
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=exc.message,
        ) from exc
    except (AuthConfigError, AuthDatabaseError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=exc.message,
        ) from exc

    response.set_cookie(
        key=settings.auth_cookie_name,
        value=access_token,
        max_age=settings.auth_access_token_expire_seconds,
        httponly=True,
        samesite="lax",
        secure=settings.auth_cookie_secure,
        path="/",
    )
    return user


@router.post(
    "/logout",
    summary="로그아웃 (인증 쿠키 삭제)",
    description=(
        "브라우저의 인증 쿠키를 삭제합니다. 이미 로그아웃된 상태에서 호출해도 200 OK를 반환합니다."
    ),
    openapi_extra={"x-spec-status": "draft", "x-db-write": "DB 쓰기 없음"},
)
def logout_user(
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
) -> LogoutResponse:
    response.delete_cookie(
        key=settings.auth_cookie_name,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.auth_cookie_secure,
    )
    return LogoutResponse(status="ok")


@router.get(
    "/me",
    summary="내 계정 정보 조회",
    description=(
        "현재 로그인된 직원의 번호, 아이디, 이름, 시스템 관리자 여부, 배정된 업무 직위를 조회합니다. "
        "직위가 아직 배정되지 않았으면 role이 null로 반환됩니다."
    ),
    openapi_extra={"x-spec-status": "draft", "x-db-write": "조회 전용"},
    responses={
        401: {
            "model": ErrorResponse,
            "description": "로그인 쿠키가 없거나 만료·위조되었거나 계정이 비활성 상태입니다.",
        },
        503: {
            "model": ErrorResponse,
            "description": "인증 설정이 누락되었거나 데이터베이스에 연결할 수 없습니다.",
        },
    },
)
def get_me(user: CurrentUser) -> UserResponse:
    return user
