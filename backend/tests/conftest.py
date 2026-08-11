"""Configuration des tests: base SQLite isolee, fournisseur LLM injectable."""
from __future__ import annotations

import os
import pathlib
import tempfile
from collections.abc import AsyncGenerator

import pytest

_TMP_DB = pathlib.Path(tempfile.gettempdir()) / "alma_test.db"
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL": f"sqlite+aiosqlite:///{_TMP_DB}",
        "JWT_SECRET": "secret-de-test-suffisamment-long-1234567890",
        "LLM_PROVIDER": "mock",
        "RATE_LIMIT_REQUESTS": "100000",
        "SCHEDULER_ENABLED": "false",
        "EMAIL_PROVIDER": "disabled",
        "MESSAGE_PROVIDER": "disabled",
        "CALENDAR_PROVIDER": "local",
    }
)

from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from app.agent.llm.factory import set_llm_provider  # noqa: E402
from app.api.deps import reset_rate_limits  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import User  # noqa: E402


@pytest.fixture(autouse=True)
async def prepare_database() -> AsyncGenerator[None, None]:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    reset_rate_limits()
    set_llm_provider(None)
    yield
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as db:
        yield db


@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=create_app())
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


async def register(http: AsyncClient, email: str = "tante@example.com") -> str:
    response = await http.post(
        "/api/auth/register",
        json={"email": email, "password": "motdepasse-solide-2026", "display_name": "Tantine",
              "timezone": "Europe/Paris"},
    )
    assert response.status_code == 201, response.text
    return response.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def create_user(email: str = "direct@example.com", **kwargs) -> User:
    from app.core.security import hash_password

    async with SessionLocal() as db:
        user = User(email=email, password_hash=hash_password("motdepasse-solide-2026"),
                    display_name="Tantine", timezone="Europe/Paris", **kwargs)
        db.add(user)
        await db.commit()
        await db.refresh(user)
        return user
