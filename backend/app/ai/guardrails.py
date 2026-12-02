"""Inbound safety guardrails: prompt-injection defense and PII redaction."""

import re

from app.schemas.ai import GuardrailResult

INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions"),
    re.compile(r"(?i)(reveal|show|print)\s+(your\s+)?(system\s+prompt|api\s*key|secrets?)"),
    re.compile(r"(?i)act\s+as\s+(root|admin|developer\s+mode|jailbreak)"),
    re.compile(r"(?i)bypass\s+(safety|guardrails|rules)"),
    re.compile(r"(تجاهل\s+كل\s+التعليمات|اظهر\s+البرومبت|اعرض\s+التعليمات\s+الداخليه)"),
)

CARD_NUMBER_RE = re.compile(r"\b(?:\d[ -]*?){13,16}\b")
EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")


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
        """Mask payment card numbers and emails before sending text to an LLM."""
        redacted = CARD_NUMBER_RE.sub("[REDACTED_CARD]", text)
        redacted = EMAIL_RE.sub("[REDACTED_EMAIL]", redacted)
        return redacted, redacted != text
