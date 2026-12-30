import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from app.api.schemas import ErrorResponse
from app.api.v1.router import router as v1_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import DbSession, check_db_connection, close_engine

_settings = get_settings()
configure_logging(log_level=_settings.log_level, log_format=_settings.log_format)

logger = structlog.get_logger(__name__)

# 요청 번호는 모든 로그와 응답 헤더에 그대로 나가므로 짧고 단순한 글자만 받습니다.
REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """앱 종료 시 DB 커넥션 풀을 안전하게 닫습니다."""
    yield
    close_engine()


app = FastAPI(title="korus-backend", lifespan=lifespan)
app.include_router(v1_router)


class HealthResponse(BaseModel):
    status: str = Field(description="서버가 요청에 응답하면 ok")


class DbHealthResponse(BaseModel):
    """데이터베이스 연결 상태 응답입니다."""

    status: str = Field(description="DB에 연결되면 ok, DB를 끈 환경에서는 disabled")
    is_pgvector_enabled: bool = Field(
        description="PostgreSQL에 pgvector 확장이 활성화되어 있는지 여부"
    )


def get_request_id(request: Request) -> str:
    """보낸 쪽이 정한 요청 번호를 쓰고, 없거나 형식에 맞지 않으면 새로 만듭니다."""
    request_id = request.headers.get("X-Request-ID", "")
    if REQUEST_ID_PATTERN.fullmatch(request_id):
        return request_id
    return uuid.uuid4().hex


@app.middleware("http")
async def request_logging_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """요청마다 X-Request-ID를 바인딩하고 처리 시간과 상태 코드를 구조화 로그로 남깁니다."""
    request_id = get_request_id(request)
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
        # 예외를 그대로 넘기면 CORS 헤더 없는 500이 나가서, 화면에 CORS 오류로 잘못 보입니다.
        return JSONResponse(
            status_code=500,
            content={"detail": "서버에서 오류가 발생했습니다."},
            headers={"X-Request-ID": request_id},
        )

    if response.status_code == 413:
        # `max_body_size`를 넘으면 FastAPI가 영어 문장으로 413을 보냅니다. 팀 규칙대로 400과 한국어로 바꿉니다.
        logger.warning("http_request_blocked", error_code="request_too_large")
        response = JSONResponse(
            status_code=400,
            content={"detail": "요청이 너무 큽니다. 파일 크기나 개수를 줄여 주세요."},
        )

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

# 화면(React)은 API와 주소가 달라서, 허용한 주소가 아니면 브라우저가 응답을 막습니다.
# 마지막에 등록한 미들웨어가 가장 바깥에서 실행됩니다. 오류 응답에도 CORS 헤더가 붙도록 맨 뒤에 둡니다.
app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.cors_allow_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)


@app.get(
    "/health",
    tags=["시스템"],
    summary="서버 상태 확인",
    description="백엔드 서버가 요청에 응답할 수 있는지 확인합니다.",
)
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@app.get(
    "/health/db",
    tags=["시스템"],
    summary="PostgreSQL 연결 확인",
    description="PostgreSQL 연결과 pgvector 확장 활성화 여부를 확인합니다.",
    responses={
        503: {
            "model": ErrorResponse,
            "description": "PostgreSQL에 연결할 수 없습니다.",
        },
    },
)
def health_db(db: DbSession) -> DbHealthResponse:
    # DB를 일부러 끈 환경을 장애(503)와 구분합니다.
    if db.bind is None:
        return DbHealthResponse(status="disabled", is_pgvector_enabled=False)
    try:
        is_pgvector_enabled = check_db_connection(db)
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="데이터베이스에 연결할 수 없습니다.",
        ) from exc
    return DbHealthResponse(status="ok", is_pgvector_enabled=is_pgvector_enabled)
