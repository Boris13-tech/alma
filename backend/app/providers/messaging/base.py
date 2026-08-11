"""Abstraction fournisseur de messagerie."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass
class OutboundMessage:
    to: str  # numero au format E.164
    text: str


@dataclass
class MessageResult:
    provider: str
    provider_message_id: str | None = None


class MessageProvider(Protocol):
    name: str

    async def send(self, message: OutboundMessage) -> MessageResult: ...
