"""파일 기능의 요청과 응답 데이터 모양을 Pydantic 모델로 적습니다."""

from datetime import datetime

from pydantic import BaseModel, Field


class StoredFileResponse(BaseModel):
    """저장된 공용 파일의 메타데이터 응답입니다."""

    id: int = Field(description="발급된 파일 번호 (stored_file_id)")
    content_type: str = Field(
        description="확장자와 매직바이트로 검증된 MIME 타입 (예: image/webp, application/pdf)"
    )
    file_size_bytes: int = Field(ge=1, description="저장된 파일 크기 (바이트)")
    uploaded_by: int | None = Field(
        default=None,
        description="업로드한 직원 번호 (인증 연동 전에는 null)",
    )
    created_at: datetime = Field(description="한국 시간대(+09:00, KST) 업로드 시각")
