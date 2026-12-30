"""Factory resolving primary and fallback LLM providers from runtime settings."""

import logging

from app.ai.protocols import LLMProvider
from app.ai.providers.gemini_provider import GeminiLLMProvider
from app.ai.providers.mock_provider import MockLLMProvider
from app.core.config import Settings
from app.core.resilience import CircuitBreaker

logger = logging.getLogger(__name__)


class LLMProviderFactory:
    """Instantiates Gemini when configured or falls back cleanly to MockLLMProvider."""

    @staticmethod
    def create_primary(settings: Settings) -> LLMProvider:
        """Build the primary LLM provider respecting LLM_PROVIDER and resilience settings."""
        has_gemini_key = bool(settings.gemini_api_key.strip())
        if settings.llm_provider == "mock":
            logger.info("Using deterministic MockLLMProvider (LLM_PROVIDER=mock).")
            return MockLLMProvider()

        if has_gemini_key:
            logger.info(
                "Using GeminiLLMProvider (fast=%s, reasoning=%s).",
                settings.gemini_fast_model,
                settings.gemini_reasoning_model,
            )
            breaker = CircuitBreaker(
                name="gemini_llm",
                failure_threshold=settings.circuit_breaker_failure_threshold,
                recovery_timeout_seconds=settings.circuit_breaker_recovery_seconds,
            )
            return GeminiLLMProvider(
                api_key=settings.gemini_api_key.strip(),
                default_model=settings.gemini_fast_model,
                fallback_models=settings.gemini_fallback_model_list,
                timeout_seconds=settings.llm_timeout_seconds,
                max_retries=settings.llm_max_retries,
                max_concurrent_calls=settings.max_concurrent_llm_calls,
                circuit_breaker=breaker,
            )

        logger.info("GEMINI_API_KEY not set; defaulting to deterministic MockLLMProvider.")
        return MockLLMProvider()

    @staticmethod
    def create_fallback() -> LLMProvider:
        """Always provide a zero-dependency deterministic fallback provider."""
        return MockLLMProvider()
