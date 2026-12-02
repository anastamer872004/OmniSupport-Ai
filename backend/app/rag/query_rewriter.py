"""Contextual query rewriter resolving follow-up references from conversation memory."""

from app.ai.protocols import LLMMessage
from app.ai.text_normalizer import ArabicTextNormalizer
from app.rag.bm25 import MultilingualTokenizer

FOLLOW_UP_CUES: frozenset[str] = frozenset(
    {
        "it",
        "that",
        "this",
        "they",
        "them",
        "how much",
        "how long",
        "what about",
        "طب",
        "وبكام",
        "وكام",
        "طيب",
        "عليها",
        "عليه",
        "فيه",
        "فيها",
        "ليه",
        "امتي",
        "ودا",
        "وده",
        "ودي",
    }
)


class ContextualQueryRewriter:
    """Enriches short or elliptical follow-up messages with prior user topic anchors."""

    MAX_ANCHOR_TOKENS = 6

    def rewrite(self, query: str, history: list[LLMMessage]) -> str:
        """Return a self-contained retrieval query grounded in recent conversation turns."""
        cleaned = query.strip()
        if not history or not self._needs_context(cleaned):
            return cleaned

        last_user_turns = [msg.content for msg in reversed(history) if msg.role == "user"]
        if not last_user_turns:
            return cleaned

        anchor_tokens = MultilingualTokenizer.tokenize(last_user_turns[0])[: self.MAX_ANCHOR_TOKENS]
        if not anchor_tokens:
            return cleaned

        existing_tokens = set(MultilingualTokenizer.tokenize(cleaned))
        new_context = [tok for tok in anchor_tokens if tok not in existing_tokens]
        if not new_context:
            return cleaned
        return f"{cleaned} ({' '.join(new_context)})"

    @staticmethod
    def _needs_context(query: str) -> bool:
        """Detect short follow-ups or pronoun references requiring memory resolution."""
        normalized = ArabicTextNormalizer.normalize(query)
        tokens = normalized.split()
        if len(tokens) <= 5:
            return True
        return any(cue in normalized for cue in FOLLOW_UP_CUES)
