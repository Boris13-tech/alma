"""Fournisseur Anthropic: format d'appel, lecture des reponses, erreurs.

Ces tests n'utilisent aucune cle et n'appellent pas le reseau: un transport httpx simule renvoie
des reponses au format reel de l'API Messages. C'est le vrai code d'appel qui est exerce, pas une
imitation, ce qui est le seul moyen honnete de verifier ce chemin sans cle.
"""
from __future__ import annotations

from typing import Any

import httpx
import pytest

from app.agent.llm.anthropic_provider import AnthropicProvider
from app.agent.llm.factory import get_llm_provider, set_llm_provider
from app.config import get_settings
from app.core.errors import ProviderFailure, ProviderNotConfigured

OUTILS = [{"name": "create_task", "description": "Cree une tache", "input_schema": {"type": "object"}}]


def _provider(gestionnaire) -> AnthropicProvider:
    transport = httpx.MockTransport(gestionnaire)
    return AnthropicProvider(client_factory=lambda: httpx.AsyncClient(transport=transport))


@pytest.fixture
def cle_configuree(monkeypatch):
    reglages = get_settings()
    monkeypatch.setattr(reglages, "anthropic_api_key", "sk-ant-cle-de-test")
    monkeypatch.setattr(reglages, "anthropic_model", "claude-sonnet-4-5")
    return reglages


async def test_sans_cle_le_provider_le_dit_au_lieu_dappeler(monkeypatch):
    monkeypatch.setattr(get_settings(), "anthropic_api_key", None)
    provider = _provider(lambda requete: pytest.fail("aucun appel ne doit partir sans cle"))
    with pytest.raises(ProviderNotConfigured):
        await provider.complete("systeme", [{"role": "user", "content": "bonjour"}], OUTILS)


async def test_la_requete_respecte_le_contrat_de_lapi(cle_configuree):
    vues: dict[str, Any] = {}

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        vues["url"] = str(requete.url)
        vues["headers"] = dict(requete.headers)
        vues["corps"] = __import__("json").loads(requete.content)
        return httpx.Response(200, json={"content": [{"type": "text", "text": "Bonjour."}],
                                         "stop_reason": "end_turn"})

    await _provider(gestionnaire).complete("Tu es Alma.", [{"role": "user", "content": "bonjour"}], OUTILS)

    assert vues["url"].endswith("/v1/messages")
    assert vues["headers"]["x-api-key"] == "sk-ant-cle-de-test"
    assert vues["headers"]["anthropic-version"] == "2023-06-01"
    assert vues["corps"]["model"] == "claude-sonnet-4-5"
    assert vues["corps"]["system"] == "Tu es Alma."
    assert vues["corps"]["tools"] == OUTILS


async def test_une_reponse_texte_est_lue(cle_configuree):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "content": [{"type": "text", "text": "C'est note, Tantine."}],
            "stop_reason": "end_turn",
        })

    reponse = await _provider(gestionnaire).complete("s", [{"role": "user", "content": "ok"}], OUTILS)
    assert reponse.text == "C'est note, Tantine."
    assert reponse.tool_calls == []


async def test_un_appel_doutil_est_extrait(cle_configuree):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "content": [
                {"type": "text", "text": "Je note ca."},
                {"type": "tool_use", "id": "toolu_01", "name": "create_task",
                 "input": {"title": "Preparer le dossier", "due_at": "2026-08-12T08:00:00+02:00"}},
            ],
            "stop_reason": "tool_use",
        })

    reponse = await _provider(gestionnaire).complete("s", [{"role": "user", "content": "ok"}], OUTILS)
    assert reponse.stop_reason == "tool_use"
    assert len(reponse.tool_calls) == 1
    appel = reponse.tool_calls[0]
    assert (appel.id, appel.name) == ("toolu_01", "create_task")
    assert appel.input["title"] == "Preparer le dossier"
    # Les blocs bruts sont conserves: c'est ce qui permet de rejouer un historique fidele.
    assert reponse.blocks[1]["type"] == "tool_use"


async def test_plusieurs_outils_dans_une_seule_reponse(cle_configuree):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "content": [
                {"type": "tool_use", "id": "t1", "name": "create_reminder", "input": {"message": "a"}},
                {"type": "tool_use", "id": "t2", "name": "add_shopping_item", "input": {"items": []}},
            ],
            "stop_reason": "tool_use",
        })

    reponse = await _provider(gestionnaire).complete("s", [{"role": "user", "content": "ok"}], OUTILS)
    assert [appel.name for appel in reponse.tool_calls] == ["create_reminder", "add_shopping_item"]


@pytest.mark.parametrize(
    ("code", "attendu", "extrait"),
    [
        (401, ProviderNotConfigured, "refusee"),
        (429, ProviderFailure, "sature"),
        (500, ProviderFailure, "500"),
    ],
)
async def test_les_erreurs_http_sont_traduites(cle_configuree, code, attendu, extrait):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(code, json={"error": {"message": "boum"}})

    with pytest.raises(attendu) as erreur:
        await _provider(gestionnaire).complete("s", [{"role": "user", "content": "ok"}], OUTILS)
    assert extrait in str(erreur.value)


async def test_une_panne_reseau_ne_remonte_pas_brute(cle_configuree):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("dns injoignable")

    with pytest.raises(ProviderFailure) as erreur:
        await _provider(gestionnaire).complete("s", [{"role": "user", "content": "ok"}], OUTILS)
    assert "injoignable" in str(erreur.value)


async def test_le_choix_du_fournisseur_suit_la_configuration(monkeypatch):
    reglages = get_settings()
    set_llm_provider(None)
    monkeypatch.setattr(reglages, "llm_provider", "anthropic")
    assert get_llm_provider().name == "anthropic"
    monkeypatch.setattr(reglages, "llm_provider", "mock")
    assert get_llm_provider().name == "mock"


async def test_le_mode_mock_demarre_sans_cle_anthropic(monkeypatch):
    """Exigence de la phase 2: l'application doit fonctionner sans cle tant que LLM_PROVIDER=mock."""
    reglages = get_settings()
    set_llm_provider(None)
    monkeypatch.setattr(reglages, "llm_provider", "mock")
    monkeypatch.setattr(reglages, "anthropic_api_key", None)
    reponse = await get_llm_provider().complete("s", [{"role": "user", "content": "bonjour"}], OUTILS)
    assert reponse.text


async def test_un_delai_depasse_est_distingue_dune_panne(cle_configuree):
    """Le timeout doit avoir son propre message: la conduite a tenir n'est pas celle d'une panne."""
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("trop long", request=requete)

    with pytest.raises(ProviderFailure) as erreur:
        await _provider(gestionnaire).complete("s", [{"role": "user", "content": "ok"}], OUTILS)
    message = str(erreur.value)
    assert "n'a pas repondu" in message
    assert str(cle_configuree.anthropic_timeout_seconds) in message


async def test_le_delai_et_le_budget_de_jetons_viennent_de_la_configuration(cle_configuree, monkeypatch):
    monkeypatch.setattr(cle_configuree, "anthropic_max_tokens", 512)
    vues: dict[str, Any] = {}

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        vues["corps"] = __import__("json").loads(requete.content)
        return httpx.Response(200, json={"content": [], "stop_reason": "end_turn"})

    await _provider(gestionnaire).complete("s", [{"role": "user", "content": "ok"}], OUTILS)
    assert vues["corps"]["max_tokens"] == 512


async def test_une_reponse_illisible_ne_fait_pas_tomber_lagent(cle_configuree):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>maintenance</html>",
                              headers={"content-type": "text/html"})

    with pytest.raises(ProviderFailure) as erreur:
        await _provider(gestionnaire).complete("s", [{"role": "user", "content": "ok"}], OUTILS)
    assert "illisible" in str(erreur.value)


@pytest.mark.parametrize("charge", [
    {"stop_reason": "end_turn"},              # aucun bloc de contenu
    {"content": None},                        # contenu nul
    {"content": []},                          # contenu vide
])
async def test_une_reponse_sans_contenu_donne_une_reponse_vide_sans_erreur(cle_configuree, charge):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=charge)

    reponse = await _provider(gestionnaire).complete("s", [{"role": "user", "content": "ok"}], OUTILS)
    assert reponse.text == ""
    assert reponse.tool_calls == []


async def test_une_reponse_de_forme_inattendue_est_refusee(cle_configuree):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=["pas", "un", "objet"])

    with pytest.raises(ProviderFailure) as erreur:
        await _provider(gestionnaire).complete("s", [{"role": "user", "content": "ok"}], OUTILS)
    assert "inattendue" in str(erreur.value)


async def test_un_bloc_doutil_incomplet_est_ignore_sans_planter(cle_configuree):
    """Mieux vaut poursuivre avec ce qui est exploitable que perdre tout le tour."""
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "content": [
                {"type": "tool_use", "name": "create_task", "input": {}},          # sans id
                {"type": "tool_use", "id": "t2", "input": {}},                     # sans nom
                {"type": "tool_use", "id": "t3", "name": "create_task", "input": "pas un objet"},
                {"type": "quelque_chose_de_nouveau", "valeur": 1},                 # type inconnu
                {"type": "text", "text": "Je note."},
            ],
            "stop_reason": "tool_use",
        })

    reponse = await _provider(gestionnaire).complete("s", [{"role": "user", "content": "ok"}], OUTILS)
    assert reponse.text == "Je note."
    assert [appel.name for appel in reponse.tool_calls] == ["create_task"]
    assert reponse.tool_calls[0].input == {}


async def test_lechec_du_modele_est_annonce_a_la_personne_sans_detail_technique(client, monkeypatch):
    """Bout en bout: une panne du modele ne doit ni exposer une trace, ni faire croire a un succes."""
    from app.agent.llm.factory import set_llm_provider
    from tests.conftest import auth, register

    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-ant-cle-de-test")

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": {"message": "interne"}})

    set_llm_provider(_provider(gestionnaire))
    try:
        token = await register(client)
        reponse = await client.post("/api/chat/message",
                                    json={"message": "Ajoute du lait a mes courses"},
                                    headers=auth(token))
    finally:
        set_llm_provider(None)

    assert reponse.status_code == 200
    corps = reponse.json()
    assert "intelligence artificielle" in corps["reply"]
    assert corps["actions"] == []
    assert "500" not in corps["reply"]
    # Rien n'a ete ecrit en base: aucune action n'a ete inventee.
    assert (await client.get("/api/shopping", headers=auth(token))).json() == []
