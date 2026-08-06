"""Propagation semantics for traceparent.

Skeleton acceptance requires that one X-Trace-Id greps out the full chain
across six processes. The necessary and sufficient condition is: the trace id
survives a process hop unchanged, and the span id changes on every hop. That is
what these tests pin down.
"""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from app.tracing import TRACEPARENT_RE, child_of, new_traceparent, parse, trace_id_of


def test_new_traceparent_matches_w3c_format():
    assert TRACEPARENT_RE.match(new_traceparent())


def test_child_keeps_trace_id_and_changes_span():
    parent = new_traceparent()
    child = child_of(parent)
    p_trace, p_span, p_flags = parse(parent)
    c_trace, c_span, c_flags = parse(child)
    assert c_trace == p_trace, "a hop must keep the trace id or the chain cannot be grepped"
    assert c_span != p_span, "every hop must mint a new span id"
    assert c_flags == p_flags


def test_chain_of_six_hops_keeps_one_trace_id():
    """Six processes means five hops. This is the minimal model of the chain in
    the skeleton acceptance criterion."""
    first = new_traceparent()
    current = first
    for _ in range(5):
        current = child_of(current)
    assert trace_id_of(current) == trace_id_of(first)


@given(st.one_of(st.none(), st.just(""), st.text(max_size=60)))
def test_malformed_input_starts_a_fresh_trace(garbage):
    """A bad upstream value is treated as no value, not repaired -- repairing it
    would root a whole chain at a fabricated id."""
    result = child_of(garbage)
    assert TRACEPARENT_RE.match(result)
    if parse(garbage) is None:
        assert trace_id_of(result) != trace_id_of(garbage or "")


def test_parse_rejects_wrong_version_and_length():
    assert parse("01-" + "a" * 32 + "-" + "b" * 16 + "-01") is None
    assert parse("00-" + "a" * 31 + "-" + "b" * 16 + "-01") is None
    assert parse("00-" + "A" * 32 + "-" + "b" * 16 + "-01") is None, "hex must be lowercase"


def test_trace_id_of_invalid_is_empty_string_not_none():
    # "Cannot compute" gets its own representation. The empty string here feeds
    # a log field; no caller mistakes it for a real id.
    assert trace_id_of("garbage") == ""
