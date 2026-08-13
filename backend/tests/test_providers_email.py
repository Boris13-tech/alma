"""Fournisseurs d'e-mail: SMTP et Microsoft Graph.

Ces tests exercent le vrai code d'envoi contre un serveur SMTP simule et un transport HTTP simule.
Ils prouvent que la requete est construite conformement au contrat documente et que les reponses
sont traitees correctement. Ils ne prouvent pas qu'un serveur SMTP reel ou Microsoft Graph accepte
ces requetes: cela demande un compte et un envoi reel.
"""
from __future__ import annotations

import smtplib
from typing import Any

import httpx
import pytest

from app.config import get_settings
from app.core.errors import ProviderFailure, ProviderNotConfigured
from app.providers.email.base import EmailMessage
from app.providers.email.factory import get_email_provider
from app.providers.email.graph import MicrosoftGraphEmailProvider
from app.providers.email.smtp import SmtpEmailProvider
from app.providers.user_tokens import ContexteUtilisateur

MESSAGE = EmailMessage(to="paul@example.com", subject="Disponibilite",
                       body="Bonjour Paul, je serai disponible demain.")


# --------------------------------------------------------------------------- SMTP


class ServeurSmtpSimule:
    """Reproduit la surface de smtplib.SMTP utilisee par le fournisseur."""

    derniere_instance: ServeurSmtpSimule | None = None

    def __init__(self, host: str, port: int, timeout: int = 0) -> None:
        self.host, self.port, self.timeout = host, port, timeout
        self.starttls_appele = False
        self.identifiants: tuple[str, str] | None = None
        self.message: Any = None
        self.ferme = False
        self.erreur_login: Exception | None = None
        self.erreur_envoi: Exception | None = None
        ServeurSmtpSimule.derniere_instance = self

    def __enter__(self) -> ServeurSmtpSimule:
        return self

    def __exit__(self, *args: Any) -> None:
        self.ferme = True

    def starttls(self) -> None:
        self.starttls_appele = True

    def login(self, utilisateur: str, mot_de_passe: str) -> None:
        if self.erreur_login:
            raise self.erreur_login
        self.identifiants = (utilisateur, mot_de_passe)

    def send_message(self, message: Any) -> None:
        if self.erreur_envoi:
            raise self.erreur_envoi
        self.message = message


@pytest.fixture
def smtp_configure(monkeypatch):
    reglages = get_settings()
    monkeypatch.setattr(reglages, "email_provider", "smtp")
    monkeypatch.setattr(reglages, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(reglages, "smtp_port", 587)
    monkeypatch.setattr(reglages, "smtp_user", "alma@example.com")
    monkeypatch.setattr(reglages, "smtp_password", "mot-de-passe-de-test")
    monkeypatch.setattr(reglages, "smtp_from", "alma@example.com")
    return reglages


def _brancher_smtp(monkeypatch) -> type[ServeurSmtpSimule]:
    monkeypatch.setattr(smtplib, "SMTP", ServeurSmtpSimule)
    return ServeurSmtpSimule


async def test_smtp_construit_un_message_conforme(smtp_configure, monkeypatch):
    _brancher_smtp(monkeypatch)
    resultat = await SmtpEmailProvider().send(MESSAGE)

    serveur = ServeurSmtpSimule.derniere_instance
    assert (serveur.host, serveur.port) == ("smtp.example.com", 587)
    assert serveur.starttls_appele, "la connexion doit etre chiffree avant l'authentification"
    assert serveur.identifiants == ("alma@example.com", "mot-de-passe-de-test")
    assert serveur.ferme, "la connexion doit etre refermee"

    envoye = serveur.message
    assert envoye["From"] == "alma@example.com"
    assert envoye["To"] == "paul@example.com"
    assert envoye["Subject"] == "Disponibilite"
    assert "disponible demain" in envoye.get_content()
    assert resultat.provider == "smtp"


async def test_smtp_sans_identifiants_nappelle_pas_login(smtp_configure, monkeypatch):
    monkeypatch.setattr(smtp_configure, "smtp_user", None)
    monkeypatch.setattr(smtp_configure, "smtp_password", None)
    _brancher_smtp(monkeypatch)
    await SmtpEmailProvider().send(MESSAGE)
    assert ServeurSmtpSimule.derniere_instance.identifiants is None


@pytest.mark.parametrize("manquant", ["smtp_host", "smtp_from"])
async def test_smtp_non_configure_echoue_avant_toute_connexion(smtp_configure, monkeypatch, manquant):
    monkeypatch.setattr(smtp_configure, manquant, None)

    def interdit(*args: Any, **kwargs: Any):
        pytest.fail("aucune connexion ne doit etre tentee sans configuration")

    monkeypatch.setattr(smtplib, "SMTP", interdit)
    with pytest.raises(ProviderNotConfigured) as erreur:
        await SmtpEmailProvider().send(MESSAGE)
    assert "SMTP" in str(erreur.value)


async def test_smtp_authentification_refusee(smtp_configure, monkeypatch):
    _brancher_smtp(monkeypatch)

    class AvecErreur(ServeurSmtpSimule):
        def login(self, utilisateur: str, mot_de_passe: str) -> None:
            raise smtplib.SMTPAuthenticationError(535, b"identifiants refuses")

    monkeypatch.setattr(smtplib, "SMTP", AvecErreur)
    with pytest.raises(ProviderFailure) as erreur:
        await SmtpEmailProvider().send(MESSAGE)
    # Le mot de passe ne doit jamais apparaitre dans le message d'erreur.
    assert "mot-de-passe-de-test" not in str(erreur.value)


async def test_smtp_serveur_indisponible(smtp_configure, monkeypatch):
    def refuse(*args: Any, **kwargs: Any):
        raise ConnectionRefusedError("connexion refusee")

    monkeypatch.setattr(smtplib, "SMTP", refuse)
    with pytest.raises(ProviderFailure):
        await SmtpEmailProvider().send(MESSAGE)


async def test_smtp_delai_depasse(smtp_configure, monkeypatch):
    def trop_long(*args: Any, **kwargs: Any):
        raise TimeoutError("le serveur ne repond pas")

    monkeypatch.setattr(smtplib, "SMTP", trop_long)
    with pytest.raises(ProviderFailure):
        await SmtpEmailProvider().send(MESSAGE)


async def test_smtp_refus_a_lenvoi(smtp_configure, monkeypatch):
    class AvecErreur(ServeurSmtpSimule):
        def send_message(self, message: Any) -> None:
            raise smtplib.SMTPRecipientsRefused({"paul@example.com": (550, b"boite inexistante")})

    monkeypatch.setattr(smtplib, "SMTP", AvecErreur)
    with pytest.raises(ProviderFailure):
        await SmtpEmailProvider().send(MESSAGE)


# --------------------------------------------------------------- Microsoft Graph


TOKEN = "jeton-graph-tres-secret"
CONTEXTE_GRAPH = ContexteUtilisateur(session=None, user_id="utilisateur-de-test")  # type: ignore[arg-type]


@pytest.fixture
def graph_configure(monkeypatch):
    """Court-circuite l'obtention du jeton: c'est l'appel d'envoi qui est teste ici."""
    from app.providers.email import graph as module_graph

    reglages = get_settings()
    monkeypatch.setattr(reglages, "email_provider", "graph")

    async def jeton(*args: Any, **kwargs: Any) -> str:
        return TOKEN

    monkeypatch.setattr(module_graph, "get_graph_token", jeton)
    return reglages


def _graph(gestionnaire, monkeypatch) -> MicrosoftGraphEmailProvider:
    """Branche un transport simule. Le fournisseur importe client_http par son nom: c'est donc
    la reference dans SON module qu'il faut remplacer."""
    from app.providers.email import graph as module_graph

    monkeypatch.setattr(module_graph, "client_http",
                        lambda timeout=30: httpx.AsyncClient(transport=httpx.MockTransport(gestionnaire)))
    return MicrosoftGraphEmailProvider(CONTEXTE_GRAPH)


async def test_graph_envoie_une_requete_conforme(graph_configure, monkeypatch):
    vues: dict[str, Any] = {}

    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        vues["methode"] = requete.method
        vues["url"] = str(requete.url)
        vues["headers"] = dict(requete.headers)
        vues["corps"] = __import__("json").loads(requete.content)
        return httpx.Response(202)

    resultat = await _graph(gestionnaire, monkeypatch).send(MESSAGE)

    assert vues["methode"] == "POST"
    assert vues["url"] == "https://graph.microsoft.com/v1.0/me/sendMail"
    assert vues["headers"]["authorization"] == f"Bearer {TOKEN}"

    message = vues["corps"]["message"]
    assert message["subject"] == "Disponibilite"
    assert message["body"]["contentType"] == "Text"
    assert "disponible demain" in message["body"]["content"]
    assert message["toRecipients"][0]["emailAddress"]["address"] == "paul@example.com"
    assert vues["corps"]["saveToSentItems"] is True
    assert resultat.provider == "microsoft_graph"


@pytest.mark.parametrize("code", [200, 202])
async def test_graph_accepte_les_reponses_de_succes(graph_configure, monkeypatch, code):
    resultat = await _graph(lambda r: httpx.Response(code), monkeypatch).send(MESSAGE)
    assert resultat.provider == "microsoft_graph"


@pytest.mark.parametrize("code", [400, 401, 403, 429, 500, 503])
async def test_graph_traduit_les_erreurs_http(graph_configure, monkeypatch, code):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        return httpx.Response(code, json={"error": {"code": "Refuse", "message": "details internes"}})

    with pytest.raises(ProviderFailure) as erreur:
        await _graph(gestionnaire, monkeypatch).send(MESSAGE)
    message = str(erreur.value)
    assert str(code) in message
    assert TOKEN not in message, "le jeton ne doit jamais apparaitre dans une erreur"


async def test_graph_delai_depasse(graph_configure, monkeypatch):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("trop long", request=requete)

    with pytest.raises(ProviderFailure) as erreur:
        await _graph(gestionnaire, monkeypatch).send(MESSAGE)
    assert "delai" in str(erreur.value).lower()


async def test_graph_panne_reseau(graph_configure, monkeypatch):
    def gestionnaire(requete: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("dns injoignable")

    with pytest.raises(ProviderFailure):
        await _graph(gestionnaire, monkeypatch).send(MESSAGE)


async def test_graph_sans_configuration_echoue_avant_lappel(monkeypatch):
    from app.providers.email import graph as module_graph

    async def refuse(*args: Any, **kwargs: Any) -> str:
        raise ProviderNotConfigured("Aucun compte Microsoft n'est connecte.")

    monkeypatch.setattr(module_graph, "get_graph_token", refuse)
    with pytest.raises(ProviderNotConfigured):
        await MicrosoftGraphEmailProvider(CONTEXTE_GRAPH).send(MESSAGE)


async def test_graph_sans_contexte_utilisateur_refuse_denvoyer():
    """Envoyer via Graph exige de savoir au nom de quel compte: sans contexte, on refuse."""
    with pytest.raises(ProviderNotConfigured) as erreur:
        await MicrosoftGraphEmailProvider().send(MESSAGE)
    assert "reglages" in str(erreur.value)


# ------------------------------------------------------------------- Fabrique


@pytest.mark.parametrize(
    ("reglage", "attendu"),
    [("smtp", "smtp"), ("graph", "microsoft_graph"), ("microsoft_graph", "microsoft_graph"),
     ("disabled", "disabled")],
)
async def test_la_fabrique_suit_la_configuration(monkeypatch, reglage, attendu):
    monkeypatch.setattr(get_settings(), "email_provider", reglage)
    assert get_email_provider().name == attendu


async def test_sans_fournisseur_lechec_est_explicite(monkeypatch):
    monkeypatch.setattr(get_settings(), "email_provider", "disabled")
    with pytest.raises(ProviderNotConfigured) as erreur:
        await get_email_provider().send(MESSAGE)
    assert "EMAIL_PROVIDER" in str(erreur.value)
