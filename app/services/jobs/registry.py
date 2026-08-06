"""Handler registry.

Every job kind registers a handler together with a Pydantic model for its
payload. The model is not decoration -- Block 01 section 2 requires the payload
to be re-validated after dequeue:

    Do not trust the shape you enqueued: a version upgrade makes old payloads
    incompatible.

A job sitting in the queue may have been written by an older build of this
process. Validating on the way out is what turns that into a clean, attributable
failure instead of an AttributeError deep inside a handler.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypeVar

from psycopg import AsyncConnection
from pydantic import BaseModel

PayloadT = TypeVar("PayloadT", bound=BaseModel)

# A handler receives an open transaction. Its writes and the job being marked
# done commit together, so a crash mid-handler rolls both back and the reaper
# re-queues the job.
Handler = Callable[[AsyncConnection, BaseModel, "JobMeta"], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class JobMeta:
    """What a handler is allowed to know about its own job row."""

    id: int
    kind: str
    traceparent: str
    attempts: int
    trading_day: object | None = None


@dataclass(frozen=True, slots=True)
class Registration:
    kind: str
    payload_model: type[BaseModel]
    handler: Handler


_REGISTRY: dict[str, Registration] = {}


class EmptyPayload(BaseModel):
    """For jobs that carry no arguments.

    Deliberately not `extra="allow"`: a job enqueued with fields that nothing
    reads is a sign the enqueuer and the handler disagree, and that should
    surface rather than pass silently.
    """

    model_config = {"extra": "forbid"}


def register(kind: str, payload_model: type[BaseModel] = EmptyPayload):
    """Decorator registering a handler for a job kind."""

    def decorate(fn: Handler) -> Handler:
        if kind in _REGISTRY:
            raise ValueError(f"job kind {kind!r} is already registered")
        _REGISTRY[kind] = Registration(kind=kind, payload_model=payload_model, handler=fn)
        return fn

    return decorate


def lookup(kind: str) -> Registration | None:
    return _REGISTRY.get(kind)


def registered_kinds() -> tuple[str, ...]:
    return tuple(sorted(_REGISTRY))


def clear() -> None:
    """Test-only: reset the registry."""
    _REGISTRY.clear()
