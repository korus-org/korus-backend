from io import BytesIO

import pytest

from app.ai.ocr.exceptions import (
    OcrFileTooLargeError,
    OcrInvalidFileError,
    OcrUpstreamError,
)
from app.ai.ocr.parser import detect_image_format, parse_clova_response


@pytest.mark.parametrize(
    ("content", "image_format", "media_type"),
    [
        (b"\xff\xd8\xff\xe0", "jpg", "image/jpeg"),
        (b"\x89PNG\r\n\x1a\n", "png", "image/png"),
        (b"II*\x00", "tiff", "image/tiff"),
        (b"MM\x00*", "tiff", "image/tiff"),
    ],
)
def test_image_at_size_limit_is_accepted(
    content: bytes, image_format: str, media_type: str
) -> None:
    detected = detect_image_format(BytesIO(content), max_file_size_bytes=len(content))
    assert detected == (image_format, media_type)
    with pytest.raises(OcrFileTooLargeError):
        detect_image_format(BytesIO(content + b"x"), max_file_size_bytes=len(content))


@pytest.mark.parametrize("content", [b"", b"not-an-image", b"\x89PNG", b"\xff\xd8"])
def test_invalid_or_incomplete_signature_is_rejected(content: bytes) -> None:
    with pytest.raises(OcrInvalidFileError):
        detect_image_format(BytesIO(content), max_file_size_bytes=1024)


def test_parser_keeps_field_indices_and_last_line_without_line_break() -> None:
    image = {
        "inferResult": "SUCCESS",
        "fields": [
            {"inferText": "배율", "inferConfidence": 0.99999},
            None,
            {"inferText": "", "lineBreak": True},
            {
                "inferText": "10.5 μm",
                "inferConfidence": 0.72,
                "boundingPoly": {
                    "vertices": [{"x": 0, "y": 2.5}, {"x": 7}, None, {"x": 8, "y": 0}]
                },
            },
        ],
    }

    result = parse_clova_response("sem.jpg", {"images": [image]})

    assert result.full_text == "배율\n10.5 μm"
    assert [field.index for field in result.fields] == [0, 2, 3]
    assert result.fields[1].confidence == 0.0
    assert result.average_confidence == 0.5733
    assert [(p.x, p.y) for p in result.fields[2].bounding_poly] == [(0, 2.5), (8, 0)]
    assert result.image_width is None and result.image_height is None


def test_image_without_text_returns_empty_result() -> None:
    image = {"inferResult": "SUCCESS", "convertedImageInfo": {"width": "unknown"}}
    result = parse_clova_response("empty.png", {"images": [image]})

    assert result.fields == []
    assert result.full_text == ""
    assert result.average_confidence == 0.0
    assert result.image_width is None and result.image_height is None


def test_parser_preserves_numeric_strings_and_false_line_break() -> None:
    fields = [
        {"inferText": "2.100", "inferConfidence": "0.91", "lineBreak": "false"},
        {"inferText": "μm", "inferConfidence": 1},
    ]
    image = {"inferResult": "SUCCESS", "fields": fields}

    result = parse_clova_response("sem.jpg", {"images": [image]})

    assert result.full_text == "2.100 μm"
    assert result.average_confidence == 0.955
    assert not result.fields[0].line_break


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"images": []},
        {"images": "invalid"},
        {"images": [None]},
        {"images": [{"inferResult": "FAILURE", "message": "private-detail"}]},
        {"images": [{"inferResult": "SUCCESS", "fields": {"wrong": []}}]},
    ],
)
def test_invalid_image_result_raises_upstream_error(payload: dict[str, object]) -> None:
    with pytest.raises(OcrUpstreamError) as error:
        parse_clova_response("sem.jpg", payload)

    assert "private-detail" not in error.value.message


@pytest.mark.parametrize(
    "field",
    [
        {"inferText": {"value": "private-detail 12"}},
        {"inferConfidence": "private-detail"},
        {"inferConfidence": None},
        {"inferConfidence": True},
        {"inferConfidence": "NaN"},
        {"inferConfidence": 1.01},
        {"inferConfidence": -0.01},
        {"boundingPoly": ["wrong"]},
        {"boundingPoly": {"vertices": 1}},
        {"boundingPoly": {"vertices": [{"x": None, "y": 2}]}},
        {"boundingPoly": {"vertices": [{"x": False, "y": 2}]}},
        {"boundingPoly": {"vertices": [{"x": 1, "y": "Infinity"}]}},
    ],
)
def test_invalid_field_raises_safe_upstream_error(field: dict[str, object]) -> None:
    image = {"inferResult": "SUCCESS", "fields": [field]}
    with pytest.raises(OcrUpstreamError) as error:
        parse_clova_response("sem.jpg", {"images": [image]})

    assert "private-detail" not in error.value.message
