"""Business info, services catalog, staff directory, and RAG search AI tools (1-3, 11)."""

from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.rag.protocols import RetrievalMode
from app.rag.retriever import HybridRAGRetriever
from app.repositories.business_repository import BusinessRepository
from app.repositories.knowledge_repository import KnowledgeRepository


class EmptyToolArgs(BaseModel):
    """Schema for parameterless business lookup tools."""


class GetServicesArgs(BaseModel):
    """Validated arguments for listing clinic services."""

    category: str | None = Field(default=None, max_length=64)
    query: str | None = Field(default=None, max_length=120)


class GetStaffArgs(BaseModel):
    """Validated arguments for listing doctors/staff."""

    specialty: str | None = Field(default=None, max_length=120)


class SearchKBArgs(BaseModel):
    """Validated arguments for Hybrid RAG knowledge retrieval."""

    query: str = Field(min_length=2, max_length=400)
    top_k: int = Field(default=3, ge=1, le=8)
    category: str | None = Field(default=None, max_length=64)


class GetBusinessInfoTool:
    """Tool 1: Retrieve verified business profile, hours, address, and contact info."""

    def __init__(self, session: AsyncSession) -> None:
        self._business = BusinessRepository(session)

    @property
    def name(self) -> str:
        return "get_business_info"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        EmptyToolArgs.model_validate(arguments)
        profile = await self._business.get_profile(tenant_id)
        if profile is None:
            return {"found": False, "message": "Business profile not configured."}
        return {
            "found": True,
            "business_type": profile.business_type,
            "display_name": profile.display_name,
            "tagline": profile.tagline,
            "phone": profile.phone,
            "email": profile.email,
            "address": profile.address,
            "timezone": profile.timezone,
            "currency": profile.currency,
            "working_hours": profile.working_hours_json,
            "booking_rules": profile.booking_rules_json,
            "google_review_url": profile.google_review_url,
        }


class GetServicesTool:
    """Tool 2: Retrieve active services, durations, and transparent pricing."""

    def __init__(self, session: AsyncSession) -> None:
        self._business = BusinessRepository(session)

    @property
    def name(self) -> str:
        return "get_services"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        parsed = GetServicesArgs.model_validate(arguments)
        services = await self._business.list_services(
            tenant_id, active_only=True, category=parsed.category
        )
        if parsed.query:
            needle = parsed.query.lower()
            filtered = [
                s
                for s in services
                if needle in s.name.lower()
                or (s.name_ar and needle in s.name_ar.lower())
                or needle in s.category.lower()
                or needle in s.description.lower()
            ]
            if filtered:
                services = filtered
        return {
            "count": len(services),
            "services": [
                {
                    "id": str(s.id),
                    "code": s.code,
                    "name": s.name,
                    "name_ar": s.name_ar,
                    "category": s.category,
                    "duration_minutes": s.duration_minutes,
                    "price_egp": s.price_egp,
                    "currency": s.currency,
                    "description": s.description,
                }
                for s in services
            ],
        }


class GetStaffTool:
    """Tool 3: Retrieve active doctors/staff, specialties, and weekly schedules."""

    def __init__(self, session: AsyncSession) -> None:
        self._business = BusinessRepository(session)

    @property
    def name(self) -> str:
        return "get_staff"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        parsed = GetStaffArgs.model_validate(arguments)
        staff_list = await self._business.list_staff(tenant_id, active_only=True)
        if parsed.specialty:
            needle = parsed.specialty.lower()
            filtered = [
                m
                for m in staff_list
                if needle in m.specialty.lower()
                or needle in m.name.lower()
                or (m.name_ar and needle in m.name_ar.lower())
            ]
            if filtered:
                staff_list = filtered

        items: list[dict[str, Any]] = []
        for member in staff_list:
            avail = await self._business.list_staff_availability(tenant_id, member.id)
            items.append(
                {
                    "id": str(member.id),
                    "code": member.code,
                    "name": member.name,
                    "name_ar": member.name_ar,
                    "role_title": member.role_title,
                    "specialty": member.specialty,
                    "bio": member.bio,
                    "working_days": [a.day_of_week for a in avail if a.is_active],
                }
            )
        return {"count": len(items), "staff": items}


class SearchKnowledgeBaseTool:
    """Tool 11: Hybrid RAG search over tenant-isolated clinic documents & FAQs."""

    def __init__(
        self,
        session: AsyncSession,
        rag_retriever: HybridRAGRetriever | None = None,
    ) -> None:
        self._knowledge = KnowledgeRepository(session)
        self._retriever = rag_retriever

    @property
    def name(self) -> str:
        return "search_knowledge_base"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        parsed = SearchKBArgs.model_validate(arguments)
        if self._retriever is None:
            docs = await self._knowledge.list_documents(tenant_id, category=parsed.category)
            return {
                "count": len(docs[: parsed.top_k]),
                "hits": [
                    {
                        "document_slug": d.slug,
                        "title": d.title,
                        "category": d.category,
                        "snippet": d.content[:280],
                    }
                    for d in docs[: parsed.top_k]
                ],
            }
        chunks = await self._retriever.retrieve(
            repo=self._knowledge,
            tenant_id=tenant_id,
            query=parsed.query,
            top_k=parsed.top_k,
            mode=RetrievalMode.HYBRID_RRF_RERANK,
            category=parsed.category,
        )
        return {
            "count": len(chunks),
            "hits": [
                {
                    "document_slug": c.document_slug,
                    "title": c.document_title,
                    "category": c.category,
                    "snippet": c.content[:280],
                    "rerank_score": c.rerank_score,
                }
                for c in chunks
            ],
        }
