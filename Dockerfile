# syntax=docker/dockerfile:1

# --- 1단계: uv로 운영 의존성만 가상환경(.venv)에 설치 ---
FROM python:3.13-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# 의존성 파일만 먼저 복사해 앱 코드가 바뀌어도 패키지 레이어 캐시를 재사용합니다.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project


# --- 2단계: 최소 런타임 이미지 ---
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    LOG_FORMAT=json

WORKDIR /app

# 컨테이너 내부에서 root 권한을 쓰지 않도록 전용 계정을 만듭니다.
RUN useradd --create-home --shell /usr/sbin/nologin app

COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app alembic.ini ./alembic.ini
COPY --chown=app:app migrations ./migrations
COPY --chown=app:app app ./app

# 로컬 저장소(STORAGE_BACKEND=local)를 쓸 때 app 계정이 업로드 파일을 쓸 수 있어야 합니다.
RUN install -d -o app -g app data data/uploads

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
