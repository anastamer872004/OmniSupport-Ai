"""Protocol and DTO definitions for omnichannel adapters."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from app.core.constants import ChannelType
from app.schemas.message import NormalizedInboundMessage


@dataclass(frozen=True)
class OutboundDeliveryResult:
    """Outcome of sending (or safely simulating) an outbound channel reply."""

    channel: ChannelType
    recipient_id: str
    delivered: bool
    simulated: bool
    external_id: str | None = None
    detail: str = ""


class ChannelAdapter(Protocol):
    """Protocol implemented by every external messaging channel integration."""

    @property
    def channel_type(self) -> ChannelType:
        """Return canonical ChannelType handled by this adapter."""
        ...

    @property
    def is_live_configured(self) -> bool:
        """Return True when real outbound API credentials are configured and enabled."""
        ...

    @property
    def signature_enforced(self) -> bool:
        """Return True when cryptographic/token webhook verification is active."""
        ...

    def missing_config(self) -> list[str]:
        """Return env var names required to activate live delivery on this channel."""
        ...

    def verify_signature(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        """Verify inbound webhook authenticity using constant-time comparison."""
        ...

    def parse_inbound(
        self, payload: dict[str, Any], tenant_slug: str
    ) -> list[NormalizedInboundMessage]:
        """Parse channel-specific webhook JSON into normalized inbound messages."""
        ...

    async def send_reply(self, recipient_id: str, text: str) -> OutboundDeliveryResult:
        """Deliver an outbound text reply or safely simulate delivery when unconfigured."""
        ...
