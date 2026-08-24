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


# -- the settings surface: Unit 30b ------------------------------------------------
#
# The write is here rather than in a unit test for one reason and it is the same one
# `ensure_defaults` is here for: the partial unique index `WHERE status = 'active'`
# is what makes superseding necessary at all, and only Postgres has it. A mock would
# let two active rows exist and every assertion below would still pass.


async def _rows(conn: psycopg.AsyncConnection, key: str) -> list[dict]:
    cur = await conn.execute(
        "SELECT id, pref_value, status, source, superseded_by_id, seen_at "
        "FROM user_preference WHERE user_id = %s AND pref_key = %s ORDER BY id",
        (FIXTURE_USER, key),
    )
    return list(await cur.fetchall())


async def test_a_form_write_supersedes_rather_than_overwriting(
    conn: psycopg.AsyncConnection,
):
    """Block 02 lists this table among the append-only ones and gives the reason as
    a question: how did my risk tolerance move over six months. An `UPDATE` of
    `pref_value` answers that in the present tense forever."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await pref_service.set_preference(
        conn, user_id=FIXTURE_USER, key="risk_tolerance", value="aggressive"
    )
    result = await pref_service.set_preference(
        conn, user_id=FIXTURE_USER, key="risk_tolerance", value="conservative"
    )

    assert result["outcome"] == "updated"
    rows = await _rows(conn, "risk_tolerance")
    assert [r["pref_value"] for r in rows] == ["moderate", "aggressive", "conservative"]
    assert [r["status"] for r in rows] == ["superseded", "superseded", "active"]
    # The chain is walkable, which is the only thing that makes the history a
    # sequence rather than three rows with timestamps.
    assert rows[0]["superseded_by_id"] == rows[1]["id"]
    assert rows[1]["superseded_by_id"] == rows[2]["id"]
    assert rows[2]["superseded_by_id"] is None


async def test_saving_the_value_already_stored_writes_nothing(
    conn: psycopg.AsyncConnection,
):
    """`unchanged` is not a formality. A no-op save that appended a row would fill
    the history above with changes of mind that did not happen, and the reader who
    pressed the button would be the one who caused it."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    first = await pref_service.set_preference(
        conn, user_id=FIXTURE_USER, key="horizon", value="short_term"
    )
    again = await pref_service.set_preference(
        conn, user_id=FIXTURE_USER, key="horizon", value="short_term"
    )

    assert (first["outcome"], again["outcome"]) == ("updated", "unchanged")
    assert len(await _rows(conn, "horizon")) == 2


async def test_the_unchanged_comparison_runs_on_the_normalised_value(
    conn: psycopg.AsyncConnection,
):
    """The reason `normalise` is in `domain/` and not in the route. A form that
    submits "  Defense  " and one that submits "Defense" are the same preference,
    and a comparison that could not tell would append a row saying otherwise."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await pref_service.set_preference(
        conn, user_id=FIXTURE_USER, key="exclusions", value=["Defense", "tobacco"]
    )
    again = await pref_service.set_preference(
        conn, user_id=FIXTURE_USER, key="exclusions", value=["  Defense  ", "tobacco"]
    )

    assert again["outcome"] == "unchanged"
    assert len(await _rows(conn, "exclusions")) == 2


async def test_agreeing_with_the_default_is_a_change(conn: psycopg.AsyncConnection):
    """The one thing `unchanged` used to make inexpressible, found by running it.

    `DEFAULTS["report_focus"]` is `"risk"`, so a reader who chooses risk from the
    form is submitting the value already sitting on a `default` row -- and the old
    comparison said "same value, nothing written". The tier stayed a default, so
    section 3.5 could not shape a report and the prompt could not call it theirs.
    The one preference a reader could not express was agreement.

    So `unchanged` compares the value **and** the channel: adopting a default moves
    `source` from `default` to `form`, which is a change the provenance line shows
    and an append-only history owes a row.
    """
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    stored = await pref_store.active_for(conn, user_id=FIXTURE_USER)
    assert stored["report_focus"].value == prefs.DEFAULTS["report_focus"]
    assert stored["report_focus"].source == "default"

    adopted = await pref_service.set_preference(
        conn, user_id=FIXTURE_USER, key="report_focus", value="risk"
    )

    assert adopted["outcome"] == "updated"
    written = adopted["preference"]
    assert written is not None
    assert written["value"] == "risk"
    assert written["attributable"] is True
    assert len(await _rows(conn, "report_focus")) == 2

    # And the second identical save is still nothing: it is the same value from the
    # same channel now, which is what this rule was always trying to say.
    again = await pref_service.set_preference(
        conn, user_id=FIXTURE_USER, key="report_focus", value="risk"
    )
    assert again["outcome"] == "unchanged"
    assert len(await _rows(conn, "report_focus")) == 2


async def test_a_form_write_may_be_attributed_to_the_user_at_once(
    conn: psycopg.AsyncConnection,
):
    """No confirmation step, and Block 07 section 3.1 says why: the form is its own
    evidence. That is the whole difference from the chat path, where a preference
    the model believes it heard is `proposed` until somebody says so."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    result = await pref_service.set_preference(
        conn, user_id=FIXTURE_USER, key="report_focus", value="performance"
    )

    written = result["preference"]
    assert written is not None
    assert written["tier"] == prefs.FORM_ACTIVE
    assert written["attributable"] is True
    assert written["source"] == "form"


async def test_both_refusals_are_tokens_and_neither_touches_the_table(
    conn: psycopg.AsyncConnection,
):
    """A 200 with a token, the shape the ack already uses. The page has to tell
    them apart, and it may not do that by reading English prose."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    bad_value = await pref_service.set_preference(
        conn, user_id=FIXTURE_USER, key="risk_tolerance", value="reckless"
    )
    bad_key = await pref_service.set_preference(
        conn, user_id=FIXTURE_USER, key="favourite_colour", value="blue"
    )

    assert bad_value["outcome"] == "invalid_value"
    assert bad_key["outcome"] == "unknown_key"
    assert (bad_value["preference"], bad_key["preference"]) == (None, None)
    assert [r["pref_value"] for r in await _rows(conn, "risk_tolerance")] == ["moderate"]
    assert await _rows(conn, "favourite_colour") == []


async def test_rendering_is_what_moves_a_default_out_of_the_forbidden_tier(
    conn: psycopg.AsyncConnection,
):
    """The producer `docs/blocks/06-frontend.md` calls `/settings` non-optional for.
    Two of Block 02's five tiers are unobservable until a surface shows somebody a
    value -- and the one it moves *to* is still not attributable, because silence is
    not assent."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    before = await pref_service.get_preferences(conn, user_id=FIXTURE_USER)
    marked = await pref_service.record_seen(
        conn, user_id=FIXTURE_USER, keys=prefs.PREF_KEYS
    )
    after = await pref_service.get_preferences(conn, user_id=FIXTURE_USER)

    assert {p["tier"] for p in before["preferences"]} == {prefs.DEFAULT_UNSEEN}
    assert marked == {"marked": len(prefs.PREF_KEYS)}
    assert {p["tier"] for p in after["preferences"]} == {prefs.DEFAULT_SEEN}
    assert not any(p["attributable"] for p in after["preferences"])


async def test_recording_seen_twice_does_not_move_the_first_timestamp(
    conn: psycopg.AsyncConnection,
):
    """Monotonic, which is what lets a page issue this on every paint without
    keeping state. `seen_at` is evidence about *when* somebody first had the chance
    to object, and a value that keeps advancing answers a different question."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await pref_service.record_seen(conn, user_id=FIXTURE_USER, keys=("goals",))
    first = (await _rows(conn, "goals"))[0]["seen_at"]
    again = await pref_service.record_seen(conn, user_id=FIXTURE_USER, keys=("goals",))

    assert again == {"marked": 0}
    assert (await _rows(conn, "goals"))[0]["seen_at"] == first


async def test_a_key_with_no_row_is_listed_rather_than_given_a_sixth_tier(
    conn: psycopg.AsyncConnection,
):
    """Missing is not zero, applied to a list. A key the startup step never reached
    is a fact about the system, not a preference whose value is a fallback -- so it
    is one banner rather than five cards each inventing a tier."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await conn.execute(
        "DELETE FROM user_preference WHERE user_id = %s AND pref_key = 'goals'",
        (FIXTURE_USER,),
    )
    read = await pref_service.get_preferences(conn, user_id=FIXTURE_USER)

    assert read["missing"] == ["goals"]
    assert [p["key"] for p in read["preferences"]] == [
        key for key in prefs.PREF_KEYS if key != "goals"
    ]


async def test_the_page_and_the_prompt_read_the_same_provenance(
    conn: psycopg.AsyncConnection,
):
    """The claim `/settings` exists to make. What the page says about whether the
    assistant may attribute a value to the user is what a turn opened at that moment
    would be told, because both go through `tier_of` over `active_for`."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await pref_service.set_preference(
        conn, user_id=FIXTURE_USER, key="goals", value="retire at 60"
    )

    read = await pref_service.get_preferences(conn, user_id=FIXTURE_USER)
    shown = next(p for p in read["preferences"] if p["key"] == "goals")
    _, frozen = await pref_service.open_thread(conn, user_id=FIXTURE_USER)
    rendered = frozen.render() or ""

    assert shown["attributable"] is True
    assert "goals: retire at 60" in rendered
    assert "set by the user in settings" in rendered
    # And the four it did not set are still refused, in the same prompt.
    assert "system fallback" in rendered


# -- the proposal path -------------------------------------------------------------
#
# Block 07 sections 3.2 to 3.4, and everything here needs Postgres for one of three
# reasons: the cap is a partial unique index, the quote check is a `strpos` against
# a real `message` row, and both expiry branches are a predicate over `now()`.

MARKER = (
    '[pref:exclusions+="defense" | strength=stated '
    '| quote="I do not want to touch defence stocks"]'
)


async def _thread(
    conn: psycopg.AsyncConnection, said: str = "I do not want to touch defence stocks"
) -> tuple[int, int]:
    """A conversation with one user message in it. Returns both ids."""
    conversation_id = await conversations.open_conversation(conn, user_id=FIXTURE_USER)
    message_id = await conversations.append_message(
        conn, conversation_id=conversation_id, seq=1, role="user", content=said
    )
    return conversation_id, message_id


async def _propose(
    conn: psycopg.AsyncConnection, answer: str = f"Noted. {MARKER}", said: str | None = None
) -> tuple[str | None, int]:
    """Run the whole path a chat turn runs. Returns the outcome and the thread id."""
    conversation_id, _ = await _thread(
        conn, said if said is not None else "I do not want to touch defence stocks"
    )
    outcome = await pref_service.propose_from_answer(
        conn, user_id=FIXTURE_USER, conversation_id=conversation_id, answer_text=answer
    )
    return outcome, conversation_id


async def _row(conn: psycopg.AsyncConnection, proposal_id: int) -> dict:
    cur = await conn.execute(
        "SELECT * FROM user_preference WHERE id = %s", (proposal_id,)
    )
    return await cur.fetchone()


async def test_a_marker_in_an_answer_becomes_a_proposal(conn: psycopg.AsyncConnection):
    """The whole mechanism in one test: the model annotated its own answer, and a row
    exists that the reader has to confirm. Zero extra model calls, which is section
    3.2's entire argument for reusing the annotation channel."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    outcome, conversation_id = await _propose(conn)

    assert outcome == "proposed"
    pending = await pref_store.pending_proposals(conn, user_id=FIXTURE_USER)
    assert len(pending) == 1
    assert pending[0].key == "exclusions"
    assert pending[0].value == ["defense"]
    assert pending[0].strength == "stated"
    assert pending[0].quote == "I do not want to touch defence stocks"
    # Never rendered, so the expiry clock has not started.
    assert pending[0].seen_at is None

    row = await _row(conn, pending[0].id)
    assert row["source"] == "chat"
    assert row["status"] == "proposed"
    # The evidence points at the user's own message in that thread, which is what
    # makes the quote checkable months later by somebody who was not there.
    cur = await conn.execute(
        "SELECT conversation_id, role FROM message WHERE id = %s",
        (row["evidence_message_id"],),
    )
    evidence = await cur.fetchone()
    assert evidence["conversation_id"] == conversation_id
    assert evidence["role"] == "user"


async def test_a_quote_the_user_never_wrote_writes_nothing(conn: psycopg.AsyncConnection):
    """The enforcing counterpart of the prompt rule, and the reason this is not just
    a parser. A well-formed marker whose quote is a paraphrase is a fabricated piece
    of evidence, and a card built on one would ask somebody to confirm words that
    were put in their mouth."""
    outcome, _ = await _propose(conn, said="I am not sure what I want yet")

    assert outcome is None
    assert await pref_store.pending_proposals(conn, user_id=FIXTURE_USER) == []


async def test_a_proposal_still_does_not_reach_a_prompt(conn: psycopg.AsyncConnection):
    """Written by a real path now rather than by a test's own INSERT, which is what
    Unit 30a could not do. The `WHERE` clause is unchanged and so is the claim."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await _propose(conn)

    active = await pref_store.active_for(conn, user_id=FIXTURE_USER)

    assert active["exclusions"].value == []
    assert prefs.tier_of(active["exclusions"]) == prefs.DEFAULT_UNSEEN


async def test_one_unresolved_proposal_per_key(conn: psycopg.AsyncConnection):
    """The partial unique index, and the incumbent wins. `DO NOTHING` rather than
    `DO UPDATE` because the first proposal may already have been rendered and seen,
    and replacing its value under a card somebody is looking at is the one outcome
    with no honest rendering."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    first, _ = await _propose(conn)
    second, _ = await _propose(conn)

    assert (first, second) == ("proposed", "locked")
    assert len(await pref_store.pending_proposals(conn, user_id=FIXTURE_USER)) == 1


async def test_proposing_a_value_already_attributed_writes_nothing(
    conn: psycopg.AsyncConnection,
):
    """`no_change`, and it is `unchanged` one channel over. Confirming a preference
    the user already set from the form would append a row recording a change of mind
    nobody had -- and would move the tier from `form_active` down to `chat_stated`,
    which is a *weaker* claim about the same value.

    It is also the loop-breaker. An accepted proposal writes no `rejected_at`, so the
    cooldown never arms for one; without this branch a model that keeps hearing the
    same sentence would propose it again on the next turn, for ever."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await pref_store.set_from_form(
        conn, user_id=FIXTURE_USER, key="exclusions", value=["defense"]
    )

    outcome, _ = await _propose(conn)

    assert outcome == "no_change"
    assert await pref_store.pending_proposals(conn, user_id=FIXTURE_USER) == []


async def test_re_proposing_what_chat_already_carried_writes_nothing(
    conn: psycopg.AsyncConnection,
):
    """The loop the cooldown cannot catch, on the channel that creates it.

    An accepted proposal leaves `source='chat'` and writes no `rejected_at`, so the
    thirty-day cooldown never arms for it. If the user says the same thing again next
    week -- which they will, because it is what they think -- the only thing standing
    between that and a card asking them to confirm what they already confirmed is this
    branch. The test above covers the `form` case; this one covers the case the
    proposal path produces itself."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    conversation_id, _ = await _thread(conn, "I would call myself a conservative investor")
    answer = (
        'Understood. [pref:risk_tolerance="conservative" | strength=stated '
        '| quote="I would call myself a conservative investor"]'
    )
    assert (
        await pref_service.propose_from_answer(
            conn, user_id=FIXTURE_USER, conversation_id=conversation_id, answer_text=answer
        )
        == "proposed"
    )
    pending = await pref_store.pending_proposals(conn, user_id=FIXTURE_USER)
    await pref_store.decide_proposal(
        conn, user_id=FIXTURE_USER, proposal_id=pending[0].id, accept=True
    )
    active = await pref_store.active_for(conn, user_id=FIXTURE_USER)
    assert prefs.tier_of(active["risk_tolerance"]) == prefs.CHAT_STATED

    said_again, _ = await _thread(conn, "I would call myself a conservative investor")
    outcome = await pref_service.propose_from_answer(
        conn, user_id=FIXTURE_USER, conversation_id=said_again, answer_text=answer
    )

    assert outcome == "no_change"
    assert await pref_store.pending_proposals(conn, user_id=FIXTURE_USER) == []


async def test_proposing_a_default_value_is_a_change(conn: psycopg.AsyncConnection):
    """Unit 30c's finding, applied to the other channel. A `default` row holding the
    same value is not the same claim: adopting it moves the preference from a system
    fallback the assistant may not cite to one it may. Comparing values alone would
    make this the one preference nobody could express -- twice over."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    conversation_id, _ = await _thread(conn, "keep the report focused on risk")
    answer = (
        'Understood. [pref:report_focus="risk" | strength=stated '
        '| quote="keep the report focused on risk"]'
    )

    outcome = await pref_service.propose_from_answer(
        conn, user_id=FIXTURE_USER, conversation_id=conversation_id, answer_text=answer
    )

    assert outcome == "proposed"
    assert prefs.DEFAULTS["report_focus"] == "risk"


async def test_a_declined_key_is_not_asked_again_for_thirty_days(
    conn: psycopg.AsyncConnection,
):
    """Section 3.2's cooldown. Somebody who said no should not meet the same card
    next week, and `rejected_at` is what carries that."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await _propose(conn)
    pending = await pref_store.pending_proposals(conn, user_id=FIXTURE_USER)
    await pref_store.decide_proposal(
        conn, user_id=FIXTURE_USER, proposal_id=pending[0].id, accept=False
    )

    outcome, _ = await _propose(conn)

    assert outcome == "cooldown"


async def test_one_proposal_per_conversation(conn: psycopg.AsyncConnection):
    """Section 3.2's second cap, and it proves the **statement** rather than today's
    behaviour: `api/v1/chat.py` opens a thread per request, so one conversation is
    one turn and the unique index already covers it. This test has to hand-build two
    messages in one conversation, which production never produces -- and it is worth
    having, because the day multi-turn lands the cap has to already be right."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    conversation_id, _ = await _thread(conn)
    await conversations.append_message(
        conn,
        conversation_id=conversation_id,
        seq=2,
        role="user",
        content="and I want to retire at 60",
    )

    first = await pref_service.propose_from_answer(
        conn,
        user_id=FIXTURE_USER,
        conversation_id=conversation_id,
        answer_text=f"Noted. {MARKER}",
    )
    second = await pref_service.propose_from_answer(
        conn,
        user_id=FIXTURE_USER,
        conversation_id=conversation_id,
        answer_text=(
            'Noted. [pref:goals="retire at 60" | strength=stated '
            '| quote="and I want to retire at 60"]'
        ),
    )

    assert (first, second) == ("proposed", "conversation_capped")


async def test_accepting_a_proposal_makes_it_attributable(conn: psycopg.AsyncConnection):
    """The point of the whole path. `source` stays `chat`, so the page says "you said
    this, and confirmed it" rather than crediting the button -- and the tier is one
    the assistant may cite, which the default it supersedes was not."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await _propose(conn)
    pending = await pref_store.pending_proposals(conn, user_id=FIXTURE_USER)

    answer = await pref_service.decide_proposal(
        conn, user_id=FIXTURE_USER, proposal_id=pending[0].id, accept=True
    )

    assert answer["outcome"] == "accepted"
    assert answer["preference"] is not None
    assert answer["preference"]["tier"] == prefs.CHAT_STATED
    assert answer["preference"]["attributable"] is True
    assert answer["preference"]["value"] == ["defense"]

    active = await pref_store.active_for(conn, user_id=FIXTURE_USER)
    assert active["exclusions"].source == "chat"
    assert active["exclusions"].evidence_quote == "I do not want to touch defence stocks"
    # The default it replaced is superseded and points at what replaced it, which is
    # the append-only history this table exists to keep.
    cur = await conn.execute(
        "SELECT status, superseded_by_id FROM user_preference "
        "WHERE user_id = %s AND pref_key = 'exclusions' AND source = 'default'",
        (FIXTURE_USER,),
    )
    superseded = await cur.fetchone()
    assert superseded["status"] == "superseded"
    assert superseded["superseded_by_id"] == pending[0].id


async def test_accepting_never_undoes_a_later_form_write(conn: psycopg.AsyncConnection):
    """`stale`, and the reason a card is addressed by an id. A report written three
    weeks ago carries the card it carried then; if the reader has since set the key
    from `/settings`, confirming it would silently roll that back. Not an error, so
    not a 409 -- a 200 with a token the page turns into a sentence."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await _propose(conn)
    pending = await pref_store.pending_proposals(conn, user_id=FIXTURE_USER)
    await pref_store.set_from_form(
        conn, user_id=FIXTURE_USER, key="exclusions", value=["tobacco"]
    )

    outcome, _ = await pref_store.decide_proposal(
        conn, user_id=FIXTURE_USER, proposal_id=pending[0].id, accept=True
    )

    assert outcome == "stale"
    active = await pref_store.active_for(conn, user_id=FIXTURE_USER)
    assert active["exclusions"].value == ["tobacco"]
    # And it is still unresolved: refusing is not deciding, so the card stays until
    # somebody answers it or the expiry job does.
    assert len(await pref_store.pending_proposals(conn, user_id=FIXTURE_USER)) == 1


async def test_a_decision_can_only_be_made_once(conn: psycopg.AsyncConnection):
    """Two clicks on the same card, or a report and `/settings` open in two tabs --
    section 3.3b says outright that a renderer must expect the row to have moved."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await _propose(conn)
    pending = await pref_store.pending_proposals(conn, user_id=FIXTURE_USER)

    first, _ = await pref_store.decide_proposal(
        conn, user_id=FIXTURE_USER, proposal_id=pending[0].id, accept=False
    )
    second, _ = await pref_store.decide_proposal(
        conn, user_id=FIXTURE_USER, proposal_id=pending[0].id, accept=True
    )

    assert (first, second) == ("declined", "already_decided")
    row = await _row(conn, pending[0].id)
    assert row["status"] == "rejected"
    assert row["rejected_at"] is not None


async def test_a_decision_is_scoped_to_its_own_user(conn: psycopg.AsyncConnection):
    """`not_found` rather than a refusal, because the id of somebody else's proposal
    is a row this user has no way to know exists."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await _propose(conn)
    pending = await pref_store.pending_proposals(conn, user_id=FIXTURE_USER)

    outcome, _ = await pref_store.decide_proposal(
        conn, user_id=FIXTURE_USER + 1, proposal_id=pending[0].id, accept=True
    )

    assert outcome == "not_found"


async def test_rendering_a_card_is_what_starts_its_clock(conn: psycopg.AsyncConnection):
    """Section 3.3c: for a proposal, being seen *is* being rendered. Monotonic, so a
    reload is `already_seen` rather than a second first-viewing -- and the thirty
    days still run from the first."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await _propose(conn)
    pending = await pref_store.pending_proposals(conn, user_id=FIXTURE_USER)

    first = await pref_service.record_proposal_seen(
        conn, user_id=FIXTURE_USER, proposal_id=pending[0].id
    )
    marked_at = (await _row(conn, pending[0].id))["seen_at"]
    second = await pref_service.record_proposal_seen(
        conn, user_id=FIXTURE_USER, proposal_id=pending[0].id
    )

    assert first["outcome"] == "marked"
    assert second["outcome"] == "already_seen"
    assert (await _row(conn, pending[0].id))["seen_at"] == marked_at


async def test_marking_a_resolved_proposal_says_so(conn: psycopg.AsyncConnection):
    """The case section 3.3b names: a report opened weeks later renders a card whose
    proposal has since been answered on `/settings`. `not_found` is the honest
    answer, and it is what tells the page to render nothing there."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await _propose(conn)
    pending = await pref_store.pending_proposals(conn, user_id=FIXTURE_USER)
    await pref_store.decide_proposal(
        conn, user_id=FIXTURE_USER, proposal_id=pending[0].id, accept=False
    )

    answer = await pref_service.record_proposal_seen(
        conn, user_id=FIXTURE_USER, proposal_id=pending[0].id
    )

    assert answer["outcome"] == "not_found"


async def test_a_card_seen_and_left_alone_expires(conn: psycopg.AsyncConnection):
    """Section 3.3's own branch. Thirty days after it was rendered, silence is an
    answer -- and expiring it is what releases the `pref_key` the unique index has
    been holding, so the question can be asked again rather than never."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await _propose(conn)
    pending = await pref_store.pending_proposals(conn, user_id=FIXTURE_USER)
    await conn.execute(
        "UPDATE user_preference SET seen_at = now() - interval '31 days' WHERE id = %s",
        (pending[0].id,),
    )

    moved = await pref_store.expire_proposals(conn)

    assert moved == 1
    row = await _row(conn, pending[0].id)
    assert row["status"] == "rejected"
    # Into the cooldown, not into nothing: the key is free, and the next proposal on
    # it is a month away rather than the next turn.
    assert row["rejected_at"] is not None


async def test_a_card_nobody_ever_rendered_expires_too(conn: psycopg.AsyncConnection):
    """The branch section 3.3 does not have, added by Unit 30d-1 and recorded in
    Block 07 section 4. A proposal with `seen_at IS NULL` has no clock at all, so
    conditioning expiry on `seen_at` alone leaves it holding its key for good --
    under the same index section 3.3 was written to release. Ninety days rather than
    thirty, because unseen is weaker evidence than ignored."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await _propose(conn)
    pending = await pref_store.pending_proposals(conn, user_id=FIXTURE_USER)
    await conn.execute(
        "UPDATE user_preference SET created_at = now() - interval '91 days' WHERE id = %s",
        (pending[0].id,),
    )

    assert await pref_store.expire_proposals(conn) == 1

    await _propose(conn)
    assert (await _row(conn, pending[0].id))["status"] == "rejected"


async def test_expiry_leaves_a_young_proposal_alone(conn: psycopg.AsyncConnection):
    """The daily job runs whether or not it has anything to do, so the ordinary
    outcome has to be nothing at all."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await _propose(conn)
    pending = await pref_store.pending_proposals(conn, user_id=FIXTURE_USER)
    await pref_service.record_proposal_seen(
        conn, user_id=FIXTURE_USER, proposal_id=pending[0].id
    )

    await pref_store.expire_proposals(conn)

    assert len(await pref_store.pending_proposals(conn, user_id=FIXTURE_USER)) == 1


async def test_the_read_carries_a_proposal_beside_the_value_it_would_replace(
    conn: psycopg.AsyncConnection,
):
    """What a card is rendered from. Both values travel, because "add defence to your
    exclusions" reads the same whether the list is empty or already holds four
    entries, and the reader is being asked to approve the difference."""
    await pref_store.ensure_defaults(conn, user_id=FIXTURE_USER)
    await pref_store.set_from_form(
        conn, user_id=FIXTURE_USER, key="exclusions", value=["tobacco"]
    )
    await _propose(conn)

    answer = await pref_service.get_preferences(conn, user_id=FIXTURE_USER)

    assert len(answer["proposals"]) == 1
    assert answer["proposals"][0]["current_value"] == ["tobacco"]
    assert answer["proposals"][0]["value"] == ["tobacco", "defense"]
    # And the preference in force is untouched and still says where it came from.
    in_force = next(p for p in answer["preferences"] if p["key"] == "exclusions")
    assert in_force["value"] == ["tobacco"]
    assert in_force["tier"] == prefs.FORM_ACTIVE
