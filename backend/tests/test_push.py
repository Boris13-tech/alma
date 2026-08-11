"""Abonnements Web Push: enregistrement, isolation, livraison, nettoyage des abonnements expires."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, text

from app.core.time import utcnow
from app.db import SessionLocal
from app.models import PushSubscription, Reminder
from app.providers.notifications import dispatcher
from app.providers.notifications.webpush import PushOutcome, empreinte_endpoint
from app.scheduler import process_due_reminders
from tests.conftest import auth, create_user, register

ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc123"
ABONNEMENT = {"endpoint": ENDPOINT, "p256dh": "cle-publique-navigateur", "auth": "secret-auth",
              "appareil": "Telephone de Tantine"}


@pytest.fixture
def push_actif(monkeypatch):
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "vapid_public_key", "BMIjOv0pOiigklOXi3e1cleDeTest")
    monkeypatch.setattr(settings, "vapid_private_key", "cle-privee-de-test")
    return settings


async def test_la_cle_publique_indique_si_les_notifications_sont_possibles(client):
    token = await register(client)
    reponse = await client.get("/api/push/key", headers=auth(token))
    assert reponse.json() == {"enabled": False, "public_key": None}


async def test_abonnement_refuse_quand_le_serveur_nest_pas_configure(client):
    token = await register(client)
    reponse = await client.post("/api/push/subscribe", json=ABONNEMENT, headers=auth(token))
    assert reponse.status_code == 503


async def test_abonnement_puis_desabonnement(client, push_actif):
    token = await register(client)
    cree = await client.post("/api/push/subscribe", json=ABONNEMENT, headers=auth(token))
    assert cree.status_code == 201
    assert cree.json()["appareil"] == "Telephone de Tantine"

    listes = await client.get("/api/push/subscriptions", headers=auth(token))
    assert len(listes.json()) == 1

    # Un second enregistrement du meme appareil met a jour, il ne duplique pas.
    await client.post("/api/push/subscribe", json=ABONNEMENT, headers=auth(token))
    assert len((await client.get("/api/push/subscriptions", headers=auth(token))).json()) == 1

    retire = await client.post("/api/push/unsubscribe", json={"endpoint": ENDPOINT}, headers=auth(token))
    assert retire.status_code == 204
    assert (await client.get("/api/push/subscriptions", headers=auth(token))).json() == []


async def test_lendpoint_est_chiffre_au_repos(client, push_actif):
    token = await register(client)
    await client.post("/api/push/subscribe", json=ABONNEMENT, headers=auth(token))
    async with SessionLocal() as db:
        brut = (await db.execute(text("SELECT endpoint FROM push_subscriptions"))).scalar_one()
    assert ENDPOINT not in brut
    assert brut.startswith("gAAAAA")


async def test_un_abonnement_nest_visible_que_par_son_proprietaire(client, push_actif):
    token_a = await register(client, "a@example.com")
    token_b = await register(client, "b@example.com")
    await client.post("/api/push/subscribe", json=ABONNEMENT, headers=auth(token_a))
    assert (await client.get("/api/push/subscriptions", headers=auth(token_b))).json() == []


async def test_un_rappel_du_declenche_une_notification(push_actif, monkeypatch):
    envois: list[tuple[str, str]] = []

    async def faux_envoi(endpoint, p256dh, auth_, titre, corps, url="/"):
        envois.append((titre, corps))
        return PushOutcome(delivered=True)

    monkeypatch.setattr(dispatcher, "envoyer_notification", faux_envoi)

    user = await create_user()
    async with SessionLocal() as db:
        db.add(PushSubscription(user_id=user.id, endpoint_hash=empreinte_endpoint(ENDPOINT),
                                endpoint=ENDPOINT, p256dh="cle", auth="secret"))
        db.add(Reminder(user_id=user.id, message="Prendre le traitement",
                        trigger_at=utcnow() - timedelta(minutes=1)))
        await db.commit()

    assert await process_due_reminders() == 1
    assert envois == [("Alma", "Prendre le traitement")]


async def test_un_abonnement_expire_est_supprime(push_actif, monkeypatch):
    async def envoi_expire(endpoint, p256dh, auth_, titre, corps, url="/"):
        return PushOutcome(delivered=False, expired=True, error="abonnement expire")

    monkeypatch.setattr(dispatcher, "envoyer_notification", envoi_expire)

    user = await create_user()
    async with SessionLocal() as db:
        db.add(PushSubscription(user_id=user.id, endpoint_hash=empreinte_endpoint(ENDPOINT),
                                endpoint=ENDPOINT, p256dh="cle", auth="secret"))
        db.add(Reminder(user_id=user.id, message="Prendre le traitement",
                        trigger_at=utcnow() - timedelta(minutes=1)))
        await db.commit()

    # Le rappel reste livre (canal in_app), mais l'abonnement mort disparait.
    assert await process_due_reminders() == 1
    async with SessionLocal() as db:
        restants = list((await db.execute(select(PushSubscription))).scalars().all())
    assert restants == []


async def test_un_rappel_en_canal_push_echoue_sans_appareil(push_actif):
    user = await create_user()
    async with SessionLocal() as db:
        db.add(Reminder(user_id=user.id, message="Prendre le traitement", channel="push",
                        trigger_at=utcnow() - timedelta(minutes=1)))
        await db.commit()
    assert await process_due_reminders() == 0


async def test_notification_de_test_sans_appareil_le_dit_franchement(client, push_actif):
    token = await register(client)
    reponse = await client.post("/api/push/test", headers=auth(token))
    assert reponse.json()["status"] == "failure"
