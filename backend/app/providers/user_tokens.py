"""Obtention d'un jeton d'acces pour un utilisateur donne.

Deux sources, dans cet ordre:

1. le compte que l'utilisateur a lui-meme connecte depuis les reglages (voie normale);
2. a defaut, le jeton global des variables d'environnement (repli de developpement, deprecie).

Le repli n'est jamais utilise quand l'utilisateur possede une connexion enregistree: sinon deux
personnes se retrouveraient a lire le meme agenda.

Le cache est indexe par utilisateur et par service. Un cache global partagerait le jeton d'une
personne avec toutes les autres, ce qui est precisement le defaut que ce module corrige.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.errors import ProviderNotConfigured
from app.core.logging import log_event
from app.providers.oauth_flow import GOOGLE, MICROSOFT, ServiceOAuth, rafraichir_le_jeton
from app.services import oauth_store

logger = logging.getLogger("alma.oauth")

# cle: (user_id, service) -> (jeton, expiration epoch)
_cache: dict[tuple[str, str], tuple[str, float]] = {}
MARGE_SECONDES = 60


@dataclass
class ContexteUtilisateur:
    """Ce qu'il faut pour obtenir un jeton: qui, et avec quelle session de base."""

    session: AsyncSession
    user_id: str


def vider_cache(user_id: str | None = None) -> None:
    """Vide le cache, en entier ou pour un seul utilisateur (a la deconnexion d'un compte)."""
    if user_id is None:
        _cache.clear()
        return
    for cle in [cle for cle in _cache if cle[0] == user_id]:
        del _cache[cle]


def _repli_environnement(service: ServiceOAuth) -> str | None:
    settings = get_settings()
    if service.nom == "google":
        return settings.google_refresh_token
    return settings.ms_refresh_token


async def obtenir_jeton(contexte: ContexteUtilisateur, service: ServiceOAuth) -> str:
    """Jeton d'acces valide pour cet utilisateur et ce service."""
    cle = (contexte.user_id, service.nom)
    en_cache = _cache.get(cle)
    if en_cache and en_cache[1] > time.time() + MARGE_SECONDES:
        return en_cache[0]

    compte = await oauth_store.get_connection(contexte.session, contexte.user_id, service.nom)

    if compte is not None:
        # Un jeton d'acces encore valide evite un aller-retour.
        if compte.access_token and compte.expires_at:
            reste = compte.expires_at.timestamp() - time.time()
            if reste > MARGE_SECONDES:
                _cache[cle] = (compte.access_token, compte.expires_at.timestamp())
                return compte.access_token
        if not compte.refresh_token:
            raise ProviderNotConfigured(
                f"La connexion {service.libelle} doit etre refaite depuis les reglages."
            )
        charge = await rafraichir_le_jeton(service, compte.refresh_token)
        jeton = charge["access_token"]
        await oauth_store.update_tokens(
            contexte.session,
            contexte.user_id,
            service.nom,
            jeton,
            expires_in=int(charge.get("expires_in", 3600)),
            refresh_token=charge.get("refresh_token"),
        )
        _cache[cle] = (jeton, time.time() + int(charge.get("expires_in", 3600)))
        log_event(logger, "oauth.jeton_rafraichi", user_id=contexte.user_id, provider=service.nom)
        return jeton

    repli = _repli_environnement(service)
    if not repli:
        raise ProviderNotConfigured(
            f"Aucun compte {service.libelle} n'est connecte. Connecte-le depuis les reglages."
        )
    # Voie depreciee, conservee pour ne pas casser les installations existantes.
    log_event(logger, "oauth.repli_environnement", user_id=contexte.user_id, provider=service.nom)
    charge = await rafraichir_le_jeton(service, repli)
    jeton = charge["access_token"]
    _cache[cle] = (jeton, time.time() + int(charge.get("expires_in", 3600)))
    return jeton


async def get_google_token(contexte: ContexteUtilisateur) -> str:
    return await obtenir_jeton(contexte, GOOGLE)


async def get_graph_token(contexte: ContexteUtilisateur) -> str:
    return await obtenir_jeton(contexte, MICROSOFT)
