"""Domain enums and named constants for OmniSupport AI."""

from enum import StrEnum

# Defaults & Limits
DEFAULT_PAGE_LIMIT = 50
MAX_PAGE_LIMIT = 100
MAX_MESSAGE_LENGTH = 4000
MAX_HISTORY_MESSAGES = 12
MEMORY_CHAR_BUDGET = 6000
RETURN_WINDOW_DAYS = 14

# Pricing estimates (USD per 1M tokens) for FinOps telemetry
MODEL_PRICING_PER_MILLION: dict[str, tuple[float, float]] = {
    "gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini-3.5-flash": (0.15, 0.60),
    "gemini-3.1-flash-lite": (0.075, 0.30),
    "gemini-3.8-flash": (0.15, 0.60),
    "mock-multilingual-v1": (0.0, 0.0),
}

CORRELATION_ID_HEADER = "X-Correlation-ID"


class ChannelType(StrEnum):
    """Supported inbound and outbound messaging channels."""

    WEB_CHAT = "web_chat"
    WHATSAPP = "whatsapp"
    MESSENGER = "messenger"
    TELEGRAM = "telegram"
    API = "api"


class DialectCode(StrEnum):
    """Supported language and Arabic dialect codes."""

    EGYPTIAN_ARABIC = "ar-EG"
    MSA_ARABIC = "ar-MSA"
    ENGLISH = "en"


class IntentType(StrEnum):
    """Customer support intent taxonomy for routing and tool selection."""

    ORDER_STATUS = "order_status"
    RETURN_REFUND = "return_refund"
    SHIPPING_INQUIRY = "shipping_inquiry"
    PAYMENT_ISSUE = "payment_issue"
    HUMAN_ESCALATION = "human_escalation"
    COMPLAINT = "complaint"
    GREETING = "greeting"
    GENERAL_FAQ = "general_faq"
    OUT_OF_SCOPE = "out_of_scope"


class UrgencyLevel(StrEnum):
    """Conversation urgency classification."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class MessageRole(StrEnum):
    """Role of a message participant inside a conversation."""

    CUSTOMER = "customer"
    ASSISTANT = "assistant"
    HUMAN_AGENT = "human_agent"
    SYSTEM = "system"


class ConversationStatus(StrEnum):
    """Lifecycle status of a support conversation."""

    OPEN = "open"
    ESCALATED = "escalated"
    RESOLVED = "resolved"


class EscalationStatus(StrEnum):
    """Lifecycle status of a human handoff ticket."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"


class OrderStatus(StrEnum):
    """E-commerce order fulfillment status."""

    PROCESSING = "processing"
    SHIPPED = "shipped"
    OUT_FOR_DELIVERY = "out_for_delivery"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"
    RETURNED = "returned"
