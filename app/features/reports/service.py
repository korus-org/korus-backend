"""보고서 기능의 실제 업무 처리를 둡니다."""

import time
from collections.abc import Sequence

import structlog
from sqlalchemy.orm import Session

from app.ai.ocr.client import ClovaOcrClient
from app.ai.ocr.exceptions import OcrError
from app.ai.ocr.schemas import OcrImageInput, OcrResult
from app.core.config import Settings
from app.features.reports import readings as report_readings
from app.features.reports.schemas import (
    NumericCandidate,
    OcrItemStatus,
    ReadingCreate,
    ReadingResponse,
    ReportOcrBatchResponse,
    ReportOcrField,
    ReportOcrItemResponse,
    ReportOcrPoint,
)

logger = structlog.get_logger(__name__)


def create_ocr_client(settings: Settings) -> ClovaOcrClient:
    """앱 설정으로 CLOVA OCR 클라이언트를 생성합니다."""
    return ClovaOcrClient(
        api_url=settings.clova_ocr_api_url,
        secret_key=settings.clova_ocr_secret_key.get_secret_value(),
        timeout_seconds=settings.clova_ocr_timeout_seconds,
        max_file_size_bytes=settings.ocr_max_file_size_bytes,
    )


def _has_digit(text: str) -> bool:
    """숫자가 포함된 텍스트인지 단순 판별합니다."""
    return any(ch.isdigit() for ch in text)


def _build_item_response(
    filename: str,
    outcome: OcrResult | OcrError,
    *,
    low_confidence_threshold: float,
) -> ReportOcrItemResponse:
    if isinstance(outcome, OcrError):
        return ReportOcrItemResponse(
            filename=filename,
            status=OcrItemStatus.FAILED,
            error_code=outcome.code,
            error_message=outcome.message,
        )

    fields: list[ReportOcrField] = []
    numeric_candidates: list[NumericCandidate] = []
    low_confidence_count = 0

    for raw_field in outcome.fields:
        needs_confirmation = raw_field.confidence < low_confidence_threshold
        if needs_confirmation:
            low_confidence_count += 1

        points = [ReportOcrPoint(x=pt.x, y=pt.y) for pt in raw_field.bounding_poly]
        field = ReportOcrField(
            index=raw_field.index,
            text=raw_field.text,
            confidence=raw_field.confidence,
            needs_confirmation=needs_confirmation,
            line_break=raw_field.line_break,
            bounding_poly=points,
        )
        fields.append(field)

        if _has_digit(raw_field.text):
            numeric_candidates.append(
                NumericCandidate(
                    field_index=raw_field.index,
                    text=raw_field.text,
                    confidence=raw_field.confidence,
                    needs_confirmation=needs_confirmation,
                    bounding_poly=points,
                )
            )

    return ReportOcrItemResponse(
        filename=outcome.filename,
        status=OcrItemStatus.SUCCESS,
        full_text=outcome.full_text,
        average_confidence=outcome.average_confidence,
        image_width=outcome.image_width,
        image_height=outcome.image_height,
        needs_confirmation=low_confidence_count > 0,
        low_confidence_count=low_confidence_count,
        fields=fields,
        numeric_candidates=numeric_candidates,
    )


async def extract_report_ocr(
    images: Sequence[OcrImageInput],
    *,
    settings: Settings,
    ocr_client: ClovaOcrClient | None = None,
) -> ReportOcrBatchResponse:
    """여러 이미지에서 OCR 텍스트와 수치 후보를 추출합니다."""
    if not images:
        raise ValueError("최소 1장 이상의 이미지를 업로드해야 합니다.")

    if len(images) > settings.ocr_max_files_per_request:
        raise ValueError(
            f"한 번에 최대 {settings.ocr_max_files_per_request}장까지만 업로드할 수 있습니다."
        )

    started_at = time.perf_counter()
    client = ocr_client or create_ocr_client(settings)
    outcomes = await client.recognize_images(
        images,
        max_concurrency=settings.ocr_max_concurrency,
    )

    results = [
        _build_item_response(
            image.filename,
            outcome,
            low_confidence_threshold=settings.ocr_low_confidence_threshold,
        )
        for image, outcome in zip(images, outcomes, strict=True)
    ]
    succeeded_count = sum(1 for item in results if item.status == OcrItemStatus.SUCCESS)
    failed_count = len(results) - succeeded_count
    low_confidence_total = sum(item.low_confidence_count for item in results)
    duration_ms = round((time.perf_counter() - started_at) * 1000, 2)

    logger.info(
        "report_ocr_batch_completed",
        total_count=len(results),
        succeeded_count=succeeded_count,
        failed_count=failed_count,
        low_confidence_total=low_confidence_total,
        duration_ms=duration_ms,
    )

    return ReportOcrBatchResponse(
        total_count=len(results),
        succeeded_count=succeeded_count,
        failed_count=failed_count,
        low_confidence_threshold=settings.ocr_low_confidence_threshold,
        results=results,
    )


def replace_readings(
    db: Session, report_id: int, readings: Sequence[ReadingCreate]
) -> list[ReadingResponse] | None:
    """보고서의 확정 측정값을 새 목록으로 전부 바꿉니다."""
    return report_readings.replace_readings(db, report_id, readings)


def list_readings(db: Session, report_id: int) -> list[ReadingResponse] | None:
    """보고서의 확정 측정값을 측정 순번 순서로 가져옵니다."""
    return report_readings.list_readings(db, report_id)
