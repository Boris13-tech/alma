"""Obtention d'un jeton Microsoft a partir du jeton global d'environnement.

Module deprecie. La voie normale est desormais la connexion que l'utilisateur etablit lui-meme
depuis les reglages, geree par app/providers/user_tokens.py. Ce module reste pour les
installations mono-utilisateur configurees avant l'arrivee des comptes connectes.
"""
from __future__ import annotations

from app.config import get_settings
from app.core.errors import ProviderNotConfigured
from app.providers.oauth_flow import MICROSOFT, rafraichir_le_jeton

GRAPH_ROOT = "https://graph.microsoft.com/v1.0"


async def obtenir_jeton_global() -> str:
    """Jeton issu de la configuration globale. Aucun contexte utilisateur: usage deprecie."""
    settings = get_settings()
    repli = settings.ms_refresh_token
    if not repli:
        raise ProviderNotConfigured(
            "Aucun compte Microsoft n'est connecte, et aucun jeton global n'est configure."
        )
    charge = await rafraichir_le_jeton(MICROSOFT, repli)
    return charge["access_token"]
