"""Courses, depenses et sessions de revision."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.time import ensure_utc, utcnow
from app.db import get_session
from app.models import Expense, ShoppingItem, StudySession, User
from app.schemas import ExpenseIn, ExpenseOut, ShoppingIn, ShoppingOut, StudySessionOut

router = APIRouter(tags=["quotidien"])


@router.get("/shopping", response_model=list[ShoppingOut])
async def list_shopping(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> list[ShoppingItem]:
    rows = await session.execute(
        select(ShoppingItem).where(ShoppingItem.user_id == user.id).order_by(ShoppingItem.category, ShoppingItem.name)
    )
    return list(rows.scalars().all())


@router.post("/shopping", response_model=ShoppingOut, status_code=status.HTTP_201_CREATED)
async def add_shopping(
    payload: ShoppingIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ShoppingItem:
    item = ShoppingItem(
        user_id=user.id, name=payload.name, quantity=payload.quantity,
        unit=payload.unit, category=payload.category or "divers",
    )
    session.add(item)
    await session.commit()
    return item


@router.patch("/shopping/{item_id}", response_model=ShoppingOut)
async def toggle_shopping(
    item_id: str,
    purchased: bool,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ShoppingItem:
    row = await session.execute(
        select(ShoppingItem).where(ShoppingItem.user_id == user.id, ShoppingItem.id == item_id)
    )
    item = row.scalar_one_or_none()
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Article introuvable.")
    item.purchased = purchased
    await session.commit()
    return item


@router.delete("/shopping/{item_id}", status_code=status.HTTP_204_NO_CONTENT,
               response_class=Response, response_model=None)
async def delete_shopping(
    item_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    row = await session.execute(
        select(ShoppingItem).where(ShoppingItem.user_id == user.id, ShoppingItem.id == item_id)
    )
    item = row.scalar_one_or_none()
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Article introuvable.")
    await session.delete(item)
    await session.commit()


@router.get("/expenses", response_model=list[ExpenseOut])
async def list_expenses(
    days: int = 30,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[ExpenseOut]:
    rows = await session.execute(
        select(Expense).where(Expense.user_id == user.id, Expense.occurred_at >= utcnow() - timedelta(days=days))
        .order_by(Expense.occurred_at.desc())
    )
    return [
        ExpenseOut(id=e.id, amount=e.amount_cents / 100, currency=e.currency, category=e.category,
                   label=e.label, occurred_at=e.occurred_at)
        for e in rows.scalars().all()
    ]


@router.post("/expenses", response_model=ExpenseOut, status_code=status.HTTP_201_CREATED)
async def add_expense(
    payload: ExpenseIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ExpenseOut:
    expense = Expense(
        user_id=user.id, amount_cents=int(round(payload.amount * 100)), currency=payload.currency.upper()[:3],
        category=payload.category, label=payload.label,
        occurred_at=ensure_utc(payload.occurred_at) if payload.occurred_at else utcnow(),
    )
    session.add(expense)
    await session.commit()
    return ExpenseOut(id=expense.id, amount=payload.amount, currency=expense.currency,
                      category=expense.category, label=expense.label, occurred_at=expense.occurred_at)


@router.get("/expenses/summary")
async def expenses_summary(
    days: int = 30,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    rows = await session.execute(
        select(Expense.category, func.sum(Expense.amount_cents))
        .where(Expense.user_id == user.id, Expense.occurred_at >= utcnow() - timedelta(days=days))
        .group_by(Expense.category)
    )
    data = list(rows.all())
    return {"total": sum(r[1] for r in data) / 100, "breakdown": {r[0]: r[1] / 100 for r in data}, "days": days}


@router.get("/study/sessions", response_model=list[StudySessionOut])
async def list_study_sessions(
    days: int = 14,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[StudySession]:
    now = utcnow()
    rows = await session.execute(
        select(StudySession).where(
            StudySession.user_id == user.id,
            StudySession.start_at >= now - timedelta(days=1),
            StudySession.start_at < now + timedelta(days=days),
        ).order_by(StudySession.start_at)
    )
    return list(rows.scalars().all())
