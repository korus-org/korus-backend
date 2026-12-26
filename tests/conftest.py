from collections.abc import Iterator
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.main import app
from tests.ocr_samples import SAMPLE_CLOVA_RESPONSE


@pytest.fixture
def ocr_settings() -> Settings:
    return Settings(
        _env_file=None,
        clova_ocr_api_url="https://clova-ocr.example.test/general",
        clova_ocr_secret_key=SecretStr("test-ocr-key"),
        clova_ocr_timeout_seconds=10.0,
        ocr_max_file_size_mb=1,
        ocr_max_files_per_request=10,
        ocr_max_concurrency=3,
        ocr_low_confidence_threshold=0.85,
    )


@pytest.fixture
def clova_http(monkeypatch: pytest.MonkeyPatch) -> Mock:
    # 실제 클라이언트의 요청 생성과 응답 파싱을 거치고 네트워크 전송만 대체합니다.
    send = Mock(return_value=httpx.Response(200, json=SAMPLE_CLOVA_RESPONSE))
    transport = httpx.MockTransport(send)
    monkeypatch.setattr(
        httpx.AsyncHTTPTransport, "handle_async_request", transport.handle_async_request
    )
    return send


@pytest.fixture
def ocr_api(
    monkeypatch: pytest.MonkeyPatch, ocr_settings: Settings, clova_http: Mock
) -> Iterator[TestClient]:
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: ocr_settings)
    with TestClient(app) as client:
        yield client
