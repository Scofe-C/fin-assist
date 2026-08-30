"""The tool loop. One entry point, and it knows nothing about how it was called.

`run_turn` does not import FastAPI, does not import psycopg, and has never heard
of SSE. It takes an assembled `TurnContext` and returns a `TurnResult`; the three
drivers -- chat over SSE, report from a job, eval from a recording -- each assemble
and persist in their own way. That is the decoupling Codex needed a wire protocol
for, obtained here with a module boundary, because Codex has four clients and this
has one.

## Why the checkpoint is at the top

Budget is checked before each model call, never after tool execution. When
something runs out there is therefore always a complete model response in hand, so
the turn returns a partial answer and says why it stopped. "Analysis incomplete
(reached the cost limit); what I found so far is..." is a better artifact than a
500, and it is the only version a user can act on.

**The wall clock is the one limit that cannot wait for the checkpoint, and that
is a deliberate exception to the paragraph above.** A checkpoint between rounds
cannot stop the round it is inside, so before Unit 24 the only bound on a model
call was the client's own HTTP timeout -- which is longer than the whole chat
budget and is not even a total, since httpx applies a scalar separately to
connect, read, write and pool. A 45s budget was measured letting a single request
run 60,156ms. So the model call is wrapped in `asyncio.timeout(remaining)`, and a
round can now be cancelled mid-flight.

That trade is worth stating plainly rather than discovering. What it costs is the
case where a round would have finished just over the line: the request is
cancelled and its tokens are lost. A previous round's text still survives -- the
turn ends `budget_exceeded` and returns it as a partial -- but if nothing had
answered yet, the turn returns no text at all, which the paragraph above would
otherwise have promised against. It is preferred anyway, because the alternative
is a limit that a slow provider can overrun by a factor of two while a person
waits, and because the honest report is what tells you the provider is slow. The
reason string carries the elapsed time and the limit so that a misconfigured
budget and a slow model can be told apart.

Deliberately *not* solved with a floor below which a round is refused before it
starts. A floor has to be an absolute duration, and there is no defensible value:
1s would refuse turns that a 20ms model completes comfortably, and anything
smaller does not prevent the cancellation it exists to prevent. `can_afford_round_trip`
works because tool calls are counted, not timed.

## Every exit finishes the run row

`agent_run.outcome` has a CHECK listing exactly six values, and `run_turn` reaches
all six. That is not tidiness: an outcome the loop can produce but never records,
or an exception path that skips `_finish`, leaves a row with no outcome and no
`finished_at` -- a run that neither succeeded nor failed, and invisible to every
count built on that column. `run_turn` is therefore total. It does not raise for a
model fault, a tool fault, or a budget overrun.

`budget_exceeded`, `tool_loop`, `tool_error` and `refused` all end the turn with
something to show. Only an unreachable model is `model_error`. The distinction
matters because these have different fixes and different audiences: a budget
overrun is a tuning question, a tool loop is a prompt or tool-description
question, a repeated tool failure is an operations question about one dependency,
a refusal is a policy decision, and a model error is an operations question about
the provider. Collapsing them into one failure mode means the graph that would
have told you which is happening cannot be drawn.

## Why the compaction loop terminates

A pass that clears something shrinks the prompt; a pass that clears nothing ends
the turn immediately rather than spending a compaction slot to find out again.
The interesting case is in between: a retrieval puts a body back into the newest
round, which is the round compaction never clears, so the next pass finds nothing
new and exits by the honest path instead of burning `max_compactions`. That bound
matters -- Codex shipped a compaction infinite loop, which is why the limit exists
at all.

## What is not here yet

The half of layer 3 that would name a `message` row: `context_retrieve` reads
`agent_tool_call`, so a turn replaced by a summary is not fetchable back inside
the turn that replaced it. Layers 1 and 2 are both wired through `ctx.compact` --
one hook, composed in `agent/summarize.compact_context` -- and this module knows
about neither, which is why the compaction branch above reads `Compaction` and
not a layer.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Literal, Protocol

from app.agent.budget import Budget, BudgetSpec
from app.agent.context import (
    THIS_TURN,
    AssembledPrompt,
    ThreadContext,
    build_context,
    for_provider,
)
from app.agent.llm.base import Completion, LLMClient, ModelError, ToolCall
from app.agent.tools.registry import Registry, ToolOutcome
from app.agent.verification import describe_failures
from app.domain.numeric_verify import VerificationResult
from app.logging_setup import get_logger

if TYPE_CHECKING:  # pragma: no cover - the annotation only; core imports no compactor
    from app.agent.compaction import Compaction

log = get_logger(__name__)

# Same signature three times in a row terminates the turn. maxlen=3 holds the
# window; the third occurrence is the one that stops it, so a model that calls the
# same tool with the same arguments twice -- which happens legitimately after an
# error -- is left alone.
#
# `max_tool_calls` would also catch this eventually, but only after burning the
# entire budget. Signature detection stops it on the third call, which is the
# difference between a wasted turn and a wasted turn plus the cost of ten tool
# calls. This is the most common way a read-only tool agent goes wrong.
LOOP_WINDOW = 3
LOOP_THRESHOLD = 2

# Consecutive failures of the same tool before the turn gives up on it. Two,
# because a tool that has just failed twice in a row is not going to work on the
# third ask, and every further attempt spends budget to learn nothing. The count
# resets on a success, so a tool that fails once and then works is not penalised.
TOOL_FAILURE_LIMIT = 2


class TurnStore(Protocol):
    """Persistence, as the loop needs it. Implemented by each driver.

    A protocol rather than a concrete class so `core` imports no database. The
    eval driver's implementation writes nowhere at all, which is what lets regime
    A run with no services up.
    """

    async def begin_run(self, spec: BudgetSpec) -> int: ...

    async def record_tool_call(
        self, run_id: int, seq: int, call: ToolCall, outcome: ToolOutcome
    ) -> None: ...

    async def finish(
        self,
        run_id: int,
        outcome: str,
        *,
        text: str,
        budget: Mapping[str, object],
        error: str | None = None,
        verification: VerificationResult | None = None,
        rejected_text: str | None = None,
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class Progress:
    """Something the loop is about to do, or has just done.

    The loop's own vocabulary, not a transport's: `kind` names a step of the tool
    loop, and it is a driver's job to translate that into whatever its client
    speaks. That is why there is no `message` field -- a sentence here would be a
    display decision taken in the wrong layer, and in one language.

    What is deliberately absent is any tool result. A progress event carries the
    tool's name and its ordinal so a caller can say which step is running and
    match it to `agent_tool_call.seq` afterwards; the payload stays inside the
    turn. Putting results on this channel would open a second egress path for
    holdings-shaped data, beside the one the free-tier boundary already guards.
    """

    kind: Literal["run_started", "tool_call", "tool_result", "verifying", "compacting"]
    run_id: int | None = None
    seq: int | None = None
    tool: str | None = None
    # Whether the tool succeeded, on `tool_result` only. None everywhere else,
    # which is not False: "this event says nothing about success" and "the tool
    # failed" are different claims.
    ok: bool | None = None


# The closing line of the one correction message this loop ever sends, and the
# default is chat's own sentence byte for byte.
#
# It is a parameter because it was wrong the moment a second kind of pipeline
# reached this branch. A report narrative makes **no tool calls** -- the registry
# it runs with emits no definitions -- so "the tool results above" names a part of
# the conversation that does not exist, in the one message whose whole job is to
# tell the model where the right values are. Chat has never reached this branch
# under `PRESETS["chat"]` and `alert_enrich` cannot afford to, which is why the
# defect sat here unfound until a driver arrived that could.
REPAIR_INSTRUCTION = "Correct it using only values present in the tool results above."


@dataclass(frozen=True, slots=True)
class TurnContext:
    """One turn's assembled inputs.

    Frozen: a turn is described once and then run. The thread's tool list and
    preference snapshot are part of this object precisely so nothing can change
    them halfway through, which is the invariant the prefix cache rests on.
    """

    thread: ThreadContext
    llm: LLMClient
    tools: Registry
    store: TurnStore
    budget_spec: BudgetSpec
    trigger: str
    # Token estimate above which the context must be compacted before the next
    # model call. A callable so the driver decides how to count -- the provider's
    # own counter is a network call, and a local estimate is fine for a threshold.
    count_tokens: Callable[[AssembledPrompt], int] | None = None
    compact_threshold: int = 0
    # Takes the *current* thread, not `ctx.thread`. The thread grows round by
    # round in a local, so a hook handed only `ctx` would be compacting the
    # history as it stood before the turn started -- the same seam Unit 6c found
    # in `verify`, where the answer died on the way back. It takes the transcript
    # for the same reason `verify` does: the ordinals a stub refers to are
    # assigned there, not in the message list.
    compact: (
        Callable[
            [TurnContext, ThreadContext, Sequence[tuple[ToolCall, ToolOutcome]]],
            Awaitable[Compaction],
        ]
        | None
    ) = None
    # The whole transcript, not just the outcomes: a receipt needs the tool's
    # name and its ordinal, and the ordinal is what `[t1:...]` refers to.
    # Returning the verdict rather than a message is what lets the three
    # verification columns be filled -- a hook that answered `str | None` threw
    # away `passed`, the findings and the annotation coverage at the seam.
    verify: (
        Callable[
            [TurnContext, str, Sequence[tuple[ToolCall, ToolOutcome]]],
            Awaitable[VerificationResult | None],
        ]
        | None
    ) = None
    # Where the loop reports what it is doing, for a driver that has a client
    # watching. Injected like `verify` and `compact` rather than read off a
    # `TurnStore` wrapper, for two reasons: `record_tool_call` fires only after a
    # tool has returned, so a wrapper can never say "fetching quotes now", and
    # verification has no store call at all to hang an event on.
    #
    # Never load-bearing. A turn with no hook behaves identically, and a hook that
    # raises is logged and ignored -- see `_emit`.
    progress: Callable[[Progress], Awaitable[None]] | None = None
    # Where a corrected answer's values are to be found. See `REPAIR_INSTRUCTION`;
    # the default keeps chat's message unchanged.
    repair_instruction: str = REPAIR_INSTRUCTION


@dataclass(frozen=True, slots=True)
class TurnResult:
    outcome: str
    text: str
    budget: Mapping[str, object]
    run_id: int | None = None
    reason: str | None = None
    partial: bool = False
    tool_calls: tuple[tuple[ToolCall, ToolOutcome], ...] = field(default=())
    # None means the answer was never checked, which is not the same as checked
    # and clean. The column is nullable for the same reason.
    verification: VerificationResult | None = None

    @property
    def completed(self) -> bool:
        return self.outcome == "completed"

    @property
    def withheld(self) -> bool:
        """The turn produced prose and it is deliberately not here.

        Block 06 renders this as `{"text": null, "verification": "failed",
        "fallback": "facts_table"}`. Distinguishing it from a turn that simply
        had nothing to say is what stops a caller treating an empty string as
        an empty answer.
        """
        return self.verification is not None and not self.verification.passed and not self.text


async def _emit(ctx: TurnContext, event: Progress) -> None:
    """Report progress, and never let reporting it change the outcome.

    `run_turn` is total, and the most ordinary reason a progress hook fails is a
    browser that closed its connection -- which is not a turn failure and must not
    become one, because the whole point of recording the run is that a disconnected
    client can read the answer back instead of paying for it twice.
    """
    if ctx.progress is None:
        return
    try:
        await ctx.progress(event)
    except Exception as exc:  # noqa: BLE001  deliberately total; see above
        log.warning(
            "progress hook raised; the turn continues",
            extra={"kind": event.kind, "error": f"{type(exc).__name__}: {exc}"},
        )


async def run_turn(ctx: TurnContext) -> TurnResult:
    """Drive one agent turn to a terminal outcome. Never raises for a model fault."""
    budget = Budget(ctx.budget_spec, ctx.llm.model, fallbacks=ctx.llm.fallbacks)
    run_id = await ctx.store.begin_run(ctx.budget_spec)
    # First, and before anything can fail: a client that has the run id can read
    # the outcome back later, whatever happens to this connection.
    await _emit(ctx, Progress(kind="run_started", run_id=run_id))

    thread = ctx.thread
    recent: list[tuple[str, str]] = []
    failures: dict[str, int] = {}
    transcript: list[tuple[ToolCall, ToolOutcome]] = []
    last_text = ""
    repair_used = False
    seq = 0

    while True:
        # -- the checkpoint, at the top ---------------------------------------
        violation = budget.violated()
        if violation is not None:
            return await _finish(
                ctx, run_id, budget, "budget_exceeded", last_text, transcript,
                reason=violation, partial=True,
            )

        prompt = build_context(thread)

        if ctx.count_tokens is not None and ctx.compact_threshold:
            size = ctx.count_tokens(prompt)
            if size > ctx.compact_threshold:
                if ctx.compact is None or not budget.can_compact():
                    # Honest rather than optimistic. Sending a prompt known to be
                    # over the threshold would work until it did not, and the
                    # failure would arrive as a provider error with no local
                    # explanation.
                    return await _finish(
                        ctx, run_id, budget, "budget_exceeded", last_text, transcript,
                        reason=(
                            f"context is {size} tokens, over the {ctx.compact_threshold} "
                            f"threshold, and "
                            + (
                                "no compaction is configured"
                                if ctx.compact is None
                                else f"all {ctx.budget_spec.max_compactions} compactions are used"
                            )
                        ),
                        partial=True,
                    )
                await _emit(ctx, Progress(kind="compacting", run_id=run_id))
                # Inside the wall deadline, for the reason the model call below is:
                # the limit has to be enforced where the time is spent. Layer 2
                # calls a model, so a compaction pass is now a place a turn can
                # wait -- and a pass that ran past the deadline would report a
                # provider problem, or none at all, where the budget had run out.
                try:
                    async with asyncio.timeout(budget.remaining_ms / 1000):
                        pass_ = await ctx.compact(ctx, thread, transcript)
                except TimeoutError:
                    return await _finish(
                        ctx, run_id, budget, "budget_exceeded", last_text, transcript,
                        reason=(
                            f"wall clock reached the {budget.spec.max_wall_ms}ms limit "
                            f"after {budget.elapsed_ms}ms while compacting a context of "
                            f"{size} tokens"
                        ),
                        partial=bool(last_text),
                    )
                # Charged before the outcome is read, and charged on every path.
                # Layer 2 spends tokens whether or not the summary was usable, and
                # the refused case is exactly the one where under-reporting would
                # matter: a run that got cheaper when it went wrong.
                if pass_.usage is not None:
                    budget.add(pass_.usage, pass_.usage_model)
                if not pass_.made_progress:
                    # Compacting again would produce the same nothing, and would
                    # spend a slot doing it -- so the turn would end reporting
                    # "all compactions used", which is a tuning answer to a
                    # structural question. The reason says which of the two
                    # structural cases this is, because they have different
                    # fixes: too few rounds to compress means one oversized
                    # result, not a threshold that wants lowering.
                    return await _finish(
                        ctx, run_id, budget, "budget_exceeded", last_text, transcript,
                        reason=(
                            f"context is {size} tokens, over the {ctx.compact_threshold} "
                            f"threshold, and compaction made no progress: {pass_.reason}"
                        ),
                        partial=True,
                    )
                thread = pass_.thread
                budget.add_compaction()
                continue

        # -- the model call ---------------------------------------------------
        # Bounded by what is left of the wall budget, because the checkpoint above
        # runs *between* rounds and cannot stop the round it is inside. Without
        # this, the client's own HTTP timeout decides when a slow provider ends the
        # turn: chat allows 45,000ms in total while one request was allowed 60
        # seconds of read plus a retry, so a measured run spent 60,156ms against
        # the 45s limit and reported a model error where the budget had been
        # exceeded. The limit belongs here rather than on the seam -- `LLMClient` is
        # narrow on purpose and a provider client has no business knowing about
        # budgets -- and `asyncio.timeout` cancels the in-flight request rather
        # than leaving it running behind an abandoned await.
        request = for_provider(prompt)
        try:
            async with asyncio.timeout(budget.remaining_ms / 1000):
                response: Completion = await ctx.llm.complete(
                    system=request["system"], messages=request["messages"], tools=request["tools"]
                )
        except TimeoutError:
            # `budget_exceeded`, never `model_error`. The provider did nothing
            # wrong and nothing is fixed by retrying it; what ran out is ours, and
            # section 6 is explicit that a run which ran out of budget is not a
            # short successful run -- filing it under the model would send somebody
            # to read a provider's status page.
            return await _finish(
                ctx, run_id, budget, "budget_exceeded", last_text, transcript,
                reason=(
                    # Both figures, because they answer different questions. The
                    # elapsed time says whether the budget was nearly spent before
                    # this round started -- a misconfigured limit -- or whether one
                    # request consumed the lot, which is a slow provider.
                    f"wall clock reached the {budget.spec.max_wall_ms}ms limit "
                    f"after {budget.elapsed_ms}ms while waiting for {budget.model}"
                ),
                partial=bool(last_text),
            )
        except ModelError as exc:
            return await _finish(
                ctx, run_id, budget, "model_error", last_text, transcript,
                reason=str(exc), partial=bool(last_text),
            )

        # Priced against whoever answered, not whoever the turn started with: a
        # client with a fallback chain can degrade mid-turn.
        budget.add(response.usage, response.model or None)

        # Checked before the content is read, because a refusal arrives as a
        # successful response whose content may be empty. `agent_run.outcome`
        # already allows 'refused', so the schema was ready for this before the
        # harness spec mentioned it.
        if response.refused:
            return await _finish(
                ctx, run_id, budget, "refused", response.text or last_text, transcript,
                reason="the model declined this request", partial=True,
            )

        if response.text:
            last_text = response.text

        # Also checked before the content is trusted, and for the same reason as the
        # refusal above: a 200 that must not be read as a complete answer.
        #
        # The output-token ceiling is a budget, so this is `budget_exceeded` and not a
        # third outcome -- section 6 puts deadline and tool-budget exhaustion under
        # one outcome precisely so a reader asking "did this turn run out of room"
        # has one column to look at. The reason names which ceiling it was, because a
        # wall clock, a cost cap and an output limit have three different fixes.
        #
        # Ending the turn rather than continuing is deliberate even when the fragment
        # asked for tools. A truncated response is a truncated *document*: the tool
        # calls in it may be cut off mid-argument, and acting on a half-parsed request
        # is the invention this check exists to prevent. Whatever text an earlier round
        # produced is still returned as a partial, and it now goes through the gate on
        # the way out like every other partial.
        if response.truncated:
            return await _finish(
                ctx, run_id, budget, "budget_exceeded", last_text, transcript,
                reason=(
                    f"{budget.model} stopped at its output-token ceiling after "
                    f"{response.usage.output_tokens} tokens, so the response is a "
                    "fragment rather than an answer"
                ),
                partial=bool(last_text),
            )

        # -- no tools: the model is answering ---------------------------------
        if not response.wants_tools:
            # Except when it is not. A 200 asking for no tool and carrying no content
            # is a model that has neither answered nor asked for anything, and the
            # branch below would call that `completed`.
            #
            # It survived because verification *passes* on an empty string: no number
            # is unsourced and no phrase is directional, which is exactly what a clean
            # answer looks like. So the one check standing here agreed. Measured on
            # qwen3.5:4b, whose thinking pass is on by default -- 537 output tokens,
            # empty content, `outcome='completed'`, and no `message` row, which is a
            # turn that said nothing recorded as a turn that answered briefly.
            #
            # Section 6's rule about budget exhaustion is this rule: a run that
            # produced nothing is not a short successful run. The two ways to reach
            # "no prose" have to stay apart -- verification took it away, or there
            # never was any -- and only the first is a withholding.
            #
            # `model_error` rather than a seventh outcome, for the reason `truncated`
            # above is `budget_exceeded`: the question a reader has is "did the model
            # fail to answer", `reason` says which way, and a seventh value is a
            # migration on `agent_run.outcome`'s CHECK that buys no new answer.
            #
            # Guarded on `last_text` rather than `response.text`, so a turn that spoke
            # in an earlier round still hands back what it said.
            if not last_text.strip():
                return await _finish(
                    ctx, run_id, budget, "model_error", last_text, transcript,
                    reason=(
                        f"{budget.model} asked for no tool and returned no content, "
                        f"after {response.usage.output_tokens} output tokens"
                    ),
                )

            verdict = None
            if ctx.verify is not None:
                await _emit(ctx, Progress(kind="verifying", run_id=run_id))
                verdict = await ctx.verify(ctx, last_text, transcript)

            if verdict is None or verdict.passed:
                # A verdict carrying only warnings lands here: the answer goes
                # out unchanged and the findings are still recorded, which is
                # what the proximity heuristic is for.
                return await _finish(
                    ctx, run_id, budget, "completed", last_text, transcript,
                    verification=verdict,
                )

            # One repair attempt, and only one. Charged against the tool budget
            # because it costs a round trip, and refused when that round trip
            # would not fit -- spending the last slot would end the next
            # checkpoint as `budget_exceeded` and bury the real cause.
            if repair_used or not budget.can_afford_round_trip():
                # Degrade: the numbers stay, the prose does not. Withholding is
                # not rewriting -- the answer is not edited into agreement, it
                # is not published. The rejected text is kept on the run so the
                # failure can be read afterwards.
                published, rejected, why = _withhold(last_text, verdict, None)
                return await _finish(
                    ctx, run_id, budget, "completed", published, transcript,
                    reason=why,
                    partial=True,
                    verification=verdict,
                    rejected_text=rejected,
                )

            thread = _append_repair(
                thread, describe_failures(verdict), ctx.repair_instruction
            )
            budget.add_tool_call()
            repair_used = True
            continue

        # -- tools ------------------------------------------------------------
        loop_signature = _loop_signature(response.tool_calls, recent)
        if loop_signature is not None:
            return await _finish(
                ctx, run_id, budget, "tool_loop", last_text, transcript,
                reason=f"{loop_signature} called with identical arguments 3 times",
                partial=True,
            )

        results: list[tuple[str, str, bool]] = []
        for call in response.tool_calls:
            # The registry converts argument-shaped errors into results and lets
            # anything else through, because a bug in a service is not something
            # the model can work around. `run_turn` still has to be total: an
            # exception escaping here would skip `_finish` and leave `agent_run`
            # open forever, with no outcome and no `finished_at` -- a run that
            # neither succeeded nor failed, invisible to every count built on that
            # column. So the infrastructure failure becomes a result too, and the
            # turn ends as `tool_error` if the same tool keeps failing.
            # Numbered before the call, not after, so the event announcing a tool
            # carries the same ordinal the row will be written under and the same
            # one `[t3:...]` will refer to. An event that could only say "some
            # tool is running" would not be matchable to anything afterwards.
            seq += 1
            await _emit(ctx, Progress(kind="tool_call", run_id=run_id, seq=seq, tool=call.name))
            try:
                outcome = await ctx.tools.invoke(call.name, call.args)
            except Exception as exc:  # noqa: BLE001  deliberately total; see above
                log.error(
                    "tool raised, converting to a result so the run can finish",
                    extra={
                        "agent_run_id": run_id,
                        "tool": call.name,
                        "error": f"{type(exc).__name__}: {exc}",
                    },
                )
                outcome = ToolOutcome(
                    payload={"error": f"{call.name} failed: {type(exc).__name__}"},
                    is_error=True,
                    stored={"error": f"{type(exc).__name__}: {exc}"},
                    stored_bytes=0,
                )

            await ctx.store.record_tool_call(run_id, seq, call, outcome)
            budget.add_tool_call()
            transcript.append((call, outcome))
            results.append((call.id, _serialize(outcome), outcome.is_error))
            await _emit(
                ctx,
                Progress(
                    kind="tool_result",
                    run_id=run_id,
                    seq=seq,
                    tool=call.name,
                    ok=not outcome.is_error,
                ),
            )

            if outcome.is_error:
                failures[call.name] = failures.get(call.name, 0) + 1
                if failures[call.name] >= TOOL_FAILURE_LIMIT:
                    return await _finish(
                        ctx, run_id, budget, "tool_error", last_text, transcript,
                        reason=(
                            f"{call.name} failed {failures[call.name]} times in a row; "
                            f"the last error was {outcome.payload.get('error')}"
                        ),
                        partial=True,
                    )
            else:
                failures.pop(call.name, None)

        # Every result from this round in a single message. Splitting them across
        # messages is accepted by the provider and silently teaches the model to
        # stop issuing parallel calls -- a latency regression with no error
        # anywhere to explain it.
        thread = _append_round(thread, response, results)


def _loop_signature(
    calls: Sequence[ToolCall], recent: list[tuple[str, str]]
) -> str | None:
    """Record this round's signatures; return a name if one has now repeated.

    Signature is name plus canonically-serialized arguments. Canonical because
    `{"a":1,"b":2}` and `{"b":2,"a":1}` are the same call, and a detector that
    misses that is a detector the model can walk straight past.
    """
    for call in calls:
        sig = (call.name, json.dumps(call.args, sort_keys=True, ensure_ascii=False))
        occurrences = recent.count(sig)
        recent.append(sig)
        del recent[:-LOOP_WINDOW]
        if occurrences >= LOOP_THRESHOLD:
            return call.name
    return None


def _serialize(outcome: ToolOutcome) -> str:
    return json.dumps(outcome.payload, sort_keys=True, ensure_ascii=False)


def _append_round(
    thread: ThreadContext,
    response: Completion,
    results: Sequence[tuple[str, str, bool]],
) -> ThreadContext:
    """Append the assistant's tool request and the whole round of results."""
    assistant: dict[str, Any] = {
        "role": "assistant",
        "content": (
            ([{"type": "text", "text": response.text}] if response.text else [])
            + [
                {"type": "tool_use", "id": c.id, "name": c.name, "input": dict(c.args)}
                for c in response.tool_calls
            ]
        ),
    }
    user: dict[str, Any] = {
        "role": "user",
        "content": [
            {
                "type": "tool_result",
                "tool_use_id": tool_use_id,
                "content": body,
                **({"is_error": True} if is_error else {}),
            }
            for tool_use_id, body, is_error in results
        ],
    }
    return replace(
        thread, history=(*_folded(thread), assistant, user), user_message=""
    )



def _folded(thread: ThreadContext) -> tuple[Mapping[str, Any], ...]:
    """History with the current question folded in, before anything is appended.

    `build_context` renders `user_message` as the last message and `history`
    before it, so the two are one list only at assembly time. Appending a round
    without folding first dropped the question from round two onward -- and left
    `messages` starting with an assistant block, which a provider rejects
    outright, so the failure would have arrived as an opaque 400 rather than as a
    thinner prompt. Round one is byte-identical either way, which is why nothing
    caught it.
    """
    if not thread.user_message:
        return tuple(thread.history)
    return (
        *thread.history,
        {"role": "user", "content": thread.user_message, THIS_TURN: True},
    )


def _append_repair(
    thread: ThreadContext, failure: str, instruction: str = REPAIR_INSTRUCTION
) -> ThreadContext:
    """Feed a verification failure back for one correction attempt.

    A plain user message, not a `tool_result` block. A tool result has to name
    the `tool_use_id` it answers, and at this point there is none open -- the
    model has stopped calling tools, which is why it is being verified at all.

    Only the closing sentence is a parameter. The two lines above it state what
    happened and are true of every driver; the last line says where to look for
    the right values, and that differs per pipeline -- `REPAIR_INSTRUCTION`'s own
    comment gives the case that made this a field rather than a literal.
    """
    return replace(
        thread,
        history=(
            *_folded(thread),
            {
                "role": "user",
                "content": (
                    "Verification of your previous answer failed:\n"
                    f"{failure}\n"
                    f"{instruction}"
                ),
                # This turn's, like the question above it. A repair arrives when
                # the model has stopped calling tools, so there may be no tool
                # round after it to mark the boundary any other way.
                THIS_TURN: True,
            },
        ),
        user_message="",
    )


def _withhold(
    text: str, verdict: VerificationResult, reason: str | None
) -> tuple[str, str, str]:
    """A failed verdict, turned into a withheld answer. `(publish, keep, reason)`.

    One producer, because there are two call sites and the decision is identical at
    both: the prose is not published, the text is kept on the run so the failure can
    be read afterwards, and nothing is edited into agreement -- a check that mutates
    output is not a check.

    `reason` is what the turn was *already* stopping for, and it is composed rather
    than replaced. Unit 6c's finding was a budget message reported where a
    verification failure had happened; overwriting here would be the same defect
    pointing the other way, reporting a verification failure where a wall-clock
    deadline is what actually ended the turn. Both facts are true and the caller gets
    both. The structured verdict travels beside it in its own column, so a reader
    querying `agent_run` does not have to parse this sentence.
    """
    failures = describe_failures(verdict)
    if reason is None:
        return "", text, failures
    return "", text, f"{reason}; and the partial answer was withheld: {failures}"


async def _finish(
    ctx: TurnContext,
    run_id: int,
    budget: Budget,
    outcome: str,
    text: str,
    transcript: Sequence[tuple[ToolCall, ToolOutcome]],
    *,
    reason: str | None = None,
    partial: bool = False,
    verification: VerificationResult | None = None,
    rejected_text: str | None = None,
) -> TurnResult:
    # -- the gate, on every way out ------------------------------------------
    #
    # `verify` used to run in exactly one branch: the one where the model stopped
    # asking for tools and was therefore answering. Every other exit -- the three
    # `budget_exceeded` paths, `tool_loop`, `tool_error`, `model_error`, `refused` --
    # returned `last_text` as a partial answer with not one number in it checked.
    # Measured rather than reasoned about: `agent_run` 1511 is a complete risk answer
    # full of figures whose `verification_passed` is NULL, because the wall clock went
    # one round after the prose was written.
    #
    # Two things that were true and are worth separating, because overstating the
    # first would misdescribe what this fixes. Over HTTP nothing unverified reached a
    # person: `services/chat.answer_of` publishes prose only from a `completed` turn,
    # so it was already dropping every partial. But that is one driver remembering to,
    # not a gate -- `scripts/try_agent_turn.py` prints `TurnResult.text` and did show
    # it, and the report and eval drivers are still to be written. The rule belongs
    # where the answer is produced, so that a driver cannot publish an unchecked
    # figure by forgetting a condition.
    #
    # The other half is the audit trail, and it is a defect on its own terms. A run
    # that produced seventeen figures and recorded `verification_passed` NULL says
    # "not checked" where the honest answers are "passed" or "failed" -- and "not
    # checked" is what a post-hoc review reads as *no numbers to check*. Missing is
    # not zero, applied to the verifier's own column.
    #
    # Note the asymmetry this leaves: a partial that now *passes* is still withheld by
    # `answer_of`, so over HTTP this check is presently an audit and not a publication
    # decision. Whether a verified partial should reach a reader is a product question
    # that `answer_of`'s own docstring answers "no" to, and it is deliberately not
    # reopened here.
    #
    # It costs nothing to close: `numeric_verify` is pure and reads the in-memory
    # transcript, so it makes no model call and needs no budget. What it cannot do
    # here is the repair round trip -- there is no budget left to spend on one, and a
    # turn that already ended does not get another round -- so a failure degrades
    # straight to withholding.
    #
    # No progress event is emitted. `frontend/lib/progress.ts` resolves its three
    # steps from a `settled` flag the caller owns, so a `verifying` event arriving
    # after the loop has decided to stop would add a step transition for a turn
    # already heading to the panel's error state.
    if verification is None and text and ctx.verify is not None:
        try:
            verification = await ctx.verify(ctx, text, transcript)
        except Exception as exc:  # noqa: BLE001  see below
            # Fail closed, and loudly. A verifier that raised has not passed, so
            # publishing the prose would assert a check that did not run -- the same
            # thing a mutated answer does. And `_finish` is what guarantees every run
            # gets an outcome, so this exception must not escape: it would leave
            # `agent_run` open forever with no outcome and no `finished_at`.
            log.error(
                "verification raised on the way out, withholding the prose",
                extra={
                    "agent_run_id": run_id,
                    "outcome": outcome,
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
            rejected_text, text = text, ""
            crashed = f"verification could not run: {type(exc).__name__}"
            reason = crashed if reason is None else f"{reason}; and {crashed}"
        else:
            if not verification.passed:
                text, rejected_text, reason = _withhold(text, verification, reason)

    snapshot = budget.snapshot()
    await ctx.store.finish(
        run_id,
        outcome,
        text=text,
        budget=snapshot,
        error=reason,
        verification=verification,
        rejected_text=rejected_text,
    )
    log.info(
        "agent turn finished",
        extra={
            "agent_run_id": run_id,
            "trigger": ctx.trigger,
            "outcome": outcome,
            "reason": reason,
            # Logged separately from `outcome` on purpose: a turn can complete
            # and still be untrustworthy, and one field cannot say both.
            "verification_passed": None if verification is None else verification.passed,
            **snapshot,
        },
    )
    return TurnResult(
        outcome=outcome,
        text=text,
        budget=snapshot,
        run_id=run_id,
        reason=reason,
        partial=partial,
        tool_calls=tuple(transcript),
        verification=verification,
    )
