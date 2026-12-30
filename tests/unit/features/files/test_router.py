from collections.abc import Iterator
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.storage import (
    FileStorage,
    LocalFileStorage,
    RedirectFileContent,
    StorageError,
    get_file_storage,
)
from app.db.session import get_db
from app.db.tables.files import StoredFile
from app.main import app

SAMPLE_WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 20
SAMPLE_PDF = b"%PDF-1.7\n%korus-test\n"


class _InMemoryFileSession:
    """라우터 단위 테스트에서 DB 연결 없이 StoredFile 행을 보관합니다."""

    def __init__(self) -> None:
        self.bind = object()
        self._seq = 0
        self._rows: dict[int, StoredFile] = {}

    def add(self, record: StoredFile) -> None:
        self._seq += 1
        record.id = self._seq
        self._rows[record.id] = record

    def commit(self) -> None:
        return None

    def refresh(self, record: StoredFile) -> None:
        del record

    def rollback(self) -> None:
        return None

    def get(self, model: type[StoredFile], record_id: int) -> StoredFile | None:
        del model
        return self._rows.get(record_id)


def _override_client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    db: _InMemoryFileSession,
    storage: FileStorage,
    settings: Settings,
) -> Iterator[TestClient]:
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
    monkeypatch.setitem(app.dependency_overrides, get_file_storage, lambda: storage)
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: settings)
    with TestClient(app) as client:
        yield client


def test_upload_get_metadata_and_stream_local_content(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    db = _InMemoryFileSession()
    storage = LocalFileStorage(tmp_path)
    settings = Settings(_env_file=None, storage_max_file_size_mb=5)

    for client in _override_client(
        monkeypatch, db=db, storage=storage, settings=settings
    ):
        upload_res = client.post(
            "/api/v1/files",
            files={"file": ("secret_customer_sem.webp", SAMPLE_WEBP, "image/webp")},
        )
        assert upload_res.status_code == 201
        body = upload_res.json()
        assert set(body.keys()) == {
            "id",
            "content_type",
            "file_size_bytes",
            "uploaded_by",
            "created_at",
        }
        assert body["id"] == 1
        assert body["content_type"] == "image/webp"
        assert body["file_size_bytes"] == len(SAMPLE_WEBP)
        assert body["uploaded_by"] is None
        assert body["created_at"].endswith("+09:00")

        meta_res = client.get("/api/v1/files/1")
        assert meta_res.status_code == 200
        assert meta_res.json() == body

        content_res = client.get("/api/v1/files/1/content")
        assert content_res.status_code == 200
        assert content_res.headers["content-type"] == "image/webp"
        assert content_res.content == SAMPLE_WEBP


def test_content_endpoint_redirects_on_s3_storage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _InMemoryFileSession()
    storage = Mock()
    storage.upload_file.return_value = len(SAMPLE_PDF)
    storage.get_file_content.return_value = RedirectFileContent(
        url="https://s3.example.test/korus/2026/12/file.pdf?signature=ok"
    )
    settings = Settings(_env_file=None)

    for client in _override_client(
        monkeypatch, db=db, storage=storage, settings=settings
    ):
        upload_res = client.post(
            "/api/v1/files",
            files={"file": ("regulation.pdf", SAMPLE_PDF, "application/pdf")},
        )
        assert upload_res.status_code == 201

        content_res = client.get("/api/v1/files/1/content", follow_redirects=False)
        assert content_res.status_code == 307
        assert (
            content_res.headers["location"]
            == "https://s3.example.test/korus/2026/12/file.pdf?signature=ok"
        )


def test_upload_rejects_invalid_and_empty_files_with_400(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    db = _InMemoryFileSession()
    storage = LocalFileStorage(tmp_path)
    settings = Settings(_env_file=None)

    for client in _override_client(
        monkeypatch, db=db, storage=storage, settings=settings
    ):
        empty_res = client.post(
            "/api/v1/files",
            files={"file": ("empty.png", b"", "image/png")},
        )
        assert empty_res.status_code == 400
        assert "빈 파일" in empty_res.json()["detail"]

        bad_res = client.post(
            "/api/v1/files",
            files={"file": ("malware.exe", b"MZ1234", "application/octet-stream")},
        )
        assert bad_res.status_code == 400
        assert bad_res.json() == {"detail": "허용되지 않는 파일 형식입니다."}


def test_upload_returns_503_when_storage_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _InMemoryFileSession()
    storage = Mock()
    storage.upload_file.side_effect = StorageError(
        "storage_s3_upload_error", "파일 저장소에 파일을 저장하지 못했습니다."
    )
    settings = Settings(_env_file=None)

    for client in _override_client(
        monkeypatch, db=db, storage=storage, settings=settings
    ):
        response = client.post(
            "/api/v1/files",
            files={"file": ("sem.webp", SAMPLE_WEBP, "image/webp")},
        )
        assert response.status_code == 503
        assert response.json() == {
            "detail": "파일 저장소에 파일을 저장하지 못했습니다."
        }


def test_get_endpoints_return_404_when_file_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    db = _InMemoryFileSession()
    storage = LocalFileStorage(tmp_path)
    settings = Settings(_env_file=None)

    for client in _override_client(
        monkeypatch, db=db, storage=storage, settings=settings
    ):
        assert client.get("/api/v1/files/999").status_code == 404
        assert client.get("/api/v1/files/999/content").status_code == 404


def test_upload_rejects_oversize_request_body_before_reading() -> None:
    settings = get_settings()
    response = TestClient(app).post(
        "/api/v1/files",
        headers={
            "Content-Type": "multipart/form-data; boundary=korus",
            "Content-Length": str(settings.storage_max_request_size_bytes + 1),
        },
    )

    assert response.status_code == 400
    assert "너무 큽니다" in response.json()["detail"]
