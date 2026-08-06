"""A log call must never be able to kill its caller.

This guards a bug that actually happened. The ensure_partitions handler logged
`extra={"created": [...]}`, `created` is a LogRecord attribute, and `logging`
raises `KeyError: "Attempt to overwrite 'created' in LogRecord"` rather than
ignoring it. Inside a job handler that exception is a failed job, so every run
failed and retried on backoff forever -- and the recorded last_error was a
KeyError about logging, which points nowhere near partitions.
"""

from __future__ import annotations

import json
import logging

import pytest

from app.logging_setup import RESERVED, JsonFormatter, get_logger, safe_key


@pytest.mark.parametrize("reserved", sorted(RESERVED))
def test_every_reserved_name_survives_being_passed_as_extra(reserved, caplog):
    """Exhaustive, not a sample: the trap is that you cannot tell which names
    are reserved by looking at them. `created`, `module`, `name`, `msg` and
    `process` all look like perfectly ordinary field names."""
    log = get_logger("test.reserved")
    with caplog.at_level(logging.INFO):
        log.info("ok", extra={reserved: "value"})
    assert caplog.records, f"logging with extra={reserved!r} produced no record"


def test_raw_logger_still_raises_which_is_why_the_adapter_exists():
    """Adversarial case. If stdlib logging ever stopped raising here, the
    adapter would be dead weight and this test would say so."""
    raw = logging.getLogger("test.raw")
    # The level has to be enabled: a disabled level short-circuits before the
    # record is built, so the KeyError never happens -- which is also why this
    # trap hides in code paths that only log at DEBUG.
    raw.setLevel(logging.INFO)
    with pytest.raises(KeyError):
        raw.info("boom", extra={"created": 1})


def test_safe_key_only_renames_collisions():
    assert safe_key("created") == "created_"
    assert safe_key("job_id") == "job_id"
    assert safe_key("kind") == "kind"


def test_non_reserved_extras_reach_the_json_output():
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "msg", None, None)
    record.job_id = 7
    record.kind = "ensure_partitions"
    payload = json.loads(JsonFormatter().format(record))
    assert payload["job_id"] == 7
    assert payload["kind"] == "ensure_partitions"
    assert payload["msg"] == "msg"
    assert "trace_id" in payload


def test_formatter_output_is_one_json_object_per_record():
    """Structured logs are consumed line by line; a record spanning lines breaks
    every downstream parser."""
    record = logging.LogRecord("t", logging.INFO, __file__, 1, "multi\nline", None, None)
    rendered = JsonFormatter().format(record)
    assert "\n" not in rendered
    assert json.loads(rendered)["msg"] == "multi\nline"
