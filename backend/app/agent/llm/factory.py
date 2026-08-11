"""Selection du fournisseur LLM."""
from __future__ import annotations

from app.agent.llm.anthropic_provider import AnthropicProvider
from app.agent.llm.base import LLMProvider
from app.agent.llm.mock_provider import MockProvider
from app.config import get_settings

_override: LLMProvider | None = None


def set_llm_provider(provider: LLMProvider | None) -> None:
    """Point d'injection utilise par les tests."""
    global _override
    _override = provider


def get_llm_provider() -> LLMProvider:
    if _override is not None:
        return _override
    settings = get_settings()
    if settings.llm_provider == "anthropic":
        return AnthropicProvider()
    return MockProvider()
