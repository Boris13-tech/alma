"""Abonnement des appareils aux notifications Web Push."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, rate_limit
from app.config import get_settings
from app.core.errors import AlmaError
from app.db import get_session
from app.models import PushSubscription, User
from app.providers.notifications.dispatcher import notifier_appareils
from app.providers.notifications.webpush import empreinte_endpoint
from app.schemas import AbonnementIn, AbonnementOut, CleePubliqueOut

router = APIRouter(prefix="/push", tags=["notifications"])


@router.get("/key", response_model=CleePubliqueOut)
async def cle_publique() -> CleePubliqueOut:
    """L'interface a besoin de savoir si les notifications sont possibles avant de les proposer."""
    settings = get_settings()
    return CleePubliqueOut(
        enabled=settings.push_enabled,
        public_key=settings.vapid_public_key or None,
    )


@router.get("/subscriptions", response_model=list[AbonnementOut])
async def lister_abonnements(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> list[AbonnementOut]:
    rows = await session.execute(
        select(PushSubscription).where(PushSubscription.user_id == user.id)
        .order_by(PushSubscription.created_at)
    )
    return [
        AbonnementOut(id=a.id, appareil=a.appareil, endpoint_hash=a.endpoint_hash,
                      last_success_at=a.last_success_at)
        for a in rows.scalars().all()
    ]


@router.post("/subscribe", response_model=AbonnementOut, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(rate_limit)])
async def abonner(
    payload: AbonnementIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AbonnementOut:
    if not get_settings().push_enabled:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Les notifications ne sont pas configurees sur ce serveur.")
    empreinte = empreinte_endpoint(payload.endpoint)
    row = await session.execute(
        select(PushSubscription).where(
            PushSubscription.user_id == user.id, PushSubscription.endpoint_hash == empreinte
        )
    )
    abonnement = row.scalar_one_or_none()
    if abonnement is None:
        abonnement = PushSubscription(user_id=user.id, endpoint_hash=empreinte)
        session.add(abonnement)
    abonnement.endpoint = payload.endpoint
    abonnement.p256dh = payload.p256dh
    abonnement.auth = payload.auth
    abonnement.appareil = payload.appareil or "Cet appareil"
    await session.commit()
    return AbonnementOut(id=abonnement.id, appareil=abonnement.appareil,
                         endpoint_hash=abonnement.endpoint_hash,
                         last_success_at=abonnement.last_success_at)


@router.post("/unsubscribe", status_code=status.HTTP_204_NO_CONTENT,
             response_class=Response, response_model=None)
async def desabonner(
    payload: AbonnementIn,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    row = await session.execute(
        select(PushSubscription).where(
            PushSubscription.user_id == user.id,
            PushSubscription.endpoint_hash == empreinte_endpoint(payload.endpoint),
        )
    )
    abonnement = row.scalar_one_or_none()
    if abonnement is not None:
        await session.delete(abonnement)
        await session.commit()


@router.post("/test", dependencies=[Depends(rate_limit)])
async def notification_de_test(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> dict:
    """Permet de verifier tout de suite que les notifications arrivent bien sur l'appareil."""
    try:
        envoyes = await notifier_appareils(
            session, user, "Alma", "Voila a quoi ressemblera un rappel.", "/"
        )
    except AlmaError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    await session.commit()
    if envoyes == 0:
        return {"status": "failure",
                "message": "Aucun appareil n'a recu la notification. Verifie l'autorisation du navigateur."}
    return {"status": "success", "message": f"Notification envoyee a {envoyes} appareil(s)."}
