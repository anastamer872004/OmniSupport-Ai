"""Aggregates all version 1 API routers for Clinic Manager & Omnichannel Support."""

from fastapi import APIRouter

from app.api.v1 import (
    analytics,
    appointments,
    auth,
    chat,
    clinic,
    conversations,
    crm,
    health,
    knowledge,
    webhooks,
    workflows,
)

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(clinic.router)
api_v1_router.include_router(appointments.router)
api_v1_router.include_router(crm.router)
api_v1_router.include_router(workflows.router)
api_v1_router.include_router(chat.router)
api_v1_router.include_router(conversations.router)
api_v1_router.include_router(knowledge.router)
api_v1_router.include_router(webhooks.router)
api_v1_router.include_router(analytics.router)
