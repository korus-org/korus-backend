from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

from app.db.base import Base
from app.db.tables.auth import Role, User
from app.db.tables.files import StoredFile

ROOT = Path(__file__).resolve().parents[3]


def test_alembic_has_single_head() -> None:
    """팀원 동시 마이그레이션으로 head가 갈라지면 CI에서 바로 잡습니다."""
    alembic_config = Config(str(ROOT / "alembic.ini"))
    script = ScriptDirectory.from_config(alembic_config)

    assert len(script.get_heads()) == 1


def test_alembic_config_is_ascii_for_korean_windows() -> None:
    """Alembic은 설정을 OS 인코딩으로 읽어서, 한글이 있으면 한글 Windows에서 멈춥니다."""
    assert (ROOT / "alembic.ini").read_bytes().isascii()


def test_stored_file_table_metadata_matches_spec() -> None:
    table = Base.metadata.tables["stored_files"]
    column_names = set(table.columns.keys())

    assert StoredFile.__tablename__ == "stored_files"
    assert column_names == {
        "id",
        "storage_key",
        "content_type",
        "file_size_bytes",
        "uploaded_by",
        "created_at",
    }
    assert table.c.storage_key.unique is True
    assert table.c.uploaded_by.nullable is True
    assert table.c.created_at.type.timezone is True


def test_roles_and_users_table_metadata_matches_spec() -> None:
    roles_table = Base.metadata.tables["roles"]
    users_table = Base.metadata.tables["users"]

    assert Role.__tablename__ == "roles"
    assert set(roles_table.columns.keys()) == {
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
    assert roles_table.c.code.unique is True
    assert roles_table.c.name.unique is True
    assert roles_table.c.created_at.type.timezone is True
    assert roles_table.c.updated_at.type.timezone is True

    assert User.__tablename__ == "users"
    assert set(users_table.columns.keys()) == {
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
    assert users_table.c.username.unique is True
    assert users_table.c.role_id.nullable is True
    assert users_table.c.is_admin.nullable is False
    assert users_table.c.lock_expires_at.type.timezone is True
    role_fks = list(users_table.c.role_id.foreign_keys)
    assert len(role_fks) == 1
    assert role_fks[0].target_fullname == "roles.id"
    assert role_fks[0].ondelete == "RESTRICT"
