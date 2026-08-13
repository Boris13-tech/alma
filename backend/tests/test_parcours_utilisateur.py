"""Parcours utilisateur: les phrases du critere de reussite, de bout en bout.

Ces tests passent par le vrai fournisseur Anthropic (vrai code d'appel, vrai format de reponse),
avec un transport httpx simule qui joue le role du modele. Ce qui est verifie n'est donc pas la
comprehension du langage, qui appartient au modele, mais tout le reste de la chaine: choix de
l'outil, execution reelle, effet en base, demande de confirmation, reponse rendue.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.agent.llm.anthropic_provider import AnthropicProvider
from app.agent.llm.factory import set_llm_provider
from app.core.time import utcnow
from tests.conftest import auth, register


def _texte(contenu: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": contenu}], "stop_reason": "end_turn"}


def _outil(nom: str, entree: dict[str, Any]) -> dict[str, Any]:
    return {
        "content": [{"type": "tool_use", "id": f"toolu_{nom}", "name": nom, "input": entree}],
        "stop_reason": "tool_use",
    }


def _dernier_message(corps: dict[str, Any]) -> Any:
    return corps["messages"][-1]["content"]


def _modele_simule(regles: list[tuple[str, dict[str, Any]]]):
    """Rend un gestionnaire httpx qui repond comme le ferait le modele: un appel d'outil quand la
    phrase correspond a une regle, puis une phrase de conclusion apres les resultats d'outils."""

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        corps = json.loads(requete.content)
        dernier = _dernier_message(corps)
        if isinstance(dernier, list):
            resume = ""
            for bloc in dernier:
                if bloc.get("type") == "tool_result":
                    brut = bloc["content"]
                    debut = brut.find("{")
                    fin = brut.rfind("}")
                    if debut >= 0 and fin > debut:
                        resume = json.loads(brut[debut : fin + 1]).get("message", "")
            return httpx.Response(200, json=_texte(resume or "C'est fait."))
        for fragment, reponse in regles:
            if fragment in dernier.lower():
                return httpx.Response(200, json=reponse)
        return httpx.Response(200, json=_texte("Je n'ai pas compris."))

    return gestionnaire


@pytest.fixture(autouse=True)
def modele(monkeypatch):
    """Branche le vrai fournisseur Anthropic sur un transport simule."""
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-ant-cle-de-test")
    demain = (utcnow().replace(microsecond=0)).isoformat()

    regles = [
        ("agenda", _outil("get_calendar_events", {"days": 1})),
        ("preparer mon dossier", _outil("create_reminder",
                                        {"message": "Preparer le dossier", "trigger_at": "demain a 8h"})),
        ("appeler ma soeur", _outil("create_reminder",
                                    {"message": "Appeler ma soeur", "trigger_at": "dans 2 heures"})),
        ("courses", _outil("add_shopping_item", {"items": [{"name": "lait"}, {"name": "pain"}]})),
        ("depense", _outil("get_expense_summary", {"period": "semaine"})),
        ("dois faire", _outil("get_daily_plan", {"date": demain})),
        ("message a maman", _outil("send_message",
                                   {"contact_query": "maman", "text": "Je serai en retard."})),
        ("email a paul", _outil("send_email", {"contact_query": "paul", "subject": "Disponibilite",
                                               "body": "Bonjour Paul, je serai disponible demain."})),
        ("dentiste", _outil("create_calendar_event",
                            {"title": "Dentiste", "start_at": "vendredi 14h", "duration_minutes": 45})),
    ]

    def fabrique():
        return httpx.AsyncClient(transport=httpx.MockTransport(_modele_simule(regles)))

    set_llm_provider(AnthropicProvider(client_factory=fabrique))
    yield
    set_llm_provider(None)


async def _dire(client, token: str, phrase: str) -> dict[str, Any]:
    reponse = await client.post("/api/chat/message", json={"message": phrase}, headers=auth(token))
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


async def test_rappelle_moi_demain_a_8h(client):
    token = await register(client)
    tour = await _dire(client, token, "Alma, rappelle-moi demain a 8 heures de preparer mon dossier.")

    assert tour["actions"][0]["tool"] == "create_reminder"
    rappels = (await client.get("/api/reminders", headers=auth(token))).json()
    assert rappels[0]["message"] == "Preparer le dossier"
    assert rappels[0]["trigger_at"].endswith("06:00:00")  # 8h a Paris, stocke en UTC


async def test_rappelle_moi_dans_deux_heures(client):
    token = await register(client)
    await _dire(client, token, "Alma, rappelle-moi dans deux heures d'appeler ma soeur.")

    rappels = (await client.get("/api/reminders", headers=auth(token))).json()
    assert rappels[0]["message"] == "Appeler ma soeur"
    from datetime import datetime

    ecart = datetime.fromisoformat(rappels[0]["trigger_at"]) - utcnow().replace(tzinfo=None)
    assert 100 < ecart.total_seconds() / 60 < 140


async def test_ajoute_du_lait_et_du_pain_aux_courses(client):
    token = await register(client)
    tour = await _dire(client, token, "Alma, ajoute du lait et du pain a mes courses.")

    assert "lait" in tour["reply"] and "pain" in tour["reply"]
    courses = (await client.get("/api/shopping", headers=auth(token))).json()
    assert {article["name"] for article in courses} == {"lait", "pain"}


async def test_combien_ai_je_depense_cette_semaine(client):
    token = await register(client)
    await client.post("/api/expenses", json={"amount": 12.5, "category": "nourriture"}, headers=auth(token))
    await client.post("/api/expenses", json={"amount": 7.5, "category": "transport"}, headers=auth(token))

    tour = await _dire(client, token, "Alma, combien ai-je depense cette semaine ?")
    assert "20.00" in tour["reply"]


async def test_qu_est_ce_que_j_ai_dans_mon_agenda(client):
    token = await register(client)
    from datetime import datetime
    from zoneinfo import ZoneInfo
    debut = datetime.now(ZoneInfo("Europe/Paris")).replace(hour=10, minute=0, second=0, microsecond=0).isoformat()
    await client.post("/api/calendar/events",
                      json={"title": "Rendez-vous medecin", "start_at": debut, "duration_minutes": 30},
                      headers=auth(token))

    tour = await _dire(client, token, "Alma, qu'est-ce que j'ai dans mon agenda aujourd'hui ?")
    assert "Rendez-vous medecin" in tour["reply"]


async def test_qu_est_ce_que_je_dois_faire_aujourdhui(client):
    token = await register(client)
    due_at = (
        datetime.now(ZoneInfo("Europe/Paris"))
        .replace(hour=14, minute=0, second=0, microsecond=0)
        .isoformat()
    )

    await client.post(
        "/api/tasks",
        json={"title": "Appeler la banque", "due_at": due_at},
        headers=auth(token),
    )

    tour = await _dire(client, token, "Alma, qu'est-ce que je dois faire aujourd'hui ?")
    assert "Appeler la banque" in tour["reply"]


async def test_ajoute_un_rendez_vous_chez_le_dentiste(client):
    token = await register(client)
    tour = await _dire(client, token, "Alma, ajoute un rendez-vous chez le dentiste vendredi a 14h.")

    assert tour["actions"][0]["status"] == "success"
    evenements = (await client.get("/api/calendar/events?days=14", headers=auth(token))).json()
    assert evenements[0]["title"] == "Dentiste"


async def test_envoie_un_message_a_maman_demande_confirmation(client):
    token = await register(client)
    await client.post("/api/contacts",
                      json={"alias": "maman", "full_name": "Marie Dupont", "phone": "+33612345678"},
                      headers=auth(token))

    tour = await _dire(client, token, "Alma, envoie un message a maman pour lui dire que je serai en retard.")

    # Rien n'est parti: l'action attend un accord explicite.
    assert tour["actions"] == []
    assert tour["pending"][0]["tool"] == "send_message"
    assert "maman" in tour["pending"][0]["summary"]

    refus = await client.post(f"/api/chat/pending/{tour['pending'][0]['id']}/reject", headers=auth(token))
    assert refus.json()["status"] == "success"


async def test_envoie_un_email_a_paul_puis_echec_honnete_sans_fournisseur(client):
    token = await register(client)
    await client.post("/api/contacts",
                      json={"alias": "paul", "full_name": "Paul Martin", "email": "paul@example.com"},
                      headers=auth(token))

    tour = await _dire(client, token, "Alma, envoie un email a Paul pour lui dire que je suis disponible demain.")
    assert tour["pending"][0]["tool"] == "send_email"

    confirme = await client.post(f"/api/chat/pending/{tour['pending'][0]['id']}/confirm", headers=auth(token))
    corps = confirme.json()
    # EMAIL_PROVIDER=disabled dans les tests: l'echec doit etre dit, jamais masque.
    assert corps["status"] == "failure"
    assert "pas reussi" in corps["message"]


async def test_un_message_a_un_contact_inconnu_nest_jamais_invente(client):
    token = await register(client)
    tour = await _dire(client, token, "Alma, envoie un message a maman pour lui dire que je serai en retard.")

    confirme = await client.post(f"/api/chat/pending/{tour['pending'][0]['id']}/confirm", headers=auth(token))
    corps = confirme.json()
    assert corps["status"] == "failure"
    assert "contact" in corps["message"].lower()
