from fastapi.testclient import TestClient

from app.main import app


def test_metrics_counts_requests_by_route() -> None:
    client = TestClient(app)
    client.get("/health")
    client.get("/metrics")

    body = client.get("/metrics").text

    assert 'http_requests_total{handler="/health",method="GET",status="2xx"}' in body
    assert 'http_request_duration_seconds_bucket{handler="/health",le="60.0"' in body
    assert 'handler="/metrics"' not in body


def test_metrics_is_not_in_api_docs() -> None:
    assert "/metrics" not in TestClient(app).get("/openapi.json").json()["paths"]
