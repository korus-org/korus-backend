import re
import time

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.logging import mask_text
from app.main import app

OCR_URL = "/api/v1/reports/ocr"
# .env에 다른 값을 적은 컴퓨터에서도 통과하도록 실제 설정에서 읽습니다.
SETTINGS = get_settings()


def test_too_large_request_is_rejected_before_body_is_read() -> None:
    # 본문은 비우고 크기만 크게 알립니다. 본문을 받은 뒤에 확인하면 이 테스트가 실패합니다.
    response = TestClient(app).post(
        OCR_URL,
        headers={
            "Origin": SETTINGS.cors_allow_origin_list[0],
            "Content-Type": "multipart/form-data; boundary=korus",
            "Content-Length": str(SETTINGS.ocr_max_request_size_bytes + 1),
        },
    )

    assert response.status_code == 400
    assert "너무 큽니다" in response.json()["detail"]
    # CORS 헤더가 없으면 화면에서 이 안내를 읽지 못합니다.
    assert "Access-Control-Allow-Origin" in response.headers


def test_too_many_small_files_are_rejected_while_receiving() -> None:
    small_file = ("files", ("small.jpg", b"x", "image/jpeg"))
    file_count = SETTINGS.ocr_max_files_per_request * 2 + 1
    response = TestClient(app).post(OCR_URL, files=[small_file] * file_count)

    assert response.status_code == 400
    # 라우터의 "최대 10장" 안내가 나오면 파일을 모두 받은 뒤에 거절한 것입니다.
    assert "최대" not in response.json()["detail"]


def test_text_fields_are_rejected_by_ocr() -> None:
    response = TestClient(app).post(OCR_URL, files={"files": (None, "text")})

    assert response.status_code == 400


@pytest.mark.parametrize("request_id", ["a" * 65, "id with space", "<b>id</b>"])
def test_invalid_request_id_is_replaced(request_id: str) -> None:
    response = TestClient(app).get("/health", headers={"X-Request-ID": request_id})

    assert re.fullmatch(r"[0-9a-f]{32}", response.headers["X-Request-ID"])


@pytest.mark.parametrize(
    "text",
    ["a" * 50_000, "a." * 25_000, "a@" + "a" * 50_000],
    ids=["letters", "dots", "email"],
)
def test_long_text_is_masked_without_stopping_server(text: str) -> None:
    started_at = time.perf_counter()
    mask_text(text)

    # 길이의 제곱으로 느려지던 때는 8초쯤 걸렸고, 지금은 0.1초 안에 끝납니다.
    assert time.perf_counter() - started_at < 2
