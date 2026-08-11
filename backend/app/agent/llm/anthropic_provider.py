"""Appel de l'API Anthropic Messages avec tool calling."""
from __future__ import annotations

from typing import Any

import httpx

from app.agent.llm.base import LLMResponse, ToolCall
from app.config import get_settings
from app.core.errors import ProviderFailure, ProviderNotConfigured

API_VERSION = "2023-06-01"


class AnthropicProvider:
    name = "anthropic"

    async def complete(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse:
        settings = get_settings()
        if not settings.anthropic_api_key:
            raise ProviderNotConfigured("ANTHROPIC_API_KEY est absent: le modele ne peut pas etre appele.")
        payload = {
            "model": settings.anthropic_model,
            "max_tokens": 1024,
            "system": system,
            "messages": messages,
            "tools": tools,
        }
        headers = {
            "x-api-key": settings.anthropic_api_key,
            "anthropic-version": API_VERSION,
            "content-type": "application/json",
        }
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                f"{settings.anthropic_base_url}/v1/messages", headers=headers, json=payload
            )
        if response.status_code != 200:
            raise ProviderFailure(f"Le service d'IA a repondu {response.status_code}.")
        data = response.json()
        blocks = data.get("content", [])
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
        calls = [
            ToolCall(id=b["id"], name=b["name"], input=b.get("input") or {})
            for b in blocks
            if b.get("type") == "tool_use"
        ]
        return LLMResponse(text=text, tool_calls=calls, blocks=blocks,
                           stop_reason=data.get("stop_reason", "end_turn"))
