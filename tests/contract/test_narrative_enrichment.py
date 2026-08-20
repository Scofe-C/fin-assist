"""The narrative job against real Postgres, with a recorded model.

Block 07 section 1.6. Two claims live here and neither can be made in a unit
test: that a paragraph is merged into a mail only while that mail can still
change, and that the `ready` path actually produces a two-part body.

The model is `ReplayLLMClient` -- replay regime A, injected through the handler's
`client=` seam. No socket is opened, and the whole point is that everything
around the call is real: the run row, the budget arithmetic, the verification
hook and the jsonb merge.
"""

from __future__ import annotations

import psycopg
import pytest
import pytest_asyncio

from app.agent.llm.replay import RecordedTurn, ReplayLLMClient
from app.agent.prompts import ALERT_ENRICH_PROMPT_VERSION
from app.services import outbox as sender
from app.services.jobs.handlers.enrich_alert_narrative import (
    ENRICHMENT_USER,
    TRIGGER,
    EnrichPayload,
    enrich,
)
from app.services.jobs.registry import JobMeta
from app.store import outbox as outbox_store
from app.tracing import new_traceparent

pytestmark = pytest.mark.asyncio

# Migration 012's seeded user, and the only one whose notifications may reach a
# model. The handler reads `base_currency` and `timezone` off it for the
# environment segment, so it has to be a real row.
DEMO_USER = ENRICHMENT_USER

BODY = """\
Portfolio FIRING

Metric    Largest single holding (top1_weight)
Observed  27.31%
Threshold 20.00%
Rule      portfolio-concentration-dev v1

This is an observation, not advice.
"""

PAYLOAD = {
    "to": "dev@localhost",
    "subject": "[fin-assist] Largest single holding is above its threshold (27.31%)",
    "rendered": BODY,
    "narrative_status": "pending",
}

GOOD = (
    "Concentration describes structure rather than direction: crossing this "
    "level says your largest position is 27.31% of the portfolio, not that "
    "anything is wrong with it. The holding page separates a share that grew "
    "through price from one that grew through a purchase."
)

INVENTED = "Your largest position is 41.90% of the portfolio and the rest is spread thin."

DIRECTIONAL = "Your largest position is 27.31% of the book. We recommend trimming it."


@pytest_asyncio.fixture(autouse=True)
async def clean_outbox(conn: psycopg.AsyncConnection) -> psycopg.AsyncConnection:
    """Same reason as `test_outbox.py`: a developer's worker is draining real
    rows every 30 seconds, and `send_pending` below would happily deliver one."""
    await conn.execute("DELETE FROM outbox")
    return conn


async def queue(conn: psycopg.AsyncConnection, key: str = "narrative-test") -> int:
    mail_id = await outbox_store.enqueue(
        conn,
        dedup_key=key,
        channel="email",
        payload=PAYLOAD,
        traceparent=new_traceparent(),
    )
    assert mail_id is not None
    return mail_id


def replaying(text: str) -> ReplayLLMClient:
    return ReplayLLMClient([RecordedTurn(text=text)])


async def run(conn: psycopg.AsyncConnection, mail_id: int, client: object) -> str:
    """Drive the handler and return the traceparent its run is filed under.

    Returned rather than discarded because every `agent_run` assertion below has
    to be scoped to this test. `agent_run` is shared: the compose worker commits
    real `alert_enrich` rows for the seeded user every time an alert fires, so a
    query on `trigger` alone counts somebody else's work -- the mistake Unit 27
    made on MailHog and recorded as a lesson.
    """
    traceparent = new_traceparent()
    await enrich(
        conn,
        EnrichPayload(outbox_id=mail_id, user_id=DEMO_USER),
        JobMeta(id=1, kind="enrich_alert_narrative", traceparent=traceparent, attempts=0),
        client=client,  # type: ignore[arg-type]
    )
    return traceparent


async def payload_of(conn: psycopg.AsyncConnection, mail_id: int) -> dict:
    cur = await conn.execute("SELECT payload FROM outbox WHERE id = %s", (mail_id,))
    row = await cur.fetchone()
    assert row is not None
    return row["payload"]


# -- the merge ------------------------------------------------------------------


async def test_a_narrative_is_merged_into_a_pending_mail(conn: psycopg.AsyncConnection):
    mail_id = await queue(conn)

    applied = await outbox_store.attach_narrative(
        conn, mail_id, narrative="Context.", status="ready"
    )

    assert applied is True
    payload = await payload_of(conn, mail_id)
    assert payload["narrative"] == "Context."
    assert payload["narrative_status"] == "ready"
    # The merge is additive. Losing `rendered` would lose the mail.
    assert payload["rendered"] == BODY
    assert payload["to"] == "dev@localhost"


async def test_a_narrative_is_refused_once_the_mail_has_gone(conn: psycopg.AsyncConnection):
    """The tripwire, asserted. A mail is not editable after it is sent, and the
    return value is the only way the caller can know it lost the race -- there is
    no error and no missing row."""
    mail_id = await queue(conn)
    await outbox_store.mark_sent(conn, mail_id)

    applied = await outbox_store.attach_narrative(
        conn, mail_id, narrative="Too late.", status="ready"
    )

    assert applied is False
    assert "narrative" not in await payload_of(conn, mail_id)


async def test_a_status_outside_the_closed_set_is_refused(conn: psycopg.AsyncConnection):
    """`payload` is jsonb with no CHECK, so `NARRATIVE_STATUSES` is the only
    constraint there is. A typo would be written happily and `build_message`
    would silently never append."""
    mail_id = await queue(conn)

    with pytest.raises(ValueError, match="narrative_status must be one of"):
        await outbox_store.attach_narrative(conn, mail_id, narrative="x", status="done")


async def test_reading_a_mail_for_enrichment_reports_its_state(conn: psycopg.AsyncConnection):
    mail_id = await queue(conn)

    assert (await outbox_store.for_enrichment(conn, mail_id)).state == "pending"
    await outbox_store.mark_sent(conn, mail_id)
    assert (await outbox_store.for_enrichment(conn, mail_id)).state == "sent"
    assert await outbox_store.for_enrichment(conn, mail_id + 10_000) is None


# -- the job --------------------------------------------------------------------


async def test_a_verified_paragraph_reaches_the_mail(conn: psycopg.AsyncConnection):
    """The whole path: a recorded completion, the real verification hook, the real
    jsonb merge, and `build_message` appending it. This is the only test that
    asserts the feature works rather than that it fails safely."""
    mail_id = await queue(conn)

    await run(conn, mail_id, replaying(GOOD))

    payload = await payload_of(conn, mail_id)
    assert payload["narrative_status"] == "ready"
    assert payload["narrative"] == GOOD

    message = sender.build_message(payload)
    body = message.get_content()
    assert BODY.strip() in body
    assert GOOD in body
    # Block 07 section 1.6's non-goal: the subject is the only thing that reaches
    # a phone's notification shade, so it stays pure template.
    assert "Concentration" not in message["Subject"]


async def test_the_run_is_recorded_like_any_other(conn: psycopg.AsyncConnection):
    """Nobody asked for this turn, which is exactly why it must be as auditable as
    one somebody did ask for. A model call with no `agent_run` row is a cost and a
    latency nothing can account for afterwards."""
    mail_id = await queue(conn)

    trace = await run(conn, mail_id, replaying(GOOD))

    cur = await conn.execute(
        "SELECT trigger, prompt_version, toolset_version, model, outcome "
        "FROM agent_run WHERE trace_id = %s",
        (trace,),
    )
    runs = await cur.fetchall()
    assert len(runs) == 1
    assert runs[0]["trigger"] == TRIGGER
    assert runs[0]["prompt_version"] == ALERT_ENRICH_PROMPT_VERSION
    assert runs[0]["toolset_version"] == "none"
    assert runs[0]["outcome"] == "completed"


async def test_an_invented_figure_is_withheld_and_the_mail_stays_sendable(
    conn: psycopg.AsyncConnection,
):
    """The failure this unit exists to make safe. 41.90% is not in the body, so
    the paragraph is withheld -- and the mail is untouched and still complete."""
    mail_id = await queue(conn)

    await run(conn, mail_id, replaying(INVENTED))

    payload = await payload_of(conn, mail_id)
    assert payload["narrative_status"] == "failed"
    assert "narrative" not in payload
    assert sender.build_message(payload).get_content().strip() == BODY.strip()


async def test_a_recommendation_is_withheld(conn: psycopg.AsyncConnection):
    """Every figure in this one is grounded. It is refused for what it advises,
    on the one channel that cannot be recalled."""
    mail_id = await queue(conn)

    await run(conn, mail_id, replaying(DIRECTIONAL))

    assert (await payload_of(conn, mail_id))["narrative_status"] == "failed"


async def test_a_withheld_paragraph_is_kept_on_the_run(conn: psycopg.AsyncConnection):
    """Withheld is not lost. The prose that failed is on `agent_run` beside the
    findings, because a refusal nobody can read is a refusal nobody can fix."""
    mail_id = await queue(conn)

    trace = await run(conn, mail_id, replaying(INVENTED))

    cur = await conn.execute(
        "SELECT verification_passed, verification_failures FROM agent_run "
        "WHERE trace_id = %s",
        (trace,),
    )
    row = await cur.fetchone()
    assert row["verification_passed"] is False
    assert row["verification_failures"] is not None


async def test_a_sent_mail_is_left_alone_and_no_run_is_opened(
    conn: psycopg.AsyncConnection,
):
    """Losing the race before starting costs nothing at all -- not even a model
    call. The check is before the client is built, so a mail that has already gone
    does not spend a turn."""
    mail_id = await queue(conn)
    await outbox_store.mark_sent(conn, mail_id)

    trace = await run(conn, mail_id, replaying(GOOD))

    assert "narrative" not in await payload_of(conn, mail_id)
    cur = await conn.execute(
        "SELECT count(*) AS n FROM agent_run WHERE trace_id = %s", (trace,)
    )
    assert (await cur.fetchone())["n"] == 0


class _SenderWinsMidTurn:
    """A client that lets the outbox sender win while the model is thinking.

    The real race, rather than a simulation of it: `mark_sent` runs between the
    handler reading the mail and the handler writing to it, which is the only
    window in which this can happen and is not reachable by calling the two
    halves in order.
    """

    def __init__(self, conn: psycopg.AsyncConnection, mail_id: int, text: str) -> None:
        self._conn = conn
        self._mail_id = mail_id
        self._inner = replaying(text)

    @property
    def model(self) -> str:
        return self._inner.model

    @property
    def fallbacks(self) -> tuple[str, ...]:
        return ()

    async def complete(self, **kwargs: object):
        await outbox_store.mark_sent(self._conn, self._mail_id)
        return await self._inner.complete(**kwargs)  # type: ignore[arg-type]


async def test_a_narrative_that_loses_the_race_is_dropped_not_forced(
    conn: psycopg.AsyncConnection,
):
    """The design's one silent failure mode, made loud.

    The paragraph is correct and verified and arrives too late. A mail is not
    editable after it is sent, so it is dropped -- and `attach_narrative`'s return
    value is the only signal, which is why the handler logs on it. Nothing here is
    an error and nothing is retried.
    """
    mail_id = await queue(conn)

    trace = await run(conn, mail_id, _SenderWinsMidTurn(conn, mail_id, GOOD))

    payload = await payload_of(conn, mail_id)
    assert "narrative" not in payload
    # Still `pending`, and that is the honest record rather than a loose end: it
    # is what was true when the mail left -- a paragraph was on its way and had
    # not arrived. Rewriting it would mean editing a sent mail.
    assert payload["narrative_status"] == "pending"

    # The turn still happened, and it is still on the books. A model call whose
    # output was thrown away is exactly the cost somebody would want to find.
    cur = await conn.execute(
        "SELECT outcome, verification_passed FROM agent_run WHERE trace_id = %s",
        (trace,),
    )
    row = await cur.fetchone()
    assert row["outcome"] == "completed"
    assert row["verification_passed"] is True


async def test_another_users_notification_never_reaches_a_model(
    conn: psycopg.AsyncConnection,
):
    """ARCHITECTURE section 6, and the invariant this handler nearly widened.

    No real portfolio goes to a model tier that may train on it, and the stated
    enforcement is that the drivers run as the seeded user -- `chat.py` and
    `try_agent_turn.py` both hard-code it. This is the first driver that reads a
    user id off data rather than off a request, so the id is checked instead.

    A notification body is a portfolio described: a symbol, a price and a
    drawdown. That it is safe today only because there is one real user is
    precisely why the check exists rather than the observation.
    """
    mail_id = await queue(conn)
    trace = new_traceparent()

    await enrich(
        conn,
        EnrichPayload(outbox_id=mail_id, user_id=ENRICHMENT_USER + 1),
        JobMeta(id=1, kind="enrich_alert_narrative", traceparent=trace, attempts=0),
        # A client is passed and must go unused. Refusing before the model is the
        # claim; refusing after it would have sent the body already.
        client=replaying(GOOD),
    )

    payload = await payload_of(conn, mail_id)
    assert payload["narrative_status"] == "skipped"
    assert "narrative" not in payload

    cur = await conn.execute(
        "SELECT count(*) AS n FROM agent_run WHERE trace_id = %s", (trace,)
    )
    assert (await cur.fetchone())["n"] == 0
