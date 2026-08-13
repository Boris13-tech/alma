"""Outils de memoire de l'agent. La memoire est desactivable et entierement consultable."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.agent.tools.base import Risk, ToolContext, ToolResult, clarify, fail, ok, schema_of, tool
from app.models import MemoryItem

_FORBIDDEN = ("mot de passe", "carte bancaire", "iban", "code pin", "numero de securite sociale")


@tool(
    name="remember",
    description=(
        "Memorise une information que l'utilisateur donne explicitement sur lui-meme ou sur ses "
        "proches: preference, personne, habitude, horaire, contexte utile. "
        "N'invente jamais: ne memorise que ce qui a ete dit. Jamais de secret ni de donnee bancaire."
    ),
    parameters=schema_of(
        {
            "key": {"type": "string", "description": "Identifiant court, ex 'boisson_preferee'"},
            "value": {"type": "string"},
            "category": {
                "type": "string",
                "enum": ["preference", "personne", "habitude", "horaire", "sante", "etudes", "contexte", "general"],
                "description": (
                    "personne pour un proche ou un professionnel, habitude pour un rythme regulier, "
                    "contexte pour ce qui aide a comprendre le quotidien"
                ),
            },
        },
        ["key", "value"],
    ),
    risk=Risk.LOW,
)
async def remember(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    if not ctx.user.memory_enabled:
        return fail("La memoire est desactivee dans les parametres, je ne retiens rien.")
    key = (args.get("key") or "").strip().lower()
    value = (args.get("value") or "").strip()
    if not key or not value:
        return clarify("Que dois-je retenir exactement ?")
    if any(word in value.lower() or word in key for word in _FORBIDDEN):
        return fail("Je ne conserve pas ce type d'information sensible.")
    row = await ctx.session.execute(
        select(MemoryItem).where(MemoryItem.user_id == ctx.user.id, MemoryItem.key == key)
    )
    item = row.scalar_one_or_none()
    if item:
        item.value = value
        item.category = args.get("category") or item.category
    else:
        ctx.session.add(MemoryItem(user_id=ctx.user.id, key=key, value=value,
                                   category=args.get("category") or "general"))
    await ctx.session.flush()
    return ok(f"C'est note: {key} = {value}.")


@tool(
    name="list_memories",
    description="Liste ce que l'agent a memorise.",
    parameters=schema_of({"category": {"type": "string"}}, []),
    risk=Risk.LOW,
)
async def list_memories(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    if not ctx.user.memory_enabled:
        return ok("La memoire est desactivee.", memories=[])
    query = select(MemoryItem).where(MemoryItem.user_id == ctx.user.id, MemoryItem.enabled.is_(True))
    if args.get("category"):
        query = query.where(MemoryItem.category == args["category"])
    rows = list((await ctx.session.execute(query)).scalars().all())
    items = [{"key": r.key, "value": r.value, "category": r.category} for r in rows]
    if not items:
        return ok("Je n'ai rien memorise pour l'instant.", memories=[])
    return ok("; ".join(f"{r.key}: {r.value}" for r in rows), memories=items)


@tool(
    name="forget",
    description="Supprime definitivement un souvenir.",
    parameters=schema_of({"key": {"type": "string"}}, ["key"]),
    risk=Risk.HIGH,
)
async def forget(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    key = (args.get("key") or "").strip().lower()
    row = await ctx.session.execute(
        select(MemoryItem).where(MemoryItem.user_id == ctx.user.id, MemoryItem.key == key)
    )
    item = row.scalar_one_or_none()
    if item is None:
        return fail(f"Je n'ai rien memorise sous « {key} ».")
    await ctx.session.delete(item)
    await ctx.session.flush()
    return ok(f"Souvenir supprime: {key}.")
