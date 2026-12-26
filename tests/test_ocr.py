import asyncio
import json
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.ai.ocr.client import ClovaOcrClient
from app.ai.ocr.exceptions import (
    OcrConfigError,
    OcrFileTooLargeError,
    OcrInvalidFileError,
    OcrTimeoutError,
    OcrUpstreamError,
)
from app.ai.ocr.parser import detect_image_format
from app.ai.ocr.schemas import OcrImageInput
from app.core.config import Settings, get_settings
from app.features.reports.router import get_ocr_client
from app.main import app

JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 16
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
TIFF_LE_BYTES = b"II*\x00" + b"\x00" * 16
TIFF_BE_BYTES = b"MM\x00*" + b"\x00" * 16

SAMPLE_CLOVA_RESPONSE = {
    "version": "V2",
    "requestId": "test-req-1",
    "timestamp": 1700000000000,
    "images": [
        {
            "uid": "uid-1",
            "name": "sem-image",
            "inferResult": "SUCCESS",
            "message": "SUCCESS",
            "convertedImageInfo": {
                "width": 1280,
                "height": 960,
                "pageIndex": 0,
                "longImage": False,
            },
            "fields": [
                {
                    "inferText": "JEOL",
                    "inferConfidence": 0.99,
                    "lineBreak": False,
                    "boundingPoly": {
                        "vertices": [
                            {"x": 10, "y": 900},
                            {"x": 70, "y": 900},
                            {"x": 70, "y": 920},
                            {"x": 10, "y": 920},
                        ]
                    },
                },
                {
                    "inferText": "15.0kV",
                    "inferConfidence": 0.96,
                    "lineBreak": False,
                    "boundingPoly": {
                        "vertices": [
                            {"x": 80, "y": 900},
                            {"x": 150, "y": 900},
                            {"x": 150, "y": 920},
                            {"x": 80, "y": 920},
                        ]
                    },
                },
                {
                    "inferText": "10um",
                    "inferConfidence": 0.78,
                    "lineBreak": True,
                    "boundingPoly": {
                        "vertices": [
                            {"x": 160, "y": 900},
                            {"x": 220, "y": 900},
                            {"x": 220, "y": 920},
                            {"x": 160, "y": 920},
                        ]
                    },
                },
                {
                    "inferText": "WD10.2mm",
                    "inferConfidence": 0.91,
                    "lineBreak": True,
                    "boundingPoly": {
                        "vertices": [
                            {"x": 10, "y": 930},
                            {"x": 110, "y": 930},
                            {"x": 110, "y": 950},
                            {"x": 10, "y": 950},
                        ]
                    },
                },
            ],
        }
    ],
}


@pytest.fixture(autouse=True)
def clear_dependency_overrides() -> Iterator[None]:
    yield
    app.dependency_overrides.clear()


def _test_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "clova_ocr_api_url": "https://clova-ocr.example.test/general",
        "clova_ocr_secret_key": SecretStr("test-secret-key"),
        "clova_ocr_timeout_seconds": 10.0,
        "ocr_max_file_size_mb": 1,
        "ocr_max_files_per_request": 10,
        "ocr_max_concurrency": 3,
        "ocr_low_confidence_threshold": 0.85,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_detect_image_format_supports_jpeg_png_tiff() -> None:
    assert detect_image_format(JPEG_BYTES, max_file_size_bytes=1024) == (
        "jpg",
        "image/jpeg",
    )
    assert detect_image_format(PNG_BYTES, max_file_size_bytes=1024) == (
        "png",
        "image/png",
    )
    assert detect_image_format(TIFF_LE_BYTES, max_file_size_bytes=1024) == (
        "tiff",
        "image/tiff",
    )
    assert detect_image_format(TIFF_BE_BYTES, max_file_size_bytes=1024) == (
        "tiff",
        "image/tiff",
    )


def test_detect_image_format_rejects_empty_invalid_and_oversized() -> None:
    with pytest.raises(OcrInvalidFileError):
        detect_image_format(b"", max_file_size_bytes=1024)

    with pytest.raises(OcrInvalidFileError):
        detect_image_format(b"not-an-image", max_file_size_bytes=1024)

    with pytest.raises(OcrFileTooLargeError):
        detect_image_format(JPEG_BYTES, max_file_size_bytes=10)


def test_clova_client_sends_v2_multipart_and_parses_result() -> None:
    captured_headers: dict[str, str] = {}
    captured_body = b""

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal captured_headers, captured_body
        captured_headers = dict(request.headers)
        captured_body = request.read()
        return httpx.Response(200, json=SAMPLE_CLOVA_RESPONSE)

    async def _run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as http_client:
            client = ClovaOcrClient(
                api_url="https://clova-ocr.example.test/general",
                secret_key="secret-123",
                http_client=http_client,
            )
            result = await client.recognize_image(
                OcrImageInput(filename="sem_01.png", content=PNG_BYTES)
            )

        assert captured_headers["x-ocr-secret"] == "secret-123"
        assert b'"version": "V2"' in captured_body
        assert b'"format": "png"' in captured_body
        # 올린 파일 이름은 외부 OCR 서버로 전송하지 않아야 합니다.
        assert b"sem_01.png" not in captured_body
        assert b'filename="image.png"' in captured_body
        assert result.filename == "sem_01.png"
        assert result.full_text == "JEOL 15.0kV 10um\nWD10.2mm"
        assert result.image_width == 1280
        assert result.image_height == 960
        assert result.average_confidence == 0.91
        assert len(result.fields) == 4
        assert result.fields[2].text == "10um"
        assert len(result.fields[2].bounding_poly) == 4

    asyncio.run(_run())


def test_clova_client_raises_on_missing_config() -> None:
    client = ClovaOcrClient(api_url="", secret_key="")

    with pytest.raises(OcrConfigError):
        asyncio.run(
            client.recognize_image(
                OcrImageInput(filename="sem.jpg", content=JPEG_BYTES)
            )
        )


def test_clova_client_raises_on_upstream_errors_and_timeout() -> None:
    def fail_result_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"images": [{"inferResult": "FAILURE", "message": "ERROR"}]},
        )

    def http_500_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="Internal Server Error")

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    async def _run() -> None:
        for handler, expected_exc in [
            (fail_result_handler, OcrUpstreamError),
            (http_500_handler, OcrUpstreamError),
            (timeout_handler, OcrTimeoutError),
        ]:
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handler)
            ) as http_client:
                client = ClovaOcrClient(
                    api_url="https://clova-ocr.example.test/general",
                    secret_key="secret-123",
                    http_client=http_client,
                )
                with pytest.raises(expected_exc):
                    await client.recognize_image(
                        OcrImageInput(filename="sem.jpg", content=JPEG_BYTES)
                    )

    asyncio.run(_run())


def test_reports_ocr_endpoint_single_image_extracts_numeric_candidates() -> None:
    settings = _test_settings()

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=SAMPLE_CLOVA_RESPONSE)

    mock_http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ocr_client = ClovaOcrClient(
        api_url=settings.clova_ocr_api_url,
        secret_key=settings.clova_ocr_secret_key.get_secret_value(),
        max_file_size_bytes=settings.ocr_max_file_size_bytes,
        http_client=mock_http_client,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_ocr_client] = lambda: ocr_client

    response = TestClient(app).post(
        "/api/v1/reports/ocr",
        files=[("files", ("sem_sample.jpg", JPEG_BYTES, "image/jpeg"))],
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total_count"] == 1
    assert body["succeeded_count"] == 1
    assert body["failed_count"] == 0
    assert body["low_confidence_threshold"] == 0.85

    item = body["results"][0]
    assert item["filename"] == "sem_sample.jpg"
    assert item["status"] == "success"
    assert item["full_text"] == "JEOL 15.0kV 10um\nWD10.2mm"
    assert item["needs_confirmation"] is True
    assert item["low_confidence_count"] == 1
    assert len(item["fields"]) == 4

    # JEOL은 숫자가 없어 제외되고 나머지 3개 수치 항목만 후보에 포함됩니다.
    candidates = item["numeric_candidates"]
    assert [c["text"] for c in candidates] == ["15.0kV", "10um", "WD10.2mm"]
    assert [c["field_index"] for c in candidates] == [1, 2, 3]
    assert candidates[1]["needs_confirmation"] is True


def test_reports_ocr_endpoint_multi_image_partial_failure() -> None:
    settings = _test_settings(ocr_max_file_size_mb=1)

    def handler(request: httpx.Request) -> httpx.Response:
        raw_body = request.read()
        if b'"format": "png"' in raw_body:
            raise httpx.ReadTimeout("timeout", request=request)
        return httpx.Response(200, json=SAMPLE_CLOVA_RESPONSE)

    mock_http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ocr_client = ClovaOcrClient(
        api_url=settings.clova_ocr_api_url,
        secret_key=settings.clova_ocr_secret_key.get_secret_value(),
        max_file_size_bytes=settings.ocr_max_file_size_bytes,
        http_client=mock_http_client,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_ocr_client] = lambda: ocr_client

    oversized_jpeg = JPEG_BYTES + b"\x00" * (1024 * 1024)
    response = TestClient(app).post(
        "/api/v1/reports/ocr",
        files=[
            ("files", ("ok_1.jpg", JPEG_BYTES, "image/jpeg")),
            ("files", ("bad.txt", b"hello world", "text/plain")),
            ("files", ("huge.jpg", oversized_jpeg, "image/jpeg")),
            ("files", ("timeout_sample.png", PNG_BYTES, "image/png")),
            ("files", ("ok_2.tiff", TIFF_LE_BYTES, "image/tiff")),
        ],
    )

    assert response.status_code == 200
    body = response.json()
    assert body["total_count"] == 5
    assert body["succeeded_count"] == 2
    assert body["failed_count"] == 3

    statuses = [(r["filename"], r["status"], r["error_code"]) for r in body["results"]]
    assert statuses == [
        ("ok_1.jpg", "success", None),
        ("bad.txt", "failed", "invalid_file"),
        ("huge.jpg", "failed", "file_too_large"),
        ("timeout_sample.png", "failed", "ocr_timeout"),
        ("ok_2.tiff", "success", None),
    ]


def test_reports_ocr_endpoint_rejects_too_many_files() -> None:
    settings = _test_settings(ocr_max_files_per_request=2)
    app.dependency_overrides[get_settings] = lambda: settings

    response = TestClient(app).post(
        "/api/v1/reports/ocr",
        files=[
            ("files", ("1.jpg", JPEG_BYTES, "image/jpeg")),
            ("files", ("2.jpg", JPEG_BYTES, "image/jpeg")),
            ("files", ("3.jpg", JPEG_BYTES, "image/jpeg")),
        ],
    )

    assert response.status_code == 400
    assert "최대 2장" in response.json()["detail"]


def test_reports_ocr_endpoint_returns_503_when_clova_config_missing() -> None:
    settings = _test_settings(clova_ocr_api_url="", clova_ocr_secret_key=SecretStr(""))
    app.dependency_overrides[get_settings] = lambda: settings

    response = TestClient(app).post(
        "/api/v1/reports/ocr",
        files=[("files", ("sem.jpg", JPEG_BYTES, "image/jpeg"))],
    )

    assert response.status_code == 503
    assert "CLOVA_OCR_API_URL" in response.json()["detail"]


def test_clova_secret_key_is_masked_in_settings_repr() -> None:
    settings = _test_settings(clova_ocr_secret_key=SecretStr("super-secret-value"))

    assert "super-secret-value" not in repr(settings)
    assert "super-secret-value" not in json.dumps(settings.model_dump(mode="json"))
