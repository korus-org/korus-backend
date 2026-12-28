"""공용 파일 저장소(로컬 디스크 / S3) 환경변수 설정입니다."""

from enum import StrEnum

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings


class StorageBackend(StrEnum):
    """공용 파일 저장소 백엔드 종류입니다."""

    LOCAL = "local"
    S3 = "s3"


class StorageSettings(BaseSettings):
    """공용 파일 저장소 및 업로드 제한 환경변수 설정입니다."""

    storage_backend: StorageBackend = Field(
        default=StorageBackend.LOCAL,
        description="파일 저장소 종류 (local 또는 s3)",
    )
    storage_local_dir: str = Field(
        default="data/uploads",
        min_length=1,
        description="로컬 파일 저장소 루트 디렉터리 경로",
    )
    storage_max_file_size_mb: int = Field(
        default=20,
        ge=1,
        description="공용 파일 1건당 최대 업로드 크기(MB)",
    )
    storage_s3_bucket: str = Field(
        default="",
        description="S3 또는 호환 오브젝트 스토리지 버킷 이름",
    )
    storage_s3_region: str = Field(
        default="ap-northeast-2",
        min_length=1,
        description="S3 리전 이름",
    )
    storage_s3_endpoint_url: str = Field(
        default="",
        description="S3 호환 오브젝트 스토리지 엔드포인트 URL (AWS S3 기본 사용 시 비움)",
    )
    storage_s3_access_key_id: SecretStr = Field(
        default=SecretStr(""),
        description="S3 액세스 키 ID (EC2 IAM Role 사용 시 비움)",
    )
    storage_s3_secret_access_key: SecretStr = Field(
        default=SecretStr(""),
        description="S3 시크릿 액세스 키 (EC2 IAM Role 사용 시 비움)",
    )
    storage_s3_presigned_url_expires_seconds: int = Field(
        default=900,
        ge=60,
        le=3600,
        description="S3 Presigned GET URL 유효 시간(초, 기본 15분)",
    )
    storage_s3_connect_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        description="S3 연결 타임아웃(초)",
    )
    storage_s3_read_timeout_seconds: float = Field(
        default=30.0,
        gt=0,
        description="S3 응답 읽기 타임아웃(초)",
    )

    @property
    def storage_max_file_size_bytes(self) -> int:
        return self.storage_max_file_size_mb * 1024 * 1024

    @property
    def storage_max_request_size_bytes(self) -> int:
        """파일 최대 크기에 멀티파트 헤더 몫으로 1MB를 더합니다."""
        return self.storage_max_file_size_bytes + 1024 * 1024
