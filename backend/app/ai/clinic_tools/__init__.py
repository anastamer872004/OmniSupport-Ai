"""Factory and catalog for all 16 Clinic Manager AI tools plus e-commerce tools."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.clinic_tools.appointment_tools import (
    CancelAppointmentTool,
    CheckAvailabilityTool,
    CreateAppointmentTool,
    GetAppointmentsTool,
    RescheduleAppointmentTool,
)
from app.ai.clinic_tools.business_tools import (
    GetBusinessInfoTool,
    GetServicesTool,
    GetStaffTool,
    SearchKnowledgeBaseTool,
)
from app.ai.clinic_tools.crm_tools import (
    CreateFollowUpTool,
    EscalateToHumanTool,
    GetCustomerProfileTool,
    NotifyBusinessOwnerTool,
    SaveCustomerNoteTool,
    SendReviewRequestTool,
    UpdateCustomerProfileTool,
)
from app.ai.protocols import SupportTool
from app.ai.tools import OrderLookupTool, ReturnEligibilityTool, SupportToolRegistry
from app.rag.retriever import HybridRAGRetriever
from app.repositories.order_repository import OrderRepository

TOOL_CATALOG_METADATA: list[dict[str, str]] = [
    {
        "name": "get_business_info",
        "category": "business",
        "description": "Retrieve clinic profile, address, working hours, and booking rules.",
    },
    {
        "name": "get_services",
        "category": "business",
        "description": "List active treatments, durations, and transparent EGP pricing.",
    },
    {
        "name": "get_staff",
        "category": "business",
        "description": "List active doctors/specialists and their weekly availability.",
    },
    {
        "name": "check_availability",
        "category": "appointments",
        "description": "Check real-time open slots for a date, doctor, and service.",
    },
    {
        "name": "create_appointment",
        "category": "appointments",
        "description": "Create a verified appointment in PostgreSQL with double-booking guard.",
    },
    {
        "name": "get_appointments",
        "category": "appointments",
        "description": "Fetch a patient's upcoming or past bookings by profile or code.",
    },
    {
        "name": "reschedule_appointment",
        "category": "appointments",
        "description": "Reschedule an appointment safely with conflict checks and reason.",
    },
    {
        "name": "cancel_appointment",
        "category": "appointments",
        "description": "Cancel an appointment and persist the cancellation reason.",
    },
    {
        "name": "get_customer_profile",
        "category": "crm",
        "description": "Load persistent patient CRM profile, preferences, notes, and history.",
    },
    {
        "name": "update_customer_profile",
        "category": "crm",
        "description": "Update patient name, phone, email, preferences, or segment.",
    },
    {
        "name": "search_knowledge_base",
        "category": "knowledge",
        "description": "Run Hybrid RAG search (Vector + BM25 + RRF + Rerank) with citations.",
    },
    {
        "name": "save_customer_note",
        "category": "crm",
        "description": "Save a structured CRM memory note for future conversations.",
    },
    {
        "name": "create_followup",
        "category": "followups",
        "description": "Schedule an automated reminder or lead follow-up respecting opt-out.",
    },
    {
        "name": "send_review_request",
        "category": "reviews",
        "description": "Queue a post-visit satisfaction and Google Review request.",
    },
    {
        "name": "escalate_to_human",
        "category": "escalation",
        "description": "Escalate clinical or complex cases to human staff with full context.",
    },
    {
        "name": "notify_business_owner",
        "category": "notifications",
        "description": "Send a structured alert to the clinic owner dashboard.",
    },
]


class ClinicToolRegistryFactory:
    """Assembles the full 16-tool Clinic Manager registry (+ optional e-commerce tools)."""

    @staticmethod
    def build(
        session: AsyncSession,
        rag_retriever: HybridRAGRetriever | None = None,
        enabled_tools: set[str] | None = None,
    ) -> SupportToolRegistry:
        """Instantiate all 16 business tools plus legacy e-commerce tools filtered by config."""
        order_repo = OrderRepository(session)
        all_tools: list[SupportTool] = [
            GetBusinessInfoTool(session),
            GetServicesTool(session),
            GetStaffTool(session),
            CheckAvailabilityTool(session),
            CreateAppointmentTool(session),
            GetAppointmentsTool(session),
            RescheduleAppointmentTool(session),
            CancelAppointmentTool(session),
            GetCustomerProfileTool(session),
            UpdateCustomerProfileTool(session),
            SearchKnowledgeBaseTool(session, rag_retriever),
            SaveCustomerNoteTool(session),
            CreateFollowUpTool(session),
            SendReviewRequestTool(session),
            EscalateToHumanTool(session),
            NotifyBusinessOwnerTool(session),
            OrderLookupTool(order_repo),
            ReturnEligibilityTool(order_repo),
        ]
        if enabled_tools is not None:
            always_allow = {"lookup_order_status", "check_return_eligibility"}
            all_tools = [t for t in all_tools if t.name in enabled_tools or t.name in always_allow]
        return SupportToolRegistry(all_tools)
