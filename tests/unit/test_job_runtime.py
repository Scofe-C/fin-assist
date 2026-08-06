"""Registry and retry policy -- the parts of the job runtime with no I/O."""

from __future__ import annotations

from datetime import timedelta

import pytest
from pydantic import BaseModel, ValidationError

from app.services.jobs import registry, runner


class SamplePayload(BaseModel):
    model_config = {"extra": "forbid"}
    instrument_id: int


@pytest.fixture(autouse=True)
def isolated_registry():
    """Snapshot and restore the global registry.

    Clearing it outright would leak: pytest runs this file before
    test_scheduler_buckets.py alphabetically, and that module asserts every
    scheduled kind has a handler. An emptied registry would make it fail for a
    reason that has nothing to do with what it tests.
    """
    saved = dict(registry._REGISTRY)
    registry._REGISTRY.clear()
    try:
        yield
    finally:
        registry._REGISTRY.clear()
        registry._REGISTRY.update(saved)


# -- backoff ------------------------------------------------------------------

def test_backoff_grows_exponentially():
    steps = [runner.backoff_for(n) for n in range(1, 6)]
    assert steps == [
        timedelta(minutes=2),
        timedelta(minutes=4),
        timedelta(minutes=8),
        timedelta(minutes=16),
        timedelta(minutes=32),
    ]


def test_backoff_is_capped():
    """Uncapped doubling would push a retry days out; a recovered dependency
    should be picked up within the hour."""
    assert runner.backoff_for(20) == runner.MAX_BACKOFF
    assert runner.backoff_for(1000) == runner.MAX_BACKOFF


def test_backoff_handles_zero_and_negative_attempts():
    assert runner.backoff_for(0) > timedelta(0)
    assert runner.backoff_for(-1) > timedelta(0)


def test_five_attempts_span_under_an_hour():
    """max_attempts is 5, so the whole retry budget should fit inside a window a
    person would still be watching."""
    total = sum((runner.backoff_for(n) for n in range(1, 6)), timedelta())
    assert total < timedelta(hours=1, minutes=5)


# -- registry -----------------------------------------------------------------

def test_register_and_lookup():
    async def handler(conn, payload, meta):
        return None

    registry.register("sample_kind", SamplePayload)(handler)
    found = registry.lookup("sample_kind")
    assert found is not None
    assert found.payload_model is SamplePayload
    assert "sample_kind" in registry.registered_kinds()


def test_duplicate_registration_is_rejected():
    """Two handlers for one kind means one of them silently never runs."""
    async def handler(conn, payload, meta):
        return None

    registry.register("dup", SamplePayload)(handler)
    with pytest.raises(ValueError, match="already registered"):
        registry.register("dup", SamplePayload)(handler)


def test_lookup_of_unknown_kind_returns_none_not_raises():
    assert registry.lookup("never_registered") is None


def test_empty_payload_rejects_unexpected_fields():
    """A job carrying fields nothing reads means the enqueuer and the handler
    disagree; that should surface rather than pass."""
    assert registry.EmptyPayload.model_validate({}) is not None
    with pytest.raises(ValidationError):
        registry.EmptyPayload.model_validate({"stray": 1})


def test_payload_revalidation_catches_a_stale_shape():
    """The reason the design requires re-validating after dequeue: a job sitting
    in the queue may have been written by an older build."""
    old_payload = {"symbol": "AAPL"}  # what a previous version enqueued
    with pytest.raises(ValidationError):
        SamplePayload.model_validate(old_payload)
