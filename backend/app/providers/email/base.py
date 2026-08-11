"""Abstraction fournisseur d'e-mail."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass
class EmailMessage:
    to: str
    subject: str
    body: str


@dataclass
class SendResult:
    provider: str
    provider_message_id: str | None = None


class EmailProvider(Protocol):
    name: str

    async def send(self, message: EmailMessage) -> SendResult: ...
