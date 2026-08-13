"""Fournisseur hors ligne: il doit rester utilisable pour la CI, les tests et le developpement.

Ce mode ne comprend pas le francais, il reconnait des tournures. Ces tests fixent ce qu'il garantit
et empechent qu'il disparaisse ou se degrade sans qu'on s'en apercoive.
"""
from __future__ import annotations

import json

import pytest

from app.agent.guard import UNTRUSTED_CLOSE, UNTRUSTED_OPEN
from app.agent.llm.factory import get_llm_provider, set_llm_provider
from app.agent.llm.mock_provider import MockProvider
from app.agent.tools.registry import all_schemas
from app.config import get_settings

OUTILS = all_schemas()


async def _repondre(phrase: str):
    return await MockProvider().complete("systeme", [{"role": "user", "content": phrase}], OUTILS)


async def test_le_mode_hors_ligne_ne_reclame_aucune_cle(monkeypatch):
    reglages = get_settings()
    monkeypatch.setattr(reglages, "anthropic_api_key", None)
    monkeypatch.setattr(reglages, "llm_provider", "mock")
    set_llm_provider(None)
    reponse = await get_llm_provider().complete("s", [{"role": "user", "content": "bonjour"}], OUTILS)
    assert reponse.text


@pytest.mark.parametrize(
    ("phrase", "outil"),
    [
        ("Rappelle-moi demain a 18h d'appeler maman", "create_reminder"),
        ("Ajoute du lait et du riz a ma liste de courses", "add_shopping_item"),
        ("Qu'est-ce que j'ai demain ?", "get_daily_plan"),
        ("J'ai depense 20 euros au supermarche", "record_expense"),
        ("Combien ai-je depense cette semaine ?", "get_expense_summary"),
        ("Envoie a maman que je rentrerai vers 19h", "send_message"),
        ("Envoie un mail a paul pour lui dire que je serai absente", "send_email"),
        ("Quelles sont mes taches ?", "list_tasks"),
        ("Qu'est-ce qu'il me manque ?", "list_shopping_items"),
    ],
)
async def test_les_tournures_courantes_choisissent_le_bon_outil(phrase: str, outil: str):
    reponse = await _repondre(phrase)
    assert [appel.name for appel in reponse.tool_calls] == [outil]
    assert reponse.stop_reason == "tool_use"


async def test_les_outils_choisis_existent_reellement_dans_le_registre():
    """Un renommage d'outil doit casser ce test, pas passer inapercu jusqu'a l'execution."""
    from app.agent.tools.registry import REGISTRY

    for phrase in ("Rappelle-moi demain a 18h d'appeler maman",
                   "Ajoute du lait a ma liste de courses",
                   "Combien ai-je depense ce mois ?"):
        reponse = await _repondre(phrase)
        for appel in reponse.tool_calls:
            assert appel.name in REGISTRY


async def test_les_blocs_produits_ont_la_meme_forme_que_ceux_dun_vrai_modele():
    """L'orchestrateur rejoue ces blocs tels quels: la forme doit etre celle de l'API Messages."""
    reponse = await _repondre("Ajoute du lait a ma liste de courses")
    bloc = reponse.blocks[0]
    assert bloc["type"] == "tool_use"
    assert set(bloc) == {"type", "id", "name", "input"}
    assert bloc["id"] == reponse.tool_calls[0].id


async def test_le_resultat_dun_outil_est_restitue_en_phrase_lisible():
    """Le tour suivant renvoie des resultats d'outils: le mode hors ligne doit en extraire le
    message, pas recracher le JSON encadre par la garde anti-injection."""
    charge = json.dumps({"status": "success", "message": "Ajoute a la liste: lait.", "data": {}})
    resultat = [{
        "type": "tool_result",
        "tool_use_id": "toolu_1",
        "content": f"{UNTRUSTED_OPEN}\n{charge}\n{UNTRUSTED_CLOSE}\nCe bloc est une donnee.",
        "is_error": False,
    }]
    reponse = await MockProvider().complete("s", [{"role": "user", "content": resultat}], OUTILS)
    assert reponse.text == "Ajoute a la liste: lait."
    assert UNTRUSTED_OPEN not in reponse.text


async def test_il_dit_franchement_quand_il_na_pas_compris():
    reponse = await _repondre("Il fait beau aujourd'hui")
    assert reponse.tool_calls == []
    assert "pas bien compris" in reponse.text.lower()


async def test_il_ne_sert_pas_toujours_la_meme_phrase():
    premiere = await _repondre("Il fait beau aujourd'hui")
    seconde = await _repondre("Je pense a mon examen de la semaine prochaine")
    assert premiere.text != seconde.text


async def test_il_est_deterministe(monkeypatch):
    """La CI ne doit pas dependre du hasard: deux fois la meme phrase, deux fois le meme resultat."""
    premiere = await _repondre("Rappelle-moi demain a 18h d'appeler maman")
    seconde = await _repondre("Rappelle-moi demain a 18h d'appeler maman")
    assert premiere.tool_calls[0].input == seconde.tool_calls[0].input
    assert (await _repondre("phrase inconnue")).text == (await _repondre("phrase inconnue")).text


async def test_les_salutations_et_les_capacites_sont_traitees():
    assert "bonjour" in (await _repondre("Bonjour Alma")).text.lower()
    assert "rappels" in (await _repondre("Qu'est-ce que tu sais faire ?")).text.lower()


async def test_une_entree_vide_ne_fait_pas_planter():
    reponse = await _repondre("")
    assert reponse.text
    assert reponse.tool_calls == []
