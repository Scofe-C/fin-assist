"""Opening a thread under a frozen set of preferences.

Block 07 section 3, and the one seam between `store/preferences` (rows),
`store/conversations` (the frozen copy) and `agent/context` (the prompt).

## Why the read-back

`open_thread` writes the snapshot and then reads it back, rather than passing on
the values it already had. That looks like a wasted query and is the whole
mechanism.

ARCHITECTURE section 6: **within one thread the preference snapshot is frozen.**
If the prompt were built from the in-memory read, that guarantee would hold only
for as long as one Python function keeps a variable alive -- true today, because a
turn is one request, and quietly false the moment a second turn is served by a
different process. Building from the column instead makes the freeze a property of
the data. The failure it prevents is not a wrong answer; it is a **cache miss with
nothing in the diff to explain it**, which is the same class of defect the sorted
tool registry exists for.

It also makes the property testable now, on single-turn threads: activate a
preference between the write and the render, and the prompt does not move.

## Defaults are not written here

`ensure_defaults` runs at startup, not on this path. A read that writes is a read
that can fail for reasons the caller cannot explain, and this one runs inside a
chat turn's transaction -- so a user with no rows gets an empty snapshot and an
agent that knows it has no preferences, which is the honest answer and exactly
what the forbidden tier is for.
"""

from __future__ import annotations

from psycopg import AsyncConnection

from app.agent.context import Preferences
from app.domain import preferences as prefs
from app.store import conversations
from app.store import preferences as pref_store
from app.store import users as user_store


async def open_thread(conn: AsyncConnection, *, user_id: int) -> tuple[int, Preferences]:
    """Open a conversation and return it with the preferences it is frozen under.

    Two returns rather than one because the caller needs both and neither implies
    the other: the id is what messages are appended to, and the snapshot is what
    the prompt is built from. A caller that had only the id would have to read the
    column again, and one that had only the snapshot could not write a message.
    """
    active = await pref_store.active_for(conn, user_id=user_id)
    conversation_id = await conversations.open_conversation(
        conn, user_id=user_id, preference_snapshot=prefs.to_snapshot(active)
    )
    # Through `preferences_of`, not from `active`. Two things follow from going the
    # long way round: the freeze stops being a property of this function's stack
    # frame, and the function multi-turn will call is the function turn one already
    # goes through -- so there is one read path rather than a written one and a used
    # one that can disagree.
    return conversation_id, await preferences_of(conn, conversation_id=conversation_id)


async def preferences_of(conn: AsyncConnection, *, conversation_id: int) -> Preferences:
    """The preferences an existing thread is answered under.

    The only read of a frozen snapshot there is, and `open_thread` goes through it
    on turn one rather than keeping the values it just wrote. So multi-turn adds a
    caller and no path: turn seven is answered under what turn one froze because it
    calls the same function turn one did, not because somebody remembered to.
    """
    stored = await conversations.snapshot_of(conn, conversation_id=conversation_id)
    return Preferences(prefs.from_snapshot(stored))


async def ensure_all_defaults(conn: AsyncConnection) -> int:
    """Give every user an active row for every key. Returns how many were written.

    Block 02 asks for this at startup rather than as a migration, and gives the
    reason: as a data migration, every new `pref_key` needs another one, and one
    that loops the user table has a runtime that grows with it.

    **The worker runs it, and `web-api` does not.** ARCHITECTURE section 1 says in
    one line that `web-api` runs no scheduled work, and a loop over every user at
    boot is scheduled work however short it is. The cost of that choice is worth
    naming: an API started with no worker serves a user who has no preference rows,
    which produces an empty snapshot and an agent that says it does not know their
    preferences. That is the honest answer rather than a broken one, and it is
    exactly what the forbidden tier exists to make sayable.
    """
    written = 0
    for user_id in await user_store.all_ids(conn):
        written += await pref_store.ensure_defaults(conn, user_id=user_id)
    return written
