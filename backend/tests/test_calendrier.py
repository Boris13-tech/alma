"""Outils agenda: lecture, creation, recherche parlee, deplacement, suppression.

Le calendrier local est le fournisseur par defaut et sert de repli quand aucun compte externe
n'est connecte; c'est lui qui est exerce ici.
"""
from __future__ import annotations

from datetime import timedelta

from app.agent.tools.base import ToolContext
from app.agent.tools.calendar_tools import (
    create_calendar_event,
    delete_calendar_event,
    find_calendar_event,
    get_calendar_events,
    update_calendar_event,
)
from app.core.time import to_local, utcnow
from tests.conftest import create_user


async def _ctx(session) -> ToolContext:
    return ToolContext(session=session, user=await create_user(), request_id="test")


def _dans(heures: int) -> str:
    return (utcnow() + timedelta(hours=heures)).replace(minute=0, second=0, microsecond=0).isoformat()


async def test_creer_puis_lire_un_rendez_vous(session):
    ctx = await _ctx(session)
    cree = await create_calendar_event(ctx, {"title": "Dentiste", "start_at": _dans(3),
                                             "duration_minutes": 45, "location": "Cabinet Martin"})
    assert cree.status == "success"

    listes = await get_calendar_events(ctx, {"days": 2})
    assert listes.data["events"][0]["title"] == "Dentiste"
    assert listes.data["events"][0]["location"] == "Cabinet Martin"


async def test_retrouver_un_rendez_vous_par_un_mot_du_titre(session):
    ctx = await _ctx(session)
    await create_calendar_event(ctx, {"title": "Dentiste", "start_at": _dans(4)})
    await create_calendar_event(ctx, {"title": "Courses au marche", "start_at": _dans(6)})

    trouve = await find_calendar_event(ctx, {"query": "dentiste"})
    assert trouve.status == "success"
    assert trouve.data["title"] == "Dentiste"


async def test_un_titre_inconnu_ne_renvoie_pas_un_rendez_vous_au_hasard(session):
    ctx = await _ctx(session)
    await create_calendar_event(ctx, {"title": "Dentiste", "start_at": _dans(4)})

    resultat = await find_calendar_event(ctx, {"query": "notaire"})
    assert resultat.status == "failure"
    assert "notaire" in resultat.message


async def test_plusieurs_correspondances_donnent_une_question(session):
    ctx = await _ctx(session)
    await create_calendar_event(ctx, {"title": "Reunion equipe", "start_at": _dans(3)})
    await create_calendar_event(ctx, {"title": "Reunion parents", "start_at": _dans(5)})

    resultat = await find_calendar_event(ctx, {"query": "reunion"})
    assert resultat.status == "needs_clarification"
    assert "Reunion equipe" in resultat.message


async def test_deplacer_un_rendez_vous_sans_connaitre_son_identifiant(session):
    """« Deplace mon rendez-vous chez le dentiste a 16h » doit suffire."""
    ctx = await _ctx(session)
    await create_calendar_event(ctx, {"title": "Dentiste", "start_at": _dans(3)})

    nouvelle_heure = (utcnow() + timedelta(hours=8)).replace(minute=0, second=0, microsecond=0)
    deplace = await update_calendar_event(ctx, {"query": "dentiste", "start_at": nouvelle_heure.isoformat()})
    assert deplace.status == "success"

    evenements = (await get_calendar_events(ctx, {"days": 2})).data["events"]
    assert len(evenements) == 1
    attendu = to_local(nouvelle_heure, ctx.user.timezone).strftime("%H:%M")
    assert to_local(
        __import__("datetime").datetime.fromisoformat(evenements[0]["start_at"]), ctx.user.timezone
    ).strftime("%H:%M") == attendu


async def test_supprimer_un_rendez_vous_par_description(session):
    ctx = await _ctx(session)
    await create_calendar_event(ctx, {"title": "Dentiste", "start_at": _dans(3)})

    supprime = await delete_calendar_event(ctx, {"query": "dentiste"})
    assert supprime.status == "success"
    assert (await get_calendar_events(ctx, {"days": 2})).data["events"] == []


async def test_supprimer_un_rendez_vous_inexistant_echoue_proprement(session):
    ctx = await _ctx(session)
    resultat = await delete_calendar_event(ctx, {"query": "dentiste"})
    assert resultat.status == "failure"


async def test_une_date_incomprehensible_donne_une_question(session):
    ctx = await _ctx(session)
    resultat = await create_calendar_event(ctx, {"title": "Dentiste", "start_at": "un de ces jours"})
    assert resultat.status == "needs_clarification"


async def test_lagenda_dun_utilisateur_nest_pas_visible_par_un_autre(session):
    ctx_a = await _ctx(session)
    ctx_b = ToolContext(session=session, user=await create_user("autre@example.com"), request_id="test")

    await create_calendar_event(ctx_a, {"title": "Dentiste", "start_at": _dans(3)})
    assert (await get_calendar_events(ctx_b, {"days": 2})).data["events"] == []
    assert (await delete_calendar_event(ctx_b, {"query": "dentiste"})).status == "failure"
