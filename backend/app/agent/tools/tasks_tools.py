"""Outils taches, rappels et plan du jour."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select

from app.agent.tools.base import Risk, ToolContext, ToolResult, clarify, fail, ok, schema_of, tool
from app.core.dates import parse_french_datetime, parse_iso, parse_recurrence
from app.core.time import ensure_utc, local_day_bounds, to_local, utcnow
from app.models import CalendarEvent, Reminder, ShoppingItem, StudySession, Task


def _resolve_datetime(ctx: ToolContext, value: str | None) -> Any:
    return parse_iso(value) or parse_french_datetime(value or "", ctx.user.timezone)


def _fmt(ctx: ToolContext, value: Any) -> str:
    return to_local(value, ctx.user.timezone).strftime("%d/%m a %H:%M") if value else "sans date"


@tool(
    name="create_task",
    description=(
        "Cree une tache pour l'utilisateur. Utilise une date ISO 8601 pour due_at "
        "si une echeance est donnee."
    ),
    parameters=schema_of(
        {
            "title": {"type": "string", "description": "Intitule court de la tache"},
            "due_at": {"type": "string", "description": "Echeance ISO 8601, ex 2026-08-12T18:00:00+02:00"},
            "priority": {"type": "string", "enum": ["basse", "normale", "haute"]},
            "category": {"type": "string"},
            "recurrence": {"type": "string", "description": "quotidien | hebdomadaire:lu | mensuel:15"},
            "notes": {"type": "string"},
        },
        ["title"],
    ),
    risk=Risk.LOW,
)
async def create_task(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    title = (args.get("title") or "").strip()
    if not title:
        return clarify("Quelle tache dois-je enregistrer ?")
    task = Task(
        user_id=ctx.user.id,
        title=title,
        due_at=_resolve_datetime(ctx, args.get("due_at")),
        priority=args.get("priority") or "normale",
        category=args.get("category") or "general",
        recurrence=parse_recurrence(args.get("recurrence")),
        notes=args.get("notes"),
    )
    ctx.session.add(task)
    await ctx.session.flush()
    return ok(f"Tache enregistree: {title} ({_fmt(ctx, task.due_at)}).", task_id=task.id, title=title)


@tool(
    name="list_tasks",
    description="Liste les taches de l'utilisateur pour une periode donnee.",
    parameters=schema_of(
        {"scope": {"type": "string", "enum": ["aujourdhui", "semaine", "en_retard", "toutes"]}},
        [],
    ),
    risk=Risk.LOW,
)
async def list_tasks(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    scope = args.get("scope") or "aujourdhui"
    now = utcnow()

    query = select(Task).where(
        Task.user_id == ctx.user.id,
    )

    if scope == "aujourdhui":
        start, end = local_day_bounds(now, ctx.user.timezone)
        query = query.where(
            Task.due_at >= start,
            Task.due_at < end,
        )
    elif scope == "semaine":
        start, _ = local_day_bounds(now, ctx.user.timezone)
        query = query.where(
            Task.due_at >= start,
            Task.due_at < start + timedelta(days=7),
        )
    elif scope == "en_retard":
        query = query.where(Task.due_at < now)
    elif scope != "toutes":
        return clarify("Quelle periode dois-je utiliser : aujourd'hui, semaine, en retard ou toutes ?")

    rows = list(
        (
            await ctx.session.execute(
                query.order_by(Task.due_at)
            )
        ).scalars().all()
    )

    data = {
        "tasks": [
            {
                "id": task.id,
                "title": task.title,
                "due_at": task.due_at.isoformat() if task.due_at else None,
                "status": task.status,
            }
            for task in rows
        ]
    }

    if not rows:
        return ok("Aucune tache trouvee.", **data)

    message = "; ".join(
        f"{_fmt(ctx, task.due_at)} {task.title}"
        if task.due_at
        else task.title
        for task in rows
    )

    return ok(message, **data)


@tool(
    name="update_task",
    description=(
        "Modifie une tache existante (titre, echeance, statut, priorite). "
        "Identifie la tache par id ou par titre."
    ),
    parameters=schema_of(
        {
            "task_id": {"type": "string"},
            "title_query": {"type": "string", "description": "Fragment du titre si l'id est inconnu"},
            "title": {"type": "string"},
            "due_at": {"type": "string"},
            "status": {"type": "string", "enum": ["a_faire", "faite", "annulee"]},
            "priority": {"type": "string", "enum": ["basse", "normale", "haute"]},
        },
        [],
    ),
    risk=Risk.MEDIUM,
)
async def update_task(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    task = await _find_task(ctx, args)
    if isinstance(task, ToolResult):
        return task
    if args.get("title"):
        task.title = args["title"]
    if args.get("due_at"):
        parsed = _resolve_datetime(ctx, args["due_at"])
        if parsed is None:
            return clarify("Je n'ai pas compris la nouvelle date. Peux-tu la preciser ?")
        task.due_at = parsed
    if args.get("status"):
        task.status = args["status"]
    if args.get("priority"):
        task.priority = args["priority"]
    await ctx.session.flush()
    return ok(f"Tache mise a jour: {task.title} ({_fmt(ctx, task.due_at)}).", task_id=task.id)


@tool(
    name="delete_task",
    description="Supprime definitivement une tache.",
    parameters=schema_of({"task_id": {"type": "string"}, "title_query": {"type": "string"}}, []),
    risk=Risk.HIGH,
)
async def delete_task(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    task = await _find_task(ctx, args)
    if isinstance(task, ToolResult):
        return task
    title = task.title
    await ctx.session.delete(task)
    await ctx.session.flush()
    return ok(f"Tache supprimee: {title}.")


async def _find_task(ctx: ToolContext, args: dict[str, Any]) -> Task | ToolResult:
    if args.get("task_id"):
        row = await ctx.session.execute(
            select(Task).where(Task.user_id == ctx.user.id, Task.id == args["task_id"])
        )
        task = row.scalar_one_or_none()
        return task or fail("Cette tache est introuvable.")
    query = args.get("title_query")
    if not query:
        return clarify("De quelle tache s'agit-il ?")
    rows = list(
        (
            await ctx.session.execute(
                select(Task).where(Task.user_id == ctx.user.id, Task.title.ilike(f"%{query}%"))
            )
        ).scalars().all()
    )
    if not rows:
        return fail(f"Aucune tache ne correspond a Â« {query} Â».")
    if len(rows) > 1:
        return clarify("Plusieurs taches correspondent: " + ", ".join(t.title for t in rows[:5]) + ". Laquelle ?")
    return rows[0]


@tool(
    name="create_reminder",
    description="Cree un rappel a une date et heure precises, eventuellement recurrent.",
    parameters=schema_of(
        {
            "message": {"type": "string"},
            "trigger_at": {"type": "string", "description": "Date ISO 8601 du declenchement"},
            "recurrence": {"type": "string", "description": "quotidien | hebdomadaire:lu | mensuel:15"},
            "channel": {"type": "string", "enum": ["in_app", "push", "email"]},
        },
        ["message", "trigger_at"],
    ),
    risk=Risk.LOW,
)
async def create_reminder(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    trigger = _resolve_datetime(ctx, args.get("trigger_at"))
    if trigger is None:
        return clarify("A quelle date et quelle heure veux-tu ce rappel ?")
    reminder = Reminder(
        user_id=ctx.user.id,
        message=(args.get("message") or "Rappel").strip(),
        trigger_at=trigger,
        recurrence=parse_recurrence(args.get("recurrence")),
        channel=args.get("channel") or "in_app",
    )
    ctx.session.add(reminder)
    await ctx.session.flush()
    return ok(f"Rappel programme: {reminder.message}, le {_fmt(ctx, trigger)}.", reminder_id=reminder.id)


@tool(
    name="get_daily_plan",
    description="Donne le programme d'une journee: evenements, taches, rappels, revisions, courses en attente.",
    parameters=schema_of(
        {"date": {"type": "string", "description": "Date ISO du jour souhaite, defaut aujourd'hui"}}, []
    ),
    risk=Risk.LOW,
)
async def get_daily_plan(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    day = _resolve_datetime(ctx, args.get("date")) or utcnow()
    start, end = local_day_bounds(day, ctx.user.timezone)
    events = list((await ctx.session.execute(
        select(CalendarEvent).where(CalendarEvent.user_id == ctx.user.id,
                                    CalendarEvent.start_at >= start, CalendarEvent.start_at < end)
        .order_by(CalendarEvent.start_at))).scalars().all())
    tasks = list((await ctx.session.execute(
        select(Task).where(
            Task.user_id == ctx.user.id,
            Task.due_at >= start,
            Task.due_at < end,
        ).order_by(Task.due_at))).scalars().all())
    reminders = list((await ctx.session.execute(
        select(Reminder).where(Reminder.user_id == ctx.user.id, Reminder.status == "planifie",
                               Reminder.trigger_at >= start, Reminder.trigger_at < end)
        .order_by(Reminder.trigger_at))).scalars().all())
    sessions = list((await ctx.session.execute(
        select(StudySession).where(StudySession.user_id == ctx.user.id,
                                   StudySession.start_at >= start, StudySession.start_at < end)
        .order_by(StudySession.start_at))).scalars().all())
    shopping = list((await ctx.session.execute(
        select(ShoppingItem).where(ShoppingItem.user_id == ctx.user.id,
                                   ShoppingItem.purchased.is_(False)))).scalars().all())

    data = {
        "date": ensure_utc(start).isoformat(),
        "events": [{"title": e.title, "start_at": e.start_at.isoformat(), "location": e.location} for e in events],
        "tasks": [{"title": t.title, "due_at": t.due_at.isoformat() if t.due_at else None} for t in tasks],
        "reminders": [{"message": r.message, "trigger_at": r.trigger_at.isoformat()} for r in reminders],
        "study_sessions": [{"topic": s.topic, "start_at": s.start_at.isoformat()} for s in sessions],
        "shopping_pending": len(shopping),
    }
    lines = []
    for e in events:
        lines.append(f"{_fmt(ctx, e.start_at)} {e.title}")
    for t in tasks:
        lines.append(f"{_fmt(ctx, t.due_at)} {t.title}")
    for r in reminders:
        lines.append(f"{_fmt(ctx, r.trigger_at)} {r.message}")
    for s in sessions:
        lines.append(f"{_fmt(ctx, s.start_at)} revision {s.topic}")
    message = "Rien de prevu ce jour-la." if not lines else "; ".join(sorted(lines))
    return ok(message, **data)