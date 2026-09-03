"""The one thing about a user that is not a preference: where notifications go.

## Why this is its own module and not a sixth preference

`user_preference` is append-only, its keys are a closed five, and every row carries a
tier saying how much evidence there is that the user meant it -- because a preference can
be *inferred*, and a prompt has to know the difference between "they said this" and "we
guessed". None of that applies to an address. There is nothing to infer, no tier to
attribute, and it never reaches a prompt at all: `agent/context` builds from
`preferences_of`, and this is not in it.

Putting an address in that table would give it a provenance vocabulary it has no use for
and put personal data one `active_for` away from the prompt builder. It is a column on
`app_user`, and this is the service over that column.

## The address is captured when a mail is **enqueued**, not when it is sent

`store/alerts` joins `u.email AS user_email` on the rule fan-out and `services/alerts`
writes it into the outbox payload's `to`; `agent_report` reads it through `users.fetch`
for the same reason. So a change here does not follow a mail already queued -- that
message keeps the address it was addressed to.

That is deliberate and consistent with the channel: `outbox.attach_narrative` is a
compare-and-set precisely because a mail is not editable after it is sent, and a queued
row is a message already written. Rewriting its recipient would mean a notification about
Tuesday's alert arriving at an address chosen on Wednesday, with nothing recording that
it had been redirected. `tests/unit/test_user_wire.py` asserts the payload builder reads
the address it was given rather than looking one up.

## Three outcomes, and they are their own vocabulary

`CONTACT_OUTCOMES` shares no member with `WRITE_OUTCOMES`, `CREATE_OUTCOMES` or
`DEACTIVATE_OUTCOMES` beyond the two words that mean the same thing everywhere. The
three-way split the preference work landed on is the rule: one `outcome` string, several
closed sets, each with an owner. Merging them lets a page render a sentence only a
different action can produce.
"""

from __future__ import annotations

from typing import TypedDict

from psycopg import AsyncConnection

from app.domain import contact as contact_domain
from app.store import users as users_store

UPDATED = "updated"
UNCHANGED = "unchanged"

CONTACT_OUTCOMES = (UPDATED, UNCHANGED, *contact_domain.EMAIL_REFUSALS)


class ContactOut(TypedDict):
    """Where this user's notifications go.

    One field, and it stays a document rather than becoming a bare string: a response
    that is a JSON scalar cannot gain a second field without every client changing, and
    the next thing anybody asks of this endpoint is whether the address is verified.
    """

    email: str


class ContactWriteOut(TypedDict):
    """A 200 with a token, the shape `AccountWriteOut` and `PreferenceWriteOut` use.

    `contact` is the stored row on the two branches that have one and `None` on a
    refusal, so a page never has to decide what to display from a value it was not given.
    On `unchanged` it is present and is the address already stored -- nothing was written,
    but the answer still describes what is in the table.
    """

    outcome: str
    contact: ContactOut | None


async def get_contact(conn: AsyncConnection, *, user_id: int) -> ContactOut | None:
    """This user's address, or None if there is no such user."""
    row = await users_store.fetch(conn, user_id=user_id)
    return None if row is None else {"email": row["email"]}


async def set_email(conn: AsyncConnection, *, user_id: int, email: str) -> ContactWriteOut:
    """Store one address, or say why not.

    A read then a write, `services/accounts.deactivate`'s shape: the read is what tells
    `unchanged` apart from `updated`, and both statements run in the caller's transaction
    so the intermediate state is not observable.

    `unchanged` writes **nothing**, which is what makes this endpoint idempotent by
    construction rather than by claim -- `PUT /v1/preferences/{key}` is the precedent and
    `store/preferences.set_from_form` makes the same call. Re-submitting the form after a
    reload must not look like a change.

    The refusal is checked before the read, because it does not depend on what is stored:
    the same reason `alert_engine.capability` is decided before any read. An address that
    is a typo is a typo whether or not the user exists.

    The value returned is read back out of the answer we just wrote rather than echoed
    from the argument, so what a caller renders is what is in the table -- the rule
    `set_preference` states as "the answer describes what is in the table, not what we
    meant to put there".
    """
    cleaned = contact_domain.normalise_email(email)
    refusal = contact_domain.check_email(cleaned)
    if refusal is not None:
        return {"outcome": refusal, "contact": None}

    current = await get_contact(conn, user_id=user_id)
    if current is None:
        # No such user. There is no token for it because every route here is pinned to
        # the seeded user, so this is a broken deployment rather than a bad request --
        # `api/v1/chat` raises on the same condition and for the same reason.
        raise RuntimeError(f"app_user {user_id} is missing; is the seed applied?")
    if current["email"] == cleaned:
        return {"outcome": UNCHANGED, "contact": current}

    await users_store.set_email(conn, user_id=user_id, email=cleaned)
    stored = await get_contact(conn, user_id=user_id)
    return {"outcome": UPDATED, "contact": stored}
