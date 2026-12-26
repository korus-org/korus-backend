import asyncio
from unittest.mock import AsyncMock, create_autospec

import pytest
from fastapi import HTTPException, UploadFile

from app.ai.ocr.client import ClovaOcrClient
from app.ai.ocr.schemas import OcrImageInput
from app.core.config import Settings
from app.features.reports import router, service
from tests.ocr_samples import JPEG_BYTES


def test_empty_file_list_is_rejected_before_recognition(ocr_settings: Settings) -> None:
    client = create_autospec(ClovaOcrClient, instance=True)

    with pytest.raises(HTTPException) as caught:
        asyncio.run(router.extract_report_ocr([], ocr_settings, client))

    assert caught.value.status_code == 400
    assert "최소 1장" in caught.value.detail
    client.recognize_images.assert_not_awaited()


def test_upload_read_is_bounded_and_service_validation_returns_400(
    monkeypatch: pytest.MonkeyPatch, ocr_settings: Settings
) -> None:
    upload = create_autospec(UploadFile, instance=True)
    upload.filename = None
    upload.read.return_value = JPEG_BYTES
    client = create_autospec(ClovaOcrClient, instance=True)
    extract = AsyncMock(side_effect=ValueError("이미지를 확인해 주세요."))
    monkeypatch.setattr(service, "extract_report_ocr", extract)

    with pytest.raises(HTTPException) as caught:
        asyncio.run(router.extract_report_ocr([upload], ocr_settings, client))

    assert caught.value.status_code == 400
    assert caught.value.detail == "이미지를 확인해 주세요."
    upload.read.assert_awaited_once_with(ocr_settings.ocr_max_file_size_bytes + 1)
    upload.close.assert_awaited_once()
    extract.assert_awaited_once_with(
        [OcrImageInput(filename="unnamed", content=JPEG_BYTES)],
        settings=ocr_settings,
        ocr_client=client,
    )


def test_failed_upload_read_closes_file_and_skips_recognition(
    ocr_settings: Settings,
) -> None:
    upload = create_autospec(UploadFile, instance=True)
    upload.read.side_effect = OSError("read failed")
    client = create_autospec(ClovaOcrClient, instance=True)

    with pytest.raises(OSError, match="read failed"):
        asyncio.run(router.extract_report_ocr([upload], ocr_settings, client))

    upload.close.assert_awaited_once()
    client.recognize_images.assert_not_awaited()
