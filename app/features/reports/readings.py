"""사람이 확정한 측정값의 검사, 전체 교체 저장, 조회를 처리합니다."""

import re
import time
from collections.abc import Sequence
from decimal import Decimal

import structlog
from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.clock import KST, now
from app.db.tables.reports import Reading, Report
from app.features.files import service as files_service
from app.features.files.exceptions import FileStorageError
from app.features.reports.exceptions import (
    InvalidReadingError,
    ReadingFileNotFoundError,
    ReportDatabaseError,
    ReportError,
)
from app.features.reports.schemas import ReadingCreate, ReadingPoint, ReadingResponse

logger = structlog.get_logger(__name__)

# Decimal()은 "1_000", "NaN", 전각 숫자도 받아들이므로 평범한 소수 표기만 통과시킵니다.
READING_VALUE_PATTERN = re.compile(r"-?[0-9]{1,12}(\.[0-9]{1,6})?")
POINT_DECIMAL_PLACES = 6


def _parse_value(reading: ReadingCreate) -> Decimal:
    text = str(reading.value).strip()
    if not READING_VALUE_PATTERN.fullmatch(text):
        raise InvalidReadingError(
            "invalid_reading_value",
            f"{reading.reading_no}번 측정값은 정수 12자리, 소수 6자리 이내의 숫자여야 합니다.",
        )
    return Decimal(text)


def _normalize_bounding_poly(reading: ReadingCreate) -> list[dict[str, float]] | None:
    """좌표를 0.0~1.0 비율로 바꿉니다."""
    width, height = reading.image_width, reading.image_height
    if (width is None) != (height is None):
        raise InvalidReadingError(
            "invalid_image_size", "사진의 가로와 세로 크기는 함께 보내야 합니다."
        )
    if width is not None and height is not None and (width <= 0 or height <= 0):
        raise InvalidReadingError(
            "invalid_image_size", "사진의 가로와 세로 크기는 1 이상이어야 합니다."
        )
    if not reading.bounding_poly:
        return None

    points: list[dict[str, float]] = []
    for point in reading.bounding_poly:
        if width is not None and height is not None:
            # 사진 가장자리의 글자는 OCR 좌표가 사진 밖으로 조금 나갈 수 있어 경계에 맞춥니다.
            x = min(max(point.x / width, 0.0), 1.0)
            y = min(max(point.y / height, 0.0), 1.0)
        elif 0 <= point.x <= 1 and 0 <= point.y <= 1:
            x, y = point.x, point.y
        else:
            raise InvalidReadingError(
                "invalid_bounding_poly",
                "픽셀 좌표를 보낼 때는 사진의 가로와 세로 크기를 함께 보내야 합니다.",
            )
        points.append(
            {"x": round(x, POINT_DECIMAL_PLACES), "y": round(y, POINT_DECIMAL_PLACES)}
        )
    return points


def _build_records(report_id: int, readings: Sequence[ReadingCreate]) -> list[Reading]:
    if not readings:
        raise InvalidReadingError(
            "empty_readings", "확정 측정값을 1개 이상 보내야 합니다."
        )
    reading_nos = [reading.reading_no for reading in readings]
    if min(reading_nos) < 1:
        raise InvalidReadingError(
            "invalid_reading_no", "측정 순번은 1 이상이어야 합니다."
        )
    if len(set(reading_nos)) != len(reading_nos):
        raise InvalidReadingError("duplicate_reading_no", "측정 순번이 중복되었습니다.")

    confirmed_at = now()
    return [
        Reading(
            report_id=report_id,
            stored_file_id=reading.stored_file_id,
            reading_no=reading.reading_no,
            label=reading.label,
            value=_parse_value(reading),
            unit=reading.unit,
            raw_text=reading.raw_text,
            confidence=reading.confidence,
            is_modified=reading.is_modified,
            bounding_poly=_normalize_bounding_poly(reading),
            confirmed_at=confirmed_at,
        )
        for reading in sorted(readings, key=lambda item: item.reading_no)
    ]


def _check_stored_files(db: Session, readings: Sequence[ReadingCreate]) -> None:
    stored_file_ids = {
        reading.stored_file_id
        for reading in readings
        if reading.stored_file_id is not None
    }
    for stored_file_id in sorted(stored_file_ids):
        if files_service.get_stored_file(db, stored_file_id) is None:
            raise ReadingFileNotFoundError(
                "stored_file_not_found", f"{stored_file_id}번 파일을 찾을 수 없습니다."
            )


def _to_response(record: Reading) -> ReadingResponse:
    points = record.bounding_poly
    return ReadingResponse(
        id=record.id,
        report_id=record.report_id,
        stored_file_id=record.stored_file_id,
        reading_no=record.reading_no,
        label=record.label,
        value=f"{record.value:f}",
        unit=record.unit,
        raw_text=record.raw_text,
        confidence=record.confidence,
        is_modified=record.is_modified,
        bounding_poly=(
            None if points is None else [ReadingPoint(**point) for point in points]
        ),
        confirmed_by=record.confirmed_by,
        confirmed_at=record.confirmed_at.astimezone(KST),
    )


def replace_readings(
    db: Session, report_id: int, readings: Sequence[ReadingCreate]
) -> list[ReadingResponse] | None:
    """보고서의 기존 측정값을 새 목록으로 한 트랜잭션 안에서 바꿉니다."""
    started_at = time.perf_counter()
    try:
        records = _build_records(report_id, readings)
        # 같은 보고서를 동시에 저장해도 두 목록이 섞이지 않도록 보고서 행을 잠급니다.
        report = db.scalar(
            select(Report).where(Report.id == report_id).with_for_update()
        )
        if report is None:
            db.rollback()
            return None
        _check_stored_files(db, readings)
        db.execute(delete(Reading).where(Reading.report_id == report_id))
        db.add_all(records)
        db.flush()
        responses = [_to_response(record) for record in records]
        db.commit()
    except (SQLAlchemyError, FileStorageError, ReportError) as exc:
        db.rollback()
        is_report_error = isinstance(exc, ReportError)
        logger.warning(
            "report_readings_save_failed",
            report_id=report_id,
            error_code=exc.code if is_report_error else "database_write_failed",
            duration_ms=round((time.perf_counter() - started_at) * 1000, 2),
        )
        if is_report_error:
            raise
        raise ReportDatabaseError(
            "database_write_failed", "측정값을 데이터베이스에 저장하지 못했습니다."
        ) from exc

    logger.info(
        "report_readings_save_succeeded",
        report_id=report_id,
        reading_count=len(responses),
        modified_count=sum(reading.is_modified for reading in responses),
        duration_ms=round((time.perf_counter() - started_at) * 1000, 2),
    )
    return responses


def list_readings(db: Session, report_id: int) -> list[ReadingResponse] | None:
    """보고서의 확정 측정값을 측정 순번 순서로 가져옵니다."""
    try:
        if db.get(Report, report_id) is None:
            return None
        records = db.scalars(
            select(Reading)
            .where(Reading.report_id == report_id)
            .order_by(Reading.reading_no)
        ).all()
    except SQLAlchemyError as exc:
        logger.warning(
            "report_readings_lookup_failed",
            report_id=report_id,
            error_code="database_read_failed",
        )
        raise ReportDatabaseError(
            "database_read_failed", "데이터베이스에 연결할 수 없습니다."
        ) from exc
    return [_to_response(record) for record in records]
