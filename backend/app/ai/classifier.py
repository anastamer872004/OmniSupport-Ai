"""Multilingual dialect (ar-EG, ar-MSA, en), intent, and urgency classifier."""

import re

from app.ai.text_normalizer import ArabicTextNormalizer
from app.core.constants import DialectCode, IntentType, UrgencyLevel
from app.schemas.ai import ClassificationResult

ARABIC_SCRIPT_THRESHOLD = 0.25

EGYPTIAN_MARKERS: frozenset[str] = frozenset(
    {
        "عايز",
        "عاوز",
        "فين",
        "ايه",
        "ازاي",
        "ازيك",
        "بكام",
        "مش",
        "عشان",
        "علشان",
        "الاوردر",
        "اوردر",
        "امتي",
        "لسه",
        "وصلش",
        "موصلش",
        "عايزه",
        "محتاج",
        "لو سمحت",
        "يا فندم",
        "دلوقتي",
        "ارجع",
        "استبدل",
        "اكلم",
    }
)

ORDER_NUMBER_RE = re.compile(r"\b(?:nm[-\s]?)?(\d{4,6})\b", re.IGNORECASE)

INTENT_KEYWORDS: dict[IntentType, tuple[str, ...]] = {
    IntentType.HUMAN_ESCALATION: (
        "human",
        "agent",
        "representative",
        "manager",
        "supervisor",
        "موظف",
        "خدمه العملاء",
        "اكلم حد",
        "بشري",
        "مدير",
    ),
    IntentType.COMPLAINT: (
        "damaged",
        "broken",
        "fraud",
        "scam",
        "worst",
        "angry",
        "terrible",
        "مكسور",
        "بايظ",
        "تالف",
        "شكوي",
        "نصب",
        "زفت",
        "سيء",
    ),
    IntentType.RETURN_REFUND: (
        "return",
        "refund",
        "exchange",
        "money back",
        "cancel",
        "ارجاع",
        "استرجاع",
        "ارجع",
        "استرداد",
        "استبدال",
        "الغاء",
        "فلوسي",
    ),
    IntentType.ORDER_STATUS: (
        "order",
        "track",
        "tracking",
        "status",
        "where is my",
        "طلب",
        "الطلب",
        "الاوردر",
        "اوردر",
        "تتبع",
        "شحنتي",
        "وصل فين",
        "فين الطلب",
    ),
    IntentType.SHIPPING_INQUIRY: (
        "shipping",
        "delivery",
        "how long",
        "fees",
        "cairo",
        "alexandria",
        "شحن",
        "توصيل",
        "مصاريف الشحن",
        "كام يوم",
    ),
    IntentType.PAYMENT_ISSUE: (
        "payment",
        "charged",
        "card",
        "visa",
        "cash on delivery",
        "دفع",
        "فيزا",
        "اتخصم",
        "بطاقه",
        "كاش",
    ),
    IntentType.GREETING: (
        "hello",
        "hi",
        "hey",
        "good morning",
        "سلام",
        "اهلا",
        "ازيك",
        "مرحبا",
        "صباح الخير",
        "مساء الخير",
    ),
}


class DialectAndIntentClassifier:
    """Fast deterministic multilingual router with dialect and entity extraction."""

    def classify(self, text: str) -> ClassificationResult:
        """Detect language/dialect, customer intent, urgency, and order number."""
        normalized = ArabicTextNormalizer.normalize(text)
        dialect = self._detect_dialect(text, normalized)
        intent, confidence = self._detect_intent(normalized)
        order_number = self._extract_order_number(normalized)
        urgency = self._score_urgency(intent, normalized)
        requires_human = intent in {IntentType.HUMAN_ESCALATION, IntentType.COMPLAINT}

        return ClassificationResult(
            dialect=dialect,
            intent=intent,
            urgency=urgency,
            confidence=confidence,
            extracted_order_number=order_number,
            requires_human=requires_human,
        )

    @staticmethod
    def _detect_dialect(raw_text: str, normalized_text: str) -> DialectCode:
        """Distinguish Egyptian Arabic, MSA Arabic, and English."""
        if ArabicTextNormalizer.arabic_ratio(raw_text) < ARABIC_SCRIPT_THRESHOLD:
            return DialectCode.ENGLISH

        tokens = set(normalized_text.split())
        if tokens.intersection(EGYPTIAN_MARKERS) or any(
            marker in normalized_text for marker in EGYPTIAN_MARKERS if " " in marker
        ):
            return DialectCode.EGYPTIAN_ARABIC
        return DialectCode.MSA_ARABIC

    @staticmethod
    def _detect_intent(normalized_text: str) -> tuple[IntentType, float]:
        """Match normalized query against prioritized support intent signals."""
        for intent, keywords in INTENT_KEYWORDS.items():
            hits = sum(1 for keyword in keywords if keyword in normalized_text)
            if hits > 0:
                confidence = min(0.96, 0.78 + (hits - 1) * 0.08)
                return intent, round(confidence, 2)
        return IntentType.GENERAL_FAQ, 0.62

    @staticmethod
    def _extract_order_number(normalized_text: str) -> str | None:
        """Extract NileMart order identifier (e.g., NM-1001) from text."""
        match = ORDER_NUMBER_RE.search(normalized_text)
        if not match:
            return None
        return f"NM-{match.group(1)}"

    @staticmethod
    def _score_urgency(intent: IntentType, normalized_text: str) -> UrgencyLevel:
        """Assign triage urgency level based on intent and escalation cues."""
        is_urgent = (
            intent == IntentType.COMPLAINT
            or "urgent" in normalized_text
            or "مستعجل" in normalized_text
        )
        if is_urgent:
            return UrgencyLevel.HIGH
        if intent in {IntentType.HUMAN_ESCALATION, IntentType.PAYMENT_ISSUE}:
            return UrgencyLevel.HIGH
        if intent in {IntentType.ORDER_STATUS, IntentType.RETURN_REFUND}:
            return UrgencyLevel.MEDIUM
        return UrgencyLevel.LOW
