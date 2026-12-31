from functools import lru_cache

from pydantic_settings import SettingsConfigDict

from app.core.settings.auth import AuthSettings
from app.core.settings.cors import CorsSettings
from app.core.settings.database import DatabaseSettings
from app.core.settings.logging import LoggingSettings
from app.core.settings.ocr import OcrSettings
from app.core.settings.storage import StorageSettings


class Settings(
    LoggingSettings,
    AuthSettings,
    CorsSettings,
    DatabaseSettings,
    OcrSettings,
    StorageSettings,
):
    """영역별 환경변수 설정을 하나로 묶은 앱 전체 설정입니다."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
