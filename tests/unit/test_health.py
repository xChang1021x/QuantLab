"""Tests for the public health endpoint."""

from fastapi.testclient import TestClient


def test_health_check_returns_ok(client: TestClient) -> None:
    """The health endpoint returns the stable public response contract."""

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "QuantLab",
        "version": "0.1.0",
    }
