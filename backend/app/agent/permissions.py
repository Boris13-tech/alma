"""Modele de permissions: quel outil peut s'executer sans validation humaine."""
from __future__ import annotations

from dataclasses import dataclass

from app.agent.tools.base import Risk, Tool
from app.models import User

AUTONOMY_LEVELS = ("prudent", "equilibre", "autonome")

# Le risque eleve exige toujours une confirmation, quel que soit le niveau d'autonomie choisi.
_CONFIRM_MATRIX: dict[str, set[Risk]] = {
    "prudent": {Risk.MEDIUM, Risk.HIGH},
    "equilibre": {Risk.HIGH},
    "autonome": {Risk.HIGH},
}


@dataclass
class Decision:
    allowed: bool
    requires_confirmation: bool
    reason: str = ""


def evaluate(tool: Tool, user: User) -> Decision:
    level = user.autonomy_level if user.autonomy_level in AUTONOMY_LEVELS else "equilibre"
    if tool.risk in _CONFIRM_MATRIX[level]:
        return Decision(
            allowed=True,
            requires_confirmation=True,
            reason=f"risque {tool.risk.value} et niveau d'autonomie {level}",
        )
    return Decision(allowed=True, requires_confirmation=False)
