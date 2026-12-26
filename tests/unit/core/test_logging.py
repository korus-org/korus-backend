import json
import logging
from collections.abc import Callable, Iterator
from typing import Any
from unittest.mock import Mock

import httpx
import pytest
import structlog
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.main import app
from tests.ocr_samples import INVALID_CLOVA_RESPONSE, JPEG_BYTES, PNG_BYTES


@pytest.fixture(autouse=True)
def reset_logging() -> Iterator[None]:
    yield
    settings = get_settings()
    configure_logging(log_level=settings.log_level, log_format=settings.log_format)


def test_request_id_header_is_generated_and_echoed() -> None:
    client = TestClient(app)

    auto_resp = client.get("/health")
    assert auto_resp.status_code == 200
    assert auto_resp.headers.get("X-Request-ID")

    custom_resp = client.get("/health", headers={"X-Request-ID": "trace-abc-123"})
    assert custom_resp.status_code == 200
    assert custom_resp.headers.get("X-Request-ID") == "trace-abc-123"


def test_json_logging_propagates_request_id_and_excludes_sensitive_ocr_data(
    capsys: pytest.CaptureFixture[str], ocr_api: TestClient, ocr_settings: Settings
) -> None:
    configure_logging(log_level="INFO", log_format="json")
    response = ocr_api.post(
        "/api/v1/reports/ocr",
        headers={"X-Request-ID": "req-elk-001"},
        files=[("files", ("client_secret_name.jpg", JPEG_BYTES, "image/jpeg"))],
    )
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req-elk-001"

    captured_out = capsys.readouterr().out
    raw_lines = [line for line in captured_out.splitlines() if line.strip()]
    parsed_logs = [json.loads(line) for line in raw_lines]

    events = {entry["event"]: entry for entry in parsed_logs}
    assert "clova_ocr_succeeded" in events
    assert "report_ocr_batch_completed" in events
    assert "http_request_completed" in events

    # 한 요청의 모든 로그에 같은 request_id와 ELK 기본 필드가 들어가야 합니다.
    for event_name in (
        "clova_ocr_succeeded",
        "report_ocr_batch_completed",
        "http_request_completed",
    ):
        entry = events[event_name]
        assert entry["request_id"] == "req-elk-001"
        assert entry["level"] == "info"
        assert "timestamp" in entry
        assert "duration_ms" in entry

    assert events["clova_ocr_succeeded"]["field_count"] == 4
    assert events["clova_ocr_succeeded"]["image_format"] == "jpg"
    assert events["report_ocr_batch_completed"]["succeeded_count"] == 1
    assert events["report_ocr_batch_completed"]["low_confidence_total"] == 1

    # 시크릿 키, 파일명, OCR 원문 텍스트는 로그에 남지 않아야 합니다.
    for forbidden in (
        ocr_settings.clova_ocr_secret_key.get_secret_value(),
        "client_secret_name.jpg",
        "15.0kV",
        "WD10.2mm",
        "JEOL",
    ):
        assert forbidden not in captured_out


def test_failed_ocr_logs_only_metrics_and_safe_error_codes(
    capsys: pytest.CaptureFixture[str],
    ocr_api: TestClient,
    ocr_settings: Settings,
    clova_http: Mock,
) -> None:
    configure_logging(log_level="INFO", log_format="json")
    clova_http.side_effect = [
        httpx.ReadTimeout("private-network-error"),
        httpx.Response(200, json=INVALID_CLOVA_RESPONSE),
    ]

    response = ocr_api.post(
        "/api/v1/reports/ocr",
        headers={"X-Request-ID": "req-ocr-failed"},
        files=[
            ("files", ("customer-a.jpg", JPEG_BYTES, "image/jpeg")),
            ("files", ("customer-b.png", PNG_BYTES, "image/png")),
        ],
    )

    assert response.status_code == 200
    assert response.json()["failed_count"] == 2
    captured = capsys.readouterr().out
    logs = [json.loads(line) for line in captured.splitlines() if line.strip()]
    failures = [entry for entry in logs if entry["event"] == "clova_ocr_failed"]
    assert {entry["error_code"] for entry in failures} == {
        "ocr_timeout",
        "ocr_upstream_error",
    }
    assert len({entry["clova_request_id"] for entry in failures}) == 2
    for entry in failures:
        assert entry["request_id"] == "req-ocr-failed"
        assert entry["level"] == "warning"
        assert entry["duration_ms"] >= 0
    batch = next(
        entry for entry in logs if entry["event"] == "report_ocr_batch_completed"
    )
    assert (batch["failed_count"], batch["succeeded_count"]) == (2, 0)

    for forbidden in (
        ocr_settings.clova_ocr_secret_key.get_secret_value(),
        "private-network-error",
        "private-text",
        "private-confidence",
    ):
        assert forbidden not in captured
        assert forbidden not in response.text
    assert "customer-a.jpg" not in captured and "customer-b.png" not in captured


def test_sensitive_values_are_masked(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(log_level="INFO", log_format="json")

    structlog.get_logger("test").info(
        "masking_checked",
        secret_key="s3cret",
        filename="업체명.jpg",
        headers={"Authorization": "Bearer abc"},
        note="담당 kim@example.com, 010-1234-5678로 연락",
        target="postgresql+psycopg://user:pw@db:5432/korus",
        token_count=3,
        request_id="a01012345678b",
    )

    entry = json.loads(capsys.readouterr().out)
    assert entry["secret_key"] == "***"
    assert entry["filename"] == "***"
    assert entry["headers"] == {"Authorization": "***"}
    assert entry["note"] == "담당 ***, ***로 연락"
    assert entry["target"] == "postgresql+psycopg://db:5432/***"
    assert entry["token_count"] == 3
    assert entry["request_id"] == "a01012345678b"


@pytest.mark.parametrize(
    "get_logger", [structlog.get_logger, logging.getLogger], ids=["structlog", "stdlib"]
)
def test_exception_log_drops_message(
    capsys: pytest.CaptureFixture[str], get_logger: Callable[[str], Any]
) -> None:
    configure_logging(log_level="INFO", log_format="json")

    try:
        try:
            raise KeyError("private-cause")
        except KeyError as exc:
            raise ValueError("private-message") from exc
    except ValueError:
        get_logger("test").exception("task_failed")

    output = capsys.readouterr().out
    entry = json.loads(output)
    assert "KeyError" in entry["exception"]
    assert "ValueError" in entry["exception"]
    assert "test_exception_log_drops_message" in entry["exception"]
    # 스택에는 소스 코드 줄이 보이므로, 메시지가 붙는 `종류: 메시지` 형태가 없는지 확인합니다.
    assert "ValueError: " not in output
    assert "KeyError: " not in output
    assert "'private-cause'" not in output


def test_httpx_request_url_is_not_logged(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(log_level="INFO", log_format="json")
    transport = httpx.MockTransport(lambda _: httpx.Response(200))

    with httpx.Client(transport=transport) as client:
        client.get("https://clova.example.test/custom/v1/private-invoke-key")

    assert capsys.readouterr().out == ""
