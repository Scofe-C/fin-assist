"""Continuing a thread, over HTTP, against real Postgres and Redis.

Chat was single-turn until Unit 45, and the parts that make multi-turn correct are all
things a unit test cannot see: that the second turn's prompt really carries the first
turn's messages, that a thread belonging to somebody else answers nothing, and that a
refusal costs no `agent_run` row. Every one of those is a claim about SQL or about the
order two things happen in.

Replay regime A supplies the model, so this is deterministic and free -- and the model
being a recording is what lets the test read the **prompt it was sent** rather than
guessing from the answer whether history arrived.

The endpoint commits, so `high_water` / `cleanup` from `test_chat_sse.py` cannot be
reused as a fixture across modules; this file takes its own marks the same way.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse, urlunparse

import httpx
import psycopg
import pytest
import pytest_asyncio
from psycopg.rows import dict_row
from redis.asyncio import Redis

from app.agent.llm.base import ToolCall
from app.agent.llm.replay import RecordedTurn, ReplayLLMClient
from app.api import main as api_main
from app.api.deps import TOKEN_HEADER, llm_client
from app.domain import threads
from app.domain.ticks import Tick
from app.settings import get_settings
from app.store import lastprice
from app.store import preferences as pref_store
from app.store.db import close_pool, open_pool
from app.store.redis import close_client, open_client
from tests.contract.conftest import target_redis_url, target_url

pytestmark = pytest.mark.asyncio

TOKEN = "contract-internal-token"
HEADERS = {TOKEN_HEADER: TOKEN}
DEMO_USER = 1
# This module's own, distinct from every other contract suite's, so two rollbacks are
# not the only thing keeping them apart.
OTHER_USER = 908
BTC = 2
PRICE = Decimal("61250.10")

# Two turns' worth of recorded model output. Each turn is one tool round then prose,
# because a turn that called no tool would leave nothing for the verifier to pass the
# citation against and the answer would be withheld -- which is a different test.
def turn(text: str) -> list[RecordedTurn]:
    return [
        RecordedTurn(tool_calls=(ToolCall("c1", "get_quote", {"symbols": ["BTCUSDT"]}),)),
        RecordedTurn(text=text),
    ]


FIRST = turn("BTCUSDT is at $61250.1[t1:quotes.0.price].")
SECOND = turn("It has not moved: still $61250.1[t1:quotes.0.price].")


def scratch_redis_url() -> str:
    parsed = urlparse(target_redis_url())
    return urlunparse(parsed._replace(path="/15"))


async def fresh() -> psycopg.AsyncConnection:
    return await psycopg.AsyncConnection.connect(
        target_url(), row_factory=dict_row, autocommit=True
    )


async def high_water() -> dict[str, int]:
    conn = await fresh()
    try:
        marks = {}
        for table in ("agent_run", "conversation", "message", "app_user"):
            cur = await conn.execute(f"SELECT coalesce(max(id), 0) AS m FROM {table}")
            row = await cur.fetchone()
            marks[table] = row["m"]
        return marks
    finally:
        await conn.close()


async def cleanup(marks: dict[str, int]) -> None:
    """Delete above the marks, children first.

    `conversation` is deleted last and by id, which is enough here because every
    thread this module touches it also created. A test that *resumed* a
    pre-existing conversation would leave that row behind -- worth knowing, because
    the whole point of this module is that a conversation can now outlive a request.
    """
    conn = await fresh()
    try:
        await conn.execute(
            "DELETE FROM agent_tool_call WHERE agent_run_id > %s", (marks["agent_run"],)
        )
        await conn.execute("DELETE FROM message WHERE id > %s", (marks["message"],))
        await conn.execute("DELETE FROM agent_run WHERE id > %s", (marks["agent_run"],))
        await conn.execute(
            "DELETE FROM conversation WHERE id > %s", (marks["conversation"],)
        )
        # `OTHER_USER` is a fixed id rather than a fresh one, so it is not above the
        # mark and needs naming. Its conversation goes first: the FK points that way.
        await conn.execute("DELETE FROM message WHERE conversation_id IN "
                           "(SELECT id FROM conversation WHERE user_id = %s)", (OTHER_USER,))
        await conn.execute("DELETE FROM conversation WHERE user_id = %s", (OTHER_USER,))
        await conn.execute("DELETE FROM app_user WHERE id > %s", (marks["app_user"],))
        await conn.execute("DELETE FROM app_user WHERE id = %s", (OTHER_USER,))
    finally:
        await conn.close()


@pytest_asyncio.fixture
async def api(
    monkeypatch: pytest.MonkeyPatch, redis_client: Redis
) -> AsyncIterator[httpx.AsyncClient]:
    monkeypatch.setenv("DATABASE_URL", target_url())
    monkeypatch.setenv("REDIS_URL", scratch_redis_url())
    monkeypatch.setenv("INTERNAL_API_TOKEN", TOKEN)
    get_settings.cache_clear()

    marks = await high_water()
    await open_pool()
    await open_client()
    api_main.app.state.chat_turns = set()
    # A test that never calls use_model must still not build the real client.
    use_model([])

    transport = httpx.ASGITransport(app=api_main.app)
    client = httpx.AsyncClient(transport=transport, base_url="http://api", timeout=30.0)
    try:
        yield client
    finally:
        await client.aclose()
        api_main.app.dependency_overrides.pop(llm_client, None)
        await close_client()
        await close_pool()
        get_settings.cache_clear()
        await cleanup(marks)


async def seed_price(client: Redis) -> None:
    stored = await lastprice.put(
        client,
        Tick(instrument_id=BTC, price=PRICE, as_of=datetime.now(UTC), src="test"),
        300,
    )
    assert stored, "the CAS refused the tick; the test's timestamps are not increasing"


def use_model(turns: list[RecordedTurn]) -> ReplayLLMClient:
    """Override the model and hand the client back, so a test can read its requests."""
    replay = ReplayLLMClient(turns)
    api_main.app.dependency_overrides[llm_client] = lambda: replay
    return replay


def frames(body: str) -> list[tuple[str, dict[str, Any]]]:
    import json

    out: list[tuple[str, dict[str, Any]]] = []
    for block in body.split("\n\n"):
        lines = [ln for ln in block.split("\n") if ln and not ln.startswith(":")]
        if not lines:
            continue
        event = next(ln.removeprefix("event: ") for ln in lines if ln.startswith("event: "))
        data = next(ln.removeprefix("data: ") for ln in lines if ln.startswith("data: "))
        out.append((event, json.loads(data)))
    return out


async def ask(
    api: httpx.AsyncClient, question: str, *, thread: int | None = None
) -> httpx.Response:
    body: dict[str, Any] = {"question": question}
    if thread is not None:
        body["conversation_id"] = str(thread)
    return await api.post("/v1/chat", json=body, headers=HEADERS)


def answer_of(response: httpx.Response) -> dict[str, Any]:
    return next(p for e, p in frames(response.text) if e in ("answer", "error"))


# -- the id's round trip -----------------------------------------------------


async def test_the_thread_id_arrives_at_the_top_of_the_stream_and_at_the_end(
    api: httpx.AsyncClient, redis_client: Redis
):
    """Two paths for one id, and they are not redundant.

    `run_started` fires after the commit that makes the row durable, which is the only
    moment a client whose stream dies mid-turn could learn its thread. The terminal
    frame carries it too because `GET /v1/chat/runs/{id}` returns the same object, so a
    reconnect recovers the thread as well as the answer.

    Also asserted: **every** progress frame carries it, not only `run_started`. A key
    that appears on one kind is a key every consumer has to branch on.
    """
    await seed_price(redis_client)
    use_model(FIRST)

    response = await ask(api, "how is BTC")
    assert response.status_code == 200

    progress = [p for e, p in frames(response.text) if e == "progress"]
    ids = {p["conversation_id"] for p in progress}
    assert len(ids) == 1, "one thread for the whole stream"
    (thread_id,) = ids
    assert isinstance(thread_id, int)

    assert answer_of(response)["conversation_id"] == thread_id


async def test_a_reconnect_recovers_the_thread_and_not_only_the_answer(
    api: httpx.AsyncClient, redis_client: Redis
):
    """Without this, a client that lost the stream asks its next question in a new
    conversation and only the reader knows the two were related."""
    await seed_price(redis_client)
    use_model(FIRST)

    streamed = answer_of(await ask(api, "how is BTC"))
    fetched = await api.get(f"/v1/chat/runs/{streamed['run_id']}", headers=HEADERS)

    assert fetched.status_code == 200
    assert fetched.json()["conversation_id"] == streamed["conversation_id"]


# -- the second turn ---------------------------------------------------------


async def test_the_second_turn_is_sent_the_first_turn_and_lands_in_one_thread(
    api: httpx.AsyncClient, redis_client: Redis
):
    """The unit, asserted on the **prompt** rather than on the answer.

    Reading the recorded client's own request is the only way to see that history
    arrived: an answer that happens to mention BTC proves nothing, because the model is
    a recording and would have said the same thing with an empty context.

    Four messages in one conversation with contiguous `seq`, which is the other half --
    `next_seq` deriving from the table rather than a hard-coded 1 and 2.
    """
    await seed_price(redis_client)
    use_model(FIRST)
    first = answer_of(await ask(api, "how is BTC"))
    thread_id = first["conversation_id"]

    replay = use_model(SECOND)
    second = answer_of(await ask(api, "and now?", thread=thread_id))
    assert second["status"] == "answered", second.get("reason")
    assert second["conversation_id"] == thread_id

    # The prompt the second turn actually sent.
    sent = replay.requests[0]["messages"]
    roles = [m["role"] for m in sent]
    assert roles[:2] == ["user", "assistant"], (
        f"the second turn's prompt did not carry the first turn: {roles}"
    )
    assert sent[0]["content"] == "how is BTC"
    # Raw, markers included: `message` is the conversation as it happened, and the
    # display path strips once on the way out rather than on the way back in.
    assert "[t1:quotes.0.price]" in sent[1]["content"]
    assert sent[-1]["content"] == "and now?"

    conn = await fresh()
    try:
        cur = await conn.execute(
            "SELECT seq, role FROM message WHERE conversation_id = %s ORDER BY seq",
            (thread_id,),
        )
        rows = await cur.fetchall()
    finally:
        await conn.close()

    assert [(r["seq"], r["role"]) for r in rows] == [
        (1, "user"),
        (2, "assistant"),
        (3, "user"),
        (4, "assistant"),
    ]


async def test_a_turn_with_no_thread_id_opens_its_own(
    api: httpx.AsyncClient, redis_client: Redis
):
    """The body that every existing client sends still works, and still starts fresh.

    Two questions with no id are two conversations, which is what makes the id the
    whole of the continuity: nothing infers a thread from recency or from a session.
    """
    await seed_price(redis_client)
    use_model(FIRST)
    one = answer_of(await ask(api, "how is BTC"))
    use_model(FIRST)
    two = answer_of(await ask(api, "how is BTC again"))

    assert one["conversation_id"] != two["conversation_id"]


async def test_the_thread_records_what_it_was_opened_under(
    api: httpx.AsyncClient, redis_client: Redis
):
    """Migration 028's column and the one beside it, which had no writer since 007."""
    await seed_price(redis_client)
    use_model(FIRST)
    thread_id = answer_of(await ask(api, "how is BTC"))["conversation_id"]

    conn = await fresh()
    try:
        cur = await conn.execute(
            "SELECT toolset_version, skillset_version, created_at, updated_at "
            "FROM conversation WHERE id = %s",
            (thread_id,),
        )
        row = await cur.fetchone()
    finally:
        await conn.close()

    assert row["toolset_version"], "a thread with no recorded toolset can never resume"
    assert row["skillset_version"]
    # `touch` ran. Without it this column permanently equals `created_at` on a reused
    # thread and says, in a column named for the opposite, that nothing has happened.
    assert row["updated_at"] >= row["created_at"]


async def test_a_preference_changed_mid_thread_does_not_reach_the_second_turn(
    api: httpx.AsyncClient, redis_client: Redis
):
    """The claim `conversation.preference_snapshot` has existed for, finally observable.

    ARCHITECTURE section 6 says the preference snapshot is frozen within a thread, and
    `open_thread` reads it back out of the column rather than reusing what it just wrote
    so that the freeze is a property of the data. README and DEPENDENCIES both recorded
    the same caveat: a single-turn thread **cannot observe** that it is frozen, because
    there is no second turn to observe it from.

    There is one now. So: open a thread, move an active preference through the ordinary
    write path, take a second turn, and read the *system blocks the model was sent*. The
    assertion is on the prompt rather than on the answer, because a recorded model would
    say the same thing either way.

    Block 04's own wording for the cost of this design: "a preference changed mid
    conversation will not be used by this conversation". That is what is being asserted,
    not worked around.
    """
    await seed_price(redis_client)
    conn = await fresh()
    try:
        # What web-api and worker do at startup, which ASGITransport does not run.
        await pref_store.ensure_defaults(conn, user_id=DEMO_USER)
    finally:
        await conn.close()

    use_model(FIRST)
    thread_id = answer_of(await ask(api, "how is BTC"))["conversation_id"]

    conn = await fresh()
    try:
        cur = await conn.execute(
            "SELECT pref_value FROM user_preference "
            "WHERE user_id = %s AND pref_key = 'risk_tolerance' AND status = 'active'",
            (DEMO_USER,),
        )
        before = (await cur.fetchone())["pref_value"]
    finally:
        await conn.close()

    # A value that is genuinely different, or the test asserts nothing.
    moved = 60 if before != 60 else 35
    written = await api.put(
        "/v1/preferences/risk_tolerance", json={"value": str(moved)}, headers=HEADERS
    )
    assert written.status_code == 200, written.text
    # `updated`, not `written`: `WRITE_OUTCOMES` distinguishes a first value from a
    # replacement, and the seeded user already has one. Asserting the specific member
    # rather than "not unchanged", because `unchanged` writes nothing at all and would
    # make the rest of this test vacuous.
    assert written.json()["outcome"] == "updated", written.json()

    try:
        replay = use_model(SECOND)
        second = answer_of(await ask(api, "and now?", thread=thread_id))
        assert second["status"] == "answered", second.get("reason")

        system = json.dumps(replay.requests[0]["system"])
        assert f"risk_tolerance: {before}%" in system, (
            "the second turn was not answered under the preferences turn one froze; "
            "the snapshot is being read live"
        )
        assert f"risk_tolerance: {moved}%" not in system, (
            f"a preference changed mid-thread reached the prompt: {moved!r} is in "
            "segment [5], which is inside the cached prefix"
        )

        # And a *new* thread does see it, or the freeze would be indistinguishable from
        # the write not having happened.
        fresh_replay = use_model(FIRST)
        answer_of(await ask(api, "starting over"))
        assert f"risk_tolerance: {moved}%" in json.dumps(
            fresh_replay.requests[0]["system"]
        )
    finally:
        # Put it back: this is the seeded user's own row and the write path supersedes
        # rather than updates, so the test's row has to be removed and the old one
        # reinstated by writing it again.
        restore = await api.put(
            "/v1/preferences/risk_tolerance", json={"value": str(before)}, headers=HEADERS
        )
        assert restore.status_code == 200, restore.text


# -- the refusals, and what they must not cost -------------------------------


async def runs_and_messages() -> tuple[int, int]:
    conn = await fresh()
    try:
        cur = await conn.execute("SELECT count(*) AS n FROM agent_run")
        runs = (await cur.fetchone())["n"]
        cur = await conn.execute("SELECT count(*) AS n FROM message")
        messages = (await cur.fetchone())["n"]
        return runs, messages
    finally:
        await conn.close()


async def test_a_thread_that_is_not_this_callers_is_a_404_that_spends_nothing(
    api: httpx.AsyncClient, redis_client: Redis
):
    """A surrogate id in a body is the one shape that can point at another row while
    looking ordinary, and `thread_for` carrying the owner in its `WHERE` is what stops
    it. Not a 403 and not a 200 with a token: the same answer
    `GET /v1/chat/runs/{run_id}` gives for an id that names nothing readable.

    **Nothing is spent**, and that is the second half. `report_narrative` refuses ahead
    of `build_client` for the reason stated there -- a run opened is data prepared to be
    sent -- and the same assertion shape applies: no `agent_run` row and no `message`
    row appear.
    """
    await seed_price(redis_client)
    conn = await fresh()
    try:
        # An explicit id: `app_user.id` is a plain `int` with no sequence, which every
        # other contract module works around the same way. 908 is this module's, so two
        # suites' cleanups are not the only thing keeping them apart.
        await conn.execute(
            "INSERT INTO app_user (id, email, password_hash, base_currency, timezone) "
            "VALUES (%s, 'thread-contract-other@localhost', '!', 'USD', 'UTC') "
            "ON CONFLICT (id) DO NOTHING",
            (OTHER_USER,),
        )
        other_user = OTHER_USER
        cur = await conn.execute(
            "INSERT INTO conversation (user_id, toolset_version, skillset_version) "
            "VALUES (%s, 'x', 'y') RETURNING id",
            (other_user,),
        )
        foreign = (await cur.fetchone())["id"]
    finally:
        await conn.close()

    use_model(FIRST)
    before = await runs_and_messages()
    response = await ask(api, "how is BTC", thread=foreign)

    assert response.status_code == 404
    assert threads.UNKNOWN_THREAD in response.json()["detail"]
    assert await runs_and_messages() == before, "a refused resume opened a run"


async def test_a_thread_that_does_not_exist_reads_the_same_as_one_that_is_not_yours(
    api: httpx.AsyncClient, redis_client: Redis
):
    """One answer to two situations, deliberately. Telling them apart would confirm
    the existence of a thread the caller may not see."""
    await seed_price(redis_client)
    use_model(FIRST)

    response = await ask(api, "how is BTC", thread=2_000_000_000)

    assert response.status_code == 404
    assert threads.UNKNOWN_THREAD in response.json()["detail"]


async def test_a_full_thread_is_a_409_naming_the_cap_and_not_compaction(
    api: httpx.AsyncClient, redis_client: Redis
):
    """The sentence this cap exists to make possible.

    Without it the turn would run, assemble an oversized prompt, find nothing to clear
    -- layer 1 cannot touch loaded history -- and end `budget_exceeded` with a reason
    about compaction, before any model call and with no answer. So the assertion is as
    much about what the message does *not* say as about the status.
    """
    await seed_price(redis_client)
    conn = await fresh()
    try:
        cur = await conn.execute(
            "SELECT toolset_version, skillset_version FROM conversation "
            "WHERE user_id = %s ORDER BY id DESC LIMIT 1",
            (DEMO_USER,),
        )
        # Nothing to copy from on a fresh database, so open one the way the app does.
        row = await cur.fetchone()
        cur = await conn.execute(
            "INSERT INTO conversation (user_id, toolset_version, skillset_version) "
            "VALUES (%s, %s, %s) RETURNING id",
            (
                DEMO_USER,
                None if row is None else row["toolset_version"],
                None if row is None else row["skillset_version"],
            ),
        )
        full = (await cur.fetchone())["id"]
        for seq in range(1, threads.MAX_TURNS + 1):
            await conn.execute(
                "INSERT INTO message (conversation_id, seq, role, content) "
                "VALUES (%s, %s, 'user', 'q')",
                (full, seq),
            )
    finally:
        await conn.close()

    use_model(FIRST)
    before = await runs_and_messages()
    response = await ask(api, "one more", thread=full)

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert threads.THREAD_FULL in detail
    assert str(threads.MAX_TURNS) in detail
    assert "compact" not in detail.lower(), (
        "the cap exists so this path does not report a compaction problem"
    )
    assert await runs_and_messages() == before


async def test_a_thread_opened_under_another_build_is_a_409(
    api: httpx.AsyncClient, redis_client: Redis
):
    """Block 04's hard constraint: a new tool takes effect for new threads only. A
    running process cannot hold an older registry, so the honest reading is that turn
    seven does not happen on this thread."""
    await seed_price(redis_client)
    use_model(FIRST)
    thread_id = answer_of(await ask(api, "how is BTC"))["conversation_id"]

    conn = await fresh()
    try:
        await conn.execute(
            "UPDATE conversation SET toolset_version = 'toolset@from-a-past-deploy' "
            "WHERE id = %s",
            (thread_id,),
        )
    finally:
        await conn.close()

    use_model(SECOND)
    before = await runs_and_messages()
    response = await ask(api, "and now?", thread=thread_id)

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert threads.TOOLSET_MOVED in detail
    assert "toolset" in detail
    assert await runs_and_messages() == before


async def test_a_thread_with_no_recorded_build_refuses_rather_than_matching(
    api: httpx.AsyncClient, redis_client: Redis
):
    """The NULL case, which is every row written before migration 028.

    A comparison that let NULL pass would let exactly those threads -- the ones whose
    build nobody recorded -- resume under any toolset at all. Missing is not zero,
    applied to a resume check.
    """
    await seed_price(redis_client)
    use_model(FIRST)
    thread_id = answer_of(await ask(api, "how is BTC"))["conversation_id"]

    conn = await fresh()
    try:
        await conn.execute(
            "UPDATE conversation SET toolset_version = NULL, skillset_version = NULL "
            "WHERE id = %s",
            (thread_id,),
        )
    finally:
        await conn.close()

    use_model(SECOND)
    response = await ask(api, "and now?", thread=thread_id)

    assert response.status_code == 409
    assert threads.TOOLSET_MOVED in response.json()["detail"]


# -- what history is, and is not --------------------------------------------


async def test_a_question_nobody_answered_is_not_in_the_history(
    api: httpx.AsyncClient, redis_client: Redis
):
    """The one decision `history_for` makes, and the shape it exists to avoid.

    A turn whose prose is withheld writes no `assistant` row, so its question sits in
    `message` with nothing after it. Sending it as history would put two adjacent `user`
    roles in front of the provider -- a shape some reject outright -- and would present a
    question as part of a conversation when nothing was said back.

    The row stays in the table, which is the point of append-only, and it still counts
    toward the cap: a question that cost a turn cost a turn.

    ## Three turns, because two cannot tell the two predicates apart

    An earlier version of this test inserted the orphan question and then asked once,
    and it passed under `reply.seq > message.seq` as well as under
    `reply.seq = message.seq + 1` -- the orphan was the **last** row, so no later
    assistant row existed under either rule and both excluded it. The state the strict
    form exists for is an unanswered turn in the **middle**:

        1 user   2 assistant   3 user (withheld)   4 user   5 assistant

    where "some later assistant row exists" keeps row 3 and hands the provider adjacent
    `user` roles at 3 and 4. So the test asks a third time, which is what puts rows 4
    and 5 after the orphan and makes the difference observable.
    """
    await seed_price(redis_client)
    use_model(FIRST)
    thread_id = answer_of(await ask(api, "how is BTC"))["conversation_id"]

    # A question with no reply, written the way a withheld turn leaves one.
    conn = await fresh()
    try:
        await conn.execute(
            "INSERT INTO message (conversation_id, seq, role, content) "
            "VALUES (%s, 3, 'user', 'a question that was never answered')",
            (thread_id,),
        )
    finally:
        await conn.close()

    # Turn two, which lands at seq 4 and 5 -- putting an answered pair *after* the
    # orphan and leaving it in the middle.
    use_model(SECOND)
    assert answer_of(await ask(api, "and now?", thread=thread_id))["status"] == "answered"

    # Turn three is the one that reads the history containing the buried orphan.
    replay = use_model(SECOND)
    assert answer_of(await ask(api, "once more?", thread=thread_id))["status"] == "answered"

    sent = replay.requests[0]["messages"]
    contents = [m["content"] for m in sent]
    assert "a question that was never answered" not in contents, (
        "an unanswered question in the middle of a thread reached the prompt; the "
        f"history predicate is reading loosely. Got {contents}"
    )
    # And the roles alternate, which is the property the exclusion is for -- asserted
    # over the whole prompt including the current message.
    roles = [m["role"] for m in sent]
    assert roles == ["user", "assistant", "user", "assistant", "user"], roles


async def test_history_is_not_a_whitelist_for_verification(
    api: httpx.AsyncClient, redis_client: Redis
):
    """The sharpest property multi-turn brings, and it holds by construction.

    `verify_answer` builds its receipts from **this turn's** transcript. So a figure the
    assistant stated on turn one does not license repeating it on turn two: that number
    has no `as_of` any more, and quoting it back is the same failure "summaries never
    restate specific numbers" is about, arriving through history instead of through a
    summary.

    The test is what makes it a property rather than an accident. The second turn calls
    no tool and states the first turn's price, so the only thing that could pass it is a
    whitelist that had grown to include history.
    """
    await seed_price(redis_client)
    use_model(FIRST)
    thread_id = answer_of(await ask(api, "how is BTC"))["conversation_id"]

    # No tool round: prose only, repeating a figure that is in the history and in no
    # transcript. Two identical turns, because the loop is allowed one repair.
    parroted = "Still $61250.1, as I said."
    use_model([RecordedTurn(text=parroted), RecordedTurn(text=parroted)])
    second = answer_of(await ask(api, "remind me?", thread=thread_id))

    assert second["status"] == "withheld", (
        "a number from an earlier turn was published without a tool behind it; "
        f"verification is reading history as a source. Got {second}"
    )
    assert second["text"] is None
    assert second["verification"] == "failed"


async def test_one_proposal_per_conversation_fires_on_a_real_second_turn(
    api: httpx.AsyncClient, redis_client: Redis
):
    """`store/preferences.propose`'s `conversation_capped` branch, live for the first time.

    Its own docstring called itself "inert in this build -- `api/v1/chat.py` opens a
    thread per request, so one conversation is one turn". The contract test that covered
    it had to hand-build two messages in one conversation, a state its docstring said
    production never produces. Production produces it now, and this is the same claim
    asserted through the endpoint instead of around it.

    Same shape as Unit 31 watching the skill gate fire: a defence written correctly
    against a case that could not happen, and the unit that makes the case happen is
    where it is finally observed.

    ## The two markers name **different** keys, and that is the whole of the test

    The first draft used `exclusions` twice, and it passed with `conversation_capped`
    deleted -- because `ON CONFLICT (user_id, pref_key) WHERE status = 'proposed'`
    already permits one unresolved proposal *per key*, so the second one came back
    `locked` and the count was still one. The test asserted an outcome two different
    mechanisms produce, which is the shape it exists to catch one layer down.

    Two keys, and the index cannot be what refuses the second.

    ## Both markers have to be able to reach `propose` at all

    Two things refuse a marker before the store sees it, and each of them made an
    earlier draft of this test pass while proving nothing. `pref_annotation` refuses
    `+=` on a key whose kind is not `list` -- so `goals+=` is `bad_operator` and never
    arrives. And `propose` answers `no_change` when the *merged* value equals the
    active one, so a value the seeded user already holds proposes nothing.

    So: `exclusions+=` with an item that is not in `["Defense", "tobacco", "coal"]`,
    and `report_focus=` with a choice that is not the stored `risk`. Both grammatical,
    both a real change, different keys.
    """
    await seed_price(redis_client)
    marker = (
        '[pref:exclusions+="gambling" | strength=stated '
        '| quote="I do not want to touch gambling stocks"]'
    )
    second_marker = (
        '[pref:report_focus="allocation" | strength=stated '
        '| quote="I care most about allocation"]'
    )

    use_model(turn(f"Noted. $61250.1[t1:quotes.0.price]. {marker}"))
    first = answer_of(await ask(api, "I do not want to touch gambling stocks"))
    thread_id = first["conversation_id"]
    assert first["status"] == "answered", first.get("reason")

    use_model(turn(f"Noted. $61250.1[t1:quotes.0.price]. {second_marker}"))
    second = answer_of(await ask(api, "I care most about allocation", thread=thread_id))
    assert second["status"] == "answered", second.get("reason")

    conn = await fresh()
    try:
        cur = await conn.execute(
            """
            SELECT p.pref_key, p.evidence_quote
              FROM user_preference p
              JOIN message m ON m.id = p.evidence_message_id
             WHERE m.conversation_id = %s AND p.source = 'chat'
            """,
            (thread_id,),
        )
        proposals = await cur.fetchall()
        await conn.execute(
            "DELETE FROM user_preference WHERE evidence_message_id IN "
            "(SELECT id FROM message WHERE conversation_id = %s)",
            (thread_id,),
        )
    finally:
        await conn.close()

    assert len(proposals) == 1, (
        "a second turn proposed a second preference in one conversation; "
        f"`conversation_capped` did not fire. Got {proposals}"
    )
    assert proposals[0]["pref_key"] == "exclusions", (
        "the second proposal is the one that should have been refused, and it names a "
        "different key -- so the partial unique index cannot be what stopped it"
    )
    assert proposals[0]["evidence_quote"] == "I do not want to touch gambling stocks", (
        "the first thing heard is the one kept, because it is the one that may already "
        "have been rendered and seen"
    )


# -- the shapes a body may not have -----------------------------------------


async def test_a_body_field_nobody_declared_is_refused_rather_than_dropped(
    api: httpx.AsyncClient, redis_client: Redis
):
    """`extra="forbid"`, and the field chosen is the one that matters.

    A silently dropped `user_id` would be the free-tier boundary removed by a request
    that looked like it worked. 422 is the answer, and it is FastAPI's rather than a
    token, because this is a claim about wire shape and not about thread rules.
    """
    response = await api.post(
        "/v1/chat",
        json={"question": "how is BTC", "user_id": 2},
        headers=HEADERS,
    )
    assert response.status_code == 422


async def test_a_thread_id_that_is_not_a_number_is_refused_before_any_read(
    api: httpx.AsyncClient, redis_client: Redis
):
    """The pattern's own bound. A broken client rather than a rule about threads, so
    it is a 422 and not the 404 an unreadable id gets -- the same split the account
    name's two bounds draw one layer up."""
    for bad in ("abc", "-1", "1.5", "", "9" * 20):
        response = await api.post(
            "/v1/chat",
            json={"question": "how is BTC", "conversation_id": bad},
            headers=HEADERS,
        )
        assert response.status_code == 422, bad


# -- reading an earlier message back, over HTTP ------------------------------
#
# Compaction layer 3's other half reaches a user through exactly one line:
# `conversation_id=conversation_id` where `api/v1/chat.py` builds the store. If
# that line said `None`, every unit test and every contract test in the repo would
# still pass and every `m` ref in production would answer "no earlier
# conversation". That is Unit 46's button-behind-an-impossible-condition, and this
# is the assertion that makes it impossible to lose.


def retrieving(ref: str, text: str) -> list[RecordedTurn]:
    """A turn that reads a message back and then answers. No quote, on purpose.

    The answer cites the quote it *did* fetch rather than repeating a figure out of
    the retrieved prose, because a figure out of prose is exactly what
    `numeric_verify` refuses -- `harvest` admits a whole-numeric leaf and nothing
    else, so a price inside a sentence never reaches the whitelist. Quoting it here
    would have this test fail for the right reason in the wrong place.
    """
    return [
        RecordedTurn(tool_calls=(ToolCall("c1", "get_quote", {"symbols": ["BTCUSDT"]}),)),
        RecordedTurn(tool_calls=(ToolCall("c2", "context_retrieve", {"ref": ref}),)),
        RecordedTurn(text=text),
    ]


async def test_a_second_turn_can_read_the_first_turns_message_back(
    api: httpx.AsyncClient, redis_client: Redis
):
    """The `m` ref resolves over HTTP, against the thread the question is in.

    Asserted on the **tool result** rather than on the answer, for the reason the
    history test gives one section up: the model is a recording and would have said
    the same thing with an empty context. `agent_tool_call.result` is what the
    retrieval really returned.
    """
    await seed_price(redis_client)
    use_model(FIRST)
    first = answer_of(await ask(api, "how is BTC"))
    thread_id = first["conversation_id"]

    use_model(retrieving("m1", "You asked how BTC was doing."))
    second = answer_of(await ask(api, "what did I ask you first?", thread=thread_id))
    assert second["status"] == "answered", second.get("reason")

    conn = await fresh()
    try:
        cur = await conn.execute(
            """
            SELECT c.result
              FROM agent_tool_call c
              JOIN agent_run r ON r.id = c.agent_run_id
             WHERE c.tool_name = 'context_retrieve' AND r.id = (
                     SELECT max(id) FROM agent_run WHERE user_id = %s)
            """,
            (DEMO_USER,),
        )
        row = await cur.fetchone()
    finally:
        await conn.close()

    assert row is not None, "the retrieval never happened"
    assert row["result"]["ref"] == "m1"
    assert row["result"]["role"] == "user"
    assert row["result"]["content"] == "how is BTC"
    # Prose, not data, and the payload says so -- the model is told before it is
    # refused rather than after.
    assert row["result"]["is_evidence"] is False


async def test_a_message_ref_naming_another_callers_thread_reads_nothing(
    api: httpx.AsyncClient, redis_client: Redis
):
    """The scope is the conversation the question is in, and only that one.

    A ref arrives from model output, so this is the one place a wrong ref is not
    hypothetical. It cannot cross a thread in the first place -- `seq` is unique
    only within a conversation -- and the tool refuses with the refs that *do*
    resolve rather than returning an empty result the model would read as "there is
    nothing there".
    """
    await seed_price(redis_client)
    use_model(FIRST)
    first = answer_of(await ask(api, "how is BTC"))
    thread_id = first["conversation_id"]

    # This thread has m1 and m2 from the first turn plus m3, the question below.
    # m9 is nobody's.
    use_model(retrieving("m9", "I could not find that."))
    second = answer_of(await ask(api, "read message nine back", thread=thread_id))
    assert second["status"] == "answered", second.get("reason")

    conn = await fresh()
    try:
        cur = await conn.execute(
            """
            SELECT c.error
              FROM agent_tool_call c
              JOIN agent_run r ON r.id = c.agent_run_id
             WHERE c.tool_name = 'context_retrieve' AND r.id = (
                     SELECT max(id) FROM agent_run WHERE user_id = %s)
            """,
            (DEMO_USER,),
        )
        row = await cur.fetchone()
    finally:
        await conn.close()

    assert row is not None
    assert "no message m9" in row["error"]
    assert "m1, m2, m3" in row["error"]
