"""Outils calendrier, bases sur l'abstraction CalendarProvider."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from app.agent.tools.base import Risk, ToolContext, ToolResult, clarify, fail, ok, schema_of, tool
from app.core.dates import parse_french_datetime, parse_iso
from app.core.errors import AlmaError
from app.core.time import local_day_bounds, to_local, utcnow
from app.providers.calendar.base import CalendarEventDTO
from app.providers.calendar.factory import get_calendar_provider


def _resolve(ctx: ToolContext, value: str | None):
    return parse_iso(value) or parse_french_datetime(value or "", ctx.user.timezone)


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
    provider = get_calendar_provider(ctx.session)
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
    provider = get_calendar_provider(ctx.session)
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
            "title": {"type": "string"},
            "start_at": {"type": "string"},
            "duration_minutes": {"type": "integer"},
        },
        ["event_id"],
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
    provider = get_calendar_provider(ctx.session)
    try:
        updated = await provider.update_event(ctx.user.id, args["event_id"], changes)
    except AlmaError as exc:
        return fail(f"Je n'ai pas pu modifier l'evenement: {exc}")
    local = to_local(updated.start_at, ctx.user.timezone)
    return ok(f"Rendez-vous mis a jour: {updated.title} le {local.strftime('%d/%m a %H:%M')}.")


@tool(
    name="delete_calendar_event",
    description="Supprime un evenement du calendrier.",
    parameters=schema_of({"event_id": {"type": "string"}}, ["event_id"]),
    risk=Risk.HIGH,
)
async def delete_calendar_event(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    provider = get_calendar_provider(ctx.session)
    try:
        await provider.delete_event(ctx.user.id, args["event_id"])
    except AlmaError as exc:
        return fail(f"Je n'ai pas pu supprimer l'evenement: {exc}")
    return ok("Evenement supprime.")
