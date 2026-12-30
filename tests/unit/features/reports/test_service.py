import asyncio
from io import BytesIO
from unittest.mock import create_autospec

import pytest

from app.ai.ocr.client import ClovaOcrClient
from app.ai.ocr.exceptions import OcrError
from app.ai.ocr.schemas import OcrField, OcrImageInput, OcrPoint, OcrResult
from app.core.config import Settings
from app.features.reports import service
from app.features.reports.schemas import OcrItemStatus
from tests.ocr_samples import JPEG_BYTES


@pytest.mark.parametrize(("count", "message"), [(0, "최소 1장"), (3, "최대 2장")])
def test_invalid_batch_size_skips_recognition(
    count: int, message: str, ocr_settings: Settings
) -> None:
    ocr_settings.ocr_max_files_per_request = 2
    images = [
        OcrImageInput(filename=f"{n}.jpg", file=BytesIO(JPEG_BYTES))
        for n in range(count)
    ]
    client = create_autospec(ClovaOcrClient, instance=True)

    with pytest.raises(ValueError, match=message):
        asyncio.run(
            service.extract_report_ocr(images, settings=ocr_settings, ocr_client=client)
        )

    client.recognize_images.assert_not_awaited()


def test_review_threshold_applies_to_each_field_and_preserves_candidate_locations(
    ocr_settings: Settings,
) -> None:
    ocr_settings.ocr_low_confidence_threshold = 0.9
    images = [
        OcrImageInput(filename="first.jpg", file=BytesIO(JPEG_BYTES)),
        OcrImageInput(filename="second.jpg", file=BytesIO(JPEG_BYTES)),
    ]
    client = create_autospec(ClovaOcrClient, instance=True)
    client.recognize_images.return_value = [
        OcrResult(
            filename="first.jpg",
            full_text="두께 2.100 μm\nWD10",
            average_confidence=0.8633,
            fields=[
                OcrField(index=0, text="두께", confidence=0.8),
                OcrField(
                    index=2,
                    text="2.100 μm",
                    confidence=0.9,
                    line_break=True,
                    bounding_poly=[OcrPoint(x=10.5, y=3)],
                ),
                OcrField(index=3, text="WD10", confidence=0.89),
            ],
        ),
        OcrError("인식 실패", code="recognition_failed"),
    ]

    batch = asyncio.run(
        service.extract_report_ocr(images, settings=ocr_settings, ocr_client=client)
    )

    client.recognize_images.assert_awaited_once_with(images, max_concurrency=3)
    assert (batch.total_count, batch.succeeded_count, batch.failed_count) == (2, 1, 1)
    assert batch.low_confidence_threshold == 0.9
    item, failed = batch.results
    assert item.status == OcrItemStatus.SUCCESS
    assert item.needs_confirmation and item.low_confidence_count == 2
    assert [field.needs_confirmation for field in item.fields] == [True, False, True]
    assert item.fields[1].line_break
    first, second = item.numeric_candidates
    assert (first.field_index, first.text, first.confidence) == (2, "2.100 μm", 0.9)
    assert not first.needs_confirmation
    assert first.bounding_poly == item.fields[1].bounding_poly
    assert [(p.x, p.y) for p in first.bounding_poly] == [(10.5, 3)]
    assert (second.field_index, second.text, second.needs_confirmation) == (
        3,
        "WD10",
        True,
    )
    assert failed.filename == "second.jpg"
    assert failed.status == OcrItemStatus.FAILED
    assert (failed.error_code, failed.error_message) == (
        "recognition_failed",
        "인식 실패",
    )
    assert failed.fields == failed.numeric_candidates == []
    assert not failed.needs_confirmation
