"""Schemas d'entree et de sortie de l'API."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)
    display_name: str = Field(min_length=1, max_length=120)
    timezone: str = "Europe/Paris"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    id: str
    email: EmailStr
    display_name: str
    timezone: str
    autonomy_level: str
    memory_enabled: bool
    voice_replies: bool


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    timezone: str | None = None
    autonomy_level: Literal["prudent", "equilibre", "autonome"] | None = None
    memory_enabled: bool | None = None
    voice_replies: bool | None = None


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None


class PendingOut(BaseModel):
    id: str
    tool: str
    summary: str
    risk: str


class ChatResponse(BaseModel):
    reply: str
    conversation_id: str
    actions: list[dict[str, Any]] = []
    pending: list[PendingOut] = []


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    created_at: datetime


class ConversationOut(BaseModel):
    id: str
    title: str
    created_at: datetime


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due_at: datetime | None = None
    priority: Literal["basse", "normale", "haute"] = "normale"
    category: str = "general"
    notes: str | None = None


class TaskUpdate(BaseModel):
    title: str | None = None
    due_at: datetime | None = None
    priority: Literal["basse", "normale", "haute"] | None = None
    status: Literal["a_faire", "faite", "annulee"] | None = None


class TaskOut(BaseModel):
    id: str
    title: str
    due_at: datetime | None
    priority: str
    status: str
    category: str


class ReminderOut(BaseModel):
    id: str
    message: str
    trigger_at: datetime
    recurrence: str | None
    status: str


class ShoppingIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    quantity: float = 1
    unit: str | None = None
    category: str | None = None


class ShoppingOut(BaseModel):
    id: str
    name: str
    quantity: float
    unit: str | None
    category: str
    purchased: bool


class MemoryIn(BaseModel):
    key: str = Field(min_length=1, max_length=120)
    value: str = Field(min_length=1, max_length=1000)
    category: str = "general"


class MemoryOut(BaseModel):
    id: str
    key: str
    value: str
    category: str
    enabled: bool


class ContactIn(BaseModel):
    alias: str = Field(min_length=1, max_length=80)
    full_name: str = Field(min_length=1, max_length=160)
    phone: str | None = None
    email: EmailStr | None = None
    preferred_channel: Literal["message", "email"] = "message"


class ContactOut(BaseModel):
    id: str
    alias: str
    full_name: str
    phone: str | None
    email: str | None
    preferred_channel: str


class EventIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    start_at: datetime
    duration_minutes: int = 60
    location: str | None = None


class EventOut(BaseModel):
    id: str
    title: str
    start_at: datetime
    end_at: datetime
    location: str | None


class ExpenseIn(BaseModel):
    amount: float = Field(gt=0)
    currency: str = "EUR"
    category: str = "divers"
    label: str | None = None
    occurred_at: datetime | None = None


class ExpenseOut(BaseModel):
    id: str
    amount: float
    currency: str
    category: str
    label: str | None
    occurred_at: datetime


class StudySessionOut(BaseModel):
    id: str
    topic: str
    start_at: datetime
    end_at: datetime


class AbonnementIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=2000)
    p256dh: str = Field(default="", max_length=255)
    auth: str = Field(default="", max_length=255)
    appareil: str | None = Field(default=None, max_length=120)


class AbonnementOut(BaseModel):
    id: str
    appareil: str
    endpoint_hash: str
    last_success_at: datetime | None


class CleePubliqueOut(BaseModel):
    enabled: bool
    public_key: str | None


class ConnexionOut(BaseModel):
    """Etat d'une connexion externe. Ne contient volontairement aucun jeton ni identifiant secret."""

    provider: str
    connected: bool
    account: str | None = None
    connected_since: datetime | None = None
