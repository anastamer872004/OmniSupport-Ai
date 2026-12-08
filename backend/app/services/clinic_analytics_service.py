"""Comprehensive Clinic Manager Overview & Analytics aggregation service."""

from datetime import UTC, datetime, timedelta
from typing import TypeVar
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import AppointmentStatus, EscalationStatus, FollowUpStatus
from app.database.base import TenantScopedMixin
from app.models.appointment import Appointment
from app.models.business import Service
from app.models.conversation import Conversation, Escalation
from app.models.crm import FollowUp, Review
from app.models.telemetry import AITrace
from app.models.tenant import Customer
from app.schemas.crm import (
    ClinicAnalyticsDTO,
    FunnelStageDTO,
    ServiceMetricDTO,
    TimeSeriesPointDTO,
)

_ModelT = TypeVar("_ModelT", bound=TenantScopedMixin)


class ClinicAnalyticsService:
    """Computes real database-backed KPIs, trends, funnel, and revenue metrics."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_clinic_overview(self, tenant_id: UUID, tenant_slug: str) -> ClinicAnalyticsDTO:
        """Aggregate all Overview & Analytics dashboard metrics from PostgreSQL."""
        customers = await self._load_all(Customer, tenant_id)
        appointments = await self._load_all(Appointment, tenant_id)
        conversations = await self._load_all(Conversation, tenant_id)
        traces = await self._load_all(AITrace, tenant_id)
        escalations = await self._load_all(Escalation, tenant_id)
        followups = await self._load_all(FollowUp, tenant_id)
        reviews = await self._load_all(Review, tenant_id)
        services = await self._load_all(Service, tenant_id)
        svc_names = {s.id: s.name for s in services}

        now = datetime.now(UTC)
        today_str = now.date().isoformat()

        today_appts = sum(
            1
            for a in appointments
            if self._ensure_utc(a.start_time).date().isoformat() == today_str
        )
        pending_appts = sum(1 for a in appointments if a.status == AppointmentStatus.PENDING.value)
        confirmed_appts = sum(
            1 for a in appointments if a.status == AppointmentStatus.CONFIRMED.value
        )
        completed_appts = sum(
            1 for a in appointments if a.status == AppointmentStatus.COMPLETED.value
        )
        cancelled_appts = sum(
            1 for a in appointments if a.status == AppointmentStatus.CANCELLED.value
        )
        total_revenue = round(
            sum(a.price_egp for a in appointments if a.status != AppointmentStatus.CANCELLED.value),
            2,
        )

        open_escs = sum(1 for e in escalations if e.status != EscalationStatus.RESOLVED.value)
        sched_fups = sum(1 for f in followups if f.status == FollowUpStatus.SCHEDULED.value)
        failed_fups = sum(1 for f in followups if f.status == FollowUpStatus.FAILED.value)

        avg_rating = round(sum(r.rating for r in reviews) / len(reviews), 2) if reviews else 5.0

        trace_count = len(traces)
        escalated_traces = sum(1 for t in traces if t.escalated)
        esc_rate = round(escalated_traces / trace_count, 4) if trace_count else 0.0
        ai_res_rate = round(1.0 - esc_rate, 4) if trace_count else 1.0
        avg_lat = (
            round(sum(t.total_latency_ms for t in traces) / trace_count, 2) if trace_count else 0.0
        )
        total_tokens = sum(t.prompt_tokens + t.completion_tokens for t in traces)
        total_cost = round(sum(t.estimated_cost_usd for t in traces), 6)

        booked_customer_ids = {
            a.customer_id for a in appointments if a.status != AppointmentStatus.CANCELLED.value
        }
        lead_conv_rate = round(len(booked_customer_ids) / len(customers), 4) if customers else 0.0

        channel_breakdown: dict[str, int] = {}
        for c in conversations:
            channel_breakdown[c.channel] = channel_breakdown.get(c.channel, 0) + 1
        if not channel_breakdown:
            for cust in customers:
                channel_breakdown[cust.channel] = channel_breakdown.get(cust.channel, 0) + 1

        dialect_breakdown: dict[str, int] = {}
        intent_breakdown: dict[str, int] = {}
        for t in traces:
            dialect_breakdown[t.dialect] = dialect_breakdown.get(t.dialect, 0) + 1
            intent_breakdown[t.intent] = intent_breakdown.get(t.intent, 0) + 1

        daily_series = self._build_daily_series(now, conversations, appointments)
        popular_services = self._build_popular_services(appointments, svc_names)
        funnel = [
            FunnelStageDTO(stage="Total Contacts", count=len(customers)),
            FunnelStageDTO(
                stage="Engaged Leads", count=max(len(conversations), len(booked_customer_ids))
            ),
            FunnelStageDTO(stage="Booked Appointments", count=len(appointments) - cancelled_appts),
            FunnelStageDTO(stage="Completed Visits", count=completed_appts),
        ]

        return ClinicAnalyticsDTO(
            tenant_slug=tenant_slug,
            total_customers=len(customers),
            total_appointments=len(appointments),
            today_appointments=today_appts,
            pending_appointments=pending_appts,
            confirmed_appointments=confirmed_appts,
            completed_appointments=completed_appts,
            cancelled_appointments=cancelled_appts,
            total_conversations=len(conversations),
            ai_resolution_rate=ai_res_rate,
            human_escalation_rate=esc_rate,
            lead_conversion_rate=lead_conv_rate,
            total_revenue_egp=total_revenue,
            avg_rating=avg_rating,
            total_reviews=len(reviews),
            open_escalations=open_escs,
            scheduled_followups=sched_fups,
            failed_followups=failed_fups,
            avg_latency_ms=avg_lat,
            total_tokens=total_tokens,
            total_cost_usd=total_cost,
            channel_breakdown=channel_breakdown,
            dialect_breakdown=dialect_breakdown,
            intent_breakdown=intent_breakdown,
            daily_series=daily_series,
            popular_services=popular_services,
            conversion_funnel=funnel,
        )

    async def _load_all(self, model: type[_ModelT], tenant_id: UUID) -> list[_ModelT]:
        result = await self._session.execute(select(model).where(model.tenant_id == tenant_id))
        return list(result.scalars().all())

    def _build_daily_series(
        self,
        now: datetime,
        conversations: list[Conversation],
        appointments: list[Appointment],
    ) -> list[TimeSeriesPointDTO]:
        points: list[TimeSeriesPointDTO] = []
        for offset in range(6, -1, -1):
            day_str = (now.date() - timedelta(days=offset)).isoformat()
            conv_cnt = sum(
                1
                for c in conversations
                if self._ensure_utc(c.created_at).date().isoformat() == day_str
            )
            day_appts = [
                a
                for a in appointments
                if self._ensure_utc(a.start_time).date().isoformat() == day_str
            ]
            rev = round(
                sum(
                    a.price_egp for a in day_appts if a.status != AppointmentStatus.CANCELLED.value
                ),
                2,
            )
            points.append(
                TimeSeriesPointDTO(
                    date=day_str,
                    conversations=conv_cnt,
                    appointments=len(day_appts),
                    revenue_egp=rev,
                )
            )
        return points

    @staticmethod
    def _build_popular_services(
        appointments: list[Appointment], svc_names: dict[UUID, str]
    ) -> list[ServiceMetricDTO]:
        counts: dict[str, int] = {}
        revs: dict[str, float] = {}
        for appt in appointments:
            if appt.status == AppointmentStatus.CANCELLED.value:
                continue
            name = svc_names.get(appt.service_id, "Dental Service")
            counts[name] = counts.get(name, 0) + 1
            revs[name] = round(revs.get(name, 0.0) + appt.price_egp, 2)
        ranked = sorted(counts.keys(), key=lambda k: (revs[k], counts[k]), reverse=True)
        return [
            ServiceMetricDTO(service_name=name, bookings=counts[name], revenue_egp=revs[name])
            for name in ranked[:8]
        ]

    @staticmethod
    def _ensure_utc(dt: datetime) -> datetime:
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
