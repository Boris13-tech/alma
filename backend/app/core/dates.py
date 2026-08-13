"""Analyse de dates en francais et calcul des recurrences.

Le LLM renvoie normalement une date ISO 8601. Ces fonctions servent de filet de securite
(entrees vocales approximatives) et alimentent le fournisseur LLM de developpement.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.time import ensure_utc, utcnow

_WEEKDAYS = {
    "lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3,
    "vendredi": 4, "samedi": 5, "dimanche": 6,
}
_NUMBER_WORDS = {
    "une": 1, "un": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6,
    "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12,
    "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16,
    "midi": 12, "minuit": 0,
}
_MONTHS = {
    "janvier": 1, "fevrier": 2, "février": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "aout": 8, "août": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12,
    "décembre": 12,
}


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return ensure_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))
    except ValueError:
        return None


def _extract_time(text: str) -> tuple[int, int] | None:
    m = re.search(r"(\d{1,2})\s*(?:h|:)\s*(\d{2})?", text)
    if m:
        hour = int(m.group(1))
        minute = int(m.group(2) or 0)
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return hour, minute
    m = re.search(r"\b(" + "|".join(_NUMBER_WORDS) + r")\s*heures?\b", text)
    if m:
        return _NUMBER_WORDS[m.group(1)], 0
    if "midi" in text:
        return 12, 0
    if "minuit" in text:
        return 0, 0
    return None


def parse_french_datetime(text: str, tz_name: str = "Europe/Paris", now: datetime | None = None) -> datetime | None:
    """Convertit une expression francaise ("demain a 18h") en datetime UTC. None si rien de sur."""
    if not text:
        return None
    raw = text.lower()
    tz = ZoneInfo(tz_name)
    local_now = ensure_utc(now or utcnow()).astimezone(tz)
    day: datetime | None = None

    m = re.search(r"dans\s+(\d+|" + "|".join(_NUMBER_WORDS) + r")\s+(minutes?|heures?|jours?)", raw)
    if m:
        qty = int(m.group(1)) if m.group(1).isdigit() else _NUMBER_WORDS[m.group(1)]
        unit = m.group(2)
        delta = timedelta(minutes=qty) if unit.startswith("minute") else (
            timedelta(hours=qty) if unit.startswith("heure") else timedelta(days=qty)
        )
        return ensure_utc(local_now + delta)

    m = re.search(r"\b(\d{1,2})\s+(" + "|".join(_MONTHS) + r")\b", raw)
    if m:
        month = _MONTHS[m.group(2)]
        year = local_now.year + (1 if (month, int(m.group(1))) < (local_now.month, local_now.day) else 0)
        day = local_now.replace(year=year, month=month, day=int(m.group(1)))
    elif "apres-demain" in raw or "après-demain" in raw:
        day = local_now + timedelta(days=2)
    elif "demain" in raw:
        day = local_now + timedelta(days=1)
    elif "aujourd'hui" in raw or "ce soir" in raw or "tout a l'heure" in raw:
        day = local_now
    else:
        for name, index in _WEEKDAYS.items():
            if re.search(rf"\b{name}\b", raw):
                ahead = (index - local_now.weekday()) % 7
                if ahead == 0 or "prochain" in raw:
                    ahead = ahead or 7
                day = local_now + timedelta(days=ahead)
                break

    hm = _extract_time(raw)
    if day is None and hm is None:
        return None
    if day is None:
        day = local_now
    hour, minute = hm if hm else (9, 0)
    if hm and hour < 8 and re.search(r"\b(soir|ce soir|apres-midi|après-midi)\b", raw):
        hour += 12
    candidate = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
    mots_temporaires = (
        r"aujourd'hui|ce soir|tout a l'heure|demain|lundi|mardi|"
        r"mercredi|jeudi|vendredi|samedi|dimanche"
    )
    if candidate <= local_now and not re.search(mots_temporaires, raw):
        candidate += timedelta(days=1)
    return ensure_utc(candidate)


RECURRENCE_PATTERN = re.compile(r"^(quotidien|hebdomadaire:(lu|ma|me|je|ve|sa|di)|mensuel:(\d{1,2}))$")


def parse_recurrence(text: str | None) -> str | None:
    """Normalise une recurrence en 'quotidien' | 'hebdomadaire:lu' | 'mensuel:15'."""
    if not text:
        return None
    raw = text.strip().lower()
    if RECURRENCE_PATTERN.match(raw):
        return raw
    if "chaque jour" in raw or "tous les jours" in raw or raw == "quotidien":
        return "quotidien"
    for name, index in _WEEKDAYS.items():
        if f"chaque {name}" in raw or f"tous les {name}" in raw:
            return f"hebdomadaire:{['lu','ma','me','je','ve','sa','di'][index]}"
    m = re.search(r"(?:chaque|tous les)\s+(\d{1,2})\s+du mois", raw)
    if m:
        return f"mensuel:{int(m.group(1))}"
    return None


def next_occurrence(recurrence: str, previous: datetime) -> datetime | None:
    """Prochaine occurrence apres 'previous' pour une recurrence normalisee."""
    previous = ensure_utc(previous)
    if recurrence == "quotidien":
        return previous + timedelta(days=1)
    if recurrence.startswith("hebdomadaire:"):
        return previous + timedelta(days=7)
    if recurrence.startswith("mensuel:"):
        day = int(recurrence.split(":")[1])
        month = previous.month + 1
        year = previous.year + (1 if month > 12 else 0)
        month = 1 if month > 12 else month
        last_day = [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28,
                    31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1]
        return previous.replace(year=year, month=month, day=min(day, last_day))
    return None
