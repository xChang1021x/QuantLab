"""Health check endpoint."""

from fastapi import APIRouter

from backend.app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Check service health")
def health_check() -> HealthResponse:
    """Return the availability status of the QuantLab API."""

    return HealthResponse(status="ok", service="QuantLab", version="0.1.0")
