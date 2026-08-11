"""Calendrier local stocke en base. Fournisseur par defaut, toujours disponible."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ProviderFailure
from app.core.time import ensure_utc
from app.models import CalendarEvent
from app.providers.calendar.base import CalendarEventDTO


class LocalCalendarProvider:
    name = "local"

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_events(self, user_id: str, start: datetime, end: datetime) -> list[CalendarEventDTO]:
        rows = await self.session.execute(
            select(CalendarEvent)
            .where(CalendarEvent.user_id == user_id, CalendarEvent.start_at >= ensure_utc(start),
                   CalendarEvent.start_at < ensure_utc(end))
            .order_by(CalendarEvent.start_at)
        )
        return [
            CalendarEventDTO(e.id, e.title, ensure_utc(e.start_at), ensure_utc(e.end_at), e.location, e.description)
            for e in rows.scalars().all()
        ]

    async def create_event(self, user_id: str, event: CalendarEventDTO) -> CalendarEventDTO:
        row = CalendarEvent(
            user_id=user_id, provider=self.name, title=event.title,
            start_at=event.start_at, end_at=event.end_at,
            location=event.location, description=event.description,
        )
        self.session.add(row)
        await self.session.flush()
        return CalendarEventDTO(row.id, row.title, ensure_utc(row.start_at), ensure_utc(row.end_at),
                                row.location, row.description)

    async def _get(self, user_id: str, event_id: str) -> CalendarEvent:
        row = await self.session.execute(
            select(CalendarEvent).where(CalendarEvent.user_id == user_id, CalendarEvent.id == event_id)
        )
        event = row.scalar_one_or_none()
        if event is None:
            raise ProviderFailure("Evenement introuvable.")
        return event

    async def update_event(self, user_id: str, event_id: str, changes: dict) -> CalendarEventDTO:
        event = await self._get(user_id, event_id)
        for field in ("title", "start_at", "end_at", "location", "description"):
            if changes.get(field) is not None:
                setattr(event, field, changes[field])
        await self.session.flush()
        return CalendarEventDTO(event.id, event.title, ensure_utc(event.start_at), ensure_utc(event.end_at),
                                event.location, event.description)

    async def delete_event(self, user_id: str, event_id: str) -> None:
        event = await self._get(user_id, event_id)
        await self.session.delete(event)
        await self.session.flush()
