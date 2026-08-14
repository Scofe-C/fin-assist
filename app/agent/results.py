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

Content addressing is what layer 2 will need, because a summary references
`message` rows across runs. That is when a second ref form earns its keep.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from app.agent.budget import BudgetSpec
from app.agent.llm.base import ToolCall
from app.agent.tools.registry import ToolOutcome
from app.domain.numeric_verify import VerificationResult

REF_PREFIX = "t"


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
    """Where `context_retrieve` reads from. Two implementations, same shape."""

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


def format_ref(seq: int) -> str:
    return f"{REF_PREFIX}{seq}"


def parse_ref(ref: object) -> int | None:
    """`"t3"` -> `3`. Anything else -> `None`, and the caller says so out loud.

    Deliberately strict about the two near misses. `"3"` is the number without
    the grammar and `"sha256:..."` is the form Block 04 originally specified, so
    both are shapes a model could plausibly produce; accepting them quietly would
    teach it a grammar the annotation checker does not share.
    """
    if not isinstance(ref, str):
        return None
    text = ref.strip()
    if not text.startswith(REF_PREFIX):
        return None
    digits = text[len(REF_PREFIX) :]
    if not digits.isdigit():
        return None
    seq = int(digits)
    return seq if seq >= 1 else None


class MemoryTurnStore:
    """A `TurnStore` that keeps everything in memory, and the `ResultSource` for it.

    This is what lets replay regime A run with nothing started, and it is also
    the proof that `core` really does not know about a database -- if it did,
    this class could not stand in for one.
    """

    def __init__(self) -> None:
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
