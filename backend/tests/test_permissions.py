"""Matrice des permissions selon le niveau d'autonomie."""

from __future__ import annotations

import pytest

from app.agent import permissions
from app.agent.tools.base import get_tool
from app.agent.tools.registry import REGISTRY
from app.models import User


def _user(level: str) -> User:
    return User(
        email="x@example.com",
        password_hash="x",
        display_name="Tantine",
        autonomy_level=level,
    )


@pytest.mark.parametrize(
    ("tool_name", "level", "expected"),
    [
        ("create_task", "prudent", False),
        ("add_shopping_item", "prudent", False),
        ("record_expense", "equilibre", False),
        ("update_task", "prudent", True),
        ("update_task", "equilibre", False),
        ("update_calendar_event", "autonome", False),
        ("send_email", "autonome", True),
        ("send_message", "equilibre", True),
        ("delete_task", "autonome", True),
        ("forget", "autonome", True),
    ],
)
def test_confirmation_matrix(
    tool_name: str,
    level: str,
    expected: bool,
) -> None:
    tool = get_tool(tool_name)
    assert tool is not None

    decision = permissions.evaluate(
        tool,
        _user(level),
    )

    assert decision.requires_confirmation is expected


def test_high_risk_always_requires_confirmation() -> None:
    for tool in REGISTRY.values():
        if tool.risk.value == "high":
            for level in permissions.AUTONOMY_LEVELS:
                decision = permissions.evaluate(
                    tool,
                    _user(level),
                )

                assert decision.requires_confirmation is True


def test_unknown_autonomy_level_falls_back_to_equilibre() -> None:
    tool = get_tool("update_task")
    assert tool is not None

    decision = permissions.evaluate(
        tool,
        _user("n_importe_quoi"),
    )

    assert decision.requires_confirmation is False
