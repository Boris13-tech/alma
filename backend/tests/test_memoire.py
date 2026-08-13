"""Memoire personnelle: ce qu'Alma retient, ce qu'elle refuse de retenir, ce qu'elle n'invente pas."""
from __future__ import annotations

from sqlalchemy import select

from app.agent.prompts import build_system_prompt
from app.agent.tools.base import ToolContext
from app.agent.tools.memory_tools import forget, list_memories, remember
from app.models import MemoryItem
from tests.conftest import auth, create_user, register


async def _ctx(session, **kwargs) -> ToolContext:
    return ToolContext(session=session, user=await create_user(**kwargs), request_id="test")


async def test_retenir_une_preference_une_personne_et_une_habitude(session):
    ctx = await _ctx(session)
    await remember(ctx, {"key": "surnom", "value": "Tata", "category": "preference"})
    await remember(ctx, {"key": "medecin", "value": "docteur Ferrand", "category": "personne"})
    await remember(ctx, {"key": "jours_travailles", "value": "lundi, mercredi, vendredi",
                         "category": "habitude"})
    await remember(ctx, {"key": "moment_rappels", "value": "le matin", "category": "preference"})

    liste = await list_memories(ctx, {})
    par_cle = {element["key"]: element for element in liste.data["memories"]}
    assert par_cle["surnom"]["value"] == "Tata"
    assert par_cle["medecin"]["category"] == "personne"
    assert len(par_cle) == 4


async def test_la_memoire_est_rangee_par_categorie_dans_le_prompt(session):
    ctx = await _ctx(session)
    await remember(ctx, {"key": "surnom", "value": "Tata", "category": "preference"})
    await remember(ctx, {"key": "medecin", "value": "docteur Ferrand", "category": "personne"})

    elements = list((await ctx.session.execute(
        select(MemoryItem).where(MemoryItem.user_id == ctx.user.id))).scalars().all())
    prompt = build_system_prompt(ctx.user, elements)

    assert "preference:" in prompt and "personne:" in prompt
    assert "docteur Ferrand" in prompt
    # Garde-fou explicite contre l'invention.
    assert "N'en deduis rien qu'elle n'ait pas dit" in prompt


async def test_une_memoire_est_mise_a_jour_et_non_dupliquee(session):
    ctx = await _ctx(session)
    await remember(ctx, {"key": "surnom", "value": "Tata", "category": "preference"})
    await remember(ctx, {"key": "surnom", "value": "Tatie", "category": "preference"})

    liste = await list_memories(ctx, {})
    assert len(liste.data["memories"]) == 1
    assert liste.data["memories"][0]["value"] == "Tatie"


async def test_oublier_supprime_reellement(session):
    ctx = await _ctx(session)
    await remember(ctx, {"key": "surnom", "value": "Tata"})
    assert (await forget(ctx, {"key": "surnom"})).status == "success"
    assert (await list_memories(ctx, {})).data["memories"] == []

    restants = list((await ctx.session.execute(select(MemoryItem))).scalars().all())
    assert restants == []


async def test_oublier_une_cle_inconnue_ne_pretend_pas_avoir_efface(session):
    ctx = await _ctx(session)
    resultat = await forget(ctx, {"key": "inexistant"})
    assert resultat.status == "failure"


async def test_les_donnees_sensibles_sont_refusees(session):
    ctx = await _ctx(session)
    for valeur in ("mon code pin est 1234", "IBAN FR76 3000", "mot de passe: soleil"):
        assert (await remember(ctx, {"key": "banque", "value": valeur})).status == "failure"
    assert (await list_memories(ctx, {})).data["memories"] == []


async def test_memoire_desactivee_ne_retient_rien_et_ne_nourrit_pas_le_prompt(session):
    ctx = await _ctx(session, email="sansmemoire@example.com", memory_enabled=False)
    assert (await remember(ctx, {"key": "surnom", "value": "Tata"})).status == "failure"
    assert build_system_prompt(ctx.user, []).count("desactivee") == 1


async def test_la_memoire_est_consultable_et_supprimable_depuis_linterface(client):
    token = await register(client)
    cree = await client.post("/api/memories",
                             json={"key": "surnom", "value": "Tata", "category": "preference"},
                             headers=auth(token))
    assert cree.status_code == 201
    assert cree.json()["value"] == "Tata"

    liste = await client.get("/api/memories", headers=auth(token))
    assert [element["key"] for element in liste.json()] == ["surnom"]

    supprime = await client.delete(f"/api/memories/{cree.json()['id']}", headers=auth(token))
    assert supprime.status_code == 204
    assert (await client.get("/api/memories", headers=auth(token))).json() == []


async def test_la_memoire_dun_utilisateur_est_invisible_pour_un_autre(client):
    token_a = await register(client, "a@example.com")
    token_b = await register(client, "b@example.com")
    cree = await client.post("/api/memories", json={"key": "surnom", "value": "Tata"},
                             headers=auth(token_a))

    assert (await client.get("/api/memories", headers=auth(token_b))).json() == []
    refuse = await client.delete(f"/api/memories/{cree.json()['id']}", headers=auth(token_b))
    assert refuse.status_code == 404
