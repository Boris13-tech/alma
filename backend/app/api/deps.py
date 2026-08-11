"""Dependances communes: utilisateur courant, limitation de debit."""
from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.security import decode_access_token
from app.db import get_session
from app.models import User

COOKIE_NAME = "alma_session"


def _extract_token(request: Request) -> str | None:
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.cookies.get(COOKIE_NAME)


async def get_current_user(
    request: Request, session: AsyncSession = Depends(get_session)
) -> User:
    token = _extract_token(request)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentification requise.")
    payload = decode_access_token(token)
    if not payload or not payload.get("sub"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expiree ou invalide.")
    user = (await session.execute(select(User).where(User.id == payload["sub"]))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Compte introuvable ou desactive.")
    return user


_buckets: dict[str, deque[float]] = defaultdict(deque)


def rate_limit(request: Request) -> None:
    """Fenetre glissante en memoire. Suffisant pour une instance; a remplacer par Redis en multi-instance."""
    settings = get_settings()
    key = request.client.host if request.client else "anonyme"
    now = time.monotonic()
    bucket = _buckets[key]
    while bucket and now - bucket[0] > settings.rate_limit_window_seconds:
        bucket.popleft()
    if len(bucket) >= settings.rate_limit_requests:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Trop de requetes, reessaie dans un instant.")
    bucket.append(now)


def reset_rate_limits() -> None:
    _buckets.clear()
