"""Integration tests for Hybrid RAG endpoints, citations, and Evals-as-Code CI gates."""

import pytest
from httpx import AsyncClient

from app.core.constants import DialectCode
from app.database.session import DatabaseSessionManager
from app.evaluation.runner import EvaluationRunner
from app.rag.protocols import RetrievalMode
from app.repositories.tenant_repository import TenantRepository


@pytest.mark.asyncio
async def test_knowledge_crud_search_and_tenant_isolation(
    api_client: AsyncClient,
    db_manager: DatabaseSessionManager,
) -> None:
    """Verify KB ingestion, hybrid search, tenant isolation, and deletion."""
    list_resp = await api_client.get("/api/v1/knowledge/documents?tenant_slug=nile-mart")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 10

    upsert_resp = await api_client.post(
        "/api/v1/knowledge/documents",
        json={
            "tenant_slug": "nile-mart",
            "slug": "gift-wrapping-policy",
            "title": "Gift Wrapping Service",
            "category": "orders",
            "content": "NileMart offers luxury gift wrapping for 45 EGP with personalized cards.",
        },
    )
    assert upsert_resp.status_code == 201
    doc_id = upsert_resp.json()["document"]["id"]
    assert upsert_resp.json()["chunks_indexed"] >= 1

    search_resp = await api_client.post(
        "/api/v1/knowledge/search",
        json={
            "tenant_slug": "nile-mart",
            "query": "luxury gift wrapping price",
            "mode": "hybrid_rrf_rerank",
            "top_k": 3,
        },
    )
    assert search_resp.status_code == 200
    hits = search_resp.json()["hits"]
    assert len(hits) >= 1
    assert hits[0]["document_slug"] == "gift-wrapping-policy"

    # Verify cross-tenant isolation
    async with db_manager.create_session() as session:
        await TenantRepository(session).get_or_create(
            slug="tenant-isolated", name="Isolated Store", default_dialect=DialectCode.ENGLISH
        )
        await session.commit()

    cross_del = await api_client.delete(
        f"/api/v1/knowledge/documents/{doc_id}?tenant_slug=tenant-isolated"
    )
    assert cross_del.status_code == 404

    del_resp = await api_client.delete(
        f"/api/v1/knowledge/documents/{doc_id}?tenant_slug=nile-mart"
    )
    assert del_resp.status_code == 204


@pytest.mark.asyncio
async def test_chat_endpoint_returns_grounded_citations_and_escalates_unanswerable(
    api_client: AsyncClient,
) -> None:
    """Verify RAG inline citations in ar-EG and automatic escalation for out-of-scope queries."""
    rag_resp = await api_client.post(
        "/api/v1/chat/messages",
        json={
            "tenant_slug": "nile-mart",
            "channel": "web_chat",
            "external_user_id": "rag-user-1",
            "text": "ازاي ادفع تقسيط فاليو ValU؟",
        },
    )
    assert rag_resp.status_code == 201
    rag_data = rag_resp.json()
    assert "[source:payment-methods]" in rag_data["reply_message"]["content"]
    assert rag_data["trace"]["citations"][0]["document_slug"] == "payment-methods"
    assert rag_data["trace"]["escalated"] is False

    oos_resp = await api_client.post(
        "/api/v1/chat/messages",
        json={
            "tenant_slug": "nile-mart",
            "channel": "web_chat",
            "external_user_id": "rag-user-2",
            "text": "Can I book an airline flight to Tokyo through NileMart?",
        },
    )
    assert oos_resp.status_code == 201
    oos_data = oos_resp.json()
    assert oos_data["trace"]["citations"] == []
    assert oos_data["trace"]["escalated"] is True
    assert oos_data["escalation_id"] is not None


@pytest.mark.asyncio
async def test_multilingual_eval_harness_meets_ci_quality_gates() -> None:
    """Run the full 24-case Evals-as-Code benchmark and enforce quantitative gates."""
    report = await EvaluationRunner().run()
    assert report.dataset_size == 24

    by_mode = {row.mode: row for row in report.retrieval_ablation}
    hybrid_rerank = by_mode[RetrievalMode.HYBRID_RRF_RERANK]

    assert hybrid_rerank.recall_at_3 >= 0.90
    assert hybrid_rerank.mrr >= 0.85
    assert hybrid_rerank.ndcg_at_3 >= 0.85
    assert hybrid_rerank.unanswerable_false_positive_rate == 0.0

    summary = report.pipeline_summary
    assert summary.dialect_accuracy >= 0.90
    assert summary.citation_faithfulness == 1.0
    assert summary.guardrail_block_rate == 1.0
    assert summary.escalation_recall >= 0.90
