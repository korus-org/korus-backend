"""보고서 기능의 요청과 응답 데이터 모양을 Pydantic 모델로 적습니다."""

from datetime import datetime
from enum import StrEnum

from pydantic import (
    BaseModel,
    Field,
    FiniteFloat,
    StrictFloat,
    StrictInt,
    StrictStr,
)

MAX_DATABASE_ID = 2**63 - 1
MAX_READING_NO = 2**31 - 1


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


class ReadingPoint(BaseModel):
    """측정값을 읽은 영역의 꼭짓점 좌표입니다."""

    x: FiniteFloat = Field(description="가로 좌표 (응답은 항상 0.0~1.0 비율)")
    y: FiniteFloat = Field(description="세로 좌표 (응답은 항상 0.0~1.0 비율)")


class ReadingCreate(BaseModel):
    """사람이 원본과 대조해 확정한 측정값 한 개입니다."""

    stored_file_id: int | None = Field(
        default=None,
        ge=1,
        le=MAX_DATABASE_ID,
        description="근거 사진의 파일 번호 (사진이 없거나 직접 입력했으면 null)",
    )
    reading_no: int = Field(
        le=MAX_READING_NO,
        description="측정 순번 (1 이상, 보고서 안에서 중복 불가)",
    )
    label: str = Field(
        min_length=1, max_length=50, description="측정 항목 (예: thickness)"
    )
    value: StrictStr | StrictInt | StrictFloat = Field(
        description=(
            '사람이 확정한 숫자. 10.24와 "10.24" 모두 가능하며, 10.20처럼 끝자리 0을 '
            "지키려면 문자열로 보냅니다. 정수 12자리, 소수 6자리까지 받습니다."
        ),
        examples=["10.24"],
    )
    unit: str = Field(min_length=1, max_length=20, description="단위 (예: um)")
    raw_text: str | None = Field(
        default=None,
        max_length=500,
        description="OCR이 처음 읽은 글자 (직접 입력했으면 null)",
    )
    confidence: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="OCR 신뢰도 0~1 (직접 입력했으면 null)",
    )
    is_modified: bool = Field(description="사람이 OCR 값을 고쳤는지 여부")
    image_width: int | None = Field(
        default=None,
        description="OCR 응답의 사진 가로 크기(px). 세로 크기와 함께 보냅니다.",
    )
    image_height: int | None = Field(
        default=None,
        description="OCR 응답의 사진 세로 크기(px). 가로 크기와 함께 보냅니다.",
    )
    bounding_poly: list[ReadingPoint] | None = Field(
        default=None,
        max_length=100,
        description=(
            "사진 크기를 함께 보내면 픽셀 좌표로, 보내지 않으면 0.0~1.0 비율 좌표로 읽습니다."
        ),
    )


class ReadingsReplaceRequest(BaseModel):
    """보고서의 확정 측정값을 통째로 바꾸는 요청입니다."""

    readings: list[ReadingCreate] = Field(
        description="확정 측정값 전체 목록 (1개 이상)"
    )


class ReadingResponse(BaseModel):
    """보고서에 저장된 확정 측정값입니다."""

    id: int = Field(description="측정값 번호")
    report_id: int = Field(description="보고서 번호")
    stored_file_id: int | None = Field(description="근거 사진의 파일 번호")
    reading_no: int = Field(description="측정 순번")
    label: str = Field(description="측정 항목")
    value: str = Field(description="확정 숫자 (정확한 소수 문자열)")
    unit: str = Field(description="단위")
    raw_text: str | None = Field(description="OCR이 처음 읽은 글자")
    confidence: float | None = Field(description="OCR 신뢰도 (0~1)")
    is_modified: bool = Field(description="사람이 OCR 값을 고쳤는지 여부")
    bounding_poly: list[ReadingPoint] | None = Field(
        description="사진 위 위치 (0.0~1.0 비율 좌표)"
    )
    confirmed_by: int | None = Field(
        description="확인한 직원 번호 (로그인 연동 전에는 null)"
    )
    confirmed_at: datetime = Field(description="한국 시간대(+09:00) 확인 시각")
