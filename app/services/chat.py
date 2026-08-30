"""One answer, two consumers: the `answer` event and the run-fetch endpoint.

A turn's reply is serialized twice -- streamed while it happens, and read back by a
client that lost the stream. If those two were built independently they would
eventually disagree, and the version a user saw would depend on whether their
connection held. So there is one DTO and one place that fills it, which is the same
reason the chart, the report facts and a tool result are three serializations of one
function return rather than three calculations.

## The markers come off here

The model writes `[t1:quotes.0.price]` after a figure, because that is what makes
`numeric_verify` able to check it. It is grammar for the verifier, not prose for a
reader. `message.content` keeps it -- that table is the conversation as it actually
happened -- and it is removed on the way out, through `split_annotations`, which is
the same function the verifier parses with. A second stripper in TypeScript would
be a second definition of the grammar, and the frontend already has one rule of
this shape: numbers are parsed in exactly one file.

The spans are dropped for now. `split_annotations` returns them and the clickable
provenance badge in Block 06 will want them; carrying them through the DTO before
anything renders them would be shipping a contract with no reader.

## `status` is computed, not inferred

Four states a client has to tell apart -- running, answered, withheld, failed --
and they are not readable off any single column. `outcome IS NULL` is a run in
flight, but a withheld answer and a published one are both `completed`, separated
only by whether verification passed. Leaving that arithmetic to the caller would
put a rule with a genuinely ambiguous corner (a `completed` turn that verified and
said nothing) in the layer least able to test it.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal, TypedDict

from app.agent.core import TurnResult
from app.domain.money import serialize
from app.domain.numeric_verify import split_annotations

Status = Literal["running", "answered", "withheld", "failed"]
Verification = Literal["passed", "failed", "not_checked"]


# -- the wire shape -------------------------------------------------------------
#
# `as_json()` is not the dataclass with different capitalisation: it renames
# (`display_symbol` -> `symbol` elsewhere in this layer), computes (`fallback`),
# and flattens tuples into lists. The dataclass is the internal shape and the
# output of `as_json()` is the *wire* shape, and until now the wire shape was
# written down nowhere -- so `openapi.json` described the run-fetch endpoint as an
# untyped object and `openapi-typescript` could only hand the frontend `unknown`.
#
# Declaring it here rather than as a Pydantic model keeps every DTO in this layer
# a frozen dataclass with an `as_json()`, and puts the declaration in the same file
# as the serializer it describes. The two can still drift, which is why a test
# asserts key-set equality rather than mere validity: FastAPI validates a response
# against the declared type and silently *drops* keys it does not know, and a
# boundary that quietly edits its own output is the one thing this project's LLM
# rules forbid outright.
#
# The `answer` SSE event carries this same object. An event inside a
# `text/event-stream` can never have a schema of its own, so a client types it by
# name -- and the name exists only because the endpoint below declares it.


class FindingOut(TypedDict):
    layer: str
    severity: str
    claim: str
    detail: str


class ToolCallOut(TypedDict):
    seq: int
    tool: str


class ChatAnswerOut(TypedDict):
    run_id: int | None
    conversation_id: int | None
    status: Status
    outcome: str | None
    text: str | None
    verification: Verification
    fallback: str | None
    findings: list[FindingOut]
    cost_usd: str | None
    tool_calls: list[ToolCallOut] | None
    reason: str | None

# The outcome that means the model produced a reply. Every other value of
# `agent_run.outcome` is a turn that stopped, and a turn that stopped is not a
# short successful one -- so none of them serialize as an answer.
COMPLETED = "completed"


def display_text(raw: str) -> str:
    """The answer as a person should read it: provenance markers removed."""
    clean, _annotations = split_annotations(raw)
    return clean


@dataclass(frozen=True, slots=True)
class Finding:
    """Why an answer did not pass, in the verifier's own words.

    `claim` is the disputed figure and `detail` says what the transcript actually
    held, so a rejected number does reach the client -- deliberately, and never
    alone. "A number was not sourced" is unactionable; "$99999.99, but
    t1:quotes.0.price holds 61250.1" is the whole diagnosis, and it carries its own
    correction beside it.

    What is withheld is the *sentence* that asserted it. The rejected prose stays on
    `agent_run.verification_failures` for a review to read and is not served, because
    a paragraph reads as an answer in a way a finding does not.
    """

    layer: str
    severity: str
    claim: str
    detail: str

    def as_json(self) -> FindingOut:
        return {
            "layer": self.layer,
            "severity": self.severity,
            "claim": self.claim,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class ChatAnswer:
    """What a turn produced, or the fact that it produced no publishable answer."""

    # None when no run was ever opened -- a driver that failed before `begin_run`,
    # which is the one case where there is nothing for a client to reconnect to.
    # Zero would be an id, and a client would spend a request discovering it is
    # not one.
    run_id: int | None
    # The thread this turn belongs to, so a client that lost the stream can ask its
    # next question in the same conversation. Null on a run whose prose was never
    # published, because `fetch_run` reads it off the `assistant` row -- which is
    # why `run_started` carries it at the *top* of the stream as well: the two
    # answer the same question at moments where only one of them can.
    conversation_id: int | None
    status: Status
    outcome: str | None
    text: str | None
    verification: Verification
    findings: tuple[Finding, ...] = ()
    cost_usd: str | None = None
    # None means this answer was assembled without looking, which is not the same
    # as a turn that called no tools. The streamed answer knows its transcript; a
    # run fetched after the fact would need a second query to say anything, and
    # zero would be a claim it has not earned.
    tool_calls: tuple[tuple[int, str], ...] | None = None
    reason: str | None = None

    @property
    def fallback(self) -> str | None:
        """What a client should render instead of prose.

        Named as Block 06 specifies. The facts payload itself is not here: a facts
        schema is Block 07's, it carries its own `facts_version`, and half of one
        invented now would be a contract two blocks would then have to agree on.
        """
        return "facts_table" if self.status == "withheld" else None

    def as_json(self) -> ChatAnswerOut:
        return {
            "run_id": self.run_id,
            "conversation_id": self.conversation_id,
            "status": self.status,
            "outcome": self.outcome,
            # Null, never "". A withheld answer is a decision about prose that
            # exists; an empty string reads as a model with nothing to say.
            "text": self.text,
            "verification": self.verification,
            "fallback": self.fallback,
            "findings": [f.as_json() for f in self.findings],
            "cost_usd": self.cost_usd,
            "tool_calls": (
                None
                if self.tool_calls is None
                else [{"seq": seq, "tool": name} for seq, name in self.tool_calls]
            ),
            "reason": self.reason,
        }


def _status(*, outcome: str | None, has_text: bool, verified: bool | None) -> Status:
    if outcome is None:
        return "running"
    if outcome != COMPLETED:
        return "failed"
    if has_text:
        return "answered"
    # Completed, no prose. Verification took it away, and that is now the only way
    # to arrive here with an objection to report: a model that returned nothing at
    # all ends as `model_error` in the loop rather than reaching this line, because
    # a turn that produced nothing is not a short successful one.
    #
    # What still lands here without one is an answer that was *entirely* a marker --
    # `display_text` strips the grammar, so `result.text` is non-empty and the text
    # a reader would see is not. Nothing objected to it, so it is not a withholding,
    # and the distinction is the reason `status` is computed here instead of being
    # inferred from a null text by each caller.
    return "withheld" if verified is False else "answered"


def _verification(passed: bool | None) -> Verification:
    if passed is None:
        return "not_checked"
    return "passed" if passed else "failed"


def answer_of(result: TurnResult, *, conversation_id: int | None = None) -> ChatAnswer:
    """Build the DTO from a turn that has just finished, in memory.

    Prose is published only by a `completed` turn. A turn that ran out of budget or
    lost the model may hold a half-written paragraph in `TurnResult.text`, and
    sending it would make a stopped run read as a short answer -- which is the
    failure the loop's six distinct outcomes exist to prevent, arriving one layer
    later. `reason` says what stopped it instead. The dropped fragment is a known
    cost: nothing stores it, because `message` holds the conversation and a
    fragment nobody answered with was not part of it.
    """
    verdict = result.verification
    passed = None if verdict is None else verdict.passed
    published = result.outcome == COMPLETED and bool(result.text)
    # `or None`, because `as_json` promises null and never "" and this is where that
    # has to become true. Prose that was entirely a marker is non-empty going in and
    # empty coming out of `display_text`, which is the one way a published answer
    # reaches the wire with nothing in it.
    text = (display_text(result.text) or None) if published else None
    return ChatAnswer(
        run_id=result.run_id,
        # The driver's, not the loop's: `run_turn` knows nothing about conversations
        # and adding a field to `TurnResult` for one driver's benefit would put a
        # chat concern inside the module whose whole discipline is not importing one.
        conversation_id=conversation_id,
        status=_status(outcome=result.outcome, has_text=bool(text), verified=passed),
        outcome=result.outcome,
        text=text,
        verification=_verification(passed),
        findings=() if verdict is None else tuple(
            Finding(f.layer, f.severity, f.claim, f.detail) for f in verdict.findings
        ),
        cost_usd=_cost(result.budget.get("cost_usd")),
        tool_calls=tuple(
            (seq, call.name) for seq, (call, _outcome) in enumerate(result.tool_calls, start=1)
        ),
        reason=result.reason,
    )


def failed_answer(
    reason: str, *, run_id: int | None = None, conversation_id: int | None = None
) -> ChatAnswer:
    """The turn could not be run at all -- in the same shape as every other answer.

    A driver can fail before or outside the loop: the database is unreachable, the
    API key is missing, a dependency raised. That frame goes out under the same
    event name as a turn that stopped, so if it carried a different set of keys
    there would be no single type describing `event: error` and every client would
    need two parsers for one event. It is also the first frame a developer meets,
    which is the worst place for a shape that no test exercises.
    """
    return ChatAnswer(
        run_id=run_id,
        # Usually None and occasionally not. A turn that failed *after* the thread
        # was resolved can still say which thread it failed in, which is the
        # difference between a reader retrying in the same conversation and starting
        # over.
        conversation_id=conversation_id,
        status="failed",
        outcome=None,
        text=None,
        verification="not_checked",
        reason=reason,
    )


def answer_of_row(row: dict[str, Any]) -> ChatAnswer:
    """Build the same DTO from `store/conversations.fetch_run`.

    The findings come back from `verification_failures`, which is written by
    `services/agent_runs.failures_payload` and holds the rejected prose as well.
    The prose is deliberately not read here: it did not pass, and the endpoint that
    serves it to a browser is not the place it becomes visible.
    """
    failures = row.get("verification_failures") or {}
    findings = tuple(
        Finding(
            str(f.get("layer", "")),
            str(f.get("severity", "")),
            str(f.get("claim", "")),
            str(f.get("detail", "")),
        )
        for f in failures.get("findings", [])
    )
    raw = row.get("answer")
    # `or None` for the reason `answer_of` gives: a stored answer that was all marker
    # empties here, and the two builders have to agree or `test_a_row_and_a_result_
    # produce_the_same_answer` is asserting that one of them is wrong.
    text = (display_text(raw) or None) if raw else None
    passed = row.get("verification_passed")
    status = _status(outcome=row.get("outcome"), has_text=bool(text), verified=passed)
    return ChatAnswer(
        run_id=row["id"],
        # Off the same join `answer` comes from, so it is present on exactly the runs
        # that published prose. A reconnect to a withheld turn gets the answer's
        # absence and no thread, which is honest: nothing was said, so there is no
        # conversation to continue from this row's point of view.
        conversation_id=row.get("conversation_id"),
        status=status,
        outcome=row.get("outcome"),
        text=text,
        verification=_verification(passed),
        findings=findings,
        # `agent_run.cost_usd` is NOT NULL DEFAULT 0 and only written at `finish`,
        # so a running turn's row says 0 while tokens are being spent. Reporting
        # that would be a claim about the cost rather than about our knowledge of
        # it; null says the right thing until the run settles.
        cost_usd=None if status == "running" else _cost(row.get("cost_usd")),
        # Left None: `agent_tool_call` has them, but a client fetching a finished
        # run is asking for the answer, and the transcript is an audit question
        # with its own authorization story. Null says this call did not look;
        # an empty list would say the turn used no tools.
        tool_calls=None,
        reason=row.get("error"),
    )


def _cost(value: object) -> str | None:
    """Money as a string, through the one entry point, or absent.

    `Budget.snapshot()` has already serialized it; a row from Postgres hands back a
    Decimal. Both arrive here so that neither path can grow its own formatting.
    """
    if value is None:
        return None
    if isinstance(value, Decimal):
        return serialize(value)
    return str(value)
