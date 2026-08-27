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
from pydantic import BaseModel, ConfigDict, Field

from app.agent import skills
from app.agent.budget import preset_for
from app.agent.compaction import estimate_tokens, threshold_for
from app.agent.context import EnvironmentContext, ThreadContext, market_clock_status
from app.agent.core import Progress, TurnContext, run_turn
from app.agent.llm.base import LLMClient
from app.agent.prompts import CHAT_SYSTEM_PROMPT, PROMPT_VERSION
from app.agent.summarize import compact_context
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
from app.domain import threads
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
    """One question, and optionally the thread it continues.

    `conversation_id` is **optional** because the first question in a thread has no
    thread yet, and because a body carrying only `question` has to keep working: it
    is what every client and every contract test sends today.

    A digit string rather than an `int`, the shape `ReverseBody.txn_id` uses -- a
    surrogate id arriving in a body crosses the wire as text so that a client cannot
    lose precision on it, and so the pattern is the validation.

    `extra="forbid"` for the reason every other write body here has it: a field that
    is silently dropped is a request somebody believes was honoured. It matters more
    on this route than on most, because the one field that must never appear is a
    reader id -- the data boundary this module's own docstring is about -- and
    forbidding extras is what makes an attempt to add one a 422 instead of a no-op.
    """

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(
        default=None,
        pattern=r"^[0-9]{1,19}$",
        description=(
            "The thread to continue, from a previous turn's `run_started` event or "
            "`ChatAnswerOut`. Omit it to start a new one."
        ),
    )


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
    conversation_id: int | None = None,
) -> None:
    """Assemble a turn, run it, persist it, and push frames as it goes.

    Total by construction: every exit pushes exactly one terminal frame, because a
    stream that simply stops is indistinguishable to a client from a stream still
    thinking.

    ## The thread is resolved twice, and the second read is the one that counts

    `chat()` has already checked this thread and answered 4xx if it could not be
    continued -- that check has to be there, because a status cannot change once
    `text/event-stream` is on the wire. This function reads it again, and not as a
    belt-and-braces duplicate: it needs the frozen preferences and the history
    anyway, and a thread that has become unusable between the two reads has to
    produce a terminal frame rather than a status.

    Two reads with one authority is `services/preferences.propose`'s shape, stated
    there in the same words: the earlier one is arithmetic, the later one is the
    decision about a row.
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

                catalogue = skills.catalogue()

                # Opened with the preferences this thread will be answered under,
                # frozen onto the row, or resumed under the ones an earlier turn
                # froze. Either way the values come back through `preferences_of`
                # rather than from the read that filled the column, which is what
                # makes ARCHITECTURE section 6's "frozen within one thread" a
                # property of the data instead of of this function's stack frame --
                # and Unit 45 is the first time a second turn can observe it.
                #
                # The two versions go onto the row for `resume_thread` to check
                # later. Nothing in this turn reads them: `build_context` does not
                # look, and `agent_run` records its own copies as provenance.
                history: list[dict[str, str]] = []
                if conversation_id is None:
                    conversation_id, preferences = await preference_service.open_thread(
                        conn,
                        user_id=DEMO_USER,
                        toolset_version=TOOLSET_VERSION,
                        skillset_version=catalogue.version,
                    )
                else:
                    resumed = await preference_service.resume_thread(
                        conn,
                        user_id=DEMO_USER,
                        conversation_id=conversation_id,
                        toolset_version=TOOLSET_VERSION,
                        skillset_version=catalogue.version,
                    )
                    if isinstance(resumed, str):
                        # The route already answered this case with a status, so
                        # reaching it here means the thread changed underneath us.
                        # A terminal frame rather than a raise: this task owns the
                        # stream and every exit owes exactly one.
                        await put(
                            format_event(
                                ERROR,
                                failed_answer(
                                    f"this conversation cannot be continued: {resumed}",
                                    conversation_id=conversation_id,
                                ).as_json(),
                            )
                        )
                        return
                    _thread, preferences = resumed
                    history = await conversations.history_for(
                        conn, conversation_id=conversation_id
                    )

                # Derived rather than counted from one, because a withheld answer
                # writes no `assistant` row -- so the reply's seq comes from the
                # question's and not from a second read, and the two cannot drift.
                user_seq = await conversations.next_seq(
                    conn, conversation_id=conversation_id
                )
                await conversations.append_message(
                    conn,
                    conversation_id=conversation_id,
                    seq=user_seq,
                    role="user",
                    content=question,
                )
                await conversations.touch(conn, conversation_id=conversation_id)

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
                    # The other scope `context_retrieve` reads, added in Unit 49.
                    # It is the same id the history was loaded under, so a ref
                    # named in the summary block resolves against the thread that
                    # produced it and against no other.
                    conversation_id=conversation_id,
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
                    await put(
                        format_event(
                            PROGRESS, _progress_json(event, conversation_id=conversation_id)
                        )
                    )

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
                        # Segment [8], empty on turn one. `build_context` has had the
                        # field since Block 04 and nothing ever filled it, which is
                        # why multi-turn needed a driver change and not a context
                        # change -- `tests/unit/test_agent_context.py` has asserted
                        # since then that a second user message leaves the cached
                        # prefix untouched.
                        history=history,
                        user_message=question,
                    ),
                    llm=llm,
                    tools=registry,
                    store=store,
                    budget_spec=preset_for(trigger),
                    trigger=trigger,
                    count_tokens=estimate_tokens,
                    compact_threshold=threshold_for(llm),
                    compact=compact_context,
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

                answer = answer_of(result, conversation_id=conversation_id)
                if answer.text is not None:
                    # Only a published answer joins the conversation. Prose that
                    # verification withheld is on the run row; a fragment from a
                    # turn that ran out of budget is not an answer anyone gave.
                    await conversations.append_message(
                        conn,
                        conversation_id=conversation_id,
                        # The question's seq plus one, never a second `next_seq`.
                        # `history_for` finds a turn's answer at exactly `seq + 1`,
                        # so these two are one decision written in two files and the
                        # adjacency is the contract between them.
                        seq=user_seq + 1,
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


def _progress_json(event: Progress, *, conversation_id: int | None = None) -> dict[str, object]:
    """The loop's own vocabulary, unchanged. Wording is the client's business.

    `conversation_id` is added **here and not on `Progress`**, and the reason is the
    one `core.py`'s docstring makes about itself: the loop imports no driver and no
    database and does not know what a conversation is. A field on `Progress` that
    only one of the three pipelines could ever fill would be the first thing in that
    dataclass which is not about a turn.

    On every kind rather than only on `run_started`. A client reading the field off
    whichever frame arrives first needs no rule about which kind carries it, and a
    key that is sometimes absent is a key every consumer has to branch on -- the
    same argument `Progress.ok` makes in reverse, where None on the other kinds is
    load-bearing because "said nothing" and "failed" are different claims. Here
    there is no third state: the thread is the same for the whole stream.
    """
    return {
        "kind": event.kind,
        "run_id": event.run_id,
        "conversation_id": conversation_id,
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
        404: {
            "description": (
                "`conversation_id` names no thread this caller may continue. One "
                "answer to two situations -- no such thread, and not this caller's "
                "-- because `store/conversations.thread_for` carries the owner in "
                "its `WHERE` and telling them apart would confirm a row exists."
            )
        },
        409: {
            "description": (
                "The thread exists and cannot take another turn: it is full "
                "(`thread_full`), or the tool list or skill index has moved since it "
                "was opened (`toolset_moved`). `domain/threads.RESUME_REFUSALS` is "
                "the closed set and the `detail` carries the member."
            )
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

    **That is why continuing a thread is checked here and not in the driver.** A
    refusal to resume is a statement about the request, so it gets a status; an
    `error` frame inside a 200 would make "this conversation is full" arrive as a
    successful response a client has to parse a failure out of. The cost is one
    extra short-lived connection per resumed turn, taken before the turn's own.

    Nothing is spent on a refusal, and that is asserted rather than assumed: no
    `agent_run` row, no `message` row, no model call. Same shape as
    `report_narrative` refusing ahead of `build_client`, for the reason stated
    there -- a run opened is data prepared to be sent.
    """
    tasks = live_tasks(request)
    if len(tasks) >= MAX_CONCURRENT_TURNS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="a chat turn is already running; wait for it to finish",
        )

    conversation_id = None if body.conversation_id is None else int(body.conversation_id)
    if conversation_id is not None:
        await _refuse_unresumable(conversation_id)

    queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def put(frame: str) -> None:
        await queue.put(frame)

    async def finish() -> None:
        await queue.put(None)

    async def drive() -> None:
        try:
            await _run_chat(body.question, llm, put, conversation_id=conversation_id)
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


async def _refuse_unresumable(conversation_id: int) -> None:
    """Raise the status that says why this thread cannot take another turn.

    Its own connection and its own transaction, held for one read. That is the price
    of answering with a status at all: the turn's connection is opened inside the
    streaming task, and by the time that task runs the response has begun.

    The mapping from token to status is the only thing here that is a choice.
    `unknown_thread` is a **404** because that is what `GET /v1/chat/runs/{run_id}`
    already answers for an id that names nothing readable, and the two endpoints
    describing the same absence two ways would be worse than either. The other two
    are **409**: the request is well formed and the thread is real, and what refuses
    it is the thread's own state -- which is what that status is for.

    The token travels in `detail`, so a client switching on
    `domain/threads.RESUME_REFUSALS` can render its own sentence rather than showing
    a reader a status code. `api/main.problem` puts it in the RFC 9457 body and the
    BFF mirrors that envelope unchanged.
    """
    async with get_pool().connection() as conn:
        thread = await conversations.thread_for(
            conn, conversation_id=conversation_id, user_id=DEMO_USER
        )
    if thread is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{threads.UNKNOWN_THREAD}: no conversation {conversation_id}",
        )

    catalogue = skills.catalogue()
    refusal = threads.resumable(
        turn_count=thread.turn_count,
        stored_toolset=thread.toolset_version,
        stored_skillset=thread.skillset_version,
        current_toolset=TOOLSET_VERSION,
        current_skillset=catalogue.version,
    )
    if refusal == threads.THREAD_FULL:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"{threads.THREAD_FULL}: this conversation holds "
                f"{thread.turn_count} of {threads.MAX_TURNS} turns. Start a new one"
            ),
        )
    if refusal == threads.TOOLSET_MOVED:
        moved = threads.moved_versions(
            stored_toolset=thread.toolset_version,
            stored_skillset=thread.skillset_version,
            current_toolset=TOOLSET_VERSION,
            current_skillset=catalogue.version,
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"{threads.TOOLSET_MOVED}: the {' and '.join(moved)} this conversation "
                "was opened under has changed. Start a new one"
            ),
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
