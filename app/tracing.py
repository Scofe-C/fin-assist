"""W3C traceparent.

ARCHITECTURE.md invariants: W3C traceparent everywhere; every enqueued job payload
must carry one (enforced by a NOT NULL column).

The walking-skeleton acceptance criterion is that a single X-Trace-Id can be
grepped across all six processes, which requires the trace id to survive
process boundaries unchanged rather than being regenerated at each hop.

Format: 00-<32 hex trace-id>-<16 hex parent-id>-<2 hex flags>
"""

from __future__ import annotations

import re
import secrets
from contextvars import ContextVar

TRACEPARENT_RE = re.compile(r"^00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$")

_current: ContextVar[str] = ContextVar("traceparent", default="")


def new_traceparent(trace_id: str | None = None, sampled: bool = True) -> str:
    tid = trace_id or secrets.token_hex(16)
    span = secrets.token_hex(8)
    return f"00-{tid}-{span}-{'01' if sampled else '00'}"


def parse(value: str | None) -> tuple[str, str, str] | None:
    """Validate and split. Anything malformed returns None.

    A bad upstream value is treated as no value rather than repaired --
    repairing it would root a whole trace at a fabricated id.
    """
    if not value:
        return None
    m = TRACEPARENT_RE.match(value.strip())
    return (m.group(1), m.group(2), m.group(3)) if m else None


def child_of(incoming: str | None) -> str:
    """Keep the upstream trace id, mint a new span id.

    Missing or malformed input starts a fresh trace.
    """
    parsed = parse(incoming)
    if parsed is None:
        return new_traceparent()
    trace_id, _, flags = parsed
    return f"00-{trace_id}-{secrets.token_hex(8)}-{flags}"


def trace_id_of(traceparent: str) -> str:
    parsed = parse(traceparent)
    return parsed[0] if parsed else ""


def set_current(traceparent: str) -> None:
    _current.set(traceparent)


def current() -> str:
    return _current.get()
