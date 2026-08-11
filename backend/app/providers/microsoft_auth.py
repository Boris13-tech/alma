"""Obtention d'un jeton d'acces Microsoft Graph par refresh token (flux delegue).

Documentation: plateforme d'identites Microsoft, OAuth 2.0 refresh token grant.
Sans MS_CLIENT_ID / MS_CLIENT_SECRET / MS_REFRESH_TOKEN, l'appel echoue explicitement.
"""
from __future__ import annotations

import time

import httpx

from app.config import get_settings
from app.core.errors import ProviderFailure, ProviderNotConfigured

_cache: dict[str, tuple[str, float]] = {}
GRAPH_ROOT = "https://graph.microsoft.com/v1.0"


async def get_graph_token(scope: str = "https://graph.microsoft.com/.default") -> str:
    settings = get_settings()
    if not (settings.ms_client_id and settings.ms_client_secret and settings.ms_refresh_token):
        raise ProviderNotConfigured(
            "Microsoft Graph n'est pas configure (MS_CLIENT_ID, MS_CLIENT_SECRET, MS_REFRESH_TOKEN)."
        )
    cached = _cache.get(scope)
    if cached and cached[1] > time.time() + 60:
        return cached[0]
    tenant = settings.ms_tenant_id or "common"
    url = f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
    data = {
        "client_id": settings.ms_client_id,
        "client_secret": settings.ms_client_secret,
        "grant_type": "refresh_token",
        "refresh_token": settings.ms_refresh_token,
        "scope": scope,
    }
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(url, data=data)
    if response.status_code != 200:
        raise ProviderFailure(f"Echec d'authentification Microsoft ({response.status_code}).")
    payload = response.json()
    token = payload["access_token"]
    _cache[scope] = (token, time.time() + int(payload.get("expires_in", 3600)))
    return token
