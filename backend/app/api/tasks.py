"""Taches et rappels: acces direct depuis l'interface, sans passer par l'agent."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.time import ensure_utc, utcnow
from app.db import get_session
from app.models import Reminder, Task, User
from app.schemas import ReminderOut, TaskIn, TaskOut, TaskUpdate

router = APIRouter(tags=["taches"])


@router.get("/tasks", response_model=list[TaskOut])
async def list_tasks(
    scope: str = "toutes",
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[Task]:
    query = select(Task).where(Task.user_id == user.id)
    if scope == "a_faire":
        query = query.where(Task.status == "a_faire")
    rows = await session.execute(query.order_by(Task.due_at.is_(None), Task.due_at))
    return list(rows.scalars().all())


@router.post("/tasks", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(
    payload: TaskIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Task:
    task = Task(
        user_id=user.id, title=payload.title, notes=payload.notes, priority=payload.priority,
        category=payload.category, due_at=ensure_utc(payload.due_at) if payload.due_at else None,
    )
    session.add(task)
    await session.commit()
    return task


@router.patch("/tasks/{task_id}", response_model=TaskOut)
async def update_task(
    task_id: str,
    payload: TaskUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Task:
    row = await session.execute(select(Task).where(Task.user_id == user.id, Task.id == task_id))
    task = row.scalar_one_or_none()
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tache introuvable.")
    data = payload.model_dump(exclude_none=True)
    if "due_at" in data:
        data["due_at"] = ensure_utc(data["due_at"])
    for field, value in data.items():
        setattr(task, field, value)
    await session.commit()
    return task


@router.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT,
               response_class=Response, response_model=None)
async def delete_task(
    task_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    row = await session.execute(select(Task).where(Task.user_id == user.id, Task.id == task_id))
    task = row.scalar_one_or_none()
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tache introuvable.")
    await session.delete(task)
    await session.commit()


@router.get("/reminders", response_model=list[ReminderOut])
async def list_reminders(
    horizon_days: int = 7,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[Reminder]:
    now = utcnow()
    rows = await session.execute(
        select(Reminder).where(
            Reminder.user_id == user.id,
            Reminder.trigger_at < now + timedelta(days=horizon_days),
        ).order_by(Reminder.trigger_at)
    )
    return list(rows.scalars().all())
