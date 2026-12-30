from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings


class DatabaseSettings(BaseSettings):
    """PostgreSQL 접속 및 커넥션 풀 환경변수 설정입니다."""

    database_url: SecretStr = Field(
        default=SecretStr("postgresql+psycopg://korus:korus@127.0.0.1:5432/korus"),
        description="PostgreSQL 접속 URL (SQLAlchemy + psycopg 형식). 비워 두면 DB를 쓰지 않습니다.",
    )
    db_pool_size: int = Field(
        default=5,
        ge=1,
        description="SQLAlchemy 기본 커넥션 풀 크기",
    )
    db_max_overflow: int = Field(
        default=5,
        ge=0,
        description="커넥션 풀 초과 허용 개수",
    )
    db_connect_timeout_seconds: int = Field(
        default=5,
        ge=1,
        description="PostgreSQL 연결 대기 최대 시간(초)",
    )
    db_echo: bool = Field(
        default=False,
        description="실행 SQL 로그 출력 여부 (로컬 디버깅용)",
    )

    @property
    def is_database_enabled(self) -> bool:
        return self.database_url.get_secret_value() != ""
