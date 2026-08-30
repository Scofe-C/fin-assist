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
from typing import Any, TypedDict

from psycopg import AsyncConnection

from app.agent.context import Preferences
from app.domain import pref_annotation, threads
from app.domain import preferences as prefs
from app.domain.numeric_verify import split_annotations
from app.logging_setup import get_logger
from app.store import conversations
from app.store import preferences as pref_store
from app.store import users as user_store

log = get_logger(__name__)


async def open_thread(
    conn: AsyncConnection,
    *,
    user_id: int,
    toolset_version: str | None = None,
    skillset_version: str | None = None,
) -> tuple[int, Preferences]:
    """Open a conversation and return it with the preferences it is frozen under.

    Two returns rather than one because the caller needs both and neither implies
    the other: the id is what messages are appended to, and the snapshot is what
    the prompt is built from. A caller that had only the id would have to read the
    column again, and one that had only the snapshot could not write a message.

    The two versions are frozen on the row for `resume_thread` to check, not for
    this turn to read -- `build_context` never looks at them. A caller that omits
    them opens a thread that can take exactly one turn, because `threads.resumable`
    refuses a NULL rather than matching it.
    """
    active = await pref_store.active_for(conn, user_id=user_id)
    conversation_id = await conversations.open_conversation(
        conn,
        user_id=user_id,
        preference_snapshot=prefs.to_snapshot(active),
        toolset_version=toolset_version,
        skillset_version=skillset_version,
    )
    # Through `preferences_of`, not from `active`. Two things follow from going the
    # long way round: the freeze stops being a property of this function's stack
    # frame, and the function multi-turn will call is the function turn one already
    # goes through -- so there is one read path rather than a written one and a used
    # one that can disagree.
    return conversation_id, await preferences_of(conn, conversation_id=conversation_id)


async def resume_thread(
    conn: AsyncConnection,
    *,
    user_id: int,
    conversation_id: int,
    toolset_version: str,
    skillset_version: str,
) -> tuple[conversations.ThreadRow, Preferences] | str:
    """Continue an existing thread, or the token that refuses it.

    The sibling of `open_thread` and deliberately a separate function rather than an
    optional id on that one. They answer different questions and have disjoint
    failure modes: opening cannot be refused, and resuming has three ways to be. One
    function with a nullable parameter would put both sets of outcomes behind one
    signature and make the caller ask which half it was in.

    ## Returns a token, not a raise

    `str` is a member of `threads.RESUME_REFUSALS`. The same shape
    `services/accounts` and `services/ledger` use, and for the same reason -- a
    refusal is an answer about thread rules rather than an exception -- with one
    difference in how the caller spends it: `POST /v1/chat` answers with a stream, so
    the route turns the token into an HTTP status *before the first byte* rather than
    into a 200 with a body.

    ## The preferences come from `preferences_of`, unchanged

    That function was written for this call and has been waiting for it.
    `docs/technical/dependencies.md` says multi-turn "adds a caller and no path", and this is the
    caller: turn seven is answered under what turn one froze because it goes through
    the same read turn one did, not because anything here remembered to.
    """
    thread = await conversations.thread_for(
        conn, conversation_id=conversation_id, user_id=user_id
    )
    if thread is None:
        return threads.UNKNOWN_THREAD
    refusal = threads.resumable(
        turn_count=thread.turn_count,
        stored_toolset=thread.toolset_version,
        stored_skillset=thread.skillset_version,
        current_toolset=toolset_version,
        current_skillset=skillset_version,
    )
    if refusal is not None:
        return refusal
    return thread, await preferences_of(conn, conversation_id=conversation_id)


async def preferences_of(conn: AsyncConnection, *, conversation_id: int) -> Preferences:
    """The preferences an existing thread is answered under.

    The only read of a frozen snapshot there is, and `open_thread` goes through it
    on turn one rather than keeping the values it just wrote. So multi-turn added a
    caller and no path -- `resume_thread`, which landed in Unit 45 and calls this
    unchanged: turn seven is answered under what turn one froze because it calls the
    same function turn one did, not because somebody remembered to.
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
    """One preference, as `/settings` reads it.

    `value` is typed as the three shapes `domain.preferences.normalise` can produce
    rather than as a free-form object. `pref_value` is `jsonb` and could hold anything;
    typing it here is what stops the schema describing it as `{}`.

    `kind`, `choices` and all four bounds travel with the value rather than being mirrored
    by a client, because each is one decision and a second copy is a second place to
    change it. The bounds are what a `maxLength` or a `min` attribute is set from: a
    hard-coded 500 in a textarea means raising the real limit truncates at the old figure
    with nothing said. A client does have to mirror the *label* for each vocabulary
    member, because a message key is not something an API sends.

    Every bound is null where it does not apply rather than 0 or a large number, because
    "no length limit" and "admits nothing" are different claims and only one is true --
    and on `min_value` the two would be a percentage a form accepts and a percentage
    nobody can hold through.

    `value` admits `int` since Unit 57, and that is the one shape here that is **not** a
    string on the wire. It is not money -- the rule about serializing through
    `format(d.normalize(), 'f')` is about `Decimal`, and this is a whole percent that
    `jsonb` holds as an integer. Sending "20" instead would be a second representation of
    one value, which is what `unchanged` compares against.
    """

    key: str
    value: str | int | list[str] | None
    kind: str
    choices: list[str]
    max_length: int | None
    max_items: int | None
    min_value: int | None
    max_value: int | None
    tier: str
    attributable: bool
    source: str
    seen_at: str | None
    evidence_quote: str | None


class PreferencesOut(TypedDict):
    """The five, and the ones that are not there.

    `missing` is a separate list rather than a per-card state: a key with no stored row
    is not a key whose value is a fallback, it is a user the startup step never reached --
    a fact about the system rather than about the preference. One banner, rather than
    five cards each inventing a sixth tier.

    `proposals` is a third list for the same reason. A proposed preference is not a
    version of the one in force: the active row stands until somebody answers, and a
    merged shape would need a rendering for a preference the assistant has never been
    allowed to see.
    """

    as_of: str
    preferences: list[PreferenceOut]
    missing: list[str]
    proposals: list[ProposalOut]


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
        "min_value": prefs.MIN_VALUE.get(entry.key),
        "max_value": prefs.MAX_VALUE.get(entry.key),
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
        "proposals": await _proposals_out(conn, user_id=user_id),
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


# -- the proposal path --------------------------------------------------------------
#
# Block 07 sections 3.2 to 3.4. A model annotates its own answer, this layer reads
# the annotation, checks the quote against the conversation, and writes a row the
# reader has to confirm before it means anything.


class ProposalOut(TypedDict):
    """One unresolved proposal, as a card renders it.

    `current_value` travels beside `value`, because a card showing only what is proposed
    cannot say what would change: "add defence to your exclusions" reads the same whether
    the list is empty or already holds four entries, and the reader is approving the
    difference.

    `id` is here and absent from `PreferenceOut`: an active preference is addressed by
    its key, a proposal by its id, because a report read three weeks later may carry a
    card whose key has since been answered by a different row.

    **No `tier`.** A proposal has no rendering among the five, because it is not in force
    and the assistant has never seen it -- `domain.preferences.tier_of` raises on one.

    `kind` and `choices` travel for the reason `PreferenceOut`'s bounds do. Without them
    a card printed the stored token `short_term` at a reader, because a
    closed-vocabulary value has a label and the card had no way to know it was looking at
    one.
    """

    id: int
    key: str
    value: str | int | list[str] | None
    current_value: str | int | list[str] | None
    kind: str
    choices: list[str]
    strength: str
    quote: str | None
    created_at: str
    seen_at: str | None


class ProposalSeenOut(TypedDict):
    """`marked`, `already_seen` or `not_found`, from `SEEN_OUTCOMES`."""

    outcome: str
    id: int


class ProposalDecisionOut(TypedDict):
    """The answer to a card's button.

    `preference` is the resulting active row on an accept and `None` on every
    refusal, the shape `PreferenceWriteOut` already uses -- so a page that decides
    and re-renders does not have to work out which half to trust.

    `key` is which preference the card was about, and it is here for the page rather
    than for the caller: every answer removes its own card, so the sentence saying what
    happened has to be rendered against something else, and the only honest something
    else is the preference it changed. It is `None` exactly when there was no row --
    `not_found` -- which is the one outcome that names nothing because nothing was
    there.
    """

    outcome: str
    id: int
    key: str | None
    preference: PreferenceOut | None


def _proposal_out(row: pref_store.ProposalRow, current: Any) -> ProposalOut:
    return {
        "id": row.id,
        "key": row.key,
        "value": row.value,
        "current_value": current,
        "kind": prefs.VALUE_KINDS[row.key],
        "choices": list(prefs.VALUE_CHOICES.get(row.key, ())),
        "strength": row.strength,
        "quote": row.quote,
        "created_at": row.created_at.isoformat(),
        "seen_at": row.seen_at.isoformat() if row.seen_at else None,
    }


async def _proposals_out(conn: AsyncConnection, *, user_id: int) -> list[ProposalOut]:
    rows = await pref_store.pending_proposals(conn, user_id=user_id)
    if not rows:
        return []
    active = await pref_store.active_for(conn, user_id=user_id)
    return [
        _proposal_out(row, active[row.key].value if row.key in active else None) for row in rows
    ]


async def propose_from_answer(
    conn: AsyncConnection, *, user_id: int, conversation_id: int, answer_text: str
) -> str | None:
    """Read a `[pref:...]` marker out of an answer and record it. Returns the outcome.

    `None` when the answer carried no marker at all, which is the ordinary case and
    is deliberately not an outcome token: nothing happened, and a vocabulary that
    said so would invite a caller to treat silence as a refusal.

    ## Everything here is best effort, and the caller must keep it that way

    This runs after a turn has been answered. A refusal costs the reader nothing --
    no failed turn, no repair round trip, not a word in the prose -- because what
    was lost is a thing we did not learn, and the system was already in that state.
    It is the failure policy `enrich_alert_narrative` set, applied one layer down.

    ## The quote is checked before anything is written

    Section 3.2's mechanism is that the model quotes what it heard, and a quote is
    only evidence if the user wrote it. `user_message_quoting` is that check and it
    is also where `evidence_message_id` comes from, which the `evidence_required`
    CHECK makes mandatory for a chat-sourced row -- so the grounding is not an extra
    step bolted beside the insert, it is the thing that makes the insert possible.

    ## Two reads of the active row, and the second one is the authority

    This function reads it to compute the merged value, and `store.propose` reads
    it again inside the statement sequence that inserts. They cannot usefully be
    collapsed: the merge needs the value before the write is attempted, and the
    comparison that answers `no_change` has to run where the insert runs. If they
    ever disagree, the store's is the one that decides -- this one is arithmetic,
    that one is a decision about a row.

    ## One marker per answer

    The first readable one is taken and the rest are logged. Section 3.2 caps a
    conversation at one proposal in any case, so the alternative is not "two
    preferences learned" but "which of the two", and the first is the one the model
    committed to before it had written the rest of the paragraph.
    """
    _, annotations = split_annotations(answer_text)
    markers = [a.payload for a in annotations if a.kind == "pref"]
    if not markers:
        return None
    if len(markers) > 1:
        log.info(
            "extra preference markers dropped",
            extra={"conversation_id": conversation_id, "markers": len(markers)},
        )

    parsed = pref_annotation.parse(markers[0])
    if isinstance(parsed, pref_annotation.PrefRefusal):
        log.info(
            "preference marker refused",
            extra={"conversation_id": conversation_id, "reason": parsed.reason},
        )
        return None

    message_id = await conversations.user_message_quoting(
        conn, conversation_id=conversation_id, quote=parsed.quote
    )
    if message_id is None:
        # The one refusal worth its own log line at this level: the marker was
        # well formed and the evidence was not real, which is a model failure
        # rather than a grammar slip.
        log.warning(
            "preference quote is not in any user message",
            extra={"conversation_id": conversation_id, "key": parsed.key},
        )
        return None

    active = await pref_store.active_for(conn, user_id=user_id)
    current = active[parsed.key].value if parsed.key in active else None
    try:
        merged = pref_annotation.merge(parsed, current=current)
    except prefs.InvalidPreferenceValue:
        # Reachable even though `parse` merged once already: that merge was against
        # nothing, and this one is against what is stored -- a twenty-first
        # exclusion is invalid only in the presence of the twenty already there.
        log.info(
            "preference marker refused",
            extra={"conversation_id": conversation_id, "reason": "invalid_value"},
        )
        return None

    outcome, proposal_id = await pref_store.propose(
        conn,
        user_id=user_id,
        conversation_id=conversation_id,
        key=parsed.key,
        value=merged,
        strength=parsed.strength,
        quote=parsed.quote,
        evidence_message_id=message_id,
    )
    log.info(
        "preference proposal",
        extra={
            "conversation_id": conversation_id,
            "key": parsed.key,
            "outcome": outcome,
            "proposal_id": proposal_id,
        },
    )
    return outcome


async def record_proposal_seen(
    conn: AsyncConnection, *, user_id: int, proposal_id: int
) -> ProposalSeenOut:
    """Record that a proposal card was rendered.

    Section 3.3c: for a proposal, being seen *is* being rendered, and it starts the
    clock that eventually releases the key. Addressed by id rather than by key,
    which is the distinction `POST /v1/preferences/seen` states in its own
    docstring: a card carried by a report read weeks later may name a proposal that
    has since been resolved, and a key-addressed write would then mark whatever
    took its place.
    """
    outcome = await pref_store.mark_proposal_seen(conn, user_id=user_id, proposal_id=proposal_id)
    return {"outcome": outcome, "id": proposal_id}


async def decide_proposal(
    conn: AsyncConnection, *, user_id: int, proposal_id: int, accept: bool
) -> ProposalDecisionOut:
    """Confirm or decline one proposal.

    Two buttons, not three. Section 3.3's card offers a third -- later -- and it
    writes nothing on purpose: the card reshows on the next render and the expiry
    job is the release valve. A "later" that wrote a row would be a fourth status
    with no place in the closed set, and one that hid the card would silently
    convert a deferral into a decline.

    The re-read is `set_preference`'s argument: what a page renders is a *tier*,
    computed from the stored row, so the answer describes the table rather than
    what this function meant to put in it. Which key to read it back on comes from
    the proposal itself, read **before** the decision -- afterwards it is no longer
    a proposal and the store's proposal read cannot find it.
    """
    row = await pref_store.proposal(conn, user_id=user_id, proposal_id=proposal_id)
    outcome, _ = await pref_store.decide_proposal(
        conn, user_id=user_id, proposal_id=proposal_id, accept=accept
    )
    stored: prefs.PreferenceEntry | None = None
    if outcome == "accepted" and row is not None:
        active = await pref_store.active_for(conn, user_id=user_id)
        stored = active.get(row.key)
    return {
        "outcome": outcome,
        "id": proposal_id,
        "key": row.key if row is not None else None,
        "preference": _out(stored) if stored is not None else None,
    }
