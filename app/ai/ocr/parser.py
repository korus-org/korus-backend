import os
from collections.abc import Sequence
from typing import Any, BinaryIO

from pydantic import ValidationError

from app.ai.ocr.exceptions import (
    OcrFileTooLargeError,
    OcrInvalidFileError,
    OcrUpstreamError,
)
from app.ai.ocr.schemas import OcrField, OcrPoint, OcrResult

# 확장자만 믿으면 위조되거나 손상된 파일이 외부 API로 나갈 수 있어 파일 시그니처(매직 바이트)로 판별합니다.
_JPEG_MAGIC = b"\xff\xd8\xff"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_TIFF_LE_MAGIC = b"II*\x00"
_TIFF_BE_MAGIC = b"MM\x00*"


def get_file_size_bytes(file: BinaryIO) -> int:
    """내용을 읽지 않고 파일 크기만 잰 뒤 처음 위치로 돌려놓습니다."""
    file_size_bytes = file.seek(0, os.SEEK_END)
    file.seek(0)
    return file_size_bytes


def detect_image_format(file: BinaryIO, *, max_file_size_bytes: int) -> tuple[str, str]:
    """이미지 크기와 매직 바이트를 확인하고 (CLOVA 포맷, MIME 타입)을 반환합니다."""
    file_size_bytes = get_file_size_bytes(file)
    if file_size_bytes == 0:
        raise OcrInvalidFileError("빈 파일은 OCR을 수행할 수 없습니다.")

    if file_size_bytes > max_file_size_bytes:
        max_mb = max_file_size_bytes / (1024 * 1024)
        raise OcrFileTooLargeError(
            f"파일 크기가 최대 허용 크기({max_mb:.0f}MB)를 초과했습니다."
        )

    header = file.read(len(_PNG_MAGIC))
    if header.startswith(_JPEG_MAGIC):
        return "jpg", "image/jpeg"
    if header.startswith(_PNG_MAGIC):
        return "png", "image/png"
    if header.startswith((_TIFF_LE_MAGIC, _TIFF_BE_MAGIC)):
        return "tiff", "image/tiff"

    raise OcrInvalidFileError(
        "지원하지 않는 파일 형식입니다. JPG, PNG, TIFF 이미지만 업로드할 수 있습니다."
    )


def _join_lines(fields: Sequence[OcrField]) -> str:
    """CLOVA의 lineBreak 정보를 반영해 줄 단위 텍스트를 복원합니다."""
    lines: list[str] = []
    current_tokens: list[str] = []

    for field in fields:
        if field.text:
            current_tokens.append(field.text)
        if field.line_break:
            lines.append(" ".join(current_tokens))
            current_tokens = []

    if current_tokens:
        lines.append(" ".join(current_tokens))

    return "\n".join(lines)


def _parse_points(polygon: object) -> list[OcrPoint]:
    if polygon is None:
        return []
    if not isinstance(polygon, dict):
        raise OcrUpstreamError("CLOVA OCR 좌표 형식이 올바르지 않습니다.")
    vertices = polygon.get("vertices", [])
    if not isinstance(vertices, list):
        raise OcrUpstreamError("CLOVA OCR 좌표 형식이 올바르지 않습니다.")
    return [
        OcrPoint.model_validate(vertex)
        for vertex in vertices
        if isinstance(vertex, dict) and "x" in vertex and "y" in vertex
    ]


def _parse_fields(raw_fields: object) -> list[OcrField]:
    if raw_fields is None:
        return []
    if not isinstance(raw_fields, list):
        raise OcrUpstreamError("CLOVA OCR 항목 형식이 올바르지 않습니다.")

    fields: list[OcrField] = []
    for idx, raw_field in enumerate(raw_fields):
        if not isinstance(raw_field, dict):
            continue
        try:
            field = OcrField(
                index=idx,
                text=raw_field.get("inferText", ""),
                confidence=raw_field.get("inferConfidence", 0.0),
                line_break=raw_field.get("lineBreak", False),
                bounding_poly=_parse_points(raw_field.get("boundingPoly")),
            )
        except ValidationError as exc:
            # 외부 응답 원문을 노출하지 않고 해당 이미지만 실패로 처리합니다.
            raise OcrUpstreamError("CLOVA OCR 항목 값이 올바르지 않습니다.") from exc
        fields.append(field)
    return fields


def parse_clova_response(filename: str, payload: dict[str, Any]) -> OcrResult:
    """CLOVA General OCR V2 응답 JSON을 내부 OcrResult 모델로 변환합니다."""
    images = payload.get("images")
    if not isinstance(images, list) or not images:
        raise OcrUpstreamError("CLOVA OCR 응답에 이미지 결과가 없습니다.")

    image_data = images[0]
    if not isinstance(image_data, dict):
        raise OcrUpstreamError("CLOVA OCR 응답 형식이 올바르지 않습니다.")

    if image_data.get("inferResult") != "SUCCESS":
        raise OcrUpstreamError("CLOVA OCR 이미지 인식에 실패했습니다.")

    fields = _parse_fields(image_data.get("fields"))

    converted_info = image_data.get("convertedImageInfo")
    image_width: int | None = None
    image_height: int | None = None
    if isinstance(converted_info, dict):
        raw_width = converted_info.get("width")
        raw_height = converted_info.get("height")
        if isinstance(raw_width, int):
            image_width = raw_width
        if isinstance(raw_height, int):
            image_height = raw_height

    average_confidence = (
        round(sum(field.confidence for field in fields) / len(fields), 4)
        if fields
        else 0.0
    )

    return OcrResult(
        filename=filename,
        full_text=_join_lines(fields),
        average_confidence=average_confidence,
        image_width=image_width,
        image_height=image_height,
        fields=fields,
    )
