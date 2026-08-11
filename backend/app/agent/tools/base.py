"""Registre d'outils de l'agent: chaque outil declare son schema et son niveau de risque."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User

ToolStatus = Literal["success", "failure", "needs_confirmation", "needs_clarification"]


class Risk(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass
class ToolContext:
    session: AsyncSession
    user: User
    conversation_id: str | None = None
    request_id: str = ""


@dataclass
class ToolResult:
    status: ToolStatus
    message: str
    data: dict[str, Any] = field(default_factory=dict)

    def to_payload(self) -> dict[str, Any]:
        return {"status": self.status, "message": self.message, "data": self.data}


def ok(message: str, **data: Any) -> ToolResult:
    return ToolResult("success", message, data)


def fail(message: str, **data: Any) -> ToolResult:
    return ToolResult("failure", message, data)


def clarify(message: str, **data: Any) -> ToolResult:
    return ToolResult("needs_clarification", message, data)


Handler = Callable[[ToolContext, dict[str, Any]], Awaitable[ToolResult]]


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    risk: Risk
    handler: Handler

    def schema(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "input_schema": self.parameters}


REGISTRY: dict[str, Tool] = {}


def tool(name: str, description: str, parameters: dict[str, Any], risk: Risk) -> Callable[[Handler], Handler]:
    def decorator(func: Handler) -> Handler:
        REGISTRY[name] = Tool(name=name, description=description, parameters=parameters, risk=risk, handler=func)
        return func

    return decorator


def schema_of(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required or []}


def get_tool(name: str) -> Tool | None:
    return REGISTRY.get(name)


def all_schemas() -> list[dict[str, Any]]:
    return [t.schema() for t in REGISTRY.values()]
