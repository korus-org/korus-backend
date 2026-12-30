from dataclasses import dataclass
from typing import Annotated, BinaryIO

from pydantic import BaseModel, BeforeValidator, Field, FiniteFloat


def _parse_number(value: object) -> object:
    # 숫자 문자열만 변환하고, 참·거짓이 신뢰도나 좌표로 바뀌지 않도록 합니다.
    return float(value) if isinstance(value, str) else value


OcrNumber = Annotated[FiniteFloat, Field(strict=True), BeforeValidator(_parse_number)]


class OcrPoint(BaseModel):
    """이미지 위 텍스트 영역의 꼭짓점 좌표입니다."""

    x: OcrNumber
    y: OcrNumber


class OcrField(BaseModel):
    """CLOVA OCR이 인식한 개별 텍스트 조각입니다."""

    index: int
    text: str = Field(coerce_numbers_to_str=True)
    confidence: OcrNumber = Field(ge=0.0, le=1.0)
    line_break: bool = False
    bounding_poly: list[OcrPoint] = Field(default_factory=list)


@dataclass(frozen=True)
class OcrImageInput:
    """OCR 입력입니다. 큰 사진을 메모리에 올리지 않도록 내용 대신 열린 파일을 받습니다."""

    filename: str
    file: BinaryIO


class OcrResult(BaseModel):
    """CLOVA OCR 응답을 내부 표준 형태로 정리한 결과입니다."""

    filename: str
    full_text: str
    average_confidence: float
    image_width: int | None = None
    image_height: int | None = None
    fields: list[OcrField] = Field(default_factory=list)
