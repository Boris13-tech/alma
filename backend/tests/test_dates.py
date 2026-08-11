"""Analyse des expressions temporelles francaises."""
from __future__ import annotations

from datetime import UTC, datetime

from app.core.dates import next_occurrence, parse_french_datetime, parse_recurrence

NOW = datetime(2026, 8, 11, 10, 0, tzinfo=UTC)  # mardi


def test_demain_avec_heure():
    result = parse_french_datetime("rappelle-moi demain a 18h", "Europe/Paris", NOW)
    assert result == datetime(2026, 8, 12, 16, 0, tzinfo=UTC)


def test_jour_de_la_semaine():
    result = parse_french_datetime("vendredi 14h30", "Europe/Paris", NOW)
    assert result == datetime(2026, 8, 14, 12, 30, tzinfo=UTC)


def test_duree_relative():
    result = parse_french_datetime("dans 2 heures", "Europe/Paris", NOW)
    assert result == datetime(2026, 8, 11, 12, 0, tzinfo=UTC)


def test_date_explicite():
    result = parse_french_datetime("15 septembre a 9h", "Europe/Paris", NOW)
    assert result == datetime(2026, 9, 15, 7, 0, tzinfo=UTC)


def test_texte_sans_date():
    assert parse_french_datetime("appeler maman", "Europe/Paris", NOW) is None


def test_recurrences():
    assert parse_recurrence("chaque lundi") == "hebdomadaire:lu"
    assert parse_recurrence("tous les jours") == "quotidien"
    assert parse_recurrence("le 15 du mois") is None
    assert parse_recurrence("chaque 15 du mois") == "mensuel:15"


def test_prochaine_occurrence():
    base = datetime(2026, 8, 17, 8, 0, tzinfo=UTC)
    assert next_occurrence("quotidien", base).day == 18
    assert next_occurrence("hebdomadaire:lu", base).day == 24
    assert next_occurrence("mensuel:15", base).month == 9
