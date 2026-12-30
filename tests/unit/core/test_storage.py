import io
from pathlib import Path
from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError

from app.core.settings.storage import StorageBackend, StorageSettings
from app.core.storage import (
    LocalFileContent,
    LocalFileStorage,
    RedirectFileContent,
    StorageConfigError,
    StorageError,
    StorageFileNotFoundError,
    StorageFileTooLargeError,
    create_file_storage,
)
from app.core.storage_s3 import S3FileStorage


def test_local_storage_uploads_reads_and_deletes_file(tmp_path: Path) -> None:
    storage = LocalFileStorage(tmp_path)
    payload = b"hello-korus-file"

    size = storage.upload_file(
        "2026/12/sample.bin",
        io.BytesIO(payload),
        content_type="application/octet-stream",
        max_file_size_bytes=1024,
    )

    assert size == len(payload)
    content = storage.get_file_content(
        "2026/12/sample.bin",
        content_type="application/octet-stream",
    )
    assert isinstance(content, LocalFileContent)
    assert content.path.read_bytes() == payload

    storage.delete_file("2026/12/sample.bin")
    with pytest.raises(StorageFileNotFoundError):
        storage.get_file_content(
            "2026/12/sample.bin",
            content_type="application/octet-stream",
        )


def test_local_storage_rejects_oversize_file_and_cleans_up_temp(
    tmp_path: Path,
) -> None:
    storage = LocalFileStorage(tmp_path)

    with pytest.raises(StorageFileTooLargeError):
        storage.upload_file(
            "2026/12/too-big.bin",
            io.BytesIO(b"a" * 20),
            content_type="application/octet-stream",
            max_file_size_bytes=10,
        )

    assert list((tmp_path / "2026" / "12").iterdir()) == []


@pytest.mark.parametrize("bad_key", ["../escape.txt", "/etc/passwd", "a\\b.txt", ""])
def test_local_storage_rejects_path_traversal(tmp_path: Path, bad_key: str) -> None:
    storage = LocalFileStorage(tmp_path)

    with pytest.raises(StorageError) as exc_info:
        storage.get_file_content(bad_key, content_type="application/octet-stream")

    assert exc_info.value.code == "invalid_storage_key"


def test_s3_storage_requires_bucket() -> None:
    with pytest.raises(StorageConfigError):
        S3FileStorage(bucket="", presigned_url_expires_seconds=900, client=Mock())


def test_s3_storage_uploads_and_generates_presigned_url() -> None:
    client = Mock()
    client.generate_presigned_url.return_value = "https://s3.example.test/signed"
    storage = S3FileStorage(
        bucket="korus-files",
        presigned_url_expires_seconds=900,
        client=client,
    )

    size = storage.upload_file(
        "2026/12/sample.webp",
        io.BytesIO(b"RIFF1234WEBP"),
        content_type="image/webp",
        max_file_size_bytes=1024,
    )
    content = storage.get_file_content(
        "2026/12/sample.webp",
        content_type="image/webp",
    )

    assert size == 12
    client.upload_fileobj.assert_called_once()
    assert client.upload_fileobj.call_args.kwargs["ExtraArgs"] == {
        "ContentType": "image/webp"
    }
    client.head_object.assert_called_once_with(
        Bucket="korus-files",
        Key="2026/12/sample.webp",
    )
    client.generate_presigned_url.assert_called_once_with(
        "get_object",
        Params={
            "Bucket": "korus-files",
            "Key": "2026/12/sample.webp",
            "ResponseContentType": "image/webp",
        },
        ExpiresIn=900,
    )
    assert content == RedirectFileContent(url="https://s3.example.test/signed")


def test_s3_storage_rejects_oversize_before_calling_upload() -> None:
    client = Mock()
    storage = S3FileStorage(
        bucket="korus-files",
        presigned_url_expires_seconds=900,
        client=client,
    )

    with pytest.raises(StorageFileTooLargeError):
        storage.upload_file(
            "2026/12/too-big.bin",
            io.BytesIO(b"x" * 11),
            content_type="application/octet-stream",
            max_file_size_bytes=10,
        )

    client.upload_fileobj.assert_not_called()


def test_s3_storage_maps_404_head_object_to_not_found() -> None:
    client = Mock()
    client.head_object.side_effect = ClientError(
        {"Error": {"Code": "404", "Message": "Not Found"}},
        "HeadObject",
    )
    storage = S3FileStorage(
        bucket="korus-files",
        presigned_url_expires_seconds=900,
        client=client,
    )

    with pytest.raises(StorageFileNotFoundError):
        storage.get_file_content("2026/12/missing.webp", content_type="image/webp")


def test_s3_storage_maps_upload_client_error_to_storage_error() -> None:
    client = Mock()
    client.upload_fileobj.side_effect = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "Denied"}},
        "PutObject",
    )
    storage = S3FileStorage(
        bucket="korus-files",
        presigned_url_expires_seconds=900,
        client=client,
    )

    with pytest.raises(StorageError) as exc_info:
        storage.upload_file(
            "2026/12/sample.webp",
            io.BytesIO(b"abc"),
            content_type="image/webp",
            max_file_size_bytes=1024,
        )

    assert exc_info.value.code == "storage_s3_upload_error"


def test_create_file_storage_selects_local_by_default(tmp_path: Path) -> None:
    settings = StorageSettings(
        _env_file=None,
        storage_backend=StorageBackend.LOCAL,
        storage_local_dir=str(tmp_path),
    )

    storage = create_file_storage(settings)

    assert isinstance(storage, LocalFileStorage)
