import asyncio
import json
import time
import uuid
from collections.abc import Sequence
from typing import Any

import httpx
import structlog

from app.ai.ocr.exceptions import (
    OcrConfigError,
    OcrError,
    OcrFileTooLargeError,
    OcrInvalidFileError,
    OcrTimeoutError,
    OcrUpstreamError,
)
from app.ai.ocr.schemas import OcrField, OcrImageInput, OcrPoint, OcrResult

logger = structlog.get_logger(__name__)

# 확장자만 믿으면 위조되거나 손상된 파일이 외부 API로 나갈 수 있어 파일 시그니처(매직 바이트)로 판별합니다.
_JPEG_MAGIC = b"\xff\xd8\xff"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_TIFF_LE_MAGIC = b"II*\x00"
_TIFF_BE_MAGIC = b"MM\x00*"


def detect_image_format(content: bytes, *, max_file_size_bytes: int) -> tuple[str, str]:
    """이미지 크기와 매직 바이트를 검증하고 (CLOVA 포맷, MIME 타입)을 반환합니다."""
    if not content:
        raise OcrInvalidFileError("빈 파일은 OCR을 수행할 수 없습니다.")

    if len(content) > max_file_size_bytes:
        max_mb = max_file_size_bytes / (1024 * 1024)
        raise OcrFileTooLargeError(
            f"파일 크기가 최대 허용 크기({max_mb:.0f}MB)를 초과했습니다."
        )

    if content.startswith(_JPEG_MAGIC):
        return "jpg", "image/jpeg"
    if content.startswith(_PNG_MAGIC):
        return "png", "image/png"
    if content.startswith((_TIFF_LE_MAGIC, _TIFF_BE_MAGIC)):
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


def _parse_clova_response(filename: str, payload: dict[str, Any]) -> OcrResult:
    """CLOVA General OCR V2 응답 JSON을 내부 OcrResult 모델로 변환합니다."""
    images = payload.get("images")
    if not isinstance(images, list) or not images:
        raise OcrUpstreamError("CLOVA OCR 응답에 이미지 결과가 없습니다.")

    image_data = images[0]
    if not isinstance(image_data, dict):
        raise OcrUpstreamError("CLOVA OCR 응답 형식이 올바르지 않습니다.")

    infer_result = image_data.get("inferResult")
    if infer_result != "SUCCESS":
        raise OcrUpstreamError("CLOVA OCR 이미지 인식에 실패했습니다.")

    raw_fields = image_data.get("fields") or []
    fields: list[OcrField] = []
    for idx, raw_field in enumerate(raw_fields):
        if not isinstance(raw_field, dict):
            continue
        vertices = (raw_field.get("boundingPoly") or {}).get("vertices") or []
        points = [
            OcrPoint(x=float(v["x"]), y=float(v["y"]))
            for v in vertices
            if isinstance(v, dict) and "x" in v and "y" in v
        ]
        fields.append(
            OcrField(
                index=idx,
                text=str(raw_field.get("inferText", "")),
                confidence=float(raw_field.get("inferConfidence", 0.0)),
                line_break=bool(raw_field.get("lineBreak", False)),
                bounding_poly=points,
            )
        )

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


class ClovaOcrClient:
    """네이버 클라우드 CLOVA General OCR V2 비동기 클라이언트입니다."""

    def __init__(
        self,
        *,
        api_url: str,
        secret_key: str,
        timeout_seconds: float = 30.0,
        max_file_size_bytes: int = 20 * 1024 * 1024,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_url = api_url.strip()
        self._secret_key = secret_key.strip()
        self._timeout_seconds = timeout_seconds
        self._max_file_size_bytes = max_file_size_bytes
        self._http_client = http_client

    def validate_config(self) -> None:
        """외부 요청 전에 필수 환경변수 설정 여부를 확인합니다."""
        if not self._api_url or not self._secret_key:
            raise OcrConfigError(
                "CLOVA OCR 설정이 누락되었습니다. CLOVA_OCR_API_URL과 CLOVA_OCR_SECRET_KEY를 확인해 주세요."
            )

    async def recognize_image(
        self,
        image: OcrImageInput,
        *,
        lang: str = "ko",
    ) -> OcrResult:
        """단일 이미지를 CLOVA OCR로 전송해 텍스트와 좌표를 추출합니다."""
        self.validate_config()

        if self._http_client is not None:
            return await self._send_single_image(self._http_client, image, lang=lang)

        async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
            return await self._send_single_image(client, image, lang=lang)

    async def recognize_images(
        self,
        images: Sequence[OcrImageInput],
        *,
        lang: str = "ko",
        max_concurrency: int = 5,
    ) -> list[OcrResult | OcrError]:
        """여러 이미지를 동시성 제한 하에 병렬로 OCR 처리하고 이미지별 결과를 반환합니다."""
        self.validate_config()
        if not images:
            return []

        semaphore = asyncio.Semaphore(max(1, max_concurrency))

        async def _run_one(
            client: httpx.AsyncClient,
            image: OcrImageInput,
        ) -> OcrResult | OcrError:
            async with semaphore:
                try:
                    return await self._send_single_image(client, image, lang=lang)
                except OcrError as exc:
                    return exc

        if self._http_client is not None:
            return list(
                await asyncio.gather(
                    *(_run_one(self._http_client, img) for img in images)
                )
            )

        # 여러 장을 처리할 때 TCP/TLS 연결을 재사용하도록 클라이언트를 한 번만 생성합니다.
        async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
            return list(
                await asyncio.gather(*(_run_one(client, img) for img in images))
            )

    async def _send_single_image(
        self,
        client: httpx.AsyncClient,
        image: OcrImageInput,
        *,
        lang: str,
    ) -> OcrResult:
        image_format, media_type = detect_image_format(
            image.content,
            max_file_size_bytes=self._max_file_size_bytes,
        )

        # CLOVA OCR multipart 요청에는 파일 바이트와 함께 message JSON을 전달합니다.
        clova_request_id = str(uuid.uuid4())
        file_size_bytes = len(image.content)
        started_at = time.perf_counter()
        message = {
            "version": "V2",
            "requestId": clova_request_id,
            "timestamp": int(time.time() * 1000),
            "lang": lang,
            "images": [
                {
                    "format": image_format,
                    "name": "sem-image",
                }
            ],
        }

        try:
            response = await client.post(
                self._api_url,
                headers={"X-OCR-SECRET": self._secret_key},
                data={"message": json.dumps(message)},
                files={
                    "file": (
                        image.filename or f"image.{image_format}",
                        image.content,
                        media_type,
                    )
                },
            )
        except httpx.TimeoutException as exc:
            duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
            logger.warning(
                "clova_ocr_failed",
                clova_request_id=clova_request_id,
                image_format=image_format,
                file_size_bytes=file_size_bytes,
                duration_ms=duration_ms,
                error_code=OcrTimeoutError.code,
            )
            raise OcrTimeoutError(
                "CLOVA OCR 응답 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요."
            ) from exc
        except httpx.HTTPError as exc:
            duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
            logger.warning(
                "clova_ocr_failed",
                clova_request_id=clova_request_id,
                image_format=image_format,
                file_size_bytes=file_size_bytes,
                duration_ms=duration_ms,
                error_code=OcrUpstreamError.code,
                reason="network_error",
            )
            raise OcrUpstreamError("CLOVA OCR 서버에 연결하지 못했습니다.") from exc

        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        if response.status_code != httpx.codes.OK:
            logger.warning(
                "clova_ocr_failed",
                clova_request_id=clova_request_id,
                image_format=image_format,
                file_size_bytes=file_size_bytes,
                duration_ms=duration_ms,
                status_code=response.status_code,
                error_code=OcrUpstreamError.code,
                reason="http_error",
            )
            raise OcrUpstreamError(
                f"CLOVA OCR 요청이 실패했습니다 (HTTP {response.status_code})."
            )

        try:
            payload = response.json()
        except ValueError as exc:
            logger.warning(
                "clova_ocr_failed",
                clova_request_id=clova_request_id,
                image_format=image_format,
                file_size_bytes=file_size_bytes,
                duration_ms=duration_ms,
                error_code=OcrUpstreamError.code,
                reason="invalid_json",
            )
            raise OcrUpstreamError("CLOVA OCR 응답을 해석하지 못했습니다.") from exc

        if not isinstance(payload, dict):
            raise OcrUpstreamError("CLOVA OCR 응답 형식이 올바르지 않습니다.")

        result = _parse_clova_response(image.filename, payload)
        # 의뢰자 정보와 OCR 원문 텍스트는 보안 규칙상 로그에 남기지 않고 운영 지표만 기록합니다.
        logger.info(
            "clova_ocr_succeeded",
            clova_request_id=clova_request_id,
            image_format=image_format,
            file_size_bytes=file_size_bytes,
            duration_ms=duration_ms,
            field_count=len(result.fields),
            average_confidence=result.average_confidence,
        )
        return result
