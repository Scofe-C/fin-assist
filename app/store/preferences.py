"""`user_preference` SQL. The first reader or writer this table has ever had.

Created by migration 007 and empty since. Block 07 section 3 is what gives it
rows, and this gate gives it the two that need no user interface: the defaults,
and the read a prompt is built from.

## `proposed` never leaves here

`active_for` filters on `status = 'active'` in the statement, and that is the
enforcement of Block 02 section 8's sixth row -- an unconfirmed proposal does not
enter a prompt at all. It is deliberately not a caller's responsibility and
deliberately not a branch in the renderer: `domain/preferences.tier_of` raises if
it is ever handed one, so the two halves assert each other rather than one of them
being trusted.

The partial unique index `WHERE status = 'active'` is what makes "one active value
per key" true rather than hoped for, and it is also what `ensure_defaults` conflicts
against.

## Append-only, like `txn`

Block 02 lists this table among the append-only ones. A preference that changes is
a new row plus `superseded_by_id` on the old one, never an `UPDATE` of `pref_value`
-- which is what lets somebody ask how their risk tolerance moved over six months.
The one column this gate does update is `seen_at`, and that is not a correction: it
records that a rendering happened, and it is monotonic.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from app.domain.preferences import PREF_KEYS, PreferenceEntry, defaults_for

_COLUMNS = """
    pref_key, pref_value, source, status, inference_strength, seen_at, evidence_quote
"""


def _entry(row: Mapping[str, Any]) -> PreferenceEntry:
    return PreferenceEntry(
        key=row["pref_key"],
        value=row["pref_value"],
        source=row["source"],
        status=row["status"],
        inference_strength=row["inference_strength"],
        seen_at=row["seen_at"],
        evidence_quote=row["evidence_quote"],
    )


async def active_for(conn: AsyncConnection, *, user_id: int) -> dict[str, PreferenceEntry]:
    """Every preference in force for this user, keyed by `pref_key`.

    `status = 'active'` is in the statement rather than in the caller. See the
    module docstring: this is the one place the proposed-never-reaches-a-prompt
    rule can be made structural, because a row the query cannot return is a row no
    renderer can mishandle.

    Returns a dict rather than a list because the partial unique index already
    guarantees at most one per key, and a list would invite a caller to write the
    loop that discovers that for itself.
    """
    cur = await conn.execute(
        f"SELECT {_COLUMNS} FROM user_preference "  # noqa: S608  fixed column list
        "WHERE user_id = %s AND status = 'active'",
        (user_id,),
    )
    return {row["pref_key"]: _entry(row) for row in await cur.fetchall()}


async def ensure_defaults(conn: AsyncConnection, *, user_id: int) -> int:
    """Give this user an active row for every key that has none. Returns how many.

    Application-side and idempotent, which Block 02 asks for explicitly and gives
    the reason for: as a data migration, every new `pref_key` would need another
    one, and a migration that inserts rows per user is a migration whose runtime
    grows with the user table.

    `ON CONFLICT` names the **partial** index, predicate and all, so two processes
    starting together resolve to one row rather than to an error. That is not
    hypothetical -- `web-api` and `worker` both run this at startup, in containers
    that come up at the same time.

    A row is never overwritten. A user who has set something has set it, and a
    process restart is not an event that should reconsider that.
    """
    written = 0
    for key, value in defaults_for().items():
        cur = await conn.execute(
            """
            INSERT INTO user_preference (user_id, pref_key, pref_value, source, status)
            VALUES (%s, %s, %s, 'default', 'active')
            ON CONFLICT (user_id, pref_key) WHERE status = 'active' DO NOTHING
            RETURNING id
            """,
            (user_id, key, Jsonb(value)),
        )
        if await cur.fetchone():
            written += 1
    return written


async def mark_seen(conn: AsyncConnection, *, user_id: int, keys: tuple[str, ...]) -> int:
    """Record that these preferences were shown to the user. Returns how many moved.

    Monotonic: `seen_at IS NULL` is in the `WHERE`, so a second rendering does not
    move the first one's timestamp. That matters because `seen_at` is evidence
    about *when* somebody first had the chance to object, and a value that keeps
    advancing answers a different question.

    Not an exception to the append-only rule. This records that a rendering
    happened; it corrects nothing, and there is no earlier claim it overwrites.
    """
    if not keys:
        return 0
    cur = await conn.execute(
        """
        UPDATE user_preference SET seen_at = now()
        WHERE user_id = %s AND pref_key = ANY(%s) AND status = 'active' AND seen_at IS NULL
        """,
        (user_id, list(keys)),
    )
    return cur.rowcount


async def all_keys_present(conn: AsyncConnection, *, user_id: int) -> bool:
    """Whether every known key has an active row. For tests and the health of a seed."""
    active = await active_for(conn, user_id=user_id)
    return set(active) >= set(PREF_KEYS)


async def set_from_form(
    conn: AsyncConnection, *, user_id: int, key: str, value: Any
) -> tuple[str, int | None]:
    """Write one preference the user filled in. Returns the outcome and the new id.

    `('updated', <id>)` or `('unchanged', None)`. The value must already have been
    through `domain.preferences.normalise`, and the caller is the one that turns an
    invalid one into a token: the comparison below is only meaningful if both sides
    went through the same normalisation, so doing it here would be doing it twice
    with one of them able to drift.

    ## Superseding is three statements and they are in this order

    The partial unique index `WHERE status = 'active'` permits exactly one active
    row per key, so the old row has to leave that predicate **before** the new one
    enters it. Then the pointer: `superseded_by_id` needs the new id, which does not
    exist until the insert. Hence lock, supersede, insert, point back.

    All four inside the caller's transaction, which is what makes the intermediate
    state -- a key with no active row at all -- unobservable. A caller that split
    them across transactions would leave a window in which `active_for` returns four
    preferences out of five, and the fifth would read as a key that was never seeded.

    ## Why this is not an `UPDATE` of `pref_value`

    Block 02 lists this table among the append-only ones and gives the reason as a
    question a user can ask: how did my risk tolerance move over six months.
    `UPDATE` answers it with the present tense forever. The lifecycle columns are
    updated -- `status`, `superseded_by_id` -- and the claim itself never is.

    ## `unchanged` writes nothing, and that is the point

    Saving the value that is already stored is not an event. Appending a row for it
    would fill the history above with changes of mind that did not happen, and the
    reader who pressed the button would be the one who caused it.

    ## But the value is not the whole claim, and Unit 30c found out the hard way

    "Same value" was the whole test until a consumer started acting on *provenance*.
    `DEFAULTS["report_focus"]` is `"risk"`, so a reader choosing risk from the form
    was submitting the value already sitting there on a `default` row -- and getting
    `unchanged`, no row, and a tier still reading "system fallback". The one thing
    they cannot express is agreement with the default, which is the exact preference
    the page displays first.

    That is not a cosmetic gap: `report_focus` on a default tier shapes no report and
    reaches no prompt as the reader's own, so the whole of section 3.5 was
    unreachable for the value most readers would pick.

    So `unchanged` now means the same value **from the same channel**. Adopting a
    default is a change -- `source` moves `default` -> `form` and the provenance line
    stops saying the system chose it -- and an append-only history whose promise is
    "what changed" has to record it. Re-saving a value already on a `form` row is
    still nothing.
    """
    cur = await conn.execute(
        "SELECT id, pref_value, source FROM user_preference "
        "WHERE user_id = %s AND pref_key = %s AND status = 'active' FOR UPDATE",
        (user_id, key),
    )
    current = await cur.fetchone()
    if (
        current is not None
        and current["pref_value"] == value
        and current["source"] == "form"
    ):
        return "unchanged", None

    if current is not None:
        await conn.execute(
            "UPDATE user_preference SET status = 'superseded' WHERE id = %s",
            (current["id"],),
        )
    cur = await conn.execute(
        """
        INSERT INTO user_preference
            (user_id, pref_key, pref_value, source, status, seen_at, activated_at)
        VALUES (%s, %s, %s, 'form', 'active', now(), now())
        RETURNING id
        """,
        (user_id, key, Jsonb(value)),
    )
    row = await cur.fetchone()
    assert row is not None  # noqa: S101  a RETURNING insert that wrote nothing
    new_id = int(row["id"])
    if current is not None:
        await conn.execute(
            "UPDATE user_preference SET superseded_by_id = %s WHERE id = %s",
            (new_id, current["id"]),
        )
    return "updated", new_id
