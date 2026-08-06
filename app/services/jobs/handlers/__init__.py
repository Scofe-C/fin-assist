"""Job handlers. Importing this package registers all of them.

Every module listed here must be imported for its @register decorator to run.
A handler that is never imported is a handler that does not exist, and the
symptom is jobs going 'dead' for lack of a handler rather than an import error.
scheduler.validate_schedule() turns that into a startup failure.
"""

from app.services.jobs.handlers import ensure_partitions  # noqa: F401

__all__ = ["ensure_partitions"]
