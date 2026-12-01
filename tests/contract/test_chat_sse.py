"""The chat endpoint end to end: real app, real Postgres, real Redis, no model.

Replay regime A supplies the model, so this is deterministic and costs nothing --
and it is the only tier that can see the things a unit test cannot: that the SQL
runs, that `agent_tool_call.seq` and the `[t1:...]` grammar are the same number,
that a commit happened, and that a client which lost the stream reads back exactly
what it would have been streamed.

Two of these tests drive `_run_chat` directly rather than over HTTP. They are about
what survives when nobody is listening -- a disconnect and a shutdown -- and going
through the transport would only add a way for the test to be about the transport.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import suppress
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

from app.agent.budget import Usage
from app.agent.llm.base import Completion, LLMClient, ToolCall
from app.agent.llm.replay import RecordedTurn, ReplayLLMClient
from app.api import main as api_main
from app.api.deps import TOKEN_HEADER, llm_client
from app.api.v1 import chat as chat_v1
from app.domain.ticks import Tick
from app.settings import get_settings
from app.store import lastprice
from app.store.db import close_pool, open_pool
from app.store.redis import close_client, open_client
from tests.contract.conftest import target_redis_url, target_url

pytestmark = pytest.mark.asyncio

TOKEN = "contract-internal-token"
HEADERS = {TOKEN_HEADER: TOKEN}
BTC = 2
PRICE = Decimal("61250.10")

# One tool round, then an answer that cites the price it was given. The citation
# is what makes the verifier able to pass it, and stripping it is what the answer
# event does.
ANSWERED = [
    RecordedTurn(tool_calls=(ToolCall("c1", "get_quote", {"symbols": ["BTCUSDT"]}),)),
    RecordedTurn(text="BTCUSDT is at $61250.1[t1:quotes.0.price]."),
]
CLEAN_TEXT = "BTCUSDT is at $61250.1."


def scratch_redis_url() -> str:
    """Database 15, the same scratch database the `redis_client` fixture uses.

    The app's own client has to point at it too, or the endpoint would read
    database 0 -- a developer's live last prices -- and find nothing the test put
    there.
    """
    parsed = urlparse(target_redis_url())
    return urlunparse(parsed._replace(path="/15"))


async def seed_price(client: Redis) -> None:
    stored = await lastprice.put(
        client,
        Tick(instrument_id=BTC, price=PRICE, as_of=datetime.now(UTC), src="test"),
        300,
    )
    assert stored, "the CAS refused the tick; the test's timestamps are not increasing"


async def fresh_connection() -> psycopg.AsyncConnection:
    return await psycopg.AsyncConnection.connect(
        target_url(), row_factory=dict_row, autocommit=True
    )


async def high_water() -> dict[str, int]:
    """Ids to clean up above.

    The endpoint commits, so the `conn` fixture's rollback cannot undo it. Deleting
    by id above a mark is narrower than truncating and leaves a developer's own
    rows alone.
    """
    conn = await fresh_connection()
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
    conn = await fresh_connection()
    try:
        # Children first: message and agent_tool_call both reference agent_run.
        await conn.execute(
            "DELETE FROM agent_tool_call WHERE agent_run_id > %s", (marks["agent_run"],)
        )
        await conn.execute("DELETE FROM message WHERE id > %s", (marks["message"],))
        await conn.execute("DELETE FROM agent_run WHERE id > %s", (marks["agent_run"],))
        await conn.execute(
            "DELETE FROM conversation WHERE id > %s", (marks["conversation"],)
        )
        await conn.execute("DELETE FROM app_user WHERE id > %s", (marks["app_user"],))
    finally:
        await conn.close()


@pytest_asyncio.fixture
async def api(
    monkeypatch: pytest.MonkeyPatch, redis_client: Redis
) -> AsyncIterator[httpx.AsyncClient]:
    """The real app, pointed at the test services, with the model replaced.

    `httpx.ASGITransport` does not run the lifespan, so the pool, the Redis client
    and the task set are opened here -- which also makes visible how little the
    endpoint needs beyond them.
    """
    monkeypatch.setenv("DATABASE_URL", target_url())
    monkeypatch.setenv("REDIS_URL", scratch_redis_url())
    monkeypatch.setenv("INTERNAL_API_TOKEN", TOKEN)
    get_settings.cache_clear()

    await open_pool()
    await open_client()
    api_main.app.state.chat_turns = set()
    # A test that never calls use_model must still not build the real client.
    use_model([])
    marks = await high_water()

    transport = httpx.ASGITransport(app=api_main.app)
    client = httpx.AsyncClient(transport=transport, base_url="http://api")
    try:
        yield client
    finally:
        await client.aclose()
        await chat_v1.drain_turns(api_main.app.state, timeout=2)
        api_main.app.dependency_overrides.clear()
        await close_client()
        await close_pool()
        await cleanup(marks)
        get_settings.cache_clear()


def use_model(turns: list[RecordedTurn]) -> None:
    api_main.app.dependency_overrides[llm_client] = lambda: ReplayLLMClient(turns)


def frames(body: str) -> list[tuple[str, dict[str, Any]]]:
    """Parse the stream into (event, payload) pairs, keepalives dropped."""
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


# -- the happy path ----------------------------------------------------------


async def test_a_turn_streams_its_steps_then_exactly_one_answer(
    api: httpx.AsyncClient, redis_client: Redis
):
    await seed_price(redis_client)
    use_model(ANSWERED)

    response = await api.post("/v1/chat", json={"question": "how is BTC"}, headers=HEADERS)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = frames(response.text)
    kinds = [payload.get("kind") for event, payload in events if event == "progress"]
    assert kinds == ["run_started", "tool_call", "tool_result", "verifying"]

    answers = [payload for event, payload in events if event == "answer"]
    assert len(answers) == 1, "the answer is sent once and only once"
    answer = answers[0]
    assert answer["status"] == "answered"
    assert answer["verification"] == "passed"
    # The grammar the verifier reads does not reach a reader.
    assert answer["text"] == CLEAN_TEXT
    assert "[t1:" not in answer["text"]
    assert answer["tool_calls"] == [{"seq": 1, "tool": "get_quote"}]


async def test_the_run_is_on_disk_with_its_transcript_and_its_answer(
    api: httpx.AsyncClient, redis_client: Redis
):
    """The commit, and the two rows that make a reconnect possible. `message` had
    no writer at all before this endpoint existed."""
    await seed_price(redis_client)
    use_model(ANSWERED)

    response = await api.post("/v1/chat", json={"question": "how is BTC"}, headers=HEADERS)
    answer = next(p for e, p in frames(response.text) if e == "answer")
    run_id = answer["run_id"]

    conn = await fresh_connection()
    try:
        cur = await conn.execute(
            "SELECT outcome, verification_passed, annotation_coverage, trace_id "
            "FROM agent_run WHERE id = %s",
            (run_id,),
        )
        run = await cur.fetchone()
        cur = await conn.execute(
            "SELECT seq, tool_name FROM agent_tool_call WHERE agent_run_id = %s ORDER BY seq",
            (run_id,),
        )
        calls = await cur.fetchall()
        cur = await conn.execute(
            "SELECT seq, role, content FROM message WHERE agent_run_id = %s OR "
            "conversation_id = (SELECT conversation_id FROM message WHERE agent_run_id = %s) "
            "ORDER BY seq",
            (run_id, run_id),
        )
        messages = await cur.fetchall()
    finally:
        await conn.close()

    assert run["outcome"] == "completed"
    assert run["verification_passed"] is True
    assert run["trace_id"], "a run with no trace cannot be grepped out of the logs"
    # The ordinal the event announced, the ordinal on the row, and the one `[t1:...]`
    # cited are one number. Only a whole turn crosses all three.
    assert [(c["seq"], c["tool_name"]) for c in calls] == [(1, "get_quote")]
    assert [(m["seq"], m["role"]) for m in messages] == [(1, "user"), (2, "assistant")]
    # Stored raw: `message` is the conversation as it happened, markers included.
    assert "[t1:quotes.0.price]" in messages[1]["content"]


async def test_a_reconnect_reads_back_the_answer_it_would_have_been_streamed(
    api: httpx.AsyncClient, redis_client: Redis
):
    """The reason the endpoint exists: a run cost a model call, so a lost stream is
    answered from the database rather than by running it again."""
    await seed_price(redis_client)
    use_model(ANSWERED)

    streamed = next(
        p
        for e, p in frames(
            (
                await api.post(
                    "/v1/chat", json={"question": "how is BTC"}, headers=HEADERS
                )
            ).text
        )
        if e == "answer"
    )

    fetched = await api.get(f"/v1/chat/runs/{streamed['run_id']}", headers=HEADERS)

    assert fetched.status_code == 200
    body = fetched.json()
    assert body["text"] == streamed["text"]
    assert (body["status"], body["verification"]) == (
        streamed["status"],
        streamed["verification"],
    )
    # It did not look at the transcript, and says so rather than claiming none.
    assert body["tool_calls"] is None


# -- verification withholding, over the wire ---------------------------------


async def test_an_unverifiable_answer_arrives_as_a_withholding_not_as_prose(
    api: httpx.AsyncClient, redis_client: Redis
):
    """The gate that had to be closed before chat met a user, seen from the client
    side: two failures, and the prose is not published."""
    await seed_price(redis_client)
    fabricated = "BTCUSDT is at $99999.99[t1:quotes.0.price]."
    use_model(
        [
            RecordedTurn(tool_calls=(ToolCall("c1", "get_quote", {"symbols": ["BTCUSDT"]}),)),
            RecordedTurn(text=fabricated),
            RecordedTurn(text=fabricated),
        ]
    )

    response = await api.post("/v1/chat", json={"question": "how is BTC"}, headers=HEADERS)
    answer = next(p for e, p in frames(response.text) if e == "answer")

    assert answer["status"] == "withheld"
    assert answer["text"] is None
    assert answer["fallback"] == "facts_table"
    assert answer["findings"], "a withholding with no finding cannot be explained"
    # The sentence that asserted the figure is not published. The finding is, and
    # it names the disputed number *and* the sourced one -- a rejection that says
    # only "a number was not sourced" cannot be acted on.
    assert fabricated not in str(answer)
    detail = answer["findings"][0]["detail"]
    assert "99999.99" in str(answer["findings"][0]) and "61250.1" in detail


# -- the refusals ------------------------------------------------------------


async def test_no_token_is_refused_as_problem_json(api: httpx.AsyncClient):
    response = await api.post("/v1/chat", json={"question": "hi"})

    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["title"] == "Unauthorized"


async def test_a_wrong_token_is_refused(api: httpx.AsyncClient):
    response = await api.post(
        "/v1/chat", json={"question": "hi"}, headers={"X-Internal-Token": "wrong"}
    )

    assert response.status_code == 401


async def test_an_empty_question_is_a_422_in_the_same_envelope(api: httpx.AsyncClient):
    response = await api.post("/v1/chat", json={"question": ""}, headers=HEADERS)

    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["errors"], "422 has to say which field"


async def test_an_unknown_run_is_a_404(api: httpx.AsyncClient):
    response = await api.get("/v1/chat/runs/999999999", headers=HEADERS)

    assert response.status_code == 404


async def test_another_users_run_is_not_readable(api: httpx.AsyncClient):
    """The join on `user_id` is defence in depth, and this is the test that makes it
    more than a comment. The run id arrives from a URL."""
    conn = await fresh_connection()
    try:
        cur = await conn.execute(
            "INSERT INTO app_user (id, email, password_hash) "
            "VALUES ((SELECT max(id) + 1 FROM app_user), 'other@example.com', 'x') "
            "RETURNING id"
        )
        other = (await cur.fetchone())["id"]
        cur = await conn.execute(
            "INSERT INTO agent_run (user_id, trigger, trace_id, prompt_version, "
            "toolset_version, model, model_params, budget) "
            "VALUES (%s, 'chat', 'tp', 'chat@2', '2', 'm', '{}', '{}') RETURNING id",
            (other,),
        )
        run_id = (await cur.fetchone())["id"]
    finally:
        await conn.close()

    response = await api.get(f"/v1/chat/runs/{run_id}", headers=HEADERS)

    assert response.status_code == 404


# -- what survives with nobody listening -------------------------------------


async def test_a_client_that_never_reads_still_gets_its_run_recorded(
    api: httpx.AsyncClient, redis_client: Redis
):
    """The disconnect case without needing a real disconnect: a queue nobody drains.

    Before the salvage commit existed, the connection closing discarded the whole
    transaction -- the run row, every tool call, and any evidence a turn had run.
    """
    await seed_price(redis_client)
    discarded: list[str] = []

    async def put(frame: str) -> None:
        discarded.append(frame)

    await chat_v1._run_chat("how is BTC", ReplayLLMClient(ANSWERED), put)

    conn = await fresh_connection()
    try:
        cur = await conn.execute(
            "SELECT outcome FROM agent_run ORDER BY id DESC LIMIT 1"
        )
        run = await cur.fetchone()
    finally:
        await conn.close()

    assert run["outcome"] == "completed"
    assert any("event: answer" in f for f in discarded)


async def test_a_driver_that_cannot_run_a_turn_emits_the_same_shape(
    api: httpx.AsyncClient, redis_client: Redis, monkeypatch: pytest.MonkeyPatch
):
    """The frame a developer meets first -- database down, key missing -- has to
    carry the same keys as a normal terminal frame, or `event: error` has two
    shapes and no single type describes it."""
    import json as _json

    monkeypatch.setattr(
        chat_v1.users, "fetch", _raise_operational_error, raising=True
    )
    frames: list[str] = []

    async def put(frame: str) -> None:
        frames.append(frame)

    await chat_v1._run_chat("how is BTC", ReplayLLMClient(ANSWERED), put)

    (frame,) = [f for f in frames if f.startswith("event: error")]
    body = _json.loads(frame.split("data: ", 1)[1].rstrip("\n"))
    assert body["status"] == "failed"
    assert body["run_id"] is None, "no run was opened, so there is nothing to reconnect to"
    assert body["conversation_id"] is None, (
        "the failure happened before a thread was resolved, so there is no conversation "
        "to continue either -- and null says that rather than naming one"
    )
    assert body.keys() == {
        "run_id", "conversation_id", "status", "outcome", "text", "verification",
        "fallback", "findings", "cost_usd", "tool_calls", "reason",
    }
    # The exception type, never its message: a connection string lives in there.
    assert "OperationalError" in body["reason"]
    assert "password" not in body["reason"]


async def _raise_operational_error(*_args: Any, **_kwargs: Any) -> None:
    raise psycopg.OperationalError("connection to server failed: password authentication")


class Hangs:
    """A model that answers the first round and then never returns.

    Cancellation has to arrive while the turn is between a committed tool call and
    an outcome, which is the state migration 017 made representable.
    """

    def __init__(self) -> None:
        self.calls = 0
        self.first_round_done = asyncio.Event()

    @property
    def model(self) -> str:
        return "claude-opus-5"

    @property
    def fallbacks(self) -> tuple[str, ...]:
        return ()

    async def complete(self, **_kw: Any) -> Completion:
        self.calls += 1
        if self.calls == 1:
            return Completion(
                text="",
                tool_calls=(ToolCall("c1", "get_quote", {"symbols": ["BTCUSDT"]}),),
                stop_reason="tool_use",
                usage=Usage(input_tokens=10, output_tokens=5),
                model=self.model,
            )
        self.first_round_done.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")


async def test_a_run_in_flight_reads_back_as_running_not_as_missing(
    api: httpx.AsyncClient, redis_client: Redis
):
    """The window the endpoint pair exists for, and it was broken.

    The driver holds one non-autocommit connection, so while the only commit was
    at the end of the turn the `agent_run` row was invisible to every other
    connection -- and a client that reconnected mid-turn was told its run did not
    exist. `_status`'s "running" branch was unreachable through the API, and the
    unit test that covers it feeds a synthetic row.

    The turn is fetched from a second connection while the model is still
    thinking, which is the only arrangement that can see this. The driver is
    started directly rather than over HTTP because a request whose response is
    never finished cannot be closed from inside the same event loop -- the
    streaming half of the endpoint is covered by the tests above, and what is
    under test here is what the *other* connection can see.
    """
    import json as _json

    await seed_price(redis_client)
    frames_seen: list[str] = []

    async def put(frame: str) -> None:
        frames_seen.append(frame)

    llm: LLMClient = Hangs()  # type: ignore[assignment]
    task = asyncio.create_task(chat_v1._run_chat("how is BTC", llm, put))
    try:
        await asyncio.wait_for(llm.first_round_done.wait(), timeout=10)  # type: ignore[attr-defined]
        run_id = _json.loads(frames_seen[0].split("data: ", 1)[1])["run_id"]
        fetched = await api.get(f"/v1/chat/runs/{run_id}", headers=HEADERS)
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    assert fetched.status_code == 200, "a running turn is not a missing one"
    body = fetched.json()
    assert body["status"] == "running"
    assert body["outcome"] is None
    assert body["text"] is None


async def test_a_cancelled_turn_keeps_what_it_had_already_recorded(
    api: httpx.AsyncClient, redis_client: Redis
):
    """Shutdown, and the honest half-record. `outcome IS NULL` says "running, or
    the process died", which is the truth and is what migration 017 legalised."""
    await seed_price(redis_client)
    llm: LLMClient = Hangs()  # type: ignore[assignment]

    async def put(_frame: str) -> None:
        return None

    task = asyncio.create_task(chat_v1._run_chat("how is BTC", llm, put))
    await asyncio.wait_for(llm.first_round_done.wait(), timeout=10)  # type: ignore[attr-defined]
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    conn = await fresh_connection()
    try:
        cur = await conn.execute(
            "SELECT id, outcome FROM agent_run ORDER BY id DESC LIMIT 1"
        )
        run = await cur.fetchone()
        cur = await conn.execute(
            "SELECT seq, tool_name FROM agent_tool_call WHERE agent_run_id = %s",
            (run["id"],),
        )
        calls = await cur.fetchall()
    finally:
        await conn.close()

    assert run["outcome"] is None
    assert [(c["seq"], c["tool_name"]) for c in calls] == [(1, "get_quote")]


async def test_a_second_turn_while_one_runs_is_refused(
    api: httpx.AsyncClient, redis_client: Redis
):
    """One at a time, because the pool is four connections and a turn may hold one
    for the whole 45s budget -- long enough to starve /readyz into a restart."""
    await seed_price(redis_client)
    use_model(ANSWERED)

    async def never_finishes() -> None:
        await asyncio.Event().wait()

    blocker = asyncio.create_task(never_finishes())
    api_main.app.state.chat_turns.add(blocker)
    try:
        response = await api.post(
            "/v1/chat", json={"question": "how is BTC"}, headers=HEADERS
        )
    finally:
        blocker.cancel()

    assert response.status_code == 429
    assert response.headers["content-type"].startswith("application/problem+json")
