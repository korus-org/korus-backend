"""보고서 기능의 요청과 응답 데이터 모양을 Pydantic 모델로 적습니다."""

from enum import StrEnum

from pydantic import BaseModel, Field


class OcrItemStatus(StrEnum):
    """이미지 한 장의 OCR 처리 결과 상태입니다."""

    SUCCESS = "success"
    FAILED = "failed"


class ReportOcrPoint(BaseModel):
    """원본 사진 위 텍스트 영역의 꼭짓점 좌표입니다."""

    x: float = Field(description="원본 이미지 기준 가로 좌표(px)")
    y: float = Field(description="원본 이미지 기준 세로 좌표(px)")


class ReportOcrField(BaseModel):
    """사람이 원본 사진과 대조할 개별 OCR 텍스트 항목입니다."""

    index: int = Field(description="이미지 안에서 텍스트 영역의 0부터 시작하는 번호")
    text: str = Field(description="OCR이 읽은 텍스트")
    confidence: float = Field(description="텍스트 인식 신뢰도(0~1)")
    needs_confirmation: bool = Field(description="원본과 대조할 필요가 있는지 여부")
    line_break: bool = Field(default=False, description="텍스트 영역 뒤 줄바꿈 여부")
    bounding_poly: list[ReportOcrPoint] = Field(
        default_factory=list,
        description="원본 이미지에 표시할 텍스트 영역의 꼭짓점 목록",
    )


class NumericCandidate(BaseModel):
    """SEM 시료 사진 등에서 숫자가 포함된 텍스트만 추려낸 검토용 후보 항목입니다."""

    field_index: int = Field(description="숫자 후보를 찾은 텍스트 영역의 index")
    text: str = Field(description="OCR이 읽은 텍스트")
    confidence: float = Field(description="텍스트 인식 신뢰도(0~1)")
    needs_confirmation: bool = Field(description="원본과 대조할 필요가 있는지 여부")
    bounding_poly: list[ReportOcrPoint] = Field(
        default_factory=list,
        description="원본 이미지에 표시할 텍스트 영역의 꼭짓점 목록",
    )


class ReportOcrItemResponse(BaseModel):
    """다중 이미지 OCR 응답에서 이미지 1장의 처리 결과입니다."""

    filename: str = Field(description="요청에 사용한 이미지 파일명")
    status: OcrItemStatus = Field(description="이미지 한 장의 처리 결과")
    full_text: str | None = Field(
        default=None, description="이미지에서 인식한 전체 텍스트"
    )
    average_confidence: float | None = Field(
        default=None, description="이미지 내 텍스트 영역의 평균 인식 신뢰도(0~1)"
    )
    image_width: int | None = Field(
        default=None, description="원본 이미지 가로 크기(px)"
    )
    image_height: int | None = Field(
        default=None, description="원본 이미지 세로 크기(px)"
    )
    needs_confirmation: bool = Field(
        default=False, description="신뢰도가 기준보다 낮은 텍스트 영역이 있는지 여부"
    )
    low_confidence_count: int = Field(
        default=0, description="신뢰도가 기준보다 낮은 텍스트 영역 수"
    )
    fields: list[ReportOcrField] = Field(
        default_factory=list, description="이미지에서 인식한 텍스트 영역 목록"
    )
    numeric_candidates: list[NumericCandidate] = Field(
        default_factory=list, description="숫자가 포함된 텍스트 영역 목록"
    )
    error_code: str | None = Field(default=None, description="이미지 처리 실패 코드")
    error_message: str | None = Field(
        default=None, description="이미지 처리 실패를 설명하는 한국어 문장"
    )


class ReportOcrBatchResponse(BaseModel):
    """다중 이미지 OCR 요청의 전체 응답입니다."""

    total_count: int = Field(description="요청의 전체 이미지 수")
    succeeded_count: int = Field(description="OCR에 성공한 이미지 수")
    failed_count: int = Field(description="OCR에 실패한 이미지 수")
    low_confidence_threshold: float = Field(
        description="원본과 대조할 텍스트 영역을 표시하는 신뢰도 기준(0~1)"
    )
    results: list[ReportOcrItemResponse] = Field(
        description="요청 순서대로 정리한 이미지별 OCR 결과"
    )
