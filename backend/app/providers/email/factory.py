"""Selection du fournisseur d'e-mail selon la configuration."""
from __future__ import annotations

from app.config import get_settings
from app.core.errors import ProviderNotConfigured
from app.providers.email.base import EmailMessage, EmailProvider, SendResult
from app.providers.email.graph import MicrosoftGraphEmailProvider
from app.providers.email.smtp import SmtpEmailProvider


class DisabledEmailProvider:
    name = "disabled"

    async def send(self, message: EmailMessage) -> SendResult:
        raise ProviderNotConfigured(
            "Aucun service d'e-mail n'est configure. Definis EMAIL_PROVIDER puis les variables associees."
        )


def get_email_provider() -> EmailProvider:
    provider = get_settings().email_provider
    if provider == "microsoft_graph":
        return MicrosoftGraphEmailProvider()
    if provider == "smtp":
        return SmtpEmailProvider()
    return DisabledEmailProvider()
