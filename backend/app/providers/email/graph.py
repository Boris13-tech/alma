"""Envoi d'e-mail via Microsoft Graph (POST /me/sendMail)."""
from __future__ import annotations

import httpx

from app.core.errors import ProviderFailure, ProviderNotConfigured
from app.providers.email.base import EmailMessage, SendResult
from app.providers.http import client_http, echec_reseau
from app.providers.oauth_flow import GRAPH_ROOT
from app.providers.user_tokens import ContexteUtilisateur, get_graph_token


class MicrosoftGraphEmailProvider:
    name = "microsoft_graph"

    def __init__(self, contexte: ContexteUtilisateur | None = None) -> None:
        self._contexte = contexte

    async def send(self, message: EmailMessage) -> SendResult:
        if self._contexte is None:
            raise ProviderNotConfigured(
                "Aucun compte Microsoft n'est connecte. Connecte-le depuis les reglages."
            )
        token = await get_graph_token(self._contexte)
        payload = {
            "message": {
                "subject": message.subject,
                "body": {"contentType": "Text", "content": message.body},
                "toRecipients": [{"emailAddress": {"address": message.to}}],
            },
            "saveToSentItems": True,
        }
        try:
            async with client_http() as http:
                response = await http.post(
                    f"{GRAPH_ROOT}/me/sendMail",
                    headers={"Authorization": f"Bearer {token}"},
                    json=payload,
                )
        except httpx.HTTPError as exc:
            raise echec_reseau("Microsoft Graph", exc) from exc

        if response.status_code not in (200, 202):
            raise ProviderFailure(f"Microsoft Graph a refuse l'envoi ({response.status_code}).")
        return SendResult(provider=self.name)
