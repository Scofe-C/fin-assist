"""Retrieval of a tool result the context no longer holds.

Compaction clears old tool results out of the prompt and leaves a stub naming
the call. `context_retrieve` reads them back, and this module is the seam it
reads them through.

## Why there is a seam here at all

The design records `context_retrieve` as the one tool that reads a table instead
of wrapping a service, and that stays true: `PostgresTurnStore.fetch` reads
`agent_tool_call`. But a Postgres-only tool is a tool replay regime A cannot
exercise. Regime A runs with no database and a store that writes nowhere, so
every retrieval in an eval would answer "not found" -- the branch under test
would be the error path, forever, while the path that matters shipped untested.

So the tool depends on a Protocol with two implementations, exactly as the loop
depends on `TurnStore`. `MemoryTurnStore` is both: it is the regime-A store the
loop already calls with every result, and it answers `fetch` from the same list.
One object and one list, deliberately -- a separate recorder beside `transcript`
and the store would be a third copy of the same values, and this codebase has
already paid twice for two copies that could disagree.

## The ref is the ordinal, not a hash

Block 04 wrote the ref as `sha256:...`. It is `t3` instead: the model is already
taught that `[t3:path]` means the third tool call of this turn, `seq` is already
that number in `agent_tool_call`, and one numbering scheme is one thing to get
wrong instead of two. It also settles authorization structurally. `t3` means
nothing outside the run the source was constructed against, so a ref the model
invents can only ever address a call in its own turn -- there is no id it could
pass that would reach another user's data.

## The second form, and the prediction it disproves

This file used to end by predicting that layer 2 would need *content* addressing,
"because a summary references `message` rows across runs". Unit 49 built that half
and it needed no such thing. `m7` is the seventh message of this conversation:
`message` already has a `seq`, `UNIQUE (conversation_id, seq)` already makes it a
key, and the authorization argument above carries over one scope up without a word
changed -- a seq means nothing outside the conversation the source was built for,
so an invented `m` ref can only ever miss inside the reader's own thread. A hash
would have bought a second numbering scheme, which is the thing the paragraph
above rejects, in exchange for addressing across threads that nothing wants.

The two forms are one grammar with two scopes, so they are parsed by one function
that returns which scope it read. A ref is `t` or `m` and then digits; anything
else is refused by name rather than guessed at, for the reason `parse_ref` gives.

## What a retrieved message is, and what it is not

It is context, never evidence. `verification.receipts_from` numbers every tool
call of the turn into the whitelist, so a retrieval *is* a receipt -- but what
this one carries back is a prose string, and `numeric_verify.harvest` admits a
leaf only when the whole leaf parses as a number. A price inside a sentence is
therefore not whitelisted by being retrieved, and a model that re-quotes a figure
out of its own earlier answer still has to fetch it again or fail verification.
That is the same argument `domain/summary` makes about a summary -- a number with
no `as_of` must not become a permanent fact -- arriving here as a property of the
shapes rather than as a rule anybody has to remember. `tests/unit/test_context_retrieve.py`
asserts it in both directions, because a property nothing checks is a property
that stops being true.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from app.agent.budget import BudgetSpec
from app.agent.llm.base import ToolCall
from app.agent.tools.registry import ToolOutcome
from app.domain.numeric_verify import VerificationResult

REF_PREFIX = "t"
MESSAGE_REF_PREFIX = "m"


@dataclass(frozen=True, slots=True)
class RetrievedMessage:
    """One message of this conversation, read back after a summary replaced it.

    Three fields and no fourth. `created_at` is not here and neither is
    `agent_run_id`: what the model needs is what was said and who said it, and
    every field beyond that is one more thing for a turn to reason about at the
    cost of context this layer exists to save.
    """

    seq: int
    role: str
    content: str

    @property
    def ref(self) -> str:
        return format_message_ref(self.seq)


@dataclass(frozen=True, slots=True)
class RetrievedCall:
    """One tool call, read back after its result left the context."""

    seq: int
    tool: str
    args: Mapping[str, Any]
    result: Mapping[str, Any] | None
    error: str | None = None

    @property
    def ref(self) -> str:
        return format_ref(self.seq)


class ResultSource(Protocol):
    """Where `context_retrieve` reads from. Two implementations, same shape.

    Four methods in two pairs, one pair per scope: `fetch`/`refs` over this turn's
    tool calls, `fetch_message`/`message_refs` over this conversation's messages.
    Both pairs are on the one Protocol rather than split into a second seam,
    because the tool that reads them is one tool -- a `MessageSource` beside this
    would mean two objects the driver has to construct consistently, and the
    docstring above spends four paragraphs on why one object and one list is the
    shape this codebase keeps choosing.
    """

    async def fetch(self, seq: int) -> RetrievedCall | None: ...

    async def refs(self) -> tuple[str, ...]:
        """Every ref that would resolve, for the error message on one that does not.

        The spec asks for an explicit failure rather than an empty result, so the
        model can tell the information is really gone. Listing what does exist is
        the same treatment an unknown tool name gets: a model that can see the
        valid options corrects itself in one turn, while a bare "not found"
        invites it to try the same wrong ref again.
        """
        ...

    async def fetch_message(self, seq: int) -> RetrievedMessage | None: ...

    async def message_refs(self) -> tuple[str, ...]:
        """The same courtesy for the other scope.

        A source with no conversation behind it answers `()`, and the tool turns
        that into a sentence saying this turn has no thread to read -- which is
        the true state of a report narrative or an alert enrichment, neither of
        which has a `conversation` row at all.
        """
        ...


def format_ref(seq: int) -> str:
    return f"{REF_PREFIX}{seq}"


def format_message_ref(seq: int) -> str:
    return f"{MESSAGE_REF_PREFIX}{seq}"


def parse_any_ref(ref: object) -> tuple[str, int] | None:
    """`"t3"` -> `("t", 3)`, `"m7"` -> `("m", 7)`. Anything else -> `None`.

    One function for both scopes, so the two forms cannot drift into two
    grammars -- which is the whole reason the second form is an ordinal and not a
    hash. The prefix comes back rather than a boolean because the caller dispatches
    on it, and a boolean named `is_message` would be a third spelling of the same
    fact.

    Deliberately strict about the near misses, and there are three now. `"3"` is
    the number without the grammar; `"sha256:..."` is the form Block 04 originally
    specified; `"t3:price"` is an *annotation*, which shares the ordinal but is a
    different thing said in a different place -- a path is what the answer cites,
    not what the retrieval asks for. Accepting any of them quietly would teach the
    model a grammar nothing else in this system shares.
    """
    if not isinstance(ref, str):
        return None
    text = ref.strip()
    if not text:
        return None
    kind, digits = text[0], text[1:]
    if kind not in (REF_PREFIX, MESSAGE_REF_PREFIX):
        return None
    if not digits.isdigit():
        return None
    seq = int(digits)
    return (kind, seq) if seq >= 1 else None


def parse_ref(ref: object) -> int | None:
    """The tool-call half of `parse_any_ref`, kept because two callers want only it.

    `compaction` stubs and `verification` both number tool calls and neither has
    any business resolving an `m` ref, so narrowing here is a real narrowing rather
    than an alias.
    """
    parsed = parse_any_ref(ref)
    return parsed[1] if parsed is not None and parsed[0] == REF_PREFIX else None


def parse_message_ref(ref: object) -> int | None:
    """The message half. Same narrowing, other scope."""
    parsed = parse_any_ref(ref)
    return parsed[1] if parsed is not None and parsed[0] == MESSAGE_REF_PREFIX else None


class MemoryTurnStore:
    """A `TurnStore` that keeps everything in memory, and the `ResultSource` for it.

    This is what lets replay regime A run with nothing started, and it is also
    the proof that `core` really does not know about a database -- if it did,
    this class could not stand in for one.

    ## Why it takes a history

    Because the module docstring's own argument would otherwise be broken in the
    place it was written. A `fetch_message` that only `PostgresTurnStore` can
    answer is a branch replay regime A can never exercise -- every message
    retrieval in an eval would take the "not found" path, forever, while the path
    that matters shipped untested. That is the defect this class exists to prevent,
    and adding the second scope without it would have reintroduced it here.

    The driver passes the **same** sequence it put on `ThreadContext.history`, and
    the seq comes off each mapping's `_seq` -- the key `store/conversations.history_for`
    writes and `context.for_provider` strips. One list, read two ways, rather than
    a second copy of the conversation that could disagree with the prompt about
    what was said.
    """

    def __init__(self, history: Sequence[Mapping[str, Any]] = ()) -> None:
        self.history = list(history)
        self.run_id = 0
        self.tool_calls: list[tuple[int, ToolCall, ToolOutcome]] = []
        self.finished: tuple[str, str, Mapping[str, object], str | None] | None = None
        self.verification: VerificationResult | None = None
        self.rejected_text: str | None = None

    async def begin_run(self, spec: BudgetSpec) -> int:
        self.run_id = 1
        return self.run_id

    async def record_tool_call(
        self, run_id: int, seq: int, call: ToolCall, outcome: ToolOutcome
    ) -> None:
        self.tool_calls.append((seq, call, outcome))

    async def finish(
        self,
        run_id: int,
        outcome: str,
        *,
        text: str,
        budget: Mapping[str, object],
        error: str | None = None,
        verification: VerificationResult | None = None,
        rejected_text: str | None = None,
    ) -> None:
        self.finished = (outcome, text, budget, error)
        self.verification = verification
        self.rejected_text = rejected_text

    async def fetch(self, seq: int) -> RetrievedCall | None:
        for recorded_seq, call, outcome in self.tool_calls:
            if recorded_seq != seq:
                continue
            # `stored`, not `payload`. Retrieval exists to hand back what the
            # tool actually returned, which is the whole reason `ToolOutcome`
            # carries both -- handing back the truncated copy would make the
            # round trip cost a tool call and return nothing new.
            return RetrievedCall(
                seq=recorded_seq,
                tool=call.name,
                args=dict(call.args),
                result=None if outcome.is_error else dict(outcome.stored),
                error=str(outcome.stored.get("error")) if outcome.is_error else None,
            )
        return None

    async def refs(self) -> tuple[str, ...]:
        return tuple(format_ref(seq) for seq, _call, _outcome in self.tool_calls)

    async def fetch_message(self, seq: int) -> RetrievedMessage | None:
        for message in self.history:
            if _seq_of(message) != seq:
                continue
            content = message.get("content")
            if not isinstance(content, str):
                # A tool-call round, written by `core._append_round` as a list of
                # blocks. It has no `_seq` in the first place -- those rounds are
                # this turn's and are never loaded out of `message` -- so this is
                # belt and braces rather than a live branch, and it refuses rather
                # than stringifying, because a retrieval that hands back
                # `[{'type': 'tool_use', ...}]` is answering with the transcript's
                # shape through the conversation's door.
                return None
            return RetrievedMessage(seq=seq, role=str(message["role"]), content=content)
        return None

    async def message_refs(self) -> tuple[str, ...]:
        return tuple(
            format_message_ref(seq)
            for seq in (_seq_of(message) for message in self.history)
            if seq is not None
        )


def _seq_of(message: Mapping[str, Any]) -> int | None:
    """The `_seq` a loaded message carries, or `None` for one that was never loaded.

    `None` rather than a raise: a `ThreadContext.history` assembled by hand -- every
    unit test in this repo, and `evals/harness.py` until Block 08 gives a case a
    thread -- carries no seq at all, and a source over one has nothing to retrieve
    rather than something to fail about. `summarize` reads the same absence the same
    way and says so in the summary block instead of promising a ref it cannot serve.
    """
    seq = message.get("_seq")
    return seq if isinstance(seq, int) and not isinstance(seq, bool) else None
