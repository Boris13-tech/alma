"""Fournisseur LLM deterministe pour le developpement hors ligne et les tests.

Il ne remplace pas un vrai modele: il couvre un jeu d'intentions frequentes en francais.
Selectionne par LLM_PROVIDER=mock, jamais actif quand ANTHROPIC_API_KEY est configure.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any

from app.agent.guard import UNTRUSTED_CLOSE, UNTRUSTED_OPEN
from app.agent.llm.base import LLMResponse, ToolCall
from app.core.dates import parse_french_datetime, parse_recurrence


def _call(name: str, payload: dict[str, Any]) -> ToolCall:
    return ToolCall(id=f"toolu_{uuid.uuid4().hex[:12]}", name=name, input=payload)


def _blocks(calls: list[ToolCall], text: str = "") -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    if text:
        blocks.append({"type": "text", "text": text})
    blocks.extend({"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in calls)
    return blocks


def _split_items(fragment: str) -> list[dict[str, Any]]:
    parts = re.split(r",| et | puis ", fragment)
    items = []
    for part in parts:
        name = re.sub(r"^(du|de la|des|de l'|un|une|le|la|les|d')\s+", "", part.strip(), flags=re.IGNORECASE)
        name = name.strip(" .!?")
        if name:
            items.append({"name": name})
    return items



_TIME_NOISE = [
    r"\b(demain|aujourd'hui|apres-demain|après-demain|ce soir|ce matin)\b",
    r"\b(a|à)\s*\d{1,2}\s*h(\d{2})?\b",
    r"\b(a|à)\s+(une|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze|midi|minuit)\s+heures?\b",
    r"\b(chaque|tous les)\s+(jour|jours|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)\b",
    r"\bdans\s+\d+\s+(minutes?|heures?|jours?)\b",
]


def _message_de_resultat(brut: str) -> str:
    """Extrait la phrase lisible d'un resultat d'outil, sans le bloc de donnees externes."""
    texte = brut.split(UNTRUSTED_OPEN)[-1].split(UNTRUSTED_CLOSE)[0].strip()
    try:
        charge = json.loads(texte)
    except (json.JSONDecodeError, TypeError):
        return texte
    return str(charge.get("message", "")).strip()


def _clean_reminder_text(fragment: str) -> str:
    text = fragment
    for pattern in _TIME_NOISE:
        text = re.sub(pattern, " ", text)
    text = re.sub(r"^\s*(de\s+|d'|d\s+)", "", text.strip())
    text = re.sub(r"\s{2,}", " ", text).strip(" .,!?")
    return text.capitalize() or "Rappel"


def _clean_contact(raw: str) -> str:
    return re.sub(r"^(mon|ma|mes)\s+", "", raw.strip(), flags=re.IGNORECASE).strip()


class MockProvider:
    name = "mock"
    timezone = "Europe/Paris"

    async def complete(
        self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> LLMResponse:
        last = messages[-1] if messages else {}
        content = last.get("content")
        if isinstance(content, list):
            phrases = [
                _message_de_resultat(block.get("content", ""))
                for block in content
                if isinstance(block, dict) and block.get("type") == "tool_result"
            ]
            return LLMResponse(text=" ".join(p for p in phrases if p).strip() or "C'est fait.",
                               blocks=[{"type": "text", "text": "ok"}])
        text = (content or "").strip()
        calls = self._route(text)
        if not calls:
            return LLMResponse(
                text=(
                    "Je peux gerer tes taches, tes rappels, ton agenda, tes courses, "
                    "tes depenses et tes revisions. Que veux-tu faire ?"
                ),
                blocks=[{"type": "text", "text": "reponse"}],
            )
        return LLMResponse(text="", tool_calls=calls, blocks=_blocks(calls), stop_reason="tool_use")

    def _route(self, text: str) -> list[ToolCall]:
        raw = text.lower()
        calls: list[ToolCall] = []

        pattern_mail = (
            r"(?:envoie|ecris|écris)\s+(?:un\s+)?(?:e-?mail|mail|courriel)\s+(?:a|à)\s+"
            r"([\w' -]+?)\s+pour\s+(?:lui\s+)?dire\s+que\s+(.+)"
        )
        m = re.search(pattern_mail, raw)
        if m:
            return [_call("send_email", {"contact_query": _clean_contact(m.group(1)),
                                         "subject": "Information", "body": m.group(2).strip().capitalize()})]

        m = re.search(r"envoie\s+(?:a|à)\s+([\w' -]+?)\s+que\s+(.+)", raw)
        if m:
            return [_call("send_message", {"contact_query": _clean_contact(m.group(1)),
                                           "text": m.group(2).strip().capitalize()})]

        m = re.search(r"rappelle-moi\s+(.+)", raw)
        if m:
            trigger = parse_french_datetime(raw, self.timezone)
            calls.append(_call("create_reminder", {
                "message": _clean_reminder_text(m.group(1)),
                "trigger_at": trigger.isoformat() if trigger else "",
                "recurrence": parse_recurrence(raw) or "",
            }))

        m = re.search(r"ajoute\s+(.+?)\s+(?:a|à)\s+(?:ma|la)\s+liste(?:\s+de\s+courses)?", raw) or \
            re.search(r"ajoute\s+(?:aux\s+courses|a\s+mes\s+courses)\s+(.+)", raw)
        if m:
            calls.append(_call("add_shopping_item", {"items": _split_items(m.group(1))}))
        elif re.search(r"^(ajoute|achete|acheter)\s+(du|de la|des)\s+", raw):
            fragment = re.sub(r"^(ajoute|achete|acheter)\s+", "", raw)
            calls.append(_call("add_shopping_item", {"items": _split_items(fragment)}))

        if calls:
            return calls

        m = re.search(r"(?:j'ai\s+)?depense[^\d]*(\d+(?:[.,]\d+)?)", raw) or \
            re.search(r"(?:j'ai\s+)?dépensé[^\d]*(\d+(?:[.,]\d+)?)", raw)
        if m:
            marqueurs = ("supermarche", "supermarché", "courses", "restaurant")
            category = "nourriture" if any(w in raw for w in marqueurs) else "divers"
            return [_call("record_expense", {"amount": float(m.group(1).replace(",", ".")), "category": category})]

        if re.search(r"combien.*(depense|dépensé|dépense)", raw):
            period = "semaine" if "semaine" in raw else ("mois" if "mois" in raw else "mois")
            category = "nourriture" if "nourriture" in raw or "manger" in raw else ""
            payload = {"period": period}
            if category:
                payload["category"] = category
            return [_call("get_expense_summary", payload)]

        pattern_plan = r"(qu'est-ce que j'ai|quoi de prevu|quel est mon programme|mon programme|ma journee|ma journée)"
        if re.search(pattern_plan, raw):
            when = parse_french_datetime(raw, self.timezone)
            return [_call("get_daily_plan", {"date": when.isoformat() if when else ""})]

        if re.search(r"(mes taches|mes tâches|quelles sont mes taches|quelles sont mes tâches)", raw):
            scope = "semaine" if "semaine" in raw else "aujourdhui"
            return [_call("list_tasks", {"scope": scope})]

        if re.search(r"(qu'est-ce qu'il me manque|ma liste de courses|liste de courses)", raw):
            return [_call("list_shopping_items", {"only_pending": True})]

        m = re.search(r"(?:ajoute|cree|crée)\s+(?:une\s+)?tache\s*:?\s*(.+)", raw)
        if m:
            trigger = parse_french_datetime(raw, self.timezone)
            return [_call("create_task", {"title": m.group(1).strip().capitalize(),
                                          "due_at": trigger.isoformat() if trigger else ""})]

        m = re.search(r"(?:ajoute\s+un\s+)?rendez-vous\s+(.+)", raw)
        if m:
            trigger = parse_french_datetime(raw, self.timezone)
            if trigger:
                return [_call("create_calendar_event", {"title": "Rendez-vous", "start_at": trigger.isoformat()})]
        return calls
