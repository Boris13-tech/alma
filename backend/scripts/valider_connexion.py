"""Validation d'une connexion reelle a Google Agenda ou Microsoft Outlook.

    python scripts/valider_connexion.py --utilisateur tante@exemple.fr --service google

Ce script est le seul moyen honnete de repondre a la question « est-ce que ca marche vraiment ».
Il ne se contente pas d'un code 200 renvoye par Alma: apres chaque action, il relit le calendrier
distant et verifie que l'evenement y est reellement, ou qu'il en a reellement disparu.

Il n'affiche jamais de jeton. Il verifie au passage que les jetons stockes sont bien chiffres au
repos, en relisant la colonne en SQL brut.

Aucun secret n'est demande en ligne de commande: tout vient du .env deja en place.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import timedelta

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))

from sqlalchemy import select, text  # noqa: E402

from app.core.time import to_local, utcnow  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import User  # noqa: E402
from app.providers.calendar.base import CalendarEventDTO  # noqa: E402
from app.providers.calendar.factory import get_calendar_provider_for_user  # noqa: E402
from app.services import oauth_store  # noqa: E402

TITRE_TEST = "Rendez-vous de validation Alma"

VERT, ROUGE, JAUNE, GRIS = "\033[32m", "\033[31m", "\033[33m", "\033[0m"
resultats: list[tuple[str, bool | None, str]] = []


def noter(etape: str, succes: bool | None, detail: str = "") -> None:
    marque = {True: f"{VERT}OK{GRIS}", False: f"{ROUGE}ECHEC{GRIS}", None: f"{JAUNE}IGNORE{GRIS}"}[succes]
    print(f"  [{marque}] {etape}" + (f" — {detail}" if detail else ""))
    resultats.append((etape, succes, detail))


async def valider(email: str, service: str) -> int:
    async with SessionLocal() as session:
        try:
            utilisateur = (
                await session.execute(select(User).where(User.email == email.lower()))
            ).scalar_one_or_none()
        except Exception as exc:  # noqa: BLE001
            print(f"{ROUGE}Base inaccessible: {exc.__class__.__name__}.{GRIS}")
            print("Verifie DATABASE_URL et applique les migrations: alembic upgrade head")
            return 2
        if utilisateur is None:
            print(f"{ROUGE}Aucun compte Alma pour {email}.{GRIS}")
            return 2

        print(f"\nValidation « {service} » pour {utilisateur.display_name} ({email})\n")

        # 1. La connexion existe-t-elle ?
        compte = await oauth_store.get_connection(session, utilisateur.id, service)
        if compte is None:
            noter("connexion enregistree", False, "relie d'abord le compte depuis les reglages")
            return 1
        noter("connexion enregistree", True, compte.account_label or "compte sans libelle")

        # 2. Les jetons sont-ils chiffres au repos ?
        brut = (
            await session.execute(
                text("SELECT access_token, refresh_token FROM connected_accounts WHERE id = :id"),
                {"id": compte.id},
            )
        ).one()
        chiffres = all(valeur is None or valeur.startswith("gAAAAA") for valeur in brut)
        clair = compte.access_token and compte.access_token in (brut[0] or "")
        noter("jetons chiffres en base", bool(chiffres and not clair),
              "lecture SQL brute: aucune valeur lisible" if chiffres else "VALEUR EN CLAIR DETECTEE")

        presence_refresh = bool(compte.refresh_token)
        noter("refresh token present", presence_refresh,
              "" if presence_refresh else "la connexion expirera dans une heure; "
                                          "verifie access_type=offline et prompt=consent")

        # 3. Le bon fournisseur est-il choisi pour cet utilisateur ?
        fournisseur = await get_calendar_provider_for_user(session, utilisateur)
        attendu = {"google": "google", "microsoft": "microsoft_graph"}[service]
        noter("fournisseur choisi pour cet utilisateur", fournisseur.name == attendu,
              f"obtenu: {fournisseur.name}")
        if fournisseur.name != attendu:
            return 1

        # 4. Lecture reelle du calendrier distant.
        debut = utcnow() - timedelta(days=1)
        try:
            evenements = await fournisseur.list_events(utilisateur.id, debut, debut + timedelta(days=8))
            noter("lecture de l'agenda distant", True, f"{len(evenements)} evenement(s) sur 8 jours")
        except Exception as exc:  # noqa: BLE001
            noter("lecture de l'agenda distant", False, f"{exc}")
            return 1

        # 5. Creation, puis relecture pour confirmer que l'evenement existe vraiment.
        depart = (utcnow() + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
        try:
            cree = await fournisseur.create_event(
                utilisateur.id,
                CalendarEventDTO(id="", title=TITRE_TEST, start_at=depart,
                                 end_at=depart + timedelta(minutes=30),
                                 location="Validation", description="Cree par le script de validation"),
            )
            noter("creation d'un evenement", True, f"identifiant distant: {cree.id[:12]}...")
        except Exception as exc:  # noqa: BLE001
            noter("creation d'un evenement", False, f"{exc}")
            return 1

        apres = await fournisseur.list_events(utilisateur.id, debut, debut + timedelta(days=8))
        retrouve = next((e for e in apres if e.id == cree.id), None)
        noter("evenement reellement present dans l'agenda distant", retrouve is not None,
              "verifie par relecture, pas par le code de retour")

        # 6. L'heure est-elle la bonne ? C'est le piege classique des fuseaux.
        if retrouve is not None:
            ecart = abs((retrouve.start_at - depart).total_seconds())
            locale_attendue = to_local(depart, utilisateur.timezone).strftime("%d/%m %H:%M")
            locale_obtenue = to_local(retrouve.start_at, utilisateur.timezone).strftime("%d/%m %H:%M")
            noter("heure conservee (fuseau)", ecart < 60,
                  f"demande {locale_attendue}, relu {locale_obtenue}")
            print(f"      {GRIS}Ouvre maintenant ton agenda et verifie que « {TITRE_TEST} »"
                  f" apparait bien le {locale_attendue}.{GRIS}")

        # 7. Suppression, puis relecture pour confirmer la disparition.
        try:
            await fournisseur.delete_event(utilisateur.id, cree.id)
            noter("suppression de l'evenement", True)
        except Exception as exc:  # noqa: BLE001
            noter("suppression de l'evenement", False, f"{exc}")
            return 1

        restants = await fournisseur.list_events(utilisateur.id, debut, debut + timedelta(days=8))
        disparu = all(e.id != cree.id for e in restants)
        noter("evenement reellement disparu de l'agenda distant", disparu,
              "verifie par relecture")

        await session.commit()

    echecs = [etape for etape, succes, _ in resultats if succes is False]
    print()
    if echecs:
        print(f"{ROUGE}{len(echecs)} verification(s) en echec: {', '.join(echecs)}{GRIS}")
        return 1
    print(f"{VERT}Toutes les verifications sont passees pour {service}.{GRIS}")
    print(f"{GRIS}Confirme visuellement dans ton agenda que plus aucun « {TITRE_TEST} » n'y figure.{GRIS}")
    return 0


def main() -> None:
    parseur = argparse.ArgumentParser(description=__doc__)
    parseur.add_argument("--utilisateur", required=True, help="adresse du compte Alma")
    parseur.add_argument("--service", required=True, choices=["google", "microsoft"])
    arguments = parseur.parse_args()
    raise SystemExit(asyncio.run(valider(arguments.utilisateur, arguments.service)))


if __name__ == "__main__":
    main()
