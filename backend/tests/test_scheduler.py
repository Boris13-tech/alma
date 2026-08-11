"""Livraison des rappels et regeneration des rappels recurrents."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.core.time import utcnow
from app.db import SessionLocal
from app.models import Reminder
from app.scheduler import process_due_reminders
from tests.conftest import create_user


async def _add_reminder(user_id: str, **kwargs) -> str:
    async with SessionLocal() as db:
        reminder = Reminder(user_id=user_id, message="Prendre le traitement", **kwargs)
        db.add(reminder)
        await db.commit()
        return reminder.id


async def test_un_rappel_du_est_livre_une_seule_fois():
    user = await create_user()
    await _add_reminder(user.id, trigger_at=utcnow() - timedelta(minutes=1))
    assert await process_due_reminders() == 1
    assert await process_due_reminders() == 0

    async with SessionLocal() as db:
        reminder = (await db.execute(select(Reminder))).scalars().first()
    assert reminder.status == "envoye"
    assert reminder.sent_at is not None


async def test_un_rappel_futur_nest_pas_livre():
    user = await create_user()
    await _add_reminder(user.id, trigger_at=utcnow() + timedelta(hours=2))
    assert await process_due_reminders() == 0


async def test_un_rappel_recurrent_reprogramme_la_suite():
    user = await create_user()
    await _add_reminder(user.id, trigger_at=utcnow() - timedelta(minutes=1), recurrence="hebdomadaire:lu")
    await process_due_reminders()

    async with SessionLocal() as db:
        rows = list((await db.execute(select(Reminder).order_by(Reminder.trigger_at))).scalars().all())
    assert len(rows) == 2
    assert rows[1].status == "planifie"
    assert (rows[1].trigger_at - rows[0].trigger_at).days == 7


async def test_un_rappel_email_echoue_proprement_sans_fournisseur():
    user = await create_user()
    await _add_reminder(user.id, trigger_at=utcnow() - timedelta(minutes=1), channel="email")
    assert await process_due_reminders() == 0

    async with SessionLocal() as db:
        reminder = (await db.execute(select(Reminder))).scalars().first()
    assert reminder.status == "planifie"
