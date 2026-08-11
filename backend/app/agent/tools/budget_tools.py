"""Outils de suivi des depenses."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select

from app.agent.tools.base import Risk, ToolContext, ToolResult, clarify, ok, schema_of, tool
from app.core.dates import parse_french_datetime, parse_iso
from app.core.time import local_day_bounds, utcnow
from app.models import Budget, Expense

_PERIODS = {"jour": 1, "semaine": 7, "mois": 30, "annee": 365}


@tool(
    name="record_expense",
    description="Enregistre une depense.",
    parameters=schema_of(
        {
            "amount": {"type": "number", "description": "Montant dans la devise indiquee"},
            "currency": {"type": "string", "description": "Code ISO, defaut EUR"},
            "category": {"type": "string", "description": "nourriture, transport, sante, loisirs, divers..."},
            "label": {"type": "string"},
            "occurred_at": {"type": "string", "description": "Date ISO, defaut maintenant"},
        },
        ["amount"],
    ),
    risk=Risk.LOW,
)
async def record_expense(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    try:
        amount = float(args.get("amount"))
    except (TypeError, ValueError):
        return clarify("Quel montant dois-je enregistrer ?")
    if amount <= 0:
        return clarify("Le montant doit etre superieur a zero.")
    occurred = parse_iso(args.get("occurred_at")) or parse_french_datetime(
        args.get("occurred_at") or "", ctx.user.timezone
    ) or utcnow()
    expense = Expense(
        user_id=ctx.user.id,
        amount_cents=int(round(amount * 100)),
        currency=(args.get("currency") or "EUR").upper()[:3],
        category=args.get("category") or "divers",
        label=args.get("label"),
        occurred_at=occurred,
    )
    ctx.session.add(expense)
    await ctx.session.flush()
    return ok(f"Depense enregistree: {amount:.2f} {expense.currency} ({expense.category}).",
              expense_id=expense.id)


@tool(
    name="get_expense_summary",
    description="Resume les depenses sur une periode, avec repartition par categorie.",
    parameters=schema_of(
        {
            "period": {"type": "string", "enum": ["jour", "semaine", "mois", "annee"]},
            "category": {"type": "string"},
        },
        [],
    ),
    risk=Risk.LOW,
)
async def get_expense_summary(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    period = args.get("period") or "mois"
    days = _PERIODS.get(period, 30)
    start, _ = local_day_bounds(utcnow() - timedelta(days=days - 1), ctx.user.timezone)
    query = select(Expense.category, func.sum(Expense.amount_cents)).where(
        Expense.user_id == ctx.user.id, Expense.occurred_at >= start
    )
    if args.get("category"):
        query = query.where(Expense.category == args["category"])
    rows = list((await ctx.session.execute(query.group_by(Expense.category))).all())
    total = sum(r[1] for r in rows)
    breakdown = {r[0]: r[1] / 100 for r in rows}
    limits = list((await ctx.session.execute(
        select(Budget).where(Budget.user_id == ctx.user.id))).scalars().all())
    alerts = [
        f"{b.category}: {breakdown.get(b.category, 0):.2f} sur {b.monthly_limit_cents / 100:.2f}"
        for b in limits
        if period == "mois" and breakdown.get(b.category, 0) * 100 > b.monthly_limit_cents
    ]
    detail = ", ".join(f"{k} {v:.2f}" for k, v in breakdown.items()) or "aucune depense"
    message = f"Total sur le dernier {period}: {total / 100:.2f}. Detail: {detail}."
    if alerts:
        message += " Budget depasse pour " + "; ".join(alerts) + "."
    return ok(message, total=total / 100, breakdown=breakdown, period=period)
