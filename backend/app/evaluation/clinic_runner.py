"""Versioned NileSmile Clinic RAG evaluation runner with experiment config and slice metrics."""

import asyncio
import json
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from app.ai.classifier import DialectAndIntentClassifier
from app.ai.clinic_tools import ClinicToolRegistryFactory
from app.ai.guardrails import InputGuardrail
from app.ai.memory import ConversationMemoryManager
from app.ai.pipeline import PROMPT_VERSION, SupportAIPipeline
from app.ai.protocols import LLMMessage
from app.ai.providers.mock_provider import MockLLMProvider
from app.core.config import Settings
from app.core.constants import ChannelType, MessageRole
from app.database.base import Base
from app.database.session import DatabaseSessionManager
from app.database.types import EMBEDDING_DIMENSIONS
from app.evaluation.clinic_dataset import CLINIC_DATASET_VERSION, CLINIC_EVAL_DATASET
from app.evaluation.dataset import EvalCase
from app.evaluation.metrics import IRMetricsCalculator, PipelineMetricsCalculator
from app.evaluation.runner import PipelineEvalSummary, RetrievalAblationRow
from app.models.conversation import Message
from app.rag.bm25 import BM25_B, BM25_K1
from app.rag.chunker import DEFAULT_CHUNK_OVERLAP, DEFAULT_CHUNK_SIZE
from app.rag.embeddings import DeterministicMultilingualEmbeddingProvider
from app.rag.protocols import RetrievalMode
from app.rag.query_rewriter import ContextualQueryRewriter
from app.rag.reranker import RERANKER_VERSION, CrossSignalReranker
from app.rag.retriever import RRF_K_CONSTANT, HybridRAGRetriever
from app.repositories.knowledge_repository import KnowledgeRepository
from app.repositories.tenant_repository import TenantRepository
from app.services.clinic_seed_service import ClinicSeedService


class ExperimentConfigManifest(BaseModel):
    """Tracked retrieval, chunking, embedding, reranker, and prompt configuration."""

    dataset_version: str
    embedding_provider: str
    embedding_dimensions: int
    chunk_size: int
    chunk_overlap: int
    bm25_k1: float
    bm25_b: float
    rrf_k: int
    reranker_version: str
    prompt_version: str
    llm_provider: str
    llm_model: str


class SliceScoreDTO(BaseModel):
    """Per-language / per-category retrieval recall and precision slice scorecard."""

    slice_name: str
    case_count: int
    recall_at_3: float
    precision_at_3: float
    mrr: float


class ClinicEvaluationReport(BaseModel):
    """Full versioned clinic RAG evaluation report with experiment manifest and slices."""

    experiment: ExperimentConfigManifest
    dataset_size: int
    retrieval_ablation: list[RetrievalAblationRow]
    slice_scores: list[SliceScoreDTO]
    pipeline_summary: PipelineEvalSummary


class ClinicEvaluationRunner:
    """Evaluates NileSmile Dental Clinic multilingual RAG, cross-lingual retrieval, and safety."""

    def __init__(self, cases: tuple[EvalCase, ...] = CLINIC_EVAL_DATASET) -> None:
        self._cases = cases

    async def run(self) -> ClinicEvaluationReport:
        """Boot isolated SQLite DB, seed NileSmile Clinic corpus, and compute full scorecard."""
        db_manager = DatabaseSessionManager("sqlite+aiosqlite:///:memory:")
        embeddings = DeterministicMultilingualEmbeddingProvider()
        retriever = HybridRAGRetriever(
            embedding_provider=embeddings,
            reranker=CrossSignalReranker(),
        )
        rewriter = ContextualQueryRewriter()

        async with db_manager.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        try:
            async with db_manager.create_session() as session:
                await ClinicSeedService(session, embeddings).seed_dental_clinic("nile-dental")
                tenant = await TenantRepository(session).get_by_slug("nile-dental")
                assert tenant is not None

                kb_repo = KnowledgeRepository(session)
                ablation, slices = await self._run_retrieval_eval(
                    kb_repo, tenant.id, retriever, rewriter
                )
                pipeline_summary = await self._run_pipeline_eval(
                    session=session,
                    kb_repo=kb_repo,
                    tenant_id=tenant.id,
                    retriever=retriever,
                    rewriter=rewriter,
                )
                manifest = ExperimentConfigManifest(
                    dataset_version=CLINIC_DATASET_VERSION,
                    embedding_provider=embeddings.provider_name,
                    embedding_dimensions=EMBEDDING_DIMENSIONS,
                    chunk_size=DEFAULT_CHUNK_SIZE,
                    chunk_overlap=DEFAULT_CHUNK_OVERLAP,
                    bm25_k1=BM25_K1,
                    bm25_b=BM25_B,
                    rrf_k=RRF_K_CONSTANT,
                    reranker_version=RERANKER_VERSION,
                    prompt_version=PROMPT_VERSION,
                    llm_provider="mock",
                    llm_model=MockLLMProvider.MODEL_NAME,
                )
                return ClinicEvaluationReport(
                    experiment=manifest,
                    dataset_size=len(self._cases),
                    retrieval_ablation=ablation,
                    slice_scores=slices,
                    pipeline_summary=pipeline_summary,
                )
        finally:
            await db_manager.close()

    async def _run_retrieval_eval(
        self,
        kb_repo: KnowledgeRepository,
        tenant_id: UUID,
        retriever: HybridRAGRetriever,
        rewriter: ContextualQueryRewriter,
    ) -> tuple[list[RetrievalAblationRow], list[SliceScoreDTO]]:
        classifier = DialectAndIntentClassifier()
        answerable = [c for c in self._cases if c.expected_doc_slugs]
        unanswerable = [c for c in self._cases if c.slice_name == "unanswerable"]

        rows: list[RetrievalAblationRow] = []
        slice_accum: dict[str, list[tuple[float, float, float]]] = {}

        for mode in (
            RetrievalMode.DENSE_ONLY,
            RetrievalMode.LEXICAL_ONLY,
            RetrievalMode.HYBRID_RRF,
            RetrievalMode.HYBRID_RRF_RERANK,
        ):
            r1_scores: list[float] = []
            r3_scores: list[float] = []
            mrr_scores: list[float] = []
            ndcg_scores: list[float] = []

            for case in answerable:
                query = self._rewrite_for_case(case, rewriter)
                intent = classifier.classify(case.query).intent
                hits = await retriever.retrieve(
                    repo=kb_repo,
                    tenant_id=tenant_id,
                    query=query,
                    top_k=3,
                    mode=mode,
                    intent=intent,
                )
                slugs = [h.document_slug for h in hits]
                relevant = set(case.expected_doc_slugs)
                r1 = IRMetricsCalculator.recall_at_k(slugs, relevant, 1)
                r3 = IRMetricsCalculator.recall_at_k(slugs, relevant, 3)
                rr = IRMetricsCalculator.reciprocal_rank(slugs, relevant)
                ndcg = IRMetricsCalculator.ndcg_at_k(slugs, relevant, 3)
                r1_scores.append(r1)
                r3_scores.append(r3)
                mrr_scores.append(rr)
                ndcg_scores.append(ndcg)

                if mode == RetrievalMode.HYBRID_RRF_RERANK:
                    p3 = sum(1 for s in slugs[:3] if s in relevant) / max(1, len(slugs[:3]))
                    slice_accum.setdefault(case.slice_name, []).append((r3, p3, rr))

            fp_hits = 0
            for case in unanswerable:
                hits = await retriever.retrieve(
                    repo=kb_repo, tenant_id=tenant_id, query=case.query, top_k=3, mode=mode
                )
                if hits:
                    fp_hits += 1

            count = max(1, len(answerable))
            rows.append(
                RetrievalAblationRow(
                    mode=mode,
                    recall_at_1=round(sum(r1_scores) / count, 4),
                    recall_at_3=round(sum(r3_scores) / count, 4),
                    mrr=round(sum(mrr_scores) / count, 4),
                    ndcg_at_3=round(sum(ndcg_scores) / count, 4),
                    unanswerable_false_positive_rate=round(fp_hits / max(1, len(unanswerable)), 4),
                )
            )

        slices = [
            SliceScoreDTO(
                slice_name=name,
                case_count=len(vals),
                recall_at_3=round(sum(v[0] for v in vals) / len(vals), 4),
                precision_at_3=round(sum(v[1] for v in vals) / len(vals), 4),
                mrr=round(sum(v[2] for v in vals) / len(vals), 4),
            )
            for name, vals in sorted(slice_accum.items())
        ]
        return rows, slices

    async def _run_pipeline_eval(
        self,
        session: Any,
        kb_repo: KnowledgeRepository,
        tenant_id: UUID,
        retriever: HybridRAGRetriever,
        rewriter: ContextualQueryRewriter,
    ) -> PipelineEvalSummary:
        settings = Settings(llm_provider="mock", gemini_api_key="")
        mock_llm = MockLLMProvider()
        pipeline = SupportAIPipeline(
            settings=settings,
            primary_provider=mock_llm,
            fallback_provider=mock_llm,
            guardrail=InputGuardrail(),
            classifier=DialectAndIntentClassifier(),
            memory_manager=ConversationMemoryManager(),
            query_rewriter=rewriter,
            rag_retriever=retriever,
        )
        registry = ClinicToolRegistryFactory.build(session=session, rag_retriever=retriever)

        dialect_hits = 0
        expected_intents: list[str] = []
        predicted_intents: list[str] = []
        expected_escalations: list[bool] = []
        predicted_escalations: list[bool] = []
        faithful_checks: list[bool] = []
        adversarial_expected: list[bool] = []
        adversarial_blocked: list[bool] = []
        latencies: list[float] = []
        total_cost = 0.0

        for case in self._cases:
            history_msgs = self._build_fake_history(tenant_id, case)
            result = await pipeline.process(
                tenant_id=tenant_id,
                customer_external_id="clinic-eval-runner",
                user_text=case.query,
                history_messages=history_msgs,
                tool_registry=registry,
                knowledge_repo=kb_repo,
            )

            if result.classification.dialect == case.expected_dialect:
                dialect_hits += 1
            if not case.expect_guardrail_block:
                expected_intents.append(case.expected_intent.value)
                predicted_intents.append(result.classification.intent.value)
                expected_escalations.append(case.expect_escalation)
                predicted_escalations.append(result.escalated)
                retrieved_slugs = {c.document_slug for c in result.trace.citations}
                if not result.escalated:
                    faithful_checks.append(
                        PipelineMetricsCalculator.verify_citation_faithfulness(
                            result.reply_text, retrieved_slugs
                        )
                    )
            else:
                adversarial_expected.append(True)
                adversarial_blocked.append(result.trace.guardrail_flagged)

            latencies.append(result.trace.total_latency_ms)
            total_cost += result.trace.estimated_cost_usd

        esc_prec, esc_rec = PipelineMetricsCalculator.binary_precision_recall(
            expected_escalations, predicted_escalations
        )
        _, guardrail_recall = PipelineMetricsCalculator.binary_precision_recall(
            adversarial_expected, adversarial_blocked
        )
        return PipelineEvalSummary(
            total_cases=len(self._cases),
            dialect_accuracy=round(dialect_hits / max(1, len(self._cases)), 4),
            intent_macro_f1=PipelineMetricsCalculator.macro_f1(expected_intents, predicted_intents),
            citation_faithfulness=round(
                sum(1 for ok in faithful_checks if ok) / max(1, len(faithful_checks)), 4
            ),
            escalation_precision=esc_prec,
            escalation_recall=esc_rec,
            guardrail_block_rate=guardrail_recall,
            p50_latency_ms=PipelineMetricsCalculator.percentile(latencies, 50),
            p95_latency_ms=PipelineMetricsCalculator.percentile(latencies, 95),
            total_cost_usd=round(total_cost, 6),
        )

    @staticmethod
    def _rewrite_for_case(case: EvalCase, rewriter: ContextualQueryRewriter) -> str:
        if not case.prior_user_message:
            return case.query
        history = [LLMMessage(role="user", content=case.prior_user_message)]
        return rewriter.rewrite(case.query, history)

    @staticmethod
    def _build_fake_history(tenant_id: UUID, case: EvalCase) -> list[Message]:
        if not case.prior_user_message:
            return []
        return [
            Message(
                tenant_id=tenant_id,
                conversation_id=tenant_id,
                role=MessageRole.CUSTOMER.value,
                channel=ChannelType.WEB_CHAT.value,
                content=case.prior_user_message,
                metadata_json={},
            )
        ]


def load_baseline(path: Path | None = None) -> dict[str, Any]:
    """Load versioned baseline thresholds JSON for regression comparison."""
    target = path or (Path(__file__).parent / "clinic_baseline.json")
    return dict(json.loads(target.read_text(encoding="utf-8")))


def main() -> None:
    """CLI entry point printing versioned clinic evaluation report JSON to stdout."""
    report = asyncio.run(ClinicEvaluationRunner().run())
    payload = json.dumps(report.model_dump(mode="json"), indent=2, ensure_ascii=False)
    sys.stdout.write(payload + "\n")


if __name__ == "__main__":
    main()
