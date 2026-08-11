"""Envoi de notifications Web Push (RFC 8030, chiffrement aes128gcm, authentification VAPID).

L'abonnement est cree par le navigateur et stocke en base. Un abonnement expire ou revoque
(404 ou 410 renvoye par le service de push) est supprime automatiquement: c'est le comportement
attendu par les navigateurs, pas une erreur a signaler a l'utilisatrice.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
from dataclasses import dataclass
from typing import Any

from pywebpush import WebPushException, webpush

from app.config import get_settings
from app.core.errors import ProviderFailure, ProviderNotConfigured

logger = logging.getLogger("alma.push")

TTL_SECONDS = 6 * 3600


@dataclass
class PushOutcome:
    delivered: bool
    expired: bool = False
    error: str | None = None


def empreinte_endpoint(endpoint: str) -> str:
    """Empreinte stable de l'endpoint: l'URL elle-meme est chiffree, mais il faut pouvoir
    reconnaitre un abonnement deja enregistre sans le dechiffrer un par un."""
    return hashlib.sha256(endpoint.encode()).hexdigest()


def _cle_privee_vapid(valeur: str) -> str:
    """Accepte une cle PEM ou une cle brute base64url, comme le font les generateurs courants."""
    if "BEGIN" in valeur:
        return valeur
    rembourrage = "=" * (-len(valeur) % 4)
    return base64.urlsafe_b64encode(base64.urlsafe_b64decode(valeur + rembourrage)).decode()


def _envoyer(subscription: dict[str, Any], charge: str) -> None:
    settings = get_settings()
    webpush(
        subscription_info=subscription,
        data=charge,
        vapid_private_key=_cle_privee_vapid(settings.vapid_private_key or ""),
        vapid_claims={"sub": settings.vapid_subject},
        ttl=TTL_SECONDS,
    )


async def envoyer_notification(
    endpoint: str, p256dh: str, auth: str, titre: str, corps: str, url: str = "/"
) -> PushOutcome:
    """Envoie une notification a un appareil. Ne leve pas d'exception pour un abonnement expire:
    l'appelant recoit expired=True et supprime la ligne."""
    settings = get_settings()
    if not settings.push_enabled:
        raise ProviderNotConfigured(
            "Les notifications ne sont pas configurees (VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY)."
        )
    charge = json.dumps({"title": titre, "body": corps, "url": url}, ensure_ascii=False)
    subscription = {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}
    try:
        await asyncio.to_thread(_envoyer, subscription, charge)
    except WebPushException as exc:
        code = getattr(exc.response, "status_code", None)
        if code in (404, 410):
            return PushOutcome(delivered=False, expired=True, error="abonnement expire")
        raise ProviderFailure(f"Le service de notification a repondu {code or 'une erreur'}.") from exc
    except Exception as exc:  # cle mal formee, reseau coupe
        raise ProviderFailure(f"Envoi de notification impossible: {exc.__class__.__name__}.") from exc
    return PushOutcome(delivered=True)
