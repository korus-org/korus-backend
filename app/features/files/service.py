"""공용 파일 업로드, 메타데이터 조회, 원본 열람 업무 로직입니다."""

import time
import uuid
from dataclasses import dataclass
from typing import BinaryIO

import structlog
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.clock import KST, now
from app.core.config import Settings
from app.core.storage import (
    FileStorage,
    StorageError,
    StorageFileNotFoundError,
    StorageFileTooLargeError,
    StoredFileContent,
)
from app.db.tables.files import StoredFile
from app.features.files.exceptions import (
    FileStorageError,
    FileTooLargeError,
    InvalidFileError,
)
from app.features.files.format import check_file_format
from app.features.files.schemas import StoredFileResponse

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class StoredFileDownload:
    """원본 파일 열람에 필요한 저장소 콘텐츠와 MIME 타입입니다."""

    content: StoredFileContent
    content_type: str


def _to_response(record: StoredFile) -> StoredFileResponse:
    created_at = record.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=KST)
    else:
        created_at = created_at.astimezone(KST)

    return StoredFileResponse(
        id=record.id,
        content_type=record.content_type,
        file_size_bytes=record.file_size_bytes,
        uploaded_by=record.uploaded_by,
        created_at=created_at,
    )


def _create_storage_key(extension: str) -> str:
    """원본 파일명을 쓰지 않고 날짜와 UUID만으로 저장소 키를 생성합니다."""
    current = now()
    return f"{current:%Y/%m}/{uuid.uuid4().hex}.{extension}"


def _check_database_available(db: Session) -> None:
    if db.bind is None:
        raise FileStorageError(
            code="database_disabled",
            message="데이터베이스에 연결할 수 없습니다.",
        )


def upload_file(
    db: Session,
    storage: FileStorage,
    *,
    filename: str | None,
    file_obj: BinaryIO,
    settings: Settings,
    uploaded_by: int | None = None,
) -> StoredFileResponse:
    """파일 형식을 검증한 뒤 저장소와 DB(stored_files)에 저장합니다."""
    started_at = time.perf_counter()

    try:
        checked = check_file_format(filename, file_obj)
    except InvalidFileError as exc:
        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        logger.warning(
            "file_upload_failed",
            error_code=exc.code,
            duration_ms=duration_ms,
        )
        raise

    _check_database_available(db)
    storage_key = _create_storage_key(checked.extension)

    try:
        file_size_bytes = storage.upload_file(
            storage_key,
            file_obj,
            content_type=checked.content_type,
            max_file_size_bytes=settings.storage_max_file_size_bytes,
        )
    except StorageFileTooLargeError as exc:
        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        logger.warning(
            "file_upload_failed",
            error_code=exc.code,
            duration_ms=duration_ms,
        )
        raise FileTooLargeError(
            code=exc.code,
            message=f"파일 크기는 최대 {settings.storage_max_file_size_mb}MB까지만 업로드할 수 있습니다.",
        ) from exc
    except StorageError as exc:
        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        logger.warning(
            "file_upload_failed",
            error_code=exc.code,
            duration_ms=duration_ms,
        )
        raise FileStorageError(
            code=exc.code,
            message="파일 저장소에 파일을 저장하지 못했습니다.",
        ) from exc

    record = StoredFile(
        storage_key=storage_key,
        content_type=checked.content_type,
        file_size_bytes=file_size_bytes,
        uploaded_by=uploaded_by,
        created_at=now(),
    )
    try:
        db.add(record)
        db.commit()
        db.refresh(record)
    except SQLAlchemyError as exc:
        db.rollback()
        # DB 저장에 실패하면 고아 파일이 남지 않도록 저장소에서 정리합니다.
        storage.delete_file(storage_key)
        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        logger.warning(
            "file_upload_failed",
            error_code="database_write_failed",
            duration_ms=duration_ms,
        )
        raise FileStorageError(
            code="database_write_failed",
            message="파일 저장소에 파일을 저장하지 못했습니다.",
        ) from exc

    duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
    logger.info(
        "file_upload_succeeded",
        stored_file_id=record.id,
        content_type=record.content_type,
        file_size_bytes=record.file_size_bytes,
        duration_ms=duration_ms,
    )
    return _to_response(record)


def get_stored_file(db: Session, stored_file_id: int) -> StoredFileResponse | None:
    """저장된 공용 파일의 메타데이터를 조회합니다."""
    _check_database_available(db)
    try:
        record = db.get(StoredFile, stored_file_id)
    except SQLAlchemyError as exc:
        logger.warning(
            "file_lookup_failed",
            stored_file_id=stored_file_id,
            error_code="database_read_failed",
        )
        raise FileStorageError(
            code="database_read_failed",
            message="데이터베이스에 연결할 수 없습니다.",
        ) from exc
    if record is None:
        return None
    return _to_response(record)


def get_stored_file_content(
    db: Session,
    storage: FileStorage,
    stored_file_id: int,
) -> StoredFileDownload | None:
    """저장된 공용 파일의 원본 경로 또는 Presigned URL 정보를 조회합니다."""
    _check_database_available(db)
    try:
        record = db.get(StoredFile, stored_file_id)
    except SQLAlchemyError as exc:
        logger.warning(
            "file_content_lookup_failed",
            stored_file_id=stored_file_id,
            error_code="database_read_failed",
        )
        raise FileStorageError(
            code="database_read_failed",
            message="데이터베이스에 연결할 수 없습니다.",
        ) from exc
    if record is None:
        return None

    try:
        content = storage.get_file_content(
            record.storage_key,
            content_type=record.content_type,
        )
    except StorageFileNotFoundError:
        logger.warning(
            "file_content_missing_in_storage",
            stored_file_id=stored_file_id,
            error_code="file_not_found",
        )
        return None
    except StorageError as exc:
        logger.warning(
            "file_content_lookup_failed",
            stored_file_id=stored_file_id,
            error_code=exc.code,
        )
        raise FileStorageError(
            code=exc.code,
            message="파일 저장소에 연결할 수 없습니다.",
        ) from exc

    return StoredFileDownload(content=content, content_type=record.content_type)
