import time
from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

import structlog
from fastapi import Depends
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

logger = structlog.get_logger(__name__)


@lru_cache
def get_engine() -> Engine:
    """PostgreSQL SQLAlchemy 엔진을 지연 생성해 반환합니다."""
    settings = get_settings()
    return create_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        connect_args={"connect_timeout": settings.db_connect_timeout_seconds},
        echo=settings.db_echo,
        # DB 오류 메시지와 SQL 로그에 입력값(의뢰자 정보 등)이 붙지 않게 합니다.
        hide_parameters=True,
    )


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    """요청별 DB 세션을 만드는 팩토리를 반환합니다."""
    # DB를 쓰지 않는 환경에서는 연결 없는 세션을 만듭니다. 이 세션으로 조회하면 SQLAlchemyError가 납니다.
    is_database_enabled = get_settings().is_database_enabled
    return sessionmaker(
        bind=get_engine() if is_database_enabled else None,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def get_db() -> Iterator[Session]:
    """FastAPI 요청마다 DB 세션을 열고 응답 후 닫습니다."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


DbSession = Annotated[Session, Depends(get_db)]


def check_db_connection(db: Session) -> bool:
    """PostgreSQL 연결을 확인하고 pgvector 확장 활성화 여부를 돌려줍니다."""
    started_at = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        row = db.execute(
            text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
        ).first()
    except SQLAlchemyError as exc:
        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        # 접속 URL과 비밀번호가 로그에 남지 않도록 예외 종류만 기록합니다.
        logger.warning(
            "db_health_check_failed",
            duration_ms=duration_ms,
            error_type=type(exc).__name__,
        )
        raise

    is_pgvector_enabled = row is not None
    duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
    logger.info(
        "db_health_check_succeeded",
        duration_ms=duration_ms,
        is_pgvector_enabled=is_pgvector_enabled,
    )
    return is_pgvector_enabled


def close_engine() -> None:
    """앱 종료 시 열려 있는 DB 커넥션 풀을 정리합니다."""
    if get_engine.cache_info().currsize > 0:
        get_engine().dispose()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
