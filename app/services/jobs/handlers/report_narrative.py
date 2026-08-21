"""report_narrative -- the prose half of a report, and the third failure policy.

Block 07 section 2. `agent_report` freezes a period's figures and stops at
`status='facts_ready'`; this job writes the summary a reader gets on top of them
and moves the row to `published`.

## Why it is a second kind

The same split `evaluate_alerts` / `enrich_alert_narrative` already makes, and the
arguments are the same three. A model call needs its own budget, its own retry
ladder and its own `dead` semantics, none of which a job that also computes
figures could carry. `agent_report` is scheduled once a day per *user* and takes
`EmptyPayload`; a narrative is per *report*, and a payload cannot be both. And the
handover point already exists in the schema -- `facts_ready` is a status Block 02
section 9 defines as the report's core value rather than a degradation, which is
what makes stopping there an acceptable outcome instead of a broken one.

## The third failure policy

Chat retries once and then withholds the prose, keeping the numbers. The alert
paragraph is dropped and the mail goes without it. This one **stops at
`facts_ready`**: the report keeps every figure, no `report_narrative` row is
written, and the failure is a log line an operator reads (Block 04 section 8).

`report_narrative.narrative` is `text NOT NULL`, so that outcome is enforced by
the schema rather than by remembering to skip the insert -- there is no way to
record "a narrative, but empty".

## It does not retry, and it never did

Unit 29b's version of this paragraph claimed the opposite -- that unlike
`alert_enrich`, a transient provider fault here was worth the runner's backoff.
That was never true of the code. `run_turn` is **total** by design (`core`'s own
docstring: it does not raise for a model fault, a tool fault or a budget overrun),
so every outcome arrives as a `TurnResult`, this function returns cleanly, and the
runner marks the job done. There is no second attempt.

The claim was harmless while nothing waited on it. It stopped being harmless in
Unit 29d, where the mail's delay had to be sized: a window sized for a backoff
ladder the code does not walk would hold every report mail back for a retry that
cannot happen. `REPORT_NARRATIVE_WINDOW` is sized for one attempt.

## The mail it merges into

It still writes no `outbox` row, and that is the decision Unit 29b deferred and
29d settled the other way round from "the narrative job enqueues": `agent_report`
writes the mail **complete** in the same transaction as the freeze, and this job
merges a paragraph into it if it arrives in time. A job that goes `dead` therefore
costs a paragraph and never a mail, which is what section 2.6 requires.

`payload.outbox_id` is how it finds that row, and `None` is a real value meaning
no mail is waiting -- `scripts/backfill_reports.py` produces exactly that, which is
how twelve backfilled reports generate prose and zero emails.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from psycopg import AsyncConnection
from pydantic import BaseModel

from app.agent.budget import preset_for
from app.agent.context import EnvironmentContext, Preferences, ThreadContext
from app.agent.core import TurnContext, TurnResult, run_turn
from app.agent.llm.base import LLMClient
from app.agent.llm.factory import MODEL_SAFE_USER, build_client, may_reach_model
from app.agent.prompts import REPORT_PROMPT_VERSION, REPORT_SYSTEM_PROMPT
from app.agent.tools.registry import Registry
from app.domain import preferences as prefs
from app.domain.numeric_verify import VerificationResult, verify_within
from app.logging_setup import get_logger
from app.services.agent_runs import PostgresTurnStore
from app.services.jobs.registry import JobMeta, register
from app.services.report import CHANNEL_NAME, SOURCE_NAME, render_facts
from app.settings import MissingSecretError, get_settings
from app.store import agent_runs as run_store
from app.store import outbox as outbox_store
from app.store import report as report_store
from app.store import users

log = get_logger(__name__)

KIND = "report_narrative"
TRIGGER = "report"

# No tools are offered, so "6" would be a lie about the turn that ran.
# `agent_run.toolset_version` is NOT NULL, so the absence has to be spelled --
# `enrich_alert_narrative` established this and the reason is unchanged.
NO_TOOLSET = "none"

# Where a corrected answer's values are to be found, replacing `core`'s default.
# That default says "the tool results above", which names a part of a conversation
# this pipeline never has: `Registry(())` emits no definitions, so no tool was ever
# offered, let alone called. This is the one message whose entire job is to say
# where the right values are, and it was pointing at nothing.
REPAIR_INSTRUCTION = (
    "Correct it using only figures present in the table you were given, "
    "written exactly as they appear there."
)


class NarrativePayload(BaseModel):
    """Which report to write about, and whose it is.

    `user_id` travels in the payload rather than being read back off
    `report.user_id`, following `EnrichPayload`: `agent_run.user_id` is NOT NULL
    and a query that can disagree with the enqueuer is not something to discover
    at insert time. The report id is re-read regardless, because its `status` can
    have moved since the job was queued.
    """

    model_config = {"extra": "forbid"}

    report_id: int
    user_id: int
    # Which mail is waiting for this paragraph, if one is. `None` means no mail
    # exists for this report -- the backfill script's case -- and it is a default
    # rather than a required field so that a `report_narrative` job queued before
    # Unit 29d still validates instead of dying `dead` with a Pydantic error.
    outbox_id: int | None = None


@register(KIND, NarrativePayload)
async def handle(conn: AsyncConnection, payload: NarrativePayload, meta: JobMeta) -> None:
    await write_narrative(conn, payload, meta)


async def write_narrative(
    conn: AsyncConnection,
    payload: NarrativePayload,
    meta: JobMeta,
    *,
    client: LLMClient | None = None,
) -> None:
    """The body, with the model client injectable.

    The seam `enrich_alert_narrative` and `outbox.send_pending` both use, for the
    reason both give: the interesting behaviour is what happens around the call,
    and a test that cannot substitute the call can only reach the paths where it
    never happens. Here that means the published path -- the one that moves a row
    to a status nothing else can produce.
    """
    report = await report_store.fetch(
        conn, user_id=payload.user_id, report_id=payload.report_id
    )
    if report is None:
        # Not raised. A report can be absent because a period was refused and no
        # row was written, and re-running the job will never find one.
        log.warning(
            "narrative job has no report",
            extra={"job_id": meta.id, "report_id": payload.report_id},
        )
        return
    if report.status != "facts_ready":
        # `published` is the ordinary case on a re-run; `pending` and `failed` are
        # both reasons not to write prose over figures that are not final. Logged
        # rather than silent, so a feature that has quietly stopped working looks
        # different from one that is working.
        log.info(
            "narrative not attempted: the report is not waiting for one",
            extra={
                "job_id": meta.id,
                "report_id": report.id,
                "status": report.status,
            },
        )
        return

    if not may_reach_model(payload.user_id):
        # Before the client is built, following `ENRICHMENT_USER`'s placement --
        # and the argument is stronger here than it was there. A report's figures
        # table *is* the portfolio: value, external flows, every holding's weight
        # and return, what opened and what closed. See `llm/factory.MODEL_SAFE_USER`.
        log.warning(
            "narrative skipped: this user's report may not reach a model",
            extra={
                "job_id": meta.id,
                "report_id": report.id,
                "user_id": payload.user_id,
                "permitted_user": MODEL_SAFE_USER,
            },
        )
        await _attach(conn, payload, meta, narrative=None, status="skipped")
        return

    if client is None:
        try:
            client = build_client(get_settings(), trigger=TRIGGER)
        except MissingSecretError as exc:
            # Not an error: the report is complete and readable without prose. The
            # distinction sends a reader to the environment rather than to the run.
            log.info(
                "narrative skipped: no model is configured",
                extra={"job_id": meta.id, "report_id": report.id, "reason": str(exc)},
            )
            await _attach(conn, payload, meta, narrative=None, status="skipped")
            return

    user = await users.fetch(conn, user_id=payload.user_id)
    if user is None:
        raise ValueError(f"no such user: {payload.user_id}")

    # The one string this turn rests on: the model's input, the whitelist its
    # output is checked against, and -- from the delivery gate on -- the mail body.
    # `render_facts` is the single producer, so the three cannot drift apart.
    table = render_facts(report.facts)

    # Block 07 section 3.5's prompt half, read out of the **frozen** document rather
    # than out of the table it was frozen beside.
    #
    # A live read would have been one line shorter and wrong twice. The freeze and
    # this job are minutes apart, so a preference edited in between would make the
    # figures and the prose disagree about what the report was written for. And
    # `delivered_narrative_id` is the control in every A/B comparison: regenerating
    # a summary is supposed to change the prompt and nothing else, which is only
    # true if the preferences it saw are part of the frozen input.
    #
    # A document written before facts 1.2.0 has no such key, so no entries, so
    # `render()` returns `None` and segment [5] is simply absent -- which is exactly
    # how every report in the archive behaved before this unit.
    preferences = Preferences(
        entries=prefs.from_snapshot(_frozen_snapshot(report.facts)),
        channel="report",
    )

    store = PostgresTurnStore(
        conn,
        user_id=payload.user_id,
        trigger=TRIGGER,
        trace_id=meta.traceparent,
        prompt_version=REPORT_PROMPT_VERSION,
        toolset_version=NO_TOOLSET,
        model=client.model,
        model_params=getattr(client, "model_params", None),
    )

    async def check(_ctx: TurnContext, text: str, _transcript: object) -> VerificationResult:
        """The loop's hook, closed over the table the summary must live inside.

        `verify_within` and not `verify_answer`: there is no transcript to ground
        against, and what is wanted here is stricter than what a transcript could
        give -- against a document a person is about to read, a rescale is a
        different number rather than a rendering choice.
        """
        return verify_within(text, table, source_name=SOURCE_NAME, channel=CHANNEL_NAME)

    ctx = TurnContext(
        thread=ThreadContext(
            system_prompt=REPORT_SYSTEM_PROMPT,
            prompt_version=REPORT_PROMPT_VERSION,
            toolset_version=NO_TOOLSET,
            tool_definitions=(),
            environment=EnvironmentContext(
                now=datetime.now(UTC),
                base_currency=user["base_currency"],
                timezone=user["timezone"],
                # No market clock. A report describes a period that has closed, so
                # whether a session is open right now is not a fact about it, and
                # the default says "we did not look" rather than inventing one.
            ),
            user_message=table,
            preferences=preferences,
        ),
        llm=client,
        tools=Registry(()),
        store=store,
        # `PRESETS["report"]` allows 20 tool calls on a pipeline that offers none,
        # and that is load-bearing rather than left over. `can_afford_round_trip`
        # is what gates the one correction retry, and it is charged against the
        # tool budget -- so this number is exactly what makes the retry affordable.
        # It is the inverse of `alert_enrich`'s 1, which was chosen so that the
        # same retry is *not*. Both look like numbers somebody would tidy.
        budget_spec=preset_for(TRIGGER),
        trigger=TRIGGER,
        verify=check,
        repair_instruction=REPAIR_INSTRUCTION,
    )

    result = await run_turn(ctx)
    trace = getattr(client, "trace", None)
    if trace and result.run_id is not None:
        await run_store.set_llm_trace(conn, run_id=result.run_id, trace=trace)

    text = _publishable(result)
    if text is None:
        # The third failure policy. Every figure survives, no narrative row is
        # written, and the report stays `facts_ready` -- which is a state a reader
        # can use, not an error page. `agent_run` holds the diagnosis.
        log.warning(
            "narrative withheld; the report keeps its figures",
            extra={
                "job_id": meta.id,
                "report_id": report.id,
                "run_id": result.run_id,
                "outcome": result.outcome,
                "reason": result.reason,
                "withheld": result.withheld,
            },
        )
        await _attach(conn, payload, meta, narrative=None, status="failed")
        return

    narrative_id = await report_store.append_narrative(
        conn,
        report_id=report.id,
        facts_version=report.facts_version,
        prompt_version=REPORT_PROMPT_VERSION,
        model=client.model,
        narrative=text,
        agent_run_id=result.run_id,
    )
    published = await report_store.publish(
        conn, report_id=report.id, narrative_id=narrative_id
    )
    if not published:
        # The compare-and-set lost, which on a re-run is the ordinary answer: the
        # report already points at the narrative a reader received, and that
        # pointer does not move. The new version is kept -- it is the A/B copy.
        log.info(
            "narrative stored as a new version; the delivered one is unchanged",
            extra={
                "job_id": meta.id,
                "report_id": report.id,
                "narrative_id": narrative_id,
                "run_id": result.run_id,
            },
        )
        # The mail is deliberately untouched. It carries the narrative a reader
        # received, or the fallback saying there was none, and either way it is
        # about the *delivered* version -- which this one is not.
        return

    await _attach(conn, payload, meta, narrative=text, status="ready")
    log.info(
        "report published",
        extra={
            "job_id": meta.id,
            "report_id": report.id,
            "narrative_id": narrative_id,
            "run_id": result.run_id,
            "outcome": result.outcome,
        },
    )


async def _attach(
    conn: AsyncConnection,
    payload: NarrativePayload,
    meta: JobMeta,
    *,
    narrative: str | None,
    status: str,
) -> None:
    """Merge this outcome into the mail waiting on it, if one is waiting.

    Every exit that decided something about the prose comes through here, and the
    three statuses are the ones `store/outbox.NARRATIVE_STATUSES` already draws:
    `ready` when it verified, `failed` when a model was asked and did not deliver,
    `skipped` when none was asked at all. The mail's own `narrative_fallback`
    covers all three the same way to a reader -- the distinction is for whoever
    reads the payload afterwards, and it is the difference between looking at the
    run and looking at the environment.

    **A `False` return is the tripwire**, and here it is more expected than it is
    on the alert path: five minutes is generous for one 180-second attempt, but a
    worker that was down when the window closed loses the race every time. Logged
    at warning rather than swallowed, because a paragraph that stopped arriving
    would otherwise be a feature that quietly went away.
    """
    if payload.outbox_id is None:
        # No mail is waiting. The backfill's case, and the reason it can generate
        # prose for twelve months without sending anything.
        return
    merged = await outbox_store.attach_narrative(
        conn, payload.outbox_id, narrative=narrative, status=status
    )
    if not merged:
        log.warning(
            "the report mail had already left; it went without this outcome",
            extra={
                "job_id": meta.id,
                "report_id": payload.report_id,
                "outbox_id": payload.outbox_id,
                "narrative_status": status,
            },
        )


def _frozen_snapshot(facts: Mapping[str, Any]) -> Mapping[str, Any]:
    """The preference snapshot this report was frozen with, or nothing.

    Two absences and one shape. A pre-1.2.0 document has no `preferences` key at
    all; a 1.2.0 document written for a user with no rows carries an empty snapshot.
    Both mean the same thing to this caller -- no preference block -- and neither is
    a failure, so this returns an empty mapping rather than raising.
    """
    block = facts.get("preferences")
    if not isinstance(block, Mapping):
        return {}
    snapshot = block.get("snapshot")
    return snapshot if isinstance(snapshot, Mapping) else {}


def _publishable(result: TurnResult) -> str | None:
    """The text to store, or `None` if there is nothing publishable.

    One condition, and it is deliberately not a mapping over outcomes. A withheld
    answer, a deadline reached mid-request, a provider refusal and a budget
    exhausted are four different things on `agent_run` and one thing here: there
    is no prose to file. Spreading them across statuses would put the diagnosis in
    a place nobody reading a report would look, and `report.status` has no value
    that could carry it -- `failed` means the *figures* could not be computed,
    which is a claim this path must never make.
    """
    if result.completed and result.text.strip():
        return result.text.strip()
    return None
