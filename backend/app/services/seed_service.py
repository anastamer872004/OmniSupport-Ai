"""Idempotent demo seed service for NileMart E-Commerce & Logistics."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import DialectCode, OrderStatus
from app.models.commerce import Order
from app.rag.embeddings import DeterministicMultilingualEmbeddingProvider
from app.rag.protocols import EmbeddingProvider
from app.rag.seed_knowledge import KnowledgeSeedService
from app.repositories.order_repository import OrderRepository
from app.repositories.tenant_repository import TenantRepository
from app.services.clinic_seed_service import ClinicSeedService

logger = logging.getLogger(__name__)


class DemoSeedService:
    """Seeds flagship NileSmile Dental Clinic and optional NileMart e-commerce demo data."""

    def __init__(
        self,
        session: AsyncSession,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> None:
        self._session = session
        self._tenants = TenantRepository(session)
        self._orders = OrderRepository(session)
        self._embeddings = embedding_provider or DeterministicMultilingualEmbeddingProvider()

    async def seed_demo_data(self, tenant_slug: str = "nile-dental") -> None:
        """Idempotently provision the dental clinic template and optional e-commerce tenant."""
        if tenant_slug == "nile-dental":
            await ClinicSeedService(self._session, self._embeddings).seed_dental_clinic(tenant_slug)
            return

        tenant = await self._tenants.get_or_create(
            slug=tenant_slug,
            name="NileMart E-Commerce & Logistics",
            default_dialect=DialectCode.EGYPTIAN_ARABIC,
        )
        now = datetime.now(UTC)
        sample_orders = [
            {
                "order_number": "NM-1001",
                "customer_external_id": "demo-customer-cairo",
                "customer_name": "Ahmed Hassan",
                "status": OrderStatus.OUT_FOR_DELIVERY.value,
                "items_json": [
                    {"sku": "AUDIO-NC1", "name": "Noise-Cancelling Headphones", "qty": 1},
                    {"sku": "HUB-USBC", "name": "7-in-1 USB-C Hub", "qty": 1},
                ],
                "total_amount_egp": 2450.0,
                "shipping_city": "Cairo",
                "tracking_number": "EGY-EXP-88412",
                "delivered_at": None,
            },
            {
                "order_number": "NM-1002",
                "customer_external_id": "demo-customer-alex",
                "customer_name": "Sara El-Sayed",
                "status": OrderStatus.DELIVERED.value,
                "items_json": [{"sku": "WATCH-PRO", "name": "Smart Watch Pro", "qty": 1}],
                "total_amount_egp": 3200.0,
                "shipping_city": "Alexandria",
                "tracking_number": "EGY-EXP-77109",
                "delivered_at": now - timedelta(days=4),
            },
            {
                "order_number": "NM-1003",
                "customer_external_id": "demo-customer-giza",
                "customer_name": "Omar Mahmoud",
                "status": OrderStatus.DELIVERED.value,
                "items_json": [{"sku": "KEYB-MECH", "name": "Mechanical Keyboard RGB", "qty": 1}],
                "total_amount_egp": 1850.0,
                "shipping_city": "Giza",
                "tracking_number": "EGY-EXP-65021",
                "delivered_at": now - timedelta(days=25),
            },
            {
                "order_number": "NM-1004",
                "customer_external_id": "demo-customer-delta",
                "customer_name": "Mona Tarek",
                "status": OrderStatus.PROCESSING.value,
                "items_json": [{"sku": "COFF-ESP", "name": "Espresso Coffee Maker", "qty": 1}],
                "total_amount_egp": 4900.0,
                "shipping_city": "Mansoura",
                "tracking_number": None,
                "delivered_at": None,
            },
        ]

        created_count = 0
        for item in sample_orders:
            existing = await self._orders.get_by_order_number(tenant.id, str(item["order_number"]))
            if existing is None:
                self._session.add(Order(tenant_id=tenant.id, **item))
                created_count += 1

        kb_seeded = await KnowledgeSeedService(self._session, self._embeddings).seed_corpus(
            tenant.id
        )
        await self._session.commit()
        if created_count > 0 or kb_seeded > 0:
            logger.info(
                "Seeded %d demo orders and %d knowledge docs for tenant '%s'.",
                created_count,
                kb_seeded,
                tenant_slug,
            )
