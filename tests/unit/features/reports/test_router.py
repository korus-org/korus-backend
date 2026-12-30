import asyncio
from io import BytesIO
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


def test_upload_is_passed_unread_and_service_validation_returns_400(
    monkeypatch: pytest.MonkeyPatch, ocr_settings: Settings
) -> None:
    upload = create_autospec(UploadFile, instance=True)
    upload.filename = None
    upload.file = BytesIO(JPEG_BYTES)
    client = create_autospec(ClovaOcrClient, instance=True)
    extract = AsyncMock(side_effect=ValueError("이미지를 확인해 주세요."))
    monkeypatch.setattr(service, "extract_report_ocr", extract)

    with pytest.raises(HTTPException) as caught:
        asyncio.run(router.extract_report_ocr([upload], ocr_settings, client))

    assert caught.value.status_code == 400
    assert caught.value.detail == "이미지를 확인해 주세요."
    # 큰 사진이 메모리에 올라가지 않도록 내용을 읽지 않고 파일째 넘깁니다.
    upload.read.assert_not_awaited()
    extract.assert_awaited_once_with(
        [OcrImageInput(filename="unnamed", file=upload.file)],
        settings=ocr_settings,
        ocr_client=client,
    )
