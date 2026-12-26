import json
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.ai.ocr.client import ClovaOcrClient
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.features.reports.router import get_ocr_client
from app.main import app
from tests.test_ocr import JPEG_BYTES, SAMPLE_CLOVA_RESPONSE


@pytest.fixture(autouse=True)
def reset_logging_and_overrides() -> Iterator[None]:
    yield
    app.dependency_overrides.clear()
    configure_logging(log_level="INFO", log_format="console")


def test_request_id_header_is_generated_and_echoed() -> None:
    client = TestClient(app)

    auto_resp = client.get("/health")
    assert auto_resp.status_code == 200
    assert auto_resp.headers.get("X-Request-ID")

    custom_resp = client.get("/health", headers={"X-Request-ID": "trace-abc-123"})
    assert custom_resp.status_code == 200
    assert custom_resp.headers.get("X-Request-ID") == "trace-abc-123"


def test_json_logging_propagates_request_id_and_excludes_sensitive_ocr_data(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(log_level="INFO", log_format="json")

    settings = Settings(
        clova_ocr_api_url="https://clova-ocr.example.test/general",
        clova_ocr_secret_key=SecretStr("super-secret-ocr-key"),
    )

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=SAMPLE_CLOVA_RESPONSE)

    mock_http_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ocr_client = ClovaOcrClient(
        api_url=settings.clova_ocr_api_url,
        secret_key=settings.clova_ocr_secret_key.get_secret_value(),
        http_client=mock_http_client,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_ocr_client] = lambda: ocr_client

    response = TestClient(app).post(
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
        "super-secret-ocr-key",
        "client_secret_name.jpg",
        "15.0kV",
        "WD10.2mm",
        "JEOL",
    ):
        assert forbidden not in captured_out
