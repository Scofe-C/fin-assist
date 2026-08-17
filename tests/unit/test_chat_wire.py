"""The declared wire shape and the serializer must be the same set of keys.

`ChatAnswerOut` exists so `openapi.json` describes the answer and the frontend can
be typed against it. That only helps if the declaration and `as_json()` agree, and
the failure mode if they do not is quiet in one direction and loud in the other:

- a key `as_json()` produces and the type does not declare is **silently dropped**
  by FastAPI's response validation. The endpoint keeps returning 200 and the field
  simply is not there. That is output mutation on a boundary, which is exactly what
  this project forbids of `numeric_verify` and has no more business happening here.
- a key the type declares and `as_json()` omits is a 500. Loud, and therefore not
  the one worth writing a test for.

So the assertion is key-set *equality*, over every status a turn can end in, rather
than "the response validates".
"""

from __future__ import annotations

from decimal import Decimal
from typing import get_type_hints

from app.agent.core import TurnResult
from app.agent.llm.base import ToolCall
from app.agent.tools.registry import ToolOutcome
from app.domain.numeric_verify import Finding as VerifyFinding
from app.domain.numeric_verify import VerificationResult
from app.services.chat import (
    ChatAnswerOut,
    FindingOut,
    Status,
    ToolCallOut,
    Verification,
    answer_of,
    answer_of_row,
    failed_answer,
)

BUDGET = {"cost_usd": "0.002230", "tokens_in": 2753, "tokens_out": 44}


def outcome() -> ToolOutcome:
    return ToolOutcome(
        payload={"price": "1"}, is_error=False, stored={"price": "1"}, stored_bytes=1
    )


def answered() -> TurnResult:
    return TurnResult(
        outcome="completed",
        text="BTCUSDT is at $61250.1[t1:quotes.0.price]",
        budget=BUDGET,
        run_id=668,
        tool_calls=((ToolCall("a", "get_quote", {}), outcome()),),
        verification=VerificationResult(findings=(), numbers_checked=1, numbers_annotated=1),
    )


def withheld() -> TurnResult:
    return TurnResult(
        outcome="completed",
        text="",
        budget=BUDGET,
        run_id=617,
        partial=True,
        verification=VerificationResult(
            findings=(VerifyFinding("L1", "fail", "8.7%", "not in the transcript"),),
            numbers_checked=1,
            numbers_annotated=0,
        ),
        reason="- 8.7%: not in the transcript",
    )


def stopped() -> TurnResult:
    return TurnResult(
        outcome="budget_exceeded",
        text="Your portfolio is down and",
        budget=BUDGET,
        run_id=619,
        partial=True,
        reason="cost $0.06 over the $0.05 limit",
    )


def running_row() -> dict[str, object]:
    return {
        "id": 700,
        "outcome": None,
        "error": None,
        "cost_usd": Decimal("0"),
        "verification_passed": None,
        "verification_failures": None,
        "answer": None,
    }


def test_every_status_serializes_exactly_the_declared_keys():
    declared = set(get_type_hints(ChatAnswerOut))
    bodies = {
        "answered": answer_of(answered()).as_json(),
        "withheld": answer_of(withheld()).as_json(),
        "failed": answer_of(stopped()).as_json(),
        "could_not_run": failed_answer("the turn could not be run: KeyError").as_json(),
        "running": answer_of_row(running_row()).as_json(),
    }

    for name, body in bodies.items():
        assert set(body) == declared, f"{name} does not match ChatAnswerOut"

    # And the five cover the whole vocabulary, so a new status cannot be added
    # without landing here.
    assert {b["status"] for b in bodies.values()} == set(Status.__args__)


def test_the_nested_shapes_match_too():
    body = answer_of(withheld()).as_json()
    assert set(body["findings"][0]) == set(get_type_hints(FindingOut))

    body = answer_of(answered()).as_json()
    assert body["tool_calls"] is not None
    assert set(body["tool_calls"][0]) == set(get_type_hints(ToolCallOut))


def test_the_verification_vocabulary_is_closed():
    """Three values, and `not_checked` is one of them. A boolean here would make
    "never checked" and "checked and failed" the same claim."""
    seen = {
        answer_of(answered()).verification,
        answer_of(withheld()).verification,
        answer_of(stopped()).verification,
    }
    assert seen <= set(Verification.__args__)
    assert "not_checked" in set(Verification.__args__)


def test_money_leaves_as_a_string_or_not_at_all():
    assert answer_of(answered()).as_json()["cost_usd"] == "0.002230"
    # Null while running: the column is NOT NULL DEFAULT 0 and is only written at
    # finish, so its zero would be a claim about the cost rather than about our
    # knowledge of it.
    assert answer_of_row(running_row()).as_json()["cost_usd"] is None
