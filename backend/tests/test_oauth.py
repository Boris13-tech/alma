"""Connexion des comptes externes: parcours OAuth, stockage, et isolation entre utilisateurs.

Le parcours est exerce de bout en bout avec un transport HTTP simule jouant le role de Google et
de Microsoft. Cela prouve que notre code construit correctement le parcours et protege les jetons.
Cela ne prouve pas que Google ou Microsoft acceptent ces requetes: seul un vrai compte le
montrerait.
"""
from __future__ import annotations

import json
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import select, text

from app.config import get_settings
from app.core.time import utcnow
from app.db import SessionLocal
from app.models import ConnectedAccount, OAuthState
from app.providers import oauth_flow
from app.services import oauth_store
from tests.conftest import auth, register

ACCESS = "jeton-acces-tres-secret"
REFRESH = "refresh-token-tres-secret"
SECRET_CLIENT = "client-secret-tres-secret"


@pytest.fixture(autouse=True)
def oauth_configure(monkeypatch):
    reglages = get_settings()
    monkeypatch.setattr(reglages, "public_base_url", "https://alma.exemple.fr")
    monkeypatch.setattr(reglages, "frontend_origin", "https://alma.exemple.fr")
    monkeypatch.setattr(reglages, "google_client_id", "client-google")
    monkeypatch.setattr(reglages, "google_client_secret", SECRET_CLIENT)
    monkeypatch.setattr(reglages, "ms_client_id", "client-ms")
    monkeypatch.setattr(reglages, "ms_client_secret", SECRET_CLIENT)
    monkeypatch.setattr(reglages, "ms_tenant_id", "mon-tenant")
    return reglages


def _service_simule(monkeypatch, gestionnaire) -> None:
    monkeypatch.setattr(oauth_flow, "client_http",
                        lambda timeout=20: httpx.AsyncClient(transport=httpx.MockTransport(gestionnaire)))


def _reponse_standard(requete: httpx.Request) -> httpx.Response:
    """Repond comme le feraient Google et Microsoft: jetons, puis identite du compte."""
    if "userinfo" in str(requete.url) or str(requete.url).endswith("/me"):
        return httpx.Response(200, json={"id": "compte-123", "email": "tantine@example.com",
                                         "mail": "tantine@example.com"})
    return httpx.Response(200, json={
        "access_token": ACCESS, "refresh_token": REFRESH, "expires_in": 3600,
        "scope": "https://www.googleapis.com/auth/calendar",
    })


async def _demarrer(client, token: str, service: str = "google") -> str:
    """Lance un parcours et retourne le state genere."""
    reponse = await client.get(f"/api/connexions/{service}/start", headers=auth(token))
    assert reponse.status_code == 200, reponse.text
    parametres = parse_qs(urlparse(reponse.json()["url"]).query)
    return parametres["state"][0]


# --------------------------------------------------------------- authentification


async def test_un_visiteur_anonyme_ne_peut_pas_demarrer_de_parcours(client):
    assert (await client.get("/api/connexions/google/start")).status_code == 401
    assert (await client.get("/api/connexions")).status_code == 401
    assert (await client.delete("/api/connexions/google")).status_code == 401


async def test_un_service_inconnu_est_refuse(client):
    token = await register(client)
    assert (await client.get("/api/connexions/facebook/start", headers=auth(token))).status_code == 404


# --------------------------------------------------------------------- parcours


@pytest.mark.parametrize("service", ["google", "microsoft"])
async def test_ladresse_de_connexion_est_correctement_construite(client, service):
    token = await register(client)
    reponse = await client.get(f"/api/connexions/{service}/start", headers=auth(token))
    url = urlparse(reponse.json()["url"])
    parametres = {cle: valeurs[0] for cle, valeurs in parse_qs(url.query).items()}

    assert parametres["response_type"] == "code"
    # L'adresse de retour vient de la configuration du serveur, jamais de la requete.
    assert parametres["redirect_uri"] == f"https://alma.exemple.fr/api/connexions/{service}/callback"
    assert parametres["state"]
    if service == "google":
        assert url.netloc == "accounts.google.com"
        assert "calendar" in parametres["scope"]
        # Sans access_type=offline, Google ne renvoie pas de refresh token.
        assert parametres["access_type"] == "offline"
    else:
        assert "mon-tenant" in url.path
        assert "offline_access" in parametres["scope"]
        assert "Calendars.ReadWrite" in parametres["scope"]


async def test_les_scopes_restent_minimaux(client):
    """Aucun droit d'ecriture sur les fichiers ou les contacts n'est demande."""
    token = await register(client)
    reponse = await client.get("/api/connexions/google/start", headers=auth(token))
    scope = parse_qs(urlparse(reponse.json()["url"]).query)["scope"][0]
    assert "drive" not in scope
    assert "contacts" not in scope
    assert "gmail" not in scope


async def test_chaque_parcours_produit_un_state_different(client):
    token = await register(client)
    states = {await _demarrer(client, token) for _ in range(5)}
    assert len(states) == 5
    assert all(len(state) >= 32 for state in states)


async def test_seule_lempreinte_du_state_est_conservee(client):
    token = await register(client)
    state = await _demarrer(client, token)
    async with SessionLocal() as db:
        stocke = (await db.execute(select(OAuthState))).scalars().one()
    assert stocke.state_hash != state
    assert stocke.state_hash == oauth_store.empreinte(state)


async def test_un_parcours_complet_enregistre_la_connexion(client, monkeypatch):
    token = await register(client)
    state = await _demarrer(client, token)
    _service_simule(monkeypatch, _reponse_standard)

    retour = await client.get(f"/api/connexions/google/callback?code=code-valide&state={state}")
    assert retour.status_code == 303
    assert "resultat=succes" in retour.headers["location"]
    # Aucun jeton ne doit apparaitre dans l'adresse de retour.
    assert ACCESS not in retour.headers["location"]
    assert REFRESH not in retour.headers["location"]

    connexions = (await client.get("/api/connexions", headers=auth(token))).json()
    google = next(c for c in connexions if c["provider"] == "google")
    assert google["connected"] is True
    assert google["account"] == "tantine@example.com"


async def test_les_jetons_sont_chiffres_en_base(client, monkeypatch):
    token = await register(client)
    state = await _demarrer(client, token)
    _service_simule(monkeypatch, _reponse_standard)
    await client.get(f"/api/connexions/google/callback?code=code-valide&state={state}")

    async with SessionLocal() as db:
        brut = (await db.execute(text(
            "SELECT access_token, refresh_token FROM connected_accounts"))).one()
    assert ACCESS not in brut[0] and REFRESH not in brut[1]
    assert brut[0].startswith("gAAAAA") and brut[1].startswith("gAAAAA")

    # Dechiffres a la lecture, ils restent utilisables par le code des fournisseurs.
    async with SessionLocal() as db:
        compte = (await db.execute(select(ConnectedAccount))).scalars().one()
    assert compte.access_token == ACCESS
    assert compte.refresh_token == REFRESH


async def test_aucun_jeton_nest_expose_par_lapi(client, monkeypatch):
    token = await register(client)
    state = await _demarrer(client, token)
    _service_simule(monkeypatch, _reponse_standard)
    await client.get(f"/api/connexions/google/callback?code=code-valide&state={state}")

    corps = (await client.get("/api/connexions", headers=auth(token))).text
    assert ACCESS not in corps
    assert REFRESH not in corps
    assert SECRET_CLIENT not in corps
    assert "token" not in corps.lower()


# ------------------------------------------------------------------ state refuse


async def test_un_state_inconnu_est_refuse(client, monkeypatch):
    await register(client)
    _service_simule(monkeypatch, _reponse_standard)
    retour = await client.get("/api/connexions/google/callback?code=c&state=state-invente")
    assert "resultat=echec" in retour.headers["location"]

    async with SessionLocal() as db:
        assert (await db.execute(select(ConnectedAccount))).scalars().all() == []


async def test_un_state_expire_est_refuse(client, monkeypatch):
    token = await register(client)
    state = await _demarrer(client, token)
    async with SessionLocal() as db:
        enregistrement = (await db.execute(select(OAuthState))).scalars().one()
        enregistrement.expires_at = utcnow() - timedelta(seconds=1)
        await db.commit()

    _service_simule(monkeypatch, _reponse_standard)
    retour = await client.get(f"/api/connexions/google/callback?code=c&state={state}")
    assert "resultat=echec" in retour.headers["location"]
    async with SessionLocal() as db:
        assert (await db.execute(select(ConnectedAccount))).scalars().all() == []


async def test_un_state_ne_peut_pas_etre_rejoue(client, monkeypatch):
    token = await register(client)
    state = await _demarrer(client, token)
    _service_simule(monkeypatch, _reponse_standard)

    premier = await client.get(f"/api/connexions/google/callback?code=c1&state={state}")
    assert "resultat=succes" in premier.headers["location"]

    second = await client.get(f"/api/connexions/google/callback?code=c2&state={state}")
    assert "resultat=echec" in second.headers["location"]


async def test_un_state_dun_service_ne_vaut_pas_pour_un_autre(client, monkeypatch):
    token = await register(client)
    state = await _demarrer(client, token, "google")
    _service_simule(monkeypatch, _reponse_standard)

    retour = await client.get(f"/api/connexions/microsoft/callback?code=c&state={state}")
    assert "resultat=echec" in retour.headers["location"]


@pytest.mark.parametrize("parametres", ["", "?state=abc", "?code=abc", "?error=access_denied"])
async def test_un_retour_sans_code_ou_refuse_ne_casse_rien(client, parametres):
    await register(client)
    retour = await client.get(f"/api/connexions/google/callback{parametres}")
    assert retour.status_code == 303
    assert "resultat=echec" in retour.headers["location"]


async def test_un_echec_dechange_ne_laisse_aucune_connexion(client, monkeypatch):
    token = await register(client)
    state = await _demarrer(client, token)

    def refus(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "invalid_grant",
                                         "error_description": "code deja utilise"})

    _service_simule(monkeypatch, refus)
    retour = await client.get(f"/api/connexions/google/callback?code=perime&state={state}")

    assert "resultat=echec" in retour.headers["location"]
    # Le detail technique ne fuit pas dans l'adresse montree a la personne.
    assert "invalid_grant" not in retour.headers["location"]
    async with SessionLocal() as db:
        assert (await db.execute(select(ConnectedAccount))).scalars().all() == []


async def test_aucun_secret_dans_les_journaux(client, monkeypatch, caplog):
    token = await register(client)
    state = await _demarrer(client, token)
    _service_simule(monkeypatch, _reponse_standard)

    with caplog.at_level("DEBUG"):
        await client.get(f"/api/connexions/google/callback?code=code-valide&state={state}")

    # Seuls nos propres journaux sont verifies: le state circule necessairement dans l'URL de
    # retour, c'est le fonctionnement meme d'OAuth. Il est imprevisible, a usage unique et de
    # duree de vie courte, ce qui est la protection prevue. Les jetons, eux, ne doivent
    # apparaitre nulle part.
    journal = json.dumps([
        enregistrement.getMessage() for enregistrement in caplog.records
        if enregistrement.name.startswith("alma")
    ])
    assert ACCESS not in journal
    assert REFRESH not in journal
    assert SECRET_CLIENT not in journal
    assert state not in journal


# ------------------------------------------------------------------ deconnexion


async def test_deconnecter_supprime_reellement_les_jetons(client, monkeypatch):
    token = await register(client)
    state = await _demarrer(client, token)
    _service_simule(monkeypatch, _reponse_standard)
    await client.get(f"/api/connexions/google/callback?code=c&state={state}")

    supprime = await client.delete("/api/connexions/google", headers=auth(token))
    assert supprime.status_code == 204

    async with SessionLocal() as db:
        assert (await db.execute(select(ConnectedAccount))).scalars().all() == []

    connexions = (await client.get("/api/connexions", headers=auth(token))).json()
    assert next(c for c in connexions if c["provider"] == "google")["connected"] is False


async def test_deconnecter_un_service_non_connecte(client):
    token = await register(client)
    assert (await client.delete("/api/connexions/google", headers=auth(token))).status_code == 404


# ================================================================= ISOLATION


async def test_isolation_stricte_entre_deux_utilisateurs(client, monkeypatch):
    """Test critique: la connexion de A doit etre invisible et inutilisable pour B.

    Ce test echouerait si le code conservait un jeton dans une variable globale ou si une requete
    omettait le filtre par utilisateur.
    """
    token_a = await register(client, "a@example.com")
    token_b = await register(client, "b@example.com")

    # A connecte son compte Google.
    state_a = await _demarrer(client, token_a)
    _service_simule(monkeypatch, _reponse_standard)
    await client.get(f"/api/connexions/google/callback?code=code-de-a&state={state_a}")

    # 1. B ne voit pas la connexion de A.
    connexions_b = (await client.get("/api/connexions", headers=auth(token_b))).json()
    assert all(connexion["connected"] is False for connexion in connexions_b)
    assert all(connexion["account"] is None for connexion in connexions_b)

    # 2. B ne peut pas supprimer la connexion de A.
    assert (await client.delete("/api/connexions/google", headers=auth(token_b))).status_code == 404

    # 3. La connexion de A existe toujours.
    connexions_a = (await client.get("/api/connexions", headers=auth(token_a))).json()
    assert next(c for c in connexions_a if c["provider"] == "google")["connected"] is True

    # 4. Le magasin refuse structurellement de rendre la connexion de A a B.
    async with SessionLocal() as db:
        compte_a = (await db.execute(select(ConnectedAccount))).scalars().one()
        assert await oauth_store.get_connection(db, compte_a.user_id, "google") is not None
        autre = "b@example.com"
        from app.models import User

        utilisateur_b = (await db.execute(select(User).where(User.email == autre))).scalars().one()
        assert await oauth_store.get_connection(db, utilisateur_b.id, "google") is None


async def test_le_jeton_dun_utilisateur_nest_jamais_servi_a_un_autre(client, monkeypatch):
    """Le cache de jetons doit etre indexe par utilisateur. Un cache global ferait passer ce test
    a cote et donnerait le jeton de A a B."""
    from app.providers.user_tokens import ContexteUtilisateur, get_google_token, vider_cache

    vider_cache()
    token_a = await register(client, "a@example.com")
    await register(client, "b@example.com")

    state_a = await _demarrer(client, token_a)
    _service_simule(monkeypatch, _reponse_standard)
    await client.get(f"/api/connexions/google/callback?code=code-de-a&state={state_a}")

    from app.models import User

    async with SessionLocal() as db:
        utilisateurs = {u.email: u for u in (await db.execute(select(User))).scalars().all()}

        # A possede une connexion: il obtient son jeton.
        jeton_a = await get_google_token(
            ContexteUtilisateur(session=db, user_id=utilisateurs["a@example.com"].id))
        assert jeton_a == ACCESS

        # B n'a rien connecte et aucun repli global n'est configure: refus explicite.
        monkeypatch.setattr(get_settings(), "google_refresh_token", None)
        with pytest.raises(Exception) as erreur:
            await get_google_token(
                ContexteUtilisateur(session=db, user_id=utilisateurs["b@example.com"].id))
        assert "reglages" in str(erreur.value) or "connecte" in str(erreur.value)
    vider_cache()


async def test_le_calendrier_choisi_depend_de_lutilisateur(client, monkeypatch):
    """A connecte Google, B n'a rien: A doit viser Google, B le calendrier local."""
    from app.models import User
    from app.providers.calendar.factory import get_calendar_provider_for_user

    token_a = await register(client, "a@example.com")
    await register(client, "b@example.com")

    state_a = await _demarrer(client, token_a)
    _service_simule(monkeypatch, _reponse_standard)
    await client.get(f"/api/connexions/google/callback?code=code-de-a&state={state_a}")

    async with SessionLocal() as db:
        utilisateurs = {u.email: u for u in (await db.execute(select(User))).scalars().all()}
        fournisseur_a = await get_calendar_provider_for_user(db, utilisateurs["a@example.com"])
        fournisseur_b = await get_calendar_provider_for_user(db, utilisateurs["b@example.com"])

    assert fournisseur_a.name == "google"
    assert fournisseur_b.name == "local"


async def test_sans_aucune_connexion_le_calendrier_local_reste_utilisable(client):
    """Compatibilite: une personne qui ne connecte rien garde un agenda qui fonctionne."""
    token = await register(client)
    debut = utcnow().replace(microsecond=0).isoformat()
    cree = await client.post("/api/calendar/events",
                             json={"title": "Dentiste", "start_at": debut, "duration_minutes": 30},
                             headers=auth(token))
    assert cree.status_code == 201
    evenements = (await client.get("/api/calendar/events?days=2", headers=auth(token))).json()
    assert evenements[0]["title"] == "Dentiste"


# ------------------------------------------------------------------- le magasin


async def test_le_magasin_exige_toujours_un_utilisateur():
    """Garde-fou de conception: aucune fonction du magasin ne doit pouvoir etre appelee sans
    user_id. Cette signature rend l'erreur impossible a ecrire."""
    import inspect

    for nom in ("get_connection", "list_connections", "save_connection", "update_tokens",
                "delete_connection"):
        parametres = list(inspect.signature(getattr(oauth_store, nom)).parameters)
        assert "user_id" in parametres, f"{nom} doit exiger un user_id"


async def test_reconnecter_remplace_sans_dupliquer(client, monkeypatch):
    token = await register(client)
    _service_simule(monkeypatch, _reponse_standard)
    for _ in range(2):
        state = await _demarrer(client, token)
        await client.get(f"/api/connexions/google/callback?code=c&state={state}")

    async with SessionLocal() as db:
        comptes = (await db.execute(select(ConnectedAccount))).scalars().all()
    assert len(comptes) == 1


async def test_une_reconnexion_sans_refresh_token_conserve_lancien(client, monkeypatch):
    """Google ne renvoie le refresh token qu'a la premiere autorisation: l'ecraser par une valeur
    vide couperait la connexion au bout d'une heure."""
    token = await register(client)
    _service_simule(monkeypatch, _reponse_standard)
    state = await _demarrer(client, token)
    await client.get(f"/api/connexions/google/callback?code=c&state={state}")

    def sans_refresh(requete: httpx.Request) -> httpx.Response:
        if "userinfo" in str(requete.url) or str(requete.url).endswith("/me"):
            return httpx.Response(200, json={"id": "compte-123", "email": "tantine@example.com"})
        return httpx.Response(200, json={"access_token": "nouveau-jeton", "expires_in": 3600})

    _service_simule(monkeypatch, sans_refresh)
    state = await _demarrer(client, token)
    await client.get(f"/api/connexions/google/callback?code=c&state={state}")

    async with SessionLocal() as db:
        compte = (await db.execute(select(ConnectedAccount))).scalars().one()
    assert compte.access_token == "nouveau-jeton"
    assert compte.refresh_token == REFRESH


async def test_supprimer_un_utilisateur_supprime_ses_connexions(client, monkeypatch):
    from app.models import User

    token = await register(client)
    _service_simule(monkeypatch, _reponse_standard)
    state = await _demarrer(client, token)
    await client.get(f"/api/connexions/google/callback?code=c&state={state}")

    async with SessionLocal() as db:
        utilisateur = (await db.execute(select(User))).scalars().one()
        await db.delete(utilisateur)
        await db.commit()
        assert (await db.execute(select(ConnectedAccount))).scalars().all() == []


async def test_un_service_non_configure_le_dit_clairement(client, monkeypatch):
    token = await register(client)
    monkeypatch.setattr(get_settings(), "google_client_id", None)
    reponse = await client.get("/api/connexions/google/start", headers=auth(token))
    assert reponse.status_code == 503
    assert "pas configuree" in reponse.json()["detail"]


async def test_les_parcours_abandonnes_sont_purgeables(client):
    token = await register(client)
    await _demarrer(client, token)
    async with SessionLocal() as db:
        enregistrement = (await db.execute(select(OAuthState))).scalars().one()
        enregistrement.expires_at = utcnow() - timedelta(days=2)
        await db.commit()
        assert await oauth_store.purger_states_expires(db) == 1
        await db.commit()
        assert (await db.execute(select(OAuthState))).scalars().all() == []


def test_ladresse_de_retour_ne_vient_jamais_de_la_requete() -> Any:
    """Accepter une adresse de retour fournie par le client permettrait de detourner le code
    d'autorisation vers un site tiers."""
    import inspect

    source = inspect.getsource(oauth_flow.ServiceOAuth.redirect_uri)
    assert "settings.public_base_url" in source
    source_route = inspect.getsource(__import__("app.api.connexions", fromlist=["x"]))
    assert "request.query_params.get(\"redirect_uri\")" not in source_route


# ------------------------------------------------------- coherence configuration


def test_les_variables_documentees_sont_reellement_lues():
    """Une variable presente dans .env.example mais ignoree par la configuration se traduit par
    un reglage sans effet, sans aucun message: le pire cas pour qui deploie."""
    import pathlib
    import re

    from app.config import Settings

    exemple = pathlib.Path(__file__).resolve().parents[2] / ".env.example"
    if not exemple.exists():
        pytest.skip(".env.example absent du contexte de test backend")
    champs = set()
    for nom, champ in Settings.model_fields.items():
        champs.add(nom.upper())
        if isinstance(champ.validation_alias, str):
            champs.add(champ.validation_alias.upper())
    declarees = {
        ligne.split("=", 1)[0].strip()
        for ligne in exemple.read_text().splitlines()
        if re.match(r"^[A-Z][A-Z0-9_]*=", ligne.strip())
    }
    inconnues = declarees - champs
    assert not inconnues, f"variables documentees mais jamais lues: {sorted(inconnues)}"
