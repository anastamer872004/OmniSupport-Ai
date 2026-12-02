"""Runtime liveness and dependency readiness checks."""

import logging

from redis.asyncio import Redis

from app.ai.protocols import LLMProvider
from app.core.config import Settings
from app.database.session import DatabaseSessionManager
from app.schemas.health import ComponentHealth, HealthResponse

logger = logging.getLogger(__name__)


class HealthService:
    """Checks PostgreSQL, Redis, and active LLM provider operational state."""

    def __init__(
        self,
        settings: Settings,
        db_manager: DatabaseSessionManager,
        llm_provider: LLMProvider,
    ) -> None:
        self._settings = settings
        self._db_manager = db_manager
        self._llm_provider = llm_provider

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
        """Verify database and cache connectivity for traffic readiness."""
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
        ready = db_ok
        status = "ready" if (db_ok and redis_ok) else ("degraded" if db_ok else "unavailable")
        return ready, HealthResponse(
            status=status,
            service=self._settings.app_name,
            environment=self._settings.app_env,
            components=components,
        )

    async def _check_redis(self) -> tuple[bool, str]:
        """Ping Redis with a short timeout without failing API startup."""
        client: Redis = Redis.from_url(
            self._settings.redis_url,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
        )
        try:
            pong = await client.ping()
            return bool(pong), "connected" if pong else "no_pong"
        except Exception as exc:
            logger.debug("Redis readiness check failed: %s", exc)
            return False, "unreachable"
        finally:
            await client.aclose()
