"""직원 계정과 확장형 업무 직위 마스터 표 정의입니다."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.clock import now
from app.db.base import Base


class RoleCode(StrEnum):
    """문서에 정의된 기본 6개 업무 직위 코드입니다. 시스템 관리자 권한은 users.is_admin으로 분리합니다."""

    TOP_MANAGER = "top_manager"
    TECHNICAL_MANAGER = "technical_manager"
    DEPUTY_TECHNICAL_MANAGER = "deputy_technical_manager"
    QUALITY_MANAGER = "quality_manager"
    DEPUTY_QUALITY_MANAGER = "deputy_quality_manager"
    QUALIFIED_OPERATOR = "qualified_operator"


class Role(Base):
    """업무 직위 마스터 표입니다. 추후 직위 추가 시 마이그레이션 없이 행을 추가해 확장합니다."""

    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now, onupdate=now
    )


class User(Base):
    """직원 계정 표입니다. 삭제 대신 is_active로 중지하고, 가입 직후 role_id는 null입니다."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    role_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(Role.id, ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    is_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    failed_login_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lock_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now, onupdate=now
    )

    role: Mapped[Role | None] = relationship(Role, lazy="select")
