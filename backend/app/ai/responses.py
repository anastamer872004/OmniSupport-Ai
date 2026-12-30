"""Localized safety refusal and human/clinical handoff response templates."""

from app.core.constants import DialectCode


class LocalizedSafetyMessages:
    """Renders dialect-matched guardrail refusals and escalation acknowledgements."""

    @staticmethod
    def refusal(dialect: DialectCode) -> str:
        """Return safe prompt-injection refusal message in customer dialect."""
        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return (
                "آسف، مقدرش أنفذ الطلب ده. "
                "أقدر أساعدك في المواعيد، الخدمات، والاستفسارات المعتمدة فقط."
            )
        if dialect == DialectCode.MSA_ARABIC:
            return (
                "عذراً، لا يمكنني تنفيذ هذا الطلب. "
                "يمكنني مساعدتك فقط في المواعيد والخدمات والاستفسارات."
            )
        return (
            "I cannot process that request. "
            "I can only assist with verified appointments, services, and support inquiries."
        )

    @staticmethod
    def clinical_handoff(dialect: DialectCode) -> str:
        """Return safe clinical escalation message without diagnosing or prescribing."""
        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return (
                "سلامتك! حرصاً على سلامتك الطبية، مقدرش أقدم تشخيص أو أوصف أدوية. "
                "حولت رسالتك فوراً للطبيب المختص وفريق الاستقبال للتواصل معاك وترتيب كشف طارئ."
            )
        if dialect == DialectCode.MSA_ARABIC:
            return (
                "حرصاً على سلامتك الطبية، لا أقدم تشخيصاً طبياً أو وصفات دوائية. "
                "تم تحويل حالتك فوراً إلى الطبيب المختص للتواصل معك."
            )
        return (
            "For your safety, I cannot provide medical diagnoses or prescribe medication. "
            "I have escalated your message immediately to our qualified dentist and clinic team."
        )

    @staticmethod
    def human_handoff(dialect: DialectCode) -> str:
        """Return human specialist escalation acknowledgement."""
        if dialect == DialectCode.EGYPTIAN_ARABIC:
            return (
                "حاضر، حولت محادثتك فوراً لموظف من فريق الاستقبال "
                "ومعاه كل التفاصيل عشان يتابع معاك حالاً."
            )
        if dialect == DialectCode.MSA_ARABIC:
            return "تم تحويل محادثتك فوراً إلى أحد ممثلي الفريق مع كامل التفاصيل لمتابعة طلبك."
        return (
            "I have escalated your conversation to a human team specialist "
            "with full context. Someone will assist you shortly."
        )
