"""JWT(HS256) 액세스 토큰 발급과 검증을 처리합니다."""

import jwt
import structlog

from app.core.clock import now
from app.core.config import Settings
from app.features.auth.exceptions import AuthConfigError, InvalidTokenError

logger = structlog.get_logger(__name__)

JWT_ALGORITHM = "HS256"


def check_jwt_secret_key(settings: Settings) -> str:
    """JWT 서명 키가 32바이트 이상으로 설정되었는지 확인하고 반환합니다."""
    if not settings.is_jwt_configured:
        logger.error("auth_config_failed", error_code="missing_jwt_secret_key")
        raise AuthConfigError(
            "missing_jwt_secret_key",
            "서버의 인증 설정이 올바르지 않습니다.",
        )
    return settings.jwt_secret_key.get_secret_value()


def create_access_token(user_id: int, *, settings: Settings) -> str:
    """직원 번호(sub)와 발급·만료 시각만 담은 HS256 JWT를 생성합니다."""
    secret_key = check_jwt_secret_key(settings)
    issued_at = int(now().timestamp())
    expires_at = issued_at + settings.auth_access_token_expire_seconds
    payload = {
        "sub": str(user_id),
        "iat": issued_at,
        "exp": expires_at,
    }
    return jwt.encode(payload, secret_key, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str, *, settings: Settings) -> int:
    """HS256 JWT 서명과 만료 시각을 검증하고 직원 번호(user_id)를 돌려줍니다."""
    secret_key = check_jwt_secret_key(settings)
    try:
        # 알고리즘을 HS256으로 고정해 none·비대칭 키 혼동 공격을 차단합니다.
        payload = jwt.decode(
            token,
            secret_key,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "iat", "exp"]},
        )
    except jwt.PyJWTError as exc:
        raise InvalidTokenError("invalid_token", "로그인이 필요합니다.") from exc

    raw_subject = payload.get("sub")
    if not isinstance(raw_subject, str) or not raw_subject.isdigit():
        raise InvalidTokenError("invalid_token", "로그인이 필요합니다.")

    user_id = int(raw_subject)
    if user_id < 1:
        raise InvalidTokenError("invalid_token", "로그인이 필요합니다.")
    return user_id
