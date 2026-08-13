"""Session SQLAlchemy asynchrone."""
from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    pass


_settings = get_settings()
engine = create_async_engine(_settings.database_url, echo=False, future=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


@event.listens_for(engine.sync_engine, "connect")
def _activer_cles_etrangeres(connexion, _record) -> None:
    """SQLite ignore les cles etrangeres tant qu'on ne les active pas explicitement.

    Sans cela, les suppressions en cascade declarees sur les modeles ne s'appliquent pas en
    developpement ni dans les tests, alors qu'elles s'appliquent en PostgreSQL: le comportement
    teste ne serait pas celui de la production.
    """
    if _settings.database_url.startswith("sqlite"):
        curseur = connexion.cursor()
        curseur.execute("PRAGMA foreign_keys=ON")
        curseur.close()


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session
