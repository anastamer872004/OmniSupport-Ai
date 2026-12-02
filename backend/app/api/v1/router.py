"""Aggregates all version 1 API routers."""

from fastapi import APIRouter

from app.api.v1 import analytics, chat, conversations, health, knowledge, webhooks

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(chat.router)
api_v1_router.include_router(conversations.router)
api_v1_router.include_router(knowledge.router)
api_v1_router.include_router(webhooks.router)
api_v1_router.include_router(analytics.router)
