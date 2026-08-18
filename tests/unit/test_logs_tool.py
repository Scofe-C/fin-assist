"""Tests for `scripts/logs.py`, the cross-process log reader.

A developer tool rather than a gate, and it still gets a test file: the repo rule
is that a new module has one, and this module's whole job is deciding what a reader
does and does not see. A log tool that quietly drops the line you needed is worse
than no log tool, because you conclude the event did not happen.

Two of these tests exist for bugs the tool shipped with and that running it found.
They assert the *boring* half as well as the interesting one, which is the lesson
Unit 10 paid for: a test passing for a reason unrelated to what it checks is worse
than one that fails.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from logs import (  # noqa: E402
    RAW_TROUBLE_RE,
    level_of,
    matches,
    parse_line,
    raw_level,
)

# Real shapes, copied from `docker compose logs --timestamps` against this stack
# rather than invented. The prefix is the service, then Docker's receive time.
OURS = (
    'streamer-1  | 2026-08-18T14:59:09.768974000Z {"ts": "2026-08-18T14:59:09.768974+00:00", '
    '"level": "INFO", "logger": "app.services.ingest_stream", "msg": "minute bars written", '
    '"trace_id": "97d49ef54e104c34e29338a5b65fe68e", "bars": 6}'
)
PG_ERROR = (
    "postgres-1  | 2026-08-18T15:04:12.853095700Z 2026-08-18 15:04:12.852 UTC [88948] "
    'ERROR:  null value in column "open" of relation "minute_bar_2026m08" '
    "violates not-null constraint"
)
PG_LOG = (
    "postgres-1  | 2026-08-18T15:00:00.000000000Z 2026-08-18 15:00:00.000 UTC [1] "
    "LOG:  database system is ready to accept connections"
)
UVICORN_ACCESS = (
    "web-api-1  | 2026-08-18T15:08:08.116400000Z INFO:     127.0.0.1:44002 - "
    '"GET /healthz HTTP/1.1" 200 OK'
)
BLANK_BODY = "postgres-1  | 2026-08-18T15:04:12.853149800Z "


def only(**overrides):
    """`matches` with every filter off unless a test turns one on."""
    kwargs = {"min_level": None, "trace": None, "pattern": None, "json_only": False}
    kwargs.update(overrides)
    return kwargs


# -- parsing ------------------------------------------------------------------

def test_our_own_record_parses_into_its_fields():
    record = parse_line(OURS)
    assert record is not None
    assert record.parsed
    assert record.service == "streamer-1"
    assert record.level == "INFO"
    assert record.msg == "minute bars written"
    assert record.logger == "app.services.ingest_stream"
    assert record.trace_id == "97d49ef54e104c34e29338a5b65fe68e"
    assert record.extras == {"bars": 6}


def test_a_records_own_timestamp_wins_over_dockers():
    """The two differ, and which one is used is a claim about when it happened.

    Docker's is when the daemon saw the line. Under load they diverge, and under
    load is when somebody reads this.
    """
    record = parse_line(OURS)
    assert record is not None
    assert record.own_timestamp is True
    assert record.when == "2026-08-18T14:59:09.768974+00:00"


def test_a_plain_text_line_keeps_its_text_and_borrows_dockers_timestamp():
    record = parse_line(PG_ERROR)
    assert record is not None
    assert record.parsed is False
    assert record.service == "postgres-1"
    assert record.own_timestamp is False
    assert record.when == "2026-08-18T15:04:12.853095700Z"
    assert "not-null constraint" in record.raw


def test_a_blank_body_is_not_a_record():
    """The regression. `parsed` used to be `not self.raw`, so a line whose body is
    empty had an empty `raw`, read as *parsed*, picked up an empty `level`, and
    survived a level filter through the "unrecognised level" escape -- which put a
    blank row between every pair of real postgres errors.

    Deriving a positive fact from the absence of a value is the mistake this
    codebase has a rule about, and it was made in the code that reports the rule's
    violations elsewhere.
    """
    assert parse_line(BLANK_BODY) is None
    assert parse_line("") is None
    assert parse_line("   ") is None


def test_a_truncated_json_line_is_kept_as_text_not_discarded():
    """A clipped log line is itself worth seeing, so failing to parse one must not
    remove it. This is the same reasoning as the 32KB tool-result cap: a truncated
    document that reads as complete is the worst outcome."""
    truncated = (
        'worker-1  | 2026-08-18T15:00:00.000000000Z '
        '{"ts": "2026-08-18T15:00:00", "msg": "hal'
    )
    record = parse_line(truncated)
    assert record is not None
    assert record.parsed is False
    assert record.raw.startswith("{")


# -- reading a level out of somebody else's format -----------------------------

def test_raw_level_reads_the_third_party_formats_we_actually_run():
    assert raw_level(PG_ERROR) == "ERROR"
    assert raw_level(PG_LOG) == "INFO", "postgres LOG is ordinary chatter, not above INFO"
    assert raw_level(UVICORN_ACCESS) == "INFO"
    assert raw_level("redis-1 | # WARNING overcommit_memory is set to 0") == "WARNING"
    assert raw_level("1:M 18 Aug 2026 * Ready to accept connections") is None


def test_fatal_and_panic_outrank_error():
    assert raw_level("FATAL:  the database system is shutting down") == "CRITICAL"
    assert raw_level("PANIC:  could not write to file") == "CRITICAL"


def test_a_bare_traceback_counts_as_trouble_even_with_no_level_word():
    """An unhandled exception in a third-party entrypoint looks like this and
    states no level at all."""
    assert raw_level("Traceback (most recent call last):") is None
    assert RAW_TROUBLE_RE.search("Traceback (most recent call last):")


# -- the filter, in both directions -------------------------------------------

def test_errors_keeps_a_postgres_error():
    """The direction the first version got right."""
    record = parse_line(PG_ERROR)
    assert record is not None
    assert matches(record, **only(min_level="WARNING"))


def test_errors_excludes_the_uvicorn_access_log():
    """The direction the first version got wrong, and the reason `--errors` was
    useless: it kept every unparsed line, so 90 minutes returned 3,120 hits of
    which 2,966 were `GET /healthz 200 OK`.

    A filter that fires in whichever direction is convenient is the shape this
    repository keeps paying for, and the too-loose direction hides the answer just
    as effectively as the too-tight one.
    """
    record = parse_line(UVICORN_ACCESS)
    assert record is not None
    assert not matches(record, **only(min_level="WARNING"))


def test_postgres_ordinary_chatter_is_below_the_threshold():
    record = parse_line(PG_LOG)
    assert record is not None
    assert not matches(record, **only(min_level="WARNING"))
    # The boring half: with no level filter it must still be there. Without this,
    # a change that dropped every plain-text line would pass the test above.
    assert matches(record, **only())


def test_a_levelless_line_is_dropped_by_a_level_filter_and_kept_without_one():
    record = parse_line("redis-1  | 2026-08-18T15:00:00.000000000Z 1:M Ready to accept connections")
    assert record is not None
    assert not matches(record, **only(min_level="WARNING"))
    assert matches(record, **only())


def test_level_is_a_threshold_not_an_equality_test():
    """`--level WARNING` has to include the ERRORs, which are what a reader wants."""
    ours_error = OURS.replace('"level": "INFO"', '"level": "ERROR"')
    record = parse_line(ours_error)
    assert record is not None
    assert matches(record, **only(min_level="WARNING"))
    assert not matches(parse_line(OURS), **only(min_level="WARNING"))  # type: ignore[arg-type]


def test_json_only_excludes_third_party_text_by_intent():
    assert not matches(parse_line(PG_ERROR), **only(json_only=True))  # type: ignore[arg-type]
    assert matches(parse_line(OURS), **only(json_only=True))  # type: ignore[arg-type]


def test_a_trace_matches_on_a_prefix():
    """So a reader can paste the first few characters out of a log line."""
    record = parse_line(OURS)
    assert record is not None
    assert matches(record, **only(trace="97d49ef5"))
    assert matches(record, **only(trace="97d49ef54e104c34e29338a5b65fe68e"))
    assert not matches(record, **only(trace="deadbeef"))


def test_a_trace_filter_excludes_lines_that_carry_no_trace():
    """Which is every third-party line. The cross-process chain is our records
    only, and a postgres line arriving in the middle of one is not part of it."""
    assert not matches(parse_line(PG_ERROR), **only(trace="97d49ef5"))  # type: ignore[arg-type]


def test_one_of_our_records_with_no_level_field_is_not_treated_as_above_the_threshold():
    """The hole mutation testing found, after the first two fixes had already
    landed and all sixteen tests passed.

    `level` is `""` when the JSON carried no `level` key, and `"" not in LEVELS`
    reached the "an unrecognised level is not evidence of being below one" escape
    -- so a record of ours that logged without a level survived `--errors`
    unconditionally. Absent and unrecognised are not the same thing, which is the
    distinction this codebase draws everywhere else and did not draw here.
    """
    no_level = (
        'worker-1  | 2026-08-18T15:00:00.000000000Z '
        '{"ts": "2026-08-18T15:00:00+00:00", "msg": "no level here"}'
    )
    record = parse_line(no_level)
    assert record is not None
    assert record.parsed and record.level == ""
    assert not matches(record, **only(min_level="WARNING"))
    # The boring half: with no threshold it must still be shown, because the
    # record is real and only its level is missing.
    assert matches(record, **only())


def test_an_unrecognised_level_is_still_shown():
    """The escape hatch the branch above exists for, and it has to keep working:
    a level this tool has never heard of is not evidence of being *below* one, so
    hiding it would lose records on the strength of a vocabulary gap."""
    odd = OURS.replace('"level": "INFO"', '"level": "TRACE"')
    record = parse_line(odd)
    assert record is not None
    assert matches(record, **only(min_level="WARNING"))


def test_level_of_answers_for_every_shape_the_stack_produces():
    """`matches` and the footer count both read this, so they cannot disagree about
    which records a level filter was unable to judge. Two producers of one field is
    the shape that has cost this project four separate defects."""
    assert level_of(parse_line(OURS)) == "INFO"
    assert level_of(parse_line(PG_ERROR)) == "ERROR"
    assert level_of(parse_line(PG_LOG)) == "INFO"
    assert level_of(parse_line(UVICORN_ACCESS)) == "INFO"
    no_level = (
        'worker-1  | 2026-08-18T15:00:00.000000000Z '
        '{"ts": "2026-08-18T15:00:00+00:00", "msg": "x"}'
    )
    assert level_of(parse_line(no_level)) is None
    redis_ready = "redis-1  | 2026-08-18T15:00:00.000000000Z 1:M Ready to accept connections"
    assert level_of(parse_line(redis_ready)) is None
