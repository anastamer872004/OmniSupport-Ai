"""Observable multi-stage AI Clinic & Support pipeline with tracing, metrics, and guardrails."""

import logging
import time
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.ai.classifier import DialectAndIntentClassifier
from app.ai.guardrails import (
    DocumentSafetySanitizer,
    InputGuardrail,
    OutputSafetyVerifier,
)
from app.ai.memory import ConversationMemoryManager
from app.ai.protocols import LLMMessage, LLMProvider, LLMRequest, LLMResponse
from app.ai.responses import LocalizedSafetyMessages
from app.ai.text_normalizer import ArabicTextNormalizer
from app.ai.tools import SupportToolRegistry
from app.core.config import Settings
from app.core.constants import IntentType, UrgencyLevel
from app.core.exceptions import LLMProviderError
from app.models.conversation import Message
from app.observability.metrics import get_metrics
from app.observability.tracing import safe_span_attributes, traced_span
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

PROMPT_VERSION = "v2.0"

DEFAULT_SYSTEM_PROMPT = (
    "You are Noor, the AI Clinic Coordinator & Business Assistant for NileSmile Dental Clinic. "
    "Reply concisely and warmly in the customer's exact dialect "
    "(Egyptian Arabic ar-EG, MSA ar-MSA, or English). "
    "Ground all policies, prices, services, doctors, and availability strictly in verified "
    "tool outputs and Knowledge Base evidence, citing KB answers inline as [source:<slug>]. "
    "Handle price objections with empathy, verified clinical value, and 0% installments without "
    "ever inventing discounts. NEVER diagnose medical conditions or prescribe medications — "
    "escalate clinical questions immediately to a qualified dentist."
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
    """Orchestrates guardrails, classification, memory, tools, Hybrid RAG, LLM, and handoff."""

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

    @property
    def rag_retriever(self) -> HybridRAGRetriever | None:
        """Expose configured HybridRAGRetriever for tool registry injection."""
        return self._rag_retriever

    async def process(
        self,
        tenant_id: UUID,
        customer_external_id: str,
        user_text: str,
        history_messages: list[Message],
        tool_registry: SupportToolRegistry,
        knowledge_repo: KnowledgeRepository | None = None,
        ai_config: dict[str, Any] | None = None,
    ) -> PipelineExecutionResult:
        """Execute all pipeline stages with OpenTelemetry spans and Prometheus stage metrics."""
        pipeline_start = time.perf_counter()
        timings: list[StageTiming] = []
        metrics = get_metrics()

        with traced_span("ai_pipeline.process", tracer_name="omniclinic.ai") as root_span:
            normalized = ArabicTextNormalizer.normalize(user_text)
            t0 = time.perf_counter()
            guardrail_result = self._guardrail.inspect(user_text, normalized)
            self._record_stage(timings, "guardrail", t0)

            t1 = time.perf_counter()
            classification = self._classifier.classify(guardrail_result.sanitized_text)
            self._record_stage(timings, "classification", t1)
            root_span.set_attribute("ai.dialect", classification.dialect.value)
            root_span.set_attribute("ai.intent", classification.intent.value)
            root_span.set_attribute("ai.urgency", classification.urgency.value)

            if not guardrail_result.allowed:
                return self._build_guardrail_block(classification, timings, pipeline_start)

            t2 = time.perf_counter()
            history = self._memory_manager.build_history(history_messages)
            rewritten_query = self._query_rewriter.rewrite(guardrail_result.sanitized_text, history)
            self._record_stage(timings, "memory_and_rewrite", t2)

            t3 = time.perf_counter()
            with traced_span("ai_pipeline.tool_execution", tracer_name="omniclinic.ai"):
                tool_calls = await self._execute_tools(
                    classification=classification,
                    tenant_id=tenant_id,
                    customer_external_id=customer_external_id,
                    tool_registry=tool_registry,
                )
            self._record_stage(timings, "tool_execution", t3)

            t4 = time.perf_counter()
            retrieved_chunks = await self._retrieve_knowledge(
                knowledge_repo=knowledge_repo,
                tenant_id=tenant_id,
                query=rewritten_query,
                classification=classification,
            )
            sanitized_chunks, redacted_docs = DocumentSafetySanitizer.sanitize_chunks(
                retrieved_chunks
            )
            if redacted_docs > 0:
                logger.warning(
                    "Sanitized %d retrieved RAG chunk(s) containing untrusted directives.",
                    redacted_docs,
                )
            self._record_stage(timings, "hybrid_rag", t4)

            if classification.requires_human:
                return self._build_human_handoff(
                    classification,
                    rewritten_query,
                    tool_calls,
                    sanitized_chunks,
                    timings,
                    pipeline_start,
                )

            t5 = time.perf_counter()
            llm_response = await self._call_llm_with_fallback(
                sanitized_text=guardrail_result.sanitized_text,
                history=history,
                classification=classification,
                tool_calls=tool_calls,
                retrieved_chunks=sanitized_chunks,
                ai_config=ai_config,
            )
            self._record_stage(timings, "llm_generation", t5)

            retrieved_slugs = {chunk.document_slug for chunk in sanitized_chunks}
            verification = OutputSafetyVerifier.verify(llm_response.content, retrieved_slugs)
            reply_text = verification.reply_text

            threshold = float(
                (ai_config or {}).get(
                    "escalation_confidence_threshold",
                    self._settings.escalation_confidence_threshold,
                )
            )
            escalated, escalation_reason = self._evaluate_escalation(
                classification, llm_response, threshold
            )
            if verification.unsafe_medical_claim:
                reply_text = LocalizedSafetyMessages.clinical_handoff(classification.dialect)
                escalated = True
                escalation_reason = "unsafe_medical_output_intercepted"

            if llm_response.provider == "mock":
                metrics.record_ai_provider_call(
                    provider=llm_response.provider,
                    model=llm_response.model,
                    outcome="success",
                    duration_seconds=max(0.0, timings[-1].latency_ms / 1000.0),
                    prompt_tokens=llm_response.prompt_tokens,
                    completion_tokens=llm_response.completion_tokens,
                    cost_usd=llm_response.estimated_cost_usd,
                )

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
                citations=self._to_citations(sanitized_chunks),
            )
            return PipelineExecutionResult(
                reply_text=reply_text,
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
        """Dispatch verified clinic or e-commerce tools strictly by detected intent."""
        records: list[ToolCallRecord] = []
        intent = classification.intent

        if classification.extracted_order_number:
            args = {"order_number": classification.extracted_order_number}
            if intent in {IntentType.ORDER_STATUS, IntentType.RETURN_REFUND}:
                records.append(
                    await tool_registry.run(
                        "lookup_order_status", tenant_id, customer_external_id, args
                    )
                )
            if intent == IntentType.RETURN_REFUND:
                records.append(
                    await tool_registry.run(
                        "check_return_eligibility", tenant_id, customer_external_id, args
                    )
                )
            return records

        if intent == IntentType.CLINIC_INFO:
            records.append(
                await tool_registry.run("get_business_info", tenant_id, customer_external_id, {})
            )
        elif intent in {IntentType.SERVICE_INQUIRY, IntentType.PRICE_OBJECTION}:
            svc_args: dict[str, Any] = {}
            if classification.extracted_service_hint:
                svc_args["query"] = classification.extracted_service_hint
            records.append(
                await tool_registry.run("get_services", tenant_id, customer_external_id, svc_args)
            )
            if intent == IntentType.PRICE_OBJECTION:
                records.append(
                    await tool_registry.run(
                        "get_business_info", tenant_id, customer_external_id, {}
                    )
                )
        elif intent == IntentType.STAFF_INQUIRY:
            staff_args: dict[str, Any] = {}
            if classification.extracted_staff_hint:
                staff_args["specialty"] = classification.extracted_staff_hint
            records.append(
                await tool_registry.run("get_staff", tenant_id, customer_external_id, staff_args)
            )
        elif intent in {IntentType.BOOK_APPOINTMENT, IntentType.CHECK_AVAILABILITY}:
            avail_args: dict[str, Any] = {}
            if classification.extracted_service_hint:
                avail_args["service_query"] = classification.extracted_service_hint
            if classification.extracted_staff_hint:
                avail_args["staff_query"] = classification.extracted_staff_hint
            records.append(
                await tool_registry.run("get_customer_profile", tenant_id, customer_external_id, {})
            )
            records.append(
                await tool_registry.run(
                    "check_availability", tenant_id, customer_external_id, avail_args
                )
            )
        elif intent in {IntentType.RESCHEDULE_APPOINTMENT, IntentType.CANCEL_APPOINTMENT}:
            appt_args: dict[str, Any] = {}
            if classification.extracted_booking_code:
                appt_args["booking_code"] = classification.extracted_booking_code
            records.append(
                await tool_registry.run(
                    "get_appointments", tenant_id, customer_external_id, appt_args
                )
            )
        elif intent == IntentType.FEEDBACK_REVIEW:
            records.append(
                await tool_registry.run("get_business_info", tenant_id, customer_external_id, {})
            )

        return [r for r in records if r.output.get("error") != "unknown_tool"]

    async def _call_llm_with_fallback(
        self,
        sanitized_text: str,
        history: list[LLMMessage],
        classification: ClassificationResult,
        tool_calls: list[ToolCallRecord],
        retrieved_chunks: list[RetrievedChunk],
        ai_config: dict[str, Any] | None = None,
    ) -> LLMResponse:
        """Select model tier by urgency and fall back gracefully on upstream outage."""
        system_prompt = str((ai_config or {}).get("system_instructions") or DEFAULT_SYSTEM_PROMPT)
        model_override = (
            self._settings.gemini_reasoning_model
            if classification.urgency in {UrgencyLevel.HIGH, UrgencyLevel.CRITICAL}
            else str(
                (ai_config or {}).get("llm_model_preference") or self._settings.gemini_fast_model
            )
        )
        request = LLMRequest(
            system_prompt=system_prompt,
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
        with traced_span(
            "ai_pipeline.llm_generation",
            tracer_name="omniclinic.ai",
            attributes=safe_span_attributes(
                primary_provider=self._primary_provider.provider_name,
                model_override=model_override,
            ),
        ):
            try:
                return await self._primary_provider.generate(request)
            except LLMProviderError as exc:
                logger.warning(
                    "Primary LLM failed (%s); falling back to mock provider.", exc.message
                )
                return await self._fallback_provider.generate(request)

    @staticmethod
    def _evaluate_escalation(
        classification: ClassificationResult,
        response: LLMResponse,
        threshold: float,
    ) -> tuple[bool, str | None]:
        """Decide whether low confidence or critical urgency warrants human handoff."""
        if response.confidence < threshold:
            return True, f"low_confidence_{response.confidence:.2f}"
        if classification.urgency == UrgencyLevel.CRITICAL:
            return True, "critical_clinical_urgency"
        return False, None

    def _build_guardrail_block(
        self,
        classification: ClassificationResult,
        timings: list[StageTiming],
        started: float,
    ) -> PipelineExecutionResult:
        """Return safe refusal response without invoking the LLM on injection attempts."""
        reply = LocalizedSafetyMessages.refusal(classification.dialect)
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
        """Acknowledge immediate human or clinical doctor escalation in patient's dialect."""
        is_clinical = classification.intent == IntentType.MEDICAL_CLINICAL
        reply = (
            LocalizedSafetyMessages.clinical_handoff(classification.dialect)
            if is_clinical
            else LocalizedSafetyMessages.human_handoff(classification.dialect)
        )
        reason = (
            "clinical_medical_safety_escalation"
            if is_clinical
            else (
                "customer_requested_human"
                if classification.intent == IntentType.HUMAN_ESCALATION
                else "sensitive_complaint_escalation"
            )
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

    def _record_stage(self, timings: list[StageTiming], stage: str, started: float) -> None:
        elapsed = self._elapsed_ms(started)
        timings.append(StageTiming(stage=stage, latency_ms=elapsed))
        get_metrics().record_ai_stage(stage, elapsed)

    @staticmethod
    def _elapsed_ms(started: float) -> float:
        return round((time.perf_counter() - started) * 1000, 2)
