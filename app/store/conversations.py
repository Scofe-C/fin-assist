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

from collections.abc import Mapping
from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb


async def open_conversation(
    conn: AsyncConnection,
    *,
    user_id: int,
    preference_snapshot: Mapping[str, Any] | None = None,
) -> int:
    """Start a thread, freezing the preferences it will be answered under.

    One row per chat request today, because a turn is single-turn -- no history is
    loaded and `ChatRequest` carries no conversation id. The previous version of
    this docstring concluded from that that the snapshot should wait for multi-turn,
    "since a snapshot taken for a thread that only ever has one turn cannot be
    observed to be frozen". Unit 30a is where that stopped being true, and the
    reason is a change in who reads it rather than a change in the threading.

    **The prompt is built from this column, never from the read that filled it.**
    `services/preferences.open_thread` writes the snapshot and then reads it back
    rather than reusing the values it just had in hand. One extra query per turn,
    and in exchange the freeze is a property of the data instead of a property of a
    variable's lifetime: a preference activated between the write and the render
    cannot move the prompt, and that is a test that runs today.

    So multi-turn inherits the guarantee rather than introducing it, and what it
    adds is only the second turn -- which is the part that was genuinely waiting.

    `None` and `{}` mean the same thing to the column and different things to a
    reader, so the default is `None`: a caller that has no preferences to freeze is
    saying so, not passing an empty dict it built for the purpose.
    """
    cur = await conn.execute(
        "INSERT INTO conversation (user_id, preference_snapshot) VALUES (%s, %s) RETURNING id",
        (user_id, Jsonb(preference_snapshot or {})),
    )
    row = await cur.fetchone()
    return row["id"]


async def snapshot_of(conn: AsyncConnection, *, conversation_id: int) -> dict[str, Any]:
    """The preferences this thread was opened under. `{}` if it froze none.

    Deliberately does not join `user_preference`. The point of the column is that
    it answers without one -- a live read would give today's values, which is the
    exact thing the snapshot exists to prevent.
    """
    cur = await conn.execute(
        "SELECT preference_snapshot FROM conversation WHERE id = %s", (conversation_id,)
    )
    row = await cur.fetchone()
    return dict(row["preference_snapshot"]) if row else {}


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


async def user_message_quoting(
    conn: AsyncConnection, *, conversation_id: int, quote: str
) -> int | None:
    """The user message this quote is verbatim inside, or `None`.

    Block 07 section 3.2 lets the model propose a preference by quoting what it
    heard, and this is the check that makes the quote evidence rather than prose.
    A sentence the user never wrote is a fabricated quote, and a card built on one
    would ask somebody to confirm words that were put in their mouth. It is the
    same shape as L1's whitelist: the claim is admitted only if it is in the
    material the model was given.

    Containment rather than equality, because section 3.4 asks for one complete
    sentence out of a message that may hold several. Case-sensitive and
    unnormalised: "verbatim" is the whole of the guarantee, and a match that
    tolerated edits would be a match that tolerated a rewrite.

    `role = 'user'` is the other half. Quoting the assistant's own summary back at
    itself would let a turn manufacture its own evidence, which is exactly the
    failure `evidence_message_id` exists to make checkable after the fact.

    The most recent match wins, because the marker was written about the message
    the model just read.
    """
    if not quote:
        return None
    cur = await conn.execute(
        """
        SELECT id FROM message
        WHERE conversation_id = %s AND role = 'user' AND strpos(content, %s) > 0
        ORDER BY seq DESC
        LIMIT 1
        """,
        (conversation_id, quote),
    )
    row = await cur.fetchone()
    return int(row["id"]) if row is not None else None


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
