"""Boucle de l'agent: modele, appels d'outils, permissions, persistance, journalisation."""
from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import permissions
from app.agent.guard import detect_injection, wrap_untrusted
from app.agent.llm.base import LLMResponse, ToolCall
from app.agent.llm.factory import get_llm_provider
from app.agent.prompts import build_system_prompt
from app.agent.tools.base import Tool, ToolContext, ToolResult
from app.agent.tools.registry import all_schemas, get_tool
from app.config import get_settings
from app.core.errors import AlmaError
from app.core.logging import log_event
from app.core.time import ensure_utc, utcnow
from app.models import AuditLog, Conversation, MemoryItem, Message, PendingAction, User

logger = logging.getLogger("alma.agent")
HISTORY_LIMIT = 30


@dataclass
class TurnResult:
    reply: str
    actions: list[dict[str, Any]] = field(default_factory=list)
    pending: list[dict[str, Any]] = field(default_factory=list)
    conversation_id: str = ""


async def _audit(
    session: AsyncSession, user_id: str, request_id: str, action: str,
    status: str, tool_name: str | None = None, duration_ms: int = 0, error: str | None = None,
) -> None:
    session.add(AuditLog(user_id=user_id, session_id=request_id, action=action, tool_name=tool_name,
                         status=status, duration_ms=duration_ms, error=(error or None)))


async def _load_history(session: AsyncSession, conversation_id: str) -> list[dict[str, Any]]:
    rows = list((await session.execute(
        select(Message).where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc()).limit(HISTORY_LIMIT))).scalars().all())
    rows.reverse()
    history: list[dict[str, Any]] = []
    for row in rows:
        if row.blocks:
            history.append({"role": "assistant" if row.role == "assistant" else "user", "content": row.blocks})
        elif row.content:
            history.append({"role": "assistant" if row.role == "assistant" else "user", "content": row.content})
    return history


async def _load_memories(session: AsyncSession, user: User) -> list[MemoryItem]:
    if not user.memory_enabled:
        return []
    rows = await session.execute(
        select(MemoryItem).where(MemoryItem.user_id == user.id, MemoryItem.enabled.is_(True))
    )
    return list(rows.scalars().all())


async def execute_tool(tool: Tool, ctx: ToolContext, args: dict[str, Any]) -> ToolResult:
    started = time.monotonic()
    try:
        result = await tool.handler(ctx, args)
    except AlmaError as exc:
        result = ToolResult("failure", f"L'outil {tool.name} a echoue: {exc}")
    except Exception as exc:  # pragma: no cover - filet de securite
        logger.exception("tool.crash", extra={"context": {"tool": tool.name}})
        result = ToolResult("failure", f"L'outil {tool.name} a rencontre une erreur interne.")
        await _audit(ctx.session, ctx.user.id, ctx.request_id, "tool_call", "crash",
                     tool.name, int((time.monotonic() - started) * 1000), exc.__class__.__name__)
        return result
    duration = int((time.monotonic() - started) * 1000)
    await _audit(ctx.session, ctx.user.id, ctx.request_id, "tool_call", result.status, tool.name, duration)
    log_event(logger, "tool.executed", tool=tool.name, status=result.status,
              duration_ms=duration, request_id=ctx.request_id)
    return result


def _tool_result_block(call_id: str, result: ToolResult) -> dict[str, Any]:
    payload = json.dumps(result.to_payload(), ensure_ascii=False)
    return {
        "type": "tool_result",
        "tool_use_id": call_id,
        "content": wrap_untrusted(payload) if result.status == "success" else payload,
        "is_error": result.status == "failure",
    }


async def run_turn(
    session: AsyncSession, user: User, conversation: Conversation, user_text: str
) -> TurnResult:
    settings = get_settings()
    request_id = uuid.uuid4().hex[:12]
    suspicious = detect_injection(user_text)
    if suspicious:
        log_event(logger, "guard.suspicious_input", request_id=request_id,
                  user_id=user.id, patterns=len(suspicious))
        await _audit(session, user.id, request_id, "guard", "suspicious")

    session.add(Message(conversation_id=conversation.id, role="user", content=user_text))
    await session.flush()

    history = await _load_history(session, conversation.id)
    system = build_system_prompt(user, await _load_memories(session, user))
    provider = get_llm_provider()
    schemas = all_schemas()
    ctx = ToolContext(session=session, user=user, conversation_id=conversation.id, request_id=request_id)

    actions: list[dict[str, Any]] = []
    pending_summaries: list[dict[str, Any]] = []
    pending_tools: set[str] = set()
    reply = ""

    for _ in range(settings.agent_max_steps):
        try:
            response: LLMResponse = await provider.complete(system, history, schemas)
        except AlmaError as exc:
            await _audit(session, user.id, request_id, "llm_call", "failure", error=str(exc))
            reply = "Je n'arrive pas a joindre le service d'intelligence artificielle pour l'instant."
            break
        if not response.tool_calls:
            reply = response.text or "C'est note."
            break

        history.append({"role": "assistant", "content": response.blocks})
        session.add(Message(conversation_id=conversation.id, role="assistant",
                            content=response.text, blocks=response.blocks))
        result_blocks: list[dict[str, Any]] = []
        for call in response.tool_calls:
            block, action, pending = await _handle_call(ctx, call, pending_tools, conversation.id)
            result_blocks.append(block)
            if action:
                actions.append(action)
            if pending:
                pending_summaries.append(pending)
        history.append({"role": "user", "content": result_blocks})
        session.add(Message(conversation_id=conversation.id, role="tool", content="", blocks=result_blocks))
        await session.flush()
    else:
        reply = "J'ai fait plusieurs tentatives sans aboutir. Peux-tu reformuler ta demande ?"

    session.add(Message(conversation_id=conversation.id, role="assistant", content=reply))
    await session.commit()
    log_event(logger, "turn.completed", request_id=request_id, user_id=user.id,
              tools=len(actions), pending=len(pending_summaries))
    return TurnResult(reply=reply, actions=actions, pending=pending_summaries, conversation_id=conversation.id)


async def _handle_call(
    ctx: ToolContext, call: ToolCall, pending_tools: set[str], conversation_id: str
) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None]:
    tool = get_tool(call.name)
    if tool is None:
        result = ToolResult("failure", f"L'outil {call.name} n'existe pas.")
        await _audit(ctx.session, ctx.user.id, ctx.request_id, "tool_call", "unknown_tool", call.name)
        return _tool_result_block(call.id, result), None, None

    decision = permissions.evaluate(tool, ctx.user)
    if decision.requires_confirmation:
        if call.name in pending_tools:
            result = ToolResult("failure", "Cette action attend deja une confirmation de ta part.")
            return _tool_result_block(call.id, result), None, None
        pending_tools.add(call.name)
        summary = _describe(tool.name, call.input)
        action = PendingAction(
            user_id=ctx.user.id, conversation_id=conversation_id, tool_name=tool.name,
            arguments=call.input, summary=summary, risk=tool.risk.value,
        )
        ctx.session.add(action)
        await ctx.session.flush()
        await _audit(ctx.session, ctx.user.id, ctx.request_id, "tool_call", "needs_confirmation", tool.name)
        result = ToolResult(
            "needs_confirmation",
            f"Action en attente de validation: {summary}. Demande son accord en une phrase, "
            "sans rappeler cet outil.",
            {"pending_action_id": action.id},
        )
        return (
            _tool_result_block(call.id, result),
            None,
            {"id": action.id, "tool": tool.name, "summary": summary, "risk": tool.risk.value},
        )

    result = await execute_tool(tool, ctx, call.input)
    await ctx.session.flush()
    return (
        _tool_result_block(call.id, result),
        {"tool": tool.name, "status": result.status, "message": result.message},
        None,
    )


def _describe(tool_name: str, args: dict[str, Any]) -> str:
    if tool_name == "send_email":
        cible = args.get("to_address") or args.get("contact_query") or "un destinataire"
        return f"envoyer un e-mail a {cible} (objet: {args.get('subject', 'sans objet')})"
    if tool_name == "send_message":
        cible = args.get("contact_query") or args.get("to_number") or "un contact"
        return f"envoyer un message a {cible}"
    if tool_name == "delete_task":
        return f"supprimer la tache {args.get('title_query') or args.get('task_id', '')}"
    if tool_name == "forget":
        return f"oublier definitivement « {args.get('key', '')} »"
    if tool_name == "delete_calendar_event":
        return "supprimer un evenement du calendrier"
    if tool_name == "remove_shopping_item":
        return f"retirer {args.get('name', 'un article')} de la liste de courses"
    return f"executer {tool_name}"


async def resolve_pending(
    session: AsyncSession, user: User, action: PendingAction, approved: bool
) -> ToolResult:
    """Execute (ou annule) une action mise en attente par le systeme de permissions."""
    if action.status != "en_attente":
        return ToolResult("failure", "Cette action a deja ete traitee.")
    request_id = uuid.uuid4().hex[:12]
    if ensure_utc(action.expires_at) < utcnow():
        # La confirmation doit porter sur une action que la personne a encore en tete.
        action.status = "expire"
        action.resolved_at = utcnow()
        await _audit(session, user.id, request_id, "pending_action", "expire", action.tool_name)
        await session.commit()
        return ToolResult(
            "failure",
            "Cette demande est trop ancienne, je ne l'execute pas. Redis-la moi si tu la veux toujours.",
        )
    if not approved:
        action.status = "refuse"
        action.resolved_at = utcnow()
        await _audit(session, user.id, request_id, "pending_action", "refuse", action.tool_name)
        await session.commit()
        return ToolResult("success", "Tres bien, je n'envoie rien.")

    tool = get_tool(action.tool_name)
    if tool is None:
        action.status = "expire"
        await session.commit()
        return ToolResult("failure", "Cette action n'est plus disponible.")
    ctx = ToolContext(session=session, user=user, conversation_id=action.conversation_id, request_id=request_id)
    result = await execute_tool(tool, ctx, dict(action.arguments or {}))
    action.status = "confirme" if result.status == "success" else "en_attente"
    action.resolved_at = utcnow() if result.status == "success" else None
    if action.conversation_id:
        session.add(Message(conversation_id=action.conversation_id, role="assistant", content=result.message))
    await session.commit()
    return result
