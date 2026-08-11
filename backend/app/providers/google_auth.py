"""Obtention d'un jeton d'acces Google par refresh token (OAuth 2.0)."""
from __future__ import annotations

import time

import httpx

from app.config import get_settings
from app.core.errors import ProviderFailure, ProviderNotConfigured

_cache: tuple[str, float] | None = None


async def get_google_token() -> str:
    global _cache
    settings = get_settings()
    if not (settings.google_client_id and settings.google_client_secret and settings.google_refresh_token):
        raise ProviderNotConfigured(
            "Google n'est pas configure (GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN)."
        )
    if _cache and _cache[1] > time.time() + 60:
        return _cache[0]
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "refresh_token": settings.google_refresh_token,
                "grant_type": "refresh_token",
            },
        )
    if response.status_code != 200:
        raise ProviderFailure(f"Echec d'authentification Google ({response.status_code}).")
    payload = response.json()
    _cache = (payload["access_token"], time.time() + int(payload.get("expires_in", 3600)))
    return _cache[0]
