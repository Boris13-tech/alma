"""Client HTTP partage par les fournisseurs externes.

Un seul point de creation, pour deux raisons: le delai d'attente est defini au meme endroit, et
les tests peuvent brancher un transport simule afin d'exercer le vrai code d'appel (URL, en-tetes,
charge utile, lecture de la reponse) sans joindre les services distants.

Traduire les erreurs ici evite que chaque fournisseur repete la meme conversion, et garantit
qu'aucune exception httpx brute ne remonte jusqu'a l'agent: un outil doit toujours echouer par une
AlmaError porteuse d'un message comprehensible.
"""
from __future__ import annotations

import json
from typing import Any

import httpx

from app.core.errors import ProviderFailure

DELAI_PAR_DEFAUT = 30


def client_http(timeout: int = DELAI_PAR_DEFAUT) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=timeout)


def echec_reseau(service: str, exc: Exception) -> ProviderFailure:
    if isinstance(exc, httpx.TimeoutException):
        return ProviderFailure(f"{service} n'a pas repondu dans le delai imparti.")
    return ProviderFailure(f"{service} est injoignable.")


def lire_json(service: str, response: httpx.Response) -> Any:
    """Lit une reponse JSON, ou echoue proprement. Une passerelle en panne renvoie souvent du HTML
    avec un code 200: sans cette conversion, l'agent recevrait une erreur technique illisible."""
    try:
        return response.json()
    except (json.JSONDecodeError, ValueError) as exc:
        raise ProviderFailure(f"{service} a renvoye une reponse illisible.") from exc
