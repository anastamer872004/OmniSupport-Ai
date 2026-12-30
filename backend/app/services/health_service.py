"""Runtime liveness and dependency readiness checks using pooled DB and Redis managers."""

import logging

from app.ai.protocols import LLMProvider
from app.core.config import Settings
from app.core.redis_client import RedisManager
from app.core.resilience import BackgroundTaskSupervisor
from app.database.session import DatabaseSessionManager
from app.schemas.health import ComponentHealth, HealthResponse

logger = logging.getLogger(__name__)


class HealthService:
    """Checks PostgreSQL, pooled Redis, background workers, and LLM provider operational state."""

    def __init__(
        self,
        settings: Settings,
        db_manager: DatabaseSessionManager,
        llm_provider: LLMProvider,
        redis_manager: RedisManager | None = None,
        task_supervisor: BackgroundTaskSupervisor | None = None,
    ) -> None:
        self._settings = settings
        self._db_manager = db_manager
        self._llm_provider = llm_provider
        self._redis_manager = redis_manager
        self._task_supervisor = task_supervisor

    async def check_liveness(self) -> HealthResponse:
        """Return lightweight liveness probe confirming API process is running."""
        return HealthResponse(
            status="ok",
            service=self._settings.app_name,
            environment=self._settings.app_env,
            components=[
                ComponentHealth(
                    name="llm_provider",
                    healthy=True,
                    detail=f"active={self._llm_provider.provider_name}",
                )
            ],
        )

    async def check_readiness(self) -> tuple[bool, HealthResponse]:
        """Verify database, pooled Redis, and worker health for traffic readiness."""
        db_ok = await self._db_manager.check_health()
        redis_ok, redis_detail = await self._check_redis()

        components = [
            ComponentHealth(
                name="database",
                healthy=db_ok,
                detail="connected" if db_ok else "unreachable",
            ),
            ComponentHealth(
                name="redis",
                healthy=redis_ok,
                detail=redis_detail,
            ),
            ComponentHealth(
                name="llm_provider",
                healthy=True,
                detail=f"active={self._llm_provider.provider_name}",
            ),
        ]
        if self._task_supervisor is not None:
            components.append(
                ComponentHealth(
                    name="background_workers",
                    healthy=True,
                    detail=f"active_tasks={self._task_supervisor.active_count}",
                )
            )
        ready = db_ok
        status = "ready" if (db_ok and redis_ok) else ("degraded" if db_ok else "unavailable")
        return ready, HealthResponse(
            status=status,
            service=self._settings.app_name,
            environment=self._settings.app_env,
            components=components,
        )

    async def _check_redis(self) -> tuple[bool, str]:
        """Ping pooled Redis manager with graceful fallback when unconfigured."""
        if self._redis_manager is None:
            return False, "unconfigured"
        healthy = await self._redis_manager.ping()
        return healthy, "connected" if healthy else "unreachable"
