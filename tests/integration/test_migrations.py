import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.db.session import close_engine, get_engine

ROOT = Path(__file__).resolve().parents[2]

pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(
        os.getenv("RUN_DB_TESTS") != "1",
        reason="실제 PostgreSQL 컨테이너가 켜진 상태에서 RUN_DB_TESTS=1로 실행합니다.",
    ),
]


def test_alembic_upgrade_and_check_with_real_postgresql() -> None:
    close_engine()
    alembic_config = Config(str(ROOT / "alembic.ini"))

    command.upgrade(alembic_config, "head")
    command.check(alembic_config)

    inspector = inspect(get_engine())
    assert "stored_files" in inspector.get_table_names()
    columns = {col["name"] for col in inspector.get_columns("stored_files")}
    assert columns == {
        "id",
        "storage_key",
        "content_type",
        "file_size_bytes",
        "uploaded_by",
        "created_at",
    }
