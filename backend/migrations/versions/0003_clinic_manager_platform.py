"""Add Clinic Manager multi-tenant tables, auth/RBAC, appointments, CRM, and n8n registry.

Revision ID: 0003_clinic_manager_platform
Revises: 0002_rag_knowledge_base
Create Date: 2026-12-07 20:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_clinic_manager_platform"
down_revision: str | None = "0002_rag_knowledge_base"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _tenant_fk() -> sa.Column[sa.UUID]:
    return sa.Column(
        "tenant_id",
        sa.Uuid(as_uuid=True),
        sa.ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )


def upgrade() -> None:
    """Create Clinic Manager multi-tenant schema with double-booking guard."""
    op.add_column(
        "tenants",
        sa.Column(
            "business_type", sa.String(length=32), nullable=False, server_default="dental_clinic"
        ),
    )
    op.add_column("customers", sa.Column("phone", sa.String(length=32), nullable=True))
    op.add_column("customers", sa.Column("email", sa.String(length=160), nullable=True))
    op.add_column(
        "customers",
        sa.Column("lifecycle_status", sa.String(length=24), nullable=False, server_default="lead"),
    )
    op.add_column(
        "customers",
        sa.Column("preferences_json", sa.JSON(), nullable=False, server_default="{}"),
    )
    op.add_column(
        "customers",
        sa.Column("opt_out_followups", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "customers",
        sa.Column("last_contacted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_customers_phone", "customers", ["phone"])
    op.create_index("ix_customers_email", "customers", ["email"])
    op.create_index("ix_customers_lifecycle_status", "customers", ["lifecycle_status"])

    _create_auth_tables()
    _create_business_tables()
    _create_appointment_and_crm_tables()
    _create_automation_tables()


def _create_auth_tables() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        _tenant_fk(),
        sa.Column("email", sa.String(length=160), nullable=False),
        sa.Column("full_name", sa.String(length=128), nullable=False),
        sa.Column("password_hash", sa.String(length=256), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "email", name="uq_users_tenant_email"),
    )
    op.create_index("ix_users_tenant_id", "users", ["tenant_id"])
    op.create_index("ix_users_email", "users", ["email"])

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        _tenant_fk(),
        sa.Column(
            "actor_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("actor_email", sa.String(length=160), nullable=False),
        sa.Column("action", sa.String(length=96), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=64), nullable=True),
        sa.Column("details_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_logs_tenant_id", "audit_logs", ["tenant_id"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])


def _create_business_tables() -> None:
    op.create_table(
        "business_profiles",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        _tenant_fk(),
        sa.Column("business_type", sa.String(length=32), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("tagline", sa.String(length=240), nullable=True),
        sa.Column("phone", sa.String(length=48), nullable=True),
        sa.Column("email", sa.String(length=160), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("google_review_url", sa.String(length=300), nullable=True),
        sa.Column("working_hours_json", sa.JSON(), nullable=False),
        sa.Column("booking_rules_json", sa.JSON(), nullable=False),
        sa.Column("ai_config_json", sa.JSON(), nullable=False),
        sa.Column("notification_settings_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", name="uq_business_profile_tenant"),
    )

    op.create_table(
        "services",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        _tenant_fk(),
        sa.Column("code", sa.String(length=48), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("name_ar", sa.String(length=160), nullable=True),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("price_egp", sa.Float(), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name="uq_service_tenant_code"),
    )
    op.create_index("ix_services_tenant_id", "services", ["tenant_id"])

    op.create_table(
        "staff",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        _tenant_fk(),
        sa.Column("code", sa.String(length=48), nullable=False),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("name_ar", sa.String(length=140), nullable=True),
        sa.Column("role_title", sa.String(length=96), nullable=False),
        sa.Column("specialty", sa.String(length=128), nullable=False),
        sa.Column("phone", sa.String(length=48), nullable=True),
        sa.Column("email", sa.String(length=160), nullable=True),
        sa.Column("bio", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "code", name="uq_staff_tenant_code"),
    )
    op.create_index("ix_staff_tenant_id", "staff", ["tenant_id"])

    op.create_table(
        "staff_availability",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        _tenant_fk(),
        sa.Column(
            "staff_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("staff.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("day_of_week", sa.Integer(), nullable=False),
        sa.Column("start_time", sa.String(length=5), nullable=False),
        sa.Column("end_time", sa.String(length=5), nullable=False),
        sa.Column("slot_duration_minutes", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "staff_id", "day_of_week", name="uq_staff_avail_day"),
    )
    op.create_index("ix_staff_availability_staff_id", "staff_availability", ["staff_id"])


def _create_appointment_and_crm_tables() -> None:
    op.create_table(
        "appointments",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        _tenant_fk(),
        sa.Column("booking_code", sa.String(length=32), nullable=False),
        sa.Column(
            "customer_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "staff_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("staff.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "service_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("services.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "conversation_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("start_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("price_egp", sa.Float(), nullable=False),
        sa.Column("source_channel", sa.String(length=32), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("cancellation_reason", sa.String(length=256), nullable=True),
        sa.Column("reschedule_reason", sa.String(length=256), nullable=True),
        sa.Column("reminder_sent", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("feedback_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "booking_code", name="uq_appointment_tenant_booking_code"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_appointment_tenant_idem"),
    )
    op.create_index("ix_appointments_tenant_id", "appointments", ["tenant_id"])
    op.create_index("ix_appointments_staff_start", "appointments", ["staff_id", "start_time"])
    op.create_index("ix_appointments_status", "appointments", ["status"])
    op.execute(
        "CREATE UNIQUE INDEX uq_appointments_active_staff_slot "
        "ON appointments (tenant_id, staff_id, start_time) "
        "WHERE status IN ('pending', 'confirmed')"
    )

    op.create_table(
        "customer_notes",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        _tenant_fk(),
        sa.Column(
            "customer_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("author_name", sa.String(length=128), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "followups",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        _tenant_fk(),
        sa.Column(
            "customer_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "appointment_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("appointments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("followup_type", sa.String(length=32), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("message_content", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(length=256), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_followups_tenant_status", "followups", ["tenant_id", "status"])

    op.create_table(
        "reviews",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        _tenant_fk(),
        sa.Column(
            "customer_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("customers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "appointment_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("appointments.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("google_review_sent", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("staff_notified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        _tenant_fk(),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_notifications_tenant_read", "notifications", ["tenant_id", "is_read"])


def _create_automation_tables() -> None:
    op.create_table(
        "workflow_registry",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        _tenant_fk(),
        sa.Column("workflow_key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("n8n_workflow_id", sa.String(length=64), nullable=True),
        sa.Column("webhook_path", sa.String(length=160), nullable=True),
        sa.Column("json_filename", sa.String(length=128), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "workflow_key", name="uq_workflow_tenant_key"),
    )

    op.create_table(
        "workflow_executions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        _tenant_fk(),
        sa.Column(
            "workflow_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workflow_registry.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("trigger_source", sa.String(length=48), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_workflow_exec_workflow_id", "workflow_executions", ["workflow_id"])

    op.create_table(
        "integrations",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        _tenant_fk(),
        sa.Column("provider", sa.String(length=48), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "provider", name="uq_integration_tenant_provider"),
    )


def downgrade() -> None:
    """Drop Clinic Manager tables and added columns in reverse dependency order."""
    for table in (
        "integrations",
        "workflow_executions",
        "workflow_registry",
        "notifications",
        "reviews",
        "followups",
        "customer_notes",
        "appointments",
        "staff_availability",
        "staff",
        "services",
        "business_profiles",
        "audit_logs",
        "users",
    ):
        op.drop_table(table)
    for idx in (
        "ix_customers_lifecycle_status",
        "ix_customers_email",
        "ix_customers_phone",
    ):
        op.drop_index(idx, table_name="customers")
    for col in (
        "last_contacted_at",
        "opt_out_followups",
        "preferences_json",
        "lifecycle_status",
        "email",
        "phone",
    ):
        op.drop_column("customers", col)
    op.drop_column("tenants", "business_type")
