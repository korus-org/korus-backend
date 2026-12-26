"""보고서 기능의 요청과 응답 데이터 모양을 Pydantic 모델로 적습니다."""

from enum import StrEnum

from pydantic import BaseModel, Field


class OcrItemStatus(StrEnum):
    """이미지 한 장의 OCR 처리 결과 상태입니다."""

    SUCCESS = "success"
    FAILED = "failed"


class ReportOcrPoint(BaseModel):
    """원본 사진 위 텍스트 영역의 꼭짓점 좌표입니다."""

    x: float
    y: float


class ReportOcrField(BaseModel):
    """사람이 원본 사진과 대조할 개별 OCR 텍스트 항목입니다."""

    index: int
    text: str
    confidence: float
    needs_confirmation: bool
    line_break: bool = False
    bounding_poly: list[ReportOcrPoint] = Field(default_factory=list)


class NumericCandidate(BaseModel):
    """SEM 시료 사진 등에서 숫자가 포함된 텍스트만 추려낸 검토용 후보 항목입니다."""

    field_index: int
    text: str
    confidence: float
    needs_confirmation: bool
    bounding_poly: list[ReportOcrPoint] = Field(default_factory=list)


class ReportOcrItemResponse(BaseModel):
    """다중 이미지 OCR 응답에서 이미지 1장의 처리 결과입니다."""

    filename: str
    status: OcrItemStatus
    full_text: str | None = None
    average_confidence: float | None = None
    image_width: int | None = None
    image_height: int | None = None
    needs_confirmation: bool = False
    low_confidence_count: int = 0
    fields: list[ReportOcrField] = Field(default_factory=list)
    numeric_candidates: list[NumericCandidate] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None


class ReportOcrBatchResponse(BaseModel):
    """다중 이미지 OCR 요청의 전체 응답입니다."""

    total_count: int
    succeeded_count: int
    failed_count: int
    low_confidence_threshold: float
    results: list[ReportOcrItemResponse]
