"""Google Gemini LLM adapter built on the official google-genai SDK."""

import asyncio
import json
import logging

from google import genai
from google.genai import types

from app.ai.protocols import LLMRequest, LLMResponse
from app.core.constants import MODEL_PRICING_PER_MILLION
from app.core.exceptions import LLMProviderError

logger = logging.getLogger(__name__)


class GeminiLLMProvider:
    """Calls Gemini via google-genai with multi-model fallback, timeout, and cost tracking."""

    def __init__(
        self,
        api_key: str,
        default_model: str,
        fallback_models: list[str] | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        self._client = genai.Client(api_key=api_key)
        self._default_model = default_model
        self._fallback_models = fallback_models or []
        self._timeout_seconds = timeout_seconds

    @property
    def provider_name(self) -> str:
        """Return canonical Gemini provider identifier."""
        return "gemini"

    async def generate(self, request: LLMRequest) -> LLMResponse:
        """Invoke Gemini with automatic model fallback chain and token accounting."""
        candidates = self._candidate_models(request.model_override)
        contents = self._build_contents(request)
        config = types.GenerateContentConfig(
            system_instruction=request.system_prompt,
            max_output_tokens=request.max_tokens,
            temperature=0.3,
        )

        last_error = "No Gemini candidate models configured."
        for model_name in candidates:
            try:
                response = await asyncio.wait_for(
                    asyncio.to_thread(
                        self._client.models.generate_content,
                        model=model_name,
                        contents=contents,
                        config=config,
                    ),
                    timeout=self._timeout_seconds,
                )
                return self._parse_response(model_name, response)
            except TimeoutError:
                last_error = f"Model '{model_name}' timed out after {self._timeout_seconds}s"
                logger.warning("Gemini timeout on %s; trying next fallback model.", model_name)
            except Exception as exc:
                last_error = f"Model '{model_name}' failed: {exc}"
                logger.warning("Gemini call failed on %s; trying next fallback model.", model_name)

        raise LLMProviderError(f"All Gemini models failed. Last error: {last_error}")

    def _candidate_models(self, override: str | None) -> list[str]:
        """Deduplicate ordered primary + fallback Gemini model candidates."""
        ordered = [override or self._default_model, *self._fallback_models]
        seen: set[str] = set()
        result: list[str] = []
        for model_name in ordered:
            if model_name and model_name not in seen:
                seen.add(model_name)
                result.append(model_name)
        return result

    def _parse_response(self, model_name: str, response: object) -> LLMResponse:
        """Extract text, token usage, and estimated USD cost from Gemini response."""
        text = str(getattr(response, "text", "") or "").strip()
        if not text:
            raise LLMProviderError(f"Gemini model '{model_name}' returned an empty response.")

        usage = getattr(response, "usage_metadata", None)
        prompt_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
        completion_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
        cost_usd = self._estimate_cost(model_name, prompt_tokens, completion_tokens)

        return LLMResponse(
            content=text,
            provider=self.provider_name,
            model=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost_usd=cost_usd,
            confidence=0.88,
        )

    @staticmethod
    def _build_contents(request: LLMRequest) -> str:
        """Assemble bounded conversation history, RAG evidence, tool facts, and latest turn."""
        sections: list[str] = []
        if request.history:
            history_lines = [f"{msg.role}: {msg.content}" for msg in request.history]
            sections.append("Conversation History:\n" + "\n".join(history_lines))
        if request.retrieved_chunks:
            evidence_lines = [
                f"[source:{chunk.document_slug}] ({chunk.document_title}): {chunk.content}"
                for chunk in request.retrieved_chunks
            ]
            sections.append(
                "Verified Knowledge Base Evidence (cite inline as [source:<slug>]):\n"
                + "\n".join(evidence_lines)
            )
        if request.tool_results:
            serialized = json.dumps(
                [record.model_dump() for record in request.tool_results],
                ensure_ascii=False,
            )
            sections.append(
                f"Verified Tool Results (ground your answer strictly in these):\n{serialized}"
            )
        sections.append(f"Customer Message ({request.dialect.value}):\n{request.user_message}")
        return "\n\n".join(sections)

    @staticmethod
    def _estimate_cost(model_name: str, prompt_tokens: int, completion_tokens: int) -> float:
        """Estimate USD cost using configured per-million token rates."""
        in_rate, out_rate = MODEL_PRICING_PER_MILLION.get(model_name, (0.15, 0.60))
        cost = (prompt_tokens / 1_000_000) * in_rate + (completion_tokens / 1_000_000) * out_rate
        return round(cost, 6)
