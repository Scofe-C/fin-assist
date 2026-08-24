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

## The four writers, and what each may say

`ensure_defaults` seeds, `set_from_form` writes what a person typed, `propose`
records what a model believes it heard, and `decide_proposal` resolves one. Only
the last two touch `status = 'proposed'`, and neither of them can put a proposal
in front of a prompt: `active_for` cannot return one.

## Append-only, like `txn`

Block 02 lists this table among the append-only ones. A preference that changes is
a new row plus `superseded_by_id` on the old one, never an `UPDATE` of `pref_value`
-- which is what lets somebody ask how their risk tolerance moved over six months.
The one column this gate does update is `seen_at`, and that is not a correction: it
records that a rendering happened, and it is monotonic.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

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


# -- the proposal path ------------------------------------------------------------
#
# Block 07 section 3.2 and 3.3. Everything below writes or resolves a row with
# `status = 'proposed'`, which is the one status `active_for` cannot return.

# Section 3.2's frequency caps and section 3.3's expiry, as three numbers rather
# than as intervals inside the statements: the tests set them, and a literal in a
# statement is a policy nothing can vary.
PROPOSAL_COOLDOWN_DAYS: Final = 30
PROPOSAL_SEEN_EXPIRY_DAYS: Final = 30
# Not in section 3.3, and added by Unit 30d-1 with the reason recorded in Block 07
# section 4: expiry conditioned only on `seen_at` leaves a proposal nobody ever
# rendered holding its `pref_key` for good, under the same partial unique index
# section 3.3 was written to release. That is the failure it names, reached
# through the other door.
PROPOSAL_UNSEEN_EXPIRY_DAYS: Final = 90


@dataclass(frozen=True, slots=True)
class ProposalRow:
    """One `status = 'proposed'` row, as a caller outside this module sees it.

    Not a `PreferenceEntry`. That dataclass deliberately has no `id`, because an
    active preference is addressed by its key -- and a proposal is addressed by its
    id, because a report read three weeks later may render one that has since been
    resolved and replaced on the same key. Two identities, two shapes.
    """

    id: int
    key: str
    value: Any
    strength: str
    quote: str | None
    created_at: datetime
    seen_at: datetime | None


_PROPOSAL_COLUMNS = """
    id, pref_key, pref_value, inference_strength, evidence_quote, created_at, seen_at
"""


def _proposal(row: Mapping[str, Any]) -> ProposalRow:
    return ProposalRow(
        id=row["id"],
        key=row["pref_key"],
        value=row["pref_value"],
        strength=row["inference_strength"],
        quote=row["evidence_quote"],
        created_at=row["created_at"],
        seen_at=row["seen_at"],
    )


async def propose(
    conn: AsyncConnection,
    *,
    user_id: int,
    conversation_id: int,
    key: str,
    value: Any,
    strength: str,
    quote: str,
    evidence_message_id: int,
) -> tuple[str, int | None]:
    """Record what a model believes it heard. Returns an outcome and the new id.

    One of `domain.preferences.PROPOSAL_OUTCOMES`, and only `proposed` writes.
    The value must already have been through `normalise` and `pref_annotation.merge`
    against the value stored now -- for the reason `set_from_form` gives, doubled:
    the comparison below decides whether there is anything to confirm at all.

    ## Four refusals, in this order, and each is a different sentence

    **`no_change`.** The merged value is what is already active *and* that row is
    already attributable. Confirming it would append a row recording a change of
    mind that did not happen -- Unit 30b's argument for `unchanged`, one channel
    over. The attributability half is Unit 30c's: a `default` row holding the same
    value is not the same claim, because adopting it moves the tier from a system
    fallback to something the assistant may cite, which is exactly the preference
    30b found nobody could express.

    A second thing follows from it and is easy to miss: an accepted proposal writes
    no `rejected_at`, so the cooldown never arms for one. This branch is what stops
    a model that keeps hearing the same sentence from proposing it every turn.

    **`cooldown`.** Section 3.2: thirty days per `pref_key` after a rejection. A
    reader who said no should not be asked again next week.

    **`conversation_capped`.** Section 3.2: at most one proposal per conversation.
    Inert in this build -- `api/v1/chat.py` opens a thread per request, so one
    conversation is one turn and the unique index below already covers it -- and
    written because it is correct the day multi-turn lands rather than because it
    does anything today.

    **`locked`.** The partial unique index `WHERE status = 'proposed'` permits one
    unresolved proposal per key. The conflict is on the predicate, as
    `ensure_defaults` conflicts on the other one, and `DO NOTHING` means the
    incumbent stands: the first thing heard is kept rather than the last, because
    the first is the one that may already have been rendered and seen.
    """
    cur = await conn.execute(
        "SELECT pref_value, source FROM user_preference "
        "WHERE user_id = %s AND pref_key = %s AND status = 'active'",
        (user_id, key),
    )
    current = await cur.fetchone()
    if current is not None and current["pref_value"] == value and current["source"] != "default":
        return "no_change", None

    cur = await conn.execute(
        """
        SELECT 1 FROM user_preference
        WHERE user_id = %s AND pref_key = %s
          AND rejected_at > now() - make_interval(days => %s)
        LIMIT 1
        """,
        (user_id, key, PROPOSAL_COOLDOWN_DAYS),
    )
    if await cur.fetchone():
        return "cooldown", None

    cur = await conn.execute(
        """
        SELECT 1 FROM user_preference p
        JOIN message m ON m.id = p.evidence_message_id
        WHERE p.user_id = %s AND p.source = 'chat' AND m.conversation_id = %s
        LIMIT 1
        """,
        (user_id, conversation_id),
    )
    if await cur.fetchone():
        return "conversation_capped", None

    cur = await conn.execute(
        """
        INSERT INTO user_preference
            (user_id, pref_key, pref_value, source, inference_strength, status,
             evidence_message_id, evidence_quote)
        VALUES (%s, %s, %s, 'chat', %s, 'proposed', %s, %s)
        ON CONFLICT (user_id, pref_key) WHERE status = 'proposed' DO NOTHING
        RETURNING id
        """,
        (user_id, key, Jsonb(value), strength, evidence_message_id, quote),
    )
    row = await cur.fetchone()
    if row is None:
        return "locked", None
    return "proposed", int(row["id"])


async def pending_proposals(conn: AsyncConnection, *, user_id: int) -> list[ProposalRow]:
    """Every unresolved proposal, oldest first.

    A list rather than a dict keyed by `pref_key`, unlike `active_for`: the unique
    index permits one per key, but what a card is addressed by is its id, and a
    mapping would invite a renderer to key on something it must not post back.
    """
    cur = await conn.execute(
        f"SELECT {_PROPOSAL_COLUMNS} FROM user_preference "  # noqa: S608  fixed column list
        "WHERE user_id = %s AND status = 'proposed' ORDER BY created_at, id",
        (user_id,),
    )
    return [_proposal(row) for row in await cur.fetchall()]


async def proposal(
    conn: AsyncConnection, *, user_id: int, proposal_id: int
) -> ProposalRow | None:
    """One unresolved proposal, or `None`. Scoped by user in the statement."""
    cur = await conn.execute(
        f"SELECT {_PROPOSAL_COLUMNS} FROM user_preference "  # noqa: S608  fixed column list
        "WHERE id = %s AND user_id = %s AND status = 'proposed'",
        (proposal_id, user_id),
    )
    row = await cur.fetchone()
    return _proposal(row) if row is not None else None


async def mark_proposal_seen(conn: AsyncConnection, *, user_id: int, proposal_id: int) -> str:
    """Record that a proposal card was rendered. One of `SEEN_OUTCOMES`.

    Section 3.3c: for a proposal, "seen" is the card being rendered, and this is
    what starts the thirty-day clock that eventually releases the key.

    Monotonic like `mark_seen`, and for the same reason -- `seen_at` is evidence
    about when somebody first had the chance to answer. The second statement runs
    only when the first moved nothing, and it is there so the caller can tell a
    card rendered twice from a card that no longer exists. Those are one row count
    and two different sentences.
    """
    cur = await conn.execute(
        """
        UPDATE user_preference SET seen_at = now()
        WHERE id = %s AND user_id = %s AND status = 'proposed' AND seen_at IS NULL
        RETURNING id
        """,
        (proposal_id, user_id),
    )
    if await cur.fetchone():
        return "marked"
    cur = await conn.execute(
        "SELECT 1 FROM user_preference "
        "WHERE id = %s AND user_id = %s AND status = 'proposed' LIMIT 1",
        (proposal_id, user_id),
    )
    return "already_seen" if await cur.fetchone() else "not_found"


async def decide_proposal(
    conn: AsyncConnection, *, user_id: int, proposal_id: int, accept: bool
) -> tuple[str, int | None]:
    """Confirm or decline one proposal. Returns an outcome and the resolved row's id.

    One of `domain.preferences.DECISION_OUTCOMES`.

    ## Accepting keeps `source = 'chat'`

    The row is promoted, not rewritten: `status` becomes `active` and the channel
    stays what it was, so the tier stays `chat_stated` or `chat_inferred` and the
    page can say "you said this, and confirmed it". Rewriting it to `form` would
    make the confirmation itself the evidence and lose the quote's standing -- and
    `evidence_required` would still be satisfied, so nothing would complain.

    ## `stale` is the reason a card carries an id

    Accepting supersedes whatever is active on that key, and a proposal may be
    weeks old by the time a report carrying it is opened. If the active row was
    written **after** the proposal, confirming it would silently undo a later
    decision made from the settings form, so it is refused instead.

    "After" is read off the **id**, not off `created_at`, and that is not a
    micro-optimisation. `now()` in Postgres is the transaction's start time, so
    two rows written in one transaction carry the same `created_at` and the
    comparison cannot tell them apart -- which is a contract test's ordinary
    shape and was a real failure before this line said `id`. `bigserial` orders
    the two writes whatever clock they share.

    The order is `set_from_form`'s, for the same index: the incumbent leaves
    `status = 'active'` before the proposal enters it, and `superseded_by_id` is
    pointed afterwards because it needs an id that already exists.
    """
    cur = await conn.execute(
        "SELECT id, pref_key, status FROM user_preference "
        "WHERE id = %s AND user_id = %s FOR UPDATE",
        (proposal_id, user_id),
    )
    row = await cur.fetchone()
    if row is None:
        return "not_found", None
    if row["status"] != "proposed":
        return "already_decided", None

    if not accept:
        await conn.execute(
            "UPDATE user_preference SET status = 'rejected', rejected_at = now() WHERE id = %s",
            (proposal_id,),
        )
        return "declined", proposal_id

    cur = await conn.execute(
        "SELECT id FROM user_preference "
        "WHERE user_id = %s AND pref_key = %s AND status = 'active' FOR UPDATE",
        (user_id, row["pref_key"]),
    )
    current = await cur.fetchone()
    if current is not None and current["id"] > proposal_id:
        return "stale", None

    if current is not None:
        await conn.execute(
            "UPDATE user_preference SET status = 'superseded' WHERE id = %s",
            (current["id"],),
        )
    await conn.execute(
        """
        UPDATE user_preference
        SET status = 'active', activated_at = now(), seen_at = coalesce(seen_at, now())
        WHERE id = %s
        """,
        (proposal_id,),
    )
    if current is not None:
        await conn.execute(
            "UPDATE user_preference SET superseded_by_id = %s WHERE id = %s",
            (proposal_id, current["id"]),
        )
    return "accepted", proposal_id


async def expire_proposals(
    conn: AsyncConnection,
    *,
    seen_days: int = PROPOSAL_SEEN_EXPIRY_DAYS,
    unseen_days: int = PROPOSAL_UNSEEN_EXPIRY_DAYS,
) -> int:
    """Turn stale proposals into rejections. Returns how many moved.

    Two branches, and they answer two different silences.

    Section 3.3's: a proposal that was **seen** and left unjudged for thirty days
    is a reader who looked and did not care. Rejecting it releases the key and
    starts the cooldown, so the question can be asked again in a month rather than
    never -- the unique index means an unresolved proposal holds its `pref_key`
    against every future one.

    And the one this build adds: a proposal **nobody ever rendered** holds the same
    key on the same index with no clock running at all, because `seen_at` stays
    NULL. Ninety days rather than thirty, because unseen is not the same evidence
    as ignored, and the backstop exists to keep the index from filling up rather
    than to interpret anything.

    Setting `rejected_at` arms the cooldown either way, which is the point: the
    next proposal on that key is a month away, not the next turn.
    """
    cur = await conn.execute(
        """
        UPDATE user_preference SET status = 'rejected', rejected_at = now()
        WHERE status = 'proposed'
          AND ((seen_at IS NOT NULL AND seen_at < now() - make_interval(days => %s))
               OR (seen_at IS NULL AND created_at < now() - make_interval(days => %s)))
        """,
        (seen_days, unseen_days),
    )
    return cur.rowcount
