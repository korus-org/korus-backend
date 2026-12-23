from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator

from app.api.v1.router import router as v1_router

app = FastAPI(title="korus-backend")
app.include_router(v1_router)

# Prometheus가 읽는 /metrics입니다. LLM 답변처럼 느린 API도 구분되도록 응답 시간을 60초까지 나눠 셉니다.
Instrumentator(excluded_handlers=["^/metrics$"]).instrument(
    app, latency_lowr_buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 30, 60)
).expose(app, include_in_schema=False)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
