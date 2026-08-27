"""The `TurnStore` a real driver uses: the loop's Protocol, over Postgres.

This sits in `services/` rather than in `store/` or `agent/` because it is the
only place both sides may be named. `store/` holds statements and must not know
what a `ToolOutcome` is -- a lower layer importing an upper one is the
inversion; `agent/core` must not know psycopg exists, which is the entire reason
`TurnStore` is a Protocol at all. The adapter belongs between them, and
`services/` is where this codebase puts I/O that orchestrates.

`core` never imports this module. The driver constructs it and passes it in, so
the eval driver keeps handing the loop a store that writes nowhere and regime A
keeps running with no database.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from psycopg import AsyncConnection

from app.agent.budget import BudgetSpec
from app.agent.llm.base import ToolCall
from app.agent.results import (
    RetrievedCall,
    RetrievedMessage,
    format_message_ref,
    format_ref,
)
from app.agent.tools.registry import ToolOutcome
from app.domain.numeric_verify import VerificationResult
from app.store import agent_runs as store
from app.store import conversations


class PostgresTurnStore:
    """One turn's persistence. Constructed per turn, because it holds its run.

    A class rather than three functions: `TurnStore.begin_run` is handed only
    the budget, while the row needs the user, the trigger, the trace and four
    version strings. Those belong to the turn the driver assembled, so the
    driver supplies them here and the Protocol stays as narrow as the loop
    needs it.
    """

    def __init__(
        self,
        conn: AsyncConnection,
        *,
        user_id: int,
        trigger: str,
        trace_id: str,
        prompt_version: str,
        toolset_version: str,
        model: str,
        model_params: Mapping[str, Any] | None = None,
        skillset_version: str | None = None,
        conversation_id: int | None = None,
    ) -> None:
        self._conn = conn
        self._user_id = user_id
        # `None` on purpose, and it is the honest answer for two of the three
        # drivers that build this class: `report_narrative` and
        # `enrich_alert_narrative` open no `conversation` row at all, so a message
        # ref has nothing to address and `message_refs` says so in a sentence
        # rather than returning an empty list the tool would print as "available:".
        # Making it required would have forced those two to invent a thread.
        self._conversation_id = conversation_id
        self._trigger = trigger
        self._trace_id = trace_id
        self._prompt_version = prompt_version
        self._toolset_version = toolset_version
        self._model = model
        self._model_params = dict(model_params or {})
        self._skillset_version = skillset_version
        self.run_id: int | None = None

    async def begin_run(self, spec: BudgetSpec) -> int:
        self.run_id = await store.start(
            self._conn,
            user_id=self._user_id,
            trigger=self._trigger,
            trace_id=self._trace_id,
            prompt_version=self._prompt_version,
            toolset_version=self._toolset_version,
            skillset_version=self._skillset_version,
            model=self._model,
            model_params=self._model_params,
            budget=spec.as_json(),
        )
        return self.run_id

    async def record_tool_call(
        self, run_id: int, seq: int, call: ToolCall, outcome: ToolOutcome
    ) -> None:
        # `stored`, not `payload`: the complete result is what makes the run
        # reproducible, and the truncated copy would answer a different
        # question than the one this table exists for.
        await store.record_tool_call(
            self._conn,
            run_id=run_id,
            seq=seq,
            tool_name=call.name,
            args=dict(call.args),
            result=dict(outcome.stored),
            result_bytes=outcome.stored_bytes,
            error=_error_of(outcome),
        )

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
        await store.finish(
            self._conn,
            run_id=run_id,
            outcome=outcome,
            tokens_in=int(budget["tokens_in"]),  # type: ignore[arg-type]
            tokens_out=int(budget["tokens_out"]),  # type: ignore[arg-type]
            tokens_cached=int(budget["tokens_cached"]),  # type: ignore[arg-type]
            cost_usd=Decimal(str(budget["cost_usd"])),
            tool_call_count=int(budget["tool_call_count"]),  # type: ignore[arg-type]
            wall_ms=int(budget["wall_ms"]),  # type: ignore[arg-type]
            error=error,
            verification_passed=None if verification is None else verification.passed,
            verification_failures=failures_payload(verification, rejected_text),
            annotation_coverage=None if verification is None else verification.annotation_coverage,
        )
        # `text` is not stored here. agent_run has no column for it: the answer
        # belongs to the conversation, and the driver writes it to `message`.
        # A run that withheld its prose passes text="" and the rejected version
        # travels in the failure payload instead, so the two never get confused.

    async def fetch(self, seq: int) -> RetrievedCall | None:
        """The `ResultSource` half: what `context_retrieve` reads.

        Same object as the store, and that is deliberate rather than convenient.
        It already holds the run and the connection, so a retrieval reads the
        rows this very turn wrote, uncommitted, from the transaction that wrote
        them. Handing the tool a second connection would make the current turn's
        calls invisible and every in-turn retrieval answer "not found" -- a bug
        that would only ever appear in production, because a test with one
        connection cannot see it.
        """
        if self.run_id is None:
            return None
        row = await store.fetch_tool_call(
            self._conn, run_id=self.run_id, seq=seq, user_id=self._user_id
        )
        if row is None:
            return None
        return RetrievedCall(
            seq=row["seq"],
            tool=row["tool_name"],
            args=row["args"],
            # A failed call has `result` too -- `record_tool_call` stores
            # `outcome.stored` whatever it holds, and for a failure that is
            # `{"error": ...}`. Passing it through as data would splat an `error`
            # key into the retrieval and report coverage 1/1 for a call that
            # answered nothing, which is the in-memory source's opposite reading
            # of the same call. One shape, decided here.
            result=None if row["error"] is not None else row["result"],
            error=row["error"],
        )

    async def refs(self) -> tuple[str, ...]:
        if self.run_id is None:
            return ()
        seqs = await store.tool_call_seqs(
            self._conn, run_id=self.run_id, user_id=self._user_id
        )
        return tuple(format_ref(seq) for seq in seqs)

    async def fetch_message(self, seq: int) -> RetrievedMessage | None:
        """The other scope: one `message` row of this thread. Compaction layer 3.

        Same connection and same transaction as `fetch`, which matters here for a
        reason it does not there. The question the model just asked was written to
        `message` earlier in this very turn, so a second connection would make the
        thread the model is in partially invisible to a read about that thread.

        The read is scoped by user as well as by conversation. `fetch` gets its
        authorization from the run id being one this store opened; a message seq is
        not that, so the scope is stated in the `WHERE` clause instead -- and the
        clause is the same shape `fetch_run` and `fetch_tool_call` already use.
        """
        if self._conversation_id is None:
            return None
        row = await conversations.fetch_message(
            self._conn,
            conversation_id=self._conversation_id,
            seq=seq,
            user_id=self._user_id,
        )
        if row is None:
            return None
        return RetrievedMessage(
            seq=int(row["seq"]), role=row["role"], content=row["content"]
        )

    async def message_refs(self) -> tuple[str, ...]:
        if self._conversation_id is None:
            return ()
        seqs = await conversations.message_seqs(
            self._conn, conversation_id=self._conversation_id, user_id=self._user_id
        )
        return tuple(format_message_ref(seq) for seq in seqs)


def failures_payload(
    verification: VerificationResult | None, rejected_text: str | None
) -> dict[str, Any] | None:
    """What goes into `agent_run.verification_failures`.

    **All findings, warnings included.** Block 04 requires the proximity
    heuristic's `suspicious` marks to land here while the answer is returned to
    the user unchanged, so this is deliberately wider than `passed` is: the
    column is the trend metric, and a warning that is never written cannot be
    counted. Filtering to blocking findings would have made the two agree and
    thrown away the half that measures whether attribution errors are getting
    better or worse.

    `rejected_text` is present only when the run withheld its prose. Without it
    a degraded run records that verification failed and not what was said, and
    the one question anybody asks afterwards is unanswerable.
    """
    if verification is None:
        return None
    payload = verification.as_json()
    if rejected_text is not None:
        payload["rejected_text"] = rejected_text
    return payload


def _error_of(outcome: ToolOutcome) -> str | None:
    """The most informative form of the failure, for `agent_tool_call.error`.

    `stored` first, and the difference is not cosmetic. When `core` converts a
    raised exception into a result it deliberately shows the model a redacted
    message -- "get_quote failed: KeyError" -- while keeping "KeyError:
    'symbols'" in `stored`. Reading `payload` here would put the redacted
    version in the column an operator greps, which is the same discipline as
    everywhere else in this module: the record keeps what there was, not what
    the model was shown.
    """
    if not outcome.is_error:
        return None
    for source in (outcome.stored, outcome.payload):
        error = source.get("error")
        if error is not None:
            return str(error)
    return "unspecified tool error"
