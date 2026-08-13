"""Conversation avec l'agent et validation des actions sensibles."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.orchestrator import resolve_pending, run_turn
from app.api.deps import get_current_user, rate_limit
from app.core.time import utcnow
from app.db import get_session
from app.models import Conversation, Message, PendingAction, User
from app.schemas import ChatRequest, ChatResponse, ConversationOut, MessageOut, PendingOut

router = APIRouter(prefix="/chat", tags=["chat"])


async def _get_conversation(session: AsyncSession, user: User, conversation_id: str | None) -> Conversation:
    if conversation_id:
        row = await session.execute(
            select(Conversation).where(Conversation.user_id == user.id, Conversation.id == conversation_id)
        )
        conversation = row.scalar_one_or_none()
        if conversation is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation introuvable.")
        return conversation
    conversation = Conversation(user_id=user.id, title="Conversation")
    session.add(conversation)
    await session.flush()
    return conversation


@router.post("/message", response_model=ChatResponse, dependencies=[Depends(rate_limit)])
async def send_message(
    payload: ChatRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ChatResponse:
    conversation = await _get_conversation(session, user, payload.conversation_id)
    result = await run_turn(session, user, conversation, payload.message.strip())
    return ChatResponse(
        reply=result.reply,
        conversation_id=result.conversation_id,
        actions=result.actions,
        pending=[PendingOut(**p) for p in result.pending],
    )


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> list[Conversation]:
    rows = await session.execute(
        select(Conversation).where(Conversation.user_id == user.id)
        .order_by(Conversation.created_at.desc()).limit(50)
    )
    return list(rows.scalars().all())


@router.get("/conversations/{conversation_id}", response_model=list[MessageOut])
async def get_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[Message]:
    conversation = await _get_conversation(session, user, conversation_id)
    rows = await session.execute(
        select(Message)
        .where(Message.conversation_id == conversation.id, Message.role.in_(("user", "assistant")))
        .order_by(Message.created_at)
    )
    return [m for m in rows.scalars().all() if m.content]


@router.get("/pending", response_model=list[PendingOut])
async def list_pending(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> list[PendingOut]:
    rows = await session.execute(
        select(PendingAction)
        .where(
            PendingAction.user_id == user.id,
            PendingAction.status == "en_attente",
            PendingAction.expires_at > utcnow(),
        )
        .order_by(PendingAction.created_at.desc())
    )
    return [PendingOut(id=a.id, tool=a.tool_name, summary=a.summary, risk=a.risk) for a in rows.scalars().all()]


async def _resolve(session: AsyncSession, user: User, action_id: str, approved: bool) -> dict:
    row = await session.execute(
        select(PendingAction).where(PendingAction.user_id == user.id, PendingAction.id == action_id)
    )
    action = row.scalar_one_or_none()
    if action is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Action introuvable.")
    result = await resolve_pending(session, user, action, approved)
    return {"status": result.status, "message": result.message}


@router.post("/pending/{action_id}/confirm", dependencies=[Depends(rate_limit)])
async def confirm_pending(
    action_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await _resolve(session, user, action_id, True)


@router.post("/pending/{action_id}/reject")
async def reject_pending(
    action_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    return await _resolve(session, user, action_id, False)
