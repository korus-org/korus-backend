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
    tables = set(inspector.get_table_names())
    assert {"stored_files", "reports", "readings", "roles", "users"} <= tables
    columns = {col["name"] for col in inspector.get_columns("stored_files")}
    assert columns == {
        "id",
        "storage_key",
        "content_type",
        "file_size_bytes",
        "uploaded_by",
        "created_at",
    }
    role_columns = {col["name"] for col in inspector.get_columns("roles")}
    assert role_columns == {
        "id",
        "code",
        "name",
        "description",
        "is_system",
        "is_active",
        "display_order",
        "created_at",
        "updated_at",
    }
    user_columns = {col["name"] for col in inspector.get_columns("users")}
    assert user_columns == {
        "id",
        "username",
        "name",
        "role_id",
        "is_admin",
        "password_hash",
        "is_active",
        "failed_login_count",
        "lock_expires_at",
        "created_at",
        "updated_at",
    }
