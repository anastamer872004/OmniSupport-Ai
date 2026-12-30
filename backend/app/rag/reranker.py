"""Second-stage cross-signal reranker with relevance threshold filtering."""

from app.core.constants import IntentType
from app.rag.bm25 import MultilingualTokenizer
from app.rag.embeddings import CONCEPT_LEXICON
from app.rag.protocols import RetrievedChunk

INTENT_CATEGORY_MAP: dict[IntentType, set[str]] = {
    IntentType.SHIPPING_INQUIRY: {"shipping", "delivery"},
    IntentType.RETURN_REFUND: {"returns", "warranty"},
    IntentType.PAYMENT_ISSUE: {"payments", "invoices", "sales_value"},
    IntentType.ORDER_STATUS: {"shipping", "orders", "cancellation"},
    IntentType.COMPLAINT: {"damaged_items", "returns"},
    IntentType.CLINIC_INFO: {"clinic_info", "safety"},
    IntentType.SERVICE_INQUIRY: {"pricing", "treatments"},
    IntentType.PRICE_OBJECTION: {"sales_value", "pricing"},
    IntentType.STAFF_INQUIRY: {"staff"},
    IntentType.BOOK_APPOINTMENT: {"booking_policy", "clinic_info"},
    IntentType.CHECK_AVAILABILITY: {"booking_policy", "clinic_info"},
    IntentType.RESCHEDULE_APPOINTMENT: {"booking_policy"},
    IntentType.CANCEL_APPOINTMENT: {"booking_policy"},
    IntentType.MEDICAL_CLINICAL: {"emergency", "safety"},
}

RERANKER_VERSION = "cross-signal-v2"
MIN_RELEVANCE_THRESHOLD = 0.24


class CrossSignalReranker:
    """Reranks RRF candidates using token coverage, concept alignment, and intent affinity."""

    def __init__(self, min_score: float = MIN_RELEVANCE_THRESHOLD) -> None:
        self._min_score = min_score

    def rerank(
        self,
        query: str,
        candidates: list[RetrievedChunk],
        top_k: int,
        intent: IntentType | None = None,
    ) -> list[RetrievedChunk]:
        """Compute calibrated [0, 1] relevance scores and drop low-confidence noise."""
        if not candidates:
            return []

        query_tokens = MultilingualTokenizer.tokenize(query)
        query_concepts = self._active_concepts(" ".join(query_tokens))
        max_rrf = max((c.rrf_score for c in candidates), default=1.0) or 1.0

        rescored: list[RetrievedChunk] = []
        for chunk in candidates:
            score = self._score_candidate(chunk, query_tokens, query_concepts, max_rrf, intent)
            if score >= self._min_score:
                rescored.append(
                    RetrievedChunk(
                        chunk_id=chunk.chunk_id,
                        document_id=chunk.document_id,
                        document_slug=chunk.document_slug,
                        document_title=chunk.document_title,
                        category=chunk.category,
                        content=chunk.content,
                        normalized_content=chunk.normalized_content,
                        dense_score=chunk.dense_score,
                        lexical_score=chunk.lexical_score,
                        rrf_score=chunk.rrf_score,
                        rerank_score=score,
                    )
                )

        rescored.sort(key=lambda item: item.rerank_score, reverse=True)
        return rescored[:top_k]

    @classmethod
    def _score_candidate(
        cls,
        chunk: RetrievedChunk,
        query_tokens: list[str],
        query_concepts: set[str],
        max_rrf: float,
        intent: IntentType | None,
    ) -> float:
        """Blend dense similarity, lexical overlap, concept match, and intent affinity."""
        chunk_tokens = set(MultilingualTokenizer.tokenize(chunk.normalized_content))
        token_coverage = sum(1 for t in query_tokens if t in chunk_tokens) / max(
            1, len(query_tokens)
        )
        chunk_concepts = cls._active_concepts(" ".join(chunk_tokens))
        concept_overlap = (
            len(query_concepts.intersection(chunk_concepts)) / len(query_concepts)
            if query_concepts
            else 0.0
        )
        rrf_norm = chunk.rrf_score / max_rrf if max_rrf > 0 else 0.0
        dense_clamped = max(0.0, min(1.0, chunk.dense_score))

        # Gate semantic score when neither lexical tokens nor domain concepts match meaningfully
        evidence_signal = max(token_coverage, concept_overlap, dense_clamped)
        if token_coverage == 0.0 and dense_clamped < 0.45:
            return round(0.18 * dense_clamped, 4)
        if token_coverage < 0.16 and concept_overlap == 0.0 and dense_clamped < 0.38:
            return round(0.15 * dense_clamped, 4)

        intent_boost = 0.0
        if (
            intent
            and chunk.category in INTENT_CATEGORY_MAP.get(intent, set())
            and (concept_overlap > 0.0 or token_coverage >= 0.25)
        ):
            intent_boost = 0.08

        blended = (
            0.35 * dense_clamped
            + 0.30 * token_coverage
            + 0.25 * concept_overlap
            + 0.10 * rrf_norm * evidence_signal
            + intent_boost
        )
        if evidence_signal < 0.22:
            blended *= 0.45
        return round(min(1.0, blended), 4)

    @staticmethod
    def _active_concepts(joined_tokens: str) -> set[str]:
        """Identify domain concepts present in normalized text."""
        return {
            concept
            for concept, triggers in CONCEPT_LEXICON.items()
            if any(trigger in joined_tokens for trigger in triggers)
        }
