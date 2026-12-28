import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.core.storage import LocalFileStorage, get_file_storage
from app.db.session import close_engine, get_session_factory
from app.db.tables.files import StoredFile
from app.main import app

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 32

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        os.getenv("RUN_DB_TESTS") != "1",
        reason="실제 PostgreSQL 컨테이너가 켜진 상태에서 RUN_DB_TESTS=1로 실행합니다.",
    ),
]


def test_files_api_roundtrip_with_real_postgresql(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    close_engine()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")

    storage = LocalFileStorage(tmp_path)
    monkeypatch.setitem(app.dependency_overrides, get_file_storage, lambda: storage)

    created_id: int | None = None
    try:
        with TestClient(app) as client:
            upload_res = client.post(
                "/api/v1/files",
                files={"file": ("sem_sample.webp", SAMPLE_WEBP, "image/webp")},
            )
            assert upload_res.status_code == 201
            created = upload_res.json()
            created_id = created["id"]
            assert created["content_type"] == "image/webp"
            assert created["file_size_bytes"] == len(SAMPLE_WEBP)

            meta_res = client.get(f"/api/v1/files/{created_id}")
            assert meta_res.status_code == 200
            assert meta_res.json() == created

            content_res = client.get(f"/api/v1/files/{created_id}/content")
            assert content_res.status_code == 200
            assert content_res.headers["content-type"] == "image/webp"
            assert content_res.content == SAMPLE_WEBP
    finally:
        if created_id is not None:
            session = get_session_factory()()
            try:
                session.execute(delete(StoredFile).where(StoredFile.id == created_id))
                session.commit()
            finally:
                session.close()
