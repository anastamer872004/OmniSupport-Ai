"""Locust load-testing suite covering all 9 OmniClinic AI production traffic scenarios."""

import os
import random
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from locust import HttpUser, between, task

TENANT_SLUG = os.getenv("LOADTEST_TENANT_SLUG", "nile-dental")
LOGIN_EMAIL = os.getenv("LOADTEST_EMAIL", "owner@nilesmile.clinic")
LOGIN_PASSWORD = os.getenv("LOADTEST_PASSWORD", "LoadTestOwner123!")

MULTILINGUAL_QUERIES: tuple[str, ...] = (
    "What are your working hours and Maadi branch parking details?",
    "لو سمحت سعر تنظيف الجير وتبييض الليزر بكام عندكم؟",
    "ما هو بروتوكول التعقيم الطبي في العيادة؟",
    "السعر غالي شوية، هل متاح تقسيط بدون فوائد مع ValU؟",
    "Who is your orthodontist specialist?",
)


class OmniClinicUser(HttpUser):
    """Simulates mixed clinic staff, patient web-chat, RAG search, and webhook traffic."""

    wait_time = between(0.1, 0.4)
    token: str | None = None
    headers: dict[str, str] = {}
    visitor_id: str = ""
    target_date: str = ""

    def on_start(self) -> None:
        """Authenticate once per virtual user and prepare tenant-scoped request headers."""
        self.visitor_id = f"load-user-{uuid4().hex[:10]}"
        self.target_date = (datetime.now(UTC) + timedelta(days=2)).date().isoformat()
        self.headers = {}
        resp = self.client.post(
            "/api/v1/auth/login",
            json={
                "tenant_slug": TENANT_SLUG,
                "email": LOGIN_EMAIL,
                "password": LOGIN_PASSWORD,
            },
            name="POST /api/v1/auth/login",
        )
        if resp.status_code == 200:
            self.token = resp.json().get("access_token")
            if self.token:
                self.headers = {"Authorization": f"Bearer {self.token}"}

    @task(4)
    def check_health(self) -> None:
        """Scenario 1: Liveness probe baseline."""
        self.client.get("/api/v1/health", name="GET /api/v1/health")

    @task(1)
    def reauthenticate(self) -> None:
        """Scenario 2: JWT login throughput (scrypt CPU pressure)."""
        self.client.post(
            "/api/v1/auth/login",
            json={
                "tenant_slug": TENANT_SLUG,
                "email": LOGIN_EMAIL,
                "password": LOGIN_PASSWORD,
            },
            name="POST /api/v1/auth/login",
        )

    @task(5)
    def send_ai_chat_message(self) -> None:
        """Scenarios 3, 4 & 8: Conversation creation, message ingestion, and mocked AI reply."""
        query = random.choice(MULTILINGUAL_QUERIES)  # noqa: S311
        self.client.post(
            "/api/v1/chat/messages",
            json={
                "tenant_slug": TENANT_SLUG,
                "channel": "web_chat",
                "external_user_id": self.visitor_id,
                "external_message_id": f"msg-{uuid4().hex}",
                "customer_name": "Load Test Patient",
                "text": query,
            },
            name="POST /api/v1/chat/messages",
        )

    @task(3)
    def list_conversations(self) -> None:
        """Scenario 5: Staff dashboard conversation retrieval."""
        self.client.get(
            f"/api/v1/conversations?tenant_slug={TENANT_SLUG}&limit=20",
            headers=self.headers,
            name="GET /api/v1/conversations",
        )

    @task(3)
    def appointment_operations(self) -> None:
        """Scenario 6: Real-time slot availability and batch-hydrated appointment list."""
        self.client.get(
            f"/api/v1/appointments/availability?date={self.target_date}&tenant_slug={TENANT_SLUG}",
            name="GET /api/v1/appointments/availability",
        )
        self.client.get(
            f"/api/v1/appointments?tenant_slug={TENANT_SLUG}",
            headers=self.headers,
            name="GET /api/v1/appointments",
        )

    @task(4)
    def hybrid_rag_search(self) -> None:
        """Scenario 7: Direct Hybrid RAG (dense + BM25 + RRF + rerank) search."""
        query = random.choice(MULTILINGUAL_QUERIES)  # noqa: S311
        self.client.post(
            "/api/v1/knowledge/search",
            headers=self.headers,
            json={
                "tenant_slug": TENANT_SLUG,
                "query": query,
                "mode": "hybrid_rrf_rerank",
                "top_k": 3,
            },
            name="POST /api/v1/knowledge/search",
        )

    @task(3)
    def concurrent_webhook_ingestion(self) -> None:
        """Scenario 9: Generic API webhook ingestion with unique & idempotent message IDs."""
        msg_id = f"wh-{uuid4().hex}"
        self.client.post(
            f"/api/v1/webhooks/api?tenant_slug={TENANT_SLUG}",
            json={
                "external_user_id": f"wh-patient-{random.randint(1, 50)}",  # noqa: S311
                "external_message_id": msg_id,
                "customer_name": "Webhook Patient",
                "text": "How much is ultrasonic scaling?",
            },
            name="POST /api/v1/webhooks/api",
        )
