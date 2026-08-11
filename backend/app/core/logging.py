"""Journalisation structuree JSON, sans contenu de conversation."""
from __future__ import annotations

import json
import logging
import sys
from typing import Any

_SENSITIVE_KEYS = {"content", "body", "message_text", "password", "token", "authorization"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra = getattr(record, "context", None)
        if isinstance(extra, dict):
            payload.update({k: v for k, v in extra.items() if k not in _SENSITIVE_KEYS})
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)


def log_event(logger: logging.Logger, message: str, **context: Any) -> None:
    logger.info(message, extra={"context": context})
