import pytest
from pydantic import ValidationError

from app.core.settings.storage import StorageBackend, StorageSettings


def test_storage_settings_defaults() -> None:
    settings = StorageSettings(_env_file=None)

    assert settings.storage_backend == StorageBackend.LOCAL
    assert settings.storage_local_dir == "data/uploads"
    assert settings.storage_max_file_size_bytes == 20 * 1024 * 1024
    assert settings.storage_max_request_size_bytes == 21 * 1024 * 1024
    assert settings.storage_s3_presigned_url_expires_seconds == 900


def test_storage_settings_rejects_invalid_presigned_ttl() -> None:
    with pytest.raises(ValidationError):
        StorageSettings(_env_file=None, storage_s3_presigned_url_expires_seconds=10)
