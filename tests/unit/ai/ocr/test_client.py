import asyncio
import json
from email import policy
from email.parser import BytesParser
from io import BytesIO
from unittest.mock import Mock

import httpx
import pytest

from app.ai.ocr import client as client_module
from app.ai.ocr.client import ClovaOcrClient
from app.ai.ocr.exceptions import (
    OcrConfigError,
    OcrError,
    OcrTimeoutError,
    OcrUpstreamError,
)
from app.ai.ocr.schemas import OcrImageInput, OcrResult
from app.core.config import Settings
from tests.ocr_samples import (
    JPEG_BYTES,
    PNG_BYTES,
    SAMPLE_CLOVA_RESPONSE,
    TIFF_LE_BYTES,
)


def test_clova_client_sends_v2_multipart_and_parses_result(clova_http: Mock) -> None:
    client = ClovaOcrClient(
        api_url="https://clova-ocr.example.test/general",
        secret_key="secret-123",
    )
    image = OcrImageInput(filename="original-name.jpg", file=BytesIO(PNG_BYTES))
    result = asyncio.run(client.recognize_image(image, lang="en"))

    clova_http.assert_called_once()
    request = clova_http.call_args.args[0]
    assert request.method == "POST"
    assert request.headers["X-OCR-SECRET"] == "secret-123"
    assert b"original-name" not in request.content

    # 경계 문자열이나 JSON 공백에 의존하지 않고 두 multipart 항목을 확인합니다.
    header = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
    multipart = BytesParser(policy=policy.default).parsebytes(header + request.content)
    parts = {
        p.get_param("name", header="content-disposition"): p
        for p in multipart.iter_parts()
    }
    assert set(parts) == {"message", "file"}
    message = json.loads(parts["message"].get_payload(decode=True))
    assert message["version"] == "V2"
    assert message["lang"] == "en"
    assert message["requestId"]
    assert message["timestamp"] > 0
    assert message["images"] == [{"format": "png", "name": "sem-image"}]
    assert parts["file"].get_filename() == "image.png"
    assert parts["file"].get_content_type() == "image/png"
    assert parts["file"].get_payload(decode=True) == PNG_BYTES

    assert result.filename == image.filename
    assert result.full_text == "JEOL 15.0kV 10um\nWD10.2mm"
    assert (result.image_width, result.image_height) == (1280, 960)
    assert result.average_confidence == 0.91
    assert len(result.fields) == 4
    assert result.fields[2].text == "10um"
    assert len(result.fields[2].bounding_poly) == 4


@pytest.mark.parametrize(
    ("api_url", "secret_key"),
    [("  ", "key"), ("https://clova.example.test", "  "), ("", "")],
)
def test_missing_config_stops_before_http(
    api_url: str, secret_key: str, clova_http: Mock
) -> None:
    client = ClovaOcrClient(api_url=api_url, secret_key=secret_key)
    with pytest.raises(OcrConfigError):
        asyncio.run(
            client.recognize_image(
                OcrImageInput(filename="sem.jpg", file=BytesIO(JPEG_BYTES))
            )
        )

    clova_http.assert_not_called()


@pytest.mark.parametrize(
    ("outcome", "error"),
    [
        (httpx.ConnectError("private-detail"), OcrUpstreamError),
        (httpx.ReadTimeout("private-detail"), OcrTimeoutError),
        (httpx.Response(500, text="private-detail"), OcrUpstreamError),
        (httpx.Response(200, text="private-detail"), OcrUpstreamError),
        (httpx.Response(200, json=["private-detail"]), OcrUpstreamError),
        (
            httpx.Response(200, json={"images": [{"inferResult": "FAILURE"}]}),
            OcrUpstreamError,
        ),
    ],
    ids=[
        "connection",
        "timeout",
        "http-error",
        "invalid-json",
        "json-array",
        "inference",
    ],
)
def test_upstream_failure_returns_safe_error(
    clova_http: Mock, outcome: httpx.Response | httpx.HTTPError, error: type[OcrError]
) -> None:
    clova_http.side_effect = [outcome]
    client = ClovaOcrClient(api_url="https://clova.example.test", secret_key="key")
    image = OcrImageInput(filename="sem.jpg", file=BytesIO(JPEG_BYTES))

    with pytest.raises(error) as caught:
        asyncio.run(client.recognize_image(image))

    assert "private-detail" not in caught.value.message
    clova_http.assert_called_once()


def test_missing_config_logs_error(
    monkeypatch: pytest.MonkeyPatch, clova_http: Mock
) -> None:
    logger = Mock()
    monkeypatch.setattr(client_module, "logger", logger)
    client = ClovaOcrClient(api_url="", secret_key="")

    with pytest.raises(OcrConfigError):
        asyncio.run(client.recognize_images([]))

    logger.error.assert_called_once_with(
        "clova_ocr_failed", error_code="ocr_config_error", reason="config_missing"
    )


def test_invalid_file_logs_failure_without_http(
    monkeypatch: pytest.MonkeyPatch, clova_http: Mock
) -> None:
    logger = Mock()
    monkeypatch.setattr(client_module, "logger", logger)
    client = ClovaOcrClient(api_url="https://clova.example.test", secret_key="key")
    image = OcrImageInput(filename="customer-name.gif", file=BytesIO(b"GIF89a"))

    [outcome] = asyncio.run(client.recognize_images([image]))

    assert isinstance(outcome, OcrError)
    assert outcome.code == "invalid_file"
    clova_http.assert_not_called()
    logger.warning.assert_called_once_with(
        "clova_ocr_failed",
        error_code="invalid_file",
        reason="invalid_input",
        file_size_bytes=6,
    )


def test_empty_batch_skips_http(clova_http: Mock) -> None:
    client = ClovaOcrClient(api_url="https://clova.example.test", secret_key="key")
    assert asyncio.run(client.recognize_images([])) == []
    clova_http.assert_not_called()


def test_batch_limits_concurrency_and_preserves_input_order() -> None:
    images = [
        OcrImageInput(filename="first.jpg", file=BytesIO(JPEG_BYTES)),
        OcrImageInput(filename="second.png", file=BytesIO(PNG_BYTES)),
        OcrImageInput(filename="third.tiff", file=BytesIO(TIFF_LE_BYTES)),
    ]

    async def run_batch() -> None:
        active = peak = 0
        last_started = asyncio.Event()

        async def respond(request: httpx.Request) -> httpx.Response:
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            try:
                # 첫 번째 요청이 마지막에 끝나게 해 완료 순서와 입력 순서를 구분합니다.
                await asyncio.sleep(0)
                if JPEG_BYTES in request.content:
                    await last_started.wait()
                elif PNG_BYTES in request.content and not last_started.is_set():
                    raise httpx.ReadTimeout("timeout", request=request)
                elif TIFF_LE_BYTES in request.content:
                    last_started.set()
                return httpx.Response(200, json=SAMPLE_CLOVA_RESPONSE)
            finally:
                active -= 1

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            client = ClovaOcrClient(
                api_url="https://clova.example.test", secret_key="key", http_client=http
            )
            async with asyncio.timeout(3):
                outcomes = await client.recognize_images(images, max_concurrency=2)
            # 주입한 연결은 호출자가 같은 클라이언트로 실패한 한 장을 재시도할 수 있어야 합니다.
            assert not http.is_closed
            retry = await client.recognize_image(images[1])
            assert retry.filename == "second.png"
            assert not http.is_closed

        assert peak == 2
        first, second, third = outcomes
        assert isinstance(first, OcrResult) and first.filename == "first.jpg"
        assert isinstance(second, OcrTimeoutError)
        assert isinstance(third, OcrResult) and third.filename == "third.tiff"

    asyncio.run(run_batch())


def test_clova_secret_key_is_masked_in_settings_repr(ocr_settings: Settings) -> None:
    key = ocr_settings.clova_ocr_secret_key.get_secret_value()
    assert key not in repr(ocr_settings)
    assert key not in ocr_settings.model_dump_json()
