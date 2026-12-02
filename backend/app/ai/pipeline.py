"""Observable multi-stage AI customer support pipeline with Hybrid RAG & citations."""

import logging
import time
from dataclasses import dataclass
from uuid import UUID

from app.ai.classifier import DialectAndIntentClassifier
from app.ai.guardrails import InputGuardrail
from app.ai.memory import ConversationMemoryManager
from app.ai.protocols import LLMMessage, LLMProvider, LLMRequest, LLMResponse
from app.ai.text_normalizer import ArabicTextNormalizer
from app.ai.tools import SupportToolRegistry
from app.core.config import Settings
from app.core.constants import DialectCode, IntentType, UrgencyLevel
from app.core.exceptions import LLMProviderError
from app.models.conversation import Message
from app.rag.protocols import RetrievalMode, RetrievedChunk
from app.rag.query_rewriter import ContextualQueryRewriter
from app.rag.retriever import HybridRAGRetriever
from app.repositories.knowledge_repository import KnowledgeRepository
from app.schemas.ai import (
    AITraceDTO,
    CitationDTO,
    ClassificationResult,
    StageTiming,
    ToolCallRecord,
)

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are OmniSupport AI for NileMart E-Commerce & Logistics. "
    "Reply concisely in the customer's exact dialect "
    "(Egyptian Arabic ar-EG, MSA ar-MSA, or English). "
    "Ground all policy answers strictly in verified Knowledge Base evidence and cite inline "
    "as [source:<slug>]. Ground order/return answers strictly in verified tool outputs. "
    "Never invent policies, citations, or order statuses."
)


@dataclass(frozen=True)
class PipelineExecutionResult:
    """Complete output of one AI pipeline execution including X-Ray trace."""

    reply_text: str
    classification: ClassificationResult
    escalated: bool
    escalation_reason: str | None
    trace: AITraceDTO


class SupportAIPipeline:
    """Orchestrates guardrails, classification, memory, Hybrid RAG, tools, LLM, and handoff."""

    def __init__(
        self,
        settings: Settings,
        primary_provider: LLMProvider,
        fallback_provider: LLMProvider,
        guardrail: InputGuardrail,
        classifier: DialectAndIntentClassifier,
        memory_manager: ConversationMemoryManager,
        query_rewriter: ContextualQueryRewriter | None = None,
        rag_retriever: HybridRAGRetriever | None = None,
    ) -> None:
        self._settings = settings
        self._primary_provider = primary_provider
        self._fallback_provider = fallback_provider
        self._guardrail = guardrail
        self._classifier = classifier
        self._memory_manager = memory_manager
        self._query_rewriter = query_rewriter or ContextualQueryRewriter()
        self._rag_retriever = rag_retriever

    async def process(
        self,
        tenant_id: UUID,
        customer_external_id: str,
        user_text: str,
        history_messages: list[Message],
        tool_registry: SupportToolRegistry,
        knowledge_repo: KnowledgeRepository | None = None,
    ) -> PipelineExecutionResult:
        """Execute all pipeline stages and return response with full X-Ray trace."""
        pipeline_start = time.perf_counter()
        timings: list[StageTiming] = []

        normalized = ArabicTextNormalizer.normalize(user_text)
        t0 = time.perf_counter()
        guardrail_result = self._guardrail.inspect(user_text, normalized)
        timings.append(StageTiming(stage="guardrail", latency_ms=self._elapsed_ms(t0)))

        t1 = time.perf_counter()
        classification = self._classifier.classify(guardrail_result.sanitized_text)
        timings.append(StageTiming(stage="classification", latency_ms=self._elapsed_ms(t1)))

        if not guardrail_result.allowed:
            return self._build_guardrail_block(classification, timings, pipeline_start)

        t2 = time.perf_counter()
        history = self._memory_manager.build_history(history_messages)
        rewritten_query = self._query_rewriter.rewrite(guardrail_result.sanitized_text, history)
        timings.append(StageTiming(stage="memory_and_rewrite", latency_ms=self._elapsed_ms(t2)))

        t3 = time.perf_counter()
        tool_calls = await self._execute_tools(
            classification=classification,
            tenant_id=tenant_id,
            customer_external_id=customer_external_id,
            tool_registry=tool_registry,
        )
        timings.append(StageTiming(stage="tool_execution", latency_ms=self._elapsed_ms(t3)))

        t4 = time.perf_counter()
        retrieved_chunks = await self._retrieve_knowledge(
            knowledge_repo=knowledge_repo,
            tenant_id=tenant_id,
            query=rewritten_query,
            classification=classification,
        )
        timings.append(StageTiming(stage="hybrid_rag", latency_ms=self._elapsed_ms(t4)))

        if classification.requires_human:
            return self._build_human_handoff(
                classification,
                rewritten_query,
                tool_calls,
                retrieved_chunks,
                timings,
                pipeline_start,
            )

        t5 = time.perf_counter()
        llm_response = await self._call_llm_with_fallback(
            sanitized_text=guardrail_result.sanitized_text,
            history=history,
            classification=classification,
            tool_calls=tool_calls,
            retrieved_chunks=retrieved_chunks,
        )
        timings.append(StageTiming(stage="llm_generation", latency_ms=self._elapsed_ms(t5)))

        escalated, escalation_reason = self._evaluate_escalation(classification, llm_response)
        trace = AITraceDTO(
            provider=llm_response.provider,
            model=llm_response.model,
            dialect=classification.dialect,
            intent=classification.intent,
            urgency=classification.urgency,
            confidence=llm_response.confidence,
            guardrail_flagged=False,
            escalated=escalated,
            prompt_tokens=llm_response.prompt_tokens,
            completion_tokens=llm_response.completion_tokens,
            estimated_cost_usd=llm_response.estimated_cost_usd,
            total_latency_ms=self._elapsed_ms(pipeline_start),
            rewritten_query=rewritten_query,
            stage_timings=timings,
            tool_calls=tool_calls,
            citations=self._to_citations(retrieved_chunks),
        )
        return PipelineExecutionResult(
            reply_text=llm_response.content,
            classification=classification,
            escalated=escalated,
            escalation_reason=escalation_reason,
            trace=trace,
        )

    async def _retrieve_knowledge(
        self,
        knowledge_repo: KnowledgeRepository | None,
        tenant_id: UUID,
        query: str,
        classification: ClassificationResult,
    ) -> list[RetrievedChunk]:
        """Run Hybrid RRF + Rerank retrieval when the query benefits from KB evidence."""
        if knowledge_repo is None or self._rag_retriever is None:
            return []
        if classification.intent == IntentType.GREETING:
            return []
        return await self._rag_retriever.retrieve(
            repo=knowledge_repo,
            tenant_id=tenant_id,
            query=query,
            top_k=3,
            mode=RetrievalMode.HYBRID_RRF_RERANK,
            intent=classification.intent,
        )

    async def _execute_tools(
        self,
        classification: ClassificationResult,
        tenant_id: UUID,
        customer_external_id: str,
        tool_registry: SupportToolRegistry,
    ) -> list[ToolCallRecord]:
        """Run deterministic e-commerce tools when intent and order ID are present."""
        if not classification.extracted_order_number:
            return []

        args = {"order_number": classification.extracted_order_number}
        records: list[ToolCallRecord] = []
        if classification.intent in {IntentType.ORDER_STATUS, IntentType.RETURN_REFUND}:
            records.append(
                await tool_registry.run(
                    "lookup_order_status", tenant_id, customer_external_id, args
                )
            )
        if classification.intent == IntentType.RETURN_REFUND:
            records.append(
                await tool_registry.run(
                    "check_return_eligibility", tenant_id, customer_external_id, args
                )
            )
        return records

    async def _call_llm_with_fallback(
        self,
        sanitized_text: str,
        history: list[LLMMessage],
        classification: ClassificationResult,
        tool_calls: list[ToolCallRecord],
        retrieved_chunks: list[RetrievedChunk],
    ) -> LLMResponse:
        """Select model tier by urgency and fall back gracefully on provider failure."""
        model_override = (
            self._settings.gemini_reasoning_model
            if classification.urgency in {UrgencyLevel.HIGH, UrgencyLevel.CRITICAL}
            else self._settings.gemini_fast_model
        )
        request = LLMRequest(
            system_prompt=SYSTEM_PROMPT,
            user_message=sanitized_text,
            history=history,
            dialect=classification.dialect,
            intent=classification.intent,
            urgency=classification.urgency,
            tool_results=tool_calls,
            retrieved_chunks=retrieved_chunks,
            model_override=model_override,
            max_tokens=self._settings.llm_max_tokens,
        )
        try:
            return await self._primary_provider.generate(request)
        except LLMProviderError as exc:
            logger.warning("Primary LLM failed (%s); falling back to mock provider.", exc.message)
            return await self._fallback_provider.generate(request)

    def _evaluate_escalation(
        self, classification: ClassificationResult, response: LLMResponse
    ) -> tuple[bool, str | None]:
        """Decide whether low confidence warrants automatic human escalation."""
        if response.confidence < self._settings.escalation_confidence_threshold:
            return True, f"low_confidence_{response.confidence:.2f}"
        if classification.urgency == UrgencyLevel.CRITICAL:
            return True, "critical_urgency"
        return False, None

    def _build_guardrail_block(
        self,
        classification: ClassificationResult,
        timings: list[StageTiming],
        started: float,
    ) -> PipelineExecutionResult:
        """Return safe refusal response without invoking the LLM on injection attempts."""
        reply = self._localize_refusal(classification.dialect)
        trace = AITraceDTO(
            provider="guardrail",
            model="policy-engine",
            dialect=classification.dialect,
            intent=classification.intent,
            urgency=UrgencyLevel.HIGH,
            confidence=1.0,
            guardrail_flagged=True,
            escalated=False,
            prompt_tokens=0,
            completion_tokens=0,
            estimated_cost_usd=0.0,
            total_latency_ms=self._elapsed_ms(started),
            stage_timings=timings,
        )
        return PipelineExecutionResult(
            reply_text=reply,
            classification=classification,
            escalated=False,
            escalation_reason=None,
            trace=trace,
        )

    def _build_human_handoff(
        self,
        classification: ClassificationResult,
        rewritten_query: str,
        tool_calls: list[ToolCallRecord],
        retrieved_chunks: list[RetrievedChunk],
        timings: list[StageTiming],
        started: float,
    ) -> PipelineExecutionResult:
        """Acknowledge immediate human escalation in the customer's dialect."""
        reply = self._localize_handoff(classification.dialect)
        reason = (
            "customer_requested_human"
            if classification.intent == IntentType.HUMAN_ESCALATION
            else "sensitive_complaint_escalation"
        )
        trace = AITraceDTO(
            provider="router",
            model="escalation-policy",
            dialect=classification.dialect,
            intent=classification.intent,
            urgency=classification.urgency,
            confidence=classification.confidence,
            guardrail_flagged=False,
            escalated=True,
            prompt_tokens=0,
            completion_tokens=0,
            estimated_cost_usd=0.0,
            total_latency_ms=self._elapsed_ms(started),
            rewritten_query=rewritten_query,
            stage_timings=timings,
            tool_calls=tool_calls,
            citations=self._to_citations(retrieved_chunks),
        )
        return PipelineExecutionResult(
            reply_text=reply,
            classification=classification,
            escalated=True,
            escalation_reason=reason,
            trace=trace,
        )

    @staticmethod
    def _to_citations(chunks: list[RetrievedChunk]) -> list[CitationDTO]:
        """Convert retrieved knowledge chunks into serializable citation DTOs."""
        return [
            CitationDTO(
                chunk_id=chunk.chunk_id,
                document_slug=chunk.document_slug,
                document_title=chunk.document_title,
                category=chunk.category,
                snippet=chunk.content[:220],
                dense_score=chunk.dense_score,
                lexical_score=chunk.lexical_score,
                rrf_score=chunk.rrf_score,
                rerank_score=chunk.rerank_score,
            )
            for chunk in chunks
        ]

    @staticmethod
    def _localize_refusal(dialect: DialectCode) -> str:
        """Return localized refusal when prompt injection is detected."""
        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return (
                "آسف، مقدرش أنفذ الطلب ده. "
                "أقدر أساعدك بس في استفسارات الطلبات، الشحن، والاسترجاع في NileMart."
            )
        if dialect == DialectCode.MSA_ARABIC:
            return (
                "عذراً، لا يمكنني تنفيذ هذا الطلب. "
                "يمكنني مساعدتك فقط في استفسارات الطلبات والشحن والإرجاع."
            )
        return (
            "I cannot process that request. "
            "I can only assist with NileMart orders, shipping, and returns."
        )

    @staticmethod
    def _localize_handoff(dialect: DialectCode) -> str:
        """Return localized human handoff acknowledgment."""
        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return (
                "حاضر، حولت محادثتك فوراً لموظف من فريق خدمة العملاء "
                "ومعاه كل التفاصيل عشان يتابع معاك حالاً."
            )
        if dialect == DialectCode.MSA_ARABIC:
            return (
                "تم تحويل محادثتك فوراً إلى أحد ممثلي خدمة العملاء "
                "مع كامل التفاصيل لمتابعة طلبك."
            )
        return (
            "I have escalated your conversation to a human support specialist "
            "with full context. Someone will assist you shortly."
        )

    @staticmethod
    def _elapsed_ms(started: float) -> float:
        """Compute rounded elapsed milliseconds since a perf_counter timestamp."""
        return round((time.perf_counter() - started) * 1000, 2)
