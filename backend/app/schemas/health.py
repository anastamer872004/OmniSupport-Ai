"""Health and readiness API schemas."""

from pydantic import BaseModel


class ComponentHealth(BaseModel):
    """Operational state of an individual runtime dependency."""

    name: str
    healthy: bool
    detail: str


class HealthResponse(BaseModel):
    """Liveness and readiness response payload."""

    status: str
    service: str
    environment: str
    components: list[ComponentHealth]
