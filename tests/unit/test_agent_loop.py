"""The tool loop, driven by a recorded model. This is replay regime A.

Every test here runs with no model, no database and no network: `ReplayLLMClient`
serves recorded turns and a store that writes nowhere records the calls. What is
under test is the scaffolding -- which outcome the loop reaches, what it puts in
the transcript, whether the budget checkpoint fires before or after the work.

The reason this tier exists at all: `temperature=0` does not give determinism, so
reproducibility has to come from holding the model still rather than from asking it
to behave. Regime B, later, holds the database still instead and tests the model.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from app.agent.budget import BudgetSpec, Usage, preset_for, scaled
from app.agent.compaction import Compaction, compact_tool_results
from app.agent.context import EnvironmentContext, ThreadContext
from app.agent.core import Progress, TurnContext, run_turn
from app.agent.llm.base import ModelError, ToolCall
from app.agent.llm.replay import RecordedTurn, ReplayExhaustedError, ReplayLLMClient
from app.agent.results import MemoryTurnStore
from app.agent.tools.impl import context_retrieve_tool
from app.agent.tools.registry import Registry, ToolError, ToolOutcome, ToolSpec
from app.agent.verification import receipts_from, verify_answer

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 8, 14, 13, 55, tzinfo=UTC)


# The in-memory store moved into `app/agent/results.py` when Unit 6d needed it to
# answer `context_retrieve` as well: the eval driver needs a store that writes
# nowhere, and a retrieval that could only read Postgres would leave the whole
# happy path untested in the one regime that runs with nothing started. Kept
# under the old name here because it is what every test below calls it.
RecordingStore = MemoryTurnStore


def thread(**overrides: Any) -> ThreadContext:
    base: dict[str, Any] = {
        "system_prompt": "You are a portfolio assistant.",
        "prompt_version": "chat@1",
        "toolset_version": "1",
        "tool_definitions": [],
        "environment": EnvironmentContext(
            now=NOW, base_currency="USD", timezone="America/New_York"
        ),
        "user_message": "how is BTC doing",
    }
    base.update(overrides)
    return ThreadContext(**base)


def echo_tool(name: str = "get_quote", *, fail: bool = False) -> ToolSpec:
    async def handler(args: Mapping[str, Any]) -> Mapping[str, Any]:
        if fail:
            raise ToolError("the feed is unreachable")
        return {"as_of": NOW.isoformat(), "echo": dict(args)}

    return ToolSpec(
        name=name,
        description="echo",
        input_schema={"type": "object", "properties": {}},
        handler=handler,
    )


def bulky_tool(name: str = "get_quote") -> ToolSpec:
    """A result of about the size a real one has.

    Compaction leaves a body alone when the stub replacing it would be longer,
    so a one-line result exercises the branch that declines to compact rather
    than the one that does.
    """

    async def handler(args: Mapping[str, Any]) -> Mapping[str, Any]:
        return {
            "as_of": NOW.isoformat(),
            "quotes": [
                {"symbol": f"SYM{n:02d}", "price": "61250.10", "as_of": NOW.isoformat()}
                for n in range(20)
            ],
        }

    return ToolSpec(
        name=name,
        description="bulky",
        input_schema={"type": "object", "properties": {}},
        handler=handler,
    )


def context(
    turns: Sequence[RecordedTurn],
    *,
    tools: Sequence[ToolSpec] = (),
    spec: BudgetSpec | None = None,
    store: RecordingStore | None = None,
    **kw: Any,
) -> TurnContext:
    registry = Registry(list(tools))
    return TurnContext(
        thread=thread(tool_definitions=registry.definitions()),
        llm=ReplayLLMClient(turns),
        tools=registry,
        store=store or RecordingStore(),
        budget_spec=spec or preset_for("chat"),
        trigger="chat",
        **kw,
    )


# -- the happy path ---------------------------------------------------------


async def test_a_turn_with_no_tool_calls_completes():
    result = await run_turn(context([RecordedTurn(text="BTC is at 61250.10")]))

    assert result.completed
    assert result.text == "BTC is at 61250.10"
    assert result.tool_calls == ()


async def test_a_tool_round_then_an_answer():
    turns = [
        RecordedTurn(tool_calls=(ToolCall("t1", "get_quote", {"symbols": ["BTCUSDT"]}),)),
        RecordedTurn(text="It is at 61250.10"),
    ]
    store = RecordingStore()
    result = await run_turn(context(turns, tools=[echo_tool()], store=store))

    assert result.completed
    assert len(result.tool_calls) == 1
    # The store saw it too, with a sequence number: agent_tool_call.seq is what
    # orders a transcript that numeric_verify will later read.
    assert store.tool_calls[0][0] == 1


async def test_every_result_of_a_parallel_round_goes_back_in_one_message():
    """The provider requires it, and the failure mode is the reason to test it:
    splitting them across messages is *accepted* and silently teaches the model to
    stop making parallel calls. That shows up as a gradual latency regression with
    no error anywhere to explain it."""
    turns = [
        RecordedTurn(
            tool_calls=(
                ToolCall("t1", "get_quote", {"symbols": ["A"]}),
                ToolCall("t2", "get_quote", {"symbols": ["B"]}),
            )
        ),
        RecordedTurn(text="both fetched"),
    ]
    client = ReplayLLMClient(turns)
    registry = Registry([echo_tool()])
    ctx = TurnContext(
        thread=thread(tool_definitions=registry.definitions()),
        llm=client,
        tools=registry,
        store=RecordingStore(),
        budget_spec=preset_for("chat"),
        trigger="chat",
    )
    await run_turn(ctx)

    # The second request carries the round: one assistant message holding both
    # tool_use blocks, then exactly one user message holding both results.
    messages = client.requests[1]["messages"]
    tool_result_messages = [
        m
        for m in messages
        if m["role"] == "user"
        and isinstance(m["content"], list)
        and any(b.get("type") == "tool_result" for b in m["content"])
    ]
    assert len(tool_result_messages) == 1
    assert len(tool_result_messages[0]["content"]) == 2


# -- the three non-error terminations ---------------------------------------


async def test_the_third_identical_call_ends_the_turn():
    """The most common way a read-only tool agent goes wrong. max_tool_calls would
    catch it eventually, but only after burning the whole budget; the signature
    check stops it on the third call."""
    same = ToolCall("t", "get_quote", {"symbols": ["BTCUSDT"]})
    turns = [RecordedTurn(tool_calls=(same,)) for _ in range(4)]

    result = await run_turn(context(turns, tools=[echo_tool()]))

    assert result.outcome == "tool_loop"
    assert result.partial
    assert "get_quote" in (result.reason or "")


async def test_argument_order_does_not_hide_a_loop():
    """Signatures are canonicalized. {"a":1,"b":2} and {"b":2,"a":1} are the same
    call, and a detector that misses that is one the model can walk past."""
    turns = [
        RecordedTurn(tool_calls=(ToolCall("t1", "get_quote", {"a": 1, "b": 2}),)),
        RecordedTurn(tool_calls=(ToolCall("t2", "get_quote", {"b": 2, "a": 1}),)),
        RecordedTurn(tool_calls=(ToolCall("t3", "get_quote", {"a": 1, "b": 2}),)),
    ]
    result = await run_turn(context(turns, tools=[echo_tool()]))
    assert result.outcome == "tool_loop"


async def test_two_identical_calls_are_allowed():
    """Retrying once after an error is legitimate. The threshold is three."""
    same = ToolCall("t", "get_quote", {"symbols": ["BTCUSDT"]})
    turns = [
        RecordedTurn(tool_calls=(same,)),
        RecordedTurn(tool_calls=(same,)),
        RecordedTurn(text="done"),
    ]
    assert (await run_turn(context(turns, tools=[echo_tool()]))).completed


async def test_a_refusal_is_its_own_outcome_not_a_model_error():
    """It arrives as a successful response with possibly-empty content, so code
    that reads the first content block unconditionally breaks on it. Block 04's
    failure table does not list it -- but agent_run.outcome already allows
    'refused', so the schema was ready before the harness spec was."""
    result = await run_turn(context([RecordedTurn(stop_reason="refusal", text="")]))

    assert result.outcome == "refused"
    assert result.partial


async def test_the_budget_checkpoint_fires_before_the_next_model_call():
    """The whole point of the checkpoint being at the loop top: when the budget
    runs out there is already a complete response to return."""
    turns = [
        RecordedTurn(
            tool_calls=(ToolCall("t1", "get_quote", {"symbols": ["A"]}),),
            text="fetching",
        ),
        RecordedTurn(text="never reached"),
    ]
    client = ReplayLLMClient(turns)
    registry = Registry([echo_tool()])
    ctx = TurnContext(
        thread=thread(tool_definitions=registry.definitions()),
        llm=client,
        tools=registry,
        store=RecordingStore(),
        budget_spec=scaled(preset_for("chat"), max_tool_calls=1),
        trigger="chat",
    )
    result = await run_turn(ctx)

    assert result.outcome == "budget_exceeded"
    assert result.partial
    assert "1 tool calls" in (result.reason or "")
    # The text from the response that *did* complete survives, which is what
    # makes a partial answer better than a 500.
    assert result.text == "fetching"
    # And the second recorded turn was never asked for.
    assert client.turns_served == 1


async def test_an_unreachable_model_is_a_model_error():
    class Broken:
        model = "claude-opus-5"
        fallbacks = ()

        async def complete(self, **_kw: Any):
            raise ModelError("connection reset")

    registry = Registry()
    ctx = TurnContext(
        thread=thread(),
        llm=Broken(),
        tools=registry,
        store=RecordingStore(),
        budget_spec=preset_for("chat"),
        trigger="chat",
    )
    result = await run_turn(ctx)
    assert result.outcome == "model_error"
    assert "connection reset" in (result.reason or "")


# -- tool errors ------------------------------------------------------------


async def test_a_tool_error_goes_back_to_the_model_rather_than_ending_the_turn():
    """The model gets a chance to try another way. It still costs a tool call --
    an error the model caused is work that was done."""
    turns = [
        RecordedTurn(tool_calls=(ToolCall("t1", "get_quote", {"symbols": ["X"]}),)),
        RecordedTurn(text="that feed is down, here is what I know"),
    ]
    store = RecordingStore()
    result = await run_turn(context(turns, tools=[echo_tool(fail=True)], store=store))

    assert result.completed
    assert store.tool_calls[0][2].is_error
    assert result.budget["tool_call_count"] == 1


async def test_an_unknown_tool_name_comes_back_with_the_list_of_real_ones():
    """A bare "unknown tool" invites the model to try the same wrong name again.
    Seeing the valid options, it corrects itself in one turn."""
    turns = [
        RecordedTurn(tool_calls=(ToolCall("t1", "get_positions", {}),)),
        RecordedTurn(text="I used the wrong tool"),
    ]
    store = RecordingStore()
    await run_turn(context(turns, tools=[echo_tool()], store=store))

    payload = store.tool_calls[0][2].payload
    assert payload["available"] == ["get_quote"]


# -- compaction -------------------------------------------------------------


async def test_an_oversized_context_with_no_compactor_stops_honestly():
    """Sending a prompt known to be over the threshold would work until it did
    not, and the failure would arrive as a provider error with no local
    explanation."""
    result = await run_turn(
        context(
            [RecordedTurn(text="unreached")],
            count_tokens=lambda _p: 500_000,
            compact_threshold=100_000,
        )
    )
    assert result.outcome == "budget_exceeded"
    assert "no compaction is configured" in (result.reason or "")


class SlowLLMClient:
    """A model that never answers, so the deadline is the only thing that can end it."""

    def __init__(self) -> None:
        self.cancelled = False

    @property
    def model(self) -> str:
        return "claude-opus-5"

    @property
    def fallbacks(self) -> Sequence[str]:
        return ()

    async def complete(self, **_kw: Any) -> Any:
        try:
            # Long enough that only the deadline can end it, short enough that a
            # regression removing the deadline fails in seconds instead of hanging.
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            # Recorded so the test can assert the request was actually cancelled
            # rather than abandoned behind a timed-out await.
            self.cancelled = True
            raise
        raise AssertionError("the deadline should have fired")  # pragma: no cover


async def test_a_model_call_that_outlasts_the_wall_budget_is_not_a_model_error():
    """The defect a real run measured: 60,156ms spent against a 45,000ms limit.

    The checkpoint runs *between* rounds, so it cannot stop the round it is inside,
    and the client's own HTTP timeout was the only bound -- a scalar 60s that httpx
    applies separately to connect, read, write and pool, plus one retry, so a single
    round could spend 121s inside a 45s turn. The budget has to be enforced where it
    is spent.

    And the outcome has to be `budget_exceeded`. Filing it as `model_error` sends
    somebody to read a provider's status page for a limit that is ours, and section
    6 is explicit that a run which ran out of budget is not a short successful run.
    """
    client = SlowLLMClient()
    ctx = TurnContext(
        thread=thread(),
        llm=client,
        tools=Registry(),
        store=RecordingStore(),
        budget_spec=scaled(preset_for("chat"), max_wall_ms=50),
        trigger="chat",
    )

    result = await run_turn(ctx)

    assert result.outcome == "budget_exceeded", result.reason
    assert "wall clock" in (result.reason or "")
    assert client.cancelled, "the in-flight request was abandoned rather than cancelled"


class PartThenHangClient:
    """Answers once with text and a tool call, then never answers again.

    The realistic shape of a turn that runs out: the model has said something
    useful, asked for a tool, and the budget goes while it is composing the final
    answer.
    """

    def __init__(self, text: str = "AAPL looks concentrated.") -> None:
        self.calls = 0
        self.text = text

    @property
    def model(self) -> str:
        return "claude-opus-5"

    @property
    def fallbacks(self) -> Sequence[str]:
        return ()

    async def complete(self, **_kw: Any) -> Any:
        from app.agent.llm.base import Completion

        self.calls += 1
        if self.calls == 1:
            return Completion(
                text=self.text,
                stop_reason="tool_use",
                usage=Usage(input_tokens=10, output_tokens=5),
                model="claude-opus-5",
                tool_calls=(ToolCall("t1", "get_quote", {"symbols": ["AAPL"]}),),
            )
        await asyncio.sleep(5)
        raise AssertionError("the deadline should have fired")  # pragma: no cover


async def test_a_cancelled_round_still_returns_what_an_earlier_round_said():
    """The half of the deadline trade that keeps an artifact.

    Cancelling a round loses that request's tokens, but not the turn: text from an
    earlier round is still returned, with `partial` set. This is the module
    docstring's "a partial answer is a better artifact than a 500" surviving the one
    limit that cannot wait for the checkpoint -- and it is why the wall clock being
    enforced mid-request is a narrower change than it first looks.
    """
    client = PartThenHangClient()
    registry = Registry([echo_tool()])
    ctx = TurnContext(
        thread=thread(tool_definitions=registry.definitions()),
        llm=client,
        tools=registry,
        store=RecordingStore(),
        budget_spec=scaled(preset_for("chat"), max_wall_ms=700),
        trigger="chat",
    )

    result = await run_turn(ctx)

    assert result.outcome == "budget_exceeded", result.reason
    assert result.text == "AAPL looks concentrated."
    assert result.partial
    assert client.calls == 2, "the second round has to have been attempted"


async def test_a_deadline_reason_carries_both_the_limit_and_the_elapsed_time():
    """One number cannot tell a misconfigured budget from a slow provider.

    A limit of 40ms reached "after 40ms" says one request took the lot; the same
    limit reached after 39,000ms of a 45,000ms budget would say the turn was nearly
    spent before this round began. Those go to different people.
    """
    ctx = TurnContext(
        thread=thread(),
        llm=SlowLLMClient(),
        tools=Registry(),
        store=RecordingStore(),
        budget_spec=scaled(preset_for("chat"), max_wall_ms=40),
        trigger="chat",
    )

    result = await run_turn(ctx)

    assert result.outcome == "budget_exceeded"
    assert "40ms limit" in (result.reason or ""), result.reason
    assert "after" in (result.reason or ""), result.reason
    assert "claude-opus-5" in (result.reason or ""), result.reason


async def test_the_compactor_is_handed_the_thread_as_it_now_stands():
    """The regression that made this unit necessary. `ctx` is frozen and
    `ctx.thread` is the thread as it was before the turn started, so a hook given
    only `ctx` would compact an empty history and return it -- silently throwing
    away every round the turn had run. The verify hook lost a verdict at this
    same seam in Unit 6c."""
    seen: list[int] = []

    async def spy(ctx, thread, transcript):
        seen.append(len(thread.history))
        return Compaction(thread, cleared=1)

    turns = [
        RecordedTurn(tool_calls=(ToolCall("t1", "get_quote", {"symbols": ["BTC"]}),)),
        RecordedTurn(text="done"),
    ]
    # Over the threshold once, then under it, so exactly one pass happens and it
    # happens after a round has been appended.
    sizes = iter([10, 500_000, 10, 10, 10])
    await run_turn(
        context(
            turns,
            tools=[echo_tool()],
            count_tokens=lambda _p: next(sizes),
            compact_threshold=100_000,
            compact=spy,
        )
    )

    assert seen == [3]  # the question, the assistant round, the results


async def test_a_compaction_pass_that_spent_tokens_is_charged_to_the_run():
    """Layer 2 calls a model, and the `Budget` is a local in `run_turn`.

    So a pass returns its `Usage` and the loop adds it. Without this the summary's cost
    lands nowhere -- not on `agent_run.cost_usd`, not against `max_tokens_total` -- and
    Block 04's first constraint on summarizing ("the summary call is billed to the same
    run") would hold in the design and nowhere else.
    """
    spent = Usage(input_tokens=4_000, output_tokens=250)

    async def summarizing(ctx, thread, transcript):
        return Compaction(
            thread, cleared=0, summarized=2, usage=spent, usage_model="gemini-3.5-flash"
        )

    turns = [RecordedTurn(text="done", usage=Usage(input_tokens=10, output_tokens=5))]
    sizes = iter([500_000, 10, 10])
    result = await run_turn(
        context(
            turns,
            count_tokens=lambda _p: next(sizes),
            compact_threshold=100_000,
            compact=summarizing,
        )
    )

    assert result.completed
    assert result.budget["tokens_in"] == 4_010
    assert result.budget["tokens_out"] == 255


async def test_a_refused_compaction_is_charged_before_the_turn_ends():
    """The path where under-reporting would matter most: spent the most, produced nothing.

    A summary that fails its gate twice costs two round trips and makes no progress, so
    the turn ends -- and the tokens still have to be on the run. A run that gets cheaper
    when it goes wrong cannot be reasoned about.
    """
    spent = Usage(input_tokens=8_000, output_tokens=400)

    async def refusing(ctx, thread, transcript):
        return Compaction(
            thread, cleared=0, reason="the summary still contained a number", usage=spent
        )

    sizes = iter([500_000, 10])
    result = await run_turn(
        context(
            [RecordedTurn(text="done")],
            count_tokens=lambda _p: next(sizes),
            compact_threshold=100_000,
            compact=refusing,
        )
    )

    assert result.outcome == "budget_exceeded"
    assert "still contained a number" in (result.reason or "")
    assert result.budget["tokens_in"] == 8_000


async def test_a_compaction_that_outlasts_the_wall_budget_is_not_a_model_error():
    """The deadline has to be enforced where the time is spent.

    Layer 1 could not wait -- it is pure -- so the hook was outside the timeout that
    wraps the model call. Layer 2 waits on a provider, which makes the compaction hook a
    second place a turn can hang. Unwrapped, that hang ends the turn through whatever the
    driver's own HTTP timeout is, reported as somebody else's fault.
    """

    async def hanging(ctx, thread, transcript):
        await asyncio.sleep(5)
        return Compaction(thread, cleared=1)

    sizes = iter([500_000, 10])
    result = await run_turn(
        context(
            [RecordedTurn(text="done")],
            spec=scaled(preset_for("chat"), max_wall_ms=200),
            count_tokens=lambda _p: next(sizes),
            compact_threshold=100_000,
            compact=hanging,
        )
    )

    assert result.outcome == "budget_exceeded"
    assert "while compacting" in (result.reason or "")


async def test_the_transcript_survives_a_compaction_intact():
    """Compaction rewrites what the model can see. It must not touch what the
    verifier treats as sourced, or a figure quoted from a cleared result becomes
    an unsourced finding, costs a repair round, and bills the user for it."""
    turns = [
        RecordedTurn(tool_calls=(ToolCall(f"t{n}", "get_quote", {"n": n}),))
        for n in range(1, 4)
    ] + [RecordedTurn(text="done")]
    # Over the threshold only once, after three rounds are on the record, so
    # exactly one pass runs and it has something older than the kept two.
    sizes = iter([10, 10, 10, 500_000, 10, 10, 10])
    result = await run_turn(
        context(
            turns,
            tools=[bulky_tool()],
            count_tokens=lambda _p: next(sizes),
            compact_threshold=100_000,
            compact=compact_tool_results,
            verify=verify_answer,
        )
    )

    assert result.completed
    # Three calls made, three calls still in the transcript the verifier reads,
    # whatever the context now looks like.
    assert len(result.tool_calls) == 3


async def test_a_compaction_that_changes_nothing_ends_the_turn_and_says_why():
    """Compacting again would produce the same nothing and spend a slot doing it,
    so the turn would end reporting 'all compactions used' -- a tuning answer to a
    structural question. The two go to different people."""
    result = await run_turn(
        context(
            [RecordedTurn(text="unreached")],
            count_tokens=lambda _p: 500_000,
            compact_threshold=100_000,
            compact=compact_tool_results,
        )
    )

    assert result.outcome == "budget_exceeded"
    assert "made no progress" in (result.reason or "")
    assert "no tool results" in (result.reason or "")
    # And it did not burn the allowance to find that out.
    assert "compactions are used" not in (result.reason or "")


async def test_a_cleared_result_can_be_read_back_from_inside_the_same_turn():
    """The whole unit, end to end, with nothing running.

    This is the seam neither half's own tests can see: the loop records through
    the store, `context_retrieve` reads through the same object, and the ordinal
    the stub advertises has to be the ordinal the store filed it under.
    `run_turn`'s `seq += 1` and `refs_from`'s `enumerate(..., start=1)` are two
    independent counters that must agree, and only a turn exercises both.
    """
    store = RecordingStore()
    registry = Registry([bulky_tool(), context_retrieve_tool(store)])
    turns = [
        RecordedTurn(tool_calls=(ToolCall(f"t{n}", "get_quote", {"n": n}),))
        for n in range(1, 4)
    ] + [
        RecordedTurn(tool_calls=(ToolCall("r", "context_retrieve", {"ref": "t1"}),)),
        RecordedTurn(text="read it back"),
    ]
    sizes = iter([10, 10, 10, 500_000, 10, 10, 10, 10])
    client = ReplayLLMClient(turns)
    result = await run_turn(
        TurnContext(
            thread=thread(tool_definitions=registry.definitions()),
            llm=client,
            tools=registry,
            store=store,
            budget_spec=preset_for("chat"),
            trigger="chat",
            count_tokens=lambda _p: next(sizes),
            compact_threshold=100_000,
            compact=compact_tool_results,
        )
    )

    assert result.completed
    # What the model was actually sent after compaction: round one is a stub
    # advertising t1, and it is the only thing there naming that call.
    stubs = [
        json.loads(block["content"])
        for message in client.requests[3]["messages"]
        if isinstance(message.get("content"), list)
        for block in message["content"]
        if block.get("type") == "tool_result" and '"cleared"' in block["content"]
    ]
    assert [s["result_ref"] for s in stubs] == ["t1"]

    # And reading that ref back gave the body the stub replaced.
    retrieved = result.tool_calls[-1][1].payload
    assert retrieved["retrieved_from"]["ref"] == "t1"
    assert len(retrieved["quotes"]) == 20


# -- the question the turn is about -----------------------------------------


async def test_the_users_question_is_still_there_on_the_second_round():
    """`user_message` is rendered as the last message and never folded into
    history, so appending a round used to drop the question -- and leave
    `messages` starting with an assistant block, which a provider rejects
    outright. Round one is byte-identical either way, which is why nothing caught
    it."""
    turns = [
        RecordedTurn(tool_calls=(ToolCall("t1", "get_quote", {"symbols": ["BTC"]}),)),
        RecordedTurn(text="done"),
    ]
    client = ReplayLLMClient(turns)
    registry = Registry([echo_tool()])
    await run_turn(
        TurnContext(
            thread=thread(tool_definitions=registry.definitions()),
            llm=client,
            tools=registry,
            store=RecordingStore(),
            budget_spec=preset_for("chat"),
            trigger="chat",
        )
    )

    second = client.requests[1]["messages"]
    assert second[0] == {"role": "user", "content": "how is BTC doing"}


# -- replay itself ----------------------------------------------------------


async def test_running_out_of_recorded_turns_is_a_failure_not_an_end():
    """This is the regression the tier exists to catch: the loop now takes more
    model turns than it did when the trace was recorded. A client that returned an
    empty completion instead would turn that into a passing test with different
    behaviour."""
    turns = [RecordedTurn(tool_calls=(ToolCall("t1", "get_quote", {}),))]

    with pytest.raises(ReplayExhaustedError, match="more turns"):
        await run_turn(context(turns, tools=[echo_tool()]))


async def test_a_recorded_turn_can_pin_the_tool_count():
    """A trace that records only responses replays; one that also records what the
    request should have contained additionally pins the context assembly."""
    from app.agent.llm.replay import ReplayMismatchError

    turns = [RecordedTurn(text="hi", expect_tool_count=3)]
    with pytest.raises(ReplayMismatchError, match="recorded against 3 tools"):
        await run_turn(context(turns, tools=[echo_tool()]))


async def test_the_recorded_stop_reason_follows_the_recorded_content():
    """A turn that asks for tools ended with stop_reason 'tool_use'. Defaulting
    rather than making the trace author restate it stops traces where the two
    disagree."""
    asked = RecordedTurn.from_json({"tool_calls": [{"id": "t1", "name": "get_quote"}]})
    answered = RecordedTurn.from_json({"text": "done"})
    assert asked.stop_reason == "tool_use"
    assert answered.stop_reason == "end_turn"


async def test_cost_accrues_across_turns_into_the_run_row():
    turns = [
        RecordedTurn(
            tool_calls=(ToolCall("t1", "get_quote", {}),),
            usage=Usage(input_tokens=1_000, output_tokens=100),
        ),
        RecordedTurn(text="done", usage=Usage(input_tokens=1_200, output_tokens=200)),
    ]
    result = await run_turn(context(turns, tools=[echo_tool()]))

    assert result.budget["tokens_in"] == 2_200
    assert result.budget["tokens_out"] == 300
    assert Decimal(str(result.budget["cost_usd"])) > 0


# -- tool_error: the sixth outcome ------------------------------------------


async def test_a_tool_that_keeps_failing_ends_the_turn_as_tool_error():
    """agent_run.outcome has six values and the loop has to be able to reach all
    six. An outcome the CHECK allows but nothing produces is a metric that reads
    zero for a reason nobody can find."""
    turns = [
        RecordedTurn(tool_calls=(ToolCall("t1", "get_quote", {"symbols": ["A"]}),)),
        RecordedTurn(tool_calls=(ToolCall("t2", "get_quote", {"symbols": ["B"]}),)),
        RecordedTurn(text="unreached"),
    ]
    result = await run_turn(context(turns, tools=[echo_tool(fail=True)]))

    assert result.outcome == "tool_error"
    assert "2 times in a row" in (result.reason or "")


async def test_one_failure_then_a_success_does_not_count_against_the_tool():
    """The counter resets, so a tool that fails once and then works is not
    penalised for the blip."""
    turns = [
        RecordedTurn(tool_calls=(ToolCall("t1", "flaky", {"n": 1}),)),
        RecordedTurn(tool_calls=(ToolCall("t2", "flaky", {"n": 2}),)),
        RecordedTurn(tool_calls=(ToolCall("t3", "flaky", {"n": 3}),)),
        RecordedTurn(text="got there"),
    ]
    calls = {"n": 0}

    async def handler(args: Mapping[str, Any]) -> Mapping[str, Any]:
        calls["n"] += 1
        if calls["n"] % 2 == 1:
            raise ToolError("transient")
        return {"ok": True}

    flaky = ToolSpec(
        name="flaky",
        description="alternates",
        input_schema={"type": "object", "properties": {}},
        handler=handler,
    )
    assert (await run_turn(context(turns, tools=[flaky]))).completed


def broken_tool() -> ToolSpec:
    async def handler(_args: Mapping[str, Any]) -> Mapping[str, Any]:
        raise ZeroDivisionError("a real bug in a service")

    return ToolSpec(
        name="broken",
        description="raises",
        input_schema={"type": "object", "properties": {}},
        handler=handler,
    )


async def test_an_infrastructure_exception_does_not_escape_the_turn():
    """The bug this test exists for: `Registry.invoke` deliberately lets a
    non-argument exception through, and without a guard in the loop it would skip
    `_finish` entirely -- leaving agent_run open with no outcome and no
    finished_at, which no later query can distinguish from a crashed process.

    One failure is not terminal, so the turn goes on and answers. What matters
    here is that it reached `_finish` at all.
    """
    turns = [
        RecordedTurn(tool_calls=(ToolCall("t1", "broken", {}),)),
        RecordedTurn(text="I could not fetch that"),
    ]
    store = RecordingStore()
    result = await run_turn(context(turns, tools=[broken_tool()], store=store))

    assert result.completed
    assert store.finished is not None, "the run row must be closed"
    # The full exception text is kept for whoever debugs it; the model is told
    # only the type, because a stack-shaped string is not something it can act on.
    assert "ZeroDivisionError" in store.tool_calls[0][2].stored["error"]
    assert "a real bug" not in str(store.tool_calls[0][2].payload)


async def test_a_dependency_that_stays_down_ends_the_turn_as_tool_error():
    turns = [
        RecordedTurn(tool_calls=(ToolCall("t1", "broken", {"n": 1}),)),
        RecordedTurn(tool_calls=(ToolCall("t2", "broken", {"n": 2}),)),
        RecordedTurn(text="unreached"),
    ]
    store = RecordingStore()
    result = await run_turn(context(turns, tools=[broken_tool()], store=store))

    assert result.outcome == "tool_error"
    assert store.finished is not None and store.finished[0] == "tool_error"
    assert "2 times in a row" in (result.reason or "")


async def test_the_loop_reaches_every_outcome_the_check_constraint_allows():
    """Belt to the tests above: the six values are the contract, so the set is
    asserted rather than left implied by five separate tests."""
    reachable = {
        "completed",
        "budget_exceeded",
        "tool_loop",
        "tool_error",
        "model_error",
        "refused",
    }
    source = (__import__("pathlib").Path("app/agent/core.py")).read_text(encoding="utf-8")
    for outcome in reachable:
        assert f'"{outcome}"' in source, f"{outcome} is allowed by the CHECK but never produced"


async def test_three_identical_calls_inside_one_round_also_trip_the_detector():
    """Deliberate, and worth pinning because it is a different shape from three
    calls across three rounds: a model asking for the identical thing three times
    in parallel is malformed, and letting it through would spend three tool calls
    to fetch one answer."""
    same = {"symbols": ["BTCUSDT"]}
    turns = [
        RecordedTurn(
            tool_calls=(
                ToolCall("a", "get_quote", same),
                ToolCall("b", "get_quote", same),
                ToolCall("c", "get_quote", same),
            )
        )
    ]
    result = await run_turn(context(turns, tools=[echo_tool()]))
    assert result.outcome == "tool_loop"


# -- verification, wired ----------------------------------------------------
#
# The point of regime A: a recorded model that fabricates a number, then one
# that does not, proves the whole repair round trip with no model, no database
# and no network.


def quote_tool() -> ToolSpec:
    async def handler(args: Mapping[str, Any]) -> Mapping[str, Any]:
        return {
            "as_of": NOW.isoformat(),
            "quotes": [
                {"symbol": "AAPL", "price": "305.86", "change_pct": "-0.0324"},
                {"symbol": "MSFT", "price": "410.20", "change_pct": "-0.011"},
            ],
        }

    return ToolSpec(
        name="get_quote",
        description="quotes",
        input_schema={"type": "object", "properties": {}},
        handler=handler,
    )


def fetch_then(*texts: str) -> list[RecordedTurn]:
    """One tool round, then one recorded answer per text."""
    return [
        RecordedTurn(tool_calls=(ToolCall("t1", "get_quote", {"symbols": ["AAPL"]}),)),
        *[RecordedTurn(text=t) for t in texts],
    ]


def checked(turns: Sequence[RecordedTurn], **kw: Any) -> TurnContext:
    return context(turns, tools=[quote_tool()], verify=verify_answer, **kw)


async def test_a_fabricated_number_is_sent_back_once_and_the_correction_stands():
    store = RecordingStore()
    result = await run_turn(
        checked(fetch_then("AAPL is at 999.99.", "AAPL is at 305.86."), store=store)
    )

    assert result.completed
    assert result.text == "AAPL is at 305.86."
    assert result.verification is not None and result.verification.passed
    assert not result.partial
    # The repair costs a round trip and is charged like one.
    assert result.budget["tool_call_count"] == 2


async def test_a_second_failure_withholds_the_prose_and_keeps_the_numbers():
    """The degradation direction is "give the numbers, not the narrative".

    Withholding is not rewriting: the answer is not edited into agreement with
    the transcript, it is simply not published. The tool results stay on the
    result, which is what the facts table is rendered from.
    """
    store = RecordingStore()
    result = await run_turn(
        checked(fetch_then("AAPL is at 999.99.", "AAPL is at 888.88."), store=store)
    )

    assert result.outcome == "completed"
    assert result.text == ""
    assert result.withheld
    assert result.partial
    assert result.verification is not None and not result.verification.passed
    # The rejected prose is kept on the run, or the failure is untriageable.
    assert store.rejected_text == "AAPL is at 888.88."
    assert store.verification is not None and not store.verification.passed
    # The numbers survive, which is the whole point of degrading rather than failing.
    assert len(result.tool_calls) == 1


async def test_an_unverified_turn_is_not_a_clean_one():
    """`verify=None` must leave the verdict absent rather than passing. Writing
    True here would say the answer was checked, and the column is nullable
    precisely so "not checked" and "checked and clean" stay apart."""
    store = RecordingStore()
    result = await run_turn(context([RecordedTurn(text="AAPL is at 999.99.")], store=store))

    assert result.completed
    assert result.verification is None
    assert store.verification is None
    assert not result.withheld


async def test_a_warning_does_not_block_and_is_still_recorded():
    """The proximity heuristic. Both numbers are real and the sentence attaches
    one to the wrong company, unannotated -- so it is a suspicion, and a
    suspicion on the blocking path is what gets a verifier switched off."""
    store = RecordingStore()
    result = await run_turn(checked(fetch_then("MSFT fell 3.24%."), store=store))

    assert result.completed
    assert result.text == "MSFT fell 3.24%."
    assert result.verification is not None
    assert result.verification.passed
    assert any(f.severity == "warn" for f in result.verification.findings)
    # Recorded even though nothing blocked: verification_failures is the trend
    # metric, and a warning that is never written cannot be counted.
    assert store.verification is not None
    assert store.verification.findings


async def test_a_failure_with_no_room_to_retry_reports_the_real_cause():
    """The budget interaction, made deliberate.

    The repair is charged as a tool call and `violated()` trips on `>=`, so
    spending the last slot ends the next checkpoint as `budget_exceeded` -- a
    tuning problem reported where a verification failure happened. Those go to
    different people, so the turn checks for room first.
    """
    store = RecordingStore()
    spec = scaled(preset_for("chat"), max_tool_calls=2)
    result = await run_turn(
        checked(fetch_then("AAPL is at 999.99.", "AAPL is at 305.86."), spec=spec, store=store)
    )

    assert result.outcome == "completed", "not budget_exceeded"
    assert result.withheld
    assert result.verification is not None and not result.verification.passed
    assert "999.99" in (result.reason or "")
    # The second recorded turn was never asked for.
    assert result.budget["tool_call_count"] == 1


async def test_the_receipt_is_numbered_the_way_the_annotation_grammar_is():
    """`[t1:...]` means the first tool call of the turn, and `agent_tool_call.seq`
    is the same number. If they disagreed, an annotation in a stored answer would
    point at the wrong call and the run would be unauditable afterwards."""
    transcript = [
        (ToolCall("a", "get_quote", {}), _outcome({"price": "1"})),
        (ToolCall("b", "get_alert_status", {}), _outcome({"price": "2"})),
    ]
    receipts = receipts_from(transcript)

    assert [r.seq for r in receipts] == [1, 2]
    assert [r.name for r in receipts] == ["get_quote", "get_alert_status"]


async def test_verification_reads_what_the_model_saw_not_what_was_stored():
    """The deliberate mirror of the database, which stores the opposite.

    `payload` is the truncated result the model actually received; `stored` is
    the complete one. Verifying against `stored` would ground a number that
    truncation removed before the model could read it -- scoring a lucky guess
    as sourced, which is the one thing the check exists to prevent.
    """
    outcome = ToolOutcome(
        payload={"quotes": [{"symbol": "AAPL", "price": "305.86"}], "truncated": True},
        is_error=False,
        stored={"quotes": [{"symbol": "AAPL", "price": "305.86"}, {"symbol": "X", "price": "42"}]},
        stored_bytes=99,
        truncated=True,
    )
    (receipt,) = receipts_from([(ToolCall("a", "get_quote", {}), outcome)])

    assert receipt.result == outcome.payload
    assert "42" not in str(receipt.result)


def _outcome(payload: Mapping[str, Any]) -> ToolOutcome:
    return ToolOutcome(payload=payload, is_error=False, stored=dict(payload), stored_bytes=0)


# -- the progress hook ------------------------------------------------------


def recorder() -> tuple[list[Progress], Any]:
    seen: list[Progress] = []

    async def emit(event: Progress) -> None:
        seen.append(event)

    return seen, emit


async def test_the_loop_reports_each_step_before_or_after_the_work_it_names():
    """The order is the contract a driver streams. `tool_call` has to precede the
    call it announces -- an event emitted afterwards can only report history, and a
    client waiting on a slow tool would see nothing until it finished."""
    seen, emit = recorder()
    turns = [
        RecordedTurn(tool_calls=(ToolCall("t1", "get_quote", {"symbols": ["BTCUSDT"]}),)),
        # No figure in the prose, so the verdict passes on its own and this test
        # stays about the event order rather than about the verifier.
        RecordedTurn(text="the quote is in the tool result above"),
    ]
    result = await run_turn(
        context(turns, tools=[echo_tool()], verify=verify_answer, progress=emit)
    )

    assert result.outcome == "completed"
    assert [e.kind for e in seen] == [
        "run_started",
        "tool_call",
        "tool_result",
        "verifying",
    ]
    started, called, returned, _verifying = seen
    assert started.run_id is not None
    # The ordinal a tool is announced under is the one it is recorded under, and
    # the one `[t1:...]` refers to. Three numbers that have to be the same number.
    assert (called.seq, called.tool) == (1, "get_quote")
    assert (returned.seq, returned.ok) == (1, True)
    assert started.seq is None and started.tool is None


async def test_a_failing_tool_is_reported_as_a_result_that_did_not_work():
    """`ok=False` and not a missing event. A step that vanishes from the stream
    reads as one still running, and the client would wait for a tool that has
    already answered."""
    seen, emit = recorder()
    turns = [
        RecordedTurn(tool_calls=(ToolCall("t1", "get_quote", {}),)),
        RecordedTurn(text="the feed is down"),
    ]
    await run_turn(context(turns, tools=[echo_tool(fail=True)], progress=emit))

    (result_event,) = [e for e in seen if e.kind == "tool_result"]
    assert result_event.ok is False


async def test_compaction_announces_itself():
    seen, emit = recorder()
    turns = [
        RecordedTurn(tool_calls=(ToolCall("t1", "get_quote", {"n": 1}),)),
        RecordedTurn(text="done"),
    ]
    sizes = iter([10, 500_000, 10, 10, 10])
    await run_turn(
        context(
            turns,
            tools=[bulky_tool()],
            count_tokens=lambda _p: next(sizes),
            compact_threshold=100_000,
            compact=compact_tool_results,
            progress=emit,
        )
    )

    assert "compacting" in [e.kind for e in seen]


async def test_a_progress_hook_that_raises_does_not_change_the_outcome():
    """The ordinary reason this hook fails is a browser that went away, which is
    not a turn failure. Letting it become one would burn the run and then have
    nothing to hand the client that reconnects -- the exact waste the run id
    exists to prevent."""

    async def broken(_event: Progress) -> None:
        raise RuntimeError("the client is gone")

    turns = [
        RecordedTurn(tool_calls=(ToolCall("t1", "get_quote", {"symbols": ["BTC"]}),)),
        RecordedTurn(text="It is at 61250.10"),
    ]
    store = RecordingStore()
    result = await run_turn(
        context(turns, tools=[echo_tool()], store=store, progress=broken)
    )

    assert result.completed
    assert result.text == "It is at 61250.10"
    # And the run was still recorded, which is what a reconnect reads.
    assert store.finished is not None


async def test_a_turn_with_no_hook_is_unchanged():
    """The hook is optional and every existing driver passes none. This asserts the
    default path is not merely untested but identical."""
    turns = [
        RecordedTurn(tool_calls=(ToolCall("t1", "get_quote", {"symbols": ["BTC"]}),)),
        RecordedTurn(text="It is at 61250.10"),
    ]
    with_hook = await run_turn(
        context(turns, tools=[echo_tool()], progress=recorder()[1])
    )
    without = await run_turn(context(turns, tools=[echo_tool()]))

    assert (with_hook.outcome, with_hook.text) == (without.outcome, without.text)
    assert len(with_hook.tool_calls) == len(without.tool_calls)


# -- the gate on the way out -------------------------------------------------
#
# Verification used to run in one branch only: the one where the model stopped
# asking for tools. Every other exit published `last_text` unchecked. These four
# tests are the adversarial cases that have to land with the defence, and the
# measurement behind them is `agent_run` 1511 -- a complete risk answer, full of
# figures, `verification_passed` NULL, because the wall clock went one round after
# the prose was written.


def priced_tool(name: str = "get_quote") -> ToolSpec:
    """A tool with a number in it, so a partial answer can be right or wrong.

    `echo_tool` returns no numbers at all, which makes every figure ungrounded and
    the passing direction untestable -- and "no numbers, therefore verified" is a
    trivial pass that would not stop anyone withholding every partial.
    """

    async def handler(_args: Mapping[str, Any]) -> Mapping[str, Any]:
        return {"as_of": NOW.isoformat(), "price": "61250.10"}

    return ToolSpec(
        name=name,
        description="priced",
        input_schema={"type": "object", "properties": {}},
        handler=handler,
    )


def hanging_turn(text: str, **kw: Any) -> TurnContext:
    """A turn that says `text`, asks for a tool, and then never answers again."""
    registry = Registry([priced_tool()])
    return TurnContext(
        thread=thread(tool_definitions=registry.definitions()),
        llm=PartThenHangClient(text),
        tools=registry,
        store=RecordingStore(),
        budget_spec=scaled(preset_for("chat"), max_wall_ms=700),
        trigger="chat",
        verify=verify_answer,
        **kw,
    )


async def test_a_budget_exceeded_partial_has_its_numbers_checked_before_publication():
    """The gate has to hold on the failure path, which is where it matters most.

    A partial answer is exactly where a reader has least context to be sceptical,
    and section 6 states the rule in terms of what reaches a person rather than of
    which branch they arrived by. 88,000 is in no tool result, so the prose goes
    nowhere -- but it is kept on the run, because withholding is not deleting.
    """
    ctx = hanging_turn("Your BTC position is worth $88,000.")

    result = await run_turn(ctx)

    assert result.outcome == "budget_exceeded"
    assert result.text == ""
    assert result.verification is not None and not result.verification.passed
    assert ctx.store.rejected_text == "Your BTC position is worth $88,000."


async def test_a_budget_exceeded_partial_that_verifies_is_published_unchanged():
    """The passing direction, and it is not a tautology.

    Without it the cheapest way to satisfy the test above is to withhold every
    partial answer, which would throw away the artifact the deadline trade exists to
    keep -- see `test_a_cancelled_round_still_returns_what_an_earlier_round_said`.
    61250.10 is what the tool returned, so this sentence is sourced and survives.
    """
    ctx = hanging_turn("BTC last traded at 61250.10.")

    result = await run_turn(ctx)

    assert result.outcome == "budget_exceeded"
    assert result.text == "BTC last traded at 61250.10."
    assert result.verification is not None and result.verification.passed
    assert ctx.store.rejected_text is None


async def test_both_reasons_survive_when_a_deadline_and_a_bad_number_coincide():
    """Unit 6c's defect, pointed the other way.

    That unit found a budget message reported where a verification failure had
    happened. Overwriting the reason here would report a verification failure where
    a wall-clock deadline is what actually ended the turn, sending somebody to tune a
    budget that was not the problem -- or to a verifier that was not either. Both
    facts are true, so the caller gets both, and the structured verdict travels in
    its own column beside them.
    """
    result = await run_turn(hanging_turn("Your BTC position is worth $88,000."))

    reason = result.reason or ""
    assert "wall clock" in reason and "700ms limit" in reason
    assert "withheld" in reason and "88,000" in reason
    # And the outcome still names what happened first. A turn that ran out of time
    # is not reclassified as a verification failure.
    assert result.outcome == "budget_exceeded"


async def test_a_verifier_that_raises_on_the_way_out_withholds_and_still_finishes():
    """Fail closed, and do not take the run down with it.

    `_finish` is what guarantees every run gets an outcome, so an exception escaping
    it would leave `agent_run` open forever with no `finished_at` -- invisible to
    every count built on that column. And publishing the prose anyway would assert a
    check that did not run, which is the same claim a mutated answer makes.
    """

    async def exploding_verify(*_a: Any, **_kw: Any) -> Any:
        raise RuntimeError("the verifier is broken")

    ctx = hanging_turn("Your BTC position is worth $88,000.")
    ctx = TurnContext(
        thread=ctx.thread,
        llm=ctx.llm,
        tools=ctx.tools,
        store=ctx.store,
        budget_spec=ctx.budget_spec,
        trigger="chat",
        verify=exploding_verify,
    )

    result = await run_turn(ctx)

    assert result.outcome == "budget_exceeded"
    assert result.text == ""
    assert "verification could not run: RuntimeError" in (result.reason or "")
    # The run was settled rather than abandoned.
    assert ctx.store.finished is not None
    assert ctx.store.rejected_text == "Your BTC position is worth $88,000."


# -- a fragment is not an answer ---------------------------------------------


async def test_a_response_at_the_output_ceiling_is_not_a_completed_turn():
    """The measured run, and the worst of this unit's four defects.

    `agent_run` 1547: the final round spent exactly `MAX_OUTPUT_TOKENS`, came back
    `stop_reason: max_tokens` with no tool calls and **no text at all**, and was
    recorded `completed` with `verification_passed = true`. An empty fragment reported
    as a verified answer -- and `services/chat._status` then called it `answered`,
    because a completed turn with no prose and no failed verdict reads that way.

    `max_tokens` had been in `KNOWN_STOP_REASONS` since Unit 6a with no reader. Both
    providers already normalise onto it, so this is checked once in the loop rather
    than in each client.
    """
    result = await run_turn(
        context([RecordedTurn(text="", stop_reason="max_tokens", usage=Usage(output_tokens=4096))])
    )

    assert result.outcome == "budget_exceeded"
    assert "output-token ceiling" in (result.reason or "")
    assert "4096" in (result.reason or "")
    # Nothing to show, and it does not pretend otherwise.
    assert result.text == ""
    assert not result.partial


async def test_a_fragment_keeps_what_an_earlier_round_said():
    """The same trade the wall-clock deadline makes: the round is lost, the turn is
    not. And the surviving text goes through the gate on the way out, which is why
    this asserts a verdict as well as a string."""
    result = await run_turn(
        context(
            [
                RecordedTurn(
                    text="BTC last traded at 61250.10.",
                    stop_reason="tool_use",
                    tool_calls=(ToolCall("t1", "get_quote", {}),),
                ),
                RecordedTurn(text="", stop_reason="max_tokens", usage=Usage(output_tokens=4096)),
            ],
            tools=[priced_tool()],
            verify=verify_answer,
        )
    )

    assert result.outcome == "budget_exceeded"
    assert result.text == "BTC last traded at 61250.10."
    assert result.partial
    assert result.verification is not None and result.verification.passed


async def test_a_truncated_fragment_that_asks_for_tools_is_still_a_fragment():
    """A truncated response is a truncated *document*, so its tool calls may be cut
    off mid-argument. Acting on a half-parsed request is the invention this check
    exists to prevent, so the turn ends rather than invoking them.

    Two rounds, and that is what makes the assertion discriminate. A first-round
    fragment leaves an empty transcript whether or not its calls were invoked, so
    `tool_calls == ()` would have passed for the wrong reason. Here round one really
    does call a tool, so the count separates "one call ran and the fragment's did
    not" from "nothing ran at all".
    """
    store = RecordingStore()
    result = await run_turn(
        context(
            [
                RecordedTurn(
                    text="Let me check.",
                    stop_reason="tool_use",
                    tool_calls=(ToolCall("t1", "get_quote", {}),),
                ),
                RecordedTurn(
                    text="And now the other one.",
                    stop_reason="max_tokens",
                    tool_calls=(ToolCall("t2", "get_quote", {}),),
                    usage=Usage(output_tokens=4096),
                ),
            ],
            tools=[priced_tool()],
            store=store,
        )
    )

    assert result.outcome == "budget_exceeded"
    assert len(result.tool_calls) == 1, "the fragment's call must not have been invoked"
    assert [seq for seq, _c, _o in store.tool_calls] == [1]


# -- where a corrected answer's values come from -----------------------------
#
# `_append_repair` sends the only message this loop ever writes on its own
# behalf, and its last line hard-coded "the tool results above". That was true of
# every driver until a toolless pipeline reached the branch -- and no driver could
# reach it before: chat has never failed verification twice under `PRESETS["chat"]`
# in this suite's history, and `alert_enrich`'s budget of 1 was chosen so that
# `can_afford_round_trip` is false and the retry is unaffordable by construction.


async def test_the_repair_message_defaults_to_the_sentence_chat_has_always_sent():
    """Byte for byte, because chat's prompt cache and behaviour both depend on it.

    Parameterizing a string is exactly the change that silently rewords it. The
    default is asserted against a literal here rather than against
    `REPAIR_INSTRUCTION`, so that editing the constant fails this test instead of
    moving it.
    """
    client = ReplayLLMClient(fetch_then("AAPL is at 999.99.", "AAPL is at 305.86."))
    ctx = replace(checked([]), llm=client)
    await run_turn(ctx)

    sent = client.requests[-1]["messages"][-1]
    assert sent["role"] == "user"
    assert sent["content"].startswith("Verification of your previous answer failed:\n")
    assert sent["content"].endswith(
        "Correct it using only values present in the tool results above."
    )


async def test_a_driver_may_say_where_the_right_values_actually_are():
    """The prefix stays and only the closing sentence moves.

    Two lines of that message state what happened and are true of every pipeline;
    the third says where to look, and a report narrative's answer to that is a
    figures table it was handed, not a tool result that was never fetched. Getting
    it wrong costs the one correction attempt there is.
    """
    client = ReplayLLMClient(fetch_then("AAPL is at 999.99.", "AAPL is at 305.86."))
    ctx = replace(
        checked([]),
        llm=client,
        repair_instruction="Correct it using only figures present in the table.",
    )
    await run_turn(ctx)

    content = client.requests[-1]["messages"][-1]["content"]
    assert content.startswith("Verification of your previous answer failed:\n")
    assert content.endswith("Correct it using only figures present in the table.")
    assert "tool results above" not in content
    # And the failure itself is still fed back -- the instruction replaces the
    # closing line, not the findings.
    assert "999.99" in content


class FailThenHangClient:
    """Answers once with an ungrounded figure, then never answers again.

    The exact sequence a report on a slow provider can take: round one fails
    verification, the loop spends its one correction attempt, and the deadline
    fires inside round two.
    """

    def __init__(self) -> None:
        self.calls = 0

    @property
    def model(self) -> str:
        return "claude-opus-5"

    @property
    def fallbacks(self) -> Sequence[str]:
        return ()

    async def complete(self, **_kw: Any) -> Any:
        from app.agent.llm.base import Completion

        self.calls += 1
        if self.calls == 1:
            return Completion(
                text="AAPL is at 999.99.",
                stop_reason="end_turn",
                usage=Usage(input_tokens=10, output_tokens=5),
                model="claude-opus-5",
            )
        await asyncio.sleep(5)
        raise AssertionError("the deadline should have fired")  # pragma: no cover


async def test_a_deadline_inside_the_correction_round_still_records_the_verdict():
    """Both facts, on one row, and this is what bounds a risk left unmitigated.

    `TRIGGER_PROVIDERS["report"]` is DeepSeek, measured at 115s for a single round
    against a 180,000ms budget, so a correction round may not fit. Rather than move
    the trigger on the strength of a measurement taken against a different
    provider, Unit 29b relies on the failure being *diagnosable*: `_finish` re-runs
    `ctx.verify` on any exit that carries no verdict, so the run records
    `budget_exceeded` **and** a failed verification, and an operator can see which
    came first.

    Unit 6c's defect was the opposite shape -- a budget message reported where a
    verification failure had happened. The fix there was to stop overwriting; the
    claim here is that neither fact is lost. It was inferred from reading `_finish`
    until this test, which is not the standard the rest of this file is held to.
    """
    client = FailThenHangClient()
    ctx = replace(
        checked([]),
        llm=client,
        budget_spec=scaled(preset_for("chat"), max_wall_ms=700),
    )

    result = await run_turn(ctx)

    assert result.outcome == "budget_exceeded", result.reason
    assert client.calls == 2, "the correction round has to have been attempted"
    # The half that was inferred: the verdict survives the deadline.
    assert result.verification is not None
    assert not result.verification.passed
    assert any("999.99" in f.claim for f in result.verification.failures)
    # And the reason still names the clock, because that is what ended the turn.
    assert "wall clock" in (result.reason or "")


# -- a turn that produced nothing ------------------------------------------------


async def test_a_model_that_says_nothing_is_not_a_short_answer():
    """The empty answer used to land as `completed`, and verification agreed.

    A response with no tool call and no content had the same shape as an answer, so
    the loop went down the answering branch and asked the verifier about an empty
    string -- where no number is unsourced and no phrase is directional, which is
    what a clean answer looks like. It passed, and the run was recorded as a short
    successful one with no `message` row behind it.

    Seen on qwen3.5:4b, whose thinking pass is on by default: 537 output tokens and
    empty content. Section 6's rule about budget exhaustion is this same rule.
    """
    result = await run_turn(context([RecordedTurn(text="", usage=Usage(output_tokens=537))]))

    assert not result.completed
    assert result.outcome == "model_error"
    assert result.text == ""
    assert result.reason is not None
    assert "no content" in result.reason
    # The count is in the reason because it is the whole diagnosis: no tokens at all
    # is a dead provider, and 537 of them is a model that spent the turn thinking.
    assert "537" in result.reason


async def test_whitespace_is_not_content():
    result = await run_turn(context([RecordedTurn(text="   \n  ")]))

    assert result.outcome == "model_error"


async def test_a_turn_that_spoke_earlier_still_hands_back_what_it_said():
    """The guard reads `last_text`, not this round's content. A model that answered,
    asked for a tool, and then went quiet has said something -- refusing that as an
    empty turn would throw away the one paragraph the user could have had."""
    turns = [
        RecordedTurn(
            text="AAPL is the largest.",
            tool_calls=(ToolCall("t1", "get_quote", {"symbols": ["AAPL"]}),),
        ),
        RecordedTurn(text=""),
    ]
    result = await run_turn(context(turns, tools=[echo_tool()]))

    assert result.completed
    assert result.text == "AAPL is the largest."
