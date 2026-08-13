"""Outils de communication: e-mail et messagerie. Toujours en risque eleve."""
from __future__ import annotations

import logging
from typing import Any

from app.agent.tools.base import Risk, ToolContext, ToolResult, clarify, fail, ok, schema_of, tool
from app.agent.tools.contacts_tools import resolve_contact
from app.core.errors import ProviderFailure, ProviderNotConfigured
from app.core.logging import log_event
from app.providers.email.base import EmailMessage
from app.providers.email.factory import get_email_provider
from app.providers.messaging.base import OutboundMessage
from app.providers.messaging.factory import get_message_provider
from app.providers.user_tokens import ContexteUtilisateur

logger = logging.getLogger("alma.comms")


@tool(
    name="send_email",
    description=(
        "Envoie un e-mail. Fournis soit contact_query (surnom d'un contact enregistre), soit une adresse "
        "explicitement donnee par l'utilisateur. N'invente jamais d'adresse."
    ),
    parameters=schema_of(
        {
            "contact_query": {"type": "string"},
            "to_address": {"type": "string"},
            "subject": {"type": "string"},
            "body": {"type": "string"},
        },
        ["subject", "body"],
    ),
    risk=Risk.HIGH,
)
async def send_email(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    address = (args.get("to_address") or "").strip()
    if not address:
        contact = await resolve_contact(ctx, args.get("contact_query", ""))
        if isinstance(contact, ToolResult):
            return contact
        if not contact.email:
            return clarify(f"Je n'ai pas d'adresse e-mail pour {contact.alias}. Peux-tu me la donner ?")
        address = contact.email
    if "@" not in address:
        return clarify("Cette adresse e-mail ne semble pas valide.")
    subject = (args.get("subject") or "").strip()
    body = (args.get("body") or "").strip()
    if not subject or not body:
        return clarify("Il me faut un objet et un contenu pour l'e-mail.")
    provider = get_email_provider(ContexteUtilisateur(session=ctx.session, user_id=ctx.user.id))
    try:
        result = await provider.send(EmailMessage(to=address, subject=subject, body=body))
    except ProviderNotConfigured as exc:
        return fail(f"Je n'ai pas reussi a envoyer l'e-mail: {exc}")
    except ProviderFailure as exc:
        return fail(f"Je n'ai pas reussi a envoyer l'e-mail: {exc}")
    log_event(logger, "email.sent", provider=result.provider, user_id=ctx.user.id)
    return ok(f"E-mail envoye a {address}.", provider=result.provider, to=address)


@tool(
    name="send_message",
    description=(
        "Envoie un message court a un contact via le canal de messagerie configure. "
        "Fournis contact_query, ou un numero au format E.164 explicitement donne par l'utilisateur."
    ),
    parameters=schema_of(
        {
            "contact_query": {"type": "string"},
            "to_number": {"type": "string"},
            "text": {"type": "string"},
        },
        ["text"],
    ),
    risk=Risk.HIGH,
)
async def send_message(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    number = (args.get("to_number") or "").strip()
    display = number
    if not number:
        contact = await resolve_contact(ctx, args.get("contact_query", ""))
        if isinstance(contact, ToolResult):
            return contact
        if not contact.phone:
            return clarify(f"Je n'ai pas de numero pour {contact.alias}. Peux-tu me le donner ?")
        number = contact.phone
        display = contact.alias
    text = (args.get("text") or "").strip()
    if not text:
        return clarify("Que dois-je ecrire dans ce message ?")
    provider = get_message_provider()
    try:
        result = await provider.send(OutboundMessage(to=number, text=text))
    except (ProviderNotConfigured, ProviderFailure) as exc:
        return fail(f"Je n'ai pas reussi a envoyer le message: {exc}")
    log_event(logger, "message.sent", provider=result.provider, user_id=ctx.user.id)
    return ok(f"Message envoye a {display}.", provider=result.provider)
