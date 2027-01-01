"""로그인, JWT 액세스 토큰, 쿠키, 잠금 정책 환경변수 설정입니다."""

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings

MIN_JWT_SECRET_BYTES = 32


class AuthSettings(BaseSettings):
    """인증과 로그인 보안 환경변수 설정입니다."""

    jwt_secret_key: SecretStr = Field(
        default=SecretStr(""),
        description="JWT HS256 서명용 비밀키 (32바이트 이상 필수)",
    )
    auth_cookie_name: str = Field(
        default="korus_access_token",
        min_length=1,
        description="JWT 액세스 토큰을 전달하는 HttpOnly 쿠키 이름",
    )
    auth_cookie_secure: bool = Field(
        default=False,
        description="HTTPS에서만 인증 쿠키를 전송할지 여부 (배포 환경에서는 true)",
    )
    auth_access_token_expire_seconds: int = Field(
        default=8 * 60 * 60,
        ge=60,
        description="액세스 토큰 및 쿠키 유효 시간(초, 기본 8시간)",
    )
    auth_max_failed_login_attempts: int = Field(
        default=5,
        ge=1,
        description="계정 잠금까지 허용하는 연속 로그인 실패 횟수",
    )
    auth_lockout_seconds: int = Field(
        default=5 * 60,
        ge=60,
        description="연속 로그인 실패 시 잠금 유지 시간(초, 기본 5분)",
    )
    auth_password_max_concurrency: int = Field(
        default=2,
        ge=1,
        description="Argon2id 비밀번호 해시 동시 실행 상한 (컨테이너 메모리 보호)",
    )

    @field_validator("jwt_secret_key")
    @classmethod
    def check_jwt_secret_key(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        if raw == "":
            return value
        if raw.strip() == "" or len(raw.encode("utf-8")) < MIN_JWT_SECRET_BYTES:
            raise ValueError(
                f"JWT_SECRET_KEY는 {MIN_JWT_SECRET_BYTES}바이트 이상이어야 합니다."
            )
        return value

    @property
    def is_jwt_configured(self) -> bool:
        raw = self.jwt_secret_key.get_secret_value()
        return raw.strip() != "" and len(raw.encode("utf-8")) >= MIN_JWT_SECRET_BYTES
