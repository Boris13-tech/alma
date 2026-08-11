"""Outils de l'agent testes directement, sans passer par le modele."""
from __future__ import annotations

from app.agent.tools.base import ToolContext
from app.agent.tools.budget_tools import get_expense_summary, record_expense
from app.agent.tools.comms_tools import send_email, send_message
from app.agent.tools.contacts_tools import create_contact
from app.agent.tools.memory_tools import list_memories, remember
from app.agent.tools.shopping_tools import add_shopping_item, list_shopping_items, mark_shopping_item
from app.agent.tools.study_tools import list_study_sessions, plan_study_week
from app.agent.tools.tasks_tools import create_reminder, create_task, get_daily_plan, list_tasks
from tests.conftest import create_user


async def _ctx(session, **kwargs) -> ToolContext:
    user = await create_user(**kwargs)
    return ToolContext(session=session, user=user, request_id="test")


async def test_create_task_and_list(session):
    ctx = await _ctx(session)
    created = await create_task(ctx, {"title": "Appeler maman", "due_at": "demain a 18h"})
    assert created.status == "success"
    listed = await list_tasks(ctx, {"scope": "toutes"})
    assert listed.data["tasks"][0]["title"] == "Appeler maman"


async def test_create_task_without_title_asks_for_clarification(session):
    ctx = await _ctx(session)
    result = await create_task(ctx, {"title": "  "})
    assert result.status == "needs_clarification"


async def test_shopping_flow(session):
    ctx = await _ctx(session)
    await add_shopping_item(ctx, {"items": [{"name": "lait"}, {"name": "riz"}, {"name": "savon"}]})
    listed = await list_shopping_items(ctx, {"only_pending": True})
    assert {i["name"] for i in listed.data["items"]} == {"lait", "riz", "savon"}
    assert listed.data["items"][0]["category"] in {"frais", "epicerie", "hygiene"}

    await mark_shopping_item(ctx, {"name": "riz", "purchased": True})
    remaining = await list_shopping_items(ctx, {"only_pending": True})
    assert {i["name"] for i in remaining.data["items"]} == {"lait", "savon"}


async def test_expense_summary(session):
    ctx = await _ctx(session)
    await record_expense(ctx, {"amount": 20, "category": "nourriture"})
    await record_expense(ctx, {"amount": 5.5, "category": "transport"})
    summary = await get_expense_summary(ctx, {"period": "mois"})
    assert summary.data["total"] == 25.5
    assert summary.data["breakdown"]["nourriture"] == 20.0


async def test_daily_plan_aggregates_everything(session):
    ctx = await _ctx(session)
    await create_task(ctx, {"title": "Appeler maman", "due_at": "aujourd'hui a 23h"})
    await create_reminder(ctx, {"message": "Prendre le traitement", "trigger_at": "aujourd'hui a 22h"})
    plan = await get_daily_plan(ctx, {})
    titles = [t["title"] for t in plan.data["tasks"]]
    assert "Appeler maman" in titles
    assert plan.data["reminders"][0]["message"] == "Prendre le traitement"


async def test_email_fails_loudly_when_provider_is_disabled(session):
    ctx = await _ctx(session)
    await create_contact(ctx, {"alias": "professeur", "full_name": "M. Martin", "email": "prof@example.com"})
    result = await send_email(ctx, {"contact_query": "professeur", "subject": "Absence", "body": "Bonjour"})
    assert result.status == "failure"
    assert "pas reussi" in result.message


async def test_message_to_unknown_contact_is_not_invented(session):
    ctx = await _ctx(session)
    result = await send_message(ctx, {"contact_query": "maman", "text": "Je rentre a 19h"})
    assert result.status == "failure"
    assert "contact" in result.message.lower()


async def test_ambiguous_contact_triggers_clarification(session):
    ctx = await _ctx(session)
    await create_contact(ctx, {"alias": "maman", "full_name": "Marie", "phone": "+33600000001"})
    await create_contact(ctx, {"alias": "maman bis", "full_name": "Marthe", "phone": "+33600000002"})
    result = await send_message(ctx, {"contact_query": "maman", "text": "coucou"})
    assert result.status == "needs_clarification"


async def test_memory_respects_the_off_switch(session):
    ctx = await _ctx(session, email="memoire@example.com", memory_enabled=False)
    result = await remember(ctx, {"key": "boisson", "value": "the vert"})
    assert result.status == "failure"
    assert (await list_memories(ctx, {})).data["memories"] == []


async def test_memory_refuses_sensitive_values(session):
    ctx = await _ctx(session)
    result = await remember(ctx, {"key": "banque", "value": "mon code pin est 1234"})
    assert result.status == "failure"


async def test_study_planning_creates_sessions(session):
    ctx = await _ctx(session)
    result = await plan_study_week(ctx, {"subject": "Criminalistique", "exam_date": "dans 14 jours",
                                         "sessions_per_week": 3, "session_minutes": 60})
    assert result.status == "success"
    listed = await list_study_sessions(ctx, {"days": 20})
    assert listed.data["total_minutes"] >= 60
