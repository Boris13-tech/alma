"""Fournisseurs de calendrier externes: Google Calendar v3 et Microsoft Graph.

Le vrai code d'appel est exerce contre un transport HTTP simule: URL, en-tetes, parametres de
periode, charge utile, conversion des dates, lecture des reponses, erreurs. Cela ne prouve pas que
Google ou Microsoft acceptent ces requetes: seul un compte reel le montrerait.

Le calendrier local reste le fournisseur par defaut et n'est pas concerne ici; il est couvert par
tests/test_calendrier.py.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from app.core.errors import ProviderFailure
from app.providers.calendar.base import CalendarEventDTO
from app.providers.calendar.google import GoogleCalendarProvider
from app.providers.calendar.microsoft import MicrosoftCalendarProvider
from app.providers.user_tokens import ContexteUtilisateur

DEBUT = datetime(2026, 8, 14, 12, 0, tzinfo=UTC)
FIN = DEBUT + timedelta(days=1)
JETON = "jeton-tres-secret-a-ne-jamais-divulguer"

EVENEMENT = CalendarEventDTO(
    id="", title="Dentiste", start_at=DEBUT, end_at=DEBUT + timedelta(minutes=45),
    location="Cabinet Martin", description="Controle annuel",
)


CONTEXTE = ContexteUtilisateur(session=None, user_id="utilisateur-de-test")  # type: ignore[arg-type]


def _brancher(module, gestionnaire, monkeypatch, jeton_nom: str) -> None:
    """Branche le transport simule et court-circuite l'obtention du jeton.

    L'obtention du jeton par utilisateur est testee separement dans test_oauth.py; ici seul le
    code d'appel du calendrier est exerce.
    """
    monkeypatch.setattr(module, "client_http",
                        lambda timeout=30: httpx.AsyncClient(transport=httpx.MockTransport(gestionnaire)))

    async def jeton(*args: Any, **kwargs: Any) -> str:
        return JETON

    monkeypatch.setattr(module, jeton_nom, jeton)


@pytest.fixture
def google(monkeypatch):
    from app.providers.calendar import google as module

    def fabrique(gestionnaire) -> GoogleCalendarProvider:
        _brancher(module, gestionnaire, monkeypatch, "get_google_token")
        return GoogleCalendarProvider(CONTEXTE)

    return fabrique


@pytest.fixture
def microsoft(monkeypatch):
    from app.providers.calendar import microsoft as module

    def fabrique(gestionnaire) -> MicrosoftCalendarProvider:
        _brancher(module, gestionnaire, monkeypatch, "get_graph_token")
        return MicrosoftCalendarProvider(CONTEXTE)

    return fabrique


# ------------------------------------------------------------------- Google


async def test_google_lecture_construit_la_bonne_requete(google):
    vues: dict[str, Any] = {}

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        vues["url"] = str(requete.url)
        vues["headers"] = dict(requete.headers)
        return httpx.Response(200, json={"items": []})

    await google(gestionnaire).list_events("u1", DEBUT, FIN)

    assert vues["url"].startswith("https://www.googleapis.com/calendar/v3/calendars/primary/events")
    assert vues["headers"]["authorization"] == f"Bearer {JETON}"
    # Les bornes doivent partir en ISO 8601 avec fuseau, sinon Google renvoie une periode fausse.
    assert "timeMin=2026-08-14T12%3A00%3A00%2B00%3A00" in vues["url"]
    assert "singleEvents=true" in vues["url"], "sans cela, les series ne sont pas depliees"
    assert "orderBy=startTime" in vues["url"]


async def test_google_lit_un_evenement_horaire_et_un_evenement_journee(google):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"items": [
            {"id": "e1", "summary": "Dentiste",
             "start": {"dateTime": "2026-08-14T14:00:00+02:00"},
             "end": {"dateTime": "2026-08-14T14:45:00+02:00"},
             "location": "Cabinet Martin"},
            {"id": "e2", "summary": "Anniversaire",
             "start": {"date": "2026-08-15"}, "end": {"date": "2026-08-16"}},
        ]})

    evenements = await google(gestionnaire).list_events("u1", DEBUT, FIN)

    assert [e.id for e in evenements] == ["e1", "e2"]
    # 14h a Paris = 12h UTC: la conversion doit etre faite, pas ignoree.
    assert evenements[0].start_at == datetime(2026, 8, 14, 12, 0, tzinfo=UTC)
    assert evenements[0].location == "Cabinet Martin"
    # Un evenement sur la journee n'a pas d'heure: il doit quand meme etre lu.
    assert evenements[1].start_at == datetime(2026, 8, 15, 0, 0, tzinfo=UTC)


async def test_google_un_evenement_sans_titre_ne_casse_pas_la_lecture(google):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"items": [
            {"id": "e1", "start": {"dateTime": "2026-08-14T14:00:00Z"},
             "end": {"dateTime": "2026-08-14T15:00:00Z"}},
        ]})

    evenements = await google(gestionnaire).list_events("u1", DEBUT, FIN)
    assert evenements[0].title == "(sans titre)"


async def test_google_creation_envoie_la_bonne_charge(google):
    vues: dict[str, Any] = {}

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        vues["methode"] = requete.method
        vues["corps"] = json.loads(requete.content)
        return httpx.Response(200, json={"id": "cree-1"})

    cree = await google(gestionnaire).create_event("u1", EVENEMENT)

    assert vues["methode"] == "POST"
    assert vues["corps"]["summary"] == "Dentiste"
    assert vues["corps"]["start"]["dateTime"] == "2026-08-14T12:00:00+00:00"
    assert vues["corps"]["location"] == "Cabinet Martin"
    assert cree.id == "cree-1"


async def test_google_modification_nenvoie_que_les_champs_changes(google):
    vues: dict[str, Any] = {}

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        vues["methode"] = requete.method
        vues["url"] = str(requete.url)
        vues["corps"] = json.loads(requete.content)
        return httpx.Response(200, json={
            "id": "e1", "summary": "Dentiste",
            "start": {"dateTime": "2026-08-14T16:00:00+02:00"},
            "end": {"dateTime": "2026-08-14T16:45:00+02:00"},
        })

    nouvelle = DEBUT + timedelta(hours=2)
    modifie = await google(gestionnaire).update_event("u1", "e1", {"start_at": nouvelle})

    assert vues["methode"] == "PATCH"
    assert vues["url"].endswith("/events/e1")
    assert "summary" not in vues["corps"], "un champ non modifie ne doit pas etre ecrase"
    assert vues["corps"]["start"]["dateTime"] == "2026-08-14T14:00:00+00:00"
    assert modifie.start_at == datetime(2026, 8, 14, 14, 0, tzinfo=UTC)


async def test_google_suppression(google):
    vues: dict[str, Any] = {}

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        vues["methode"] = requete.method
        vues["url"] = str(requete.url)
        return httpx.Response(204)

    await google(gestionnaire).delete_event("u1", "e1")
    assert vues["methode"] == "DELETE"
    assert vues["url"].endswith("/events/e1")


@pytest.mark.parametrize("code", [401, 403, 404, 429, 500])
async def test_google_traduit_les_erreurs_http(google, code):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(code, json={"error": {"message": "refuse"}})

    with pytest.raises(ProviderFailure) as erreur:
        await google(gestionnaire).list_events("u1", DEBUT, FIN)
    assert str(code) in str(erreur.value)
    assert JETON not in str(erreur.value)


async def test_google_delai_depasse_et_panne_reseau(google):
    def delai(requete: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("trop long", request=requete)

    with pytest.raises(ProviderFailure) as erreur:
        await google(delai).list_events("u1", DEBUT, FIN)
    assert "delai" in str(erreur.value).lower()

    def panne(requete: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("injoignable")

    with pytest.raises(ProviderFailure):
        await google(panne).list_events("u1", DEBUT, FIN)


async def test_google_reponse_illisible(google):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>maintenance</html>",
                              headers={"content-type": "text/html"})

    with pytest.raises(ProviderFailure) as erreur:
        await google(gestionnaire).list_events("u1", DEBUT, FIN)
    assert "illisible" in str(erreur.value)


async def test_google_creation_sans_identifiant_dans_la_reponse(google):
    """Une reponse 200 sans champ id ne doit pas remonter une erreur technique brute."""
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"summary": "Dentiste"})

    with pytest.raises(ProviderFailure):
        await google(gestionnaire).create_event("u1", EVENEMENT)


# ---------------------------------------------------------------- Microsoft


async def test_microsoft_lecture_construit_la_bonne_requete(microsoft):
    vues: dict[str, Any] = {}

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        vues["url"] = str(requete.url)
        vues["headers"] = dict(requete.headers)
        return httpx.Response(200, json={"value": []})

    await microsoft(gestionnaire).list_events("u1", DEBUT, FIN)

    assert vues["url"].startswith("https://graph.microsoft.com/v1.0/me/calendarView")
    assert vues["headers"]["authorization"] == f"Bearer {JETON}"
    # Sans cet en-tete, Graph renvoie les heures dans le fuseau du compte et non en UTC.
    assert vues["headers"]["prefer"] == 'outlook.timezone="UTC"'
    assert "startDateTime=2026-08-14T12%3A00%3A00%2B00%3A00" in vues["url"]


async def test_microsoft_lit_les_evenements(microsoft):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"value": [
            {"id": "AAMk1", "subject": "Dentiste",
             "start": {"dateTime": "2026-08-14T12:00:00.0000000", "timeZone": "UTC"},
             "end": {"dateTime": "2026-08-14T12:45:00.0000000", "timeZone": "UTC"},
             "location": {"displayName": "Cabinet Martin"},
             "bodyPreview": "Controle annuel"},
        ]})

    evenements = await microsoft(gestionnaire).list_events("u1", DEBUT, FIN)
    assert evenements[0].id == "AAMk1"
    assert evenements[0].title == "Dentiste"
    assert evenements[0].start_at == datetime(2026, 8, 14, 12, 0, tzinfo=UTC)
    assert evenements[0].location == "Cabinet Martin"


async def test_microsoft_creation_envoie_la_bonne_charge(microsoft):
    vues: dict[str, Any] = {}

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        vues["methode"] = requete.method
        vues["url"] = str(requete.url)
        vues["corps"] = json.loads(requete.content)
        return httpx.Response(201, json={"id": "AAMk-nouveau"})

    cree = await microsoft(gestionnaire).create_event("u1", EVENEMENT)

    assert vues["methode"] == "POST"
    assert vues["url"].endswith("/me/events")
    assert vues["corps"]["subject"] == "Dentiste"
    assert vues["corps"]["start"] == {"dateTime": "2026-08-14T12:00:00+00:00", "timeZone": "UTC"}
    assert vues["corps"]["location"]["displayName"] == "Cabinet Martin"
    assert vues["corps"]["body"]["contentType"] == "Text"
    assert cree.id == "AAMk-nouveau"


async def test_microsoft_modification(microsoft):
    vues: dict[str, Any] = {}

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        vues["methode"] = requete.method
        vues["corps"] = json.loads(requete.content)
        return httpx.Response(200, json={
            "id": "AAMk1", "subject": "Dentiste",
            "start": {"dateTime": "2026-08-14T14:00:00.0000000"},
            "end": {"dateTime": "2026-08-14T14:45:00.0000000"},
        })

    modifie = await microsoft(gestionnaire).update_event("u1", "AAMk1", {"title": "Dentiste bis"})
    assert vues["methode"] == "PATCH"
    assert vues["corps"]["subject"] == "Dentiste bis"
    assert modifie.start_at == datetime(2026, 8, 14, 14, 0, tzinfo=UTC)


@pytest.mark.parametrize("code", [200, 204])
async def test_microsoft_suppression_accepte_les_deux_codes(microsoft, code):
    await microsoft(lambda r: httpx.Response(code)).delete_event("u1", "AAMk1")


@pytest.mark.parametrize("code", [401, 403, 404, 429, 500])
async def test_microsoft_traduit_les_erreurs_http(microsoft, code):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(code, json={"error": {"code": "Refuse"}})

    with pytest.raises(ProviderFailure) as erreur:
        await microsoft(gestionnaire).list_events("u1", DEBUT, FIN)
    assert str(code) in str(erreur.value)
    assert JETON not in str(erreur.value)


async def test_microsoft_delai_depasse_et_panne_reseau(microsoft):
    def delai(requete: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("trop long", request=requete)

    with pytest.raises(ProviderFailure) as erreur:
        await microsoft(delai).create_event("u1", EVENEMENT)
    assert "delai" in str(erreur.value).lower()

    def panne(requete: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("injoignable")

    with pytest.raises(ProviderFailure):
        await microsoft(panne).delete_event("u1", "AAMk1")


async def test_microsoft_reponse_illisible(microsoft):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"pas du json")

    with pytest.raises(ProviderFailure) as erreur:
        await microsoft(gestionnaire).list_events("u1", DEBUT, FIN)
    assert "illisible" in str(erreur.value)
