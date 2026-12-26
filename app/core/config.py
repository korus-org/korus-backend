from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """환경변수로 관리하는 앱 설정입니다."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    log_level: str = Field(
        default="INFO",
        description="로그 레벨 (DEBUG, INFO, WARNING, ERROR)",
    )
    log_format: Literal["console", "json"] = Field(
        default="console",
        description="로그 출력 형식 (로컬 개발: console, ELK/운영: json)",
    )

    clova_ocr_api_url: str = Field(
        default="",
        description="네이버 클라우드 CLOVA OCR APIGW Invoke URL",
    )
    clova_ocr_secret_key: SecretStr = Field(
        default=SecretStr(""),
        description="네이버 클라우드 CLOVA OCR X-OCR-SECRET 키",
    )
    clova_ocr_timeout_seconds: float = Field(
        default=30.0,
        gt=0,
        description="CLOVA OCR HTTP 요청 타임아웃(초)",
    )
    ocr_max_file_size_mb: int = Field(
        default=20,
        ge=1,
        description="이미지 1장당 최대 업로드 크기(MB)",
    )
    ocr_max_files_per_request: int = Field(
        default=10,
        ge=1,
        description="한 번의 OCR 요청에서 허용하는 최대 이미지 수",
    )
    ocr_max_concurrency: int = Field(
        default=5,
        ge=1,
        description="다중 이미지 처리 시 CLOVA OCR 동시 호출 제한 수",
    )
    ocr_low_confidence_threshold: float = Field(
        default=0.85,
        ge=0.0,
        le=1.0,
        description="이 값 미만의 신뢰도를 가진 OCR 항목은 사람 검토 대상으로 표시합니다.",
    )

    @property
    def ocr_max_file_size_bytes(self) -> int:
        return self.ocr_max_file_size_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
