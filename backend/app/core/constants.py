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
    """Customer support & clinic booking intent taxonomy for routing and tool selection."""

    # Clinic & Appointment Booking Intents
    BOOK_APPOINTMENT = "book_appointment"
    CHECK_AVAILABILITY = "check_availability"
    RESCHEDULE_APPOINTMENT = "reschedule_appointment"
    CANCEL_APPOINTMENT = "cancel_appointment"
    SERVICE_INQUIRY = "service_inquiry"
    STAFF_INQUIRY = "staff_inquiry"
    PRICE_OBJECTION = "price_objection"
    CLINIC_INFO = "clinic_info"
    MEDICAL_CLINICAL = "medical_clinical"
    FEEDBACK_REVIEW = "feedback_review"

    # Legacy E-Commerce & General Intents (multi-template support)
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


class BusinessType(StrEnum):
    """Supported multi-tenant business vertical templates."""

    DENTAL_CLINIC = "dental_clinic"
    MEDICAL_CLINIC = "medical_clinic"
    BEAUTY_CENTER = "beauty_center"
    GYM = "gym"
    RESTAURANT = "restaurant"
    ECOMMERCE = "ecommerce"
    SERVICE_BUSINESS = "service_business"


class UserRole(StrEnum):
    """Role-based access control levels inside a tenant."""

    OWNER = "owner"
    ADMIN = "admin"
    DOCTOR = "doctor"
    RECEPTIONIST = "receptionist"
    VIEWER = "viewer"


class AppointmentStatus(StrEnum):
    """Appointment lifecycle states."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    NO_SHOW = "no_show"


class CustomerLifecycleStatus(StrEnum):
    """CRM customer funnel segmentation states."""

    LEAD = "lead"
    PROSPECT = "prospect"
    PATIENT = "patient"
    VIP = "vip"
    INACTIVE = "inactive"


class FollowUpType(StrEnum):
    """Automated follow-up campaign categories."""

    APPOINTMENT_REMINDER = "appointment_reminder"
    LEAD_FOLLOWUP = "lead_followup"
    POST_VISIT_FEEDBACK = "post_visit_feedback"
    REVIEW_REQUEST = "review_request"


class FollowUpStatus(StrEnum):
    """Execution status of a scheduled follow-up task."""

    SCHEDULED = "scheduled"
    SENT = "sent"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class WorkflowExecutionStatus(StrEnum):
    """Execution outcome recorded for n8n workflow runs."""

    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"


class NotificationSeverity(StrEnum):
    """Alert severity for business owner notifications."""

    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


ACTIVE_APPOINTMENT_STATUSES: frozenset[str] = frozenset(
    {AppointmentStatus.PENDING.value, AppointmentStatus.CONFIRMED.value}
)

CLINIC_AGENT_TOOL_NAMES: tuple[str, ...] = (
    "get_business_info",
    "get_services",
    "get_staff",
    "check_availability",
    "create_appointment",
    "get_appointments",
    "reschedule_appointment",
    "cancel_appointment",
    "get_customer_profile",
    "update_customer_profile",
    "search_knowledge_base",
    "save_customer_note",
    "create_followup",
    "send_review_request",
    "escalate_to_human",
    "notify_business_owner",
)
