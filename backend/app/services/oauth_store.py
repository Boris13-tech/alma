"""Stockage des comptes externes connectes, toujours dans le contexte d'un utilisateur.

Regle non negociable de ce module: aucune fonction ne prend un fournisseur sans user_id. Une
requete qui ne filtre pas sur l'utilisateur donnerait a un compte l'acces aux jetons d'un autre;
la signature elle-meme rend cette erreur impossible a ecrire.

Les jetons sont chiffres au repos par le type EncryptedString deja utilise pour les contacts. Ce
module ne remonte jamais un jeton vers l'API: seul le code des fournisseurs y accede.
"""
from __future__ import annotations

import hashlib
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.logging import log_event
from app.core.time import ensure_utc, utcnow
from app.models import ConnectedAccount, OAuthState

logger = logging.getLogger("alma.oauth")

FOURNISSEURS = ("google", "microsoft")


@dataclass
class Connexion:
    """Vue non sensible d'une connexion, destinee a l'interface."""

    provider: str
    connected: bool
    account: str | None = None
    connected_since: datetime | None = None


def empreinte(valeur: str) -> str:
    """Seule l'empreinte du state est conservee: la base ne permet pas de rejouer un parcours."""
    return hashlib.sha256(valeur.encode()).hexdigest()


# --------------------------------------------------------------------- comptes


async def get_connection(
    session: AsyncSession, user_id: str, provider: str
) -> ConnectedAccount | None:
    """Connexion d'un utilisateur pour un service donne, ou None."""
    resultat = await session.execute(
        select(ConnectedAccount).where(
            ConnectedAccount.user_id == user_id, ConnectedAccount.provider == provider
        )
    )
    return resultat.scalar_one_or_none()


async def list_connections(session: AsyncSession, user_id: str) -> list[Connexion]:
    """Etat de tous les services pour un utilisateur. Ne contient aucun jeton."""
    resultat = await session.execute(
        select(ConnectedAccount).where(ConnectedAccount.user_id == user_id)
    )
    par_service = {compte.provider: compte for compte in resultat.scalars().all()}
    return [
        Connexion(
            provider=service,
            connected=service in par_service,
            account=par_service[service].account_label if service in par_service else None,
            connected_since=par_service[service].created_at if service in par_service else None,
        )
        for service in FOURNISSEURS
    ]


async def save_connection(
    session: AsyncSession,
    user_id: str,
    provider: str,
    access_token: str,
    refresh_token: str | None,
    expires_in: int | None = None,
    scopes: str | None = None,
    account_label: str | None = None,
    provider_account_id: str | None = None,
) -> ConnectedAccount:
    """Enregistre ou remplace la connexion d'un utilisateur pour un service."""
    compte = await get_connection(session, user_id, provider)
    if compte is None:
        compte = ConnectedAccount(user_id=user_id, provider=provider)
        session.add(compte)
    compte.access_token = access_token
    # Google ne renvoie un refresh token qu'a la premiere autorisation: ne pas ecraser
    # l'existant par une valeur vide lors d'une reconnexion.
    if refresh_token:
        compte.refresh_token = refresh_token
    compte.expires_at = utcnow() + timedelta(seconds=expires_in) if expires_in else None
    compte.scopes = scopes
    compte.account_label = account_label
    compte.provider_account_id = provider_account_id
    await session.flush()
    log_event(logger, "oauth.connexion_enregistree", user_id=user_id, provider=provider)
    return compte


async def update_tokens(
    session: AsyncSession,
    user_id: str,
    provider: str,
    access_token: str,
    expires_in: int | None = None,
    refresh_token: str | None = None,
) -> None:
    """Met a jour les jetons apres un rafraichissement."""
    compte = await get_connection(session, user_id, provider)
    if compte is None:
        return
    compte.access_token = access_token
    if refresh_token:
        compte.refresh_token = refresh_token
    compte.expires_at = utcnow() + timedelta(seconds=expires_in) if expires_in else None
    await session.flush()


async def delete_connection(session: AsyncSession, user_id: str, provider: str) -> bool:
    """Supprime reellement la connexion et les jetons chiffres associes."""
    compte = await get_connection(session, user_id, provider)
    if compte is None:
        return False
    await session.delete(compte)
    await session.flush()
    log_event(logger, "oauth.connexion_supprimee", user_id=user_id, provider=provider)
    return True


# ----------------------------------------------------------------------- state


async def creer_state(
    session: AsyncSession, user_id: str, provider: str, redirect_uri: str
) -> str:
    """Genere un state imprevisible, lie a l'utilisateur, a duree de vie courte."""
    valeur = secrets.token_urlsafe(32)
    session.add(
        OAuthState(
            user_id=user_id,
            provider=provider,
            state_hash=empreinte(valeur),
            redirect_uri=redirect_uri,
            expires_at=utcnow() + timedelta(seconds=get_settings().oauth_state_ttl_seconds),
        )
    )
    await session.flush()
    return valeur


async def consommer_state(
    session: AsyncSession, provider: str, valeur: str
) -> OAuthState | None:
    """Valide et consomme un state. Retourne None si absent, expire, deja utilise, ou si le
    service ne correspond pas. La consommation est definitive: un rejeu echoue."""
    resultat = await session.execute(
        select(OAuthState).where(OAuthState.state_hash == empreinte(valeur))
    )
    state = resultat.scalar_one_or_none()
    if state is None:
        return None
    if state.provider != provider:
        return None
    if state.consumed_at is not None:
        log_event(logger, "oauth.state_rejoue", provider=provider)
        return None
    if ensure_utc(state.expires_at) < utcnow():
        log_event(logger, "oauth.state_expire", provider=provider)
        return None
    state.consumed_at = utcnow()
    await session.flush()
    return state


async def purger_states_expires(session: AsyncSession) -> int:
    """Nettoie les parcours abandonnes. Sans consequence fonctionnelle, evite l'accumulation."""
    resultat = await session.execute(
        select(OAuthState).where(OAuthState.expires_at < utcnow() - timedelta(days=1))
    )
    anciens = list(resultat.scalars().all())
    for state in anciens:
        await session.delete(state)
    await session.flush()
    return len(anciens)
