"""Outils liste de courses."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.agent.tools.base import Risk, ToolContext, ToolResult, clarify, fail, ok, schema_of, tool
from app.models import ShoppingItem

_CATEGORIES = {
    "lait": "frais", "yaourt": "frais", "fromage": "frais", "oeufs": "frais",
    "riz": "epicerie", "huile": "epicerie", "farine": "epicerie", "sucre": "epicerie", "pates": "epicerie",
    "savon": "hygiene", "dentifrice": "hygiene", "shampoing": "hygiene",
    "tomate": "fruits_legumes", "banane": "fruits_legumes", "pomme": "fruits_legumes",
}


def _guess_category(name: str) -> str:
    lowered = name.lower()
    for key, cat in _CATEGORIES.items():
        if key in lowered:
            return cat
    return "divers"


@tool(
    name="add_shopping_item",
    description="Ajoute un ou plusieurs articles a la liste de courses.",
    parameters=schema_of(
        {
            "items": {
                "type": "array",
                "description": "Articles a ajouter",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "quantity": {"type": "number"},
                        "unit": {"type": "string"},
                        "category": {"type": "string"},
                    },
                    "required": ["name"],
                },
            }
        },
        ["items"],
    ),
    risk=Risk.LOW,
)
async def add_shopping_item(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    raw_items = args.get("items") or []
    if not raw_items:
        return clarify("Qu'est-ce que j'ajoute a la liste ?")
    added = []
    for item in raw_items:
        name = (item.get("name") or "").strip()
        if not name:
            continue
        row = ShoppingItem(
            user_id=ctx.user.id,
            name=name,
            quantity=float(item.get("quantity") or 1),
            unit=item.get("unit"),
            category=item.get("category") or _guess_category(name),
        )
        ctx.session.add(row)
        added.append(name)
    if not added:
        return clarify("Qu'est-ce que j'ajoute a la liste ?")
    await ctx.session.flush()
    return ok(f"Ajoute a la liste: {', '.join(added)}.", added=added)


@tool(
    name="list_shopping_items",
    description="Liste les articles de la liste de courses.",
    parameters=schema_of({"only_pending": {"type": "boolean"}}, []),
    risk=Risk.LOW,
)
async def list_shopping_items(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    query = select(ShoppingItem).where(ShoppingItem.user_id == ctx.user.id)
    if args.get("only_pending", True):
        query = query.where(ShoppingItem.purchased.is_(False))
    rows = list((await ctx.session.execute(query.order_by(ShoppingItem.category))).scalars().all())
    if not rows:
        return ok("La liste de courses est vide.", items=[])
    items = [{"id": r.id, "name": r.name, "quantity": r.quantity, "unit": r.unit,
              "category": r.category, "purchased": r.purchased} for r in rows]
    return ok("Il te manque: " + ", ".join(r.name for r in rows) + ".", items=items)


@tool(
    name="mark_shopping_item",
    description="Marque un article comme achete ou a racheter.",
    parameters=schema_of({"name": {"type": "string"}, "purchased": {"type": "boolean"}}, ["name"]),
    risk=Risk.LOW,
)
async def mark_shopping_item(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    row = await _find_item(ctx, args.get("name", ""))
    if isinstance(row, ToolResult):
        return row
    row.purchased = bool(args.get("purchased", True))
    await ctx.session.flush()
    state = "achete" if row.purchased else "a racheter"
    return ok(f"{row.name} marque comme {state}.")


@tool(
    name="remove_shopping_item",
    description="Retire un article de la liste de courses.",
    parameters=schema_of({"name": {"type": "string"}}, ["name"]),
    risk=Risk.MEDIUM,
)
async def remove_shopping_item(ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    row = await _find_item(ctx, args.get("name", ""))
    if isinstance(row, ToolResult):
        return row
    name = row.name
    await ctx.session.delete(row)
    await ctx.session.flush()
    return ok(f"{name} retire de la liste.")


async def _find_item(ctx: ToolContext, name: str) -> ShoppingItem | ToolResult:
    if not name.strip():
        return clarify("Quel article exactement ?")
    rows = list(
        (
            await ctx.session.execute(
                select(ShoppingItem).where(
                    ShoppingItem.user_id == ctx.user.id, ShoppingItem.name.ilike(f"%{name.strip()}%")
                )
            )
        ).scalars().all()
    )
    if not rows:
        return fail(f"« {name} » n'est pas dans la liste.")
    if len(rows) > 1:
        return clarify("Plusieurs articles correspondent: " + ", ".join(r.name for r in rows[:5]) + ". Lequel ?")
    return rows[0]
