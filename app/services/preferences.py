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

from datetime import UTC, datetime
from typing import TypedDict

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


# -- the surface ------------------------------------------------------------------
#
# Block 07 section 3's `/settings`, and `docs/blocks-frontend/page-settings.md`.
# Three operations: read the five, change one, record that they were shown.


class PreferenceOut(TypedDict):
    """One preference, as `/settings` and nothing else reads it.

    `value` is typed as the three shapes `domain.preferences.normalise` can produce
    rather than as a free-form object. `pref_value` is `jsonb` and could hold
    anything; typing it here is what stops `openapi.json` describing it as `{}` and
    the frontend receiving `unknown`.

    `kind`, `choices` and both bounds travel with the value rather than being
    mirrored in the frontend, because each is one decision and a second copy is a
    second place to change it. The bounds are what a `maxLength` attribute is set
    from: hard-coding 500 in a textarea means raising `MAX_GOALS_LENGTH` silently
    truncates at the old figure with nothing said. What the frontend does mirror is
    the *label* for each vocabulary member, which it has to -- a message key is not
    something an API sends.

    Both bounds are `None` where they do not apply rather than 0 or a large number,
    because "this key has no length limit" and "this key admits nothing" are
    different claims and only one of them is true.
    """

    key: str
    value: str | list[str] | None
    kind: str
    choices: list[str]
    max_length: int | None
    max_items: int | None
    tier: str
    attributable: bool
    source: str
    seen_at: str | None
    evidence_quote: str | None


class PreferencesOut(TypedDict):
    """The five, and the ones that are not there.

    `missing` is separate from `preferences` and is not a per-card state, which is
    this project's missing-is-not-zero rule applied to a list. A key with no stored
    row is not a key whose value is a fallback: it is a user the startup step never
    reached, which is a fact about the system rather than about the preference. It
    reads as one banner rather than as five cards each inventing a sixth tier.
    """

    as_of: str
    preferences: list[PreferenceOut]
    missing: list[str]


class PreferenceWriteOut(TypedDict):
    """A 200 with a token, the shape `AckOut` already uses.

    `preference` is the new state when there is one and `None` on both refusals, so
    a page that writes and re-renders does not have to guess which half to trust.
    """

    outcome: str
    key: str
    preference: PreferenceOut | None


class SeenOut(TypedDict):
    marked: int


def _out(entry: prefs.PreferenceEntry) -> PreferenceOut:
    return {
        "key": entry.key,
        "value": entry.value,
        "kind": prefs.VALUE_KINDS[entry.key],
        "choices": list(prefs.VALUE_CHOICES.get(entry.key, ())),
        "max_length": prefs.MAX_VALUE_LENGTH.get(entry.key),
        "max_items": prefs.MAX_VALUE_ITEMS.get(entry.key),
        "tier": prefs.tier_of(entry),
        "attributable": prefs.is_attributable(entry),
        "source": entry.source,
        "seen_at": entry.seen_at.isoformat() if entry.seen_at else None,
        "evidence_quote": entry.evidence_quote,
    }


async def get_preferences(conn: AsyncConnection, *, user_id: int) -> PreferencesOut:
    """The five preferences in force, in `PREF_KEYS` order.

    Ordered by the closed tuple rather than by the table, so the page's cards do not
    reorder themselves when somebody changes one -- a row rewritten by
    `set_from_form` is a new row with a new id, and any ordering derived from the
    data would move it.

    A key the table does not know is dropped rather than returned. It can only come
    from a `pref_key` that this build has removed from `PREF_KEYS` while its rows
    are still active, and there is no rendering for a preference whose meaning the
    code no longer holds.
    """
    active = await pref_store.active_for(conn, user_id=user_id)
    return {
        "as_of": datetime.now(UTC).isoformat(),
        "preferences": [_out(active[key]) for key in prefs.PREF_KEYS if key in active],
        "missing": [key for key in prefs.PREF_KEYS if key not in active],
    }


async def set_preference(
    conn: AsyncConnection, *, user_id: int, key: str, value: object
) -> PreferenceWriteOut:
    """Write one preference from the settings form.

    Both refusals are answered here rather than raised, because the page has to tell
    them apart and a `problem+json` body carrying the difference in English prose is
    forbidden twice over -- `check_openapi_drift` guards what a handler declares, and
    the frontend may not read prose to decide anything.

    The re-read at the end is not decoration. `set_from_form` returns an outcome and
    an id, and what the page renders is a *tier*, which is computed from the stored
    row -- so reading it back is the same argument `open_thread` makes about the
    snapshot: the answer describes what is in the table, not what we meant to put
    there.
    """
    if key not in prefs.PREF_KEYS:
        return {"outcome": "unknown_key", "key": key, "preference": None}
    try:
        cleaned = prefs.normalise(key, value)
    except prefs.InvalidPreferenceValue:
        # The message is deliberately dropped rather than forwarded. It names a
        # bound in English; the page renders the token in the reader's language.
        return {"outcome": "invalid_value", "key": key, "preference": None}

    outcome, _ = await pref_store.set_from_form(conn, user_id=user_id, key=key, value=cleaned)
    active = await pref_store.active_for(conn, user_id=user_id)
    stored = active.get(key)
    return {
        "outcome": outcome,
        "key": key,
        "preference": _out(stored) if stored is not None else None,
    }


async def record_seen(
    conn: AsyncConnection, *, user_id: int, keys: tuple[str, ...]
) -> SeenOut:
    """Record that these preferences were rendered to the user.

    The producer of `DEFAULT_SEEN`, and the reason `docs/blocks/06-frontend.md` calls
    `/settings` non-optional: two of Block 02's five tiers have no producer without a
    surface that shows a value to somebody.

    Unknown keys are filtered rather than refused. The caller is a page reporting what
    it rendered, and a page that rendered something this build does not know about has
    a display problem, not a write to refuse -- the `ANY(%s)` would match nothing in
    any case, so refusing would only turn a no-op into an error.
    """
    known = tuple(key for key in keys if key in prefs.PREF_KEYS)
    return {"marked": await pref_store.mark_seen(conn, user_id=user_id, keys=known)}
