from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Path,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, RedirectResponse

from app.api.schemas import ErrorResponse
from app.core.config import Settings, get_settings
from app.core.storage import FileStorage, LocalFileContent, get_file_storage
from app.db.session import DbSession
from app.features.files import service
from app.features.files.exceptions import (
    FileStorageError,
    FileTooLargeError,
    InvalidFileError,
)
from app.features.files.schemas import StoredFileResponse

router = APIRouter(prefix="/files", tags=["파일"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="공용 파일 업로드 (대표 사진·문서)",
    description=(
        "승인 화면·보고서에 사용할 대표 SEM 사진과 규정 문서·의뢰서 첨부 등 공용 파일을 "
        "저장소에 업로드하고 stored_file_id(id)를 발급합니다. 확장자와 매직바이트를 검증하며, "
        "보안 규칙상 원본 파일명은 저장하거나 응답에 노출하지 않습니다."
    ),
    openapi_extra={"x-db-write": "stored_files 저장"},
    max_body_size=get_settings().storage_max_request_size_bytes,
    form_limits={"max_files": 1, "max_fields": 0},
    responses={
        400: {
            "model": ErrorResponse,
            "description": "빈 파일, 허용되지 않은 파일 형식, 또는 최대 용량(20MB) 초과",
        },
        503: {
            "model": ErrorResponse,
            "description": "파일 저장소 또는 데이터베이스 저장 실패",
        },
    },
)
def upload_file(
    file: Annotated[
        UploadFile,
        File(
            description=(
                "업로드할 단일 파일 (최대 20MB, 이미지: jpg/jpeg/png/webp/tiff, "
                "문서: pdf/hwpx/hwp/xlsx/docx)"
            )
        ),
    ],
    db: DbSession,
    settings: Annotated[Settings, Depends(get_settings)],
    storage: Annotated[FileStorage, Depends(get_file_storage)],
) -> StoredFileResponse:
    try:
        return service.upload_file(
            db,
            storage,
            filename=file.filename,
            file_obj=file.file,
            settings=settings,
        )
    except (InvalidFileError, FileTooLargeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=exc.message,
        ) from exc
    except FileStorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=exc.message,
        ) from exc


@router.get(
    "/{stored_file_id}",
    summary="파일 메타데이터 조회",
    description=(
        "업로드된 공용 파일(stored_files)의 MIME 타입, 용량, 업로더, 업로드 시각을 조회합니다. "
        "실제 이미지·문서 열람은 /api/v1/files/{stored_file_id}/content를 사용합니다."
    ),
    openapi_extra={"x-db-write": "조회 전용"},
    responses={
        404: {
            "model": ErrorResponse,
            "description": "존재하지 않는 파일 번호입니다.",
        },
        503: {
            "model": ErrorResponse,
            "description": "데이터베이스에 연결할 수 없습니다.",
        },
    },
)
def get_stored_file(
    stored_file_id: Annotated[
        int,
        Path(ge=1, description="POST /api/v1/files에서 발급받은 파일 번호"),
    ],
    db: DbSession,
) -> StoredFileResponse:
    try:
        stored_file = service.get_stored_file(db, stored_file_id)
    except FileStorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=exc.message,
        ) from exc
    if stored_file is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="파일을 찾을 수 없습니다.",
        )
    return stored_file


@router.get(
    "/{stored_file_id}/content",
    response_class=Response,
    summary="파일 원본 · 이미지 열람",
    description=(
        "업로드된 대표 SEM 사진 또는 문서를 열람·다운로드합니다. "
        "로컬 환경(STORAGE_BACKEND=local)에서는 200 OK 바이너리를 직접 반환하고, "
        "운영 환경(STORAGE_BACKEND=s3)에서는 307 Temporary Redirect로 "
        "S3 Presigned GET URL을 반환합니다."
    ),
    openapi_extra={"x-db-write": "조회 전용"},
    responses={
        200: {
            "description": "로컬 저장소 환경에서 원본 파일 바이너리를 반환합니다.",
            "content": {
                "application/octet-stream": {
                    "schema": {"type": "string", "format": "binary"},
                }
            },
        },
        307: {
            "description": "운영 S3 환경에서 Presigned GET URL로 리다이렉트합니다.",
            "headers": {
                "Location": {
                    "description": "S3 Presigned GET URL (기본 유효시간 15분)",
                    "schema": {"type": "string", "format": "uri"},
                }
            },
        },
        404: {
            "model": ErrorResponse,
            "description": "DB 또는 파일 저장소에서 파일을 찾을 수 없습니다.",
        },
        503: {
            "model": ErrorResponse,
            "description": "파일 저장소 또는 데이터베이스에 연결할 수 없습니다.",
        },
    },
)
def get_stored_file_content(
    stored_file_id: Annotated[
        int,
        Path(ge=1, description="열람할 파일 번호"),
    ],
    db: DbSession,
    storage: Annotated[FileStorage, Depends(get_file_storage)],
) -> Response:
    try:
        download = service.get_stored_file_content(db, storage, stored_file_id)
    except FileStorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=exc.message,
        ) from exc
    if download is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="파일을 찾을 수 없습니다.",
        )
    if isinstance(download.content, LocalFileContent):
        return FileResponse(
            path=download.content.path,
            media_type=download.content_type,
        )
    return RedirectResponse(
        url=download.content.url,
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    )
