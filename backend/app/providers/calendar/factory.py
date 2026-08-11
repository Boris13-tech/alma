"""Selection du fournisseur de calendrier."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.providers.calendar.base import CalendarProvider
from app.providers.calendar.google import GoogleCalendarProvider
from app.providers.calendar.local import LocalCalendarProvider
from app.providers.calendar.microsoft import MicrosoftCalendarProvider


def get_calendar_provider(session: AsyncSession) -> CalendarProvider:
    provider = get_settings().calendar_provider
    if provider == "microsoft_graph":
        return MicrosoftCalendarProvider()
    if provider == "google":
        return GoogleCalendarProvider()
    return LocalCalendarProvider(session)
