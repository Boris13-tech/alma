"""Selection du fournisseur de calendrier, pour un utilisateur donne.

L'ordre est volontairement celui-ci:

1. le compte que l'utilisateur a connecte lui-meme;
2. a defaut, le reglage global CALENDAR_PROVIDER (repli d'installation);
3. a defaut, le calendrier local, qui fonctionne toujours et sans configuration.

Deux utilisateurs peuvent donc utiliser des services differents sur la meme instance, et une
personne sans aucune connexion garde un agenda fonctionnel.
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import User
from app.providers.calendar.base import CalendarProvider
from app.providers.calendar.google import GoogleCalendarProvider
from app.providers.calendar.local import LocalCalendarProvider
from app.providers.calendar.microsoft import MicrosoftCalendarProvider
from app.providers.user_tokens import ContexteUtilisateur
from app.services import oauth_store


def _construire(nom: str, session: AsyncSession, user_id: str) -> CalendarProvider | None:
    contexte = ContexteUtilisateur(session=session, user_id=user_id)
    if nom in ("google",):
        return GoogleCalendarProvider(contexte)
    if nom in ("microsoft", "microsoft_graph"):
        return MicrosoftCalendarProvider(contexte)
    return None


async def get_calendar_provider_for_user(
    session: AsyncSession, user: User
) -> CalendarProvider:
    """Fournisseur a utiliser pour cet utilisateur precis."""
    for connexion in await oauth_store.list_connections(session, user.id):
        if connexion.connected:
            fournisseur = _construire(connexion.provider, session, user.id)
            if fournisseur is not None:
                return fournisseur

    fournisseur = _construire(get_settings().calendar_provider, session, user.id)
    return fournisseur or LocalCalendarProvider(session)
