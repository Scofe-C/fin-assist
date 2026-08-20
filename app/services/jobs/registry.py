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
from datetime import date
from typing import TypeVar

from psycopg import AsyncConnection
from pydantic import BaseModel

PayloadT = TypeVar("PayloadT", bound=BaseModel)

# A handler receives an open transaction. Its writes and the job being marked
# done commit together, so a crash mid-handler rolls both back and the reaper
# re-queues the job.
Handler = Callable[[AsyncConnection, BaseModel, "JobMeta"], Awaitable[None]]


class PrerequisiteNotReady(Exception):
    """This job's upstream kind has not completed for its trading day.

    Not a failure, and the distinction is the same one `runner`'s module docstring
    draws one level up. A handler raising this is reporting that the work is not
    yet doable, which is a third outcome beside transient and permanent: it retries
    like a transient failure and reads like neither.

    It exists because the alternative was measurably worse. Raising a bare
    exception lands in `runner`'s generic clause and logs "job failed" at WARNING,
    escalating to ERROR on the last attempt -- so a daily chain waiting forty
    minutes for `daily_bars` looks exactly like a handler that is broken, in the
    log an operator reads first. Block 01 section 7 splits transient from permanent
    precisely so that "retry everything" cannot hide a structural break; letting
    "waiting" hide inside "failed" reintroduces the same conflation.

    The retry itself is the runner's existing backoff -- 2, 4, 8, 16 then 32
    minutes, about an hour over five attempts. Block 01 section 7 specifies "15
    minutes, at most 4 times", and the two are close enough that a second
    mechanism would be a parallel path to maintain for one job's benefit. Its own
    re-enqueue was considered and rejected: `store/jobs.enqueue` is
    `ON CONFLICT DO NOTHING`, so re-enqueuing under the same daily bucket returns
    None and the chain stops **silently**, and `meta.attempts` is per job row so it
    resets on every re-enqueue and cannot count the waits.
    """


@dataclass(frozen=True, slots=True)
class JobMeta:
    """What a handler is allowed to know about its own job row."""

    id: int
    kind: str
    traceparent: str
    attempts: int
    # A `date`, or None for a kind nothing depends on. Typed `object | None` until
    # Unit 27, which was survivable while no handler read it and stopped being so
    # the moment two of them had to pass it to `store/jobs.is_kind_done`, whose
    # whole job is comparing it to a `trading_day` column.
    trading_day: date | None = None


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
