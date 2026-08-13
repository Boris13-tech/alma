"""Connexion des comptes externes (Google, Microsoft) par l'utilisateur lui-meme.

Trois principes gouvernent ce module:

- l'adresse de retour est derivee de la configuration du serveur, jamais lue dans la requete;
- le state est imprevisible, lie a l'utilisateur, a duree de vie courte et consommable une fois;
- aucun jeton ne sort d'ici: l'API ne renvoie que l'etat de connexion et le libelle du compte.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, rate_limit
from app.config import get_settings
from app.core.errors import AlmaError, ProviderNotConfigured
from app.core.logging import log_event
from app.db import get_session
from app.models import User
from app.providers import oauth_flow
from app.providers.user_tokens import vider_cache
from app.schemas import ConnexionOut
from app.services import oauth_store

logger = logging.getLogger("alma.connexions")
router = APIRouter(prefix="/connexions", tags=["connexions"])


def _service(nom: str) -> oauth_flow.ServiceOAuth:
    """Le nom vient de l'URL: il est valide contre une liste fermee."""
    try:
        return oauth_flow.service_par_nom(nom)
    except ProviderNotConfigured as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Service inconnu.") from exc


def _retour_interface(succes: bool, service: str) -> RedirectResponse:
    """Retour vers les reglages. Aucun jeton dans l'adresse: seulement un indicateur d'issue."""
    settings = get_settings()
    etat = "succes" if succes else "echec"
    cible = f"{settings.frontend_origin.rstrip('/')}/reglages?connexion={service}&resultat={etat}"
    return RedirectResponse(cible, status_code=status.HTTP_303_SEE_OTHER)


@router.get("", response_model=list[ConnexionOut])
async def lister(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> list[ConnexionOut]:
    """Etat des connexions de l'utilisateur courant. Ne contient aucun element sensible."""
    return [
        ConnexionOut(provider=c.provider, connected=c.connected, account=c.account,
                     connected_since=c.connected_since)
        for c in await oauth_store.list_connections(session, user.id)
    ]


@router.get("/{service}/start", dependencies=[Depends(rate_limit)])
async def demarrer(
    service: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Prepare un parcours de connexion et renvoie l'adresse a ouvrir.

    L'adresse est renvoyee plutot que suivie par une redirection: l'appel vient d'un fetch
    authentifie par cookie, et c'est le navigateur qui doit naviguer ensuite.
    """
    definition = _service(service)
    settings = get_settings()
    try:
        redirect_uri = definition.redirect_uri(settings)
        state = await oauth_store.creer_state(session, user.id, definition.nom, redirect_uri)
        url = oauth_flow.url_de_connexion(definition, settings, state)
    except ProviderNotConfigured as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    await session.commit()
    log_event(logger, "oauth.parcours_demarre", user_id=user.id, provider=definition.nom)
    return {"url": url}


@router.get("/{service}/callback")
async def retour(
    service: str,
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Retour du service apres autorisation.

    Cette route n'exige pas de session applicative: c'est le state, lie a l'utilisateur, qui
    identifie a qui rattacher la connexion. Un state absent, inconnu, expire, deja consomme ou
    portant sur un autre service fait echouer le parcours sans rien enregistrer.
    """
    definition = _service(service)

    if error or not code or not state:
        # Refus de l'utilisateur cote Google/Microsoft, ou appel malforme.
        log_event(logger, "oauth.retour_invalide", provider=definition.nom,
                  cause="refus_ou_parametres_manquants")
        return _retour_interface(False, definition.nom)

    enregistrement = await oauth_store.consommer_state(session, definition.nom, state)
    if enregistrement is None:
        log_event(logger, "oauth.state_refuse", provider=definition.nom)
        await session.commit()
        return _retour_interface(False, definition.nom)

    try:
        charge = await oauth_flow.echanger_le_code(definition, code)
        jeton_acces = charge["access_token"]
        identifiant, libelle = await oauth_flow.identifier_le_compte(definition, jeton_acces)
        await oauth_store.save_connection(
            session,
            user_id=enregistrement.user_id,
            provider=definition.nom,
            access_token=jeton_acces,
            refresh_token=charge.get("refresh_token"),
            expires_in=int(charge.get("expires_in", 3600)),
            scopes=charge.get("scope"),
            account_label=libelle,
            provider_account_id=identifiant,
        )
    except AlmaError as exc:
        # Le detail reste dans le journal du serveur; la personne voit un message simple.
        log_event(logger, "oauth.echange_echoue", provider=definition.nom, raison=str(exc))
        await session.commit()
        return _retour_interface(False, definition.nom)

    vider_cache(enregistrement.user_id)
    await session.commit()
    log_event(logger, "oauth.compte_connecte", user_id=enregistrement.user_id,
              provider=definition.nom)
    return _retour_interface(True, definition.nom)


@router.delete("/{service}", status_code=status.HTTP_204_NO_CONTENT,
               response_class=Response, response_model=None)
async def deconnecter(
    service: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Supprime reellement la connexion et les jetons chiffres de l'utilisateur courant."""
    definition = _service(service)
    supprime = await oauth_store.delete_connection(session, user.id, definition.nom)
    vider_cache(user.id)
    await session.commit()
    if not supprime:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucun compte connecte pour ce service.")
