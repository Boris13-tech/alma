"""Acces donnees toujours filtre par utilisateur: aucune requete ne sort du perimetre du proprietaire."""
from __future__ import annotations

from typing import Any, TypeVar

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

T = TypeVar("T")


def scoped(model: type[T], user_id: str) -> Select[Any]:
    return select(model).where(model.user_id == user_id)  # type: ignore[attr-defined]


async def get_owned(session: AsyncSession, model: type[T], user_id: str, obj_id: str) -> T | None:
    result = await session.execute(scoped(model, user_id).where(model.id == obj_id))  # type: ignore[attr-defined]
    return result.scalar_one_or_none()


async def list_owned(session: AsyncSession, model: type[T], user_id: str, limit: int = 200) -> list[T]:
    result = await session.execute(scoped(model, user_id).limit(limit))
    return list(result.scalars().all())
