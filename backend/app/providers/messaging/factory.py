"""Selection du fournisseur de messagerie."""
from __future__ import annotations

from app.config import get_settings
from app.core.errors import ProviderNotConfigured
from app.providers.messaging.base import MessageProvider, MessageResult, OutboundMessage
from app.providers.messaging.whatsapp import WhatsAppCloudProvider


class DisabledMessageProvider:
    name = "disabled"

    async def send(self, message: OutboundMessage) -> MessageResult:
        raise ProviderNotConfigured(
            "Aucun canal de messagerie n'est configure. Definis MESSAGE_PROVIDER puis les variables associees."
        )


def get_message_provider() -> MessageProvider:
    if get_settings().message_provider == "whatsapp_cloud":
        return WhatsAppCloudProvider()
    return DisabledMessageProvider()
