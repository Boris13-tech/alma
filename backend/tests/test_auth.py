"""Authentification, session et isolation stricte entre utilisateurs."""
from __future__ import annotations

from tests.conftest import auth, register


async def test_register_then_read_profile(client):
    token = await register(client)
    response = await client.get("/api/auth/me", headers=auth(token))
    assert response.status_code == 200
    assert response.json()["display_name"] == "Tantine"


async def test_login_with_wrong_password_is_rejected(client):
    await register(client)
    response = await client.post(
        "/api/auth/login", json={"email": "tante@example.com", "password": "mauvais"}
    )
    assert response.status_code == 401


async def test_anonymous_access_is_rejected(client):
    assert (await client.get("/api/tasks")).status_code == 401


async def test_user_cannot_read_or_delete_another_users_task(client):
    token_a = await register(client, "a@example.com")
    token_b = await register(client, "b@example.com")
    created = await client.post("/api/tasks", json={"title": "Rendez-vous medecin"}, headers=auth(token_a))
    task_id = created.json()["id"]

    listed_b = await client.get("/api/tasks", headers=auth(token_b))
    assert listed_b.json() == []

    deleted = await client.delete(f"/api/tasks/{task_id}", headers=auth(token_b))
    assert deleted.status_code == 404

    still_there = await client.get("/api/tasks", headers=auth(token_a))
    assert len(still_there.json()) == 1


async def test_password_is_never_stored_in_clear(client):
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import User

    await register(client)
    async with SessionLocal() as db:
        user = (await db.execute(select(User))).scalars().first()
    assert "motdepasse" not in user.password_hash
    assert user.password_hash.startswith("pbkdf2_sha256$")
