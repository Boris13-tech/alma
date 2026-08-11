"""Outils d'organisation des etudes (planification, pas d'assistance a l'enquete)."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select

from app.agent.tools.base import Risk, ToolContext, ToolResult, clarify, ok, schema_of, tool
from app.core.dates import parse_french_datetime, parse_iso
from app.core.time import ensure_utc, to_local, utcnow
from app.models import Exam, StudySession, Subject


async def _get_or_create_subject(ctx: ToolContext, name: str | None) -> Subject | None:
    if not name:
        return None
    row = await ctx.session.execute(
        select(Subject).where(Subject.user_id == ctx.user.id, Subject.name.ilike(name.strip()))
    )
    subject = row.scalar_one_or_none()
    if subject is None:
        subject = Subject(user_id=ctx.user.id, name=name.strip())
        ctx.session.add(subject)
        await ctx.session.flush()
    return subject


@tool(
    name="create_study_session",
    description="Planifie une session de revision.",
    parameters=schema_of(
        {
            "subject": {"type": "string"},
            "topic": {"type": "string"},
            "start_at": {"type": "string", "description": "Date ISO du debut"},
            "duration_minutes": {"type": "integer"},
        },
        ["start_at"],
    ),
    risk=Risk.LOW,
)
async def create_study_session(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    start = parse_iso(args.get("start_at")) or parse_french_datetime(args.get("start_at") or "", ctx.user.timezone)
    if start is None:
        return clarify("Quand veux-tu placer cette session de revision ?")
    subject = await _get_or_create_subject(ctx, args.get("subject"))
    duration = int(args.get("duration_minutes") or 90)
    session = StudySession(
        user_id=ctx.user.id,
        subject_id=subject.id if subject else None,
        topic=args.get("topic") or (subject.name if subject else "Revision"),
        start_at=start,
        end_at=start + timedelta(minutes=duration),
    )
    ctx.session.add(session)
    await ctx.session.flush()
    local = to_local(start, ctx.user.timezone)
    return ok(f"Revision planifiee: {session.topic} le {local.strftime('%d/%m a %H:%M')} ({duration} min).",
              session_id=session.id)


@tool(
    name="plan_study_week",
    description="Repartit automatiquement des sessions de revision jusqu'a la date d'un examen.",
    parameters=schema_of(
        {
            "subject": {"type": "string"},
            "exam_date": {"type": "string", "description": "Date ISO de l'examen"},
            "sessions_per_week": {"type": "integer"},
            "session_minutes": {"type": "integer"},
            "preferred_hour": {"type": "integer", "description": "Heure locale de debut, defaut 18"},
        },
        ["subject", "exam_date"],
    ),
    risk=Risk.LOW,
)
async def plan_study_week(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    exam_date = parse_iso(args.get("exam_date")) or parse_french_datetime(
        args.get("exam_date") or "", ctx.user.timezone
    )
    if exam_date is None:
        return clarify("Quelle est la date de l'examen ?")
    subject = await _get_or_create_subject(ctx, args.get("subject"))
    ctx.session.add(Exam(user_id=ctx.user.id, subject_id=subject.id if subject else None,
                         title=f"Examen {subject.name if subject else ''}".strip(), exam_date=exam_date))
    per_week = max(1, min(int(args.get("sessions_per_week") or 4), 14))
    minutes = int(args.get("session_minutes") or 90)
    hour = int(args.get("preferred_hour") or 18)
    now_local = to_local(utcnow(), ctx.user.timezone)
    exam_local = to_local(exam_date, ctx.user.timezone)
    days_left = max(1, (exam_local.date() - now_local.date()).days)
    step = max(1, round(7 / per_week))
    created = []
    day_offset = 1
    while day_offset < days_left:
        start_local = (now_local + timedelta(days=day_offset)).replace(
            hour=hour, minute=0, second=0, microsecond=0
        )
        session = StudySession(
            user_id=ctx.user.id,
            subject_id=subject.id if subject else None,
            topic=f"Revision {subject.name}" if subject else "Revision",
            start_at=ensure_utc(start_local),
            end_at=ensure_utc(start_local + timedelta(minutes=minutes)),
        )
        ctx.session.add(session)
        created.append(start_local.strftime("%a %d/%m %H:%M"))
        day_offset += step
    await ctx.session.flush()
    if not created:
        return ok("L'examen est trop proche pour planifier des sessions supplementaires.", sessions=[])
    return ok(f"{len(created)} sessions planifiees: " + ", ".join(created) + ".", sessions=created)


@tool(
    name="list_study_sessions",
    description="Liste les sessions de revision a venir et le temps total planifie.",
    parameters=schema_of({"days": {"type": "integer", "description": "Fenetre en jours, defaut 7"}}, []),
    risk=Risk.LOW,
)
async def list_study_sessions(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    days = int(args.get("days") or 7)
    now = utcnow()
    rows = list((await ctx.session.execute(
        select(StudySession).where(StudySession.user_id == ctx.user.id, StudySession.start_at >= now,
                                   StudySession.start_at < now + timedelta(days=days))
        .order_by(StudySession.start_at))).scalars().all())
    total_minutes = sum(int((s.end_at - s.start_at).total_seconds() // 60) for s in rows)
    items = [{"topic": s.topic, "start_at": s.start_at.isoformat(), "end_at": s.end_at.isoformat()} for s in rows]
    if not rows:
        return ok("Aucune session de revision planifiee.", sessions=[], total_minutes=0)
    return ok(f"{len(rows)} sessions planifiees, soit {total_minutes // 60}h{total_minutes % 60:02d} au total.",
              sessions=items, total_minutes=total_minutes)
