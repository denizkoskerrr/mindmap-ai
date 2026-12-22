"""Health check endpoint."""

from fastapi import APIRouter

from app.schemas.health import HealthResponse
from app.services.health import get_health_status

router = APIRouter()


@router.get("/health", response_model=HealthResponse, tags=["health"])
def read_health() -> HealthResponse:
    """Return the current API process health status."""
    return get_health_status()
