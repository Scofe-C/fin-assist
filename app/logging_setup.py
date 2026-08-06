"""Structured logging.

CLAUDE.md: stdlib logging over print; JSON structured for prod; no secrets in
logs.

Every record carries a trace_id as a top-level field. The skeleton acceptance
criterion is that one X-Trace-Id greps out a complete chain across six
processes, and a trace id buried inside the message text is not greppable as
structure.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime

from app.tracing import current, trace_id_of

_RESERVED = frozenset(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {
    "message",
    "asctime",
    "taskName",
}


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
            if k not in _RESERVED:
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
