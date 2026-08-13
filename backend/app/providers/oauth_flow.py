"""Definition commune des parcours OAuth Google et Microsoft.

Les deux services suivent le meme code d'autorisation; seuls les URL, les parametres et la
maniere de nommer le compte different. Tout est rassemble ici pour que la logique de securite
(state, adresse de retour, echange du code) n'existe qu'en un seul endroit.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from app.config import Settings, get_settings
from app.core.errors import ProviderFailure, ProviderNotConfigured
from app.providers.http import client_http, echec_reseau, lire_json

logger = logging.getLogger("alma.oauth")

GRAPH_ROOT = "https://graph.microsoft.com/v1.0"


@dataclass
class ServiceOAuth:
    nom: str
    libelle: str
    url_autorisation: str
    url_jeton: str
    scopes: str
    parametres_extra: dict[str, str]

    def redirect_uri(self, settings: Settings) -> str:
        """Adresse de retour, derivee d'une seule variable de configuration.

        Elle n'est jamais lue depuis la requete: accepter une adresse fournie par le client
        permettrait de detourner le code d'autorisation vers un site tiers.
        """
        return f"{settings.public_base_url.rstrip('/')}/api/connexions/{self.nom}/callback"

    def url_de_connexion(self, settings: Settings, state: str) -> str:
        parametres = {
            "client_id": self.client_id(settings),
            "redirect_uri": self.redirect_uri(settings),
            "response_type": "code",
            "scope": self.scopes_configures(settings),
            "state": state,
            **self.parametres_extra,
        }
        return f"{self.url_autorisation}?{urlencode(parametres)}"

    def client_id(self, settings: Settings) -> str:
        valeur = getattr(settings, f"{self._prefixe()}_client_id", None)
        if not valeur:
            raise ProviderNotConfigured(
                f"La connexion {self.libelle} n'est pas configuree sur ce serveur."
            )
        return valeur

    def client_secret(self, settings: Settings) -> str:
        valeur = getattr(settings, f"{self._prefixe()}_client_secret", None)
        if not valeur:
            raise ProviderNotConfigured(
                f"La connexion {self.libelle} n'est pas configuree sur ce serveur."
            )
        return valeur

    def scopes_configures(self, settings: Settings) -> str:
        return getattr(settings, f"{self.nom}_scopes", self.scopes)

    def _prefixe(self) -> str:
        return "google" if self.nom == "google" else "ms"

    def url_jeton_resolue(self, settings: Settings) -> str:
        if self.nom == "microsoft":
            return self.url_jeton.format(tenant=settings.ms_tenant_id or "common")
        return self.url_jeton


GOOGLE = ServiceOAuth(
    nom="google",
    libelle="Google",
    url_autorisation="https://accounts.google.com/o/oauth2/v2/auth",
    url_jeton="https://oauth2.googleapis.com/token",
    scopes="https://www.googleapis.com/auth/calendar openid email",
    # access_type et prompt sont necessaires pour obtenir un refresh token: sans eux, Google
    # renvoie uniquement un jeton d'acces de courte duree et la connexion expire au bout d'une heure.
    parametres_extra={"access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"},
)

MICROSOFT = ServiceOAuth(
    nom="microsoft",
    libelle="Microsoft",
    url_autorisation="https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize",
    url_jeton="https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
    scopes="offline_access Calendars.ReadWrite Mail.Send User.Read",
    parametres_extra={"response_mode": "query"},
)

SERVICES: dict[str, ServiceOAuth] = {GOOGLE.nom: GOOGLE, MICROSOFT.nom: MICROSOFT}


def service_par_nom(nom: str) -> ServiceOAuth:
    """Le nom vient de l'URL: il doit etre valide contre une liste fermee, jamais utilise tel quel."""
    service = SERVICES.get(nom)
    if service is None:
        raise ProviderNotConfigured("Service inconnu.")
    return service


def url_de_connexion(service: ServiceOAuth, settings: Settings, state: str) -> str:
    if service.nom == "microsoft":
        service = ServiceOAuth(
            **{
                **service.__dict__,
                "url_autorisation": service.url_autorisation.format(
                    tenant=settings.ms_tenant_id or "common"
                ),
            }
        )
    return service.url_de_connexion(settings, state)


async def echanger_le_code(service: ServiceOAuth, code: str) -> dict[str, Any]:
    """Echange le code d'autorisation contre des jetons.

    Ne journalise jamais la reponse: elle contient les jetons.
    """
    settings = get_settings()
    donnees = {
        "client_id": service.client_id(settings),
        "client_secret": service.client_secret(settings),
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": service.redirect_uri(settings),
    }
    try:
        async with client_http(20) as http:
            reponse = await http.post(service.url_jeton_resolue(settings), data=donnees)
    except httpx.HTTPError as exc:
        raise echec_reseau(f"La connexion {service.libelle}", exc) from exc

    if reponse.status_code != 200:
        # Le corps de la reponse peut contenir des elements sensibles: seul le code est retenu.
        raise ProviderFailure(
            f"{service.libelle} a refuse la connexion ({reponse.status_code})."
        )
    charge = lire_json(f"La connexion {service.libelle}", reponse)
    if not charge.get("access_token"):
        raise ProviderFailure(f"{service.libelle} n'a pas renvoye de jeton d'acces.")
    return charge


async def rafraichir_le_jeton(service: ServiceOAuth, refresh_token: str) -> dict[str, Any]:
    """Obtient un nouveau jeton d'acces a partir du refresh token d'un utilisateur."""
    settings = get_settings()
    donnees = {
        "client_id": service.client_id(settings),
        "client_secret": service.client_secret(settings),
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }
    try:
        async with client_http(20) as http:
            reponse = await http.post(service.url_jeton_resolue(settings), data=donnees)
    except httpx.HTTPError as exc:
        raise echec_reseau(f"L'authentification {service.libelle}", exc) from exc

    if reponse.status_code != 200:
        raise ProviderFailure(
            f"{service.libelle} a refuse le rafraichissement ({reponse.status_code})."
        )
    charge = lire_json(f"L'authentification {service.libelle}", reponse)
    if not charge.get("access_token"):
        raise ProviderFailure(f"{service.libelle} n'a pas renvoye de jeton d'acces.")
    return charge


async def identifier_le_compte(service: ServiceOAuth, access_token: str) -> tuple[str | None, str | None]:
    """Recupere un libelle affichable du compte connecte (adresse), pour que la personne sache
    quel compte est relie. Un echec ici n'empeche pas la connexion: ce n'est qu'un confort."""
    url = (
        "https://www.googleapis.com/oauth2/v2/userinfo"
        if service.nom == "google"
        else "https://graph.microsoft.com/v1.0/me"
    )
    try:
        async with client_http(15) as http:
            reponse = await http.get(url, headers={"Authorization": f"Bearer {access_token}"})
        if reponse.status_code != 200:
            return None, None
        charge = lire_json(service.libelle, reponse)
    except Exception:  # noqa: BLE001 - le confort ne doit jamais faire echouer la connexion
        return None, None
    if service.nom == "google":
        return charge.get("id"), charge.get("email")
    return charge.get("id"), charge.get("mail") or charge.get("userPrincipalName")
