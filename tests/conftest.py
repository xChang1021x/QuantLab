"""Shared pytest fixtures for QuantLab tests."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app


@pytest.fixture
def client() -> Iterator[TestClient]:
    """Provide a FastAPI test client without external service dependencies."""

    with TestClient(app) as test_client:
        yield test_client
