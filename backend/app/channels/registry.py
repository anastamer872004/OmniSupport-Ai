"""Channel adapter registry resolving adapters by ChannelType."""

from app.channels.generic_adapter import GenericWebhookAdapter
from app.channels.messenger_adapter import MessengerMetaAdapter
from app.channels.protocols import ChannelAdapter
from app.channels.telegram_adapter import TelegramBotAdapter
from app.channels.whatsapp_adapter import WhatsAppEvolutionAdapter
from app.core.config import Settings
from app.core.constants import ChannelType
from app.core.exceptions import ResourceNotFoundError


class ChannelAdapterRegistry:
    """Central registry mapping ChannelType values to configured adapter instances."""

    def __init__(self, adapters: list[ChannelAdapter]) -> None:
        self._adapters: dict[ChannelType, ChannelAdapter] = {
            adapter.channel_type: adapter for adapter in adapters
        }

    @classmethod
    def from_settings(cls, settings: Settings) -> "ChannelAdapterRegistry":
        """Instantiate all omnichannel adapters from runtime Settings."""
        return cls(
            [
                WhatsAppEvolutionAdapter(
                    api_url=settings.evolution_api_url,
                    api_key=settings.evolution_api_key,
                    instance=settings.evolution_instance,
                    outbound_enabled=settings.outbound_delivery_enabled,
                ),
                MessengerMetaAdapter(
                    app_secret=settings.meta_app_secret,
                    access_token=settings.meta_access_token,
                    verify_token=settings.meta_verify_token,
                    outbound_enabled=settings.outbound_delivery_enabled,
                ),
                TelegramBotAdapter(
                    bot_token=settings.telegram_bot_token,
                    webhook_secret=settings.telegram_webhook_secret,
                    outbound_enabled=settings.outbound_delivery_enabled,
                ),
                GenericWebhookAdapter(webhook_secret=settings.generic_webhook_secret),
            ]
        )

    def get(self, channel: ChannelType) -> ChannelAdapter:
        """Return adapter for the requested channel or raise ResourceNotFoundError."""
        adapter = self._adapters.get(channel)
        if adapter is None:
            raise ResourceNotFoundError(f"Channel adapter '{channel.value}' is not registered.")
        return adapter

    def get_messenger(self) -> MessengerMetaAdapter:
        """Return strongly typed Messenger adapter for Meta challenge verification."""
        adapter = self.get(ChannelType.MESSENGER)
        if not isinstance(adapter, MessengerMetaAdapter):
            raise ResourceNotFoundError("Messenger adapter is unavailable.")
        return adapter

    def get_telegram(self) -> TelegramBotAdapter:
        """Return strongly typed Telegram adapter for long-polling worker."""
        adapter = self.get(ChannelType.TELEGRAM)
        if not isinstance(adapter, TelegramBotAdapter):
            raise ResourceNotFoundError("Telegram adapter is unavailable.")
        return adapter

    def list_all(self) -> list[ChannelAdapter]:
        """Return all registered channel adapters."""
        return list(self._adapters.values())
