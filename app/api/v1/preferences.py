"""The five preferences, and the two ways a person changes what they say.

**Two addressing schemes on one table, and neither is a style choice.** An active
preference is addressed by its `pref_key`, because `user_preference` is append-only:
writing `risk_tolerance` inserts a new row and supersedes the old one, so the id of the
row a page rendered is precisely what the write invalidates. A **proposal** is addressed
by a surrogate id, because its natural key does not identify it -- the same card sits at
the end of a report, a report may be read weeks later, and by then the key may carry a
different proposal.

`PUT` rather than `POST` because it is idempotent by construction, enforced rather than
claimed: submitting the stored value answers `unchanged` and writes nothing.

**Refusals are a 200 with a token** from `domain.preferences.WRITE_OUTCOMES`, because a
branch answered with `problem+json` is absent from `openapi.json` and reaches a client
as `unknown`. The bound on a submitted string is the one exception and it is FastAPI's:
a megabyte of `goals` is refused at the framework's 422, because a body that large is
not a preference somebody typed.

**`DEMO_USER`**, as everywhere else on this API.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import require_internal_token
from app.domain.preferences import MAX_GOALS_LENGTH, PREF_KEYS
from app.services.preferences import (
    PreferencesOut,
    PreferenceWriteOut,
    ProposalDecisionOut,
    ProposalSeenOut,
    SeenOut,
    decide_proposal,
    get_preferences,
    record_proposal_seen,
    record_seen,
    set_preference,
)
from app.store.db import get_pool

router = APIRouter(
    prefix="/v1", tags=["preferences"], dependencies=[Depends(require_internal_token)]
)

# Seeded by migration 012, and the only user these endpoints may answer for.
DEMO_USER = 1

_PREF_KEY = Path(
    description="The preference key. One of the closed set this build knows.",
    min_length=1,
    max_length=64,
)

# A proposal is the **second** resource this API addresses by a surrogate id, after
# the report archive, and it is the same argument: the natural key does not identify
# the row a caller is holding. A report's is three path segments; a proposal's would
# name a key that a later proposal may have taken over.
_PROPOSAL_ID = Path(description="The proposal's id, as the card was rendered with.", ge=1)


class PreferenceBody(BaseModel):
    """One submitted value.

    `extra="forbid"`: a body is a contract between a deployed frontend and a deployed
    API, and a silently ignored field is a setting somebody believes they saved.

    The list bound is generous and only keeps a hostile body from reaching the
    normaliser. The real limits are `domain.preferences`', and they answer
    `invalid_value` rather than a 422 because they are a rule about preferences rather
    than about wire shape.
    """

    model_config = ConfigDict(extra="forbid")

    value: str | list[str] | None = Field(
        default=None,
        max_length=MAX_GOALS_LENGTH * 4,
        description=(
            "The new value: a choice, a whole percent written as digits, a list of "
            "exclusions, or free text."
        ),
    )


class DecisionBody(BaseModel):
    """A card's answer: confirm, or decline.

    A boolean rather than a token, because there are exactly two writing buttons and
    a vocabulary of two is a boolean with extra steps. The third control on section
    3.3's card -- later -- posts nothing, so it has no spelling here to get wrong.
    """

    model_config = ConfigDict(extra="forbid")

    accept: bool = Field(description="True to record the preference, false to decline it.")


class SeenBody(BaseModel):
    """Which preferences a page rendered.

    The keys rather than "all of them", because the server does not know what a page
    chose to show. A card that was not rendered is a preference the reader never had
    the chance to object to, and `seen_at` is evidence about exactly that.
    """

    model_config = ConfigDict(extra="forbid")

    keys: list[str] = Field(default_factory=list, max_length=len(PREF_KEYS) * 4)


@router.get("/preferences", summary="Every preference in force, and which are missing")
async def preferences() -> PreferencesOut:
    """The read `/settings` renders from, and the same read a prompt is built from.

    Deliberately the same view of the data. What this page shows about a preference
    -- in particular whether the assistant may attribute it to the user -- is exactly
    what a turn opened at that moment would be told, because both go through
    `domain.preferences.tier_of` over `store.preferences.active_for`. A page with its
    own idea of provenance would be a page that can be wrong about the one thing it
    exists to display.
    """
    pool = get_pool()
    async with pool.connection() as conn:
        return await get_preferences(conn, user_id=DEMO_USER)


@router.put("/preferences/{key}", summary="Set one preference from the settings form")
async def put_preference(
    key: Annotated[str, _PREF_KEY], body: PreferenceBody
) -> PreferenceWriteOut:
    """Write it, or say why not.

    `source='form'` and `status='active'` directly, which is Block 07 section 3.1's
    rule and its reason: the form is its own evidence. That is the whole difference
    from the chat path, where a preference the model believes it heard is `proposed`
    until somebody confirms it -- because "the model judged that the user said this"
    can itself be wrong.
    """
    pool = get_pool()
    async with pool.connection() as conn:
        return await set_preference(conn, user_id=DEMO_USER, key=key, value=body.value)


@router.post("/preferences/seen", summary="Record that these preferences were shown")
async def seen(body: SeenBody) -> SeenOut:
    """The producer of `seen_at`, and therefore of two of the five preference tiers.

    Without a surface that shows somebody a value, `default_seen` has no producer and
    the difference between a default nobody has met and a default somebody left alone is
    unobservable.

    Monotonic in the store, so a reload, a double render or a retry costs nothing, which
    is what lets a page issue it on every paint without keeping state.

    A **key** rather than an id: the partial unique index makes (user, key) address
    exactly one active row, which a proposal cannot borrow.
    """
    pool = get_pool()
    async with pool.connection() as conn:
        return await record_seen(conn, user_id=DEMO_USER, keys=tuple(body.keys))


@router.post("/preferences/{proposal_id}/seen", summary="Record that a proposal card was shown")
async def proposal_seen(proposal_id: Annotated[int, _PROPOSAL_ID]) -> ProposalSeenOut:
    """The producer of a proposal's `seen_at`, and of the clock that expires it.

    An **id**, where the settings write takes a key: a key-addressed write would mark
    whichever proposal is on that key now, which for a card rendered weeks ago is not
    the one it names.

    Three outcomes rather than a count. `already_seen` is the ordinary second render and
    not a failure, since `seen_at` is monotonic and the clock still runs from the first;
    `not_found` is a card whose proposal has been resolved since it was rendered, which
    a renderer must expect.
    """
    pool = get_pool()
    async with pool.connection() as conn:
        return await record_proposal_seen(conn, user_id=DEMO_USER, proposal_id=proposal_id)


@router.post("/preferences/{proposal_id}/decision", summary="Confirm or decline a proposal")
async def proposal_decision(
    proposal_id: Annotated[int, _PROPOSAL_ID], body: DecisionBody
) -> ProposalDecisionOut:
    """Turn something a model heard into a stored preference, or decline it.

    Two buttons for three controls. "Later" posts nothing at all: the card reshows on
    the next render and `expire_stale_proposals` eventually releases the key, so a
    deferral needs neither a status nor a route -- giving it one would either invent a
    fifth status or quietly convert a deferral into a decline.

    Every refusal is a 200 with a token from `DECISION_OUTCOMES`, and `stale` is the
    interesting one: the key has been answered from the form since this card was
    written, so confirming it would undo a later decision. That is not an error, and a
    409 would read as one.
    """
    pool = get_pool()
    async with pool.connection() as conn:
        return await decide_proposal(
            conn, user_id=DEMO_USER, proposal_id=proposal_id, accept=body.accept
        )
