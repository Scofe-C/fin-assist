"""The narrative job against real Postgres, with a recorded model.

Block 07 section 2. Four claims live here and none of them can be made in a unit
test: that a verified summary moves a report to `published` and pins the version a
reader received; that an unverified one leaves the figures **intact** at
`facts_ready` rather than failing the report; that `delivered_narrative_id` cannot
be moved once set; and that a user whose data may not reach a model is refused
before a client is ever built.

The model is `ReplayLLMClient` -- replay regime A, injected through the handler's
`client=` seam. No socket is opened. Everything around the call is real: the run
row, the budget arithmetic, the verification hook, and both write-once guards.

**Isolation, and why it is not the shape Unit 29a used.** That gate isolated by
fixture user (`900_002`), which works for facts and cannot work here:
`may_reach_model` refuses every user but the seeded one *before the client is
built*, so a fixture user can only ever exercise the refusal. The published path
has to run as user 1. So the isolation is by **period** instead -- a month in 2024,
which no scheduled `agent_report` can reach (its catch-up looks back four periods)
-- and every assertion is scoped by `report_id` or by this run's own traceparent.
Counting rows on `agent_run` or `report_narrative` would count the compose
worker's, which is Unit 27's lesson and Unit 28's three repeats of it.
"""

from __future__ import annotations

from datetime import date

import psycopg
import pytest
import pytest_asyncio

from app.agent.llm.factory import MODEL_SAFE_USER
from app.agent.llm.replay import RecordedTurn, ReplayLLMClient
from app.agent.prompts import REPORT_PROMPT_VERSION
from app.services.jobs.handlers.report_narrative import (
    KIND,
    TRIGGER,
    NarrativePayload,
    write_narrative,
)
from app.services.jobs.registry import JobMeta
from app.services.report import mail_payload, render_facts
from app.store import outbox as outbox_store
from app.store import report as report_store
from app.tracing import new_traceparent
from tests.unit.test_report_render import facts

pytestmark = pytest.mark.asyncio

DEMO_USER = MODEL_SAFE_USER

# A month no scheduled run reaches, so this suite owns the natural key outright.
PERIOD_KIND = "monthly"
PERIOD_START = date(2024, 3, 1)
PERIOD_END = date(2024, 3, 31)

# A second user, for the one claim that needs a user the boundary refuses. It only
# ever exercises the refusal, which is the whole point of it.
REFUSED_USER = 900_003

# This suite's own outbox rows, and it does not use `report_dedup_key`. That
# function hashes, and a hash cannot be deleted by prefix -- so a teardown built on
# it would either delete every report mail on the box or leave this one behind for
# `send_outbox` to claim and try to deliver. The key's only contract is uniqueness.
MAIL_PREFIX = "test-report-narrative:"

FACTS = facts(
    period={
        "kind": PERIOD_KIND,
        "start": PERIOD_START.isoformat(),
        "end": PERIOD_END.isoformat(),
        "calendar": "XNYS",
        "sessions_count": 20,
        "partial": False,
    }
)
TABLE = render_facts(FACTS)

# Three paragraphs, every figure copied out of the rendered table. The shape
# `report@1` asks for, and the measurement that sized this gate: sixteen figures
# against sixty available in a rendered month, and not one false failure.
GOOD = """\
Over the twenty trading sessions of this period the portfolio closed at 205973.05
against an opening value of 172430.54, with 15717.69 of new money put in. The
time-weighted return was 8.48%. Two sessions could not be valued, so coverage was
90.91% and the figures below rest on the rest.

Total change was 16227.03: 16881.21 of unrealised change against a realised figure
of -654.18. MSFT contributed 4495.88 on an average weight of 7.85%, and SOLUSDT
was the only detractor at -19.20.

Several figures are not here. The money-weighted return, the currency effect and
the maximum drawdown are not implemented in this build, and there is no benchmark
series to compare against.
"""

# Every figure grounded, one of them re-rounded. 8.5 is not 8.48 and the checker
# says so, which is the sentence `report@1` promises has teeth behind it.
RE_ROUNDED = "The portfolio returned about 8.5% and closed at 205973.05."

INVENTED = "The portfolio closed at 311402.88 after a strong period."

# Nothing invented at all. Refused for what it advises.
DIRECTIONAL = (
    "MSFT contributed 4495.88 this period. It looks oversold and is likely to "
    "rebound, so we recommend adding to your position."
)


def replaying(*texts: str) -> ReplayLLMClient:
    return ReplayLLMClient([RecordedTurn(text=text) for text in texts])


@pytest_asyncio.fixture
async def report_id(conn: psycopg.AsyncConnection) -> int:
    """One frozen report to write about, and nothing of it left behind.

    Built through `freeze_facts` rather than by an INSERT, because that function
    *is* the immutability rule -- a test that wrote its own row would be the second
    writer the module's docstring warns about, and would stop exercising the guard
    it depends on.
    """
    await _purge(conn)
    await conn.execute(
        """
        INSERT INTO app_user (id, email, password_hash) VALUES (%s, %s, 'x')
        ON CONFLICT (id) DO UPDATE SET email = EXCLUDED.email
        """,
        (REFUSED_USER, f"reports-{REFUSED_USER}@example.test"),
    )
    new_id, wrote = await report_store.freeze_facts(
        conn,
        user_id=DEMO_USER,
        period_kind=PERIOD_KIND,
        period_start=PERIOD_START,
        period_end=PERIOD_END,
        facts=FACTS,
        facts_version="1.0.0",
    )
    assert wrote
    yield new_id
    await _purge(conn)


async def _purge(conn: psycopg.AsyncConnection) -> None:
    """Narratives first: `report.delivered_narrative_id` points at them."""
    await conn.execute(
        "UPDATE report SET delivered_narrative_id = NULL "
        "WHERE user_id IN (%s, %s) AND period_start = %s",
        (DEMO_USER, REFUSED_USER, PERIOD_START),
    )
    await conn.execute(
        "DELETE FROM report_narrative WHERE report_id IN "
        "(SELECT id FROM report WHERE user_id IN (%s, %s) AND period_start = %s)",
        (DEMO_USER, REFUSED_USER, PERIOD_START),
    )
    await conn.execute(
        "DELETE FROM report WHERE user_id IN (%s, %s) AND period_start = %s",
        (DEMO_USER, REFUSED_USER, PERIOD_START),
    )
    await conn.execute(
        "DELETE FROM outbox WHERE dedup_key LIKE %s", (f"{MAIL_PREFIX}%",)
    )
    await conn.execute("DELETE FROM app_user WHERE id = %s", (REFUSED_USER,))


async def run(
    conn: psycopg.AsyncConnection,
    report: int,
    client: object,
    *,
    user_id: int = DEMO_USER,
    outbox_id: int | None = None,
) -> str:
    """Drive the handler and return the traceparent its run is filed under.

    Returned rather than discarded for the reason the module docstring gives:
    `agent_run` is a shared sink and a query on `trigger` alone counts the compose
    worker's rows as well as this test's.
    """
    traceparent = new_traceparent()
    await write_narrative(
        conn,
        NarrativePayload(report_id=report, user_id=user_id, outbox_id=outbox_id),
        JobMeta(id=1, kind=KIND, traceparent=traceparent, attempts=0),
        client=client,  # type: ignore[arg-type]
    )
    return traceparent


async def stored(conn: psycopg.AsyncConnection, report: int) -> report_store.StoredReport:
    row = await report_store.fetch(conn, user_id=DEMO_USER, report_id=report)
    assert row is not None
    return row


# -- section 3.5: what the model is told about the reader ------------------------


async def test_the_prompt_carries_the_preferences_the_report_was_frozen_with(
    conn: psycopg.AsyncConnection, report_id: int
):
    """Segment [5], on a channel that had none before Unit 30c.

    Read out of the frozen document rather than off the table: this is the assertion
    that a regenerated narrative sees the same preferences the delivered one did,
    which is what makes `delivered_narrative_id` a control in an A/B comparison
    instead of a pointer at a run whose inputs have moved.
    """
    client = replaying(GOOD)
    await run(conn, report_id, client)

    system = " ".join(block["text"] for block in client.requests[0]["system"])

    assert "Reader preferences (as they stood when this period was frozen):" in system
    assert "report_focus: risk (set by the user in settings)" in system
    # The chat channel's two sentences name things a report does not have.
    assert "changes apply to the next conversation" not in system
    assert "invite them to set it" not in system


async def test_the_reader_s_own_words_do_not_reach_the_figures_table(
    conn: psycopg.AsyncConnection, report_id: int
):
    """The preference block is context and the table is figures.

    `render_facts` is the model's user message, `verify_within`'s whitelist and the
    body of the mail. A goal that arrived in the table would be quotable, and it
    would be in somebody's inbox.
    """
    client = replaying(GOOD)
    await run(conn, report_id, client)

    sent = client.requests[0]
    user_message = " ".join(str(message["content"]) for message in sent["messages"])
    system = " ".join(block["text"] for block in sent["system"])

    assert "retire early" in system
    assert "retire early" not in user_message
    assert "retire early" not in TABLE


# -- the published path ---------------------------------------------------------


async def test_a_verified_summary_publishes_the_report(
    conn: psycopg.AsyncConnection, report_id: int
):
    """`published` has had no producer since migration 008. This is it.

    Three things move together and they are one transaction: the narrative row
    exists, the report points at it, and the status is no longer `facts_ready`. A
    reader arriving between any two of those would see a report claiming a
    narrative it did not have.
    """
    await run(conn, report_id, replaying(GOOD))

    report = await stored(conn, report_id)
    versions = await report_store.narratives_for(conn, report_id=report_id)

    assert report.status == "published"
    assert report.published_at is not None
    assert len(versions) == 1
    assert versions[0].version == 1
    assert report.delivered_narrative_id == versions[0].id
    assert versions[0].narrative.startswith("Over the twenty trading sessions")


async def test_the_narrative_records_what_wrote_it(
    conn: psycopg.AsyncConnection, report_id: int
):
    """Four version numbers move independently and a stored narrative names three
    of them. `skillset_version` is the fourth and is NULL on purpose: the
    `portfolio-review` skill is Block 05 and unbuilt, so the column records a real
    absence rather than a value nobody set."""
    await run(conn, report_id, replaying(GOOD))

    version = (await report_store.narratives_for(conn, report_id=report_id))[0]

    assert version.prompt_version == REPORT_PROMPT_VERSION
    assert version.facts_version == "1.0.0"
    assert version.skillset_version is None
    assert version.agent_run_id is not None


async def test_the_run_is_recorded_like_any_other(
    conn: psycopg.AsyncConnection, report_id: int
):
    """Nobody asked for this turn either, so it is audited like one somebody did.

    `toolset_version` is the string "none" rather than the current toolset number:
    the registry is empty, so no `tools` array was sent and claiming version 6
    would describe a turn that did not happen.
    """
    trace = await run(conn, report_id, replaying(GOOD))

    cur = await conn.execute(
        "SELECT trigger, prompt_version, toolset_version, outcome, "
        "verification_passed FROM agent_run WHERE trace_id = %s",
        (trace,),
    )
    runs = await cur.fetchall()

    assert len(runs) == 1
    assert runs[0]["trigger"] == TRIGGER
    assert runs[0]["prompt_version"] == REPORT_PROMPT_VERSION
    assert runs[0]["toolset_version"] == "none"
    assert runs[0]["outcome"] == "completed"
    assert runs[0]["verification_passed"] is True


# -- the third failure policy ----------------------------------------------------


@pytest.mark.parametrize("bad", [INVENTED, RE_ROUNDED, DIRECTIONAL])
async def test_an_unpublishable_summary_leaves_the_figures_standing(
    conn: psycopg.AsyncConnection, report_id: int, bad: str
):
    """Neither of the two existing failure policies. The report survives.

    Chat withholds prose and keeps the numbers in one response; the alert
    paragraph is dropped and the mail goes anyway. A report **stops at
    `facts_ready`** -- every figure intact, no narrative row at all, and the
    status untouched. `report.status = 'failed'` would be a lie: that value means
    the figures could not be computed, and they were.

    Three ways in and one way out. An invented number, a re-rounded one and a
    grounded recommendation are three different mistakes, and a reader of the
    report cannot tell them apart because the outcome is identical -- the
    diagnosis is on `agent_run`, where somebody investigating looks.
    """
    # Two identical failures: the loop feeds the first back once and withholds on
    # the second, which is the path a real bad turn takes.
    await run(conn, report_id, replaying(bad, bad))

    report = await stored(conn, report_id)

    assert report.status == "facts_ready"
    assert report.delivered_narrative_id is None
    assert report.published_at is None
    assert await report_store.narratives_for(conn, report_id=report_id) == []
    # The figures are the point of the surviving state, not an afterthought.
    assert report.facts["value"]["end"] == "205973.0482415"


async def test_a_withheld_summary_is_a_verification_failure_and_not_a_budget_one(
    conn: psycopg.AsyncConnection, report_id: int
):
    """Unit 6c's defect, checked from the other side.

    The correction retry is charged against `max_tool_calls`, so a budget too
    tight to afford it ends the run as `budget_exceeded` and reports a tuning
    problem where a verification failure happened. `PRESETS["report"]` allows 20
    tool calls on a pipeline that offers none precisely so the retry is
    affordable, and this is what makes that number load-bearing rather than left
    over from a copy.
    """
    trace = await run(conn, report_id, replaying(INVENTED, INVENTED))

    cur = await conn.execute(
        "SELECT outcome, error, verification_passed, verification_failures "
        "FROM agent_run WHERE trace_id = %s",
        (trace,),
    )
    row = await cur.fetchone()

    assert row["verification_passed"] is False
    assert row["verification_failures"] is not None
    # `TurnResult.reason` lands on `agent_run.error`, which is the column an
    # operator reads first. It has to name the figure, not the ceiling.
    assert "budget" not in (row["error"] or "")
    assert "311402.88" in (row["error"] or "")


async def test_the_correction_round_trip_is_affordable_and_a_fixed_answer_publishes(
    conn: psycopg.AsyncConnection, report_id: int
):
    """One bad draft, one good one, and the report is published on the second.

    This is the behaviour `alert_enrich` deliberately does **not** have, and the
    pair is the reason both budgets are commented: 20 makes the retry affordable,
    1 makes it unaffordable, and neither number is arbitrary.
    """
    await run(conn, report_id, replaying(INVENTED, GOOD))

    report = await stored(conn, report_id)

    assert report.status == "published"
    assert len(await report_store.narratives_for(conn, report_id=report_id)) == 1


# -- write-once ------------------------------------------------------------------


async def test_the_delivered_narrative_cannot_be_moved_by_a_second_write(
    conn: psycopg.AsyncConnection, report_id: int
):
    """`publish` is a compare-and-set and the caller has to act on its return.

    "The report you actually read" is the control in every A/B comparison, so a
    regeneration appends a version and leaves the pointer alone. Asserted at the
    store rather than through the handler, because the handler refuses a
    `published` report before it gets this far -- two guards, and only one of them
    survives a concurrent second writer.
    """
    await run(conn, report_id, replaying(GOOD))
    delivered = (await stored(conn, report_id)).delivered_narrative_id

    later = await report_store.append_narrative(
        conn,
        report_id=report_id,
        facts_version="1.0.0",
        prompt_version=REPORT_PROMPT_VERSION,
        model="test",
        narrative="A second version, written later against the same figures.",
    )
    moved = await report_store.publish(conn, report_id=report_id, narrative_id=later)

    assert moved is False
    assert (await stored(conn, report_id)).delivered_narrative_id == delivered
    # The version is kept. It is the A/B copy, not a mistake.
    assert [v.version for v in await report_store.narratives_for(conn, report_id=report_id)] == [
        1,
        2,
    ]


async def test_a_published_report_does_not_spend_a_second_turn(
    conn: psycopg.AsyncConnection, report_id: int
):
    """The cheap guard in front of the expensive one.

    A re-queued job on a published report must not call a model: the pointer would
    refuse to move anyway, so the turn would be paid for and discarded. The check
    is a status read, before the client is built.
    """
    await run(conn, report_id, replaying(GOOD))

    trace = await run(conn, report_id, replaying(GOOD))

    cur = await conn.execute(
        "SELECT count(*) AS n FROM agent_run WHERE trace_id = %s", (trace,)
    )
    assert (await cur.fetchone())["n"] == 0
    assert len(await report_store.narratives_for(conn, report_id=report_id)) == 1


async def test_an_empty_narrative_cannot_be_stored(
    conn: psycopg.AsyncConnection, report_id: int
):
    """`narrative text NOT NULL` is doing real work and the guard says so early.

    "The model produced nothing publishable" has to be an absence, not an empty
    string, or `facts_ready` with a blank narrative becomes a fourth state nothing
    renders.
    """
    with pytest.raises(ValueError, match="empty narrative"):
        await report_store.append_narrative(
            conn,
            report_id=report_id,
            facts_version="1.0.0",
            prompt_version=REPORT_PROMPT_VERSION,
            model="test",
            narrative="   ",
        )


# -- the boundary ----------------------------------------------------------------


async def test_a_user_whose_data_may_not_reach_a_model_is_refused_first(
    conn: psycopg.AsyncConnection, report_id: int
):
    """Before the client is built, and the argument is stronger here than on alerts.

    A notification body is a portfolio partly described; a report's figures table
    **is** the portfolio -- value, external flows, every holding's weight and
    return, what opened and what closed. `may_reach_model` is checked ahead of
    `build_client` for that reason, so the refusal costs nothing and sends nothing.

    No `agent_run` row is the assertion that matters: a run row would mean a turn
    was opened, and a turn opened is data prepared to be sent.
    """
    other, wrote = await report_store.freeze_facts(
        conn,
        user_id=REFUSED_USER,
        period_kind=PERIOD_KIND,
        period_start=PERIOD_START,
        period_end=PERIOD_END,
        facts=FACTS,
        facts_version="1.0.0",
    )
    assert wrote

    trace = await run(conn, other, replaying(GOOD), user_id=REFUSED_USER)

    cur = await conn.execute(
        "SELECT count(*) AS n FROM agent_run WHERE trace_id = %s", (trace,)
    )
    assert (await cur.fetchone())["n"] == 0

    refused = await report_store.fetch(conn, user_id=REFUSED_USER, report_id=other)
    assert refused is not None
    assert refused.status == "facts_ready"
    assert await report_store.narratives_for(conn, report_id=other) == []


# -- the mail waiting on it ------------------------------------------------------
#
# Unit 29d. `agent_report` writes the mail complete and delayed; this handler
# merges its outcome into it while it can still change. Every test here asserts on
# the payload rather than on a send, because `send_outbox` is a separate job and
# what is being claimed is what the sender would find.


async def queue_mail(conn: psycopg.AsyncConnection, report: int, *, suffix: str = "") -> int:
    """A pending mail for a report, exactly as `agent_report` would have left it."""
    mail_id = await outbox_store.enqueue(
        conn,
        dedup_key=f"{MAIL_PREFIX}{report}{suffix}",
        channel="email",
        payload=mail_payload(
            to="reader@example.test",
            report_id=report,
            period_kind=PERIOD_KIND,
            period_start=PERIOD_START,
            period_end=PERIOD_END,
            facts=FACTS,
            base_url="http://localhost:3000",
        ),
        traceparent=new_traceparent(),
        delay=outbox_store.REPORT_NARRATIVE_WINDOW,
    )
    assert mail_id is not None
    return mail_id


async def mail(conn: psycopg.AsyncConnection, mail_id: int) -> outbox_store.Enrichable:
    row = await outbox_store.for_enrichment(conn, mail_id)
    assert row is not None
    return row


async def test_a_verified_summary_is_merged_into_the_mail_waiting_for_it(
    conn: psycopg.AsyncConnection, report_id: int
):
    """The published path and the delivered path are the same transaction.

    The mail was written complete five minutes before this runs, so what the
    narrative does is change it from a mail that apologises for having no analysis
    into one that carries it. Both are sendable; only one of them is better.
    """
    mail_id = await queue_mail(conn, report_id)

    await run(conn, report_id, replaying(GOOD), outbox_id=mail_id)

    row = await mail(conn, mail_id)
    assert row.payload["narrative_status"] == "ready"
    assert row.payload["narrative"].strip() == GOOD.strip()
    assert row.state == "pending"


async def test_a_withheld_summary_leaves_a_sendable_mail_that_says_there_is_none(
    conn: psycopg.AsyncConnection, report_id: int
):
    """Section 2.6's requirement, and the third failure policy reaching a reader.

    The report stops at `facts_ready`; the mail goes anyway. `failed` rather than
    left at `pending` because a model *was* asked -- which is where somebody
    diagnosing it should look, and the only thing that distinguishes it from a job
    that never ran.
    """
    mail_id = await queue_mail(conn, report_id)

    await run(conn, report_id, replaying(INVENTED, INVENTED), outbox_id=mail_id)

    row = await mail(conn, mail_id)
    assert row.payload["narrative_status"] == "failed"
    assert "narrative" not in row.payload
    assert row.payload["narrative_fallback"]
    assert (await stored(conn, report_id)).status == "facts_ready"


async def test_a_narrative_with_no_mail_waiting_sends_nothing(
    conn: psycopg.AsyncConnection, report_id: int
):
    """`outbox_id=None` is the backfill's shape, and it is a value rather than a flag.

    Twelve months of prose and zero emails is section 2.5's requirement, and this
    is the whole of the mechanism: the script never enqueues a mail, so the handler
    has nothing to attach to and no branch to get wrong.
    """
    before = await _report_mail_count(conn)

    await run(conn, report_id, replaying(GOOD), outbox_id=None)

    assert (await stored(conn, report_id)).status == "published"
    assert await _report_mail_count(conn) == before


async def test_a_mail_that_has_already_left_is_not_edited(
    conn: psycopg.AsyncConnection, report_id: int
):
    """The lost race, and it is a log line rather than a failure.

    Five minutes is generous for one 180-second attempt, but a worker that was down
    when the window closed loses every time. `attach_narrative` is a compare-and-set
    on `state` for exactly this, and the narrative is still stored and still
    published -- what was lost is a paragraph in one email, not the analysis.
    """
    mail_id = await queue_mail(conn, report_id)
    await outbox_store.mark_sent(conn, mail_id)

    await run(conn, report_id, replaying(GOOD), outbox_id=mail_id)

    row = await mail(conn, mail_id)
    assert row.state == "sent"
    assert row.payload["narrative_status"] == "pending"
    assert (await stored(conn, report_id)).status == "published"


async def test_a_user_the_boundary_refuses_marks_the_mail_skipped(
    conn: psycopg.AsyncConnection, report_id: int
):
    """`skipped` and `failed` differ in whether a model was asked.

    Nothing was asked here -- the refusal happens before `build_client` -- so the
    reader who has to act on it is looking at configuration, not at a run. The mail
    itself is unaffected either way: it carries the figures and the sentence saying
    there is no analysis, which is true.
    """
    other, wrote = await report_store.freeze_facts(
        conn,
        user_id=REFUSED_USER,
        period_kind=PERIOD_KIND,
        period_start=PERIOD_START,
        period_end=PERIOD_END,
        facts=FACTS,
        facts_version="1.0.0",
    )
    assert wrote
    mail_id = await queue_mail(conn, other, suffix=":refused")

    await run(conn, other, replaying(GOOD), user_id=REFUSED_USER, outbox_id=mail_id)

    row = await mail(conn, mail_id)
    assert row.payload["narrative_status"] == "skipped"
    assert "narrative" not in row.payload


async def _report_mail_count(conn: psycopg.AsyncConnection) -> int:
    """Report mails only. `outbox` is a shared sink and a developer's worker
    writes alert mail into it while this runs."""
    cur = await conn.execute(
        "SELECT count(*) AS n FROM outbox WHERE alert_event_id IS NULL "
        "AND payload ? 'report_id'"
    )
    return (await cur.fetchone())["n"]
