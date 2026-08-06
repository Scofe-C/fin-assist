"""Structured logging.

CLAUDE.md: stdlib logging over print; JSON structured for prod; no secrets in
logs.

Every record carries a trace_id as a top-level field. The skeleton acceptance
criterion is that one X-Trace-Id greps out a complete chain across six
processes, and a trace id buried inside the message text is not greppable as
structure.

**Use get_logger(), not logging.getLogger().** `logging` reserves a set of
attribute names on LogRecord, and passing one of them in `extra=` raises
`KeyError: "Attempt to overwrite 'created' in LogRecord"` rather than being
ignored. That turns a log line into an exception, and in a job handler an
exception is a failed job -- which is how this was found: a handler logging
`extra={"created": [...]}` failed every run and retried on backoff forever.

A log call must never be able to kill its caller, so the adapter renames
colliding keys (`created` becomes `created_`) instead. Relying on everyone
remembering the reserved list would be a convention, and the failure mode for
violating it is severe enough to warrant a structural fix.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import MutableMapping
from datetime import UTC, datetime
from typing import Any

from app.tracing import current, trace_id_of

# Names LogRecord already owns. Passing any of these via extra= raises.
RESERVED = frozenset(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {
    "message",
    "asctime",
    "taskName",
}


def safe_key(key: str) -> str:
    """Rename a key that would collide with a LogRecord attribute."""
    return f"{key}_" if key in RESERVED else key


class _SafeAdapter(logging.LoggerAdapter):
    """Sanitises `extra` so a reserved name cannot raise."""

    def process(
        self, msg: Any, kwargs: MutableMapping[str, Any]
    ) -> tuple[Any, MutableMapping[str, Any]]:
        extra = kwargs.get("extra")
        if extra:
            kwargs["extra"] = {safe_key(k): v for k, v in extra.items()}
        return msg, kwargs


def get_logger(name: str) -> logging.LoggerAdapter:
    return _SafeAdapter(logging.getLogger(name), {})


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "trace_id": trace_id_of(current()),
        }
        for k, v in record.__dict__.items():
            if k not in RESERVED:
                payload[k] = v
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
