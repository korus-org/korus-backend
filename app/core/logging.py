import logging
import sys
from typing import Literal

import structlog


def configure_logging(
    *,
    log_level: str = "INFO",
    log_format: Literal["console", "json"] = "console",
) -> None:
    """structlog과 표준 logging을 통합 초기화합니다.

    - console: 로컬 개발 시 사람이 읽기 편한 컬러 로그로 출력합니다.
    - json: ELK(Filebeat/Logstash) 수집용 한 줄 JSON으로 stdout에 출력합니다.
    """
    level = getattr(logging, log_level.upper(), logging.INFO)

    # structlog과 표준 logging(uvicorn 등) 양쪽에 공통으로 적용할 전처리 파이프라인입니다.
    shared_processors: list[structlog.types.Processor] = [
        # 스프링의 MDC처럼 요청별 request_id 등을 모든 로그에 자동으로 합칩니다.
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    renderer: structlog.types.Processor = (
        structlog.processors.JSONRenderer(ensure_ascii=False)
        if log_format == "json"
        else structlog.dev.ConsoleRenderer()
    )

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(level)

    # uvicorn 기본 로그도 같은 포맷터를 타도록 정리하고, 중복 액세스 로그는 미들웨어로 일원화합니다.
    for logger_name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(logger_name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True

    access_logger = logging.getLogger("uvicorn.access")
    access_logger.handlers.clear()
    access_logger.propagate = False
    access_logger.disabled = True
