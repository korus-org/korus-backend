import asyncio
import json
import time
import uuid
from collections.abc import Sequence

import httpx
import structlog

from app.ai.ocr.exceptions import (
    OcrConfigError,
    OcrError,
    OcrTimeoutError,
    OcrUpstreamError,
)
from app.ai.ocr.parser import (
    detect_image_format,
    get_file_size_bytes,
    parse_clova_response,
)
from app.ai.ocr.schemas import OcrImageInput, OcrResult

logger = structlog.get_logger(__name__)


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

    def check_config(self) -> None:
        """외부 요청 전에 필수 환경변수 설정 여부를 확인합니다."""
        if not self._api_url or not self._secret_key:
            # 설정이 없으면 모든 OCR 요청이 503이 되므로, 사람이 고쳐야 하는 문제로 남깁니다.
            logger.error(
                "clova_ocr_failed",
                error_code=OcrConfigError.code,
                reason="config_missing",
            )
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
        self.check_config()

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
        self.check_config()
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
        file_size_bytes = get_file_size_bytes(image.file)
        try:
            image_format, media_type = detect_image_format(
                image.file,
                max_file_size_bytes=self._max_file_size_bytes,
            )
        except OcrError as exc:
            # CLOVA에 보내기 전에 걸러진 파일도 실패 원인별로 집계할 수 있게 남깁니다.
            logger.warning(
                "clova_ocr_failed",
                error_code=exc.code,
                reason="invalid_input",
                file_size_bytes=file_size_bytes,
            )
            raise

        # CLOVA OCR multipart 요청에는 파일 바이트와 함께 message JSON을 전달합니다.
        clova_request_id = str(uuid.uuid4())
        request_logger = logger.bind(
            clova_request_id=clova_request_id,
            image_format=image_format,
            file_size_bytes=file_size_bytes,
        )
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

        # 올린 파일 이름에 업체명이 포함될 수 있어 외부 OCR 요청에는 고정 이름을 보냅니다.
        safe_upload_name = f"image.{image_format}"
        try:
            response = await client.post(
                self._api_url,
                headers={"X-OCR-SECRET": self._secret_key},
                data={"message": json.dumps(message)},
                files={"file": (safe_upload_name, image.file, media_type)},
            )
        except httpx.TimeoutException as exc:
            duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
            request_logger.warning(
                "clova_ocr_failed",
                duration_ms=duration_ms,
                error_code=OcrTimeoutError.code,
            )
            raise OcrTimeoutError(
                "CLOVA OCR 응답 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요."
            ) from exc
        except httpx.HTTPError as exc:
            duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
            request_logger.warning(
                "clova_ocr_failed",
                duration_ms=duration_ms,
                error_code=OcrUpstreamError.code,
                reason="network_error",
            )
            raise OcrUpstreamError("CLOVA OCR 서버에 연결하지 못했습니다.") from exc

        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        if response.status_code != httpx.codes.OK:
            request_logger.warning(
                "clova_ocr_failed",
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
            request_logger.warning(
                "clova_ocr_failed",
                duration_ms=duration_ms,
                error_code=OcrUpstreamError.code,
                reason="invalid_json",
            )
            raise OcrUpstreamError("CLOVA OCR 응답을 해석하지 못했습니다.") from exc

        try:
            if not isinstance(payload, dict):
                raise OcrUpstreamError("CLOVA OCR 응답 형식이 올바르지 않습니다.")
            result = parse_clova_response(image.filename, payload)
        except OcrUpstreamError:
            request_logger.warning(
                "clova_ocr_failed",
                duration_ms=duration_ms,
                error_code=OcrUpstreamError.code,
                reason="invalid_response",
            )
            raise

        # 의뢰자 정보와 OCR 원문 텍스트는 보안 규칙상 로그에 남기지 않고 운영 지표만 기록합니다.
        request_logger.info(
            "clova_ocr_succeeded",
            duration_ms=duration_ms,
            field_count=len(result.fields),
            average_confidence=result.average_confidence,
        )
        return result
