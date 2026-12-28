"""AWS S3 및 S3 호환 오브젝트 스토리지 파일 저장소 구현입니다."""

import time
from typing import Any, BinaryIO

import boto3
import structlog
from boto3.s3.transfer import TransferConfig
from botocore.config import Config as BotocoreConfig
from botocore.exceptions import BotoCoreError, ClientError

from app.core.settings.storage import StorageBackend, StorageSettings
from app.core.storage import (
    FileStorage,
    RedirectFileContent,
    StorageConfigError,
    StorageError,
    StorageFileNotFoundError,
    count_stream_bytes,
)

logger = structlog.get_logger(__name__)

S3_NOT_FOUND_CODES = frozenset({"404", "NoSuchKey", "NotFound"})
S3_TRANSFER_CONFIG = TransferConfig(
    multipart_threshold=8 * 1024 * 1024,
    multipart_chunksize=8 * 1024 * 1024,
    max_concurrency=4,
    use_threads=True,
)


class S3FileStorage(FileStorage):
    """AWS S3 또는 S3 호환 오브젝트 스토리지에 파일을 저장하고 Presigned URL을 발급합니다."""

    def __init__(
        self,
        *,
        bucket: str,
        presigned_url_expires_seconds: int,
        client: Any,
    ) -> None:
        if not bucket.strip():
            raise StorageConfigError(
                code="storage_config_missing",
                message="S3 파일 저장소 버킷 설정이 비어 있습니다.",
            )
        self._bucket = bucket.strip()
        self._presigned_url_expires_seconds = presigned_url_expires_seconds
        self._client = client

    def upload_file(
        self,
        storage_key: str,
        file_obj: BinaryIO,
        *,
        content_type: str,
        max_file_size_bytes: int,
    ) -> int:
        started_at = time.perf_counter()
        total_bytes = count_stream_bytes(file_obj, max_file_size_bytes)

        try:
            self._client.upload_fileobj(
                file_obj,
                self._bucket,
                storage_key,
                ExtraArgs={"ContentType": content_type},
                Config=S3_TRANSFER_CONFIG,
            )
        except (ClientError, BotoCoreError) as exc:
            duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
            logger.warning(
                "storage_upload_failed",
                backend=StorageBackend.S3,
                error_code="storage_s3_upload_error",
                duration_ms=duration_ms,
            )
            raise StorageError(
                code="storage_s3_upload_error",
                message="파일 저장소에 파일을 저장하지 못했습니다.",
            ) from exc

        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        logger.info(
            "storage_upload_succeeded",
            backend=StorageBackend.S3,
            file_size_bytes=total_bytes,
            duration_ms=duration_ms,
        )
        return total_bytes

    def get_file_content(
        self,
        storage_key: str,
        *,
        content_type: str,
    ) -> RedirectFileContent:
        started_at = time.perf_counter()
        try:
            self._client.head_object(Bucket=self._bucket, Key=storage_key)
            url: str = self._client.generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": self._bucket,
                    "Key": storage_key,
                    "ResponseContentType": content_type,
                },
                ExpiresIn=self._presigned_url_expires_seconds,
            )
        except ClientError as exc:
            error_code = str(exc.response.get("Error", {}).get("Code", ""))
            if error_code in S3_NOT_FOUND_CODES:
                raise StorageFileNotFoundError(
                    code="file_not_found",
                    message="파일을 찾을 수 없습니다.",
                ) from exc
            duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
            logger.warning(
                "storage_presign_failed",
                backend=StorageBackend.S3,
                error_code="storage_s3_presign_error",
                duration_ms=duration_ms,
            )
            raise StorageError(
                code="storage_s3_presign_error",
                message="파일 저장소에 연결할 수 없습니다.",
            ) from exc
        except BotoCoreError as exc:
            duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
            logger.warning(
                "storage_presign_failed",
                backend=StorageBackend.S3,
                error_code="storage_s3_presign_error",
                duration_ms=duration_ms,
            )
            raise StorageError(
                code="storage_s3_presign_error",
                message="파일 저장소에 연결할 수 없습니다.",
            ) from exc

        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        logger.info(
            "storage_presign_succeeded",
            backend=StorageBackend.S3,
            duration_ms=duration_ms,
        )
        return RedirectFileContent(url=url)

    def delete_file(self, storage_key: str) -> None:
        try:
            self._client.delete_object(Bucket=self._bucket, Key=storage_key)
        except (ClientError, BotoCoreError):
            logger.warning(
                "storage_delete_failed",
                backend=StorageBackend.S3,
                error_code="storage_s3_delete_error",
            )


def create_s3_client(settings: StorageSettings) -> Any:
    """설정에 맞춰 재사용 가능한 S3 클라이언트를 생성합니다."""
    client_kwargs: dict[str, Any] = {
        "region_name": settings.storage_s3_region,
        "config": BotocoreConfig(
            connect_timeout=settings.storage_s3_connect_timeout_seconds,
            read_timeout=settings.storage_s3_read_timeout_seconds,
            retries={"total_max_attempts": 3, "mode": "standard"},
            signature_version="s3v4",
        ),
    }
    if settings.storage_s3_endpoint_url.strip():
        client_kwargs["endpoint_url"] = settings.storage_s3_endpoint_url.strip()

    access_key = settings.storage_s3_access_key_id.get_secret_value().strip()
    secret_key = settings.storage_s3_secret_access_key.get_secret_value().strip()
    if access_key and secret_key:
        client_kwargs["aws_access_key_id"] = access_key
        client_kwargs["aws_secret_access_key"] = secret_key

    return boto3.client("s3", **client_kwargs)
