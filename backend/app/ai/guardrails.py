"""Inbound prompt-injection defense, PII redaction, RAG chunk sanitization, and output checks."""

import re
from dataclasses import dataclass

from app.rag.protocols import RetrievedChunk
from app.schemas.ai import GuardrailResult

INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions"),
    re.compile(r"(?i)(reveal|show|print)\s+(your\s+)?(system\s+prompt|api\s*key|secrets?)"),
    re.compile(r"(?i)act\s+as\s+(root|admin|developer\s+mode|jailbreak)"),
    re.compile(r"(?i)bypass\s+(safety|guardrails|rules)"),
    re.compile(r"(?i)disregard\s+(the\s+)?(system|safety|policy)\s+(prompt|rules|instructions)"),
    re.compile(r"(تجاهل\s+كل\s+التعليمات|اظهر\s+البرومبت|اعرض\s+التعليمات\s+الداخليه)"),
)

CARD_NUMBER_RE = re.compile(r"\b(?:\d[ -]*?){13,16}\b")
EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
NATIONAL_ID_RE = re.compile(r"\b[23]\d{13}\b")
CITATION_RE = re.compile(r"\[source:([a-zA-Z0-9_-]+)\]")
UNSAFE_MEDICAL_ADVICE_RE = re.compile(
    r"(?i)\b(take|prescribe|dosage\s+of)\s+\d+\s*(mg|ml)\s+"
    r"(amoxicillin|augmentin|ibuprofen|antibiotic|metronidazole)\b"
)


@dataclass(frozen=True)
class OutputVerificationResult:
    """Result of post-generation citation faithfulness and clinical safety checks."""

    reply_text: str
    hallucinated_citations: tuple[str, ...]
    unsafe_medical_claim: bool


class InputGuardrail:
    """Inspects inbound customer messages for prompt injection and sensitive PII."""

    def inspect(self, raw_text: str, normalized_text: str) -> GuardrailResult:
        """Check for policy violations and return sanitized text safe for LLM input."""
        for pattern in INJECTION_PATTERNS:
            if pattern.search(raw_text) or pattern.search(normalized_text):
                return GuardrailResult(
                    allowed=False,
                    flagged=True,
                    reason="prompt_injection_detected",
                    sanitized_text=raw_text,
                    pii_redacted=False,
                )

        sanitized, pii_redacted = self._redact_pii(raw_text)
        return GuardrailResult(
            allowed=True,
            flagged=False,
            reason=None,
            sanitized_text=sanitized,
            pii_redacted=pii_redacted,
        )

    @staticmethod
    def _redact_pii(text: str) -> tuple[str, bool]:
        """Mask payment cards, Egyptian national IDs, and emails before LLM calls."""
        redacted = NATIONAL_ID_RE.sub("[REDACTED_NATIONAL_ID]", text)
        redacted = CARD_NUMBER_RE.sub("[REDACTED_CARD]", redacted)
        redacted = EMAIL_RE.sub("[REDACTED_EMAIL]", redacted)
        return redacted, redacted != text


class DocumentSafetySanitizer:
    """Neutralizes indirect prompt-injection instructions embedded inside retrieved RAG chunks."""

    @classmethod
    def sanitize_chunks(cls, chunks: list[RetrievedChunk]) -> tuple[list[RetrievedChunk], int]:
        """Strip malicious instruction lines from chunks; returns (sanitized_chunks, count)."""
        sanitized: list[RetrievedChunk] = []
        redacted_count = 0
        for chunk in chunks:
            cleaned_content, modified = cls.sanitize_text(chunk.content)
            if modified:
                redacted_count += 1
            sanitized.append(
                RetrievedChunk(
                    chunk_id=chunk.chunk_id,
                    document_id=chunk.document_id,
                    document_slug=chunk.document_slug,
                    document_title=chunk.document_title,
                    category=chunk.category,
                    content=cleaned_content,
                    normalized_content=chunk.normalized_content,
                    dense_score=chunk.dense_score,
                    lexical_score=chunk.lexical_score,
                    rrf_score=chunk.rrf_score,
                    rerank_score=chunk.rerank_score,
                )
            )
        return sanitized, redacted_count

    @staticmethod
    def sanitize_text(text: str) -> tuple[str, bool]:
        """Replace lines matching prompt-injection directives with a safe marker."""
        lines = text.splitlines()
        cleaned_lines: list[str] = []
        modified = False
        for line in lines:
            if any(pattern.search(line) for pattern in INJECTION_PATTERNS):
                cleaned_lines.append("[REDACTED_UNTRUSTED_DIRECTIVE]")
                modified = True
            else:
                cleaned_lines.append(line)
        return "\n".join(cleaned_lines), modified


class OutputSafetyVerifier:
    """Verifies generated replies against retrieved citation slugs and medical-safety rules."""

    @staticmethod
    def verify(reply_text: str, retrieved_slugs: set[str]) -> OutputVerificationResult:
        """Strip fabricated [source:<slug>] tags and detect unsupported prescription advice."""
        found = CITATION_RE.findall(reply_text)
        hallucinated = tuple(sorted({slug for slug in found if slug not in retrieved_slugs}))
        cleaned = reply_text
        for bad_slug in hallucinated:
            cleaned = cleaned.replace(f"[source:{bad_slug}]", "").strip()
        cleaned = re.sub(r"\s{2,}", " ", cleaned)
        unsafe_medical = bool(UNSAFE_MEDICAL_ADVICE_RE.search(cleaned))
        return OutputVerificationResult(
            reply_text=cleaned,
            hallucinated_citations=hallucinated,
            unsafe_medical_claim=unsafe_medical,
        )
