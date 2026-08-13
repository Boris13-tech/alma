"""Memoire, contacts et agenda: ecrans de controle direct pour l'utilisateur."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.tools.base import ToolContext
from app.agent.tools.tasks_tools import get_daily_plan
from app.api.deps import get_current_user
from app.core.errors import AlmaError
from app.core.time import ensure_utc, local_day_bounds, utcnow
from app.db import get_session
from app.models import Contact, MemoryItem, User
from app.providers.calendar.base import CalendarEventDTO
from app.providers.calendar.factory import get_calendar_provider_for_user
from app.schemas import ContactIn, ContactOut, EventIn, EventOut, MemoryIn, MemoryOut

router = APIRouter(tags=["personnel"])


@router.get("/memories", response_model=list[MemoryOut])
async def list_memories(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> list[MemoryItem]:
    rows = await session.execute(
        select(MemoryItem).where(MemoryItem.user_id == user.id).order_by(MemoryItem.category, MemoryItem.key)
    )
    return list(rows.scalars().all())


@router.post("/memories", response_model=MemoryOut, status_code=status.HTTP_201_CREATED)
async def create_memory(
    payload: MemoryIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MemoryItem:
    row = await session.execute(
        select(MemoryItem).where(MemoryItem.user_id == user.id, MemoryItem.key == payload.key.lower())
    )
    item = row.scalar_one_or_none()
    if item:
        item.value = payload.value
        item.category = payload.category
    else:
        item = MemoryItem(user_id=user.id, key=payload.key.lower(), value=payload.value,
                          category=payload.category, source="utilisateur")
        session.add(item)
    await session.commit()
    return item


@router.delete("/memories/{memory_id}", status_code=status.HTTP_204_NO_CONTENT,
               response_class=Response, response_model=None)
async def delete_memory(
    memory_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    row = await session.execute(
        select(MemoryItem).where(MemoryItem.user_id == user.id, MemoryItem.id == memory_id)
    )
    item = row.scalar_one_or_none()
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Souvenir introuvable.")
    await session.delete(item)
    await session.commit()


@router.get("/contacts", response_model=list[ContactOut])
async def list_contacts(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> list[Contact]:
    rows = await session.execute(select(Contact).where(Contact.user_id == user.id).order_by(Contact.alias))
    return list(rows.scalars().all())


@router.post("/contacts", response_model=ContactOut, status_code=status.HTTP_201_CREATED)
async def create_contact(
    payload: ContactIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Contact:
    contact = Contact(
        user_id=user.id, alias=payload.alias, full_name=payload.full_name, phone=payload.phone,
        email=payload.email, preferred_channel=payload.preferred_channel,
    )
    session.add(contact)
    await session.commit()
    return contact


@router.delete("/contacts/{contact_id}", status_code=status.HTTP_204_NO_CONTENT,
               response_class=Response, response_model=None)
async def delete_contact(
    contact_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    row = await session.execute(select(Contact).where(Contact.user_id == user.id, Contact.id == contact_id))
    contact = row.scalar_one_or_none()
    if contact is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Contact introuvable.")
    await session.delete(contact)
    await session.commit()


@router.get("/calendar/events", response_model=list[EventOut])
async def list_events(
    days: int = 7,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[EventOut]:
    start, _ = local_day_bounds(utcnow(), user.timezone)
    provider = await get_calendar_provider_for_user(session, user)
    try:
        events = await provider.list_events(user.id, start, start + timedelta(days=days))
    except AlmaError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return [EventOut(id=e.id, title=e.title, start_at=e.start_at, end_at=e.end_at, location=e.location)
            for e in events]


@router.post("/calendar/events", response_model=EventOut, status_code=status.HTTP_201_CREATED)
async def create_event(
    payload: EventIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> EventOut:
    start = ensure_utc(payload.start_at)
    provider = await get_calendar_provider_for_user(session, user)
    try:
        created = await provider.create_event(
            user.id,
            CalendarEventDTO(id="", title=payload.title, start_at=start,
                             end_at=start + timedelta(minutes=payload.duration_minutes),
                             location=payload.location),
        )
    except AlmaError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    await session.commit()
    return EventOut(id=created.id, title=created.title, start_at=created.start_at,
                    end_at=created.end_at, location=created.location)


@router.get("/plan/today")
async def plan_today(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> dict:
    result = await get_daily_plan(ToolContext(session=session, user=user), {})
    return {"summary": result.message, **result.data}
