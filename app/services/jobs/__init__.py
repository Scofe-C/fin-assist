"""Job queue runtime: registry, consumer, periodic scheduler.

Importing this package registers every handler, because a handler module that
is never imported is a handler that does not exist -- and the failure mode of
forgetting one is a queue filling with dead jobs.
"""

from app.services.jobs import handlers as _handlers  # noqa: F401  import for side effect
from app.services.jobs.registry import EmptyPayload, JobMeta, register, registered_kinds
from app.services.jobs.runner import drain, reap, worker_id
from app.services.jobs.scheduler import SCHEDULE, tick, validate_schedule

__all__ = [
    "SCHEDULE",
    "EmptyPayload",
    "JobMeta",
    "drain",
    "reap",
    "register",
    "registered_kinds",
    "tick",
    "validate_schedule",
    "worker_id",
]
