from pydantic import BaseModel, Field


class OcrPoint(BaseModel):
    """이미지 위 텍스트 영역의 꼭짓점 좌표입니다."""

    x: float
    y: float


class OcrField(BaseModel):
    """CLOVA OCR이 인식한 개별 텍스트 조각입니다."""

    index: int
    text: str
    confidence: float
    line_break: bool = False
    bounding_poly: list[OcrPoint] = Field(default_factory=list)


class OcrImageInput(BaseModel):
    """웹 프레임워크에 종속되지 않도록 순수 바이트로 받는 OCR 입력입니다."""

    filename: str
    content: bytes


class OcrResult(BaseModel):
    """CLOVA OCR 응답을 내부 표준 형태로 정리한 결과입니다."""

    filename: str
    full_text: str
    average_confidence: float
    image_width: int | None = None
    image_height: int | None = None
    fields: list[OcrField] = Field(default_factory=list)
