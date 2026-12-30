"""Alembic 마이그레이션 실행 환경입니다."""

import importlib
import pkgutil
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

import app.db.tables as tables_package
from app.core.config import get_settings
from app.db.base import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def load_table_modules() -> None:
    """app/db/tables 아래의 모든 표 모듈을 불러와 Base.metadata에 등록합니다."""
    for module_info in pkgutil.iter_modules(tables_package.__path__):
        if module_info.name.startswith("_"):
            continue
        importlib.import_module(f"{tables_package.__name__}.{module_info.name}")


def get_database_url() -> str:
    """Alembic 설정 또는 앱 환경변수에서 PostgreSQL 접속 주소를 읽습니다."""
    configured_url = config.get_main_option("sqlalchemy.url")
    if configured_url:
        return configured_url

    url = get_settings().database_url.get_secret_value()
    if not url:
        raise RuntimeError(
            "DATABASE_URL이 비어 있어 마이그레이션을 실행할 수 없습니다."
        )
    return url


load_table_modules()
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """DB에 직접 연결하지 않고 SQL 스크립트만 생성할 때 실행합니다."""
    context.configure(
        url=get_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """PostgreSQL에 연결해 마이그레이션을 실행합니다."""
    connectable = create_engine(
        get_database_url(),
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()

    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
