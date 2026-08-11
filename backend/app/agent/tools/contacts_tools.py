"""Outils contacts. L'agent n'invente jamais un numero ni une adresse e-mail."""
from __future__ import annotations

from typing import Any

from sqlalchemy import or_, select

from app.agent.tools.base import Risk, ToolContext, ToolResult, clarify, fail, ok, schema_of, tool
from app.models import Contact


async def resolve_contact(ctx: ToolContext, query: str) -> Contact | ToolResult:
    """Resout un alias ("maman") vers un contact unique, sinon demande une clarification."""
    text = (query or "").strip()
    if not text:
        return clarify("A qui dois-je m'adresser ?")
    rows = list(
        (
            await ctx.session.execute(
                select(Contact).where(
                    Contact.user_id == ctx.user.id,
                    or_(Contact.alias.ilike(f"%{text}%"), Contact.full_name.ilike(f"%{text}%")),
                )
            )
        ).scalars().all()
    )
    if not rows:
        return fail(f"Je n'ai pas de contact « {text} ». Ajoute-le d'abord dans tes contacts.")
    if len(rows) > 1:
        noms = ", ".join(f"{c.alias} ({c.full_name})" for c in rows[:5])
        return clarify(f"Plusieurs contacts correspondent: {noms}. Lequel choisis-tu ?")
    return rows[0]


@tool(
    name="find_contact",
    description="Retrouve un contact par surnom ou par nom. Ne renvoie jamais un contact invente.",
    parameters=schema_of({"query": {"type": "string"}}, ["query"]),
    risk=Risk.LOW,
)
async def find_contact(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    contact = await resolve_contact(ctx, args.get("query", ""))
    if isinstance(contact, ToolResult):
        return contact
    return ok(
        f"{contact.alias}: {contact.full_name}.",
        contact_id=contact.id,
        alias=contact.alias,
        full_name=contact.full_name,
        has_phone=bool(contact.phone),
        has_email=bool(contact.email),
        preferred_channel=contact.preferred_channel,
    )


@tool(
    name="create_contact",
    description="Enregistre un nouveau contact.",
    parameters=schema_of(
        {
            "alias": {"type": "string", "description": "Surnom utilise a l'oral, ex 'maman'"},
            "full_name": {"type": "string"},
            "phone": {"type": "string", "description": "Format international E.164, ex +33612345678"},
            "email": {"type": "string"},
            "preferred_channel": {"type": "string", "enum": ["message", "email"]},
        },
        ["alias", "full_name"],
    ),
    risk=Risk.MEDIUM,
)
async def create_contact(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    alias = (args.get("alias") or "").strip()
    full_name = (args.get("full_name") or "").strip()
    if not alias or not full_name:
        return clarify("Il me faut au moins un surnom et un nom complet.")
    contact = Contact(
        user_id=ctx.user.id,
        alias=alias,
        full_name=full_name,
        phone=(args.get("phone") or None),
        email=(args.get("email") or None),
        preferred_channel=args.get("preferred_channel") or "message",
    )
    ctx.session.add(contact)
    await ctx.session.flush()
    return ok(f"Contact enregistre: {alias} ({full_name}).", contact_id=contact.id)
