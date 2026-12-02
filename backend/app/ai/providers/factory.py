"""Factory resolving the configured LLM provider with safe mock fallback."""

import logging

from app.ai.protocols import LLMProvider
from app.ai.providers.gemini_provider import GeminiLLMProvider
from app.ai.providers.mock_provider import MockLLMProvider
from app.core.config import Settings

logger = logging.getLogger(__name__)


class LLMProviderFactory:
    """Instantiates primary and fallback LLM providers from runtime settings."""

    @staticmethod
    def create_primary(settings: Settings) -> LLMProvider:
        """Select Gemini when configured with a key, otherwise deterministic Mock."""
        has_gemini_key = bool(settings.gemini_api_key.strip())
        if settings.llm_provider == "mock":
            return MockLLMProvider()

        if settings.llm_provider in {"gemini", "auto"} and has_gemini_key:
            return GeminiLLMProvider(
                api_key=settings.gemini_api_key.strip(),
                default_model=settings.gemini_fast_model,
                fallback_models=settings.gemini_fallback_model_list,
                timeout_seconds=settings.llm_timeout_seconds,
            )

        logger.info("GEMINI_API_KEY not configured; using deterministic MockLLMProvider.")
        return MockLLMProvider()

    @staticmethod
    def create_fallback() -> LLMProvider:
        """Return deterministic local fallback provider when upstream LLMs fail."""
        return MockLLMProvider()
