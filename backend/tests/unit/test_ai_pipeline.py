"""Unit tests for SupportAIPipeline tool execution, fallback, and escalation."""

import pytest

from app.ai.classifier import DialectAndIntentClassifier
from app.ai.guardrails import InputGuardrail
from app.ai.memory import ConversationMemoryManager
from app.ai.pipeline import SupportAIPipeline
from app.ai.protocols import LLMRequest, LLMResponse
from app.ai.providers.mock_provider import MockLLMProvider
from app.ai.tools import OrderLookupTool, ReturnEligibilityTool, SupportToolRegistry
from app.core.config import Settings
from app.core.constants import DialectCode
from app.core.exceptions import LLMProviderError
from app.database.session import DatabaseSessionManager
from app.repositories.order_repository import OrderRepository
from app.repositories.tenant_repository import TenantRepository


class FailingLLMProvider:
    """Stub LLM provider simulating an upstream timeout or outage."""

    @property
    def provider_name(self) -> str:
        """Canonical stub name."""
        return "failing_stub"

    async def generate(self, request: LLMRequest) -> LLMResponse:
        """Always raise LLMProviderError to verify fallback resilience."""
        raise LLMProviderError("Simulated Gemini timeout")


@pytest.mark.asyncio
async def test_pipeline_falls_back_gracefully_when_primary_llm_fails(
    db_manager: DatabaseSessionManager,
    test_settings: Settings,
) -> None:
    """Verify SupportAIPipeline recovers via fallback provider on primary failure."""
    pipeline = SupportAIPipeline(
        settings=test_settings,
        primary_provider=FailingLLMProvider(),
        fallback_provider=MockLLMProvider(),
        guardrail=InputGuardrail(),
        classifier=DialectAndIntentClassifier(),
        memory_manager=ConversationMemoryManager(),
    )

    async with db_manager.create_session() as session:
        tenant = await TenantRepository(session).get_by_slug("nile-mart")
        assert tenant is not None
        orders = OrderRepository(session)
        registry = SupportToolRegistry([OrderLookupTool(orders), ReturnEligibilityTool(orders)])

        result = await pipeline.process(
            tenant_id=tenant.id,
            customer_external_id="demo-customer-cairo",
            user_text="Where is my order NM-1001?",
            history_messages=[],
            tool_registry=registry,
        )

    assert result.trace.provider == "mock"
    assert len(result.trace.tool_calls) == 1
    assert result.trace.tool_calls[0].tool_name == "lookup_order_status"
    assert result.trace.tool_calls[0].output["found"] is True
    assert "NM-1001" in result.reply_text


@pytest.mark.asyncio
async def test_pipeline_checks_return_eligibility_for_eligible_and_expired_orders(
    db_manager: DatabaseSessionManager,
    test_settings: Settings,
) -> None:
    """Verify 14-day return eligibility tool distinguishes NM-1002 vs NM-1003."""
    pipeline = SupportAIPipeline(
        settings=test_settings,
        primary_provider=MockLLMProvider(),
        fallback_provider=MockLLMProvider(),
        guardrail=InputGuardrail(),
        classifier=DialectAndIntentClassifier(),
        memory_manager=ConversationMemoryManager(),
    )

    async with db_manager.create_session() as session:
        tenant = await TenantRepository(session).get_by_slug("nile-mart")
        assert tenant is not None
        orders = OrderRepository(session)
        registry = SupportToolRegistry([OrderLookupTool(orders), ReturnEligibilityTool(orders)])

        eligible_res = await pipeline.process(
            tenant_id=tenant.id,
            customer_external_id="demo-customer-alex",
            user_text="عايز ارجع الاوردر رقم NM-1002",
            history_messages=[],
            tool_registry=registry,
        )
        expired_res = await pipeline.process(
            tenant_id=tenant.id,
            customer_external_id="demo-customer-giza",
            user_text="Can I return order NM-1003?",
            history_messages=[],
            tool_registry=registry,
        )

    assert eligible_res.classification.dialect == DialectCode.EGYPTIAN_ARABIC
    eligible_tool = next(
        t for t in eligible_res.trace.tool_calls if t.tool_name == "check_return_eligibility"
    )
    assert eligible_tool.output["eligible"] is True

    expired_tool = next(
        t for t in expired_res.trace.tool_calls if t.tool_name == "check_return_eligibility"
    )
    assert expired_tool.output["eligible"] is False
    assert expired_tool.output["reason"] == "return_window_expired"
