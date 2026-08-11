"""Exceptions metier communes."""
from __future__ import annotations


class AlmaError(Exception):
    """Erreur applicative de base."""


class ProviderNotConfigured(AlmaError):
    """Une integration externe est appelee sans configuration valide."""


class ProviderFailure(AlmaError):
    """Une integration externe a repondu par une erreur."""
