"""agent_run and agent_tool_call against a real Postgres.

The unit tier proves the loop calls the store; only this tier can prove the
store's arguments survive the column types. Three of them are easy to get wrong
in a way no in-memory double would show: `annotation_coverage` is
`numeric(12,8)` and the verifier quantizes to exactly eight places, `outcome`
carries a CHECK, and the three verification columns are nullable so that "not
checked" and "checked and clean" stay apart in the database and not only in
Python.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from psycopg import AsyncConnection
from psycopg.errors import CheckViolation, UniqueViolation

from app.agent.budget import preset_for
from app.agent.llm.base import ToolCall
from app.agent.tools.registry import Registry, ToolError, ToolOutcome, ToolSpec
from app.domain.numeric_verify import ToolReceipt, verify
from app.services.agent_runs import PostgresTurnStore, failures_payload
from app.store import agent_runs as store
from app.store import conversations

pytestmark = pytest.mark.asyncio

USER_ID = 1


def turn_store(conn: AsyncConnection, **kw) -> PostgresTurnStore:
    base = {
        "user_id": USER_ID,
        "trigger": "chat",
        "trace_id": "0af7651916cd43dd8448eb211c80319c",
        "prompt_version": "chat@1",
        "toolset_version": "1",
        "model": "claude-opus-5",
    }
    base.update(kw)
    return PostgresTurnStore(conn, **base)


async def row(conn: AsyncConnection, run_id: int) -> dict:
    cur = await conn.execute("SELECT * FROM agent_run WHERE id = %s", (run_id,))
    return await cur.fetchone()


# -- opening and closing --------------------------------------------------------


async def test_a_run_can_exist_before_it_has_an_outcome(conn: AsyncConnection):
    """What migration 017 is for. Under the old NOT NULL this insert failed, so
    a run could not be recorded until it was over -- and a process that died
    mid-turn left nothing at all."""
    run_id = await turn_store(conn).begin_run(preset_for("chat"))

    settled = await row(conn, run_id)
    assert settled["outcome"] is None
    assert settled["finished_at"] is None
    assert settled["started_at"] is not None
    assert await store.open_runs(conn) >= 1


async def test_finishing_settles_the_row_and_stamps_the_time(conn: AsyncConnection):
    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    await ts.finish(
        run_id,
        "completed",
        text="AAPL is at 305.86.",
        budget={
            "tokens_in": 120, "tokens_out": 40, "tokens_cached": 0,
            "cost_usd": "0.001500", "tool_call_count": 2, "wall_ms": 900,
        },
    )

    settled = await row(conn, run_id)
    assert settled["outcome"] == "completed"
    assert settled["finished_at"] is not None
    assert settled["tokens_in"] == 120
    assert settled["cost_usd"] == Decimal("0.001500")
    assert settled["tool_call_count"] == 2


async def test_the_limits_are_recorded_beside_what_was_spent(conn: AsyncConnection):
    """`budget` holds what the turn was allowed; the columns hold what it used.
    One row answers both, which is where any budget question starts."""
    spec = preset_for("chat")
    run_id = await turn_store(conn).begin_run(spec)

    assert (await row(conn, run_id))["budget"] == spec.as_json()


@pytest.mark.parametrize("bad", ["verified", "success", "running", ""])
async def test_the_outcome_check_still_refuses_an_invented_value(
    conn: AsyncConnection, bad: str
):
    """Making the column nullable must not have made it permissive. A CHECK
    rewritten to admit NULL is easy to write as one that admits anything."""
    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    with pytest.raises(CheckViolation):
        await store.finish(
            conn, run_id=run_id, outcome=bad, tokens_in=0, tokens_out=0,
            tokens_cached=0, cost_usd=Decimal(0), tool_call_count=0, wall_ms=1,
        )


# -- the verification columns ---------------------------------------------------


async def test_a_turn_that_was_never_checked_writes_null_not_false(conn: AsyncConnection):
    """The distinction the nullable column exists for. `false` would say the
    answer was checked and failed."""
    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    await ts.finish(run_id, "completed", text="hello", budget=_spent())

    settled = await row(conn, run_id)
    assert settled["verification_passed"] is None
    assert settled["verification_failures"] is None
    assert settled["annotation_coverage"] is None


async def test_a_clean_verdict_round_trips(conn: AsyncConnection):
    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    verdict = verify("AAPL is at 305.86.", [_receipt()])
    await ts.finish(run_id, "completed", text="AAPL is at 305.86.",
                    budget=_spent(), verification=verdict)

    settled = await row(conn, run_id)
    assert settled["verification_passed"] is True
    assert settled["verification_failures"]["findings"] == []
    assert "rejected_text" not in settled["verification_failures"]


async def test_a_withheld_answer_keeps_the_text_it_refused_to_publish(conn: AsyncConnection):
    """Otherwise a degraded run records that verification failed and not what
    was said, and the only question anybody asks afterwards has no answer."""
    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    rejected = "AAPL is at 999.99."
    verdict = verify(rejected, [_receipt()])
    await ts.finish(run_id, "completed", text="", budget=_spent(),
                    error="fabricated", verification=verdict, rejected_text=rejected)

    settled = await row(conn, run_id)
    assert settled["outcome"] == "completed", "the loop ended normally"
    assert settled["verification_passed"] is False, "the answer did not"
    assert settled["verification_failures"]["rejected_text"] == rejected


async def test_a_warning_is_stored_even_though_the_run_passed(conn: AsyncConnection):
    """`verification_failures` is deliberately wider than `verification_passed`.

    Block 04 requires the proximity heuristic's marks to land here while the
    answer is returned unchanged: the column is the trend metric, and a warning
    that is never written cannot be counted.
    """
    verdict = verify("MSFT fell 3.24%.", [_receipt()])
    assert verdict.passed
    assert any(f.severity == "warn" for f in verdict.findings)

    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    await ts.finish(run_id, "completed", text="MSFT fell 3.24%.",
                    budget=_spent(), verification=verdict)

    settled = await row(conn, run_id)
    assert settled["verification_passed"] is True
    assert settled["verification_failures"]["findings"], "the warning was dropped"


async def test_annotation_coverage_survives_numeric_12_8(conn: AsyncConnection):
    """The verifier quantizes to eight places and the domain is numeric(12,8).
    A third of the numbers annotated is the value that shows a mismatch."""
    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    coverage = (Decimal(1) / Decimal(3)).quantize(Decimal("0.00000001"))
    await store.finish(
        conn, run_id=run_id, outcome="completed", tokens_in=0, tokens_out=0,
        tokens_cached=0, cost_usd=Decimal(0), tool_call_count=0, wall_ms=1,
        annotation_coverage=coverage,
    )

    assert (await row(conn, run_id))["annotation_coverage"] == coverage


async def test_no_numbers_leaves_coverage_null_rather_than_zero(conn: AsyncConnection):
    """Zero is a claim about the model; absent is a claim about the sentence.
    The column is nullable so the two stay apart past the process boundary."""
    verdict = verify("Your portfolio looks unremarkable.", [_receipt()])
    assert verdict.annotation_coverage is None

    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    await ts.finish(run_id, "completed", text="ok", budget=_spent(), verification=verdict)

    assert (await row(conn, run_id))["annotation_coverage"] is None


# -- tool calls -----------------------------------------------------------------


async def test_the_complete_result_is_stored_not_the_truncated_one(conn: AsyncConnection):
    """The mirror of what the verifier does. This column is reproducibility, so
    it keeps what the tool returned; the verifier reads what the model saw."""
    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    outcome = ToolOutcome(
        payload={"quotes": [{"symbol": "AAPL"}], "truncated": True},
        is_error=False,
        stored={"quotes": [{"symbol": "AAPL"}, {"symbol": "MSFT"}]},
        stored_bytes=4096,
        truncated=True,
    )
    await ts.record_tool_call(run_id, 1, ToolCall("a", "get_quote", {"symbols": ["AAPL"]}), outcome)

    cur = await conn.execute("SELECT * FROM agent_tool_call WHERE agent_run_id = %s", (run_id,))
    stored = await cur.fetchone()
    assert stored["result"] == outcome.stored
    assert stored["result_bytes"] == 4096
    assert stored["error"] is None


async def test_a_failed_call_records_its_error(conn: AsyncConnection):
    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    outcome = ToolOutcome(
        payload={"error": "the feed is unreachable"},
        is_error=True,
        stored={"error": "the feed is unreachable"},
        stored_bytes=0,
    )
    await ts.record_tool_call(run_id, 1, ToolCall("a", "get_quote", {}), outcome)

    cur = await conn.execute("SELECT error FROM agent_tool_call WHERE agent_run_id = %s", (run_id,))
    assert (await cur.fetchone())["error"] == "the feed is unreachable"


async def test_one_sequence_number_per_run(conn: AsyncConnection):
    """UNIQUE (agent_run_id, seq). Two calls sharing a number would make the
    ordinal in a `[t1:...]` annotation ambiguous, and the citation unresolvable."""
    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    call = ToolCall("a", "get_quote", {})
    outcome = ToolOutcome(payload={}, is_error=False, stored={}, stored_bytes=0)
    await ts.record_tool_call(run_id, 1, call, outcome)

    with pytest.raises(UniqueViolation):
        await ts.record_tool_call(run_id, 1, call, outcome)


async def test_the_payload_helper_is_absent_rather_than_empty(conn: AsyncConnection):
    assert failures_payload(None, None) is None
    assert failures_payload(None, "some text") is None


def _spent() -> dict[str, object]:
    return {
        "tokens_in": 10, "tokens_out": 5, "tokens_cached": 0,
        "cost_usd": "0.000100", "tool_call_count": 1, "wall_ms": 42,
    }


def _receipt() -> ToolReceipt:
    return ToolReceipt(
        seq=1,
        name="get_quote",
        result={
            "quotes": [
                {"symbol": "AAPL", "price": "305.86", "change_pct": "-0.0324"},
                {"symbol": "MSFT", "price": "410.20", "change_pct": "-0.011"},
            ]
        },
    )


# -- the two real error paths ---------------------------------------------------


async def test_a_tool_error_from_the_registry_reaches_the_error_column(conn: AsyncConnection):
    """Driven through Registry.invoke rather than hand-built, because the
    column is only useful if it matches the shape the loop actually produces."""
    registry = Registry([_failing_tool()])
    outcome = await registry.invoke("get_quote", {})
    assert outcome.is_error

    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    await ts.record_tool_call(run_id, 1, ToolCall("a", "get_quote", {}), outcome)

    cur = await conn.execute("SELECT error FROM agent_tool_call WHERE agent_run_id = %s", (run_id,))
    assert (await cur.fetchone())["error"] == "the feed is unreachable"


async def test_an_unknown_tool_name_reaches_the_error_column(conn: AsyncConnection):
    outcome = await Registry([_failing_tool()]).invoke("nope", {})

    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    await ts.record_tool_call(run_id, 1, ToolCall("a", "nope", {}), outcome)

    cur = await conn.execute("SELECT error FROM agent_tool_call WHERE agent_run_id = %s", (run_id,))
    assert "no tool named" in (await cur.fetchone())["error"]


async def test_a_raised_exception_records_the_detail_not_the_redacted_message(
    conn: AsyncConnection,
):
    """core.py shows the model a redacted message and keeps the real one in
    `stored`. The column an operator greps must get the real one, or a genuine
    failure reads as a generic one and the cause is unfindable."""
    outcome = ToolOutcome(
        payload={"error": "get_quote failed: KeyError"},
        is_error=True,
        stored={"error": "KeyError: 'symbols'"},
        stored_bytes=0,
    )

    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    await ts.record_tool_call(run_id, 1, ToolCall("a", "get_quote", {}), outcome)

    cur = await conn.execute("SELECT error FROM agent_tool_call WHERE agent_run_id = %s", (run_id,))
    assert (await cur.fetchone())["error"] == "KeyError: 'symbols'"


def _failing_tool() -> ToolSpec:
    async def handler(args):
        raise ToolError("the feed is unreachable")

    return ToolSpec(
        name="get_quote",
        description="quotes",
        input_schema={"type": "object", "properties": {}},
        handler=handler,
    )


# -- reading a call back, which is what context_retrieve does -------------------


async def test_a_call_is_readable_from_inside_the_turn_that_recorded_it(
    conn: AsyncConnection,
):
    """The store and the ResultSource are one object on purpose. A retrieval
    reads rows this same turn wrote, uncommitted, over the connection that wrote
    them -- hand the tool a second connection and every in-turn retrieval answers
    "not found", a bug that could only ever appear in production."""
    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    full = {"as_of": "2026-08-14T13:55:00+00:00", "quotes": [{"price": "305.86"}]}
    await ts.record_tool_call(
        run_id,
        1,
        ToolCall("a", "get_quote", {"symbols": ["AAPL"]}),
        ToolOutcome(payload={"quotes": []}, is_error=False, stored=full, stored_bytes=64),
    )

    retrieved = await ts.fetch(1)

    assert retrieved is not None
    assert retrieved.ref == "t1"
    assert retrieved.tool == "get_quote"
    assert retrieved.args == {"symbols": ["AAPL"]}
    # The complete result, not the copy the model was shown.
    assert retrieved.result == full
    assert await ts.refs() == ("t1",)


async def test_an_ordinal_that_was_never_recorded_reads_nothing(conn: AsyncConnection):
    ts = turn_store(conn)
    await ts.begin_run(preset_for("chat"))

    assert await ts.fetch(9) is None


async def test_another_users_run_is_unreachable(conn: AsyncConnection):
    """The ref is an ordinal inside a run the caller fixed, so this is not
    reachable from the model at all. The join is defence in depth: a run id that
    arrives wrong for any other reason should read nothing rather than read
    somebody else's turn."""
    owner = turn_store(conn)
    run_id = await owner.begin_run(preset_for("chat"))
    await owner.record_tool_call(
        run_id,
        1,
        ToolCall("a", "get_quote", {}),
        ToolOutcome(payload={"n": 1}, is_error=False, stored={"n": 1}, stored_bytes=8),
    )

    # `app_user.id` is not generated -- migration 012 seeds user 1 with an
    # explicit id -- so the second user gets one here too.
    cur = await conn.execute(
        "INSERT INTO app_user (id, email, password_hash, base_currency, timezone) "
        "VALUES (2, 'other@example.com', 'x', 'USD', 'UTC') RETURNING id"
    )
    other_id = (await cur.fetchone())["id"]

    assert await store.fetch_tool_call(conn, run_id=run_id, seq=1, user_id=other_id) is None
    assert await store.tool_call_seqs(conn, run_id=run_id, user_id=other_id) == []


async def test_a_failed_call_reads_back_as_a_failure_over_postgres_too(
    conn: AsyncConnection,
):
    """`record_tool_call` stores `outcome.stored` whatever it holds, so a failed
    call has a `result` -- `{"error": ...}`. Passed through as data it would splat
    an `error` key into the retrieval and claim coverage 1/1 for a call that
    answered nothing, which is the opposite of what the in-memory source says
    about the same call. One shape, and this is the test that holds both to it."""
    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    await ts.record_tool_call(
        run_id,
        1,
        ToolCall("a", "get_quote", {}),
        ToolOutcome(
            payload={"error": "get_quote failed: KeyError"},
            is_error=True,
            stored={"error": "KeyError: 'symbols'"},
            stored_bytes=0,
        ),
    )

    retrieved = await ts.fetch(1)

    assert retrieved is not None
    assert retrieved.result is None
    assert retrieved.error == "KeyError: 'symbols'"


async def test_the_llm_trace_round_trips_into_a_replayable_recording(
    conn: AsyncConnection,
):
    """`replay.py` has claimed since Unit 6a that `from_trace` reads "the same
    shape the real client writes", so that turning a bad production run into a
    regression case is "a copy rather than a translation". Nothing wrote the
    column until Unit 6e; this is the claim becoming checkable."""
    from app.agent.llm.replay import RecordedTurn

    ts = turn_store(conn)
    run_id = await ts.begin_run(preset_for("chat"))
    trace = [
        {
            "model": "gemini-3.7-flash",
            "stop_reason": "end_turn",
            "text": "BTC is at 61250.10",
            "tool_calls": [],
            "usage": {"input_tokens": 12, "output_tokens": 34},
        }
    ]

    await store.set_llm_trace(conn, run_id=run_id, trace=trace)

    stored = (await row(conn, run_id))["llm_trace"]
    turn = RecordedTurn.from_json(stored[0])
    assert turn.text == "BTC is at 61250.10"
    assert turn.usage.output_tokens == 34


# -- reading a message back, which is the other half of layer 3 -----------------
#
# `m7` names a `message` row of this conversation. Only this tier can prove the
# join is real: the in-memory source answers from a list and has no user column to
# get wrong.


async def a_thread(conn: AsyncConnection, *turns: tuple[str, str], user_id: int = USER_ID) -> int:
    conversation_id = await conversations.open_conversation(conn, user_id=user_id)
    for seq, (role, content) in enumerate(turns, start=1):
        await conversations.append_message(
            conn, conversation_id=conversation_id, seq=seq, role=role, content=content
        )
    return conversation_id


async def test_a_message_is_readable_from_inside_the_turn_that_wrote_it(
    conn: AsyncConnection,
):
    """The same argument `fetch` makes, and here it is load-bearing sooner.

    The question the model is answering was written to `message` earlier in this
    very transaction. A second connection would make the thread the model is in
    partially invisible to a read about that thread -- and the missing row would be
    the newest one, which is the one a follow-up is most likely to be about.
    """
    conversation_id = await a_thread(
        conn, ("user", "what is bitcoin at?"), ("assistant", "BTCUSDT is at 61250.10")
    )
    ts = turn_store(conn, conversation_id=conversation_id)

    retrieved = await ts.fetch_message(2)

    assert retrieved is not None
    assert retrieved.ref == "m2"
    assert retrieved.role == "assistant"
    assert retrieved.content == "BTCUSDT is at 61250.10"
    assert await ts.message_refs() == ("m1", "m2")


async def test_a_seq_this_thread_does_not_have_reads_nothing(conn: AsyncConnection):
    conversation_id = await a_thread(conn, ("user", "hello"))
    ts = turn_store(conn, conversation_id=conversation_id)

    assert await ts.fetch_message(9) is None


async def test_a_turn_with_no_conversation_has_no_messages(conn: AsyncConnection):
    """`report_narrative` and `enrich_alert_narrative` open no `conversation` row.

    `None` is the honest answer for them rather than a missing argument to fill in,
    and the tool turns the empty tuple into a sentence saying there is no thread
    here -- not an "available:" that trails off.
    """
    ts = turn_store(conn)

    assert await ts.fetch_message(1) is None
    assert await ts.message_refs() == ()


async def test_another_users_thread_is_unreachable(conn: AsyncConnection):
    """Defence in depth, and here the depth is doing more than mirroring `fetch`.

    `fetch` is authorized by the run id being one this store opened. A message seq
    is not that -- it arrives from *model output* -- so the scope has to be in the
    `WHERE` clause. It cannot be the wrong thread either, since `seq` is unique only
    within a conversation, but a ref that read across users on a mis-set
    `conversation_id` would be the one failure this join exists to make impossible.
    """
    cur = await conn.execute(
        "INSERT INTO app_user (id, email, password_hash, base_currency, timezone) "
        "VALUES (2, 'other-thread@example.com', 'x', 'USD', 'UTC') RETURNING id",
    )
    other_user = (await cur.fetchone())["id"]
    conversation_id = await a_thread(conn, ("user", "their question"), user_id=other_user)

    intruder = turn_store(conn, conversation_id=conversation_id)

    assert await intruder.fetch_message(1) is None
    assert await intruder.message_refs() == ()
    # And the owner can read exactly the same row, so the refusal above is the join
    # and not an empty thread.
    owner = turn_store(conn, user_id=other_user, conversation_id=conversation_id)
    assert (await owner.fetch_message(1)) is not None


async def test_every_role_is_readable_including_one_history_leaves_out(
    conn: AsyncConnection,
):
    """`history_for` and `fetch_message` answer different questions.

    The first builds a conversation a provider will accept, so it drops a question
    whose turn published nothing. The second hands back what is at a ref. If it
    filtered the same way, a ref would exist in the summary block and resolve to
    nothing -- the one answer a retrieval must never give.
    """
    conversation_id = await a_thread(
        conn,
        ("user", "answered"),
        ("assistant", "the answer"),
        ("user", "withheld -- this turn published nothing"),
    )
    ts = turn_store(conn, conversation_id=conversation_id)

    history = await conversations.history_for(conn, conversation_id=conversation_id)

    assert [message["_seq"] for message in history] == [1, 2]
    retrieved = await ts.fetch_message(3)
    assert retrieved is not None
    assert retrieved.content.startswith("withheld")
