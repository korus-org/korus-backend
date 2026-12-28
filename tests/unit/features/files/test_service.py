import io
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock

import pytest
from sqlalchemy.exc import OperationalError

from app.core.clock import KST
from app.core.config import Settings
from app.core.storage import (
    LocalFileContent,
    LocalFileStorage,
    RedirectFileContent,
    StorageError,
    StorageFileNotFoundError,
)
from app.db.tables.files import StoredFile
from app.features.files import service
from app.features.files.exceptions import (
    FileStorageError,
    FileTooLargeError,
    InvalidFileError,
)

SAMPLE_WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 20


def _fake_db() -> Mock:
    db = Mock()
    db.bind = object()

    def _assign_id(record: StoredFile) -> None:
        if record.id is None:
            record.id = 12

    db.refresh.side_effect = _assign_id
    return db


def test_upload_file_stores_with_uuid_key_and_returns_kst_metadata(
    tmp_path: Path,
) -> None:
    db = _fake_db()
    storage = LocalFileStorage(tmp_path)
    settings = Settings(_env_file=None, storage_max_file_size_mb=1)

    response = service.upload_file(
        db,
        storage,
        filename="한화고객사_시료사진.webp",
        file_obj=io.BytesIO(SAMPLE_WEBP),
        settings=settings,
    )

    assert response.id == 12
    assert response.content_type == "image/webp"
    assert response.file_size_bytes == len(SAMPLE_WEBP)
    assert response.uploaded_by is None
    assert response.created_at.tzinfo == KST

    saved_record: StoredFile = db.add.call_args.args[0]
    assert "한화" not in saved_record.storage_key
    assert saved_record.storage_key.endswith(".webp")
    assert (tmp_path / saved_record.storage_key).is_file()


def test_upload_file_rejects_oversize_file(tmp_path: Path) -> None:
    db = _fake_db()
    storage = LocalFileStorage(tmp_path)
    settings = Settings(_env_file=None, storage_max_file_size_mb=1)
    oversize_webp = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"0" * (1024 * 1024 + 10)

    with pytest.raises(FileTooLargeError):
        service.upload_file(
            db,
            storage,
            filename="huge.webp",
            file_obj=io.BytesIO(oversize_webp),
            settings=settings,
        )

    db.add.assert_not_called()


def test_upload_file_cleans_up_storage_when_db_commit_fails(tmp_path: Path) -> None:
    db = _fake_db()
    db.commit.side_effect = OperationalError("INSERT", {}, Exception("db down"))
    storage = LocalFileStorage(tmp_path)
    settings = Settings(_env_file=None, storage_max_file_size_mb=1)

    with pytest.raises(FileStorageError) as exc_info:
        service.upload_file(
            db,
            storage,
            filename="sample.webp",
            file_obj=io.BytesIO(SAMPLE_WEBP),
            settings=settings,
        )

    assert exc_info.value.code == "database_write_failed"
    db.rollback.assert_called_once()
    saved_record: StoredFile = db.add.call_args.args[0]
    assert not (tmp_path / saved_record.storage_key).exists()


def test_upload_file_rejects_invalid_format_before_touching_storage(
    tmp_path: Path,
) -> None:
    db = _fake_db()
    storage = LocalFileStorage(tmp_path)
    settings = Settings(_env_file=None)

    with pytest.raises(InvalidFileError):
        service.upload_file(
            db,
            storage,
            filename="evil.sh",
            file_obj=io.BytesIO(b"#!/bin/sh"),
            settings=settings,
        )

    db.add.assert_not_called()


def test_get_stored_file_converts_utc_timestamp_to_kst() -> None:
    db = _fake_db()
    db.get.return_value = StoredFile(
        id=7,
        storage_key="2026/12/abc.png",
        content_type="image/png",
        file_size_bytes=512,
        uploaded_by=None,
        created_at=datetime(2026, 12, 26, 11, 30, 0, tzinfo=UTC),
    )

    result = service.get_stored_file(db, 7)

    assert result is not None
    assert result.id == 7
    assert result.created_at.isoformat() == "2026-12-26T20:30:00+09:00"


def test_get_stored_file_returns_none_when_missing() -> None:
    db = _fake_db()
    db.get.return_value = None

    assert service.get_stored_file(db, 999) is None


def test_get_stored_file_content_returns_local_and_redirect_content(
    tmp_path: Path,
) -> None:
    db = _fake_db()
    record = StoredFile(
        id=12,
        storage_key="2026/12/sample.webp",
        content_type="image/webp",
        file_size_bytes=len(SAMPLE_WEBP),
        uploaded_by=None,
        created_at=datetime(2026, 12, 26, 20, 30, 0, tzinfo=KST),
    )
    db.get.return_value = record

    local_storage = LocalFileStorage(tmp_path)
    local_storage.upload_file(
        record.storage_key,
        io.BytesIO(SAMPLE_WEBP),
        content_type="image/webp",
        max_file_size_bytes=1024,
    )
    local_download = service.get_stored_file_content(db, local_storage, 12)
    assert local_download is not None
    assert isinstance(local_download.content, LocalFileContent)
    assert local_download.content_type == "image/webp"

    s3_storage = Mock()
    s3_storage.get_file_content.return_value = RedirectFileContent(
        url="https://s3.example.test/signed"
    )
    s3_download = service.get_stored_file_content(db, s3_storage, 12)
    assert s3_download is not None
    assert s3_download.content == RedirectFileContent(
        url="https://s3.example.test/signed"
    )


def test_get_stored_file_content_returns_none_when_missing_in_storage() -> None:
    db = _fake_db()
    db.get.return_value = StoredFile(
        id=12,
        storage_key="2026/12/missing.webp",
        content_type="image/webp",
        file_size_bytes=100,
        uploaded_by=None,
        created_at=datetime(2026, 12, 26, 20, 30, 0, tzinfo=KST),
    )
    storage = Mock()
    storage.get_file_content.side_effect = StorageFileNotFoundError(
        "file_not_found", "없음"
    )

    assert service.get_stored_file_content(db, storage, 12) is None


def test_get_stored_file_content_raises_storage_error_on_backend_failure() -> None:
    db = _fake_db()
    db.get.return_value = StoredFile(
        id=12,
        storage_key="2026/12/sample.webp",
        content_type="image/webp",
        file_size_bytes=100,
        uploaded_by=None,
        created_at=datetime(2026, 12, 26, 20, 30, 0, tzinfo=KST),
    )
    storage = Mock()
    storage.get_file_content.side_effect = StorageError(
        "storage_s3_presign_error", "연결 실패"
    )

    with pytest.raises(FileStorageError):
        service.get_stored_file_content(db, storage, 12)
