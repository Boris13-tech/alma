"""Envoi WhatsApp via l'API officielle WhatsApp Cloud (Meta).

Rappel important: hors fenetre de service client de 24 heures, Meta n'autorise que les messages
de modele pre-approuves. Le code envoie un message texte libre; si l'API repond une erreur de
fenetre, l'erreur est remontee telle quelle plutot que masquee.
"""
from __future__ import annotations

import httpx

from app.config import get_settings
from app.core.errors import ProviderFailure, ProviderNotConfigured
from app.providers.http import client_http, echec_reseau, lire_json
from app.providers.messaging.base import MessageResult, OutboundMessage

API_VERSION = "v21.0"


class WhatsAppCloudProvider:
    name = "whatsapp_cloud"

    async def send(self, message: OutboundMessage) -> MessageResult:
        settings = get_settings()
        if not (settings.whatsapp_token and settings.whatsapp_phone_number_id):
            raise ProviderNotConfigured(
                "WhatsApp Cloud n'est pas configure (WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID)."
            )
        url = f"https://graph.facebook.com/{API_VERSION}/{settings.whatsapp_phone_number_id}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": message.to.lstrip("+"),
            "type": "text",
            "text": {"body": message.text},
        }
        try:
            async with client_http() as http:
                response = await http.post(
                    url, headers={"Authorization": f"Bearer {settings.whatsapp_token}"}, json=payload
                )
        except httpx.HTTPError as exc:
            raise echec_reseau("WhatsApp Cloud", exc) from exc

        if response.status_code >= 300:
            raise ProviderFailure(f"WhatsApp Cloud a refuse l'envoi ({response.status_code}).")
        data = lire_json("WhatsApp Cloud", response)
        message_id = (data.get("messages") or [{}])[0].get("id")
        return MessageResult(provider=self.name, provider_message_id=message_id)
