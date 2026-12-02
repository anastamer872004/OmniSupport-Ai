"""Unit tests for chunking, Arabic light-stemming BM25, query rewriter, and IR metrics."""

from app.ai.protocols import LLMMessage
from app.evaluation.metrics import IRMetricsCalculator, PipelineMetricsCalculator
from app.rag.bm25 import MultilingualTokenizer, OkapiBM25Scorer
from app.rag.chunker import RecursiveTextChunker
from app.rag.query_rewriter import ContextualQueryRewriter


def test_recursive_chunker_produces_normalized_overlapping_chunks() -> None:
    """Verify multi-paragraph documents chunk cleanly with Arabic normalization."""
    text = ("سياسة الشحن في القاهرة والجيزة. " * 25) + "\n\n" + ("سياسة الإرجاع خلال 14 يوم. " * 25)
    chunks = RecursiveTextChunker(chunk_size=260, chunk_overlap=40).chunk(text)
    assert len(chunks) >= 3
    assert all(chunk.token_count > 0 for chunk in chunks)
    assert any("ارجاع" in chunk.normalized_content for chunk in chunks)


def test_arabic_light_stemmer_and_bm25_match_definite_article_variants() -> None:
    """Verify 'الشحن' and 'شحن' map to the same lexical stem and rank highest in BM25."""
    tokens = MultilingualTokenizer.tokenize("مصاريف الشحن والتوصيل للإسكندرية")
    assert "شحن" in tokens
    assert "توصيل" in tokens

    scorer = OkapiBM25Scorer()
    scores = scorer.score_documents(
        "تكلفة الشحن",
        ["شحن مجاني للطلبات فوق 1500 جنيه", "ضمان الالكترونيات لمدة سنة كاملة"],
    )
    assert scores[0] > scores[1]
    assert scores[1] == 0.0


def test_contextual_query_rewriter_enriches_egyptian_followup() -> None:
    """Verify elliptical ar-EG follow-up inherits prior turn topic tokens."""
    rewriter = ContextualQueryRewriter()
    history = [LLMMessage(role="user", content="هل عندكم توصيل سريع في نفس اليوم للقاهرة؟")]
    rewritten = rewriter.rewrite("طب وبكام ده؟", history)
    assert "توصيل" in rewritten or "سريع" in rewritten


def test_ir_and_faithfulness_metrics_calculations() -> None:
    """Verify Recall@K, MRR, NDCG@K, and inline citation faithfulness enforcement."""
    retrieved = ["payment-methods", "shipping-policy", "warranty"]
    relevant = {"shipping-policy"}
    assert IRMetricsCalculator.recall_at_k(retrieved, relevant, 1) == 0.0
    assert IRMetricsCalculator.recall_at_k(retrieved, relevant, 3) == 1.0
    assert IRMetricsCalculator.reciprocal_rank(retrieved, relevant) == 0.5
    assert 0.6 < IRMetricsCalculator.ndcg_at_k(retrieved, relevant, 3) < 0.65

    assert PipelineMetricsCalculator.verify_citation_faithfulness(
        "Shipping costs 50 EGP [source:shipping-policy]", {"shipping-policy"}
    )
    assert not PipelineMetricsCalculator.verify_citation_faithfulness(
        "Fabricated policy [source:made-up-doc]", {"shipping-policy"}
    )
