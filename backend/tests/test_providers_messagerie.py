"""Fournisseur de messagerie WhatsApp Cloud (Meta).

Le vrai code d'envoi est exerce contre un transport HTTP simule: URL versionnee, identifiant de
numero, en-tete d'autorisation, charge utile, lecture de la reponse, erreurs. Cela ne prouve pas
que Meta accepte ces requetes: seul un compte reel et un envoi effectif le montreraient.

Rappel metier: hors de la fenetre de 24 heures suivant un message entrant, Meta n'autorise que les
modeles pre-approuves. Le code envoie un texte libre; l'erreur renvoyee par l'API doit alors
remonter telle quelle plutot qu'etre masquee.
"""
from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.config import get_settings
from app.core.errors import ProviderFailure, ProviderNotConfigured
from app.providers.messaging.base import OutboundMessage
from app.providers.messaging.factory import get_message_provider
from app.providers.messaging.whatsapp import WhatsAppCloudProvider

JETON = "jeton-whatsapp-tres-secret"
NUMERO_ID = "123456789012345"
MESSAGE = OutboundMessage(to="+33612345678", text="Je serai en retard de 20 minutes.")


@pytest.fixture
def whatsapp_configure(monkeypatch):
    reglages = get_settings()
    monkeypatch.setattr(reglages, "message_provider", "whatsapp_cloud")
    monkeypatch.setattr(reglages, "whatsapp_token", JETON)
    monkeypatch.setattr(reglages, "whatsapp_phone_number_id", NUMERO_ID)
    return reglages


def _fournisseur(gestionnaire, monkeypatch) -> WhatsAppCloudProvider:
    from app.providers.messaging import whatsapp as module

    monkeypatch.setattr(module, "client_http",
                        lambda timeout=30: httpx.AsyncClient(transport=httpx.MockTransport(gestionnaire)))
    return WhatsAppCloudProvider()


async def test_la_requete_respecte_le_contrat_de_lapi(whatsapp_configure, monkeypatch):
    vues: dict[str, Any] = {}

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        vues["methode"] = requete.method
        vues["url"] = str(requete.url)
        vues["headers"] = dict(requete.headers)
        vues["corps"] = json.loads(requete.content)
        return httpx.Response(200, json={"messages": [{"id": "wamid.ABC"}]})

    resultat = await _fournisseur(gestionnaire, monkeypatch).send(MESSAGE)

    assert vues["methode"] == "POST"
    assert vues["url"] == f"https://graph.facebook.com/v21.0/{NUMERO_ID}/messages"
    assert vues["headers"]["authorization"] == f"Bearer {JETON}"
    assert vues["corps"]["messaging_product"] == "whatsapp"
    assert vues["corps"]["type"] == "text"
    assert vues["corps"]["text"]["body"] == "Je serai en retard de 20 minutes."
    # Meta attend un numero sans le signe plus.
    assert vues["corps"]["to"] == "33612345678"
    assert resultat.provider_message_id == "wamid.ABC"


async def test_le_numero_est_normalise_quel_que_soit_le_format(whatsapp_configure, monkeypatch):
    vues: dict[str, Any] = {}

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        vues["to"] = json.loads(requete.content)["to"]
        return httpx.Response(200, json={"messages": [{"id": "wamid.X"}]})

    fournisseur = _fournisseur(gestionnaire, monkeypatch)
    await fournisseur.send(OutboundMessage(to="33612345678", text="salut"))
    assert vues["to"] == "33612345678"


@pytest.mark.parametrize("manquant", ["whatsapp_token", "whatsapp_phone_number_id"])
async def test_sans_configuration_aucun_appel_ne_part(whatsapp_configure, monkeypatch, manquant):
    monkeypatch.setattr(whatsapp_configure, manquant, None)

    def interdit(requete: httpx.Request) -> httpx.Response:
        pytest.fail("aucune requete ne doit partir sans configuration")

    with pytest.raises(ProviderNotConfigured) as erreur:
        await _fournisseur(interdit, monkeypatch).send(MESSAGE)
    assert "WHATSAPP" in str(erreur.value)


@pytest.mark.parametrize("code", [400, 401, 403, 429, 500, 503])
async def test_les_erreurs_http_sont_traduites_sans_divulguer_le_jeton(
    whatsapp_configure, monkeypatch, code
):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(code, json={"error": {"message": "hors fenetre de 24 heures",
                                                    "code": 131047}})

    with pytest.raises(ProviderFailure) as erreur:
        await _fournisseur(gestionnaire, monkeypatch).send(MESSAGE)
    message = str(erreur.value)
    assert str(code) in message
    assert JETON not in message


async def test_delai_depasse(whatsapp_configure, monkeypatch):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("trop long", request=requete)

    with pytest.raises(ProviderFailure) as erreur:
        await _fournisseur(gestionnaire, monkeypatch).send(MESSAGE)
    assert "delai" in str(erreur.value).lower()


async def test_panne_reseau(whatsapp_configure, monkeypatch):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("injoignable")

    with pytest.raises(ProviderFailure):
        await _fournisseur(gestionnaire, monkeypatch).send(MESSAGE)


async def test_reponse_illisible(whatsapp_configure, monkeypatch):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>erreur passerelle</html>",
                              headers={"content-type": "text/html"})

    with pytest.raises(ProviderFailure) as erreur:
        await _fournisseur(gestionnaire, monkeypatch).send(MESSAGE)
    assert "illisible" in str(erreur.value)


@pytest.mark.parametrize("charge", [{}, {"messages": []}, {"messages": [{}]}])
async def test_une_reponse_de_succes_sans_identifiant_reste_un_succes(
    whatsapp_configure, monkeypatch, charge
):
    """L'identifiant sert au suivi, pas a la remise: son absence ne doit pas faire echouer l'envoi."""
    resultat = await _fournisseur(lambda r: httpx.Response(200, json=charge), monkeypatch).send(MESSAGE)
    assert resultat.provider == "whatsapp_cloud"
    assert resultat.provider_message_id is None


async def test_la_fabrique_suit_la_configuration(monkeypatch):
    reglages = get_settings()
    monkeypatch.setattr(reglages, "message_provider", "whatsapp_cloud")
    assert get_message_provider().name == "whatsapp_cloud"

    monkeypatch.setattr(reglages, "message_provider", "disabled")
    fournisseur = get_message_provider()
    assert fournisseur.name == "disabled"
    with pytest.raises(ProviderNotConfigured) as erreur:
        await fournisseur.send(MESSAGE)
    assert "MESSAGE_PROVIDER" in str(erreur.value)
