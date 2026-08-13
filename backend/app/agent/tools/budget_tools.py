"""Outils de suivi des depenses."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select

from app.agent.tools.base import (
    Risk,
    ToolContext,
    ToolResult,
    clarify,
    ok,
    schema_of,
    tool,
)
from app.core.dates import parse_french_datetime, parse_iso
from app.core.time import local_day_bounds, utcnow
from app.models import Budget, Expense

_PERIODS = {
    "jour": 1,
    "semaine": 7,
    "mois": 30,
    "annee": 365,
}


@tool(
    name="record_expense",
    description="Enregistre une depense.",
    parameters=schema_of(
        {
            "amount": {
                "type": "number",
                "description": "Montant dans la devise indiquee",
            },
            "currency": {
                "type": "string",
                "description": "Code ISO, defaut EUR",
            },
            "category": {
                "type": "string",
                "description": (
                    "nourriture, transport, sante, loisirs, divers..."
                ),
            },
            "label": {
                "type": "string",
            },
            "occurred_at": {
                "type": "string",
                "description": "Date ISO, defaut maintenant",
            },
        },
        ["amount"],
    ),
    risk=Risk.LOW,
)
async def record_expense(
    ctx: ToolContext,
    args: dict[str, Any],
) -> ToolResult:
    raw_amount = args.get("amount")

    if raw_amount is None or isinstance(raw_amount, bool):
        return clarify("Quel montant dois-je enregistrer ?")

    if isinstance(raw_amount, int | float):
        amount = float(raw_amount)
    elif isinstance(raw_amount, str):
        try:
            amount = float(raw_amount)
        except ValueError:
            return clarify("Quel montant dois-je enregistrer ?")
    else:
        return clarify("Quel montant dois-je enregistrer ?")

    if amount <= 0:
        return clarify("Le montant doit etre superieur a zero.")

    raw_occurred_at = args.get("occurred_at")

    occurred = (
        parse_iso(raw_occurred_at)
        or parse_french_datetime(
            raw_occurred_at or "",
            ctx.user.timezone,
        )
        or utcnow()
    )

    raw_currency = args.get("currency")
    currency = (
        raw_currency.upper()[:3]
        if isinstance(raw_currency, str) and raw_currency
        else "EUR"
    )

    raw_category = args.get("category")
    category = (
        raw_category
        if isinstance(raw_category, str) and raw_category
        else "divers"
    )

    raw_label = args.get("label")
    label = raw_label if isinstance(raw_label, str) else None

    expense = Expense(
        user_id=ctx.user.id,
        amount_cents=int(round(amount * 100)),
        currency=currency,
        category=category,
        label=label,
        occurred_at=occurred,
    )

    ctx.session.add(expense)
    await ctx.session.flush()

    return ok(
        f"Depense enregistree: {amount:.2f} "
        f"{expense.currency} ({expense.category}).",
        expense_id=expense.id,
    )


@tool(
    name="get_expense_summary",
    description=(
        "Resume les depenses sur une periode, "
        "avec repartition par categorie."
    ),
    parameters=schema_of(
        {
            "period": {
                "type": "string",
                "enum": ["jour", "semaine", "mois", "annee"],
            },
            "category": {
                "type": "string",
            },
        },
        [],
    ),
    risk=Risk.LOW,
)
async def get_expense_summary(
    ctx: ToolContext,
    args: dict[str, Any],
) -> ToolResult:
    raw_period = args.get("period")

    period = (
        raw_period
        if isinstance(raw_period, str) and raw_period in _PERIODS
        else "mois"
    )

    days = _PERIODS[period]

    start, _ = local_day_bounds(
        utcnow() - timedelta(days=days - 1),
        ctx.user.timezone,
    )

    query = select(
        Expense.category,
        func.sum(Expense.amount_cents),
    ).where(
        Expense.user_id == ctx.user.id,
        Expense.occurred_at >= start,
    )

    raw_category = args.get("category")

    if isinstance(raw_category, str) and raw_category:
        query = query.where(
            Expense.category == raw_category,
        )

    rows = list(
        (
            await ctx.session.execute(
                query.group_by(Expense.category),
            )
        ).all()
    )

    total = sum(
        int(row[1] or 0)
        for row in rows
    )

    breakdown = {
        row[0]: int(row[1] or 0) / 100
        for row in rows
    }

    limits = list(
        (
            await ctx.session.execute(
                select(Budget).where(
                    Budget.user_id == ctx.user.id,
                )
            )
        )
        .scalars()
        .all()
    )

    alerts = [
        (
            f"{budget.category}: "
            f"{breakdown.get(budget.category, 0):.2f} "
            f"sur {budget.monthly_limit_cents / 100:.2f}"
        )
        for budget in limits
        if (
            period == "mois"
            and breakdown.get(budget.category, 0) * 100
            > budget.monthly_limit_cents
        )
    ]

    detail = (
        ", ".join(
            f"{category} {value:.2f}"
            for category, value in breakdown.items()
        )
        or "aucune depense"
    )

    message = (
        f"Total sur le dernier {period}: "
        f"{total / 100:.2f}. "
        f"Detail: {detail}."
    )

    if alerts:
        message += (
            " Budget depasse pour "
            + "; ".join(alerts)
            + "."
        )

    return ok(
        message,
        total=total / 100,
        breakdown=breakdown,
        period=period,
    )
