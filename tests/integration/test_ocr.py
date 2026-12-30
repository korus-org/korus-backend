"""FastAPI 업로드부터 CLOVA HTTP 요청, 이미지별 응답까지 검증합니다."""

from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings
from app.features.reports import service
from tests.ocr_samples import (
    INVALID_CLOVA_RESPONSE,
    JPEG_BYTES,
    PNG_BYTES,
    SAMPLE_CLOVA_RESPONSE,
    TIFF_BE_BYTES,
    TIFF_LE_BYTES,
)

OCR_URL = "/api/v1/reports/ocr"


def test_reports_ocr_endpoint_single_image_extracts_numeric_candidates(
    ocr_api: TestClient, ocr_settings: Settings, clova_http: Mock
) -> None:
    response = ocr_api.post(
        OCR_URL, files=[("files", ("sem_sample.jpg", JPEG_BYTES, "image/jpeg"))]
    )

    assert response.status_code == 200
    clova_http.assert_called_once()
    request = clova_http.call_args.args[0]
    assert str(request.url) == ocr_settings.clova_ocr_api_url
    assert (
        request.headers["X-OCR-SECRET"]
        == ocr_settings.clova_ocr_secret_key.get_secret_value()
    )
    assert (
        request.extensions["timeout"]["read"] == ocr_settings.clova_ocr_timeout_seconds
    )
    assert b"sem_sample.jpg" not in request.content
    assert b'filename="image.jpg"' in request.content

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

    candidates = item["numeric_candidates"]
    assert [c["text"] for c in candidates] == ["15.0kV", "10um", "WD10.2mm"]
    assert [c["field_index"] for c in candidates] == [1, 2, 3]
    assert candidates[1]["needs_confirmation"] is True
    assert candidates[1]["bounding_poly"] == item["fields"][2]["bounding_poly"]


@pytest.mark.parametrize("size_bytes", [20, 1024 * 1024 + 1], ids=["memory", "disk"])
def test_uploaded_image_reaches_clova_unchanged_and_is_closed(
    ocr_api: TestClient,
    ocr_settings: Settings,
    clova_http: Mock,
    monkeypatch: pytest.MonkeyPatch,
    size_bytes: int,
) -> None:
    # 올린 파일은 1MB까지 메모리에, 넘으면 디스크에 임시로 저장됩니다.
    ocr_settings.ocr_max_file_size_mb = 2
    content = JPEG_BYTES.ljust(size_bytes, b"\x01")
    extract = Mock(wraps=service.extract_report_ocr)
    monkeypatch.setattr(service, "extract_report_ocr", extract)

    response = ocr_api.post(OCR_URL, files={"files": ("sem.jpg", content)})

    assert response.status_code == 200
    request = clova_http.call_args.args[0]
    assert content in request.content
    assert int(request.headers["Content-Length"]) == len(request.content)
    [image] = extract.call_args.args[0]
    assert image.file.closed


def test_reports_ocr_endpoint_multi_image_partial_failure(
    ocr_api: TestClient, ocr_settings: Settings, clova_http: Mock
) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        if PNG_BYTES in request.content:
            raise httpx.ReadTimeout("timeout", request=request)
        if TIFF_BE_BYTES in request.content:
            return httpx.Response(200, json=INVALID_CLOVA_RESPONSE)
        return httpx.Response(200, json=SAMPLE_CLOVA_RESPONSE)

    clova_http.side_effect = respond
    at_limit = JPEG_BYTES.ljust(ocr_settings.ocr_max_file_size_bytes, b"\x00")
    response = ocr_api.post(
        OCR_URL,
        files=[
            ("files", ("ok_1.jpg", at_limit, "image/jpeg")),
            ("files", ("fake.jpg", b"not-an-image", "image/jpeg")),
            ("files", ("huge.jpg", at_limit + b"x", "image/jpeg")),
            ("files", ("timeout.png", PNG_BYTES, "image/png")),
            ("files", ("bad.tiff", TIFF_BE_BYTES, "image/tiff")),
            ("files", ("ok_2.tiff", TIFF_LE_BYTES, "image/tiff")),
        ],
    )

    assert response.status_code == 200
    assert clova_http.call_count == 4
    assert (
        "private-confidence" not in response.text
        and "private-text" not in response.text
    )
    body = response.json()
    assert body["total_count"] == 6
    assert body["succeeded_count"] == 2
    assert body["failed_count"] == 4
    assert [(r["filename"], r["status"], r["error_code"]) for r in body["results"]] == [
        ("ok_1.jpg", "success", None),
        ("fake.jpg", "failed", "invalid_file"),
        ("huge.jpg", "failed", "file_too_large"),
        ("timeout.png", "failed", "ocr_timeout"),
        ("bad.tiff", "failed", "ocr_upstream_error"),
        ("ok_2.tiff", "success", None),
    ]


def test_nine_sem_images_and_one_record_keep_all_27_values_in_order(
    ocr_api: TestClient, clova_http: Mock
) -> None:
    # 실제 시료 대신 구별 가능한 바이트로 SEM 9장(각 3개)과 기록 1장을 재현합니다.
    values = [f"1.{i:03d}" for i in range(27)]
    pages = {JPEG_BYTES + bytes([i]): values[i * 3 : i * 3 + 3] for i in range(9)}

    def respond(request: httpx.Request) -> httpx.Response:
        is_record = PNG_BYTES in request.content
        texts = (
            values
            if is_record
            else next(
                row for content, row in pages.items() if content in request.content
            )
        )
        fields = [
            {
                "inferText": text,
                "inferConfidence": 0.70 if is_record and i == 5 else 0.98,
            }
            for i, text in enumerate(texts)
        ]
        return httpx.Response(
            200, json={"images": [{"inferResult": "SUCCESS", "fields": fields}]}
        )

    clova_http.side_effect = respond
    files = [
        ("files", (f"sample-{i}.jpg", content, "image/jpeg"))
        for i, content in enumerate(pages)
    ]
    files.append(("files", ("record.png", PNG_BYTES, "image/png")))
    response = ocr_api.post(OCR_URL, files=files)

    assert response.status_code == 200
    assert clova_http.call_count == 10
    body = response.json()
    assert body["succeeded_count"] == 10 and body["failed_count"] == 0
    *photos, record = body["results"]
    assert [[c["text"] for c in p["numeric_candidates"]] for p in photos] == list(
        pages.values()
    )
    assert all(not p["needs_confirmation"] for p in photos)
    assert [c["text"] for c in record["numeric_candidates"]] == values
    assert [
        c["field_index"]
        for c in record["numeric_candidates"]
        if c["needs_confirmation"]
    ] == [5]
    assert record["needs_confirmation"] and record["low_confidence_count"] == 1


def test_all_invalid_uploads_skip_clova(ocr_api: TestClient, clova_http: Mock) -> None:
    response = ocr_api.post(
        OCR_URL,
        files=[
            ("files", ("empty.jpg", b"", "image/jpeg")),
            ("files", ("fake.png", b"plain text", "image/png")),
        ],
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["total_count"], body["succeeded_count"], body["failed_count"]) == (
        2,
        0,
        2,
    )
    assert [r["error_code"] for r in body["results"]] == [
        "invalid_file",
        "invalid_file",
    ]
    clova_http.assert_not_called()


def test_missing_upload_is_rejected_before_ocr(
    ocr_api: TestClient, clova_http: Mock
) -> None:
    response = ocr_api.post(OCR_URL)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "files"]
    clova_http.assert_not_called()


def test_reports_ocr_endpoint_rejects_too_many_files(
    ocr_api: TestClient, ocr_settings: Settings, clova_http: Mock
) -> None:
    ocr_settings.ocr_max_files_per_request = 2
    response = ocr_api.post(
        OCR_URL,
        files=[("files", (f"{i}.jpg", JPEG_BYTES, "image/jpeg")) for i in range(3)],
    )

    assert response.status_code == 400
    assert "최대 2장" in response.json()["detail"]
    clova_http.assert_not_called()


@pytest.mark.parametrize("missing", ["url", "key"])
def test_reports_ocr_endpoint_returns_503_when_clova_config_missing(
    ocr_api: TestClient, ocr_settings: Settings, clova_http: Mock, missing: str
) -> None:
    if missing == "url":
        ocr_settings.clova_ocr_api_url = ""
    else:
        ocr_settings.clova_ocr_secret_key = SecretStr("")

    response = ocr_api.post(
        OCR_URL, files=[("files", ("sem.jpg", JPEG_BYTES, "image/jpeg"))]
    )

    assert response.status_code == 503
    assert "CLOVA_OCR_API_URL" in response.json()["detail"]
    assert "test-ocr-key" not in response.text
    clova_http.assert_not_called()
