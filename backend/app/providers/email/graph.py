"""Envoi d'e-mail via Microsoft Graph (POST /me/sendMail)."""
from __future__ import annotations

import httpx

from app.core.errors import ProviderFailure
from app.providers.email.base import EmailMessage, SendResult
from app.providers.microsoft_auth import GRAPH_ROOT, get_graph_token


class MicrosoftGraphEmailProvider:
    name = "microsoft_graph"

    async def send(self, message: EmailMessage) -> SendResult:
        token = await get_graph_token()
        payload = {
            "message": {
                "subject": message.subject,
                "body": {"contentType": "Text", "content": message.body},
                "toRecipients": [{"emailAddress": {"address": message.to}}],
            },
            "saveToSentItems": True,
        }
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                f"{GRAPH_ROOT}/me/sendMail",
                headers={"Authorization": f"Bearer {token}"},
                json=payload,
            )
        if response.status_code not in (200, 202):
            raise ProviderFailure(f"Microsoft Graph a refuse l'envoi ({response.status_code}).")
        return SendResult(provider=self.name)
