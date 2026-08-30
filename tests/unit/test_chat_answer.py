"""The chat answer DTO: one shape, whether it was streamed or fetched later.

Four states have to stay apart -- running, answered, withheld, failed -- and three
of them have no prose. Collapsing any two would be the same mistake in a new place:
a stopped run reading as a short successful one.
"""

from __future__ import annotations

from decimal import Decimal

from app.agent.core import TurnResult
from app.agent.llm.base import ToolCall
from app.agent.tools.registry import ToolOutcome
from app.domain.numeric_verify import Finding as VerifyFinding
from app.domain.numeric_verify import VerificationResult
from app.services.chat import (
    ChatAnswer,
    answer_of,
    answer_of_row,
    display_text,
    failed_answer,
)

BUDGET = {"tokens_in": 10, "tokens_out": 5, "cost_usd": "0.000123", "tool_call_count": 1}


def outcome() -> ToolOutcome:
    return ToolOutcome(
        payload={"price": "1"}, is_error=False, stored={"price": "1"}, stored_bytes=1
    )


def clean() -> VerificationResult:
    return VerificationResult(findings=(), numbers_checked=1, numbers_annotated=1)


def rejected() -> VerificationResult:
    return VerificationResult(
        findings=(
            VerifyFinding(
                layer="L1", severity="fail", claim="8.7%", detail="not in the transcript"
            ),
        ),
        numbers_checked=1,
        numbers_annotated=0,
    )


# -- the markers -------------------------------------------------------------


def test_the_provenance_markers_do_not_reach_a_reader():
    raw = "BTCUSDT is at $61250.1[t1:quotes.0.price], up 2%[calc:pct_change(t1,t2)]."

    assert display_text(raw) == "BTCUSDT is at $61250.1, up 2%."


def test_stripping_goes_through_the_verifier_s_own_parser():
    """Not a second regular expression. `split_annotations` is what decides what an
    annotation is, and a copy of that decision would drift the first time the
    grammar gained a marker."""
    raw = "roughly 3 percent[est]"

    assert "[est]" not in display_text(raw)


# -- the four states ---------------------------------------------------------


def test_a_verified_answer_is_answered():
    result = TurnResult(
        outcome="completed",
        text="It is at $61250.1[t1:quotes.0.price]",
        budget=BUDGET,
        run_id=7,
        tool_calls=((ToolCall("a", "get_quote", {}), outcome()),),
        verification=clean(),
    )
    answer = answer_of(result)

    assert answer.status == "answered"
    assert answer.text == "It is at $61250.1"
    assert answer.verification == "passed"
    assert answer.fallback is None
    assert answer.as_json()["tool_calls"] == [{"seq": 1, "tool": "get_quote"}]
    assert answer.as_json()["cost_usd"] == "0.000123"


def test_a_withheld_answer_has_a_null_text_and_never_an_empty_one():
    """The loop hands back `text=""` when verification failed twice. An empty
    string on the wire reads as a model that had nothing to say, which is a claim
    about the model rather than about the check that stopped it."""
    result = TurnResult(
        outcome="completed",
        text="",
        budget=BUDGET,
        run_id=8,
        partial=True,
        verification=rejected(),
        reason="- 8.7%: not in the transcript",
    )
    answer = answer_of(result)
    body = answer.as_json()

    assert answer.status == "withheld"
    assert body["text"] is None
    assert answer.verification == "failed"
    assert answer.fallback == "facts_table"
    assert body["findings"] == [
        {"layer": "L1", "severity": "fail", "claim": "8.7%", "detail": "not in the transcript"}
    ]


def test_a_stopped_run_publishes_no_prose_at_all():
    """A budget overrun can leave half a paragraph in `TurnResult.text`. Sending it
    would make the run read as a short answer -- exactly what the six distinct
    outcomes exist to prevent, arriving one layer later. `reason` carries the truth
    instead."""
    result = TurnResult(
        outcome="budget_exceeded",
        text="Your portfolio is down and",
        budget=BUDGET,
        run_id=9,
        partial=True,
        reason="cost $0.06 over the $0.05 limit",
    )
    answer = answer_of(result)

    assert answer.status == "failed"
    assert answer.text is None
    assert answer.reason == "cost $0.06 over the $0.05 limit"
    assert answer.fallback is None


def test_an_unchecked_answer_is_not_a_clean_one():
    result = TurnResult(outcome="completed", text="hello", budget=BUDGET, run_id=10)
    answer = answer_of(result)

    assert answer.status == "answered"
    assert answer.verification == "not_checked"


def test_a_completed_turn_whose_prose_was_all_marker_is_not_a_withholding():
    """The ambiguous corner, and the reason `status` is computed here rather than
    inferred by a caller: no visible text and no blocking finding is not a check
    that objected.

    The case reaching it has narrowed. It used to be written with `text=""` and read
    as "a quiet model", which is what let an empty answer count as a completed turn;
    the loop now ends that as `model_error` before this function sees it. What still
    arrives is prose that was entirely a marker, so `display_text` empties it.
    """
    result = TurnResult(
        outcome="completed",
        text="[pref:exclusions+=\"defense\" | strength=stated | quote=\"no defense\"]",
        budget=BUDGET,
        run_id=11,
        verification=clean(),
    )
    answer = answer_of(result)

    assert answer.status == "answered"
    assert answer.fallback is None


# -- read back from a row ----------------------------------------------------


def test_a_row_and_a_result_produce_the_same_answer():
    """The whole reason there is one DTO. A client that lost the stream must not
    get a different answer from the one it would have been streamed."""
    streamed = answer_of(
        TurnResult(
            outcome="completed",
            text="It is at $61250.1[t1:quotes.0.price]",
            budget={"cost_usd": "0.000123"},
            run_id=7,
            verification=clean(),
        )
    )
    fetched = answer_of_row(
        {
            "id": 7,
            "outcome": "completed",
            "error": None,
            "cost_usd": Decimal("0.000123"),
            "verification_passed": True,
            "verification_failures": None,
            "answer": "It is at $61250.1[t1:quotes.0.price]",
        }
    )

    assert fetched.text == streamed.text
    assert (fetched.status, fetched.verification) == (streamed.status, streamed.verification)
    assert fetched.as_json()["cost_usd"] == streamed.as_json()["cost_usd"]


def test_a_run_still_in_flight_is_running_not_failed():
    row = {"id": 12, "outcome": None, "error": None, "cost_usd": Decimal("0"),
           "verification_passed": None, "verification_failures": None, "answer": None}

    answer = answer_of_row(row)

    assert answer.status == "running"
    assert answer.outcome is None
    assert answer.text is None
    # The column is NOT NULL DEFAULT 0 and is only written when the run settles,
    # so its zero is "not recorded yet" while tokens are being spent. Passing it
    # through would be a claim about the cost instead of about our knowledge.
    assert answer.cost_usd is None


def test_a_fetched_run_says_it_did_not_look_at_the_transcript():
    """None, not an empty list. Zero tool calls is a fact about a turn; this
    endpoint simply did not ask."""
    row = {"id": 13, "outcome": "completed", "error": None, "cost_usd": Decimal("0"),
           "verification_passed": True, "verification_failures": None, "answer": "hi"}

    assert answer_of_row(row).as_json()["tool_calls"] is None
    assert answer_of(
        TurnResult(outcome="completed", text="hi", budget=BUDGET, run_id=1)
    ).as_json()["tool_calls"] == []


def test_the_rejected_prose_is_not_served_back():
    """`verification_failures` holds the text that failed, for a review to read.
    Serving it to a browser beside a note saying it failed is how it ends up on a
    screen anyway."""
    row = {
        "id": 14,
        "outcome": "completed",
        "error": "- 8.7%: not in the transcript",
        "cost_usd": Decimal("0.01"),
        "verification_passed": False,
        "verification_failures": {
            "rejected_text": "AAPL fell 8.7% today",
            "findings": [
                {"layer": "L1", "severity": "fail", "claim": "8.7%", "detail": "not sourced"}
            ],
        },
        "answer": None,
    }
    answer = answer_of_row(row)
    body = answer.as_json()

    assert answer.status == "withheld"
    assert body["text"] is None
    assert "8.7% today" not in str(body)
    assert body["findings"][0]["claim"] == "8.7%"


def test_money_is_a_string_on_the_wire_whichever_side_it_came_from():
    fetched = answer_of_row(
        {"id": 15, "outcome": "completed", "error": None, "cost_usd": Decimal("1000"),
         "verification_passed": True, "verification_failures": None, "answer": "hi"}
    )

    # Through domain.money.serialize, so never "1E+3".
    assert fetched.as_json()["cost_usd"] == "1000"


def test_every_terminal_frame_carries_the_same_keys():
    """One event name, one set of keys.

    `event: error` is sent both by a turn that stopped and by a driver that could
    not run one. Two shapes under one name would mean no single type describes the
    event, and a client would need two parsers -- for a frame that is also the
    first one a developer meets.
    """
    stopped = answer_of(
        TurnResult(outcome="model_error", text="", budget=BUDGET, run_id=3, reason="unreachable")
    )
    could_not_run = failed_answer("the turn could not be run: OperationalError")
    answered = answer_of(
        TurnResult(outcome="completed", text="hi", budget=BUDGET, run_id=4, verification=clean())
    )

    assert stopped.as_json().keys() == could_not_run.as_json().keys() == answered.as_json().keys()
    assert could_not_run.status == "failed"


def test_a_turn_that_never_opened_a_run_says_so_rather_than_naming_run_zero():
    """Zero is an id. A client handed one would spend a request discovering it is
    not, and there is nothing to reconnect to."""
    body = failed_answer("the turn could not be run: OperationalError").as_json()

    assert body["run_id"] is None


def test_the_dto_is_frozen():
    # `conversation_id` is required rather than defaulted, like `run_id` beside it: a
    # fourth builder that forgot it would produce an answer no client could continue
    # a thread from, and the omission would look like a threadless turn rather than
    # like a bug.
    answer = ChatAnswer(
        run_id=1,
        conversation_id=7,
        status="running",
        outcome=None,
        text=None,
        verification="not_checked",
    )
    try:
        answer.status = "answered"  # type: ignore[misc]
    except Exception as exc:
        assert type(exc).__name__ in ("FrozenInstanceError", "AttributeError")
    else:  # pragma: no cover - a mutable DTO would let two consumers diverge
        raise AssertionError("ChatAnswer must be frozen")


def test_a_marker_only_answer_reaches_the_wire_as_null_and_never_as_empty():
    """The same invariant `test_a_withheld_answer_...` states, on the other path
    into it. That test covers prose a check took away; this one covers prose that
    was never visible to begin with, and only the second could produce `""`,
    because `display_text` runs after the published/not-published decision.

    Both builders, because they are one contract: a client that lost the stream and
    refetches must not see a different answer from the one it would have streamed.
    """
    marker = '[pref:exclusions+="defense" | strength=stated | quote="no defense"]'
    streamed = answer_of(
        TurnResult(outcome="completed", text=marker, budget=BUDGET, run_id=11,
                   verification=clean())
    )
    refetched = answer_of_row(
        {"id": 11, "answer": marker, "outcome": "completed", "verification_passed": True,
         "cost_usd": Decimal("0"), "verification_failures": {}}
    )

    for answer in (streamed, refetched):
        assert answer.as_json()["text"] is None
        assert answer.text is None
        # Still `answered`, not `withheld`: nothing objected to it. The distinction
        # is what `_status` exists for.
        assert answer.status == "answered"
