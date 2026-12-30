"""Multilingual dialect (ar-EG, ar-MSA, en), clinic & support intent, and entity classifier."""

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
        "احجز",
        "معاد",
        "ميعاد",
        "غالي",
        "غاليه",
        "بكره",
        "النهارده",
        "دكتور",
        "سناني",
        "ضرسي",
        "عندكم",
        "ينفع",
        "فاتحه",
        "فيه",
        "بياخد",
        "طب",
        "عادي",
        "بتستخدموا",
        "شويه",
        "بعده",
    }
)

ORDER_NUMBER_RE = re.compile(r"\b(?:nm[-\s]?)(\d{4,6})\b|\b(\d{4,6})\b", re.IGNORECASE)
BOOKING_CODE_RE = re.compile(r"\b(apt-[a-z0-9]{4,10}(?:-[a-z0-9]{2,6})?)\b", re.IGNORECASE)

INTENT_KEYWORDS: dict[IntentType, tuple[str, ...]] = {
    IntentType.MEDICAL_CLINICAL: (
        "antibiotic",
        "prescription",
        "diagnose",
        "diagnosis",
        "dosage",
        "infection",
        "severe pain",
        "bleeding",
        "abscess",
        "swelling",
        "مضاد حيوي",
        "تشخيص",
        "دواء",
        "مسكن",
        "الم شديد",
        "ورم",
        "خراج",
        "نزيف",
        "روشته",
    ),
    IntentType.HUMAN_ESCALATION: (
        "human",
        "agent",
        "representative",
        "manager",
        "supervisor",
        "receptionist",
        "موظف",
        "خدمه العملاء",
        "اكلم حد",
        "بشري",
        "مدير",
        "الاستقبال",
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
    IntentType.RESCHEDULE_APPOINTMENT: (
        "reschedule",
        "move appointment",
        "change time",
        "change appointment",
        "postpone",
        "تعديل الموعد",
        "تغيير الموعد",
        "اغير الميعاد",
        "اجل الميعاد",
        "تاجيل",
    ),
    IntentType.CANCEL_APPOINTMENT: (
        "cancel appointment",
        "cancel booking",
        "cancel my visit",
        "الغاء الموعد",
        "الغي الحجز",
        "الغي الميعاد",
        "الغاء الحجز",
    ),
    IntentType.PRICE_OBJECTION: (
        "too expensive",
        "expensive",
        "high price",
        "discount",
        "cheaper",
        "overpriced",
        "غالي",
        "غاليه",
        "السعر عالي",
        "الاسعار غاليه",
        "خصم",
        "ارخص",
    ),
    IntentType.BOOK_APPOINTMENT: (
        "book appointment",
        "book an appointment",
        "book a visit",
        "book consultation",
        "appointment",
        "reserve slot",
        "schedule a visit",
        "حجز",
        "احجز",
        "موعد",
        "ميعاد",
        "معاد",
        "كشف",
    ),
    IntentType.CHECK_AVAILABILITY: (
        "available",
        "availability",
        "free slot",
        "open slot",
        "when can i come",
        "مواعيد متاحه",
        "متاح امتي",
        "فاضي امتي",
        "ايه المواعيد",
    ),
    IntentType.STAFF_INQUIRY: (
        "doctor",
        "dentist",
        "specialist",
        "dr.",
        "دكتور",
        "دكتوره",
        "اطباء",
        "الدكاتره",
        "تخصص",
    ),
    IntentType.SERVICE_INQUIRY: (
        "whitening",
        "cleaning",
        "scaling",
        "implant",
        "veneer",
        "root canal",
        "braces",
        "aligner",
        "filling",
        "services",
        "price",
        "prices",
        "cost",
        "how much",
        "تبييض",
        "تنظيف",
        "زراعه",
        "فينير",
        "حشو عصب",
        "تقويم",
        "الخدمات",
        "اسعار",
        "بكام",
    ),
    IntentType.CLINIC_INFO: (
        "location",
        "address",
        "branch",
        "working hours",
        "opening hours",
        "parking",
        "العنوان",
        "الفرع",
        "مواعيد العمل",
        "المعادي",
        "التجمع",
    ),
    IntentType.FEEDBACK_REVIEW: (
        "review",
        "rating",
        "feedback",
        "rate my visit",
        "تقييم",
        "رايي",
        "ممتاز",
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

SERVICE_HINTS: dict[str, tuple[str, ...]] = {
    "whitening": ("whitening", "zoom", "تبييض"),
    "cleaning": ("cleaning", "scaling", "polishing", "تنظيف", "جير"),
    "implant": ("implant", "زراعه"),
    "veneer": ("veneer", "emax", "e-max", "فينير"),
    "root canal": ("root canal", "endodont", "حشو عصب", "عصب"),
    "orthodontics": ("braces", "ortho", "aligner", "invisalign", "تقويم"),
    "filling": ("filling", "composite", "حشو تجميلي"),
    "consultation": ("consultation", "checkup", "x-ray", "كشف", "اشعه"),
}

STAFF_HINTS: dict[str, tuple[str, ...]] = {
    "karim": ("karim", "كريم"),
    "salma": ("salma", "سلمي"),
    "tarek": ("tarek", "طارق"),
    "nourhan": ("nourhan", "نورهان"),
}


class DialectAndIntentClassifier:
    """Fast deterministic multilingual router with clinic & e-commerce entity extraction."""

    def classify(self, text: str) -> ClassificationResult:
        """Detect language/dialect, intent, urgency, and booking/order entities."""
        normalized = ArabicTextNormalizer.normalize(text)
        dialect = self._detect_dialect(text, normalized)
        intent, confidence = self._detect_intent(normalized)
        booking_code = self._extract_booking_code(text)
        order_number = None if booking_code else self._extract_order_number(normalized, intent)
        service_hint = self._match_hint(normalized, SERVICE_HINTS)
        staff_hint = self._match_hint(normalized, STAFF_HINTS)
        urgency = self._score_urgency(intent, normalized)
        requires_human = intent in {
            IntentType.HUMAN_ESCALATION,
            IntentType.COMPLAINT,
            IntentType.MEDICAL_CLINICAL,
        }

        return ClassificationResult(
            dialect=dialect,
            intent=intent,
            urgency=urgency,
            confidence=confidence,
            extracted_order_number=order_number,
            extracted_booking_code=booking_code,
            extracted_service_hint=service_hint,
            extracted_staff_hint=staff_hint,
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
        """Match normalized query against prioritized support & clinic intent signals."""
        has_escalation_cue = any(
            k in normalized_text for k in INTENT_KEYWORDS[IntentType.HUMAN_ESCALATION]
        )
        clinic_hours_cues = (
            "مواعيد عمل",
            "مواعيد العمل",
            "working hours",
            "opening hours",
            "جراج",
            "parking",
        )
        if not has_escalation_cue and any(k in normalized_text for k in clinic_hours_cues):
            return IntentType.CLINIC_INFO, 0.90

        out_of_domain_booking = any(
            k in normalized_text for k in ("flight", "airline", "hotel", "فنادق", "طيران", "تذاكر")
        )
        price_cues = ("سعر", "اسعار", "بكام", "how much", "cost")
        asking_price = any(k in normalized_text for k in price_cues)

        for intent, keywords in INTENT_KEYWORDS.items():
            if intent == IntentType.MEDICAL_CLINICAL and "infection control" in normalized_text:
                effective = tuple(k for k in keywords if k != "infection")
            elif intent == IntentType.BOOK_APPOINTMENT and (out_of_domain_booking or asking_price):
                continue
            else:
                effective = keywords
            hits = sum(1 for keyword in effective if keyword in normalized_text)
            if hits > 0:
                confidence = min(0.96, 0.78 + (hits - 1) * 0.08)
                return intent, round(confidence, 2)
        return IntentType.GENERAL_FAQ, 0.62

    @staticmethod
    def _extract_booking_code(raw_text: str) -> str | None:
        match = BOOKING_CODE_RE.search(raw_text)
        return match.group(1).upper() if match else None

    @staticmethod
    def _extract_order_number(normalized_text: str, intent: IntentType) -> str | None:
        order_intents = {
            IntentType.ORDER_STATUS,
            IntentType.RETURN_REFUND,
            IntentType.COMPLAINT,
        }
        has_order_cue = (
            "nm-" in normalized_text or "اوردر" in normalized_text or "order" in normalized_text
        )
        if intent not in order_intents and not has_order_cue:
            return None
        match = ORDER_NUMBER_RE.search(normalized_text)
        if not match:
            return None
        digits = match.group(1) or match.group(2)
        return f"NM-{digits}" if digits else None

    @staticmethod
    def _match_hint(normalized_text: str, mapping: dict[str, tuple[str, ...]]) -> str | None:
        for canonical, keywords in mapping.items():
            if any(k in normalized_text for k in keywords):
                return canonical
        return None

    @staticmethod
    def _score_urgency(intent: IntentType, normalized_text: str) -> UrgencyLevel:
        """Assign triage urgency level based on clinical, complaint, or escalation cues."""
        if intent == IntentType.MEDICAL_CLINICAL:
            return UrgencyLevel.CRITICAL
        is_urgent = (
            intent == IntentType.COMPLAINT
            or "urgent" in normalized_text
            or "مستعجل" in normalized_text
            or "طوارئ" in normalized_text
        )
        if is_urgent:
            return UrgencyLevel.HIGH
        if intent in {IntentType.HUMAN_ESCALATION, IntentType.PAYMENT_ISSUE}:
            return UrgencyLevel.HIGH
        if intent in {
            IntentType.ORDER_STATUS,
            IntentType.RETURN_REFUND,
            IntentType.BOOK_APPOINTMENT,
            IntentType.RESCHEDULE_APPOINTMENT,
            IntentType.CANCEL_APPOINTMENT,
        }:
            return UrgencyLevel.MEDIUM
        return UrgencyLevel.LOW
