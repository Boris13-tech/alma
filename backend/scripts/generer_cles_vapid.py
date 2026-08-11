"""Genere une paire de cles VAPID pour les notifications Web Push.

    python scripts/generer_cles_vapid.py

Copier les deux valeurs dans .env. La cle publique est transmise au navigateur, la cle privee
ne quitte jamais le serveur. Changer de paire invalide tous les abonnements existants: les
appareils devront reactiver les notifications.
"""
from __future__ import annotations

import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def _b64(donnees: bytes) -> str:
    return base64.urlsafe_b64encode(donnees).decode().rstrip("=")


def main() -> None:
    cle = ec.generate_private_key(ec.SECP256R1())
    publique = cle.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    privee = cle.private_numbers().private_value.to_bytes(32, "big")
    print(f"VAPID_PUBLIC_KEY={_b64(publique)}")
    print(f"VAPID_PRIVATE_KEY={_b64(privee)}")
    print("VAPID_SUBJECT=mailto:ton.adresse@example.com")


if __name__ == "__main__":
    main()
