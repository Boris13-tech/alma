"""Planificateur de rappels: boucle asynchrone qui livre les rappels arrives a echeance."""
from __future__ import annotations

import asyncio
import contextlib
import logging

from sqlalchemy import select

from app.config import get_settings
from app.core.dates import next_occurrence
from app.core.logging import log_event
from app.core.time import utcnow
from app.db import SessionLocal
from app.models import AuditLog, Reminder, User
from app.providers.notifications.dispatcher import deliver

logger = logging.getLogger("alma.scheduler")


async def process_due_reminders() -> int:
    """Traite les rappels dus. Retourne le nombre de rappels livres."""
    delivered = 0
    async with SessionLocal() as session:
        rows = await session.execute(
            select(Reminder, User)
            .join(User, User.id == Reminder.user_id)
            .where(Reminder.status == "planifie", Reminder.trigger_at <= utcnow())
            .limit(100)
        )
        for reminder, user in rows.all():
            success, error = await deliver(session, reminder, user)
            if success:
                delivered += 1
                reminder.status = "envoye"
                reminder.sent_at = utcnow()
                if reminder.recurrence:
                    following = next_occurrence(reminder.recurrence, reminder.trigger_at)
                    if following:
                        session.add(Reminder(
                            user_id=reminder.user_id, task_id=reminder.task_id, message=reminder.message,
                            trigger_at=following, recurrence=reminder.recurrence, channel=reminder.channel,
                        ))
            session.add(AuditLog(user_id=user.id, action="reminder_delivery",
                                 status="success" if success else "failure", error=error))
        await session.commit()
    return delivered


async def scheduler_loop() -> None:
    interval = get_settings().scheduler_interval_seconds
    log_event(logger, "scheduler.started", interval_seconds=interval)
    while True:
        try:
            count = await process_due_reminders()
            if count:
                log_event(logger, "scheduler.tick", delivered=count)
        except Exception:  # pragma: no cover - la boucle ne doit jamais mourir
            logger.exception("scheduler.error")
        await asyncio.sleep(interval)


def start(loop_task: dict) -> None:
    loop_task["task"] = asyncio.create_task(scheduler_loop())


async def stop(loop_task: dict) -> None:
    task = loop_task.get("task")
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
