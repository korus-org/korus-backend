import logging
import re
import sys
import traceback
from typing import Literal

import structlog

MASK = "***"

# 이 이름이거나 `_이름`으로 끝나는 필드는 값을 통째로 가립니다. `token_count` 같은 건수는 남습니다.
SENSITIVE_KEYS = (
    "api_key",
    "api_url",
    "authorization",
    "cookie",
    "customer_name",
    "database_url",
    "email",
    "filename",
    "password",
    "phone",
    "secret",
    "secret_key",
    "token",
)

# 아래 두 정규식은 `{0,30}`, `{1,64}`처럼 반복 횟수를 정해 둡니다. `*`나 `+`로 바꾸면 긴 글자가 들어올 때
# 걸리는 시간이 길이의 제곱으로 늘어, 요청 하나에 서버 전체가 멈춥니다.

# 주소는 어느 서버인지만 남기고 계정, 경로, 쿼리 문자열을 가립니다.
URL_PATTERN = re.compile(
    r"([a-zA-Z][a-zA-Z0-9+.\-]{0,30}://)(?:[^\s/\"']*@)?([^\s/\"'?#]*)([/?#][^\s\"']*)?"
)
EMAIL_PATTERN = re.compile(r"[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63})+")
# 한글 조사가 바로 붙어도 찾고, request_id 같은 영문·숫자 값 일부는 건드리지 않습니다.
PHONE_PATTERN = re.compile(
    r"(?<![0-9A-Za-z-])"
    r"(?:0\d{1,2}[-. )]\d{3,4}[-. ]\d{4}|01[016789]\d{7,8}|\+82[-. ]?1\d[-. ]?\d{3,4}[-. ]?\d{4})"
    r"(?![0-9A-Za-z-])"
)


def mask_text(text: str) -> str:
    """문장 속 주소, 이메일, 전화번호를 가립니다."""
    text = URL_PATTERN.sub(
        lambda m: m[1] + m[2] + (f"/{MASK}" if m[3] not in (None, "/") else m[3] or ""),
        text,
    )
    text = EMAIL_PATTERN.sub(MASK, text)
    return PHONE_PATTERN.sub(MASK, text)


def is_sensitive_key(key: str) -> bool:
    name = key.lower().replace("-", "_")
    return any(name == word or name.endswith(f"_{word}") for word in SENSITIVE_KEYS)


def mask_value(value: object) -> object:
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, dict):
        return {
            key: MASK if is_sensitive_key(str(key)) else mask_value(item)
            for key, item in value.items()
        }
    if isinstance(value, list | tuple):
        return [mask_value(item) for item in value]
    if isinstance(value, BaseException):
        return type(value).__name__
    return mask_text(str(value))


def mask_sensitive_values(
    _: object, __: str, event_dict: structlog.types.EventDict
) -> structlog.types.EventDict:
    """실수로 넘긴 민감한 값이 출력되기 전에 가리는 마지막 안전장치입니다."""
    for key, value in event_dict.items():
        # `_record`처럼 `_`로 시작하는 값은 structlog가 내부에서 씁니다.
        if key.startswith("_"):
            continue
        event_dict[key] = MASK if is_sensitive_key(key) else mask_value(value)
    return event_dict


def list_stack_lines(error: BaseException | None, seen: set[int]) -> list[str]:
    """원인 예외까지 따라가며 호출 위치와 예외 종류만 모읍니다."""
    if error is None or id(error) in seen:
        return []
    seen.add(id(error))
    cause = error.__cause__
    if cause is None and not error.__suppress_context__:
        cause = error.__context__
    lines = list_stack_lines(cause, seen)
    lines += traceback.format_tb(error.__traceback__)
    lines.append(f"{type(error).__qualname__}\n")
    if isinstance(error, BaseExceptionGroup):
        for item in error.exceptions:
            lines += list_stack_lines(item, seen)
    return lines


def format_exception_without_message(
    _: object, __: str, event_dict: structlog.types.EventDict
) -> structlog.types.EventDict:
    """예외 메시지에는 입력값이 섞일 수 있어 스택과 예외 종류만 남깁니다."""
    exc_info = event_dict.pop("exc_info", None)
    if not exc_info:
        return event_dict
    if isinstance(exc_info, BaseException):
        error = exc_info
    elif isinstance(exc_info, tuple):
        error = exc_info[1]
    else:
        error = sys.exc_info()[1]
    if error is not None:
        event_dict["exception"] = "".join(list_stack_lines(error, set()))
    return event_dict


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
        format_exception_without_message,
        mask_sensitive_values,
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

    # httpx는 INFO에서 호출 주소 전체를 남깁니다. CLOVA 주소 경로에는 호출 식별값이 들어 있습니다.
    for logger_name in ("httpx", "httpcore"):
        logging.getLogger(logger_name).setLevel(logging.WARNING)

    access_logger = logging.getLogger("uvicorn.access")
    access_logger.handlers.clear()
    access_logger.propagate = False
    access_logger.disabled = True
