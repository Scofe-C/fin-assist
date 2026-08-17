"""conversation and message SQL. The first writer either table has ever had.

Both were created by migration 007 and nothing has written to them since, which
is why `GET /v1/chat/runs/{run_id}` could not exist before this module: `agent_run`
has no text column, deliberately -- `services/agent_runs.finish` says outright that
the answer belongs to the conversation and the driver writes it there. So a run
with no `message` row is a run whose answer cannot be read back, and the reconnect
endpoint would only have been able to say that the turn had finished.

## What goes in `content`

The raw model text, markers and all. `message` is the conversation as it actually
happened -- migration 007's own comment on the table -- and `[t1:quotes.0.price]`
is part of what the model said. Stripping happens once on the way out, in
`services/chat.display_text`, so both consumers of an answer strip it identically
rather than each holding a copy of the grammar.

## `token_estimate` stays NULL

The column exists for compaction layer 2, which re-derives a context from these
rows and needs to know what it is spending. Layer 2 is not built. Writing a number
now would put a value in a column nobody reads, computed by a rule layer 2 may not
use -- and a wrong estimate is worse than an honest NULL, which is what "cannot be
computed has its own representation" means applied to a column.
"""

from __future__ import annotations

from typing import Any

from psycopg import AsyncConnection


async def open_conversation(conn: AsyncConnection, *, user_id: int) -> int:
    """Start a thread.

    One row per chat request today, because a turn is single-turn: no history is
    loaded and `preference_snapshot` keeps its `'{}'` default. Both of those are
    thread concerns and they land together with multi-turn, since a snapshot taken
    for a thread that only ever has one turn cannot be observed to be frozen.
    """
    cur = await conn.execute(
        "INSERT INTO conversation (user_id) VALUES (%s) RETURNING id", (user_id,)
    )
    row = await cur.fetchone()
    return row["id"]


async def append_message(
    conn: AsyncConnection,
    *,
    conversation_id: int,
    seq: int,
    role: str,
    content: str,
    agent_run_id: int | None = None,
) -> int:
    """Append one message. `seq` is 1-based and unique within the conversation.

    Append-only: a correction is another message, never an UPDATE. The unique
    constraint on `(conversation_id, seq)` is what makes a double-write of the
    same turn an error rather than a duplicated answer.
    """
    cur = await conn.execute(
        """
        INSERT INTO message (conversation_id, seq, role, content, agent_run_id)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING id
        """,
        (conversation_id, seq, role, content, agent_run_id),
    )
    row = await cur.fetchone()
    return row["id"]


async def fetch_run(
    conn: AsyncConnection, *, run_id: int, user_id: int
) -> dict[str, Any] | None:
    """One run and its published answer, if it has one.

    The join on `user_id` is the same defence in depth `agent_runs.fetch_tool_call`
    uses: the run id arrives from a URL, and a wrong one must read nothing rather
    than read somebody else's turn.

    `answer` is NULL for three different runs -- one still in flight, one whose
    prose verification withheld, and one that failed -- and the caller cannot tell
    them apart from this column alone. That is `services/chat.ChatAnswer`'s job,
    which is why it reads `outcome` and `verification_passed` out of the same row.
    """
    cur = await conn.execute(
        """
        SELECT r.id, r.outcome, r.error, r.cost_usd, r.tool_call_count, r.wall_ms,
               r.verification_passed, r.verification_failures, r.annotation_coverage,
               r.started_at, r.finished_at,
               m.content AS answer
          FROM agent_run r
          LEFT JOIN message m
                 ON m.agent_run_id = r.id AND m.role = 'assistant'
         WHERE r.id = %s AND r.user_id = %s
        """,
        (run_id, user_id),
    )
    return await cur.fetchone()
