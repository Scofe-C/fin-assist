"""The chat driver: one HTTP request, one agent turn, streamed as it happens.

This is the second driver of `run_turn` and the first one a person can reach.
`scripts/try_agent_turn.py` was written to be copied here, and the parts that are
copied are the ones that were learned the hard way: one connection held for the
whole turn and shared by the registry and the store, the trace written by the driver
rather than the loop, and a commit on the way out of *any* exit.

## The process streams, the answer does not

`numeric_verify` checks a complete response, so prose cannot be sent as it arrives
-- a figure rendered before the check finishes is a figure a reader has already
believed, and striking it through afterwards is worse than waiting. What streams is
which tool is running, which is the reproducibility work made visible rather than a
consolation prize.

## A disconnect must not cancel the turn

The turn runs in its own task, so closing the browser does not stop it. This is the
entire premise of `GET /v1/chat/runs/{run_id}`: the run has already been paid for, so
the answer is worth finishing and storing even when nobody is listening. The
alternative -- cancelling on disconnect -- turns every flaky connection into a
wasted model call and a run row that says nothing happened.

Two consequences that are easy to get wrong:

- the task outlives the request but not the process, so `lifespan` drains it *before*
  closing Redis and the pool. Closing the pool under a task mid-commit is a torn
  transaction with nothing in the logs to connect it to the cause
- `CancelledError` is a `BaseException`, so the salvage commit catches that too. A
  turn cancelled at shutdown keeps its `agent_tool_call` rows and leaves
  `agent_run.outcome` NULL, which is what migration 017 made legal and what it
  means: running, or the process died

## The data boundary

The user is `DEMO_USER` and cannot be anything else. Google's terms for the unpaid
tier say submitted content is used to improve its products, that human reviewers may
read it, and: "Do not submit sensitive, confidential, or personal information to the
Unpaid Services." Tool results carry quotes and alert state into the prompt, and a
watchlist with alert rules on it is a portfolio described. A `user_id` parameter here
-- from a body, a query or a header -- is the one change that would quietly remove
that boundary, so a gate test asserts this module does not grow one.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import suppress
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent import skills
from app.agent.budget import preset_for
from app.agent.compaction import (
    DEFAULT_COMPACT_THRESHOLD,
    compact_tool_results,
    estimate_tokens,
)
from app.agent.context import EnvironmentContext, ThreadContext, market_clock_status
from app.agent.core import Progress, TurnContext, run_turn
from app.agent.llm.base import LLMClient
from app.agent.prompts import CHAT_SYSTEM_PROMPT, PROMPT_VERSION
from app.agent.tools.impl import TOOLSET_VERSION, default_registry
from app.agent.verification import verify_answer
from app.api.deps import llm_client, require_internal_token
from app.api.sse import (
    ANSWER,
    CONTENT_TYPE,
    ERROR,
    KEEPALIVE,
    KEEPALIVE_SECONDS,
    PROGRESS,
    format_event,
)
from app.logging_setup import get_logger
from app.services import preferences as preference_service
from app.services.agent_runs import PostgresTurnStore
from app.services.chat import ChatAnswerOut, answer_of, answer_of_row, failed_answer
from app.store import agent_runs as run_store
from app.store import conversations, users
from app.store.db import get_pool
from app.store.redis import get_client
from app.tracing import current, new_traceparent

log = get_logger(__name__)

router = APIRouter(prefix="/v1/chat", tags=["chat"], dependencies=[Depends(require_internal_token)])

# Seeded by migration 012, and the only user this endpoint may run as. See the
# data boundary above.
DEMO_USER = 1

# How many turns may be in flight in this process. One, and it is load-bearing
# rather than defensive: the pool is opened with max_size=4, a chat turn holds its
# connection for as long as `max_wall_ms` allows, and a handful of concurrent turns
# would starve /readyz and /metrics -- turning a burst of chat into a failed
# healthcheck and a restart. In-process only, which is honest for one replica and
# is the reason it is a guard rather than a quota.
MAX_CONCURRENT_TURNS = 1

# The set of live turn tasks, on `app.state` so that `lifespan` can drain them and
# so the ordering that matters is visible where it can be broken.
TASKS_ATTR = "chat_turns"

# How long shutdown waits for a turn to finish before letting it be cancelled.
# Shorter than the 45s chat budget on purpose: the container's stop grace period is
# 10s, so promising longer would only mean SIGKILL instead of a clean exit, and a
# cancelled turn already records itself honestly.
SHUTDOWN_DRAIN_SECONDS = 5


class ChatRequest(BaseModel):
    """One question. No conversation id, because a turn is single-turn today.

    Multi-turn needs history loading and a frozen preference snapshot, which are
    thread concerns and land together; accepting an id now would promise
    continuity that nothing provides.
    """

    question: str = Field(min_length=1, max_length=2000)


def live_tasks(request: Request) -> set[asyncio.Task[None]]:
    tasks: set[asyncio.Task[None]] = getattr(request.app.state, TASKS_ATTR)
    # Finished tasks are dropped here rather than in a callback: a callback firing
    # during iteration is the classic way this set mutates under a reader.
    for task in list(tasks):
        if not task.done():
            continue
        tasks.discard(task)
        # `exception()` raises on a cancelled task, so ask that first. A
        # cancellation is shutdown, which is not a fault and is already logged
        # by `drain_turns`.
        if task.cancelled():
            continue
        # Nothing to re-raise into a later request, but a crash must not vanish:
        # the driver is total, so an exception here means a bug above `_run_chat`.
        if task.exception() is not None:  # pragma: no cover - see _run_chat
            log.error("chat turn task raised", extra={"error": str(task.exception())})
    return tasks


async def drain_turns(app_state: object, timeout: int = SHUTDOWN_DRAIN_SECONDS) -> None:
    """Let in-flight turns finish before the pool and Redis go away.

    Called from `lifespan` before `close_client` and `close_pool`. What is left
    after the timeout is cancelled, and a cancelled turn commits what it has.
    """
    tasks: set[asyncio.Task[None]] = getattr(app_state, TASKS_ATTR, set())
    pending = [t for t in tasks if not t.done()]
    if not pending:
        return
    log.info("waiting for chat turns to finish", extra={"turns": len(pending)})
    done, still_running = await asyncio.wait(pending, timeout=timeout)
    for task in still_running:
        task.cancel()
    if still_running:
        # Not an error. The run row says outcome IS NULL, which is the truth.
        log.warning("cancelled chat turns at shutdown", extra={"turns": len(still_running)})
        await asyncio.gather(*still_running, return_exceptions=True)


async def _run_chat(
    question: str,
    llm: LLMClient,
    put: Callable[[str], Awaitable[None]],
    *,
    trigger: str = "chat",
) -> None:
    """Assemble a turn, run it, persist it, and push frames as it goes.

    Total by construction: every exit pushes exactly one terminal frame, because a
    stream that simply stops is indistinguishable to a client from a stream still
    thinking.
    """
    # The request's own span, so one X-Trace-Id greps out the answer as well as
    # the job chain. `or` rather than assume: a driver called outside a request
    # has no current span, and an empty `trace_id` would satisfy NOT NULL while
    # telling nobody anything.
    traceparent = current() or new_traceparent()
    try:
        async with get_pool().connection() as conn:
            try:
                user = await users.fetch(conn, user_id=DEMO_USER)
                if user is None:  # pragma: no cover - migration 012 seeds this row
                    raise RuntimeError(f"app_user {DEMO_USER} is missing; is the seed applied?")

                # Opened with the preferences this thread will be answered under,
                # frozen onto the row. `open_thread` reads them back out of the
                # column rather than reusing what it just wrote, which is what
                # makes ARCHITECTURE section 6's "frozen within one thread" a
                # property of the data instead of of this function's stack frame.
                conversation_id, preferences = await preference_service.open_thread(
                    conn, user_id=DEMO_USER
                )
                await conversations.append_message(
                    conn,
                    conversation_id=conversation_id,
                    seq=1,
                    role="user",
                    content=question,
                )

                catalogue = skills.catalogue()
                store = PostgresTurnStore(
                    conn,
                    user_id=DEMO_USER,
                    trigger=trigger,
                    trace_id=traceparent,
                    prompt_version=PROMPT_VERSION,
                    toolset_version=TOOLSET_VERSION,
                    skillset_version=catalogue.version,
                    model=llm.model,
                    model_params=getattr(llm, "model_params", None),
                )
                # One object twice, as in `try_agent_turn.py`: the loop records
                # through it and `context_retrieve` reads back out of it, over the
                # same connection and inside the same transaction. A second
                # connection would make this turn's own calls invisible to a
                # retrieval.
                registry = default_registry(conn, get_client(), DEMO_USER, store)

                async def emit(event: Progress) -> None:
                    if event.kind == "run_started":
                        # The run row has to be durable before its id leaves the
                        # process, and this is the moment it does. Until this
                        # commit the row is invisible to every other connection,
                        # so `GET /v1/chat/runs/{id}` answered 404 for exactly the
                        # window the endpoint pair exists to serve -- a client that
                        # reconnected while the turn was still running was told its
                        # run did not exist. Measured, not reasoned about.
                        #
                        # It also makes migration 017's count real. A turn that is
                        # *cancelled* reaches the salvage commit; a process that is
                        # killed does not, and before this it left no row at all --
                        # so `open_runs`, whose whole purpose is "processes are
                        # dying mid-turn", could not see the case it was added for.
                        #
                        # The conversation and the question commit with it, and the
                        # connection carries on: `context_retrieve` reads
                        # `agent_tool_call` rows written after this point in a new
                        # transaction on the same connection, which still sees its
                        # own uncommitted writes.
                        await conn.commit()
                    await put(format_event(PROGRESS, _progress_json(event)))

                moment = datetime.now(UTC)
                ctx = TurnContext(
                    thread=ThreadContext(
                        system_prompt=CHAT_SYSTEM_PROMPT,
                        prompt_version=PROMPT_VERSION,
                        toolset_version=TOOLSET_VERSION,
                        # Segments [2] and [3], which have been wired blanks since
                        # Block 04. `prompt_version` deliberately does **not** move
                        # with them: `CHAT_SYSTEM_PROMPT` is byte-identical, and the
                        # four version numbers are independent precisely so an
                        # evaluation result can be attributed to the thing that
                        # changed. Bumping `chat@` here would claim a prompt edit
                        # that did not happen.
                        always_skills=catalogue.always,
                        skill_index=catalogue.index,
                        skillset_version=catalogue.version,
                        tool_definitions=registry.definitions(),
                        environment=EnvironmentContext(
                            # One instant for both fields. Reading the clock
                            # twice would let the stated time and the stated
                            # session come from different minutes, which is a
                            # contradiction inside one prompt segment.
                            now=moment,
                            base_currency=user["base_currency"],
                            timezone=user["timezone"],
                            market_clock=market_clock_status(moment),
                        ),
                        preferences=preferences,
                        user_message=question,
                    ),
                    llm=llm,
                    tools=registry,
                    store=store,
                    budget_spec=preset_for(trigger),
                    trigger=trigger,
                    count_tokens=estimate_tokens,
                    compact_threshold=DEFAULT_COMPACT_THRESHOLD,
                    compact=compact_tool_results,
                    verify=verify_answer,
                    progress=emit,
                )

                result = await run_turn(ctx)

                # The trace belongs to the client, not to the loop, which is why
                # the driver writes it. A replay client has none, and writing an
                # empty one would claim a turn made no provider calls.
                trace = getattr(llm, "trace", None)
                if result.run_id is not None and trace:
                    await run_store.set_llm_trace(conn, run_id=result.run_id, trace=trace)

                answer = answer_of(result)
                if answer.text is not None:
                    # Only a published answer joins the conversation. Prose that
                    # verification withheld is on the run row; a fragment from a
                    # turn that ran out of budget is not an answer anyone gave.
                    await conversations.append_message(
                        conn,
                        conversation_id=conversation_id,
                        seq=2,
                        role="assistant",
                        content=result.text,
                        agent_run_id=result.run_id,
                    )
                    # Block 07 section 3.2, and it runs here for two reasons.
                    # Only a published answer: prose verification withheld was
                    # never read, so a preference proposed inside it would be
                    # built on a sentence nobody saw. And inside this
                    # transaction, so a proposal and the message it cites as
                    # evidence commit together or not at all -- the same
                    # argument the alert write and its outbox row are one
                    # transaction for.
                    #
                    # `result.text` rather than `answer.text`: the marker is
                    # stripped on the way out, and this reads the raw prose the
                    # `message` row keeps.
                    try:
                        await preference_service.propose_from_answer(
                            conn,
                            user_id=DEMO_USER,
                            conversation_id=conversation_id,
                            answer_text=result.text,
                        )
                    except Exception as exc:  # noqa: BLE001  never fails a turn
                        # What is lost is a thing we did not learn, and the
                        # answer is already correct without it. Failing the turn
                        # here would spend a real answer on a bookkeeping error.
                        log.warning(
                            "preference proposal failed",
                            extra={"conversation_id": conversation_id, "error": str(exc)},
                        )
                await conn.commit()

                # Sent after the commit, not before: a client told "answered"
                # that then reconnects and finds nothing would have watched a
                # turn that, as far as the database is concerned, never happened.
                event = ERROR if answer.status == "failed" else ANSWER
                await put(format_event(event, answer.as_json()))
            except BaseException:
                # Keep whatever the turn managed to record. The pool's context
                # manager rolls back on the way out, so without this a disconnect
                # or a shutdown discards the `agent_run` row, every
                # `agent_tool_call`, and any evidence that a turn ran at all --
                # precisely the runs most worth having on disk. `BaseException`
                # rather than `Exception` because cancellation is how shutdown
                # arrives, and the suppression is `BaseException` too because the
                # commit itself can be cancelled again.
                with suppress(BaseException):
                    await conn.commit()
                raise
    except asyncio.CancelledError:
        # Shutdown, not a fault. Nobody is listening for a frame by now.
        raise
    except Exception as exc:  # noqa: BLE001  the driver is total; see the docstring
        log.exception("chat turn failed outside the loop", extra={"error": str(exc)})
        # The same shape as every other terminal frame. One event name, one set of
        # keys -- and this is the frame a developer meets first, so a shape no test
        # exercises is the worst possible choice here. The exception type but not
        # its message: a connection string or a key can end up in the latter.
        await put(
            format_event(
                ERROR,
                failed_answer(f"the turn could not be run: {type(exc).__name__}").as_json(),
            )
        )


def _progress_json(event: Progress) -> dict[str, object]:
    """The loop's own vocabulary, unchanged. Wording is the client's business."""
    return {
        "kind": event.kind,
        "run_id": event.run_id,
        "seq": event.seq,
        "tool": event.tool,
        "ok": event.ok,
    }


@router.post(
    "",
    summary="Ask one question. Streams progress, then exactly one answer",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": (
                "An SSE stream: zero or more `progress` events, then exactly one "
                "`answer` or one `error`. The `data` of both terminal events is a "
                "`ChatAnswerOut`, the same object `GET /v1/chat/runs/{run_id}` "
                "returns -- an event inside a text/event-stream cannot carry a "
                "schema of its own, so a client types it by that name."
            ),
            "content": {CONTENT_TYPE: {"schema": {"type": "string"}}},
        },
        429: {"description": "A turn is already running in this process"},
    },
)
async def chat(
    request: Request,
    body: ChatRequest,
    llm: Annotated[LLMClient, Depends(llm_client)],
) -> StreamingResponse:
    """Run one turn for the demo user and stream it.

    Authentication and validation happen here, before the first byte: once a 200 and
    `text/event-stream` are on the wire the status can no longer change, so an error
    after that point can only be an event, and a client would have to parse a
    failure out of a successful response.
    """
    tasks = live_tasks(request)
    if len(tasks) >= MAX_CONCURRENT_TURNS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="a chat turn is already running; wait for it to finish",
        )

    queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def put(frame: str) -> None:
        await queue.put(frame)

    async def finish() -> None:
        await queue.put(None)

    async def drive() -> None:
        try:
            await _run_chat(body.question, llm, put)
        finally:
            await finish()

    task = asyncio.create_task(drive())
    tasks.add(task)

    return StreamingResponse(
        _frames(queue),
        media_type=CONTENT_TYPE,
        headers={
            "Cache-Control": "no-cache",
            # nginx and friends buffer a proxied response by default, which would
            # hold every progress event until the turn ended and make the stream
            # pointless in exactly the deployment it matters in.
            "X-Accel-Buffering": "no",
        },
    )


async def _frames(queue: asyncio.Queue[str | None]) -> AsyncIterator[str]:
    """Yield frames until the driver says it is done.

    The keepalive is not decoration: a turn is silent for as long as its slowest
    tool takes, and an intermediary that decides an idle connection is dead drops
    the answer with it.
    """
    while True:
        try:
            frame = await asyncio.wait_for(queue.get(), timeout=KEEPALIVE_SECONDS)
        except TimeoutError:
            yield KEEPALIVE
            continue
        if frame is None:
            return
        yield frame


@router.get(
    "/runs/{run_id}",
    summary="Read a finished turn back. Does not re-run anything",
)
async def get_run(run_id: int) -> ChatAnswerOut:
    """What a client asks after losing the stream.

    Deliberately not a re-run: the turn already cost a model call, and a reconnect
    that spent another one would charge twice for one question and produce a second
    answer that might not match the first.
    """
    async with get_pool().connection() as conn:
        row = await conversations.fetch_run(conn, run_id=run_id, user_id=DEMO_USER)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"no run {run_id}"
        )
    return answer_of_row(row).as_json()
