"""Envoi d'e-mail via SMTP authentifie."""

from __future__ import annotations

import asyncio
import smtplib
from email.message import EmailMessage as MimeMessage

from app.config import get_settings
from app.core.errors import ProviderFailure, ProviderNotConfigured
from app.providers.email.base import EmailMessage, SendResult


class SmtpEmailProvider:
    name = "smtp"

    async def send(self, message: EmailMessage) -> SendResult:
        settings = get_settings()

        if not settings.smtp_host:
            raise ProviderNotConfigured(
                "SMTP n'est pas configure (SMTP_HOST)."
            )

        if not settings.smtp_from:
            raise ProviderNotConfigured(
                "SMTP n'est pas configure (SMTP_FROM)."
            )

        # Après les vérifications ci-dessus, mypy sait que ces valeurs
        # ne sont pas None.
        smtp_host: str = settings.smtp_host
        smtp_port: int = settings.smtp_port
        smtp_from: str = settings.smtp_from

        mime = MimeMessage()
        mime["From"] = smtp_from
        mime["To"] = message.to
        mime["Subject"] = message.subject
        mime.set_content(message.body)

        def _send() -> None:
            with smtplib.SMTP(
                smtp_host,
                smtp_port,
                timeout=30,
            ) as server:
                server.starttls()

                if settings.smtp_user and settings.smtp_password:
                    server.login(
                        settings.smtp_user,
                        settings.smtp_password,
                    )

                server.send_message(mime)

        try:
            await asyncio.to_thread(_send)
        except (smtplib.SMTPException, OSError) as exc:
            raise ProviderFailure(
                f"Le serveur SMTP a refuse l'envoi: {exc.__class__.__name__}."
            ) from exc

        return SendResult(provider=self.name)