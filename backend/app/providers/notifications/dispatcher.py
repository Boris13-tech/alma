"""Livraison des rappels.

Trois canaux, du plus discret au plus present:
- in_app: le rappel est marque comme du, l'interface l'affiche a la prochaine ouverture;
- push: une notification arrive sur les appareils abonnes, meme application fermee;
- email: un e-mail est envoye, si un fournisseur est configure.

Le canal push est tente systematiquement quand des appareils sont abonnes, y compris pour un
rappel in_app: c'est ce qui fait la difference entre un rappel utile et un rappel decouvert trop
tard. L'echec du push ne fait pas echouer la livraison, il est journalise.
"""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AlmaError
from app.core.logging import log_event
from app.core.time import utcnow
from app.models import PushSubscription, Reminder, User
from app.providers.email.base import EmailMessage
from app.providers.email.factory import get_email_provider
from app.providers.notifications.webpush import envoyer_notification

logger = logging.getLogger("alma.notifications")


async def notifier_appareils(
    session: AsyncSession, user: User, titre: str, corps: str, url: str = "/"
) -> int:
    """Envoie une notification a tous les appareils abonnes. Retourne le nombre d'envois reussis."""
    rows = await session.execute(select(PushSubscription).where(PushSubscription.user_id == user.id))
    abonnements = list(rows.scalars().all())
    reussites = 0
    for abonnement in abonnements:
        if not (abonnement.endpoint and abonnement.p256dh and abonnement.auth):
            continue
        try:
            resultat = await envoyer_notification(
                abonnement.endpoint, abonnement.p256dh, abonnement.auth, titre, corps, url
            )
        except AlmaError as exc:
            log_event(logger, "push.failed", user_id=user.id, raison=str(exc))
            continue
        if resultat.expired:
            await session.delete(abonnement)
            log_event(logger, "push.subscription_removed", user_id=user.id)
            continue
        abonnement.last_success_at = utcnow()
        reussites += 1
    if reussites:
        log_event(logger, "push.delivered", user_id=user.id, appareils=reussites)
    return reussites


async def deliver(session: AsyncSession, reminder: Reminder, user: User) -> tuple[bool, str | None]:
    """Retourne (succes, erreur)."""
    envoyes = await notifier_appareils(session, user, "Alma", reminder.message, "/")

    if reminder.channel == "email":
        if not user.email:
            return False, "aucune adresse e-mail pour cet utilisateur"
        try:
            await get_email_provider().send(
                EmailMessage(to=user.email, subject="Rappel", body=reminder.message)
            )
        except AlmaError as exc:
            return False, str(exc)
        log_event(logger, "reminder.delivered", channel="email", reminder_id=reminder.id)
        return True, None

    if reminder.channel == "push" and envoyes == 0:
        return False, "aucun appareil abonne aux notifications"

    log_event(logger, "reminder.delivered", channel=reminder.channel,
              reminder_id=reminder.id, push=envoyes)
    return True, None
