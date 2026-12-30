from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Path, UploadFile, status

from app.ai.ocr.client import ClovaOcrClient
from app.ai.ocr.exceptions import OcrConfigError
from app.ai.ocr.schemas import OcrImageInput
from app.api.schemas import ErrorResponse
from app.core.config import Settings, get_settings
from app.db.session import DbSession
from app.features.reports import service
from app.features.reports.exceptions import (
    InvalidReadingError,
    ReadingFileNotFoundError,
    ReportDatabaseError,
)
from app.features.reports.schemas import (
    MAX_DATABASE_ID,
    ReadingResponse,
    ReadingsReplaceRequest,
    ReportOcrBatchResponse,
)

router = APIRouter(prefix="/reports", tags=["보고서"])

ReportId = Annotated[int, Path(ge=1, le=MAX_DATABASE_ID, description="보고서 번호")]


def get_ocr_client(
    settings: Annotated[Settings, Depends(get_settings)],
) -> ClovaOcrClient:
    return service.create_ocr_client(settings)


@router.post(
    "/ocr",
    summary="SEM 시료 사진 OCR 추출",
    description=(
        "1장 이상의 SEM 시료 사진(JPG, PNG, TIFF)을 받아 CLOVA OCR로 텍스트와 수치 후보를 "
        "추출합니다. 이미지나 결과는 저장하지 않습니다. 개별 이미지가 실패해도 "
        "성공 응답 안에 이미지별 처리 상태를 반환합니다. "
        "사진에서 읽은 값은 사람이 원본과 대조한 뒤 확정 저장에 사용합니다."
    ),
    responses={
        400: {
            "model": ErrorResponse,
            "description": "이미지 개수나 요청 크기가 제한에 어긋나거나 폼을 읽을 수 없습니다.",
        },
        503: {
            "model": ErrorResponse,
            "description": "서버에 CLOVA OCR 설정이 누락되었습니다.",
        },
    },
    # FastAPI는 이 함수를 부르기 전에 요청을 모두 받아 두므로, 너무 큰 요청은 받는 도중에 끊습니다.
    max_body_size=get_settings().ocr_max_request_size_bytes,
    # 1MB 이하 파일과 글은 메모리에 쌓여서 개수도 제한합니다. 장수를 조금 넘긴 요청에는
    # 아래의 한국어 안내가 나가도록 파일은 두 배까지 받습니다.
    form_limits={
        "max_files": get_settings().ocr_max_files_per_request * 2,
        "max_fields": 0,
    },
)
async def extract_report_ocr(
    files: Annotated[
        list[UploadFile],
        File(
            description="같은 files 키에 반복해서 첨부하는 JPG, PNG, TIFF 이미지 목록입니다. "
            "기본 제한은 최대 10장, 장당 20MB입니다."
        ),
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

    # 사진을 메모리에 읽어 두면 큰 사진 몇 건에 서버가 꺼집니다. 임시 파일째 넘기고, FastAPI가 응답 뒤에 닫습니다.
    images = [
        OcrImageInput(filename=upload.filename or "unnamed", file=upload.file)
        for upload in files
    ]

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


@router.post(
    "/{report_id}/readings",
    status_code=status.HTTP_201_CREATED,
    summary="보고서 확정 측정값 일괄 저장 (전체 교체)",
    description=(
        "사람이 원본 사진과 대조해 확정한 측정값을 보고서에 저장합니다. 다시 호출하면 "
        "기존 목록을 새 목록으로 전부 바꿉니다. OCR 응답의 사진 크기와 픽셀 좌표를 함께 "
        "보내면 0.0~1.0 비율 좌표로 바꿔 저장합니다."
    ),
    openapi_extra={"x-spec-status": "draft", "x-db-write": "readings 전체 교체"},
    responses={
        400: {
            "model": ErrorResponse,
            "description": "빈 목록, 잘못되거나 중복된 측정 순번, 숫자가 아닌 값, 잘못된 사진 크기나 좌표",
        },
        404: {
            "model": ErrorResponse,
            "description": "보고서 또는 근거 사진 파일이 없습니다.",
        },
        503: {
            "model": ErrorResponse,
            "description": "데이터베이스에 저장하지 못했습니다.",
        },
    },
)
def replace_readings(
    report_id: ReportId, request: ReadingsReplaceRequest, db: DbSession
) -> list[ReadingResponse]:
    try:
        readings = service.replace_readings(db, report_id, request.readings)
    except InvalidReadingError as exc:
        raise HTTPException(status_code=400, detail=exc.message) from exc
    except ReadingFileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=exc.message) from exc
    except ReportDatabaseError as exc:
        raise HTTPException(status_code=503, detail=exc.message) from exc
    if readings is None:
        raise HTTPException(status_code=404, detail="보고서를 찾을 수 없습니다.")
    return readings


@router.get(
    "/{report_id}/readings",
    summary="보고서 확정 측정값 목록 조회",
    description=(
        "보고서에 저장된 확정 측정값을 측정 순번 순서로 조회합니다. "
        "아직 저장한 값이 없으면 빈 배열을 돌려줍니다."
    ),
    openapi_extra={"x-spec-status": "draft", "x-db-write": "조회 전용"},
    responses={
        404: {"model": ErrorResponse, "description": "보고서가 없습니다."},
        503: {
            "model": ErrorResponse,
            "description": "데이터베이스에 연결할 수 없습니다.",
        },
    },
)
def list_readings(report_id: ReportId, db: DbSession) -> list[ReadingResponse]:
    try:
        readings = service.list_readings(db, report_id)
    except ReportDatabaseError as exc:
        raise HTTPException(status_code=503, detail=exc.message) from exc
    if readings is None:
        raise HTTPException(status_code=404, detail="보고서를 찾을 수 없습니다.")
    return readings
