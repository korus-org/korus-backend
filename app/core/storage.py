"""공용 파일 저장소 공통 인터페이스와 로컬 디스크 저장소 구현입니다."""

import os
import tempfile
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import BinaryIO, Protocol

import structlog

from app.core.config import get_settings
from app.core.settings.storage import StorageBackend, StorageSettings

logger = structlog.get_logger(__name__)

STREAM_CHUNK_BYTES = 64 * 1024


class StorageError(Exception):
    """파일 저장소 작업 실패 시 발생하는 기본 예외입니다."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


class StorageConfigError(StorageError):
    """파일 저장소 설정이 누락되었거나 올바르지 않을 때 발생합니다."""


class StorageFileNotFoundError(StorageError):
    """요청한 파일이 저장소에 없을 때 발생합니다."""


class StorageFileTooLargeError(StorageError):
    """업로드 파일 크기가 허용 한도를 넘었을 때 발생합니다."""


@dataclass(frozen=True)
class LocalFileContent:
    """로컬 디스크에서 직접 응답할 파일 경로입니다."""

    path: Path


@dataclass(frozen=True)
class RedirectFileContent:
    """오브젝트 스토리지 Presigned GET URL 리다이렉트 정보입니다."""

    url: str


StoredFileContent = LocalFileContent | RedirectFileContent


class FileStorage(Protocol):
    """로컬과 S3 파일 저장소가 공통으로 제공하는 인터페이스입니다."""

    def upload_file(
        self,
        storage_key: str,
        file_obj: BinaryIO,
        *,
        content_type: str,
        max_file_size_bytes: int,
    ) -> int: ...

    def get_file_content(
        self,
        storage_key: str,
        *,
        content_type: str,
    ) -> StoredFileContent: ...

    def delete_file(self, storage_key: str) -> None: ...


def count_stream_bytes(file_obj: BinaryIO, max_file_size_bytes: int) -> int:
    """파일 전체를 메모리에 올리지 않고 청크 단위로 크기와 한도를 확인합니다."""
    file_obj.seek(0)
    total_bytes = 0
    while chunk := file_obj.read(STREAM_CHUNK_BYTES):
        total_bytes += len(chunk)
        if total_bytes > max_file_size_bytes:
            raise StorageFileTooLargeError(
                code="file_too_large",
                message="허용된 최대 파일 크기를 초과했습니다.",
            )
    file_obj.seek(0)
    return total_bytes


class LocalFileStorage(FileStorage):
    """로컬 디스크(`data/uploads/`)에 UUID 경로로 파일을 저장합니다."""

    def __init__(self, base_dir: str | Path) -> None:
        self._base_dir = Path(base_dir).resolve()

    def _resolve_path(self, storage_key: str) -> Path:
        if not storage_key or storage_key.startswith("/") or "\\" in storage_key:
            raise StorageError("invalid_storage_key", "잘못된 파일 저장 경로입니다.")
        candidate = (self._base_dir / storage_key).resolve()
        if not candidate.is_relative_to(self._base_dir) or candidate == self._base_dir:
            raise StorageError("invalid_storage_key", "잘못된 파일 저장 경로입니다.")
        return candidate

    def upload_file(
        self,
        storage_key: str,
        file_obj: BinaryIO,
        *,
        content_type: str,
        max_file_size_bytes: int,
    ) -> int:
        del content_type
        started_at = time.perf_counter()
        target_path = self._resolve_path(storage_key)
        temp_path: Path | None = None
        total_bytes = 0

        try:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            file_obj.seek(0)
            fd, raw_temp = tempfile.mkstemp(dir=target_path.parent, prefix=".upload-")
            temp_path = Path(raw_temp)
            with os.fdopen(fd, "wb") as handle:
                while chunk := file_obj.read(STREAM_CHUNK_BYTES):
                    total_bytes += len(chunk)
                    if total_bytes > max_file_size_bytes:
                        raise StorageFileTooLargeError(
                            code="file_too_large",
                            message="허용된 최대 파일 크기를 초과했습니다.",
                        )
                    handle.write(chunk)
            temp_path.replace(target_path)
            temp_path = None
        except StorageError:
            raise
        except OSError as exc:
            duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
            logger.warning(
                "storage_upload_failed",
                backend=StorageBackend.LOCAL,
                error_code="storage_io_error",
                duration_ms=duration_ms,
            )
            raise StorageError(
                code="storage_io_error",
                message="파일 저장소에 파일을 저장하지 못했습니다.",
            ) from exc
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        logger.info(
            "storage_upload_succeeded",
            backend=StorageBackend.LOCAL,
            file_size_bytes=total_bytes,
            duration_ms=duration_ms,
        )
        return total_bytes

    def get_file_content(
        self,
        storage_key: str,
        *,
        content_type: str,
    ) -> LocalFileContent:
        del content_type
        target_path = self._resolve_path(storage_key)
        if not target_path.is_file():
            raise StorageFileNotFoundError(
                code="file_not_found",
                message="파일을 찾을 수 없습니다.",
            )
        return LocalFileContent(path=target_path)

    def delete_file(self, storage_key: str) -> None:
        target_path = self._resolve_path(storage_key)
        target_path.unlink(missing_ok=True)


def create_file_storage(settings: StorageSettings) -> FileStorage:
    """앱 설정에 따라 로컬 또는 S3 파일 저장소 인스턴스를 생성합니다."""
    if settings.storage_backend == StorageBackend.S3:
        from app.core.storage_s3 import S3FileStorage, create_s3_client

        return S3FileStorage(
            bucket=settings.storage_s3_bucket,
            presigned_url_expires_seconds=settings.storage_s3_presigned_url_expires_seconds,
            client=create_s3_client(settings),
        )
    return LocalFileStorage(settings.storage_local_dir)


@lru_cache
def get_file_storage() -> FileStorage:
    """앱 전역에서 재사용할 공용 파일 저장소 인스턴스를 반환합니다."""
    return create_file_storage(get_settings())
