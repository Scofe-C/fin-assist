"""`user_preference` and the frozen snapshot, against a real Postgres.

Three things need a database rather than a fixture.

**`active_for` never returning a `proposed` row** does, because the guarantee is a
`WHERE` clause. Block 02 section 8 keeps an unconfirmed proposal out of every
prompt, and this unit chose to enforce that in the statement rather than in the
renderer -- so the only thing that can be asked whether it holds is Postgres.

**`ensure_defaults`** does, because idempotence here is `ON CONFLICT` against a
**partial** unique index, predicate and all. A mock cannot have that index.

**The freeze** does, because since Unit 30a it lives on
`conversation.preference_snapshot` rather than in a variable. The claim is that a
preference activated after the thread opened does not change what that thread's
prompt says, and the only way to state it is to write a row between the two reads.

## Isolation

A fixture user of its own. `user_preference` acquires its first writer in this
unit, and the seeded user's rows are now written by the worker at every boot --
so scoping by anything but a private user id would race a developer's own stack,
which is Unit 27's finding and the third file to inherit it.
"""

from __future__ import annotations

import psycopg
import pytest

from app.agent.context import Preferences
from app.domain import preferences as prefs
from app.services import preferences as pref_service
from app.store import conversations
from app.store import preferences as pref_store

pytestmark = pytest.mark.asyncio

# Fixed rather than allocated, so a crashed run leaves one row to reclaim rather
# than a new one each time. `app_user.id` has no sequence, so choosing it is our
# problem -- the reason `tests/contract/test_reports.py` gives.
FIXTURE_USER = 900_005


@pytest.fixture(autouse=True)
async def fixture_user(conn: psycopg.AsyncConnection):
    await conn.execute(
        """
        INSERT INTO app_user (id, email, password_hash) VALUES (%s, %s, 'x')
        ON CONFLICT (id) DO UPDATE SET email = EXCLUDED.email
        """,
        (FIXTURE_USER, f"prefs-{FIXTURE_USER}@example.test"),
    )
    await _purge(conn)
    yield
    await _purge(conn)
    await conn.execute("DELETE FROM app_user WHERE id = %s", (FIXTURE_USER,))


async def _purge(conn: psycopg.AsyncConnection) -> None:
    """Messages before conversations; preferences may point at a message."""
    await conn.execute(
        "DELETE FROM user_preference WHERE user_id = %s", (FIXTURE_USER,)
    )
    await conn.execute(
        "DELETE FROM message WHERE conversation_id IN "
        "(SELECT id FROM conversation WHERE user_id = %s)",
        (FIXTURE_USER,),
    )
    await conn.execute("DELETE FROM conversation WHERE user_id = %s", (FIXTURE_USER,))


async def _evidence(conn: psycopg.AsyncConnection) -> int:
    """A real `message` row for a chat-sourced preference to point at.

    Not a convenience. `evidence_required` -- `source <> 'chat' OR
    evidence_message_id IS NOT NULL` -- is Block 07 section 3.1's rule in the
    schema: a preference taken from a conversation with no evidence behind it is
    not allowed to exist. The first draft of this file passed NULL and three tests
    failed on the constraint, which is the constraint being right.

    It also says something about the gate that writes these for real: the proposal
    path has the turn's own user message in hand, so it can satisfy this. Anything
    that could not would be inventing a preference.
    """
    conversation_id = await conversations.open_conversation(conn, user_id=FIXTURE_USER)
    return await conversations.append_message(
        conn,
        conversation_id=conversation_id,
        seq=1,
        role="user",
        content="I do not want to touch defence stocks",
    )


async def _insert(
    conn: psycopg.AsyncConnection,
    *,
    key: str,
    value: str,
    source: str = "form",
    status: str = "active",
    strength: str | None = None,
) -> int:
    from psycopg.types.json import Jsonb

    evidence = await _evidence(conn) if source == "chat" else None
    cur = await conn.execute(
        """
        INSERT INTO user_preference
          (user_id, pref_key, pref_value, source, status, inference_strength,
           evidence_message_id, evidence_quote)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            FIXTURE_USER,
            key,
            Jsonb(value),
            source,
            status,
            strength,
            evidence,
            "I do not want to touch defence stocks" if source == "chat" else None,
        ),
    )
    return (await cur.fetchone())["id"]


# -- the defaults ------------------------------------------------------------------


async def test_defaults_fill_every_key_and_then_stop(conn: psycopg.AsyncConnection):
    """Idempotent, because it runs at every worker boot. The second call writing
    nothing is the whole claim -- and it is `ON CONFLICT` against the partial unique
    index doing it, not a `SELECT` this function performs first."""
    first = await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    second = await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)

    assert first == len(prefs.PREF_KEYS)
    assert second == 0
    assert await pref_store.all_keys_present(conn, user_id=FIXTURE_USER)


async def test_a_value_the_user_set_is_never_overwritten_by_a_restart(
    conn: psycopg.AsyncConnection,
):
    """A process restart is not an event that should reconsider what somebody set.

    The active partial index is per key, so the default for a key that already has
    an active row conflicts and does nothing -- which is the correct outcome and
    also the one an `UPSERT ... DO UPDATE` would have got wrong.
    """
    await _insert(conn, key="risk_tolerance", value="conservative", source="form")

    written = await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)

    active = await pref_store.active_for(conn, user_id=FIXTURE_USER)
    assert active["risk_tolerance"].value == "conservative"
    assert active["risk_tolerance"].source == "form"
    assert len(active) == len(prefs.PREF_KEYS)
    # One short, and this is the assertion that proves the `ON CONFLICT` really
    # targets the partial index. If the predicate failed to infer it, the insert
    # would either raise or duplicate -- what it would not do is quietly return
    # nothing for exactly the one key that was already taken.
    assert written == len(prefs.PREF_KEYS) - 1


# -- proposed never leaves the store -------------------------------------------------


async def test_a_proposed_preference_is_not_returned_at_all(
    conn: psycopg.AsyncConnection,
):
    """Block 02 section 8's sixth row, enforced in the statement.

    Not a rendering tier and not a caller's responsibility: a row the query cannot
    return is a row no renderer can mishandle. `domain.tier_of` raising on one is
    the other half -- the two assert each other rather than one being trusted.
    """
    await _insert(
        conn, key="goals", value="retire early", source="chat",
        status="proposed", strength="stated",
    )

    active = await pref_store.active_for(conn, user_id=FIXTURE_USER)

    assert "goals" not in active


async def test_a_proposed_row_and_an_active_one_can_coexist_for_one_key(
    conn: psycopg.AsyncConnection,
):
    """The two partial unique indexes are separate, deliberately: somebody can have
    a risk tolerance *and* an unresolved suggestion that it should change. Only the
    active one reaches a prompt."""
    await _insert(conn, key="risk_tolerance", value="moderate", source="form")
    await _insert(
        conn, key="risk_tolerance", value="aggressive", source="chat",
        status="proposed", strength="inferred",
    )

    active = await pref_store.active_for(conn, user_id=FIXTURE_USER)

    assert active["risk_tolerance"].value == "moderate"


# -- seen_at ------------------------------------------------------------------------


async def test_being_shown_a_default_is_recorded_once_and_does_not_advance(
    conn: psycopg.AsyncConnection,
):
    """`seen_at` answers "when did they first have the chance to object", so a
    second rendering must not move it -- a value that keeps advancing answers a
    different question, and the tier that reads it would be right either way."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)

    moved = await pref_store.mark_seen(
        conn, user_id=FIXTURE_USER, keys=("risk_tolerance",)
    )
    first = (await pref_store.active_for(conn, user_id=FIXTURE_USER))["risk_tolerance"]
    again = await pref_store.mark_seen(
        conn, user_id=FIXTURE_USER, keys=("risk_tolerance",)
    )
    second = (await pref_store.active_for(conn, user_id=FIXTURE_USER))["risk_tolerance"]

    assert moved == 1
    assert again == 0
    assert first.seen_at is not None
    assert first.seen_at == second.seen_at


async def test_seeing_a_default_moves_it_off_the_forbidden_tier(
    conn: psycopg.AsyncConnection,
):
    """The one state change this gate can produce, and it changes what the agent is
    allowed to say: from "system fallback, never confirmed" to "a default the user
    has seen". Neither is attributable, and they are still different claims."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    before = (await pref_store.active_for(conn, user_id=FIXTURE_USER))["horizon"]

    await pref_store.mark_seen(conn, user_id=FIXTURE_USER, keys=("horizon",))
    after = (await pref_store.active_for(conn, user_id=FIXTURE_USER))["horizon"]

    assert prefs.tier_of(before) == prefs.DEFAULT_UNSEEN
    assert prefs.tier_of(after) == prefs.DEFAULT_SEEN
    assert not prefs.is_attributable(after)


# -- the freeze ----------------------------------------------------------------------


async def test_a_thread_is_answered_under_the_preferences_it_opened_with(
    conn: psycopg.AsyncConnection,
):
    """The claim ARCHITECTURE section 6 makes, now a property of the data.

    Before Unit 30a the snapshot was frozen only in the sense that one Python
    function kept a variable alive -- true while a turn is one request, and quietly
    false the moment a second turn is served by another process. `open_thread`
    writes the column and reads it back, so this test can change the table in
    between and watch the prompt not move.

    The failure it prevents is not a wrong answer. It is a **cache miss with
    nothing in the diff to explain it**, which is the same class of defect the
    sorted tool registry exists for.
    """
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    conversation_id, frozen = await pref_service.open_thread(conn, user_id=FIXTURE_USER)
    at_open = frozen.render()

    # Somebody activates a preference while the turn is in flight.
    await conn.execute(
        "UPDATE user_preference SET status = 'superseded' "
        "WHERE user_id = %s AND pref_key = 'risk_tolerance'",
        (FIXTURE_USER,),
    )
    await _insert(conn, key="risk_tolerance", value="aggressive", source="form")

    live = await pref_store.active_for(conn, user_id=FIXTURE_USER)
    later = await pref_service.preferences_of(conn, conversation_id=conversation_id)

    assert live["risk_tolerance"].value == "aggressive"
    assert "aggressive" not in (at_open or "")
    assert later.render() == at_open


async def test_the_snapshot_is_on_the_row_and_not_in_the_caller(
    conn: psycopg.AsyncConnection,
):
    """A second process reading the same conversation gets the same prompt.

    Stated as: the column holds it. If the freeze were in memory this column would
    still be `'{}'` -- which is exactly what it was before this unit, for every
    conversation ever opened.
    """
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    conversation_id, _ = await pref_service.open_thread(conn, user_id=FIXTURE_USER)

    stored = await conversations.snapshot_of(conn, conversation_id=conversation_id)

    assert set(stored) == set(prefs.PREF_KEYS)
    assert stored["risk_tolerance"]["source"] == "default"
    assert stored["risk_tolerance"]["seen_at"] is None


async def test_a_user_with_no_rows_gets_an_empty_snapshot_rather_than_defaults(
    conn: psycopg.AsyncConnection,
):
    """`open_thread` does not write defaults, and that is deliberate: a read that
    writes can fail for reasons its caller cannot explain, and this one runs inside
    a chat turn's transaction.

    The degradation is honest -- no preference block at all, so the agent knows it
    knows nothing, which is what the forbidden tier exists to make sayable.
    """
    _, frozen = await pref_service.open_thread(conn, user_id=FIXTURE_USER)

    assert frozen == Preferences(())
    assert frozen.render() is None


async def test_a_proposed_preference_is_not_frozen_into_a_thread(
    conn: psycopg.AsyncConnection,
):
    """End to end for the rule this whole unit is about: an unconfirmed guess must
    not reach a prompt, and the snapshot is a second place it could have."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await _insert(
        conn, key="exclusions", value="defense", source="chat",
        status="proposed", strength="stated",
    )

    conversation_id, frozen = await pref_service.open_thread(conn, user_id=FIXTURE_USER)
    stored = await conversations.snapshot_of(conn, conversation_id=conversation_id)

    assert "defense" not in (frozen.render() or "")
    assert stored["exclusions"]["value"] == []
    assert all(body["status"] == "active" for body in stored.values())
