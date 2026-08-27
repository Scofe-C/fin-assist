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
rows and needs to know what it is spending. Layer 2 landed in Unit 47 and does not
read it: `agent/compaction.estimate_tokens` measures the assembled prompt rather
than summing a per-row estimate, because what decides a compaction is the size of
what is about to be sent and not the size of what was stored. So the column still
has no reader, and writing a number now would put a value in a column nobody reads
computed by a rule nobody uses -- and a wrong estimate is worse than an honest
NULL, which is what "cannot be computed has its own representation" means applied
to a column.

`updated_at` gets the opposite treatment for the opposite reason, and Unit 45 is
where it had to. It is `NOT NULL DEFAULT now()` and had no `UPDATE` anywhere, which
was harmless while a conversation held one turn: created and last touched really
were the same instant. On a thread that takes a second turn it becomes a column
that *looks* like it means something and does not -- and unlike `token_estimate` it
cannot say "unknown", because it cannot be NULL. A column with no way to abstain
has to tell the truth, so `touch` writes it.

## Four columns still have no writer, and they are all one thing

`title`, `summary`, `summary_upto_message_id` and `summarizer_version` are
compaction layer 2's, named in Block 04 -- the reversible summary, whose hard part
is that a summary must restate no number. Unit 47 built the summary and
deliberately did not persist it: it lives for one turn, so a bad summary can never
become a fact about the thread. What these columns would buy is a long thread
being *cheap* rather than merely possible, and that is still owed.

## What layer 3 reads here, since Unit 49

`fetch_message` and `message_seqs`, below. `context_retrieve` could name an
`agent_tool_call` row and nothing else, so a turn layer 2 had replaced with a
summary was unreadable for the rest of that turn. It is readable now, by
`m{seq}` -- which is why `history_for` carries the seq out with each message.
Reading this table is not writing to it: section 6's rule that compaction never
modifies `message` is untouched, and the read is scoped by user as well as by
conversation because the ref arrives from model output.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb


async def open_conversation(
    conn: AsyncConnection,
    *,
    user_id: int,
    preference_snapshot: Mapping[str, Any] | None = None,
    toolset_version: str | None = None,
    skillset_version: str | None = None,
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

    ## The two versions are frozen here for a check, not for attribution

    `agent_run` already records `toolset_version` and `skillset_version` per run, and
    that is provenance: which build produced this answer. These two are a different
    claim -- what the *thread* was opened under -- and they exist so
    `domain/threads.resumable` can refuse a second turn after a deploy moved either
    one. Section 6 freezes the tool list and the skill index within a thread, and
    before multi-turn there was no second turn for that promise to be broken by.

    Both default to `None`, which is not a convenience: `thread_for` hands NULL to
    `resumable` and `resumable` refuses on it. So a caller that opens a thread
    without saying what it opened it under gets a thread that takes exactly one
    turn, which is the safe direction and the pre-migration behaviour.
    """
    cur = await conn.execute(
        """
        INSERT INTO conversation
            (user_id, preference_snapshot, toolset_version, skillset_version)
        VALUES (%s, %s, %s, %s)
        RETURNING id
        """,
        (user_id, Jsonb(preference_snapshot or {}), toolset_version, skillset_version),
    )
    row = await cur.fetchone()
    return row["id"]


@dataclass(frozen=True, slots=True)
class ThreadRow:
    """What a resume decision needs, and nothing a turn does not.

    Deliberately not the whole `conversation` row. `preference_snapshot` is absent
    because `preferences_of` is the one read of a frozen snapshot there is and this
    must not become a second one -- the freeze being a property of the data rests on
    there being exactly one path to it. The four layer-2 columns are absent because
    nothing reads them.

    `turn_count` is not a column. It is `count(*)` over this conversation's `user`
    messages, computed in the same statement, because a stored counter and the rows
    it counts are two things that can disagree and only one of them is the history
    the prompt is built from.
    """

    conversation_id: int
    turn_count: int
    toolset_version: str | None
    skillset_version: str | None


async def thread_for(
    conn: AsyncConnection, *, conversation_id: int, user_id: int
) -> ThreadRow | None:
    """One thread a caller is entitled to continue, or `None`.

    **`user_id` is in the `WHERE`, not checked afterwards.** The id arrives in a
    request body, which makes this the same shape as `txn_for_reversal` and
    `account_by_id`, and it takes the same answer: `None` means both "no such
    thread" and "not yours", deliberately, because telling them apart confirms the
    existence of a row the caller may not see.

    `turn_count` counts `role = 'user'` rows and not all of them. A withheld answer
    writes no `assistant` row, so a message count is not twice a turn count -- and
    the question the cap asks is how many questions this thread holds, every one of
    which is in the history whether or not it was answered.

    One statement rather than a read plus a count, because two statements could see
    two different states of `message` and the cap would then be about neither.
    """
    cur = await conn.execute(
        """
        SELECT c.id,
               c.toolset_version,
               c.skillset_version,
               (SELECT count(*) FROM message m
                 WHERE m.conversation_id = c.id AND m.role = 'user') AS turn_count
          FROM conversation c
         WHERE c.id = %s AND c.user_id = %s
        """,
        (conversation_id, user_id),
    )
    row = await cur.fetchone()
    if row is None:
        return None
    return ThreadRow(
        conversation_id=int(row["id"]),
        turn_count=int(row["turn_count"]),
        toolset_version=row["toolset_version"],
        skillset_version=row["skillset_version"],
    )


async def next_seq(conn: AsyncConnection, *, conversation_id: int) -> int:
    """The `seq` the next message takes. 1 on an empty thread.

    A read then an insert, and the race it leaves is closed elsewhere rather than
    here: `api/v1/chat.MAX_CONCURRENT_TURNS` is 1, in-process, on one replica, and
    that guard is load-bearing rather than defensive -- a chat turn holds its
    connection for up to `max_wall_ms`, so a handful of concurrent turns would
    starve `/readyz`. So two turns cannot interleave on this thread today.

    `UNIQUE (conversation_id, seq)` stays the backstop for the day that stops being
    true, and its violation is the right failure then: a duplicated `seq` is two
    turns that each believe they are the next one, and an error is better than an
    answer built on the wrong history. Saying so here is cheaper than rediscovering
    which of the two mechanisms was the one holding.
    """
    cur = await conn.execute(
        "SELECT coalesce(max(seq), 0) + 1 AS next FROM message WHERE conversation_id = %s",
        (conversation_id,),
    )
    row = await cur.fetchone()
    return int(row["next"])


async def history_for(conn: AsyncConnection, *, conversation_id: int) -> list[dict[str, Any]]:
    """Prior turns as provider-shaped messages, oldest first. Segment [8].

    ## `_seq` travels with each message and never reaches the provider

    Unit 49 gave compaction layer 3 the ref that names a `message` row, and a ref
    is `m7` -- the seventh message of this conversation. So the seq has to arrive
    with the message that carries it. It rides in the same mapping rather than in a
    parallel tuple on `ThreadContext` for the reason this codebase gives every time
    the question comes up: two containers indexed the same way are two facts that
    can disagree, and layer 2 removes a *prefix* of this list, which is exactly the
    operation that would desynchronise them.

    The underscore is the existing convention, not a new one. `context._volatile`
    marks a system block the same way and `for_provider` strips every `_`-prefixed
    key on the way out, so the wire shape is unchanged and the marker cannot leak
    into a request as an unknown field.

    ## Raw content, markers and all

    `message` is the conversation as it actually happened -- migration 007's own
    comment -- and `build_context()` re-deriving from it every time is the stated
    contract. So `[t1:quotes.0.price]` goes back in as written. Stripping here would
    make the prompt and `context_retrieve` disagree about the bytes of one message,
    and the display path already strips once, in `services/chat.display_text`, which
    is where both consumers of an answer share the grammar.

    A `[pref:...]` marker travelling back is not a second chance to propose the same
    preference: `store/preferences.propose` caps a conversation at one, a branch
    whose own docstring called itself inert until this unit.

    ## Only answered turns

    A `user` row whose turn published nothing is **left out**, and it is the one
    decision in this function. Two reasons and they point the same way. A question
    nobody answered has no reply for the model to continue from -- what would follow
    it is the current message, so the thread would carry two adjacent `user` roles,
    a shape some providers reject outright. And the turn genuinely said nothing: the
    prose was withheld or the budget ran out, and presenting the question as part of
    a conversation would imply a reply that does not exist.

    The row stays in the table, which is the point of it being append-only, and it
    still counts toward `turn_count` -- a question that cost a turn cost a turn.

    **"Answered" is an `assistant` row at `seq + 1`, and it has to be that exact.**
    `api/v1/chat.py` writes the question at `next_seq` and the answer at that plus
    one, so a turn's pair is always adjacent. Anything looser breaks on a withheld
    answer in the *middle* of a thread: with `1 user, 2 assistant, 3 user (withheld),
    4 user, 5 assistant`, a test for "some later assistant row exists" keeps row 3
    and hands the provider adjacent `user` roles at 3 and 4 -- the shape this rule
    exists to prevent, reintroduced by the version of it that reads more tolerantly.
    So the predicate mirrors the writer, and if the writer ever stops pairing
    adjacently this is the other half that has to move.
    """
    cur = await conn.execute(
        """
        SELECT seq, role, content
          FROM message
         WHERE conversation_id = %s
           AND role IN ('user', 'assistant')
           AND (
             role = 'assistant'
             OR EXISTS (
               SELECT 1 FROM message reply
                WHERE reply.conversation_id = message.conversation_id
                  AND reply.role = 'assistant'
                  AND reply.seq = message.seq + 1
             )
           )
         ORDER BY seq
        """,
        (conversation_id,),
    )
    rows = await cur.fetchall()
    return [
        {"role": row["role"], "content": row["content"], "_seq": int(row["seq"])}
        for row in rows
    ]


async def fetch_message(
    conn: AsyncConnection, *, conversation_id: int, seq: int, user_id: int
) -> dict[str, Any] | None:
    """One message of this thread, read back by ref. Compaction layer 3.

    The other half of layer 3. `context_retrieve` could name an `agent_tool_call`
    row and nothing else, so a turn layer 2 had replaced with a summary was gone
    for the rest of that turn -- the summary block said so outright rather than
    inviting a call that could not be served. This is the statement that lets it be
    served.

    ## Scoped twice, and the second gate is the one that matters

    `user_id` is joined even though `api/v1/chat._refuse_unresumable` has already
    established that this caller owns this conversation. Same defence in depth as
    `fetch_run` and `agent_runs.fetch_tool_call`, and here it is doing slightly more
    than mirroring them: a ref arrives from *model output*, so the argument that a
    wrong one must read nothing rather than read somebody else's thread is not
    hypothetical. It cannot be a wrong thread either -- `seq` is unique only within
    a conversation, so `m7` addresses nothing outside the one the source was built
    for. That is the same structural authorization `t3` has, one scope up.

    ## Every role, and no filtering

    Unlike `history_for` this returns a `system` row and an unanswered `user` row
    too. The two reads answer different questions: that one builds a conversation a
    provider will accept, this one hands back what is at a ref the reader asked
    for. Hiding a row here would mean a ref that exists and resolves to nothing,
    which is the one answer a retrieval must never give -- `results.ResultSource`
    already argues that an empty result and a wrong ref have to be distinguishable.
    """
    cur = await conn.execute(
        """
        SELECT m.seq, m.role, m.content
          FROM message m
          JOIN conversation c ON c.id = m.conversation_id
         WHERE m.conversation_id = %s AND m.seq = %s AND c.user_id = %s
        """,
        (conversation_id, seq, user_id),
    )
    return await cur.fetchone()


async def message_seqs(
    conn: AsyncConnection, *, conversation_id: int, user_id: int
) -> list[int]:
    """Every seq that would resolve, for the message on one that does not.

    The mirror of `agent_runs.tool_call_seqs`, and it exists for the reason that
    one does: a model shown the refs that do exist corrects itself in one turn,
    while a bare "not found" invites it to spend another tool call on the same
    wrong ref.
    """
    cur = await conn.execute(
        """
        SELECT m.seq
          FROM message m
          JOIN conversation c ON c.id = m.conversation_id
         WHERE m.conversation_id = %s AND c.user_id = %s
         ORDER BY m.seq
        """,
        (conversation_id, user_id),
    )
    return [int(row["seq"]) for row in await cur.fetchall()]


async def touch(conn: AsyncConnection, *, conversation_id: int) -> None:
    """Record that this thread took a turn.

    The only `UPDATE` on `conversation`, and the table is not on section 6's
    append-only list -- `message` is, and a correction there is another message.
    Here the claim is about the same thread in a later state, which is the
    `account.is_active` reading rather than the `user_preference` one.

    Why it exists at all when nothing reads the column: `updated_at` is `NOT NULL
    DEFAULT now()`, so on a reused conversation it would permanently equal
    `created_at` and say, in a column named for the opposite, that the thread was
    last touched when it was opened. `message.token_estimate` is left NULL for the
    mirror-image reason -- it *can* abstain, so it does.
    """
    await conn.execute(
        "UPDATE conversation SET updated_at = now() WHERE id = %s", (conversation_id,)
    )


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

    `conversation_id` comes off the same join and is why this endpoint can serve a
    reconnect on a *thread* rather than only on a run. Without it a client that lost
    the stream recovers the answer and loses the thread, so its next question opens a
    new conversation and the reader is the only one who knows the two were related.

    It is NULL on exactly the runs `answer` is NULL on, and for the same reason --
    the join is to the published `assistant` row. A turn whose prose was withheld
    therefore cannot tell a client which thread it belonged to, which is honest
    rather than convenient: `run_started` carried the id at the top of the stream for
    precisely the cases the end of the stream cannot answer.
    """
    cur = await conn.execute(
        """
        SELECT r.id, r.outcome, r.error, r.cost_usd, r.tool_call_count, r.wall_ms,
               r.verification_passed, r.verification_failures, r.annotation_coverage,
               r.started_at, r.finished_at,
               m.content AS answer, m.conversation_id
          FROM agent_run r
          LEFT JOIN message m
                 ON m.agent_run_id = r.id AND m.role = 'assistant'
         WHERE r.id = %s AND r.user_id = %s
        """,
        (run_id, user_id),
    )
    return await cur.fetchone()
