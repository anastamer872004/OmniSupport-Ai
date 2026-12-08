"""Gemini (google-genai) and deterministic multilingual dense embedding providers."""

import asyncio
import hashlib
import logging
import math

from google import genai
from google.genai import types

from app.core.config import Settings
from app.database.types import EMBEDDING_DIMENSIONS
from app.rag.bm25 import MultilingualTokenizer
from app.rag.protocols import EmbeddingProvider

logger = logging.getLogger(__name__)

# Cross-lingual concept bridges aligning Arabic, Egyptian Arabic, and English domains
CONCEPT_LEXICON: dict[str, tuple[str, ...]] = {
    "concept_shipping": (
        "shipping",
        "delivery",
        "cairo",
        "giza",
        "alexandria",
        "governorate",
        "شحن",
        "توصيل",
        "مصاريف",
        "قاهره",
        "جيزه",
        "اسكندريه",
        "محافظات",
        "مندوب",
        "دليفري",
    ),
    "concept_express": (
        "express",
        "same-day",
        "same",
        "today",
        "fast",
        "urgent",
        "سريع",
        "نفس اليوم",
        "النهارده",
        "فوري",
        "مستعجل",
    ),
    "concept_returns": (
        "return",
        "refund",
        "exchange",
        "14",
        "policy",
        "pickup",
        "ارجاع",
        "استرجاع",
        "ارجع",
        "استرداد",
        "استبدال",
        "فلوسي",
        "مرتجع",
    ),
    "concept_payment": (
        "payment",
        "cod",
        "cash",
        "visa",
        "mastercard",
        "instapay",
        "valu",
        "installment",
        "دفع",
        "كاش",
        "استلام",
        "فيزا",
        "انستاباي",
        "تقسيط",
        "فاليو",
        "بطاقه",
        "محفظه",
    ),
    "concept_warranty": (
        "warranty",
        "guarantee",
        "repair",
        "defect",
        "electronics",
        "ضمان",
        "صيانه",
        "عيب",
        "تصليح",
        "الكترونيات",
        "سنه",
    ),
    "concept_cancel": (
        "cancel",
        "modify",
        "edit",
        "address",
        "change",
        "الغاء",
        "الغي",
        "تعديل",
        "غير",
        "عنوان",
    ),
    "concept_damaged": (
        "damaged",
        "broken",
        "missing",
        "wrong",
        "defective",
        "claim",
        "مكسور",
        "تالف",
        "ناقص",
        "غلط",
        "بايظ",
        "متضرر",
    ),
    "concept_loyalty": (
        "points",
        "loyalty",
        "coupon",
        "promo",
        "discount",
        "voucher",
        "نقاط",
        "كوبون",
        "خصم",
        "برومو",
        "كود",
        "ولاء",
    ),
    "concept_b2b": (
        "invoice",
        "vat",
        "tax",
        "corporate",
        "business",
        "company",
        "receipt",
        "فاتوره",
        "ضريبيه",
        "شركه",
        "شركات",
        "جمله",
    ),
    "concept_hours": (
        "hours",
        "branch",
        "branches",
        "hotline",
        "support",
        "contact",
        "open",
        "friday",
        "مواعيد",
        "فرع",
        "فروع",
        "عمل",
        "تواصل",
        "خط ساخن",
        "الجمعه",
    ),
}


class DeterministicMultilingualEmbeddingProvider:
    """Offline 256-dim L2-normalized embedding provider with bilingual concept alignment."""

    def __init__(self, dimensions: int = EMBEDDING_DIMENSIONS) -> None:
        self._dimensions = dimensions

    @property
    def provider_name(self) -> str:
        """Canonical provider identifier."""
        return "deterministic_multilingual"

    @property
    def dimensions(self) -> int:
        """Fixed output embedding dimension."""
        return self._dimensions

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts deterministically."""
        return [self._embed_one(text) for text in texts]

    async def embed_query(self, query: str) -> list[float]:
        """Embed a single search query deterministically."""
        return self._embed_one(query)

    def _embed_one(self, text: str) -> list[float]:
        """Project tokens, character trigrams, and cross-lingual concepts into R^D."""
        vector = [0.0] * self._dimensions
        tokens = MultilingualTokenizer.tokenize(text)
        if not tokens:
            vector[0] = 1.0
            return vector

        for token in tokens:
            self._accumulate(vector, f"tok:{token}", weight=1.0)
            if len(token) >= 4:
                for i in range(len(token) - 2):
                    self._accumulate(vector, f"tri:{token[i : i + 3]}", weight=0.35)

        joined = " ".join(tokens)
        for concept_key, triggers in CONCEPT_LEXICON.items():
            hits = sum(1 for trig in triggers if trig in joined)
            if hits > 0:
                self._accumulate(vector, concept_key, weight=2.2 * min(hits, 3))

        return self._l2_normalize(vector)

    def _accumulate(self, vector: list[float], feature: str, weight: float) -> None:
        """Hash feature with signed projection (feature hashing trick)."""
        digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
        index = int.from_bytes(digest[:4], "big") % self._dimensions
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vector[index] += sign * weight

    @staticmethod
    def _l2_normalize(vector: list[float]) -> list[float]:
        """Scale vector to unit Euclidean norm."""
        norm = math.sqrt(sum(v * v for v in vector))
        if norm == 0.0:
            return vector
        return [round(v / norm, 6) for v in vector]


class GeminiEmbeddingProvider:
    """Calls Gemini embedding models via google-genai with Matryoshka dimensionality."""

    def __init__(
        self,
        api_key: str,
        model: str,
        dimensions: int = EMBEDDING_DIMENSIONS,
        timeout_seconds: float = 20.0,
    ) -> None:
        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._dimensions = dimensions
        self._timeout_seconds = timeout_seconds
        self._fallback = DeterministicMultilingualEmbeddingProvider(dimensions)

    @property
    def provider_name(self) -> str:
        """Canonical provider identifier."""
        return "gemini"

    @property
    def dimensions(self) -> int:
        """Fixed output embedding dimension."""
        return self._dimensions

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed document passages with graceful fallback on upstream errors."""
        if not texts:
            return []
        return await self._embed_batch(texts, task_type="RETRIEVAL_DOCUMENT")

    async def embed_query(self, query: str) -> list[float]:
        """Embed a search query with RETRIEVAL_QUERY task optimization."""
        vectors = await self._embed_batch([query], task_type="RETRIEVAL_QUERY")
        return vectors[0]

    async def _embed_batch(self, texts: list[str], task_type: str) -> list[list[float]]:
        """Call google-genai embed_content and L2-normalize outputs."""
        config = types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=self._dimensions,
        )
        try:
            response = await asyncio.wait_for(
                asyncio.to_thread(
                    self._client.models.embed_content,
                    model=self._model,
                    contents=texts,
                    config=config,
                ),
                timeout=self._timeout_seconds,
            )
            embeddings = response.embeddings or []
            if len(embeddings) != len(texts):
                raise ValueError("Mismatched embedding batch length from Gemini")
            return [self._normalize(list(item.values or [])) for item in embeddings]
        except Exception as exc:
            logger.warning("Gemini embedding failed (%s); falling back locally.", exc)
            return await self._fallback.embed_texts(texts)

    @staticmethod
    def _normalize(values: list[float]) -> list[float]:
        """L2-normalize returned Matryoshka vector."""
        norm = math.sqrt(sum(v * v for v in values))
        if norm == 0.0:
            return values
        return [round(v / norm, 6) for v in values]


class EmbeddingProviderFactory:
    """Instantiates Gemini or deterministic multilingual embeddings from settings."""

    @staticmethod
    def create(settings: Settings) -> EmbeddingProvider:
        """Select Gemini embeddings when API key is set and not forced to mock."""
        has_key = bool(settings.gemini_api_key.strip())
        if settings.llm_provider != "mock" and has_key:
            return GeminiEmbeddingProvider(
                api_key=settings.gemini_api_key.strip(),
                model=settings.gemini_embedding_model,
                timeout_seconds=settings.llm_timeout_seconds,
            )
        return DeterministicMultilingualEmbeddingProvider()
