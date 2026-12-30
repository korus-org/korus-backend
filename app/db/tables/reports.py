"""보고서와 사람이 확정한 측정값 표 정의입니다."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.clock import now
from app.db.base import Base
from app.db.tables.files import StoredFile


class Report(Base):
    """측정값과 승인을 묶는 보고서 표입니다. 초안·승인에 필요한 칸은 그 기능을 만들 때 더합니다."""

    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now
    )


class Reading(Base):
    """사람이 원본 사진과 대조해 확정한 측정값 표입니다."""

    __tablename__ = "readings"
    # report_id로 찾고 reading_no로 정렬하는 조회도 이 제약의 인덱스를 씁니다.
    __table_args__ = (UniqueConstraint("report_id", "reading_no"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    report_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(Report.id, ondelete="CASCADE"), nullable=False
    )
    stored_file_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(StoredFile.id, ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    reading_no: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(String(50), nullable=False)
    # 자릿수를 고정하면 10.20이 10.200000으로 바뀌어 사람이 확정한 유효숫자를 잃습니다.
    value: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_modified: Mapped[bool] = mapped_column(Boolean, nullable=False)
    bounding_poly: Mapped[list[dict[str, float]] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    confirmed_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    confirmed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=now
    )
