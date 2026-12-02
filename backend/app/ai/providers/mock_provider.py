"""Deterministic multilingual mock LLM provider for zero-credential demos and tests."""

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
    """Produces grounded responses in ar-EG, ar-MSA, and English without external keys."""

    MODEL_NAME = "mock-multilingual-v1"

    @property
    def provider_name(self) -> str:
        """Return canonical mock provider identifier."""
        return "mock"

    async def generate(self, request: LLMRequest) -> LLMResponse:
        """Synthesize a deterministic reply grounded in intent and tool outputs."""
        reply, confidence = self._render_reply(request)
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
        """Dispatch response formatting by tool outputs, RAG evidence, and intent."""
        tool_map = {
            record.tool_name: record.output for record in request.tool_results if record.success
        }
        if "check_return_eligibility" in tool_map:
            return self._format_return_reply(request.dialect, tool_map["check_return_eligibility"])
        if "lookup_order_status" in tool_map:
            return self._format_order_reply(request.dialect, tool_map["lookup_order_status"])
        if request.retrieved_chunks:
            return self._format_rag_reply(request.dialect, request.retrieved_chunks[0])
        return self._format_intent_reply(request.dialect, request.intent)

    @staticmethod
    def _format_rag_reply(dialect: DialectCode, chunk: Any) -> tuple[str, float]:
        """Format a strictly grounded reply with inline [source:<slug>] citation."""
        paragraphs = [p.strip() for p in str(chunk.content).split("\n\n") if p.strip()]
        ar_excerpt = paragraphs[-1] if len(paragraphs) > 1 else paragraphs[0]
        en_excerpt = paragraphs[0]
        cite = f"[source:{chunk.document_slug}]"
        calibrated_conf = round(min(0.95, max(0.74, float(chunk.rerank_score) + 0.35)), 2)

        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return f"بحسب سياسة NileMart: {ar_excerpt} {cite}", calibrated_conf
        if dialect == DialectCode.MSA_ARABIC:
            return f"وفقاً لسياسة NileMart: {ar_excerpt} {cite}", calibrated_conf
        return f"According to NileMart policy: {en_excerpt} {cite}", calibrated_conf

    @staticmethod
    def _format_order_reply(dialect: DialectCode, data: dict[str, Any]) -> tuple[str, float]:
        """Format live order tracking output in the customer's detected dialect."""
        if not data.get("found"):
            order_num = data.get("order_number", "")
            if dialect == DialectCode.EGYPTIAN_ARABIC:
                return (
                    f"ملقيتش اوردر برقم {order_num} عندنا. "
                    "ممكن تتأكد من الرقم وتبعتهولي تاني؟",
                    0.84,
                )
            if dialect == DialectCode.MSA_ARABIC:
                return (
                    f"لم نتمكن من العثور على الطلب رقم {order_num}. "
                    "يرجى التحقق من رقم الطلب.",
                    0.84,
                )
            return (
                f"I could not find order {order_num}. "
                "Could you double-check the order number?",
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
                f"(التوصيل لـ {city}، رقم التتبع: {tracking}). "
                "تحب أساعدك في أي حاجة تانية بخصوص الأوردر؟",
                0.93,
            )
        if dialect == DialectCode.MSA_ARABIC:
            return (
                f"حالة طلبك رقم {order_num} حالياً هي: {ar_status} "
                f"(الشحن إلى {city}، رقم التتبع: {tracking}). "
                "هل تود مساعدة إضافية بخصوص الطلب؟",
                0.93,
            )
        return (
            f"Order {order_num} is currently '{status}' "
            f"(destination: {city}, tracking: {tracking}). "
            "Can I help you with anything else regarding this order?",
            0.93,
        )

    @staticmethod
    def _format_return_reply(dialect: DialectCode, data: dict[str, Any]) -> tuple[str, float]:
        """Format 14-day return eligibility result in the customer's dialect."""
        if not data.get("found"):
            if dialect == DialectCode.EGYPTIAN_ARABIC:
                return "ابعتلي رقم الأوردر الصحيح عشان أراجعلك إمكانية الاسترجاع خلال 14 يوم.", 0.82
            if dialect == DialectCode.MSA_ARABIC:
                return "يرجى تزويدنا برقم الطلب الصحيح للتحقق من أهلية الإرجاع خلال 14 يوماً.", 0.82
            return (
                "Please share a valid order number so I can verify "
                "14-day return eligibility.",
                0.82,
            )

        order_num = data["order_number"]
        if data.get("eligible"):
            days = data.get("days_since_delivery", 0)
            if dialect == DialectCode.EGYPTIAN_ARABIC:
                return (
                    f"أوردرك رقم {order_num} مؤهل للاسترجاع المجاني "
                    f"لأن عدى {days} أيام بس من التوصيل (خلال سياسة الـ 14 يوم). "
                    "تحب أفتحلك طلب استرجاع دلوقتي؟",
                    0.92,
                )
            if dialect == DialectCode.MSA_ARABIC:
                return (
                    f"الطلب رقم {order_num} مؤهل للإرجاع المجاني حيث مضى {days} أيام "
                    "فقط على التسليم (ضمن مهلة 14 يوماً). هل ترغب في بدء طلب الإرجاع؟",
                    0.92,
                )
            return (
                f"Order {order_num} is eligible for a free return ({days} days since "
                "delivery, within our 14-day policy). Would you like me to initiate pickup?",
                0.92,
            )

        reason = data.get("reason", "policy_restriction")
        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return (
                f"للأسف أوردر {order_num} مش مؤهل للاسترجاع التلقائي حالياً ({reason}). "
                "أقدر أحولك لفريق خدمة العملاء لو عندك حالة خاصة.",
                0.86,
            )
        if dialect == DialectCode.MSA_ARABIC:
            return (
                f"عذراً، الطلب رقم {order_num} غير مؤهل للإرجاع التلقائي حالياً ({reason}). "
                "يمكنني تحويلك إلى ممثل خدمة العملاء لمراجعة الحالة.",
                0.86,
            )
        return (
            f"Order {order_num} is not automatically eligible for return ({reason}). "
            "I can connect you with a support specialist for an exception review.",
            0.86,
        )

    @staticmethod
    def _format_intent_reply(dialect: DialectCode, intent: IntentType) -> tuple[str, float]:
        """Provide grounded policy answers for common e-commerce intents."""
        if intent == IntentType.GREETING:
            if dialect == DialectCode.EGYPTIAN_ARABIC:
                return (
                    "أهلاً بيك في NileMart! أقدر أساعدك في متابعة أوردرك، "
                    "الشحن، أو الاسترجاع. تحب تبدأ بإيه؟",
                    0.94,
                )
            if dialect == DialectCode.MSA_ARABIC:
                return (
                    "مرحباً بك في NileMart! كيف يمكنني مساعدتك اليوم "
                    "بشأن طلباتك أو الشحن أو الإرجاع؟",
                    0.94,
                )
            return (
                "Welcome to NileMart Support! I can help track your order, "
                "check shipping, or verify return eligibility.",
                0.94,
            )

        if intent == IntentType.SHIPPING_INQUIRY:
            if dialect == DialectCode.EGYPTIAN_ARABIC:
                return (
                    "الشحن داخل القاهرة والجيزة بياخد 1-2 يوم عمل (50 جنيه)، "
                    "وللمحافظات 2-4 أيام عمل (75 جنيه)، ومجاني فوق 1500 جنيه.",
                    0.90,
                )
            if dialect == DialectCode.MSA_ARABIC:
                return (
                    "تستغرق مدة الشحن 1-2 يوم عمل داخل القاهرة والجيزة (50 جنيهاً) "
                    "و2-4 أيام لباقي المحافظات (75 جنيهاً)، ومجاني فوق 1500 جنيه.",
                    0.90,
                )
            return (
                "Shipping takes 1-2 business days in Cairo & Giza (50 EGP) and "
                "2-4 days nationwide (75 EGP). Orders above 1,500 EGP ship free.",
                0.90,
            )

        if intent in {IntentType.ORDER_STATUS, IntentType.RETURN_REFUND}:
            if dialect == DialectCode.EGYPTIAN_ARABIC:
                return "ممكن تبعتلي رقم الأوردر (زي NM-1001) عشان أراجعهولك حالاً؟", 0.85
            if dialect == DialectCode.MSA_ARABIC:
                return "يرجى إرسال رقم الطلب (مثل NM-1001) للتحقق منه فوراً.", 0.85
            return (
                "Could you share your order number (for example, NM-1001) "
                "so I can check it right away?",
                0.85,
            )

        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return (
                "فهمت سؤالك، بس عشان أديك أدق معلومة ممكن توضحلي "
                "رقم الأوردر أو تفاصيل أكتر؟",
                0.48,
            )
        if dialect == DialectCode.MSA_ARABIC:
            return (
                "شكراً لتواصلك معنا. لتقديم أدق مساعدة، "
                "يرجى توضيح رقم الطلب أو مزيد من التفاصيل.",
                0.48,
            )
        return (
            "Thank you for reaching out. Could you share your order number "
            "or more details so I can assist accurately?",
            0.48,
        )
