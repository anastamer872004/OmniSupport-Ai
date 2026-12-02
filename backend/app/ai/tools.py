"""Tenant-safe e-commerce support tools invoked by the AI pipeline."""

import time
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.ai.protocols import SupportTool
from app.core.constants import RETURN_WINDOW_DAYS, OrderStatus
from app.repositories.order_repository import OrderRepository
from app.schemas.ai import ToolCallRecord


class OrderLookupArgs(BaseModel):
    """Validated arguments for order lookup tool."""

    order_number: str = Field(min_length=3, max_length=32)


class OrderLookupTool:
    """Retrieves real order status from PostgreSQL strictly within tenant scope."""

    def __init__(self, order_repo: OrderRepository) -> None:
        self._order_repo = order_repo

    @property
    def name(self) -> str:
        """Unique tool identifier."""
        return "lookup_order_status"

    async def execute(
        self,
        tenant_id: UUID,
        customer_external_id: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        """Look up order details while enforcing customer/tenant privacy."""
        parsed = OrderLookupArgs.model_validate(arguments)
        order = await self._order_repo.get_by_order_number(tenant_id, parsed.order_number)
        if order is None:
            return {"found": False, "order_number": parsed.order_number}

        return {
            "found": True,
            "order_number": order.order_number,
            "status": order.status,
            "total_amount_egp": order.total_amount_egp,
            "shipping_city": order.shipping_city,
            "tracking_number": order.tracking_number,
            "items": order.items_json,
            "delivered_at": order.delivered_at.isoformat() if order.delivered_at else None,
        }


class ReturnEligibilityTool:
    """Evaluates whether a delivered order qualifies under the 14-day return policy."""

    def __init__(self, order_repo: OrderRepository) -> None:
        self._order_repo = order_repo

    @property
    def name(self) -> str:
        """Unique tool identifier."""
        return "check_return_eligibility"

    async def execute(
        self,
        tenant_id: UUID,
        customer_external_id: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        """Check order status and elapsed days since delivery."""
        parsed = OrderLookupArgs.model_validate(arguments)
        order = await self._order_repo.get_by_order_number(tenant_id, parsed.order_number)
        if order is None:
            return {"found": False, "eligible": False, "reason": "order_not_found"}

        if order.status != OrderStatus.DELIVERED.value or order.delivered_at is None:
            return {
                "found": True,
                "order_number": order.order_number,
                "eligible": False,
                "reason": f"order_status_is_{order.status}",
            }

        delivered_utc = (
            order.delivered_at.replace(tzinfo=UTC)
            if order.delivered_at.tzinfo is None
            else order.delivered_at
        )
        days_since_delivery = (datetime.now(UTC) - delivered_utc).days
        eligible = days_since_delivery <= RETURN_WINDOW_DAYS
        return {
            "found": True,
            "order_number": order.order_number,
            "eligible": eligible,
            "days_since_delivery": days_since_delivery,
            "policy_window_days": RETURN_WINDOW_DAYS,
            "reason": "within_return_window" if eligible else "return_window_expired",
        }


class SupportToolRegistry:
    """Registry that executes support tools with timing and error isolation."""

    def __init__(self, tools: list[SupportTool]) -> None:
        self._tools: dict[str, SupportTool] = {tool.name: tool for tool in tools}

    async def run(
        self,
        tool_name: str,
        tenant_id: UUID,
        customer_external_id: str,
        arguments: dict[str, Any],
    ) -> ToolCallRecord:
        """Invoke a registered tool and capture structured output and latency."""
        started = time.perf_counter()
        tool = self._tools.get(tool_name)
        if tool is None:
            return ToolCallRecord(
                tool_name=tool_name,
                arguments=arguments,
                success=False,
                output={"error": "unknown_tool"},
                latency_ms=0.0,
            )

        try:
            output = await tool.execute(tenant_id, customer_external_id, arguments)
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            return ToolCallRecord(
                tool_name=tool_name,
                arguments=arguments,
                success=True,
                output=output,
                latency_ms=elapsed_ms,
            )
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            return ToolCallRecord(
                tool_name=tool_name,
                arguments=arguments,
                success=False,
                output={"error": str(exc)},
                latency_ms=elapsed_ms,
            )
