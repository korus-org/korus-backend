import time
import uuid
from collections.abc import Awaitable, Callable

import structlog
from fastapi import FastAPI, Request, Response
from prometheus_fastapi_instrumentator import Instrumentator

from app.api.v1.router import router as v1_router
from app.core.config import get_settings
from app.core.logging import configure_logging

_settings = get_settings()
configure_logging(log_level=_settings.log_level, log_format=_settings.log_format)

logger = structlog.get_logger(__name__)

app = FastAPI(title="korus-backend")
app.include_router(v1_router)


@app.middleware("http")
async def request_logging_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """요청마다 X-Request-ID를 바인딩하고 처리 시간과 상태 코드를 구조화 로그로 남깁니다."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=request_id)

    started_at = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
        logger.exception(
            "http_request_failed",
            method=request.method,
            path=request.url.path,
            duration_ms=duration_ms,
        )
        structlog.contextvars.clear_contextvars()
        raise

    duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
    response.headers["X-Request-ID"] = request_id

    # Prometheus가 주기적으로 긁어가는 /metrics는 로그 저장소를 채우지 않도록 DEBUG로 낮춥니다.
    log_method = logger.debug if request.url.path == "/metrics" else logger.info
    log_method(
        "http_request_completed",
        method=request.method,
        path=request.url.path,
        status_code=response.status_code,
        duration_ms=duration_ms,
    )
    structlog.contextvars.clear_contextvars()
    return response


# Prometheus가 읽는 /metrics입니다. LLM 답변처럼 느린 API도 구분되도록 응답 시간을 60초까지 나눠 셉니다.
Instrumentator(excluded_handlers=["^/metrics$"]).instrument(
    app, latency_lowr_buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 30, 60)
).expose(app, include_in_schema=False)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
