from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings


class LoggingSettings(BaseSettings):
    """로깅 관련 환경변수 설정입니다."""

    log_level: str = Field(
        default="INFO",
        description="로그 레벨 (DEBUG, INFO, WARNING, ERROR)",
    )
    log_format: Literal["console", "json"] = Field(
        default="console",
        description="로그 출력 형식 (로컬 개발: console, ELK/운영: json)",
    )
