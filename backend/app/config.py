"""Configuration centralisee, chargee depuis l'environnement uniquement."""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Alma"
    environment: Literal["dev", "test", "prod"] = "dev"
    api_prefix: str = "/api"
    frontend_origin: str = "http://localhost:3000"

    database_url: str = "postgresql+asyncpg://alma:alma@localhost:5432/alma"

    jwt_secret: str = "dev-secret-a-remplacer"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 12
    cookie_secure: bool = False
    encryption_key: str | None = None  # cle Fernet urlsafe base64 (32 octets)

    rate_limit_requests: int = 60
    rate_limit_window_seconds: int = 60

    llm_provider: Literal["anthropic", "mock"] = "mock"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-4-5"
    anthropic_base_url: str = "https://api.anthropic.com"
    anthropic_timeout_seconds: int = 30  # au-dela, une personne qui parle croit que ca a plante
    anthropic_max_tokens: int = 1024
    agent_max_steps: int = 6

    email_provider: Literal["microsoft_graph", "graph", "smtp", "disabled"] = "disabled"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None

    message_provider: Literal["whatsapp_cloud", "disabled"] = "disabled"
    whatsapp_token: str | None = None
    whatsapp_phone_number_id: str | None = None

    calendar_provider: Literal["local", "microsoft_graph", "google"] = "local"

    # Parcours de connexion des comptes externes. L'URL publique sert a construire l'adresse de
    # retour: elle doit correspondre exactement a celle declaree chez Google et Microsoft.
    public_base_url: str = "http://localhost:8000"
    oauth_state_ttl_seconds: int = 600
    google_scopes: str = "https://www.googleapis.com/auth/calendar openid email"
    # Alias explicite: la variable d'environnement suit la famille MS_*, comme MS_CLIENT_ID.
    microsoft_scopes: str = Field(
        default="offline_access Calendars.ReadWrite Mail.Send User.Read",
        validation_alias="MS_SCOPES",
    )

    # OAuth delegue Microsoft (Graph mail + calendrier)
    ms_tenant_id: str | None = None
    ms_client_id: str | None = None
    ms_client_secret: str | None = None
    # Jeton global historique. Sert uniquement de repli de developpement quand l'utilisateur n'a
    # aucun compte connecte. Voie depreciee: preferer la connexion depuis les reglages.
    ms_refresh_token: str | None = None

    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_refresh_token: str | None = None  # meme repli historique, voir ms_refresh_token

    # Notifications Web Push (VAPID). Sans ces trois valeurs, le canal push est simplement absent.
    vapid_public_key: str | None = None
    vapid_private_key: str | None = None
    vapid_subject: str = "mailto:contact@example.com"

    scheduler_enabled: bool = True
    scheduler_interval_seconds: int = 30


    @property
    def push_enabled(self) -> bool:
        return bool(self.vapid_public_key and self.vapid_private_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
