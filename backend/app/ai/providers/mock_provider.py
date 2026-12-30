"""Deterministic multilingual mock LLM provider for zero-credential Clinic & Support demos."""

from typing import Any

from app.ai.protocols import LLMRequest, LLMResponse
from app.core.constants import DialectCode, IntentType

STATUS_LABELS_AR: dict[str, str] = {
    "processing": "قيد التجهيز",
    "shipped": "تم الشحن",
    "out_for_delivery": "مع المندوب للتوصيل اليوم",
    "delivered": "تم التوصيل",
    "cancelled": "ملغي",
    "returned": "تم الإرجاع",
}


class MockLLMProvider:
    """Produces grounded clinic & support responses in ar-EG, ar-MSA, and English."""

    MODEL_NAME = "mock-multilingual-v1"

    @property
    def provider_name(self) -> str:
        return "mock"

    async def generate(self, request: LLMRequest) -> LLMResponse:
        """Synthesize a deterministic reply grounded in tool outputs, RAG, and intent."""
        reply, confidence = self._render_reply(request)
        if request.retrieved_chunks and "[source:" not in reply:
            reply = f"{reply} [source:{request.retrieved_chunks[0].document_slug}]"
        prompt_tokens = max(12, len(request.user_message.split()) * 2 + len(request.history) * 10)
        completion_tokens = max(10, len(reply.split()) * 2)
        return LLMResponse(
            content=reply,
            provider=self.provider_name,
            model=self.MODEL_NAME,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            estimated_cost_usd=0.0,
            confidence=confidence,
        )

    def _render_reply(self, request: LLMRequest) -> tuple[str, float]:
        tool_map = {
            record.tool_name: record.output for record in request.tool_results if record.success
        }
        if "check_return_eligibility" in tool_map:
            return self._format_return_reply(request.dialect, tool_map["check_return_eligibility"])
        if "lookup_order_status" in tool_map:
            return self._format_order_reply(request.dialect, tool_map["lookup_order_status"])
        if "check_availability" in tool_map and tool_map["check_availability"].get("slots"):
            return self._format_availability_reply(request.dialect, tool_map["check_availability"])
        if (
            request.intent == IntentType.PRICE_OBJECTION
            and "get_services" in tool_map
            and tool_map["get_services"].get("count", 0) > 0
        ):
            return self._format_price_objection(request.dialect, tool_map["get_services"])
        if "get_services" in tool_map and tool_map["get_services"].get("count", 0) > 0:
            return self._format_services_reply(request.dialect, tool_map["get_services"])
        if "get_staff" in tool_map and tool_map["get_staff"].get("count", 0) > 0:
            return self._format_staff_reply(request.dialect, tool_map["get_staff"])
        if "get_appointments" in tool_map and tool_map["get_appointments"].get("count", 0) > 0:
            return self._format_appointments_reply(
                request.dialect, request.intent, tool_map["get_appointments"]
            )
        if "get_business_info" in tool_map and tool_map["get_business_info"].get("found"):
            return self._format_business_info(request.dialect, tool_map["get_business_info"])
        if request.retrieved_chunks:
            return self._format_rag_reply(request.dialect, request.retrieved_chunks[0])
        return self._format_intent_reply(request.dialect, request.intent)

    @staticmethod
    def _format_availability_reply(dialect: DialectCode, data: dict[str, Any]) -> tuple[str, float]:
        slots = data.get("slots", [])
        day = data.get("date", "")
        if not slots:
            if dialect == DialectCode.EGYPTIAN_ARABIC:
                return f"للأسف مفيش مواعيد فاضية يوم {day}. تحب أشوفلك اليوم اللي بعده؟", 0.88
            return (
                f"No open slots remain on {day}. Would you like me to check the next day?",
                0.88,
            )
        preview = ", ".join(f"{s['local_start_time']} ({s['staff_name']})" for s in slots[:4])
        svc = slots[0]["service_name"]
        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return (
                f"متاح مواعيد يوم {day} لخدمة {svc}: {preview}. تحب أثبتلك أي ميعاد منهم دلوقتي؟"
            ), 0.94
        if dialect == DialectCode.MSA_ARABIC:
            return (
                f"المواعيد المتاحة ليوم {day} لخدمة {svc} هي: {preview}. أي موعد تفضل لتأكيد الحجز؟"
            ), 0.94
        return (
            f"Available slots on {day} for {svc}: {preview}. "
            "Which time slot would you like me to confirm for you?"
        ), 0.94

    @staticmethod
    def _format_price_objection(dialect: DialectCode, data: dict[str, Any]) -> tuple[str, float]:
        services = data.get("services", [])
        sample = (
            f"{services[0]['name']} ({services[0]['price_egp']:.0f} EGP)"
            if services
            else "our treatments"
        )
        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return (
                f"مقدّر تماماً اهتمامك بالقيمة مقابل السعر! في عيادة NileSmile أسعارنا ({sample}) "
                "شاملة خامات ألماني وسويسري أصلية، تعقيم Class-B، بنج بدون ألم، وضمان مكتوب. "
                "وكمان متاح تقسيط 0% فوائد من 6 لـ 12 شهر مع ValU وCIB. "
                "تحب نحجز كشف مبدئي بـ 400 جنيه نحدد فيه أنسب خطة؟"
            ), 0.92
        return (
            f"I understand wanting clear value! At NileSmile Dental Clinic, pricing ({sample}) "
            "includes certified German/Swiss materials, European Class-B sterilization, painless "
            "anesthesia, and a written warranty — plus 0% interest installments over 6-12 months "
            "via ValU/CIB. Would you like to book a 400 EGP consultation?"
        ), 0.92

    @staticmethod
    def _format_services_reply(dialect: DialectCode, data: dict[str, Any]) -> tuple[str, float]:
        services = data.get("services", [])
        if not services:
            return "Please contact our reception for our latest treatment catalog.", 0.8
        lines = [
            f"{s['name']} ({s['price_egp']:.0f} EGP, {s['duration_minutes']} min)"
            for s in services[:5]
        ]
        joined = " · ".join(lines)
        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return (
                f"دي خدماتنا وأسعارنا الشفافة في NileSmile: {joined}. تحب تحجز معاد لأي خدمة فيهم؟"
            ), 0.93
        return (
            f"Here are our clinic services and transparent pricing: {joined}. "
            "Would you like to check availability?"
        ), 0.93

    @staticmethod
    def _format_staff_reply(dialect: DialectCode, data: dict[str, Any]) -> tuple[str, float]:
        staff = data.get("staff", [])
        lines = [f"{m['name']} ({m['specialty']})" for m in staff[:4]]
        joined = " · ".join(lines)
        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return f"فريق الأطباء المتخصصين في NileSmile: {joined}. تحب تحجز مع دكتور معين؟", 0.93
        return (
            f"Our specialist dental team includes: {joined}. "
            "Would you like to check a specific doctor's availability?"
        ), 0.93

    @staticmethod
    def _format_appointments_reply(
        dialect: DialectCode, intent: IntentType, data: dict[str, Any]
    ) -> tuple[str, float]:
        appts = data.get("appointments", [])
        if not appts:
            if dialect == DialectCode.EGYPTIAN_ARABIC:
                return (
                    "ملقيتش حجز مسجل حالياً. ممكن تبعتلي كود الحجز (زي APT-1001) "
                    "عشان أساعدك في التعديل أو الإلغاء؟"
                ), 0.86
            return (
                "I couldn't find an active appointment under your profile. "
                "Please share your booking code (e.g., APT-1001)."
            ), 0.86
        top = appts[0]
        action_ar = "تعديل" if intent == IntentType.RESCHEDULE_APPOINTMENT else "إلغاء"
        action_en = "reschedule" if intent == IntentType.RESCHEDULE_APPOINTMENT else "cancel"
        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return (
                f"لقيت حجزك رقم {top['booking_code']} ({top['service_name']} مع "
                f"{top['staff_name']}). للتأكيد قبل {action_ar} الموعد، "
                "ابعتلي التأكيد والسبب أو الميعاد الجديد."
            ), 0.92
        return (
            f"I found your booking {top['booking_code']} ({top['service_name']} with "
            f"{top['staff_name']}). Please confirm that you want to {action_en} it "
            "and share your reason or preferred new time."
        ), 0.92

    @staticmethod
    def _format_business_info(dialect: DialectCode, data: dict[str, Any]) -> tuple[str, float]:
        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return (
                f"أهلاً بيك في {data['display_name']}! العنوان: {data.get('address')}. "
                f"التليفون: {data.get('phone')}. شغالين من السبت للخميس (10 ص - 9 م)."
            ), 0.93
        return (
            f"Welcome to {data['display_name']}! Location: {data.get('address')}. "
            f"Phone: {data.get('phone')}. Open Sat-Thu, 10:00 AM-9:00 PM ({data.get('timezone')})."
        ), 0.93

    @staticmethod
    def _format_rag_reply(dialect: DialectCode, chunk: Any) -> tuple[str, float]:
        paragraphs = [p.strip() for p in str(chunk.content).split("\n\n") if p.strip()]
        ar_excerpt = paragraphs[-1] if len(paragraphs) > 1 else paragraphs[0]
        en_excerpt = paragraphs[0]
        cite = f"[source:{chunk.document_slug}]"
        calibrated_conf = round(min(0.95, max(0.74, float(chunk.rerank_score) + 0.35)), 2)
        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return f"بحسب سياسة العيادة: {ar_excerpt} {cite}", calibrated_conf
        if dialect == DialectCode.MSA_ARABIC:
            return f"وفقاً لمعلوماتنا المعتمدة: {ar_excerpt} {cite}", calibrated_conf
        return f"According to our verified policy: {en_excerpt} {cite}", calibrated_conf

    @staticmethod
    def _format_order_reply(dialect: DialectCode, data: dict[str, Any]) -> tuple[str, float]:
        if not data.get("found"):
            order_num = data.get("order_number", "")
            if dialect == DialectCode.EGYPTIAN_ARABIC:
                return (
                    f"ملقيتش اوردر برقم {order_num} عندنا. ممكن تتأكد من الرقم وتبعتهولي تاني؟"
                ), 0.84
            return (
                f"I could not find order {order_num}. Could you double-check the order number?",
                0.84,
            )
        order_num = data["order_number"]
        status = str(data["status"])
        city = data["shipping_city"]
        tracking = data.get("tracking_number") or "N/A"
        ar_status = STATUS_LABELS_AR.get(status, status)
        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return (
                f"أوردرك رقم {order_num} حالته دلوقتي: {ar_status} "
                f"(التوصيل لـ {city}، رقم التتبع: {tracking})."
            ), 0.93
        if dialect == DialectCode.MSA_ARABIC:
            return (
                f"حالة طلبك رقم {order_num} حالياً هي: {ar_status} "
                f"(الشحن إلى {city}، رقم التتبع: {tracking})."
            ), 0.93
        return (
            f"Order {order_num} is currently '{status}' "
            f"(destination: {city}, tracking: {tracking})."
        ), 0.93

    @staticmethod
    def _format_return_reply(dialect: DialectCode, data: dict[str, Any]) -> tuple[str, float]:
        if not data.get("found"):
            return (
                "Please share a valid order number so I can verify 14-day return eligibility.",
                0.82,
            )
        order_num = data["order_number"]
        if data.get("eligible"):
            days = data.get("days_since_delivery", 0)
            if dialect == DialectCode.EGYPTIAN_ARABIC:
                return (
                    f"أوردرك رقم {order_num} مؤهل للاسترجاع المجاني لأن عدى {days} أيام "
                    "بس من التوصيل (خلال سياسة الـ 14 يوم)."
                ), 0.92
            return (
                f"Order {order_num} is eligible for a free return "
                f"({days} days since delivery, within our 14-day policy)."
            ), 0.92
        reason = data.get("reason", "policy_restriction")
        return f"Order {order_num} is not automatically eligible for return ({reason}).", 0.86

    @staticmethod
    def _format_intent_reply(dialect: DialectCode, intent: IntentType) -> tuple[str, float]:
        if intent == IntentType.GREETING:
            if dialect == DialectCode.EGYPTIAN_ARABIC:
                return (
                    "أهلاً بيك في عيادة NileSmile للأسنان! أقدر أساعدك تحجز موعد، "
                    "تعرف أسعار الخدمات، أو تتعرف على دكاترتنا. تحب تبدأ بإيه؟"
                ), 0.94
            if dialect == DialectCode.MSA_ARABIC:
                return (
                    "مرحباً بك في عيادة NileSmile للأسنان! "
                    "كيف يمكنني مساعدتك اليوم بشأن الحجوزات أو الخدمات؟"
                ), 0.94
            return (
                "Welcome to NileSmile Dental Clinic! I can help you explore dental services, "
                "check doctor availability, or book an appointment."
            ), 0.94
        if intent == IntentType.SHIPPING_INQUIRY:
            return (
                "Shipping takes 1-2 business days in Cairo & Giza (50 EGP) and "
                "2-4 days nationwide (75 EGP). Orders above 1,500 EGP ship free."
            ), 0.90
        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return (
                "فهمت سؤالك، ممكن توضحلي الخدمة أو الموعد اللي بتدور عليه عشان أساعدك بأدق معلومة؟"
            ), 0.48
        return (
            "Thank you for reaching out. Could you share which service or appointment "
            "detail you need help with?"
        ), 0.48
