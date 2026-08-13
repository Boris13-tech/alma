"""Appel de l'API Anthropic Messages avec tool calling."""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx

from app.agent.llm.base import LLMResponse, ToolCall
from app.config import get_settings
from app.core.errors import ProviderFailure, ProviderNotConfigured

API_VERSION = "2023-06-01"


class AnthropicProvider:
    """Appel du modele via l'API Messages.

    client_factory existe pour les tests: il permet de brancher un transport httpx simule et donc
    de verifier le vrai code d'appel, le vrai format de reponse et la vraie gestion d'erreur,
    sans cle API et sans reseau.
    """

    name = "anthropic"

    def __init__(self, client_factory: Callable[[], httpx.AsyncClient] | None = None) -> None:
        self._client_factory = client_factory or self._client_par_defaut

    @staticmethod
    def _client_par_defaut() -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=get_settings().anthropic_timeout_seconds)

    async def complete(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse:
        settings = get_settings()
        if not settings.anthropic_api_key:
            raise ProviderNotConfigured("ANTHROPIC_API_KEY est absent: le modele ne peut pas etre appele.")
        payload = {
            "model": settings.anthropic_model,
            "max_tokens": settings.anthropic_max_tokens,
            "system": system,
            "messages": messages,
            "tools": tools,
        }
        headers = {
            "x-api-key": settings.anthropic_api_key,
            "anthropic-version": API_VERSION,
            "content-type": "application/json",
        }
        try:
            async with self._client_factory() as client:
                response = await client.post(
                    f"{settings.anthropic_base_url}/v1/messages", headers=headers, json=payload
                )
        except httpx.TimeoutException as exc:
            # Distinguer le delai depasse d'une panne: la conduite a tenir n'est pas la meme,
            # et c'est ce que l'agent reprendra dans sa reponse a la personne.
            raise ProviderFailure(
                f"Le service d'IA n'a pas repondu en moins de {settings.anthropic_timeout_seconds} secondes."
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderFailure("Le service d'IA est injoignable.") from exc

        if response.status_code == 401:
            raise ProviderNotConfigured("La cle ANTHROPIC_API_KEY est refusee par le service d'IA.")
        if response.status_code == 429:
            raise ProviderFailure("Le service d'IA est sature, il faut reessayer dans un instant.")
        if response.status_code != 200:
            raise ProviderFailure(f"Le service d'IA a repondu {response.status_code}.")
        try:
            data = response.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise ProviderFailure("Le service d'IA a renvoye une reponse illisible.") from exc
        if not isinstance(data, dict):
            raise ProviderFailure("Le service d'IA a renvoye une reponse inattendue.")

        blocks = data.get("content") or []
        if not isinstance(blocks, list):
            raise ProviderFailure("Le service d'IA a renvoye une reponse inattendue.")

        text = "".join(
            b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"
        ).strip()
        calls = []
        for bloc in blocks:
            # Un bloc d'outil incomplet est ignore plutot que de faire tomber tout le tour:
            # l'agent poursuivra avec ce qu'il a compris.
            if not isinstance(bloc, dict) or bloc.get("type") != "tool_use":
                continue
            if not bloc.get("id") or not bloc.get("name"):
                continue
            entree = bloc.get("input")
            calls.append(ToolCall(id=bloc["id"], name=bloc["name"],
                                  input=entree if isinstance(entree, dict) else {}))
        return LLMResponse(text=text, tool_calls=calls, blocks=blocks,
                           stop_reason=data.get("stop_reason", "end_turn"))
