from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from app.ai.ocr.client import ClovaOcrClient
from app.ai.ocr.exceptions import OcrConfigError
from app.ai.ocr.schemas import OcrImageInput
from app.core.config import Settings, get_settings
from app.features.reports import service
from app.features.reports.schemas import ReportOcrBatchResponse

router = APIRouter(prefix="/reports", tags=["보고서"])


def get_ocr_client(
    settings: Annotated[Settings, Depends(get_settings)],
) -> ClovaOcrClient:
    return service.create_ocr_client(settings)


@router.post(
    "/ocr",
    summary="SEM 시료 사진 OCR 추출",
    description=(
        "1장 이상의 SEM 시료 사진(JPG, PNG, TIFF)을 받아 CLOVA OCR로 텍스트와 수치 후보를 "
        "추출합니다. 사진에서 읽은 값은 사람이 원본과 대조해 검토한 뒤 확정 저장에 사용합니다."
    ),
)
async def extract_report_ocr(
    files: Annotated[
        list[UploadFile],
        File(description="OCR을 수행할 이미지 목록 (JPG, PNG, TIFF, 최대 10장)"),
    ],
    settings: Annotated[Settings, Depends(get_settings)],
    ocr_client: Annotated[ClovaOcrClient, Depends(get_ocr_client)],
) -> ReportOcrBatchResponse:
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="최소 1장 이상의 이미지를 업로드해야 합니다.",
        )

    if len(files) > settings.ocr_max_files_per_request:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"한 번에 최대 {settings.ocr_max_files_per_request}장까지만 업로드할 수 있습니다.",
        )

    # 1GiB 서버 메모리를 보호하기 위해 1장당 최대 허용 크기 + 1바이트까지만 읽습니다.
    max_read_bytes = settings.ocr_max_file_size_bytes + 1
    images: list[OcrImageInput] = []
    for upload in files:
        try:
            content = await upload.read(max_read_bytes)
        finally:
            await upload.close()
        images.append(
            OcrImageInput(
                filename=upload.filename or "unnamed",
                content=content,
            )
        )

    try:
        return await service.extract_report_ocr(
            images,
            settings=settings,
            ocr_client=ocr_client,
        )
    except OcrConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=exc.message,
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
