"""Arabic/English light-stemming tokenizer and Okapi BM25 lexical scorer."""

import math
import re

from app.ai.text_normalizer import ArabicTextNormalizer

TOKEN_RE = re.compile(r"[a-z0-9\u0600-\u06FF]+")
ARABIC_PREFIXES: tuple[str, ...] = ("وال", "بال", "كال", "فال", "لل", "ال")
BM25_K1 = 1.5
BM25_B = 0.75

STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "is",
        "are",
        "a",
        "an",
        "in",
        "on",
        "at",
        "to",
        "for",
        "of",
        "and",
        "or",
        "my",
        "me",
        "you",
        "your",
        "do",
        "does",
        "can",
        "i",
        "what",
        "how",
        "policy",
        "nilemart",
        "through",
        "about",
        "في",
        "من",
        "علي",
        "الي",
        "عن",
        "هل",
        "ما",
        "هو",
        "هي",
        "ده",
        "دي",
        "لو",
        "سمحت",
        "عايز",
        "عاوز",
        "ممكن",
        "ايه",
        "ازاي",
        "سياسه",
        "خلالكم",
    }
)


class MultilingualTokenizer:
    """Normalizes Arabic/English text and applies light Arabic prefix stemming."""

    @classmethod
    def tokenize(cls, text: str) -> list[str]:
        """Extract normalized, lightly stemmed tokens excluding common stopwords."""
        normalized = ArabicTextNormalizer.normalize(text)
        raw_tokens = TOKEN_RE.findall(normalized)
        stemmed: list[str] = []
        for token in raw_tokens:
            stem = cls._light_stem_arabic(token)
            if len(stem) >= 2 and stem not in STOPWORDS:
                stemmed.append(stem)
        return stemmed

    @staticmethod
    def _light_stem_arabic(token: str) -> str:
        """Strip common Arabic definite/prepositional prefixes while preserving roots."""
        for prefix in ARABIC_PREFIXES:
            if token.startswith(prefix) and len(token) - len(prefix) >= 3:
                return token[len(prefix) :]
        return token


class OkapiBM25Scorer:
    """Computes Okapi BM25 relevance scores over a tenant's document chunks."""

    def __init__(self, k1: float = BM25_K1, b: float = BM25_B) -> None:
        self._k1 = k1
        self._b = b

    def score_documents(self, query: str, normalized_docs: list[str]) -> list[float]:
        """Return BM25 score per document aligned with input order."""
        if not normalized_docs:
            return []

        query_terms = MultilingualTokenizer.tokenize(query)
        if not query_terms:
            return [0.0] * len(normalized_docs)

        tokenized_docs = [MultilingualTokenizer.tokenize(doc) for doc in normalized_docs]
        doc_count = len(tokenized_docs)
        avg_len = max(1.0, sum(len(doc) for doc in tokenized_docs) / doc_count)

        doc_freqs: dict[str, int] = {}
        for tokens in tokenized_docs:
            for unique_term in set(tokens):
                doc_freqs[unique_term] = doc_freqs.get(unique_term, 0) + 1

        scores: list[float] = []
        for tokens in tokenized_docs:
            scores.append(self._score_single(query_terms, tokens, doc_freqs, doc_count, avg_len))
        return scores

    def _score_single(
        self,
        query_terms: list[str],
        doc_tokens: list[str],
        doc_freqs: dict[str, int],
        doc_count: int,
        avg_len: float,
    ) -> float:
        """Evaluate BM25 sum across all query terms for one chunk."""
        if not doc_tokens:
            return 0.0
        term_counts: dict[str, int] = {}
        for token in doc_tokens:
            term_counts[token] = term_counts.get(token, 0) + 1

        doc_len = len(doc_tokens)
        score = 0.0
        for term in query_terms:
            tf = term_counts.get(term, 0)
            if tf == 0:
                continue
            df = doc_freqs.get(term, 0)
            idf = math.log(1.0 + (doc_count - df + 0.5) / (df + 0.5))
            denom = tf + self._k1 * (1.0 - self._b + self._b * (doc_len / avg_len))
            score += idf * ((tf * (self._k1 + 1.0)) / denom)
        return round(score, 6)
