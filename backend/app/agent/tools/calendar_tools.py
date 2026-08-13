"""Outils calendrier, bases sur l'abstraction CalendarProvider."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from app.agent.tools.base import Risk, ToolContext, ToolResult, clarify, fail, ok, schema_of, tool
from app.core.dates import parse_french_datetime, parse_iso
from app.core.errors import AlmaError
from app.core.time import local_day_bounds, to_local, utcnow
from app.providers.calendar.base import CalendarEventDTO
from app.providers.calendar.factory import get_calendar_provider_for_user


def _resolve(ctx: ToolContext, value: str | None):
    return parse_iso(value) or parse_french_datetime(value or "", ctx.user.timezone)




async def _trouver_evenement(ctx: ToolContext, args: dict[str, Any]):
    """Resout un evenement a partir de ce qu'une personne peut reellement dire: un bout de titre,
    un jour, une heure. L'identifiant technique reste accepte quand l'agent l'a deja en main."""
    if args.get("event_id"):
        return args["event_id"], None

    requete = (args.get("query") or "").strip().lower()
    reference = _resolve(ctx, args.get("day")) or utcnow()
    debut, _ = local_day_bounds(reference, ctx.user.timezone)
    fenetre = int(args.get("days") or (1 if args.get("day") else 14))
    provider = await get_calendar_provider_for_user(ctx.session, ctx.user)
    try:
        evenements = await provider.list_events(ctx.user.id, debut, debut + timedelta(days=fenetre))
    except AlmaError as exc:
        return None, fail(f"Je n'ai pas pu lire le calendrier: {exc}")

    heure_visee = _resolve(ctx, args.get("time") or args.get("query"))
    candidats = evenements
    if requete:
        par_titre = [e for e in evenements if requete in e.title.lower()]
        if par_titre:
            candidats = par_titre
        elif heure_visee is None:
            return None, fail(f"Je ne trouve aucun rendez-vous qui corresponde a « {requete} ».")
    if heure_visee is not None and len(candidats) > 1:
        par_heure = [
            e for e in candidats
            if to_local(e.start_at, ctx.user.timezone).strftime("%H:%M")
            == to_local(heure_visee, ctx.user.timezone).strftime("%H:%M")
        ]
        if par_heure:
            candidats = par_heure

    if not candidats:
        return None, fail("Je ne trouve aucun rendez-vous correspondant.")
    if len(candidats) > 1:
        liste = ", ".join(
            f"{e.title} le {to_local(e.start_at, ctx.user.timezone).strftime('%d/%m a %H:%M')}"
            for e in candidats[:5]
        )
        return None, clarify(f"Plusieurs rendez-vous correspondent: {liste}. Lequel ?")
    return candidats[0].id, None


@tool(
    name="find_calendar_event",
    description=(
        "Retrouve un rendez-vous a partir d'une description parlee: un mot du titre, un jour, "
        "une heure. A utiliser avant de deplacer ou de supprimer un rendez-vous."
    ),
    parameters=schema_of(
        {
            "query": {"type": "string", "description": "Fragment du titre, ex 'dentiste'"},
            "day": {"type": "string", "description": "Jour vise, ISO ou expression francaise"},
            "time": {"type": "string", "description": "Heure visee, ex '15h'"},
            "days": {"type": "integer", "description": "Fenetre de recherche en jours, defaut 14"},
        },
        [],
    ),
    risk=Risk.LOW,
)
async def find_calendar_event(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    identifiant, probleme = await _trouver_evenement(ctx, args)
    if probleme is not None:
        return probleme
    provider = await get_calendar_provider_for_user(ctx.session, ctx.user)
    reference = _resolve(ctx, args.get("day")) or utcnow()
    debut, _ = local_day_bounds(reference, ctx.user.timezone)
    evenements = await provider.list_events(
        ctx.user.id, debut, debut + timedelta(days=int(args.get("days") or 14))
    )
    trouve = next((e for e in evenements if e.id == identifiant), None)
    if trouve is None:
        return fail("Je ne retrouve plus ce rendez-vous.")
    local = to_local(trouve.start_at, ctx.user.timezone)
    return ok(
        f"{trouve.title}, le {local.strftime('%d/%m a %H:%M')}.",
        event_id=trouve.id, title=trouve.title, start_at=trouve.start_at.isoformat(),
    )


@tool(
    name="get_calendar_events",
    description="Liste les evenements du calendrier entre deux dates.",
    parameters=schema_of(
        {
            "start": {"type": "string", "description": "Date ISO de debut, defaut aujourd'hui"},
            "days": {"type": "integer", "description": "Nombre de jours, defaut 1"},
        },
        [],
    ),
    risk=Risk.LOW,
)
async def get_calendar_events(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    reference = _resolve(ctx, args.get("start")) or utcnow()
    start, _ = local_day_bounds(reference, ctx.user.timezone)
    end = start + timedelta(days=int(args.get("days") or 1))
    provider = await get_calendar_provider_for_user(ctx.session, ctx.user)
    try:
        events = await provider.list_events(ctx.user.id, start, end)
    except AlmaError as exc:
        return fail(f"Je n'ai pas pu lire le calendrier: {exc}")
    if not events:
        return ok("Aucun evenement sur cette periode.", events=[])
    lines = [f"{to_local(e.start_at, ctx.user.timezone).strftime('%d/%m %H:%M')} {e.title}" for e in events]
    return ok(
        "; ".join(lines),
        events=[{"id": e.id, "title": e.title, "start_at": e.start_at.isoformat(),
                 "end_at": e.end_at.isoformat(), "location": e.location} for e in events],
    )


@tool(
    name="create_calendar_event",
    description="Cree un evenement dans le calendrier.",
    parameters=schema_of(
        {
            "title": {"type": "string"},
            "start_at": {"type": "string", "description": "Date ISO de debut"},
            "duration_minutes": {"type": "integer"},
            "location": {"type": "string"},
            "description": {"type": "string"},
        },
        ["title", "start_at"],
    ),
    risk=Risk.LOW,
)
async def create_calendar_event(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    start = _resolve(ctx, args.get("start_at"))
    if start is None:
        return clarify("A quelle date et quelle heure veux-tu ce rendez-vous ?")
    duration = int(args.get("duration_minutes") or 60)
    provider = await get_calendar_provider_for_user(ctx.session, ctx.user)
    dto = CalendarEventDTO(
        id="", title=(args.get("title") or "Rendez-vous").strip(), start_at=start,
        end_at=start + timedelta(minutes=duration), location=args.get("location"),
        description=args.get("description"),
    )
    try:
        created = await provider.create_event(ctx.user.id, dto)
    except AlmaError as exc:
        return fail(f"Je n'ai pas pu creer l'evenement: {exc}")
    local = to_local(created.start_at, ctx.user.timezone)
    return ok(f"Rendez-vous ajoute: {created.title} le {local.strftime('%d/%m a %H:%M')}.", event_id=created.id)


@tool(
    name="update_calendar_event",
    description="Deplace ou renomme un evenement existant. Utilise get_calendar_events pour obtenir son id.",
    parameters=schema_of(
        {
            "event_id": {"type": "string"},
            "query": {"type": "string", "description": "Fragment du titre si l'identifiant est inconnu"},
            "day": {"type": "string", "description": "Jour du rendez-vous a modifier"},
            "time": {"type": "string", "description": "Heure actuelle du rendez-vous, ex '15h'"},
            "title": {"type": "string"},
            "start_at": {"type": "string"},
            "duration_minutes": {"type": "integer"},
        },
        [],
    ),
    risk=Risk.MEDIUM,
)
async def update_calendar_event(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    changes: dict[str, Any] = {}
    if args.get("title"):
        changes["title"] = args["title"]
    start = _resolve(ctx, args.get("start_at")) if args.get("start_at") else None
    if start:
        changes["start_at"] = start
        changes["end_at"] = start + timedelta(minutes=int(args.get("duration_minutes") or 60))
    if not changes:
        return clarify("Que dois-je modifier sur ce rendez-vous ?")
    identifiant, probleme = await _trouver_evenement(ctx, args)
    if probleme is not None:
        return probleme
    provider = await get_calendar_provider_for_user(ctx.session, ctx.user)
    try:
        updated = await provider.update_event(ctx.user.id, identifiant, changes)
    except AlmaError as exc:
        return fail(f"Je n'ai pas pu modifier l'evenement: {exc}")
    local = to_local(updated.start_at, ctx.user.timezone)
    return ok(f"Rendez-vous mis a jour: {updated.title} le {local.strftime('%d/%m a %H:%M')}.")


@tool(
    name="delete_calendar_event",
    description="Supprime un evenement du calendrier.",
    parameters=schema_of(
        {
            "event_id": {"type": "string"},
            "query": {"type": "string"},
            "day": {"type": "string"},
            "time": {"type": "string"},
        },
        [],
    ),
    risk=Risk.HIGH,
)
async def delete_calendar_event(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    identifiant, probleme = await _trouver_evenement(ctx, args)
    if probleme is not None:
        return probleme
    provider = await get_calendar_provider_for_user(ctx.session, ctx.user)
    try:
        await provider.delete_event(ctx.user.id, identifiant)
    except AlmaError as exc:
        return fail(f"Je n'ai pas pu supprimer l'evenement: {exc}")
    return ok("Evenement supprime.")
