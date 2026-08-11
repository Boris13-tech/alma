"""Import unique qui enregistre tous les outils disponibles."""
from __future__ import annotations

from app.agent.tools import (  # noqa: F401
    budget_tools,
    calendar_tools,
    comms_tools,
    contacts_tools,
    memory_tools,
    shopping_tools,
    study_tools,
    tasks_tools,
)
from app.agent.tools.base import REGISTRY, all_schemas, get_tool

__all__ = ["REGISTRY", "all_schemas", "get_tool"]
