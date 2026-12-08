"""Pydantic DTOs for Customer CRM, Follow-ups, Reviews, Workflows, and Clinic Analytics."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import (
    ChannelType,
    CustomerLifecycleStatus,
    DialectCode,
    FollowUpStatus,
    FollowUpType,
    NotificationSeverity,
    WorkflowExecutionStatus,
)
from app.schemas.clinic import AppointmentDTO
from app.schemas.conversation import ConversationSummaryDTO


class CustomerCreateRequest(BaseModel):
    """Create a patient/customer record in the CRM."""

    tenant_slug: str = Field(default="nile-dental", min_length=2, max_length=64)
    display_name: str = Field(min_length=2, max_length=128)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=160)
    channel: ChannelType = ChannelType.WHATSAPP
    external_user_id: str | None = Field(default=None, max_length=128)
    preferred_dialect: DialectCode = DialectCode.EGYPTIAN_ARABIC
    lifecycle_status: CustomerLifecycleStatus = CustomerLifecycleStatus.LEAD
    preferences_json: dict[str, Any] = Field(default_factory=dict)


class CustomerUpdateRequest(BaseModel):
    """Update CRM attributes and segmentation on a customer."""

    display_name: str | None = Field(default=None, min_length=2, max_length=128)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=160)
    preferred_dialect: DialectCode | None = None
    lifecycle_status: CustomerLifecycleStatus | None = None
    preferences_json: dict[str, Any] | None = None
    opt_out_followups: bool | None = None


class CustomerNoteCreateRequest(BaseModel):
    """Attach a structured note to a customer profile."""

    author_name: str = Field(default="Clinic Staff", max_length=128)
    category: str = Field(default="general", max_length=48)
    content: str = Field(min_length=2, max_length=2000)


class CustomerNoteDTO(BaseModel):
    """Serialized CRM note."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    customer_id: UUID
    author_name: str
    category: str
    content: str
    created_at: datetime


class FollowUpCreateRequest(BaseModel):
    """Schedule a follow-up, reminder, or post-visit feedback message."""

    tenant_slug: str = Field(default="nile-dental", min_length=2, max_length=64)
    customer_id: UUID
    appointment_id: UUID | None = None
    followup_type: FollowUpType = FollowUpType.LEAD_FOLLOWUP
    channel: ChannelType = ChannelType.WHATSAPP
    scheduled_at: datetime
    message_content: str = Field(min_length=3, max_length=2000)


class FollowUpStatusUpdateRequest(BaseModel):
    """Update status or error details on a follow-up item."""

    status: FollowUpStatus
    last_error: str | None = None


class FollowUpDTO(BaseModel):
    """Serialized follow-up item enriched with customer name."""

    id: UUID
    customer_id: UUID
    customer_name: str
    appointment_id: UUID | None = None
    followup_type: FollowUpType
    channel: str
    status: FollowUpStatus
    scheduled_at: datetime
    completed_at: datetime | None = None
    message_content: str
    attempts: int
    last_error: str | None = None
    created_at: datetime


class ReviewCreateRequest(BaseModel):
    """Record a post-visit patient satisfaction rating."""

    tenant_slug: str = Field(default="nile-dental", min_length=2, max_length=64)
    customer_id: UUID
    appointment_id: UUID | None = None
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1500)


class ReviewDTO(BaseModel):
    """Serialized customer satisfaction review."""

    id: UUID
    customer_id: UUID
    customer_name: str
    appointment_id: UUID | None = None
    rating: int
    comment: str | None = None
    google_review_sent: bool
    staff_notified: bool
    created_at: datetime


class CustomerSummaryDTO(BaseModel):
    """Customer row displayed in CRM directory."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    channel: str
    external_user_id: str
    display_name: str | None = None
    phone: str | None = None
    email: str | None = None
    preferred_dialect: str
    lifecycle_status: str
    opt_out_followups: bool
    preferences_json: dict[str, Any] = Field(default_factory=dict)
    last_contacted_at: datetime | None = None
    created_at: datetime
    appointment_count: int = 0


class CustomerDetailDTO(CustomerSummaryDTO):
    """Full 360-degree customer profile with appointments, conversations, notes, and followups."""

    appointments: list[AppointmentDTO] = Field(default_factory=list)
    conversations: list[ConversationSummaryDTO] = Field(default_factory=list)
    notes: list[CustomerNoteDTO] = Field(default_factory=list)
    followups: list[FollowUpDTO] = Field(default_factory=list)
    reviews: list[ReviewDTO] = Field(default_factory=list)


class NotificationDTO(BaseModel):
    """Business owner notification entry."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    category: str
    title: str
    message: str
    severity: NotificationSeverity
    is_read: bool
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class WorkflowExecutionDTO(BaseModel):
    """Serialized n8n workflow execution entry."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workflow_id: UUID
    workflow_name: str = ""
    status: WorkflowExecutionStatus
    trigger_source: str
    duration_ms: float
    error_message: str | None = None
    payload_json: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime
    finished_at: datetime | None = None


class WorkflowRegistryDTO(BaseModel):
    """Serialized n8n workflow metadata with latest execution snapshot."""

    id: UUID
    workflow_key: str
    name: str
    category: str
    description: str
    n8n_workflow_id: str | None = None
    webhook_path: str | None = None
    json_filename: str | None = None
    is_active: bool
    config_json: dict[str, Any] = Field(default_factory=dict)
    n8n_editor_url: str
    total_executions: int = 0
    failed_executions: int = 0
    last_execution: WorkflowExecutionDTO | None = None


class WorkflowExecutionCreateRequest(BaseModel):
    """Record or simulate an n8n workflow execution."""

    status: WorkflowExecutionStatus = WorkflowExecutionStatus.SUCCESS
    trigger_source: str = Field(default="manual", max_length=48)
    duration_ms: float = Field(default=120.0, ge=0.0)
    error_message: str | None = None
    payload_json: dict[str, Any] = Field(default_factory=dict)


class IntegrationConfigDTO(BaseModel):
    """Safe non-secret view of a channel or external integration."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider: str
    display_name: str
    category: str
    is_enabled: bool
    status: str
    config_json: dict[str, Any] = Field(default_factory=dict)


class IntegrationUpdateRequest(BaseModel):
    """Update integration enabled state and non-secret settings."""

    is_enabled: bool | None = None
    status: str | None = Field(default=None, max_length=32)
    config_json: dict[str, Any] | None = None


class TimeSeriesPointDTO(BaseModel):
    """Daily time-series metric bucket for dashboard charts."""

    date: str
    conversations: int
    appointments: int
    revenue_egp: float


class ServiceMetricDTO(BaseModel):
    """Service popularity and revenue summary."""

    service_name: str
    bookings: int
    revenue_egp: float


class FunnelStageDTO(BaseModel):
    """Lead-to-completed-visit conversion funnel step."""

    stage: str
    count: int


class ClinicAnalyticsDTO(BaseModel):
    """Comprehensive Clinic Manager Overview & Analytics response."""

    tenant_slug: str
    total_customers: int
    total_appointments: int
    today_appointments: int
    pending_appointments: int
    confirmed_appointments: int
    completed_appointments: int
    cancelled_appointments: int
    total_conversations: int
    ai_resolution_rate: float
    human_escalation_rate: float
    lead_conversion_rate: float
    total_revenue_egp: float
    avg_rating: float
    total_reviews: int
    open_escalations: int
    scheduled_followups: int
    failed_followups: int
    avg_latency_ms: float
    total_tokens: int
    total_cost_usd: float
    channel_breakdown: dict[str, int]
    dialect_breakdown: dict[str, int]
    intent_breakdown: dict[str, int]
    daily_series: list[TimeSeriesPointDTO]
    popular_services: list[ServiceMetricDTO]
    conversion_funnel: list[FunnelStageDTO]
