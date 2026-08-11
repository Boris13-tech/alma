"""Abstraction calendrier: le meme contrat pour le calendrier local, Microsoft et Google."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass
class CalendarEventDTO:
    id: str
    title: str
    start_at: datetime
    end_at: datetime
    location: str | None = None
    description: str | None = None


class CalendarProvider(Protocol):
    name: str

    async def list_events(self, user_id: str, start: datetime, end: datetime) -> list[CalendarEventDTO]: ...

    async def create_event(self, user_id: str, event: CalendarEventDTO) -> CalendarEventDTO: ...

    async def update_event(self, user_id: str, event_id: str, changes: dict) -> CalendarEventDTO: ...

    async def delete_event(self, user_id: str, event_id: str) -> None: ...
