"""enrich_alert_narrative -- the one LLM call on the alert path, and the one that
is allowed to fail.

Block 07 section 1.6 and Block 01 section 7. A notification is written complete:
`payload.rendered` is sendable the moment the alert transition commits, and the
outbox row's `next_attempt_at` is twenty seconds out purely to give this job a
window. If the paragraph is not attached by then, the plain template goes out.
**A risk notification is never lost because language generation was slow.**

Three things make this driver unlike the other two, and each is a decision rather
than an omission.

**It is the first turn nobody asked for.** Chat runs because somebody pressed
send; this runs because a threshold was crossed. So it is held to the same audit
standard rather than a lower one: it opens a real `agent_run`, prices its own
budget, records its `llm_trace`, and its outcome is recoverable afterwards. A
bare `LLMClient.complete()` call would have been half the code and the only model
call in the system with no row behind it.

**It has no tools, and the registry is what enforces that.** `Registry(())`
emits no definitions, so the provider is sent no `tools` array and cannot ask for
one. The budget's `max_tool_calls=1` is the belt: see `budget.PRESETS` for why 1
is how zero is written.

**It never retries.** Failures here are recorded, not raised. The runner's
backoff exists to get transient work done eventually, and "eventually" is past
the window -- a second attempt would spend its fifteen seconds writing into a row
that has already been sent. So every outcome ends in a `narrative_status` and the
job is marked done, with the real story on `agent_run`.

What does raise: a database fault. That is not the omissible half, and swallowing
it would report a paragraph as attached when the transaction had aborted.
"""

from __future__ import annotations

from datetime import UTC, datetime

from psycopg import AsyncConnection
from pydantic import BaseModel

from app.agent.budget import preset_for
from app.agent.context import EnvironmentContext, ThreadContext
from app.agent.core import TurnContext, TurnResult, run_turn
from app.agent.llm.base import LLMClient
from app.agent.llm.factory import build_client
from app.agent.prompts import ALERT_ENRICH_PROMPT_VERSION, ALERT_ENRICH_SYSTEM_PROMPT
from app.agent.tools.registry import Registry
from app.domain.numeric_verify import VerificationResult, verify_within
from app.logging_setup import get_logger
from app.services.agent_runs import PostgresTurnStore
from app.services.jobs.registry import JobMeta, register
from app.settings import MissingSecretError, get_settings
from app.store import agent_runs as run_store
from app.store import outbox, users

log = get_logger(__name__)

KIND = "enrich_alert_narrative"
TRIGGER = "alert_enrich"

# There is no toolset, and "6" would be a lie about a turn that offered none.
# `agent_run.toolset_version` is NOT NULL, so the absence has to be spelled.
NO_TOOLSET = "none"

# The only user whose notifications may reach a model, and the reason it is a
# constant here rather than "whoever's alert fired".
#
# ARCHITECTURE.md section 6: no real portfolio goes to a model tier that may
# train on it. Holdings never enter a prompt directly, but tool *results* do --
# "a quote list plus an alert state is a portfolio described" -- and every
# provider configured today is a development surface. The invariant names its own
# enforcement: the drivers run as migration 012's seeded user, and
# `scripts/try_agent_turn.py` **hard-codes that user rather than accepting one**.
#
# This handler is the first driver that could not read a user id off a request,
# because nobody made a request: it reads it off the alert that fired. That
# replaces a structural guarantee with a parameter, and today it happens to be
# safe only because there is one real user -- which is exactly the shape of thing
# that stops being safe without anything changing in this file.
#
# So the parameter is checked. A notification body is a portfolio described just
# as much as a tool result is: the e2e fixture's own firing sends a symbol, a
# price and a drawdown. Relaxing this belongs with the first provider that
# commits in writing not to train on its inputs, and this is the one line to
# change when that happens.
ENRICHMENT_USER = 1


class EnrichPayload(BaseModel):
    """Which mail to enrich, and whose it is.

    `user_id` travels in the payload rather than being rediscovered from
    `outbox.alert_event_id -> alert_rule -> app_user`. Two joins to recover
    something the enqueuer had in hand is a query that can disagree with the
    caller, and `agent_run.user_id` is NOT NULL, so getting it wrong is not a
    recoverable state.
    """

    model_config = {"extra": "forbid"}

    outbox_id: int
    user_id: int


@register(KIND, EnrichPayload)
async def handle(conn: AsyncConnection, payload: EnrichPayload, meta: JobMeta) -> None:
    await enrich(conn, payload, meta)


async def enrich(
    conn: AsyncConnection,
    payload: EnrichPayload,
    meta: JobMeta,
    *,
    client: LLMClient | None = None,
) -> None:
    """The body, with the model client injectable.

    The seam `services/outbox.send_pending` established for its `sender`, and for
    the same reason: the interesting behaviour is what happens around the call,
    and a test that cannot substitute the call can only exercise the paths where
    it never happens. A recorded client here drives the `ready` path -- which is
    the one that writes into a mail somebody receives.
    """
    mail = await outbox.for_enrichment(conn, payload.outbox_id)
    if mail is None:
        log.warning(
            "narrative job has no mail",
            extra={"job_id": meta.id, "outbox_id": payload.outbox_id},
        )
        return
    if mail.state != "pending":
        # Lost the race before even starting -- the sender got there first. Not an
        # error, and logged so that a feature which has quietly stopped working
        # looks different from one that is working.
        log.info(
            "narrative not attempted: the mail has already left",
            extra={"job_id": meta.id, "outbox_id": mail.id, "state": mail.state},
        )
        return

    rendered = mail.payload.get("rendered")
    if not isinstance(rendered, str) or not rendered.strip():
        # `build_message` would refuse this row as permanent anyway. Recording
        # `failed` here keeps the two halves of the payload consistent.
        log.warning(
            "narrative has nothing to ground against",
            extra={"job_id": meta.id, "outbox_id": mail.id},
        )
        await outbox.attach_narrative(conn, mail.id, narrative=None, status="failed")
        return

    if payload.user_id != ENRICHMENT_USER:
        # `skipped`, like a missing credential: no model was asked. The reason is
        # different and lives in the log, for the reason `_status_of` gives about
        # collapsing outcomes -- the payload tells the mail what to do, and the
        # diagnosis belongs where somebody investigating looks.
        log.warning(
            "narrative skipped: this user's notifications may not reach a model",
            extra={
                "job_id": meta.id,
                "outbox_id": mail.id,
                "user_id": payload.user_id,
                "permitted_user": ENRICHMENT_USER,
            },
        )
        await outbox.attach_narrative(conn, mail.id, narrative=None, status="skipped")
        return

    if client is None:
        try:
            client = build_client(get_settings(), trigger=TRIGGER)
        except MissingSecretError as exc:
            # `skipped`, not `failed`: no model was asked. The distinction sends a
            # reader to the environment rather than to the run.
            log.info(
                "narrative skipped: no model is configured",
                extra={"job_id": meta.id, "outbox_id": mail.id, "reason": str(exc)},
            )
            await outbox.attach_narrative(conn, mail.id, narrative=None, status="skipped")
            return

    user = await users.fetch(conn, user_id=payload.user_id)
    if user is None:
        raise ValueError(f"no such user: {payload.user_id}")

    store = PostgresTurnStore(
        conn,
        user_id=payload.user_id,
        trigger=TRIGGER,
        trace_id=meta.traceparent,
        prompt_version=ALERT_ENRICH_PROMPT_VERSION,
        toolset_version=NO_TOOLSET,
        model=client.model,
        model_params=getattr(client, "model_params", None),
    )

    async def check(_ctx: TurnContext, text: str, _transcript: object) -> VerificationResult:
        """The loop's hook, closed over the body the paragraph must live inside.

        `verify_within` and not `verify_answer`: there is no transcript to ground
        against, and the guarantee wanted here is stricter than the one a
        transcript can give. See `domain/numeric_verify.verify_within`.
        """
        return verify_within(text, rendered)

    ctx = TurnContext(
        thread=ThreadContext(
            system_prompt=ALERT_ENRICH_SYSTEM_PROMPT,
            prompt_version=ALERT_ENRICH_PROMPT_VERSION,
            toolset_version=NO_TOOLSET,
            tool_definitions=(),
            environment=EnvironmentContext(
                now=datetime.now(UTC),
                base_currency=user["base_currency"],
                timezone=user["timezone"],
                # No market clock on purpose. The notification body already
                # carries the instant the reading was taken, and the default here
                # says "we did not look" rather than inventing a session.
            ),
            # The notification body is both the prompt input and the whitelist
            # `check` grounds against. One string, so the two cannot drift: a
            # figure the paragraph is allowed to quote is by construction a figure
            # the reader is looking at.
            user_message=rendered,
        ),
        llm=client,
        tools=Registry(()),
        store=store,
        budget_spec=preset_for(TRIGGER),
        trigger=TRIGGER,
        verify=check,
    )

    result = await run_turn(ctx)
    trace = getattr(client, "trace", None)
    if trace and result.run_id is not None:
        await run_store.set_llm_trace(conn, run_id=result.run_id, trace=trace)

    status, narrative = _status_of(result)
    applied = await outbox.attach_narrative(conn, mail.id, narrative=narrative, status=status)
    if not applied:
        # The tripwire. The paragraph is correct and useless: the mail went out
        # while the model was still writing. Silent otherwise, and the number to
        # change when it happens often is `outbox.NARRATIVE_WINDOW`.
        log.info(
            "narrative arrived after the mail was sent",
            extra={
                "job_id": meta.id,
                "outbox_id": mail.id,
                "run_id": result.run_id,
                "narrative_status": status,
            },
        )
        return

    log.info(
        "narrative attached",
        extra={
            "job_id": meta.id,
            "outbox_id": mail.id,
            "run_id": result.run_id,
            "narrative_status": status,
            "outcome": result.outcome,
            "reason": result.reason,
        },
    )


def _status_of(result: TurnResult) -> tuple[str, str | None]:
    """Map a turn outcome onto a `narrative_status` and the text to store.

    One `ready` condition and everything else `failed`, deliberately flat. A
    withheld paragraph, a deadline reached mid-request and a refusal are three
    different things on `agent_run` and the same thing to the mail: there is
    nothing to append. Spreading them across payload statuses would put the
    diagnosis in the row a reader never opens.
    """
    if result.completed and result.text.strip():
        return "ready", result.text.strip()
    return "failed", None
