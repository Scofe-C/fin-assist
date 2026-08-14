"""agent_run and agent_tool_call SQL. No business logic, only statements.

A run is opened and then closed. `start` inserts with a NULL outcome, `finish`
settles it, and between the two the row is the record of a turn that is in
flight -- which is why migration 017 had to make `outcome` nullable, and why
`finished_at` is set here rather than defaulted.

`agent_tool_call.result` takes the **complete** tool result, not the truncated
copy the model was shown. Migration 007 puts it plainly: without it "why did the
agent say portfolio risk was high that time" is permanently unanswerable,
because you keep the output and lose the input. The verifier makes the opposite
choice for the opposite reason, and `app/agent/verification.py` explains why.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb


async def start(
    conn: AsyncConnection,
    *,
    user_id: int,
    trigger: str,
    trace_id: str,
    prompt_version: str,
    toolset_version: str,
    model: str,
    model_params: dict[str, Any],
    budget: dict[str, Any],
    skillset_version: str | None = None,
) -> int:
    """Open a run. `outcome` stays NULL until `finish`.

    `budget` is the *limits* the turn was given, not what it spent. The spend
    lands in its own columns at `finish`, so one row answers both "what was it
    allowed" and "what did it use" -- which is the comparison any budget
    question starts from.
    """
    cur = await conn.execute(
        """
        INSERT INTO agent_run (user_id, trigger, trace_id, prompt_version,
                               toolset_version, skillset_version, model,
                               model_params, budget)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (user_id, trigger, trace_id, prompt_version, toolset_version,
         skillset_version, model, Jsonb(model_params), Jsonb(budget)),
    )
    row = await cur.fetchone()
    return row["id"]


async def record_tool_call(
    conn: AsyncConnection,
    *,
    run_id: int,
    seq: int,
    tool_name: str,
    args: dict[str, Any],
    result: dict[str, Any] | None,
    result_bytes: int,
    error: str | None = None,
    duration_ms: int | None = None,
) -> None:
    """Append one call. `seq` is 1-based and unique within the run.

    The same number the `[t1:...]` annotation grammar uses, so a stored row and
    a citation in the answer name the same call.
    """
    await conn.execute(
        """
        INSERT INTO agent_tool_call (agent_run_id, seq, tool_name, args,
                                     result, result_bytes, error, duration_ms)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (run_id, seq, tool_name, Jsonb(args),
         None if result is None else Jsonb(result),
         result_bytes, error, duration_ms),
    )


async def finish(
    conn: AsyncConnection,
    *,
    run_id: int,
    outcome: str,
    tokens_in: int,
    tokens_out: int,
    tokens_cached: int,
    cost_usd: Decimal,
    tool_call_count: int,
    wall_ms: int | None,
    error: str | None = None,
    verification_passed: bool | None = None,
    verification_failures: dict[str, Any] | None = None,
    annotation_coverage: Decimal | None = None,
) -> None:
    """Settle a run.

    The three verification arguments default to None and mean it: a turn that
    was never checked writes NULL, which is not the same claim as checked and
    clean. `verification_passed` reflects blocking findings only -- a warning is
    recorded in `verification_failures` and does not make the run untrusted.
    """
    await conn.execute(
        """
        UPDATE agent_run
           SET outcome = %s,
               tokens_in = %s, tokens_out = %s, tokens_cached = %s,
               cost_usd = %s, tool_call_count = %s, wall_ms = %s,
               error = %s,
               verification_passed = %s,
               verification_failures = %s,
               annotation_coverage = %s,
               finished_at = now()
         WHERE id = %s
        """,
        (outcome, tokens_in, tokens_out, tokens_cached, cost_usd,
         tool_call_count, wall_ms, error, verification_passed,
         None if verification_failures is None else Jsonb(verification_failures),
         annotation_coverage, run_id),
    )


async def set_llm_trace(
    conn: AsyncConnection, *, run_id: int, trace: list[dict[str, Any]]
) -> None:
    """Store the model exchange the run actually had.

    `llm_trace` has been a column with no writer since migration 007, while
    `ReplayLLMClient.from_trace` has claimed to read "the same shape the real
    client writes" -- so the promise that turning a bad production run into a
    regression case is "a copy rather than a translation" was not true yet. It is
    now: the client accumulates the trace in our own field names, and this writes
    it.

    Separate from `finish` on purpose. `TurnStore` is the loop's Protocol and the
    loop knows nothing about a provider; the trace belongs to the client, so the
    driver writes it rather than widening a seam that would then carry a provider
    concept into `core`.
    """
    await conn.execute(
        "UPDATE agent_run SET llm_trace = %s WHERE id = %s", (Jsonb(trace), run_id)
    )


async def fetch_tool_call(
    conn: AsyncConnection, *, run_id: int, seq: int, user_id: int
) -> dict[str, Any] | None:
    """One recorded call, by its ordinal within a run the user owns.

    The join on `user_id` is defence in depth. The run is fixed by the caller and
    never taken from the model, exactly as `get_alert_status` fixes the user --
    but a run id that arrives wrong for any other reason should read nothing
    rather than read somebody else's turn, and the cost of saying so in SQL is
    one join.

    Reads within the same transaction that recorded the call, which is what lets
    a retrieval find a result from earlier in the turn it is still inside.
    """
    cur = await conn.execute(
        """
        SELECT c.seq, c.tool_name, c.args, c.result, c.error
          FROM agent_tool_call c
          JOIN agent_run r ON r.id = c.agent_run_id
         WHERE c.agent_run_id = %s AND c.seq = %s AND r.user_id = %s
        """,
        (run_id, seq, user_id),
    )
    return await cur.fetchone()


async def tool_call_seqs(
    conn: AsyncConnection, *, run_id: int, user_id: int
) -> list[int]:
    """Every ordinal recorded for this run, so a bad ref can be answered usefully."""
    cur = await conn.execute(
        """
        SELECT c.seq
          FROM agent_tool_call c
          JOIN agent_run r ON r.id = c.agent_run_id
         WHERE c.agent_run_id = %s AND r.user_id = %s
         ORDER BY c.seq
        """,
        (run_id, user_id),
    )
    return [row["seq"] for row in await cur.fetchall()]


async def open_runs(conn: AsyncConnection) -> int:
    """How many runs were opened and never settled.

    The number migration 017 exists to make askable. A non-zero steady value
    means processes are dying mid-turn; under the old NOT NULL those runs left
    no row and this returned nothing to worry about.
    """
    cur = await conn.execute("SELECT count(*) AS n FROM agent_run WHERE outcome IS NULL")
    row = await cur.fetchone()
    return row["n"]
