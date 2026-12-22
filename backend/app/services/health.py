"""Health status application service."""

from app.schemas.health import HealthResponse


def get_health_status() -> HealthResponse:
    """Build the basic process health response."""
    return HealthResponse(status="ok")
