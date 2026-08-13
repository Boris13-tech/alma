"""Point d'entree FastAPI."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import scheduler
from app.agent.tools import registry  # noqa: F401  (enregistre les outils)
from app.api import auth, chat, connexions, lists, personal, push, tasks
from app.config import get_settings
from app.core.errors import AlmaError
from app.core.logging import configure_logging, log_event
from app.db import Base, engine
from app.providers import oauth_flow

logger = logging.getLogger("alma.app")
_scheduler_state: dict = {}


def _check_production_secrets(settings) -> None:
    if settings.environment != "prod":
        return
    problems = []
    if settings.jwt_secret == "dev-secret-a-remplacer":
        problems.append("JWT_SECRET")
    if not settings.encryption_key:
        problems.append("ENCRYPTION_KEY")
    if problems:
        raise RuntimeError("Secrets manquants en production: " + ", ".join(problems))


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging()
    _check_production_secrets(settings)
    if settings.environment != "prod":
        # En production, le schema est gere par Alembic (alembic upgrade head).
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
    if settings.scheduler_enabled and settings.environment != "test":
        scheduler.start(_scheduler_state)
    log_event(logger, "app.started", environment=settings.environment,
              llm_provider=settings.llm_provider, email_provider=settings.email_provider)
    yield
    await scheduler.stop(_scheduler_state)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Alma", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(AlmaError)
    async def handle_alma_error(request: Request, exc: AlmaError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    routeurs = (auth.router, chat.router, tasks.router, lists.router, personal.router,
                push.router, connexions.router)
    for router in routeurs:
        app.include_router(router, prefix=settings.api_prefix)

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    @app.get(f"{settings.api_prefix}/config")
    async def public_config() -> dict:
        """Etat des integrations, pour que l'interface n'affiche jamais une fonction indisponible."""
        return {
            "llm_provider": settings.llm_provider,
            "email_enabled": settings.email_provider != "disabled",
            "messaging_enabled": settings.message_provider != "disabled",
            "calendar_provider": settings.calendar_provider,
            "push_enabled": settings.push_enabled,
            "connexions_disponibles": [
                nom for nom, service in oauth_flow.SERVICES.items()
                if getattr(settings, "google_client_id" if nom == "google" else "ms_client_id", None)
            ],
        }

    return app


app = create_app()
