"""Where this user's notifications go, and the one form that changes it.

Its own router rather than a sixth card on `/v1/preferences`, because an address is not
a preference: it has no tier, it is never inferred, and it does not reach a prompt. The
argument is in `services/user`.

`PUT` rather than `POST`, and idempotent by construction rather than by claim --
submitting the stored address answers `unchanged` and writes nothing, which is
`PUT /v1/preferences/{key}`'s rule.

**A refusal is a 200 with a token** from `services.user.CONTACT_OUTCOMES`, the shape
every write on this API uses: a branch answered with `problem+json` is absent from
`openapi.json` and reaches a client as `unknown`. The one exception is FastAPI's own 422
for a body past the length bound, because a body that large is not an address somebody
typed.

**`DEMO_USER`**, as everywhere else on this API. This route in particular must never take
a user id: it both reads and writes personal data, and the moment the boundary is a
parameter it is a parameter for every caller.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import require_internal_token
from app.domain.contact import EMAIL_MAX
from app.services.user import ContactOut, ContactWriteOut, get_contact, set_email
from app.store.db import get_pool

router = APIRouter(prefix="/v1", tags=["user"], dependencies=[Depends(require_internal_token)])

# Seeded by migration 012, and the only user these endpoints may answer for.
DEMO_USER = 1


class EmailBody(BaseModel):
    """One submitted address.

    `extra="forbid"`: a body is a contract between a deployed frontend and a deployed
    API, and a silently ignored field is a setting somebody believes they saved.

    The length bound is the wire's, not the rule's. `domain.contact.check_email` owns
    what a valid address is and answers `invalid_email` rather than a 422, because that
    is a rule about addresses rather than about wire shape -- the same split
    `PreferenceBody` draws against `domain.preferences`.
    """

    model_config = ConfigDict(extra="forbid")

    email: str = Field(
        max_length=EMAIL_MAX * 4,
        description="The address alert and report notifications are sent to.",
    )


@router.get("/user/contact", summary="Where this user's notifications are sent")
async def contact() -> ContactOut:
    """The address `/settings` renders, and the one the outbox addresses mail to.

    Deliberately the same read the mail path resolves, so the page cannot show an
    address that notifications are not going to.
    """
    pool = get_pool()
    async with pool.connection() as conn:
        found = await get_contact(conn, user_id=DEMO_USER)
    if found is None:
        raise HTTPException(status_code=503, detail="user row is missing; is the seed applied?")
    return found


@router.put("/user/contact", summary="Set the address notifications are sent to")
async def put_contact(body: EmailBody) -> ContactWriteOut:
    """Store it, or say why not.

    A mail already queued keeps the address it was addressed to: the outbox payload
    carries `to`, captured when the row was written. That is the channel's existing rule
    -- a mail is not editable after it is sent -- rather than an oversight, and
    `services/user` records it.
    """
    pool = get_pool()
    async with pool.connection() as conn:
        return await set_email(conn, user_id=DEMO_USER, email=body.email)
