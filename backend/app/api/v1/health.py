"""Health and readiness probe endpoints."""

from fastapi import APIRouter, Depends, Response, status

from app.api.dependencies import get_health_service
from app.schemas.health import HealthResponse
from app.services.health_service import HealthService

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse)
async def get_health(
    health_service: HealthService = Depends(get_health_service),
) -> HealthResponse:
    """Liveness probe indicating the FastAPI process is running."""
    return await health_service.check_liveness()


@router.get("/ready", response_model=HealthResponse)
async def get_readiness(
    response: Response,
    health_service: HealthService = Depends(get_health_service),
) -> HealthResponse:
    """Readiness probe verifying database and cache availability."""
    ready, payload = await health_service.check_readiness()
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return payload
