"""Pydantic DTOs for clinic profiles, services, staff, availability, and appointments."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import AppointmentStatus, BusinessType, ChannelType


class BusinessProfileDTO(BaseModel):
    """Configurable business profile and AI agent settings."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    business_type: BusinessType
    display_name: str
    tagline: str | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    timezone: str
    currency: str
    google_review_url: str | None = None
    working_hours_json: dict[str, Any] = Field(default_factory=dict)
    booking_rules_json: dict[str, Any] = Field(default_factory=dict)
    ai_config_json: dict[str, Any] = Field(default_factory=dict)
    notification_settings_json: dict[str, Any] = Field(default_factory=dict)


class BusinessProfileUpdateRequest(BaseModel):
    """Partial update payload for clinic profile, hours, and notification rules."""

    display_name: str | None = Field(default=None, min_length=2, max_length=160)
    tagline: str | None = Field(default=None, max_length=240)
    phone: str | None = Field(default=None, max_length=48)
    email: str | None = Field(default=None, max_length=160)
    address: str | None = None
    timezone: str | None = Field(default=None, max_length=64)
    google_review_url: str | None = Field(default=None, max_length=300)
    working_hours_json: dict[str, Any] | None = None
    booking_rules_json: dict[str, Any] | None = None
    notification_settings_json: dict[str, Any] | None = None


class AgentConfigUpdateRequest(BaseModel):
    """Configuration update for the clinic AI employee."""

    agent_name: str | None = Field(default=None, min_length=2, max_length=80)
    personality: str | None = Field(default=None, max_length=120)
    system_instructions: str | None = Field(default=None, max_length=4000)
    supported_languages: list[str] | None = None
    business_context: str | None = Field(default=None, max_length=2000)
    enabled_tools: list[str] | None = None
    escalation_confidence_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    auto_escalate_clinical: bool | None = None
    llm_model_preference: str | None = Field(default=None, max_length=64)


class ServiceCreateRequest(BaseModel):
    """Create a new bookable service."""

    code: str = Field(min_length=2, max_length=48)
    name: str = Field(min_length=2, max_length=160)
    name_ar: str | None = Field(default=None, max_length=160)
    category: str = Field(default="general", max_length=64)
    description: str = Field(default="", max_length=1500)
    duration_minutes: int = Field(default=30, ge=10, le=240)
    price_egp: float = Field(ge=0.0)
    is_active: bool = True


class ServiceUpdateRequest(BaseModel):
    """Update a service's pricing, duration, description, or active status."""

    name: str | None = Field(default=None, min_length=2, max_length=160)
    name_ar: str | None = None
    category: str | None = None
    description: str | None = None
    duration_minutes: int | None = Field(default=None, ge=10, le=240)
    price_egp: float | None = Field(default=None, ge=0.0)
    is_active: bool | None = None


class ServiceDTO(BaseModel):
    """Serialized clinic service."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    name_ar: str | None = None
    category: str
    description: str
    duration_minutes: int
    price_egp: float
    currency: str
    is_active: bool


class StaffAvailabilitySlotInput(BaseModel):
    """Single weekday availability window for a doctor/staff member."""

    day_of_week: int = Field(ge=0, le=6)
    start_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    end_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    slot_duration_minutes: int = Field(default=30, ge=15, le=120)
    is_active: bool = True


class StaffAvailabilityDTO(BaseModel):
    """Serialized staff weekly availability rule."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    staff_id: UUID
    day_of_week: int
    start_time: str
    end_time: str
    slot_duration_minutes: int
    is_active: bool


class StaffCreateRequest(BaseModel):
    """Create a doctor or clinic staff member."""

    code: str = Field(min_length=2, max_length=48)
    name: str = Field(min_length=2, max_length=140)
    name_ar: str | None = Field(default=None, max_length=140)
    role_title: str = Field(default="Dentist", max_length=96)
    specialty: str = Field(default="General Dentistry", max_length=128)
    phone: str | None = None
    email: str | None = None
    bio: str | None = None
    is_active: bool = True


class StaffUpdateRequest(BaseModel):
    """Update doctor/staff profile details."""

    name: str | None = None
    name_ar: str | None = None
    role_title: str | None = None
    specialty: str | None = None
    phone: str | None = None
    email: str | None = None
    bio: str | None = None
    is_active: bool | None = None


class StaffDTO(BaseModel):
    """Serialized staff member with optional weekly availability."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    name_ar: str | None = None
    role_title: str
    specialty: str
    phone: str | None = None
    email: str | None = None
    bio: str | None = None
    is_active: bool
    availability: list[StaffAvailabilityDTO] = Field(default_factory=list)


class AvailableSlotDTO(BaseModel):
    """Single bookable time slot returned by real-time availability checks."""

    staff_id: UUID
    staff_name: str
    service_id: UUID
    service_name: str
    start_time_utc: datetime
    end_time_utc: datetime
    local_date: str
    local_start_time: str
    local_end_time: str
    timezone: str


class AppointmentCreateRequest(BaseModel):
    """Validated request to create a real appointment in PostgreSQL."""

    tenant_slug: str = Field(default="nile-dental", min_length=2, max_length=64)
    customer_id: UUID
    staff_id: UUID
    service_id: UUID
    start_time: datetime
    source_channel: ChannelType = ChannelType.WEB_CHAT
    conversation_id: UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, max_length=128)


class AppointmentRescheduleRequest(BaseModel):
    """Reschedule an appointment to a new time with mandatory reason."""

    new_start_time: datetime
    new_staff_id: UUID | None = None
    reason: str = Field(min_length=3, max_length=256)


class AppointmentCancelRequest(BaseModel):
    """Cancel an appointment with mandatory reason."""

    reason: str = Field(min_length=3, max_length=256)


class AppointmentStatusUpdateRequest(BaseModel):
    """Update appointment lifecycle status."""

    status: AppointmentStatus
    notes: str | None = None


class AppointmentDTO(BaseModel):
    """Enriched appointment DTO for calendar and management views."""

    id: UUID
    booking_code: str
    customer_id: UUID
    customer_name: str
    customer_phone: str | None = None
    staff_id: UUID
    staff_name: str
    service_id: UUID
    service_name: str
    duration_minutes: int
    start_time: datetime
    end_time: datetime
    status: AppointmentStatus
    price_egp: float
    source_channel: str
    notes: str | None = None
    cancellation_reason: str | None = None
    reschedule_reason: str | None = None
    reminder_sent: bool
    feedback_requested: bool
    created_at: datetime
